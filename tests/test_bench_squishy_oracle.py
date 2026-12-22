"""The live squishy contacts against the frozen reference (tests/squishy_oracle.py), call by call, on real runs.

Speeding up scrimmage/bench/squishy.py must not change a Bench result beyond float noise. Every SAMPLE_EVERY-th
`apply` of a run, the reference applies to a copy of the same MjData (with the same accumulated work and wheel slip),
and the two must agree: the forces and torques on the pieces, the reactions on the shafts, the loads, the work, the
slip and the touches.
"""

import math
from pathlib import Path

import mujoco
import numpy as np
import pytest

import squishy_oracle
from scrimmage.bench import run as bench_run
from scrimmage.bench.run import run_bench
from scrimmage.bench.spec import load_bench, parse_bench, with_overrides
from scrimmage.bench.squishy import SquishyContacts

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_EVERY = 25
RTOL, ATOL = 1e-9, 1e-12


def _same(a, b):
    np.testing.assert_allclose(np.asarray(a, dtype=float), np.asarray(b, dtype=float), rtol=RTOL, atol=ATOL)


class _Checked(SquishyContacts):
    samples = 0
    touching = 0

    def __init__(self, built, bench):
        super().__init__(built, bench)
        self._oracle = squishy_oracle.SquishyContacts(built, bench)
        self._calls = 0

    def apply(self, d):
        self._calls += 1
        if self._calls % SAMPLE_EVERY:
            return super().apply(d)
        o = self._oracle
        copy = mujoco.MjData(self.m)
        mujoco.mj_copyData(copy, self.m, d)
        o.work_on_piece[:] = self.work_on_piece
        o.wheel_slip[:] = self.wheel_slip
        o.wheel_slip_t[:] = self.wheel_slip_t
        oracle_loads = o.apply(copy)
        loads = super().apply(d)
        _same(d.xfrc_applied, copy.xfrc_applied)
        _same(d.qfrc_applied, copy.qfrc_applied)
        assert loads.keys() == oracle_loads.keys()
        _same([loads[k] for k in loads], [oracle_loads[k] for k in loads])
        _same(self.work_on_piece, o.work_on_piece)
        _same(np.nan_to_num(self.wheel_slip, nan=-1.0), np.nan_to_num(o.wheel_slip, nan=-1.0))
        _same(self.wheel_slip_t[np.isfinite(self.wheel_slip_t)], o.wheel_slip_t[np.isfinite(o.wheel_slip_t)])
        assert [(t.piece, t.shape, t.other) for t in self.touches] == [(t.piece, t.shape, t.other) for t in o.touches]
        _same([t.normal for t in self.touches], [t.normal for t in o.touches])
        _same([t.point for t in self.touches] or [[0, 0, 0]], [t.point for t in o.touches] or [[0, 0, 0]])
        type(self).samples += 1
        type(self).touching += bool(self.touches)
        return loads


@pytest.mark.parametrize("path, duration, min_touching", [
    ("examples/bench/curved_ramp.toml", None, 10),
    ("examples/bench/hooded_fuel.toml", None, 10),
    ("tools/squishy_speed/packed_belt.toml", 3.0, 40),
])
def test_squishy_matches_the_frozen_reference(path, duration, min_touching, monkeypatch):
    file = ROOT / path
    over = {"run.timestep": 1e-3} | ({"run.duration": duration} if duration else {})
    bench = parse_bench(with_overrides(load_bench(file).raw, over), file.parent)
    monkeypatch.setattr(_Checked, "samples", 0)
    monkeypatch.setattr(_Checked, "touching", 0)
    monkeypatch.setattr(bench_run, "SquishyContacts", _Checked)
    run_bench(bench)
    assert _Checked.samples > 0
    assert _Checked.touching >= min_touching, (_Checked.touching, _Checked.samples)


def test_speed_script_runs(capsys):
    import importlib.util
    spec = importlib.util.spec_from_file_location("squishy_speed", ROOT / "tools" / "squishy_speed.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.main(["--repeat", "1", "--duration", "0.2", str(ROOT / "tools/squishy_speed/packed_belt.toml")]) == 0
    out = capsys.readouterr().out
    assert "real time" in out and "packed_belt" in out
    assert not math.isnan(mod.measure(ROOT / "tools/squishy_speed/packed_belt.toml", 1e-3, 0.1))


def test_the_speed_scripts_packed_belt_really_packs(monkeypatch):
    """The speed target is for balls pressing on each other; at the end of the run most of the twelve must be in a
    row against the stop, touching their neighbors."""
    last = {}

    class _Last(SquishyContacts):
        def apply(self, d):
            loads = super().apply(d)
            last["pairs"] = sum(t.other is not None for t in self.touches) // 2
            last["stop"] = loads["stop"]
            return loads

    monkeypatch.setattr(bench_run, "SquishyContacts", _Last)
    file = ROOT / "tools/squishy_speed/packed_belt.toml"
    run_bench(parse_bench(with_overrides(load_bench(file).raw, {"run.timestep": 1e-3}), file.parent))
    assert last["pairs"] >= 8, last
    assert last["stop"] > 0.0, last
