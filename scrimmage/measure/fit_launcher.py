"""The launcher shot fit (spec C8): a ball's `stiffness_n` or a wheel's `friction`, fit so the launcher model's
horizontal exit speeds match filmed shots.

    [shot_setup]
    setup = "shooter.toml"        # the launcher setup the shots were taken on, relative to this file
    ball = "fuel.measure.toml"    # optional: the ball file (its squeeze test fits the wheel's friction)
    marks_in = 24                 # the tape marks' spacing, and the camera's frame rate, once for all shots
    fps = 960

    [[shot]]                      # one table per shot
    wheel_rps = 50                # the wheel speed it was shot at, held steady (wheel rotations per second)
    hood_deg = 45                 # optional: the hood's exit angle, else the setup's
    frames = 64.5                 # frames counted while the ball crosses from one mark to the next

The marks are vertical lines taped a measured horizontal distance apart, on a board just behind the ball's path, so
a shot gives the ball's horizontal speed: the mark spacing times fps over the frames counted. The model's is its
exit speed times the cosine of its launch angle (the ball's own, which may differ from the hood's setting); the
fit compares the two. `marks_<unit>`, `fps` and `hood_deg` may be given once in [shot_setup] or in a shot for that
shot alone.

Film one ball with the wheel already steady, and write the wheel speed you measured (a tachometer or the robot's
log), not the setpoint. Tape the marks on a board within a few inches behind the ball's path, the first one close to
the exit, and film square-on from at least 10 times as far in front of the path as the board is behind it (so the
ball, nearer the camera than the marks, isn't read early or late against them). Space the marks so the ball takes
20 or more frames between them: 24 in at 960 fps; at 240 fps a mark spacing that far gives about 16 frames, so
the marks go further apart or the frame rate up.

One number is fit, never both: in the model a stiffer ball and a grippier wheel speed a ball up in the same way at
every wheel speed, so shots alone can't tell them apart. With the ball's squeeze measured (a ball file with a squeeze
test, named by `ball` here or by the setup's own `[ball] measured`), stiffness is fixed at it and the wheel friction
is fit. Otherwise the ball's stiffness is fit, with the wheel friction at the setup's: its `[wheels] measured`
friction file's (a sled test) when it names one, else the setup's number.

A fitted number must mean the same in a run as in the fit, so the shots' setup is read as a run reads it: its ball
file (or `ball` here, in its place) and its friction file are applied whole, through use.apply_ball and
use.apply_wheels, mass, diameter and bounce with the squeeze. A launcher file named there is passed over: a setup may
name this very file, and applying it would go round in a circle. A squeeze or sled pull that isn't good is used all
the same, as a run uses it, and the fit isn't good until it is. A ball named here that the setup's own `[ball]
measured` doesn't name is warned: a run of that setup would use another ball. A setup that names this file in its
`[ball] measured` takes the ball file's numbers with the fitted stiffness (use.py), so it needs no other.

The model is the launcher's own: one ball fed at the setup's entry speed into the feed lane nearest the middle, with
the wheel spinning at the shot's speed when it enters and the setup's own velocity loop holding it as the ball
passes (scrimmage/launcher/single.py, the aiming table's pass, here with the setup's own gains). A
`scrimmage launcher run` burst feeds a ball once the wheel is within the feed tolerance of its target, so its first
ball can meet a wheel up to 5% slow; a filmed shot's wheel is held at its speed, so the fit starts the ball there.
The setup's [spread] is not used: the model is run once per wheel speed and hood angle, without random variation.

The search: stiffness from 0.25x to 4x the setup's (on a log scale), or friction from 0.2 to 2.0, scanned at 9
points, then a golden-section search between the best point's neighbors. It minimizes the root mean square of each
shot's relative error, (model - measured) / measured; a ball the model doesn't launch counts as an error of 1.

The band: every value whose RMS error is within the shots' resolution of the best one's fits the shots as well as
the numbers can tell. A shot's resolution is one frame in the frames counted, but never better than 2% (a speed read
off video is no better than that), and the shots' resolutions combine as a root mean square. The band is found from
the scan's points, then by bisection out to where the error rises past it.

A fit is good with an RMS error under 5%, the fitted number not within 5% of its search limit (a fit pinned at a
limit means the shots ask for more than it tries: often a miscounted frame or a wrong setup), and its band within
15% of it either way (a wider band means the shots hardly depend on that number at their wheel speeds), and the
squeeze or sled pull it holds good. Shots all at one wheel speed still fit, with a warning: shots at a second speed
check that the model follows the launcher's speed. A shot under 20 frames between the marks is warned by its number.
"""

