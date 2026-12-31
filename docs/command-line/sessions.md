# Sessions: environment and troubleshooting

A session is one simulation with one robot program, as the Drive tab, an [agent](agents.md) or the
[Python API](python-api.md) runs it. These settings and fixes apply to all of them.

## Environment

- A session waits `SCRIMMAGE_NT_CONNECT_TIMEOUT` seconds (default 5) for the robot's NetworkTables to connect. If your
  robot is slow to start NT, raise it; if it never connects, NT reads are empty and a warning is logged.
- Sessions that launch the robot bind to `127.0.0.1` and tell the robot to connect there. In attach mode
  (`attach=true` in MCP or Python) Scrimmage listens on `localhost:3300`, so start your robot program after it.
- `MUJOCO_GL` picks the renderer for pictures: `egl` (the default on Linux) or `osmesa` on a machine without a GPU.

## One simulation at a time

- **One robot** per session, the same as Synthesis ([#205](https://github.com/Altainia/scrimmage/issues/205)). An MCP
  server runs one session at a time.
- **Robot programs side by side.** Scenario runs and sessions run side by side on one computer, each robot program
  serving NetworkTables on port 5810 at a loopback address of its own (127.0.0.1, then 127.0.0.2, ...): a session's
  status says which (`nt_address`). A session the FRC Driver Station app drives, a robot with Phoenix 6 devices, an
  attached session, and a RobotPy or Gradle command Scrimmage can't move run alone; on macOS (only 127.0.0.1) every
  one does ([Several simulations at once](../guide/drive.md#several-simulations-at-once)). The MCP server's
  `run_scenario` with another config runs in a standalone session beside the open one.
- **NT values lag at `--speed max`.** Scenario checks that read NetworkTables hold the simulation briefly to let them
  settle ([NetworkTables timing](scenarios.md#checks)).

## Troubleshooting

- **The robot program crashed.** The session reports `the robot program exited (code N)`, and the traceback is in the
  console (`get_console`, `robot.log`, or the terminal with `serve --launch`). Fix the code and call `restart_robot`
  (MCP or Python); in a scenario, the step is cut short and the run fails.
- **GL or "could not create context" errors when taking screenshots:** set `MUJOCO_GL=osmesa` (needs `libosmesa6`) on a
  machine without a GPU, or `egl` with one. MuJoCo writes `MUJOCO_LOG.TXT` in the working folder when it warns about
  GL.
- **Port 3300 in use:** another Scrimmage is running. Stop it, or pass `--port` to `serve`. If you change `--port`, set
  `HALSIMWS_PORT` for the robot program to match (for example
  `HALSIMWS_PORT=3301 python -m robotpy sim --ws-client ...`).
