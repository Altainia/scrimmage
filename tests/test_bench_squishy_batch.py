"""The batched squishy law (a step's contacts as one numpy batch) against the scalar law and the frozen reference.

`SquishyContacts.apply` runs a step's contacts as arrays once there are at least `squishy.BATCH_MIN` of them, and one
by one below that. Both paths must give the frozen reference's results (tests/squishy_oracle.py, through the oracle
test's own checker), and each other's on the same state.
"""

import math
from pathlib import Path

import mujoco
import numpy as np
import pytest

import test_bench_squishy_oracle as oracle_test
from scrimmage.bench import squishy
from scrimmage.bench.build import build_bench
from scrimmage.bench.run import run_bench
from scrimmage.bench.spec import load_bench, parse_bench, with_overrides
from scrimmage.bench.squishy import SquishyContacts, _implicit, _implicit_batch

ROOT = Path(__file__).resolve().parents[1]
PACKED = ROOT / "tools/squishy_speed/packed_belt.toml"


def _iterations(s: float, a: float, scale: float) -> int:
    """How many Newton steps the scalar `_implicit` takes (0 when it returns s untouched)."""
    if a <= 0.0 or s <= 0.0:
        return 0
    x = max(s - a, s / (1.0 + a / scale))
    for i in range(50):
        t = math.tanh(x / scale)
        step = (x + a * t - s) / (1.0 + a * (1.0 - t * t) / scale)
        x -= step
        if abs(step) <= 1e-12 * s:
            return i + 1
    return 50


S_GRID = [-1.0, 0.0, 1e-9, 1e-6, 1e-4, 3e-3, 0.01, 0.03, 0.1, 0.5, 2.0, 30.0]
A_GRID = [-0.5, 0.0, 1e-9, 1e-6, 1e-4, 3e-3, 0.01, 0.1, 1.0, 10.0, 1e3]


@pytest.mark.parametrize("scale", [squishy.C.FRICTION_SLIP_SPEED, squishy.ROLL_SPIN_SCALE, 1.0])
def test_implicit_batch_matches_the_scalar_on_a_grid(scale):
    s, a = (np.array(v) for v in zip(*[(s, a) for s in S_GRID for a in A_GRID]))
    want = np.array([_implicit(float(si), float(ai), scale) for si, ai in zip(s, a)])
    got = _implicit_batch(s, a, scale)
    assert got.shape == s.shape
    np.testing.assert_allclose(got, want, rtol=1e-12, atol=0.0)
    # the grid has lanes that return at once (a <= 0 or s <= 0) and lanes converging at many different iterations
    counts = {_iterations(float(si), float(ai), scale) for si, ai in zip(s, a)}
    assert 0 in counts and len(counts) >= 4, counts


def test_implicit_batch_of_nothing():
    assert _implicit_batch(np.zeros(0), np.zeros(0), 0.01).shape == (0,)


class _Counting:
    """Counts the steps each path ran (the batched law is `_forces_batch`)."""

    def __init__(self, monkeypatch):
        self.batched = 0
        real = SquishyContacts._forces_batch
        counter = self

        def counted(self, *a, **k):
            counter.batched += 1
            return real(self, *a, **k)

        monkeypatch.setattr(SquishyContacts, "_forces_batch", counted)


@pytest.mark.parametrize("path, duration, min_touching", [
    ("examples/bench/curved_ramp.toml", None, 10),
    ("examples/bench/hooded_fuel.toml", None, 10),
    ("tools/squishy_speed/packed_belt.toml", 3.0, 40),
])
def test_batched_path_matches_the_frozen_reference(path, duration, min_touching, monkeypatch):
    monkeypatch.setattr(squishy, "BATCH_MIN", 0)
    count = _Counting(monkeypatch)
    oracle_test.test_squishy_matches_the_frozen_reference(path, duration, min_touching, monkeypatch)
    assert count.batched > 0


def test_scalar_path_matches_the_frozen_reference(monkeypatch):
    monkeypatch.setattr(squishy, "BATCH_MIN", 10**9)
    count = _Counting(monkeypatch)
    oracle_test.test_squishy_matches_the_frozen_reference("tools/squishy_speed/packed_belt.toml", 3.0, 40, monkeypatch)
    assert count.batched == 0