import dataclasses
import math
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .. import i18n, units
from ..launcher.inputs import LauncherConfigError, Setup, load_setup
from ..launcher.model import Launcher
from ..launcher.single import single_pass
from .file import MeasureError, MeasureFile, Provenance
from .units import reading, unit_of
from .use import apply_ball, apply_wheels, open_file
from .. import tomltext

STIFFNESS_RANGE = (0.25, 4.0)  # times the setup's stiffness_n
FRICTION_RANGE = (0.2, 2.0)
SCAN = 9  # points scanned across the range before the golden-section search
GOOD_RMS = 0.05  # a good fit's RMS relative error is under this
EDGE = 0.05  # a fitted number within this fraction of a search limit is at the edge
SECOND_SPEED = 1.10  # shots at wheel speeds less than this ratio apart count as one speed
TOLERANCE = 1e-3  # the search stops when its bracket is this narrow (as a fraction of the range)
RESOLUTION = 0.02  # a shot's speed is read to no better than this fraction, however many frames it spans
BAND = 0.15  # a good fit's band is within this fraction of its value either way
BISECTIONS = 8  # steps finding each end of the band between two scan points
GOOD_FRAMES = 20  # a shot should span this many frames or more between the marks (the forms say so)
SQUEEZE_SENTENCE = i18n.N_("Measure the ball's squeeze (the squeeze test) to fit wheel friction too.")  # translated()

SHOT_NUMBERS = ("wheel_rps", "hood_deg", "fps")  # plain numbers, their unit in their name
SHOT_READINGS = {"marks": "length", "frames": "frames"}  # readings with their unit in their key: name -> quantity
SETUP_NUMBERS = ("hood_deg", "fps")  # what [shot_setup] takes: these, its text, and marks_<unit>
SETUP_TEXT = ("setup", "ball")
_GOLDEN = (math.sqrt(5.0) - 1.0) / 2.0


@dataclass(frozen=True, kw_only=True)
class LauncherFit:
    stiffness_n: float  # the ball's, N: fitted, or the squeeze test's
    friction: float  # the wheel's: fitted, or the setup's
    rms_error: float  # root mean square relative error of the shots' horizontal speeds: 0.03 is 3%
    per_shot: list[tuple[float, float]]  # (measured, model) horizontal speed per shot, in file order, m/s; model NaN
    #   if the model ball isn't launched
    fitted: tuple[str, ...]  # ("friction",) with the squeeze measured, else ("stiffness_n",)
    warnings: list[str]  # plain sentences
    band: tuple[float, float]  # (low, high): the fitted number's values that fit the shots as well as they can tell
    band_text: str  # "stiffness 118 N, anywhere from 113 to 127 N fits your shots"
    good: bool  # RMS under 5%, the fitted number not at the edge of its range, its band within 15% of it
    why: str  # empty when good, else why not, in a few words
    ball_file: Path | None = None  # the ball file the shots were fit with (its measured numbers applied), resolved
    inputs: tuple[Path, ...] = ()  # every file the fit read, resolved: this one, the setup and its measurements


@dataclass(frozen=True)
class _Shot:
    wheel_rps: float
    hood_deg: float
    frames: float
    speed: float  # measured, m/s


def horizontal_speed(setup: Setup, wheel_rps: float, hood_deg: float | None = None) -> float:
    """The model's horizontal exit speed (m/s), speed x cos(launch angle), for one ball through `setup` with the wheel
    at `wheel_rps` (and the hood at `hood_deg`, else the setup's); NaN if the ball isn't launched."""
    if hood_deg is not None:
        setup = dataclasses.replace(setup, hood=dataclasses.replace(setup.hood, exit_angle_deg=hood_deg))
    shot = single_pass(setup, wheel_rps, min(setup.feed.lanes, key=abs))
    if shot is None or shot.status != "launched":
        return math.nan
    return shot.speed * math.cos(math.radians(shot.launch_deg))


