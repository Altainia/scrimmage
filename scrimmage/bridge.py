"""HALSim WebSocket server that runs the MuJoCo world alongside a robot program."""

from __future__ import annotations

import asyncio
import csv
import logging
import math
import re
import time
from pathlib import Path
from typing import Any, Callable

import websockets
from websockets.protocol import State as WsState

from . import fieldframe
from . import i18n, installed
from .bindings import CTRE_DEVICES, NAVX_CAN_NAME, REV_DEVICES, is_left_out, navx_short, resolve_device_key
from .canbus import (bus_label, bus_suffix, buses_said, on_bus, short_name, split_bus, suffixes_said,
                     wrong_bus_message)
from .config import DEFAULT_ODOMETRY
from . import foreign_writes as fwn
from .driverstation import DriverStationState, real_ds_report
from .lockstep import DEFAULT_STEP, LOCKSTEP_DEVICE, LockstepDriver, physics_steps_per_step
from .nt_reader import NetworkTablesLink, NTUnavailable
from .pneumatics.runtime import PH_TYPE
from .protocol import DeviceKey, HalState, OutboundCache, frame
from .recorder import Recorder
from .sensors.spec import FAST_DEVICE, LASERCAN_TYPE, device_key
from .world import World, _label, idle_sleep

log = logging.getLogger("scrimmage")

PHYSICS_TICK = 0.002     # wall-clock seconds between physics catch-up passes (real-time mode)
SENSOR_PERIOD = 0.005    # how often sensor values are pushed to the robot program (real-time mode)
FULL_REFRESH = 0.5       # resend every input, even unchanged ones, this often (covers devices created late)
MAX_LAG = 0.25           # if physics falls this far behind wall time, drop the backlog
DS_PERIOD = 0.02         # simulated seconds between Driver Station frames
LOG_PERIOD = 0.02        # simulated seconds between CSV rows and NT ground-truth updates
VIEWER_PERIOD = 1 / 60   # wall-clock seconds between viewer refreshes
DETECT_WINDOW = 2.0      # wall seconds after connecting to wait for the lockstep extension
PHOENIX_MARK = " (v6)["  # Phoenix 6 SimDevice names: "Talon FX (v6)[1]", "CANcoder (v6)[2]", ...
# (N_(): realtime_reason shows them translated())
REALTIME_REASON = i18n.N_("Phoenix 6 simulation runs on the wall clock, so this robot runs in real time (not lockstep)")
REAL_DS_REASON = i18n.N_("the real Driver Station talks to the robot program on the wall clock, so this robot runs in "
                         "real time (not lockstep)")
# Simulated seconds after a Phoenix device appears in which it may boot and re-assert its initial values. Phoenix
# boots on the wall clock and sends no event when it is done: a slow CI runner measured 1.06 s after the device
# appeared, so this allows twice the 1 s once used. (Not tied to MISSING_AFTER, which counts from the connection.)
PHOENIX_BOOT = 2.0
# Simulated seconds after a Phoenix device appears in which a key it hasn't reported yet is still its announcement:
# a Pigeon 2's pitch came 3 ms after its first frame (Java probe, real DS), so 0.1 s leaves plenty of room
PHOENIX_ANNOUNCE = 0.1
MISSING_AFTER = 2.0      # simulated seconds after connecting before a configured Phoenix device counts as missing
# "<Kind> (v6)[<id>]" anywhere in a device name, not followed by a sub-device ("/Rotor Sensor")
PHOENIX_NAME = re.compile("(?P<kind>" + "|".join(map(re.escape, CTRE_DEVICES.values())) + r")\[(?P<id>\d+)\](?!/)")
SCRIMMAGE_TYPES = ("ScrimmageMotor", "ScrimmageEncoder", "ScrimmageGyro",   # fast-mode devices: "ScrimmageMotor:<name>" ...
                   "ScrimmageCANrange")
# the agent's helper SimDevice per SPARK: "ScrimmageREV:SparkMax[<bus>,<id>]" (bus: WPILib's CANPort value), or
# "ScrimmageREV:SparkMax[<id>]" from an agent before version 7 (bus not said); split_bus() takes the bus off
REV_TYPE = "ScrimmageREV"
REV_NAME = re.compile("(?P<kind>" + "|".join(map(re.escape, REV_DEVICES.values())) + r")\[(?:\d+,)?(?P<id>\d+)\]")
REV_LABEL = {"SparkMax": "SPARK MAX", "SparkFlex": "SPARK Flex"}
# REVLib's own SimDevice per SPARK: "SPARK MAX [3]" (2026), "SPARK MAX [0,3]" (2027: the CAN bus, then the id)
REV_OWN_NAME = re.compile(r"(?P<label>SPARK MAX|SPARK Flex) \[(?:\d+,)?(?P<id>\d+)\]")
REV_AGENT_FIX = ("run the robot program through scrimmage or its Gradle init script (see `scrimmage java path`), "
                 "after `scrimmage java build`")
REVLIB_NEEDED = "2027.0.0-beta-1"   # REVLib 2027's firmware simulation (the agent drives it)
def robotpy_rev_fix(python: str | None = None) -> str:
    """Load the REV helper: the lockstep flag, or update the extension with the wheel tool's `lockstep`
    (session.lockstep_install), or in an installed copy its installer step when the robot program runs on Scrimmage's
    own Python (`python`; a project .venv keeps the wheel tool's command)."""
    how = installed.robot_code_step(python)
    if how is None:
        from scrimmage.session import lockstep_install   # session imports this module
        how = f"`{lockstep_install(python)}`"
    return i18n.t("add {flag} to {command_key}, or update scrimmage-lockstep ({how})",
                  flag="`--scrimmage-lockstep`", command_key="`[robot_program] command`", how=how)


# Message types halsim_ws_client's built-in providers use (WPILib 2027, halsim_ws_core's doc/hardware_ws_api.md);
# every other message comes from a SimDevice.
BUILTIN_WS_TYPES = frozenset({"AI", "AddressableLED", "CTREPCM", "DIO", "DriverStation", "DutyCycle", "Encoder",
                              "Gyro", "HAL", "Joystick", "PWM", "Solenoid", "Systemcore"})


def from_sim_device(key: DeviceKey) -> bool:
    """Whether halsim_ws_client relays this (type, device) for a SimDevice, not a built-in provider."""
    typ, dev = key
    return typ not in BUILTIN_WS_TYPES


def robot_language(command: list[str]) -> str | None:
    """"python" when the robot program command runs `robotpy`, "java" when it runs Gradle, else None."""
    names = [Path(c).name.lower() for c in command]
    if "robotpy" in names:
        return "python"
    if any(n.startswith("gradle") for n in names):
        return "java"
    return None


def _english_on_bus(text: str, bus: str | None, shown: bool) -> str:
    """on_bus() in the source's English: for the warnings here written as English f-strings (not yet in the catalog),
    so a translated "on <bus>" doesn't land inside an English sentence. The ones written with i18n.t are translated
    whole, bus and all."""
    with i18n.fixed():
        return on_bus(text, bus, shown)


def _said(hal: HalState, device: str) -> str:
    """A device name in an English warning: without its bus, then "on <bus>" if the robot uses several buses."""
    name, bus = split_bus(device)
    return _english_on_bus(name, bus, hal.shows_buses())


