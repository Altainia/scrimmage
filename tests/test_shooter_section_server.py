"""The Robot tab's Shooter section on the server (#338): the state's shooter_settings, the robot edit op `shooter`
(the hopper's capacity, the stages, the intake zone, the beam breaks, and adding or removing the whole section), each
one undo step, checked by the loader with its refusals on their fields; the view's intake_zone for the 3D view."""

from __future__ import annotations

import tomllib
from pathlib import Path

import numpy as np
import pytest

from test_assembler_server import served  # noqa: F401  (fixture)

ROOT = Path(__file__).resolve().parent.parent
PRACTICE = (ROOT / "configs/range_practice.toml").read_text(encoding="utf-8")


def _raw(cfg) -> dict:
    return tomllib.loads(cfg.read_text(encoding="utf-8"))


@pytest.fixture
def robot(served):
    """robot(text) -> (client, config path, edit(**body) -> the edit's answer)."""
    def make(text: str = PRACTICE):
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


def test_settings_as_written(robot):
    c, cfg, _ = robot()
    s = c.get("/api/robot/state")[1]
    assert s["errors"] == [], s["errors"]
    have = s["shooter_settings"]
    assert have["present"] is True and have["editable"] is True and have["kind"] == "ball"
    assert have["part"] == "launcher"
    assert have["hopper"] == {"capacity": 12, "default": 0}
    assert have["stages"] == [{"name": "floor", "part": "hopper_floor", "path_length": 0.40},
                              {"name": "feeder", "part": "feeder", "path_length": 0.25}]
    assert have["intake"] == {"part": "intake", "at": "drive.center", "pos": [0.45, 0.0, 0.08],
                              "size": [0.15, 0.55, 0.20], "rate": 8.0, "min_surface_speed": None}
    assert have["intake_default_speed"] == 0.5
    assert have["beam_breaks"] == [] and have["lanes"] == 2
    assert have["launchers"] == [{"name": "launcher", "kind": "ball"}]
    assert have["spinners"] == ["hopper_floor", "feeder", "intake"] and have["rollers"] == have["spinners"]
    assert "drive.center" in have["mounts"]
    # the keys the section shows but doesn't edit, as the file writes them
    ro = {x["key"]: x["text"] for x in have["read_only"]}
    assert list(ro) == ["lanes", "wheels", "hood", "air"]
    assert ro["lanes"] == "lanes = [-0.08, 0.08]"
    assert ro["wheels"].splitlines() == ["[shooter.wheels]", 'preset = "35A"', "positions = [-0.08, 0.08]",
                                         "width = 0.12"]
    assert have["intake_part"] is None and have["launcher_part"] is None


def test_without_a_shooter(robot):
    text = PRACTICE[:PRACTICE.index("[shooter]")].replace("preload = 8", "preload = 0")
    c, cfg, edit = robot(text)
    have = _settings(c)
    assert have["present"] is False and have["launchers"] == [{"name": "launcher", "kind": "ball"}]
    r = edit(action="add", part="launcher")
    assert r["ok"] is True, r
    sh = _raw(cfg)["shooter"]
    # the first roller carries the balls; the rest is the student's
    assert sh == {"part": "launcher", "wheels": {"preset": "35A", "width": 0.05}, "hood": {"friction": 0.3},
                  "stage": [{"name": "feeder", "part": "hopper_floor", "path_length": 0.3}]}
    assert _settings(c)["present"] is True
    assert c.post("/api/robot/undo")[1]["ok"] is True
    assert cfg.read_text(encoding="utf-8") == text
    _refused(edit(action="add", part="drive"), "[shooter]/part")
    _refused(edit(action="add", part="nope"), "[shooter]/part")


def test_add_needs_a_roller_to_carry_the_balls(robot):
    text = PRACTICE[:PRACTICE.index("# ---- Feeder and intake")].replace("preload = 8", "preload = 0")
    c, cfg, edit = robot(text)
    r = edit(action="add", part="launcher")
    _refused(r, "[shooter]/section")
    assert "roller" in r["errors"][0]["message"]
    assert "shooter" not in _raw(cfg)