def _packed_states():
    """MjData copies of the packed lane every 0.25 s (balls on the floor, the walls and each other), with the
    contacts' own work and slip."""
    bench = parse_bench(with_overrides(load_bench(PACKED).raw, {"run.timestep": 1e-3, "run.duration": 3.0}),
                        PACKED.parent)
    states = []

    class _Grab(SquishyContacts):
        n = 0

        def apply(self, d):
            type(self).n += 1
            if type(self).n % 250 == 0:
                c = mujoco.MjData(self.m)
                mujoco.mj_copyData(c, self.m, d)
                states.append(c)
            return super().apply(d)

    from scrimmage.bench import run as bench_run
    old = bench_run.SquishyContacts
    bench_run.SquishyContacts = _Grab
    try:
        run_bench(bench)
    finally:
        bench_run.SquishyContacts = old
    return bench, build_bench(bench), states


def _apply(built, bench, state, batch_min, monkeypatch):
    monkeypatch.setattr(squishy, "BATCH_MIN", batch_min)
    sq = SquishyContacts(built, bench)
    d = mujoco.MjData(built.model)
    mujoco.mj_copyData(d, built.model, state)
    d.qfrc_applied[:] = 0.0
    d.xfrc_applied[:] = 0.0
    loads = sq.apply(d)
    return sq, d, loads


def _same_results(one, two):
    (sa, da, la), (sb, db, lb) = one, two
    kw = dict(rtol=oracle_test.RTOL, atol=oracle_test.ATOL)
    np.testing.assert_allclose(da.xfrc_applied, db.xfrc_applied, **kw)
    np.testing.assert_allclose(da.qfrc_applied, db.qfrc_applied, **kw)
    assert la.keys() == lb.keys()
    np.testing.assert_allclose([la[k] for k in la], [lb[k] for k in la], **kw)
    np.testing.assert_allclose(sa.work_on_piece, sb.work_on_piece, **kw)
    assert [(t.piece, t.shape, t.other) for t in sa.touches] == [(t.piece, t.shape, t.other) for t in sb.touches]
    np.testing.assert_allclose([t.normal for t in sa.touches], [t.normal for t in sb.touches], **kw)
    np.testing.assert_allclose([t.point for t in sa.touches], [t.point for t in sb.touches], **kw)


def test_both_sides_of_batch_min_give_the_same_forces(monkeypatch):
    bench, built, states = _packed_states()
    checked = 0
    for state in states:
        sq, d, _ = _apply(built, bench, state, 0, monkeypatch)
        n = sq.n_contacts   # the step's contact count, as apply weighs it against BATCH_MIN
        if n < 2:
            continue
        count = _Counting(monkeypatch)
        below = _apply(built, bench, state, n + 1, monkeypatch)   # n < BATCH_MIN: scalar
        assert count.batched == 0
        at = _apply(built, bench, state, n, monkeypatch)          # n == BATCH_MIN: batched
        assert count.batched == 1
        assert below[0].touches
        _same_results(below, at)
        checked += 1
    assert checked >= 5


def test_coincident_balls_are_skipped_on_both_paths(monkeypatch):
    """Two balls at one center (a zero-distance pair, dab < 1e-12) push nothing on each other, on either path."""
    bench, built, states = _packed_states()
    state = states[-1]
    lay = built.layout
    sq = SquishyContacts(built, bench)
    active = sq._active(state)
    assert len(active) >= 3
    a, b = (int(i) for i in active[:2])
    qa, qb = lay.piece_qpos[a], lay.piece_qpos[b]
    state.qpos[qb:qb + 7] = state.qpos[qa:qa + 7]
    mujoco.mj_kinematics(built.model, state)
    scalar = _apply(built, bench, state, 10**9, monkeypatch)
    batched = _apply(built, bench, state, 0, monkeypatch)
    for sq_, _, _ in (scalar, batched):
        assert not any({t.piece, t.other} == {a, b} for t in sq_.touches)
    _same_results(scalar, batched)


# ------------------------------------------------------------------------------------------- the shape prefilter

def _prefilter_model(mixed: bool, radius: float):
    """Three boxes on mocap bodies (one thin and long, like a plate), and with `mixed` a capsule and a cylinder too,
    and one free sphere of `radius`."""
    shapes = ['<body mocap="true"><geom type="box" size="0.3 0.004 0.05"/></body>',
              '<body mocap="true" pos="1 0 0"><geom type="box" size="0.05 0.05 0.05"/></body>',
              '<body mocap="true" pos="2 0 0"><geom type="box" size="0.2 0.1 0.01"/></body>']
    if mixed:
        shapes += ['<body mocap="true" pos="3 0 0"><geom type="capsule" size="0.02 0.1"/></body>',
                   '<body mocap="true" pos="4 0 0"><geom type="cylinder" size="0.05 0.02"/></body>']
    xml = (f'<mujoco><worldbody>{"".join(shapes)}<body><freejoint/><geom type="sphere" size="{radius}"/></body>'
           '</worldbody></mujoco>')
    m = mujoco.MjModel.from_xml_string(xml)
    return m, mujoco.MjData(m), np.arange(len(shapes)), len(shapes)


