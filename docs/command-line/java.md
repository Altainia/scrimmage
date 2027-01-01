# Java robots set up by hand

Java robot projects built with GradleRIO run under Scrimmage without changing a line of your repo, including ones that
use CTRE Phoenix 6 (TalonFX/Kraken X60, CANcoder, Pigeon 2) or REV SPARKs.

**In the app:** the Robot tab's **Robot code** panel does everything on this page for you. **Browse…** to the project
(it recognizes GradleRIO and Phoenix 6), then it offers buttons that build Scrimmage's Java helper
(**Build it (about 10 s)**), build your project (**Build now (a few minutes)**) and install the lockstep add-on
(**Install it**), a start picked on the field, and a device table that compares the robot file's CAN IDs with what
your code made. It also writes the `[robot_program]` section. See
[the Robot code panel](../guide/assembler.md#the-robot-code-panel) and
[Run your robot code](../getting-started/run-your-robot-code.md). On Windows, the Start menu's **Build Scrimmage's Java
support** builds the helper too.

This page is the hand-written version, for CI and for people who start the robot themselves.

## What runs

- **WPILib 2027:** GradleRIO's plugin `org.wpilib.GradleRIO` (2027.1-1.0-beta), Java 25, Gradle 9.4.1, and the robot
  started with GradleRIO's `run` task. A WPILib 2026 project (plugin `edu.wpi.first.GradleRIO`) is refused before Gradle
  starts, with a message that says so; the Robot code panel shows it too.
- `examples/java_kitbot` is the kitbot's program in Java with no vendor library (PWM drive, quadrature encoders, the
  onboard IMU, odometry logged as a `Field2d`). `scrimmage run scenarios/java_kitbot_auto.toml` runs it in lockstep.
- `examples/java_swerve` is a complete Tuner X-style swerve project on Phoenix 6 27.0.0-beta-1, and
  `scrimmage run scenarios/swerve_auto.toml` drives it.
- `examples/java_maxswerve` is REV's 2027 MAXSwerve template ([REV robots](../guide/rev.md)).
- PathPlanner has no WPILib 2027 release, so `examples/java_fastmode`, which uses it, is still a 2026 project and
  doesn't run ([#290](https://github.com/Altainia/scrimmage/issues/290)).

Phoenix 6 simulates its devices inside the robot process. Scrimmage reads the simulated motor voltage from the HALSim
WebSocket, drives the MuJoCo joint, and writes rotor position, velocity, supply voltage and yaw back into the devices'
SimDevice values, which is what Phoenix's own `SimState` does.

## One-time setup

1. Install WPILib 2027. Scrimmage finds the JDK 25 that ships with it at `~/.local/share/wpilib/2027/jdk` on Linux
   (under `$XDG_DATA_HOME` when that is set), `~/wpilib/2027/jdk` on macOS, or `C:\Users\Public\wpilib\2027\jdk` on
   Windows. `JAVA_HOME` wins if it is a JDK 25 or later. An older WPILib's JDK 17 is passed over.
2. `python tools/robotpy_wheels.py lockstep` (Linux and Windows x64): the [lockstep extension](lockstep.md).
3. `scrimmage java build` compiles the sim-write guard agent (below) into `~/.cache/scrimmage/java` (on Windows
   `%LOCALAPPDATA%\scrimmage\java`; `SCRIMMAGE_CACHE` changes the folder) and downloads ASM once. Run it again after
   updating Scrimmage.
4. The first Gradle run in your robot repo downloads Gradle, GradleRIO, WPILib and your vendor libraries, which can take
   minutes. Run `./gradlew build` there once first, or raise `start_timeout` in the config (default 30 s, or 180 s when
   the command runs `gradlew`).

## A config for your own robot

```toml
[model]
timestep = 0.001

[lockstep]
step = 0.005

[robot_program]
# The init script runs your project's own `run` task; {scrimmage_java} is the directory holding it.
command = ["./gradlew", "-I", "{scrimmage_java}/scrimmage.init.gradle", "run"]
cwd = "../../my-robot-repo"           # your robot project (relative to this file)
start_timeout = 180                   # optional: this is already the default for a gradlew command

[[part]]
name = "drive"
stock = "chassis"
ids = { gyro = "Pigeon2:13" }         # a Pigeon 2 with CAN id 13

[[part]]
name = "arm"
stock = "arm"
attach = "drive.top"
gearing = 100.0                       # motor turns per arm turn
motor = "KrakenX60"
ids = { pivot = { ctre = "TalonFX:1", neutral = "brake" }, encoder = "CANcoder:9" }   # neutral: see below
```