def test_remove_the_section(robot):
    c, cfg, edit = robot()
    # the range preloads 8 balls, which a robot without a shooter can't hold: the loader's refusal
    r = edit(action="remove")
    assert r["ok"] is False and "preload" in r["errors"][0]["message"], r
    c2, cfg2, edit2 = robot(PRACTICE.replace("preload = 8", "preload = 0"))
    assert edit2(action="remove")["ok"] is True
    text = cfg2.read_text(encoding="utf-8")
    assert "shooter" not in _raw(cfg2) and "[shooter" not in text
    assert c2.post("/api/robot/undo")[1]["ok"] is True
    assert _raw(cfg2)["shooter"]["stage"][1]["name"] == "feeder"


def test_hopper_capacity(robot):
    c, cfg, edit = robot()
    assert edit(action="set", key="hopper.capacity", value=16)["ok"] is True
    assert _raw(cfg)["shooter"]["hopper"] == {"capacity": 16}
    assert "capacity = 16             # the 8 preloaded" in cfg.read_text(encoding="utf-8")   # its comment kept
    _refused(edit(action="set", key="hopper.capacity", value=2.5), "[shooter]/hopper.capacity")
    _refused(edit(action="set", key="hopper.capacity", value=-1), "[shooter]/hopper.capacity")
    # fewer than the 8 preloaded: the loader's refusal, on the same field
    r = edit(action="set", key="hopper.capacity", value=4)
    _refused(r, "[shooter]/hopper.capacity")
    assert "preload" in r["errors"][0]["message"]
    assert _raw(cfg)["shooter"]["hopper"] == {"capacity": 16}


def test_stages(robot):
    c, cfg, edit = robot(PRACTICE + '[[shooter.beam_break]]\nat = "stage:floor"\nfraction = 0.5\ndio = 0\n')
    assert edit(action="set", key="stage.0.path_length", value=0.4572)["ok"] is True
    assert _raw(cfg)["shooter"]["stage"][0]["path_length"] == 0.4572
    # a renamed stage keeps its beam breaks
    assert edit(action="set", key="stage.0.name", value="hopper")["ok"] is False
    assert edit(action="set", key="stage.0.name", value="belly")["ok"] is True
    sh = _raw(cfg)["shooter"]
    assert sh["stage"][0]["name"] == "belly" and sh["beam_break"][0]["at"] == "stage:belly"
    _refused(edit(action="set", key="stage.1.name", value="belly"), "[shooter]/stage.1.name")
    _refused(edit(action="set", key="stage.1.part", value="drive"), "[shooter]/stage.1.part")
    _refused(edit(action="set", key="stage.1.path_length", value=0), "[shooter]/stage.1.path_length")
    _refused(edit(action="set", key="stage.1.path_length", value="long"), "[shooter]/stage.1.path_length")
    _refused(edit(action="set", key="stage.5.part", value="feeder"), "[shooter]/stage")
    assert edit(action="set", key="stage.1.part", value="intake")["ok"] is True
    # added: a fresh name, a roller no stage uses, the default length
    assert edit(action="add_stage")["ok"] is True
    assert _raw(cfg)["shooter"]["stage"][2] == {"name": "stage3", "part": "feeder", "path_length": 0.3}
    assert edit(action="move_stage", index=2, to=0)["ok"] is True
    assert [s["name"] for s in _raw(cfg)["shooter"]["stage"]] == ["stage3", "belly", "feeder"]
    v = c.get("/api/robot/state")[1]["version"]
    assert edit(action="move_stage", index=0, to=3)["ok"] is False
    assert c.get("/api/robot/state")[1]["version"] == v
    assert edit(action="remove_stage", index=0)["ok"] is True
    assert [s["name"] for s in _raw(cfg)["shooter"]["stage"]] == ["belly", "feeder"]
    # a stage a beam break is on: the loader's refusal, on the beam break
    _refused(edit(action="remove_stage", index=0), "[shooter]/beam_break.0.at")
    assert edit(action="remove_stage", index=1)["ok"] is True
    # the last one: at least one is needed
    c.post("/api/robot/edit", {"op": "shooter", "action": "remove_beam", "index": 0})
    _refused(edit(action="remove_stage", index=0), "[shooter]/stage")
    assert c.post("/api/robot/undo")[1]["ok"] is True
    assert _raw(cfg)["shooter"]["beam_break"] == [{"at": "stage:belly", "fraction": 0.5, "dio": 0}]
    assert c.post("/api/robot/undo")[1]["ok"] is True
    assert [s["name"] for s in _raw(cfg)["shooter"]["stage"]] == ["belly", "feeder"]


