# Scenario files

A scenario is a TOML file that describes a run: which robot config to use, then a list of steps, each with checks and
screenshots. Scrimmage plays it headless and writes a report.

**In the app:** the **Scenario** tab edits a scenario file with forms and pickers, and its **Run** button plays it and
shows the report: see [the scenario editor](../guide/scenario-editor.md). To make one, press **Open ▾**, then
**New scenario…**. The Drive tab's **Record** and **Save as scenario** make one from a drive
([Drive](../guide/drive.md)). This page is the file format, and `scrimmage run` for CI and scripts.

## Running scenarios headless

```bash
scrimmage run scenarios/kitbot_auto.toml
```

It starts the robot program, plays each step (Driver Station mode, duration, joysticks), evaluates the checks, takes
the screenshots, and writes a report folder, `runs/<scenario>-<timestamp>/` by default (change it with `--out DIR`). A
`runs/` folder Scrimmage makes holds a `.gitignore` of `*`, so the reports stay out of your commits. Several files run
at once (`scrimmage run sim/scenarios/*.toml`), each with its own report, then one line per file; `--out DIR`
then holds a folder for each (`DIR/<scenario>`). `-j N` runs N at a time (default: half the computer's cores; `-j 1`
one after another). Each runs in a process of its own, its robot program on a NetworkTables address of its own, and
prints its results whole when it finishes. A scenario whose robot runs alone (Phoenix 6 devices) or runs in real time
(no lockstep) waits for the others, then runs by itself, as do all of them on macOS
([Several simulations at once](../guide/drive.md#several-simulations-at-once)). In the report folder:

- `report.md`: a short readable summary with the screenshots inline
- `report.json`: the same results for scripts, with the measured and expected value of every check
- `*.png`: the screenshots and contact sheets
- `run.csv`: the ground-truth log (plot it with `python tools/plot_run.py runs/<dir>/run.csv`)
- `robot.log`: the robot program's console with simulated timestamps

Exit codes:

- **0**: every check passed.
- **1**: a check failed (the message names the measured value).
- **2**: it couldn't run: a bad scenario or config file, the robot program never connected or crashed at startup,
  lockstep was required but isn't loaded, or a dependency is missing.

With several files, the exit code is the worst of them.

`--speed max` (the scenario default) runs as fast as the robot program can keep up; `--speed 2` runs at twice real
time. The flag overrides the scenario's `speed`. Fast runs need [lockstep](lockstep.md); without it, a scenario fails
with exit code 2 unless it sets `require_lockstep = false`. `--sim-mode fast|phoenix` overrides the config's
`sim_mode` ([Fast mode](fast-mode.md)).

To run your scenarios on every push, [`examples/ci/scrimmage.yml`](../../examples/ci/scrimmage.yml) is a GitHub Actions
workflow for your robot repository: see [Test your robot code](../getting-started/test-your-robot-code.md).

## The file

`scenarios/kitbot_auto.toml` is a complete example.

```toml
config = "../configs/kitbot.toml"       # relative to the scenario file
description = "what this run shows"     # optional
speed = "max"                           # optional: "max" (default) or a real-time factor
require_lockstep = true                 # optional (default true)

[match]                                 # optional, over the config's [match]: what the Driver Station sends
station = "red1"                        # red1-red3 or blue1-blue3 (default "blue1")
fms = false                             # FMS attached (default false)
timer = true                            # count the match time down (default false: -1)
auto_seconds = 20                       # each phase's length (defaults 20 and 140)
teleop_seconds = 140

[[step]]
name = "auto"                           # optional
mode = "auto"                           # disabled, auto, teleop or utility ("test" works too)
opmode = "Left side"                    # optional: a WPILib 2027 OpModeRobot's opmode (the mode's only one if left out)
duration = 9.0                          # seconds of simulated time
axes = { 0 = [0.0, 0.5] }               # optional joysticks, by port 0-5: axes, buttons, povs
game_data = "R"                         # optional: the field's game data from this step on ("" clears it)

  [[step.check]]                        # one check per [[step.check]], each with exactly one key from the table
  pose = { x = 4.27, y = -1.0, heading = -90, tol_xy = 0.3, tol_heading = 4 }
  [[step.screenshot]]
  view = "top"
  at = "end"                            # "end" or seconds into the step
  [step.contact_sheet]                  # frames spread across the whole step
  frames = 8
  view = "follow"
```

- Joystick inputs are reset to neutral (zero axes, no buttons, POV centered) at the start of each step.
- The `[match]` table and `game_data` (the station, FMS, match timer and the field's game data, such as 2026's `R` or
  `B`) are in [Match data](../guide/match.md).
- Steps run back to back in one simulation, so a robot driven in step 1 starts step 2 where it stopped.
- Positions are in [field coordinates](../reference/robot-config.md#field-coordinates).

## Checks

| Check | Meaning |
|---|---|
| `pose = {x, y, heading, tol_xy, tol_heading, min_moved}` | Ground-truth pose at the end of the step (m, degrees). Leave out any of x/y/heading you don't care about. Tolerances default to 0.1 m and 5°. `min_moved` (m): the robot ends at least that far from where it was when the step began (straight-line distance; a turn in place doesn't count), alone or with a target. The failure says how far it moved and how far it needed to. A new scenario (`--new-scenario`, or **New scenario…** in the app) starts with `pose = { min_moved = 0.1 }` on its auto step. |
| `odometry_error = {max, when = "end" or "always"}` | Distance between the robot's own pose estimate (the `[telemetry] odometry` topic) and ground truth. |
| `at_end = {signal, min, max, equals, approx, tol}` | A signal's value at the end of the step. Use any of min, max, equals, or approx with tol. |
| `always = {signal, min, max, equals}` | The signal holds on every tick of the step. The failure names the first time it broke. |
| `never_touch = "name"` / `must_touch = "name"` | Whether the robot touched that geom or body (like `obstacle`) during the step. |
| `console = {contains, not_contains}` | A regular expression over the robot console lines printed during the step. |
| `sensor = {name, is, sees, when, t}` | A `[[sensor]]` is on or off (`is`, default on; `sees` a named color for a color sensor) at the end of the step, on every tick (`when = "always"`) or by `t` s into it (`when = "by"`). See [Sensors](../guide/sensors.md#in-scenarios-and-mcp). |

Signals for `at_end` and `always` (the Scenario tab's check form lists your robot's real ones):

- `battery` (V), `speed` (m/s)
- `motor.<name>.current`, `motor.<name>.command` (the `name` from the config's `[[motor]]`; for a robot built from
  parts it is `<part>.<slot>`, such as `motor.fl.drive.current`; see
  [Building a robot from parts](../reference/robot-config.md#building-a-robot-from-parts))
- `joint.<name>.position`, `joint.<name>.velocity`
- `hal:<type>/<device>/<key>`, a raw HAL value such as `hal:SimDevice/PWMMotorController[0]/<Throttle` (`<` is robot
  output, `>` is input)
- `nt:<topic>`, a NetworkTables value such as `nt:/Telemetry/Gyro deg`
- on a range with field elements, the terrain signals (`robot.tilt`, `robot.tipped`, ...) and `element.<name>`: a
  door's or other hinged element's angle (degrees) or a sliding one's travel (inches), 0 at rest
  ([the terrain signals](../guide/terrain.md#the-terrain-signals)); on a test range, `score`, `fired`, `held` and
  `on_field` ([Test range](../guide/test-range.md)); with bars, the climb signals ([Climbing](../guide/climbing.md))
- with a [partner robot](../reference/partner.md), `partner.height`, `partner.tilt` and `partner.moved`
- with `[[sensor]]`s, `sensor.<name>` (true while on), `sensor.<name>.distance` (m), `sensor.<name>.color` and
  `sensor.<name>.sees.<color>` ([Sensors](../guide/sensors.md#in-scenarios-and-mcp))

Signal values are compared as plain values: a true/false value (an NT boolean, for example) matches `equals = true` /
`equals = false`, and an array value (an NT `double[]`, for example) compares as a list, so `equals = [1.0, 2.0]`
works. Reports print numbers in full (the shortest form that reads back as the same number), so a failing 4.9999996
is never shown as its bound 5, and arrays as plain lists such as `[1.5, 2, 3.25]`.

Wrong names, unknown keys and bad types are refused before anything runs (exit code 2), and the message lists the
valid choices.

**Implicit checks** run on every scenario, with no setup:

- the robot program is still running (if it exits, the step is cut short and reported with its exit code)
- no Python `Traceback` or Java `Exception in thread` / stack trace appears in the console
- lockstep is active, unless the scenario says `require_lockstep = false`
- lockstep stayed engaged: if Scrimmage stalls for more than 2 s, the extension's watchdog lets the robot's clock run
  free and the run isn't repeatable (agent sessions report this as `lockstep_released_at` and a `warning` on
  `advance`). A robot with Phoenix 6 devices passes it with the message that it runs in real time, not lockstep:
  Scrimmage released the clock on purpose. In fast mode (`sim_mode = "fast"`) the same release fails it, with the
  Phoenix devices the robot still created: a fast-mode robot shouldn't create any.

**NetworkTables timing.** NT values lag the simulation by up to about 0.1 s. Checks that read NT (`nt:` signals,
`odometry_error`) are sampled at hold points where the simulation pauses for 0.25 s of wall time so NT can catch up
(`always` checks on `nt:` signals say so in their message).

## Screenshots

- **Screenshots** (`[[step.screenshot]]`) take `view`, `at`, `width` and `height`. `view` is `follow`, `top`,
  `camera:<name>` for a camera in the model, or `free` with
  `camera = { lookat = [x, y, z], distance, azimuth, elevation }` (lookat and azimuth in field coordinates, azimuth 45
  when left out).
- A **contact sheet** (`[step.contact_sheet]`: `frames` 1-16, `view`, `width`, `height` per frame) is one grid image of
  frames spread evenly over the step.
- The `top` view draws the ground-truth path in green and the robot's odometry in orange.