The device keys (`ctre`, `rev`, `device`, `neutral`, CAN buses) are in
[The robot config](../reference/robot-config.md#vendor-motor-controllers-ctre-rev-studica).

## What the init script does

`scrimmage java path` prints the Gradle init script's path. The script changes nothing in your files. For every
GradleRIO 2027 project (`org.wpilib.GradleRIO`) it:

- loads only the HALSim WebSocket client (the sim GUI, DS socket, WS server and XRP extensions are off, because
  Scrimmage is the Driver Station). With `SCRIMMAGE_DS_SOCKET=1`, which Scrimmage sets when the FRC Driver Station app
  drives ([the FRC Driver Station app](../guide/driver-station.md)), it also turns on the DS socket, adding
  `wpi.sim.addDriverstation()`'s extension if the project has none;
- appends the lockstep extension to `HALSIM_EXTENSIONS`, so Scrimmage holds the robot clock;
- puts Scrimmage's host and port in the sim environment, over any `wpi.sim.envVar(...)` in your project (it prints a
  note when it overrides one);
- adds the sim-write guard agent (below) as a `-javaagent` to the `run` task;
- when Scrimmage launches the robot, writes the robot's console to a file Scrimmage reads as it grows
  (`SCRIMMAGE_CONSOLE_FILE`), because Gradle's own console passes task output on in batches that a fast run outruns.
  Started by hand, the robot prints to your terminal as usual.

