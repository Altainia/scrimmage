"""The Robot tab's Shooter section, the launcher's settings on the server (#365): where they come from (in this file, a
setup file or a Bench fit), the lanes, [shooter.wheels], [shooter.hood], [shooter.air] and a disc shooter's
[shooter.layout], each change one undoable edit through op `shooter`, checked by the loader with its refusals on their
fields; and the view's launcher_marks (the lanes' ghost balls and the wheels' discs in the 3D view)."""

from __future__ import annotations

import copy
import dataclasses
import tomllib
from pathlib import Path

import mujoco
import numpy as np
import pytest
import tomlkit

from handoff_fixtures import LAUNCH, handoff_cfg
from scrimmage.assembler import shooter_edits
from scrimmage.bench.fitfile import FitPoint, load_fit, write_fit
from test_assembler_server import served  # noqa: F401  (fixture)

ROOT = Path(__file__).resolve().parent.parent
PRACTICE = (ROOT / "configs/range_practice.toml").read_text(encoding="utf-8")
DISC = (ROOT / "configs/disc_robot.toml").read_text(encoding="utf-8")
FIT = load_fit(ROOT / "examples" / "bench" / "hooded_fuel.fit.toml")
# A setup file for the practice robot's launcher: its wheels, hood and air, in a file beside the robot
SETUP = ('[wheels]\npreset = "45A"\nwidth = 0.1\npositions = [-0.08, 0.08]\n[hood]\nfriction = 0.4\nflare_deg = 25.0\n'
         '[air]\ndrag_coefficient = 0.5\n[goal]\ndistance = 3.0\nheight = 2.0\ndiameter = 1.0\n')


def _raw(cfg) -> dict:
    return tomllib.loads(cfg.read_text(encoding="utf-8"))


def _fixed_fit(path: Path) -> None:
    """A Bench fit for the practice robot's fixed-hood launcher: hooded_fuel's, its hood fixed."""
    pts = tuple(dataclasses.replace(p, hood_deg=None) for p in FIT.points if p.hood_deg == FIT.points[0].hood_deg)
    write_fit(dataclasses.replace(FIT, hood="fixed", hood_curve=None, points=pts), path)


@pytest.fixture
def robot(served, tmp_path):
    """robot(text, files) -> (client, config path, edit(**body) -> the edit's answer); `files` {name: text} are
    written beside the robot first."""
    def make(text: str = PRACTICE, files: dict | None = None):
        for name, body in (files or {}).items():
            (tmp_path / name).write_text(body, encoding="utf-8")
        c, cfg = served(text=text)

        def edit(**body):
            status, r = c.post("/api/robot/edit", {"op": "shooter", **body})
            assert status == 200, r
            return r
        return c, cfg, edit
    return make


def _settings(c) -> dict:
    return c.get("/api/robot/state")[1]["shooter_settings"]


def _refused(r, field):
    assert r["ok"] is False, r
    assert any(e["field"] == field for e in r["errors"]), r["errors"]


def _setup_of(c):
    """The loaded launcher model's inputs (its provenance aside), via a fresh load of the robot file."""
    from scrimmage.config import build_world, load_config
    w = build_world(load_config(c.get("/api/robot/state")[1]["path"]))
    return w.test_range.shooter_config.setup


def test_settings_launcher_as_written(robot):
    c, cfg, _ = robot()
    la = _settings(c)["launcher"]
    assert la["source"] == "inline" and la["setup"] is None and la["fit"] is None
    assert la["sections"] == ["wheels", "hood", "air"]
    assert la["keys"]["wheels"] == ["preset", "width", "durometer", "friction", "positions", "roller"]
    assert la["keys"]["hood"] == ["friction", "flare_deg", "exit_flare_deg"]
    assert la["keys"]["air"] == ["preset", "density", "drag_coefficient", "lift_slope", "lift_max"]
    assert la["wheel_keys"] == la["keys"]["wheels"]
    assert la["inline"]["wheels"] == {"preset": "35A", "positions": [-0.08, 0.08], "width": 0.12}
    assert la["inline"]["hood"] == {"friction": 0.3} and la["inline"]["air"] == {"preset": "default"}
    assert la["lane_positions"] == [-0.08, 0.08] and la["inlets"] is None
    assert la["presets"]["wheels"] == ["30A", "35A", "40A", "45A", "60A"] and la["presets"]["air"] == ["default"]
    assert la["preset_values"]["wheels"]["35A"] == {"durometer": 35.0, "friction": 0.95}
    assert la["defaults"]["air"] == "default" and la["key_defaults"]["hood.flare_deg"] == 30.0
    assert la["file_values"] is None and la["file_error"] is None
    # what the section doesn't edit is still shown: nothing left for this robot
    assert _settings(c)["read_only"] == []


