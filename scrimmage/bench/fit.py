"""`scrimmage bench fit`: a Bench shooter idea run at a set of wheel speeds (and hood exit angles), reduced to the
table the robot's fitted shooter reads (bench/fitfile.py; spec
d63ee2d:docs/superpowers/specs/2026-12-21-bench-fit-design.md).

Each point is one ordinary Bench run of the idea with the lead shaft's target set to the point's speed; the idea's
other speed-controlled shafts keep their ratio to it, and an articulated fit sets the hood curve's end to the exit
angle + 90 (a curve's end is measured round the shaft from forward, as the launcher part's hood is). The file's
[sweep] is not used.

A point is the wheel at speed: only the pieces that met the lead shaft within 2% of the fastest any piece met it in
that run count (the first piece always does: feeding waits for the shafts), so the Bench's own dip between pieces is
not in the table; the robot makes its own from the point's energy.
"""

from __future__ import annotations

import datetime
import math
import os
from collections.abc import Callable
from pathlib import Path

import numpy as np

from .. import i18n
from .fitfile import Fit, FitPoint, idea_sha256
from .run import BenchResult, run_bench
from .spec import Bench, BenchError, load_bench, parse_bench, with_overrides

AT_REACH = 0.03          # a point's wheel more than this share short of its speed when the pieces met it: refused
AT_SPEED = 0.02          # a piece counts when it met the lead shaft within this share of the run's fastest touch
DEFAULT_POINTS = 6
DEFAULT_SPAN = (0.4, 1.2)   # the default speeds: this share of the idea's own target, low to high


def default_speeds(target_rps: float, n: int = DEFAULT_POINTS) -> list[float]:
    lo, hi = DEFAULT_SPAN
    return [float(v) for v in np.linspace(lo * target_rps, hi * target_rps, n)]


def backspin_rps(velocity, spin) -> float:
    """The exit spin's backspin (rps): its component about the horizontal axis across the shot, signed so a ball whose
    top turns back against its travel is positive (the robot's ball takes backspin only)."""
    vx, vy = float(velocity[0]), float(velocity[1])
    h = math.hypot(vx, vy)
    if h < 1e-9:
        return 0.0
    across = (-vy / h, vx / h, 0.0)          # z × (the horizontal direction)
    return -(spin[0] * across[0] + spin[1] * across[1]) / (2.0 * math.pi)


def default_out(idea: Path) -> Path:
    idea = Path(idea)
    return idea.with_name(idea.stem + ".fit.toml")


def _lead(bench: Bench, shaft: str | None) -> str:
    speed = [n for n, s in bench.shafts.items() if s.control == "speed"]
    if shaft is not None:
        if shaft not in bench.shafts:
            raise BenchError(i18n.t("no shaft {name}; the shafts: {names}", name=repr(shaft),
                                    names=", ".join(bench.shafts)))
        if bench.shafts[shaft].control != "speed":
            raise BenchError(i18n.t("the shaft {name} isn't speed-controlled (it has no target_rps): the fit sets the "
                                    "shooter's speed, so its lead shaft needs one", name=repr(shaft)))
        return shaft
    if len(speed) == 1:
        return speed[0]
    if not speed:
        raise BenchError(i18n.t("no shaft has a target_rps: the fit sets the shooter's speed, so one shaft needs "
                                "speed control"))
    raise BenchError(i18n.t("several shafts are speed-controlled ({names}): say which one the robot's shooter motor "
                            "drives (--shaft)", names=", ".join(speed)))


def _driven(bench: Bench, lead: str) -> list[str]:
    """The lead shaft, the other speed-controlled ones, and the shafts coupled to any of them."""
    out = [lead] + [n for n, s in bench.shafts.items() if s.control == "speed" and n != lead]
    changed = True
    while changed:
        changed = False
        for n, s in bench.shafts.items():
            if n not in out and s.coupled_to in out:
                out.append(n)
                changed = True
    return out


def _check(bench: Bench, hood: tuple[str, list[float]] | None) -> None:
    p = bench.piece
    if p.kind != "squishy" or p.shape != "sphere":
        raise BenchError(i18n.t("a Bench fit is for a ball shooter; this idea's piece {name} isn't a ball",
                                name=repr(p.name)))
    if not bench.outlets:
        raise BenchError(i18n.t("the idea has no outlet: a fit reads the shots that leave through its first one"))
    if hood is not None:
        curves = [c.name for c in bench.curves]
        if hood[0] not in curves:
            raise BenchError(i18n.t("the hood must be one of the idea's curves ({curves}), not {name}: the fit sets "
                                    "its end to the exit angle + 90", curves=", ".join(curves) or "none",
                                    name=repr(hood[0])))
        if not hood[1]:
            raise BenchError(i18n.t("the hood needs at least one exit angle"))


