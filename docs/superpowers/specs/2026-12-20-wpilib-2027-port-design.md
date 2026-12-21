# WPILib 2027 port: design

Date: 2026-12-20. Status: owner approved the direction ("support 2027 only", then "Do it." for the vendor-free parts).

## Why

Scrimmage was built on WPILib/RobotPy 2026 to prove the idea. It is meant to be used from the 2027 season on, and
kickoff is in early January 2027. Teams on kickoff day will write 2027 robot code (Systemcore, the 2027 WPILib API,
the 2027 field frame), so scrimmage has to run that code. 2026 support is dropped: no dual-version code paths.

## Goals

- RobotPy robot programs written for WPILib 2027 beta (`v2027.1-1.0-beta`, 2026-12-19) run under scrimmage on Linux
  and Windows, in lockstep, with drive, encoders, the onboard IMU, analog/digital inputs, pneumatics and the DS modes.
- Java robot programs on GradleRIO 2027 beta do the same, once the Java part is ported.
- Scrimmage's user-facing field coordinates are the 2027 WPILib field frame.
- CI stays green and stays about 20 minutes.
- Each piece lands as its own PR, merged on green, so kickoff can start from whatever is done by then.

## Non-goals

- Keeping 2026 robot programs working.
- Vendor libraries before their vendors publish 2027-beta-compatible releases (REVLib/robotpy-rev, Phoenix 6,
  PhotonLib, libgrapplefrc, Studica, AdvantageKit, PathPlanner). Each comes back as its own piece when it is out.
- macOS.

## Anti-goals

- A port that only passes because tests were skipped quietly. Every skip names the vendor it waits for.
- Moving scrimmage's internal world geometry (ranges, terrain, CAD imports) for the frame change. See the field frame
  section.

## What the spike found (2026-12-20)

I built the lockstep extension and ran the kitbot scenario against RobotPy built from mostrobotpy main (run
50689351030, which builds against `wpilib_bin_version = "2027.1-1.0-beta"`). Findings, all observed:

**Distribution.** PyPI has RobotPy only up to 2027.0.0a8 (alpha 8; incompatible with the beta). The beta exists as
mostrobotpy CI artifacts: Linux x64 for Python 3.12-3.14 now, Windows/macOS compiled wheels still queued in that run.
They are labelled `2027.0.0a8.post1`, so an installer will prefer PyPI's same-version wheels unless forced
(`--no-cache --reinstall`). Artifacts expire 2027-03-20. robotpy-cli is 2027.0.1b2.

**HAL (C).** Headers moved to `wpi/hal/...`. `HALSIM_StepTiming`/`StepTimingAsync` take nanoseconds. Enum spellings
changed (`HAL_SIM_VALUE_INPUT`/`OUTPUT`, `HAL_REVPH_COMPRESSOR_CONFIG_DISABLED`). `HAL_StopNotifier` is gone: notifiers
are alarm-based (`HAL_SetNotifierAlarm`, `HAL_CancelNotifierAlarm(handle, ack, ...)`, `HAL_AcknowledgeNotifierAlarm`).
With those changes the extension builds and engages; 11.5 s of robot time ran in 0.7 s.

**RobotPy API.** Everything is snake_case (`robot_periodic`, `autonomous_start`, `get_distance`,
`NetworkTableInstance.add_connection_listener`); `robotInit` is gone (use `__init__`); `*Init`/`*Exit` are
`*_start`/`*_end`; `Encoder` is `QuadratureEncoder`; `SmartDashboard` is gone (the `telemetry` module logs);
`DifferentialDrive` is `wpilib.DifferentialDrive`; PWM motor controllers moved to `wpilib_drivers`
(`PWMSparkMax`, ...); `wpimath` is flat (`wpimath.Pose2d`). ADXRS450/ADIS16470 are gone: the gyro is
`wpilib.OnboardIMU`. The robotpy-sim entry point calls `module.load_extension()` and the group is `robotpy_sim.2027`.

**HALSim WebSocket** (allwpilib `simulation/halsim_ws_core`, beta tag):
- Types: `AI`, `AddressableLED`, `CTREPCM`, `DIO`, `DriverStation`, `DutyCycle`, `Encoder`, `Gyro`, `HAL`,
  `Joystick`, `PWM`, `Solenoid`, `Systemcore`, `SimDevice`, and the CAN types. Gone: `AO`, `Relay`, `dPWM`, `Accel`,
  `RoboRIO`.
- PWM no longer carries `<speed`. A PWM motor controller shows up as `SimDevice` `PWMMotorController[n]` with
  `<Throttle`.
- DriverStation: the mode is `>robotMode` as an int (0 unknown, 1 autonomous, 2 teleop, 3 utility) plus `>opMode`
  (string id, "" for none). The robot reports `<opModes`. `>autonomous`/`>test` are no longer read.
- `Systemcore` carries `>vin_voltage` (was `RoboRIO`).
- No IMU type: the onboard IMU is set only through `HALSIM_SetIMU*` in the robot process.

