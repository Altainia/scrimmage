"""A ball the counted path refuses waits at an intake idea's outlet: noted as waiting, never as jammed."""
import re

from handoff_fixtures import handoff_cfg
from range_fixtures import drive
from scrimmage.testrange.balls import BallState
from scrimmage.world import World
from test_bench_part_physics import R, ball_at
from test_bench_part_states import PINCH

REST = (0.0, 0.0, R + 0.002)
FAR = (0.0, 0.0, R + 0.002)


def outlet(x: float) -> str:
    return f"""
[[outlet]]
name = "out"
center = [{x}, 0, {R}]
size = [0.2, 0.3, 0.2]
"""


WAITING = re.compile(r"^intake: a ball is waiting at its outlet at \d+\.\d\d s; the hopper is full$")


def pinch_world(tmp_path, capacity=1, out_x=0.0):
    """A robot whose intake idea pinches a ball by a roller on PWM 4, its outlet at x = out_x, the counted path
    preloaded full (`[range] preload` is that path's preload)."""
    cfg = handoff_cfg(tmp_path, intake=PINCH + outlet(out_x), hopper={"capacity": capacity})
    for p in cfg["part"]:
        if p["name"] == "intake":
            p["ids"] = {"roller": "PWM:4"}
    cfg["range"] = {**cfg["range"], "floor_balls": True, "preload": 1}
    w = World(cfg, tmp_path)
    w.test_range.reset(floor_balls=False)
    drive(w, 0.3)
    return w


def notes(w):
    return w.test_range.notes()


def waiting(w):
    return [n for n in notes(w) if "waiting" in n]


def test_a_refused_ball_is_waiting_not_jammed(tmp_path):
    w = pinch_world(tmp_path)
    ball_at(w, 0, REST)
    drive(w, 2.0, p4=1.0)
    said = waiting(w)
    assert len(said) == 1 and WAITING.match(said[0]), notes(w)
    assert not any("jammed" in n for n in notes(w)), notes(w)
    log = w.test_range.ball_log()[0]
    assert w.test_range.balls.state[0].value == "field" and log["held_by"] == "intake", log


def test_the_same_stall_with_room_is_collected(tmp_path):
    w = pinch_world(tmp_path, capacity=2)
    ball_at(w, 0, REST)
    drive(w, 0.002, p4=1.0)
    assert w.test_range.balls.state[0].value == "robot"
    drive(w, 2.0, p4=1.0)
    assert notes(w) == [], notes(w)


def test_a_second_wait_is_noted_again(tmp_path):
    w = pinch_world(tmp_path)
    ball_at(w, 0, REST)
    drive(w, 1.0, p4=1.0)
    assert len(waiting(w)) == 1, notes(w)
    r = w.test_range
    i = r.ball_path.hopper[0].popleft()         # a place frees: the waiting ball is collected
    r.balls.set_state(i, BallState.SCORED)
    drive(w, 0.05, p4=1.0)
    assert r.balls.state[0].value == "robot", r.balls.state[:2]
    ball_at(w, 1, REST)
    drive(w, 0.5, p4=1.0)
    said = waiting(w)
    assert len(said) == 2, notes(w)
    t = [float(re.search(r"at (\d+\.\d+) s;", n).group(1)) for n in said]
    assert t[0] < t[1], said


def test_reset_clears_the_wait(tmp_path):
    w = pinch_world(tmp_path)
    ball_at(w, 0, REST)
    drive(w, 1.0, p4=1.0)
    assert len(waiting(w)) == 1
    w.test_range.reset()
    assert w.test_range.notes() == []
    assert w.test_range.ball_refused is False


def test_a_stall_away_from_the_outlet_is_still_a_jam(tmp_path):
    w = pinch_world(tmp_path, out_x=0.3)
    ball_at(w, 0, REST)
    drive(w, 2.0, p4=1.0)
    assert any(n.startswith("intake: a ball jammed at ") for n in notes(w)), notes(w)
    assert not waiting(w), notes(w)