# ------------------------------------------------------------------------------------------------ reading the file

def _number(table: dict, key: str, where: str) -> float | None:
    if key not in table:
        return None
    v = table[key]
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise MeasureError(i18n.t("{where}: {key} must be a number, not {value}", where=where, key=key,
                                  value=repr(v)))
    return float(v)


def _is_reading(key: str) -> bool:
    return any(unit_of(key, name) is not None for name in SHOT_READINGS)


def _check_keys(mf: MeasureFile, setup: dict, rows: list[dict]) -> None:
    for key in setup:
        if key == "wheel_rps" or unit_of(key, "frames") is not None:
            raise MeasureError(i18n.t("{path}: {key} goes in each {shot_table}, not in {shot_setup_table}",
                                      path=mf.path, key=key, shot_table="[[shot]]", shot_setup_table="[shot_setup]"))
        if key not in SETUP_TEXT and key not in SETUP_NUMBERS and unit_of(key, "marks") is None:
            raise MeasureError(i18n.t("{path}: unknown key '{key}' in {shot_setup_table}; it takes setup, ball, "
                                      "marks_<unit>, fps, hood_deg", path=mf.path, key=key,
                                      shot_setup_table="[shot_setup]"))
    for i, row in enumerate(rows):
        for key in row:
            if key in SETUP_TEXT:
                raise MeasureError(i18n.t("{path}: {key} goes in {shot_setup_table}, once for all shots, not in "
                                          "{shot_table} trial {n}", path=mf.path, key=key, n=i + 1,
                                          shot_setup_table="[shot_setup]", shot_table="[[shot]]"))
            if key not in SHOT_NUMBERS and not _is_reading(key):
                raise MeasureError(i18n.t("{path}: unknown reading '{key}' in {shot_table} trial {n}; it takes "
                                          "wheel_rps, hood_deg, marks_<unit>, frames, fps", path=mf.path, key=key,
                                          n=i + 1, shot_table="[[shot]]"))


def _text(mf: MeasureFile, table: dict, key: str) -> str | None:
    if key not in table:
        return None
    v = table[key]
    if not isinstance(v, str):
        raise MeasureError(i18n.t("{path}: {shot_setup_table} {key} must be text, not {value}", path=mf.path,
                                  key=key, value=repr(v), shot_setup_table="[shot_setup]"))
    return v


@dataclass(frozen=True)
class _Inputs:
    """The shots' setup as a run would use it (its ball file and friction file applied, a launcher file passed
    over) and what the fit needs to know of it."""
    setup: Setup
    provenance: dict[str, Provenance]  # "ball.stiffness_n" -> the file it came from, as Setup.provenance
    ball_file: Path | None  # the ball file applied, resolved
    setup_ball: Path | None  # the file the setup's own [ball] measured names, resolved
    files: tuple[Path, ...]  # every file read, resolved (for the cache)


def _open_named(name, base: Path, where: str, key: str, kinds: tuple[str, ...], needs: str):
    """The file `key = name` names, opened as a run opens it; None when it is a launcher file (perhaps this one:
    applying it would go round in a circle)."""
    if not isinstance(name, str):
        return None  # the setup's own error, given when a run loads it
    found = open_file(name, base, where, key, kinds + ("launcher",), needs)
    return None if found.kind == "launcher" else found


