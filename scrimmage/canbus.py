"""CAN bus names. A bus is a lower-case string: a WPILib 2027 CANPort ("can_s1"), a Phoenix bus by another name
("canivore"), or "" for Phoenix's default bus (`CANBus()`); None means no bus was said."""

from __future__ import annotations

import re

from . import i18n

# WPILib 2027's CANPort values: REVLib puts the number in its SimDevice names.
PORTS: dict[str, int] = {**{f"can_s{n}": n for n in range(5)}, **{f"can_d{n}": 5 + n for n in range(20)}}
_PORT_NAMES = {value: name for name, value in PORTS.items()}

# Phoenix 6 2027 puts the CAN bus in each SimDevice name: "Talon FX (v6)[can_s0][1]", "CANcoder (v6)[can_s1][2]",
# "Talon FX (v6)[can_s0][1]/Rotor Sensor". HalState keys them with it (lower case), so one kind and id on two buses are
# two devices, and resolves a bus-less name ("Talon FX (v6)[1]", what 2026 named them and `ctre = "TalonFX:1"` binds).
PHOENIX_BUS = re.compile(r"(?<=\(v6\))\[[^\[\]]*\](?=\[\d+\])")
_PHOENIX_NO_BUS = re.compile(r"(?<=\(v6\))(?=\[\d+\])")
# A SPARK's name, scrimmage's helper's ("SparkMax[3]") or REVLib's own ("SPARK MAX [3]"); with a bus, "[<port>,3]".
_REV = r"^(?:SparkMax|SparkFlex|SPARK MAX |SPARK Flex )\["
_REV_BUS = re.compile(_REV + r"(?P<port>\d+,)(?=\d+\])")
_REV_NO_BUS = re.compile(_REV + r"(?=\d+\])")
# A CAN device's name without its bus, as a config writes it: "Talon FX (v6)[1]" -> TalonFX:1, "SPARK MAX [3]" -> SparkMax:3
_PHOENIX_SHORT = re.compile(r"(?P<kind>[^\[\]/]+?) \(v6\)\[(?P<id>\d+)\]")
_REV_SHORT = re.compile(r"(?P<kind>SparkMax|SparkFlex|SPARK MAX |SPARK Flex )\[(?P<id>\d+)\]")
# Studica's NavX3 (robotpy-navx 2027): "NavX3[<port>:<id>]" (the CANPort's number), but "NavX3[<id>]" on CAN_S0, its
# constructor's default bus. HalState keeps that one as "NavX3[0:<id>]" (navx_canonical), on can_s0 as Phoenix 6 and
# REVLib 2027 name their CAN_S0 devices; USB and serial NavX3s ("NavX3[USB port 1]", "NavX3[/dev/ttyACM0]") have no bus.
_NAVX_BUS = re.compile(r"^NavX3\[(?P<port>\d+):(?=\d+\]$)")
_NAVX_NO_BUS = re.compile(r"^NavX3\[(?=\d+\]$)")
_NAVX_SHORT = re.compile(r"NavX3\[(?P<id>\d+)\]")
# halsim_ws_client splits a SimDevice name at its first colon into the message's type and device: "NavX3[1:7]" comes
# as type "NavX3[1", device "7]"
_NAVX_SPLIT_TYPE = re.compile(r"NavX3\[\d+")
_NAVX_SPLIT_DEVICE = re.compile(r"\d+\]")
# ... and a serial device's path with a colon in it (/dev/serial/by-path/pci-0000:00:14.0-usb-0:1:1.0) at the first
_NAVX_SPLIT_PATH = re.compile(r"NavX3\[/[^\]]*")
_REV_KIND = {"SparkMax": "SparkMax", "SparkFlex": "SparkFlex", "SPARK MAX ": "SparkMax", "SPARK Flex ": "SparkFlex"}
_BUS_NAME = re.compile(r"[A-Za-z0-9_-]+")
# Looks like a CANPort but isn't one (can_s5, can_d20, can_s01): refused for Phoenix kinds too, as a likely typo that
# would otherwise be taken as a CANivore's name and leave the device unbound.
_PORT_LIKE = re.compile(r"can_[sd]\d+")