def fit_options(bench: Bench) -> dict:
    """What the Bench tab's "Fit for a robot" offers for an idea: whether it can be fitted (and why not, in the
    words make_fit would refuse it with), its speed-controlled shafts with their target_rps (the lead is asked for
    when there are several) and its curves with their exit angle now (end_deg - 90), for a hood that moves."""
    try:
        _check(bench, None)
        speed = [n for n, sh in bench.shafts.items() if sh.control == "speed" and sh.target_rps]
        if len(speed) <= 1:
            _lead(bench, None)
    except BenchError as e:
        return {"ok": False, "why": str(e), "shafts": [], "curves": []}
    return {"ok": True, "why": None,
            "shafts": [{"name": n, "target_rps": bench.shafts[n].target_rps} for n in speed],
            "curves": [{"name": c.name, "exit_deg": round(c.end_deg - 90.0, 6)} for c in bench.curves]}


def _once(values: list[float], unit: str) -> None:
    """A fit is a grid: each speed (and hood angle) once."""
    seen = set()
    for v in values:
        if float(v) in seen:
            raise BenchError(i18n.t("{value} {unit} is asked for more than once: each speed and hood angle of a fit "
                                    "is run once", value=f"{v:g}", unit=unit))
        seen.add(float(v))


def _median(xs: list[float]) -> float:
    return float(np.median(xs)) if xs else math.nan


def _point(result: BenchResult, lead: str, driven: list[str], rps: float, hood_deg: float | None,
           outlet: str) -> FitPoint:
    pieces = result.pieces
    fed = [p for p in pieces if p.t_in is not None]
    speeds = [p.touches[lead][2] for p in fed if lead in p.touches]
    fastest = max(speeds) if speeds else 0.0
    if speeds and fastest < (1.0 - AT_REACH) * rps:     # the motor never got the wheel there: not a point at rps
        at = f"{rps:g} rps" + (i18n.t(", hood {angle}°", angle=f"{hood_deg:g}") if hood_deg is not None else "")
        raise BenchError(i18n.t("at {at} the shaft {shaft} only reached {reached} rps when the balls met it (its "
                                "motor can't turn it faster): fit to speeds it reaches", at=at, shaft=repr(lead),
                                reached=f"{fastest:.0f}"))
    counting = [p for p in fed if lead in p.touches and p.touches[lead][2] >= (1.0 - AT_SPEED) * fastest]
    out = [p for p in counting if p.status == "out" and p.outlet == outlet and p.speed is not None]
    vel = []
    for p in out:
        e, y = math.radians(p.elevation_deg), math.radians(p.yaw_deg)
        vel.append((p.speed * math.cos(e) * math.cos(y), p.speed * math.cos(e) * math.sin(y), p.speed * math.sin(e)))
    contact = []
    for p in counting:
        ts = [p.touches[s] for s in driven if s in p.touches]
        contact.append(max(t[1] for t in ts) - min(t[0] for t in ts))
    speeds_out = [p.speed for p in out]
    return FitPoint(
        rps=float(rps), hood_deg=hood_deg,
        exit_speed=_median(speeds_out),
        exit_speed_sd=float(np.std(speeds_out)) if len(speeds_out) > 1 else 0.0 if speeds_out else math.nan,
        elevation_deg=_median([p.elevation_deg for p in out]),
        yaw_deg=_median([p.yaw_deg for p in out]),
        backspin_rps=_median([backspin_rps(v, p.spin) for v, p in zip(vel, out)]),
        contact_s=_median(contact),
        energy_j=float(sum(result.shafts[s].energy_per_piece_j for s in driven if s in result.shafts)),
        counted=len(counting),
        out_fraction=sum(1 for p in fed if p.status == "out" and p.outlet == outlet) / len(fed) if fed else 0.0)


def _lead_wheels(bench: Bench, lead: str) -> list[float]:
    """The diameters of the wheels the lead shaft turns: its [[wheel]]s, and the wheels of the [[cad]] parts whose
    slot it turns (found as the Bench builds them: a colliding cylinder on the shaft's axis)."""
    out = [w.diameter for w in bench.wheels if w.shaft == lead]
    if any(c.part is not None and lead in c.slots.values() for c in bench.cads):
        import warnings as _warnings

        from .build import build_bench
        with _warnings.catch_warnings():        # the runs already said which joints are welded
            _warnings.simplefilter("ignore")
            cad_wheels = build_bench(bench).layout.cad_wheels
        out += [w.diameter for w in cad_wheels.values() if w.shaft == lead]
    return out


