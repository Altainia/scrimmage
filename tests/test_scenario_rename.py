"""A part renamed in the Robot tab, followed into the scenario files that name it (issue #219):
scrimmage/assembler/scenario_rename.py. Only names that refer to the renamed part change; the rest of each file stays
byte for byte as it was."""
import shutil
from pathlib import Path

import pytest

from scrimmage.assembler import edits, scenario_rename, validate
from scrimmage.assembler.doc import ConfigDoc

ROOT = Path(__file__).resolve().parent.parent

# every kind of name a scenario gives a part's things, and near misses that aren't the part's
SCENARIO = """\
# Lift the arm: joint.arm.pivot.position is checked below
config = "robot.toml"
description = "arm to 45 degrees (joint.arm.pivot)"
robot_env = { ARM = "arm.pivot" }

[[step]]
name = "arm"
mode = "auto"
duration = 2.0
  [[step.check]]
  at_end = { signal = "joint.arm.pivot.position", approx = 0.785, tol = 0.03 }   # the arm's angle
  [[step.check]]
  always = { signal = 'motor.arm.pivot.current', max = 40 }
  [[step.check]]
  by_time = { signal = "joint.elevator.carriage.position", min = 0.1, t = 1.5 }
  [[step.check]]
  console = { contains = "joint.arm.pivot" }
  [[step.check]]
  at_end = { signal = "nt:/arm.pivot/angle", min = 0 }
  [[step.check]]
  at_end = { signal = "joint.arm2.pivot.position", min = 0 }

[[step]]
mode = "teleop"
duration = 1.0
  [[step.check]]
  [step.check.always]
  signal = "motor.arm.pivot.command"   # no more than full forward
  max = 1.0
"""


def _robot(tmp_path):
    cfg = tmp_path / "robot.toml"
    shutil.copy(ROOT / "configs" / "elevator_arm.toml", cfg)
    return cfg


def _renamed_world(cfg, old, new):
    cd = ConfigDoc(cfg)
    text = cd.apply(lambda d: edits.rename_part(d, old, new))
    cd.commit(text)
    res = validate.check(cd.text, cfg)
    assert res.ok, res.errors
    return res.world


def test_only_the_renamed_parts_names_change_and_the_rest_stays_byte_identical(tmp_path):
    cfg = _robot(tmp_path)
    names = scenario_rename.names_of(_renamed_world(cfg, "arm", "wrist"))
    out, changes = scenario_rename.rewrite(SCENARIO, "arm", "wrist", names)
    expected = (SCENARIO
                .replace('signal = "joint.arm.pivot.position"', 'signal = "joint.wrist.pivot.position"')
                .replace("signal = 'motor.arm.pivot.current'", "signal = 'motor.wrist.pivot.current'")
                .replace('signal = "motor.arm.pivot.command"', 'signal = "motor.wrist.pivot.command"'))
    assert out == expected
    assert changes == [
        {"step": 1, "step_name": "arm", "old": "joint.arm.pivot.position", "new": "joint.wrist.pivot.position"},
        {"step": 1, "step_name": "arm", "old": "motor.arm.pivot.current", "new": "motor.wrist.pivot.current"},
        {"step": 2, "step_name": None, "old": "motor.arm.pivot.command", "new": "motor.wrist.pivot.command"},
    ]


def test_a_scenario_that_names_nothing_of_the_part_is_left_as_it_is(tmp_path):
    cfg = _robot(tmp_path)
    names = scenario_rename.names_of(_renamed_world(cfg, "elevator", "lift"))
    text = SCENARIO.replace("joint.elevator.carriage.position", "battery")
    assert scenario_rename.rewrite(text, "elevator", "lift", names) == (text, [])


def test_contacts_views_and_hooks_follow_by_the_robots_names():
    """must_touch / never_touch name a geom or body, a screenshot's or contact sheet's view a camera
    ("camera:<name>"), climb.hook.<hook>.load a hook: each changes only when the robot has the new name."""
    names = {"motor": set(), "joint": set(), "hook": {"hang.hook0"}, "contact": {"hang.bar", "hang_stand.post"},
             "camera": {"hang.cam"}}
    text = """\
config = "robot.toml"

[[step]]
mode = "auto"
duration = 1.0
  [[step.check]]
  must_touch = "hang.bar"
  [[step.check]]
  never_touch = "hang_stand.post"
  [[step.check]]
  never_touch = "hang.gone"
  [[step.check]]
  always = { signal = "climb.hook.hang.hook0.load", max = 100 }
  [[step.screenshot]]
  view = "camera:hang.cam"
  [step.contact_sheet]
  view = "camera:hang.cam"
  frames = 4
"""
    renamed = {k: {n.replace("hang.", "lift.") for n in v} for k, v in names.items()}
    out, changes = scenario_rename.rewrite(text, "hang", "lift", renamed)
    assert out == (text.replace('"hang.bar"', '"lift.bar"').replace("climb.hook.hang.", "climb.hook.lift.")
                   .replace("camera:hang.cam", "camera:lift.cam"))
    assert [(c["old"], c["new"]) for c in changes] == [
        ("hang.bar", "lift.bar"), ("climb.hook.hang.hook0.load", "climb.hook.lift.hook0.load"),
        ("camera:hang.cam", "camera:lift.cam"), ("camera:hang.cam", "camera:lift.cam")]