def test_intake_zone(robot):
    c, cfg, edit = robot()
    assert edit(action="set", key="intake.pos", value=[0.5, 0.0, 0.0762])["ok"] is True
    assert _raw(cfg)["shooter"]["intake"]["pos"] == [0.5, 0.0, 0.0762]
    v = c.get("/api/robot/state")[1]["version"]
    # a drag: the place and the size at once, one undo step
    r = edit(action="set", values={"intake.pos": [0.47, 0.0, 0.1], "intake.size": [0.2, 0.55, 0.2]})
    assert r["ok"] is True, r
    assert c.post("/api/robot/undo")[1]["ok"] is True
    assert c.get("/api/robot/state")[1]["version"] > v
    assert _raw(cfg)["shooter"]["intake"]["pos"] == [0.5, 0.0, 0.0762]
    _refused(edit(action="set", key="intake.size", value=[0.1, 0.0, 0.1]), "[shooter]/intake.size")
    _refused(edit(action="set", key="intake.pos", value=[0.1, 0.1]), "[shooter]/intake.pos")
    _refused(edit(action="set", key="intake.rate", value=0), "[shooter]/intake.rate")
    _refused(edit(action="set", key="intake.at", value="drive.nowhere"), "[shooter]/intake.at")
    _refused(edit(action="set", key="intake.part", value="launcher"), "[shooter]/intake.part")
    _refused(edit(action="set", key="intake.color", value=1), "[shooter]/intake")
    assert edit(action="set", key="intake.min_surface_speed", value=1.0)["ok"] is True
    assert _raw(cfg)["shooter"]["intake"]["min_surface_speed"] == 1.0
    assert edit(action="set", key="intake.min_surface_speed", value=None)["ok"] is True
    assert "min_surface_speed" not in _raw(cfg)["shooter"]["intake"]
    _refused(edit(action="set", key="intake.rate", value=None), "[shooter]/intake.rate")
    assert edit(action="remove_intake")["ok"] is True
    assert "intake" not in _raw(cfg)["shooter"]
    _refused(edit(action="set", key="intake.rate", value=3), "[shooter]/intake")
    # added again: on the roller no stage uses, centered on it in its mount's frame
    assert edit(action="add_intake")["ok"] is True
    assert _raw(cfg)["shooter"]["intake"] == {"part": "intake", "at": "drive.center", "pos": [0.36, 0.0, 0.2],
                                              "size": [0.15, 0.5, 0.15], "rate": 8.0}
    _refused(edit(action="add_intake"), "[shooter]/intake")


