# REV robots (SPARK MAX and SPARK Flex)

Scrimmage runs Java and RobotPy robot programs that use REV SPARK MAX and SPARK Flex controllers (NEO, NEO 550,
NEO Vortex) with no changes to your robot code. Closed-loop control (position and velocity PID), the built-in
encoder, the absolute encoder on the data port, limit switches and followers all work. You tell Scrimmage which
SPARK moves which joint, and it does the rest.

Contents: [Setup](#setup), [RobotPy](#robotpy), [REVLib 2027](#revlib-2027), [How it works](#how-it-works), [Binding SPARKs](#binding-sparks),
[Table keys](#table-keys), [Followers](#followers), [The MAXSwerve part](#the-maxswerve-part),
[REV compared with CTRE](#rev-compared-with-ctre), [Errors and warnings](#errors-and-warnings),
[Limitations](#limitations).

## Setup

These steps are for Java robots; RobotPy robots are set up as in [RobotPy](#robotpy).

1. Your robot project needs REVLib **2027.0.0-beta-1 or later** (`vendordeps/REVLib.json`, REVLib 2027's first
   beta, for WPILib 2027.1-1): in WPILib VS Code, Manage Vendor Libraries, Check for Updates, or REV's
   `https://software-metadata.revrobotics.com/REVLib-2027.json`. Robot code written for REVLib 2026 needs porting to
   REVLib 2027 first, as on a real robot (see [REVLib 2027](#revlib-2027)).
2. In the Robot tab's **Robot code** panel ([the robot code panel](assembler.md#the-robot-code-panel)), **Browse…**
   to your project and press **Use this folder**. It writes the `[robot_program]` section.
3. Under **Ready to start?**, press **Build it** if Scrimmage's Java helper (the agent) is missing or too old, and
   **Build now** to build your project.

Try it first on the bundled example: open `scenarios/maxswerve_drive.toml` with **Open ▾ › Browse…** and press
**Run** in the Scenario tab (see [the example](#the-maxswerve-part)).

## RobotPy

RobotPy robots that use `robotpy-rev` work too, through Scrimmage's RobotPy lockstep extension
(`scrimmage-lockstep`, the `./lockstep` folder), which carries Scrimmage's REV helper for RobotPy.

**Setup.**

1. Your robot needs robotpy-rev **2027.0.0b1** (REVLib 2027's first beta, for RobotPy 2027.1.0b1). The Windows
   installer's **Robot code** part brings it; from source, install Scrimmage with its `robotpy` extra
   (`pip install -e ".[robotpy]"`). Robot code written for robotpy-rev 2026 needs porting to REVLib 2027 first, as on
   a real robot (see [REVLib 2027](#revlib-2027)).
2. In the Robot tab's **Robot code** panel, **Browse…** to your project and press **Use this folder**. The command it
   writes carries `--scrimmage-lockstep`, which loads the REV helper.
3. Under **Ready to start?**, press **Install it** if the add-on (the lockstep extension) is missing or too old.
   Install it again after updating Scrimmage. On macOS and Windows on ARM it installs the REV helper only, without
   lockstep, so the robot runs in real time there ([#206](https://github.com/Altainia/scrimmage/issues/206)). A robot with valves on a REV Pneumatic Hub needs it too
   (see [pneumatics.md](pneumatics.md#robot-code)).

A `[robot_program] command` written by hand needs `--scrimmage-lockstep` too:
`command = ["{python}", "-m", "robotpy", "sim", "--nogui", "--ws-client", "--scrimmage-lockstep"]`. Without it the
REV helper isn't loaded: the run warns that the SPARKs aren't being driven and tells you to add it.

The robot console then shows `scrimmage rev helper: loaded (python 0.12.0)`, with your extension's version. Bindings, parts and checks are the same
as for Java; everything else on this page applies.

**Create SPARKs in your robot's `__init__` or in constructors** (your subsystems, `RobotContainer`), as RobotPy's
examples do, not at module level in `robot.py` or a file it imports. The extension loads after `robot.py` is
imported, so a SPARK made at import time is only picked up if something later builds a `SparkMaxSim` /
`SparkFlexSim` for it; otherwise the run warns "... the robot program created SPARK MAX 3 before Scrimmage's REV
helper loaded (for example at import time of robot.py): create SPARKs in the robot's __init__ or a subsystem constructor".

**Your own simulation code.** If your robot calls `SparkMaxSim.iterate` or `SparkFlexSim.iterate` itself (for
example in `simulation_periodic`), those calls are ignored while Scrimmage drives the SPARKs, and counted in a
console line, `scrimmage rev helper: ignored N robot-side sim writes (...)`, naming the first caller. Your code needs
no changes; it just has no effect under scrimmage.

**Runs repeat**, as for Java (see [How it works](#how-it-works)), on Linux and Windows x64 alike: REVLib 2027 draws
its sensor noise from a seed (a fixed default, which Scrimmage sets to its own), not from the computer's random numbers.

**Example.** `examples/robotpy_maxswerve` is robotpy-rev's MAXSwerve example (a RobotPy port of REV's template, for
REVLib 2027.0.0-beta-1), copied unmodified, with its license files. `configs/maxswerve_py.toml` maps it onto the
same stock parts as the Java example, and `scenarios/maxswerve_py_auto.toml` runs its autonomous routine (open it
and press **Run** in the Scenario tab).

The robot follows the whole S-curve and stops about 3.26 m ahead: it lags the trajectory, so it is still moving when
the trajectory ends at 3 m. That is what the code does; its own odometry agrees with the simulated position to
within 4 cm. Its gyro is Systemcore's onboard IMU: `ids = { gyro = { onboard = true } }`.

## REVLib 2027

REVLib 2027 changes more than names, in Java and RobotPy alike, and Scrimmage simulates REVLib 2027 as REV does:

- A SPARK takes its CAN port too: `new SparkMax(CANPort.CAN_S0, 1, MotorType.kBrushless)` in Java,
  `rev.SparkMax(wpilib.CANPort.CAN_S0, 1, rev.SparkLowLevel.MotorType.BRUSHLESS)` in RobotPy, whose API is snake_case
  (`set_throttle`, `get_encoder`, `RESET_SAFE_PARAMETERS`).
- Readings are signals: `spark.getEncoder().getPosition().get()` (RobotPy:
  `spark.get_encoder().get_position().get()`).
- There are no conversion factors: the built-in encoder reads motor rotations and rpm, and the absolute encoder
  rotations (0 to 1) and rpm. Convert in your code, and scale PID gains to those units.
- REV's firmware runs in the simulation: control modes, closed loops, limits, current limiting and followers are
  REV's, on the simulated clock, 1 ms at a time. Scrimmage gives each SPARK its motor's real speed and position from
  the physics, and the SPARK's current is REV's, from its own motor model.
- A simulated SPARK reads 0 for about the first 0.1 s, until its first status frames arrive, as a real one does.
- A follower's applied output (`getAppliedOutput()`) reports its leader's output, before the follow inversion, and
  its built-in encoder counts in its own frame, which `follow(leader, true)` turns round.

## How it works

Scrimmage's REV helper (in the Java agent, or in the RobotPy lockstep extension) notices each SPARK your robot
program creates and, every robot loop, gives REV's own simulated SPARK (`SparkSim.iterate`) the motor's speed and
position from Scrimmage's physics, with its battery voltage. REV's firmware simulation, running on the simulated
clock, does the control modes, closed loops, filtering, limits and current: exactly what it does in REV's own
simulation. The joint's physics (MuJoCo) takes the SPARK's output as motor voltage. Your robot code isn't changed.

Because REV's simulation steps with the simulated clock, REV robots run in lockstep at any `--speed`. At
`--speed max` nothing paces them to the wall clock: they run as fast as your computer steps them. REVLib 2027's
simulation steps every SPARK 1 ms at a time, which is heavy work: a desktop runs the test robots faster than real time
on its fast cores, but on a slow or busy core the same run can take twice its simulated time. Lockstep runs are also
repeatable: the same config gives the same log, to the last digit (robot code that reads the wall clock can still
vary, see [Lockstep](../command-line/lockstep.md)). REVLib 2027's sensor noise is off unless the robot turns it on
(REVLib turns it on only with its simulation GUI, which Scrimmage doesn't run); Scrimmage seeds it
(`REVSim.noise().setSeed`) for a robot that does. One exception: a SPARK the robot creates mid-run (in `teleopStart`,
say) can differ in the last digits from run to run on a busy computer (see
[Limitations](#limitations)).

If your own code calls `SparkSim.iterate` (for example in `simulationPeriodic`), those calls are ignored while
Scrimmage drives the SPARKs, and counted in a console line naming the first caller (Java: the agent's summary line,
the same as CTRE's sim setters); the ignored call returns 0 V. Your code needs no changes; it just has no effect under
scrimmage.

## Binding SPARKs

Parts take the short forms in an `ids` table (see [Device IDs](../reference/parts.md#device-ids)):

| Form | Slot kind | Becomes |
|---|---|---|
| `"SparkMax:3"` | motor | `[[motor]] rev = "SparkMax:3"` |
| `"SparkFlex:3"` | motor | `[[motor]] rev = "SparkFlex:3"` |
| `"SparkMaxAbs:3"` | encoder | `[[encoder]] rev = "SparkMaxAbs:3"`: the absolute encoder on that SPARK MAX's data port |
| `"SparkFlexAbs:3"` | encoder | `[[encoder]] rev = "SparkFlexAbs:3"` |

The number is the SPARK's CAN ID (0 to 62). When SPARKs on different CAN buses share an ID, add the bus, a WPILib 2027
`CANPort` name (`CAN_S0` to `CAN_S4`, `CAN_D0` to `CAN_D19`): `"SparkMax:3@CAN_S2"`, `"SparkMaxAbs:3@CAN_S2"` (see
[Several CAN buses](../reference/robot-config.md#several-can-buses)). The kind must match your robot
code: `SparkMax` for a `SparkMax` object, `SparkFlex` for a `SparkFlex`. A hand-written robot (no `[[part]]`) uses the
same value in a binding:

```toml
[[motor]]
joint = "arm"
rev = "SparkMax:3"
motor = "NEO"
gear_ratio = 60

[[encoder]]
joint = "arm"
rev = "SparkMaxAbs:3"      # the absolute encoder on SPARK 3
```

The motor defaults to a NEO for a SPARK MAX and a NEO Vortex for a SPARK Flex. A NEO 550 needs
`motor = "NEO550"` (a part's `drive_motor` and `steer_motor` parameters do this for you).

## Table keys

When a slot needs more than the ID, give a table: `{ rev = "SparkMax:3", neutral = "brake", invert = false }`.

| Key | Meaning |
|---|---|
| `rev` | The short form above. |
| `neutral` | `"brake"` (default, REV's factory idle mode) or `"coast"`. Scrimmage can't read it from your code ([#208](https://github.com/Altainia/scrimmage/issues/208)), so set it to what your code configures: the Robot tab's inspector has it as **When stopped**. |
| `invert` | The motor is mechanically reversed against its joint (the inspector's **Invert (turn the other way)**). Not the same as the SPARK's inverted setting, which REV's code handles itself. |
| `limits` | `true` drives the SPARK's limit switch inputs from the joint's range (the joint needs a `range`). The forward limit is pressed at the upper end of the joint's range and the reverse limit at the lower end, regardless of whether the SPARK is inverted. |
| `offset` | Absolute encoders only: where the magnet sits, in rotations, added to the joint's position. Use it when the encoder was zeroed in a different orientation from the one the mechanism is mounted in. REVLib's own inversion and zero offset are applied on top of it. |

The `maxswerve` part's encoder slot is inverted to match REV's MAXSwerve template, which inverts the
through-bore encoder in its SPARK configuration. `configs/maxswerve.toml` shows `offset` in use.

## Followers

Followers are configured in your robot code, as on a real robot (`follow(leader)`). A follower copies its leader's
motor output (negated if the follower is configured inverted), and finds its leader on its own CAN bus. Bind each
follower as its own motor on the same joint and gearbox, so it also adds its torque and current:

```toml
ids = { lift = ["SparkMax:3", "SparkMax:4"] }    # a slot with two motors takes a list, one ID each
```

(One binding with `count = 2` also still works: the SPARK is sent one motor's current, the total divided by the
count, which is what its smart current limit sees; logs show the total.) What a follower reads: see
[REVLib 2027](#revlib-2027).

## The MAXSwerve part

`swerve/MAXSwerve` is REV's MAXSwerve module: a 3 in wheel, NEO drive motor and NEO 550 steer motor. The `ratio`
parameter picks the pinion: `12T` = 5.50, `13T` = 5.08, `14T` = 4.71 (the default, and what REV's template
uses). The steer ratio is 9424/203. Its slots are `drive`, `steer` (both motor) and `encoder` (the steer SPARK's
absolute encoder). The Robot tab's parts library lists its parameters and slots.

To start a robot with four MAXSwerve modules, choose **Open ▾ › New robot…** and, under **Start from**, pick
**Swerve drive with REV motors**. The new file has the CAN IDs of REV's MAXSwerve Java template (drive 11/13/15/17, steer 10/12/14/16), the
onboard IMU, and the encoder offsets for modules calibrated as in REV's template.

**Example.** `examples/java_maxswerve` is REV's own MAXSwerve Java template, from the 2027 branch of
[MAXSwerve-Java-Template](https://github.com/REVrobotics/MAXSwerve-Java-Template/tree/2027) (BSD-3-Clause, its
`LICENSE.txt` is included). REV wrote it for the 2027 alphas; it is here with only the changes the betas need:
WPILib 2027.1-1's `build.gradle`, the beta REVLib and commands vendordeps, and the code moved off what the beta
removed (`org.wpilib.math.util.Units`, `NiDsXboxController`, the `xxxInit` hooks, now `xxxStart`).
`configs/maxswerve.toml` lists the changes and maps it onto stock parts. Its gyro is Systemcore's onboard IMU:
`ids = { gyro = { onboard = true } }`.

The 2027 template has no autonomous routine (auto stops the robot), so `scenarios/maxswerve_drive.toml` drives it
from its Xbox controller: the left stick halfway forward for 2 s, then let go. Open it and press **Run** in the
Scenario tab.

The robot drives about 3.7 m and stops. It averages about 1.9 m/s rather than the 2.4 m/s asked for, and its drive
wheels chatter: the template keeps its drive P of 0.04, which REVLib 2027 applies per motor rpm rather than per m/s,
about 1180 times stiffer (REV's changelog says drive P may need retuning). That is the template's own behavior: with
P scaled back to 0.04 / 1181 it drives smoothly, at 1.97 m/s.

## REV compared with CTRE

| | REV (SPARK) | CTRE (Phoenix 6) |
|---|---|---|
| Speed | Lockstep at any `--speed`; at `--speed max`, as fast as the computer steps REV's simulation | Real time only, not lockstep: Phoenix's simulation runs on the wall clock (CTRE confirmed that Phoenix simulation supports only real time) |
| Controller logic | REV's own simulated controller (`SparkSim`), driven by the agent | Phoenix's own simulation, driven through its sim state |
| Repeatable | Yes: REV's simulation follows the simulated clock and its sensor noise is seeded, so the same config gives the same log (a SPARK created mid-run can differ in the last digits; see [Limitations](#limitations)) | No: Phoenix 6 follows the wall clock, so results are close from run to run but not identical |
| Robot code changes | None | None |

A robot with both kinds of device runs in real time, not lockstep (the notice names the Phoenix devices only).

## Errors and warnings

- **REVLib missing or too old.** The run report's "REV simulation available" check fails, and an error notice
  names REVLib 2027.0.0-beta-1 or later (`vendordeps/REVLib.json`). Update the vendordep and rebuild.
- **Bound but never created.** The config binds `SparkMax:5`, but the robot program never creates it. A warning
  lists the SPARKs the robot does have, and gives a hint if the ID exists as the other kind. That joint gets no
  torque.
- **Created but never bound.** The robot program creates a SPARK nothing in the config binds. You get a warning
  naming it; it still runs in REV's simulation, with no physics behind it.
- **Agent not driving the SPARKs.** If the robot program creates bound SPARKs but the Scrimmage agent makes no
  helper for any SPARK (it isn't loaded, for example `./gradlew run` without Scrimmage's init script; it
  was disabled with `-Dscrimmage.agent.disable`; or it is too old), the warning about those SPARKs says so instead
  of pointing at the CAN IDs. Press **Build it** in the Robot code panel, and run the robot program through Scrimmage
  (or, by hand, its Gradle init script: `scrimmage java path`).
- **RobotPy: REV helper not loaded or too old.** A RobotPy robot run without `--scrimmage-lockstep` gets the "isn't
  driving the robot's REV SPARKs" warning with the fix: add `--scrimmage-lockstep` to `[robot_program] command`, or
  update the add-on (**Install it** in the Robot code panel). An extension that is too old stops the run at the start
  with "reinstall it with `<python> -m pip install <scrimmage>/lockstep`", the robot's Python and the folder in full. If robotpy-rev lacks something the helper needs, the console
  says `scrimmage rev helper: REV sim unavailable: <reason>` and the "REV simulation available" check fails.

## Limitations

- Java and RobotPy only (no C++).
- Only SPARK MAX and SPARK Flex, with the built-in encoder, the absolute encoder on the data port, limit switches,
  closed loop and followers. Not simulated: alternate/external encoder ports, the analog port, faults, the Servo
  Hub and other REV devices.
- **MAXMotion** in REVLib 2027.0.0-beta-1's own simulation barely moves: a MAXMotion position request crawls at
  about 1 rpm with 0 output, where plain position control on the same SPARK gets there in 0.6 s. That is REV's code
  and does the same without scrimmage ([#296](https://github.com/Altainia/scrimmage/issues/296)).
- A SPARK the robot creates mid-run, rather than at the start (Java: the robot's or a subsystem's constructor;
  RobotPy: `__init__` or a subsystem constructor), starts on the same step every run, but on a busy computer its values can
  differ in the last digits from run to run (seen in RobotPy: 2e-5 V on its first output, about one run in two, on two
  loaded cores). That happens inside REVLib 2027's own simulation. SPARKs created at the start repeat exactly.
- Phoenix 6 devices on the same robot still force real time (not lockstep).
- Lockstep (Scrimmage controls the clock, repeatable) runs on Linux and Windows x64. On macOS and Windows on ARM the REV
  helper still drives the SPARKs, in real time ([#206](https://github.com/Altainia/scrimmage/issues/206)).
