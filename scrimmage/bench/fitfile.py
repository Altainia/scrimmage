"""A Bench fit: what a Bench shooter idea does at each of a set of wheel speeds (and hood exit angles), as a table the
robot's fitted shooter looks up (testrange/fitted.py) and `launcher aim` aims from. `bench fit` (bench/fit.py) makes
one; this module holds its data, reads and writes `<idea>.fit.toml`, and interpolates.

A table point is the wheel at that speed as a ball meets it: the robot makes its own dip from the point's energy, so the
Bench's dip is not in the numbers. The points cover a grid: every speed at every hood angle (one row for a fixed hood).
Between points every number is interpolated linearly in speed and in angle; outside the grid the edge's numbers are
used and `Shot.clamped` says which edge. A point where nothing got out has no exit speed (NaN): a shot interpolated
from it has none either, and the robot doesn't shoot that ball (status "none_out").
"""

from __future__ import annotations

import hashlib
import math
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .. import i18n

POINT_KEYS = ("rps", "hood_deg", "exit_speed", "exit_speed_sd", "elevation_deg", "yaw_deg", "backspin_rps",
              "contact_s", "energy_j", "counted", "out_fraction")
# the numbers a lookup interpolates (FitPoint's, Shot's)
LOOKED_UP = ("exit_speed", "elevation_deg", "yaw_deg", "backspin_rps", "contact_s", "energy_j", "out_fraction")


class FitError(ValueError):
    """A fit file that can't be read: the message names the file and the key."""


@dataclass(frozen=True)
class FitPoint:
    rps: float                  # the lead shaft's speed (rotations per second)
    hood_deg: float | None      # the hood's exit angle above horizontal; None for a fixed hood
    exit_speed: float           # m/s, the median of the counting pieces out; NaN: none got out
    exit_speed_sd: float
    elevation_deg: float
    yaw_deg: float
    backspin_rps: float         # positive: backspin
    contact_s: float            # a piece's first touch of a driven wheel to its last
    energy_j: float             # the driven shafts' work on a piece
    counted: int                # pieces that met the lead shaft at the point's speed
    out_fraction: float         # of every piece fed, the share out through the first outlet


@dataclass(frozen=True)
class Shot:
    exit_speed: float
    elevation_deg: float
    yaw_deg: float
    backspin_rps: float
    contact_s: float
    energy_j: float
    out_fraction: float
    clamped: tuple[str, ...]    # "rps_low", "rps_high", "hood_low", "hood_high": the edges the lookup held at


@dataclass(frozen=True)
class Fit:
    path: Path                  # the fit file
    idea: str                   # the idea file, relative to the fit file
    idea_sha256: str            # of the idea's text when fitted
    made: str
    scrimmage: str
    lead_shaft: str
    wheel_diameter: float       # m, the lead shaft's largest wheel ([[wheel]] or a [[cad]] part's); nan: none
    shaft_inertia: float        # kg m², the driven shafts' wheel and added inertia
    hood: str                   # "fixed" or "articulated"
    hood_curve: str | None      # the idea's hood curve (articulated)
    piece: dict                 # name, diameter (m), mass (kg)
    feed_speed: float           # m/s, the idea's first inlet's speed
    points: tuple[FitPoint, ...]

    @property
    def speeds(self) -> list[float]:
        return sorted({p.rps for p in self.points})

    @property
    def angles(self) -> list[float] | None:
        hoods = {p.hood_deg for p in self.points}
        return None if hoods == {None} else sorted(hoods)

    @property
    def rps_range(self) -> tuple[float, float]:
        s = self.speeds
        return (s[0], s[-1])

    @property
    def hood_range(self) -> tuple[float, float] | None:
        a = self.angles
        return None if a is None else (a[0], a[-1])

    @property
    def idea_path(self) -> Path:
        return (self.path.parent / self.idea).resolve()

    def _point(self, rps: float, hood: float | None) -> FitPoint:
        for p in self.points:
            if p.rps == rps and p.hood_deg == hood:
                return p
        raise KeyError((rps, hood))

    def at(self, rps: float, hood_deg: float | None = None) -> Shot:
        """The table's numbers at the wheel speed `rps` (and the hood's exit angle), interpolated; held at the edge
        outside the table."""
        clamped = []
        rows, rq = _bracket(self.speeds, rps, "rps", clamped)
        angles = self.angles
        if angles is None:
            cols, hq = [(None, 1.0)], None
        else:
            cols, hq = _bracket(angles, hood_deg if hood_deg is not None else angles[0], "hood", clamped)
        out = {k: 0.0 for k in LOOKED_UP}
        for r, wr in rows:
            for h, wh in cols:
                w = wr * wh
                if w <= 1e-12:     # a corner with no weight: its NaN (nothing out) doesn't count
                    continue
                p = self._point(r, h)
                for k in LOOKED_UP:
                    out[k] += w * getattr(p, k)
        return Shot(**out, clamped=tuple(clamped))