def test_lanes_and_wheel_positions_set_together(robot):
    c, cfg, edit = robot()
    v = c.get("/api/robot/state")[1]["version"]
    r = edit(action="set", values={"lanes": [-0.09, 0.0900000001], "wheels.positions": [-0.09, 0.09]})
    assert r["ok"] is True, r
    sh = _raw(cfg)["shooter"]
    assert sh["lanes"] == [-0.09, 0.09] and sh["wheels"]["positions"] == [-0.09, 0.09]
    assert c.post("/api/robot/undo")[1]["ok"] is True
    assert c.get("/api/robot/state")[1]["version"] > v
    assert _raw(cfg)["shooter"]["lanes"] == [-0.08, 0.08]
    assert _raw(cfg)["shooter"]["wheels"]["positions"] == [-0.08, 0.08]
    # one lane at the middle; the key left out is the same
    assert edit(action="set", values={"lanes": None, "wheels.positions": None})["ok"] is True
    assert "lanes" not in _raw(cfg)["shooter"] and "positions" not in _raw(cfg)["shooter"]["wheels"]
    assert _settings(c)["launcher"]["lane_positions"] == [0.0]
    assert edit(action="set", key="lanes", value=[0.05])["ok"] is True
    text = cfg.read_text(encoding="utf-8")
    assert text.index('part = "launcher"\nlanes = [0.05]') < text.index("[shooter.wheels]")


def test_lanes_refused_on_their_fields(robot):
    c, cfg, edit = robot()
    # closer than the ball's diameter: on the second of the two
    r = edit(action="set", key="lanes", value=[0.0, 0.01])
    _refused(r, "[shooter]/lanes.1")
    assert "closer than the ball" in r["errors"][0]["message"]
    # outside the launcher's width: on that lane
    _refused(edit(action="set", key="lanes", value=[-0.08, 0.2]), "[shooter]/lanes.1")
    _refused(edit(action="set", key="lanes", value=[]), "[shooter]/lanes")
    assert _raw(cfg)["shooter"]["lanes"] == [-0.08, 0.08]


def test_preset_to_custom_and_back(robot):
    c, cfg, edit = robot()
    assert edit(action="set", key="wheels.custom", value=True)["ok"] is True
    w = _raw(cfg)["shooter"]["wheels"]
    assert "preset" not in w and w["durometer"] == 35.0 and w["friction"] == 0.95
    assert edit(action="set", key="wheels.durometer", value=38.0)["ok"] is True
    _refused(edit(action="set", key="wheels.durometer", value=120.0), "[shooter]/wheels.durometer")
    _refused(edit(action="set", key="wheels.friction", value="grippy"), "[shooter]/wheels.friction")
    assert edit(action="set", key="wheels.preset", value="45A")["ok"] is True
    w = _raw(cfg)["shooter"]["wheels"]
    assert w == {"preset": "45A", "positions": [-0.08, 0.08], "width": 0.12}
    _refused(edit(action="set", key="wheels.preset", value="99A"), "[shooter]/wheels.preset")
    # the air: the same pair; its preset left out is "default"
    assert edit(action="set", key="air.custom", value=True)["ok"] is True
    assert _raw(cfg)["shooter"]["air"] == {"density": 1.2, "drag_coefficient": 0.47, "lift_slope": 1.0,
                                           "lift_max": 0.3}
    _refused(edit(action="set", key="air.lift_max", value=-1.0), "[shooter]/air.lift_max")
    assert edit(action="set", key="air.preset", value="default")["ok"] is True
    assert _raw(cfg)["shooter"]["air"] == {"preset": "default"}
    # the hood's keys; an exit flare of "none" is the key left out
    assert edit(action="set", key="hood.exit_flare_deg", value=20.0)["ok"] is True
    _refused(edit(action="set", key="hood.flare_deg", value=95.0), "[shooter]/hood.flare_deg")
    assert edit(action="set", key="hood.exit_flare_deg", value=None)["ok"] is True
    assert _raw(cfg)["shooter"]["hood"] == {"friction": 0.3}
    _refused(edit(action="set", key="hood.gap", value=0.1), "[shooter]/hood")
    _refused(edit(action="set", key="wheels.diameter", value=0.1), "[shooter]/wheels")
    # a roller: one wheel the launcher's width; its positions go
    assert edit(action="set", values={"wheels.roller": True, "wheels.positions": None})["ok"] is True
    assert _raw(cfg)["shooter"]["wheels"] == {"preset": "45A", "width": 0.12, "roller": True}


