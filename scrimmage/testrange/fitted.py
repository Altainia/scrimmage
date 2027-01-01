"""The fitted launcher: a Bench fit's table (bench/fitfile.py) standing in for the launcher model on the robot, when the
config's [shooter] names one (`fit = "..."`). Spec: d63ee2d:docs/superpowers/specs/2026-12-21-bench-fit-design.md,
section 3.

It has the members the range uses of launcher.model.Launcher, so Shooter, the ball path and the launch read it the
same way. The shaft is the same ShaftModel (the part's motor, count, gearing and inertia; the world's bus). A ball fed
in takes the table's numbers at the wheel's speed as it meets it: for the table's contact time it loads the shaft with
a torque that takes the table's energy out of it (energy / (contact x the shaft's speed then), so the work over the
pass is the table's energy at whatever speed the shaft runs), then it leaves at the table's speed, elevation, yaw and
backspin, at the hood angle of that moment. A table point with nothing out (the Bench's balls jammed, escaped or
stalled there: the table doesn't say which) ends the ball unshot, "none_out"; a wheel slower than the fit's slowest
point turns the ball away unshot, "too_slow". Neither is called a jam: the launcher model's "jammed" is a ball it
saw stall, which the table never shows.
"""

from __future__ import annotations

import dataclasses
import math
from dataclasses import dataclass
from pathlib import Path

from .. import i18n
from ..checks import worded
from ..bench.fitfile import Fit, FitError, Shot, idea_sha256, load_fit
from ..launcher.inputs import Setup
from ..launcher.model import JAM_TIME, Energy, ExitedBall, FedBall
from ..launcher.shaft import ShaftModel

SUBSTEP = 1e-3               # s, the longest step while a ball is in contact
MIN_OMEGA = 1.0              # rad/s: the load torque's speed floor (a stopped wheel takes no energy anyway)
LOW_OUT = 0.9                # a table point where fewer of the Bench's balls got out than this is noted
SLOW_TOLERANCE = 0.05        # a wheel slower than the fit's slowest point by more than this share isn't shot at all
FEED_SPREAD = 0.5            # a feed this much faster or slower than the fit's is noted
WHEEL_TOL = 0.02             # the part's wheel diameter against the fit's: an error beyond this
BALL_DIAMETER_TOL = 0.03     # the range's ball against the fit's piece: errors beyond these
BALL_MASS_TOL = 0.10
INERTIA_TOL = 0.20           # the part's shaft inertia against the fit's: a warning beyond this
REFUSED = ("setup", "wheels", "hood")   # the launcher model's inputs, which a fit replaces


def _past(rps: float, edge: float) -> str:
    """rps for a note that says it is past the fit's edge: to as many places as keep it from reading as the edge."""
    for places in range(4):
        shown = f"{rps:.{places}f}"
        if float(shown) != edge:
            return shown
    return f"{rps:g}"


def _off(a: float, b: float) -> float:
    return abs(a - b) / abs(b) if b else math.inf


def check_fit_ball(fit: Fit, ball, name: str) -> None:
    """The range's ball against the fit's piece: a ValueError beyond BALL_DIAMETER_TOL or BALL_MASS_TOL (`name`, the
    fit file's)."""
    piece = fit.piece
    if (_off(ball.diameter, piece["diameter"]) > BALL_DIAMETER_TOL
            or _off(ball.mass, piece["mass"]) > BALL_MASS_TOL):
        raise ValueError(i18n.t("fit {name} is for a {fd} m, {fm} kg ball ({piece}), but the range's ball is "
                                "{bd} m, {bm} kg: the table is that ball's; fit the idea with the range's ball",
                                name=name, fd=f"{piece['diameter']:g}", fm=f"{piece['mass']:g}",
                                piece=piece.get("name", "?"), bd=f"{ball.diameter:g}", bm=f"{ball.mass:g}"))


def idea_warnings(fit: Fit, name: str) -> list[str]:
    """What the fit's idea file says of the fit: gone, or changed since it was fitted (`name`, the fit file's)."""
    warnings: list[str] = []
    idea = fit.idea_path
    try:
        text = idea.read_text(encoding="utf-8")
    except OSError:
        warnings.append(worded(lambda name=name, fit=fit: i18n.t(
            "fit {name}'s idea {idea} isn't there: the fit still runs, but can't be made again from it", name=name,
            idea=fit.idea)))
    else:
        if idea_sha256(text) != fit.idea_sha256:
            warnings.append(worded(lambda name=name, fit=fit: i18n.t(
                "the idea {idea} changed since it was fitted into {name}: fit it again", idea=fit.idea, name=name)))
    return warnings


