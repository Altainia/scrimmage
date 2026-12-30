# Terrain sweep (command line)

`scrimmage terrain sweep` drives a robot straight over one field element at a range of speeds, with no robot program,
and reports the fastest speed it takes it safely: the "bump speed limit" a team puts in its auto. The app can't run a
sweep yet ([#175](https://github.com/Altainia/scrimmage/issues/175)); in the app, try a drive test over the element in the Test tab instead
([terrain](../guide/terrain.md)).

The elements, the terrain signals and the estimates are on the [terrain](../guide/terrain.md) page.

## Running a sweep

    scrimmage terrain sweep CONFIG --element NAME --speeds FROM:TO:STEP [--set JOINT=VALUE]... [--gap M] [--tilt DEG] [--out DIR]

drives the config's robot straight over one element of its range at each speed and writes `sweep.csv` and
`sweep.md` to `DIR` (default `<CONFIG's folder>/<CONFIG stem>-<element>-sweep`). No robot program runs, so no Java
and no Gradle: a sweep of seven speeds takes a few seconds.

- `CONFIG` is a robot config with a `[range]` whose range file has the element. Its `[robot_program]` is ignored.
- `--speeds 1:4:0.5` runs 1, 1.5, ... 4 m/s, both ends included.
- `--set elevator.carriage=0.9` holds that joint at 0.9 (m for a slide, rad for a hinge) for every run. Repeat it for
  more joints (`--set arm.pivot=1.2`). Joint names are the part's name and its joint's (`elevator.carriage`); an unknown
  name lists them all. Joints you don't set are left to their motors at 0 V (coasting, or braking in
  brake mode): an unheld arm sags onto its stop.
- `--gap` (default 0.05 m) and `--tilt` (default 30 deg) are the limits a run must stay within. The tilt limit is on
  `robot.tilt`, the chassis's up from vertical: pitch and roll together, so 25 deg of pitch with 20 deg of roll is
  31.6 deg and fails a 30 deg limit.

### Each run

1. The robot starts at the range's `[start.approach]` when that start faces the element; else 1.5 m (its center)
   before the element's near toe, facing along the element's x.
2. The held joints are set to their values, and the robot settles on its treads for 0.3 s.
3. It is set rolling at the speed (already at speed, so it doesn't spin its wheels up), and the **driver** keeps it
   there: every swerve azimuth held at 0 rad (straight ahead), every tread wheel servoed to `speed / r`, every
   `--set` joint held by a stiff PD. A differential drive's wheels are driven the same way. The driver replaces the
   motors on those joints, so coast and brake mode drive alike.
4. The run ends 1.5 s after the robot's CoM passes the element's far toe (so it lands and settles), or 6 s after it
   started rolling (a robot stopped against the element).

### Each row

| column | meaning |
|---|---|
| `speed` | m/s |
| `peak_gap` | `robot.ground_gap`'s peak over the run (m) |
| `air_time` | the longest time the robot touched nothing (s) |
| `landing` | how far the robot's CoM is past the crest (m, along its path) as the run's longest flight touches down; blank if it never left the ground. The crest is a bump's ridge, a two-sided ramp's or a platform's middle, a one-sided ramp's high edge. The longest flight is the jump: a hop off the toe lip or off the top of the climb lands first, nearer. |
| `peak_pitch`, `peak_roll` | the pitch and roll of largest magnitude (deg, sign kept, the Pigeon 2's convention). Climbing reads about -15, nose down off the crest positive. |
| `peak_tilt` | `robot.tilt`'s peak (deg): the chassis's up from vertical, pitch and roll together, 0 to 180 |
| `tipped`, `stranded` | `robot.tipped` and `robot.stranded` at any time in the run |
| `landed_on_balls` | a ball touched the robot from below (the contact's normal, ball to robot, within 45 deg of up) while the robot was in the air or within 0.3 s of it. A ball the bumper pushes along the carpet touches it side-on and doesn't count. |
| `crossed` | the CoM passed the element's far toe. `no` means the robot stopped against the element. |
| `pass` | crossed, never tipped or stranded, peak gap at most `--gap`, peak tilt at most `--tilt` |

The **speed limit** is the fastest speed whose row, and every slower row, passes: the speed below which every run
was safe. If the slowest speed fails there is none, even if a faster run happens to pass (a robot that bashes over a
ramp it can't crawl up).

### Example: the fast-mode robot on the 2026 BUMP

`configs/fastmode.toml`'s robot (a 0.7 m swerve chassis, 1 m elevator, an arm) with `bumper_clearance = 0.06` on
`2026-bump`, elevator down:

| speed (m/s) | peak gap (m) | air time (s) | landing (m) | peak pitch (deg) | peak roll (deg) | peak tilt (deg) | tipped | stranded | landed on balls | crossed | pass |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 0.011 | 0.051 | 0.01 | 16.7 | -0.0 | 16.7 | no | no | no | yes | yes |
| 1.5 | 0.011 | 0.025 | 0.44 | 18.3 | -0.0 | 18.3 | no | no | no | yes | yes |
| 2 | 0.034 | 0.136 | 0.58 | 22.1 | -0.3 | 22.1 | no | no | no | yes | yes |
| 2.5 | 0.078 | 0.133 | 0.79 | 21.3 | -0.0 | 21.3 | no | no | no | yes | no |
| 3 | 0.123 | 0.143 | 2.46 | -42.4 | -2.7 | 42.4 | no | no | yes | yes | no |
| 3.5 | 0.171 | 0.234 | 1.11 | 89.9 | -180.0 | 180.0 | yes | yes | yes | yes | no |
| 4 | 0.202 | 0.253 | 1.28 | -16.7 | 2.5 | 16.7 | no | no | yes | yes | no |

**speed limit over bump: 2 m/s**. With `--set elevator.carriage=0.9` the limit drops to 1 m/s: at 1.5 m/s the
top-heavy robot pitches further off the crest (44 deg), rides onto the FUEL and is stranded, and at 2 m/s it lands
on the FUEL and tips.

`2026-bump`'s FUEL lies 0.45 m past the far toe, where a robot that leaves the bump too fast lands. The run goes on
1.5 s past the toe, so every robot reaches the row; past about 2.5 m/s, what happens on the FUEL decides the row (as
on the field). To sweep the bump alone, set `floor_balls = false` in the config's `[range]`: then the same robot,
elevator down, lands without tipping up to 4 m/s and the limit is still 2 m/s (the gap limit decides it).

### In a robot program: the fast-mode sample

`configs/fastmode_bump.toml` is the same robot on `2026-bump` with `bumper_clearance = 0.08`, clearing both the
approach angle and breakover. Its sweep gives the same limits, 2 m/s elevator down and 1 m/s up (0.052 m of gap at
2.25 m/s, elevator down). The fast-mode sample's "Over the Bump" autos ([fast mode](fast-mode.md#over-the-2026-bump)) put
those in `ScrimmageConstants`, and their scenarios check them. The sample is a WPILib 2026 project, so these scenarios don't
run until PathPlannerLib has a 2027 release ([#290](https://github.com/Altainia/scrimmage/issues/290)); the sweeps above do:

```toml
  [[step.check]]
  always = { signal = "robot.ground_gap", max = 0.05 }
  [[step.check]]
  always = { signal = "robot.tipped", equals = 0 }
```

Driven by its own code (measured on WPILib 2026), the robot has
more margin than the sweep says, as the sweep's driver errs on the safe side
([below](#the-drivers-limits)): at 2 m/s it leaves the ground by 0.009 m, and told to go 2.5 m/s it slows to about 2 m/s on the climb and
peaks at 0.043 m. At 3 m/s it fails the check (0.082 m). The sweep's limit is the one to put in the auto.

## The driver's limits

The sweep's driver is ideal: each wheel holds its speed with no motor torque limit (traction limits it), as a
robot's velocity loop does within its motors' torque. A robot whose drive motors can't hold speed up the ramp is
slower there than the sweep says. So `crossed`, and a faster run that bashes over an element the robot can't
crawl up, assume drive torque up to traction: a current-limited drivetrain may stall where the sweep crosses. For
the gap and air time the sweep errs on the safe side: a robot that can't hold its speed leaves the crest slower
and jumps less than the sweep says. ([#260](https://github.com/Altainia/scrimmage/issues/260))