def test_a_section_emptied_goes_and_comes_back_in_its_place(robot):
    c, cfg, edit = robot()
    assert edit(action="set", key="air.preset", value=None)["ok"] is True
    text = cfg.read_text(encoding="utf-8")
    assert "[shooter.air]" not in text
    assert edit(action="set", key="air.density", value=1.1)["ok"] is True
    text = cfg.read_text(encoding="utf-8")
    assert text.index("[shooter.hood]") < text.index("[shooter.air]\ndensity = 1.1") < text.index("[shooter.hopper]")


def test_source_fit_drops_setup_wheels_hood(robot):
    c, cfg, edit = robot()
    _fixed_fit(cfg.parent / "shooter.fit.toml")
    r = edit(action="source", to="fit", path=str(cfg.parent / "shooter.fit.toml"))
    assert r["ok"] is True, r
    sh = _raw(cfg)["shooter"]
    assert sh["fit"] == "shooter.fit.toml" and "wheels" not in sh and "hood" not in sh and "setup" not in sh
    assert sh["air"] == {"preset": "default"} and sh["lanes"] == [-0.08, 0.08]
    la = _settings(c)["launcher"]
    assert la["source"] == "fit" and la["fit"] == "shooter.fit.toml"
    # back in this file: the Add-a-shooter starters where the fit had none
    assert edit(action="source", to="inline")["ok"] is True
    sh = _raw(cfg)["shooter"]
    assert "fit" not in sh and sh["wheels"] == {"preset": "35A", "width": 0.05} and sh["hood"] == {"friction": 0.3}
    _refused(edit(action="source", to="fit", path="nope.fit.toml"), "[shooter]/fit")


def test_source_setup_keeps_inline(robot):
    c, cfg, edit = robot(files={"launcher.toml": SETUP})
    r = edit(action="source", to="setup", path="launcher.toml")
    assert r["ok"] is True, r
    sh = _raw(cfg)["shooter"]
    assert sh["setup"] == "launcher.toml" and sh["wheels"]["preset"] == "35A" and sh["hood"] == {"friction": 0.3}
    la = _settings(c)["launcher"]
    assert la["source"] == "setup" and la["setup"] == "launcher.toml" and la["file_error"] is None
    assert la["file_values"]["wheels"] == {"preset": "45A", "width": 0.1, "positions": [-0.08, 0.08]}
    assert la["file_values"]["hood"] == {"friction": 0.4, "flare_deg": 25.0}
    assert la["file_values"]["air"] == {"drag_coefficient": 0.5}
    # an override removed: the file's value
    assert edit(action="set", key="hood.friction", value=None)["ok"] is True
    assert "hood" not in _raw(cfg)["shooter"]
    assert _setup_of(c).hood.friction == 0.4
    _refused(edit(action="set", key="setup", value="missing.toml"), "[shooter]/setup")


def test_source_inline_from_setup_copies_file_values(robot):
    text = PRACTICE.replace('part = "launcher"\nlanes', 'part = "launcher"\nsetup = "launcher.toml"\nlanes', 1)
    text = text.replace('[shooter.hood]\nfriction = 0.3\n', "")
    c, cfg, edit = robot(text, files={"launcher.toml": SETUP})
    before = _setup_of(c)
    assert before.hood.friction == 0.4 and before.wheels.width == 0.12    # the inline width overrides the file's
    r = edit(action="source", to="inline")
    assert r["ok"] is True, r
    sh = _raw(cfg)["shooter"]
    assert "setup" not in sh
    assert sh["wheels"] == {"preset": "35A", "positions": [-0.08, 0.08], "width": 0.12}
    assert sh["hood"] == {"friction": 0.4, "flare_deg": 25.0}
    assert sh["air"] == {"preset": "default", "drag_coefficient": 0.5}
    assert _setup_of(c) == before