**A scrimmage bug the spike exposed.** When the bridge's physics task raises, the session reports
"the robot program didn't connect within 30 s". The real error (here, a pyntcore rename) is lost.

**Java** (allwpilib/GradleRIO/vscode-wpilib at the beta): packages are `org.wpilib.*`; the plugin id is
`org.wpilib.GradleRIO` version `2027.1-1.0-beta`; Java 25; Gradle 9.4.1; deploy target Systemcore.

**Field frame.** The 2027 AprilTag layouts put the origin at the field center with the frame turned 180 degrees from
2026's: `x27 = L/2 - x26`, `y27 = W/2 - y26`, `yaw27 = yaw26 + 180 deg`. Checked on 2026-rebuilt-welded tags 1-3.

## Approaches considered

1. **Wait for the PyPI beta, then port everything at once.** Simple installs, but RobotPy's release date is not
   known and nothing would be done by kickoff if it slips. Rejected.
2. **Port against the beta now from the CI artifacts, in pieces; switch to PyPI when it publishes.** CI fetches a
   pinned artifact set. Chosen: it is the only one that makes progress before kickoff and each piece is useful on its
   own.
3. **Port against PyPI's 2027.0.0a8.** Installable everywhere today, but the alpha-8 API and HAL differ from the beta
   (the beta is what teams will use) and vendors are already moving past it. Rejected.

## Pieces, in order

Each is one PR to main, merged on green.

### P1. RobotPy 2027 core (Python, Linux and Windows)

- **Wheels.** `tools/robotpy2027.toml` pins the mostrobotpy run id and the artifacts per platform and Python.
  `tools/robotpy_wheels.py` downloads them with `gh` into a wheel folder and installs them with
  `--no-index --find-links` for the RobotPy packages (so PyPI's a8 can't win). CI and the README use it. When RobotPy
  publishes the beta to PyPI, this is replaced by plain pins (a later one-line PR plus deleting the tool).
  **Done in P1 (2026-12-21):** RobotPy published 2027.1.0b1 (its number for v2027.1-1.0-beta) to PyPI before P1
  merged, while the pinned run's Windows wheels never finished (each main push cancelled the run). Ruling: the tool
  stays, smaller: `tools/robotpy2027.toml` pins every RobotPy package to 2027.1.0b1 (the robotpy meta package isn't
  published for the beta), `install` pip-installs them from PyPI and `lockstep` builds the extension with a
  constraints file holding the HAL at the beta. Keeping the two commands keeps every message that names them right;
  no `gh`, no cache.
- **Python versions.** CI moves from 3.11/3.13 to 3.12/3.13 (the beta wheels start at 3.12). `requires-python`
  becomes `>=3.12`.
- **Pins.** `robotpy`, `robotpy-hal`, `robotpy-native-wpihal` to the 2027 beta; vendor pins come out of the `dev` and
  `robotpy` extras (they return per vendor). The lockstep entry point group becomes `robotpy_sim.2027` and its loader
  `load_extension`.
- **Lockstep extension.** The spike's changes, plus:
  - the notifier release uses `HAL_CancelNotifierAlarm(handle, ack=true)`;
  - the extension creates a `SimDevice` `ScrimmageIMU` with inputs `>yaw`, `>angle_x`, `>angle_y`, `>angle_z` (rad),
    `>rate_x`, `>rate_y`, `>rate_z` (rad/s), `>accel_x`, `>accel_y`, `>accel_z` (m/s^2), the HAL's own units (its sim
    returns `HALSIM_SetIMU*` values as they are). Whenever one changes, the extension copies it into the matching
    `HALSIM_SetIMU*`. This is how scrimmage drives `OnboardIMU`.
  - Windows DLL rebuilt against the 2027 HAL, with the stamp refreshed.
- **Bindings.**
  - PWM motors bind to `SimDevice PWMMotorController[n]` `<Throttle`.
  - The DS sends `>robotMode` and `>opMode`, not `>autonomous`/`>test`. Scrimmage's "test" mode becomes "utility".
  - Battery voltage goes to `Systemcore` `>vin_voltage`.
  - Gyro parts bind to the onboard IMU through `ScrimmageIMU`.
  - Gone types come out of `BUILTIN_WS_TYPES`.
- **Scrimmage's own RobotPy calls** (`nt_reader.py`, `session.py`, the lockstep helpers that don't wait on vendors) move
  to snake_case.
- **The physics task's error** ends the session with that error, not "didn't connect".
- **Robot programs.** `examples/robotpy_kitbot`, `robotpy_elevator_arm`, `robotpy_hubshift` and the vendor-free test
  probes are rewritten to the 2027 API. The kitbot's ADXRS450 becomes the onboard IMU, and the config templates'
  ADXRS450/ADIS16470 device names give way to the onboard IMU.
