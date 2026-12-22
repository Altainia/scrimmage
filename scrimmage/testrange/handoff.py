"""Bench ideas at the ends of the counted ball path: `[shooter] intake_part` and `launcher_part`.

An `intake_part` idea hands the balls it carries to the hopper at its first outlet; a `launcher_part` idea takes them
from the last stage at its inlets (one per lane, in the Bench's inlet order) and its first outlet is where a ball
counts as launched. This module parses the two keys into their ports (the boxes and points, in the idea's frame); the
hand-offs themselves are in ballpath.py."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .. import i18n


@dataclass(frozen=True)
class OutletPort:
    """Where an intake idea hands a ball to the path: its first outlet."""
    part: str                               # the idea's part
    body: str                               # "<part>.frame", the body the box rides on
    outlet: str                             # the outlet's name
    lo: tuple[float, float, float]          # the box's corners in the frame's coordinates
    hi: tuple[float, float, float]


@dataclass(frozen=True)
class InletPorts:
    """Where the path hands a ball to a launcher idea: its inlets, one per lane."""
    part: str
    body: str                               # "<part>.frame"
    outlet: str                             # its first outlet, the exit record
    centers: tuple[tuple[float, float, float], ...]      # each inlet's center in the frame's coordinates
    directions: tuple[tuple[float, float, float], ...]   # each inlet's unit velocity, or zeros


def _err(msg: str) -> ValueError:
    return ValueError(f"[shooter] {msg}")


def _idea(key: str, name, by_name: dict):
    """The Bench idea instance a key names, or a ValueError naming the key."""
    if not isinstance(name, str) or name not in by_name:
        raise _err(i18n.t("{key}: no such part {name}; parts: {parts}", key=key, name=repr(name),
                          parts=', '.join(by_name)))
    inst = by_name[name]
    if getattr(inst.part, "idea", None) is None or getattr(inst.part, "idea_parts", None) is None:
        raise _err(i18n.t("{key}: part {name} is a {source} part; it must be a Bench idea part",
                          key=key, name=repr(name), source=inst.source))
    return inst


def _first_outlet(key: str, inst):
    boxes = inst.part.idea_parts.outlet_boxes
    if not boxes:
        raise _err(i18n.t("{key}: the idea {name} has no outlet; add an {outlet_table} to it, the point where a "
                          "ball leaves it", key=key, name=repr(inst.name), outlet_table="[[outlet]]"))
    name = next(iter(boxes))
    return name, boxes[name]


def outlet_port(sec: dict, by_name: dict) -> OutletPort | None:
    """`intake_part`: the idea whose first outlet hands balls to the hopper, or None when the key is left out."""
    if "intake_part" not in sec:
        return None
    inst = _idea("intake_part", sec["intake_part"], by_name)
    name, (lo, hi) = _first_outlet("intake_part", inst)
    return OutletPort(part=inst.name, body=f"{inst.name}.frame", outlet=name,
                      lo=tuple(float(x) for x in lo), hi=tuple(float(x) for x in hi))


def inlet_ports(sec: dict, by_name: dict, n_lanes: int) -> InletPorts | None:
    """`launcher_part`: the idea whose inlets take the balls (one per lane) and whose first outlet is the exit, or
    None when the key is left out."""
    if "launcher_part" not in sec:
        return None
    inst = _idea("launcher_part", sec["launcher_part"], by_name)
    outlet, _ = _first_outlet("launcher_part", inst)
    inlets = inst.part.idea.inlets
    if len(inlets) != n_lanes:
        raise _err(i18n.t("lanes: lane count {lanes} isn't the idea {name}'s inlet count {inlets}; give lanes one "
                          "position for each inlet", lanes=n_lanes, name=repr(inst.name), inlets=len(inlets)))
    centers, directions = [], []
    for inlet in inlets:
        centers.append(tuple(float(x) for x in inlet.center))
        v = [float(x) for x in inlet.velocity]
        speed = math.sqrt(sum(x * x for x in v))
        directions.append((0.0, 0.0, 0.0) if speed < 1e-12 else tuple(x / speed for x in v))
    return InletPorts(part=inst.name, body=f"{inst.name}.frame", outlet=outlet, centers=tuple(centers),
                      directions=tuple(directions))