def _load_setup(mf: MeasureFile, table: dict) -> _Inputs:
    """The shots' setup with its measurement files applied the way a run applies them (use.apply_ball and
    use.apply_wheels), except a launcher file, which is passed over; `[shot_setup] ball` takes the place of the
    setup's own ball file."""
    name = _text(mf, table, "setup")
    if name is None:
        raise MeasureError(i18n.t("{path}: {shot_setup_table} is missing required key 'setup': the launcher setup "
                                  "file the shots were taken on", path=mf.path, shot_setup_table="[shot_setup]"))
    path = mf.path.parent / name
    where = f"{mf.path}: [shot_setup] setup = \"{name}\""
    if not path.is_file():
        raise MeasureError(i18n.t("{where}: no such file (looked in {path})", where=where, path=path.resolve()))
    try:
        raw = tomltext.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, OSError) as e:
        raise MeasureError(i18n.t("{where}: {error}", where=where, error=e)) from None
    files = [mf.path.resolve(), path.resolve()]
    raw, provenance = dict(raw), {}
    named = {}  # section -> the file its `measured` names, as written
    for section in ("ball", "wheels"):
        t = raw.get(section)
        if isinstance(t, dict) and "measured" in t:
            named[section] = t["measured"]
            raw[section] = {k: v for k, v in t.items() if k != "measured"}

    ball_name = _text(mf, table, "ball")
    if ball_name is not None:
        ball_at = (mf.path.parent, f"{mf.path}: [shot_setup]", "ball", ball_name)
    elif _open_named(named.get("ball"), path.parent, f"{path}: [ball]", "measured", ("ball",), i18n.N_("a ball")):
        ball_at = (path.parent, f"{path}: [ball]", "measured", named["ball"])
    else:
        ball_at = None
    ball_file = None
    if ball_at is not None:
        base, at, key, file_name = ball_at
        raw["ball"], got = apply_ball(raw.get("ball", {}), file_name, at, base=base, key=key, launcher=False)
        provenance |= {f"ball.{k}": p for k, p in got.items()}
        ball_file = (base / file_name).resolve()
        files.append(ball_file)
    if _open_named(named.get("wheels"), path.parent, f"{path}: [wheels]", "measured", ("friction",),
                   i18n.N_("a wheel")):
        raw["wheels"], got = apply_wheels(raw.get("wheels", {}), named["wheels"], f"{path}: [wheels]",
                                          base=path.parent)
        provenance |= {f"wheels.{k}": p for k, p in got.items()}
        files.append((path.parent / named["wheels"]).resolve())

    setup_ball = named.get("ball")
    setup_ball = (path.parent / setup_ball).resolve() if isinstance(setup_ball, str) else None
    try:
        setup = load_setup(raw)[0]
    except LauncherConfigError as e:
        raise MeasureError(i18n.t("{where}: {error}", where=where, error=e)) from None
    return _Inputs(setup=setup, provenance=provenance, ball_file=ball_file, setup_ball=setup_ball,
                   files=tuple(files))


def _shots(mf: MeasureFile, setup: Setup, table: dict) -> list[_Shot]:
    rows = mf.trials["shot"]
    here = f"{mf.path}: [shot_setup]"
    shots = []
    for i, row in enumerate(rows):
        where = i18n.t("{path}: {shot_table} trial {n}", path=mf.path, n=i + 1, shot_table="[[shot]]")

        def either(read):  # the shot's own reading, else [shot_setup]'s
            v = read(row, where)
            return read(table, here) if v is None else v

        rps = _number(row, "wheel_rps", where)
        if rps is None:
            raise MeasureError(i18n.t("{where} has no wheel_rps: the wheel speed it was shot at (rotations per "
                                      "second)", where=where))
        frames = reading(row, "frames", where=where)
        marks = either(lambda t, w: reading(t, "length", "marks", where=w, required=False))
        if marks is None:
            raise MeasureError(i18n.t("{where} has no marks: give the tape marks' spacing once in {shot_setup_table} "
                                      "or in the shot, as marks_<unit>", where=where,
                                      shot_setup_table="[shot_setup]"))
        fps = either(lambda t, w: _number(t, "fps", w))
        if fps is None:
            raise MeasureError(i18n.t("{where} has no fps: give the camera's frame rate once in {shot_setup_table} "
                                      "or in the shot ({fps_setting})", where=where, shot_setup_table="[shot_setup]",
                                      fps_setting="fps = 240"))
        for name, v in (("wheel_rps", rps), ("frames", frames), ("marks", marks), ("fps", fps)):
            if v <= 0:
                raise MeasureError(i18n.t("{where}: {name} must be above 0, not {value}", where=where, name=name,
                                          value=f"{v:g}"))
        hood = either(lambda t, w: _number(t, "hood_deg", w))
        if hood is None:
            hood = setup.hood.exit_angle_deg
        else:
            try:
                Launcher(dataclasses.replace(setup, hood=dataclasses.replace(setup.hood, exit_angle_deg=hood)))
            except LauncherConfigError as e:
                raise MeasureError(i18n.t("{where}: hood_deg {hood} doesn't fit the setup's hood: {error}",
                                          where=where, hood=f"{hood:g}", error=e)) from None
        shots.append(_Shot(wheel_rps=rps, hood_deg=hood, frames=frames, speed=marks * fps / frames))
    return shots