def test_source_switch_undo_is_byte_identical(robot):
    c, cfg, edit = robot(files={"launcher.toml": SETUP})
    _fixed_fit(cfg.parent / "shooter.fit.toml")
    start = cfg.read_text(encoding="utf-8")
    assert edit(action="source", to="setup", path="launcher.toml")["ok"] is True
    assert edit(action="set", key="hood.friction", value=0.5)["ok"] is True
    assert edit(action="source", to="fit", path="shooter.fit.toml")["ok"] is True
    assert edit(action="source", to="inline")["ok"] is True
    for _ in range(4):
        assert c.post("/api/robot/undo")[1]["ok"] is True
    assert cfg.read_text(encoding="utf-8") == start


def test_source_fit_is_for_a_ball_shooter(robot):
    """A Bench fit shoots balls (#188): the source action refuses it for a disc shooter in a plain sentence, the
    file unchanged (SOURCES: a disc shooter's settings come from this file or a setup file)."""
    c, cfg, edit = robot(DISC)
    _fixed_fit(cfg.parent / "shooter.fit.toml")
    start = cfg.read_text(encoding="utf-8")
    r = edit(action="source", to="fit", path=str(cfg.parent / "shooter.fit.toml"))
    _refused(r, "[shooter]/fit")
    assert "ball" in r["errors"][0]["message"] and "disc" in r["errors"][0]["message"], r
    assert cfg.read_text(encoding="utf-8") == start
    # and asked without a robot open, the same words (Use on a robot…'s list)
    why = shooter_edits.fit_refusal(cfg, cfg.parent / "shooter.fit.toml")
    assert why == next(e["message"] for e in r["errors"] if e["field"] == "[shooter]/fit")
    assert shooter_edits.fit_refusal(cfg.parent / "nope.toml", cfg.parent / "shooter.fit.toml")   # can't be read

def test_missing_setup_file_reported(robot):
    text = PRACTICE.replace('part = "launcher"\nlanes', 'part = "launcher"\nsetup = "gone.toml"\nlanes', 1)
    c, cfg, edit = robot(text)
    s = c.get("/api/robot/state")[1]
    assert any(e["field"] == "[shooter]/setup" for e in s["errors"]), s["errors"]
    la = s["shooter_settings"]["launcher"]
    assert la["source"] == "setup" and la["file_values"] is None and "gone.toml" in la["file_error"]
    # back in this file still works (there's no file to copy from)
    assert edit(action="source", to="inline")["ok"] is True
    assert "setup" not in _raw(cfg)["shooter"]


def test_inline_wheels_table_edited(robot):
    text = PRACTICE.replace('[shooter.wheels]\npreset = "35A"\npositions = [-0.08, 0.08]\nwidth = 0.12\n', "")
    text = text.replace('part = "launcher"\nlanes = [-0.08, 0.08]\n',
                        'part = "launcher"\nlanes = [-0.08, 0.08]\nwheels = { preset = "35A", width = 0.05 }\n', 1)
    c, cfg, edit = robot(text)
    have = _settings(c)
    assert have["editable"] is True and have["launcher"]["inline"]["wheels"] == {"preset": "35A", "width": 0.05}
    assert edit(action="set", key="wheels.custom", value=True)["ok"] is True
    assert _raw(cfg)["shooter"]["wheels"] == {"width": 0.05, "durometer": 35.0, "friction": 0.95}
    assert "wheels = {" in cfg.read_text(encoding="utf-8")
    assert edit(action="set", key="wheels.width", value=0.06)["ok"] is True
    assert _raw(cfg)["shooter"]["wheels"]["width"] == 0.06


def _idea_text(tmp_path, **shooter) -> str:
    cfg = handoff_cfg(tmp_path, launcher=LAUNCH, **shooter)
    return tomlkit.dumps(copy.deepcopy(cfg))


