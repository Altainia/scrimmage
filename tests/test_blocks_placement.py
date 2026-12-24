"""Setup's start: a hook slid straight ahead to a bar, then moved by Setup's offsets (scrimmage/blocks/placement.py)."""
import math
import shutil
from pathlib import Path

import mujoco
import numpy as np
import pytest

from scrimmage import fieldframe
from scrimmage.blocks import placement as PL
from scrimmage.blocks.program import TestFileError, loads
from scrimmage.blocks.run_setup import world_for
from scrimmage.config import build_world, load_config

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "blocks" / "ladder_climber"
HOOK = "climber.hook_A"


@pytest.fixture(scope="module")
def world():
    return build_world(load_config(EXAMPLE / "climber-standin.toml"))


def _touching(world, s):
    """Whether HOOK touches rung1 with the robot slid `s` m ahead of its start."""
    m, d = world.model, mujoco.MjData(world.model)
    mujoco.mj_forward(m, d)
    q = world.free_qadr
    h = math.radians(PL.start_heading(world))
    d.qpos[q] += s * math.cos(h)
    d.qpos[q + 1] += s * math.sin(h)
    mujoco.mj_fwdPosition(m, d)
    hook, bar = PL.hook_geoms(m, HOOK), PL.bar_geoms(world, "rung1")
    return any(c.dist < 0 and {c.geom1, c.geom2} & hook and {c.geom1, c.geom2} & bar for c in d.contact[:d.ncon])


def test_the_hook_slides_ahead_until_it_touches_the_bar(world):
    s = PL.touch_forward(world, HOOK, "rung1")
    assert 0.4 < s < 0.7, s
    assert not _touching(world, s)                      # it stops just short (TOUCH_GAP)
    assert _touching(world, s + 0.003)


def test_a_bar_the_hook_never_meets_says_so(world):
    with pytest.raises(TestFileError, match="never touches rung4"):
        PL.touch_forward(world, HOOK, "rung4")          # the top rung is far above the hook


def test_a_hook_or_bar_that_isnt_there_says_so(world):
    with pytest.raises(TestFileError, match="no body \"climber.nope\""):
        PL.touch_forward(world, "climber.nope", "rung1")
    with pytest.raises(TestFileError, match="no bar \"rung9\""):
        PL.touch_forward(world, HOOK, "rung9")
    with pytest.raises(TestFileError, match="touches nothing"):
        PL.touch_forward(world, "climber.crank", "rung1")      # "Only shows": no collision


def test_offsets_move_the_start_in_the_robots_own_frame():
    base = (2.0, 4.0, 90.0)
    x, y, h = PL.moved(base, 0.5, {"forward_in": 10, "left_in": 5, "turn_deg": -30})
    assert x == pytest.approx(2.0 - 5 * 0.0254) and y == pytest.approx(4.0 + 0.5 + 10 * 0.0254)
    assert h == pytest.approx(60.0)
    assert PL.moved(base, 0.0, {}) == pytest.approx(base)


def _test(tmp_path, start):
    for f in ("climber-standin.toml",):
        shutil.copy(EXAMPLE / f, tmp_path / f)
    shutil.copytree(EXAMPLE / "parts", tmp_path / "parts")
    text = f'[test]\nrobot = "climber-standin.toml"\n\n[setup]\nstart = {start}\n\n[[block]]\ndo = "wait"\nseconds = 0.1\n'
    path = tmp_path / "t.test.toml"
    path.write_text(text, encoding="utf-8")
    return loads(text, path)


def _frame(world):
    """The robot's start-pose frame point and heading in the world: the root body's pose less the root offset."""
    m, d = world.model, mujoco.MjData(world.model)
    mujoco.mj_forward(m, d)
    q = world.free_qadr
    h = PL.start_heading(world)
    off, _ = world.parts.root_offset
    c, s = math.cos(math.radians(h)), math.sin(math.radians(h))
    return d.qpos[q] - (c * off[0] - s * off[1]), d.qpos[q + 1] - (s * off[0] + c * off[1]), h


def test_a_run_starts_with_the_hook_at_the_bar_moved_by_the_offsets(world, tmp_path):
    program = _test(tmp_path, '{ hook = "climber.hook_A", bar = "rung1", forward_in = -2, left_in = 3, turn_deg = 0 }')
    placed = world_for(program)
    s = PL.touch_forward(world, HOOK, "rung1")
    bx, by, bh = _frame(world)
    px, py, ph = _frame(placed)
    assert ph == pytest.approx(bh, abs=1e-6)
    c, n = math.cos(math.radians(bh)), math.sin(math.radians(bh))
    f, l = s - 2 * 0.0254, 3 * 0.0254
    assert px == pytest.approx(bx + c * f - n * l, abs=1e-6) and py == pytest.approx(by + n * f + c * l, abs=1e-6)


def test_offsets_alone_move_it_from_the_fields_start(world, tmp_path):
    placed = world_for(_test(tmp_path, "{ turn_deg = 90 }"))
    bx, by, bh = _frame(world)
    px, py, ph = _frame(placed)
    assert (px, py) == pytest.approx((bx, by), abs=1e-6) and ph == pytest.approx(bh + 90, abs=1e-6)