def _bracket(values: list[float], q: float, name: str, clamped: list[str]) -> tuple[list[tuple[float, float]], float]:
    """The one or two grid values around q and their weights; q held to the grid's range (noted in `clamped`)."""
    if q < values[0]:
        clamped.append(f"{name}_low")
        q = values[0]
    elif q > values[-1]:
        clamped.append(f"{name}_high")
        q = values[-1]
    if len(values) == 1:
        return [(values[0], 1.0)], q
    for a, b in zip(values, values[1:]):
        if a <= q <= b:
            f = (q - a) / (b - a)
            return [(a, 1.0 - f), (b, f)], q
    return [(values[-1], 1.0)], q


def idea_sha256(text: str) -> str:
    """The idea's fingerprint: its text, line endings as written."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------------------------- the file

def _num(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return "nan" if math.isnan(v) else repr(v)
    return _str(v)


def _str(s: str) -> str:
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def write_fit(fit: Fit, path: Path) -> None:
    """Write the fit as TOML a person can read: [fit], then one [[point]] per point."""
    lines = ["# A Bench fit: what the idea does at each wheel speed (scrimmage bench fit). The robot's",
             "# [shooter] fit = \"...\" shoots from it; see docs/guide/test-range.md.", "", "[fit]"]
    head = {"idea": fit.idea, "idea_sha256": fit.idea_sha256, "made": fit.made, "scrimmage": fit.scrimmage,
            "lead_shaft": fit.lead_shaft, "wheel_diameter": float(fit.wheel_diameter),
            "shaft_inertia": float(fit.shaft_inertia), "hood": fit.hood}
    if fit.hood_curve is not None:
        head["hood_curve"] = fit.hood_curve
    head["feed_speed"] = float(fit.feed_speed)
    for k, v in head.items():
        lines.append(f"{k} = {_num(v)}")
    piece = ", ".join(f"{k} = {_num(v)}" for k, v in fit.piece.items())
    lines.append(f"piece = {{ {piece} }}")
    for p in fit.points:
        lines += ["", "[[point]]"]
        for k in POINT_KEYS:
            v = getattr(p, k)
            if v is None:
                continue
            lines.append(f"{k} = {_num(float(v) if k not in ('counted',) else int(v))}")
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def load_fit(path: Path) -> Fit:
    """Read a fit file; FitError naming the file and what is wrong."""
    path = Path(path)

    def bad(why: str) -> FitError:
        return FitError(i18n.t("{path}: {why}", path=path, why=why))

    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError as e:
        raise bad(e.strerror or str(e)) from None
    except tomllib.TOMLDecodeError as e:
        raise bad(str(e)) from None
    head = raw.get("fit")
    if not isinstance(head, dict):
        raise bad(i18n.t("no {fit_table}: this isn't a Bench fit (make one with {command})", fit_table="[fit]",
                         command="scrimmage bench fit"))
    try:
        hood = head["hood"]
        if hood not in ("fixed", "articulated"):
            raise bad(i18n.t("hood must be {fixed} or {articulated}, not {hood}", fixed='"fixed"',
                             articulated='"articulated"', hood=repr(hood)))
        points = []
        for n, q in enumerate(raw.get("point", []), 1):
            vals = {}
            for k in POINT_KEYS:
                if k == "hood_deg":
                    vals[k] = float(q[k]) if hood == "articulated" else None
                elif k == "counted":
                    vals[k] = int(q[k])
                else:
                    vals[k] = float(q[k])
            points.append(FitPoint(**vals))
        fit = Fit(path=path, idea=str(head["idea"]), idea_sha256=str(head["idea_sha256"]), made=str(head["made"]),
                  scrimmage=str(head["scrimmage"]), lead_shaft=str(head["lead_shaft"]),
                  wheel_diameter=float(head["wheel_diameter"]), shaft_inertia=float(head["shaft_inertia"]),
                  hood=hood, hood_curve=head.get("hood_curve"), piece=dict(head["piece"]),
                  feed_speed=float(head["feed_speed"]), points=tuple(points))
    except KeyError as e:
        raise bad(i18n.t("{key} is missing", key=e.args[0])) from None
    except (TypeError, ValueError) as e:
        if isinstance(e, FitError):
            raise
        raise bad(str(e)) from None
    if not points:
        raise bad(i18n.t("it has no points"))
    angles = fit.angles or [None]
    if len(points) != len(fit.speeds) * len(angles) or \
            {(p.rps, p.hood_deg) for p in points} != {(r, a) for r in fit.speeds for a in angles}:
        raise bad(i18n.t("the points must cover every speed at every hood angle (a grid), once each"))
    return fit


__all__ = ["Fit", "FitError", "FitPoint", "Shot", "load_fit", "write_fit", "idea_sha256"]