@pytest.mark.parametrize("text", ["not = [valid", "config = 1\nstep = 3\n", ""])
def test_a_file_it_cant_read_as_a_scenario_changes_nothing(text):
    names = {"motor": {"b.x"}, "joint": set(), "hook": set(), "contact": set(), "camera": set()}
    assert scenario_rename.rewrite(text, "a", "b", names) == (text, [])


def test_scenarios_of_finds_the_files_that_use_the_robot(tmp_path):
    """The scenario files in the given folders whose `config` is this robot (by path, however it is written);
    other robots' scenarios, robots themselves, tests and files in subfolders are not."""
    cfg = _robot(tmp_path)
    (tmp_path / "scenarios").mkdir()
    (tmp_path / "other").mkdir()
    shutil.copy(cfg, tmp_path / "other" / "robot.toml")
    (tmp_path / "a.toml").write_text('config = "robot.toml"\n[[step]]\nmode = "auto"\nduration = 1\n')
    (tmp_path / "scenarios" / "b.toml").write_text('config = "../robot.toml"\n')
    (tmp_path / "scenarios" / "c.toml").write_text('config = "../other/robot.toml"\n')
    (tmp_path / "scenarios" / "deep").mkdir()
    (tmp_path / "scenarios" / "deep" / "d.toml").write_text('config = "../../robot.toml"\n')
    (tmp_path / "t.test.toml").write_text('[test]\nrobot = "robot.toml"\n')
    found = scenario_rename.scenarios_of(cfg, [tmp_path, tmp_path / "scenarios", tmp_path, tmp_path / "missing"])
    assert found == [(tmp_path / "a.toml").resolve(), (tmp_path / "scenarios" / "b.toml").resolve()]


# -- the server: the rename's answer lists the scenarios, POST /api/robot/scenarios/rename updates them ------------

SCN_A = """\
# next to the robot
config = "robot.toml"

[[step]]
name = "lift"
mode = "auto"
duration = 1.0
  [[step.check]]
  at_end = { signal = "joint.arm.pivot.position", min = 0.5 }   # the arm is up
"""
SCN_B = """\
config = "../robot.toml"

[[step]]
mode = "teleop"
duration = 1.0
  [[step.check]]
  always = { signal = "motor.arm.pivot.current", max = 40 }
"""
SCN_C = """\
config = "../robot.toml"
description = "the arm isn't checked here"

[[step]]
mode = "auto"
duration = 1.0
"""


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """robot.toml (the elevator and arm robot), a.toml next to it, scenarios/b.toml and scenarios/c.toml (which names
    nothing of the arm), and an app on `open` (the robot unless told); the server's working folder is tmp_path."""
    from test_assembler_server import Client
    from scrimmage.assembler.server import App
    monkeypatch.chdir(tmp_path)
    _robot(tmp_path)
    (tmp_path / "scenarios").mkdir()
    (tmp_path / "a.toml").write_text(SCN_A, encoding="utf-8")
    (tmp_path / "scenarios" / "b.toml").write_text(SCN_B, encoding="utf-8")
    (tmp_path / "scenarios" / "c.toml").write_text(SCN_C, encoding="utf-8")
    apps = []

    def make(open_="robot.toml"):
        app = App(tmp_path / open_, open_browser=False)
        apps.append(app)
        return Client(app, app.start())
    yield make
    for a in apps:
        a.stop()


def _rename(c, old="arm", new="wrist"):
    st, r = c.post("/api/robot/edit", {"op": "rename", "name": old, "new_name": new})
    assert st == 200 and r["ok"], r
    return r


def _update(c, listed, old="arm", new="wrist"):
    return c.call("POST", "/api/robot/scenarios/rename",
                  {"old": old, "new": new, "files": [{"file": s["file"], "stamp": s["stamp"]} for s in listed]})


def test_a_rename_lists_the_scenarios_that_name_the_part_and_writes_none_of_them(folder, tmp_path):
    c = folder()
    r = _rename(c)
    assert [s["path"] for s in r["scenarios"]] == ["a.toml", "scenarios/b.toml"]
    assert r["scenarios"][0]["file"] == str((tmp_path / "a.toml").resolve())
    assert r["scenarios"][0]["changes"] == [{"step": 1, "step_name": "lift", "old": "joint.arm.pivot.position",
                                             "new": "joint.wrist.pivot.position"}]
    assert (tmp_path / "a.toml").read_text() == SCN_A and (tmp_path / "scenarios" / "b.toml").read_text() == SCN_B
    # a rename of a part no scenario names lists none
    assert _rename(c, "elevator", "lift")["scenarios"] == []
    # neither does any other edit
    st, r = c.post("/api/robot/edit", {"op": "params", "name": "lift", "params": {}})
    assert r["ok"] and "scenarios" not in r


