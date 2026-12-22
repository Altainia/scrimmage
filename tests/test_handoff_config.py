"""[shooter] intake_part and launcher_part: what they parse to, and what they refuse."""

import numpy as np
import pytest

from handoff_fixtures import LAUNCH, TRAY_OUT, handoff_cfg
from range_fixtures import SHOOTER, shooter_cfg
from scrimmage.launcher.inputs import _build_section
from scrimmage.parts.assemble import assemble
from scrimmage.testrange.shooter import parse_shooter
from test_bench_part_physics import PLATE, R


def parse(cfg, tmp_path):
    return parse_shooter(cfg, assemble(cfg, tmp_path), tmp_path)


def test_intake_part_names_the_first_outlet(tmp_path):
    c = parse(handoff_cfg(tmp_path, intake=TRAY_OUT), tmp_path)
    assert c.intake is None
    assert c.intake_part.part == "intake"
    assert c.intake_part.body == "intake.frame"
    assert c.intake_part.outlet == "out"
    assert np.allclose(c.intake_part.lo, [0.17, -0.15, -0.02])
    assert np.allclose(c.intake_part.hi, [0.27, 0.15, 0.18])


def test_launcher_part_builds_no_launcher_model(tmp_path):
    c = parse(handoff_cfg(tmp_path, launcher=LAUNCH), tmp_path)
    assert c.part is None and c.setup is None
    assert c.launcher_part.centers == ((-0.1, 0.0, 0.005 + R + 0.01),)
    assert c.launcher_part.directions == ((1.0, 0.0, 0.0),)
    assert c.launcher_part.outlet == "out"
    assert c.air.density == _build_section("air", {"preset": "default"}).density
    assert c.lanes == (0.0,)


@pytest.mark.parametrize("which, shooter, match", [
    ("intake", {"intake": SHOOTER["intake"]},
     r"\[shooter\] intake: .*intake_part = \"intake\".*leave \[shooter.intake\] out"),
    ("intake", {"intake_part": "feeder"},
     r"\[shooter\] intake_part: part 'feeder' is a stock roller part; it must be a Bench idea part"),
    ("intake", {"intake_part": "nope"}, r"\[shooter\] intake_part: no such part 'nope'"),
    ("plate", {}, r"\[shooter\] intake_part: the idea 'intake' has no outlet"),
    *[("launch", {k: v}, rf"\[shooter\] {k} is the launcher model's; with launcher_part = \"shooter\" the idea is "
                         r"the launcher")
      for k, v in [("part", "launcher"), ("fit", "x.fit.toml"), ("setup", "x.toml"), ("wheels", {"durometer": 35.0}),
                   ("hood", {"friction": 0.3})]],
    ("launch", {"lanes": [-0.08, 0.08]}, r"\[shooter\] lanes: lane count 2 isn't the idea 'shooter''s inlet count 1"),
    ("launch-plate", {}, r"\[shooter\] launcher_part: the idea 'shooter' has no outlet"),
    ("both", {}, r"intake_part and launcher_part both name 'shooter'"),
    ("launch", {"beam_break": [{"at": "launcher", "dio": 7}]}, r"beam_break #1: at 'launcher'.*\[\[sensor\]\]"),
    ("launch", {"stage": []}, r"\[shooter\] stage: at least one"),
])
def test_handoff_refusals(tmp_path, which, shooter, match):
    if which == "intake":
        cfg = handoff_cfg(tmp_path, intake=TRAY_OUT)   # `intake` is the idea's text there, so it is set here
        cfg["shooter"].update(shooter)
    elif which == "plate":
        cfg = handoff_cfg(tmp_path, intake=PLATE)
    elif which == "launch":
        cfg = handoff_cfg(tmp_path, launcher=LAUNCH, **shooter)
    elif which == "launch-plate":
        cfg = handoff_cfg(tmp_path, launcher=PLATE)
    else:
        cfg = handoff_cfg(tmp_path, launcher=LAUNCH, intake_part="shooter")
    with pytest.raises(ValueError, match=match):
        parse(cfg, tmp_path)


def test_without_the_keys_nothing_changes(tmp_path):
    c = parse(shooter_cfg(), tmp_path)
    assert c.intake_part is None and c.launcher_part is None and c.air is None
    assert c.part == "launcher"


def test_disc_shooter_refuses_the_keys(tmp_path):
    from test_range_disc_shooter import disc_cfg
    with pytest.raises(ValueError, match=r"unknown key 'intake_part' for a disc shooter"):
        parse(disc_cfg(shooter={"intake_part": "intake"}), tmp_path)
