"""Each edge where a field position crosses between scrimmage's world (2026 corner frame) and a person or robot
program (WPILib 2027 field frame) converts through scrimmage.fieldframe."""
import math
import tomllib
from pathlib import Path

import pytest

from scrimmage import fieldframe as ff
from scrimmage.world import World

ROOT = Path(__file__).resolve().parents[1]
KITBOT_XML = str(ROOT / "tests" / "models" / "kitbot.xml")
DEFAULT = ff.DEFAULT_SIZE
SIZE_2024 = (16.541, 8.211)


def _heading(w, body=None):
    q = w.data.xquat[w.robot_body if body is None else body]
    return math.degrees(2 * math.atan2(q[3], q[0]))


# ---- start poses ------------------------------------------------------------------------------------------------

def test_mjcf_start_pose_is_in_the_field_frame():
    w = World({"robot": {"start_pose": [6.27, 0.0, 180.0]}, "model": {"mjcf": KITBOT_XML}}, ROOT)
    x, y, yaw = w.robot_pose()
    assert (x, y) == pytest.approx((2.0, 4.035), abs=1e-6)
    assert math.degrees(yaw) == pytest.approx(0.0, abs=1e-6)
    assert w.start_pose == pytest.approx((2.0, 4.035, 0.0))


def test_parts_start_pose_is_in_the_field_frame():
    w = World({"part": [{"name": "drive", "stock": "chassis"}], "robot": {"start_pose": [6.27, 0.0, 180.0]}}, None)
    assert w.data.xpos[w.robot_body][:2] == pytest.approx([2.0, 4.035], abs=1e-6)
    assert _heading(w) == pytest.approx(0.0, abs=1e-6)
    assert w.start_pose == pytest.approx((2.0, 4.035, 0.0))


def test_start_pose_converts_with_the_ranges_own_field():
    from scrimmage.parts.assemble import robot_start
    pose = robot_start({"range": {"file": "2024"}, "robot": {"start_pose": [0.0, 0.0, 0.0]}}, None)
    assert pose == pytest.approx((SIZE_2024[0] / 2, SIZE_2024[1] / 2, 180.0))


def test_a_named_range_start_is_world_geometry():
    from scrimmage.parts.assemble import robot_start
    from scrimmage.testrange.spec import load_range
    rng = load_range("2024", ROOT)
    name, pose = next(iter(rng.starts.items()))
    assert robot_start({"range": {"file": "2024", "start": name}}, None) == pytest.approx(tuple(pose))


def test_partner_start_is_in_the_field_frame():
    w = World({"part": [{"name": "drive", "stock": "chassis"}],
               "robot": {"start_pose": [0.0, 0.0, 0.0]},
               "partner": {"start": [-4.0, 1.0, 90.0]}}, None)
    x, y, _ = w.data.xpos[w.partner.body]
    assert (x, y) == pytest.approx(ff.point_to_world(-4.0, 1.0, DEFAULT), abs=1e-3)
    zz = w.data.xmat[w.partner.body].reshape(3, 3)[:, 0]
    assert math.degrees(math.atan2(zz[1], zz[0])) == pytest.approx(-90.0, abs=1e-6)


def test_editor_start_bounds_are_centered():
    from scrimmage.assembler.edits import EditError, _pose
    assert _pose([0, 0, 0]) == [0.0, 0.0, 0.0]
    assert _pose([-8.27, 4.035, 90]) == [-8.27, 4.035, 90.0]
    with pytest.raises(EditError, match="off the field"):
        _pose([9.0, 0.0, 0.0])
    with pytest.raises(EditError, match="off the field"):
        _pose([1.0, -4.1, 0.0])


def test_start_sentence_reads_the_field_frame():
    from scrimmage.assembler.server_common import start_sentence
    assert start_sentence([5.0, 0.0, 180.0]) == "Starts on the blue side, facing the red wall"
    assert start_sentence([-5.0, 0.0, 0.0]) == "Starts on the red side, facing the blue wall"
    assert start_sentence([-5.0, 0.0, 90.0]) == "Starts on the red side, facing a side wall"


# ---- Session pokes, NetworkTables, run.csv and the path recorder ------------------------------------------------

def _kitbot_world():
    return World({"robot": {"start_pose": [6.27, 0.0, 180.0]}, "model": {"mjcf": KITBOT_XML}}, ROOT)


def _bare_session(world, monkeypatch):
    from scrimmage.session import Session
    s = object.__new__(Session)
    s.world = world
    monkeypatch.setattr(Session, "_require_started", lambda self: None)
    monkeypatch.setattr(Session, "state", lambda self: {})
    return s


def test_session_set_pose_takes_the_field_frame(monkeypatch):
    w = _kitbot_world()
    _bare_session(w, monkeypatch).set_pose(0.0, 0.0, 0.0)
    x, y, yaw = w.robot_pose()
    assert (x, y) == pytest.approx((8.27, 4.035), abs=1e-6)
    assert abs(math.degrees(yaw)) == pytest.approx(180.0, abs=1e-6)


