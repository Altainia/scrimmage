# Bench fit: a Bench shooter on the robot

Date: 2026-12-21. Status: design, for the owner's review. Reviewed by a fresh reader against the code; its questions are settled in
the text (see "Calls made in review" at the end).

## Intent

At kickoff a student tries shooter ideas on the Bench, compares them and picks one. Today that is where the Bench
stops: the robot (the Drive tab, block tests, scenarios, `launcher aim`) shoots with its own launcher models, which
know nothing about the idea. The bridge carries a Bench shooter to the robot, so the robot shoots the way the Bench
said it would: the same exit speed at each wheel speed, the same angle and spin, and the same dip of the wheel per
shot.

The robot can't run the Bench's contact physics (about 0.3 s of computer time per ball, too slow for a match), so it
runs a **fitted model**: a table of what the idea does, measured on the Bench by a sweep, looked up on the robot.
This follows the project's fidelity guideline: each mechanism has a detailed standalone model and a simplified form
for the whole-robot sim, fitted from the standalone one.

## Goals

- Any Bench idea that shoots a ball out of an outlet can be fitted: a hooded wheel, a two-wheel pinch, a bounce bar.
- On the robot, a fitted shooter matches the Bench at every tested point, by construction.
- The motor, flywheel and battery work on the robot as they do now: the robot program commands the shooter motor and
  the shaft speeds up, sags the battery and dips per shot.
- A fixed hood and an articulated hood both work.
- Everything that uses the robot's shooter today works with a fitted one: Drive, block tests, scenarios, the Test
  range's beam breaks and hopper, and `scrimmage launcher aim`.
- One step from the Bench tab ("Fit for a robot") and one CLI command (`scrimmage bench fit`) make the fit; one key in
  the robot config (`[shooter] fit = "..."`) uses it.

## Non-goals

- Intakes and feeders. The robot's ball path is counted (stages with surface speeds), not simulated; bridging intakes
  is a separate project, after this one.
- Pieces other than balls (NOTE, disc). The fitted shooter is `[shooter] kind = "ball"` only. A Bench idea fed a NOTE
  or a disc is refused with that reason.
- Extrapolation. Outside the swept range the table holds its edge values and says so; it never guesses a trend.
- Copying the idea's shapes onto the robot. The robot keeps the stock `launcher` part for its mount, motor, inertia
  and picture.
- Changing the Bench or the launcher model's physics.

## Anti-goals (a failure even if it runs)

- A robot shot that differs from the Bench at a tested point by more than the table's own interpolation.
- A fit that silently goes stale: the idea edited after the fit and the robot still shooting the old idea without a
  word.
- A fit used with a different ball from the one the Bench used, without a word.
- Words a student can't follow (`[shooter]` errors in TOML jargon, unexplained tables).

## Approaches (decided with the owner, 2026-12-21)

- **A. Tune the existing launcher model** to the Bench (reuse `scrimmage measure`'s shot fitter, the Bench runs as
  the "shots"). Still physics, extrapolates sensibly, but only for ideas shaped like a hooded wheel, and its one tuned
  number can't follow the grip/slip difference: the two models disagree by up to 20% at high wheel speeds (docs/bench.md,
  How accurate is this?).
- **B. A fitted response table** (chosen). A Bench sweep of wheel speeds (and hood angles) records each point's exit
  speed, angle, spin and energy per shot; the robot looks them up. Works for every Bench shooter and matches it at
  every tested point; knows nothing outside the tested range.
- **C. Both.** Twice the work and two answers for students to choose between.

The owner chose B: it is the only one that brings every Bench idea across and never disagrees with the Bench at a
tested point, and its limit (no extrapolation) is easy to state.

## The design

### 1. Making the fit: `scrimmage bench fit`

```
scrimmage bench fit IDEA.toml [--shaft NAME] [--speeds LOW:HIGH:N] [--hood KEY=LOW:HIGH:N] [--out FIT.toml]
```