def test_beam_breaks(robot):
    text = PRACTICE + '\n[[digital]]\nchannel = 0\njoint = "launcher.spin"\n'
    c, cfg, edit = robot(text)
    assert c.get("/api/robot/state")[1]["errors"] == []
    # the first DIO nothing else takes
    assert edit(action="add_beam")["ok"] is True
    assert _raw(cfg)["shooter"]["beam_break"] == [{"at": "hopper", "dio": 1}]
    assert edit(action="add_beam")["ok"] is True
    assert _raw(cfg)["shooter"]["beam_break"][1] == {"at": "hopper", "dio": 2}
    # on a stage: where along it, halfway unless set; off it again, that goes
    assert edit(action="set", key="beam_break.1.at", value="stage:feeder")["ok"] is True
    assert _raw(cfg)["shooter"]["beam_break"][1] == {"at": "stage:feeder", "fraction": 0.5, "dio": 2}
    assert edit(action="set", key="beam_break.1.fraction", value=0.25)["ok"] is True
    _refused(edit(action="set", key="beam_break.1.fraction", value=1.5), "[shooter]/beam_break.1.fraction")
    assert edit(action="set", key="beam_break.1.at", value="launcher")["ok"] is True
    assert _raw(cfg)["shooter"]["beam_break"][1] == {"at": "launcher", "dio": 2}
    _refused(edit(action="set", key="beam_break.1.dio", value=1), "[shooter]/beam_break.1.dio")
    _refused(edit(action="set", key="beam_break.1.dio", value=0), "[shooter]/beam_break.1.dio")
    _refused(edit(action="set", key="beam_break.1.lane", value=2), "[shooter]/beam_break.1.lane")
    assert edit(action="set", key="beam_break.1.lane", value=1)["ok"] is True
    assert edit(action="set", key="beam_break.1.active_low", value=False)["ok"] is True
    _refused(edit(action="set", key="beam_break.1.active_low", value="no"), "[shooter]/beam_break.1.active_low")
    assert _raw(cfg)["shooter"]["beam_break"][1] == {"at": "launcher", "lane": 1, "dio": 2, "active_low": False}
    assert edit(action="set", key="beam_break.1.lane", value=None)["ok"] is True
    assert edit(action="remove_beam", index=0)["ok"] is True
    assert _raw(cfg)["shooter"]["beam_break"] == [{"at": "launcher", "dio": 2, "active_low": False}]
    assert _settings(c)["beam_breaks"] == [{"at": "launcher", "fraction": None, "lane": None, "dio": 2,
                                            "active_low": False}]


def test_unknown_actions_and_keys(robot):
    c, cfg, edit = robot()
    _refused(edit(action="fly"), "[shooter]/section")
    _refused(edit(action="set", key="wheels.preset", value="35A"), "[shooter]/wheels.preset")
    _refused(edit(action="set", key="stage.0.color", value=1), "[shooter]/stage.0")


def test_renaming_a_part_follows_into_the_shooter(robot):
    c, cfg, _ = robot()
    for old, new in (("feeder", "feed2"), ("intake", "grab"), ("drive", "base"), ("launcher", "shoot")):
        st, r = c.post("/api/robot/edit", {"op": "rename", "name": old, "new_name": new})
        assert st == 200 and r["ok"], (old, r)
    sh = _raw(cfg)["shooter"]
    assert sh["part"] == "shoot" and sh["stage"][1]["part"] == "feed2"
    assert sh["intake"]["part"] == "grab" and sh["intake"]["at"] == "base.center"


def test_view_has_the_intake_zone(robot):
    c, cfg, edit = robot()
    v = c.get("/api/robot/view")[1]
    z = v["intake_zone"]
    assert z["size"] == [0.15, 0.55, 0.2] and len(z["quat"]) == 4
    # its center: the mount's origin and axes, and pos in them
    o, R = np.array(z["origin"]), np.array(z["axes"])
    assert np.allclose(o + R @ np.array([0.45, 0.0, 0.08]), z["pos"], atol=1e-9)
    assert edit(action="remove_intake")["ok"] is True
    assert "intake_zone" not in c.get("/api/robot/view")[1]


def test_a_hand_written_shooter_is_shown_not_edited(robot):
    i = PRACTICE.index("[shooter]")
    inline = ('shooter = { part = "launcher", stage = [{ name = "a", part = "feeder", path_length = 0.2 }], '
              'wheels = { preset = "35A", width = 0.05 }, hood = { friction = 0.3 } }\n' + PRACTICE[:i])
    c, cfg, edit = robot(inline.replace("preload = 8", "preload = 0"))
    have = _settings(c)
    assert have["present"] is True and have["editable"] is False and have["stages"][0]["name"] == "a"
    _refused(edit(action="set", key="hopper.capacity", value=3), "[shooter]/section")