Gradle's configuration cache may not work with the init script. If Gradle complains, run with
`--no-configuration-cache`; in a Scrimmage config, add it to the `command` list. This hasn't been tried
([#321](https://github.com/Altainia/scrimmage/issues/321)).

When Scrimmage stops a robot it launched, it ends every process that run started, found by the run's token in their
environment. That catches a robot JVM a Gradle daemon forked, and it also ends a Gradle daemon that the run itself
started, so the next run starts a new daemon (a few seconds slower). A daemon that was already running is left alone.

### Hand-run setups

To start the robot yourself (in your own terminal, with [`serve`](running.md#serving-the-world-for-a-robot-program-you-start-yourself)),
run `./gradlew -I "$(scrimmage java path)" run` in your project.

- The init script reads `SCRIMMAGE_LOCKSTEP_SO` (the path `python -m scrimmage_lockstep` prints) and
  `SCRIMMAGE_AGENT_JAR`. Scrimmage sets both when it launches the robot for you.
- Without `SCRIMMAGE_AGENT_JAR` the script looks for the agent where `scrimmage java build` puts it
  (`$SCRIMMAGE_CACHE/scrimmage-agent.jar` if `SCRIMMAGE_CACHE` is set, else `~/.cache/scrimmage/java/scrimmage-agent.jar`,
  or on Windows `%LOCALAPPDATA%\scrimmage\java\scrimmage-agent.jar`). It prints a `scrimmage: WARNING` line naming
  `scrimmage java build` if it isn't there.
- Without `SCRIMMAGE_LOCKSTEP_SO` it skips lockstep.

Without the init script, two `build.gradle` lines can connect a project that uses only WPILib devices: see
[examples/java/README.md](../../examples/java/README.md).

## Things your robot code should know

- **Neutral mode.** Phoenix motors default to `neutral = "coast"`, Phoenix 6's factory NeutralMode. Set
  `neutral = "brake"` when your code configures Brake. Phoenix doesn't put its neutral mode on the wire, so Scrimmage
  can't read it from your code.
- **Several CAN buses.** An ID can name its bus, `"TalonFX:1@CAN_S1"`: see
  [Several CAN buses](../reference/robot-config.md#several-can-buses).
- **Phoenix can print a CAN error at startup.** In about 1 in 25 starts of `examples/java_swerve` under Scrimmage,
  Phoenix prints `Error -1001: Could not transmit CAN Frame` (or `Error -1003: CAN frame not received/too-stale`) with a
  stack trace while `SwerveDrivetrain` sets up its devices (a CANcoder's or Talon FX's `Apply Configs` or
  `SetUpdateFrequency`). The robot still drives as usual. A scenario's "no stack trace in the console" check fails on
  that run; run it again. The cause isn't known ([#314](https://github.com/Altainia/scrimmage/issues/314)).
- **Check `getConfigurator().apply()` StatusCodes** in robot code, and retry up to 5 times (CTRE's idiom). A silently
  failed apply looks exactly like "the motor never moves", in sim and on hardware.
- **Phoenix runs in real time.** Phoenix 6's simulation runs on the wall clock, not on WPILib's simulated time, so a
  robot with Phoenix devices runs in real time, not lockstep.
  - When the first Phoenix 6 device appears, Scrimmage releases the robot's clock and keeps physics in step with the
    wall clock, even if you ask for `--speed max` (the scenario report says so). Runs are close but not identical.
  - CTRE has said that Phoenix simulation supports only real-time timing, not step timing, with no estimate for adding
    it, so plan on this limit staying.
  - When physics can't keep up with real time, it still steps in 5 ms passes, each taking the robot program's latest
    commands and sending it the sensors. When it falls 0.25 s behind it skips ahead (and logs a warning). When a run
    skips ahead or falls below 0.8x, the scenario report says so ("physics on this computer kept up with only 0.9x real
    time: physics fell behind real time and skipped ahead 0.75 s (3 times) ...").
  - A real-time advance of s seconds gives up (the step is interrupted) after 1.5 s + 5 s of wall time plus the time
    physics skipped, and after 3 s + 5 s whatever it skipped.
  - The robot program can fall behind too, on a computer short of CPU (a 2-vCPU CI runner). When it goes silent or
    relays values more than 0.25 s out of date, the report says so ("the robot program fell 0.40 s behind real time
    ..."), and its timing (when a shot fires, say) may be later than on a computer that keeps up.
  - Agent sessions can't pause a Phoenix robot: see [Held sessions](agents.md#held-sessions).
  - For repeatable, faster-than-real-time CTRE runs, use [fast mode](fast-mode.md). With `--sim-mode fast`, Phoenix 6
    devices the robot program still creates are reported, since they force real time.
- **Phoenix devices' robot-side sim models would fight the physics.** That's what the agent (below) is for.
- **Phoenix 6 logs every simulated run.** It writes a signal log (`logs/<date>/<time>.hoot`) in the robot project's
  folder each time the robot starts. Add `logs/` to the project's `.gitignore` (Scrimmage's examples do).
- Talon FX limit switches have no binding: robot code keeps driving `setForwardLimit`/`setReverseLimit` itself
  ([#201](https://github.com/Altainia/scrimmage/issues/201)).

## The sim-write guard agent

In Scrimmage the physics owns every simulated sensor. Robot-side simulation code, such as CTRE's swerve sim thread or
`getSimState().setRawRotorPosition(...)` fed by a `DCMotorSim`, would write sensor values that disagree with MuJoCo.
The agent (`-javaagent`, loaded by the init script) skips those writes, so your code runs unchanged. It also runs REV's
simulated SPARKs with the physics ([REV robots](../guide/rev.md)).

- It never modifies Phoenix's own classes: CTRE's license forbids that. It rewrites the calls in your robot program's
  classes (and any other library's, but not Phoenix's or the JDK's) instead, while they load. Nothing on disk changes.
- A call to one of the primitive-argument physics setters (`set…` and `add…`) of `TalonFXSimState`,
  `CANcoderSimState` or `Pigeon2SimState` does nothing and gives `StatusCode.OK`. Other Phoenix devices' robot-side
  sim models keep working, and so do the Talon's `setForwardLimit`/`setReverseLimit`.
- A call to `updateSimState(dt, volts)` on a CTRE `SwerveDrivetrain` (the generated `startSimThread()` makes one) does
  nothing. On any other class, `updateSimState` runs as usual.
- Phoenix code calling those setters itself isn't affected. A method reference such as `drivetrain::updateSimState`
  isn't caught either; the foreign-writes check below reports what gets through.
- It prints `scrimmage agent: loaded` at start and, when it has blocked something,
  `scrimmage agent: ignored N robot-side sim writes (<setter> from <your class.method>; …)`: the first summary 100 ms
  after the first blocked write, then every 5 s and at exit when the count changed. Scrimmage reads these lines from
  the robot's console.
- `-Dscrimmage.agent.disable=true` in the robot JVM's arguments turns it off (it prints `scrimmage agent: disabled`).
  Through Gradle, set it in the config:
  `[robot_program] env = { JAVA_TOOL_OPTIONS = "-Dscrimmage.agent.disable=true" }`.

**Foreign writes.** If values for a device still reach Scrimmage from the robot that Scrimmage didn't send (beyond the
float32 rounding Phoenix applies to values it echoes), Scrimmage reports a message such as "something in the robot
program writes simulated sensor values for Talon FX (v6)[1] (rotor position, first at t=…), so physics and robot code
disagree". It also says why (the agent was disabled, is missing, or is loaded and the write comes from somewhere else,
such as a `SimDeviceSim`). The fix is to remove or guard the robot-side sim model: `startSimThread()`,
`updateSimState(…)`, or a `simulationPeriodic()` that calls `getSimState().set…`. For the first simulated second, a
Phoenix device that re-sends the value it started with isn't counted: on the wall clock a device can finish booting
after Scrimmage's first values and re-assert its own.
