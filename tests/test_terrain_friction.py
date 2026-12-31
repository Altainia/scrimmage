"""A tread on a field element gets the element's friction (the 2026 BUMP's HDPE), not the larger of the two.

MuJoCo combines two geoms' frictions by taking the larger, so a 1.2 tread on the 0.6 BUMP would grip it as it does
the carpet. Each tread and element ground surface is an explicit contact pair instead (build_elements.pair_treads):
the contact MuJoCo would make, but with the element's sliding friction. Balls, bumpers and the carpet are as before.
"""

from __future__ import annotations

import copy
import math

import mujoco
import numpy as np
import pytest

from range_fixtures import range_cfg
from scrimmage.protocol import HalState
from scrimmage.testrange.build_elements import ELEMENT_GROUP
from scrimmage.world import World
from test_terrain_physics import (COASTING_KITBOT, G, TOE_X, lock_joint, onto_slope, ramp_world, settle, tread_wheels)

HAL = HalState()
TREAD_MU = 1.1          # the stock differential's wheel_friction
HDPE_MU = 0.6           # the BUMP's friction
BUMP_X, BUMP_Y = 4.625, 2.513       # 2026-bump's BUMP's crest


def bump_world(floor_balls: bool = False) -> World:
    return World(range_cfg(part=copy.deepcopy(COASTING_KITBOT),
                           range={"file": "2026-bump", "start": "approach", "floor_balls": floor_balls}), None)


def contacts(w: World, a: set[int], b: set[int]) -> list:
    """The contacts between a geom of `a` and one of `b`."""
    return [c for c in w.data.contact[:w.data.ncon]
            if (c.geom[0] in a and c.geom[1] in b) or (c.geom[1] in a and c.geom[0] in b)]


def treads(w: World) -> set[int]:
    return {w.model.geom(n).id for n in w.parts.tread_geoms}


def surfaces(w: World) -> set[int]:
    """The element ground geoms."""
    m = w.model
    return {g for g in range(m.ngeom) if m.geom_group[g] == ELEMENT_GROUP and m.geom(g).name.startswith("element.")}


def park(w: World, x: float, z: float) -> None:
    """Put the robot at (x, BUMP_Y), its origin at height z, and find the contacts there."""
    q = w.free_qadr
    w.data.qpos[q:q + 3] = [x, BUMP_Y, z]
    w.data.qvel[:] = 0.0
    mujoco.mj_forward(w.model, w.data)


def test_a_tread_on_the_bump_has_the_hdpes_friction_and_on_the_carpet_its_own():
    w = bump_world()
    m = w.model
    carpet = {m.geom("carpet").id}
    settle(w, 0.3)
    flat = contacts(w, treads(w), carpet)
    assert flat
    assert all(c.friction[0] == pytest.approx(TREAD_MU) for c in flat)
    # copies: data.contact is overwritten by the next step
    dim, friction = int(flat[0].dim), flat[0].friction.copy()
    solref, solimp = flat[0].solref.copy(), flat[0].solimp.copy()
    park(w, BUMP_X, float(w.data.qpos[w.free_qadr + 2]) + 0.14)
    for _ in range(600):
        w.step(HAL)
        on = contacts(w, treads(w), surfaces(w))
        if on:
            break
    assert on
    for c in on:
        assert c.friction[0] == c.friction[1] == pytest.approx(HDPE_MU)
        assert c.geom[0] in treads(w)                   # in the order MuJoCo's own contact would have them
        # Only the sliding friction differs from the same tread's contact with the carpet.
        assert c.dim == dim
        np.testing.assert_allclose(c.friction[2:], friction[2:])
        np.testing.assert_allclose(c.solref, solref)
        np.testing.assert_allclose(c.solimp, solimp)
    geoms = [tuple(sorted(c.geom)) for c in contacts(w, treads(w), surfaces(w))]
    assert max(geoms.count(p) for p in geoms) <= 4       # the pair's contacts alone, not doubled by a dynamic pair


