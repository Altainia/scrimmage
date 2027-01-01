"""Field sources and sinks: `[[source]]` keeps balls coming, `[[sink]]` takes balls out of play, so they can come back.

    [[source]]                 # keeps balls coming
    name = "practice"
    at = "floor"               # "floor" (default): balls lie in the area | "robot": the robot holds them
    center = [3.0, 4.0]        # floor only: the area's center on the field, m (a range file's frame; a config's or a
                               # scenario's [[range.source]] is in WPILib 2027's field frame)
    size = [1.0, 1.0]          # floor only: its length along x and y, m (default [1.0, 1.0])
    keep = 6                   # how many it keeps there: in the area, or held by the robot (1..MAX_KEEP; default 6)
    interval = 0.5             # seconds between two balls it makes (>= MIN_INTERVAL; default 0.5)
    kind = "fuel"              # optional: the piece kind (default the range's)

    [[sink]]                   # takes balls out of play, for the sources
    name = "return"
    center = [1.0, 1.0]
    size = [1.0, 1.0]          # default [1.0, 1.0]
    height = 0.3               # a ball whose center is below this, m, inside the area, is taken (default 0.3)

A range file has them next to `[[station]]`; a robot config or scenario adds its own as `[[range.source]]` and
`[[range.sink]]` (`with_zones`), so a team can practice on a built-in field without copying it. Names are unique among
the sources, and among the sinks, the file's and the config's together. At most one source is `at = "robot"`; it has
no area. Whether the robot can hold its `keep` (a counted ball path) is checked where the robot is known. A sink that
overlaps a floor source is a warning (the balls made there are taken at once), not an error.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

import mujoco
import numpy as np

from .. import i18n
from .balls import LEFT_PLAY, BallState
from .spec import FIELD_LENGTH, FIELD_WIDTH, RangeError, _Reader, kind_named

if TYPE_CHECKING:
    from .ballpath import BallPath
    from .balls import Balls
    from .build import RangeLayout
    from .pieces import PieceKind
    from .spec import Range

AT = ("floor", "robot")
DEFAULT_SIZE = (1.0, 1.0)   # m: an area's length along x and y (my call: about a robot's footprint and a bit more)
DEFAULT_KEEP = 6            # balls a source keeps (my call: an intake practice's handful)
MAX_KEEP = 50               # a source's keep at most (each is a parked ball in the model from the start)
DEFAULT_INTERVAL = 0.5      # s between two balls a source makes (my call: a quick human player)
MIN_INTERVAL = 0.05         # s: a source's interval at least
DEFAULT_HEIGHT = 0.3        # m: a sink takes a ball whose center is below this (my call: a ball on the carpet or
                            # bouncing low, not one flying over)
SOURCE_TAPE = (0.1, 0.7, 0.2)   # a source's tape: colors.py's green
SINK_TAPE = (0.9, 0.1, 0.1)     # a sink's: colors.py's red
TRIES = 8                   # random spots a floor source tries for a ball, each interval
GAP = 0.001                 # m: a made piece is at least this far from every other solid but the carpet (estimate:
                            # clear of contact, so it isn't pushed out on its first step)
EPS = 1e-6                  # s: a ball due within this of now is due now (the step clock's rounding)
_SOURCE = ("name", "at", "center", "size", "keep", "interval", "kind")
_SINK = ("name", "center", "size", "height")


@dataclass(frozen=True)
class Source:
    name: str
    at: str                                     # "floor" or "robot"
    center: tuple[float, float] | None          # the area's center on the field, m; None at the robot
    size: tuple[float, float] | None            # its length along x and y, m; None at the robot
    keep: int = DEFAULT_KEEP
    interval: float = DEFAULT_INTERVAL
    kind: str | None = None                     # the kind it makes; None: the range's default kind
    # how messages name it: its table, number and name ("[[range.source]] #1 'practice'")
    where: str = field(default="", compare=False, repr=False)
    table: str = field(default="[[source]]", compare=False, repr=False)   # the table as written: [[range.source]] too


@dataclass(frozen=True)
class Sink:
    name: str
    center: tuple[float, float]
    size: tuple[float, float] = DEFAULT_SIZE
    height: float = DEFAULT_HEIGHT
    table: str = field(default="[[sink]]", compare=False, repr=False)     # the table as written: [[range.sink]] too


def _area(r: _Reader, size: tuple[float, float], field_frame: bool = False
          ) -> tuple[tuple[float, float], tuple[float, float]]:
    """The table's center (in the world's frame) and size, the area inside a field of `size`. A range file's center is
    in its own frame, the world's (the 2026 corner frame); a config's or a scenario's (`field_frame`) is in WPILib
    2027's field frame, as every position a person writes there is (README, field coordinates)."""
    center = r.nums("center", 2, finite=True)
    across = r.nums("size", 2, DEFAULT_SIZE, positive=True, finite=True)
    (x, y), (dx, dy), (length, width) = center, across, size
    x0, x1, y0, y1 = x - dx / 2, x + dx / 2, y - dy / 2, y + dy / 2
    if field_frame:
        lo_x, hi_x, lo_y, hi_y = -length / 2, length / 2, -width / 2, width / 2
    else:
        lo_x, hi_x, lo_y, hi_y = 0.0, length, 0.0, width
    if x0 < lo_x or y0 < lo_y or x1 > hi_x or y1 > hi_y:
        if field_frame:
            raise r.err(i18n.t("area ({x0}..{x1} x {y0}..{y1} m) must lie inside the field "
                               "({lo_x}..{hi_x} x {lo_y}..{hi_y} m from its center)", x0=f"{x0:.4g}",
                               x1=f"{x1:.4g}", y0=f"{y0:.4g}", y1=f"{y1:.4g}", lo_x=f"{lo_x:g}", hi_x=f"{hi_x:g}",
                               lo_y=f"{lo_y:g}", hi_y=f"{hi_y:g}"))
        raise r.err(i18n.t("area ({x0}..{x1} x {y0}..{y1} m) must lie inside the field "
                           "(0..{field_length} x 0..{field_width} m)", x0=f"{x0:.4g}", x1=f"{x1:.4g}",
                           y0=f"{y0:.4g}", y1=f"{y1:.4g}", field_length=f"{length:g}", field_width=f"{width:g}"))
    if field_frame:
        from .. import fieldframe

        center = fieldframe.point_to_world(x, y, size)
    return center, across


