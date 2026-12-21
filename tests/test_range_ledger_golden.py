"""The ledger on ball-only fields steps as it did before a field could hold other kinds of piece.

tests/data/ledger_golden.json holds every piece's final qpos (rounded to 1e-9) and the counts of these runs, written
by the code before non-ball pieces were in the world:
    .venv/bin/python tests/test_range_ledger_golden.py
- "2026": test_range_discs.py's kitbot run behind range_ball_golden.npz (three spare balls: a lob at the blue hub, a
  ball rolling on the carpet and one dropped on the rim).
- "2026_shooter": the range fixtures' shooter robot on the 2026 range with its floor balls, two balls preloaded,
  driving forward with its intake, stages and launcher running, 3 s: launches, flight, scoring, the intake's pickups
  and the carpet's rolling resistance.
- "2013": test_range_disc_shooter.py's disc shooter on the 2013 range, four discs preloaded, shooting while it
  creeps forward, 3 s: disc launches, flight under the disc aerodynamics, and the discs landing.
- "intake": the intake example (examples/blocks/intake), its roller on, driving at the ball, 3 s.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from range_fixtures import drive, shooter_cfg  # noqa: E402
from scrimmage import fieldframe  # noqa: E402
from scrimmage.world import World  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "tests" / "data" / "ledger_golden.json"
INTAKE = ROOT / "examples" / "blocks" / "intake"


def _record(w) -> dict:
    """Every piece's qpos and the range's counts (the qpos rounded to 1e-9 when written to the golden file)."""
    b = w.test_range.balls
    qpos = [[float(x) for x in w.data.qpos[b._q[i]]] for i in range(b.n)]
    return {"qpos": qpos, "counts": w.test_range.counts()}


def _rounded(rec: dict) -> dict:
    return {**rec, "qpos": [[round(x, 9) for x in q] for q in rec["qpos"]]}


def run_2026() -> dict:
    from test_range_discs import _ball_range_run
    return _record(_ball_range_run())


def run_2026_shooter() -> dict:
    # world (6.4, 2.6, 0) given in the field frame [robot] start_pose reads (computed, so it turns back exactly)
    start = list(fieldframe.to_field(6.4, 2.6, 0.0, fieldframe.DEFAULT_SIZE))
    w = World(shooter_cfg(range={"preload": 2, "floor_balls": True}, robot={"start_pose": start}), None)
    drive(w, 3.0, p0=0.4, p1=-0.4, p2=0.8, p3=0.0, p5=1.0, p6=1.0, p7=1.0)
    return _record(w)


def run_2013() -> dict:
    from test_range_disc_shooter import disc_cfg
    w = World(disc_cfg(), None)
    drive(w, 3.0, p0=0.2, p1=-0.2, p2=0.45, p5=1.0)
    return _record(w)


def run_intake() -> dict:
    from scrimmage.blocks.program import load
    from scrimmage.blocks.run import world_for
    w = world_for(load(INTAKE / "intake.test.toml"))
    w.reset()
    drive(w, 3.0, p0=0.33, p1=-0.33, p2=0.5)
    return _record(w)


RUNS = {"2026": run_2026, "2026_shooter": run_2026_shooter, "2013": run_2013, "intake": run_intake}


def test_the_ledger_steps_as_before():
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    for name, run in RUNS.items():
        got, want = run(), golden[name]
        assert got["counts"] == want["counts"], name
        assert len(got["qpos"]) == len(want["qpos"]), name
        # Positions within 1 mm, not the file's 1e-9 rounding, and no orientations: a real change in how pieces
        # step moves them farther and changes the counts, which match exactly. The 2013 discs get 10 cm: on
        # MuJoCo 4 their bounces off the alliance wall amplify float differences between machines (CI's Linux
        # runners land them up to 3.5 cm from where the machine that wrote the golden does, and from each other);
        # their goals are in the counts. Their spin's phase (the quaternion) drifts by far more.
        atol = 0.1 if name == "2013" else 1e-3
        if name == "2026_shooter" and sys.platform != "linux":
            # Off Linux (Windows' libm) the intake's contacts tip the other way early on: it takes a neighbouring
            # floor ball (a ball at z = -20 is one in the robot) and the balls it pushes land elsewhere, though the
            # counts match exactly. So the balls it never touched must match; on Windows 64 of 412 don't.
            near = sum(bool(np.allclose(q[:3], w[:3], rtol=0, atol=atol)) for q, w in zip(got["qpos"], want["qpos"]))
            assert near >= 0.75 * len(want["qpos"]), (name, near, len(want["qpos"]))
            continue
        for q, w in zip(got["qpos"], want["qpos"]):
            np.testing.assert_allclose(q[:3], w[:3], rtol=0, atol=atol, err_msg=name)


if __name__ == "__main__":
    GOLDEN.write_text(json.dumps({name: _rounded(run()) for name, run in RUNS.items()}, indent=1) + "\n",
                      encoding="utf-8")
