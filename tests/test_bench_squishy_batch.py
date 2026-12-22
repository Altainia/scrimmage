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