def _tables(path, tables, key: str, table: str) -> list:
    if not isinstance(tables, list):
        raise RangeError(i18n.t("{path}: {key} must be an array of tables ({table})", path=path, key=key,
                                table=table))
    return tables


def parse_sources(path, tables, kinds: dict[str, PieceKind], default_kind: str,
                  size: tuple[float, float] = (FIELD_LENGTH, FIELD_WIDTH), *, table: str = "[[source]]",
                  taken: tuple[Source, ...] = (), field_frame: bool = False) -> tuple[Source, ...]:
    """Read the `[[source]]` tables (`table`: how they are named in messages) on a field of `size` with the pieces
    `kinds`. `taken` are sources already read (the range file's, for a config's), whose names a source may not repeat
    and of which at most one, with these, is at the robot. `field_frame`: centers in WPILib 2027's field frame (a
    config's or a scenario's), not the range file's (_area)."""
    out: list[Source] = []
    for i, t in enumerate(_tables(path, tables, "source", table)):
        r = _Reader(path, f"{table} #{i + 1}", t, _SOURCE)
        name = r.text("name")
        if not name:
            raise r.err(i18n.t("name must not be empty"))
        r.where = f"{table} #{i + 1} '{name}'"
        if any(s.name == name for s in (*taken, *out)):
            raise r.err(i18n.t("shares its name with another source; source names must be unique"))
        at = r.text("at") if r.has("at") else "floor"
        if at not in AT:
            raise r.err(i18n.t("at must be {floor} or {robot}, not {at}", floor=repr(AT[0]), robot=repr(AT[1]),
                               at=repr(at)))
        kind = r.text("kind") if r.has("kind") else None
        kind_named(path, r.where, kind if kind is not None else default_kind, kinds)
        keep = r.whole("keep") if r.has("keep") else DEFAULT_KEEP
        if not 1 <= keep <= MAX_KEEP:
            raise r.err(i18n.t("keep must be from 1 to {most} balls, not {keep}", most=MAX_KEEP, keep=keep))
        interval = r.num("interval", DEFAULT_INTERVAL, finite=True)
        if not interval >= MIN_INTERVAL:
            raise r.err(i18n.t("interval must be at least {least} s, not {interval}", least=MIN_INTERVAL,
                               interval=repr(interval)))
        if at == "robot":
            for key in ("center", "size"):
                if r.has(key):
                    raise r.err(i18n.t("has {key}, but {at_robot} has no area: the robot holds its balls; leave "
                                       "{key} out", key=key, at_robot='at = "robot"'))
            other = next((s for s in (*taken, *out) if s.at == "robot"), None)
            if other is not None:
                raise r.err(i18n.t("is {at_robot}; only one source may be at the robot, and source '{other}' "
                                   "already is",
                                   at_robot='at = "robot"', other=other.name))
            center = across = None
        else:
            center, across = _area(r, size, field_frame)
        out.append(Source(name=name, at=at, center=center, size=across, keep=keep, interval=interval, kind=kind,
                          where=r.where, table=table))
    return tuple(out)


