"""A ball in a Bench idea on a robot is held by it; a jam, and a ball leaving anywhere but an outlet, are noted
(testrange/ideas.py IdeaWatch)."""
import numpy as np

from range_fixtures import drive
from scrimmage.testrange.balls import BallState
from scrimmage.testrange.build import BALL_BITS
from test_bench_part_physics import PIECE, PLATE, R, ball_at, center, to_frame, to_world, world

OUTLET = """
[[outlet]]
name = "out"
center = [0.22, 0, 0.08]
size = [0.1, 0.3, 0.2]
"""
# a roller pressing a ball down onto a floor plate, against a wall behind it: driven, the ball can't move
PINCH = """
[bench]
name = "pinch"
""" + PIECE + """
[shaft.roller]
motor = "NEO"
control = "voltage"
voltage = 6
wheel_inertia = 0.0005
[[wheel]]
name = "roller"
shaft = "roller"
center = [0, 0, 0.19]
axis = [0, 1, 0]
diameter = 0.1
width = 0.2
tread = "40A"
[[plate]]
name = "floor"
center = [0, 0, -0.005]
size = [0.4, 0.3, 0.01]
material = "polycarbonate"
[[plate]]
name = "wall"
center = [-0.08, 0, 0.15]
size = [0.01, 0.3, 0.3]
material = "polycarbonate"
"""


def notes(w):
    return w.test_range.notes()


def test_a_ball_in_an_idea_counts_as_held(tmp_path):
    w = world(tmp_path, PLATE)
    ball_at(w, 0, (0, 0, 0.005 + R + 0.005))
    drive(w, 1.0)
    counts = w.test_range.counts()
    assert counts["held"] == 1 and counts["on_field"] == 0, counts
    log = w.test_range.ball_log()[0]
    assert log["held_by"] == "intake" and log["outcome"] == "held", log
    assert log["idea_in_t"] is not None and log["idea_out_t"] is None


def test_a_ball_through_the_outlet_is_logged_with_its_exit(tmp_path):
    w = world(tmp_path, PLATE + OUTLET)
    ball_at(w, 0, (0.0, 0, 0.005 + R + 0.002), vel=(1.5, 0, 0))
    drive(w, 1.0)
    log = w.test_range.ball_log()[0]
    assert log["idea_outlet"] == "out" and log["idea_exit_speed"] > 0.5, log
    assert log["held_by"] is None and log["outcome"] != "held"
    assert not [n for n in notes(w) if "left" in n], notes(w)


def test_a_ball_in_the_outlet_box_is_no_longer_held(tmp_path):
    w = world(tmp_path, PLATE + OUTLET)
    ball_at(w, 0, (0.2, 0, 0.08))        # in the outlet box, still within the idea's bounds
    drive(w, w.model.opt.timestep)
    counts, log = w.test_range.counts(), w.test_range.ball_log()[0]
    assert log["idea_outlet"] == "out", log
    assert counts["held"] == 0 and counts["on_field"] == 1, counts
    assert log["held_by"] is None and log["outcome"] != "held", log


def test_a_ball_over_the_top_is_said_to_have_left(tmp_path):
    w = world(tmp_path, PLATE)
    ball_at(w, 0, (0, 0, 0.005 + R + 0.01), vel=(0, 0, 4.0))
    drive(w, 0.5)
    said = [n for n in notes(w) if "left" in n]
    assert len(said) == 1 and said[0].startswith("a ball left intake over its top, not through its outlet"), said
    assert not any("jam" in n for n in notes(w)), notes(w)
    assert w.test_range.ball_log()[0]["held_by"] is None


def test_left_direction_is_in_the_parts_frame(tmp_path):
    w = world(tmp_path, PLATE, heading=90.0)
    ball_at(w, 0, (0, 0, 0.005 + R + 0.002), vel=tuple(w.data.xmat[w.model.body("intake.frame").id]
                                                       .reshape(3, 3) @ np.array([3.0, 0, 0])))
    drive(w, 0.5)
    said = [n for n in notes(w) if "left" in n]
    assert len(said) == 1 and said[0].startswith("a ball left intake out its front"), said


def test_a_stalled_ball_by_a_turning_roller_is_a_jam(tmp_path):
    w = world(tmp_path, PINCH, ids={"roller": "PWM:3"})
    ball_at(w, 0, (0, 0, R + 0.002))
    drive(w, 2.0, p3=0.5)
    jams = [n for n in notes(w) if "jammed" in n]
    assert len(jams) == 1 and jams[0].startswith("intake: a ball jammed at "), notes(w)
    assert np.linalg.norm(to_frame(w, center(w, 0))[:2]) < 0.05   # it did stall there


def test_a_ball_by_stopped_rollers_is_held_not_jammed(tmp_path):
    w = world(tmp_path, PINCH, ids={"roller": "PWM:3"})
    ball_at(w, 0, (0, 0, R + 0.002))
    drive(w, 2.0)
    assert notes(w) == [], notes(w)
    assert w.test_range.counts()["held"] == 1


def test_a_collected_ball_isnt_said_to_have_left(tmp_path):
    w = world(tmp_path, PLATE)
    ball_at(w, 0, (0, 0, 0.005 + R + 0.005))
    drive(w, 0.5)
    balls = w.test_range.balls
    balls.set_state(0, BallState.ROBOT)     # as the range's intake collects it
    balls.park(0)
    drive(w, 0.2)
    assert notes(w) == [], notes(w)
    log = w.test_range.ball_log()[0]
    assert log["held_by"] is None and log["outcome"] == "held"   # the counted path's held, not the idea's


def test_a_floor_ball_beside_the_robot_is_neither_held_nor_noted(tmp_path):
    w = world(tmp_path, PLATE)
    side = to_world(w, (0.0, 0.6, 0.0))
    w.test_range.balls.place(0, (side[0], side[1], R + 0.002), (0, 0, 0), (0, 0, 0), BALL_BITS)
    drive(w, 0.5)
    counts = w.test_range.counts()
    assert counts["held"] == 0 and counts["on_field"] == 1, counts
    drive(w, 1.0, p0=0.5, p1=-0.5)   # drive away from it
    assert notes(w) == [], notes(w)
    assert w.test_range.ball_log()[0]["held_by"] is None


def test_a_ball_collected_this_step_is_counted_once(tmp_path):
    w = world(tmp_path, PLATE)
    ball_at(w, 0, (0, 0, 0.005 + R + 0.005))
    drive(w, 0.5)
    balls = w.test_range.balls
    balls.set_state(0, BallState.ROBOT)     # as the range's intake collects it, after the watch's update
    balls.park(0)
    counts = w.test_range.counts()
    assert counts["held"] == 1 and counts["on_field"] == 0, counts
    assert w.test_range.ball_log()[0]["held_by"] is None
