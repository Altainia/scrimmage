# The command line

Almost everything in Scrimmage is done in the app. On Windows, open **Scrimmage** from the Start menu; from a source
install, type `scrimmage edit` ([Install Scrimmage](../getting-started/install.md)). The guides in
[the docs index](../README.md) give the app's steps.

The commands are for what a terminal is good at: CI, scripts, agents and SSH. A few tasks can only be done here for
now; each of those has an issue, linked in the table. On Windows, type commands in the Start menu's **Scrimmage
terminal**. From a source install, activate the venv first.

## Pages

- [Running and serving](running.md): `scrimmage edit`'s options, `scrimmage serve` for a robot program you start
  yourself, headless runs, and what a run looks like.
- [Scenario files](scenarios.md): the file format, its checks and signals, and `scrimmage run` for CI.
- [Lockstep](lockstep.md): the extension that makes runs repeatable and as fast as the computer allows.
- [Agents (MCP)](agents.md): connecting an AI agent, its tools, and held sessions.
- [The Python API](python-api.md): sessions from your own scripts.
- [Sessions: environment and troubleshooting](sessions.md).
- [Java robots set up by hand](java.md): the Gradle init script, the sim-write guard agent, and what your robot code
  should know.
- [Fast mode](fast-mode.md): repeatable runs for CTRE robots.
- [Launcher model](launcher.md) and [Disc launcher](disc.md): shooter design outside the robot sim.
- [Aiming tables](aiming-tables.md), [climb scripts](climb.md), [terrain sweep](terrain-sweep.md),
  [the air budget](air-budget.md): the tasks that have no tab yet, each with its issue.
- [Inspection report](inspect.md): `scrimmage inspect`, for a terminal or CI.

## Every command

`scrimmage <command> --help` prints a command's options. `--units imperial|metric` and `--language en-US|en-GB`, given
before the command, set the units and language for that run ([Settings](../guide/settings.md)), and `--version` prints
the version.

| Command | What it does | In the app |
|---|---|---|
| `edit` | Start the app, on a file or on **Pick where to start** ([Running](running.md#starting-the-app-scrimmage-edit)) | The Start menu's **Scrimmage** on Windows; Linux and macOS need the terminal ([#181](https://github.com/Altainia/scrimmage/issues/181)) |
| `serve` | Run the world for a robot program you drive yourself ([Running](running.md#serving-the-world-for-a-robot-program-you-start-yourself)) | **Drive** tab, **Start** ([Drive](../guide/drive.md)); attaching to a robot started by hand: [#194](https://github.com/Altainia/scrimmage/issues/194) |
| `run` | Play scenario files headless and write reports ([Scenario files](scenarios.md)) | **Scenario** tab, **Run** |
| `bench` | `check`, `run`, `sweep`, `compare`, `fit`, `gallery` and `view` a bench idea ([Bench files](../reference/bench.md)) | **Bench** tab ([the Bench tab](../guide/bench-tab.md)); `view`'s 3D replay: [#189](https://github.com/Altainia/scrimmage/issues/189) |
| `test` | `run`, `sweep` and `spread` a block test | **Test** tab ([the Test tab](../guide/test-tab.md)) |
| `measure` | Read a measurement file, print a blank form, or start a file | **Measure** tab ([Measuring](../guide/measuring.md)) |
| `parts` | List the stock parts, or describe one | The Robot tab's parts library and **Details** |
| `cad` | List a CAD file's pieces | **Part** tab ([the Part tab](../guide/part-tab.md)) |
| `inspect` | Compare a robot with a season's weight and size rules ([Robot inspection](../guide/inspection.md)) | **Robot** tab, **Inspection**, **Show full report** |
| `launcher` | The hooded ball launcher model: `run`, `sweep`, and `aim` for a robot's aiming table ([Launcher model](launcher.md)) | [#173](https://github.com/Altainia/scrimmage/issues/173); `aim`: [#174](https://github.com/Altainia/scrimmage/issues/174) |
| `disc` | The disc (Frisbee) launcher model ([Disc launcher](disc.md)) | [#173](https://github.com/Altainia/scrimmage/issues/173) |
| `air` | A robot's air budget ([Pneumatics](../guide/pneumatics.md)) | [#176](https://github.com/Altainia/scrimmage/issues/176) |
| `terrain` | `sweep`: how fast a robot can take a field element ([Terrain](../guide/terrain.md)) | [#175](https://github.com/Altainia/scrimmage/issues/175) |
| `climb` | `run`: play a scripted climb with no robot program ([Climbing](../guide/climbing.md)) | [#171](https://github.com/Altainia/scrimmage/issues/171) |
| `range` | `check` or `view` a range file (a season's field) ([The range file](../reference/range-file.md)) | [#172](https://github.com/Altainia/scrimmage/issues/172) |
| `java` | `build` the Java helper, print the init script's `path`, or add the fast-mode `vendordep` ([Java](java.md), [Fast mode](fast-mode.md)) | Robot code panel's **Build it (about 10 s)**; `vendordep`: [#193](https://github.com/Altainia/scrimmage/issues/193) |
| `freecad` | Install the FreeCAD add-on, zip it, or `export` a part headless ([FreeCAD](../guide/freecad.md)) | Installing: [#180](https://github.com/Altainia/scrimmage/issues/180) |
| `inventor` | Install or remove the Inventor add-in, or export through Inventor ([Inventor](../guide/inventor.md)) | The Windows installer's **Inventor add-in** |
| `model` | Print or write the MJCF a parts robot assembles to, for an outside viewer | A developer tool |
| `i18n` | List the app's text for a new language, or check a catalog ([Translating](../maintainers/translating.md)) | For translators |
