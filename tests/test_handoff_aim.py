"""`scrimmage launcher aim` with a launcher idea (`[shooter] launcher_part`): the table's shots come from the idea's
Bench fit (`<idea>.fit.toml`), leaving tangent to its lead shaft, turned by the idea's frame."""

from __future__ import annotations

import copy
import dataclasses
import math
from pathlib import Path

import numpy as np
import pytest
import tomlkit

from handoff_fixtures import handoff_cfg
from scrimmage.bench.fitfile import idea_sha256, load_fit, write_fit
from scrimmage.launcher.model import Energy, ExitedBall
from scrimmage.testrange import aim

ROOT = Path(__file__).resolve().parents[1]
IDEA = (ROOT / "examples" / "bench" / "hooded_fuel.toml").read_text(encoding="utf-8")
FIT = load_fit(ROOT / "examples" / "bench" / "hooded_fuel.fit.toml")
ZERO = Energy(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)


def _idea_robot(tmp_path: Path, fit: bool = True, rot=None, text: str | None = None, fit_idea: str = "shooter.toml",
                fit_text: str | None = None) -> Path:
    """A robot whose launcher is examples/bench/hooded_fuel.toml as `shooter` (its text `text`), with its fit
    shooter.fit.toml (made of `fit_idea`, fingerprinted from `fit_text`) unless `fit` is False."""
    text = IDEA if text is None else text
    cfg = handoff_cfg(tmp_path, launcher=text)
    if rot is not None:
        for part in cfg["part"]:
            if part["name"] == "shooter":
                part["rot"] = list(rot)
    if fit:
        write_fit(dataclasses.replace(FIT, idea=fit_idea, idea_sha256=idea_sha256(text if fit_text is None
                                                                                   else fit_text)),
                  tmp_path / "shooter.fit.toml")
    path = tmp_path / "robot.toml"
    path.write_text(tomlkit.dumps(copy.deepcopy(cfg)), encoding="utf-8")
    return path


def test_a_launcher_idea_aims_from_its_fit(tmp_path):
    path = _idea_robot(tmp_path)
    model = aim.load_model(path, "hub_blue")
    assert model.fit is not None and model.exit is not None and model.warnings == ()
    assert model.hood_angles == (40.0,)          # hooded_fuel's hood curve: end_deg 130 - 90
    rows = aim.aim_table(path, "hub_blue", [3.0], model=model)
    assert rows[0].status == "ok"
    lo, hi = FIT.rps_range
    assert lo <= rows[0].wheel_rps <= hi
    landing = aim.fly_row(model, rows[0])
    assert abs(landing.at_goal[0] - (3.0 - model.forward)) <= aim.HIT_TOLERANCE
    assert "UNCALIBRATED" in aim.calibration(model) and "shooter.fit.toml" in aim.calibration(model)


def _shot(launch_deg: float = 40.0) -> ExitedBall:
    return ExitedBall(index=0, status="launched", t_enter=0.0, t_exit=0.0, speed=10.0, spin=0.0,
                      launch_deg=launch_deg, yaw_deg=0.0, lane=0.0, energy=ZERO)


def test_the_shot_leaves_tangent_to_the_lead_shaft():
    exit = aim.IdeaExit(height=0.5, turn=np.eye(3), radius=0.1)
    pos, vel, axis = aim.idea_launch_state(_shot(), exit)
    assert pos == pytest.approx([-0.1 * math.sin(math.radians(40)), 0.0, 0.5 + 0.1 * math.cos(math.radians(40))])
    assert vel == pytest.approx(10.0 * np.array([math.cos(math.radians(40)), 0.0, math.sin(math.radians(40))]))
    assert axis == pytest.approx([0.0, -1.0, 0.0])


def test_a_yawed_idea_turns_the_shot():
    a = math.radians(30.0)
    yaw = np.array([[math.cos(a), -math.sin(a), 0.0], [math.sin(a), math.cos(a), 0.0], [0.0, 0.0, 1.0]])
    pos, vel, axis = aim.idea_launch_state(_shot(), aim.IdeaExit(height=0.5, turn=yaw, radius=0.1))
    assert math.degrees(math.atan2(vel[1], vel[0])) == pytest.approx(30.0)
    assert math.degrees(math.atan2(pos[1], pos[0])) == pytest.approx(30.0 - 180.0)   # behind the shaft, turned
    assert axis == pytest.approx([math.sin(a), -math.cos(a), 0.0])


def test_a_backward_idea_is_refused(tmp_path):
    with pytest.raises(aim.AimError, match="faces backward"):
        aim.load_model(_idea_robot(tmp_path, rot=[0, 0, 180]), "hub_blue")


def test_aim_without_a_fit_says_make_one(tmp_path):
    with pytest.raises(aim.AimError) as e:
        aim.load_model(_idea_robot(tmp_path, fit=False), "hub_blue")
    msg = str(e.value)
    assert 'launcher_part = "shooter"' in msg and "shooter.fit.toml" in msg and "Fit for a robot…" in msg
    assert "scrimmage bench fit" in msg


def test_aim_refuses_a_fit_of_another_idea(tmp_path):
    with pytest.raises(aim.AimError) as e:
        aim.load_model(_idea_robot(tmp_path, fit_idea="other.toml"), "hub_blue")
    assert "shooter.toml" in str(e.value) and "other.toml" in str(e.value)


def test_a_stale_fit_aims_with_a_warning(tmp_path):
    model = aim.load_model(_idea_robot(tmp_path, fit_text=IDEA + "\n# a change\n"), "hub_blue")
    assert len(model.warnings) == 1 and "changed since it was fitted" in model.warnings[0]


def test_an_articulated_hood_outside_the_fit_is_refused(tmp_path):
    text = IDEA.replace("end_deg = 130.0", "end_deg = 175.0")
    assert text != IDEA
    with pytest.raises(aim.AimError, match="fit it again"):
        aim.load_model(_idea_robot(tmp_path, text=text), "hub_blue")



def test_an_idea_in_the_team_cad_folder_aims_from_its_fit(tmp_path, monkeypatch):
    # bench = "{cad}/shooter.toml": aim finds the idea and its fit where the robot's assembler does
    cad = tmp_path / "cad"
    cad.mkdir()
    monkeypatch.setenv("SCRIMMAGE_CAD", str(cad))
    path = _idea_robot(cad)
    robot = tmp_path / "robot.toml"
    doc = tomlkit.parse(path.read_text(encoding="utf-8"))
    for part in doc["part"]:
        if part["name"] == "shooter":
            part["bench"] = "{cad}/shooter.toml"
    robot.write_text(tomlkit.dumps(doc), encoding="utf-8")
    model = aim.load_model(robot, "hub_blue")
    assert model.fit is not None and model.warnings == ()


def test_the_fit_buttons_name_is_translated(tmp_path, monkeypatch):
    # the message names the button as the Bench tab shows it: through the catalog, key "Fit for a robot…"
    from scrimmage import i18n
    real = i18n._entry
    monkeypatch.setattr(i18n, "_entry", lambda key, lang, plural: "XX Fit"
                        if lang == "en-GB" and key == "Fit for a robot…" else real(key, lang, plural))
    path = _idea_robot(tmp_path, fit=False)
    with i18n.fixed("en-GB"), pytest.raises(aim.AimError, match="make it with XX Fit on the Bench tab"):
        aim.load_model(path, "hub_blue")
    path = _idea_robot(tmp_path, fit_idea="other.toml")
    with i18n.fixed("en-GB"), pytest.raises(aim.AimError, match="own fit with XX Fit on the Bench tab"):
        aim.load_model(path, "hub_blue")