def ambiguous_message(base: str, buses: list[str], kept: str | None, binding: tuple[str, str] | None = None) -> str:
    """HalState.ambiguous()'s (base, buses, kept) in words; `binding`: (its label, its short form) when known."""
    said = dict(short=binding[1] if binding else short_name(base) or base, buses=buses_said(buses),
                suffixes=suffixes_said(buses))
    if kept is None:
        msg = i18n.t("{short} is on {buses}: add {suffixes} to it in the config so Scrimmage knows which; it is left "
                     "unbound", **said)
    else:
        msg = i18n.t("{short} is on {buses}: add {suffixes} to it in the config so Scrimmage knows which; Scrimmage "
                     "kept the one on {kept}", kept=bus_label(kept), **said)
    return i18n.t("{where}: {problem}", where=binding[0], problem=msg) if binding else msg


def busless_bindings(world: World) -> dict[str, tuple[str, str]]:
    """The config's CAN bindings that name no bus, [[sensor]] CANranges too: the bus-less base HalState resolves for
    each ("Talon FX (v6)[1]") -> (the binding's label, its short form: "motor fl_drive", "TalonFX:1"). The first binding
    of a base wins."""
    out: dict[str, tuple[str, str]] = {}
    for group, abs_suffix in ((world.motors, False), (world.encoders, True), (world.gyros, False)):
        for i, b in enumerate(group, 1):
            dev = b.device_key[1]
            if not isinstance(dev, str) or split_bus(dev)[1] is not None or (short := short_name(dev)) is None:
                continue
            if abs_suffix and getattr(b, "kind", None) == "REV":    # a SPARK's absolute encoder: SparkMaxAbs:3
                short = short.replace(":", "Abs:")
            out.setdefault(dev.split("/", 1)[0], (_label(b, i), short))
    sensors = getattr(world, "sensors", None)
    for spec in sensors.specs if sensors is not None else ():     # a [[sensor]]'s CANrange without @<bus>
        if spec.device == "CANrange" and spec.device_bus is None and (key := device_key(spec)) is not None:
            out.setdefault(key[1], (f'[[sensor]] "{spec.name}"', short_name(key[1]) or key[1]))
    return out


def phoenix_inputs(world: World) -> set[DeviceKey]:
    """The Phoenix 6 devices scrimmage simulates, whose `>` inputs robot code must leave alone."""
    keys: set[DeviceKey] = set()
    for m in world.motors:
        if m.kind == "CTRE":
            keys |= {m.device_key, ("CANEncoder", m.device + "/Rotor Sensor")}
    keys |= {e.device_key for e in world.encoders if e.kind == "CTRE"}
    keys |= {g.device_key for g in world.gyros if g.ctre}
    return keys


def phoenix_devices(world: World) -> list[DeviceKey]:
    """The Phoenix 6 devices the config binds, in config order (motors, encoders, gyros)."""
    keys = [m.device_key for m in world.motors if m.kind == "CTRE"]
    keys += [e.device_key for e in world.encoders if e.kind == "CTRE"]
    keys += [g.device_key for g in world.gyros if g.ctre]
    return list(dict.fromkeys(keys))


def missing_device_warnings(hal: HalState, expected: list[DeviceKey]) -> list[str]:
    """What to say about configured Phoenix devices the robot program hasn't created. A device of the same
    kind and id under another name (on another bus, say) gets a hint naming it; the rest share one message
    listing the Phoenix devices the robot did create."""
    def kind_id(name: str):
        m = PHOENIX_NAME.search(name)   # a bus-less name
        return (m["kind"], int(m["id"])) if m else None

    names = {(t, *split_bus(d)) for t, d in hal.devices}     # (type, name without its bus, bus)
    present = sorted({_said(hal, d) for _, d in hal.devices if kind_id(split_bus(d)[0]) is not None})
    out, missing = [], []
    for typ, device in expected:
        if resolve_device_key(hal, (typ, device)) is not None:
            continue
        name, bus = split_bus(device)
        here = sorted(b for t, d, b in names if t == typ and d == name and b is not None)
        if bus is not None and here:
            out.append(wrong_bus_message(device, here[0]))
            continue
        if bus is None and here:
            continue    # made on several buses: ambiguous_message says how to choose
        want = kind_id(name)
        similar = sorted(d for t, d, _ in names if t == typ and d != name and want and kind_id(d) == want)
        if similar:
            out.append(f'config expects {name}, robot has {similar[0]}: set device = "{similar[0]}" in that binding')
        else:
            missing.append(_said(hal, device))
    if missing:
        have = f"the robot has {', '.join(present)}" if present else "the robot has no Phoenix 6 devices"
        out.append(f"config expects {', '.join(missing)}, but the robot program hasn't created "
                   f"{'it' if len(missing) == 1 else 'them'} {MISSING_AFTER:g} s after connecting; "
                   f"check the CAN ids in the config ({have})")
    return out


def fast_phoenix_message(names: list[str]) -> str:
    """What to say when a fast-mode run's robot program creates Phoenix 6 devices anyway."""
    return i18n.t("fast mode, but the robot program created Phoenix 6 devices ({devices}): they force real time; use "
                  "the fast-mode IO for them", devices=", ".join(names))


def scrimmage_sensor_devices(world: World) -> list[DeviceKey]:
    """The fast-mode CANranges the config's distance sensors bind (a missing one is the sensors' own warning)."""
    sensors = getattr(world, "sensors", None)
    keys = [k for s in (sensors.specs if sensors is not None else ()) if s.device == FAST_DEVICE
            and (k := device_key(s)) is not None]
    return list(dict.fromkeys(keys))


def scrimmage_devices(world: World) -> list[DeviceKey]:
    """The fast-mode (Scrimmage) devices the config binds, in config order (motors, encoders, gyros)."""
    keys = [m.device_key for m in world.motors if m.kind == "Scrimmage"]
    keys += [e.device_key for e in world.encoders if e.kind == "Scrimmage"]
    keys += [g.device_key for g in world.gyros if g.scrimmage]
    return list(dict.fromkeys(keys))


def missing_scrimmage_warnings(hal: HalState, expected: list[DeviceKey], sim_mode: str | None = None) -> list[str]:
    """One warning per bound fast-mode device the robot program hasn't created; when it created other fast-mode
    devices, they are named (a typo in a device name shows up there). In Phoenix mode (sim_mode "phoenix") that's
    the likely cause, so one warning says so instead."""
    missing = [f"{typ}:{name}" for typ, name in expected if (typ, name) not in hal.devices]
    if missing and sim_mode == "phoenix":
        return [f"the config binds fast-mode devices ({_some(missing)}), but this run isn't in fast mode, so robot "
                "code that checks Scrimmage.fastMode() uses its Phoenix IO: set [robot_program] sim_mode = \"fast\" "
                "or run with --sim-mode fast"]
    present = sorted(f"{t}:{d}" for t, d in hal.devices if t in SCRIMMAGE_TYPES)
    have = f" (it created {', '.join(present)})" if present else ""
    return [f"fast mode: the robot program never created {key}; does it pick its fast-mode IO when "
            f"Scrimmage.fastMode() is true?{have}" for key in missing]


def navx_devices(world: World) -> list[DeviceKey]:
    """The Studica NavX3s the config's gyros bind, in config order."""
    return list(dict.fromkeys(g.device_key for g in world.gyros if getattr(g, "navx", False)))


def _navx_said(device: str) -> str:
    """A NavX3's SimDevice name as a config writes it: "NavX3:3", "NavX3:7@CAN_S1", "NavX3:USB1"."""
    name, bus = split_bus(device)
    if (short := short_name(name)) is not None:
        return short + (bus_suffix(bus) if bus is not None else "")
    return navx_short(name) or name


