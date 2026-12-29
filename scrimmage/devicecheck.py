"""Which devices the config expects, beside which the robot code made, in plain words.

One structured list (`check_devices`, for the editor page) and the plain lines that go with it (`device_notes`, for
scenario reports and the session status). The matching is the bridge's: HalState's lookup (a name without its bus
resolves), the bridge's name patterns for reading ids out of device names."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Literal

from . import i18n
from .bindings import CTRE_DEVICES, NAVX_CAN_NAME, NAVX_KIND, is_left_out, navx_short
from .canbus import bus_label, bus_suffix, buses_said, on_bus, split_bus, suffixes_said
from .bridge import (MISSING_AFTER, PHOENIX_NAME, REV_LABEL, REV_NAME, REV_OWN_NAME, REV_TYPE, SCRIMMAGE_TYPES,
                     rev_unhelped, scrimmage_sensor_devices)
from .protocol import HalState
from .sensors.spec import LASERCAN_DEVICE, LASERCAN_TYPE
from .sensors.spec import device_key as sensor_device_key

Status = Literal["ok", "waiting", "missing", "extra", "other_type", "not_checked"]
CANRANGE_NAME = re.compile(r"CANrange \(v6\)\[(?P<id>\d+)\](?!/)")    # a [[sensor]] binds it (ctre = "CANrange:<id>")
_PHOENIX_LABEL = {v: k for k, v in CTRE_DEVICES.items()}      # "Talon FX (v6)" -> "TalonFX"


@dataclass
class DeviceRow:
    slot: str | None            # the binding's name ("fl.drive"); None for a device nothing binds
    kind: str                   # "TalonFX", "CANcoder", "Pigeon2", "SPARK MAX", "Scrimmage motor", ...
    expected: str | None        # "TalonFX 3"
    made: str | None            # what the robot code made: the same device, or (other_type / extra) the one it made
    status: Status
    suggest: list[str] = field(default_factory=list)   # same-type devices the code made that nothing binds
    note: str = ""
    # `made` and `suggest` as a config writes them ("TalonFX:13@CAN_S2"), what the editor writes for them: with the
    # bus when the row names it (the robot uses several) or the slot's own ID names one
    made_id: str | None = None
    suggest_ids: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return asdict(self)


def _ident(label: str, ident: int, bus: str | None = None, several: bool = False) -> str:
    """"TalonFX 3", with "on <bus>" after it when `several` (the robot uses more than one bus) and it has one."""
    return on_bus(f"{label} {ident}", bus, several)


# a device's label in the rows -> its kind in a config ("SPARK MAX 3" -> SparkMax:3); Phoenix's labels are their kinds
_CONFIG_KIND = {label: kind for kind, label in REV_LABEL.items()}


def _config_id(label: str, ident: int, bus: str | None = None, several: bool = False) -> str:
    """_ident() as a config writes it: "TalonFX:3", with "@<bus>" after it when `several` and it has a bus."""
    return f"{_CONFIG_KIND.get(label, label)}:{ident}" + (bus_suffix(bus) if several and bus is not None else "")


def _binding_name(b, kind: str, index: int) -> str:
    return getattr(b, "name", None) or f"{kind} #{index}"


Can = tuple[str, int, "str | None"]     # (label, id, bus): bus None for a name without one


def _made_devices(hal: HalState) -> dict[Can, set[str]]:
    """The CAN devices the robot code made, (label, id, bus) -> where they were seen ("phoenix", "helper", "own")."""
    made: dict[Can, set[str]] = {}
    for typ, canonical in hal.devices:
        name, bus = split_bus(canonical)
        if m := PHOENIX_NAME.search(name):
            made.setdefault((_PHOENIX_LABEL[m["kind"]], int(m["id"]), bus), set()).add("phoenix")
        elif m := CANRANGE_NAME.search(name):
            made.setdefault(("CANrange", int(m["id"]), bus), set()).add("phoenix")
        elif typ == REV_TYPE and (m := REV_NAME.fullmatch(name)):
            made.setdefault((REV_LABEL[m["kind"]], int(m["id"]), bus), set()).add("helper")
        elif typ == LASERCAN_TYPE and (m := LASERCAN_DEVICE.fullmatch(name)):   # the Grapple helper's, per LaserCAN
            made.setdefault(("LaserCAN", int(m["id"]), bus), set()).add("helper")
        elif m := REV_OWN_NAME.fullmatch(name):
            made.setdefault((m["label"], int(m["id"]), bus), set()).add("own")
        elif typ == "SimDevice" and (m := NAVX_CAN_NAME.fullmatch(name)):     # StudicaLib's own, per NavX3 on CAN
            made.setdefault((NAVX_KIND, int(m["id"]), bus), set()).add("own")
    return made


def _navx_other(key: tuple[str, str]) -> str | None:
    """A USB or serial NavX3's device key as a config writes it ("NavX3:USB1"); None for any other key."""
    typ, name = key
    return navx_short(name) if typ == "SimDevice" and isinstance(name, str) else None