# ------------------------------------------------------------------------------------------------------ the search

def _search(cost) -> float:
    """The x in 0..1 with the lowest cost: a scan, then a golden-section search between the best point's neighbors."""
    ticks = [i / (SCAN - 1) for i in range(SCAN)]
    seen = {x: cost(x) for x in ticks}
    best = min(ticks, key=seen.get)
    i = ticks.index(best)
    a, b = ticks[max(i - 1, 0)], ticks[min(i + 1, SCAN - 1)]
    c, d = b - _GOLDEN * (b - a), a + _GOLDEN * (b - a)
    fc, fd = cost(c), cost(d)
    seen |= {c: fc, d: fd}
    while b - a > TOLERANCE:
        if fc < fd:
            b, d, fd = d, c, fc
            c = b - _GOLDEN * (b - a)
            fc = seen[c] = cost(c)
        else:
            a, c, fc = c, d, fd
            d = a + _GOLDEN * (b - a)
            fd = seen[d] = cost(d)
    return min(seen, key=seen.get)


def _band(cost, best: float, limit: float) -> tuple[float, float]:
    """The x in 0..1 either side of `best` whose cost stays at or under `limit`: the scan's points out to the first
    above it, then bisection between that point and the last under it (or the search limit if none rises above)."""
    ticks = [i / (SCAN - 1) for i in range(SCAN)]
    ends = []
    for side in (-1, 1):
        beyond = sorted((t for t in ticks if (t - best) * side > 0), key=lambda t: abs(t - best))
        inside, outside = best, None
        for t in beyond:
            if cost(t) > limit:
                outside = t
                break
            inside = t
        if outside is None:
            ends.append(0.0 if side < 0 else 1.0)
            continue
        for _ in range(BISECTIONS):
            mid = 0.5 * (inside + outside)
            inside, outside = (mid, outside) if cost(mid) <= limit else (inside, mid)
        ends.append(inside)
    return ends[0], ends[1]


def _rms(shots: list[_Shot], model: list[float]) -> float:
    errors = [1.0 if math.isnan(m) else (m - s.speed) / s.speed for s, m in zip(shots, model)]
    return math.sqrt(sum(e * e for e in errors) / len(errors))


def _at_edge(value: float, lo: float, hi: float) -> bool:
    return value <= lo * (1.0 + EDGE) or value >= hi * (1.0 - EDGE)