def make_fit(idea: Path, *, shaft: str | None = None, speeds: list[float] | None = None,
             hood: tuple[str, list[float]] | None = None, pieces: int | None = None,
             progress: Callable[[int, int], None] | None = None, out: Path | None = None) -> Fit:
    """Run the idea at each point and make its Fit (not written: see fitfile.write_fit). `speeds` are the lead
    shaft's rps (default: default_speeds of its target); `hood` is (curve name, exit angles in degrees) for a hood
    that moves on the robot; `pieces` sets every inlet's count. BenchError for an idea that can't be fitted, before
    anything runs."""
    idea = Path(idea)
    bench = load_bench(idea)
    _check(bench, hood)          # what the idea is comes first: a rigid piece isn't a question of which shaft
    lead = _lead(bench, shaft)
    target = bench.shafts[lead].target_rps
    speeds = list(speeds) if speeds else default_speeds(target)
    if any(not (s > 0.0) for s in speeds):
        raise BenchError(i18n.t("every speed must be above 0 rps"))
    _once(speeds, "rps")
    if hood is not None:
        _once(hood[1], "°")
    driven = _driven(bench, lead)
    scaled = {n: bench.shafts[n].target_rps / target for n in driven
              if n != lead and bench.shafts[n].control == "speed"}
    raw = {k: v for k, v in bench.raw.items() if k not in ("sweep", "chart")}
    base = {}
    if pieces is not None:
        if pieces < 1:
            raise BenchError(i18n.t("pieces must be at least 1"))
        base.update({f"inlet.{i.name}.count": int(pieces) for i in bench.inlets})
    angles = [None] if hood is None else [float(a) for a in hood[1]]
    combos = []
    for a in angles:
        for s in speeds:
            c = dict(base)
            c[f"shaft.{lead}.target_rps"] = float(s)
            c.update({f"shaft.{n}.target_rps": float(s) * r for n, r in scaled.items()})
            if a is not None:
                c[f"curve.{hood[0]}.end_deg"] = a + 90.0
            combos.append((float(s), a, c))
    benches = []
    for s, a, c in combos:           # every point checked before the first runs
        try:
            benches.append((s, a, parse_bench(with_overrides(raw, c), bench.base_dir)))
        except BenchError as e:
            raise BenchError(i18n.t("{speed} rps: {error}", speed=f"{s:g}", error=e)) from None
    outlet = bench.outlets[0].name
    points = []
    for n, (s, a, b) in enumerate(benches):
        if progress is not None:
            progress(n, len(benches))
        points.append(_point(run_bench(b), lead, driven, s, a, outlet))
    if progress is not None:
        progress(len(benches), len(benches))
    out = Path(out) if out is not None else default_out(idea)
    wheels = _lead_wheels(bench, lead)
    from .. import __version__ as version
    idea_ref = Path(os.path.relpath(idea.resolve(), out.resolve().parent)).as_posix()
    return Fit(path=out, idea=idea_ref, idea_sha256=idea_sha256(idea.read_text(encoding="utf-8")),
               made=datetime.datetime.now().replace(microsecond=0).isoformat(), scrimmage=str(version),
               lead_shaft=lead, wheel_diameter=max(wheels) if wheels else math.nan,
               shaft_inertia=sum(bench.shafts[n].wheel_inertia + bench.shafts[n].added_inertia for n in driven),
               hood="fixed" if hood is None else "articulated", hood_curve=None if hood is None else hood[0],
               piece={"name": bench.piece.name, "diameter": float(bench.piece.size[0]),
                      "mass": float(bench.piece.mass)},
               feed_speed=float(np.linalg.norm(bench.inlets[0].velocity)) if bench.inlets else 0.0,
               points=tuple(points))


def table(fit: Fit) -> str:
    """The fit's points as a short table for the terminal and the agent (SI: rps, m/s, degrees)."""
    rows = [i18n.t("wheel rps  hood deg  exit m/s  angle deg  out")]
    for p in fit.points:
        hood = f"{p.hood_deg:8.1f}" if p.hood_deg is not None else "       -"
        ex = f"{p.exit_speed:8.2f}" if not math.isnan(p.exit_speed) else "       -"
        el = f"{p.elevation_deg:9.1f}" if not math.isnan(p.elevation_deg) else "        -"
        rows.append(f"{p.rps:9.1f} {hood}  {ex}  {el}  {p.out_fraction:4.0%}")
    return "\n".join(rows)


def warnings(fit: Fit) -> list[str]:
    """Points a robot would rather not shoot at: few balls out, or none."""
    out = []
    for p in fit.points:
        at = f"{p.rps:g} rps" + (f", {p.hood_deg:g}°" if p.hood_deg is not None else "")
        if math.isnan(p.exit_speed):
            out.append(i18n.t("at {at} no ball got out: a robot's ball there isn't shot", at=at))
        elif p.out_fraction < 0.9:
            out.append(i18n.t("at {at} only {share} of the balls got out", at=at, share=f"{p.out_fraction:.0%}"))
    return out
