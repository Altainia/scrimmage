# Squishy contacts speed-up (bench-on-robot piece 1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `SquishyContacts.apply` (scrimmage/bench/squishy.py) fast enough that a packed idea leaves the World
well above real time, with every Bench result unchanged.

**Architecture:** Freeze today's `squishy.py` as a test oracle and check the new code against it on real runs, call
by call, to float noise. Then cut the Python overhead the spike found (per-contact numpy calls on 3-vectors,
small allocations, repeated MuJoCo queries), guided by a speed script kept in the repo.

**Tech Stack:** Python 3.11+, numpy, MuJoCo 4 Python bindings, pytest.

**Spec:** docs/superpowers/specs/2026-12-21-bench-on-robot-design.md (section "Piece 1: the squishy law's overhead").

## Global Constraints

- Target: the spike's packed belt (12 balls, 1 ms) at **4x real time or better** on the owner's machine, measured by
  a benchmark script kept in the repo (not a CI test: CI runners are slower and noisy). Baseline today: 1.9x.
- Results unchanged: the Bench reference tests and the example runs pass within their current tolerances. A change
  in any Bench result beyond float noise is a bug.
- No new compiled dependency (no numba, cython, C extension).
- The squishy law stays the Bench's code, shared later by the robot (piece 2): keep `SquishyContacts`' public
  surface (`__init__(built, bench)`, `apply(d) -> dict[str, float]`, `work_on_piece`, `wheel_slip`, `wheel_slip_t`,
  `touches` as `list[Touch]`) and its class-docstring contract.
- American spellings; no user-facing strings are expected (if one appears, it goes through i18n).
- Tests run as `PYTHONPATH=$PWD /home/altainia/code/scrimmage/.venv/bin/python -m pytest -q -p no:cacheprovider ...`;
  never `uv run` in the repo root.

## Review Focus

1. A moving shape (a shaft wheel, a springy bar) touched by two balls in one step: each reaction must still go into
   `qfrc_applied`, with the Jacobian taken at each contact's own point (a cache keyed by body alone would be wrong).
   Covered by the oracle test on `hooded_fuel` (Task 1) and a two-ball wheel case (Task 2).
2. A ball exactly touching nothing, or a zero-length arm / zero slip / zero rolling spin: the early-outs
   (`length < 1e-12`, `sm > 1e-12`, `wr > 1e-9`, `N <= 0`) must stay identical, or a resting ball starts to creep.
   Covered by the existing `test_ball_at_rest_on_a_plate` and `test_parked_pieces_feel_nothing`.
3. Merging order: contacts merged per body deepest-first; reordering contacts (for batching) changes which one is
   kept. The oracle test compares `touches` (shape, piece, normal) per sampled call (Task 1).
4. `apply` called with stale kinematics (right after `mj_step`): the refresh (`mj_kinematics`, `mj_comPos`,
   `mj_comVel`) must stay at the top of `apply`. Covered by the oracle test, which calls `apply` straight after
   `mj_step` as run.py does.
5. `work_on_piece` and `wheel_slip` accumulate across calls: a speed-up that writes them only on sampled steps, or
   per active index instead of per pool index, breaks the energy check. The oracle test syncs them before each
   sampled call and compares after (Task 1).

---

### Task 1: The oracle and the speed script

**Files:**
- Create: `tests/squishy_oracle.py` (a verbatim copy of today's `scrimmage/bench/squishy.py`; only its relative
  imports made absolute, plus a first docstring line saying it is the frozen pre-speed-up reference and must not
  change)