def missing_navx_warnings(hal: HalState, expected: list[DeviceKey], language: str | None = None) -> list[str]:
    """What to say about bound NavX3s the robot program hasn't opened: one on another CAN port gets the suffix to
    write; the others are named with the NavX3s it did open. A Java robot is told NavX3 is simulated for RobotPy
    robots only (Studica has no Java 2027 NavX3 vendordep yet)."""
    out: list[str] = []
    missing: list[str] = []
    made = sorted((d for t, d in hal.devices if t == "SimDevice" and d.startswith("NavX3[")))
    for typ, device in expected:
        if resolve_device_key(hal, (typ, device)) is not None:
            continue
        name, bus = split_bus(device)
        elsewhere = sorted(b for d in made if (other := split_bus(d))[0] == name and (b := other[1]) is not None)
        if bus is not None and elsewhere and NAVX_CAN_NAME.fullmatch(name):
            out.append(wrong_bus_message(device, elsewhere[0]))
        elif bus is None and elsewhere:
            continue    # opened on several ports: ambiguous_message says how to choose
        else:
            missing.append(_navx_said(device))
    if not missing:
        return out
    if language == "java":
        out.append(i18n.t("config expects {devices}, but the robot program hasn't opened it: a NavX3 is simulated for "
                          "RobotPy robots only (Studica has no Java NavX3 vendordep for 2027 yet)",
                          devices=", ".join(missing)))
    elif made:
        out.append(i18n.t("config expects {devices}, but the robot program hasn't opened it {seconds} s after "
                          "connecting; check the ID in the config (the robot opened {made})",
                          devices=", ".join(missing), seconds=f"{MISSING_AFTER:g}",
                          made=", ".join(_navx_said(d) for d in made)))
    else:
        out.append(i18n.t("config expects {devices}, but the robot program hasn't opened it {seconds} s after "
                          "connecting; check the ID in the config (the robot opened no NavX3)",
                          devices=", ".join(missing), seconds=f"{MISSING_AFTER:g}"))
    return out


def _some(names: list[str], most: int = 3) -> str:
    return ", ".join(names) if len(names) <= most else f"{', '.join(names[:most])} and {len(names) - most} more"


def rev_devices(world: World) -> list[DeviceKey]:
    """The REV SPARK helper devices the config binds, in config order (motors, then absolute encoders)."""
    keys = [m.device_key for m in world.motors if m.kind == "REV"]
    keys += [e.device_key for e in world.encoders if e.kind == "REV"]
    return list(dict.fromkeys(keys))


def rev_unhelped(hal: HalState, missing: list[DeviceKey], with_helpers: bool = False) -> list[DeviceKey]:
    """The `missing` helper keys whose SPARK the robot program did create: REVLib's own SimDevice for it is there
    ("SPARK MAX [0,3]" for "SparkMax[3]"). None when any ScrimmageREV helper is present, since the agent is driving REV
    then (a SPARK still missing is a CAN id or a SPARK still to come), unless `with_helpers`."""
    if not with_helpers and any(t == REV_TYPE for t, _ in hal.devices):
        return []
    own = set()
    for _, d in hal.devices:
        name, bus = split_bus(d)
        if m := REV_OWN_NAME.fullmatch(name):
            own.add((m["label"], m["id"], bus))
    out = []
    for key in missing:
        name, bus = split_bus(key[1])
        if (m := REV_NAME.fullmatch(name)) is None:
            continue
        spark = (REV_LABEL[m["kind"]], m["id"])
        # on its bus; a binding without a bus, or REVLib 2026's names (no bus), match any
        if any(o[:2] == spark and (bus is None or o[2] in (None, bus)) for o in own):
            out.append(key)
    return out


def rev_agent_reason(agent: str | None, language: str | None = None) -> str:
    """Why the agent made no helpers, worded from its console state. The console can lag a fast lockstep run, so
    "missing" (no agent line yet) only words the reason; it never decides that the agent isn't driving REV."""
    if language == "python":
        return ("an out-of-date scrimmage-lockstep?" if agent == "loaded"
                else "the scrimmage REV helper isn't loaded or is out of date")
    if agent == "disabled":
        return "the scrimmage Java agent was disabled (-Dscrimmage.agent.disable)"
    if agent == "loaded":
        return "an out-of-date agent jar?"
    return "the scrimmage Java agent isn't loaded or is out of date"


def missing_rev_warnings(hal: HalState, expected: list[DeviceKey], motors=None, encoders=(),
                         agent: str | None = None, language: str | None = None,
                         robot_python: str | None = None) -> list[str]:
    """What to say about bound REV SPARKs the robot program hasn't created, worded like the Phoenix check: a SPARK
    of the other kind with the same id gets a hint (in the short form of the binding: "SparkMax:5" for a motor,
    "SparkMaxAbs:5" for an absolute encoder); the rest share one message listing the SPARKs the robot has.
    `motors` / `encoders`: the keys bound by motor / encoder bindings (motors default to all of `expected`).
    SPARKs the robot did create with no helper at all (see rev_unhelped) share one message saying the scrimmage agent
    isn't driving them instead, its reason worded from `agent`, the agent's state per the console. `language`
    ("python" for a RobotPy robot) words the fix for that robot; for RobotPy, a SPARK with REVLib's SimDevice but no
    helper (other helpers exist, or the console says the helper loaded) was created before the helper loaded (import
    time of robot.py)."""
    motors = set(expected) if motors is None else set(motors)
    out = []
    python = language == "python"
    unhelped = rev_unhelped(hal, [key for key in expected if key not in hal.devices], with_helpers=python)
    if unhelped:
        sparks = ", ".join(spark for k in unhelped if (spark := _spark(k[1], hal.shows_buses())) is not None)
        names = ", ".join(_said(hal, k[1]) for k in unhelped)
        if python and (agent == "loaded" or any(t == REV_TYPE for t, _ in hal.devices)):
            out.append(f"config expects {names}, but the robot program created {sparks} before scrimmage's REV "
                       "helper loaded (for example at import time of robot.py): create SPARKs in the robot's __init__ or a "
                       "subsystem constructor")
        elif python:
            out.append(f"config expects {names}, but the scrimmage REV helper isn't driving the robot's REV "
                       f"SPARKs: the robot program created {sparks} with no scrimmage helper "
                       f"({rev_agent_reason(agent, language)}); {robotpy_rev_fix(robot_python)}")
        else:
            out.append(f"config expects {names}, but the scrimmage agent isn't driving the "
                       f"robot's REV SPARKs: the robot program created {sparks} with no scrimmage helper "
                       f"({rev_agent_reason(agent)}); {REV_AGENT_FIX}")
        expected = [key for key in expected if key not in unhelped]
    present = sorted(((*split_bus(d), d) for t, d in hal.devices if t == REV_TYPE), key=_rev_order)  # (name, bus, d)
    missing = []
    for key in expected:
        if key in hal.devices:
            continue
        name, bus = split_bus(key[1])
        here = sorted(b for n, b, _ in present if n == name and b is not None)
        if bus is not None and here:
            out.append(wrong_bus_message(key[1], here[0]))
            continue
        if bus is None and here:
            continue    # made on several buses: ambiguous_message says how to choose
        want = REV_NAME.fullmatch(name)
        other = [(n, d) for n, b, d in present if want and (m := REV_NAME.fullmatch(n)) and m["id"] == want["id"]
                 and (bus is None or b == bus)]
        if other:
            kind = REV_NAME.fullmatch(other[0][0])["kind"]
            forms = [f'"{kind}{suffix}:{want["id"]}"' for suffix, keys in (("", motors), ("Abs", encoders))
                     if key in keys]
            out.append(f"config expects {_said(hal, key[1])}, robot has {_said(hal, other[0][1])}: use {kind} in that "
                       f"binding's rev ({' / '.join(forms)})")
        else:
            missing.append(_said(hal, key[1]))
    if missing:
        have = (f"the robot has {', '.join(_said(hal, d) for _, _, d in present)}" if present
                else "the robot has no REV SPARKs")
        out.append(f"config expects {', '.join(missing)}, but the robot program hasn't created "
                   f"{'it' if len(missing) == 1 else 'them'} {MISSING_AFTER:g} s after connecting; "
                   f"check the CAN ids in the config ({have})")
    return out


