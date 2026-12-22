"""`preload = N` on a Bench idea's part: N balls enter at its first inlet at reset, one as each clears it
(testrange/ideas.py IdeaPreload)."""
import numpy as np
import pytest

from range_fixtures import KITBOT, drive, range_cfg
from scrimmage.parts.model import PartError
from scrimmage.world import World
from test_bench_part_physics import PIECE, PLATE, R

TRAY = """
[bench]
name = "tray"
""" + PIECE + """
[[plate]]
name = "floor"
center = [0, 0, 0]
size = [0.5, 0.34, 0.01]
material = "polycarbonate"
""" + "".join(f"""
[[plate]]
name = "lip{i}"
center = [{x}, {y}, 0.04]
size = [{sx}, {sy}, 0.08]
material = "polycarbonate"
""" for i, (x, y, sx, sy) in enumerate([(0.255, 0, 0.01, 0.34), (-0.255, 0, 0.01, 0.34),
                                         (0, 0.175, 0.5, 0.01), (0, -0.175, 0.5, 0.01)]))
FEED = """
[[inlet]]
name = "feed"
center = [-0.17, 0, 0.25]
size = [0.01, 0.01, 0.01]
count = 1
velocity = [1.0, 0, 0]
"""
# an inlet just over the floor with no speed: the first ball stays under it, so the others can't come in
STILL = """
[[inlet]]
name = "feed"
center = [0, 0, {z}]
size = [0.01, 0.01, 0.01]
count = 1
""".format(z=0.005 + R + 0.01)


def world(tmp_path, text, preload, with_range=True):
    (tmp_path / "idea.toml").write_text(text)
    entry = {"name": "intake", "bench": "idea.toml", "attach": "drive.top", "pos": [0.0, 0.0, 0.4],
             "preload": preload}
    cfg = range_cfg(part=[*KITBOT, entry])
    if not with_range:
        cfg.pop("range")
    return World(cfg, tmp_path)


def test_preload_puts_n_balls_in_the_idea(tmp_path):
    w = world(tmp_path, TRAY + FEED, 3)
    drive(w, 3.0)
    tr = w.test_range
    assert tr.counts()["held"] == 3, tr.counts()
    held = [b for b in tr.ball_log() if b["held_by"] == "intake"]
    assert len(held) == 3 and all(b["origin"] == "preload" for b in held)
    assert tr.notes() == [], tr.notes()


def test_preload_waits_for_the_inlet_to_clear(tmp_path):
    w = world(tmp_path, TRAY + STILL, 3)
    drive(w, 2.0)
    assert w.test_range.counts()["held"] == 1
    assert "intake: 2 of 3 preloaded balls are still waiting at its inlet" in w.test_range.notes()


def test_reset_clears_idea_state(tmp_path):
    w = world(tmp_path, TRAY + STILL, 3)
    drive(w, 2.0)
    assert w.test_range.notes()
    w.reset()
    balls = w.test_range.balls
    assert not np.any(w.data.xfrc_applied[balls.bodies])
    assert w.test_range.notes() == [] and w.test_range.counts()["held"] == 0
    drive(w, 2.0)
    assert w.test_range.counts()["held"] == 1


def test_preload_needs_an_inlet(tmp_path):
    with pytest.raises(PartError) as e:
        world(tmp_path, PLATE, 2)
    assert ("intake", "preload") in e.value.fields, e.value.fields


def test_preload_needs_a_range(tmp_path):
    with pytest.raises(PartError) as e:
        world(tmp_path, TRAY + FEED, 2, with_range=False)
    assert ("intake", "preload") in e.value.fields, e.value.fields