def test_session_pose_reads_the_field_frame(monkeypatch):
    from scrimmage.session import Session
    w = _kitbot_world()
    w.set_robot_pose(8.27 - 1.0, 4.035 + 2.0, 0.0)
    assert Session._field_pose(w) == {"x": 1.0, "y": -2.0, "heading_deg": 180.0}


def test_session_push_direction_is_in_the_field_frame(monkeypatch):
    import asyncio
    from scrimmage.session import Session
    w = _kitbot_world()
    s = _bare_session(w, monkeypatch)
    seen = []

    async def advance(self, seconds):
        seen.append(tuple(w.data.xfrc_applied[w.robot_body, :2]))
        return {}
    monkeypatch.setattr(Session, "advance", advance)
    asyncio.run(s.push(100.0, 0.0, 0.1))
    assert seen[0] == pytest.approx((-100.0, 0.0), abs=1e-9)


def test_session_move_body_takes_the_field_frame(monkeypatch):
    w = _kitbot_world()
    name = w.movable_objects()[0]
    _bare_session(w, monkeypatch).move_body(name, 1.0, -1.0, None, 90.0)
    import mujoco
    b = mujoco.mj_name2id(w.model, mujoco.mjtObj.mjOBJ_BODY, name)
    if b >= 0 and w.model.body_jntadr[b] >= 0:
        pos, q = w.data.xpos[b], w.data.xquat[b]
    else:
        g = mujoco.mj_name2id(w.model, mujoco.mjtObj.mjOBJ_GEOM, name)
        pos, q = w.model.geom_pos[g], w.model.geom_quat[g]
    assert tuple(pos[:2]) == pytest.approx((8.27 - 1.0, 4.035 + 1.0), abs=1e-6)
    assert math.degrees(2 * math.atan2(q[3], q[0])) == pytest.approx(-90.0, abs=1e-6)


class _Link:
    def __init__(self, odo):
        self.truth, self.balls, self.odo = None, None, odo

    def publish_truth(self, x, y, yaw):
        self.truth = (x, y, yaw)

    def publish_balls(self, poses):
        self.balls = poses

    def odometry(self):
        return self.odo


def _log_row(world, link, writer=None):
    from types import SimpleNamespace
    from scrimmage.bridge import Bridge
    from scrimmage.recorder import Recorder
    b = SimpleNamespace(world=world, nt_link=link, recorder=Recorder(), _writer=writer)
    Bridge._log_row(b, 1.0, "auto")
    return b


def test_truth_and_odometry_cross_in_the_field_frame():
    w = _kitbot_world()          # world (2.0, 4.035, 0): field (6.27, 0, 180)
    link = _Link((6.0, 0.5, 170.0))
    rows = []
    b = _log_row(w, link, writer=type("W", (), {"writerow": lambda self, r: rows.append(r)})())
    x, y, yaw = link.truth
    assert (x, y) == pytest.approx((6.27, 0.0), abs=1e-6)
    assert math.degrees(yaw) == pytest.approx(180.0, abs=1e-6)
    paths = b.recorder.paths()       # the top view draws in the world frame
    assert paths["truth"][0] == pytest.approx((2.0, 4.035), abs=1e-6)
    assert paths["odometry"][0] == pytest.approx((8.27 - 6.0, 4.035 - 0.5), abs=1e-6)
    assert [float(v) for v in rows[0][2:5]] == pytest.approx([6.27, 0.0, 180.0], abs=1e-3)
    assert [float(v) for v in rows[0][7:10]] == pytest.approx([6.0, 0.5, 170.0], abs=1e-3)


def test_ball_poses_cross_in_the_field_frame():
    import numpy as np
    h = math.radians(30) / 2
    poses = np.array([[1.0, 2.0, 0.1, math.cos(h), 0.0, 0.0, math.sin(h)]])
    out = ff.poses_to_field(poses, DEFAULT)
    assert out[0, :3] == pytest.approx([8.27 - 1.0, 4.035 - 2.0, 0.1])
    assert out[0, 3:] == pytest.approx(ff.quat_to_field(*poses[0, 3:]))
    assert poses[0, 0] == 1.0                    # not changed in place


def test_free_camera_is_given_in_the_field_frame():
    from types import SimpleNamespace
    from scrimmage.render import Renderer
    w = _kitbot_world()
    cam = Renderer._camera(SimpleNamespace(world=w), "free", {"lookat": [1.0, -1.0, 0.5], "azimuth": 0.0}, 1.6)
    assert list(cam.lookat) == pytest.approx([8.27 - 1.0, 4.035 + 1.0, 0.5])
    assert cam.azimuth == pytest.approx(180.0)
    cam = Renderer._camera(SimpleNamespace(world=w), "follow", {"azimuth": 90.0}, 1.6)
    assert cam.azimuth == pytest.approx(-90.0)


# ---- scenario checks and reports --------------------------------------------------------------------------------

def _check_session(world, odo=None):
    from types import SimpleNamespace
    return SimpleNamespace(world=world, bridge=SimpleNamespace(nt_link=_Link(odo)))