def _rev_order(helper: tuple[str, str | None, str]):
    """present's order in missing_rev_warnings: by id, kind, then bus."""
    name, bus, _ = helper
    m = REV_NAME.fullmatch(name)
    return (int(m["id"]), m["kind"], bus or "") if m else (1 << 30, name, bus or "")


def _spark(device: str, several: bool) -> str | None:
    """A SPARK helper's name as people say it ("SPARK MAX 3", "on <bus>" after it when `several`); None if it isn't."""
    name, bus = split_bus(device)
    m = REV_NAME.fullmatch(name)
    return _english_on_bus(f"{REV_LABEL[m['kind']]} {m['id']}", bus, several) if m else None


def unbound_rev_message(device: str, several: bool = False) -> str:
    """A SPARK helper (`device`) nothing binds; `several` (HalState.shows_buses): name its bus, and in the fix."""
    name, bus = split_bus(device)
    m = REV_NAME.fullmatch(name)
    if m is None:
        return f"the robot program created {device}, but nothing in the config binds it"
    spark = _spark(device, several)
    spec = f"{m['kind']}:{m['id']}" + (bus_suffix(bus) if several and bus is not None else "")
    return (f"the robot program created {spark}, but nothing in the config binds it: it runs in REV's simulation "
            f'with no physics (bind it with rev = "{spec}")')


def rev_unavailable_message(state: str, language: str | None = None, python: str | None = None) -> str:
    """The agent's "unavailable: <reason>" as a scrimmage error (bridge log, scenario check, Drive notice). `python`:
    the RobotPy robot program's Python (the installer step only for Scrimmage's own)."""
    reason = state.removeprefix("unavailable:").strip()
    if language == "python":
        if (how := installed.robot_code_step(python)) is not None:
            return i18n.t("REV simulation unavailable in the robot program ({reason}): update robotpy-rev ({how})",
                          reason=reason, how=how)
        return i18n.t("REV simulation unavailable in the robot program ({reason}): update robotpy-rev "
                      "(`{pip_install_robotpy}`)", reason=reason,
                      pip_install_robotpy="pip install \"robotpy-rev>=2027.0.0b1\"")
    return i18n.t("REV simulation unavailable in the robot program ({reason}): update REVLib to {version} or later "
                  "(vendordeps/REVLib.json), then rebuild (WPILib VS Code: Manage Vendor Libraries, Check for Updates)",
                  reason=reason, version=REVLIB_NEEDED)


class _Ticks:
    """When each periodic extra last ran, in simulated seconds since the world was reset."""

    def __init__(self) -> None:
        self.refresh = self.ds = self.log = -math.inf


DS_KEY: DeviceKey = ("DriverStation", "")


