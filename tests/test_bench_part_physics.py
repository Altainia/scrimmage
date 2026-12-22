"""A Bench idea on a robot touches the range's balls through the Bench's squishy law (testrange/ideas.py)."""
import numpy as np
import pytest

from range_fixtures import KITBOT, drive, range_cfg
from scrimmage.testrange.build import BALL_BITS
from scrimmage.world import World

PIECE = '[piece]\npreset = "2026-fuel"\n'
PLATE = """
[bench]
name = "tray"
""" + PIECE + """
[[plate]]
name = "floor"
center = [0, 0, 0]
size = [0.3, 0.3, 0.01]
material = "polycarbonate"
"""
LIPS = "".join(f"""
[[plate]]
name = "lip{i}"
center = [{x}, {y}, 0.02]
size = [{sx}, {sy}, 0.04]
material = "polycarbonate"
""" for i, (x, y, sx, sy) in enumerate([(0.155, 0, 0.01, 0.3), (-0.155, 0, 0.01, 0.3),
                                         (0, 0.155, 0.3, 0.01), (0, -0.155, 0.3, 0.01)]))
ROLLER = """
[bench]
name = "flinger"
""" + PIECE + """
[shaft.roller]
motor = "NEO"
control = "voltage"
voltage = 6
wheel_inertia = 0.0005
[[wheel]]
name = "roller"
shaft = "roller"
center = [0, 0, 0]
axis = [0, 1, 0]
diameter = 0.1
width = 0.2
tread = "40A"
"""
BELT = """
[bench]
name = "belt"
""" + PIECE + """
[shaft.roller]
motor = "NEO"
control = "voltage"
voltage = 6
wheel_inertia = 0.0005
[[plate]]
name = "belt"
role = "belt"
shaft = "roller"
pulley_diameter = 0.05
center = [0, 0, 0]
size = [0.6, 0.3, 0.01]
material = "polycarbonate"
"""


def world(tmp_path, text, heading=0.0, **part):
    (tmp_path / "idea.toml").write_text(text)
    entry = {"name": "intake", "bench": "idea.toml", "attach": "drive.top", "pos": [0.0, 0.0, 0.4], **part}
    cfg = range_cfg(part=[*KITBOT, entry])
    w = World({**cfg, "range": {**cfg["range"], "floor_balls": True}}, tmp_path)   # spare balls to place
    w.test_range.reset(floor_balls=False)
    if heading:
        w.set_robot_pose(1.0, 1.0, heading)
    drive(w, 0.3)   # the robot settles on the carpet
    return w


def frame(w):
    d, b = w.data, w.model.body("intake.frame").id
    return d.xpos[b].copy(), d.xmat[b].reshape(3, 3).copy()


def to_world(w, p):
    pos, R = frame(w)
    return pos + R @ np.asarray(p, float)


def to_frame(w, p):
    pos, R = frame(w)
    return R.T @ (np.asarray(p, float) - pos)


def ball_at(w, i, p_frame, vel=(0, 0, 0)):
    w.test_range.balls.place(i, to_world(w, p_frame), vel, (0, 0, 0), BALL_BITS)


def center(w, i):
    return w.data.xpos[w.test_range.balls.bodies[i]].copy()


R = 0.075   # the 2026 FUEL ball's radius


def test_a_ball_rests_on_an_idea_plate(tmp_path):
    w = world(tmp_path, PLATE)
    ball_at(w, 0, (0, 0, 0.005 + R + 0.05))
    drive(w, 3.0)   # a FUEL ball bounces, then rings on its own softness for about 2 s
    c = to_frame(w, center(w, 0))
    assert abs(c[2] - (0.005 + R)) < 0.002, c
    assert np.hypot(c[0], c[1]) < 0.15, c


@pytest.mark.parametrize("heading", [90.0, 180.0])
def test_an_idea_on_a_turned_robot_still_touches(tmp_path, heading):
    w = world(tmp_path, PLATE, heading=heading)
    ball_at(w, 0, (0.05, 0.03, 0.005 + R + 0.05))
    drive(w, 3.0)   # a FUEL ball bounces, then rings on its own softness for about 2 s
    c = to_frame(w, center(w, 0))
    assert abs(c[2] - (0.005 + R)) < 0.002, c


