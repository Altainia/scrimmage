"""A launcher idea's first outlet records a ball's exit as a launch (`[shooter] launcher_part`; decisions 10-11)."""
import math

import numpy as np
import pytest

from handoff_fixtures import LAUNCH, TRAY_OUT, handoff_world
from range_fixtures import drive
from scrimmage.testrange.balls import BallState
from scrimmage.testrange.build import BALL_BITS
from test_bench_part_physics import R
from test_bench_part_physics import ball_at as plain_ball_at
from test_bench_part_physics import world as plain_world

INLET = (-0.1, 0.0, 0.005 + R + 0.01)      # LAUNCH's inlet `feed`, in the shooter idea's frame
BACK_FACE = (0.165, 0.0, 0.08)             # just behind the outlet `out` (x from 0.17 to 0.27)
SIDE = """
[[outlet]]
name = "side"
center = [0, 0.22, 0.08]
size = [0.3, 0.1, 0.2]
"""


def to_world(w, p):
    b = w.model.body("shooter.frame").id
    return w.data.xpos[b] + w.data.xmat[b].reshape(3, 3) @ np.asarray(p, float)


def throw(w, i, p_frame, vel, ang_vel=(0, 0, 0)):
    """Ball i at p_frame (the shooter idea's frame) with world velocity `vel` and angular velocity `ang_vel`."""
    w.test_range.balls.place(i, to_world(w, p_frame), vel, ang_vel, BALL_BITS)


def launched(tmp_path):
    w = handoff_world(tmp_path, launcher=LAUNCH)
    exit_at = to_world(w, BACK_FACE)
    throw(w, 0, BACK_FACE, (3, 0, 1), (0, -20, 0))     # backspin for +x motion
    drive(w, 0.01)
    return w, exit_at


def test_the_first_outlet_records_a_launch(tmp_path):
    w, _ = launched(tmp_path)
    log = w.test_range.ball_log()[0]
    assert log["idea_outlet"] == "out", log
    assert log["launcher_status"] == "launched"
    assert log["fired_t"] == pytest.approx(log["idea_out_t"])
    assert log["exit_speed"] == log["idea_exit_speed"]
    assert log["spin_rpm"] == pytest.approx(20 * 60 / (2 * math.pi), rel=2e-2)
    assert log["robot_pose"][2] == pytest.approx(0.0, abs=0.5)
    assert log["robot_velocity"] is not None
    assert log["hood_deg"] is None and log["shooter_rps"] is None and log["exit_slip"] is None
    assert w.test_range.counts()["fired"] == 1
    assert w.test_range.balls.state[0] == BallState.FIELD     # it keeps flying


def test_a_second_outlet_is_not_a_launch(tmp_path):
    w = handoff_world(tmp_path, launcher=LAUNCH + SIDE)
    throw(w, 0, (0.0, 0.165, 0.08), (0, 3, 1))
    drive(w, 0.01)
    log = w.test_range.ball_log()[0]
    assert log["idea_outlet"] == "side", log
    assert log["launcher_status"] is None and log["fired_t"] is None
    assert w.test_range.counts()["fired"] == 0


def test_an_idea_that_is_not_the_launcher_never_launches(tmp_path):
    w = plain_world(tmp_path, TRAY_OUT)
    assert w.test_range.ball_path is None
    plain_ball_at(w, 0, (0.0, 0, 0.005 + R + 0.002), vel=(1.5, 0, 0))
    drive(w, 1.0)
    log = w.test_range.ball_log()[0]
    assert log["idea_outlet"] == "out", log
    assert log["launcher_status"] is None
    assert w.test_range.counts()["fired"] == 0


def test_a_ball_that_falls_out_of_the_launcher_idea_left(tmp_path):
    w = handoff_world(tmp_path, launcher=LAUNCH)
    throw(w, 0, INLET, (-1.5, 0, 0))     # toward the tray's back edge
    drive(w, 1.0)
    notes = w.test_range.notes()
    assert any(n.startswith("a ball left shooter out its back, not through its outlet") for n in notes), notes
    assert w.test_range.counts()["fired"] == 0
    assert w.test_range.ball_log()[0]["launcher_status"] is None


def test_flight_tracking_restarts_at_the_exit(tmp_path):
    w, exit_at = launched(tmp_path)
    log = w.test_range.ball_log()[0]
    assert w.test_range.balls._released[0] == log["idea_out_t"]      # re-armed at the exit, not at the throw
    assert log["apex_z"] >= exit_at[2]
    goals = w.test_range.range.goals
    nearest = min(goals, key=lambda g: math.hypot(g.pos[0] - exit_at[0], g.pos[1] - exit_at[1]))
    assert log["nearest_goal"] == nearest.name


def test_a_launched_ball_is_no_longer_held(tmp_path):
    w = handoff_world(tmp_path, launcher=LAUNCH)
    throw(w, 0, BACK_FACE, (3, 0, 1), (0, -20, 0))
    while w.test_range.counts()["fired"] == 0:      # to the step of the launch
        drive(w, w.model.opt.timestep)
    for _ in range(2):                              # that step, and the one after (still inside the idea's bounds)
        counts, log = w.test_range.counts(), w.test_range.ball_log()[0]
        assert counts["held"] == 0 and counts["fired"] == 1, counts
        assert log["held_by"] is None and log["outcome"] != "held", log
        drive(w, w.model.opt.timestep)