def parse_bus(text: str, *, phoenix: bool) -> str:
    """The bus a person wrote after `@`. REV kinds (`phoenix=False`) take only CANPort names, as REVLib does; Phoenix
    kinds also take "default" and any other bus name (a CANivore's), but not one shaped like a port that isn't one
    ("can_s5"). ValueError for anything else."""
    name = text.strip().lower()
    if name in PORTS:
        return name
    # A bare number is refused: it could be an S port or a D port.
    if phoenix and _BUS_NAME.fullmatch(name) and not name.isdigit() and not _PORT_LIKE.fullmatch(name):
        return "" if name == "default" else name
    ports = i18n.t("{s_first} to {s_last}, or {d_first} to {d_last}", s_first="CAN_S0", s_last="CAN_S4",
                   d_first="CAN_D0", d_last="CAN_D19")
    written = f'"@{text.strip()}"'
    if not phoenix or _PORT_LIKE.fullmatch(name):
        raise ValueError(i18n.t("{bus_setting} isn't a CAN port: use {ports}", bus_setting=written, ports=ports))
    raise ValueError(i18n.t("{bus_setting} isn't a CAN bus: use {ports}, {default_setting} for Phoenix's default bus, "
                            "or a CANivore's name (letters, digits, _ and -)", bus_setting=written, ports=ports,
                            default_setting="@default"))


def lasercan_bus_error(device: str, bus_text: str) -> ValueError:
    """A LaserCAN given a bus (`device` as written): Grapple has no 2027 release, so no LaserCAN knows its bus yet."""
    return ValueError(i18n.t("{device}: LaserCAN takes no bus yet (Grapple has no 2027 release); leave out {suffix}",
                             device=device, suffix="@" + bus_text))


def split_spec(spec: str) -> tuple[str, str, str | None]:
    """"TalonFX:1@CAN_S1" -> ("TalonFX", "1", "CAN_S1"): the bus as written (parse_bus reads it), None without `@`."""
    device, at, bus = spec.partition("@")
    kind, _, ident = device.partition(":")
    return kind.strip(), ident.strip(), bus.strip() if at else None


def split_bus(device: str) -> tuple[str, str | None]:
    """A SimDevice name -> (the name without its bus, the bus); (`device`, None) if it names no bus."""
    if m := PHOENIX_BUS.search(device):
        return device[:m.start()] + device[m.end():], m[0][1:-1].lower()
    if (m := _REV_BUS.match(device)) and (bus := _PORT_NAMES.get(int(m["port"][:-1]))) is not None:
        return device[:m.start("port")] + device[m.end("port"):], bus
    if (m := _NAVX_BUS.match(device)) and (bus := _PORT_NAMES.get(int(m["port"]))) is not None:
        return device[:m.start("port")] + device[m.end():], bus
    return device, None


def with_bus(device: str, bus: str | None) -> str:
    """split_bus() backwards: the name of the bus-less `device` on `bus`. A SPARK takes only a CANPort (as REVLib
    does): another bus raises parse_bus()'s ValueError."""
    if bus is None:
        return device
    if m := _PHOENIX_NO_BUS.search(device):
        return f"{device[:m.start()]}[{bus}]{device[m.start():]}"
    if m := _REV_NO_BUS.match(device):
        return f"{device[:m.end()]}{PORTS[parse_bus(bus, phoenix=False)]},{device[m.end():]}"
    if m := _NAVX_NO_BUS.match(device):     # a NavX3 takes only a CANPort, as StudicaLib does
        return f"{device[:m.end()]}{PORTS[parse_bus(bus, phoenix=False)]}:{device[m.end():]}"
    return device


