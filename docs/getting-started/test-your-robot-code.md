# Test your robot code

For programmers who want a quick yes or no after every code change: "the auto still ends where it should", "the
elevator still gets there in time", "nothing hits the wall". Scrimmage plays a short script (a **scenario**)
against your real robot code and checks the results.

[← All guides](README.md) · Needs: your robot running in the sim, from
[Run your robot code](run-your-robot-code.md) (a `sim/robot.toml` in your robot project)

## 1. Make a scenario

Open your robot file, then press **Open ▾** › **New scenario…**. Under **Which robot?** pick your robot. **Folder**
already shows your robot file's folder (`sim`). Type `scenarios/auto` as the **File name** and press **Create**: the
page makes a `scenarios` folder beside the robot file and opens a starter scenario on the **Scenario** tab. Keeping
scenarios in their own folder makes them easy to run all at once (step 5).

The starter scenario holds the robot disabled for 1 s, then runs auto for 5 s with one check: **the robot ends the
auto at least 0.1 m from where it started it** (`pose = { min_moved = 0.1 }`). It fails until your auto drives, so
its first **Passed** means something; its report says how far the robot moved and how far it needed to. Change the
check to where your auto should end (the example below), or raise `min_moved`. A console check sits beneath it,
commented out, as a second example.

(From a terminal, `scrimmage edit sim/scenarios/auto.toml --new-scenario --robot sim/robot.toml` writes the same file
once the `sim/scenarios` folder exists.)

Edit it on the Scenario tab: **Add step**, then **Add check ▾** on a step (see
[the scenario editor](../guide/scenario-editor.md)). It is also a short text file. A scenario is a list of **steps**
(a mode, such as disabled or auto, held for some seconds), and each step can have **checks**:

```toml
config = "../robot.toml"         # the robot config, relative to this file
description = "our auto drives 1 m toward the red wall and turns to face -90 degrees"

[[step]]
name = "idle"
mode = "disabled"
duration = 1.0

[[step]]
name = "auto"
mode = "auto"
duration = 5.0
  [[step.check]]                  # where the robot really is at the end of the step
  pose = { x = 5.27, y = 0.0, heading = -90, tol_xy = 0.2, tol_heading = 6 }
  [[step.check]]                  # the battery never sagged below 7 V during the step
  always = { signal = "battery", min = 7.0 }
  [[step.screenshot]]             # a picture from above, with the path drawn on it
  view = "top"
  at = "end"
```