def parse_sinks(path, tables, size: tuple[float, float] = (FIELD_LENGTH, FIELD_WIDTH), *, table: str = "[[sink]]",
                taken: tuple[Sink, ...] = (), field_frame: bool = False) -> tuple[Sink, ...]:
    """Read the `[[sink]]` tables (`table`: how they are named in messages) on a field of `size`. `taken` are sinks
    already read, whose names a sink may not repeat. `field_frame`: as parse_sources'."""
    out: list[Sink] = []
    for i, t in enumerate(_tables(path, tables, "sink", table)):
        r = _Reader(path, f"{table} #{i + 1}", t, _SINK)
        name = r.text("name")
        if not name:
            raise r.err(i18n.t("name must not be empty"))
        r.where = f"{table} #{i + 1} '{name}'"
        if any(s.name == name for s in (*taken, *out)):
            raise r.err(i18n.t("shares its name with another sink; sink names must be unique"))
        center, across = _area(r, size, field_frame)
        out.append(Sink(name=name, center=center, size=across,
                        height=r.num("height", DEFAULT_HEIGHT, positive=True, finite=True), table=table))
    return tuple(out)


def _overlap(a: Source | Sink, b: Source | Sink) -> bool:
    """Whether two areas share more than an edge."""
    return all(abs(a.center[k] - b.center[k]) < (a.size[k] + b.size[k]) / 2 - 1e-9 for k in (0, 1))


def overlap_warnings(sources: tuple[Source, ...], sinks: tuple[Sink, ...], skip: int = 0, skip_sinks: int = 0
                     ) -> tuple:
    """A warning for each sink whose area overlaps a floor source's, but for the pairs of the first `skip` sources
    and the first `skip_sinks` sinks (warned about already), each named by its table as written ([[source]] or
    [[range.source]], [[sink]] or [[range.sink]])."""
    from ..checks import worded

    out = []
    for j, k in enumerate(sinks):
        for i, s in enumerate(sources):
            if s.at == "floor" and not (i < skip and j < skip_sinks) and _overlap(s, k):
                out.append(worded(lambda k=k, s=s: i18n.t(
                    "{sink_table} '{sink}' overlaps {source_table} '{source}': the balls the source makes there are "
                    "taken at once", sink_table=k.table, sink=k.name, source_table=s.table,
                    source=s.name)))
    return tuple(out)


