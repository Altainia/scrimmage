# Agents (MCP)

Scrimmage includes an MCP server so an AI agent can run your robot program and **step, look, poke**: advance the
simulation a few seconds, take a picture or read the robot's state, nudge the world, repeat. Between calls the
simulation is held, robot code included, so the agent can take its time. The same server runs the component bench and
block tests, so an agent can try mechanism ideas while the room watches the Bench tab.

## Connecting an agent

The agent needs a source install ([From the source code](../getting-started/install.md#from-the-source-code)) with the
`mcp` extra:

```bash
pip install -e ".[robotpy,nt,mcp]"       # plus `python tools/robotpy_wheels.py lockstep`, as in the install guide
```

Claude Code started in the `scrimmage` folder needs no setup: the repository's `.mcp.json` offers the server (it asks
once to approve). To use it from any folder, add it for your account:

```bash
claude mcp add --scope user scrimmage -- "$(pwd)/.venv/bin/scrimmage-mcp"
```

On Windows `.mcp.json` names the Linux path: [Connect Claude Code](../getting-started/install.md#5-optional-connect-claude-code)
has the PowerShell line. The Windows installer sets up Claude Code for its copy in `Documents\Scrimmage`: see
[Connecting Claude Code](../getting-started/install.md#connecting-claude-code).

Other MCP clients: run `scrimmage-mcp` over stdio. It has no flags (it doesn't print help). Give agents absolute paths
for configs and scenarios: relative ones resolve against the MCP server's working folder.

## The tools

A typical agent loop: `start_session(config=...)`, `set_mode("auto")`, `advance(3)`, `screenshot("top")`, edit the
robot code, `restart_robot()`, repeat. The agent launches your robot with the config's `[robot_program]` section (or,
with `attach=true`, waits for a robot program you start yourself). There is one session per MCP server.

| Tool | What it does |
|---|---|
| `start_session` | Start a session from a config (`attach`, `viewer`, `speed`, `replace`, `sim_mode`, `real_ds`). Starts held at t=0, disabled. `real_ds=true` lets the FRC Driver Station app drive the robot, in real time ([docs/guide/driver-station.md](../guide/driver-station.md)); left out, it takes the config's `[driver_station] real`. |
| `stop_session` | Stop the session and the robot program. |
| `restart_robot` | Relaunch the robot program (after editing code, or after a crash) and reset the world to t=0. The game data stays. |
| `session_status` | Whether a session is running, lockstep is active, and which HAL devices exist. |
| `robot_parts` | The robot's parts (name, stock part or folder, where it attaches, its slots with their device IDs, mounts and joints), for a robot built from `[[part]]`s. |
| `advance` | Run forward `seconds` (at most 60), then hold. Returns state and new console lines. |
| `set_mode` | Driver Station mode: disabled, auto, teleop or utility; `opmode` names a WPILib 2027 OpModeRobot's opmode (`get_state` lists them). |
| `set_joystick` | Set axes, buttons and POVs on a port 0-5. |
| `set_match` | The match data the Driver Station sends: `station`, `fms`, `timer`, `game_data`, `auto_seconds`, `teleop_seconds` ([docs/guide/match.md](../guide/match.md)). |
| `get_state` | Ground-truth pose, speed, battery, motor commands and currents, joint positions, the match data (`match`); on a robot with air cylinders, the air (`pneumatics`: stored and working psi, whether the compressor is on, each rod's extension in meters, `extension_m`); on a robot with `[[sensor]]`s, each sensor's reading (`sensors`: `kind`, `on`, `distance_m` in meters and the named `color` it sees). |
| `get_hal` | Raw HAL values the robot reported, with an optional device filter. |
| `get_console` | Robot console lines with simulated timestamps. |
| `nt_list`, `nt_get` | List and read NetworkTables topics. |
| `set_pose` | Teleport the robot to a pose in [field coordinates](../reference/robot-config.md#field-coordinates) (physics only; its odometry isn't told). For a parts robot the pose is where the start-pose frame goes; `get_state` reports the root body, which may be offset from it. |
| `push` | Push the robot with a horizontal force (its direction in field coordinates) for some simulated time. |
| `move_body` | Move a free body or a named static geom such as `obstacle` (to a place in field coordinates; its height and heading stay unless given). |
| `screenshot` | A picture: `follow`, `top`, `camera:<name>` or `free`. |
| `contact_sheet` | Advance and capture several frames as one grid image. |
| `run_scenario` | Run a [scenario file](scenarios.md) and return its report and up to 6 screenshots. |
| `inspect_robot` | Inspect the session's robot against a season's size and weight rules, as `scrimmage inspect` does: built fresh from the session's config at its start pose, `season` like `--season`; each line in SI with its rule, the Not checked list and the advice, and with `[inspection]` the live session's breach notes ([docs/guide/inspection.md](../guide/inspection.md)). |
| `bench_check`, `bench_run` | Check or run a [component bench](../reference/bench.md) file: headlines, the side path picture and the pass contact sheet. No session needed; an open one is left alone. |
| `bench_sweep`, `bench_compare`, `bench_gallery`, `bench_focus` | Sweep a bench file's `[sweep]`, compare ideas with one piece, or write a folder's gallery page; `bench_focus` pins the numbers being discussed on the [Bench tab](../guide/bench-tab.md). |
| `bench_fit` | Fit a ball shooter idea for a robot: run it at several wheel speeds (and hood angles) and write the table a robot's `[shooter] fit` reads, as `scrimmage bench fit` does ([Fit for a robot](../reference/bench.md#fit-for-a-robot)). |
| `test_run`, `test_sweep`, `test_spread` | Run a [block test](../guide/test-tab.md) (`<name>.test.toml`) with no robot program, as `scrimmage test run` does; try one number in the test or the robot at several values; or try the floor ball at each placement of the test's `[setup] floor_spread`. Each run is kept beside the test file, where the Test tab can replay it. |

`run_scenario` uses the open session if its config matches the scenario's (the robot is restarted). With no session
open, or with one open on another config, it runs standalone in its own session, beside the open one: each robot
program has a NetworkTables address of its own ([Several simulations at once](../guide/drive.md#several-simulations-at-once)).
The result says which in its `mode` field (`"session"` or `"standalone"`). In a session, the session's speed is used (the result's `speed` field) and the scenario's `speed` is
ignored. Reports go to `runs/<scenario>-mcp` unless you pass `out_dir`.

**Units and language.** Tool results are in fixed units whatever the web app's Units setting: numbers are SI (meters,
kg, N, m/s) unless a key names its unit (`min_in`, `extension_m`), `run_scenario`'s check messages are in meters, the
bench headlines in m/s, N and meters, and the words of `test_run`, `test_sweep` and `test_spread` in inches and psi (a
drive's distance, a block whose `unit` is "m" and Setup's partner overlap in meters). Files written for people
(`report.md`, a bench run's `summary.txt` and pictures) follow the setting
([What never changes](../guide/settings.md#what-never-changes-machine-output)). Tool results are in American English
whatever the web app's Language setting, too; `report.md` and `summary.txt` follow it.

**Headless rendering.** `MUJOCO_GL` defaults to `egl` on Linux. On a machine without a GPU, install Mesa's software
renderer (`sudo apt-get install libosmesa6`) and set `MUJOCO_GL=osmesa`.

## Held sessions

A session holds the robot program between `advance` calls only in [lockstep](lockstep.md).

A robot with Phoenix 6 devices runs in real time, so the session can't pause it: the robot program, its Talons and
physics keep running between calls, and `advance(seconds)` waits until physics has moved on that far.
`session_status` reports `unpausable: true` with the warning "Phoenix 6 devices keep running between calls: this
session can't pause them", and the first `advance` result carries the same `warning`. Set the robot's mode (disabled,
say) before a long pause if it shouldn't keep driving.

A session the FRC Driver Station app drives (`real_ds=true`) runs in real time too, with the warning "the real Driver
Station keeps the robot running between calls: this session can't pause it"; there the app sets the mode
([the FRC Driver Station app](../guide/driver-station.md)).

Sessions' environment variables and troubleshooting are in [Sessions](sessions.md).
