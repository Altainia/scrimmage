"""Setup's start (`[setup] start` in a test): where the robot starts, from the field's start.

With a hook and a bar, the robot slides straight ahead (or back) from its start until that hook touches that bar
(`touch_forward`: steps of SWEEP_STEP, then halving to SWEEP_TOL, stopping TOUCH_GAP short so it starts touching
nothing); then forward_in, left_in and turn_deg move it in its own frame (`moved`; without a hook and bar, from the
field's start). `placed_config` writes the result as the config's [robot] start_pose (in the WPILib 2027 field
frame, as people write one) in place of its [range] start, so the run builds the robot there. Poses here are the
start-pose frame's (x, y, heading in degrees) in the world frame, as parts/assemble.py robot_start gives them.
"""

from __future__ import annotations

import math
from pathlib import Path

import mujoco
import numpy as np

from .. import i18n
from ..flexcontact import contact_ids
from .program import TestFileError

IN = 0.0254
SWEEP_STEP = 0.005    # m: the first search's step
SWEEP_MAX = 3.0       # m: how far ahead (or back) the hook is looked for
SWEEP_TOL = 1e-4      # m: the halving stops this close to the touch
TOUCH_GAP = 5e-4      # m: the robot starts this far short of touching


def hook_geoms(model, body: str) -> set[int]:
    """The geoms of body `body` that touch things (the test's hook: conditions.py's _body_geoms, colliding only)."""
    return {g for g in range(model.ngeom) if model.body(model.geom_bodyid[g]).name == body
            and (int(model.geom_contype[g]) or int(model.geom_conaffinity[g]))}


def bar_geoms(world, bar: str) -> set[int]:
    from ..terrain.climb import hold_geoms
    layout = world.parts.layout if world.parts is not None else None
    if layout is None or (bar not in layout.bars and bar not in layout.switches):    # a chain's contacts are a flex's
        return set()
    return set(hold_geoms(world.model, layout).get(bar, []))


def start_heading(world) -> float:
    """The start-pose frame's heading in degrees: the robot's root turn at its start, less the root part's own."""
    d = mujoco.MjData(world.model)
    mujoco.mj_forward(world.model, d)
    q = d.qpos[world.free_qadr + 3:world.free_qadr + 7].copy()
    if world.parts is not None:
        off = np.asarray(world.parts.root_offset[1], float)
        inv = np.array([off[0], -off[1], -off[2], -off[3]])
        frame = np.zeros(4)
        mujoco.mju_mulQuat(frame, q, inv)
        q = frame
    w, x, y, z = q
    return math.degrees(math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))


def start_frame(world) -> tuple[float, float, float]:
    """The start-pose frame's (x, y, heading deg) in the world: the robot's root at its start, less the root part's
    offset (World.set_robot_pose's inverse)."""
    d = mujoco.MjData(world.model)
    mujoco.mj_forward(world.model, d)
    q = world.free_qadr
    h = start_heading(world)
    x, y = float(d.qpos[q]), float(d.qpos[q + 1])
    if world.parts is not None:
        off = world.parts.root_offset[0]
        c, s = math.cos(math.radians(h)), math.sin(math.radians(h))
        x, y = x - (c * off[0] - s * off[1]), y - (s * off[0] + c * off[1])
    return x, y, h


def touch_forward(world, hook: str, bar: str) -> float:
    """How far (m, + ahead) the robot slides from its start until `hook` touches `bar`, less TOUCH_GAP. A
    TestFileError in words when the hook or bar isn't there, the hook touches nothing, or it never meets the bar."""
    m = world.model
    if mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, hook) < 0:
        raise TestFileError(i18n.t('no body "{body}" on this robot (Setup\'s start puts it at a bar)', body=hook))
    bars = bar_geoms(world, bar)
    if not bars:
        raise TestFileError(i18n.t('no bar "{bar}" on this field (Setup\'s start puts a hook at it)', bar=bar))
    mine = hook_geoms(m, hook)
    if not mine:
        raise TestFileError(i18n.t("{hook} touches nothing, so it can't start at a bar: in the Part tab, set its How it "
                                   "touches things", hook=hook))
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    q = world.free_qadr
    x0, y0 = float(d.qpos[q]), float(d.qpos[q + 1])
    h = math.radians(start_heading(world))
    c, s = math.cos(h), math.sin(h)

    def touching(t: float) -> bool:
        d.qpos[q], d.qpos[q + 1] = x0 + t * c, y0 + t * s
        mujoco.mj_fwdPosition(m, d)
        ids = contact_ids(m, d)
        for i in range(d.ncon):
            a, b = int(ids[i, 0]), int(ids[i, 1])
            if d.contact.dist[i] < 0 and ((a in mine and b in bars) or (b in mine and a in bars)):
                return True
        return False

    if touching(0.0):     # already in it: back out
        hit, free = 0.0, None
        t = -SWEEP_STEP
        while t >= -SWEEP_MAX:
            if not touching(t):
                free = t
                break
            hit, t = t, t - SWEEP_STEP
        if free is None:
            raise TestFileError(i18n.t("{hook} is stuck in {bar}: backing the robot away doesn't free it",
                                       hook=hook, bar=bar))
    else:
        free, hit = 0.0, None
        t = SWEEP_STEP
        while t <= SWEEP_MAX:
            if touching(t):
                hit = t
                break
            free, t = t, t + SWEEP_STEP
        if hit is None:
            raise TestFileError(i18n.t("{hook} never touches {bar} with the robot going straight ahead from the field's "
                                       "start: pick another hook or bar", hook=hook, bar=bar))
    while abs(hit - free) > SWEEP_TOL:
        mid = (hit + free) / 2
        if touching(mid):
            hit = mid
        else:
            free = mid
    return free - math.copysign(TOUCH_GAP, hit - free)


def moved(base: tuple[float, float, float], forward_m: float, start: dict) -> tuple[float, float, float]:
    """`base` (x, y, heading deg) slid `forward_m` ahead, then Setup's forward_in, left_in (in its own frame) and
    turn_deg."""
    x, y, h = base
    f = forward_m + start.get("forward_in", 0.0) * IN
    l = start.get("left_in", 0.0) * IN
    c, s = math.cos(math.radians(h)), math.sin(math.radians(h))
    return x + c * f - s * l, y + s * f + c * l, h + start.get("turn_deg", 0.0)


def placed_config(raw: dict, start: dict, cfg_dir: Path | None, base_world=None) -> dict:
    """A copy of the config dict starting the robot where Setup's `start` puts it: its [robot] start_pose (the field
    frame) in place of a [range] start. `base_world()` builds the World at the config's own start, needed only for a
    hook and a bar."""
    from .. import fieldframe
    from ..parts.assemble import robot_start
    base = robot_start(raw, cfg_dir)
    forward = touch_forward(base_world(), start["hook"], start["bar"]) if "hook" in start else 0.0
    x, y, h = moved(base, forward, start)
    fx, fy, fh = fieldframe.to_field(x, y, h, fieldframe.size_for_config(raw, cfg_dir))
    robot = {**raw.get("robot", {}), "start_pose": [fx, fy, fh]}
    out = {**raw, "robot": robot}
    if isinstance(raw.get("range"), dict):
        out["range"] = {k: v for k, v in raw["range"].items() if k != "start"}
    return out