- **Vendor-dependent Python** (robotpy_maxswerve, rev/distance probes, the REV and Grapple helpers' tests) is marked
  `vendor("rev")` etc. and skipped with the reason "waiting for <vendor>'s 2027 release".
- **Docs.** The README's version line, install and launch commands.

### P2. 2027 field frame at scrimmage's edges

Scrimmage's MuJoCo world keeps the 2026 corner frame internally: ranges, terrain, CAD imports and the bench don't
move. A new `scrimmage/fieldframe.py` holds the one transform (`to_field(x, y, yaw)` / `to_world(x, y, yaw)`, with
field length and width from the loaded field). It is applied at the edges where a person or robot program sees field
coordinates:
- config `start_pose` and scenario `pose` checks;
- MCP `set_pose`/`move_body`/`push` and `get_state`;
- NT `/MuJoCo/GroundTruthPose` and ball poses;
- reading the robot's own odometry;
- the web app's coordinate readouts and field picker.

A test lists these edges and fails if a new pose-taking entry point appears without going through the module.
Configs, scenarios and docs that state positions are rewritten in the 2027 frame.

### P3. Java 2027 core

- JDK 25, Gradle 9.4.1, plugin `org.wpilib.GradleRIO` `2027.1-1.0-beta`, `projectYear 2027`.
- The init script matches the new plugin id and extension names.
- The agent and the fastmode library move to `org.wpilib.*`.
- A vendor-free Java example (the kitbot in Java) becomes the Java e2e target.
- `java_fastmode`, `java_swerve`, `java_maxswerve` and the probes wait for their vendors, with skips named as in P1.
- CI's java jobs use JDK 25.
- After P2, the Java examples' field-relative driving is inverted. `DriveCommands` in `java_fastmode` (and any
  example with the same `isFlipped` pattern) flips for Red. In the 2027 frame, blue's forward is -x, so the flip
  must be for Blue (`== Alliance.Blue`). Check this once the examples build.

### P4. Driver Station

The 2027 `halsim_ds_socket` packet format and the FIRST DS 2027 beta: `tests/fake_ds.py` moves to the 2027 format
(from allwpilib's beta source), and real-DS detection is rechecked against the new DS. Opmodes reported by the robot
(`<opModes`) are shown in the web app's mode picker.

Ruling (2026-12-21, while building P4): the 2027 packet format isn't in allwpilib's source. `halsim_ds_socket` hands
the link to mrclib, a closed library that refuses the 2026 format, so `tests/fake_ds.py` can't move to it without
reverse-engineering mrclib, which is the owner's call. The real-DS end-to-end tests stay skipped by name, and the
link is checked by hand with the FRC Driver Station 2027 (docs/driver-station.md, "WPILib 2027").

### P5+. Vendors, one PR each as they publish

REV, Phoenix 6, PhotonLib (its `VisionSystemSim.addAprilTags` takes a WPILib field), Grapple, Studica, AdvantageKit,
PathPlanner. Each one lifts its skips and restores its example.
- PathPlanner: `java_fastmode`'s `.path`/`.auto` files are still in 2026 corner coordinates (P2 left them alone),
  and `Drive.java`'s `AutoBuilder` flips paths for red. Convert the path files to the 2027 frame (or redraw them in
  PathPlanner 2027) and recheck the flip condition before the fastmode scenarios are trusted again.
- PhotonLib: the camera snippets in docs/sensors.md assume the field frame of the layout they load; recheck them.

### Last. Installer

The Windows installer's `constraints.txt` and `wheels.sha256` move to the 2027 wheels once they are on PyPI.

## Calls made by Claude

- **Port against the beta from CI artifacts, not wait for PyPI.** Cost if wrong: the artifact plumbing is thrown away
  when PyPI publishes. It is one small tool.
- **CI Python 3.12/3.13, dropping 3.11.** The beta wheels start at 3.12. The installer already ships 3.13.
- **The onboard IMU through a lockstep SimDevice.** The WebSocket protocol has no IMU. The cost is that the IMU only
  works with the lockstep extension loaded. Scrimmage always loads it for RobotPy and Java.
- **Keep the internal world frame and convert at the edges** (P2), not rewrite every range and test into the 2027
  frame. The edges are few and listed, and a test guards them. The internal geometry, which is most of the data,
  stays put. The cost if an edge is missed is a wrong pose shown to a person, and the guard test is there to catch
  that.
- **Scrimmage's "test" mode is renamed "utility"** to match WPILib 2027.
- **Vendor-dependent examples stay in the repo, skipped by name**, not deleted, so each vendor's PR is a port and not a
  rewrite from scratch.
- **Java robots are off between P1 and P3.** After P1 the lockstep extension and the WebSocket keys are 2027's, which
  2026 GradleRIO robots can't use, and keeping both would be the dual-version code the owner ruled out. P1 removes the
  java CI jobs and skips the Java tests with "Java moves to WPILib 2027 in P3"; P3 brings them back. Cost: no Java
  coverage on main for the days between.
- **Scenario files and MCP calls still accept mode "test"** as another name for "utility", so older files keep
  working.
- **The physics-task error fix rides in P1.** It is what made the spike's real error invisible.

## Left to the builder

The names of private helpers, how the wheel tool caches downloads, and the order of commits within a piece.