- Create: `tests/test_bench_squishy_oracle.py`
- Create: `tools/squishy_speed/packed_belt.toml` (the spike's packed belt, below)
- Create: `tools/squishy_speed.py`

**Interfaces:**
- Produces: `tests/squishy_oracle.SquishyContacts` (same constructor and `apply` as the live one);
  `tools/squishy_speed.py` with `main(argv: list[str] | None = None) -> int` and `measure(path: Path, timestep: float,
  duration: float | None) -> float` returning simulated seconds per wall second.

`tools/squishy_speed/packed_belt.toml`, exactly:

```toml
# The bench-on-robot spike's packed conveyor: 12 FUEL balls carried by a belt into an end wall, all pressing on each
# other. tools/squishy_speed.py times it; it is not an example idea.
[bench]
name = "packed_belt"
author = "speed script"
idea = "a belt packs 12 balls against a wall"
[piece]
preset = "2026-fuel"
[[plate]]
name = "belt"
center = [1.2, 0.0, -0.01]
size = [2.6, 0.3, 0.02]
surface_speed = 1.0
[[plate]]
name = "left"
center = [1.2, 0.17, 0.1]
size = [2.6, 0.02, 0.2]
[[plate]]
name = "right"
center = [1.2, -0.17, 0.1]
size = [2.6, 0.02, 0.2]
[[plate]]
name = "stop"
center = [2.4, 0.0, 0.1]
size = [0.02, 0.3, 0.2]
[[inlet]]
name = "feed"
center = [0.1, 0.0, 0.08]
size = [0.001, 0.001, 0.001]
count = 12
rate = 4.0
velocity = [1.0, 0.0, 0.0]
[[outlet]]
name = "never"
center = [5.0, 0.0, 0.0]
size = [0.1, 0.1, 0.1]
[run]
duration = 6.0
```

- [ ] **Step 1: Write the oracle test**

`tests/test_bench_squishy_oracle.py` patches `scrimmage.bench.run.SquishyContacts` with a subclass `Checked` that
builds a `squishy_oracle.SquishyContacts(built, bench)` beside itself. On every `SAMPLE_EVERY = 25`th `apply` call it:
copies `d` into a fresh `MjData` (`mujoco.mj_copyData`), copies its own `work_on_piece`, `wheel_slip` and
`wheel_slip_t` into the oracle, calls `oracle.apply(copy)` and then `super().apply(d)`, and compares:

```python
RTOL, ATOL = 1e-9, 1e-12

def _same(a, b):
    np.testing.assert_allclose(a, b, rtol=RTOL, atol=ATOL)

# after both applies, on each sampled call:
_same(d.xfrc_applied, copy.xfrc_applied)
_same(d.qfrc_applied, copy.qfrc_applied)
assert loads.keys() == oracle_loads.keys()
_same([loads[k] for k in loads], [oracle_loads[k] for k in loads])
_same(self.work_on_piece, oracle.work_on_piece)
_same(np.nan_to_num(self.wheel_slip, nan=-1.0), np.nan_to_num(oracle.wheel_slip, nan=-1.0))
assert [(t.piece, t.shape, t.other) for t in self.touches] == [(t.piece, t.shape, t.other) for t in oracle.touches]
_same([t.normal for t in self.touches], [t.normal for t in oracle.touches])
```

and counts the sampled calls that had at least one touch. Tests, one per bench, each run through `run_bench` at
`run.timestep = 1e-3` (the World's step; `with_overrides`):

```python
@pytest.mark.parametrize("path, duration, min_touching", [
    ("examples/bench/curved_ramp.toml", None, 10),
    ("examples/bench/hooded_fuel.toml", None, 10),
    ("tools/squishy_speed/packed_belt.toml", 3.0, 40),
])
def test_squishy_matches_the_frozen_reference(path, duration, min_touching, monkeypatch): ...
    # asserts every sampled comparison above, and touching_samples >= min_touching
```

- [ ] **Step 2: Run it**

Run: `PYTHONPATH=$PWD .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_bench_squishy_oracle.py`
Expected: 3 passed (the oracle is today's code, so it must agree with itself; a failure here is a bug in the test's
copying or syncing). Then break it on purpose: change `MERGE_DEG` in `scrimmage/bench/squishy.py` to 31.0, run
again, Expected: at least one FAIL; put 30.0 back.

- [ ] **Step 3: Write the speed script**

`tools/squishy_speed.py`: `measure` runs `run_bench` on the file with `run.timestep` overridden (and `run.duration`
when given) and returns `result.t_end / wall`. `main` takes `--timestep` (default `1e-3`), `--repeat` (default 3,
best of), `--duration`, `--profile` (cProfile the first run, print the top 25 by cumulative time), and paths
(default: `tools/squishy_speed/packed_belt.toml`, `examples/bench/hooded_fuel.toml`,
`examples/bench/curved_ramp.toml`). It prints one line per file: `packed_belt  1.9x real time  (best of 3, 1 ms)`.
A module docstring states the target (packed belt at 4x or better on the owner's machine) and that it is not a test.

- [ ] **Step 4: Smoke-test the script**

Add `test_speed_script_runs` to `tests/test_bench_squishy_oracle.py`: `main(["--repeat", "1", "--duration", "0.2",
"tools/squishy_speed/packed_belt.toml"])` returns 0 and prints a line containing `real time`.
Run the file. Expected: 4 passed. Then run the script for the baseline and note it in the commit message:
`PYTHONPATH=$PWD .venv/bin/python tools/squishy_speed.py`. Expected: packed_belt about 1.9x.

- [ ] **Step 5: Commit**

```bash
git add tests/squishy_oracle.py tests/test_bench_squishy_oracle.py tools/squishy_speed.py tools/squishy_speed/packed_belt.toml
git commit -m "Squishy speed: a frozen reference, a call-by-call check against it, and a speed script (baseline <N>x)"
```

### Task 2: Cut the overhead

**Files:**
- Modify: `scrimmage/bench/squishy.py`
- Test: `tests/test_bench_squishy.py`, `tests/test_bench_squishy_oracle.py`

**Interfaces:**
- Consumes: Task 1's oracle test and `tools/squishy_speed.py`.
- Produces: the same public surface of `SquishyContacts` (Global Constraints). Private helpers may change freely.

- [ ] **Step 1: Write the two-ball wheel test (Review Focus 1)**

In `tests/test_bench_squishy.py`, `test_two_balls_on_one_wheel_each_take_their_own_reaction`: a bench with one
driven shaft wheel and two balls pressed onto it at different points of its rim in one step; assert the shaft's
`qfrc_applied` equals the sum of `-(r_i x f_i) . axis` over the two touches (from `touches[i].point` and each
ball's force in `xfrc_applied`) within 1e-9 relative. Run it. Expected: PASS on today's code (it pins behavior a
per-body cache could break; it is a guard, not a RED test, and the commit message says so).

- [ ] **Step 2: Profile**

Run: `PYTHONPATH=$PWD .venv/bin/python tools/squishy_speed.py --profile tools/squishy_speed/packed_belt.toml`
Expected: the top entries are inside `squishy.py` (`np.cross`, `np.linalg.norm`, `_forces`, `_body_velocity`,
`_piece_pairs`), as the spike found.

- [ ] **Step 3: Rewrite the hot path**

The spike measured: `np.cross` 2.9 s of 6.6 s; a plain-float 3-vector cross alone gives 2.8x. Approach (the
builder's within these rules): per-contact math on Python floats or small tuples instead of numpy 3-vector calls
(cross, dot, norm, scaling); no `.copy()` or new arrays per contact; MuJoCo queries (`mj_objectVelocity`, `mj_jac`)
only for moving bodies and only once per contact as today; `_piece_pairs`' pair search stays vectorized. Keep every
threshold, early-out and the merge order exactly. After each change run the oracle test and the speed script.

- [ ] **Step 4: Verify**

Run: `PYTHONPATH=$PWD .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_bench_squishy.py tests/test_bench_squishy_oracle.py tests/test_bench_reference.py tests/test_bench_run.py tests/test_bench_examples.py`
Expected: all pass.
Run: `PYTHONPATH=$PWD .venv/bin/python tools/squishy_speed.py`
Expected: packed_belt at 4.0x real time or better. If the reachable number is below 4x with the oracle test green,
stop there: ledger a ruling with the number reached and what the profile shows is left, and report it to the owner
(the target is the spec's; whether a lower number is enough for piece 2 is theirs).

- [ ] **Step 5: Commit**

```bash
git add scrimmage/bench/squishy.py tests/test_bench_squishy.py
git commit -m "Squishy contacts: plain-float per-contact math; packed belt <N>x real time (was <M>x), results unchanged"
```

### Task 3: Docs and the full suite

**Files:**
- Modify: `docs/bench.md` ("How accurate is this?" or "Known limits": one short paragraph saying the squishy law holds
  at a 1 ms step (the World's) within 2% of the Bench's 0.1 ms on the examples, with the spike's numbers, and naming
  `tools/squishy_speed.py` and `tests/squishy_oracle.py` for anyone changing `squishy.py`)

- [ ] **Step 1: Write the paragraph**

Numbers from the spec's spike section only (curved ramp 2.50 vs 2.48 m/s, hooded FUEL 8.72 vs 8.89 m/s), plus the
packed belt's speed measured in Task 2.

- [ ] **Step 2: Run the docs and i18n checks, then the full suite in the background**

Run: `PYTHONPATH=$PWD .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_bench_docs.py tests/test_i18n.py`
Expected: pass.
Run the full suite to a log (about 40 minutes): `PYTHONPATH=$PWD .venv/bin/python -m pytest -q -p no:cacheprovider -x tests > <workspace>/full.log 2>&1`
Expected: all pass.

- [ ] **Step 3: Commit**

```bash
git add docs/bench.md
git commit -m "Bench docs: the squishy law at the World's step, and how to check a change to it"
```
