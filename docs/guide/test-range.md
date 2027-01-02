# Test range: shooting at last season's field elements

The test range puts your robot on a field with **goals** (last season's hub), **balls that are real bodies**, and a
**launcher, hopper, feeder and intake** that your own robot code drives. You write the robot code once; the sim
decides where each ball goes and whether it scores. It builds on the [launcher model](../command-line/launcher.md): the wheel, the
hood and the ball's squeeze are that model, and the range adds a world around it.

> **The numbers are estimates until you measure your own balls and wheels** ([measuring.md](measuring.md)). The
> launcher model's results are labeled `UNCALIBRATED` for that reason, and so are the aiming tables made from it.
> Trust the trends (a bigger flywheel recovers faster) before the absolute numbers (7.4 m/s).

- [What you get](#what-you-get)
- [Putting a robot on the range](#putting-a-robot-on-the-range)
- [Balls in the world](#balls-in-the-world)
- [Pieces that aren't balls](#pieces-that-arent-balls)
- [The reef field](#the-reef-field)
- [The trench field](#the-trench-field)
- [The 2024 field](#the-2024-field)
- [Scenarios: signals, `by_time`, `[range]`, `robot_env`](#scenarios-signals-by_time-range-robot_env)
- [The report, the viewer and NetworkTables](#the-report-the-viewer-and-networktables)
- [Aiming tables](#aiming-tables)
- [The fast-mode sample's autos](#the-fast-mode-samples-autos)
- [What isn't modeled](#what-isnt-modeled)

Every key of the range file, `[range]` and `[shooter]` is in [the range file reference](../reference/range-file.md).

## What you get

- Goals with a real opening, tilt and funnel. A ball **scores** when its path crosses the scoring surface going
  in. The 2026 range ships with both hubs, the four bumps, the four trenches and the 360 FUEL in the neutral zone, all
  measured from the field CAD. Robots drive over the bumps and under the trenches; see
  [docs/guide/terrain.md](terrain.md) for elements and the terrain signals. A FUEL a hub scores comes back out of
  one of the hub's four exits into the neutral zone, and the game's hub shifts decide what it is worth
  ([The 2026 hubs](#the-2026-hubs-shifts-and-exits)).
  The 2024 range ships with both SPEAKERS and AMPS, scored by a NOTE from a pinch shooter
  ([The 2024 field](#the-2024-field)).
- Balls as MuJoCo bodies: they roll, bounce off the carpet, the hub and your robot, get pushed by your bumper (or
  roll through a gap in it) and fly with drag and spin lift.
- A robot with a hooded shooter, a hopper, one or more feeder stages and an intake. Your robot program drives their
  motors (PWM, CAN or fast-mode IO, exactly like any other motor) and reads their sensors, including beam breaks as
  DIO inputs.
- Scenario checks on `score`, `fired`, `held` and `on_field`, a per-ball table in the report, the balls in the
  viewer and on NetworkTables.
- An aiming-table generator, so the robot code can look the wheel speed and hood angle up by distance.

It needs a robot built from `[[part]]` entries ([docs/reference/parts.md](../reference/parts.md)): a `[range]` on an MJCF robot is an
error.

## Putting a robot on the range

1. In the Robot tab, **Add** a `launcher` part from the library and, for the ball path, `roller` parts for the hopper
   floor, feeder and intake ([the launcher part](../reference/range-file.md#the-launcher-part)).
2. In the Setup tab, pick a field under **The field** (or, in the Robot tab's Robot code panel, under **Where it
   starts**). That writes the robot's `[range]`: which range file and which start. On the 2026 field the start picker
   also has **No balls on the floor**. The other `[range]` keys, such as `preload`, are typed in the robot file
   ([`[range]`](../reference/range-file.md#range)).
3. In the Robot tab's **Shooter** section (under the inspector), pick the launcher part and press **Add a
   shooter**. That writes the robot's `[shooter]` with one stage on a roller. Then, in the same section:
   - **Balls the robot holds**: the hopper's capacity, the whole robot's (empty: the default).
   - **Stages, from the hopper to the launcher**: each stage's name, the stock roller or flywheel that carries the
     balls, and its path length. **Add stage**, **Remove** and the arrows add, remove and reorder them.
   - **Intake zone**: **Add intake zone** puts a box on a roller no stage uses, centered on it. Set its roller, the
     mount it rides on (**Rides on**), its center and size (in that mount's directions), its rate and its least
     surface speed. The 3D view draws the zone; turn on **Zone handles** there and drag the arrows to move it and
     the squares to size it. Each drag is one change, and Undo takes it back.
   - **Beam breaks**: **Add beam break** puts one at the hopper on the first DIO channel nothing else uses. Pick where
     it is (the hopper, a stage, the launcher), how far along a stage, the lane, the DIO channel and whether it is
     active low.
   - **Launcher** (click it open): where the launcher's settings come from: **In this file**, a **Setup file** (a
     [launcher setup file](../command-line/launcher.md#inputs)) or a **Bench fit**, each file picked with the Browse
     explorer. Then the **Lanes** (where each ball goes through, across the wheels; **+ Add** and **×** add and
     remove one), the **Wheels** (a **Tread** preset or **Custom** durometer and friction, the width, **One roller**,
     and **A wheel under each lane**, which keeps the wheels under the lanes; untick it to place them yourself), the
     **Hood** and the **Air**; a disc shooter has its **Layout** instead of the hood. With a setup file each setting
     shows the file's value: **Override** to change it here, **×** to go back to the file's. A Bench fit sets the
     wheels and the hood itself. While the Launcher part is open, the 3D view shows a ghost ball on each lane and a
     disc at each wheel; point at a lane's box to light its ball.

   Lengths are in the Units setting. Each change is checked as the robot file is checked when it loads, and a
   refusal shows beside the box it is about ([`[shooter]`](../reference/range-file.md#shooter) has every key).
   **Remove shooter** takes the whole section out. A
   [Bench idea part](../reference/range-file.md#bench-ideas-at-the-ends-of-the-path) can stand at either end: in its
   inspector, **Hand-off** › **Feeds the shooter's path** makes it the intake, and **Fed by the shooter's path** the
   launcher; the Shooter section's **Go to Hand-off** takes you there. The Bench tab's **Fit for a robot…** makes the
   [Bench fit](../reference/range-file.md#a-bench-fit-as-the-shooter) a shooter can shoot from, and its **Use on a
   robot…** sets the Launcher here to it.
4. Set `[model] timestep = 0.001` or less in the robot file (see [the contact model](#the-contact-model)).
5. Run it: drive it in the Drive tab (**Start**), or run a scenario in the Scenario tab (**Run**). On the 2026 field
   the Drive tab's **Practice** switch keeps balls on the floor for the intake, or hands them to the robot for
   shooting.

A complete robot file is in [the reference's example](../reference/range-file.md#a-complete-example).

## Balls in the world

Every ball is a MuJoCo free body: `ball.0`, `ball.1` and so on, one for each floor ball and one for each hopper slot
(the `capacity`). Each ball is in one **state**:

| state | meaning |
|---|---|
| `field` | in play: lying on the floor or flying |
| `robot` | held in the hopper, a stage or the launcher (parked; the path tracks it) |
| `stuck` | the launcher turned it away (`no_contact`, `no_wheel`) or jammed, or it was launched but [never got out of the robot](#launching-a-ball) |
| `scored` | went through a goal's scoring surface, going in |
| `out` | its center left the field rectangle |
| `spare` | an unused slot of the robot's |

**Parking.** Only `field` balls are in play. Every other ball is parked 20 m below the carpet, under its own x and y,
with all its collisions off, and put back there after every physics step. **A scored ball is parked and hidden**: it
isn't seen resting in the hub, but the goal's score counter has it. In a goal with exits (the 2026 hubs) it stays
parked only for the trip through the goal: then it comes back out of an exit, in play again
([The 2026 hubs](#the-2026-hubs-shifts-and-exits)).

### The contact model

The balls' bounce is set from the ball's `restitution` (the launcher presets; `scrimmage` ships 2020, 2022 and
2026 balls). A MuJoCo contact only pushes, so a spring-damper's bounce isn't its damping ratio's: the sim solves the
push-only relation of Schwager and Poeschel (Granular Matter 9, 2007, 465-469) to get the damping that gives the
requested restitution. Measured by dropping a ball from 1 m on carpet, at the 1 ms step:

| ball restitution | rebound height ratio, measured |
|---|---|
| 0.3 | 0.33 |
| 0.6 | 0.64 |
| 0.87 | 0.88 |
| 0.95 | 0.96 |

(The tests allow +-0.05 on the bounce ratio.) The same holds on the hub's plates.

**Limits, which the sim enforces with an error:**

- The timestep must be at most **1 ms** (`[model] timestep = 0.001`). A longer step lets a fast ball pass through a
  2 cm plate.
- The restitution must be at most **0.95**. A bouncier ball can't be made stable.

**What to expect.** The contact is softer than a real foam ball in the other direction: the balls sink into a plate
a little on a fast hit, about 1 cm at drop speed and, at a 1 ms step, **up to about 9 cm on a 50 m/s hit**, and a
fast hit rebounds up to about **0.07 above** the requested restitution (the ball is already a few centimeters into
the plate on the first step that sees the contact). Both are step artifacts, not part of the model. Shots at
shooter speeds (5 to 15 m/s) are well inside them.

### Flight, rolling and sleeping

- **Flight.** A ball in the air feels drag and spin lift from the `[air]` section (the same equations as the
  [launcher model](../command-line/launcher.md#what-is-modeled): drag 1/2 rho A Cd v^2, lift 1/2 rho A C_L |v|^2 with the lift
  coefficient from the spin). Backspin from the wheel gives a flatter, longer shot.
- **Rolling on carpet.** `[carpet] rolling_resistance` in the range file is the carpet's rolling-resistance
  coefficient C: a rolling ball feels a torque `C m g r` against its roll, so it slows at `C g / (1 + k)` (k is the
  ball's inertia factor) and **stops**. The default is **0.07**, an *estimate* chosen so a FUEL slows at about
  0.5 m/s^2, like a golf ball on a putting green; nobody has published a figure for an FRC ball on FRC carpet.
  **Measure yours:** roll a real ball at a known speed, time it to a stop, and C = (1 + k) v / (g t). It decides how
  far missed shots and bumped balls drift. Without it a ball rolls on for tens of seconds. The Measure tab has no test
  for it yet ([#249](https://github.com/Altainia/scrimmage/issues/249)).
- **Sleeping.** The sim turns on MuJoCo's body sleeping, so the hundreds of balls resting on the carpet cost almost nothing until something touches them. Only ball bodies may
  sleep; a sleeping ball wakes when an awake body touches it, when it is moved or when a force is applied to it. Two
  runs stay bit-identical.
- **Speed.** Measured on a development machine (yours will differ): the full 360-ball layout resting runs about
  7 times faster than real time; the fast-mode sample's "Shoot Moving" auto (all 360 balls, a swerve robot, the
  shooter and intake) runs at about 1.0 to 1.8 times real time in fast mode with lockstep. Turn `floor_balls` off
  for an auto that doesn't use them.

### Launching a ball

When the launcher model says a ball has left, the sim places it at the launcher's exit point with the launch velocity
plus the robot's own velocity at that point (and the robot's spin), and the backspin from the wheel. The exit happens
inside a physics step, so the ball is placed where it would have been at the step's start and flies on from there.

**A launcher idea's exit.** With `[shooter] launcher_part` no ball is placed: the idea's own physics moves the ball,
and it is launched in the step its center enters the idea's first outlet box. Its log then reads as a launch:
`launcher_status = "launched"`, `fired_t` that step's time, `exit_speed` its speed there (the same as
`idea_exit_speed`), `spin_rpm` its backspin (its spin about the horizontal axis across its path; none for a ball
going straight up or down), and the robot's pose and velocity. `hood_deg`, `shooter_rps` and `exit_slip` stay empty,
as the idea has no hood or launcher shaft. The `fired` count goes up, and the first hit, apex and nearest goal are
tracked from the exit. The ball keeps flying as it was, with no launch clearance: the idea's outlet is where it
already is. Only a ball the counted path handed to the idea (or one of the idea's own `preload`) launches, once per
hand-off: a ball that bounces into the idea's mouth off the field, or one that left the idea's bounds without
launching, records its exit (`idea_outlet`) and is no launch; picked up and handed off again, it launches again. A
ball through another outlet, or one that falls out of the idea elsewhere, is not a launch (the second is noted as
having left).

**Launch clearance.** The launcher's own geometry doesn't collide (unless its part has
[`collide = true`](../reference/parts.md#stock-parts-that-collide)), but the robot's frame and bumpers do, and an exit
point can sit inside them. A launched ball therefore **ignores its own robot until it is clear of it**: for at least
0.15 s (`LAUNCH_CLEAR_S` in `scrimmage/testrange/launch.py`), and then for as long as it still overlaps one of the
robot's shapes. In the first step it overlaps none, it collides with everything again. 0.15 s is about 1 m of flight
at a slow 7 m/s shot, past the frame of any robot, so only a very slow shot from inside the robot takes longer. It
still collides with the field, the hub and other balls from the start.

A ball still overlapping the robot 1 s after it was launched (`LAUNCH_CLEAR_MAX_S`), for example one too slow to get
out that dropped to the carpet under the chassis, is taken out of play as `stuck`. The report's ball table says it was
launched but never got out of the robot.

## Pieces that aren't balls

A field can hold game pieces that aren't balls: a pipe, a cone, a cube, a gear, a hatch panel, a tote. Each kind of
piece is a real rigid body in the same physics as everything else: a pipe rolls on its curved side and stands on its
end, and a rod really goes through a hollow piece's hole. A field can hold several kinds at once (2023 had cones and cubes). The pieces are named by their kind in everything a student reads ("coral
3", not an internal body name). The kinds, and where they lie, are set in the range file
([game pieces](../reference/range-file.md#game-pieces)).

**What isn't a ball stays a stand-in, except the NOTE near a robot.** Soft pieces (the 2023 cube, inflated tubes)
are rigid stand-ins of the right size and weight: they don't squash ([#278](https://github.com/Altainia/scrimmage/issues/278)). See [What isn't modeled](#what-isnt-modeled).
The 2024 NOTE is rigid too, until it comes near a robot (below).

### The soft NOTE

A piece kind with `soft = true` (the `2024-note` preset sets it) is rigid on the floor and in flight. Within 0.25 m of
a robot it turns into a soft ring of 16 segments that bends and squashes, and 0.25 s after it is that far away again
it is rigid again. It is the same piece throughout: same name, same counts, same goals. The world holds two soft rings
for each soft kind; a third NOTE that comes near while both are in use stays rigid, and the run's notes say so
([#279](https://github.com/Altainia/scrimmage/issues/279)). A NOTE in the robot, or one just shot and still clearing it, never turns soft ([#236](https://github.com/Altainia/scrimmage/issues/236)). Its stiffness and bounce are
uncalibrated estimates until measured ([measuring.md](measuring.md)), and the run's notes say that too.

**How hard it squashes.** The squash is a soft contact. At a light squeeze it is a spring of the NOTE's `stiffness`.
Past about half its thickness it starts to stiffen, and past about 60 % it stiffens sharply, as a real foam densifies,
so no load a mechanism makes squashes it flat. Between two 2 in rollers, at the preset's 2000 N/m:

| Gap (in) | Squeeze | Force (N) |
|---|---|---|
| 1.5 | 25 % | 12.7 (the calibration point: `stiffness` × 6.35 mm) |
| 1.0 | 50 % | 31.5 |
| 0.6 | 70 % | 133.5 |
| 0.4 | 80 % | 494.3 |

Where it stiffens is an estimate until someone measures a real NOTE at a deep squeeze
([measuring.md](measuring.md#note-squeeze)). In the
[note-intake example](../../examples/blocks/note-intake/README.md)'s grids, a nip near 0.3 in (an 85 % squeeze) stopped
the NOTE on a fixed front roller. The example's front roller is on a sprung
arm, which a tight nip lifts, and it passes those cases.

**What it can't do.** These are checked by the tests, at 1000, 2000 and 20000 N/m (the softest NOTE, the preset and
the stiffest):

- go through a part, even a 1/8 in or 6 mm plate. Pressed onto one by a 2 in roller at up to 200 N, held or dragged
  at 3.4 m/s, it squashes less than 21 mm (its tube's radius is 25 mm), and no part of it ends up below the plate's top.
  Slid flat into a wall at up to 8 m/s, it sinks less than 24 mm and never comes out the far side;
- pass through itself. Folded flat between two plates, its two halves overlap less than 20 mm;
- be run over by a slab 2 mm over the carpet, even while something pulls it under at 20 N. At most 2 of its 16
  segments are ever under the slab, and only for a moment.

**A part with `priority` still meets the squash.** A geom's [`priority`](../reference/parts.md#geoms) sets its friction against
the NOTE, as it does against anything. Its contact would also replace the NOTE's own softer one, so the world gives
each colliding geom of a robot body that has a priority geom its own contact with each of the soft rings' segments (a
contact *pair*), which keeps the NOTE's squash and MuJoCo's own friction rule. That is 32 pairs per such geom (2
rings of 16 segments): the note-intake example's two such bodies have 8 colliding geoms, so 256 pairs. They cost about 0.006 ms of computer time a
step, about 1 % of that example's step, with both rings parked under the floor. The field's
CHAINS are the exception: they keep their own stiff contact.

**If it blows up anyway, the run says so.** After each step, the world checks each soft ring. If any segment moves
faster than 25 m/s, or its numbers stop making sense (not finite), the ring is put back in its rest shape where it
was, and the run gets a note:

```
soft NOTE note 3 blew up at 2.13 s (a segment at 140 m/s); it was reset to its rest shape, so results near then
aren't trustworthy
```

That is a last resort, never a fix: what the NOTE did around then is not what a real one would have done. One note
covers each NOTE, with how many times it happened and the first time's when and why (`blew up 3 times (first at
2.13 s, ...)`), since a reset NOTE may be reset again a few times in a row. The note shows wherever the run's notes
do: the command line, the Test tab, a scenario's report and the MCP tools' results. The count is `soft_resets`: in a
kept run's `result.json`, in MCP `test_run`'s result and in each row of MCP `test_sweep`'s and `test_spread`'s. A
sweep's or spread's `table.csv` gets a `soft_resets` column only when a row had a reset, and the Test tab marks that
row. A scenario's report has the note but no count. It is 0 in a normal run. A run or row with
resets isn't trustworthy: change what made the NOTE blow up (usually a nip or a gap far too tight for it) and run it
again. If MuJoCo itself finds the
simulation unstable, it restarts it, and the run notes that too ("MuJoCo found the simulation unstable at 2.13 s and
restarted it").

**What it costs.** A soft NOTE at rest costs almost nothing (its ring sleeps). One the robot is pushing costs about
0.4 s of computer time per simulated second, on top of the world's own (measured on the 2024 field: about 0.36 s per
simulated second with no soft NOTE, 0.77 with one pushed, 1.13 with two). So two NOTEs pushed in front of a robot ran
a little slower than real time on the computer it was measured on, and a robot with Phoenix 6 devices (which runs in
real time) may fall behind. Why these are about twice an earlier measurement isn't known yet ([#313](https://github.com/Altainia/scrimmage/issues/313)). To keep a
NOTE rigid, set `soft = false` on its
`[piece.<name>]`.

**A limit.** A soft NOTE at the top of its stiffness range (`stiffness` about 10 times the preset's) that slides
along the carpet faster than about 7 m/s can hop a little and come back with a few percent more energy than it had
(about 7 % at 8 m/s) ([#317](https://github.com/Altainia/scrimmage/issues/317)). This comes from how the physics engine handles friction on a fast slide. A rigid
piece sliding that fast hops too.

## The 2026 hubs: shifts and exits

In the 2026 game the two hubs take turns in teleop, and a FUEL that goes into a hub comes back out into the neutral
zone. The built-in 2026 range has both.

**Which hub counts.** The range has the game's match: 20 s auto, a 3 s pause, 140 s teleop, 1 point for a FUEL in a
hub that is active. Both hubs are active in auto, in the first 10 s of teleop (the TRANSITION SHIFT) and in the last
30 s (END GAME). In the four ALLIANCE SHIFTS between, one hub is inactive at a time, and which one goes first is the
field's game data: `R` turns red's hub off in SHIFT 1 and SHIFT 3, blue's in SHIFT 2 and SHIFT 4; `B` the other way
round ([examples/robotpy_hubshift](../../examples/robotpy_hubshift/README.md) has the table). A FUEL that goes into an
inactive hub goes through as usual and comes back out, but counts for 0 points: the points list it as "1 scored in
hub_red while it was inactive: 0 points", so you can see the shots you wasted. As on the real field, a hub counts
what went in for 3 s after it turns off, after auto ends and after the match ends. With no game data, both hubs stay
active the whole match.

Where the game data comes from:

- **In the Test tab:** tick **This test is a match** in Setup's **Match** box, then pick the **Game data**: none, `R`
  or `B`. It is written to the test file as `[setup] game_data = "R"`.
- **In a scenario:** give the teleop step `game_data = "R"`, as the real field sends it at the start of teleop
  ([Match data](match.md)). Each step keeps the game data the step before left.
- **On the Drive tab** nothing scores a match (its points signals read 0); its Game data box is only what your robot
  code reads.

**The exits.** A scored FUEL goes down through the hub, as in the field's CAD, and about 1 s after it scored it comes
out of one of the four exits in the hub's back face, on the neutral-zone side: 0.81 m off the carpet, at 1.9 m/s, 21
degrees down. The two middle exits send it straight back; the two outer ones about 30 degrees out to the side. The
exits take turns, one FUEL each. A FUEL from a middle exit rolls to a stop about 3 m out, just short of the center
line; one from an outer exit about 2.6 m out and 1.9 m to the side. If something is in the way of an exit (another
FUEL, or a robot backed up against the hub), the FUEL waits inside until it is clear. Its trip through the hub is a
new life in the ball table: one row for the shot that scored, one more for the FUEL that came out (origin `exit`).
Every number cites its source in `2026.toml`; the exits' speed, delay and outer angle are estimates.

## The reef field

The built-in `reef` field is a test field to try a grabber on, not the whole 2025 reef: one pipe, its three branches
`branch_l2`, `branch_l3` and `branch_l4` at the manual's heights and angles (the two lower ones rise at 35 degrees
toward the robot; L4 is vertical), a coral on the carpet in front of the robot, and a coral station.

- Starts: `facing_coral` (2.0, 4.0 m facing +x, the coral lying in line 0.63 m ahead) and `at_coral_station` (against
  the coral station's chute).
- The heights and angles, and the pipe's size, are from the 2025 manual (section 5.3); the branches' lengths and the
  pipe's height are estimates from its figures, and the file says so. The post is drawn square and the bends aren't
  built.
- The worked example is [`examples/blocks/reef`](../../examples/blocks/reef/README.md); the walk-through is
  [Test a grabber on a coral](../getting-started/test-a-mechanism.md#6-test-a-grabber-on-a-coral).

## The trench field

The built-in `2026-trench` field is one 2026 REBUILT TRENCH, to find out whether a robot fits under it: does it clear
the arm with its elevator down and its arm stowed, and by how much? It has no hub, bump or FUEL around it.

- **The elements.** `trench_riser`, the side structure up to the arm, on the opening's +y side; `trench_arm`, a
  6 by 4 in tube from the riser over the 50.34 in opening to the guardrail (y = 0), its underside 22.25 in above the
  carpet; and `trench_tags`, the AprilTag mounts on top. There is no post on the guardrail's side. It is the `2026`
  range's TRENCH beside the blue hub's BUMP against that guardrail, in the same place.
- **The start.** `[start.approach]` faces the opening (heading 0 drives through it along +x), centered on it, 1.5 m
  before the riser's near face.
- **The numbers.** The 22.25 in clearance, the 50.34 in opening and the TRENCH's 47.0 in depth and 40.25 in height are
  the 2026 manual's (section 5.6); the shape and the other sizes are measured from the official field CAD. The arm is
  fixed: the far-side TRENCHES' arms swing only off the match, and are latched down during one.
- **Your robot must collide to hit it.** A stock elevator or arm passes through the arm unless its part has
  [`collide = true`](../reference/parts.md#stock-parts-that-collide). The Test tab's
  [*robot clears*](test-tab.md#clearance-to-a-field-element) check measures how close the robot comes.
- The worked example is [`examples/blocks/trench`](../../examples/blocks/trench/README.md): a stand-in robot with an
  elevator and an arm that clears the arm by 2.9 in stowed, and hits it with the arm raised.

## The 2024 field

The built-in `2024` field is the FRC 2024 CRESCENDO field, written from the game manual, the field drawings, the WPILib 2024 AprilTag layout and Team 6328's field constants
([`scrimmage/testrange/ranges/2024.toml`](../../scrimmage/testrange/ranges/2024.toml); every number cites its source on
its line, or says it is an estimate or our choice).

- **The field** is 2024's own, 16.541 by 8.211 m, so WPILib coordinates and AprilTag positions agree with it.
- **The piece** is `note`, the `2024-note` preset: rigid on the floor and in flight, and a soft ring that bends and
  squashes within 0.25 m of a robot ([Soft pieces](../reference/range-file.md#soft-pieces)). Its stiffness and bounce are uncalibrated
  estimates. The 11 staged NOTES lie on their marks (`floor_balls = false` leaves them out), and the two SOURCES (`source_blue`,
  `source_red`) feed NOTES down their chutes.
- **The goals** count NOTES. `speaker_blue` and `speaker_red` are the SPEAKER openings, entered going up under the
  hood; the hood and the wall under the opening are `[[obstacle]]` boxes (`speaker_blue_hood`, `speaker_blue_wall`),
  not plates of the goal, so a NOTE's corners can't pass through the hood on the way in. `amp_blue` and `amp_red` are
  the AMP pockets, entered sideways.
- **The elements.** The SUBWOOFERS (a box under each SPEAKER and its two angled sides), the SOURCE walls, and the
  STAGES: a 6-sided core (three boxes turned 60 degrees apart, a tag on each face), three legs, the trusses from the legs' tops to the core, and three CHAINS. The legs and trusses
  are measured on FIRST's field CAD (below): each leg is an upright 12 in post. The CHAINS are `kind = "chain"`
  ([docs/guide/terrain.md](terrain.md#chains)): they hang from 1.18 m, 2.42 m apart, down to 28.25 in, and sag and swing
  under a robot. `[climb]` is `rule = "off-carpet"`: a robot touching a CHAIN and not the carpet scores ONSTAGE, and
  each robot beyond the first on the same CHAIN scores HARMONY ([docs/guide/climbing.md](climbing.md#onstage-and-harmony)).
  A hook stays at the link where it catches: robots don't slide along a CHAIN ([#252](https://github.com/Altainia/scrimmage/issues/252)). The TRAP and the
  MICROPHONES aren't modeled ([#275](https://github.com/Altainia/scrimmage/issues/275)).
- **The AprilTags.** The range has WPILib's 2024 layout (`apriltags = "2024-crescendo"`): 16 tags, drawn on the
  walls and the STAGES with their real tag36h11 patterns, and seen by a [camera sensor](sensors.md#a-camera).
  `range check` lists them. They add no contacts and change no other number. The worked camera example is
  [`examples/blocks/camera`](../../examples/blocks/camera/README.md). A range of your own can name a layout file in
  WPILib 2026's form or WPILib 2027's (from the field's center); scrimmage tells them apart by their keys
  ([AprilTags](../reference/range-file.md#apriltags)).
- **The zones** `blue_start`, `blue_wing`, `red_start` and `red_wing` are drawn as tape.
- **The starts.** `blue_subwoofer` (against the blue SUBWOOFER, facing the SPEAKER), `blue_amp` (1 m back from the
  blue AMP, facing it), `blue_amp_side`, `blue_source_side`, `blue_wing_note`, `at_blue_source` and
  `blue_chain_center` (0.31 m in front of `chain_blue_center`'s low point, facing it: the chain-climb example's).
- **The game.** The range has a `[game]` (see [the game](../reference/range-file.md#the-game-points-the-match-and-its-rules)): a match of 15 s
  auto, a 3 s pause and 135 s teleop. The robot is blue, since the starts are blue. A NOTE in the blue SPEAKER is
  worth 5 points in auto and 2 in teleop, in the blue AMP 2 and 1. A NOTE in a red goal would score for red, so it
  counts as a goal piece for 0 points. LEAVE is 2 points for a robot that starts in `blue_start` and is out of it when
  auto ends. ONSTAGE is 3 points and HARMONY 2 for each other robot on the CHAIN (from `[climb]`). The rules are one NOTE held,
  12 in of reach past the frame and 48 in of height. Each number cites its source on its line.
- **What isn't there** ([#275](https://github.com/Altainia/scrimmage/issues/275)). The rest of the AMP and the SPEAKER's inside (a NOTE counts when it crosses the
  opening; where it goes after isn't modeled). The game's scoring also leaves out:
  - AMPLIFICATION;
  - Coopertition;
  - MELODY and ENSEMBLE;
  - the SPOTLIT and TRAP points;
  - fouls;
  - a piece released before the buzzer that lands after it: FRC counts it, but here it scores no points (the robot
    is disabled at the match's end, and the pieces settle after it) ([#276](https://github.com/Altainia/scrimmage/issues/276)).
- The chain-climb example is [`examples/blocks/chain-climb`](../../examples/blocks/chain-climb/README.md): a stand-in
  robot climbs `chain_blue_center` to ONSTAGE, and in a match with a partner hanging on the same CHAIN scores HARMONY
  too.
- The match example is [`examples/blocks/match`](../../examples/blocks/match/README.md): the same robot plays a whole
  match in the Test tab, shoots a NOTE and leaves the starting zone in auto, and expects 7 points.
- The worked example is [`examples/blocks/speaker`](../../examples/blocks/speaker/README.md): a stand-in robot with a
  pinch shooter scores a NOTE in the blue SPEAKER from the SUBWOOFER, with a shot an aiming table finds there.

## Scenarios: signals, `by_time`, `[range]`, `robot_env`

On a range, scenario checks (`at_end`, `always`, `by_time`, ...) can read these signals:

| signal | meaning |
|---|---|
| `score` | balls scored, all goals |
| `score.<goal>` | balls scored in one goal (a name from the range file; an unknown name lists the goals) |
| `fired` | balls the launcher has launched |
| `held` | balls in the robot |
| `on_field` | balls in play |
| `points`, `points.auto`, `points.teleop`, `points.endgame` | the points so far at the check's time (the total, or one phase), on a range with a `[game]`; without one they are an error that says the range needs a `[game]` table |

The points use the scenario's steps as the match's phases. A piece scored during a step in mode `auto` is an auto piece,
in `teleop` a teleop piece, and in a `disabled` step the pause (it scores nothing, unless the game counts it as auto: 2026's
does for its first 3 s); a `test` step is none of them. The 2026 hub shifts count teleop's time from the start of the
first `teleop` step, with each step's game data ([The 2026 hubs](#the-2026-hubs-shifts-and-exits)). The
steps can repeat. LEAVE scores if the robot's center is inside the `leave` zone when the scenario starts and outside it
when the last `auto` step ends: with auto steps on both sides of a teleop step, `points.auto` drops LEAVE again
while the later auto step runs, and it comes back when that step ends. The endgame is the climb level the robot holds when the scenario ends, so
`points.endgame` is 0 until the last step's end. The range's phase lengths aren't used: an auto step longer than the
game's auto still counts its pieces as auto. When the range has a `[game]`, the report's Score section also lists the
points, and `report.json` has a `points` key with the same numbers the Test tab keeps.

Without a `[range]` on the config these signals are an error that says so.

**`by_time`** is a check that a condition holds by some time rather than at the end of the step:

```toml
[[step.check]]
by_time = { signal = "score.hub_blue", min = 8, t = 15 }    # 8 scored by 15 s into the step
```

It takes the keys of `at_end` (`signal` and `min`, `max`, `equals` or `approx` with `tol`) plus `t`, seconds into the
step. It passes at the first tick the condition is met up to `t`; otherwise it fails with the value at `t`. `t` can't
be beyond the step.

**A scenario's `[range]`** overlays the config's, with the keys `file`, `start`, `preload` and `floor_balls`, and
the tables `[[range.source]]` and `[[range.sink]]` (a scenario's take the place of the config's and are added to the
range file's, as a config's are). A scenario's `file` that isn't a built-in range's name is **relative to the scenario
file**. A scenario's `start`
replaces the config's `start` or `[robot] start_pose` for that run. A bad `start` or a `preload` the robot can't hold
is an error before the run starts. A scenario with a `[range]` needs a config with one. A scenario can't set `ball`,
`station` or `seed`: those are the Test tab's settings, and robot code can't drive a station ([#269](https://github.com/Altainia/scrimmage/issues/269)).

**`robot_env`** sets environment variables for the robot program for that run:

```toml
config = "../configs/fastmode_range.toml"
robot_env = { SCRIMMAGE_AUTO = "Shoot Left" }

[range]
start = "blue_left"
preload = 8
```

The robot program reads them the usual way (`System.getenv`); the fast-mode sample picks its auto this way. A
`robot_env` needs a `[robot_program]` in the config to give it to, and it can't be used with a session that attached
to an already-running robot: in both cases the scenario is an error rather than silently running the wrong auto.

## The report, the viewer and NetworkTables

When the world has a range, the run's `report.json` and `report.md` add:

- `## Score`: per goal, balls scored, fired, held and on the field;
- `## Balls`: **a table of the balls that took part**: one row each for the balls fired, collected, scored, stuck,
  out, taken by a sink, or moved more than a ball radius from where they started. A ball a source made counts from
  where it was made, so one that nothing has moved yet isn't listed; one made again has a row for each time it
  took part. The Test tab's runs list the same balls. For
  each: when it was fired, the robot's pose and speed, the hood angle, wheel speed, exit speed, spin and the wheel's
  slip at the exit, its outcome, and where it ended up (the goal and time it scored in, the point it came to rest or
  left the field, or the launcher's status), and what it touched first. The balls that never took part are **counted**
  under the table (untouched floor balls, unused spare slots), not listed: 360 untouched rows would bury the ones that
  matter.

A run with no range has none of these.

In the viewer (the live and drive views), the balls in play are drawn and the hub is part of the field; a score
overlay shows each goal's score and `fired` / `held`. Scored and held balls aren't drawn (a FUEL on its way through a
2026 hub isn't, until it comes out of an exit).

**NetworkTables.** When `pyntcore` is available, the balls in play are published as a `Pose3d[]` on
`/MuJoCo/Balls` (for AdvantageScope's 3D field).

## Aiming tables

An aiming table gives the wheel speed and hood angle (or a piece shooter's tilt) that put a ball through a goal from
each distance, so your robot code can look them up. It is made by `scrimmage launcher aim`, on the command line only
([#174](https://github.com/Altainia/scrimmage/issues/174)): see [aiming tables](../command-line/aiming-tables.md). Like the launcher model it is marked
`UNCALIBRATED`. Robot code should **hold fire beyond the table's reach** rather than clamp to its last row.

## The fast-mode sample's autos

[`examples/java_fastmode`](../../examples/java_fastmode) has a shooter, a generated `AimTable.java` and autos picked
by `SCRIMMAGE_AUTO`; they run on `configs/fastmode_range.toml` (fast mode) and `configs/fastmode_range_phoenix.toml`
(Phoenix mode). See [Shooting on the test range](../command-line/fast-mode.md#shooting-on-the-test-range). The scenario files
`scenarios/fastmode_shoot_*.toml` are working examples of `robot_env`, `[range]`, `by_time` and the report. The sample
uses PathPlanner, which has no WPILib 2027 release, so it is still a 2026 project and doesn't run ([#290](https://github.com/Altainia/scrimmage/issues/290); see
[Java robots set up by hand](../command-line/java.md)). An aiming table on its configs needs no robot
program and works. For a range robot that runs today, use `configs/range_practice.toml`
([Endless balls](../reference/range-file.md#endless-balls-sources-and-sinks)).

## What isn't modeled

- **Inside the hub.** A FUEL's trip through the hub is a wait, not physics: the hub's body is solid, the FUEL inside
  isn't drawn, and the exits take turns rather than sharing the FUEL at random or jamming when many go in at once.
  The hub's lights (active, the 3 s warning) aren't shown.
- **Restocking over a match** ([#268](https://github.com/Altainia/scrimmage/issues/268)). A station feeds the balls it started with (its `stock`, or at most 50) and
  then stops. A human player who gets balls back from the field and feeds them again isn't modeled. For practice, a [source](../reference/range-file.md#endless-balls-sources-and-sinks) keeps balls coming without end, but it puts
  them in its area or the robot at once, not through a station as a human player would.
- **Feeder loads on motors** ([#267](https://github.com/Altainia/scrimmage/issues/267)). The rollers turn as if the balls weren't there.
- **Ball-to-ball compression** ([#263](https://github.com/Altainia/scrimmage/issues/263)). Balls are rigid spheres with a soft contact; a ball does not squash in the
  hopper.
- **Squishy pieces** ([#278](https://github.com/Altainia/scrimmage/issues/278)). Only a ring can be soft (`soft = true`, the 2024 NOTE), and only near a robot: in flight and
  on the floor it is rigid. The 2023 cube and other soft pieces (inflated tubes, foam) are rigid stand-ins of the right
  size and weight: they don't squash or grip back. A soft NOTE's squash is a soft contact, good for where it goes, not
  for the forces on it ([Soft pieces](../reference/range-file.md#soft-pieces)).
- **Sliding along a chain** ([#252](https://github.com/Altainia/scrimmage/issues/252)). A hook on a `kind = "chain"` stays at the link where it caught, so two robots
  on 2024's CHAIN don't slide together at its low point ([docs/guide/climbing.md](climbing.md#known-limits)). Rope
  (2017) isn't modeled ([#257](https://github.com/Altainia/scrimmage/issues/257)).
- **Shooting pieces that aren't balls** ([#277](https://github.com/Altainia/scrimmage/issues/277)). The `[shooter]` shoots balls, discs and flat rigid pieces (a pinch shooter,
  the 2024 NOTE). A coral, a cone or a tote moves only by contact with the mechanism you test.
- **Calibration.** Nothing here is calibrated: the ball's stiffness, the wheel's friction, a piece's surface and a pad's grip, and the carpet's rolling
  resistance are estimates until you measure your own. See [measuring.md](measuring.md) for the ball, the wheel, a
  piece's surface and a pad (the carpet's rolling resistance has no test there: [#249](https://github.com/Altainia/scrimmage/issues/249)).