def test_every_tread_is_paired_with_every_bump_surface_of_the_full_field():
    w = World(range_cfg(), None)        # the whole 2026 field, four BUMPs
    want = {(t, s) for t in treads(w) for s in surfaces(w)}
    m = w.model
    got = {tuple(sorted((int(m.pair_geom1[i]), int(m.pair_geom2[i])))) for i in range(m.npair)}
    assert len(treads(w)) > 0 and len(surfaces(w)) >= 4 * 5
    assert got == {tuple(sorted(p)) for p in want}
    assert m.npair == len(want)


def test_the_partners_treads_are_paired_too():
    w = World(range_cfg(partner={"start": [3.0, 6.0, 0.0]}), None)
    m = w.model
    partners = {g for g in range(m.ngeom) if m.geom(g).name.startswith("partner.") and ".tread" in m.geom(g).name}
    assert partners
    assert partners <= {int(g) for i in range(m.npair) for g in (m.pair_geom1[i], m.pair_geom2[i])}


def test_balls_and_bumpers_on_the_bump_are_as_before():
    w = bump_world(floor_balls=True)
    m = w.model
    ball = next(g for g in range(m.ngeom) if m.geom(g).name.startswith("ball."))
    body = int(m.geom_bodyid[ball])
    qa = int(m.jnt_qposadr[m.body_jntadr[body]])
    w.data.qpos[qa:qa + 3] = [BUMP_X - 0.3, BUMP_Y, 0.20]
    for _ in range(400):
        w.step(HAL)
        hit = contacts(w, {ball}, surfaces(w))
        if hit:
            break
    assert hit and all(c.friction[0] == pytest.approx(HDPE_MU) and c.dim == 6 for c in hit)
    bumpers = {m.geom(n).id for n in w.parts.bumper_geoms}
    rest_z = float(w.data.qpos[w.free_qadr + 2])
    for z in np.arange(rest_z + 0.2, rest_z, -0.005):       # lower the robot over the crest until a bumper meets it
        park(w, BUMP_X, float(z))
        hit = contacts(w, bumpers, surfaces(w))
        if hit:
            break
    assert hit and all(c.friction[0] == pytest.approx(HDPE_MU) and c.dim == 3 for c in hit)


SLIDE_DEG = 15.0         # the BUMP's ramps
SLIDE_SPEED = 1.5        # m/s down the slope, wheels locked
SLIDE_TOLERANCE = 0.1    # of the distance


def brake_on_slope(tmp_path, friction: float) -> tuple[float, np.ndarray]:
    """The kitbot on a 15 deg ramp of `friction`, its wheels locked, sliding down it from SLIDE_SPEED: (how far it
    slides before stopping, its final qpos)."""
    w = ramp_world(tmp_path, COASTING_KITBOT, deg=SLIDE_DEG, height=0.5, deck=0.2, friction=friction)
    m, d = w.model, w.data
    settle(w, 0.5)
    for _, j, _r in tread_wheels(w):                    # brake them: each wheel held where it is
        lock_joint(w, m.joint(j).name, float(d.qpos[m.jnt_qposadr[j]]))
    onto_slope(w, SLIDE_DEG, TOE_X + 1.1)
    settle(w, 0.5)                                      # holds there: tan 15 deg is 0.27
    start = d.qpos[w.free_qadr:w.free_qadr + 3].copy()
    d.qvel[w.free_dadr:w.free_dadr + 3] = -SLIDE_SPEED * d.xmat[w.robot_body].reshape(3, 3)[:, 0]
    settle(w, 1.0)
    assert np.linalg.norm(d.qvel[w.free_dadr:w.free_dadr + 3]) < 0.02
    return float(np.linalg.norm(d.qpos[w.free_qadr:w.free_qadr + 3] - start)), d.qpos.copy()


def test_a_braking_robot_slides_down_the_hdpe_as_its_friction_says(tmp_path):
    th = math.radians(SLIDE_DEG)
    want = SLIDE_SPEED ** 2 / (2.0 * G * (HDPE_MU * math.cos(th) - math.sin(th)))    # 0.36 m; a 1.1 tread: 0.14 m
    slid, qpos = brake_on_slope(tmp_path, HDPE_MU)
    assert slid == pytest.approx(want, rel=SLIDE_TOLERANCE)
    np.testing.assert_array_equal(brake_on_slope(tmp_path, HDPE_MU)[1], qpos)        # the same every run
