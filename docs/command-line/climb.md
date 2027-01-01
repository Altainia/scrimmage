# Climb scripts (command line)

A climb script plays a climb with no robot program and no blocks, and reports a timeline, the peak hook load, the
swing and how the climb ended. It runs the same physics as the whole-robot simulation. The app doesn't open climb
scripts yet ([#171](https://github.com/Altainia/scrimmage/issues/171)); in the app, try a climber with blocks in the Test tab instead
([climbing](../guide/climbing.md)).

The hooks, the bars, the climb signals and the estimates are on the [climbing](../guide/climbing.md) page.

- [Running a script](#running-a-script)
- [Scripts](#scripts)
- [The examples](#the-examples)
- [The timed file for a robot program](#the-timed-file-for-a-robot-program)

## Running a script

```
scrimmage climb run configs/climber_robot.toml --script examples/climb/high.toml [--out DIR]
```

It builds the config's robot on its range (which needs a `[climb]` table), lets it settle on the carpet for 0.3 s and
plays the script's steps from t = 0. The runner takes the robot program's place: it writes the motor controllers'
outputs, so every drive goes through the config's own motors, gearing, battery and neutral modes (a motor's speed and
torque limit the climb). A joint with several motors bound (a slot given a list of IDs, a lead and its followers)
has every one of them written, as robot code drives each one and as the Test tab's runs do. A position drive is a
proportional loop: 400 V/m on a slide, 60 V/rad on a hinge, clipped to the bus or the drive's `max_voltage`.

Every physics step it checks how the climb is going, and ends the run on the first of:
- **hit a bar**: a robot geom outside the hook assemblies (a tube, the frame; not the hooks or the bracket carrying
  them, `<part>.bracket`, which are meant to touch bars) presses on a bar harder than `hit_force` (default
  200 N), its contacts with that bar summed. A light brush doesn't count;
- **hook walked off**: the robot has hung (0.1 s of `climb.hanging`), let go of every bar while a hook carried it
  (more than 50 N at some step in the 0.2 s before it let go), and then really dropped: its CoM more than 5 cm below
  where it let go, or onto the ground, whatever it lands on (the carpet, a lower rung). A hook that lets go when its
  load reverses, or a telescope extended faster than the robot falls (the hooks rise off the bar), ends here;
- **fell**: the robot has hung and touches the ground, with no carried hook letting go before it: a robot that
  slides or is let down to the carpet. **A deliberate descent to the carpet after hanging is reported "fell"** too;
- **timed out at step N**: step N's wait didn't happen within its timeout.

A moment off the bar with no real drop is neither: hooks resting on a bar while the robot is let down lose it for a
few milliseconds at a time, and a hook bouncing on a re-hook leaves it briefly; the run goes on.

A run that plays every step ends **reached `<LEVEL>`** (the level it scores then, held for 0.1 s) or **not hanging**.
**G107** (extension beyond the frame perimeter, default 16 in) and **G106** (the robot's height, default 66 in)
breaches are notes: when the robot first went over, by how much at most and for how long. G106 is the robot's
height in its own frame (its colliding geoms from lowest to highest along the chassis's up), as the rule measures a
robot "resting normally on a flat floor"; on the carpet it is `climb.height`, hanging from TRAVERSAL it is not.

Outputs, in `--out` (default `<script's folder>/<script stem>-climb`):
- `timeline.csv`: `t, event, level, swing, hook_load`. Event rows (step starts and ends, `hanging`, `level MID`,
  breaches, a hit, the end) and a sample row every 0.05 s with an empty event, its hook load peak-held since the last
  row;
- `summary.md`: the status, when each level was first held (0.1 s) and the largest swing hanging from it alone, the
  peak hook load, the swing, the reach and height, the step table (when each step's wait fired) and the notes.

The exit code is 0 when the climb reached the script's `goal` level or a higher one (with no goal: when it ended at a
level), 1 when not, 2 on bad input (a script or config error, which says what's wrong).

## Scripts

A script is TOML (scrimmage/climb/script.py): an optional `goal`, optional `[limits]` and `[[step]]`s.

```toml
goal = "HIGH"

[limits]               # optional
extension_in = 16.0    # G107
height_in = 66.0       # G106
hit_force = 200.0      # N

[[step]]
name = "reach above MID"
drive = { joint = "mid.stage1", to = 0.41 }
wait = { joint_at = { joint = "mid.stage1", value = 0.41, tol = 0.003 } }
timeout = 5.0
```

Each step sets its drives, then waits for one condition:
- `drive = { joint, to = <position> }` (a position loop, optionally `max_voltage = <V>`), `{ joint, to_deg }` for a
  hinge in degrees, or `{ joint, voltage = <V> }`; a list of them drives several joints. A drive holds until a later
  step drives the same joint. Joints are named as the world names them (`<part>.<joint>`) and need a motor: drive a
  telescope by its first stage (`mid.stage1`, which the tip follows), a pivot (`high.pivot`), a drive wheel
  (`dt.left_2`).
- `release = <output>` (-1 to 1) sets every latch's release motor, `release = { joint = "<inst>.latch0", output }`
  one; it holds until changed.
- `wait`:
  - `{ time = <s> }`;
  - `{ joint_at = { joint, value, tol } }` (or `value_deg`, `tol_deg`; tol defaults to 0.005);
  - `{ swing_phase = "forward_zero" }`: the CoM passing straight under the bar heading forward (the robot's +x);
    also `"backward_zero"`, and `"forward_peak"` / `"backward_peak"`, the swing's forward and backward ends;
  - `{ hook_contact = "<bar>" }`: any hook touching that bar; `{ hook_contact = { bar, hook = "<part>" } }` one
    climber's hooks (or one hook, `<part>.hook<i>`);
  - `{ level = "<level>" }`: holding that level (or a higher one) for 0.1 s;
  - no wait: the step ends at once.
- `timeout` (default 10 s).

The two length limits' defaults come from the range: when its `[game.rules]` gives `extension_in` or `height_in`
(see [the range file](../reference/range-file.md)), those stand in for the 2022 defaults (G107's 16 in and G106's 66 in), and the
notes name them "the extension limit" and "the height limit", not G107 and G106. A script's own `[limits]` key still
wins, key by key, so a script that sets only `height_in` takes the range's `extension_in`. A script on a range with no
`[game.rules]`, or rules without that length, keeps the 2022 numbers and names.

There is no state machine: the waits are the simple conditions a driver or an auto-climb watches ([#259](https://github.com/Altainia/scrimmage/issues/259)). An
auto-climb that reacts to the swing has to be written as a robot program and run in a scenario. The step table in
`summary.md` records when each fired, which is how a timed setpoint script (the fake robot's `--climb` mode) gets its
times. A script drives the kitbot's drive by its wheel joints; it isn't a path follower.

## The examples

`configs/climber_robot.toml` is the kitbot with two climbers, a 2022 "telescope + rotating telescope" climber obeying
G106 and G107, on `2022-hangar`, starting under MID:
- `mid`: a fixed two-stage telescope just behind the center, hooks opening backward;
- `high`: a two-stage telescope on a pivot near the front, hooks opening forward.

**`examples/climb/high.toml`** climbs to HIGH, the tested example:

| | |
|---|---|
| status | reached HIGH |
| MID held | 3.4 s (carpet, under MID, to hanging) |
| HIGH held | 8.2 s |
| peak hook load | 1.06 kN (pulling up onto MID) |
| largest swing on HIGH | 32° (it decays about 2° a cycle on steel hooks) |
| reach / height | 13.9 in beyond the frame, 65.6 in tall: within G107 and G106 |

The sequence: drive forward so the mid hooks pass MID, reach above it, back over it (the rung passes just under the hooks' tips and stops against the stems and the hook bracket) and pull up; raise the high arm
beside HIGH, lean it slowly so the hooks' tips lead over the rung, retract to hook it; extend the mid climber, which
pushes the robot down onto the high hooks and lifts its own hooks off MID; the robot swings under HIGH. Two things
the climb taught (and a script shows): a fast lean swings the robot and runs the arm into the rung, and after the
hand-over the mid climber's hooks catch MID on the back swing unless the high arm's pivot tips them forward, away.
Two more came from timing the climb for a robot program ([below](#the-timed-file-for-a-robot-program)): drive the wheels gently (1.5 V; at 3 V they slip as
the loop stops them, and the hooks can land beside MID), and keep extending the mid climber 0.2 s after HIGH is held
(retracting the moment it is, the hooks can catch MID again). And one from the telescopes' rotor inertia
([Estimates](../guide/climbing.md#estimates)): a telescope that carries its motors' rotors starts moving later, so the
script seats on HIGH for 0.8 s before lifting the mid hooks off MID.

**`examples/climb/traversal.toml`** is the stretch: HIGH, then a hand-over to TRAVERSAL (not gated by a test). It
takes high.toml's 1.5 V wheel drive and "clear of MID" step. **It does not reach TRAVERSAL: it ends "hit a bar" at
step 21** (t = 17.1 s) ([#254](https://github.com/Altainia/scrimmage/issues/254)): the robot reaches HIGH (8.2 s), the mid climber hooks HIGH beside the high hooks,
the high hooks let go of HIGH, and as the high arm swings forward under HIGH, the mid climber's tube hits HIGH
(1.0 kN). Timing a catch on a swing of about 30–34° (the robot hangs from HIGH, so TRAVERSAL moves against the arm as
it swings) is the hard part, as it was for teams.

## The timed file for a robot program

The [climb scenario](../guide/climbing.md#the-climb-scenario) plays `examples/climb/high_timed.toml`, made from the
`high.toml` script. tests/climb_timed.py runs `examples/climb/high.toml` with `climb run` and writes
each step's drives as `[[setpoint]]`s at the time the step started (when the previous step's wait fired), plus a
`[[joint]]` per driven joint: its PWM motor, its encoder's channel and counts per m or rad, and the gain. It is a few
dozen lines. Regenerate it after changing the climb, the robot or the physics (its header has the command):

```
.venv/bin/python tests/climb_timed.py configs/climber_robot.toml examples/climb/high.toml examples/climb/high_timed.toml
```

tests/test_climb_scenario.py moves every setpoint 20 ms later, and 20 ms earlier, and the
climb still reaches HIGH and passes every check; while tuning, ±50 and ±100 ms did too. Removing the high pivot's
setpoints fails on points and nothing else. Two runs give identical reports and run.csv (tests/test_climb_scenario.py compares them).