def parse_fit(sec: dict, params: dict, ball, cfg_dir: Path | None) -> tuple[Fit, tuple[str, ...]]:
    """[shooter] fit: the fit file, read and checked against the launcher part's parameters and the range's ball,
    and the warnings it gives (spec section 3). A ValueError (its words after "[shooter] ") for a fit that can't
    shoot this robot's ball with this part."""
    for key in REFUSED:
        if key in sec:
            shown = key if key == "setup" else f"[{key}]"
            raise ValueError(i18n.t("with fit, the Bench idea is the shooter: remove {key}", key=shown))
    ref = sec["fit"]
    if not isinstance(ref, str):
        raise ValueError(i18n.t("fit must be a path to a Bench fit file, not {ref}", ref=repr(ref)))
    path = Path(cfg_dir if cfg_dir is not None else ".") / ref
    try:
        fit = load_fit(path)
    except FitError as e:
        raise ValueError(str(e)) from None
    except OSError as e:
        raise ValueError(i18n.t("fit: can't read {path}: {error}", path=path, error=e.strerror)) from None
    name = path.name
    wheel = params["wheel_diameter"]
    warnings: list[str] = []
    if not math.isfinite(fit.wheel_diameter):      # make_fit's, for a lead shaft with no wheel
        warnings.append(worded(lambda name=name, wheel=wheel: i18n.t(
            "fit {name}'s lead shaft has no wheel, so the launcher part's wheel_diameter ({wheel} m) can't be checked "
            "against the idea's", name=name, wheel=f"{wheel:g}")))
    elif _off(wheel, fit.wheel_diameter) > WHEEL_TOL:
        raise ValueError(i18n.t("fit {name} was made with a {fitted} m wheel, but the launcher part's wheel_diameter "
                                "is {wheel} m: the table's speeds are that wheel's", name=name,
                                fitted=f"{fit.wheel_diameter:g}", wheel=f"{wheel:g}"))
    check_fit_ball(fit, ball, name)
    if fit.hood != params["hood"]:
        raise ValueError(i18n.t("fit {name} has {fitted} hood but the launcher part has {hood}: fit the idea {how}, or "
                                "set the part's hood to match", name=name,
                                fitted=(i18n.t("an articulated") if fit.hood == "articulated" else i18n.t("a fixed")),
                                hood=f'hood = "{params["hood"]}"',
                                how=(i18n.t("with --hood") if params["hood"] == "articulated"
                                     else i18n.t("without --hood"))))
    if fit.hood == "articulated" and fit.hood_range is not None:
        lo, hi = params["hood_range"]
        a, b = fit.hood_range
        if lo < a - 1e-9 or hi > b + 1e-9:
            warnings.append(worded(lambda name=name, a=a, b=b, lo=lo, hi=hi: i18n.t(
                "fit {name} was made at hood angles {a}° to {b}°, but the part's hood_range is {lo}° to {hi}°: beyond "
                "the fit, a shot uses the nearest angle's numbers", name=name, a=f"{a:g}", b=f"{b:g}", lo=f"{lo:g}",
                hi=f"{hi:g}")))
    inertia = params["wheel_moi"] + params["added_moi"]
    if _off(inertia, fit.shaft_inertia) > INERTIA_TOL:
        warnings.append(worded(lambda name=name, inertia=inertia, fit=fit: i18n.t(
            "fit {name}'s shafts have {fitted} kg m² of inertia, the launcher part's {inertia} (wheel_moi + "
            "added_moi): the robot's wheel will dip by a different amount per shot", name=name,
            fitted=f"{fit.shaft_inertia:g}", inertia=f"{inertia:g}")))
    warnings += idea_warnings(fit, name)
    return fit, tuple(warnings)


@dataclass
class _Pass:
    index: int
    fed: FedBall
    t_enter: float
    shot: Shot
    elapsed: float = 0.0
    from_shaft: float = 0.0


