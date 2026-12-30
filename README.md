# Scrimmage: try FRC mechanisms and run your real robot code in simulation

Scrimmage is a robot simulator for FRC teams. Students and mentors use it in a web app on their own computer:

- **Try a mechanism idea** with game pieces before anyone builds it: wheels, hoods, bars and ramps, with a picture of
  where every piece went.
- **Bring your CAD in** and turn it into parts with weights, joints and motors.
- **Test a mechanism on a robot** with blocks (spin a motor, wait, check), with no robot code, and watch the replay.
- **Run your team's real robot code** (Java or Python, WPILib 2027) on a simulated robot, and drive it from the
  keyboard or a gamepad.
- **Check your autos automatically**, on your computer or in CI, so a change that breaks one is caught before the
  robot finds it.

The simulated robot has motors, wheels, gravity, friction, collisions and a battery that sags, so it slips, stalls and
tips like a real one. Your robot code doesn't change: it talks to Scrimmage as it would talk to the real robot's
hardware.

![The Drive tab: Driver Station, live 3D view and readouts](docs/img/drive.png)

## Install

**Windows (10 or 11, 64-bit):** download `ScrimmageSetup-<version>.exe` from the
[Releases page](https://github.com/Altainia/scrimmage/releases) and run it. It brings everything it needs and doesn't
need an administrator. Then open **Scrimmage** from the Start menu.

**Linux, or to work on Scrimmage itself:** you need Python 3.12 or newer and git.

```bash
git clone https://github.com/Altainia/scrimmage.git
cd scrimmage
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[robotpy,nt,mcp]"          # or just `pip install -e .` for the mechanism bench
python tools/robotpy_wheels.py install      # RobotPy 2027 and the lockstep extension, to run robot code
scrimmage edit                              # opens the app in your browser
```

[Install Scrimmage](docs/getting-started/install.md) walks through both, step by step, with what works on which
computer.

## Where to start

Pick the guide for what you want to do. Each is a few steps, and each step says what you should see.

| I want to... | Guide |
|---|---|
| See whether a mechanism idea works | [Try a mechanism idea](docs/getting-started/try-a-mechanism.md) |
| Try a mechanism on a robot with blocks | [Test a mechanism with blocks](docs/getting-started/test-a-mechanism.md) |
| Turn our CAD into parts | [Bring your CAD in](docs/getting-started/bring-your-cad-in.md) |
| Run our robot code, and drive it | [Run your robot code](docs/getting-started/run-your-robot-code.md) |
| Check automatically that our autos still work | [Test your robot code](docs/getting-started/test-your-robot-code.md) |

[Getting started](docs/getting-started/README.md) explains the words you'll see.

## The docs

[The docs index](docs/README.md) lists every page, grouped by who it's for: a page for each tab of the app, topics such
as climbing, terrain and sensors, the file formats, the command line (CI, agents, the Python API), and notes for
maintainers. [Limits](docs/guide/limits.md) lists what Scrimmage doesn't do.

## Contributing

Work is tracked in [GitHub issues](https://github.com/Altainia/scrimmage/issues), not in the docs. Labels say where an
issue is (`bench`, `part`, `test`, `robot`, `drive`, `measure`, `ci`), which computers it concerns (`windows`, `linux`,
`macos`), and what kind it is (`gui-gap` for a task only the command line can do, `fidelity`, `vendor-wait`,
`flaky-test`, `low-priority`). To work on the code, see [the tests](docs/maintainers/tests.md) and
[the code layout](docs/maintainers/code-layout.md).

## License

BSD 3-Clause; see [LICENSE](LICENSE). The FreeCAD add-on carries the same license in `freecad/Scrimmage/LICENSE`, and
the vendored three.js keeps its own MIT license in `scrimmage/assembler/static/vendor/`.