def with_zones(rng: Range, sources, sinks) -> Range:
    """`rng` with a config's `[[range.source]]` and `[[range.sink]]` tables (lists of tables) added to its own, each
    checked as the file's are (names unique with the file's too). A mistake reads as the config's other [range]
    errors do ("[range] source: ...", as build.py's "[range] station: ..."); the config's file is named where the
    config is read (config.build_world)."""
    size = (rng.field_length, rng.field_width)
    more = parse_sources("[range] source", sources, rng.kinds, rng.default_kind, size, table="[[range.source]]",
                         taken=rng.sources, field_frame=True)
    sunk = parse_sinks("[range] sink", sinks, size, table="[[range.sink]]", taken=rng.sinks, field_frame=True)
    if not more and not sunk:
        return rng
    all_sources, all_sinks = rng.sources + more, rng.sinks + sunk
    warned = overlap_warnings(all_sources, all_sinks, len(rng.sources), len(rng.sinks))
    return replace(rng, sources=all_sources, sinks=all_sinks, warnings=rng.warnings + warned)


# ------------------------------------------------------------------------------------------------ in the world

def source_kind(rng: Range, s: Source) -> str:
    """The kind source `s` makes: its own, else the robot's piece (Range.piece_kind) at the robot and the range's
    default kind on the floor."""
    if s.kind is not None:
        return s.kind
    return rng.piece_kind if s.at == "robot" else rng.default_kind


def reserve(s: Source, capacity: int, ideas: bool = False) -> int:
    """Source `s`'s reserve: the parked slots built for it. At the robot its `keep`; on the floor its `keep` and as many
    again as the robot holds (`capacity`), so the area fills again while the robot holds a load it picked up there,
    and with Bench ideas on the robot (`ideas`) another `keep`: an idea holds balls in play (held_by), and how many
    it can hold has no bound to read (my call: room for an area's worth)."""
    if s.at == "robot":
        return s.keep
    return s.keep + capacity + (s.keep if ideas else 0)


def zone_tape(rng: Range) -> tuple:
    """The floor sources' and the sinks' areas as zones.Zone, for add_zones to tape: sources green, sinks red."""
    from .zones import Zone

    def rect(name, c, size, color):
        x0, x1, y0, y1 = c[0] - size[0] / 2, c[0] + size[0] / 2, c[1] - size[1] / 2, c[1] + size[1] / 2
        return Zone(name=name, corners=((x0, y0), (x1, y0), (x1, y1), (x0, y1)), color=color)

    return tuple([rect(s.name, s.center, s.size, SOURCE_TAPE) for s in rng.sources if s.at == "floor"]
                 + [rect(k.name, k.center, k.size, SINK_TAPE) for k in rng.sinks])


