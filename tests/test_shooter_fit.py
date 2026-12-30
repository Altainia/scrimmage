"""[shooter] fit: a Bench fit (bench/fitfile.py) as the robot's shooter, run by the fitted launcher
(testrange/fitted.py). Spec: d63ee2d:docs/superpowers/specs/2026-12-21-bench-fit-design.md, section 3."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest

from range_fixtures import shooter_cfg
from scrimmage.bench.fitfile import load_fit
from scrimmage.blocks.run_notes import run_notes
from scrimmage.blocks.program import Program
from scrimmage.testrange import aim
from scrimmage.testrange.fitted import FittedLauncher
from scrimmage.world import World

ROOT = Path(__file__).resolve().parents[1]
FIT = ROOT / "examples" / "bench" / "hooded_fuel.fit.toml"
IDEA = ROOT / "examples" / "bench" / "hooded_fuel.toml"
CONFIG = ROOT / "configs" / "fastmode_range_fit.toml"
# The range sample's launcher part (configs/fastmode_range.toml), which the example fit was made to match
PART = {"wheel_moi": 0.002, "added_moi": 0.002, "count": 2, "hood_gap": 0.09, "hood_entry_deg": 270.0,
        "hood_range": [40.0, 80.0]}


def fit_cfg(fit: Path = FIT, **shooter) -> dict:
    return shooter_cfg(launcher=PART, shooter={"fit": str(fit), "wheels": None, "hood": None, **shooter})


def test_a_fitted_shooter_shoots_at_the_tables_speed():
    w = World(fit_cfg(), None)
    sh = w.test_range.shooter
    assert isinstance(sh.launcher, FittedLauncher)
    fit = load_fit(FIT)
    lo, hi = fit.rps_range
    rps = (lo + hi) / 2.0
    sh.launcher.shaft.speed = rps * 2.0 * 3.141592653589793
    index, turned = sh.feed(0.08, 1.0, sh.launcher.time)
    assert turned is None and index is not None
    out = []
    for _ in range(2000):
        out += sh.step(1e-3, 12.0)
        if out:
            break
    assert len(out) == 1 and out[0].status == "launched"
    want = fit.at(rps, sh.hood_deg()).exit_speed
    assert out[0].speed == pytest.approx(want, rel=0.02)


def test_fit_refuses_the_launcher_models_own_sections():
    with pytest.raises(ValueError, match=r"with fit.*\[wheels\]"):
        World(fit_cfg(wheels={"friction": 1.0}), None)


def test_a_fit_for_another_ball_is_refused(tmp_path):
    shutil.copy(IDEA, tmp_path / IDEA.name)
    text = FIT.read_text()
    text = re.sub(r"(piece = \{[^}]*diameter = )[0-9.e-]+", r"\g<1>0.24", text, count=1)
    assert "0.24" in text
    (tmp_path / FIT.name).write_text(text)
    with pytest.raises(ValueError, match=r"0\.24.*0\.15|0\.15.*0\.24"):
        World(fit_cfg(tmp_path / FIT.name), None)


def test_a_stale_fit_warns_and_still_runs(tmp_path):
    (tmp_path / IDEA.name).write_text(IDEA.read_text() + "\n# a change after the fit\n")
    shutil.copy(FIT, tmp_path / FIT.name)
    w = World(fit_cfg(tmp_path / FIT.name), None)
    warnings = w.test_range.shooter.config.warnings
    assert len(warnings) == 1 and IDEA.name in warnings[0] and "fit it again" in warnings[0]
    assert warnings[0] in w.warnings                        # where a config's warnings are shown (log, session)
    assert w.test_range.notes() == []                       # a run's notes don't say it again
    assert warnings[0] in run_notes(w, Program(path=tmp_path, robot=tmp_path))  # the Test tab shows no world warnings: its notes do


def test_a_fit_whose_lead_shaft_has_no_wheel_warns_that_the_wheel_isnt_checked(tmp_path):
    # make_fit writes wheel_diameter nan when the lead shaft has no wheel: the part's wheel can't be checked against
    # it, and the config says so rather than passing it silently
    shutil.copy(IDEA, tmp_path / IDEA.name)
    text = re.sub(r"wheel_diameter = [0-9.e-]+", "wheel_diameter = nan", FIT.read_text(), count=1)
    assert "wheel_diameter = nan" in text
    (tmp_path / FIT.name).write_text(text)
    w = World(fit_cfg(tmp_path / FIT.name), None)
    warnings = w.test_range.shooter.config.warnings
    assert len(warnings) == 1 and "no wheel" in warnings[0] and "wheel_diameter" in warnings[0]


def test_a_fit_with_the_other_kind_of_hood_is_refused_in_words(tmp_path):
    # read "has a articulated hood but the launcher part's hood is fixed"
    fit = load_fit(FIT)
    other = "fixed" if fit.hood == "articulated" else "articulated"
    ids = {"shooter": "PWM:2"} if other == "fixed" else {"shooter": "PWM:2", "hood": "PWM:3"}
    cfg = shooter_cfg(launcher={**PART, "hood": other, "ids": ids}, shooter={"fit": str(FIT), "wheels": None, "hood": None})
    with pytest.raises(ValueError) as e:
        World(cfg, None)
    msg = str(e.value)
    assert ("an articulated hood" if fit.hood == "articulated" else "a fixed hood") in msg
    assert f'hood = "{other}"' in msg


def test_a_fitted_shooter_is_uncalibrated():
    model = aim.load_model(CONFIG, "hub_blue")
    line = aim.calibration(model)
    assert line.startswith("UNCALIBRATED") and "Bench fit" in line and FIT.name in line


def test_a_shot_above_the_fits_speeds_is_in_the_runs_notes():
    w = World(fit_cfg(), None)
    sh = w.test_range.shooter
    sh.launcher.shaft.speed = 120.0 * 2.0 * 3.141592653589793      # above the fit's 96 rps
    sh.feed(0.08, 1.0, sh.launcher.time)
    for _ in range(500):
        if sh.step(1e-3, 12.0):
            break
    assert any("above the 96 rps" in n for n in w.test_range.notes())


def test_feeding_a_stopped_fitted_shooter_isnt_a_shot():
    w = World(fit_cfg(), None)
    sh = w.test_range.shooter
    index, turned = sh.feed(0.08, 1.0, sh.launcher.time)     # the wheel at rest
    assert index is None and turned.status == "too_slow"
    notes = w.test_range.notes()
    assert any("wasn't shot" in n for n in notes) and not any("jam" in n for n in notes)