def test_launcher_part_lane_count_refused_on_lanes(robot, tmp_path):
    idea_dir = tmp_path / "idea"
    idea_dir.mkdir()
    text = _idea_text(idea_dir)
    c, cfg, edit = robot(text, files={"shooter.toml": LAUNCH})
    s = c.get("/api/robot/state")[1]
    assert s["errors"] == [], s["errors"]
    la = s["shooter_settings"]["launcher"]
    assert la["inlets"] == 1 and la["sections"] == ["air"]
    _refused(edit(action="set", key="lanes", value=[-0.08, 0.08]), "[shooter]/lanes")
    _refused(edit(action="source", to="setup", path="x.toml"), "[shooter]/section")
    assert edit(action="set", key="air.density", value=1.1)["ok"] is True


def test_disc_layout_fence_custom(robot):
    c, cfg, edit = robot(DISC)
    s = c.get("/api/robot/state")[1]
    assert s["errors"] == [], s["errors"]
    la = s["shooter_settings"]["launcher"]
    assert la["sections"] == ["wheels", "layout", "air"]
    assert la["keys"]["wheels"] == ["preset", "durometer", "friction"]
    assert la["keys"]["layout"] == ["fence", "fence_friction", "rail_friction", "wheel_stiffness"]
    assert la["keys"]["air"] == ["density"]
    assert la["presets"]["fence"] == ["wedgetop", "rubber-tape", "polycarbonate", "ptfe"]
    assert la["preset_values"]["fence"]["wedgetop"] == {"fence_friction": 1.0}
    assert la["preset_values"]["wheels"]["urethane-60a-4in"] == {"durometer": 60.0, "friction": 0.8}
    assert edit(action="set", key="layout.custom", value=True)["ok"] is True
    assert _raw(cfg)["shooter"]["layout"] == {"fence_friction": 1.0}
    _refused(edit(action="set", key="layout.rail_friction", value=-1.0), "[shooter]/layout.rail_friction")
    assert edit(action="set", key="layout.fence", value="ptfe")["ok"] is True
    assert _raw(cfg)["shooter"]["layout"] == {"fence": "ptfe"}
    _refused(edit(action="set", key="lanes", value=[0.0]), "[shooter]/lanes")
    _refused(edit(action="source", to="fit", path="x.fit.toml"), "[shooter]/fit")


def test_pinch_has_no_hood_or_lanes():
    doc = tomlkit.parse('[shooter]\nkind = "piece"\npart = "shooter"\npiece = "note"\n[shooter.wheels]\n'
                        'preset = "60A"\n[[shooter.stage]]\nname = "loader"\npart = "loader"\npath_length = 0.3\n')
    la = shooter_edits.settings(doc, None, None)["launcher"]
    assert la["sections"] == ["wheels", "air"] and la["wheel_keys"] == ["preset", "durometer", "friction"]
    assert la["source"] == "inline" and la["sources"] == ["inline"]


def test_view_has_launcher_marks(robot):
    c, cfg, edit = robot()
    v = c.get("/api/robot/view")[1]
    m = v["launcher_marks"]
    assert m["lanes"] == [-0.08, 0.08] and m["wheels"] == [-0.08, 0.08] and m["roller"] is False
    assert m["width"] == 0.12 and m["ball_diameter"] == pytest.approx(0.1501)
    assert m["wheel_diameter"] == pytest.approx(0.1016)
    axis, up = np.array(m["axis"]), np.array(m["up"])
    assert abs(axis @ up) < 1e-9 and np.linalg.norm(axis) == pytest.approx(1.0)
    from scrimmage.config import build_world, load_config
    w = build_world(load_config(cfg))
    d = mujoco.MjData(w.model)
    mujoco.mj_kinematics(w.model, d)
    b = w.model.body("launcher.wheel").id
    assert np.allclose(m["origin"], d.xpos[b], atol=1e-6)
    assert np.allclose(axis, d.xmat[b].reshape(3, 3)[:, 1], atol=1e-6)
    # in a fit there are no wheels to draw
    _fixed_fit(cfg.parent / "shooter.fit.toml")
    assert edit(action="source", to="fit", path="shooter.fit.toml")["ok"] is True
    m = c.get("/api/robot/view")[1]["launcher_marks"]
    assert m["wheels"] is None and m["lanes"] == [-0.08, 0.08]


def test_no_launcher_marks_with_launcher_part(robot, tmp_path):
    idea_dir = tmp_path / "idea"
    idea_dir.mkdir()
    c, cfg, _ = robot(_idea_text(idea_dir), files={"shooter.toml": LAUNCH})
    assert "launcher_marks" not in c.get("/api/robot/view")[1]