Positions in the file are in meters in WPILib 2027's field coordinates: from the field's center, +x toward the blue
alliance wall, headings counterclockwise from +x (the Scenario tab shows them in your Units setting). The robot starts where you picked in the Robot tab's **Robot code** panel
(**Where it starts**; a new robot file has no start until you pick one, and the Scenario tab's **Run** asks first). A
scenario with no checks always passes (its report says so): keep at least one.

## 2. Run it

Press **▶ Run** on the Scenario tab. The panel on the right shows each step as it runs, then the report: the run ends
**Passed** or **Failed**, with each check's message, such as
`pose within 0.065 ft and 0.1° of target (x=17.354 ft, y=-0.012 ft, heading=-90.1°)`, and the pictures.

The same run from a terminal (for scripts and CI) prints the same lines:

```bash
scrimmage run sim/scenarios/auto.toml
```

```
PASS  auto.toml
  ok   [auto] pose within 0.065 ft and 0.1° of target (x=17.354 ft, y=-0.012 ft, heading=-90.1°)
  ok   [auto] battery stayed >= 7
report: runs/auto-20261031-114956/report.md
```

When a check fails, it says what it measured. If the target had been `x = 4.27`, a meter further than the robot
drove:

```
FAIL  auto.toml
  FAIL [auto] pose: 3.345 ft from target, heading off by 0.1° (x=17.354 ft, y=-0.012 ft, heading=-90.1°); allowed 0.656 ft, 6°
```

The page, the printed lines and `report.md` are in the **Units** setting (feet unless you pick Metric: see
[settings](../guide/settings.md)); the scenario file and `report.json` stay in meters.

If your code made different devices than the robot file expects (a CAN ID that doesn't match, say), the report says
so in a note, for example that the robot file's TalonFX 21 wasn't made and
your code made TalonFX 1. The Robot tab's device table shows the same and can fix it.

Each run writes a folder under `runs/` with `report.md` (the checks and the pictures), `robot.log` (everything your
code printed) and `run.csv` (every motor and joint, every few milliseconds). The page shows the folder's path. The
`runs/` folder keeps itself out of git: Scrimmage puts a `.gitignore` in it.

From a terminal, the exit code is 0 when everything passed, 1 when a check failed, and 2 when it couldn't run at all
(a typo in the file, or the robot code crashed at startup).

## 3. Checks worth having

| Check | Use it for |
|---|---|
| `pose = { x, y, heading, tol_xy, tol_heading }` | The auto ends where it should. |
| `pose = { min_moved = 0.1 }` | The robot moved at least that far (m) in the step: the starter scenario's check. |
| `console = { contains = "auto: done" }` | Your code printed something (a line you add to your auto, say). |
| `always = { signal = "battery", min = 7.0 }` | Nothing draws so much current that the robot would brown out. |
| `never_touch = "obstacle"` | The robot never hit a named thing. |
| `at_end = { signal = "joint.elevator.carriage.position", approx = 0.75, tol = 0.01 }` | A mechanism got where it was told (meters or radians). |

The names for `at_end` and `always` come from your robot config. In the Scenario tab, the check form lists your
robot's real signal names, so you don't have to guess them. The full list of checks and signals is in
[Scenario files](../command-line/scenarios.md#checks).

## 4. Record a drive instead of writing it

To test teleop: open your robot file's **Drive** tab, press **● Record**, drive, stop, and click **Save as
scenario…** with a name such as `my_drive.toml`. The name is relative to the folder Scrimmage started in. The new scenario replays
exactly what you did, and you add checks to it like any other. See [Recording and saving](../guide/drive.md#recording-and-saving).

## 5. Run them all

Open any scenario in `sim/scenarios/` and press **Run all in this folder** under **Run** on the Scenario tab. It runs
every scenario file in that folder, as saved, several at once, and lists them one line per file as each finishes:
**Passed**, **Failed**, **Couldn't run** (with the reason, such as a robot file that isn't there) or **Stopped**, with
a line such as `2 of 3 scenarios passed` above. Click a line to read that scenario's report; a scenario other than
the open one opens in the tab first. **Stop** stops them all. Other files in the folder (robot files, test files)
are left out, and so are the folders inside it. See
[Run all in this folder](../guide/scenario-editor.md#run-all-in-this-folder).

From a terminal, give `scrimmage run` every scenario in `sim/scenarios/`:

```bash
scrimmage run sim/scenarios/*.toml
```

It runs several at once (half your computer's cores; `-j 4` sets how many, `-j 1` runs them one after another), prints
each one's results when it finishes, never mixed with another's, and ends with one line per file:

```
2 of 3 scenarios passed
  PASS   sim/scenarios/auto.toml
  FAIL   sim/scenarios/my_drive.toml
  PASS   sim/scenarios/shoot.toml
```

The exit code is the worst of them: 0 when all passed, 1 when one failed, 2 when one couldn't run. Each robot program
gets a NetworkTables address of its own ([Several simulations at once](../guide/drive.md#several-simulations-at-once)),
so the runs never read each other's values, and each run's results are the same as when it runs alone. You can keep
driving in the Drive tab while they run.

CTRE robots run in real time, so a 15 s auto takes 15 s to check, and they run by themselves, after the others. For faster checks that repeat exactly (for example
in GitHub Actions), see [fast mode](../command-line/fast-mode.md).

## 6. Run them on every push (GitHub Actions)

This step is done in your robot repository's files, not in the app.

[`examples/ci/scrimmage.yml`](../../examples/ci/scrimmage.yml) is a workflow for your robot repository: copy it to
`.github/workflows/scrimmage.yml`. On every push and pull request it checks Scrimmage out beside your code, installs
it, runs `scrimmage run sim/scenarios/*.toml`, and keeps the `runs/` reports as the run's artifact. A failed check
fails the job. For a RobotPy robot, delete the two steps the file marks "Java robots only"; a RobotPy robot that
needs more packages than RobotPy itself also needs a `pip install -r requirements.txt` step. Add `ref:` to the
Scrimmage checkout to pin a version, so an update can't change your results unnoticed.

The workflow hasn't been tried on a team's repository
([#322](https://github.com/Altainia/scrimmage/issues/322)): if it breaks there, the job's log says where.

## If something goes wrong

- **The run says it couldn't run, with a message about the file** (exit code 2 from a terminal): the message names
  the bad line and lists the valid choices.
- **A check fails and you don't see why**: look at the notes and the pictures in the report. A CAN ID that doesn't
  match your code is a note there.
- **The same scenario gives slightly different results each run**: normal for CTRE robots (real time). Give
  tolerances some room, or use [fast mode](../command-line/fast-mode.md). REV and Python robots repeat exactly.

## Tests for Scrimmage itself

Working on Scrimmage's own code rather than your robot's? Install with `pip install -e ".[dev,nt,mcp]"` and run
`pytest` in the `scrimmage` folder. [The tests](../maintainers/tests.md) has the details.
