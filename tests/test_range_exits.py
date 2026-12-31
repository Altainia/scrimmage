"""A goal's exits (`[[goal.exit]]`, #273): a piece the goal scores comes back out into play at one of its exits,
after the exit's delay, as the 2026 HUB sends scored FUEL back into the NEUTRAL ZONE. The world tests use the kitbot
on the built-in 2026 range (its hubs have four exits each) with no robot program."""

from __future__ import annotations

import math

import numpy as np
import pytest

from range_fixtures import drive, range_2026, range_cfg, spares_world
from scrimmage.testrange.balls import BallState
from scrimmage.testrange.build import BALL_BITS
from scrimmage.testrange.spec import RangeError, load_range
from scrimmage.world import World
from test_range_checks import HUB, RIM


def hub(rng, name="hub_blue"):
    return next(g for g in rng.goals if g.name == name)


def drop(w, dy: float = 0.40) -> int:
    """A spare ball let go above hub_blue's opening (it falls in and scores); its index."""
    b = w.test_range.balls
    i = int(np.flatnonzero(b.state == BallState.SPARE)[0])
    b.place(i, np.array([HUB[0], HUB[1] + dy, RIM + 0.3]), np.zeros(3), np.zeros(3), BALL_BITS)
    return i


def scored_at(w, i: int) -> float:
    drive(w, 0.5)
    log = w.test_range.balls.log[i]
    assert log.goal == "hub_blue"
    return log.scored_t


def test_the_2026_hubs_have_an_alliance_and_four_exits_each():
    rng = load_range("2026", None)
    for name, alliance in (("hub_blue", "blue"), ("hub_red", "red")):
        g = hub(rng, name)
        assert g.alliance == alliance and len(g.exits) == 4
        assert all(e.delay > 0 and e.speed > 0 for e in g.exits)
        # behind the HUB, on its NEUTRAL ZONE side (+x in its frame): just clear of the body's back face
        assert all(e.pos[0] > g.body.size[0] / 2 for e in g.exits)
    assert hub(rng, "hub_blue").exits == hub(rng, "hub_red").exits      # the red one is the blue one turned


def test_a_scored_ball_comes_back_out_of_an_exit_after_the_delay():
    w = spares_world(range_cfg())
    b = w.test_range.balls
    i = drop(w)
    t = scored_at(w, i)
    exit0 = hub(w.test_range.range).exits[0]
    while w.time < t + exit0.delay - 0.01:          # inside the HUB: still scored, parked
        drive(w, 0.005)
        assert b.state[i] == BallState.SCORED
    drive(w, 0.02)
    assert b.state[i] == BallState.FIELD
    assert b.log[i].origin == "exit" and b.log[i].goal is None      # a new life in play
    assert b.goal_counts["hub_blue"] == 1
    old = [r for r in b.retired_rows if r["id"] == i]
    assert len(old) == 1 and old[0]["goal"] == "hub_blue" and old[0]["scored_t"] == t     # its points stay
    out = w.test_range.exits.released[0]
    g = hub(w.test_range.range)
    assert out.ball == i and out.goal == "hub_blue" and out.exit == 0
    assert out.release == pytest.approx(tuple(g.to_world(np.array(exit0.pos))))
    assert math.hypot(*out.velocity) == pytest.approx(exit0.speed)
    assert out.velocity[0] > 0          # blue's NEUTRAL ZONE side is +x
    drive(w, 3.0)                       # it lands and rolls out into the NEUTRAL ZONE, still in play
    assert b.state[i] == BallState.FIELD and b.position(i)[0] > g.pos[0] + g.body.size[0] / 2 + 0.3


def test_the_exits_take_turns():
    w = spares_world(range_cfg())
    for k in range(5):
        drop(w, dy=0.40 if k % 2 else -0.40)
        drive(w, 0.6)
    drive(w, 3.0)
    assert [e.exit for e in w.test_range.exits.released] == [0, 1, 2, 3, 0]


def test_an_exit_waits_while_a_ball_sits_at_its_release_point():
    w = spares_world(range_cfg())
    b = w.test_range.balls
    g = hub(w.test_range.range)
    i = drop(w)
    t = scored_at(w, i)
    due = t + g.exits[0].delay
    drive(w, due - 0.02 - w.time)
    j = int(np.flatnonzero(b.state == BallState.SPARE)[0])
    b.place(j, g.to_world(np.array(g.exits[0].pos)), np.zeros(3), np.zeros(3), BALL_BITS)    # in the way
    drive(w, 0.04)
    assert b.state[i] == BallState.SCORED and w.test_range.exits.waiting() == 1
    drive(w, 1.0)                       # it fell clear: the exit lets the ball out
    assert [e.ball for e in w.test_range.exits.released] == [i]


def test_a_reset_empties_the_hub():
    w = spares_world(range_cfg())
    i = drop(w)
    scored_at(w, i)
    w.test_range.reset(floor_balls=False)
    drive(w, 2.0)
    assert w.test_range.exits.released == [] and w.test_range.balls.state[i] == BallState.SPARE


def test_the_same_run_twice_gives_the_same_bits():
    def run():
        w = spares_world(range_cfg())
        for k in range(3):
            drop(w, dy=0.1 * k)
            drive(w, 0.4)
        drive(w, 2.5)
        return w.test_range.balls.positions().tobytes()
    assert run() == run()


def test_a_world_without_exits_parks_scored_balls_as_before(tmp_path):
    w = spares_world(range_cfg(range={"file": str(range_2026(tmp_path, exits=False))}))
    assert w.test_range.exits is None
    i = drop(w)
    drive(w, 3.0)
    assert w.test_range.balls.state[i] == BallState.SCORED


@pytest.mark.parametrize("exit, match", [
    ("pos = [0.7, 0.0]", r"\[\[goal\]\] 'g' \[\[goal\.exit\]\] #1 pos must be a list of 3 numbers"),
    ("pos = [0.7, 0.0, -1.0]\npitch_deg = 95", r"pitch_deg must be from -90 to 90"),
    ("pos = [0.7, 0.0, -1.0]\nspeed = -1", r"speed can't be negative"),
    ("pos = [0.7, 0.0, -1.0]\ndelay = -1", r"delay can't be negative"),
    ("pos = [0.7, 0.0, -1.0]\nspin = 3", r"unknown key 'spin'"),
])
def test_bad_exits_are_refused(tmp_path, exit, match):
    (tmp_path / "r.toml").write_text(f'''
[range]
name = "t"
ball = "2026-fuel"
[[goal]]
name = "g"
pos = [4.0, 4.0]
rim_height = 1.8
opening = {{ diameter = 1.0 }}
[[goal.exit]]
{exit}
''', encoding="utf-8")
    with pytest.raises(RangeError, match=match):
        load_range("r.toml", tmp_path)
