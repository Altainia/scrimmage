"""Field sources and sinks: `[[source]]` keeps balls coming, `[[sink]]` takes balls out of play, so they can come back.

    [[source]]                 # keeps balls coming
    name = "practice"
    at = "floor"               # "floor" (default): balls lie in the area | "robot": the robot holds them
    center = [3.0, 4.0]        # floor only: the area's center on the field, m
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

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from .. import i18n
from .spec import FIELD_LENGTH, FIELD_WIDTH, RangeError, _Reader, kind_named

if TYPE_CHECKING:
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


@dataclass(frozen=True)
class Sink:
    name: str
    center: tuple[float, float]
    size: tuple[float, float] = DEFAULT_SIZE
    height: float = DEFAULT_HEIGHT


def _area(r: _Reader, size: tuple[float, float]) -> tuple[tuple[float, float], tuple[float, float]]:
    """The table's center and size, the area inside a field of `size`."""
    center = r.nums("center", 2)
    across = r.nums("size", 2, DEFAULT_SIZE, positive=True)
    (x, y), (dx, dy), (length, width) = center, across, size
    x0, x1, y0, y1 = x - dx / 2, x + dx / 2, y - dy / 2, y + dy / 2
    if x0 < 0.0 or y0 < 0.0 or x1 > length or y1 > width:
        raise r.err(i18n.t("area ({x0}..{x1} x {y0}..{y1} m) must lie inside the field "
                           "(0..{field_length} x 0..{field_width} m)", x0=f"{x0:.4g}", x1=f"{x1:.4g}",
                           y0=f"{y0:.4g}", y1=f"{y1:.4g}", field_length=f"{length:g}", field_width=f"{width:g}"))
    return center, across


def _tables(path, tables, key: str, table: str) -> list:
    if not isinstance(tables, list):
        raise RangeError(i18n.t("{path}: {key} must be an array of tables ({table})", path=path, key=key,
                                table=table))
    return tables


def parse_sources(path, tables, kinds: dict[str, PieceKind], default_kind: str,
                  size: tuple[float, float] = (FIELD_LENGTH, FIELD_WIDTH), *, table: str = "[[source]]",
                  taken: tuple[Source, ...] = ()) -> tuple[Source, ...]:
    """Read the `[[source]]` tables (`table`: how they are named in messages) on a field of `size` with the pieces
    `kinds`. `taken` are sources already read (the range file's, for a config's), whose names a source may not repeat
    and of which at most one, with these, is at the robot."""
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
        interval = r.num("interval", DEFAULT_INTERVAL)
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
            center, across = _area(r, size)
        out.append(Source(name=name, at=at, center=center, size=across, keep=keep, interval=interval, kind=kind))
    return tuple(out)


def parse_sinks(path, tables, size: tuple[float, float] = (FIELD_LENGTH, FIELD_WIDTH), *, table: str = "[[sink]]",
                taken: tuple[Sink, ...] = ()) -> tuple[Sink, ...]:
    """Read the `[[sink]]` tables (`table`: how they are named in messages) on a field of `size`. `taken` are sinks
    already read, whose names a sink may not repeat."""
    out: list[Sink] = []
    for i, t in enumerate(_tables(path, tables, "sink", table)):
        r = _Reader(path, f"{table} #{i + 1}", t, _SINK)
        name = r.text("name")
        if not name:
            raise r.err(i18n.t("name must not be empty"))
        r.where = f"{table} #{i + 1} '{name}'"
        if any(s.name == name for s in (*taken, *out)):
            raise r.err(i18n.t("shares its name with another sink; sink names must be unique"))
        center, across = _area(r, size)
        out.append(Sink(name=name, center=center, size=across, height=r.num("height", DEFAULT_HEIGHT, positive=True)))
    return tuple(out)


def _overlap(a: Source | Sink, b: Source | Sink) -> bool:
    """Whether two areas share more than an edge."""
    return all(abs(a.center[k] - b.center[k]) < (a.size[k] + b.size[k]) / 2 - 1e-9 for k in (0, 1))


def overlap_warnings(sources: tuple[Source, ...], sinks: tuple[Sink, ...], skip: int = 0, skip_sinks: int = 0
                     ) -> tuple:
    """A warning for each sink whose area overlaps a floor source's, but for the pairs of the first `skip` sources
    and the first `skip_sinks` sinks (warned about already)."""
    from ..checks import worded

    out = []
    for j, k in enumerate(sinks):
        for i, s in enumerate(sources):
            if s.at == "floor" and not (i < skip and j < skip_sinks) and _overlap(s, k):
                out.append(worded(lambda k=k, s=s: i18n.t(
                    "{sink_table} '{sink}' overlaps {source_table} '{source}': the balls the source makes there are "
                    "taken at once", sink_table="[[sink]]", sink=k.name, source_table="[[source]]",
                    source=s.name)))
    return tuple(out)


def with_zones(rng: Range, sources, sinks) -> Range:
    """`rng` with a config's `[[range.source]]` and `[[range.sink]]` tables (lists of tables) added to its own, each
    checked as the file's are (names unique with the file's too)."""
    path = "[range]"
    size = (rng.field_length, rng.field_width)
    more = parse_sources(path, sources, rng.kinds, rng.default_kind, size, table="[[range.source]]",
                         taken=rng.sources)
    sunk = parse_sinks(path, sinks, size, table="[[range.sink]]", taken=rng.sinks)
    if not more and not sunk:
        return rng
    all_sources, all_sinks = rng.sources + more, rng.sinks + sunk
    warned = overlap_warnings(all_sources, all_sinks, len(rng.sources), len(rng.sinks))
    return replace(rng, sources=all_sources, sinks=all_sinks, warnings=rng.warnings + warned)
