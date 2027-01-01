# The tests

For people working on Scrimmage's own code. Install the test extras in a source checkout first:

```bash
pip install -e ".[dev,nt,mcp]"
pytest            # the whole suite, one test at a time: about 50 minutes on a fast desktop
python tools/test_local.py   # the whole suite in 8 shards at once, with CI's all-tests verdict (-n sets how many)
pytest --shard 2/4   # one CI shard's share of the test files, to reproduce a shard's failure
pytest -m java       # only the Java tests: they need WPILib 2027's JDK 25 (SCRIMMAGE_SKIP_JAVA=1 skips them)
```

## Running the whole suite locally

`tools/test_local.py` runs the shards side by side on this machine, each with its own pytest temp folder.

- The tests marked `java` or `freecad` run one at a time in one more process beside them: the Java tests build the
  examples in place, and FreeCAD's snap won't start in a shard's namespace.
- The other `realtime` tests time the wall clock, so they run last, on their own, once the rest have finished.
- On Linux each shard has a network of its own, so two robot programs can each serve NetworkTables on port 5810.
- Elsewhere (Windows) the shards share the network, and each gets a loopback address of its own instead (127.0.0.k, in
  `SCRIMMAGE_NT_HOST`), the first its simulations try. Each simulation takes a free loopback address of its own anyway
  (`scrimmage/simslots.py`, held across processes by lock files in the temp folder), and the robot programs Scrimmage
  starts serve NetworkTables on port 5810 there: RobotPy ones through Scrimmage's helper (`scrimmage/robotpy_nt/`),
  Java ones through the agent. The Java probe started without the agent serves on every address, so its test is
  marked `nt_any_address` and runs last, alone.
- Every run also gets `SCRIMMAGE_SIM_GROUP` (its name), so a simulation that runs alone (a real-DS or Phoenix 6 one)
  waits only for the simulations of its own run, not for the other shards'.
- The Driver Station's ports can't move, so the tests that use them take turns (a lock in `tests/fake_ds.py`).
- Each process's output goes to its own log, and the summary at the end is the **all tests** check's. The logs and
  reports stay; the pytest temp folders (hundreds of MB) are deleted when the run passes and kept when it fails.

On a 24-thread desktop the whole suite takes about 11 minutes this way; on an 8-thread Windows PC, about 30.

## CI

**CI runs the suite in shards.** Each Linux and Windows test job runs one share of the test files (`--shard K/N`,
balanced on the seconds per file in `tests/durations.json`), so a pull request is checked in about 20 minutes.

- The **all tests** check at the end is the one to look at before merging. It passes only when every job passed and
  every test file ran in exactly one shard. Its summary page lists failed tests by shard, every rerun and each shard's
  minutes.
- The Java tests run in their own jobs (`java` on Linux, `windows-java` for the Java kitbot on Windows); the shards set
  `SCRIMMAGE_SKIP_JAVA=1`.
- When the shards drift apart by more than a few minutes, refresh the times from a green run on main with
  `python tools/ci_durations.py --write` (it uses the GitHub CLI) and commit `tests/durations.json`.

Tests marked `browser` (headless Chromium) or `realtime` (the robot runs at wall-clock speed, as Phoenix 6 does, or the
test checks wall-clock pacing) get two reruns on CI, where `SCRIMMAGE_RERUN_FLAKY=1` is set; locally a failure is a
failure. A rerun is listed on the run's summary page: a test that needs one every week is a flake to fix, and gets a
`flaky-test` issue.

## What the tests need

- **Chromium**, for the browser tests (the app's tabs): `python -m playwright install chromium` (CI does this), or
  point `SCRIMMAGE_CHROMIUM` at an existing build. They skip themselves otherwise, and `SCRIMMAGE_SKIP_BROWSER=1` skips
  them on purpose (`pytest -m browser` runs only them). `SCRIMMAGE_REQUIRE_BROWSER=1` (set on CI) makes a missing
  browser a failure instead of a skip.
- **phoenix6**: the robotpy extra's `phoenix6` (27.0.0b1) has wheels for Python 3.12 or later on Linux with glibc 2.39
  or newer (manylinux_2_39), Windows and macOS.
- Tests that need a vendor library with no WPILib 2027 release (Grapple's LaserCAN, PathPlanner) skip, naming the
  vendor they wait for ([#290](https://github.com/Altainia/scrimmage/issues/290),
  [#291](https://github.com/Altainia/scrimmage/issues/291)).

The end-to-end tests launch the bridge and a robot program and check, among other things:

- The autonomous routine completes every step and finishes within tolerance of the intended pose.
- Physics keeps up with real time.
- A CAN shim round-trips `percentOutput` → torque → `position`, `velocity` and `busVoltage`.
- The limit-switch and potentiometer bindings reach robot code.
- REV SPARK MAX and SPARK Flex robots (Java and RobotPy) run unmodified, in lockstep, with REV's own simulated
  controllers ([REV robots](../guide/rev.md)).

`tests/test_docs_links.py` checks that every relative link in the repo's Markdown files points at a file that exists,
and every `#anchor` at a heading.

## Changing the lockstep extension's C++

After a change to `lockstep/src/scrimmage_lockstep.cpp` or `lockstep/CMakeLists.txt`, the Windows build in
`lockstep/scrimmage_lockstep/lib/win_amd64` must be refreshed, or `tests/test_lockstep_windows_dll.py` fails (its stamp,
`SOURCE.sha256`, records the source it was built from).

1. Push the change and wait for CI's `windows` job. It builds the extension from source and uploads it as the
   `lockstep-win-dll` artifact.
2. Run `python lockstep/tools/update_windows_dll.py`. It needs the GitHub CLI, `gh`, and takes the build only from a CI
   run on the commit you have checked out.
3. Commit the two files.