def _expected_can(key: tuple[str, str]) -> Can | None:
    """A binding's CAN device as (label, id, bus); None for any other binding."""
    typ, name = key
    name, bus = split_bus(name) if isinstance(name, str) else (name, None)
    if m := PHOENIX_NAME.search(name):
        return _PHOENIX_LABEL[m["kind"]], int(m["id"]), bus
    if typ == REV_TYPE and (m := REV_NAME.fullmatch(name)):
        return REV_LABEL[m["kind"]], int(m["id"]), bus
    if typ == "SimDevice" and (m := NAVX_CAN_NAME.fullmatch(name)):
        return NAVX_KIND, int(m["id"]), bus
    return None


def _claims(can: Can, key: tuple[str, str], hal: HalState) -> set[Can]:
    """The made devices a binding of `can` (its device key `key`) takes: the one on its bus; for one without a bus,
    one named without a bus and the one its name resolves to."""
    if can[2] is not None:
        return {can}
    resolved = hal.resolve(*key)    # canonical, with its bus (a CAN key is never resolve_device_key's "<field=")
    return {can} if resolved is None else {can, (can[0], can[1], split_bus(resolved)[1])}


def _bus_order(bus: str | None) -> tuple[bool, str]:
    return bus is not None, bus or ""


def check_devices(world, hal: HalState, robot_time: float) -> list[DeviceRow]:
    """One row per device binding (Phoenix 6, REV SPARK, fast-mode), then a row for each device the robot code made
    that nothing binds. `robot_time`: simulated seconds since the robot connected (the world's clock, which restarts
    at 0 on every connection, as the bridge's own check uses it: `Session.t`); before MISSING_AFTER a device the
    code hasn't made yet is "waiting", not "missing". Devices are named with their CAN bus only when the robot uses
    more than one (HalState.shows_buses)."""
    bindings = ([(b, "motor") for b in world.motors] + [(b, "encoder") for b in world.encoders]
                + [(b, "gyro") for b in world.gyros])
    made = _made_devices(hal)
    several = hal.shows_buses()
    bound_can: set[Can] = set()
    for b, _ in bindings:
        if (e := _expected_can(b.device_key)) is not None:
            bound_can |= _claims(e, b.device_key, hal)
    sensors = getattr(world, "sensors", None)
    for s in sensors.specs if sensors is not None else ():
        if s.device_id is not None:     # a distance sensor's CANrange or LaserCAN: bound, so not "extra"
            can = (s.device, s.device_id, s.device_bus)
            key = sensor_device_key(s)
            bound_can |= _claims(can, key, hal) if key is not None else {can}
    bound_keys = {b.device_key for b, _ in bindings} | set(scrimmage_sensor_devices(world))   # a sensor's CANrange
    counters = {"motor": 0, "encoder": 0, "gyro": 0}
    rows: list[DeviceRow] = []
    kept: dict[tuple[str, int], tuple[str, str]] = {}    # (label, id) a bus-less binding bound -> (its slot, the bus)
    for b, what in bindings:
        counters[what] += 1
        slot = _binding_name(b, what, counters[what])
        key = b.device_key
        typ, name = key
        can = _expected_can(key)
        if can is not None:
            rows.append(_can_row(slot, can, key, hal, made, bound_can, robot_time, several))
            if can[2] is None and (resolved := hal.resolve(*key)) is not None \
                    and (on := split_bus(resolved)[1]) is not None:
                kept.setdefault(can[:2], (slot, on))
        elif typ in SCRIMMAGE_TYPES:
            rows.append(_scrimmage_row(slot, key, hal, bound_keys, robot_time))
        elif _navx_other(key) is not None:
            rows.append(_navx_row(slot, key, hal, bound_keys, robot_time))
        else:
            rows.append(DeviceRow(slot, _plain_kind(b, what), None, None, "not_checked", [],
                                  i18n.t("{slot} is not checked: scrimmage only checks Phoenix 6, REV SPARK, NavX3 "
                                         "and fast-mode devices", slot=slot)))
    left_out = getattr(world, "not_modeled", set())     # [robot_program] not_modeled: on purpose, not "extra"
    for label, ident, bus in sorted(made, key=lambda c: (c[0], c[1], _bus_order(c[2]))):
        if (label, ident, bus) not in bound_can and not is_left_out(left_out, label, ident, bus):
            device = _ident(label, ident, bus, several)
            if (label, ident) in kept and bus is not None:    # a bus-less binding kept the one on another bus
                slot, on = kept[label, ident]
                note = i18n.t("the robot code made {device}, but nothing in the config uses it: {slot}'s ID names no "
                              "bus, and Scrimmage kept the one on {kept} for it (add {suffix} to {slot}'s ID to use "
                              "this one)", device=device, slot=slot, kept=bus_label(on), suffix=bus_suffix(bus))
            else:
                note = i18n.t("the robot code made {device}, but nothing in the config uses it", device=device)
            rows.append(DeviceRow(None, label, None, device, "extra", [], note,
                                  made_id=_config_id(label, ident, bus, several)))
    for key in sorted(d for d in hal.devices if _navx_other(d) is not None):    # a USB or serial NavX3
        device = _navx_other(key)
        if key not in bound_keys and not is_left_out(left_out, NAVX_KIND, device.partition(":")[2], None):
            rows.append(DeviceRow(None, NAVX_KIND, None, device, "extra", [],
                                  i18n.t("the robot code made {device}, but nothing in the config uses it",
                                         device=device), made_id=device))
    for typ, name in sorted(d for d in hal.devices if d[0] in SCRIMMAGE_TYPES):
        if (typ, name) not in bound_keys and (typ, name, None) not in left_out:
            rows.append(DeviceRow(None, _scrimmage_kind(typ), None, f"{typ}:{name}", "extra", [],
                                  i18n.t("the robot code made {device}, but nothing in the config uses it",
                                         device=f"{typ}:{name}"), made_id=f"{typ}:{name}"))
    return rows