class FittedLauncher:
    """Balls through a Bench fit's table, all loading one shaft. Stepped by motor voltage, as Launcher is."""

    def __init__(self, setup: Setup, fit: Fit, external_bus: bool = True):
        self.setup = setup
        self.fit = fit
        self.shaft = ShaftModel(setup.shaft, None if external_bus else setup.battery)
        self.r_wheel = setup.wheels.diameter / 2.0
        self.r_path = self.r_wheel + setup.hood.gap / 2.0
        self.exit_angle_deg = setup.hood.exit_angle_deg
        self.time = 0.0
        self._count = 0
        self._active: list[_Pass] = []
        self._done: list[ExitedBall] = []
        self._noted: dict[str, str] = {}      # one note per kind, the first time

    # -- what the range reads -------------------------------------------------------------------------------------
    def default_dt(self) -> float:
        return SUBSTEP

    def in_contact(self) -> int:
        return len(self._active)

    def positions(self) -> list[tuple[int, float, float]]:
        """(index, lane, s): s grows at the ball's exit speed from its entry (how far in it is, for the ball path's
        spacing)."""
        return [(p.index, p.fed.lane, p.elapsed * (p.shot.exit_speed if p.shot.exit_speed == p.shot.exit_speed
                                                   else 1.0)) for p in self._active]

    def set_hood_angle(self, exit_angle_deg: float) -> None:
        self.exit_angle_deg = float(exit_angle_deg)

    def notes(self, lang: str | None = None) -> list[str]:
        return list(self._noted.values())

    # -- balls ----------------------------------------------------------------------------------------------------
    def _hood(self) -> float | None:
        return self.exit_angle_deg if self.fit.hood == "articulated" else None

    def _note(self, kind: str, text: str) -> None:
        self._noted.setdefault(kind, text)

    def _look(self, rps: float) -> Shot:
        shot = self.fit.at(rps, self._hood())
        lo, hi = self.fit.rps_range
        if "rps_high" in shot.clamped:
            self._note("rps_high", i18n.t("the shooter ran at {rps} rps, above the {top} rps the Bench fit was made "
                                          "to; the shot used the {top} rps numbers", rps=_past(rps, hi),
                                          top=f"{hi:g}"))
        if "rps_low" in shot.clamped:
            self._note("rps_low", i18n.t("the shooter ran at {rps} rps, below the {low} rps the Bench fit was made "
                                         "to; the shot used the {low} rps numbers", rps=_past(rps, lo), low=f"{lo:g}"))
        if self.fit.hood_range is not None and ("hood_high" in shot.clamped or "hood_low" in shot.clamped):
            a, b = self.fit.hood_range
            self._note("hood", i18n.t("the hood was at {angle}°, outside the {low}° to {high}° the Bench fit was "
                                      "made at; the shot used the nearest", angle=f"{self.exit_angle_deg:.0f}",
                                      low=f"{a:g}", high=f"{b:g}"))
        if not math.isfinite(shot.exit_speed):
            self._note("none_out", i18n.t("a ball reached the shooter at {rps} rps, where none of the Bench's balls "
                                          "got out, so it wasn't shot", rps=f"{rps:.0f}"))
        if not math.isfinite(shot.contact_s):        # no ball met the wheel there: it sits in the shooter, as a jam's does
            shot = dataclasses.replace(shot, contact_s=JAM_TIME)
        if not math.isfinite(shot.energy_j):
            shot = dataclasses.replace(shot, energy_j=0.0)
        if shot.out_fraction < LOW_OUT and shot.exit_speed == shot.exit_speed:
            self._note("out", i18n.t("a shot at {rps} rps is where only {share} of the Bench's balls got out",
                                     rps=f"{rps:.0f}", share=f"{shot.out_fraction:.0%}"))
        return shot

    def insert(self, fed: FedBall, t: float) -> ExitedBall | None:
        """Feed a ball: it is in contact from now (None), or, for a wheel slower than any the fit tried, turned away
        at once: its ExitedBall, status "too_slow" (the Bench never saw that speed, so the table says nothing about
        it; a wheel at rest doesn't throw a ball). A wheel turning backward turns it away too: the launcher model
        pushes it back out."""
        rps = self.shaft.speed / (2.0 * math.pi)
        low = self.fit.rps_range[0]
        if rps < -0.5:
            self._note("backward", i18n.t("a ball reached the shooter with its wheel turning backward ({rps} rps), "
                                          "so it wasn't shot", rps=f"{rps:.0f}"))
        elif rps < (1.0 - SLOW_TOLERANCE) * low:
            self._note("too_slow", i18n.t("a ball reached the shooter with its wheel at {rps} rps, slower than the "
                                          "{low} rps the Bench fit starts at, so it wasn't shot; spin the wheel up "
                                          "before feeding, or fit the idea down to slower speeds",
                                          rps=f"{abs(rps):.0f}", low=f"{low:g}"))
        if rps < (1.0 - SLOW_TOLERANCE) * low:
            index = self._count
            self._count += 1
            m = fed.ball.mass
            nan = math.nan
            energy = Energy(0.0, 0.5 * m * fed.entry_speed ** 2, nan, nan, 0.0, 0.0, 0.0)
            return ExitedBall(index=index, status="too_slow", t_enter=t, t_exit=nan, speed=nan, spin=nan,
                              launch_deg=nan, yaw_deg=nan, lane=fed.lane, energy=energy)
        feed = self.fit.feed_speed
        if feed > 0.0 and abs(fed.entry_speed - feed) > FEED_SPREAD * feed:
            self._note("feed", i18n.t("balls reached the shooter at {speed} m/s; the Bench fed them at {feed} m/s, "
                                      "so the robot's shots may differ from the Bench's",
                                      speed=f"{fed.entry_speed:.1f}", feed=f"{feed:.1f}"))
        self._active.append(_Pass(index=self._count, fed=fed, t_enter=t, shot=self._look(rps)))
        self._count += 1
        return None

    def _finish(self, p: _Pass) -> ExitedBall:
        s, ball = p.shot, p.fed.ball
        m, r = ball.mass, ball.diameter / 2.0
        entry = 0.5 * m * p.fed.entry_speed ** 2
        if s.exit_speed != s.exit_speed:           # NaN: nothing got out at this point on the Bench
            energy = Energy(from_shaft=p.from_shaft, entry_kinetic=entry, exit_linear=0.0, exit_spin=0.0,
                            potential=0.0, slip_loss=p.from_shaft + entry, hysteresis_loss=0.0)
            return ExitedBall(index=p.index, status="none_out", t_enter=p.t_enter, t_exit=math.nan, speed=math.nan,
                              spin=math.nan, launch_deg=math.nan, yaw_deg=math.nan, lane=p.fed.lane, energy=energy)
        spin = s.backspin_rps * 2.0 * math.pi
        linear = 0.5 * m * s.exit_speed ** 2
        rot = 0.5 * ball.inertia_factor * m * r * r * spin ** 2
        given = p.from_shaft
        # the identity holds: what the table's exit has beyond the shaft's work and the entry is counted from the shaft
        loss = given + entry - linear - rot
        if loss < 0.0:
            given -= loss
            loss = 0.0
        energy = Energy(from_shaft=given, entry_kinetic=entry, exit_linear=linear, exit_spin=rot, potential=0.0,
                        slip_loss=loss, hysteresis_loss=0.0)
        return ExitedBall(index=p.index, status="launched", t_enter=p.t_enter, t_exit=p.t_enter + p.elapsed,
                          speed=s.exit_speed, spin=spin, launch_deg=s.elevation_deg, yaw_deg=s.yaw_deg,
                          lane=p.fed.lane, energy=energy)

    def _substep(self, h: float, voltage: float) -> None:
        omega = abs(self.shaft.speed)
        load = 0.0
        shares = []
        for p in self._active:
            left = max(p.shot.contact_s - p.elapsed, 0.0)
            dt = min(h, left)
            if p.shot.contact_s > 0.0 and dt > 0.0:
                tau = p.shot.energy_j / (p.shot.contact_s * max(omega, MIN_OMEGA)) * (dt / h)
            else:
                tau = 0.0
            shares.append(tau)
            load += tau
        most = self.shaft.inertia * omega / h      # never more than stops the shaft in this substep
        if load > most > 0.0:
            shares = [x * most / load for x in shares]
            load = most
        elif omega == 0.0:
            shares, load = [0.0] * len(shares), 0.0
        self.shaft.step(h, voltage, math.copysign(load, self.shaft.speed) if self.shaft.speed else 0.0)
        mean_omega = 0.5 * (omega + abs(self.shaft.speed))
        still = []
        for p, tau in zip(self._active, shares):
            p.from_shaft += tau * mean_omega * h
            p.elapsed += h
            if p.elapsed >= p.shot.contact_s - 1e-12:
                self._done.append(self._finish(p))
            else:
                still.append(p)
        self._active = still
        self.time += h

    def step(self, dt: float, voltage: float) -> list[ExitedBall]:
        """Advance dt seconds with `voltage` on the shooter motor; the balls that finished in this step."""
        if dt <= 0.0:
            return []
        if not self._active:
            self.shaft.step(dt, voltage, 0.0)
            self.time += dt
        else:
            n = max(1, math.ceil(dt / SUBSTEP - 1e-9))
            h = dt / n
            for _ in range(n):
                if self._active:
                    self._substep(h, voltage)
                else:
                    self.shaft.step(h, voltage, 0.0)
                    self.time += h
        done, self._done = self._done, []
        return done