def test_the_robot_feels_the_ball_it_carries(tmp_path):
    w = world(tmp_path, PLATE)
    ball_at(w, 0, (0, 0, 0.005 + R + 0.01))
    drive(w, 3.0)
    free = w.model.joint("drive.free").dofadr[0]
    weight = w.parts.instances[2].part.idea.piece.mass * 9.81
    assert w.data.qfrc_applied[free + 2] == pytest.approx(-weight, rel=0.1)
    w.test_range.balls.place(0, (3.0, 3.0, R + 0.01), (0, 0, 0), (0, 0, 0), BALL_BITS)   # away, on the carpet
    drive(w, 0.05)
    assert np.allclose(w.data.qfrc_applied[free:free + 6], 0.0)


def test_a_driven_roller_moves_a_ball(tmp_path):
    w = world(tmp_path, ROLLER, ids={"roller": "PWM:3"})
    ball_at(w, 0, (0, 0, 0.05 + R - 0.005))
    drive(w, 0.3, p3=0.5)
    v = to_frame(w, center(w, 0) + w.data.qvel[w.test_range.balls._v[0, :3]]) - to_frame(w, center(w, 0))
    assert v[0] > 0.3, v   # thrown along the roller's top surface (+x for a turn about +y)


def test_a_ball_rides_on_a_driving_robots_idea(tmp_path):
    w = world(tmp_path, PLATE + LIPS)
    ball_at(w, 0, (0, 0, 0.005 + R + 0.002))
    drive(w, 0.5)
    start, p0 = to_frame(w, center(w, 0)), frame(w)[0]
    drive(w, 1.0, p0=0.5, p1=-0.5)
    moved = np.linalg.norm(frame(w)[0][:2] - p0[:2])
    assert moved > 0.3, moved
    c = to_frame(w, center(w, 0))
    assert np.hypot(*(c[:2] - start[:2])) < 0.1 and abs(c[2] - start[2]) < 0.01, (start, c)


def test_a_ball_on_a_cruising_robots_plate_keeps_its_place(tmp_path):
    w = world(tmp_path, PLATE)   # no lips: only the plate's own motion can carry the ball
    w.set_robot_pose(6.0, 1.5, 0.0)   # clear carpet ahead, past the hub and short of the bumps
    drive(w, 0.3)
    drive(w, 1.5, p0=0.5, p1=-0.5)   # up to cruise speed
    ball_at(w, 0, (0, 0, 0.005 + R + 0.001), vel=tuple(w.data.qvel[w.model.joint("drive.free").dofadr[0]:][:3]))
    drive(w, 0.1, p0=0.5, p1=-0.5)   # it settles onto the plate
    start = to_frame(w, center(w, 0))
    drive(w, 0.5, p0=0.5, p1=-0.5)
    c = to_frame(w, center(w, 0))
    assert np.hypot(*(c[:2] - start[:2])) < 0.01, (start, c)


def test_parked_balls_feel_nothing(tmp_path):
    w = world(tmp_path, PLATE)
    ball_at(w, 0, (0, 0, 0.005 + R + 0.01))
    balls = w.test_range.balls
    parked = np.flatnonzero(~balls.field)
    assert len(parked)
    for _ in range(200):
        drive(w, w.model.opt.timestep)
        assert not np.any(w.data.xfrc_applied[balls.bodies[parked]])


def test_a_belt_on_a_robot_follows_its_shaft(tmp_path):
    w = world(tmp_path, BELT, ids={"roller": "PWM:3"})
    ball_at(w, 0, (0, 0, 0.005 + R + 0.005))
    drive(w, 0.5, p3=0.5)
    m, d = w.model, w.data
    g, dof = m.geom("intake.plate:belt").id, m.joint("intake.roller").dofadr[0]
    assert d.qvel[dof] > 1.0
    assert m.geom_surfacevel[g, 0] == pytest.approx(d.qvel[dof] * 0.025, rel=0.01)
    c = to_frame(w, center(w, 0))
    assert c[0] > 0.02, c   # carried along the belt's +x