def _plain_kind(b, what: str) -> str:
    return {"PWM": "PWM motor", "CANMotor": "CAN motor", "CANEncoder": "CAN encoder", "Encoder": "encoder",
            }.get(getattr(b, "kind", ""), what)


def _scrimmage_kind(typ: str) -> str:
    return "Scrimmage " + typ.removeprefix("Scrimmage").lower()


def _can_row(slot, can, key, hal, made, bound_can, robot_time, several) -> DeviceRow:
    label, ident, bus = can
    resolved = hal.resolve(*key)
    if resolved is not None:
        on = bus if bus is not None else split_bus(resolved)[1]
        want = _ident(label, ident, on, several)
        # a binding without a bus, of a device also made on other buses: kept the one it found first (the bridge warns)
        others = sorted({b for lb, i, b in made if (lb, i) == (label, ident) and b not in (None, on)}, key=_bus_order)
        if bus is None and on is not None and others:
            note = i18n.t("{slot}: {device} is there, but the robot code made one on {others} too: Scrimmage kept the "
                          "one it found first; add {suffix} to {slot}'s ID so Scrimmage knows which", slot=slot,
                          device=want, others=buses_said(others), suffix=bus_suffix(on))
        else:
            note = i18n.t("{slot}: {device} is there", slot=slot, device=want)
        return DeviceRow(slot, label, want, want, "ok", [], note,
                         made_id=_config_id(label, ident, on, several or bus is not None))
    want = _ident(label, ident, bus, several)
    # the same kind and id: on the binding's bus (any, for a binding without one), and on another bus
    here = sorted((b for lb, i, b in made if (lb, i) == (label, ident) and (bus is None or b == bus)), key=_bus_order)
    elsewhere = sorted(b for lb, i, b in made if (lb, i) == (label, ident) and b is not None and bus not in (None, b))
    if bus is None and len(buses := [b for b in here if b is not None]) >= 2:
        return DeviceRow(slot, label, want, None, "missing", [_ident(label, ident, b, True) for b in buses],
                         i18n.t("{slot} expects {device}, but the robot code made one on {buses}: add {suffixes} to "
                                "it in the config so Scrimmage knows which", slot=slot, device=want,
                                buses=buses_said(buses), suffixes=suffixes_said(buses)),
                         suggest_ids=[_config_id(label, ident, b, True) for b in buses])
    if not here and elsewhere:
        want, other = _ident(label, ident, bus, True), _ident(label, ident, elsewhere[0], True)
        other_id = _config_id(label, ident, elsewhere[0], True)
        return DeviceRow(slot, label, want, other, "missing", [other],
                         i18n.t("{slot} expects {device}, but the robot code made it on {other}: use {suffix} in "
                                "{slot}'s ID", slot=slot, device=want, other=bus_label(elsewhere[0]),
                                suffix=bus_suffix(elsewhere[0])), made_id=other_id, suggest_ids=[other_id])
    if here and label in REV_LABEL.values() and rev_unhelped(hal, [key]):
        return DeviceRow(slot, label, want, None, "missing", [],
                         i18n.t("{slot} expects {device}: the robot code made it, but scrimmage's REV helper is not "
                                "driving it, so it runs with no physics (the scrimmage add-on for REV motor "
                                "controllers may not be loaded in the robot program)", slot=slot, device=want))
    if here:   # same device under another name
        return DeviceRow(slot, label, want, want, "missing", [],
                         i18n.t("{slot} expects {device}, but the robot code made it under a different device name: "
                                "the robot file needs to use the name the robot code gave it", slot=slot, device=want),
                         made_id=_config_id(label, ident, bus, several))
    if robot_time < MISSING_AFTER - 1e-6:
        return DeviceRow(slot, label, want, None, "waiting", [],
                         i18n.t("{slot} expects {device}; the robot code has not made it yet", slot=slot, device=want))

    def unbound(c: Can) -> bool:    # made on the binding's bus (any, for one without a bus), and nothing binds it
        return (bus is None or c[2] == bus) and c not in bound_can

    others = sorted(((lb, b) for (lb, i, b) in made if i == ident and lb != label and unbound((lb, i, b))),
                    key=lambda o: (o[0], _bus_order(o[1])))
    if others:
        other = _ident(others[0][0], ident, others[0][1], several)
        return DeviceRow(slot, label, want, other, "other_type", [],
                         i18n.t("{slot} expects {device}, but the robot code made {other} with that ID: check the "
                                "device type of {slot} in the part inspector", slot=slot, device=want, other=other),
                         made_id=_config_id(others[0][0], ident, others[0][1], several or bus is not None))
    near = sorted((abs(i - ident), i, _bus_order(b), b) for (lb, i, b) in made if lb == label and unbound((lb, i, b)))
    suggest = [_ident(label, i, b, several) for _, i, _, b in near]
    # a slot whose ID names its bus is offered only devices on it: written with it, so the bus isn't lost
    suggest_ids = [_config_id(label, i, b, several or bus is not None) for _, i, _, b in near]
    if suggest:
        note = i18n.t("{slot} expects {device}, but the robot code made no {device}; it made {made}, which nothing "
                      "uses", slot=slot, device=want, made=_join(suggest))
    elif not any(lb == label for lb, _, _ in made):
        note = i18n.t("{slot} expects {device}, but the robot code made no {device}; it made no {kind} at all",
                      slot=slot, device=want, kind=label)
    else:
        note = i18n.t("{slot} expects {device}, but the robot code made no {device}", slot=slot, device=want)
    return DeviceRow(slot, label, want, None, "missing", suggest, note, suggest_ids=suggest_ids)


