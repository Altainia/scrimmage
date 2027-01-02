# The range file and a range robot's tables

The keys of a range robot's `[range]` and `[shooter]` tables, the launcher part, the ball path, the kinds of game
piece, and the range file that describes a field. How to use a range, and what the sim does with the balls, is in
the guide: [Test range](../guide/test-range.md).

- [A complete example](#a-complete-example)
- [`[range]`](#range)
- [`[shooter]`](#shooter)
- [The launcher part](#the-launcher-part)
- [A disc shooter](#a-disc-shooter)
- [A piece shooter (a NOTE)](#a-piece-shooter-a-note)
- [Lanes, stages, the hopper and the intake](#lanes-stages-the-hopper-and-the-intake)
- [Beam breaks](#beam-breaks)
- [Game pieces](#game-pieces)
- [The range file](#the-range-file)
- [`scrimmage cad list`](#scrimmage-cad-list)
- [From the field's CAD to a range](#from-the-fields-cad-to-a-range)

## A complete example

A differential-drive robot with a two-lane launcher, a hopper floor, a feeder, an intake and two beam breaks, on the
2026 range, driven by CAN TalonFXs. It is built by a test (`tests/test_range_docs.py`), so it stays in step with the
code.

<!-- complete -->
```toml
[range]
file = "2026"             # a built-in range's name, or a path relative to this file
start = "blue_center"     # one of the range's [start.*]; leave out to use [robot] start_pose
preload = 4               # balls already in the hopper, at most the shooter's hopper capacity
floor_balls = true        # the range's floor balls (the 360 in the neutral zone); false: none

[model]
timestep = 0.001          # at most 1 ms with a range

[battery]
nominal_voltage = 12.5
resistance = 0.02

[[part]]
name = "drive"
stock = "chassis"
length = 0.66
width = 0.6
mass = 47.0
frame_height = 0.1

[[part]]
name = "dt"
stock = "differential"
attach = "drive.center"
ids = { left = "TalonFX:1", right = "TalonFX:2" }

[[part]]
name = "launcher"
stock = "launcher"
attach = "drive.top"
pos = [-0.1, 0.0, 0.35]   # the shaft's position: its height is the launcher's height in the model
width = 0.36              # inside the side plates: both lanes' balls fit (see lanes below)
hood = "articulated"
hood_range = [40.0, 80.0] # exit angles at the hood joint's low and high stops
ids = { shooter = "TalonFX:3", hood = "TalonFX:4" }

[[part]]
name = "hopper_floor"
stock = "roller"
attach = "drive.top"
pos = [0.1, 0.0, 0.1]
gearing = 10.0
ids = { spin = "TalonFX:5" }

[[part]]
name = "feeder"
stock = "roller"
attach = "drive.top"
pos = [-0.05, 0.0, 0.2]
gearing = 10.0
ids = { spin = "TalonFX:6" }

[[part]]
name = "intake"
stock = "roller"
attach = "drive.center"
pos = [0.36, 0.0, 0.2]
gearing = 10.0
ids = { spin = "TalonFX:7" }

[shooter]
part = "launcher"
lanes = [-0.08, 0.08]     # ball positions across the wheels (m); 0.16 apart, each fits the 0.36 m width
[shooter.wheels]
preset = "35A"
positions = [-0.08, 0.08] # a wheel under each lane
width = 0.05
[shooter.hood]
friction = 0.3
[shooter.air]
preset = "default"
[shooter.hopper]
capacity = 8
[[shooter.stage]]
name = "floor"
part = "hopper_floor"
path_length = 0.40
[[shooter.stage]]
name = "feeder"
part = "feeder"
path_length = 0.25
[shooter.intake]
part = "intake"
at = "drive.center"
pos = [0.45, 0.0, 0.08]   # the zone's center in that mount's frame
size = [0.15, 0.55, 0.20] # depth, width, height
rate = 8.0                # balls per second at most
[[shooter.beam_break]]
at = "stage:feeder"
fraction = 0.5
dio = 0
[[shooter.beam_break]]
at = "launcher"
dio = 1
```

[`configs/fastmode_range.toml`](../../configs/fastmode_range.toml) is a larger worked example: a swerve robot with the
fast-mode sample's shooter.

## `[range]`

| key | unit | default | meaning |
|---|---|---|---|
| `file` | | required | a built-in range (`"2026"`, `"2013"`, `"2026-bump"`, `"2023-charge-station"`, `"terrain-library"`, `"2022-hangar"`, `"2020-switch"`, `"2013-pyramid"`, `"ladder"`, `"ladder-square"`, `"intake"` (one ball on the carpet in front of `[start.facing_ball]`, to try an intake on), `"station"` (a human player station at the blue alliance wall that feeds balls down a short chute, `[start.at_station]` against it, to try a hopper or an intake on), `"2026-trench"` (one 2026 TRENCH, its arm 22.25 in above the carpet, `[start.approach]` before it, to drive under), `"2016-defenses"` (the 2016 portcullis, sally port, drawbridge and cheval de frise, each with a start before it; [docs/guide/terrain.md](../guide/terrain.md)), `"2024"` (the 2024 CRESCENDO field: both SPEAKERS and AMPS, which a NOTE scores in, the SUBWOOFERS, the STAGES, the SOURCES and the 11 staged NOTES, on its own 16.541 by 8.211 m field; [The 2024 field](../guide/test-range.md#the-2024-field)) or `"reef"` (one pipe of the 2025 reef with its L2, L3 and L4 branches, a coral on the carpet in front of `[start.facing_coral]` and a coral station with `[start.at_coral_station]` against it, to try a grabber on)) or a path to a [range file](#the-range-file), relative to the config. For 2013, `"2013"` is the disc range (shooting discs at the slot goals, the pyramid an obstacle) and `"2013-pyramid"` the climbing range (the pyramid to climb, no goals) |
| `start` | | none | a named start from the range file. The robot starts there. Give either `start` or `[robot] start_pose`, not both |
| `preload` | balls | 0 | balls already in the hopper at the start of a run. More than the robot holds (the hopper capacity) is an error |
| `floor_balls` | | `true` | `false`: no floor balls (the range's `[[floor_balls]]` are left out of the world entirely, so the world can't put them out later). Faster runs, and the right choice when the auto never touches them |
| `ball` | | the range's | a ball preset to use in place of the range's own (`"2017-fuel"`, `"2019-cargo"`, and so on: the names in [docs/command-line/launcher.md](../command-line/launcher.md)). Or a ball measurement file with a `base` preset (`"fuel.measure.toml"`, relative to the config): the base preset's ball with the measured numbers in place ([measuring.md](../guide/measuring.md#using-a-measurement)). Only a range with a ball takes it (not a disc range). A range with a station refuses a ball that doesn't fit the station's chute (a chute with a set `width` must be wider than the ball). The Test tab's Setup sets this for a stand-in's `intake` and `station` fields |
| `piece` | | the range's | a ball preset or a piece preset to use in place of the range's own kind (`"2025-coral"`, `"2023-cube"`, `"2017-fuel"`, and so on: see [Pieces that aren't balls](../guide/test-range.md#pieces-that-arent-balls)). Give `piece` or `ball`, not both: `ball` is the older spelling and takes ball presets only. The Test tab's Setup writes `piece`. It replaces the field's one kind, and only the built-in `intake` and `station` fields take it (a game's field and the `reef` field keep their own pieces) |
| `station` | | none | changes a station's settings for this run: `station = { feeder = { interval = 0.5, stock = 8, spread_yaw_deg = 5.0 } }`. The keys are `interval`, `stock`, `spread_yaw_deg`, `spread_pitch_deg`, `spread_speed`, `spread_position`, `spread_rotation_deg`, `tip_deg`, `turn_deg`, `spread_tip_deg` and `spread_turn_deg`; any other key, or a station the range doesn't have, is an error. `stock = 0` means "never runs out" (at most 50 balls are fed in one run); a stock can be at most 200 |
| `seed` | | `1` | the whole number (0 or more) that picks which draw of the spreads the stations feed. The same seed gives the same feeds every run |
| `source`, `sink` | | none | `[[range.source]]` and `[[range.sink]]` tables: sources that keep balls coming and sinks that take them out of play, added to the range file's ([Endless balls](#endless-balls-sources-and-sinks)) |

A `[range]` replaces the field's center obstacle with the range's own elements, so `[field] obstacle = true` with a
range is an error. `[range] file` problems list what is valid (the built-in names, a range's starts).

## `[shooter]`

`[shooter]` says how a stock `launcher` part works as a shooter on the range. It gives the **launcher model's
inputs** that the part doesn't already fix.

**In the app:** the Robot tab's **Shooter** section adds and removes `[shooter]` and edits `[hopper] capacity`, the
`[[stage]]`s (add, remove, reorder, `name`, `part`, `path_length`), `[intake]` (every key; its box is also drawn in
the 3D view, where **Zone handles** drag its `pos` and `size`) and the `[[beam_break]]`s (every key), lengths in the
Units setting ([the guide's steps](../guide/test-range.md#putting-a-robot-on-the-range)). Each change is checked as
the loader checks the file, and a refusal shows beside the box it is about. **Add a shooter** writes `part` (and
`kind`, and for a pinch shooter the range's `piece`), one stage on the robot's first stock roller or flywheel, and
the launcher model's keys the loader can't do without: for a ball shooter `[wheels] preset = "35A"`, `width = 0.05`
and `[hood] friction = 0.3`; for a disc shooter `[wheels] preset = "urethane-60a-4in"` and `[layout] fence =
"wedgetop"`; for a pinch shooter `[wheels] preset = "60A"`. Its **Launcher** part (click it open) edits the rest:
where the launcher's settings come from (**In this file**; **Setup file**, which writes `setup`; **Bench fit**, which
writes `fit` and removes `setup`, `[wheels]` and `[hood]`; the file is picked with the Browse explorer and written
relative to the robot file), `lanes`, `[wheels]` (a preset or **Custom**, which writes the preset's `durometer` and
`friction`; `width`; `roller`; `positions`, kept equal to `lanes` while **A wheel under each lane** is ticked),
`[hood]`, `[air]` (a preset or **Custom**) and a disc shooter's `[layout]` (a `fence` preset or **Custom**
`fence_friction`, `rail_friction`, `wheel_stiffness`). With a setup file, each key shows the file's value with
**Override**, which writes it in the robot file to change; **×** removes that key again, back to the file's value.
Going back to **In this file** writes the setup file's values in the robot file (what is already there stays), so
the shooter shoots the same; from a Bench fit it writes the **Add a shooter** wheels and hood. While the Launcher
part is open the 3D view draws a ghost ball on each lane and a disc at each wheel on the launcher; the one whose box
the pointer is on is lit. A Bench idea at an end (`intake_part`, `launcher_part`) is set by the idea part's
**Hand-off**; the section shows it with **Go to Hand-off**, and a launcher idea's lanes are one per inlet. If the
`setup` or `fit` file goes missing, the Robot tab stays editable so the section can pick another or go back to **In
this file**. Renaming a part in the Robot tab renames it in `[shooter]` too (`part`, a stage's `part`, `[intake]
part` and `at`), and renaming a stage moves its beam breaks with it.

| key | meaning |
|---|---|
| `part` | the stock launcher part's name (required, unless `launcher_part` names a Bench idea as the launcher) |
| `fit` | optional path (relative to the config) to a [Bench fit](#a-bench-fit-as-the-shooter): the shooter shoots from it instead of the launcher model. With it, `setup`, `[wheels]` and `[hood]` are refused |
| `setup` | optional path (relative to the config) to a [launcher setup file](../command-line/launcher.md#inputs) to take `[wheels]`, `[hood]` and `[air]` from. Inline sections below win over it |
| `lanes` | ball positions across the wheels, meters from the launcher's center; default `[0.0]` (one lane) |
| `[wheels]` | the tread: `preset` (or `durometer` and `friction`), `positions`, `width` (see [`[wheels]`](../command-line/launcher.md#wheels)). The wheel diameter comes from the part |
| `[hood]` | the hood's friction and flares (see [`[hood]`](../command-line/launcher.md#hood)). The gap and the entry angle come from the part, and so does the exit angle |
| `[air]` | the air for the balls in flight (see [`[air]`](../command-line/launcher.md#air)); defaults to the `default` preset |
| `[hopper]` | `capacity`: balls the **whole robot** holds (hopper, stages and launcher together). Default 0 |
| `[[stage]]` | feeder stages, at least one: `name`, `part` (a stock roller or flywheel), `path_length` (m) |
| `[intake]` | the intake zone: `part`, `at`, `pos`, `size`, `rate`, `min_surface_speed` |
| `[[beam_break]]` | optional beam breaks: `at`, `fraction`, `lane`, `dio`, `active_low` |
| `intake_part` | optional: the name of a [Bench idea part](#bench-ideas-at-the-ends-of-the-path) whose first outlet is where the hopper takes its balls. Refuses `[intake]` |
| `launcher_part` | optional: the name of a Bench idea part that is the launcher. Refuses `part`, `fit`, `setup`, `[wheels]` and `[hood]` |

What `[shooter]` does **not** take, because the range or the part already fixes it: `ball` (the range's ball),
`shaft` and `launcher` (the part's `wheel_moi`, `added_moi`, `motor`, `count`, `gearing`, `width` and its mount),
`[wheels] diameter`, `[hood] gap`, `entry_deg` and `exit_angle_deg`. Giving one is an error that says which part
parameter to change. A setup file's values for these must agree with the part's, with two exceptions: its
`[launcher] height` is ignored (the launcher's height is where the part is mounted, so you can reuse a standalone
setup file without editing it), and an articulated hood's `exit_angle_deg` only has to lie within `hood_range`.
A setup file's `[control]`, `[goal]`, `[robot]`, `[feed]`, `[spread]`, `[sweep]` and `[[chart]]` sections are
ignored: your robot code controls the shaft, the range has the goals, and the hopper feeds the balls.

### Bench ideas at the ends of the path

`intake_part = "<part>"` and `launcher_part = "<part>"` name `[[part]] bench = "idea.toml"` parts (see
[parts.md](parts.md#bench-ideas-on-a-robot)) in place of the intake zone and of the stock launcher. Each end is checked when
the config loads, and each mistake is an error naming the key. How the balls cross at each end is in
[Lanes, stages, the hopper and the intake](#lanes-stages-the-hopper-and-the-intake). Write the keys by hand, or from the Robot tab's
**Hand-off** (the inspector of a Bench idea part; see [assembler.md](../guide/assembler.md#parameters-and-device-ids)), which
also removes what the new end refuses.

- **`intake_part`:** the idea's *first outlet* is the hand-off point. It must be a Bench idea part (a stock part is
  refused), have an outlet, and `[shooter.intake]` must be left out: the idea's physics sets the pickup.
- **`launcher_part`:** the idea's inlets take the balls, one inlet for each entry of `lanes` in the Bench's inlet
  order (a ball enters along the inlet's `velocity` direction), and its *first outlet* is the exit. It needs an
  outlet and exactly as many inlets as `lanes` has entries. With it, `part`, `fit`, `setup`, `[wheels]` and `[hood]`
  are refused (the idea is the launcher), `lanes` only counts the inlets (default `[0.0]`; lane positions must
  still be at least a ball's diameter apart), `[air]` stays for the flight (default preset `default`), and a
  `[[beam_break]]` `at = "launcher"` is refused: put a beam `[[sensor]]` on the idea's bodies. At least one
  `[[stage]]` is still needed.
- Both keys can't name the same part. With `kind = "disc"` or `"piece"` the keys are unknown keys: ideas take only
  balls.

Both set, the ideas are the two ends and the counted path (hopper and stages) is the middle: a ball is held by the
intake idea up to its first outlet, counted in the path (`robot`), then held by the launcher idea from its inlet to
its first outlet, where it is launched (`fired` goes up) and is no longer held.

```toml
[[part]]
name = "intake"
bench = "ideas/tray_intake.toml"
attach = "drive.top"
pos = [0.25, 0.0, 0.4]
[[part]]
name = "shooter"
bench = "ideas/flywheel.toml"
attach = "drive.top"
pos = [-0.25, 0.0, 0.45]

[shooter]
intake_part = "intake"     # the path starts at this idea's first outlet, not the intake zone
launcher_part = "shooter"  # the path's last stage feeds this idea's inlets, not the launcher model or fit
lanes = [0.0]              # the idea has one inlet
[shooter.hopper]
capacity = 4
[[shooter.stage]]
name = "floor"
part = "hopper_floor"
path_length = 0.40
[[shooter.stage]]
name = "feeder"
part = "feeder"
path_length = 0.25
```

With a launcher idea there is no launcher model, and the shooter draws nothing from the battery itself (the idea's
motors are the robot's motors). A block test's run still reports each goal's count. An aiming table
([aiming tables](../command-line/aiming-tables.md), command line only: [#174](https://github.com/Altainia/scrimmage/issues/174)) aims from the idea's Bench fit, the
`<idea>.fit.toml` that the Bench tab's **Fit for a robot…** writes beside the idea (there is no key for it;
`[shooter] fit` stays refused):

- **No fit:** aim says to make it, naming `launcher_part`, the fit's path and the Bench tab's button. A fit made of another idea file is refused, as is a fit for a ball other than the
  range's (the same tolerances as `[shooter] fit`). An idea changed since it was fitted (or gone) only warns, on
  stderr, to fit it again. A launcher idea aims a ball: `kind = "piece"` is refused.
- **The hood:** on the robot the idea's curves don't move, so the table has one hood angle. A fit made with `--hood`
  aims at its hood curve's exit angle as the idea has it now (`end_deg` less 90); outside the angles the fit was made
  at, aim says to fit it again. A fixed hood's `hood_deg` column is the fit's median exit elevation, for reference
  (the lookup doesn't use it).
- **Where the ball leaves:** the fit doesn't record the exit point ([#282](https://github.com/Altainia/scrimmage/issues/282)), so the ball leaves tangent to the fit's lead
  shaft at the start pose, a wheel radius plus a ball radius from its axis, at the shot's elevation, turned by the
  idea's placement (its yaw turns the shot). The table's lane is the lead shaft's offset across the robot. An idea
  that faces backward is refused, as a launcher part is. The table is UNCALIBRATED, naming the fit.

### The shooter shaft in the world

Your robot program's motor commands drive the shooter motors like any other motor, and the launcher model runs the
shaft. The motors take part in the world's battery: **the bus voltage is solved within each step** from all the
motors' currents (each at its start-of-step speed), so a spinning-up shooter sags the same battery your drive and
your robot code's voltage readings see, and a fast shot visibly dips it. Regenerative braking current goes back to
the battery, as for every other motor, but the battery isn't charged beyond zero net draw.

At neutral the shooter **follows its motor's neutral mode**, like every other motor: brake shorts the winding (the
shaft slows on its own back-EMF through the motor's resistance); coast (and a shooter with no binding) is an open
circuit and spins down only as the shaft's losses slow it. Set the neutral mode in your robot code (or the binding's
`brake`) the way you would for the real motors.

The spin joint, the fast-mode encoder and the rotor sensors report the launcher model's shaft, so what your robot
code reads is the wheel the balls are squeezed against.

### A Bench fit as the shooter

`fit = "..."` names a fit made on the Bench ([bench.md](bench.md#fit-for-a-robot)): the idea's exit speed,
elevation, yaw, backspin, contact time and energy at each wheel speed (and hood angle). `configs/fastmode_range_fit.toml`
is the range sample's robot shooting from `examples/bench/hooded_fuel.fit.toml`, the fit of its own launcher part
built on the Bench (`examples/bench/hooded_fuel.toml`).

```toml
[shooter]
part = "launcher"
fit = "../examples/bench/hooded_fuel.fit.toml"
lanes = [-0.08, 0.08]
[shooter.air]
preset = "default"
```

- **Kept from the part:** the mount, the motor, its count and gearing, the shaft's inertia, the hood joint, the
  picture. The robot code drives the shaft as it drives any launcher, on the world's battery.
- **Taken from the fit:** each ball fed in is in contact for the table's contact time, loading the shaft so that it
  gives the table's energy, then leaves at the table's numbers for **the wheel speed when it came in** and the hood
  angle when it leaves (interpolated between points). `[air]` still flies it.
- **Checked when the config loads**, each naming both numbers: the part's `wheel_diameter` within 2% of the fit's
  (the fit's is the lead shaft's largest wheel, a `[[wheel]]` or the wheel of a `[[cad]]` part its slot turns; a fit
  whose lead shaft has no wheel can't be checked: a warning says so),
  the range's ball within 3% in diameter and 10% in mass of the fit's piece, and the hood the same kind (a fit made
  with `--hood` for an articulated part, without for a fixed one): errors. A part's `hood_range` beyond the fit's
  angles, the part's inertia (`wheel_moi + added_moi`) more than 20% from the fit's driven shafts', and an idea
  changed since it was fitted (or gone): warnings, in the log, the session's warnings, the scenario report and the
  Test tab's notes; the shooter still runs.
- **Balls it doesn't shoot**, taken out of play as `stuck` like the launcher model's, each with its own reason in
  the report (`launcher: ...`): `too_slow`, the wheel more than 5% slower than the fit's slowest point when the ball
  reached it (the Bench never tried that speed; a wheel at rest doesn't throw), or turning backward, and `none_out`,
  a point where none
  of the Bench's balls got out. Neither is reported as `jammed`: the table doesn't say why the Bench's balls stayed
  in.
- **Said once per run** (the report's and the Test tab's notes): each of those two; a shot faster than the fit's
  fastest point or at a hood angle outside it (it used the edge's numbers); a shot at a point where under 90% of
  the Bench's balls got out; and balls reaching the shooter more than 50% faster or slower than the Bench fed them.
- **UNCALIBRATED**, always: the aiming table's line names the fit.

## The launcher part

The stock `launcher` part ([docs/reference/parts.md](parts.md)) is a wheel on a horizontal shaft with a hood
around it. In the Robot tab, its library entry's **Details** lists its slots and mounts, and the inspector its
parameters:

| parameter | unit | default | meaning |
|---|---|---|---|
| `wheel_diameter` | m | 0.1016 | shooter wheel diameter |
| `width` | m | 0.3 | inside width between the side plates. Every lane's ball must fit: `abs(lane) + ball diameter / 2 <= width / 2` |
| `wheel_moi`, `added_moi` | kg m^2 | 0.002, 0 | the wheels' inertia, and a flywheel on the same shaft |
| `motor`, `count`, `gearing` | | | the shooter motor model, how many, and motor turns per wheel turn |
| `hood_gap` | m | 0.12 | gap between the wheel and the hood: the ball is squeezed by its diameter less this |
| `hood_entry_deg` | deg | 240 | where the ball enters, round the shaft from forward toward up |
| `hood` | | `articulated` | `articulated`: the hood turns on a motor; `fixed`: it stays at `hood_angle` |
| `hood_angle` | deg | 50 | the fixed hood's exit angle |
| `hood_range` | deg | [20, 70] | the articulated hood's exit angles at its low and high hard stops |
| `hood_motor`, `hood_count`, `hood_gearing`, `hood_mass` | | | the hood's motor, count, gearing and mass |

The part's slots: `shooter` (the shooter motor, joint `spin`), and for an articulated hood `hood` (the hood motor)
and `hood_encoder` (hood turns). The base's origin is on the shaft: x forward, z up, the shaft along y.

**The hood joint's zero.** The joint reads 0 at the **low** stop, so the exit angle is
`hood_range[0] + the joint's angle`. A robot whose hood encoder reads zero at its lowest position matches. Each step
the launcher model takes its exit angle from the joint (clamped to the stops), so a hood that moves while a ball is
in the launcher changes that ball's exit. A **fixed** hood has no hood joint, motor or encoder; its angle is
`hood_angle`.

**An unbalanced hood drifts while disabled.** Its weight backdrives the motor; in brake mode the shorted winding
only slows it, so a hood left between its stops creeps until it rests on one. The sample robot's hood
(configs/fastmode_range.toml) creeps toward its high stop at about 2.3 degrees a second, its motor reading about
-1.2 A. Hold it with your own code if it matters, as on a real robot.

**The launcher's height comes from the mount.** The height used for the ball's exit point and for the flight is the
shaft's height above the carpet in the start pose (the part's position on the robot), never a `height` key.

The hood needs room to wrap the ball: `hood_entry_deg` must be more than the exit angle + 90 degrees. The check names
the numbers.

## A disc shooter

On a disc range (the built-in `2013`), `[shooter] kind = "disc"` runs a stock `disc_shooter` part with the planar disc
launcher model of [docs/command-line/disc.md](../command-line/disc.md). A ball shooter on a disc range, or a disc shooter on a ball range, is an
error naming the range, its piece and the `kind`.

```toml
[[part]]
name = "loader"
stock = "roller"
attach = "drive.top"
pos = [-0.35, 0.0, 0.5]
gearing = 10.0
ids = { spin = "PWM:3" }

[[part]]
name = "shooter"
stock = "disc_shooter"        # defaults: four 4 in. rollers on the right, a fence on the left, 1/2 in. squeeze,
attach = "drive.top"          # a 0.5 m channel tilted up 25 degrees (examples/disc/linear.toml's channel)
pos = [-0.25, 0.0, 0.25]
ids = { shooter0 = "PWM:2" }

[shooter]
kind = "disc"
part = "shooter"
wheels = { preset = "urethane-60a-4in" }   # the tread: durometer and friction (diameter and width are the part's)
layout = { fence = "wedgetop" }            # the fence's friction, and optionally rail_friction, wheel_stiffness
[[shooter.stage]]                          # at least one stage pushes the discs in
name = "loader"
part = "loader"
path_length = 0.30
```

`[shooter]` for a disc shooter takes `part`, `setup` (a [disc setup file](../command-line/disc.md), whose values for what the part
or the range gives must agree with them), `[wheels]`, `[layout]` (`fence` or `fence_friction`, `rail_friction`,
`wheel_stiffness`), `[air]` (`density`), and the same `[hopper]`, `[[stage]]`, `[intake]` and `[[beam_break]]` as a
ball shooter. The part gives the channel: `layout` (`linear`, `arc` or `pinch`), the wheels (`wheel_count` per side
from `wheel_start` every `wheel_pitch`, on `wheel_side`), `groups` (`single`, `per_side` or `per_wheel`: one shaft and
motor slot `shooter<g>` each, with each wheel's `wheel_moi`, a flywheel `added_moi`, `motor`, `count`, `gearing`),
`wheel_diameter`, `wheel_width`, `compression`, `channel_length`, `arc_deg`, and `channel_width` (the disc's
diameter: it must be the range's disc's). The range gives the disc and its aerodynamics; there are no `lanes`.

- **Tilt.** The `channel` body pivots on the base at the disc's entry. `tilt = "fixed"` (the default) holds it at
  `tilt_angle`; `tilt = "articulated"` puts it on a motor (slot `tilt`, encoder `tilt_encoder`), reading 0 at the
  low stop of `tilt_range`, as the launcher's hood does.
- **The hopper.** A robot holds 4 discs unless `[hopper] capacity` says otherwise (G24, 2013 manual §3.2.5.4). The
  discs are single file, lying flat in a row on the stages, spaced by their diameter; the stage pushes the next one
  into the channel when the channel is clear (it holds one disc at a time), at the stage's surface speed.
- **In the world.** Each wheel group's shaft is run by the model on the shared battery, as the ball shooter's shaft,
  and its `spin<g>` joint mirrors it. The model is stepped every physics step with the world's timestep (it takes
  its own 0.1 ms substeps while a disc is in the channel). A launched disc leaves from its center's exit point in the
  channel's frame, lying in the channel's plane, moving at the exit speed and yaw, spinning about its axis
  (counter-clockwise from above for wheels on the right), plus the robot's motion; it ignores its robot
  until it is clear of it, as a ball does. Its log's `hood_deg` is the tilt and `spin_rpm` is signed. The same voltages
  give the standalone
  model's exit speed and spin (`tests/test_range_disc_shooter.py`).
- [Aiming tables](../command-line/aiming-tables.md) (`scrimmage launcher aim`, command line only: [#174](https://github.com/Altainia/scrimmage/issues/174)) are for
  ball launchers and piece shooters; for a disc shooter use `scrimmage disc table` ([the disc model](../command-line/disc.md)).

## A piece shooter (a NOTE)

On a range whose piece is a flat rigid piece, such as the 2024 NOTE, `[shooter] kind = "piece"` runs a stock
`pinch_shooter` part with the pinch model of [docs/command-line/launcher.md](../command-line/launcher.md#a-face-pinch-shooter-for-a-flat-piece):
a top and a bottom wheel squeeze the piece's two faces and drive it out. `piece` names the range's kind it shoots.

```toml
# defaults: 4 in. top and bottom wheels, 14 in. wide, a 1.25 in. gap, a fixed 45 degree channel
[[part]]
name = "shooter"
stock = "pinch_shooter"
attach = "drive.top"
pos = [-0.1, 0.0, 0.3]
ids = { bottom = "PWM:2", top = "PWM:3" }

# the loader: a roller behind the shooter that pushes the held NOTE into the wheels
[[part]]
name = "loader"
stock = "roller"
attach = "drive.top"
pos = [-0.35, 0.0, 0.2]
gearing = 10.0
ids = { spin = "PWM:5" }

[shooter]
kind = "piece"
part = "shooter"
piece = "note"                # the range's [piece.note]
wheels = { preset = "60A" }   # the tread: a [wheels.*] preset, or durometer and friction
[[shooter.stage]]             # at least one stage pushes the piece in
name = "loader"
part = "loader"
path_length = 0.30
```

`[shooter]` for a piece shooter takes `part`, `piece`, `[wheels]` (`preset`, `durometer`, `friction`), `[air]` (the
launcher's, for the flight) and the same `[hopper]`, `[[stage]]`, `[intake]` and `[[beam_break]]` as a ball shooter.
There are no `lanes` and no `setup` file. The part gives the wheels (`bottom_diameter`, `top_diameter`,
`wheel_width`, the `gap` between their surfaces, `wheel_x`: how far downrange of the fed piece's middle their axles
stand), each wheel's shaft (slots `bottom` and `top`, each with `wheel_moi`, a flywheel `added_moi`, `motor`, `count`
and `gearing`) and the channel's `tilt` (as the disc shooter's: `tilt_angle`, or `tilt_range` on a motor). The range
gives the piece: its thinnest side is the thickness the wheels squeeze, its next side its length along the path, and
its own `stiffness` (N/m, at one contact; the 2024 NOTE preset's 2000 is an estimate) is in series with the tread.

These are refused, each in words: `kind = "piece"` in a part that isn't a `pinch_shooter`; a `piece` the range
doesn't have, or one that is a ball or a disc (they have their own shooters); a piece the robot can't hold (on a
range with a ball, the robot holds the ball); a `gap` no narrower than the piece's thickness (the wheels can't grip
it); and a `wheel_x` that puts the piece between the wheels before it is fed.

- **The hopper.** A robot holds 1 piece unless `[hopper] capacity` says otherwise (an estimate: the pinch holds one,
  and the 2024 game lets a robot control one NOTE at a time). The piece takes the disc's one-lane path, spaced by its
  bounding sphere's diameter, and is pushed into the pinch when it is clear, at the stage's surface speed.
- **In the world.** Each wheel's shaft is run by the model on the shared battery, as the disc shooter's groups, and
  its `spin0` (bottom) or `spin1` (top) joint mirrors it. A launched piece leaves from its center's exit point along
  the channel's x, at the model's exit speed, lying face-parallel to the channel (its faces across the gap, as it
  lay between the wheels), with its pitch spin as backspin about the channel's -y (none for equal wheels at equal
  speeds), plus the robot's motion; it ignores its robot until it is clear of it and flies with its drag
  (*A rigid piece in the air*, under [`[piece.<name>]`](#piecename-a-kind-of-piece)). Its log's `hood_deg` is the tilt, `spin_rpm` its backspin
  and `exit_slip` the wheels' slip under it as it left (`tests/test_range_piece_shooter.py`).
- **Aiming.** [An aiming table](../command-line/aiming-tables.md) (command line only: [#174](https://github.com/Altainia/scrimmage/issues/174)) aims a piece shooter at a goal that isn't level (a SPEAKER, an AMP), with the
  tilt in place of the hood angle and both wheels at the row's wheel speed: its exit is the pinch model's, its flight
  the rigid piece's, and a row scores only if all of the piece fits through the opening without touching anything
  first, and at a goal entered going up it must peak at least 0.10 m above the opening's center
  ([aiming tables](../command-line/aiming-tables.md#a-piece-shooter)). A level goal is refused (its table is a ball
  launcher's). It is slower than a ball's table: about 15 s for 3 SPEAKER distances at 7 tilts, 35 s for 5 at 16.
- **A worked example** is [`examples/blocks/speaker`](../../examples/blocks/speaker/README.md), on the built-in
  [2024 field](../guide/test-range.md#the-2024-field): a NOTE from the SUBWOOFER into the blue SPEAKER, the SPEAKER table, its rows flown
  again in the world, and why the example takes a higher arc than the table's first row.

## Lanes, stages, the hopper and the intake

The ball path inside the robot is bookkeeping, not bodies: a ball inside the robot is parked out of the way and the
sim tracks how far along it has got.

```
intake zone or intake idea's first outlet --> hopper (a queue per lane) --> stage 1 --> stage 2 --> ... --> launcher model or launcher idea's inlet k --> out
```

- **An intake idea's outlet.** With `[shooter] intake_part` the intake zone is not built. Every in-play ball of the
  shooter's kind whose center is inside the idea's first outlet box goes into the counted path in that step (parked,
  `robot`, its log's `held_by` cleared), nearest the box's center first, while the robot has room (the hopper's
  capacity). A ball the path has no room for stays physical in the box (a refusal, "waiting"). A ball elsewhere in
  the idea stays physical.
- **Lanes.** The lanes are single files across the wheels. A ball picked up or preloaded goes to the lane holding
  the fewest balls (the lowest index on a tie) and **keeps that lane** to the launcher. Lanes must be at least a
  ball diameter apart, and each ball must fit between the side plates.

  With the default launcher width of 0.3 m and the 0.150 m FUEL, a lane can be at most 0.075 m from the center, and
  two lanes a ball diameter apart sit at exactly +-0.075: no room to spare. For two lanes, widen the part (the
  examples use `width = 0.36` with lanes at +-0.08, which reach 0.155 m from the center).
- **Capacity.** `[shooter.hopper] capacity` counts every ball the robot holds, wherever it is on the path. A
  preload above it is a config error. The intake collects nothing when the robot is full.
- **Stages.** Each `[[shooter.stage]]` is a stock `roller` (or `flywheel`) part. Its surface speed is its spin
  joint's speed times its radius: positive carries balls toward the launcher. Every ball on a stage moves at that
  speed but never closer than one ball diameter to the ball ahead of it, and stops behind it. `path_length` is how
  far a ball travels along the stage. Stages are listed from the hopper's side. A stage slower than 1 mm/s is
  stopped.
- **Forward.** A ball at the end of stage k enters stage k+1 when that entry is clear, else waits at the end. The
  hopper releases a lane's front ball onto the first stage while that stage runs forward. A ball at the end of the
  last stage is handed to the launcher model when no earlier ball in its lane is still within one diameter of the
  entry.
- **A launcher idea's inlet.** With `[shooter] launcher_part` the ball at the end of the last stage in lane k goes
  into play at the idea's inlet k (lane k, in `lanes` order, feeds the k-th inlet, in the Bench's inlet order): at the
  inlet's center, moving at the last stage's surface speed along the inlet's `velocity` direction plus the idea
  frame's own motion at that point, with no spin (a zero `velocity` moves it with the robot only). The inlet is free
  when no in-play ball's center is within one ball diameter of its center; while it is not, the ball waits at the
  end of the last stage. A ball handed to the idea is in play (`field`, held by the idea), so it no longer counts
  toward `capacity`.
- **Reverse.** A ball pushed back below the start of a stage goes to the end of the stage before (or to the front of
  its hopper lane); a ball already in the launcher model never comes back.
- **No feed load** ([#267](https://github.com/Altainia/scrimmage/issues/267)). The load of pushing balls along is not modeled: the rollers turn as if the balls weren't
  there.

**The hand-off (`FedBall`).** What reaches the launcher model is a `FedBall` (see [Feeding balls from your own
hopper model](../command-line/launcher.md#feeding-balls-from-your-own-hopper-model-fedball)): the lane's position across the wheels,
the entry speed (the last stage's surface speed) and the range's ball. In the world the simulator builds it for you;
in standalone Python you build it yourself. A ball the launcher turns away at the entry (`no_contact`: the gap is too
big to squeeze it, or `no_wheel`: no wheel under its lane) or that jams is taken out of play as `stuck`, and the
report says why. A [fitted shooter](#a-bench-fit-as-the-shooter) adds `too_slow` and `none_out`.

**The intake zone.** `[shooter.intake]` is a box that rides on a robot body:

| key | unit | default | meaning |
|---|---|---|---|
| `part` | | required | the stock roller that collects (its spin joint is `<part>.spin`) |
| `at` | | required | the robot mount (or body) the zone rides on, e.g. `drive.center` |
| `pos` | m | required | the zone's center in the mount's frame |
| `size` | m | required | `[depth, width, height]` of the box |
| `rate` | balls/s | required | at most this many balls picked up per second |
| `min_surface_speed` | m/s | 0.5 | the roller's inward (positive) surface speed needed before it collects |

A floor ball whose sphere touches the box while the roller turns inward at `min_surface_speed` or faster is
collected, one at a time, if the robot has room. The balls not collected stay physical: they are pushed by the
bumper, or roll through a gap in it. Put the box where your real intake reaches: this is the number that decides
whether a ball is picked up.

### An intake behind a bumper gap

An over-the-bumper intake's box reaches past the bumper's face. An intake inside the frame instead takes balls in
through a [gap in the bumpers](parts.md#bumper-height-and-gaps) and a notch in the frame behind it: give the chassis a
gap with a `depth` where the intake is, and put the box inside the frame behind it. With the gap and its notch, a ball
the robot drives at rolls in through the opening and reaches the box; with the bumper whole, the bumper pushes the
ball along in front and the box never meets it (both pinned in `tests/test_bumpers.py`).

```toml
[[part]]
name = "drive"
stock = "chassis"
bumper_gaps = [{ side = "front", width = 0.36, depth = 0.3 }]   # the opening, and a 0.3 m notch in the frame

[shooter.intake]
part = "intake"
at = "drive.center"
pos = [0.12, 0.0, 0.08]                            # inside the frame, in the notch
size = [0.08, 0.30, 0.16]
rate = 8.0
```

A gap without a `depth` leaves the frame plate whole behind it, 0.10 m up at the default `frame_height`, below the top
of a 0.15 m FUEL: the ball jams under the plate's edge, squashed, and the robot's nose rides up on it. The foam FUEL
then squeezes on under the plate, so a box inside the frame may still take it, but late and with the robot lifted:
give the gap the notch your frame has.

## Beam breaks

`[[shooter.beam_break]]` makes a ball sensor on the ball path that your robot code reads as a **DIO** input,
exactly like a limit switch.

| key | default | meaning |
|---|---|---|
| `at` | required | `"hopper"`, `"launcher"`, or `"stage:<name>"` of a stage |
| `fraction` | | for a stage only: where along it, 0 (hopper side) to 1 |
| `lane` | any | one lane's index in `lanes`, or leave out for any lane |
| `dio` | required | the DIO channel |
| `active_low` | `true` | `true`: the channel reads low while a ball breaks the beam (the usual wiring) |

Two beam breaks can't share a DIO, and a beam break can't use a channel a `[[digital]]` entry already has.

These beam breaks are the only way to sense a ball the `[shooter]` holds: its hopper is a count, not balls in the
world, so a [`[[sensor]]`](../guide/sensors.md) can't see them. A `[[sensor]]` sees the balls in the world (on the carpet, in
your own intake), and can't share a DIO with a `[[shooter.beam_break]]` either.

## Game pieces

A field's kinds of piece, where they lie, and the field's zones, tags, game rules and rods. What the pieces do in the
world is in the guide's [pieces that aren't balls](../guide/test-range.md#pieces-that-arent-balls).

### `[range] piece` and the piece presets

`[range] piece = "<preset>"` makes the field's default kind that preset (a ball preset or a piece preset). The kind is
named after its preset. `ball = "<preset>"` and `disc = "<preset>"` name a ball or a disc preset. A range file with none of the
three uses the first `[piece.<name>]` table as its default kind.

The piece presets are in `scrimmage/launcher/presets.toml`, beside the ball presets. Each number there carries a
`# source:` (the game manual's section) or an `# estimate:` saying how it was estimated.

| preset | what it is | shape |
|---|---|---|
| `2025-coral` | the 2025 CORAL, a PVC pipe: 4.5 in outside, 4 in inside, 11 7/8 in long, 0.658 kg | hollow tube |
| `2023-cone` | the 2023 CONE: an 8 3/8 in square base and a cone 12 13/16 in tall, 0.652 kg | a slab and a cone |
| `2023-cube` | the 2023 CUBE, 9 1/2 in, 71 g. A rigid stand-in for the fabric cube | box |
| `2017-gear` | the 2017 GEAR, an 11 in disc 2 in thick, 0.522 kg, without teeth or hole | cylinder |
| `2019-hatch-panel` | the 2019 HATCH PANEL, 19 in across with a 6 in hole, 3/16 in thick | ring |
| `2015-tote` | the 2015 TOTE, 26.9 by 16.9 by 12.1 in, 3.54 kg, a solid box | box |
| `2024-note` | the 2024 NOTE, a ring 14 in across with a 10 in hole, 2 in thick, 235 g. Rigid, and a soft ring near a robot ([The soft NOTE](../guide/test-range.md#the-soft-note)) | ring |
| `2013-frisbee` | the 2013 disc, 11 in across, 1.4 in tall, 180 g: the disc model's numbers, flying with drag only. `disc = "2013-frisbee"` is the same disc with its lift and pitch (the disc model's aerodynamics) | cylinder |

The coral's mass is the middle of the manual's 1.1 to 1.8 lb; the hatch panel's is from polycarbonate's density; the
tote's inertia is a solid box's. The file says each one.

### `[piece.<name>]`: a kind of piece

A `[piece.<name>]` table adds a kind to the field. It is one of:

```toml
[piece.coral]
preset = "2025-coral"             # a piece preset, or ball = "2026-fuel" (a ball preset, or a ball file), or disc = "2013-frisbee"

[piece.post]                      # or a kind of your own, from shapes and the manual's numbers
shape = "tube"
diameter_in = 4.5
inner_diameter_in = 4.0           # leave it out for a solid tube; a number makes it hollow
length_in = 11.875
mass = 0.66                       # kg: required
material = "pvc"                  # the surface: a [surface.*] preset ...
# friction = 0.45                 # ... or your own measured number, or a friction file; give one of the two
label = "post"                    # the plain name students read; left out, the table's name
color = "white"                   # what a color sensor reads, and how it is drawn: a named color or [r, g, b]
```

A preset kind is its preset: it takes no shape keys. A kind written out takes a `shape`, a `mass` and a surface
(`material` or `friction`), and every length has an `_in` form (give one of the two). Giving both a preset and a shape,
a shape with a key it doesn't use, no mass, or no surface is an error that names the table and the key.

| `shape` | keys | notes |
|---|---|---|
| `sphere` | `diameter` | |
| `box` | `size` (x, y, z) | the long axis is the box's longest edge |
| `cylinder` | `diameter`, `length` | a solid round piece |
| `tube` | `diameter`, `length`, `inner_diameter` | with `inner_diameter` it is hollow (a pipe); without, solid |
| `ring` | `diameter`, `length`, `inner_diameter` | a tube read as short: a hatch panel, a note |
| `cone` | `diameter` (base), `tip_diameter` (default 0, a point), `length` | |
| `compound` | `[[piece.<name>.shapes]]`, `axis`, `hole` | several of the shapes above, each with its `pos` and `rpy_deg` |
| `cad` | `cad` (a STEP, STL or OBJ file, relative to the range file), `units` (`"m"`, `"mm"` or `"in"`), `scale` (default 1), `axis`, `hole` | an exact shape from CAD |

Every kind also takes `mass` (kg, required), `material` or `friction`, `inertia = [Ixx, Iyy, Izz]` (kg m², left out:
worked out from the shape at the same density throughout), `label` and `color`.

**A rigid piece in the air.** A flying rigid piece (a shape or a piece preset, not a ball or a disc) feels air drag
against its velocity: ½ρ·Cd·A·v². A is the area of the piece's shadow as the air sees it, turned as it is now: its
shadow seen along each of its three axes, worked out from its shape, each counted by how squarely the air meets it.
A NOTE flying flat in its own plane shows its 0.018 m² edge; face first, its 0.049 m² face (the ring, its hole
open), 2.7 times more. Two keys set it, each a number that can't be negative:
- `drag_coefficient` (default 1.17, a flat plate's, an estimate used at every angle; 0 is no drag);
- `spin_damping` (N·m·s/rad, default 0: the piece keeps its spin, as a ball does).

There is no lift ([#235](https://github.com/Altainia/scrimmage/issues/235)), so a flat, backspun piece that really glides comes up short, and the air through a ring's hole is
taken to cost nothing. Results that rest on these numbers are uncalibrated until someone measures. A piece touching
anything (lying on the carpet, leaning on a goal) feels no air. A preset kind takes the two keys too:
`preset = "2024-note"` with `drag_coefficient = 0.9`.

**A rigid piece's squeeze and bounce.** Two more keys describe a piece that squashes (the 2024 NOTE's foam). Both are
estimates until someone measures them, and a soft kind needs both:
- `stiffness` (N/m): how hard the piece pushes back per meter of squeeze, taken at 25 % of its thickness. A 2 in
  NOTE squeezed 0.5 in in all between two 4 in rollers laid across its middle pushes on each roller with
  `stiffness` × 0.5 in ÷ 2 (the 2024 NOTE preset's 2000 is 12.7 N a roller). Measure it with [NOTE squeeze](../guide/measuring.md#note-squeeze).
- `restitution` (above 0, below 1): its bounce off the carpet. A drop from 1 m comes back up `restitution`² × 1 m
  (the preset's 0.3 is about 9 cm). Measure it with [NOTE drop](../guide/measuring.md#note-drop). It is read only for a soft
  kind; a rigid piece keeps the contact it always had.
- `soft = true` marks a `shape = "ring"` kind (or a ring piece preset) as squashable. The 2024-note preset sets it;
  `soft = false` keeps a NOTE rigid. A soft ring needs:
  - an `inner_diameter` more than 0.68 of its `diameter`, so the 16 segments of its soft ring don't overlap (the
    NOTE's is 10 in of 14, 0.71);
  - a `stiffness` of 1000 to 20000 N/m;
  - a `restitution` (above 0, below 1): any bounce you measured is accepted. The soft ring's bounce comes from a
    rule, not a fit when the world is built. Its damping scale is a table over stiffness, fitted once so that 0.3
    comes back as 0.3 at 1000, 2000, 6000 and 20000 N/m. Dropped from 1 m, the ring lands within 10 % of the asked
    restitution from 0.27 to 0.45 at every stiffness. Outside that, `range check` warns that the simulated bounce may
    be off by more. The weakest stretch is between table rows, near 12000 N/m (−9.6 % at 0.45). The error in percent:

    | stiffness, N/m | 0.25 | 0.27 | 0.3 | 0.35 | 0.45 | 0.5 | 0.55 |
    |---|---|---|---|---|---|---|---|
    | 1000 | +3.3 | +1.8 | 0.0 | −2.0 | −3.6 | −3.6 | −3.3 |
    | 2000 | +5.2 | +2.8 | 0.0 | −3.1 | −6.0 | −6.6 | −7.7 |
    | 6000 | +6.8 | +3.7 | 0.0 | −3.3 | −7.5 | −8.5 | −10.3 |
    | 12000 | | +1.8 | | −5.4 | −9.6 | | |
    | 20000 | +12.6 | +7.2 | 0.0 | −2.7 | −7.8 | −10.5 | −10.0 |

  A ball or a disc is refused all three keys: its stiffness and bounce are its preset's.

**A kind's color.** `color` is one of the named colors (`"red"`, `"blue"`, `"yellow"`, `"orange"`, `"green"`,
`"purple"`, `"white"`, `"gray"`) or `[r, g, b]`, each 0 to 1. The piece is drawn in it, and a
[color sensor](../guide/sensors.md#piece-colors) reads it. A preset kind takes it too, so a 2022 field can have red and blue
cargo as two kinds (`ball = "2022-cargo"` and `color = "red"` in one, `"blue"` in the other). Left out, a ball is
yellow, a disc white and a rigid piece off-white. A range file's `[range]` takes `color` for
its own `ball`, `disc` or `piece`.

**Hollow pieces.** A hollow tube or ring is built from 24 convex slices so a rod goes through the hole (the hole is
very slightly smaller than the number you give: the effective radius is cos(7.5 degrees), about 0.9914 times it). A
compound or CAD piece with a hole says so with `hole = { diameter = 0.1, length = 0.3 }` (`center` too if it isn't in
the middle); this is only used to tell if a rod runs through it, for a [seated](../guide/test-tab.md#placing-a-piece) check. For a CAD
piece the hole is the piece as it is read, after `units` and `scale`: its `diameter`, `length` and `center` are in
meters (or the `_in` keys) of the full-size piece, not the CAD file's own numbers. A 1:40 model at `scale = 40` takes
the real NOTE's 10 in hole. A `center` read off the CAD tool is in the tool's units and the model's size: turn it
into meters and multiply it by the scale first.

**CAD pieces.** `shape = "cad"` reads the file with the same reader as the Part tab, so a piece can come straight from
the game's CAD. The CAD files carry no mass, so `mass` is required (the manual's weight), and `material` or `friction`
for the surface. A piece that is not convex is cut into convex parts with `coacd`; without it installed, that is a
plain error saying so. The piece's size is checked: one more than 3 m across is refused with "the piece is 301 m
across; check units (m, mm or in)", the usual sign of millimeters read as meters or inches as millimeters.

- **Units.** An STL or OBJ file has no units, so `units` says what its numbers are (guessed from the size when left
  out). A **STEP file says its own units** (the length unit of its parts' unit contexts: meters, millimeters,
  centimeters, inches or feet), and they are used when `units` is left out. Give `units` for a STEP only when the file
  is wrong about them: its numbers are then read in `units` instead. When the file's own unit can't be told (none, or
  its parts disagree), `units` is ignored with a warning and the file loads as it is.
- **Scale.** `scale = 40` makes the piece 40 times bigger, for a scale model. The 2024 "Game Piece.step" in the
  3D-print field files is a 1:40 NOTE, 8.9 mm across; the full-size NOTE is `scale = 40`, or better the `2024-note`
  preset.
- **A warning for a piece far from its expected size.** A piece (CAD or not) smaller than 2 cm across, or whose
  `mass` makes it lighter than air or denser than tungsten for its size, is accepted with a warning: `scrimmage range
  check` prints it, and a test run's notes say it. It is usually a scale model, a units mistake, or a mass in pounds.
  A CAD piece has a narrower density range, 100 to 10 000 kg/m³ (10 times lighter or heavier than water), and its
  warning suggests `scale` and `mass`. The volume is the CAD file's own.

**The long axis, and flat pieces.** Each kind has a long axis: a tube's, ring's, cylinder's or cone's own, a box's
longest edge, and for a compound or CAD piece `axis = "x"`, `"y"` or `"z"` (default `"z"`). A kind is **flat** when it
is shorter along that axis than it is wide across it (a gear, a hatch panel, a note). Its words are "lying flat" and
"standing on edge", not "standing on end".

**Surfaces.** `material` names a `[surface.*]` preset in `presets.toml`: `pvc` 0.4, `polycarbonate` 0.4, `rubber`
0.8, `foam` 0.6, `hdpe` 0.25, `polypropylene` 0.3 and `fabric` 0.5. Each is a sliding friction against a hard robot
part, and **each is an estimate** (the file says how each was chosen): friction against FRC pieces isn't published.
Replace one with your own number, measured with a sled pull ([how](../guide/measuring.md#sled-pull)): `friction = 0.45`, or
`friction = "pvc.measure.toml"`, a friction measurement file relative to the range file, so the piece's surface is
named as measured. The `[surface.*]` presets themselves can't be measured files. A ball kind takes a ball measurement
file the same way: `ball = "fuel.measure.toml"` (with a `base` preset).

**Contact.** A piece has a firm contact (a stiff spring, so a squeezed piece doesn't creep into the part that holds
it). The `friction` is the piece's own; a robot part's pad with a grip material has priority, so its friction applies
([Grip material](../guide/test-tab.md#grip-material)).

### Putting kinds on the field

`kind = "<name>"` on a `[[floor_balls]]`, a `[[station]]` or a `[[goal]]` says which kind it uses. Left out, it is the
default kind (a goal's, the first ball or disc kind).

- **`[[floor_balls]]`** (its pieces, whatever the kind) also takes `tip_deg` and `rotation_deg`, one number each for
  the whole table. `tip_deg` is how far the piece's long axis is tipped up from lying: 0 lying on its side (the
  default), 90 standing on end, from -90 to 90. A flat kind with no `tip_deg` lies flat (90). `rotation_deg` turns it
  about the vertical from the field's +x: 0 is lying in line with +x, 90 across. A piece is set down just above its
  resting height and settles, so a leaning piece ends wherever physics puts it. Each floor piece must be inside
  the field by its reach and not overlap another: two are at least the sum of their horizontal reaches apart.
- **Staged on top of something.** `height = 1.2` (meters, 0 to 10, default 0: the carpet) sets that table's pieces
  down on a surface that high instead, such as 2024's HIGH NOTEs on top of the AMP: give the AMP as an `[[element]]`
  box or an `[[obstacle]]`, and the pieces' `height` as its top. A staged piece is not refused for lying over an
  element (that check is the carpet's), and pieces at different heights may share an x and y. One with no element,
  obstacle or goal top under its center (within 2 cm) is accepted with a warning: it would fall. A goal's `body` is
  four walls, not a solid block, so a piece over the middle of one falls in; stage it over a wall, or give the top
  as an element.
- **`[[station]]`** feeds any ball or rigid piece (not a disc). The keys `tip_deg` and `turn_deg` give the fed piece's
  base orientation (the turn is about the vertical from `heading_deg`), and `spread_tip_deg` and `spread_turn_deg`
  spread each feed by up to ± that much, as `spread_yaw_deg` does. They default to 0 (a flat kind's tip to 90). A
  ball is fed unturned. A non-ball station draws two more numbers per feed (the tip and turn), after the nine a ball
  station draws.
  `spread_rotation_deg` then turns a piece a little more about each axis (the Test tab calls it "extra tumble").
  Each fed piece is set down just clear of the chute's floor (or at the release point if there is no chute), whatever
  way it was drawn to lie, so a long piece doesn't start inside the floor. A chute with no `width` is 1.3 times the
  piece's largest side wide, and its side walls are as tall as that side.
- **`[[goal]]`** counts any piece kind: the one it names with `kind`, else the field's first ball or disc kind, else
  (a field of rigid pieces only) its first kind. A piece scores when its center crosses the scoring surface, as a ball
  does, so a ring can count with its rim over the edge of the opening; the rim bars collide, so this is rare. A funnel
  throat no wider than a rigid piece's thinnest side is an error; one narrower than its middle side is a warning, as
  the piece may pass only on edge. The `[shooter]` shoots balls, discs and, with a `pinch_shooter`, a flat rigid piece
  such as the NOTE ([a piece shooter](#a-piece-shooter-a-note)); other pieces are moved only by contact with the
  student's mechanism ([#277](https://github.com/Altainia/scrimmage/issues/277)).

**Words for how a piece lies.** The Test tab and the floor spread's results name how a piece lies from its tip and
turn. Tipped up 80 degrees or more: "standing on end" (for a flat kind, "lying flat"). Tipped up 10 or less: "lying
in line" at a turn of 0, "lying across" at 90 (either way), "lying in line, turned around" at 180, "lying at 45°"
between; a flat kind at tip 0 is "standing on edge". In between: "leaning 40°, lying across". When a spread would give
two placements the same words, the words add what differs ("lying flat (turned 45°)").

### Floor zones

A range can mark areas of the carpet as zones, the way a game's tape lines do (2024's starting zone, wing and stage
zone):

```toml
[[zone]]
name = "blue_start"          # source: the manual's starting line
corners = [[0.0, 0.0], [1.93, 0.0], [1.93, 8.21], [0.0, 8.21]]   # field x, y (m), in order around the zone
color = "blue"               # the tape's color; default white
```

A zone is any polygon whose edges don't cross, with at least 3 corners, each on the field; two zones can't share a
name. It is drawn as 2 in tape along its edges, which touches nothing. The Test tab's **robot is in** / **out of zone**
condition reads it: the robot's center, seen from above, inside or outside the zone (an edge counts as inside). That is
enough for "did it leave the starting zone" (2024's LEAVE) and "is it in the wing"; a rule about the whole robot or
its bumpers (2024's PARK) isn't modeled ([#270](https://github.com/Altainia/scrimmage/issues/270)).

### AprilTags

A range can carry the field's AprilTags, in the file teams already have: WPILib 2026's `AprilTagFieldLayout` JSON or
WPILib 2027's field JSON.

```toml
[range]
apriltags = "2024-crescendo"   # a layout scrimmage ships, or a path to a JSON file (relative to this range file)
apriltag_size_in = 6.5         # the tags' side in inches; default 6.5, the 2024 and later 36h11 tags
```

- **Built-in layouts:** `2024-crescendo`, `2026-rebuilt-welded` and `2026-rebuilt-andymark`, copied from WPILib
  v2026.2.2 (the source, commit and license are in `scrimmage/testrange/apriltags/`). Any other value is a path to a
  JSON file in either of WPILib's two forms.
- **Frames:** the file's keys say which form, and so which frame, it is in; there is nothing to set.
  - WPILib 2026's `AprilTagFieldLayout` (`field` and `tags`) is in WPILib 2026's frame: the origin at the blue
    alliance wall's right corner, x toward red, y toward the left guardrail, z up. This is the frame the rest of a
    range file uses, so the layout is used as it is. Tag 7 of 2024 (the blue SPEAKER's) is at y = 5.55 m, in line
    with the SPEAKER.
  - WPILib 2027's field JSON (`field-dimensions` and `field-tags`, the files of WPILib 2027's `fields` library) is in
    WPILib 2027's frame: the origin at the field's center, x toward the blue alliance wall, z up. Scrimmage turns its
    tags into the range's frame, half a field along and half a turn about z, so the same tags land in the same places
    whichever file you name. Tag 7 of 2024 is at x = 8.31 m, y = -1.44 m in it.

  A file with both sets of keys, or neither, is refused. What people and robot programs see is WPILib 2027's field
  frame, converted at scrimmage's edges: see [field coordinates](robot-config.md#field-coordinates). A tag's pose puts
  its outward normal along the tag's +x, so a tag on the blue wall facing the field has no rotation in a 2026 file,
  and a half turn about z in a 2027 file.
- **Checks:** `range check` stops with an error when the layout's field length and width differ from the range's by
  more than 5 cm (the message names both sizes), when two tags share an ID, when a tag's center is more than 0.3 m
  outside the field (a wall-mounted tag may sit just outside; the message gives the tag's position as the file does),
  or when the file is missing, isn't JSON, or lacks a `tags` list and a `field` (in a 2027 file, `field-tags` and
  `field-dimensions`), or a tag's `ID` or `pose`. It lists the tag count with the layout's name ("16 AprilTags
  (2024-crescendo)").
- **Mounted tags:** a wall-mounted tag's center can lie a little inside the solid it hangs on: 2024's SPEAKER tags are
  3.8 cm inside the SPEAKER wall obstacle. The tag is drawn, and a camera sees it, at its face: its center pushed out
  along its normal past any solid it lies at most 0.10 m inside (or is on the face of, within 0.5 mm), and 1 mm more.
  Give the solid a face as wide as the tag and its white margin: a solid beside a tag that reaches in front of part of
  it covers that part in a picture. `range check` warns about a tag deeper than that in a solid, since it would be hidden. A box or
  obstacle counts as its box, and a [mesh element](../guide/terrain.md#mesh-elements-from-cad) as its convex parts' own faces,
  so a tag flush on a turned CAD face stays on it.
- **Drawing:** each tag is drawn with its real tag36h11 pattern for its ID, in its white border, so tags can be told
  apart in a MuJoCo picture (`range view --out`) too; the live view also labels each with its ID. Seen from the front,
  the pattern's top is the tag's +z and its right the tag's +y. An ID outside the family (0 to 586) is drawn as a plain
  black square. The drawing touches nothing, changes no sensor reading (a camera reads the layout, not the pattern)
  and can't be moved with `move_body`.
- **Size:** `apriltag_size_in` (it needs `apriltags`, or it only draws a warning) sets how big the tags are drawn and, for a camera, how far away it can see them.

A hand-made practice field needs a small JSON file of its own (`practice-tags.json`, next to the range file), with
the range's field size:

```json
{
  "field": { "length": 16.54, "width": 8.07 },
  "tags": [
    { "ID": 1,
      "pose": { "translation": { "x": 0.0, "y": 4.0, "z": 1.2 },
                "rotation": { "quaternion": { "W": 1.0, "X": 0.0, "Y": 0.0, "Z": 0.0 } } } },
    { "ID": 2,
      "pose": { "translation": { "x": 16.54, "y": 4.0, "z": 1.2 },
                "rotation": { "quaternion": { "W": 0.0, "X": 0.0, "Y": 0.0, "Z": 1.0 } } } }
  ]
}
```

Tag 1 is on the blue wall, facing +x (into the field). Tag 2 is on the red wall, turned half a turn about z so its
normal points to -x.

The same two tags in WPILib 2027's form, from the field's center with x toward the blue wall, land in the same
places:

```json
{
  "field-dimensions": { "length": 16.54, "width": 8.07 },
  "field-tags": [
    { "ID": 1,
      "pose": { "translation": { "x": 8.27, "y": 0.035, "z": 1.2 },
                "rotation": { "quaternion": { "W": 0.0, "X": 0.0, "Y": 0.0, "Z": 1.0 } } } },
    { "ID": 2,
      "pose": { "translation": { "x": -8.27, "y": 0.035, "z": 1.2 },
                "rotation": { "quaternion": { "W": 1.0, "X": 0.0, "Y": 0.0, "Z": 0.0 } } } }
  ]
}
```

Here tag 1 on the blue wall faces -x, toward red, and tag 2 on the red wall faces +x. A WPILib 2027 file may carry
`name`, `season`, `game`, `program` and `field-image` too; scrimmage doesn't need them.

### The game: points, the match and its rules

A range can say what game it is: how long the match is, what a piece in each goal is worth, and the rules a robot is
held to. It goes in a `[game]` table in the range file, since the game is a fact of the field:

```toml
[game]
name = "2024 CRESCENDO"
auto_seconds = 15              # source: the 2024 manual, AUTO
pause_seconds = 3              # source: the 2024 manual, the pause between AUTO and TELEOP
teleop_seconds = 135           # source: the 2024 manual, TELEOP
points = { speaker_blue = { auto = 5, teleop = 2 }, amp_blue = { auto = 2, teleop = 1 } }   # source: M Table 6-2
leave = { zone = "blue_start", points = 2 }   # source: M Table 6-2: LEAVE
[game.rules]
possession = 1                 # source: G403 (one NOTE)
extension_in = 12              # source: R105
height_in = 48                 # source: the 2024 manual's 4 ft height limit
```

- The three phase lengths are the only required keys. The pause may be 0 s; the other two must be above 0.
- `points` names goals (a name that isn't a goal is an error). A goal's value is one number, the same in both phases,
  or `{ auto, teleop }`. Points can be fractions, and can't be negative. A goal you leave out still counts pieces,
  for 0 points.
- `leave` names a zone (see Floor zones above). LEAVE scores when the robot's center starts the match inside the zone
  and is outside it when auto ends.
- Endgame points stay in `[climb]`: the points of the `levels` entry for the level the robot holds when the match
  ends.
- `[game.rules]` has three optional limits: `possession` (pieces held at once, a whole number from 1), and
  `extension_in` and `height_in`, in inches.
- A piece scored in the pause scores nothing, and a piece scored after teleop ends doesn't count, unless the game
  has a `grace_seconds` (below).

**Goals that take turns.** A game whose goals switch off for part of teleop (2026's hub shifts) says so with
windows, by the match time left in teleop, and which alliance each turns off. Which alliance goes first is the
field's game data: its first letter, read through `first_alliance`. From `2026.toml`:

```toml
[game]
# ... the phase lengths and points as above
first_alliance = { R = "red", B = "blue" }   # the game data's first letter -> the alliance that goes "first"
grace_seconds = 3            # a goal counts what went in for this long after it stops scoring
[[game.window]]
name = "SHIFT 1"
left_seconds = [130, 105]    # from 130 s of teleop left to 105 s
off = "first"                # "first" (the alliance the letter names), "second" (the other one) or "both"
[[game.window]]
name = "SHIFT 2"
left_seconds = [105, 80]
off = "second"
```

- A goal belongs to an alliance with `alliance = "red"` or `"blue"` in its `[[goal]]`. A goal with none is off only
  in a `"both"` window.
- A piece scored in a goal while it is off counts, for 0 points: its points item is `inactive` ("1 scored in hub_red
  while it was inactive: 0 points").
- With no game data, or a letter `first_alliance` doesn't list, no window applies: every goal scores. A test sets
  the game data in Setup (`[setup] game_data`), a scenario on a step (`game_data`).
- `grace_seconds` (default 0) applies three times, as 2026's manual has it: a piece scored up to that long after
  auto ends still counts as auto, after the match ends as teleop, and after a window turns its goal off as scored
  while it was on.
- Each window lies inside teleop (`left_seconds` from more time left to less, both within `teleop_seconds`), no two
  overlap, and windows need `first_alliance`.
- The windows count teleop's time from its start: in a test, the game's teleop; in a scenario, the first `teleop`
  step's start.

The range's phase lengths are the ones the Test tab uses. A scenario's `[match] auto_seconds` is the Driver Station's
timer, and its steps set the phases there; the two can disagree, and then the scenario's steps win in that scenario.
`scrimmage range check` lists the game's name, its phase lengths and
how many goals score points.

### Rods

A rod is a field element: a straight round or square rod fixed to the field, such as a peg, a pole, or a coral branch.
It is an `[[element]]` with `kind = "rod"`; its keys are in [docs/guide/terrain.md](../guide/terrain.md#field-elements-in-range-files).

```toml
[[element]]
name = "branch_l2"                # the name a test's checks use
kind = "rod"
base = [5.2529, 4.0, 0.6404]      # x, y, z (m) of the end that is fixed (or base_in, in inches)
tip = [5.0240, 4.0, 0.8006]       # x, y, z (m) of the free end the piece slides on from (or tip_in)
diameter_in = 1.66                # across; a square rod's side
```

The rod runs from `base` to `tip` at any angle; its length is the distance between them. A round rod's free end is
rounded and reaches exactly to the tip; a square rod (`section = "square"`) has a flat end. `friction` defaults to 0.6.

**Starts are kept clear of rods.** A rod is a solid thing the robot would begin inside. A start whose robot outline
lies under a rod that is lower than 0.5 m anywhere is refused, with a message naming the rod. A rod higher than that
over a start is allowed, since the range doesn't know the robot's height (a branch at reef heights is far above).

### How the pieces are kept

Every piece, whatever its kind, is a numbered free body in the same list as the balls, `ball.<i>` (the name stays so
that replay, NetworkTables and older tests keep working). The world knows each slot's kind, and the ball-only parts
skip the rest: flight, the carpet's rolling resistance, scoring, the launcher's pickup and preload. A piece's body
origin is its center of mass, so its position is where it balances.

### Soft pieces

A `[piece.<name>]` with `soft = true` is a ring that squashes near a robot. Its keys are on the kind
([`[piece.<name>]`](#piecename-a-kind-of-piece)):

- `soft = true`, on a `shape = "ring"` kind only (the `2024-note` preset sets it; `soft = false` keeps it rigid);
- `stiffness`, 1000 to 20000 N/m: how hard it pushes back when squeezed;
- `restitution`, above 0 and below 1: how high it bounces off the carpet.

How it works in the world ([The soft NOTE](../guide/test-range.md#the-soft-note)):

- **The reach.** It is rigid until its center comes within 0.25 m of a part of the robot that collides (or would
  within the next step). Then a soft ring of 16 segments takes its place, with its pose and speed.
- **The linger.** Once it has been more than 0.25 m from the robot for 0.25 s, it turns rigid again, resting on the
  carpet.
- **The pool of 2.** The world holds two soft rings for each soft kind, parked under the floor. A third NOTE that comes
  near while both are in use stays rigid, and the run's notes say so once.
- **One NOTE drawn.** The ring and the rigid NOTE it stands in for are one piece, with one name and one count. The
  live view, the Test tab and replays draw one NOTE, the one that bends.
- **What it is good for.** Whether the robot takes the NOTE and where it goes, not the forces on it: the ring's squash
  is a soft contact. Its stiffness and bounce are uncalibrated until you measure them
  ([measuring.md](../guide/measuring.md#note-squeeze)).

## The range file

A range file describes a season's field elements: the ball, the goals, the floor balls, the starting positions,
the carpet and the elements robots drive over or work (bumps, ramps, a tilting platform, doors and other moving
panels: `[[element]]` tables, described in
[docs/guide/terrain.md](../guide/terrain.md#field-elements-in-range-files)). SI units, angles in degrees (keys end in `_deg`), WPILib 2026 field coordinates (blue alliance wall at
x = 0, z up; scrimmage shows positions in WPILib 2027's, from the field's center) on the generated field of 16.54 by 8.07 m. The built-in `2026` is
[`scrimmage/testrange/ranges/2026.toml`](../../scrimmage/testrange/ranges/2026.toml); copy it to make your own and
point `[range] file` at the copy.

**The field's size.** A season whose field isn't 16.54 by 8.07 m gives its own in the range file's `[range]` table:
`field = { length = 16.541, width = 8.211 }` (2024's, from the field drawings), each 2 to 40 m, the inside faces of
the alliance walls (length, along x) and the guardrails (width, along y). The generated field's carpet and walls
follow it, so WPILib coordinates, AprilTag positions and robot code agree with the range. Floor pieces and stations
must lie inside it. A goal whose center is outside it is accepted with a warning: it is behind a wall, so nothing
can reach it (2024's AMP at y = 8.204 m needs the 8.211 m field).

**Checking and seeing a range file.** The app doesn't open, check or show a range file ([#172](https://github.com/Altainia/scrimmage/issues/172)): it says so, and
what to do instead. Check one on its own from the command line, with no robot:

```bash
scrimmage range check ranges/2024.toml          # "ok", the field's size and what it holds, then any warnings
scrimmage range check 2026 ranges/2024.toml     # several at once; a built-in range by its name
scrimmage range view ranges/2024.toml           # the field in the MuJoCo 3D viewer, no robot
scrimmage range view ranges/2024.toml --out top.png    # a picture from above instead
```

`range check` exits 1 when a file has a problem, and prints the problem as the robot's config would (the file, the
table and the key). A warning (a goal behind the walls) doesn't fail it. `range view` shows the goals, obstacles,
elements, stations' chutes and floor pieces on the carpet at the range's field size.

```toml
# range file: one hexagonal goal, an 8-ball line on the floor, a start in front of the goal
[range]
name = "My practice goal"
ball = "2026-fuel"        # a launcher ball preset: 2020-power-cell, 2022-cargo, 2026-fuel or one from a past game (docs/command-line/launcher.md)

[carpet]
rolling_resistance = 0.07 # optional; see "Rolling on carpet"

[[goal]]
name = "goal"
pos = [4.6, 4.035]         # field x, y of the opening's center
heading_deg = 0.0          # goal +x points away from the alliance wall
rim_height = 1.829         # opening height above the carpet
tilt_deg = 0.0             # 0 faces up, 90 faces -x (a side opening), 180 faces down (scores going up)
opening = { sides = 6, across_flats = 1.06, rotation_deg = 0.0 }
funnel = { depth = 0.395, slope_deg = 60.0 }
body = { size = [1.194, 1.194], height = 1.51 }

[[floor_balls]]
grid = { corner = [7.0, 4.0], step = [0.2, 0.2], count = [1, 8] }

[start.front]
pose = [3.0, 4.035, 0.0]   # x, y, heading in degrees
```

### `[[station]]`: a human player station

A station feeds balls, or any other kind of rigid [piece](../guide/test-range.md#pieces-that-arent-balls), onto the field from a release
point, as a human player would: one every `interval` seconds, each varying a little. It is built like the bench's
`[[inlet]]` ([docs/reference/bench.md](bench.md)), with limits where the inlet has standard deviations. A `[[station]]` in a disc
range is an error.

```toml
[[station]]
name = "feeder"
release = [0.3, 4.0, 1.1]     # where a fed ball's center appears (m); or release_in, in inches
heading_deg = 0.0             # the way it is fed, from the field's +x
pitch_deg = 30.0              # down from horizontal
speed = 0.0                   # m/s along that direction (0: the ball is only set down)
interval = 1.0                # s between balls
stock = 12                    # balls to feed; leave it out for "never runs out"
spread_yaw_deg = 5.0
chute = { length = 0.5, slope_deg = 30.0 }
```

| key | unit | default | meaning |
|---|---|---|---|
| `name` | | required | the name a test's feed blocks and the `[range] station` table use. It can't repeat another station, goal, obstacle or element's name |
| `release` or `release_in` | m or in | one is required | where a fed ball's center appears: field x, y and height. It must be on the field, at least a ball radius above the carpet, and clear of every element, obstacle and chute |
| `heading_deg` | degrees | required | the way a ball is fed, turned from the field's +x about the vertical (z) |
| `pitch_deg` | degrees | 0 | down from horizontal, -90 to 90 |
| `speed` | m/s | 0 | the ball's speed along the heading and pitch. 0 sets it down with no push |
| `interval` | s | 1.0 | time between balls. A human player's pace; some are much quicker, so it is a setting to try |
| `stock` | balls | none | how many balls the station feeds, 1 to 200. Left out, it never runs out, but feeds at most 50 in one run. In a test's Setup (and the `[range] station` table), `stock = 0` also means "never runs out" |
| `spread_yaw_deg`, `spread_pitch_deg` | degrees | 0 | each feed's heading and pitch vary by up to this much either way |
| `spread_speed` | m/s | 0 | each feed's speed varies by up to this much either way |
| `spread_position` or `spread_position_in` | m or in | 0, 0, 0 | a box around the release point, three numbers in the station's own frame (along the heading, across it to the left, up): each feed's release point moves by up to this much either way on each axis |
| `spread_rotation_deg` | degrees | 0, 0, 0 | how much each feed is turned about each axis (roll, pitch, yaw). A round ball doesn't show it; for a piece that isn't round it tumbles it a little |
| `kind` | | the range's default | the kind of piece it feeds, the name of a `[piece.<name>]` table (or the default kind) |
| `tip_deg` | degrees | 0 (flat kinds: 90) | the fed piece's tip: 0 lying on its side, 90 standing on end, -90 to 90. A ball ignores it |
| `turn_deg` | degrees | 0 | the fed piece's turn about the vertical, from `heading_deg` |
| `spread_tip_deg`, `spread_turn_deg` | degrees | 0 | each feed's tip and turn vary by up to this much either way |
| `chute` | | none | a sloped floor and two side walls (below) |

**Every spread is plus or minus its value.** `spread_yaw_deg = 5.0` means each ball goes up to 5 degrees left or 5
degrees right of the heading, and `spread_position = [0, 0.02, 0.02]` is 2 cm either way across and up. The draws are
uniform between those limits, not standard deviations, so a ball never leaves a tight chute's limits. A spread of 0 is
exact.

**The position spread follows the station.** `spread_position` is along the heading, across it and up, not along the
field's x and y, so a station on a slanted wall (2024's SOURCE, at 30 degrees) spreads along the wall with
`spread_position = [0, 0.3, 0]` whatever its heading. Every corner of the spread box is checked like the release point:
a feed whose center would start inside an element, an obstacle, a chute or beyond the field's walls is refused, since
the physics would throw it out fast (a NOTE can leave a wall at 13 m/s); one whose piece would only touch something is
accepted with a warning (`scrimmage range check` shows it).

**The seed.** The draws come from `[range] seed` (default 1), one stream per station, so the same seed gives the same
feeds whatever the timing. A different seed is a different shuffle of the same spreads: the Test tab's **New shuffle**
changes it.

**The chute** is an optional sloped plate with a wall on each side, built into the world as the body
`element.<station>.chute`. `length` runs along the slope, `slope_deg` is below horizontal, and `width` is the space
between the walls (leave it out for 1.3 times the piece's largest side, a ball's diameter, so a piece of any preset
fits, however it is turned). The floor's top starts beneath the release point and runs down along the heading; its
walls stand one largest side tall. The chute is
refused if its low end would go below the carpet, or it reaches off the field or into an element, an obstacle,
another station's chute or a start's robot outline (the check uses each chute part's base, so the wall tops leaning out about
a ball diameter times the sine of the slope over the low end are not counted).

**A feed waits** while another piece on the field is within one ball diameter (for a piece that isn't a ball, its
bounding radius) of the release point, so pieces don't land on each other. **A fed piece starts just clear of the chute
floor**: it is turned as drawn from its tip and turn, then set down just above the floor at the height that orientation
needs, so a long piece does not start inside the floor. If the release point stays blocked, a test's **feed one** block times out and says so.

**How many balls a station feeds.** Each station has its own parked pool of balls (`stock` of them, or 50 when `stock`
is left out), added to the world when it is built. Because the model is built once, a station can't be restocked
during a run ([#268](https://github.com/Altainia/scrimmage/issues/268)).

The built-in `station` range is one station at the blue alliance wall with a short chute and two starts: `at_station`
(bumpers against the chute's low end) and `facing_ball` (a ball on the carpet in front). The built-in `2026` range
has its two outposts as stations: see [Where the 2026 numbers come from](#where-the-2026-numbers-come-from).

### Endless balls: sources and sinks

A station feeds the balls it was built with and stops. For practice that doesn't run out, a range has **sources**,
which keep balls coming, and **sinks**, which take balls out of play so the sources can use them again. A range file
has them as `[[source]]` and `[[sink]]` tables next to its `[[station]]`s; a robot config adds its own as
`[[range.source]]` and `[[range.sink]]`, added to the range file's, so a team can practice on a built-in field without
copying it. A config's or a scenario's area `center` is in WPILib 2027's field coordinates, as `[robot] start_pose` is
(meters from the field's center, +x toward the blue alliance wall; see [field coordinates](robot-config.md#field-coordinates)); a range file's
`[[source]]` and `[[sink]]` use the range file's corner frame, as its other positions do. A scenario's
`[[range.source]]` and `[[range.sink]]` take the place of the config's and are added to the range file's
([Scenarios](../guide/test-range.md#scenarios-signals-by_time-range-robot_env)). They are built into the world, so a scenario run on an open
session (`run_scenario` on the session it started) must have the session's: other ones are an error; run the scenario
on its own, or start a session with them.

On the 2026 field, the Drive tab's **Practice** switch writes a ready-made set for you: an intake area or balls handed
to the robot, and a sink behind the blue HUB ([docs/guide/drive.md](../guide/drive.md)).

A **floor source** keeps `keep` balls lying in its area. Each time a robot takes one out (picks it up, or pushes it
off the area), the source puts another down at a random clear spot inside the area, one every `interval` seconds,
until there are `keep` again. It looks at its area once each `interval`, so the first ball after one is taken can
come up to an `interval` later. A **robot source** (`at = "robot"`) hands the robot balls instead, as a preload is
loaded, one every `interval` seconds until the robot holds `keep`: the balls the robot was preloaded with count toward
it, so with `preload = 8` and `keep = 8` it makes none until the robot shoots.

Intake practice on the 2026 field: six FUEL on 1 m of clear carpet in the NEUTRAL ZONE, and a sink behind the blue
HUB (more on that below):

```toml
[range]
file = "2026"
start = "blue_center"
preload = 8
floor_balls = false        # the source's balls are the only ones on the carpet

[[range.source]]
name = "intake_practice"
center = [2.27, 2.535]     # the area's center (m, from the field's center): 6 m from the blue wall, on the right
size = [1.0, 1.0]          # its length along x and along y (m)
keep = 6
interval = 0.5

[[range.sink]]
name = "behind_the_hub"
center = [2.47, 0.0]       # the HUB's far side is at x = 3.05, the BUMPs end at x = 3.08
size = [1.0, 2.0]
```

Shooting practice: the robot is handed FUEL until it holds eight, with the same sink:

```toml
[range]
file = "2026"
start = "blue_center"
preload = 8
floor_balls = false

[[range.source]]
name = "shooting_practice"
at = "robot"
keep = 8                   # at most what the robot's [shooter] holds; the preload counts toward it

[[range.sink]]
name = "behind_the_hub"
center = [2.47, 0.0]
size = [1.0, 2.0]
```

[`configs/range_practice.toml`](../../configs/range_practice.toml) is a shooting robot set up for intake practice, with
the shooting-practice source there to uncomment. Its robot program, `examples/robotpy_range`, is RobotPy with no
vendor libraries: drive with W/S and A/D on the Drive tab, hold 1 to run the intake and 2 to shoot.

**Where the balls come from.** Every ball that leaves play goes to a pool, in the order it left: a ball scored in a
goal, a ball out of the field, a stuck ball and a ball a sink takes. A source makes its balls from its own reserve
first (parked balls built into the world for it), then from the pool of its kind, oldest first. So a robot that scores
every ball it picks up keeps getting them back. **A ball that stays on the carpet doesn't come back**: a missed shot,
or a ball bumped out of a floor source's area, is still in play, so it never joins the pool. Without a sink, a long
session drains the reserve and the source stops. Put a sink where those balls end up (behind a goal, along a wall);
that is why both examples above have one.

**Scores stay.** A ball that comes back starts a fresh log (its flight, its outcome), but what it did before it came
back still counts: its goal stays in the goal counts and in a `[game]`'s points, and a scenario report's ball table
has a row for each time it took part (the earlier ones first). A Test-tab test's fed piece keeps the outcome it left
play with.

**The reserve.** A robot source's reserve is its `keep`. A floor source's is its `keep` plus as many again as the
robot's `[shooter]` holds (its hopper `capacity`), so the area fills again while the robot carries a load it picked up
there, and another `keep` when the robot has a Bench idea (an idea holds its balls in play, and how many it can hold
isn't known ahead). Each reserve ball is a parked body in the world from the start: a large `keep` costs a little each
physics step even before it is used.

**A clear spot.** A floor source tries 8 random spots in its area each interval. A spot is clear when no ball in play
is nearer than the two balls' radii together, and the new piece, set there at rest, is at least 1 mm from every solid
it would collide with: the robot (its corners too), a partner robot, a field element (a bump's ramps, a moving
platform) and a goal. Other balls are judged by the radii, not the 1 mm, and the carpet doesn't count. Something high
above the spot, further than 1 mm from the piece (a trench's roof), doesn't block it. With no clear spot the source
waits for the next interval: a robot parked over the area stops it until it drives off. A piece that isn't round
is turned a random angle about the vertical; a disc is made lying flat. **A source whose whole area is on a raised
element (a bump) makes nothing**: every spot puts the piece inside the element. Keep the area on clear carpet.

**A sink** takes every ball in play inside its area (seen from above) whose center is lower than its `height`, of any
kind: a ball on the carpet or bouncing low, not one flying over. It doesn't take a ball a Bench idea on the robot holds
(even one held over the sink), a ball in the robot, or a soft piece while it is soft ([Soft pieces](#soft-pieces)).

| key | unit | default | meaning |
|---|---|---|---|
| `name` | | required | the source's name; two sources can't share one (the range file's and the config's together), nor two sinks. A source and a sink can |
| `at` | | `"floor"` | `"floor"`: the balls lie in the area. `"robot"`: the robot holds them; at most one source is at the robot, and it takes no `center` or `size`. It needs a robot with a `[shooter]` ball path that holds `keep` |
| `center` | m | required on the floor | the area's center, field x and y |
| `size` | m | `[1.0, 1.0]` | the area's length along x and along y. The whole area must lie on the field |
| `keep` | balls | 6 | how many the source keeps in its area or in the robot, 1 to 50 |
| `interval` | s | 0.5 | time between two balls it makes, at least 0.05 |
| `kind` | | the range's default | the kind of piece it makes, the name of a `[piece.<name>]` table. A robot source makes the robot's piece and refuses another kind |

A `[[sink]]` has `name`, `center` and `size` as a floor source's (`center` required), and `height` (m, default 0.3,
more than 0): a ball whose center is lower than this is taken. A sink whose area overlaps a floor source's is a warning
(the source's balls would be taken as soon as they are made), not an error.

**Seeing and counting them.** Sources' areas are taped green on the carpet and sinks' red, as [floor
zones](#floor-zones) are taped. The Drive tab's score overlay adds a line `made 8 · sunk 1`: the balls all sources
have made and all sinks have taken since the run started ([docs/guide/drive.md](../guide/drive.md)). The range's counts
(`get_state`'s `readouts.range`) add `made` and `sunk`, one number per source and per sink; a range with no sources
or sinks has neither. A new run (Start on the Drive tab, a scenario's next run) empties the pool, puts every count
back to 0 and fills each source again, and the same `[range] seed` makes the same balls in the same places. The Drive
tab's **Reset robot** moves only the robot: the field's balls and the counts stay. Its **Reset all** does what a new run
does to the balls and the counts, while the robot program keeps running.

### Geometry conventions

- **The goal's frame** has its origin at the center of the opening at rim height. x runs along `heading_deg` (from
  the field's +x, counterclockwise), z is up.
- **The opening** is a regular polygon (`sides`, `across_flats`; or `{ diameter = d }` for a circle approximated by a
  24-gon), turned by `rotation_deg`. Vertex k lies at `rotation_deg + k * 360 / sides` from the goal's +x, so a
  hexagon at 0 has its corners on +-x and flats facing +-y.
- **Tilt.** `tilt_deg` (0 to 180) turns the opening about the goal's y axis. The entry normal, the side a scoring
  piece comes from, goes from +z (0: the opening faces up, a piece scores going down) to -x (90: it faces back
  toward the field, a piece scores going toward +x, into the wall) to -z (180: it faces down, a piece scores going
  up). A piece crossing the other way never scores. So the 2024 SPEAKER, entered going up and into the wall through
  an opening whose front lip is 14.8 deg higher than its edge at the wall, is `heading_deg` pointing into the wall
  (180 at the blue wall) and `tilt_deg = 165.2` (180 - 14.8). With
  `heading_deg` this covers every way an opening can face, so a tilt outside 0 to 180 is refused: turn the heading.
- **The funnel.** Walls run inward from each rim side at `slope_deg` below horizontal for `depth` along the entry
  normal. The **throat** is where they end: the opening inset by `depth / tan(slope)` on each flat, or the measured
  `throat` (across flats), when you give one. Walls are 2 cm thick plates.
- **The scoring surface** is the throat for a funnelled goal and the opening for a goal with none. A ball **scores**
  when its path crosses that surface going in, inside the polygon (a ball that lands exactly on the plane or an edge
  counts). A goal with no funnel gets a thin bar outside each rim side, flush with the rim.
- **The body and plates.** `body` is the goal's housing: four side walls from the carpet to `height`. `[[goal.plate]]`
  adds any flat rectangle, in the goal's frame: at `rpy_deg = [0, 0, 0]` it stands vertical, `size` is its width
  (goal y) and height (z), its face normal is along x, and `pos` is its center. `rpy_deg` turns it (roll about x,
  then pitch about y, then yaw about z). The 2026 range has the hub's back net as a plate.
- **Exits.** `[[goal.exit]]` is where a piece the goal scored comes back out into play, in the goal's frame as a
  plate's `pos` is: `pos` (its center as it leaves), `heading_deg` (the way it leaves, about z from the goal's +x),
  `pitch_deg` (below horizontal, -90 to 90), `speed` (m/s) and `delay` (seconds from scoring to coming out). A goal's
  exits take turns, one piece each, in their order; a piece waits inside while something is in its exit's way. The
  piece's scored life keeps its points, and it comes out as a new life (origin `exit`). A goal without exits keeps
  what it scores. The 2026 hubs have four each ([The 2026 hubs](../guide/test-range.md#the-2026-hubs-shifts-and-exits)).
- **Alliance.** `alliance = "red"` or `"blue"` says whose goal it is, for the game's windows (above).
- **Floor balls** are either `grid = { corner, step, count }` (x outer, y inner) or `at = [[x, y], ...]`. Balls lying
  too close (overlapping), or off the field, are errors. A table may name a `kind`, and gives its pieces a `tip_deg` and
  `rotation_deg` ([how a piece lies](#putting-kinds-on-the-field)).
- **Starts** are `[start.<name>]` with `pose = [x, y, heading_deg]`.
- **Slot goals.** `opening = { kind = "rect", width = w, height = h }` is a rectangle: `width` along the goal's y,
  `height` along its x, centered on the goal's origin (so `rim_height` is the slot's center height). With
  `tilt_deg = 90` it stands on a wall: the goal's x is up and `heading_deg` points into the wall. `slot = { depth,
  frame }` builds it as a frame `frame` wide around the opening on the wall face, a box `depth` deep behind it and a
  back wall. A rect goal has no funnel or body; without `slot` it gets the rim bars.
- **Obstacles.** `[[obstacle]]` is a static box: `name`, `pos` (field x, y and the center's height), `size` (full
  lengths) and `rpy_deg`; or a bar, `from = [x, y, z]`, `to = [x, y, z]` and a square `width`.
- **Discs.** `[range] disc = "2013-frisbee"` (a disc preset, `scrimmage/disc/presets.toml`) in place of `ball`
  makes a disc range, with `aero = "<set>"` for its flight (default `pc-long`). Discs are free cylinders with the
  disc's inertia; in flight they get the same Hummel force and torque as `scrimmage disc run`'s flight model
  ([docs/command-line/disc.md](../command-line/disc.md)) each physics step. Floor pieces lie flat. A disc range ignores `[carpet]
  rolling_resistance` (a flat disc doesn't roll).
- **Elements** are `[[element]]` tables: see [docs/guide/terrain.md](../guide/terrain.md#field-elements-in-range-files), which has
  the `rod` kind ([Rods](#rods)). A start whose robot outline overlaps an element, or a floor ball resting inside one,
  is an error; so is a start under a rod lower than 0.5 m. The start check uses a fixed 0.9 m square for the robot,
  not your robot's own outline ([#266](https://github.com/Altainia/scrimmage/issues/266)): an intake or arm that reaches past it, into an element or onto a floor piece, isn't
  caught there (the robot is placed as the start says and the physics sorts out the overlap at the first step).

The built-in `2013` is the ULTIMATE ASCENT field's goal end:
[`scrimmage/testrange/ranges/2013.toml`](../../scrimmage/testrange/ranges/2013.toml). The blue alliance's four slot
goals (high, two middle and low, from manual section 2.2.3) on the red alliance wall, the wall itself, the blue
pyramid's four legs and base lip as obstacles, and three starts behind the auto line. Only that one goal wall is
modeled, and the goal depth (24 in) and the middle goals' and pyramid's positions are estimates; the file cites
each number. The generated field is 8.07 by 16.54 m, the 2013 carpet 8.23 by 16.46 m, so the range measures from the
goal wall: the shot's distances are the manual's. It is the range for shooting discs; to climb the pyramid, use
`2013-pyramid` ([docs/guide/climbing.md](../guide/climbing.md)), which has the pyramid's bars and no goals.

Every key is checked: unknown keys, a ball preset that doesn't exist, a throat wider than the opening, two goals
with one name and the like are errors that name the file and the table.

### Where the 2026 numbers come from

Every number in `2026.toml` cites its source on its line, or says it is our choice.

- **Manual:** the 2026 game manual for the field's size (5.2), the zones (5.3), the hub's 47 by 47 in body, 41.7 in
  hexagon and 72 in rim (5.4), the bumps and trenches (5.5, 5.6), and the FUEL count: 360 to 408 in the neutral zone
  (6.3.4).
- **Field CAD:** `FE-2026-rev-rebuilt-playing-field.step`, measured in FreeCAD. This is where the hub's position and
  rim, the funnel (walls down to 0.395 m, 60 degrees), the throat (0.593 m across the flats) and the net come from,
  and where the **FUEL layout** comes from: 456 FUEL solids as 150 mm cubes, of which 360 form an exact 12 by 30
  grid on a 6 in pitch (two blocks of 15 rows, split by the manual's 2 in divider). The CAD's frame is millimeters
  from the field center; the range file states the transform.
- **The throat gap.** Depth and slope alone give a throat of 0.604 m; the CAD's funnel base narrows the opening to
  0.593 m. The range uses the CAD's value and says so in the file.
- **The four TRENCHES** (`trench_<alliance>_<side>_riser`, `_arm` and `_tags`) are from the CAD: a 12 in riser, 47 in
  deep, against each BUMP; a 6 by 4 in arm from it to the guardrail, its underside the manual's 22.25 in up, over the
  manual's 50.34 in opening; and the AprilTag mounts on top, to the manual's 40.25 in. All are fixed: the far-side
  arms swing only off the match. The riser is one box, an estimate. No FUEL starts in a trench, nor does a start.
- **The four BUMPS** (`bump_blue_left`, `bump_blue_right`, `bump_red_left`, `bump_red_right`) are from the CAD, as in
  `2026-bump.toml` (one of them alone): see [docs/guide/terrain.md](../guide/terrain.md).
- **The two OUTPOSTS** (`outpost_blue`, `outpost_red`) are stations: 24 FUEL each (manual 6.3.4), fed one every 0.25 s
  down a 15 degree tunnel out of a notch in the alliance wall (manual 5.9.2; geometry from the CAD). The release point
  is just clear of the wall, so **the outposts have no chute** (the tunnel is behind the wall, off the field), and **the
  chute door**, which holds the staged FUEL in, is left out: a station feeds as if it were open. The feed pace and the
  spreads are estimates and the file says so. `blue_outpost` is a start below the blue opening.
- **Starts** (`blue_left`, `blue_center`, `blue_right`) are our choice, in front of the left bump, the hub and the
  right bump. `blue_center` is behind the starting line so a bumper overlaps it. `blue_left` and `blue_right` are
  0.13 m further back: the shooting autos turn there to face the hub, and from the line the robot's bumper corner hit
  the bump turning.
- **The hub's exits** are from the CAD: the four lanes of the counter inside the hub (its dividers), the slot in the
  hub's back face they leave by and the 21 degree ramp at its bottom. The release point is just outside the hub's
  back face (our choice); the outer lanes' turn (30 degrees, from the Ball Deflectors), the speed (1.9 m/s, so a FUEL
  rests where the manual's Figure 5-8 draws its lanes ending) and the 1 s trip are estimates.
- **The match** (`[game]`) is the manual's: 20 s auto, the 3 s delay, 140 s teleop, 1 point a FUEL in an active hub,
  the four ALLIANCE SHIFTS by the match timer (Table 6-2, 6-3) and the 3 s a hub keeps counting (6.5).
- **Carpet rolling resistance** is an estimate ([flight, rolling and sleeping](../guide/test-range.md#flight-rolling-and-sleeping)).

To make a range for another field, measure its CAD or its manual the same way and cite each number on its line.

## `scrimmage cad list`

`scrimmage cad list FILE` lists the pieces of a STEP file (or an STL/OBJ file or folder), so you can find the names and
places a range's CAD elements need, with no script of your own:

```
scrimmage cad list field.step --match "GE-2420*"
scrimmage cad list field.step --near 1.5,2,0.3 --within 0.5 --units mm
scrimmage cad list field.step --json > pieces.json
```

| option | meaning |
|---|---|
| `--match GLOB` | only pieces whose name or whole key (`Assembly/sub/piece`) fits the glob (`*`, `?`, `[]`; capital letters count). A glob that fits nothing exits 1 and names up to five close piece names. |
| `--near X,Y,Z --within R` | only pieces whose bounding-box center is within R meters of the point. Give both or neither. |
| `--units m\|mm\|cm\|in\|ft` | the units of the first group of numbers (default: the file's own; an STL/OBJ's is guessed from its size, and the header says `(guessed)`) |
| `--sort size\|name\|file` | the order of the lines: `size` (the default) puts the largest bounding box first, so the big structures come first and ties keep file order; `name` is alphabetical; `file` is the order the file has them |
| `--json` | the full table for scripts, one entry per piece (not grouped) |
| `--no-cache` | read the file again instead of using the read kept from an earlier run (the new read is kept) |

Each line holds a piece's name, `×N` when N pieces share the name, the center and size of its bounding box in the
file's units and then in meters, and its triangle count. On a `×N` line the center and size cover all N pieces
together; `--json` gives each piece's own place. The header counts pieces, not lines. Positions are in the file's own axes, in meters: nothing is
rotated, so a file drawn Y-up shows its height in the second number. The JSON has `file`, `units` and `pieces`, each with
`key`, `name`, `center_m`, `size_m`, `center_file`, `size_file` and `triangles`. Wrong options and unreadable files
exit 2 with `scrimmage: <message>`.

The first run on a file reads it all, which takes about 20 seconds for an 88 MB field STEP. What it read is kept in
the same cache as the mesh elements' reads (a `scrimmage-cad-shaped` folder in the system's temporary folder), keyed
by the file's contents, so later runs on the same file, with any `--match`, `--near`, `--units` or `--sort`, take
well under a second and print `Listed from the cache of an earlier read of this file` on stderr (so `--json` output
stays clean). A changed file is read again. An Inventor export folder is read every time.

## From the field's CAD to a range

FIRST gives teams the field's CAD, but the file is FIRST's, so scrimmage doesn't ship it and the built-in ranges have
no mesh elements. This is how to make a range from your own copy. The examples use the 2024 field's STEP, `FE-2024.STEP`
(88 MB); its piece names are real, and yours will match if you have the same file.

**1. List the pieces.** The first `cad list` run reads the whole file, which takes about 20 seconds. What it read is
kept, so the runs after it, as you narrow the list, take well under a second.

```bash
scrimmage cad list FE-2024.STEP --units in | head
```

The header says `5507 pieces`. The list is sorted with the biggest bounding box first, and the biggest are bolts
and rivets spread all over the field, which isn't useful. Narrow it.

**2. Find a piece with `--match` or `--near`.** If you know part of a name, match it. A STAGE is an assembly named
`GE-24200_Blue` (red is `GE-24200_Red`):

```bash
scrimmage cad list FE-2024.STEP --match "*GE-24200_Blue*" --units in
```

The 754 pieces in it include `GE-24210` (the frame, 176 604 triangles), three `GE-24205_hanging` pieces (the STAGE's
three CHAINS, 125 164 triangles each), the tag mounts `GE-24220_GE-24220 Tag14` to `Tag16`, and a lot of nuts, washers and
rivets. If you only know where a piece is, point at the place, in meters:

```bash
scrimmage cad list FE-2024.STEP --near 8.3,0.9,4.1 --within 1.5 --units in
```

That finds the pieces within 1.5 m of that point (95 of them, such as `FE-00004-04` and `FE-00012`). A `×N` after a name means N pieces share it, and the numbers on that line cover all of them.
`--json` gives each piece's own place and its full key, such as
`FE-2024/GE-24200_Blue/GE-24210/...`. A glob can match a key or a name.

**3. Find the file's axes and origin.** The numbers in the list are in the file's own axes, so look at three things.

- *Which axis is up.* Use the sizes in meters (the second group of numbers). Pieces that lie along the field, such as
  `FE-00018-03`, are 16.5 m long and 8.3 m wide but only 0.5 m in the middle number. So the middle number (y) is
  height, the file is Y-up, and the element needs `rpy_deg = [90, 0, 0]` to stand it up. The whole blue STAGE is
  2.6 x 2.0 x 3.0 m: its 2.0 m height is the middle number too. In a Z-up file the height is the third number, and you
  leave that turn out.
- *Where the origin is.* Add `--sort size` and look at the biggest structures, or take the whole file's extent from
  the pieces' centers. FE-2024.STEP runs from -11.28 to 11.28 in x and from -6.25 to 5.18 in z, and the two STAGES sit
  at x = +3.7 and x = -3.7 with z = 0. The origin is the middle of the field, between them. The field's middle is
  at x = 16.541 / 2 = 8.2705 and y = 8.211 / 2 = 4.1055, so `pos = [8.2705, 4.1055, 0]`.
- *Which way +x points.* WPILib puts the blue alliance wall at x = 0. The blue STAGE is the one near the blue wall, and the
  file has it at +x (`GE-24200_Blue` is centered at x = +3.72). So the file's +x points toward the blue wall, the opposite of
  WPILib's, and the file needs a half turn. That is a yaw of 180 degrees, after the Y-up turn:
  `rpy_deg = [90, 0, 180]`.

You can check the answer with a tag or a part you know. Blue tags 15 and 16 are on the STAGE side nearer the blue
wall, at x = 4.64, and their mounts (`GE-24220_GE-24220 Tag15`) are at x = 3.62 in the file: 8.27 - 3.62 = 4.65.

**4. Write the element.** The STAGE's frame (`GE-24210`) holds 282 pieces. Most of them are washers, bolts, nuts and
rivets, and they make up 113 000 of its 176 600 triangles. `cad list --match "*GE-24200_Blue/GE-24210/*"` shows them:
the structure is the tubes and plates `FE-01003-01`, `FE-01002-01`, `FE-01012-01`, the `FE-01020` brackets and the
`GE-24211` pieces (30 in all). The rest is hardware (`washer_flat_.625_washer_flat_.625`, the
`hex_.625_11_2.00_92620A802` bolts, `hexnut_.625_11_hexnut_.625_11`, `nut_chassis_.625_11`, `rivet_.1875_.126-.25`),
24 `Connection Plate _ TS Standard` pieces and the small `Hook_4_16` and `Hook_4_24` pieces. So `select` takes the whole frame and `exclude` leaves out everything that isn't structure:

```toml
[[element]]
name = "stage_blue_frame"
kind = "mesh"
file = "cad/FE-2024.STEP"                    # relative to the range file
select = ["*GE-24200_Blue/GE-24210/*"]       # the blue STAGE's frame (282 pieces)
exclude = [                                  # leave out its bolts, washers, nuts, rivets, plates and hooks (30 left)
  "washer*", "hex*", "*nut*", "rivet*", "Connection Plate*", "Hook*",
]
rpy_deg = [90, 0, 180]                       # Y-up file, and its +x is toward the blue wall
pos = [8.2705, 4.1055, 0]                    # the file's origin is the field's middle
```

A piece is taken when it fits a `select` glob and no `exclude` glob. `exclude` globs work as `select`'s do: on a
piece's name or its full key, case-sensitive. An `exclude` that leaves nothing is an error, and an `exclude` glob that
fits none of the selected pieces is a warning (check its spelling).

Use the full key, with the assembly's name before the piece, so the `select` can't also take the red STAGE's pieces
of the same names. (`cad list` says `×N` when pieces share a name.) The 30 pieces are 63 000
triangles. The whole STAGE is more than the limit of 200 000 triangles, so it needs to be split into several elements anyway.
The CHAINS are optional. The range's own `chain_*` chains and its `[climb]` are what a robot climbs on, so a CHAIN from
the CAD is only a rigid look-alike that overlaps them. If you want one anyway, give each its own element
(`*GE-24200_Blue/GE-24205/*`, then `GE-24205#2` and `GE-24205#3`).
Add `ground = true` only to a piece a robot drives over. [The mesh element's keys](../guide/terrain.md#field-elements-in-range-files)
are in terrain.md. The file says how big it is, so `units` is only for an STL or OBJ.

On the real file this element covers x 3.07 to 6.02 m, y 2.40 to 5.81 m and up to 1.89 m high, centered at (4.55, 4.11).
The built-in `2024` range's STAGE legs and trusses are measured on this file, placed this way: leg 1 is the 12 in post
from x 3.23 to 3.53 m, and the 3.07 is the edge of its base plate.

**5. Check it in the viewer.**

```bash
scrimmage range check my-range.toml
scrimmage range view my-range.toml
scrimmage range view my-range.toml --out top.png
```

The first build is slow because scrimmage splits each piece into convex parts. After that it's cached, and moving the
element (`pos`, `rpy_deg`) uses the cache. Splitting rounds off concave detail, so look at the shape, and compare it
with the piece in your CAD program. `range check` warns about pieces it left out because they aren't solid, and about
an element that reaches more than 0.5 m outside the field (check `pos` and `rpy_deg`). A mesh element has no mass,
so there is no density check: a wrong `scale` shows as a selection "larger than the field", or as a piece that looks
the wrong size in the viewer.

**Numbers the CAD file can't give you directly.** A goal's opening is a clear gap between pieces, not a piece. For
those, `2026.toml` measured the CAD in FreeCAD: open the STEP, select two faces or edges, and use the Measurement tool
to read the distance (the file is in millimeters, so convert). Then write the number in the range file and cite it on
its line, as in [Where the 2026 numbers come from](#where-the-2026-numbers-come-from). A gap measured in CAD is
better than one read from a drawing.
