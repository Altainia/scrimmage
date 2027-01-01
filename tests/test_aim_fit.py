"""`scrimmage launcher aim` with a fitted shooter ([shooter] fit): the table's shots come from the Bench fit, flown by
the flight model. Spec: d63ee2d:docs/superpowers/specs/2026-12-21-bench-fit-design.md, section 4."""

from __future__ import annotations

from pathlib import Path

import math

import pytest

from scrimmage.bench.fitfile import load_fit
from scrimmage.launcher.flight import fly
from scrimmage.launcher.model import Energy, ExitedBall
from scrimmage.testrange import aim

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "configs" / "fastmode_range_fit.toml"
FIT = load_fit(ROOT / "examples" / "bench" / "hooded_fuel.fit.toml")


def test_an_aim_table_from_a_fit_lands_on_the_goal():
    model = aim.load_model(CONFIG, "hub_blue")
    assert model.fit is not None
    rows = aim.aim_table(CONFIG, "hub_blue", [3.0], model=model)
    assert len(rows) == 1 and rows[0].status == "ok"
    lo, hi = FIT.rps_range
    assert lo <= rows[0].wheel_rps <= hi
    landing = aim.fly_row(model, rows[0])
    assert abs(landing.at_goal[0] - (3.0 - model.forward)) <= aim.HIT_TOLERANCE
    # the row's shot is the fit's at its speed and hood angle, flown
    p = FIT.at(rows[0].wheel_rps, rows[0].hood_deg)
    zero = Energy(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    shot = ExitedBall(index=0, status="launched", t_enter=0.0, t_exit=0.0, speed=p.exit_speed,
                      spin=p.backspin_rps * 2.0 * math.pi, launch_deg=p.elevation_deg, yaw_deg=p.yaw_deg,
                      lane=model.lane, energy=zero)
    setup = aim._setup(model, rows[0].hood_deg, 3.0)
    assert landing.apex == pytest.approx(fly(shot, setup, setup.ball).apex, rel=1e-9)


def test_a_distance_beyond_the_fits_speeds_says_fit_higher():
    said = []
    rows = aim.aim_table(CONFIG, "hub_blue", [3.0, 15.0], on_unreachable=said.append)
    assert rows[1].status == aim.UNREACHABLE
    assert len(said) == 1 and "fit to higher speeds" in said[0]
    assert f"{FIT.rps_range[1]:g}" in said[0]          # searched only within the fit's speeds