def _scrimmage_row(slot, key, hal, bound_keys, robot_time) -> DeviceRow:
    typ, name = key
    want, kind = f"{typ}:{name}", _scrimmage_kind(typ)
    if key in hal.devices:
        return DeviceRow(slot, kind, want, want, "ok", [], i18n.t("{slot}: {device} is there", slot=slot, device=want),
                         made_id=want)
    if robot_time < MISSING_AFTER - 1e-6:
        return DeviceRow(slot, kind, want, None, "waiting", [],
                         i18n.t("{slot} expects {device}; the robot code has not made it yet", slot=slot, device=want))
    suggest = sorted(f"{t}:{d}" for t, d in hal.devices if t == typ and (t, d) not in bound_keys)
    if suggest:
        note = i18n.t("{slot} expects {device}, but the robot code never made it (the fast simulation devices); it "
                      "made {made}, which nothing uses", slot=slot, device=want, made=_join(suggest))
    else:
        note = i18n.t("{slot} expects {device}, but the robot code never made it (the fast simulation devices)",
                      slot=slot, device=want)
    return DeviceRow(slot, kind, want, None, "missing", suggest, note, suggest_ids=list(suggest))


def _navx_row(slot, key, hal, bound_keys, robot_time) -> DeviceRow:
    """A USB or serial NavX3's row: it has no CAN id, so it is there under its own name or not at all."""
    want = _navx_other(key)
    if key in hal.devices:
        return DeviceRow(slot, NAVX_KIND, want, want, "ok", [], i18n.t("{slot}: {device} is there", slot=slot,
                                                                      device=want), made_id=want)
    if robot_time < MISSING_AFTER - 1e-6:
        return DeviceRow(slot, NAVX_KIND, want, None, "waiting", [],
                         i18n.t("{slot} expects {device}; the robot code has not made it yet", slot=slot, device=want))
    suggest = sorted(other for d in hal.devices if d not in bound_keys and (other := _navx_other(d)) is not None)
    if suggest:
        note = i18n.t("{slot} expects {device}, but the robot code made no {device}; it made {made}, which nothing "
                      "uses", slot=slot, device=want, made=_join(suggest))
    else:
        note = i18n.t("{slot} expects {device}, but the robot code made no {device}", slot=slot, device=want)
    return DeviceRow(slot, NAVX_KIND, want, None, "missing", suggest, note, suggest_ids=list(suggest))


def _join(names: list[str], most: int = 3) -> str:
    if len(names) <= most:
        return ", ".join(names)
    return i18n.t("{names} and {count} more", names=", ".join(names[:most]), count=len(names) - most)


def device_notes(rows: list[DeviceRow], final: bool = False) -> list[str]:
    """Plain lines about what is wrong (nothing for devices that match or aren't checked). An extra device that a
    missing one already names is not repeated. `final`: the run is over, so a device still "waiting" was never made
    in time and is reported. When the code made none of the expected devices, one line says so."""
    named = {s for r in rows for s in r.suggest}
    checked = [r for r in rows if r.expected is not None]
    if checked and all(r.status == "missing" and not r.suggest for r in checked) \
            and not any(r.status in ("extra", "other_type") for r in rows):
        names = _join([r.expected for r in checked], most=6)
        return [i18n.t("the robot code made none of the devices the robot file expects ({devices})", devices=names)]
    out = []
    for r in rows:
        if r.status == "waiting" and final:
            out.append(i18n.t("{slot}'s {device} wasn't made yet when the run ended", slot=r.slot, device=r.expected))
        elif r.status in ("missing", "other_type"):
            out.append(r.note)
        elif r.status == "extra" and r.made not in named:
            out.append(r.note)
    return out
