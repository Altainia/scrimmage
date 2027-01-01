"""A tread on a field element gets the element's friction (the 2026 BUMP's HDPE), not the larger of the two; a bumper
gets its own.

MuJoCo combines two geoms' frictions by taking the larger, so a 1.2 tread on the 0.6 BUMP would grip it as it does
the carpet, and a 0.3 bumper would slide on it with 0.6. Each tread, each bumper and each element ground surface is
an explicit contact pair instead (build_elements.pair_treads): the contact MuJoCo would make, but with the element's
sliding friction for a tread and the bumper's own for a bumper. Balls and the carpet are as before.
"""

from __future__ import annotations

import copy
import math

import mujoco
import numpy as np
import pytest

from range_fixtures import range_cfg
from scrimmage.protocol import HalState
from scrimmage.testrange.build_elements import ELEMENT_GROUP, mix_tread_pairs, pair_treads
from scrimmage.world import World
from test_terrain_physics import (COASTING_KITBOT, G, TOE_X, lock_joint, onto_slope, ramp_world, settle, tread_wheels)

HAL = HalState()
TREAD_MU = 1.1          # the stock differential's wheel_friction
HDPE_MU = 0.6           # the BUMP's friction
BUMPER_MU = 0.3         # the stock chassis's bumpers' (scrimmage/parts/assemble.py BUMPER_FRICTION)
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


def bumpers(w: World) -> set[int]:
    return {w.model.geom(n).id for n in w.parts.bumper_geoms}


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


def test_every_tread_and_bumper_is_paired_with_every_bump_surface_of_the_full_field():
    w = World(range_cfg(), None)        # the whole 2026 field, four BUMPs
    want = {(g, s) for g in treads(w) | bumpers(w) for s in surfaces(w)}
    m = w.model
    got = {tuple(sorted((int(m.pair_geom1[i]), int(m.pair_geom2[i])))) for i in range(m.npair)}
    assert len(treads(w)) > 0 and len(bumpers(w)) > 0 and len(surfaces(w)) >= 4 * 5
    assert got == {tuple(sorted(p)) for p in want}
    assert m.npair == len(want)


def test_the_partners_treads_and_bumpers_are_paired_too():
    w = World(range_cfg(partner={"start": [3.0, 6.0, 0.0]}), None)
    m = w.model
    paired = {int(g) for i in range(m.npair) for g in (m.pair_geom1[i], m.pair_geom2[i])}
    for kind in (".tread", ".bumper"):
        partners = {g for g in range(m.ngeom) if m.geom(g).name.startswith("partner.") and kind in m.geom(g).name}
        assert partners, kind
        assert partners <= paired, kind


def test_a_geom_that_doesnt_collide_or_has_a_priority_gets_no_pair():
    """An explicit pair ignores contype and conaffinity, so a bumper drawn with collide = false (a bumper's look)
    would start touching the BUMP; and a geom with its own priority is left to it."""
    spec = mujoco.MjSpec()
    spec.worldbody.add_geom(name="element.bump.ramp", type=mujoco.mjtGeom.mjGEOM_BOX, size=[1, 1, 0.1],
                            group=ELEMENT_GROUP, contype=1, conaffinity=2)
    body = spec.worldbody.add_body(name="robot", pos=[0, 0, 1])
    for name, kw in {"solid": {"contype": 2, "conaffinity": 1}, "look": {"contype": 0, "conaffinity": 0},
                     "first": {"contype": 2, "conaffinity": 1, "priority": 1}}.items():
        body.add_geom(name=name, type=mujoco.mjtGeom.mjGEOM_BOX, size=[0.1, 0.1, 0.1], **kw)
    pairs = pair_treads(spec, ["solid", "look", "first"], bumpers=["solid", "look", "first"])
    assert [(g, surface) for _name, g, surface, _own in pairs] == [("solid", "element.bump.ramp")] * 2
    assert [own for *_rest, own in pairs] == [False, True]      # a tread takes the surface's friction, a bumper its own


def test_balls_on_the_bump_are_as_before_and_bumpers_have_their_own_friction():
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
    rest_z = float(w.data.qpos[w.free_qadr + 2])
    for z in np.arange(rest_z + 0.2, rest_z, -0.005):       # lower the robot over the crest until a bumper meets it
        park(w, BUMP_X, float(z))
        hit = contacts(w, bumpers(w), surfaces(w))
        if hit:
            break
    assert hit
    for c in hit:
        a, b = (int(g) for g in c.geom)
        bumper, surface = (a, b) if a in bumpers(w) else (b, a)
        assert c.friction[0] == c.friction[1] == pytest.approx(BUMPER_MU)
        # the rest as MuJoCo would mix the two geoms (equal solmix: the mean solref and solimp)
        assert c.dim == max(m.geom_condim[bumper], m.geom_condim[surface]) == 3
        larger = np.maximum(m.geom_friction[bumper], m.geom_friction[surface])
        np.testing.assert_allclose(c.friction[2:], larger[[1, 2, 2]])
        np.testing.assert_allclose(c.solref, (m.geom_solref[bumper] + m.geom_solref[surface]) / 2.0)
        np.testing.assert_allclose(c.solimp, (m.geom_solimp[bumper] + m.geom_solimp[surface]) / 2.0)
    geoms = [tuple(sorted(c.geom)) for c in hit]
    assert max(geoms.count(p) for p in geoms) <= 4       # the pair's contacts alone, not doubled by a dynamic pair


def test_a_bumper_with_its_own_friction_keeps_it_on_an_element_and_a_tread_takes_the_elements():
    """A bumper geom's own `friction` is its friction on an element too, above the HDPE's or below it; a tread's is
    the element's either way."""
    spec = mujoco.MjSpec()
    spec.worldbody.add_geom(name="element.bump.ramp", type=mujoco.mjtGeom.mjGEOM_BOX, size=[1, 1, 0.1],
                            group=ELEMENT_GROUP, contype=1, conaffinity=2, friction=[HDPE_MU, 0.005, 0.0001])
    body = spec.worldbody.add_body(name="robot", pos=[0, 0, 1])
    body.add_freejoint()
    for name, mu in {"grippy": 0.9, "slick": 0.1, "tread": 1.2}.items():
        body.add_geom(name=name, type=mujoco.mjtGeom.mjGEOM_BOX, size=[0.1, 0.1, 0.1], contype=2, conaffinity=1,
                      friction=[mu, 0.01, 0.001])
    pairs = pair_treads(spec, ["tread"], bumpers=["grippy", "slick"])
    model = spec.compile()
    mix_tread_pairs(spec, model, pairs)
    got = {g: model.pair_friction[model.pair(name).id].tolist() for name, g, _surface, _own in pairs}
    assert got == {"tread": pytest.approx([HDPE_MU, HDPE_MU, 0.01, 0.001, 0.001]),
                   "grippy": pytest.approx([0.9, 0.9, 0.01, 0.001, 0.001]),
                   "slick": pytest.approx([0.1, 0.1, 0.01, 0.001, 0.001])}
    assert spec.pair(pairs[1][0]).friction[0] == pytest.approx(0.9)       # the spec says so too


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
