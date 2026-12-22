"""The anti-goal's guard: an idea on a standing robot does what it did on the Bench (bench-on-robot design,
"Equivalence test"): the same count out, the mean exit speed within 3%, the mean transit within 5%. The packed idea
has no exit (its balls pile against a stop): its row's length on the robot is within 5% of the Bench's."""
from pathlib import Path

import numpy as np
import pytest

from bench_on_robot import SLACK, bench_run, robot_run
from scrimmage.bench.spec import load_bench

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples" / "bench"
PACKED = ROOT / "tools" / "squishy_speed" / "packed_belt.toml"


def _compare(path: Path):
    bench, result = bench_run(path)
    end = max(p["t_out"] or 0.0 for p in bench) - min(p["t_in"] for p in bench if p["t_in"] is not None)
    robot, _ = robot_run(path, end + 2.5 + SLACK)
    b_out = [p for p in bench if p["t_out"] is not None]
    r_out = [p for p in robot if p["t_out"] is not None]
    assert len(r_out) == len(b_out) > 0, (len(r_out), len(b_out))
    b_speed, r_speed = np.mean([p["speed"] for p in b_out]), np.mean([p["speed"] for p in r_out])
    b_transit = np.mean([p["t_out"] - p["t_in"] for p in b_out])
    r_transit = np.mean([p["t_out"] - p["t_in"] for p in r_out])
    print(f"{path.name}: exit {b_speed:.3f} vs {r_speed:.3f} m/s, transit {b_transit:.3f} vs {r_transit:.3f} s")
    assert r_speed == pytest.approx(b_speed, rel=0.03)
    assert r_transit == pytest.approx(b_transit, rel=0.05)


def test_curved_ramp_on_a_robot_matches_the_bench(tmp_path):
    _compare(EXAMPLES / "curved_ramp.toml")


def test_hooded_fuel_on_a_robot_matches_the_bench(tmp_path):
    _compare(EXAMPLES / "hooded_fuel.toml")


def test_a_packed_idea_on_a_robot_matches_the_bench():
    bench, result = bench_run(PACKED)
    robot, _ = robot_run(PACKED, load_bench(PACKED).run.duration)   # no motors: the Bench feeds from t = 0
    b_x = sorted(p["end"][0] for p in bench if p["t_in"] is not None)
    r_x = sorted(p["end"][0] for p in robot)
    assert len(r_x) == len(b_x) == 12
    b_len, r_len = b_x[-1] - b_x[0], r_x[-1] - r_x[0]
    print(f"packed: row {b_len:.4f} vs {r_len:.4f} m")
    assert r_len == pytest.approx(b_len, rel=0.05)
