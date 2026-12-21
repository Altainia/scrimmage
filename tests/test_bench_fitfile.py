"""The Bench fit file (scrimmage/bench/fitfile.py): its data, reading and writing, and the table lookup the robot's
fitted shooter uses."""

import dataclasses
import math
from pathlib import Path

import pytest

from scrimmage.bench.fitfile import Fit, FitError, FitPoint, load_fit, write_fit


def _point(rps, exit_speed, hood=None, **kw):
    base = dict(rps=rps, hood_deg=hood, exit_speed=exit_speed, exit_speed_sd=0.05, elevation_deg=50.0, yaw_deg=0.0,
                backspin_rps=10.0, contact_s=0.03, energy_j=1.0, counted=2, out_fraction=1.0)
    return FitPoint(**{**base, **kw})


def _fit(points, hood="fixed", path=Path("x.fit.toml")):
    return Fit(path=path, idea="hooded.toml", idea_sha256="ab" * 32, made="2026-12-21T12:00:00", scrimmage="0.1",
               lead_shaft="shooter", wheel_diameter=0.1016, shaft_inertia=0.002, hood=hood,
               hood_curve="hood" if hood == "articulated" else None,
               piece={"name": "2020-power-cell", "diameter": 0.178, "mass": 0.142}, feed_speed=1.0,
               points=tuple(points))


def test_a_fit_round_trips_through_its_file(tmp_path):
    f = _fit([_point(20.0, 4.0), _point(40.0, math.nan, out_fraction=0.0, counted=0)], path=tmp_path / "a.fit.toml")
    write_fit(f, f.path)
    back = load_fit(f.path)
    assert dataclasses.replace(back, points=()) == dataclasses.replace(f, points=())
    assert back.points[0] == f.points[0]
    assert math.isnan(back.points[1].exit_speed) and back.points[1].counted == 0


def test_lookup_between_points_is_linear():
    f = _fit([_point(20.0, 4.0), _point(40.0, 6.0, elevation_deg=54.0)])
    shot = f.at(30.0)
    assert shot.exit_speed == pytest.approx(5.0) and shot.elevation_deg == pytest.approx(52.0)
    assert shot.clamped == ()


def test_lookup_outside_the_table_holds_its_edge():
    f = _fit([_point(20.0, 4.0), _point(40.0, 6.0)])
    assert f.at(50.0).exit_speed == pytest.approx(6.0) and f.at(50.0).clamped == ("rps_high",)
    assert f.at(5.0).exit_speed == pytest.approx(4.0) and f.at(5.0).clamped == ("rps_low",)
    assert f.rps_range == (20.0, 40.0) and f.hood_range is None


def test_an_articulated_fit_is_bilinear_in_speed_and_angle():
    f = _fit([_point(20.0, 4.0, 40.0), _point(40.0, 6.0, 40.0), _point(20.0, 5.0, 60.0), _point(40.0, 9.0, 60.0)],
             hood="articulated")
    assert f.at(30.0, 50.0).exit_speed == pytest.approx((4 + 6 + 5 + 9) / 4)
    assert f.at(30.0, 70.0).clamped == ("hood_high",)
    assert f.hood_range == (40.0, 60.0)


def test_a_point_with_nothing_out_has_no_exit_speed():
    f = _fit([_point(20.0, 4.0), _point(40.0, math.nan, counted=0, out_fraction=0.0)])
    assert math.isnan(f.at(30.0).exit_speed)
    assert f.at(20.0).exit_speed == pytest.approx(4.0)        # exactly on a good point: no NaN corner used


def test_a_ragged_grid_is_refused(tmp_path):
    f = _fit([_point(20.0, 4.0, 40.0), _point(40.0, 6.0, 40.0), _point(20.0, 5.0, 60.0)], hood="articulated",
             path=tmp_path / "r.fit.toml")
    write_fit(f, f.path)
    with pytest.raises(FitError, match="every speed"):
        load_fit(f.path)