- **The lead shaft** is the shaft the robot's shooter motor drives. Default: the idea's only speed-controlled shaft;
  with several, `--shaft` is required and the error lists them. Other speed-controlled shafts are scaled with it, at
  the ratio the idea gives them (a pinch's top and bottom wheels keep their ratio); coupled shafts follow as they do
  now; free rollers stay free.
- **Speeds:** `--speeds` in the lead shaft's rps. Default: 6 points, from 40% to 120% of the idea's own
  `target_rps`, so the idea's own point is inside the table.
- **Hood (articulated only):** `--hood CURVE=LOW:HIGH:N` names the idea's hood curve and the **exit angles** to try,
  in degrees above horizontal (default N = 5). The fit sets that curve's `end_deg` to the exit angle + 90: a curve's
  end is measured round the shaft from forward, as the launcher part's hood is (`hooded.toml`'s 140 is a 50 degree
  exit). Only a curve's end can be the hood in this version: any other key is refused, naming what is accepted. The
  table's hood axis is that exit angle, the same angle the robot's `hood_range`, `set_hood_angle` and the aim solver
  use. Without `--hood` the fit is for a fixed hood.
- **The runs** are an ordinary Bench sweep (bench/run.py, one run per point, the idea's own `[piece]`, inlets,
  outlets and `[run]`; `[sweep]` in the file is ignored). Each point is run with the idea's `count` pieces. Points
  run one after another, as `bench sweep` does (bench/compare.py): 30 points × ~3 s is under 2 minutes.
- **The outlet** is the first one (as the tables' `exit_speed` column is). Pieces through other outlets, jammed,
  escaped or timed out count against the point's `out_fraction`.
- **What a point stands for: the wheel at speed.** A table point is what a ball does when it meets the wheels at the
  point's speed. The robot then makes its own dip (the shot's energy taken out of its shaft) and looks up the next
  ball at the speed the wheel has then, so the Bench's dip must not be in the table too. The Bench run records, for
  each piece and each shaft it touched, the time of its first and last touch and the shaft's speed at the first touch
  (a new `touches` field on `PieceOutcome`, from the `shaft_touch` and speed trace `_Run` already keeps). A piece
  **counts for the point** when it met the lead shaft within 2% of the point's speed (the first piece always does:
  feeding waits for that); pieces that met a dipped wheel are left out of the exit numbers. The point records how
  many counted.
- **Per point, recorded:** lead shaft rps (the target), hood exit angle (articulated only), and from the counting
  pieces that left through the outlet: median exit speed (m/s), its standard deviation, median elevation (deg),
  median yaw (deg), median backspin (rps: the exit spin's component about the lead shaft's axis, signed so backspin
  is positive; the robot's ball takes backspin only, so sidespin is dropped), the median **contact time** (s, the
  piece's first touch of any driven wheel to its last), the **energy per shot** (J: the sum over every driven shaft,
  the lead and the ones scaled or coupled with it, of `energy_per_piece_j`), `counted` and `out_fraction` (of all
  pieces fed at that point). A point where no counting piece got out has `exit_speed = nan`.
- **The fit file** (`<idea>.fit.toml` next to the idea, or `--out`), human-readable TOML:

```toml
[fit]
idea = "hooded.toml"                  # relative to this file
idea_sha256 = "..."                   # of the idea's text when fitted: the robot warns when it no longer matches
made = "2026-12-21T14:03:00"
scrimmage = "0.x.y"
lead_shaft = "shooter"
wheel_diameter = 0.1016               # m, the lead shaft's largest wheel (the robot part must match, see 3)
shaft_inertia = 0.0021                # kg m², wheel_inertia + added_inertia summed over the driven shafts
hood = "fixed"                        # or "articulated", with hood_curve = "hood"
piece = { preset = "2020-power-cell", diameter = 0.178, mass = 0.142 }
feed_speed = 1.0                      # m/s, the idea's inlet speed (the robot's stage speed is compared to it)

[[point]]
rps = 26.7
exit_speed = 3.91
exit_speed_sd = 0.04
elevation_deg = 51.2
yaw_deg = 0.0
backspin_rps = 9.8
contact_s = 0.031
energy_j = 1.32
counted = 3
out_fraction = 1.0
# hood_deg = 40.0 (the exit angle) for an articulated fit
```

