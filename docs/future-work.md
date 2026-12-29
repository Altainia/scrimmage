# Future work

Things Scrimmage doesn't simulate yet that would be worth adding. None of them is built. Rough edges found while writing
the getting-started guides are in [usability-future-work.md](usability-future-work.md).

## CAN bus contention

Every CAN device answers at once, however many share a bus. Simulating bus load (how full each bus is) and latency
(how late commands and readings arrive) would show a team what moving devices to another bus buys them.

## CAN bus faults

A CAN bus can't come unplugged or fail in Scrimmage. A fault injected mid-match (a whole bus, or everything past a break
in it, going quiet) would let a team try how its robot code notices and copes. Scrimmage has no fault injection of any
kind today.

## Electrical faults

- A breaker tripping, so a motor or a module loses power partway through a match.
- A loose power wire, cutting power on and off.
- Brownout enforced. Today it is reported, not enforced: the robot code sees the battery voltage, but outputs aren't
  disabled below 6.8 V as a real controller would (see the README's
  [Limits of this prototype](../README.md#limits-of-this-prototype)).

## When the vendors release for WPILib 2027

Scrimmage runs on WPILib 2027, and some vendor libraries had no 2027 release when it moved (checked 2026-12-29). What
uses them waits, and the docs say what it did on WPILib 2026. When a vendor releases, this is what to bring back and
which pages to change. The tests that wait are marked `@pytest.mark.vendor("<name>")` and skip, naming the vendor.

**PathPlanner** (PathPlannerLib; Java and RobotPy)
- `examples/java_fastmode` is still a WPILib 2026 (GradleRIO 2026) project, and Scrimmage refuses to start it, naming
  its vendors. Port it to 2027 (its other vendors, Phoenix 6, AdvantageKit and Studica, have 2027 betas).
- The configs that run it say "WAITS for PathPlanner" at the top: `configs/fastmode.toml`, `fastmode_bump.toml`,
  `fastmode_phoenix.toml`, `fastmode_range.toml`, `fastmode_range_fit.toml`, `fastmode_range_phoenix.toml`; and the
  scenarios on them, `scenarios/fastmode_*.toml` (the BUMP ones included).
- The tests marked `vendor("PathPlanner")`: `tests/test_fastmode_e2e.py`, `test_range_e2e.py`, `test_terrain_e2e.py`,
  and in `tests/test_java_e2e.py` the Tuner X swerve project (CTRE's sample carries a PathPlanner alpha whose
  vendordep GradleRIO 2027 refuses; check which way "forward" drives once it builds).
- [fast-mode.md](fast-mode.md): its timings were measured on WPILib 2026; measure them again. README's Java section
  says what waits.
- Installer: `robotpy-pathplannerlib` in `WAITING_VENDORS` (`tools/installer/postinstall.py`).

**Grapple** (libgrapplefrc, the LaserCAN; Java and RobotPy)
- Port `lockstep/scrimmage_lockstep/grapple.py` to 2027's snake_case HAL names (its docstring lists them), and the Java
  agent's ScrimmageGrapple if the 2027 API changed.
- Put the LaserCANs back in `tests/java_probe` and `tests/distance_probe_py`, with the checks the tests marked
  `vendor("Grapple")` name (`tests/test_java_e2e.py`, `test_distance_py_e2e.py`, `test_lockstep_grapple.py`).
- `LaserCAN:<id>@<bus>`: a LaserCAN's ID takes no bus yet (`scrimmage/canbus.py` refuses one). Make it work like the
  other CAN devices.
- [sensors.md](sensors.md) (its LaserCAN parts say they are as on WPILib 2026) and README's CAN bus and install notes.
- Installer: `libgrapplefrc-py` in `WAITING_VENDORS`.

**PhotonLib** (Java and RobotPy)
- [sensors.md](sensors.md)'s camera snippets match PhotonLib v2026.3.4. Check them against the 2027 release
  (`addAprilTags` takes a WPILib `Field`; Java packages move to `org.wpilib.*`).
- Installer: `photonlibpy` in `WAITING_VENDORS`.

**Studica NavX3, Java**
- robotpy-navx has a 2027 beta, so a NavX3 works for RobotPy robots; there is no Java vendordep for 2027 yet, and a
  Java robot that binds one is told so. With it, add a Java probe like `tests/navx_probe_py` and change
  [parts.md](parts.md)'s NavX3 note.

**Choreo** has no 2027 release either; nothing in Scrimmage uses it yet.

## Pneumatics hubs on several CAN buses

A PCM or Pneumatic Hub is told apart by its module number only. WPILib 2027 takes a bus when the robot code makes one,
but its simulation data is keyed by module number, so the same number on two buses collides in WPILib itself. This needs
WPILib's simulation to key hubs by bus first.
