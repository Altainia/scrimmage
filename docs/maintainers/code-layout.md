# The code layout

Where things are in the repository, for people working on Scrimmage's own code.

```
scrimmage/              bridge (asyncio WebSocket server + real-time loop), world, bindings, motor models,
                        sessions, scenario runner, MCP server, CLI
scrimmage/assembler/    the web app (scrimmage edit): its server, sessions per tab, and static/ (the pages' JavaScript)
scrimmage/freecad_tools.py   FreeCAD add-on install/zip and headless export (scrimmage freecad)
scrimmage/inventor_tools.py  Inventor add-in install/uninstall and export through Inventor (scrimmage inventor)
scrimmage/launcher/     hooded ball launcher model, presets, sweeps and reports (scrimmage launcher)
scrimmage/disc/         the disc (Frisbee) launcher and disc flight (scrimmage disc)
scrimmage/measure/      measurement files, averaging, the launcher and cylinder fits, forms (scrimmage measure)
scrimmage/bench/        the component bench: bench files, contact laws, runs, pictures, compare and gallery
scrimmage/blocks/       the Test tab's blocks: test files, what a robot offers, running, kept runs, sweeps (scrimmage test)
scrimmage/cad/          CAD to part: reading STEP/STL, bodies, mass, import files, building part folders (Part tab)
scrimmage/parts/        part format (model.py), assembler (assemble.py), field, device IDs, stock/ parts library
scrimmage/testrange/    test ranges: a season's field elements, goals, balls, chains, aiming tables
scrimmage/terrain/      the terrain signals and scrimmage terrain sweep
scrimmage/climb/        scrimmage climb run and its scripts
scrimmage/inspection/   robot inspection: the season rules (seasons.toml) and the report (scrimmage inspect)
scrimmage/pneumatics/   the air system: tanks, compressor, regulator and cylinders (model.py), in the world
                        (runtime.py), the air budget (budget.py, scrimmage air)
scrimmage/sensors/      [[sensor]] beam breaks, distance and color sensors: the tables (spec.py), the named colors
                        (colors.py), reading them every step and the robot's inputs (runtime.py)
scrimmage/java/         the Gradle init script, the Java agent and the fast-mode library (scrimmage java build)
scrimmage/i18n.py       t() and tn(), the language files and the Language setting; i18n_tool.py is scrimmage i18n
scrimmage/locales/      one file per language (en-GB.json), and en-GB.spellings.json, the spellings its test checks
lockstep/               the scrimmage_lockstep HALSim extension (C++) and its Python package
docs/                   the docs, by reader: getting-started/, guide/, reference/, command-line/, maintainers/
                        (docs/README.md is the index)
freecad/                the FreeCAD workbench add-on (Scrimmage/), installed by `scrimmage freecad install`
inventor/               the Inventor add-in and exporter (C#), built into dist/ by tools/build_inventor.py
configs/                robot configs built from parts (kitbot, java_kitbot, swerve, maxswerve, maxswerve_py,
                        elevator_arm, range_practice, fastmode*, disc_robot, climber_robot)
scenarios/              scenario files (steps, checks, screenshots)
examples/               blocks/ (Test tab examples: an intake, an intake that stops on a beam break, a station, a reef
                        grabber, a ladder climber, a turret shooter, a pneumatic arm, a trench, a partner push);
                        bench/ (Bench ideas); robotpy_kitbot/ (the kitbot robot program); java_kitbot/ (the kitbot
                        in Java, WPILib 2027); robotpy_hubshift/ (2026 hub shifts from game data); robotpy_range/ (a
                        range practice robot, configs/range_practice.toml); java_swerve/ (Phoenix 6); java_maxswerve/
                        and robotpy_maxswerve/ (REV's MAXSwerve, Java and RobotPy); robotpy_elevator_arm/;
                        java_fastmode/ (AdvantageKit, fast mode); java/ (build.gradle notes); launcher/ and disc/
                        setups; measure/ measurement files; climb/ scripts; ci/ (a GitHub Actions workflow)
shims/                  CANMotor/CANEncoder shims for vendor controllers (Python tested, Java untested)
tools/plot_run.py       plots a --log CSV or a report's run.csv
tools/screenshots.py    makes every picture in README.md and docs/ again (`--only NAME`, `--list`)
tools/test_local.py     the whole test suite in parallel shards (docs/maintainers/tests.md)
tools/installer/        the Windows installer (docs/maintainers/releasing.md)
tests/                  unit + end-to-end tests; tests/models/kitbot.xml is the hand-written-model fixture
```

Work still to do is tracked in [the project's issues](https://github.com/Altainia/scrimmage/issues), not in the docs.