def test_pose_check_reads_the_field_frame():
    from scrimmage.checks import PoseCheck
    s = _check_session(_kitbot_world())          # field (6.27, 0, 180)
    r = PoseCheck({"x": 6.27}, "check").end(s)
    assert r.passed and r.measured == {"x": 6.27, "y": 0.0, "heading": 180.0}
    assert PoseCheck({"heading": -179.0}, "check").end(s).passed
    assert not PoseCheck({"y": 1.0}, "check").end(s).passed
    assert "x=6.27, y=0.00, heading=180.0°" in PoseCheck({"x": 0.0}, "check").end(s).message


def test_odometry_error_compares_in_the_field_frame():
    from scrimmage.checks import OdometryErrorCheck
    r = OdometryErrorCheck({"max": 0.01}, "check").end(_check_session(_kitbot_world(), (6.27, 0.0, 180.0)))
    assert r.passed, r.message


def test_ball_rows_report_the_field_frame():
    row = {"last_pos": (1.0, 2.0, 0.1), "robot_pose": (2.0, 4.035, 0.0), "robot_velocity": (1.0, -0.5, 30.0),
           "outcome": "on_field"}
    out = ff.ball_row_to_field(row, DEFAULT)
    assert out["last_pos"] == pytest.approx((7.27, 2.035, 0.1))
    assert out["robot_pose"] == pytest.approx((6.27, 0.0, 180.0))
    assert out["robot_velocity"] == pytest.approx((-1.0, 0.5, 30.0))
    assert out["outcome"] == "on_field" and row["last_pos"] == (1.0, 2.0, 0.1)
    assert ff.ball_row_to_field({"last_pos": None, "robot_pose": None}, DEFAULT) == {"last_pos": None,
                                                                                     "robot_pose": None}


def test_tipped_note_says_where_in_the_field_frame():
    from types import SimpleNamespace
    from scrimmage.scenario_runner import terrain_notes
    terrain = SimpleNamespace(first_tipped=(1.5, 70.0, (2.0, 4.035, 0.0)), first_stranded=None, tipped_joints={})
    w = SimpleNamespace(terrain=terrain, parts=None)
    notes = terrain_notes(w, {})
    assert "at x=6.27, y=0.00" in str(notes[0])


def test_pose_check_never_says_minus_zero():
    # the field frame puts the center line at y = 0: a robot a hair off it reads 0.00, not -0.00
    from types import SimpleNamespace
    from scrimmage.checks import PoseCheck
    w = SimpleNamespace(robot_pose=lambda: (8.27 - 5.2895, 4.035 + 0.0038, math.radians(89.9)))
    r = PoseCheck({"x": 5.27, "y": 0.0, "heading": -90, "tol_xy": 0.2, "tol_heading": 6}, "c").end(
        SimpleNamespace(world=w))
    assert "(x=5.29, y=0.00, heading=-90.1°)" in r.message, r.message


def test_a_pose_a_hair_below_zero_heading_reads_zero_everywhere():
    from types import SimpleNamespace
    from scrimmage import fieldframe
    from scrimmage.checks import PoseCheck
    # field heading -0.01° (world 179.99°), at y a hair below the center line
    w = SimpleNamespace(robot_pose=lambda: (8.27 - 5.0, 4.035 + 0.0004, math.radians(179.99)))
    r = PoseCheck({"x": 5.0, "y": 0.0, "heading": 0, "tol_xy": 0.2, "tol_heading": 6}, "c").end(
        SimpleNamespace(world=w))
    assert "heading=-0.0°" not in r.message and "heading=-0.0°" not in r.words(), (r.message, r.words())
    assert math.copysign(1, r.measured["heading"]) == 1 and math.copysign(1, r.measured["y"]) == 1, r.measured
    assert fieldframe.fixed(-0.004, 2) == "0.00" and fieldframe.fixed(-0.006, 2) == "-0.01"


def test_the_default_camera_azimuth_is_the_field_azimuth_45():
    # leaving the azimuth out is the same view as asking for its default by number
    from types import SimpleNamespace
    from scrimmage.render import DEFAULT_AZIMUTH, Renderer
    w = _kitbot_world()
    for view, cam in (("follow", {}), ("free", {"lookat": [1.0, -1.0, 0.5]})):
        left_out = Renderer._camera(SimpleNamespace(world=w), view, cam, 1.6)
        given = Renderer._camera(SimpleNamespace(world=w), view, {**cam, "azimuth": DEFAULT_AZIMUTH}, 1.6)
        assert left_out.azimuth == given.azimuth == -135.0
    assert DEFAULT_AZIMUTH == 45.0


def test_move_body_without_a_yaw_keeps_the_objects_heading(monkeypatch):
    w = _kitbot_world()
    name = w.movable_objects()[0]
    s = _bare_session(w, monkeypatch)
    s.move_body(name, 1.0, -1.0, None, 30.0)
    s.move_body(name, 2.0, -2.0)
    assert w.object_yaw(name) == pytest.approx(fieldframe_heading_world(30.0), abs=1e-6)


def fieldframe_heading_world(h):
    from scrimmage import fieldframe
    return fieldframe.heading_to_world(h)