class Recycler:
    """The range's sources and sinks at run time (RangeRuntime makes one only for a range with either).

    - `before(t)`, before the physics step (after the feeder): each source whose interval has passed since its last
      ball makes one, if it keeps fewer than its `keep`. On the floor: fewer in-play, unheld balls of its kind with
      their center in the area (a full area is looked at again an interval later: one ball every interval still); the
      ball is put at rest at a random clear spot inside the area (TRIES spots; none clear: it waits for the next
      interval), its kind's rest pose turned a random angle about vertical. At the robot: the ball path holds fewer;
      the ball is stored as a preload is (BallPath.store).
    - `after()`, after the ledger's work (Balls.after_step, the ideas' watches): each sink takes every in-play ball no
      Bench idea holds (`held_by`), of any kind, whose center is inside its area and below its height: parked, SPARE,
      counted, its log's outcome "sunk" and its last position where it was taken. Then every ball that has left play
      since (scored, out, stuck, sunk) joins the pool of its kind, in the order it left (the sunk first; those the step
      scored, put out or found stuck by ball number). The step's own record says which left (Balls.left_play), so no
      step reads every slot.
    - A source takes its own reserve first (RangeLayout.source_slots), then the pool, oldest first. A ball that comes
      back has a fresh log (origin "source"); the goal counts stay, and so does its earlier log (Balls.retired),
      which the points and the scenario report's ball table read.
    - A spot is clear when no in-play piece's center is nearer it than the two pieces' radii together, and the piece set
      there, turned as it would be, is at least GAP from every solid it would collide with but the balls and the
      carpet (MuJoCo's mj_geomDistance, against where they are now): the robot (its corners too), a partner robot, a
      field element (a raised one such as a bump, fixed or moving) and a goal. Something high above it (a trench's
      roof) doesn't block it.
    - The spots and turns are drawn from numpy.random.default_rng(seed + 1), restarted with the range's seed."""

    def __init__(self, balls: Balls, layout: RangeLayout, rng: Range, ball_path: BallPath | None, seed: int):
        self.balls, self.ball_path = balls, ball_path
        self.sources, self.sinks = rng.sources, rng.sinks
        self._kinds = [source_kind(rng, s) for s in self.sources]
        self._slots = [layout.source_slots[s.name] for s in self.sources]
        self._of_kind = [balls.kind == kind for kind in self._kinds]
        for s, kind in zip(self.sources, self._kinds):
            if s.at == "robot":
                self._check_robot(s, kind, rng)
        self._solids = solids(balls)
        # each sink's center and half size, as after() compares them
        self._sink_box = [(float(k.center[0]), float(k.center[1]), k.size[0] / 2.0, k.size[1] / 2.0, float(k.height))
                          for k in self.sinks]
        self.seed = seed
        self._clear()

    def _check_robot(self, s: Source, kind: str, rng: Range) -> None:
        """A source at the robot needs a counted ball path holding its `keep` of the robot's piece."""
        from ..parts.model import PartError

        at_robot = 'at = "robot"'
        path = self.ball_path
        if path is None:
            raise PartError(i18n.t("{where} ({at_robot}): the robot has no {shooter_table} with a ball path to hold "
                                   "its balls; give it one, or make the source {at_floor}",
                                   where=s.where, at_robot=at_robot, shooter_table="[shooter]",
                                   at_floor='at = "floor"'))
        if kind != rng.piece_kind:
            raise PartError(i18n.t("{where} ({at_robot}) {kind_key} {kind}: the robot's ball path holds only {piece} "
                                   "pieces; leave {kind_key} out", where=s.where, at_robot=at_robot, kind_key="kind",
                                   kind=repr(kind),
                                   piece=repr(rng.piece_kind)))
        capacity = path.config.capacity
        if s.keep > capacity:
            raise PartError(i18n.t("{where} ({at_robot}) {keep_setting} is more balls than the robot holds "
                                   "({shooter_table} hopper {capacity_setting})", where=s.where, at_robot=at_robot,
                                   keep_setting="keep = {}".format(s.keep), shooter_table="[shooter]",
                                   capacity_setting="capacity = {}".format(capacity)))

    def _clear(self) -> None:
        self._rng = np.random.default_rng(self.seed + 1)
        self._next = [0] * len(self.sources)          # each source's next unused reserve slot
        self._last = [-math.inf] * len(self.sources)  # when it last made a ball (or tried a spot)
        self._pool: dict[str, deque[int]] = {}
        self._queued = np.zeros(self.balls.n, dtype=bool)     # in the pool now
        self.made = {s.name: 0 for s in self.sources}
        # where a floor source put each ball it made, for that ball's present life (x, y, z): its start, as a floor
        # ball's is, for whether it took part (balls.took_part); none for a robot source's
        self.made_at: dict[int, tuple[float, float, float]] = {}
        self.sunk = {k.name: 0 for k in self.sinks}
        b = self.balls          # the pool's record of balls leaving play starts with any out of play now
        b.left_play = np.flatnonzero(~b.field & np.isin(b.state, list(LEFT_PLAY))).tolist()

    def reset(self, seed: int | None = None) -> None:
        """Every count zero and the pool empty, the draws restarted (from `seed` when given), then each source filled
        at once: up to its keep in its area (clear spots permitting) or in the robot. Call it after the balls are
        back where the range starts them (RangeRuntime.reset)."""
        if seed is not None:
            self.seed = seed
        self._clear()
        b = self.balls
        now = float(b.data.time)
        for k in range(len(self.sources)):
            while self._make(k):
                pass
            self._last[k] = now

    # ------------------------------------------------------------------------------------------------ each step

    def before(self, t: float) -> None:
        """Before the physics step at sim time `t`: each source that is due makes one ball, if it is short of one."""
        for k, s in enumerate(self.sources):
            if t < self._last[k] + s.interval - EPS:
                continue
            if self._make(k, t):
                self._last[k] = t

    def _make(self, k: int, t: float | None = None) -> bool:
        """Source k makes one ball if it keeps fewer than its keep and has a ball to make. True when it made one, or
        (`t` given) tried spots for one and found none clear, or found its floor area full (either way it waits for
        the next interval)."""
        s, b = self.sources[k], self.balls
        if s.at == "robot":
            path = self.ball_path
            if path.held() >= min(s.keep, path.config.capacity):
                return False
            i = self._next_ball(k)
            if i is None:
                return False
            self._take(k, i)
            b.restart_log(i)
            self.made_at.pop(i, None)
            path.store(i)
            self.made[s.name] += 1
            return True
        if self._count(k) >= s.keep:
            return t is not None
        i = self._next_ball(k)
        if i is None:
            return False
        found = self._spot(k, i)
        if found is None:
            return t is not None
        spot, quat = found
        self._take(k, i)
        from .build import BALL_BITS
        b.restart_log(i)
        b.put(i, spot, BALL_BITS, quat=quat)
        self.made_at[i] = spot
        self.made[s.name] += 1
        return True

    def _next_ball(self, k: int) -> int | None:
        """The ball source k would make next: its next reserve slot, else its kind's oldest pooled ball."""
        if self._next[k] < len(self._slots[k]):
            return self._slots[k][self._next[k]]
        pool = self._pool.get(self._kinds[k])
        while pool:
            i = pool[0]
            if self.balls.field[i] or not self._queued[i]:     # back in play some other way: not the pool's now
                pool.popleft()
                self._queued[i] = False
                continue
            return i
        return None

    def _take(self, k: int, i: int) -> None:
        if self._next[k] < len(self._slots[k]):
            self._next[k] += 1
        else:
            self._pool[self._kinds[k]].popleft()
            self._queued[i] = False

    def _count(self, k: int) -> int:
        """The in-play balls of source k's kind no Bench idea holds, their center inside its area."""
        s, b = self.sources[k], self.balls
        f = np.flatnonzero(b.field & self._of_kind[k])
        if not len(f):
            return 0
        off = np.abs(b._qpos[f, :2] - np.array(s.center))
        inside = f[np.all(off <= np.array(s.size) / 2.0, axis=1)]
        return sum(1 for i in inside.tolist() if b.log[i].held_by is None)

    def _spot(self, k: int, i: int) -> tuple[tuple[float, float, float], np.ndarray] | None:
        """A clear spot in source k's area for piece i at rest, and its turn there (its rest pose turned a random angle
        about vertical), of TRIES drawn at random; None when none is clear. The world's solids are read where they are
        now (mj_kinematics first: after a step they still stand where it started)."""
        s, b = self.sources[k], self.balls
        mujoco.mj_kinematics(b.model, b.data)
        z = b.rest_z_of(i)
        r = float(b.radius[i])
        rest = b.rest_quat(i)
        rest = np.array(rest if rest is not None else [1.0, 0.0, 0.0, 0.0], dtype=float)
        f = np.flatnonzero(b.field)
        centers, reach = b._qpos[f, :3], b.radius[f] + r
        for _ in range(TRIES):
            u, v, yaw = self._rng.uniform(-0.5, 0.5, 3).tolist()
            x, y = s.center[0] + u * s.size[0], s.center[1] + v * s.size[1]
            spot = np.array([x, y, z])
            if len(f) and (np.linalg.norm(centers - spot, axis=1) < reach).any():
                continue
            quat = np.zeros(4)
            yaw *= 2.0 * math.pi
            mujoco.mju_mulQuat(quat, np.array([math.cos(yaw / 2), 0.0, 0.0, math.sin(yaw / 2)]), rest)
            if self._touches(i, spot, quat, r):
                continue
            return (x, y, z), quat
        return None

    def _touches(self, i: int, pos: np.ndarray, quat: np.ndarray, r: float) -> bool:
        return touches(self.balls, self._solids, i, pos, quat, r)

    def after(self) -> None:
        """After the ledger's work: the sinks take their balls, then every ball out of play since (Balls.left_play)
        joins the pool, by ball number."""
        b = self.balls
        if self.sinks:
            q = b._qpos
            free = b.field & ~b.soft
            x, y, z = q[:, 0], q[:, 1], q[:, 2]
            for k, (cx, cy, hx, hy, height) in zip(self.sinks, self._sink_box):
                inside = free & (np.abs(x - cx) <= hx)
                inside &= np.abs(y - cy) <= hy
                inside &= z < height
                for i in np.flatnonzero(inside).tolist():
                    if b.log[i].held_by is not None or not b.field[i]:
                        continue
                    at = (float(x[i]), float(y[i]), float(z[i]))
                    b.set_state(i, BallState.SPARE)
                    b.park(i)
                    self.sunk[k.name] += 1
                    self._pool_ball(i)
                    log = b.log[i]      # out of play as a spare, but its log says it was sunk, and where
                    log.outcome, log.last_pos, log.at_rest = "sunk", at, None
        left = b.left_play
        if left:
            b.left_play = []
            state, field, queued = b.state, b.field, self._queued
            for i in sorted(set(left)):
                if not field[i] and not queued[i] and state[i] in LEFT_PLAY:
                    self._pool_ball(i)

    def _pool_ball(self, i: int) -> None:
        self._pool.setdefault(str(self.balls.kind[i]), deque()).append(i)
        self._queued[i] = True


