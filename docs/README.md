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
- [Limits](guide/limits.md): what Scrimmage doesn't do yet, each with its issue.

## Reference: file formats

For people who edit the files by hand.

- [Bench files](reference/bench.md): the component bench's file format, results and accuracy.
- [The robot config](reference/robot-config.md): field coordinates, parts and device IDs, bindings, vendor
  controllers and CAN buses, `[robot_program]` and the other tables, hand-written MJCF.
- [Parts and the assembler](reference/parts.md): `part.toml`, `[[part]]` entries and the stock parts.
- [The partner robot](reference/partner.md): `[partner]`, a second robot to push, lift or hang from a chain.
- [The range file](reference/range-file.md): a range robot's `[range]` and `[shooter]` tables, and a field's range file.

## Command line, CI and agents

Things done from a terminal: headless runs, CI, agents, scripts, and models with no tab yet.

- [The command line](command-line/README.md): every command, and where the app does the same.
- [Running and serving](command-line/running.md): `scrimmage edit`'s options, `scrimmage serve`, headless runs.
- [Scenario files](command-line/scenarios.md): the format, checks and signals, `scrimmage run` and CI.
- [Lockstep](command-line/lockstep.md): repeatable, faster-than-real-time runs.
- [Agents (MCP)](command-line/agents.md): connecting an AI agent, its tools, held sessions.
- [The Python API](command-line/python-api.md): sessions from your own scripts.
- [Sessions](command-line/sessions.md): environment variables and troubleshooting.
- [Java robots set up by hand](command-line/java.md): the Gradle init script, the sim-write guard agent, Phoenix 6 notes.
- [Launcher model](command-line/launcher.md): `scrimmage launcher`: inputs, presets, accuracy.
- [Disc launcher](command-line/disc.md): `scrimmage disc`: models, limits, what to measure.
- [Fast mode](command-line/fast-mode.md): fast mode for CTRE robots: setup, settings, fidelity limits.
- [Aiming tables](command-line/aiming-tables.md): `scrimmage launcher aim`, a robot's wheel speed and hood angle by distance.
- [Climb scripts](command-line/climb.md): `scrimmage climb run`, a scripted climb with no robot program.
- [Terrain sweep](command-line/terrain-sweep.md): `scrimmage terrain sweep`, the fastest safe speed over a field element.
- [The air budget](command-line/air-budget.md): `scrimmage air`, how many times the cylinders can fire.
- [Inspection report](command-line/inspect.md): `scrimmage inspect`, the full report.

## Maintainers

- [Releasing](maintainers/releasing.md): making a release and the Windows installer.
- [Translating](maintainers/translating.md): adding or fixing a language.
- [The tests](maintainers/tests.md): running the suite, CI's shards, what the tests need.
- [The code layout](maintainers/code-layout.md): where things are in the repository.
- [CAD add-ins](maintainers/cad-add-ins.md): building and testing the FreeCAD add-on and the Inventor add-in.