def fit(mf: MeasureFile) -> LauncherFit:
    """Fit the wheel's friction (the ball's squeeze measured) or else the ball's stiffness_n to a launcher file's
    shots (spec C8)."""
    if mf.kind != "launcher":
        raise MeasureError(i18n.t("{path} is a {kind} measurement: only a launcher file has shots to fit",
                                  path=mf.path, kind=mf.kind))
    if "shot" not in mf.trials:
        raise MeasureError(i18n.t("{path}: a launcher file needs its shots, each written as a {shot_table} table",
                                  path=mf.path, shot_table="[[shot]]"))
    table = mf.settings.get("shot_setup", {})
    _check_keys(mf, table, mf.trials["shot"])
    inputs = _load_setup(mf, table)
    setup = inputs.setup
    shots = _shots(mf, setup, table)
    warnings: list[str] = []
    why: list[str] = []

    squeezed = setup.ball.stiffness_n if "ball.stiffness_n" in inputs.provenance else None
    friction = setup.wheels.friction
    held = "ball.stiffness_n" if squeezed is not None else "wheels.friction"
    held_from = inputs.provenance.get(held)
    if held_from is not None and not held_from.good:
        reason, file = held_from.why.replace(": ", "; "), held_from.file.name
        if squeezed is not None:
            warnings.append(i18n.t("the ball's squeeze ({file}) isn't good enough: {reason}. The fit holds it, as a "
                                   "run does, so the fit isn't good until it is", file=file, reason=reason))
            why.append(i18n.t("the ball's squeeze isn't good enough: {reason}", reason=reason))
        else:
            warnings.append(i18n.t("the wheel's sled pull ({file}) isn't good enough: {reason}. The fit holds it, as "
                                   "a run does, so the fit isn't good until it is", file=file, reason=reason))
            why.append(i18n.t("the wheel's sled pull isn't good enough: {reason}", reason=reason))
    ball_name = _text(mf, table, "ball")
    if ball_name is not None and inputs.setup_ball not in (inputs.ball_file, mf.path.resolve()):
        if squeezed is not None:
            warnings.append(i18n.t("{shot_setup_table} {ball_setting} isn't the ball the setup names: name it in the "
                                   "setup's {ball_table} measured too, so a run uses the ball the shots were fit with",
                                   shot_setup_table="[shot_setup]", ball_setting="ball = \"{}\"".format(ball_name),
                                   ball_table="[ball]"))
        else:
            warnings.append(i18n.t("{shot_setup_table} {ball_setting} isn't the ball the setup names: name {file} in "
                                   "the setup's {ball_table} measured (it brings the ball file's numbers), so a run "
                                   "uses the ball the shots were fit with", file=mf.path.name,
                                   shot_setup_table="[shot_setup]", ball_setting="ball = \"{}\"".format(ball_name),
                                   ball_table="[ball]"))
    for i, s in enumerate(shots):
        if s.frames < GOOD_FRAMES:
            warnings.append(i18n.t("shot {n}: {frames} frames between the marks; {good} or more fits better", n=i + 1,
                                   frames=f"{s.frames:g}", good=GOOD_FRAMES))

    conditions = sorted({(s.wheel_rps, s.hood_deg) for s in shots})
    cache: dict[tuple[float, float], list[float]] = {}

    def model(k: float, f: float) -> list[float]:
        """Each shot's model horizontal exit speed at stiffness k and friction f."""
        if (k, f) not in cache:
            trial = dataclasses.replace(setup, ball=dataclasses.replace(setup.ball, stiffness_n=k),
                                        wheels=dataclasses.replace(setup.wheels, friction=f))
            by_condition = {c: horizontal_speed(trial, *c) for c in conditions}
            cache[(k, f)] = [by_condition[(s.wheel_rps, s.hood_deg)] for s in shots]
        return cache[(k, f)]

    if squeezed is not None:
        lo, hi = FRICTION_RANGE
        k = squeezed

        def value(x: float) -> float:
            return lo + (hi - lo) * x

        def speeds_at(x: float) -> list[float]:
            return model(k, value(x))
        unit, digits, scale = "", 2, 1.0
    else:
        lo, hi = (setup.ball.stiffness_n * r for r in STIFFNESS_RANGE)
        f = friction

        def value(x: float) -> float:
            return lo * (hi / lo) ** x

        def speeds_at(x: float) -> list[float]:
            return model(value(x), f)
        # in the Units setting, to a place coarser than the table's: 118 N, 26.5 lbf
        unit = " " + units.unit_name("force")
        digits = max(0, units.TABLE[units.current_system()]["force"].decimals - 1)
        scale = units.to_display(1.0, "force")
        warnings.append(i18n.translated(SQUEEZE_SENTENCE))

    def cost(x: float) -> float:
        return _rms(shots, speeds_at(x))

    best = _search(cost)
    rms = cost(best)
    resolution = math.sqrt(sum(max(1.0 / s.frames, RESOLUTION) ** 2 for s in shots) / len(shots))
    x_lo, x_hi = _band(cost, best, rms + resolution)
    fitted_value, band = value(best), (value(x_lo), value(x_hi))
    if squeezed is not None:
        f, fitted = fitted_value, ("friction",)
    else:
        k, fitted = fitted_value, ("stiffness_n",)
    speeds = model(k, f)

    def show(v: float) -> str:
        return f"{v * scale:.{digits}f}"

    nums = dict(value=show(fitted_value), low=show(band[0]), high=show(band[1]), unit=unit)
    if squeezed is None:
        band_text = i18n.t("stiffness {value}{unit}, anywhere from {low} to {high}{unit} fits your shots", **nums)
    else:
        band_text = i18n.t("wheel friction {value}{unit}, anywhere from {low} to {high}{unit} fits your shots", **nums)

    slow, fast = min(s.wheel_rps for s in shots), max(s.wheel_rps for s in shots)
    if fast < SECOND_SPEED * slow:
        at = i18n.t("{speed} rps", speed=f"{slow:g}") if slow == fast else \
            i18n.t("{slow} to {fast} rps", slow=f"{slow:g}", fast=f"{fast:g}")
        warnings.append(i18n.t("the shots are all at one wheel speed ({at}): shots at two or more wheel speeds check "
                               "the fit", at=at))
    if _at_edge(fitted_value, lo, hi):
        edge = dict(value=show(fitted_value), low=show(lo), high=show(hi), unit=unit)
        if squeezed is None:
            warnings.append(i18n.t("the ball's stiffness, {value}{unit}, is at the edge of what it tries: check your "
                                   "shots (it tries {low} to {high}{unit})", **edge))
        else:
            warnings.append(i18n.t("the wheel friction, {value}{unit}, is at the edge of what it tries: check your "
                                   "shots (it tries {low} to {high}{unit})", **edge))
        why.append(i18n.t("the fit is at the edge of what it tries"))
    if band[0] < (1.0 - BAND) * fitted_value or band[1] > (1.0 + BAND) * fitted_value:
        if squeezed is None:
            warnings.append(i18n.t("{band}: your shots hardly depend on the ball's stiffness at these wheel speeds: "
                                   "shoot at a higher wheel speed (where the ball's grip, not the wheel's speed, sets "
                                   "the exit speed)", band=band_text))
            why.append(i18n.t("the shots hardly depend on the ball's stiffness"))
        else:
            warnings.append(i18n.t("{band}: your shots hardly depend on the wheel friction at these wheel speeds: "
                                   "shoot at a higher wheel speed (where the ball's grip, not the wheel's speed, sets "
                                   "the exit speed)", band=band_text))
            why.append(i18n.t("the shots hardly depend on the wheel friction"))
    if rms >= GOOD_RMS:
        warnings.append(i18n.t("the model's horizontal speeds miss your shots by {rms} (root mean square); a good fit "
                               "is under {good}: check your shots and the launcher setup", rms=f"{rms:.1%}",
                               good=f"{GOOD_RMS:.0%}"))
        why.append(i18n.t("the model misses the shots by {rms}", rms=f"{rms:.0%}"))
        if all(math.isnan(m) or m < s.speed for s, m in zip(shots, speeds)):
            warnings.append(i18n.t("the model's ball can't go this fast at these wheel speeds: check the wheel speed "
                                   "you wrote and the mark spacing"))
    missed = [i + 1 for i, m in enumerate(speeds) if math.isnan(m)]
    if missed:
        warnings.append(i18n.tn("the model's ball doesn't leave the launcher for shot {shots}: check the setup's hood "
                                "gap and wheel", "the model's ball doesn't leave the launcher for shots {shots}: check "
                                "the setup's hood gap and wheel", len(missed), shots=", ".join(map(str, missed))))
    return LauncherFit(stiffness_n=k, friction=f, rms_error=rms,
                       per_shot=[(s.speed, m) for s, m in zip(shots, speeds)], fitted=fitted,
                       warnings=warnings, band=band, band_text=band_text, good=not why, why="; ".join(why),
                       ball_file=inputs.ball_file, inputs=inputs.files)
