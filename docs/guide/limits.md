# Limits

What Scrimmage doesn't do that a team would notice. Each limit links to its issue, where the work
on it is tracked. The pages for each tab and topic have their own limits too.

## Computers

- **Fast, repeatable runs need Linux or Windows x64.** On macOS and Windows on ARM, robot code runs only in real time
  ([#206](https://github.com/Altainia/scrimmage/issues/206)). The component bench and the Test tab's block tests
  run no robot program, so they don't need this.
- **RobotPy robots don't run on Windows on ARM**, because RobotPy 2027's beta has no wheels for it
  ([#294](https://github.com/Altainia/scrimmage/issues/294)).
- **On Linux and macOS the app starts from a terminal.** There is no shortcut: type `scrimmage edit`
  ([#181](https://github.com/Altainia/scrimmage/issues/181)).
- **Some simulations run alone.** One the FRC Driver Station app drives, or a robot with Phoenix 6 devices, runs with no
  other robot simulation on the computer, and on macOS every robot simulation does
  ([Several simulations at once](drive.md#several-simulations-at-once)).
- **One robot program per simulation.** The [partner robot](../reference/partner.md) has no program of its own
  ([#205](https://github.com/Altainia/scrimmage/issues/205)).

## The robot's electrical system

- **Brownout is reported but not enforced.** The battery voltage your robot code reads sags, but outputs keep working
  below 6.8 V, where a real robot controller would turn them off
  ([#199](https://github.com/Altainia/scrimmage/issues/199)).
- **No faults.** A breaker can't trip and a wire can't come loose
  ([#198](https://github.com/Altainia/scrimmage/issues/198)). A CAN bus can't fail during a run
  ([#197](https://github.com/Altainia/scrimmage/issues/197)), and a busy bus is never slower
  ([#196](https://github.com/Altainia/scrimmage/issues/196)).

## Devices

- **`AnalogGyro` and `DutyCycleEncoder` aren't simulated** ([#200](https://github.com/Altainia/scrimmage/issues/200)).
- **Talon FX limit switches aren't simulated.** Your robot code's `setForwardLimit`/`setReverseLimit` calls still work
  ([#201](https://github.com/Altainia/scrimmage/issues/201)).
- **A camera reports which AprilTags it sees, not PhotonVision's results**
  ([#203](https://github.com/Altainia/scrimmage/issues/203)); see [Sensors](sensors.md#a-camera).
- **CTRE Phoenix 6 robots run in real time,** not faster, and two runs differ a little. This is how CTRE's simulation
  works. [Fast mode](../command-line/fast-mode.md) runs CTRE robots fast and repeatably, with robot code written for
  it.

## Vendor libraries on WPILib 2027

Scrimmage runs on WPILib 2027's beta (RobotPy 2027's beta and GradleRIO 2027.1-1.0-beta). REVLib, CTRE Phoenix 6 and
Studica's NavX3 (RobotPy) work on their 2027 betas. These don't work:

- **PathPlanner** has no 2027 release, so robots that use it can't run
  ([#290](https://github.com/Altainia/scrimmage/issues/290)).
- **Grapple's LaserCAN** has no 2027 release ([#291](https://github.com/Altainia/scrimmage/issues/291)).
- **PhotonLib** isn't supported on 2027 ([#202](https://github.com/Altainia/scrimmage/issues/202)).
- **The NavX3 in a Java robot** waits for Studica's 2027 Java library
  ([#293](https://github.com/Altainia/scrimmage/issues/293)).

A NavX3's getters can return None for a loop when a session runs ahead of real time, so robot code should handle None
from them ([NavX3](../reference/parts.md#navx3), [#396](https://github.com/Altainia/scrimmage/issues/396)).

## Driving

- **The FRC Driver Station app's link hasn't been checked by hand on Windows**
  ([#301](https://github.com/Altainia/scrimmage/issues/301)). The Drive tab's own Driver Station bar is the tested way
  to drive: see [the FRC Driver Station app](driver-station.md).