- The command prints a short table (speed, exit speed, angle, out of N) and the file's path, and warns about points
  where `out_fraction` is below 0.9 or no piece got out.
- **Agent tool:** `bench_fit(path, shaft, speeds, hood, out)` in the MCP server, returning the same table.

### 2. Making the fit from the Bench tab

On the stage, beside Sweep: **Fit for a robot…** (enabled when the idea has an outlet and a ball piece). The dialog:

- the lead shaft (a select when there are several), the speed range (in the Units setting's shown unit for wheel
  speed, rps or rpm as the Bench already shows), and "The hood moves on the robot" with the key select (the Sweep
  dialog's key list, labeled the same way) and its angle range;
- Run: runs as a job like Sweep (the existing job queue, lock and "Running…" line);
- the result: a chart of exit speed against wheel speed (one line per hood angle), the points with a low
  `out_fraction` marked, the file's path, and the line to put in the robot config, ready to copy:
  `[shooter] fit = "../kickoff/hooded.fit.toml"` with the path relative to the robot config the app knows of, else
  relative to the session folder with a note to adjust it.

### 3. Using the fit on the robot: `[shooter] fit`

```toml
[shooter]
part = "shooter"                      # the stock launcher part: mount, motor, inertia, picture, hood joint
fit = "../kickoff/hooded.fit.toml"    # relative to the config
lanes = [0.0]
[hopper] ...  [[stage]] ...  [intake] ...  [[beam_break]] ...   # unchanged
```

- `fit` is allowed only with `kind = "ball"` (the default). With `fit`, `setup`, `[wheels]` and `[hood]` are refused
  (the fit replaces them), naming the key: "with fit, the Bench idea is the shooter: remove [wheels]". `[air]` stays
  (the flight).
- **Checks when the config loads**, each naming both numbers:
  - the part's `wheel_diameter` must equal the fit's `wheel_diameter` within 2%: the table's speeds are the wheel's;
  - the range's ball must match the fit's piece (diameter within 3% and mass within 10%) — an error, because the
    table is that ball's;
  - articulated fit with a fixed-hood part, or the other way round: an error;
  - an articulated part's `hood_range` outside the fit's hood angles: a warning (the table holds its edge);
  - the part's inertia (`wheel_moi + added_moi`) more than 20% from the fit's `shaft_inertia`: a warning (the robot's
    dip per shot will differ from the Bench's);
  - the idea file missing, or its sha256 not the fit's: a warning ("the idea changed since it was fitted: fit it
    again"), not an error — the fit still runs;
  - a fitted shooter is always UNCALIBRATED wherever the launcher model's is reported today: the Bench takes no
    measurement files yet, so its numbers are estimates.
- **Several driven shafts on the Bench, one on the robot.** The robot part has one shaft (one motor model, count and
  gearing). It carries the whole shot: the table's energy is every driven shaft's, and the inertia check compares
  the part with all of them. A pinch idea's two motors are the robot part's `count = 2`; the docs say so.
- **`FittedLauncher`** (new, `scrimmage/testrange/fitted.py`), the same interface the range uses for `Launcher`
  (launcher/model.py): `shaft`, `insert(fed, t)`, `step(dt, voltage)`, `set_hood_angle(deg)`, `positions()`,
  `in_contact()`, `default_dt()`, `exit_angle_deg`, `time` and `r_path` (runtime.py reads both). `Shooter.reset`
  (testrange/shooter.py), which builds `Launcher` today, builds a `FittedLauncher` when `[shooter] fit` is set.
  - The shaft is the existing `ShaftModel` from the part's motor, count, gearing and inertia, external bus, exactly
    as today.
  - `insert` starts a pass: the ball is in contact for the table's `contact_s` at the wheel speed it met.
  - During a pass the shaft carries a load that takes the table's `energy_j` out of it, spread evenly over the pass
    (a torque `energy / (contact × ω)` each substep, ω the shaft's speed then; never more than would stop it).
  - At the end of the pass the ball exits: speed, elevation, yaw and backspin are the table's at **the wheel speed
    when the ball entered** (a table point is the wheel at that speed as the ball meets it, see 1) and the hood angle
    at the exit. Bilinear interpolation in rps (and hood angle); outside the table, the edge value. A point with no
    exit speed (nothing got out) gives `status = "jammed"`.
  - Exit position and direction: as for `Launcher`, both from one angle (testrange/launch.py `exit_state`: the exit
    point is at that angle + 90 round the shaft on `r_path`). The fitted launcher's `launch_deg` is the table's
    elevation, so the exit point moves a little round the hood with it; the yaw is the table's.
  - `ExitedBall.energy` is filled so its identity holds: `from_shaft = energy_j`, the exit terms from the exit speed
    and spin, the rest in `slip_loss`.
- **Messages** a robot run gives (in its report, the Test tab's notes): a shot taken outside the table's speeds or
  hood angles, once per run ("the shooter ran at 92 rps, above the 80 rps the fit was made to; the shot used the
  80 rps numbers"); a shot at a point with `out_fraction` below 0.9, once per run; a ball fed from the last stage
  more than 50% faster or slower than the fit's `feed_speed`, once per run (the stage's surface speed comes from the
  robot program, so this can only be known while running).

### 4. Aiming tables

`scrimmage launcher aim` with a fitted shooter solves over the table: the flight is the existing flight model from the
table's exit speed, elevation and spin at the launcher's height. Distances the table can't reach (above its top
speed at every hood angle) are marked unreachable as today, with "the fit's speeds don't reach it: fit to higher
speeds".

### 5. Where it shows

- docs/bench.md: a "Fit for a robot" section (what the table is, how to make one, what it can't do).
- docs/test-range.md: `[shooter] fit` in the `[shooter]` table, and a short section on the fitted shooter (what it
  keeps from the part, what it takes from the fit, its warnings).
- docs/bench-tab.md: the button and dialog.
- An example: `examples/bench/hooded.fit.toml` made from `hooded.toml`, and a robot config using it
  (`configs/` or `examples/`, on the existing range).

## Constraints

- American spellings; en-GB entries only where the spelling differs (scrimmage/locales/en-GB.json).
- Every page string through literal `t()` / `tn()`; every Python message through `i18n.t`.
- Units: files and CSVs SI; the page in the Units setting.
- Runs on Linux, Windows and macOS (paths in the fit file relative, forward slashes).
- CI time: the new tests use few points and pieces (a 3-point fit of a 2-piece idea) so they add seconds, not minutes.

## What is left to the builder

- Module layout inside scrimmage/bench (a `fit.py` beside `compare.py` is the obvious place).
- How the Bench tab's chart is drawn (reuse the sweep chart's code).
- Exact wording of messages, within the anti-goals.

## Calls made in review

A fresh reader checked this design against the code. Its questions, and what was decided:

1. **What a point's wheel speed means.** The Bench's later pieces meet a dipped wheel, and the robot makes its own dip,
   so counting the Bench's would count it twice. Decided: a point is the wheel at speed; only pieces that met the lead
   shaft within 2% of the point's speed count, from a new per-piece `touches` record.
2. **Hood angle.** The robot works in exit angles; a Bench hood curve's `end_deg` is the exit angle + 90. Decided: the
   fit's hood axis is the exit angle; only a curve's end can be swept as the hood.
3. **Several driven shafts.** Decided: the robot's one shaft carries every driven shaft's energy and inertia; a pinch's
   two motors are the part's `count = 2`.
4. **Pass time.** The Bench's time inside runs inlet to outlet, which includes the approach and flight. Decided: the
   contact time (first touch to last), from the same `touches` record.
5. From the code: the exit point follows the table's elevation (`exit_state` takes one angle); `time` and `r_path`
   are part of the interface; `Shooter.reset` chooses the class; backspin is the spin about the shaft's axis,
   sidespin dropped; the feed-speed comparison is a run-time message; a fit is always UNCALIBRATED; the fit's runs are
   serial, as `bench sweep`'s are.
