"""Bench ideas at the ends of the counted ball path: `[shooter] intake_part` and `launcher_part`.

An `intake_part` idea hands the balls it carries to the hopper at its first outlet; a `launcher_part` idea takes them
from the last stage at its inlets (one per lane, in the Bench's inlet order) and its first outlet is where a ball
counts as launched. This module parses the two keys into their ports (the boxes and points, in the idea's frame) and
holds the launcher idea's feed (IdeaLauncherFeed); the intake hand-off itself is in ballpath.py."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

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


def _err(msg: str, where: str | None = None) -> ValueError:
    """A [shooter] refusal; `where` the Robot tab's field it is about ("lanes"), else none (the status line)."""
    e = ValueError(f"[shooter] {msg}")
    if where is not None:
        e.fields = (("[shooter]", where),)
    return e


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
                          "position for each inlet", lanes=n_lanes, name=repr(inst.name), inlets=len(inlets)),
                   "lanes")
    centers, directions = [], []
    for inlet in inlets:
        centers.append(tuple(float(x) for x in inlet.center))
        v = [float(x) for x in inlet.velocity]
        speed = math.sqrt(sum(x * x for x in v))
        directions.append((0.0, 0.0, 0.0) if speed < 1e-12 else tuple(x / speed for x in v))
    return InletPorts(part=inst.name, body=f"{inst.name}.frame", outlet=outlet, centers=tuple(centers),
                      directions=tuple(directions))


class IdeaLauncherFeed:
    """The last stage's hand-off to a launcher idea: lane k's ball enters at the idea's inlet k (its center, at the
    last stage's surface speed along the inlet's direction, plus the frame's own motion there), in play, once no
    in-play ball's center is within one ball diameter of that inlet. BallPath reaches it as it reaches a launcher
    model (`busy_lanes`, `positions`), and calls `place` in place of the model's `feed`. `handed` is the balls
    handed to the idea and not yet launched: only those launch at its first outlet (RangeRuntime._idea_launch), not a
    ball that bounced in from the field."""

    def __init__(self, port: InletPorts, model, data, balls, lanes: tuple[float, ...]):
        self.port, self.model, self.data, self.balls = port, model, data, balls
        self.lanes = tuple(lanes)
        self.frame = model.body(port.body).id
        self.centers = [np.asarray(c, float) for c in port.centers]
        self.directions = [np.asarray(u, float) for u in port.directions]
        self.handed: set[int] = set()

    def reset(self) -> None:
        """No ball handed off yet (BallPath.reset)."""
        self.handed = set()

    def _inlets_world(self):
        d = self.data
        rot = d.xmat[self.frame].reshape(3, 3)
        return [d.xpos[self.frame] + rot @ c for c in self.centers]

    def busy_lanes(self, d: float) -> set[float]:
        """The lane positions whose inlet has an in-play ball's center within `d`."""
        b = self.balls
        play = np.flatnonzero(b.field)
        if not len(play):
            return set()
        pos = b._qpos[play, :3]
        return {self.lanes[k] for k, at in enumerate(self._inlets_world())
                if np.min(np.linalg.norm(pos - at, axis=1)) < d}

    def place(self, i: int, lane: int, speed: float) -> None:
        """Ball i into play at lane `lane`'s inlet, moving at `speed` along its direction (turned with the frame)."""
        from .build import BALL_BITS
        from .ideas import inlet_release
        pos, vel = inlet_release(self.model, self.data, self.frame, self.centers[lane],
                                 speed * self.directions[lane])
        self.balls.place(i, pos, vel, np.zeros(3), BALL_BITS)
        self.handed.add(i)

    def positions(self) -> list:
        """No ball is inside a launcher model: always []."""
        return []
