"""An intake idea's first outlet feeds the counted ball path (`[shooter] intake_part`)."""
import numpy as np

from handoff_fixtures import TRAY_OUT, handoff_world
from range_fixtures import drive
from test_bench_part_physics import R, ball_at

OUT = (0.22, 0.0, 0.08)


def log(w, i):
    return w.test_range.ball_log()[i]


def test_a_ball_at_the_outlet_goes_into_the_counted_path(tmp_path):
    w = handoff_world(tmp_path, intake=TRAY_OUT)
    ball_at(w, 0, OUT)
    drive(w, 0.002)
    c = w.test_range.counts()
    assert c["ledger"]["robot"] == 1 and c["held"] == 1, c
    lg = log(w, 0)
    assert lg["outcome"] == "held" and lg["held_by"] is None, lg
    assert lg["idea_outlet"] == "out" and lg["lane"] == 0, lg
    assert w.test_range.ball_path.held() == 1
    assert w.test_range.notes() == []


def test_a_ball_elsewhere_in_the_idea_stays_physical(tmp_path):
    w = handoff_world(tmp_path, intake=TRAY_OUT)
    ball_at(w, 0, (0, 0, 0.005 + R + 0.005))
    drive(w, 0.5)
    assert w.test_range.counts()["ledger"]["robot"] == 0
    assert log(w, 0)["held_by"] == "intake"


def test_every_ball_at_the_outlet_is_taken_nearest_first(tmp_path):
    w = handoff_world(tmp_path, intake=TRAY_OUT, hopper={"capacity": 1})
    ball_at(w, 0, (0.22, 0.07, 0.08))
    ball_at(w, 1, (0.22, -0.08, 0.08))
    drive(w, 0.002)
    state = w.test_range.balls.state
    assert state[0].value == "robot" and state[1].value == "field", state[:2]
    w = handoff_world(tmp_path, intake=TRAY_OUT, hopper={"capacity": 4})
    ball_at(w, 0, (0.22, 0.07, 0.08))
    ball_at(w, 1, (0.22, -0.08, 0.08))
    drive(w, 0.002)
    state = w.test_range.balls.state
    assert state[0].value == "robot" and state[1].value == "robot", state[:2]
    assert (log(w, 0)["lane"], log(w, 1)["lane"]) == (0, 1)


def test_reversing_keeps_a_collected_ball_in_the_hopper(tmp_path):
    w = handoff_world(tmp_path, intake=TRAY_OUT)
    ball_at(w, 0, OUT)
    drive(w, 0.002)
    drive(w, 1.0, p5=-1.0)
    assert w.test_range.counts()["ledger"]["robot"] == 1
    assert log(w, 0)["held_by"] is None
    assert 0 in w.test_range.ball_path.hopper[0]


def test_the_intake_zone_is_not_built(tmp_path):
    w = handoff_world(tmp_path, intake=TRAY_OUT)
    assert w.test_range.ball_path.config.intake is None
    from scrimmage.testrange.build import BALL_BITS
    b = w.model.body("drive.chassis").id   # where the stock zone sat: 0.45 m ahead of the drive center, 0.08 m up
    p = w.data.xpos[b] + w.data.xmat[b].reshape(3, 3) @ np.array([0.45, 0, 0])
    p[2] = 0.08
    w.test_range.balls.place(0, p, (0, 0, 0), (0, 0, 0), BALL_BITS)
    drive(w, 0.5)
    assert w.test_range.balls.state[0].value == "field"
