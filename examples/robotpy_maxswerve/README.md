# RobotPy MAXSwerve example

This is robotpy-rev's MAXSwerve example, a RobotPy port of REV's MAXSwerve template: four MAXSwerve modules on
SPARK MAX controllers (NEO drive motors, NEO 550 steer motors, a Through Bore absolute encoder on each steer SPARK) and
Systemcore's onboard IMU. Scrimmage runs it with `configs/maxswerve_py.toml`:

    scrimmage run scenarios/maxswerve_py_auto.toml

It needs `robotpy-rev` and `commands2`. Scrimmage's install brings both: `pip install -e ".[robotpy,nt]"` (robotpy-rev)
then `python tools/robotpy_wheels.py install` (RobotPy 2027 with commands2), as in the
[README](../../README.md), or the Windows installer's **Robot code** choice.

## Where it comes from

- Repository: https://github.com/robotpy/robotpy-rev, folder `examples/maxswerve`
- Commit `ebc2f94` on the default branch (2026-12-24: "Update examples for WPILib and REVLib beta-1"), for RobotPy
  2027.1.0b1 and robotpy-rev 2027.0.0b1
- License: `LICENSE` is the repository's (RobotPy pieces Apache-2.0, REV pieces BSD-3-Clause); `WPILib-License.md` is
  the WPILib license the file headers refer to.

The example is copied as published, with no changes. Scrimmage itself never needs robot-code changes.
