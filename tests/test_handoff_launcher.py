"""The counted path's last stage hands its ball to a launcher idea's inlet (`[shooter] launcher_part`)."""
import mujoco
import numpy as np
import pytest

from handoff_fixtures import LAUNCH, handoff_cfg
from range_fixtures import drive
from scrimmage.testrange.balls import BallState
from scrimmage.testrange.build import BALL_BITS
from scrimmage.world import World
from test_bench_part_physics import PLATE, R
from test_bench_part_states import OUTLET

INLET = (-0.1, 0.0, 0.005 + R + 0.01)      # LAUNCH's inlet `feed`, in the shooter idea's frame
# Two inlets at y = +-0.1 (feed_a, then feed_b), each sending a ball along +x.
LAUNCH2 = PLATE + "".join(f"""
[[inlet]]
name = "{name}"
center = [-0.1, {y}, {0.005 + R + 0.01}]
size = [0.01, 0.01, 0.01]
count = 1
velocity = [1, 0, 0]
""" for name, y in (("feed_a", -0.1), ("feed_b", 0.1))) + OUTLET


def launcher_world(tmp_path, launcher=LAUNCH, preload=1, **shooter):
    """A robot whose launcher is a Bench idea (`shooter`, on drive.top), its counted path preloaded with `preload`
    balls (`[range] preload`), spare floor balls built, reset and settled 0.3 s."""
    cfg = handoff_cfg(tmp_path, launcher=launcher, **shooter)
    cfg["range"] = {**cfg["range"], "floor_balls": True, "preload": preload}
    w = World(cfg, tmp_path)
    w.test_range.reset(floor_balls=False)
    drive(w, 0.3)
    return w


def frame(w):
    d, b = w.data, w.model.body("shooter.frame").id
    return d.xpos[b].copy(), d.xmat[b].reshape(3, 3).copy()


def to_world(w, p):
    pos, rot = frame(w)
    return pos + rot @ np.asarray(p, float)


def ball_at(w, i, p_frame):
    w.test_range.balls.place(i, to_world(w, p_frame), (0, 0, 0), (0, 0, 0), BALL_BITS)


def point_velocity(w, p_frame):
    """The shooter idea frame's velocity at the point p_frame (its coordinates), in the world."""
    m, d = w.model, w.data
    b = m.body("shooter.frame").id
    v6 = np.zeros(6)
    mujoco.mj_objectVelocity(m, d, mujoco.mjtObj.mjOBJ_XBODY, b, v6, 0)    # at the frame's origin
    return v6[3:] + np.cross(v6[:3], to_world(w, p_frame) - d.xpos[b])


def spare(w):
    """A ball slot neither in play nor the robot's."""
    return int(np.flatnonzero(w.test_range.balls.state == BallState.SPARE)[0])


def ledger(w):
    return w.test_range.counts()["ledger"]


def test_no_launcher_model_is_built(tmp_path):
    w = launcher_world(tmp_path)
    assert w.test_range.shooter is None
    assert w.test_range.supply_at(12.0) == 0.0
    w.test_range.reset()
    assert ledger(w)["robot"] == 1


def test_place_puts_the_ball_at_the_inlet(tmp_path):
    w = launcher_world(tmp_path)
    w.set_robot_pose(1.0, 1.0, 68.75)            # about 1.2 rad
    drive(w, 0.3)
    feed, balls = w.test_range.ball_path.handoff, w.test_range.balls
    i = spare(w)
    feed.place(i, 0, 1.6)
    _, rot = frame(w)
    assert np.allclose(balls.position(i), to_world(w, INLET), rtol=0, atol=1e-12)
    assert np.allclose(balls.velocity(i) - point_velocity(w, INLET), rot @ [1.6, 0, 0], rtol=0, atol=1e-12)
    assert balls.state[i] == BallState.FIELD


def test_a_handed_off_ball_moves_with_the_robot(tmp_path):
    w = launcher_world(tmp_path)
    # straight ahead (the right side is inverted) at about 3.6 m/s: 0.5 s, as the robot starts 1.6 m from the blue
    # hub and reaches it in about 0.95 s
    drive(w, 0.5, p0=1.0, p1=-1.0)
    feed, balls = w.test_range.ball_path.handoff, w.test_range.balls
    i = spare(w)
    feed.place(i, 0, 1.6)
    _, rot = frame(w)
    carried = balls.velocity(i) - rot @ [1.6, 0, 0]
    assert np.allclose(carried, point_velocity(w, INLET), rtol=0, atol=1e-9)
    assert np.linalg.norm(carried) > 0.5, carried


def test_the_last_stage_hands_off_its_ball(tmp_path):
    w = launcher_world(tmp_path)
    i = w.test_range.ball_path.hopper[0][0]
    drive(w, 2.0, p5=1.0, p6=1.0)
    assert ledger(w)["robot"] == 0
    log = w.test_range.ball_log()[i]
    assert log["held_by"] == "shooter" or log["idea_outlet"] == "out", log
    assert w.test_range.ball_path.held() == 0


def test_a_stopped_last_stage_holds_its_ball(tmp_path):
    w = launcher_world(tmp_path)
    drive(w, 2.0, p5=1.0, p6=0.0)
    assert ledger(w)["robot"] == 1


def test_a_busy_inlet_holds_the_lane(tmp_path):
    w = launcher_world(tmp_path)
    r = w.test_range
    ball_at(w, 1, (-0.1, 0.0, 0.005 + R + 0.005))
    assert np.linalg.norm(r.balls.position(1) - to_world(w, INLET)) < 2 * R
    drive(w, 1.0, p5=1.0, p6=1.0)
    assert ledger(w)["robot"] == 1
    assert r.ball_path.path[0][0][2] == pytest.approx(0.25)    # waiting at the feeder's end
    r.balls.park(1)
    r.balls.set_state(1, BallState.OUT)
    drive(w, 0.05, p5=1.0, p6=1.0)
    assert ledger(w)["robot"] == 0


def test_lane_k_feeds_inlet_k(tmp_path):
    w = launcher_world(tmp_path, launcher=LAUNCH2, lanes=[-0.08, 0.08])
    feed, balls = w.test_range.ball_path.handoff, w.test_range.balls
    i = spare(w)
    feed.place(i, 1, 1.0)
    assert np.allclose(balls.position(i), to_world(w, (-0.1, 0.1, 0.005 + R + 0.01)), rtol=0, atol=1e-12)