def _prefilter(m, geoms, ball_geom, r):
    """A SquishyContacts with only what `_near` reads: the model, the shape and piece geoms, and r."""
    sq = SquishyContacts.__new__(SquishyContacts)
    sq.m, sq.r = m, r
    sq.geoms = np.asarray(geoms, dtype=int)
    sq.piece_geoms = np.array([ball_geom])
    sq.geom_rbound = m.geom_rbound[sq.geoms]
    sq._setup_near()
    return sq


def _touching_dropped(near_fn, mixed: bool, radius: float, r: float, trials: int, seed: int) -> tuple[int, int]:
    """Place the ball near a random shape (rotated at random) on its faces, edges and corners: (touching pairs,
    those `near_fn` drops)."""
    rng = np.random.default_rng(seed)
    m, d, geoms, ball = _prefilter_model(mixed, radius)
    sq = _prefilter(m, geoms, ball, r)
    assert len(sq._box_cols) == 3 and (len(sq._box_cols) == len(geoms)) == (not mixed)
    fromto = np.zeros(6)
    touching = dropped = 0
    Rm = np.zeros(9)
    for _ in range(trials):
        for b in range(len(geoms)):
            q = rng.normal(size=4)
            d.mocap_quat[b] = q / np.linalg.norm(q)
            d.mocap_pos[b] = (b, 0, 0) + rng.normal(size=3) * 0.01
        g = int(rng.integers(len(geoms)))
        mujoco.mju_quat2Mat(Rm, d.mocap_quat[g])
        if m.geom_type[g] == mujoco.mjtGeom.mjGEOM_BOX:
            half = m.geom_size[g]
        else:
            half = np.full(3, m.geom_rbound[g])
        where = rng.integers(3)   # a face, an edge or a corner: that many axes pushed out to the surface
        loc = rng.uniform(-1, 1, 3) * half
        axes = rng.choice(3, size=where + 1, replace=False)
        loc[axes] = np.sign(rng.uniform(-1, 1, len(axes))) * (half[axes] + rng.uniform(-0.5, 1.0, len(axes)) * radius)
        d.qpos[0:3] = d.mocap_pos[g] + Rm.reshape(3, 3) @ loc
        d.qpos[3:7] = (1, 0, 0, 0)
        mujoco.mj_kinematics(m, d)
        near = near_fn(sq, d, np.array([0]))
        for j in range(len(geoms)):
            if mujoco.mj_geomDistance(m, d, ball, j, 1e-3, fromto) < 0.0:
                touching += 1
                dropped += not near[0, j]
    return touching, dropped


@pytest.mark.parametrize("mixed", [False, True], ids=["all boxes", "mixed"])
@pytest.mark.parametrize("radius, r", [(0.075, 0.075), (0.09, 0.075), (0.06, 0.075)],
                         ids=["ball is r", "ball bigger than r", "ball smaller than r"])
def test_the_prefilter_never_drops_a_touching_pair(mixed, radius, r):
    touching, dropped = _touching_dropped(SquishyContacts._near, mixed, radius, r, trials=4000, seed=7)
    assert touching > 1500, touching
    assert dropped == 0, (dropped, touching)


def test_the_prefilter_check_catches_a_box_test_without_its_edges_and_corners(monkeypatch):
    """The check above bites: a box test that adds the distances outside each face (the L1 norm, too big off an edge
    or a corner) drops touching pairs, and the check counts them."""
    def l1(self, d, diff, boxes):
        q = np.vecdot(diff[:, :, None, :], d.geom_xmat[boxes].reshape(-1, 3, 3).transpose(0, 2, 1))
        return np.maximum(np.abs(q) - self._box_half, 0.0).sum(axis=2) ** 2

    monkeypatch.setattr(SquishyContacts, "_box_gap2", l1)
    _, dropped = _touching_dropped(SquishyContacts._near, False, 0.075, 0.075, trials=2000, seed=7)
    assert dropped > 0


# --------------------------------------------------------------------------------------- the batch setting

@pytest.mark.parametrize("value, want", [(None, 8), ("", 8), ("0", 0), ("12", 12), ("1e9", 10**9), (" 6 ", 6)])
def test_batch_min_reads_the_environment_value(value, want):
    assert squishy._batch_min(value) == want


@pytest.mark.parametrize("value", ["many", "-1", "nan", "inf"])
def test_batch_min_refuses_a_bad_value_naming_the_variable(value):
    with pytest.raises(ValueError, match="SCRIMMAGE_SQUISHY_BATCH_MIN"):
        squishy._batch_min(value)