def solids(balls: Balls) -> np.ndarray:
    """The geoms a piece set down in play must clear: every geom but the balls' (the two-radii rule's) and the
    carpet's (planes and height fields: the floor it is set down on); which of them collide is read at each check."""
    m = balls.model
    own = np.zeros(m.ngeom, dtype=bool)
    for g in balls._slot_geoms:
        own[g] = True
    floor = np.isin(m.geom_type, [int(mujoco.mjtGeom.mjGEOM_PLANE), int(mujoco.mjtGeom.mjGEOM_HFIELD)])
    return np.flatnonzero(~own & ~floor)


def touches(balls: Balls, solids: np.ndarray, i: int, pos: np.ndarray, quat: np.ndarray, r: float) -> bool:
    """Whether piece i, set at `pos` turned to `quat`, comes within GAP of one of `solids` it would collide with: the
    robot, a partner, a field element (a bump's ramps) or a goal, but not another ball or the carpet. Its geoms are
    posed there in `data` for MuJoCo's mj_geomDistance; the next step's kinematics puts them back. The solids are
    read where `data` has them: run mj_kinematics first after a step."""
    from .build import BALL_BITS

    m, d = balls.model, balls.data
    g = solids
    hits = ((m.geom_contype[g] & BALL_BITS["conaffinity"]) | (m.geom_conaffinity[g] & BALL_BITS["contype"])) != 0
    g = g[hits]
    near = g[np.linalg.norm(d.geom_xpos[g] - pos, axis=1) - m.geom_rbound[g] < r + GAP]
    if not len(near):
        return False
    rot = np.zeros(9)
    mujoco.mju_quat2Mat(rot, quat)
    rot = rot.reshape(3, 3)
    own = balls._slot_geoms[i]
    for j in own.tolist():
        local = np.zeros(9)
        mujoco.mju_quat2Mat(local, m.geom_quat[j])
        d.geom_xpos[j] = pos + rot @ m.geom_pos[j]
        d.geom_xmat[j] = (rot @ local.reshape(3, 3)).ravel()
    return any(mujoco.mj_geomDistance(m, d, j, int(o), GAP, None) < GAP for j in own.tolist()
               for o in near.tolist())
