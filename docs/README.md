# Scrimmage docs

Every page, grouped by who it's for. New to Scrimmage? Start at the top. Work still to do is tracked in
[the project's issues](https://github.com/Altainia/scrimmage/issues), not in these pages.

## Getting started

Short guides, in order: install first, then the one for what you want to do.

1. [Getting started](getting-started/README.md): which guide to read, and the words you'll see.
2. [Install Scrimmage](getting-started/install.md): set it up on your computer.
3. [Try a mechanism idea](getting-started/try-a-mechanism.md): wheels, hoods, bars and ramps with game pieces, no robot needed.
4. [Test a mechanism with blocks](getting-started/test-a-mechanism.md): spin, wait, check and watch the replay on a robot.
5. [Bring your CAD in](getting-started/bring-your-cad-in.md): turn your CAD into parts with weights and joints.
6. [Run your robot code](getting-started/run-your-robot-code.md): your real robot program on a simulated robot, and drive it.
7. [Test your robot code](getting-started/test-your-robot-code.md): check automatically that your autos and mechanisms still work.

## Using the app

The app's tabs, one page each.

- **Bench:** [the Bench tab](guide/bench-tab.md): try mechanism ideas, change a number, run, compare.
- **Part:** [the Part tab](guide/part-tab.md): a CAD file to part folders: frame, materials, joints, re-import.
- **Setup and Test:** [the Test tab](guide/test-tab.md): blocks, hooks, where the robot starts, replays and sweeps.
- **Robot:** [the Robot tab](guide/assembler.md): put parts on a robot, with a parts library, a 3D view and checks.
- **Drive:** [the Drive tab](guide/drive.md): drive your robot program live from the keyboard or a gamepad, and record it.
- **Drive, with the real Driver Station:** [the FRC Driver Station app](guide/driver-station.md): turning it on,
  Windows setup, ports.
- **Scenario:** [the scenario editor](guide/scenario-editor.md): steps, checks and screenshots, run and read the report.
- **Measure:** [measuring your own numbers](guide/measuring.md): the tests, the forms, and making a run use them.
- **Settings:** [the Settings menu](guide/settings.md): units, language and theme.

Bringing CAD in:

- [FreeCAD exporter](guide/freecad.md): install, preparing an Assembly, the panel.
- [Inventor add-in](guide/inventor.md): install, the Send to Scrimmage button, sending again.
- [The Inventor add-in without Scrimmage](guide/inventor-addin-only.md): for CAD students who don't have Scrimmage.

Topics:

- [Test range](guide/test-range.md): goals, balls and shooters on past seasons' fields.
- [Terrain](guide/terrain.md): bumps, ramps and tilting platforms.
- [Climbing](guide/climbing.md): bars, hooks and climbers.
- [Sensors](guide/sensors.md): beam breaks, distance and color sensors, and cameras.
- [Pneumatics](guide/pneumatics.md): air cylinders, the air model and its numbers.
- [Match data](guide/match.md): the station, the match timer and game data.
- [Robot inspection](guide/inspection.md): the season's size and weight limits.
- [REV robots](guide/rev.md): SPARK MAX and SPARK Flex controllers.

## Reference: file formats

For people who edit the files by hand.

- [Bench files](reference/bench.md): the component bench's file format, results and accuracy.
- [Parts and robot configs](reference/parts.md): `part.toml`, `[[part]]` entries and the stock parts.

## Command line, CI and agents

Things done from a terminal: headless runs, CI, and models with no tab yet. The main README's command-line sections
move here in a later change.

- [Launcher model](command-line/launcher.md): `scrimmage launcher`: inputs, presets, accuracy.
- [Disc launcher](command-line/disc.md): `scrimmage disc`: models, limits, what to measure.
- [Fast mode](command-line/fast-mode.md): fast mode for CTRE robots: setup, settings, fidelity limits.

## Maintainers

- [Releasing](maintainers/releasing.md): making a release and the Windows installer.
- [Translating](maintainers/translating.md): adding or fixing a language.