def test_update_them_rewrites_each_file_and_the_robots_undo_leaves_them(folder, tmp_path):
    c = folder()
    listed = _rename(c)["scenarios"]
    v = c.app.robot_version
    st, r = _update(c, listed)
    assert st == 200 and r["ok"] and r["refused"] == []
    assert [(f["path"], [(x["old"], x["new"]) for x in f["changes"]]) for f in r["files"]] == [
        ("a.toml", [("joint.arm.pivot.position", "joint.wrist.pivot.position")]),
        ("scenarios/b.toml", [("motor.arm.pivot.current", "motor.wrist.pivot.current")])]
    assert (tmp_path / "a.toml").read_text() == SCN_A.replace("joint.arm.", "joint.wrist.")
    assert (tmp_path / "scenarios" / "b.toml").read_text() == SCN_B.replace("motor.arm.", "motor.wrist.")
    assert (tmp_path / "scenarios" / "c.toml").read_text() == SCN_C
    assert c.app.robot_version == v        # not a robot edit: nothing on the robot's undo stack
    # the robot's Undo undoes only the rename
    assert c.post("/api/robot/undo")[1]["ok"]
    assert 'name = "arm"' in (tmp_path / "robot.toml").read_text()
    assert "joint.wrist.pivot.position" in (tmp_path / "a.toml").read_text()


def test_a_file_changed_since_it_was_listed_is_refused_and_the_others_are_updated(folder, tmp_path):
    c = folder()
    listed = _rename(c)["scenarios"]
    changed = SCN_A.replace("min = 0.5", "min = 0.6")
    (tmp_path / "a.toml").write_text(changed, encoding="utf-8")
    st, r = _update(c, listed)
    assert st == 200 and r["ok"]
    assert [f["path"] for f in r["files"]] == ["scenarios/b.toml"]
    assert [x["path"] for x in r["refused"]] == ["a.toml"]
    assert "changed" in r["refused"][0]["message"]
    assert (tmp_path / "a.toml").read_text() == changed
    assert "motor.wrist.pivot.current" in (tmp_path / "scenarios" / "b.toml").read_text()


def test_update_refuses_files_that_arent_this_robots_scenarios_and_a_rename_undone(folder, tmp_path):
    c = folder()
    listed = _rename(c)["scenarios"]
    robot_text = (tmp_path / "robot.toml").read_bytes()
    other = tmp_path / "elsewhere.toml"
    other.write_text(SCN_A.replace('"robot.toml"', '"other.toml"'), encoding="utf-8")
    import hashlib
    st, r = c.call("POST", "/api/robot/scenarios/rename", {"old": "arm", "new": "wrist", "files": [
        {"file": str(other), "stamp": hashlib.sha256(other.read_bytes()).hexdigest()},
        {"file": str(tmp_path / "robot.toml"), "stamp": hashlib.sha256(robot_text).hexdigest()}]})
    assert st == 200 and r["ok"] and r["files"] == [] and len(r["refused"]) == 2
    assert (tmp_path / "robot.toml").read_bytes() == robot_text
    assert c.call("POST", "/api/robot/scenarios/rename", {"old": "arm", "new": "wrist", "files": "x"})[0] == 400
    # after the robot's Undo the robot has no part wrist: nothing is written
    assert c.post("/api/robot/undo")[1]["ok"]
    st, r = _update(c, listed)
    assert st == 200 and r["ok"] is False and "wrist" in r["errors"][0]["message"]
    assert (tmp_path / "a.toml").read_text() == SCN_A


def test_the_open_scenario_is_updated_as_its_own_edit(folder, tmp_path):
    """With a.toml open in the Scenario tab, its update is the scenario's own edit: its state shows the new name, and
    once the robot's Undo has taken the rename back, the Scenario tab's Undo takes the update back (before that it is
    refused, as any undo to a scenario that no longer checks out is)."""
    c = folder("a.toml")
    listed = _rename(c)["scenarios"]
    assert [s["path"] for s in listed] == ["a.toml", "scenarios/b.toml"]
    sv = c.app.scenario.version
    st, r = _update(c, listed)
    assert r["ok"] and len(r["files"]) == 2
    st, s = c.get("/api/scenario/state")
    assert s["version"] > sv and s["can_undo"]
    assert s["steps"][0]["checks"][0]["spec"]["signal"] == "joint.wrist.pivot.position"
    assert s["errors"] == []
    assert c.post("/api/scenario/undo")[1]["ok"] is False       # joint.arm.pivot isn't on the robot now
    assert c.post("/api/robot/undo")[1]["ok"]
    assert c.get("/api/scenario/state")[1]["errors"]            # wrist is gone again
    assert c.post("/api/scenario/undo")[1]["ok"]
    assert (tmp_path / "a.toml").read_text() == SCN_A
