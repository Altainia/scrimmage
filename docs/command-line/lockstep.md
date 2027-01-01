# Lockstep: repeatable and faster-than-real-time runs

By default the robot program runs on its own clock and Scrimmage keeps pace with it. With the `scrimmage_lockstep`
HALSim extension loaded, Scrimmage drives the robot's clock instead: physics steps 5 ms, then the robot program steps
5 ms (running any loops that fall due), and so on. Robot code doesn't change.

**In the app:** the Robot tab's **Robot code** panel checks for the extension (it calls it the fast-simulation add-on,
or the RobotPy add-on) and offers **Install it** when it is missing or too old ([the Robot code panel](../guide/assembler.md#the-robot-code-panel)). The Windows installer's
**Robot code** part installs it for you.

## Where it runs

The extension runs on **Linux and Windows x64**. On Windows no C++ compiler is needed: the package carries the extension
prebuilt. On macOS and Windows on ARM there is no extension
([#206](https://github.com/Altainia/scrimmage/issues/206)), so the simulation runs in real time: the robot program runs
on the wall clock and physics keeps pace (about 0.5 ms of CPU per 20 ms robot loop for the kitbot). RobotPy 2027's beta
has no wheels for Windows on ARM, so a RobotPy robot can't run there
([#294](https://github.com/Altainia/scrimmage/issues/294)).

## What it gives you

- **Repeatable:** the same config, scenario and robot program produce the same log, run after run.
  - Robot code that reads the wall clock directly, or times things on its own threads, can still vary.
  - The `odo_*` columns are sampled from NetworkTables, which isn't synchronized with the step clock, so they can
    differ between runs. Every other column repeats exactly.
  - Devices robot code creates mid-run (a SPARK made in `teleopStart()`, or `teleop_start` in RobotPy, say) count too:
    the extension tells Scrimmage how many simulated device values exist, and Scrimmage waits until it has heard from
    all of them before using a step's outputs.
- **The robot's clock steps the same in every run and language**, but on WPILib 2027 it doesn't start at 0: it is the
  computer's monotonic clock, paused and stepped by Scrimmage, so it starts near the computer's uptime. Time
  differences repeat exactly; use them (time since the robot started, say), not the clock's absolute value.
- **Fast:** `--speed max` runs as fast as both sides allow, and `--speed 2` at twice real time. When a lockstep run
  ends, Scrimmage logs a summary line such as `lockstep: simulated 11.5 s in 0.5 s (21.9x real time)`.
- **Safe to leave on:** if Scrimmage isn't running, the extension releases the clock after 5 s
  (`SCRIMMAGE_LOCKSTEP_GRACE_S`) and the robot runs in real time. If Scrimmage stops mid-run, the clock is released
  after 2 s.
- **Not with Phoenix 6 devices:** Phoenix 6 simulation runs on the wall clock, so as soon as the robot program creates
  a Phoenix 6 device, Scrimmage releases the clock itself and runs the robot in real time (see
  [Phoenix runs in real time](java.md#things-your-robot-code-should-know)). Fast mode (`--sim-mode fast`) keeps CTRE
  robots in lockstep ([Fast mode](fast-mode.md)).
- The extension also relays a REV Pneumatic Hub ([Pneumatics: robot code](../guide/pneumatics.md#robot-code)) and the
  onboard IMU.

While the extension holds the robot's clock paused, the robot program doesn't react to Ctrl+C until the clock is
released, which takes at most 5 s (the grace period) or 2 s (after Scrimmage stops). Stop Scrimmage first, or wait a few
seconds. If robot code calls `Timer.delay` while it starts (in its constructor), lockstep waits for it, because the
clock is paused.

## When it is needed

The lockstep extension is needed for `scrimmage run` by default and for agents: the kitbot config's command loads it,
and scenarios require it unless they set `require_lockstep = false`. It is optional only for driving in real time. To
opt out:

- `scrimmage run`: set `require_lockstep = false` in the scenario. The run is then real time and `speed` has no effect.
- Agents and sessions: drop `--scrimmage-lockstep` from the robot command (or don't install the extension). The
  session then runs in real time, isn't held between calls, and `advance` waits in real time.
- `serve --speed` other than 1 exits with code 2 without the extension.

## Installing it by hand

From a source install:

```bash
python tools/robotpy_wheels.py lockstep
```

Then add `--scrimmage-lockstep` to `python -m robotpy sim` (the kitbot config already does). A Java robot loads it
through the Gradle init script ([Java robots set up by hand](java.md)). Scrimmage logs `lockstep engaged` once it has
taken over. Set the step with `[lockstep] step = 0.005` in the config or with `--step`.

Reinstall it after updating Scrimmage. If the installed extension is older than the robot needs, the run stops at the
start and says so, with the command to paste (the Python and the `lockstep` folder in full, so it works from any
folder). Reinstalling isn't automatic ([#212](https://github.com/Altainia/scrimmage/issues/212)). A RobotPy robot
with REV SPARKs needs 0.10.0 or later, and 0.11.0 when its config names a SPARK's CAN bus
([REV robots: RobotPy](../guide/rev.md#robotpy)).

Changing the extension's own C++ is in [the tests page](../maintainers/tests.md#changing-the-lockstep-extensions-c).