class Bridge:
    def __init__(self, world: World, host: str = "localhost", port: int = 3300, *,
                 log_path: Path | None = None, viewer: bool = False, nt: bool = True,
                 speed: float | None = 1.0, step: float = DEFAULT_STEP, held: bool = False,
                 odometry_topic: str | None = DEFAULT_ODOMETRY, nt_port: int = 5810, sim_mode: str | None = None,
                 real_ds: bool = False, nt_host: str | None = None):
        self.world = world
        self.real_ds = real_ds           # the FRC Driver Station app drives the robot: lockstep is freed on connect
        self.sim_mode = sim_mode         # the robot program's [robot_program] sim_mode, when scrimmage launched it
        self.speed = speed               # real-time factor; None = as fast as possible (lockstep only)
        self.step = step
        self.physics_per_step = physics_steps_per_step(step, float(world.model.opt.timestep))
        if speed is not None and step / speed >= 1.0:
            raise ValueError(f"--speed {speed:g} with {step:g} s steps: each step would take {step / speed:g} s "
                             "of wall time or more, and the robot's 2 s watchdog would release the clock")
        self.held = held                 # step only when asked (Session), keeping the robot paused in between
        self.listening = asyncio.Event()
        self.bound_port: int | None = None
        self.mode: str | None = None     # "lockstep" or "realtime" once decided for the current connection
        self.mode_changed = asyncio.Event()
        self.driver: LockstepDriver | None = None
        self.disconnected = asyncio.Event()      # set while no robot program is connected (wakes the held keep-alive)
        self.lockstep_changed = asyncio.Event()   # set whenever the ScrimmageLockstep device reports
        self.lockstep_released_at: float | None = None  # sim time the robot's watchdog freed its clock
        self.host, self.port = host, port
        self.ds = DriverStationState()
        self.log_path = log_path
        self.want_viewer = viewer
        self.want_nt = nt
        self.odometry_topic, self.nt_port = odometry_topic, nt_port
        self.nt_host = nt_host           # where the robot serves NetworkTables (None: nt_reader.nt_host())
        self.recorder = Recorder()
        self.nt_link: NetworkTablesLink | None = None
        self.hal = HalState()
        self._ds_heard: float | None = None     # wall time of the robot's last DriverStation report (ds_quiet)
        self._ds_reset_held = False      # a >ds false held back until the next DriverStation report (_ds_reported)
        self.cache = OutboundCache()
        self.phoenix = False             # a Phoenix 6 device appeared on the current connection
        self.clock_freed = False         # Phoenix 6 or the real DS made scrimmage free the robot's clock: this
                                         # connection runs in real time
        self.robot_behind = 0.0          # ... and the longest the robot program has been behind real time since (s)
        self.physics_skips = 0           # times real-time physics fell MAX_LAG behind and skipped ahead (connection)
        self.physics_skipped = 0.0       # ... and the simulated time it skipped (s)
        self._phoenix_seen_event = asyncio.Event()  # wakes a held driver to release the clock
        self._clock_freed_event = asyncio.Event()  # wakes a held driver whose in-flight step freed the clock
        self._fast_phoenix_warned = False
        self.foreign_writes: dict[str, dict] = {}  # "type/device key" -> first sighting and count
        self._watched = phoenix_inputs(world)
        self._expected = phoenix_devices(world)
        self._devices_checked = False    # missing Phoenix devices reported for the current connection
        self._rev_expected = rev_devices(world)
        self._scrimmage_expected = scrimmage_devices(world)
        self._navx_expected = navx_devices(world)
        self._scrimmage_sensor_keys = scrimmage_sensor_devices(world)   # bound, but reported by the sensors
        self._left_out = getattr(world, "not_modeled", set())   # [robot_program] not_modeled: no warning for these
        self._scrimmage_present: set[DeviceKey] = set()   # fast-mode devices seen this connection
        self._scrimmage_unbound: set[DeviceKey] = set()   # ... that nothing in the config binds, reported once
        self._rev_motor_keys = {m.device_key for m in world.motors if m.kind == "REV"}
        self._rev_encoder_keys = {e.device_key for e in world.encoders if e.kind == "REV"}
        self._rev_unbound: set[DeviceKey] = set()   # SPARKs nothing binds, reported this connection
        self._busless = busless_bindings(world)     # for ambiguous_message: who asks for a bus-less name
        self._ambiguous_warned: set[str] = set()    # bus-less names on several buses, reported this run
        self._rev_present: set[DeviceKey] = set()   # ScrimmageREV helpers seen this connection
        self._ph_present: set[DeviceKey] = set()    # ScrimmagePH devices (REV Pneumatic Hubs) seen this connection
        # The [[sensor]] color sensors' SimDevices (REV Color Sensor V3), and those seen this connection
        self._color_expected = set(world.sensors.color_sensors()) if world.sensors is not None else set()
        self._color_present: set[DeviceKey] = set()
        self._grapple_present: set[DeviceKey] = set()   # ScrimmageGrapple devices (LaserCANs) seen this connection
        self._navx_present: set[DeviceKey] = set()      # NavX3 SimDevices (StudicaLib's) seen this connection
        self._rev_checked = False        # REV sim availability reported for the current connection
        self.rev_state: Callable[[], str | None] = lambda: None  # "unavailable: <reason>" per the agent (console)
        # "unavailable: <reason>" per the Grapple LaserCAN helper (Java agent or RobotPy lockstep), from the console
        self.grapple_state: Callable[[], str | None] = lambda: None
        # (device, key) -> pending suspect: first value and time, latest value, how many
        self._suspects: dict[tuple[DeviceKey, str], dict] = {}
        self._initial: dict[tuple[DeviceKey, str], Any] = {}  # each watched input's value before scrimmage sent one
        # watched devices the robot program has announced (this connection), with the simulated time it did
        self._heard: dict[DeviceKey, float] = {}
        self._warned: set[str] = set()   # devices warned about this run
        self.robot_language: str | None = None  # "python" / "java" per the robot program command (Session)
        self.robot_python: str | None = None    # a RobotPy robot program's Python (Session)
        self.agent_state: Callable[[], str | None] = lambda: None  # the Java agent, per the console (Session)
        self.ws: Any = None
        self.conn_id = 0                 # bumped on every connection; drivers stop when it changes
        self.exit_code = 0
        self.done = asyncio.Event()
        self.physics_error: Exception | None = None   # what stopped the physics loop, if anything did
        self._ticks = _Ticks()
        self._viewer = self._logf = self._writer = None
        self._log_mark = 0               # log file position when the current connection began
        self._last_view = -math.inf

    # ---------------------------------------------------------------- websocket side
    async def _handler(self, ws) -> None:
        path = getattr(getattr(ws, "request", None), "path", "/wpilibws")
        if not path.startswith("/wpilibws") or self.ws is not None:
            await ws.close(1008, "only one robot program at /wpilibws")
            return
        log.info("robot program connected")
        self.ws = ws
        self.conn_id += 1
        self._set_mode(None)
        self.disconnected.clear()
        self.hal = HalState()
        self._ds_heard = None
        self._ds_reset_held = False
        self.sim_values_seen: set[tuple[str, str, str]] = set()  # distinct SimDevice values heard of (connection)
        self.phoenix = self.clock_freed = False
        self._initial = {}
        self._heard = {}
        self._phoenix_seen_event.clear()
        self._clock_freed_event.clear()
        self._scrimmage_present.clear()
        self._restart_clock()
        if self._logf:
            self._log_mark = self._logf.tell()
        try:
            async for raw in ws:
                ds_before = self.hal.devices.get(DS_KEY, {}).get(">ds")
                got = self.hal.apply(raw)
                if got is None:
                    continue
                if got[0] == DS_KEY:
                    self._ds_heard = time.monotonic()
                    if self.real_ds:
                        self._ds_reported(got[1], ds_before)
                if from_sim_device(got[0]):
                    before = len(self.sim_values_seen)
                    self.sim_values_seen.update((*got[0], k) for k in got[1])
                    if len(self.sim_values_seen) != before:
                        self.lockstep_changed.set()  # a driver may be waiting for these (LockstepDriver.step_once)
                local = self._local_key(got[0])
                # Initializing a device in robot code resets its sim values, so resend ours (sent under its bus-less
                # name if a binding without a bus resolves to it).
                if got[1].get("<init") is True:
                    self._forget(got[0])
                if not self.phoenix and PHOENIX_MARK in got[0][1]:
                    self._phoenix_seen()
                if got[0][0] in SCRIMMAGE_TYPES:
                    self._scrimmage_seen(got[0])
                if got[0][0] == REV_TYPE:
                    self._rev_seen(got[0])
                if got[0][0] == PH_TYPE and got[0] not in self._ph_present:
                    # The extension creates it when the robot opens the hub, with no <init: resend the hub's inputs
                    self._ph_present.add(got[0])
                    self.cache.forget(*got[0])
                if got[0][0] == LASERCAN_TYPE and got[0] not in self._grapple_present:
                    # The helper creates it with the robot's LaserCAN, with no <init: resend the LaserCAN's values
                    self._grapple_present.add(got[0])
                    self.cache.forget(*got[0])
                if got[0][0] == "SimDevice" and got[0][1].startswith("NavX3[") and got[0] not in self._navx_present:
                    # StudicaLib creates it with the robot's NavX3, with no <init: resend the NavX3's values (under the
                    # bus-less name too, which a binding without a bus sends them under)
                    self._navx_present.add(got[0])
                    self._forget(got[0])
                if got[0] in self._color_expected and got[0] not in self._color_present:
                    # REVLib creates it with the ColorSensorV3, with no <init: resend the color sensor's values
                    self._color_present.add(got[0])
                    self.cache.forget(*got[0])
                self._check_inputs(local, got[1])
                if got[0] == LOCKSTEP_DEVICE:
                    if got[1].get("<engaged") is False:
                        self._lockstep_released()
                    self.lockstep_changed.set()
        except websockets.ConnectionClosed:
            pass
        finally:
            log.info("robot program disconnected")
            self.ws = None
            self._set_mode(None)
            self.disconnected.set()
            self.lockstep_changed.set()  # wake a driver waiting on this connection

    # ---------------------------------------------------------------- Phoenix 6 and the real DS: real time
    @property
    def frees_clock(self) -> bool:
        """The robot's clock must run free on this connection: Phoenix 6 devices are present, or the real Driver
        Station drives the robot. Both follow the wall clock."""
        return self.phoenix or self.real_ds

    @property
    def effective_speed(self) -> float | None:
        """The speed the run goes at: the configured one, or 1x (real time) with Phoenix 6 devices or the real DS."""
        return 1.0 if self.frees_clock else self.speed

    @property
    def realtime_reason(self) -> str | None:
        if self.phoenix:
            return i18n.translated(REALTIME_REASON)
        return i18n.translated(REAL_DS_REASON) if self.real_ds else None

    def phoenix_names(self) -> list[str]:
        """The Phoenix 6 devices the robot program has created ("Talon FX (v6)[1]", ...), sorted."""
        return sorted({m.group(0) for _, d in self.hal.devices if (m := PHOENIX_NAME.search(split_bus(d)[0]))})

    @property
    def fast_phoenix_message(self) -> str | None:
        """Set when a fast-mode robot program created Phoenix 6 devices, which force real time."""
        if self.sim_mode != "fast" or not self.phoenix:
            return None
        return fast_phoenix_message(self.phoenix_names())

    def _phoenix_seen(self) -> None:
        self.phoenix = True
        self._phoenix_seen_event.set()

    async def release_lockstep(self) -> None:
        """Phoenix 6 simulation and the real Driver Station follow the wall clock (frees_clock), so free the robot's
        clock (>engage false) and run physics in real time for the rest of this connection. Callers make sure no
        lockstep step is in flight."""
        if self.clock_freed:
            return
        self._mark_released()
        self._clock_freed_event.set()
        await self._send([frame(*LOCKSTEP_DEVICE, {">engage": False})])
        if not self.held and self.speed != 1.0:
            log.warning("%s", self.realtime_reason)
        else:
            log.info("%s", self.realtime_reason)
        self._set_mode("realtime")

    def _forget(self, dev: DeviceKey) -> None:
        """Resend everything for the device keyed `dev` (canonical), under its own name and under the bus-less name a
        binding without a bus knows it by (what the cache remembers values under then)."""
        self.cache.forget(*dev)
        if (alias := self.hal.busless_alias(*dev)) is not None:
            self.cache.forget(dev[0], alias)

    def _scrimmage_seen(self, dev: DeviceKey) -> None:
        """A fast-mode device the robot program created. SimDevices send no <init and halsim_ws_client drops values
        for one that doesn't exist yet, so on first sight resend all its inputs. Say once if nothing binds it."""
        if dev not in self._scrimmage_present:
            self._scrimmage_present.add(dev)
            self.cache.forget(*dev)
        if (dev not in self._scrimmage_expected and dev not in self._scrimmage_sensor_keys
                and dev not in self._scrimmage_unbound and (*dev, None) not in self._left_out):
            self._scrimmage_unbound.add(dev)
            log.warning("fast mode: the robot program created %s:%s, but nothing in the config binds it: it gets no "
                        "physics (bind it with scrimmage = \"%s\")", dev[0], dev[1], dev[1])

    def _rev_seen(self, dev: DeviceKey) -> None:
        """A SPARK the robot program created. The first time its helper shows up, resend all its inputs: the agent
        creates the helper a robot loop after the SPARK (and sends no <init), and halsim_ws_client drops values for a
        SimDevice that doesn't exist yet, so inputs that don't change (at rest, the motor code) would otherwise wait
        for the next full refresh. Say once if nothing in the config binds it."""
        if dev not in self._rev_present:
            self._rev_present.add(dev)
            self._forget(dev)
        name, bus = split_bus(dev[1])
        m = REV_NAME.fullmatch(name)
        left_out = m is not None and is_left_out(self._left_out, REV_LABEL[m["kind"]], int(m["id"]), bus)
        # A binding without a bus binds it, or, on several buses, has ambiguous_message say which it kept
        bound = dev in self._rev_expected or (dev[0], name) in self._rev_expected
        if not bound and dev not in self._rev_unbound and not left_out:
            self._rev_unbound.add(dev)
            log.warning("%s", unbound_rev_message(dev[1], self.hal.shows_buses()))

    def _warn_ambiguous(self) -> None:
        """Say once per run, for each bus-less name a binding looked up, that the robot program made its device on
        several buses (HalState.ambiguous()), and the fix."""
        for base, buses, kept in self.hal.ambiguous():
            if base not in self._ambiguous_warned:
                self._ambiguous_warned.add(base)
                log.warning("%s", ambiguous_message(base, buses, kept, self._busless.get(base)))

    def _check_rev_available(self) -> bool:
        """Report (once per connection) the agent saying REV can't be simulated, when the config binds SPARKs.
        Returns False once it has."""
        if not self._rev_expected:
            return True
        if not self._rev_checked:
            state = self.rev_state()
            if state and state.startswith("unavailable"):
                self._rev_checked = True
                log.error("%s", rev_unavailable_message(state, self.robot_language, self.robot_python))
        return not self._rev_checked

    def _local_key(self, key: DeviceKey) -> DeviceKey:
        """The key the config's bindings know the device keyed `key` (canonical, with its bus) by, which values go out
        and are remembered under: `key` itself when a binding names the bus, its bus-less name when a binding without
        a bus resolves to it, else `key`."""
        if key in self._watched:
            return key
        alias = self.hal.busless_alias(*key)
        return (key[0], alias) if alias is not None and (key[0], alias) in self._watched else key

    def _check_inputs(self, dev: DeviceKey, delta: dict[str, Any]) -> None:
        """Note `>` values relayed back for a simulated Phoenix device that scrimmage didn't send. They're
        judged after the next sensor push (settle_foreign_writes), so an update already on its way isn't counted.
        Every frame from the robot program comes through here."""
        self._behind(self.cache.heard())
        if dev not in self._watched:
            return
        if dev not in self._heard:
            # Its first frame announces the values it was created with. Anything we sent before then was dropped
            # (halsim_ws_client drops values for a device that doesn't exist yet), so resend all of ours.
            self._heard[dev] = self.world.time
            for key, value in delta.items():
                if key.startswith(">"):
                    self._initial.setdefault((dev, key), value)
            self.cache.forget(*dev)
            return
        for key, value in delta.items():
            if not key.startswith(">"):
                continue
            sent = self.cache.sent_history(*dev, key)
            if not sent:   # never sent (yet): the robot program announcing its initial values, not a write
                self._initial.setdefault((dev, key), value)
                continue
            i = fwn.echo_index(dev[1], key, value, sent)
            if i is not None:
                self._behind(self.cache.relayed(*dev, key, i))
                continue
            initial = self._initial.get((dev, key))
            age = self.world.time - self._heard[dev]   # from when it appeared, not from t = 0
            booting = age < PHOENIX_BOOT
            if age < PHOENIX_ANNOUNCE and initial is None:
                # A device's announcement can span frames (a Pigeon 2's pitch came 3 ms after its yaw, after ours
                # was sent): a key's first report just after it appeared is its own initial value too
                self._initial[(dev, key)] = value
                continue
            if booting and initial is not None and fwn.is_echo(dev[1], key, value, [initial]):
                # The device booting (real time, slow computer) reports its own values until ours land, compared as
                # ours are (a Talon models a little supply drop on its own 12 V too)
                continue
            s = self._suspects.get((dev, key))
            if s is None:
                self._suspects[(dev, key)] = {"value": value, "t": self.world.time, "last": value, "count": 1}
            else:
                s["last"] = value
                s["count"] += 1

    def _mark_released(self) -> None:
        """The robot's clock runs free from here: count how far behind it falls from its next frame on (the hold
        before this isn't a stall)."""
        self.clock_freed = True
        self.cache.track_lag()

    def _behind(self, seconds: float) -> None:
        """The robot program was `seconds` behind (silent that long, or relaying a value that long superseded): kept
        while it runs in real time, where a robot that falls behind runs differently from one that keeps up."""
        if self.clock_freed:
            self.robot_behind = max(self.robot_behind, seconds)

    def settle_foreign_writes(self) -> None:
        """Record the suspects that the values sent since still don't explain as foreign writes."""
        suspects, self._suspects = self._suspects, {}
        new = []
        for (dev, key), s in suspects.items():
            sent = self.cache.sent_history(*dev, key)
            if fwn.is_echo(dev[1], key, s["value"], sent) and fwn.is_echo(dev[1], key, s["last"], sent):
                continue
            name = f"{dev[0]}/{dev[1]} {key}"
            fw = self.foreign_writes.get(name)
            if fw is not None:
                fw["count"] += s["count"]
                continue
            fw = self.foreign_writes[name] = {"device": dev[1], "key": key, "first_t": round(s["t"], 4),
                                              "value": s["value"], "count": s["count"]}
            new.append(fw)
        for device, writes in fwn.by_device(new).items():
            if device not in self._warned:
                self._warned.add(device)
                with i18n.fixed():      # the bridge's thread: its log line is machine text, as it always was
                    log.warning("%s", fwn.message(device, writes, self.agent_state(), self.robot_language))

    def _set_mode(self, mode: str | None) -> None:
        self.mode = mode
        self.mode_changed.set()

    def _lockstep_engaged(self, driver: LockstepDriver) -> None:
        self.driver = driver
        self._set_mode("lockstep")

    def _lockstep_released(self) -> None:
        """The extension let the robot's clock run free on its own (its 2 s watchdog): scrimmage stalled. Not when
        scrimmage freed it on purpose (Phoenix 6 devices, the real DS). Held or not: a stall in `serve --speed` is
        reported too."""
        if self.frees_clock:
            return
        if self.driver is not None and not self.done.is_set() and self.lockstep_released_at is None:
            self.lockstep_released_at = self.world.time
            log.warning("the robot program's clock ran free at t=%.3f (scrimmage stalled for more than 2 s); "
                        "results aren't repeatable", self.world.time)

    def _lockstep_ended(self, driver: LockstepDriver) -> None:
        if self.driver is driver:
            self.driver = None

    async def _send(self, frames: list[str]) -> None:
        ws = self.ws
        if ws is None or not frames:
            return
        proto, transport = getattr(ws, "protocol", None), getattr(ws, "transport", None)
        if (len(frames) > 1 and transport is not None and getattr(proto, "state", None) is WsState.OPEN
                and hasattr(proto, "send_text")):
            # websockets' Sans-I/O protocol frames them all, and one write sends them: the robot program reads a
            # step's sensors in one go rather than waking for each of 20 frames (on a 2-vCPU machine each wakeup
            # costs both programs time). Nothing awaits in between, so no other send can come between the frames.
            for f in frames:
                proto.send_text(f.encode())
            transport.write(b"".join(proto.data_to_send()))     # (open: no end-of-stream marker among them)
            return
        try:
            for f in frames:
                await ws.send(f)
        except websockets.ConnectionClosed:
            pass

    def _ds_reported(self, delta: dict[str, Any], before: Any) -> None:
        """Keep >ds true across the DS socket extension's reset of it. For each packet the extension sets DsAttached
        from the packet's request byte (DSCommPacket::SetControl: request & 0xF0, the DS's "normal" bits) and the HAL
        sets it true again as it takes the packet, so a DS packet with no normal bit (a real DS before it hears the
        robot, or a DS app that leaves the byte 0) makes the robot report >ds false, then >ds true in the next frame.
        Read between the two, the merged state would say no DS is attached. So a >ds false after a true is held
        back until the next DriverStation report: if that report doesn't set >ds again, the false stands."""
        d = self.hal.devices[DS_KEY]
        if self._ds_reset_held:
            self._ds_reset_held = False
            if ">ds" not in delta:
                d[">ds"] = False                    # nothing took it back
            return
        if delta.get(">ds") is False and before is True:
            d[">ds"] = True
            self._ds_reset_held = True

    def ds_quiet(self) -> float | None:
        """Wall seconds since the robot program's last ("DriverStation", "") report on this connection, None before
        one, and None while no robot program is connected (its last reports are stale, so they say nothing about the
        DS). With the real DS the robot reports each packet it gets, so a long quiet means the DS went silent."""
        if self._ds_heard is None or self.ws is None:     # no robot program now: its old reports blame no DS
            return None
        return time.monotonic() - self._ds_heard

    def _connected(self, conn: int) -> bool:
        """Is connection number `conn` still the live one (and are we still running)?"""
        return not self.done.is_set() and self.ws is not None and self.conn_id == conn

    def _restart_clock(self) -> None:
        """Simulated time back to 0: reset the world and resend every input."""
        # the devices already heard keep the time since they appeared: one heard just before the lockstep engage
        # still gets its boot window, and one heard long ago (attach mode's restart_robot) doesn't get a new one
        now = self.world.time
        self._heard = {d: t - now for d, t in self._heard.items()}
        self.world.reset()
        self.lockstep_released_at = None
        self.cache.reset()
        if self.clock_freed:             # still in real time (attach mode's reset): keep counting from here
            self.cache.track_lag()
        self.foreign_writes = {}
        self._suspects = {}
        self.robot_behind = 0.0
        self.physics_skips, self.physics_skipped = 0, 0.0
        self._warned = set()
        self._devices_checked = False
        self._rev_unbound = set()
        self._ambiguous_warned = set()
        self._rev_present = set()
        self._ph_present = set()
        self._color_present = set()
        self._grapple_present = set()
        self._navx_present = set()
        self._rev_checked = False
        self._ticks = _Ticks()
        self.recorder.reset()
        if self.nt_link is not None:
            self.nt_link.reset_balls()   # the world was reset: send the balls' poses again

    def _rewind_log(self) -> None:
        """Drop the log rows written since the current connection began."""
        if self._logf:
            self._logf.seek(self._log_mark)
            self._logf.truncate()
            self._logf.flush()

    # ---------------------------------------------------------------- optional extras
    def _setup_nt(self) -> NetworkTablesLink | None:
        if not self.want_nt:
            return None
        try:
            return NetworkTablesLink(self.odometry_topic, server=self.nt_host, port=self.nt_port)
        except NTUnavailable as e:
            log.info("%s; skipping NetworkTables", e)
            return None

    def _setup_viewer(self):
        if not self.want_viewer:
            return None
        import mujoco.viewer
        return mujoco.viewer.launch_passive(self.world.model, self.world.data)

    def _open_log(self) -> None:
        if not self.log_path:
            return
        w = self.world
        self._logf = open(self.log_path, "w", newline="", encoding="utf-8")
        self._writer = csv.writer(self._logf)
        self._writer.writerow(["t", "mode", "x", "y", "heading_deg", "speed", "vbatt", "odo_x", "odo_y", "odo_deg"]
                              + [f"{m.name}_cmd" for m in w.motors] + [f"{m.name}_amps" for m in w.motors])

    def _log_row(self, now: float, mode: str) -> None:
        w = self.world
        x, y, yaw = w.robot_pose()          # the world frame; robot programs and run.csv get the field frame
        size = fieldframe.field_size(w)
        fx, fy, fh = fieldframe.to_field(x, y, math.degrees(yaw), size)
        odo = None
        if self.nt_link is not None:
            self.nt_link.publish_truth(fx, fy, math.radians(fh))
            if w.test_range is not None:
                self.nt_link.publish_balls(fieldframe.poses_to_field(w.test_range.ball_poses(), size))
            cams = w.sensors.cameras if w.sensors is not None else None
            if cams is not None and cams.layout is not None:      # a camera on a range with tags
                for s in cams.specs:
                    self.nt_link.publish_camera_tags(s.name, list(w.sensors.reading(s.name).tags))
            odo = self.nt_link.odometry()
        self.recorder.sample(now, x, y, None if odo is None else fieldframe.to_world(*odo, size))
        if self._writer:
            vals = list(odo) if odo is not None else [math.nan] * 3
            self._writer.writerow([f"{now:.3f}", mode, fieldframe.fixed(fx, 4), fieldframe.fixed(fy, 4), fieldframe.fixed(fh, 2),
                                   f"{w.robot_speed():.3f}", f"{w.vbatt:.2f}",
                                   *[f"{v:.4f}" for v in vals],
                                   *[f"{m.command:.3f}" for m in w.motors],
                                   *[f"{m.current:.1f}" for m in w.motors]])

    def _sync_viewer(self) -> None:
        """Refresh the viewer at most VIEWER_PERIOD of wall time apart, so fast runs aren't held back by it."""
        if self._viewer is None:
            return
        wall = time.monotonic()
        if wall - self._last_view < VIEWER_PERIOD:
            return
        self._last_view = wall
        if not self._viewer.is_running():
            self.done.set()
            return
        self._viewer.sync()

    # ---------------------------------------------------------------- per-tick work, shared by both drivers
    async def _push_sensors(self) -> None:
        await self._send(self.cache.frames(self.world.sensor_updates(self.hal), wire=self.hal.wire_name))
        self.settle_foreign_writes()

    async def _on_tick(self, now: float) -> None:
        """Periodic extras, on simulated time since the robot program connected."""
        t = self._ticks
        rev_ok = self._check_rev_available()
        self._warn_ambiguous()
        if not self._devices_checked and now >= MISSING_AFTER - 1e-6:   # summed timesteps fall just short
            self._devices_checked = True
            msgs = missing_device_warnings(self.hal, self._expected)
            if rev_ok:  # otherwise the REVLib error above already says why no SPARK showed up
                msgs += missing_rev_warnings(self.hal, self._rev_expected, self._rev_motor_keys,
                                             self._rev_encoder_keys, self.agent_state(),
                                             self.robot_language, self.robot_python)
            msgs += missing_scrimmage_warnings(self.hal, self._scrimmage_expected, self.sim_mode)
            msgs += missing_navx_warnings(self.hal, self._navx_expected, self.robot_language)
            if self.world.pneumatics is not None:
                msgs += self.world.pneumatics.warn_missing_hubs(self.hal)   # in the run's notes too
            if self.world.sensors is not None:
                msgs += self.world.sensors.missing_color_sensors(self.hal, MISSING_AFTER)   # in the run's notes too
                msgs += self.world.sensors.missing_devices(self.hal, MISSING_AFTER, self.robot_language,
                                                           self.grapple_state(), self.robot_python)
            for msg in msgs:
                log.warning("%s", msg)
        if (not self._fast_phoenix_warned and now >= MISSING_AFTER - 1e-6
                and (msg := self.fast_phoenix_message) is not None):   # by then the robot has created its devices
            self._fast_phoenix_warned = True
            log.warning("%s", msg)
        if now - t.refresh >= FULL_REFRESH:
            t.refresh = now
            self.cache.clear()
        if self.ds.active and (self.ds.changed or now - t.ds >= DS_PERIOD):
            t.ds = now
            self.ds.changed = False
            self.ds.options = self.hal.get("DriverStation", "", "<opModes") or []   # a restarted robot's new ids
            await self._send(self.ds.frames(now))
        if now - t.log >= LOG_PERIOD:
            t.log = now
            mode = real_ds_report(self.hal)["mode"] if self.real_ds else self.ds.mode if self.ds.active else "external"
            self._log_row(now, mode)
        self._sync_viewer()

    # ---------------------------------------------------------------- drivers
    async def _run_realtime(self, conn: int) -> str:
        """Step physics to keep pace with the wall clock. Returns "lockstep" as soon as the robot program
        shows the lockstep extension (unless Phoenix 6 devices or the real DS keep it in real time), "done" if it must
        stop, or "disconnected"."""
        w = self.world
        wall0, sim0 = time.monotonic(), w.time
        last_sensor = -math.inf
        decided = False
        while self._connected(conn):
            if LOCKSTEP_DEVICE in self.hal.devices and not self.clock_freed:
                if not self.frees_clock:
                    return "lockstep"
                await self.release_lockstep()   # Phoenix 6 devices appeared before lockstep engaged, or the real DS
            if self.clock_freed:
                decided = True                     # released on purpose: real time whatever the speed
            if not decided and time.monotonic() - wall0 > DETECT_WINDOW:
                decided = True
                if self.speed != 1.0 and not self.held and not self.real_ds:
                    log.error("--speed %s needs the scrimmage_lockstep extension, but the robot program didn't "
                              "load it (RobotPy: add --scrimmage-lockstep)", "max" if self.speed is None else self.speed)
                    self.exit_code = 2
                    self.done.set()
                    return "done"
                log.info("lockstep extension not loaded; %s", REAL_DS_REASON if self.real_ds
                         else "running in real time")
                self._set_mode("realtime")
            target = time.monotonic() - wall0
            lag = target - (w.time - sim0)
            if lag > MAX_LAG:
                log.warning("physics fell %.0f ms behind real time; skipping ahead", 1000 * lag)
                self.physics_skips += 1
                self.physics_skipped += lag
                sim0 = w.time - target
            # One pass simulates at most SENSOR_PERIOD: behind real time, the passes come back to back, each taking
            # the robot program's latest commands and pushing the sensors. Catching up the whole lag in one pass
            # (up to MAX_LAG) would leave the robot's control loops blind that long and its commands that stale.
            stop = min(target, w.time - sim0 + SENSOR_PERIOD)
            while (w.time - sim0) < stop:
                w.step(self.hal)
            now = w.time
            await self._on_tick(now)
            if now - last_sensor >= SENSOR_PERIOD - 1e-9:     # (5 steps of 1 ms may sum to just under it)
                last_sensor = now
                await self._push_sensors()
            await idle_sleep(w, PHYSICS_TICK if w.time - sim0 >= target else 0)
        return "disconnected"

    async def _physics(self) -> None:
        """The physics loop. An error in it ends the bridge (`done`) and stays in `physics_error` for the session to
        report: without that the robot would look like it never connected."""
        try:
            await self._physics_loop()
        except Exception as e:
            log.exception("the simulation stopped with an error")
            self.physics_error = e
            self.done.set()

    async def _physics_loop(self) -> None:
        try:
            self.nt_link = self._setup_nt()
            self._viewer = self._setup_viewer()
            self._open_log()
            while not self.done.is_set():
                if self.ws is None:
                    await asyncio.sleep(0.05)   # idle until a robot program connects
                    self._sync_viewer()
                    continue
                conn = self.conn_id
                if await self._run_realtime(conn) == "lockstep":
                    await LockstepDriver(self, conn, MAX_LAG).run()
        finally:
            if self.nt_link is not None:
                self.nt_link.close()
            if self._logf:
                self._logf.close()
            if self._viewer is not None:
                self._viewer.close()

    async def run(self) -> None:
        # halsim_ws_client never answers a close frame, so don't wait the default 10 s for it
        async with websockets.serve(self._handler, self.host, self.port, max_size=None, close_timeout=1) as server:
            self.bound_port = server.sockets[0].getsockname()[1]
            self.listening.set()
            log.info("HALSim WebSocket server listening on ws://%s:%d/wpilibws", self.host, self.bound_port)
            physics = asyncio.create_task(self._physics())
            await self.done.wait()
            physics.cancel()
            try:
                await physics
            except asyncio.CancelledError:
                pass
            if self.physics_error is not None:
                raise self.physics_error
            ws = self.ws  # the robot program may disconnect while we release its clock
            if ws is not None:
                if LOCKSTEP_DEVICE in self.hal.devices:
                    await self._send([frame(*LOCKSTEP_DEVICE, {">engage": False})])  # release the robot's clock
                await ws.close()
