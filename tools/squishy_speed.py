"""How fast the Bench's squishy contacts run: simulated seconds per wall second for a few bench files.

Not a test (CI runners are slower and noisy). The target for bench-on-robot piece 1 was the packed lane
(tools/squishy_speed/packed_belt.toml, 12 balls in a row pressing on each other) at 4x real time or better at the
World's 1 ms step on the owner's machine. On the development machine it ran 1.0x before the speed-up and 3.1x
after; the speedup pass (a step's contacts as one numpy batch) targets 5x and took it from 3.2x to 5.1x. Anyone
changing scrimmage/bench/squishy.py runs this and tests/test_bench_squishy_oracle.py (the change must not move a
result beyond float noise), with the batch setting at its default and at both ends.

The batch setting: a step with scrimmage.bench.squishy.BATCH_MIN contacts or more runs them as one numpy batch, fewer
one by one. The environment variable SCRIMMAGE_SQUISHY_BATCH_MIN, read when squishy.py is imported, overrides it: 0
batches every step, a huge value (1000000000) never does. Time either path, or check both against the oracle:

    SCRIMMAGE_SQUISHY_BATCH_MIN=0 PYTHONPATH=$PWD .venv/bin/python tools/squishy_speed.py

    PYTHONPATH=$PWD .venv/bin/python tools/squishy_speed.py [--timestep 1e-3] [--repeat 3] [--duration S] [--profile]
                                                            [bench files...]
"""

import argparse
import cProfile
import pstats
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FILES = [ROOT / "tools/squishy_speed/packed_belt.toml", ROOT / "examples/bench/hooded_fuel.toml",
                 ROOT / "examples/bench/curved_ramp.toml"]


def _bench(path: Path, timestep: float, duration: float | None):
    from scrimmage.bench.spec import load_bench, parse_bench, with_overrides
    over = {"run.timestep": timestep} | ({"run.duration": duration} if duration else {})
    return parse_bench(with_overrides(load_bench(path).raw, over), path.parent)


def measure(path: Path, timestep: float, duration: float | None) -> float:
    """Simulated seconds per wall second for one run of the bench file."""
    from scrimmage.bench.run import run_bench
    bench = _bench(Path(path), timestep, duration)
    t = time.perf_counter()
    result = run_bench(bench)
    return result.t_end / (time.perf_counter() - t)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("files", nargs="*", type=Path)
    ap.add_argument("--timestep", type=float, default=1e-3)
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--duration", type=float, default=None)
    ap.add_argument("--profile", action="store_true")
    a = ap.parse_args(argv)
    for path in a.files or DEFAULT_FILES:
        if a.profile:
            from scrimmage.bench.run import run_bench
            bench = _bench(path, a.timestep, a.duration)
            prof = cProfile.Profile()
            prof.runcall(run_bench, bench)
            pstats.Stats(prof, stream=sys.stdout).sort_stats("cumulative").print_stats(25)
        best = max(measure(path, a.timestep, a.duration) for _ in range(max(1, a.repeat)))
        print(f"{path.stem:<14} {best:5.1f}x real time  (best of {a.repeat}, {a.timestep * 1e3:g} ms)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
