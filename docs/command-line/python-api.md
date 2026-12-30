# The Python API

The same sessions the [agents](agents.md) use are available from Python, for your own scripts and tests:

```python
import asyncio
import scrimmage                      # import this BEFORE mujoco (see below)
from scrimmage.session import Session

async def main():
    s = Session("configs/kitbot.toml", speed=None)   # speed=None: as fast as possible
    await s.start()                    # launches the robot program from [robot_program]
    s.set_mode("auto")
    await s.advance(5.0)
    print(s.state())                   # pose, speed, battery, motors, joints
    open("top.png", "wb").write(s.screenshot("top"))
    await s.stop()

asyncio.run(main())
```

`Session` takes the same choices as the MCP tool `start_session`: `attach`, `viewer`, `speed`, `sim_mode` and
`real_ds`. Its errors are `SessionError`, which carries the simulated time (`t`) and the robot's last console lines
(`console`).

**Import order.** `import scrimmage` sets `MUJOCO_GL=egl` on Linux when you haven't, and that has to happen before
`mujoco` is imported. If you import `mujoco` first and then render, you can get a GL error. In that case set `MUJOCO_GL`
yourself (`export MUJOCO_GL=egl` or `osmesa`).

Sessions' environment variables and troubleshooting are in [Sessions](sessions.md). Held sessions and real-time robots
behave as in [Held sessions](agents.md#held-sessions).
