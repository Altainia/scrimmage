# Running and serving from a terminal

Most people run their robot code from the app: open the robot file, go to the **Drive** tab and press **Start**
([Drive](../guide/drive.md)), or press **Run** on the **Scenario** tab ([the scenario editor](../guide/scenario-editor.md)).
This page is for the terminal: starting the app with options, serving the world for a robot program you start
yourself, and headless runs.

## How it works

The robot program loads WPILib's standard **HALSim WebSocket client** (the same extension Synthesis and the Romi/XRP
use). Scrimmage is the server on the other end. It reads motor outputs, applies the matching DC-motor torque to joints
in a MuJoCo world, and sends back encoder counts, gyro angles, limit switches, potentiometers and battery voltage. Java,
C++ and Python robot projects all work, because the protocol lives below WPILib.

```
 Robot program (Java / C++ / RobotPy, unmodified)
   └─ halsim_ws_client ── JSON over ws://localhost:3300/wpilibws ──┐
                                                                    ▼
 scrimmage bridge ── PWM speed / CANMotor % ──► DC-motor model ──► joint torque ──► MuJoCo (1 kHz)
                  ◄── Encoder counts, Gyro, AI, DIO, CANEncoder, battery V ◄── joint & body state
```

![The kitbot on its field, rendered by MuJoCo](../img/scene.png)

## Starting the app: `scrimmage edit`

On Windows, the Start menu's **Scrimmage** starts the app. From a source install, type `scrimmage edit` (Linux and macOS
have no launcher: [#181](https://github.com/Altainia/scrimmage/issues/181)).

- `scrimmage edit` with no file opens **Pick where to start**. `scrimmage edit <file>` opens that file in its tab: a
  robot config or a scenario (Robot and Drive, or Scenario), a bench file or a folder of them (Bench), a CAD file or a
  part folder (Part), a test file (Test) or a measurement file (Measure).
- `--port PORT` picks the port on 127.0.0.1 (default: any free port), and `--no-browser` prints the URL instead of
  opening a browser. Together they let you use the app over SSH with a forwarded port.
- `--new swerve|swerve-rev|differential` and `--new-scenario --robot CONFIG` write a starting file first. In the app,
  **Open ▾** then **New robot…** or **New scenario…** does the same.
- `scrimmage --units metric edit` and `scrimmage --language en-GB edit` pick the units and language for that run
  ([Settings](../guide/settings.md)).

## Serving the world for a robot program you start yourself

The Drive tab starts the robot program for you. To start it yourself instead, for example to use the WPILib sim GUI
or a debugger, serve the world in one terminal and start the robot in another, both from the `scrimmage` folder. (The
Drive tab can't attach to a robot program started by hand: [#194](https://github.com/Altainia/scrimmage/issues/194).)

```bash
# terminal 1: the physics world and 3D viewer (macOS: use `mjpython -m scrimmage serve ...`)
scrimmage serve configs/kitbot.toml --viewer

# terminal 2: the robot program (a fresh shell, so activate the venv again)
source .venv/bin/activate
cd examples/robotpy_kitbot
python -m robotpy sim --ws-client --scrimmage-lockstep   # drop --scrimmage-lockstep for real time without the extension
```

Terminal 2 opens the WPILib sim GUI. Enable Autonomous or Teleop there, and drag a controller onto port 0. The example
drives 2 m, turns 90° left and drives 1 m using only its encoders and gyro. In teleop it arcade-drives from an Xbox
controller on port 0.

`--viewer` opens MuJoCo's standard passive viewer window, which follows the simulation while `serve` runs. It has
been tried on Windows, not yet on Linux ([#311](https://github.com/Altainia/scrimmage/issues/311)); the app's Drive tab
has its own 3D view.

`serve --launch` starts the config's `[robot_program]` command for you and stops it when you quit. In
`configs/kitbot.toml` that command is headless (`--nogui`), so there is no Driver Station to enable the robot: use
`--launch` to watch or log a run, or with configs whose command opens its own GUI.

`serve` options:

- `--launch`: start the robot program from `[robot_program]`.
- `--viewer`: open the MuJoCo 3D viewer.
- `--speed`: a real-time factor or `max`. Anything but 1 needs the [lockstep extension](lockstep.md); without it,
  `serve` exits with code 2.
- `--step`: the lockstep step in seconds (default `[lockstep] step`, else 0.005).
- `--log FILE.csv`: a CSV of ground truth, odometry, motor commands and currents (plot it with
  `python tools/plot_run.py FILE.csv`).
- `--host`, `--port` (default 3300). If you change `--port`, set `HALSIMWS_PORT` for the robot program to match (for
  example `HALSIMWS_PORT=3301 python -m robotpy sim --ws-client ...`).
- `--sim-mode fast|phoenix`: see [Fast mode](fast-mode.md).
- `--no-nt`: don't use NetworkTables.
- `--real-ds` / `--no-real-ds`: the FRC Driver Station app drives the robot ([the FRC Driver Station app](../guide/driver-station.md)).
- `-v`: more log lines.

A Java robot started by hand uses the Gradle init script: see [Java robots set up by hand](java.md#hand-run-setups).

## Headless runs

`scrimmage run <scenario>` plays a scenario file with no window and writes a report, for CI or a quick check:

```bash
scrimmage run scenarios/kitbot_auto.toml
```

The file format, the report and the exit codes are in [Scenario files](scenarios.md).

## What a run looks like

Both runs below are the unmodified example robot program against `configs/kitbot.toml`: `scenarios/kitbot_auto.toml`
and `tools/screenshots/kitbot_teleop_ram.toml`, plotted with `tools/plot_run.py` (`tools/screenshots.py` makes both
pictures again).

![Autonomous run](../img/auto_run.png)

In the autonomous run, odometry ends about 15 cm from the ground truth (15.1 cm in each of three runs: with lockstep a
run comes out the same every time). The drift comes from the skid-steer turn: a 6-wheel drop-center doesn't pivot
exactly about its center, and the wheels scrub. A kinematic simulator reports zero error here.

![Teleop run into an obstacle](../img/teleop_ram.png)

In the teleop run, the robot drives into the obstacle at 4 m/s. It stops, but the wheels keep spinning, so odometry
believes it drove another 87 cm. Both stalled drive sides draw about 146 A each, and the battery sags below brownout.
These are the effects physics adds: contact, wheel slip and electrical load.

## Troubleshooting

- **The robot program crashed.** The run reports `the robot program exited (code N)`, and the traceback is in the
  console (the Drive tab's console, `robot.log` in a report, `get_console` for an agent, or the terminal with
  `serve --launch`). Fix the code and start again; in a scenario, the step is cut short and the run fails.
- **Port 3300 in use:** another Scrimmage is running. Stop it, or pass `--port` to `serve` (and set `HALSIMWS_PORT`,
  above).
- **GL or "could not create context" errors when taking screenshots:** on a machine without a GPU, install Mesa's
  software renderer (`sudo apt-get install libosmesa6`) and set `MUJOCO_GL=osmesa`; with a GPU, `egl`. MuJoCo writes
  `MUJOCO_LOG.TXT` in the working folder when it warns about GL.
- Sessions' environment variables (the NetworkTables wait, attach mode) are in
  [Sessions](sessions.md).