def navx_canonical(typ: str, device: str) -> tuple[str, str, str]:
    """A message's (type, device) -> (type, the name the robot program gave, the name HalState keeps) for a NavX3:
    halsim_ws_client's split name joined back (("NavX3[1", "7]") -> "NavX3[1:7]", type "SimDevice"), and one on
    CAN_S0, named without its port, kept on can_s0 ("NavX3[3]" -> "NavX3[0:3]"). Anything else as given."""
    if (_NAVX_SPLIT_TYPE.fullmatch(typ) and _NAVX_SPLIT_DEVICE.fullmatch(device)) \
            or (_NAVX_SPLIT_PATH.fullmatch(typ) and device.endswith("]")):
        typ, device = "SimDevice", f"{typ}:{device}"
    if typ == "SimDevice" and _NAVX_NO_BUS.match(device):
        return typ, device, with_bus(device, "can_s0")
    return typ, device, device


def wire_message(typ: str, device: str) -> tuple[str, str]:
    """The (type, device) a message to SimDevice `device` goes out as: split at its first colon, as halsim_ws_client
    splits the names it relays ("NavX3[1:7]" -> ("NavX3[1", "7]")). A SimDevice with a colon in its name never comes
    as type "SimDevice", so this changes nothing else."""
    if typ == "SimDevice" and ":" in device:
        head, _, tail = device.partition(":")
        return head, tail
    return typ, device


def bus_label(bus: str) -> str:
    """A bus as messages name it."""
    if not bus:
        return i18n.t("the default bus ({code})", code="CANBus()")
    return bus.upper() if bus in PORTS else bus


def bus_suffix(bus: str) -> str:
    """What a person writes after an ID to name `bus`."""
    if not bus:
        return "@default"
    return "@" + (bus.upper() if bus in PORTS else bus)


def typed_suffix(bus: str, text: str) -> str:
    """bus_suffix(), but a CANivore's name as the person wrote it (`text`, what parse_bus read `bus` from): the editor
    keeps their spelling, and Phoenix matches bus names ignoring case."""
    return bus_suffix(bus) if bus in PORTS or not bus else "@" + text.strip()


def buses_said(buses: list[str]) -> str:
    """Buses in a sentence: "CAN_S1 and CAN_S2"."""
    words = [bus_label(b) for b in buses]
    return words[0] if len(words) == 1 else i18n.t("{names} and {last}", names=", ".join(words[:-1]), last=words[-1])


def suffixes_said(buses: list[str]) -> str:
    """The suffixes that would name each of `buses`, to choose from: "@CAN_S1 or @CAN_S2"."""
    words = [bus_suffix(b) for b in buses]
    return words[0] if len(words) == 1 else i18n.t("{names} or {last}", names=", ".join(words[:-1]), last=words[-1])


def on_bus(text: str, bus: str | None, shown: bool = True) -> str:
    """`text` naming a device, with "on <bus>" after it when `shown` (HalState.shows_buses) and it has a bus."""
    return i18n.t("{device} on {bus}", device=text, bus=bus_label(bus)) if shown and bus is not None else text


def short_name(device: str) -> str | None:
    """A CAN device's name (bus or not, sub-device or not) as a config writes it: "TalonFX:1" for "Talon FX (v6)[1]",
    "SparkMax:3" for "SparkMax[2,3]" or "SPARK MAX [3]"; None for any other device."""
    name = split_bus(device)[0].split("/", 1)[0]
    if m := _PHOENIX_SHORT.fullmatch(name):
        return f"{m['kind'].replace(' ', '')}:{m['id']}"
    if m := _REV_SHORT.fullmatch(name):
        return f"{_REV_KIND[m['kind']]}:{m['id']}"
    if m := _NAVX_SHORT.fullmatch(name):
        return f"NavX3:{m['id']}"
    return None


def wrong_bus_message(device: str, other: str) -> str:
    """A binding with a bus (`device`, its key's name) whose device the robot program made on bus `other` instead."""
    name, bus = split_bus(device)
    return i18n.t("config expects {device} on {bus}, but the robot program made it on {other}: use {suffix} in that "
                  "binding", device=short_name(name) or name, bus=bus_label(bus), other=bus_label(other),
                  suffix=bus_suffix(other))
