# Speedup pass — design

Owner (2026-12-21): "We'll have a speedup optimization pass as future work, so remember this idea for then": compute a
step's squishy contacts all at once as numpy arrays (batch the law across contacts, vectorize the `_implicit` Newton
with a fixed iteration count and masks), checked against tests/squishy_oracle.py; also the Bench run loop's per-ball
`speed()` norm. Every choice the owner hasn't made is marked **(my call)**.

## Why

The squishy law runs Bench ideas on the Bench and, since bridge piece 2, on the robot. A packed lane (12 balls pressed
in a row, tools/squishy_speed/packed_belt.toml) runs at 3.2x real time at the World's 1 ms step on the development
machine; on a robot, every idea adds that cost to the World's step (the Drive tab says "slower than real time" when it
can't keep up, 2d). The infinite zones (PR #83) added a field cost too, which a reviewer measured at about 50-75 µs a
step on the 2026 field.

Profile of the packed lane (cProfile, 6 s run): `SquishyContacts.apply` 73% of the run; inside it `_forces` (77k
calls), `_piece_pairs`, `_implicit` (155k calls) and `_shape_contacts`; the run loop's per-ball `speed()` via
`np.linalg.norm` (111k calls) about 8%.

## Goals

- The packed lane at **5x real time or better** at 1 ms on the development machine (my call: from 3.2x; the
  piece-1 target was 4x on the owner's machine), and the other two benchmark files (hooded_fuel, curved_ramp) no slower.
- The law's results unchanged: tests/test_bench_squishy_oracle.py (call by call against the frozen reference,
  rtol 1e-9, atol 1e-12) passes untouched, and every other test passes.
- The zones' per-step cost down: a full floor source doesn't recount every step; sinks and the pool don't scan every
  slot every step; `scoring_log()` doesn't rebuild its list from all retired logs on every read.

## Non-goals

- A different contact model or step size; multi-threading; a compiled extension (my call: numpy only, no new
  dependency).
- Speeding up MuJoCo's own step.

## Approaches

1. **Batch per step (chosen, my call).** Gather a step's contacts (ball-shape and ball-ball) into arrays, compute the
   law in numpy for all of them, scatter forces and torques with `np.add.at`. The Newton solve runs a fixed number
   of iterations on the whole array with a convergence mask (the scalar version stops at |step| <= 1e-12 s; masked
   lanes stop updating once converged, so each lane's arithmetic is the scalar's). Fewer Python calls; numpy's
   per-call overhead is paid once per step, not per contact.
2. **Keep scalar, micro-optimize.** Piece 1 already did this (tuples, no numpy in the inner loop); little left.
3. **numba / C extension.** A new dependency and a build step on Windows. Refused.

A small-batch caveat: with few contacts (a single ball on a plate), numpy's overhead can exceed the scalar code's
time. The batched path is used when a step has at least `BATCH_MIN` contacts (my call: measured, the crossover on
this machine), the scalar path otherwise; both stay, and the oracle checks both.

## Left to the builder

- The array layout, `BATCH_MIN`'s value from a measurement, and which parts of `apply` batch (shape candidates,
  pair finding, the law, the scatter).
- The zones changes' exact form, within "same counts, same balls made in the same places for the same seed".
