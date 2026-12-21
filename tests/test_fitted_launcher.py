"""The fitted launcher (scrimmage/testrange/fitted.py): a Bench fit's table standing in for the launcher model on the
robot. Its shaft is the same ShaftModel; each ball takes the table's energy out of it over the table's contact time,
then leaves at the table's speed, angle and backspin."""

import math
from pathlib import Path

import pytest

from scrimmage.bench.fitfile import Fit, FitPoint
from scrimmage.launcher.inputs import load_setup
from scrimmage.launcher.model import FedBall
from scrimmage.testrange.fitted import FittedLauncher

SETUP = Path(__file__).resolve().parents[1] / "examples" / "launcher" / "hooded.toml"


def _point(rps, exit_speed, **kw):
    base = dict(rps=rps, hood_deg=None, exit_speed=exit_speed, exit_speed_sd=0.0, elevation_deg=50.0, yaw_deg=0.0,
                backspin_rps=10.0, contact_s=0.03, energy_j=3.0, counted=2, out_fraction=1.0)   # 3 J: above the exit's
    return FitPoint(**{**base, **kw})


def _fit(points):
    return Fit(path=Path("x.fit.toml"), idea="x.toml", idea_sha256="0" * 64, made="", scrimmage="0.1",
               lead_shaft="shooter", wheel_diameter=0.1016, shaft_inertia=0.002, hood="fixed", hood_curve=None,
               piece={"name": "ball", "diameter": 0.178, "mass": 0.142}, feed_speed=1.0, points=tuple(points))


FIT = _fit([_point(20.0, 4.0), _point(40.0, 6.0)])


def _launcher(fit=FIT):
    setup, _, _ = load_setup(SETUP)
    return FittedLauncher(setup, fit, external_bus=False), setup


def _spin_to(fl, rps, dt=1e-3):
    """Hold the shaft at rps (set directly: what the motor gets it to doesn't matter here)."""
    fl.shaft.speed = rps * 2 * math.pi


def _run(fl, seconds, voltage=0.0, dt=1e-3):
    out = []
    for _ in range(int(round(seconds / dt))):
        out += fl.step(dt, voltage)
    return out


def _feed(fl, setup, lane=0.0, entry_speed=1.0):
    return fl.insert(FedBall(available_at=fl.time, lane=lane, entry_speed=entry_speed, ball=setup.ball), fl.time)


def test_a_ball_exits_after_its_contact_time_at_the_tables_speed():
    fl, setup = _launcher()
    _spin_to(fl, 30.0)
    t0 = fl.time
    assert _feed(fl, setup) is None and fl.in_contact() == 1
    shots = _run(fl, 0.05)
    assert len(shots) == 1 and shots[0].status == "launched"
    assert 0.029 <= shots[0].t_exit - t0 <= 0.032
    assert shots[0].speed == pytest.approx(5.0, rel=0.01)
    assert shots[0].launch_deg == pytest.approx(50.0) and shots[0].spin == pytest.approx(2 * math.pi * 10.0)
    e = shots[0].energy
    assert e.from_shaft + e.entry_kinetic == pytest.approx(e.exit_linear + e.exit_spin + e.potential + e.slip_loss
                                                           + e.hysteresis_loss)
    assert fl.in_contact() == 0


def test_a_shot_takes_its_energy_out_of_the_shaft():
    """The work the load does over the pass is the table's energy, and the loaded shaft ends slower. (Its kinetic
    energy isn't compared: at 0 V the motor's back-EMF brakes a faster shaft harder.)"""
    a, setup = _launcher()
    b, _ = _launcher()
    for fl in (a, b):
        _spin_to(fl, 30.0)
    _feed(a, setup)
    shots = _run(a, 0.05)
    _run(b, 0.05)
    assert shots[0].energy.from_shaft == pytest.approx(3.0, rel=0.02)
    assert a.shaft.speed < b.shaft.speed


def test_two_balls_in_contact_both_load_the_shaft():
    one, setup = _launcher()
    two, _ = _launcher()
    for fl in (one, two):
        _spin_to(fl, 30.0)
    _feed(one, setup)
    _feed(two, setup, lane=-0.1)
    _run(two, 0.005)
    _feed(two, setup, lane=0.1)
    shots_two = _run(two, 0.06)
    _run(one, 0.065)
    assert len(shots_two) == 2
    assert shots_two[1].t_exit - shots_two[0].t_exit == pytest.approx(0.005, abs=1.5e-3)
    assert two.shaft.speed < one.shaft.speed       # the second ball took its energy too


def test_outside_the_table_is_noted_once():
    fl, setup = _launcher()
    shots = []
    for _ in range(3):
        _spin_to(fl, 60.0)
        _feed(fl, setup)
        shots += _run(fl, 0.05)
    assert [s.speed for s in shots] == pytest.approx([6.0] * 3)
    notes = fl.notes()
    assert len(notes) == 1 and "60" in notes[0] and "40" in notes[0]


def test_a_table_point_with_nothing_out_doesnt_shoot():
    fl, setup = _launcher(_fit([_point(20.0, 4.0), _point(40.0, math.nan, counted=0, out_fraction=0.0)]))
    _spin_to(fl, 30.0)
    _feed(fl, setup)
    shots = _run(fl, 0.05)
    assert len(shots) == 1 and shots[0].status == "none_out"


def test_a_point_no_ball_touched_still_ends_and_says_so():
    """make_fit writes contact_s and energy_j NaN where no counting piece touched the wheel: a ball interpolated
    with that point ends within the launcher model's JAM_TIME (none_out: the Bench had none out there, for whatever
    reason, so it isn't called a jam), never stays in contact, and the run's notes say so."""
    nothing = _point(40.0, math.nan, contact_s=math.nan, energy_j=math.nan, counted=0, out_fraction=0.0)
    fl, setup = _launcher(_fit([_point(20.0, 4.0), nothing]))
    _spin_to(fl, 30.0)
    _feed(fl, setup)
    shots = _run(fl, 0.6)
    assert len(shots) == 1 and shots[0].status == "none_out" and fl.in_contact() == 0
    notes = fl.notes()
    assert any("none of the Bench's balls got out" in n and "wasn't shot" in n for n in notes)
    assert not any("jam" in n for n in notes)


def test_a_wheel_slower_than_the_fit_doesnt_shoot_and_says_so_without_calling_it_a_jam():
    """Below the fit's slowest point the Bench never tried it: the ball isn't shot (status too_slow, turned away at
    once), and the note says the wheel was too slow, not that the ball jammed."""
    fl, setup = _launcher()
    _spin_to(fl, 0.0)
    shot = _feed(fl, setup)
    assert shot is not None and shot.status == "too_slow" and fl.in_contact() == 0
    assert _run(fl, 0.6) == []
    notes = fl.notes()
    assert len(notes) == 1 and "0 rps" in notes[0] and "20 rps" in notes[0] and "wasn't shot" in notes[0]
    assert not any("jam" in n for n in notes)


def test_a_wheel_just_under_the_fits_slowest_shoots_at_its_numbers():
    fl, setup = _launcher()
    _spin_to(fl, 19.5)                              # within SLOW_TOLERANCE of the 20 rps point
    assert _feed(fl, setup) is None
    shots = _run(fl, 0.05)
    assert len(shots) == 1 and shots[0].status == "launched" and shots[0].speed == pytest.approx(4.0)
