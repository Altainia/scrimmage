"""The fitted launcher: a Bench fit's table (bench/fitfile.py) standing in for the launcher model on the robot, when the
config's [shooter] names one (`fit = "..."`). Spec: docs/superpowers/specs/2026-12-21-bench-fit-design.md, section 3.

It has the members the range uses of launcher.model.Launcher, so Shooter, the ball path and the launch read it the
same way. The shaft is the same ShaftModel (the part's motor, count, gearing and inertia; the world's bus). A ball fed
in takes the table's numbers at the wheel's speed as it meets it: for the table's contact time it loads the shaft with
a torque that takes the table's energy out of it (energy / (contact x the shaft's speed then), so the work over the
pass is the table's energy at whatever speed the shaft runs), then it leaves at the table's speed, elevation, yaw and
backspin, at the hood angle of that moment. A table point with nothing out makes a jam.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .. import i18n
from ..bench.fitfile import Fit, Shot
from ..launcher.inputs import Setup
from ..launcher.model import Energy, ExitedBall, FedBall
from ..launcher.shaft import ShaftModel

SUBSTEP = 1e-3               # s, the longest step while a ball is in contact
MIN_OMEGA = 1.0              # rad/s: the load torque's speed floor (a stopped wheel takes no energy anyway)
LOW_OUT = 0.9                # a table point where fewer of the Bench's balls got out than this is noted
FEED_SPREAD = 0.5            # a feed this much faster or slower than the fit's is noted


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
                                          "to; the shot used the {top} rps numbers", rps=f"{rps:.0f}",
                                          top=f"{hi:g}"))
        if "rps_low" in shot.clamped:
            self._note("rps_low", i18n.t("the shooter ran at {rps} rps, below the {low} rps the Bench fit was made "
                                         "to; the shot used the {low} rps numbers", rps=f"{rps:.0f}", low=f"{lo:g}"))
        if self.fit.hood_range is not None and ("hood_high" in shot.clamped or "hood_low" in shot.clamped):
            a, b = self.fit.hood_range
            self._note("hood", i18n.t("the hood was at {angle}°, outside the {low}° to {high}° the Bench fit was "
                                      "made at; the shot used the nearest", angle=f"{self.exit_angle_deg:.0f}",
                                      low=f"{a:g}", high=f"{b:g}"))
        if shot.out_fraction < LOW_OUT and shot.exit_speed == shot.exit_speed:
            self._note("out", i18n.t("a shot at {rps} rps is where only {share} of the Bench's balls got out",
                                     rps=f"{rps:.0f}", share=f"{shot.out_fraction:.0%}"))
        return shot

    def insert(self, fed: FedBall, t: float) -> ExitedBall | None:
        """Feed a ball: it is in contact from now. Never turned away (None)."""
        rps = abs(self.shaft.speed) / (2.0 * math.pi)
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
            return ExitedBall(index=p.index, status="jammed", t_enter=p.t_enter, t_exit=math.nan, speed=math.nan,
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
