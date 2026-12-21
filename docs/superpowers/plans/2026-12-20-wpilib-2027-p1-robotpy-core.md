# WPILib 2027 P1: RobotPy core, implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** RobotPy robot programs written for WPILib 2027 beta run under scrimmage on Linux and Windows, in lockstep,
with PWM drive, encoders, the onboard IMU, analog/digital inputs, pneumatics and the DS modes; CI green.

**Architecture:** RobotPy beta wheels come from a pinned mostrobotpy CI run via a small tool. The lockstep extension
moves to the 2027 HAL and gains a `ScrimmageIMU` SimDevice that feeds `HALSIM_SetIMU*`. Scrimmage's bindings and DS
frames move to the 2027 HALSim WebSocket keys. Robot programs in the repo move to the 2027 API. Vendor and Java tests
are skipped by name until their pieces land.

**Tech Stack:** Python 3.12-3.14, RobotPy 2027 beta (mostrobotpy run 50689351030), C++20 HALSIM extension, pytest,
GitHub Actions.

**Spec:** docs/superpowers/specs/2026-12-20-wpilib-2027-port-design.md (section P1, and "What the spike found").

## Global Constraints

- 2027 only: no code path that keeps 2026 RobotPy working.
- Python `requires-python = ">=3.12"`; CI Linux matrix 3.12 and 3.13; Windows 3.13.
- Lockstep entry-point group `robotpy_sim.2027`; loader function `load_extension`.
- WebSocket keys exactly as allwpilib `v2027.1-1.0-beta` `halsim_ws_core`: DS `>robotMode` int (0 unknown,
  1 autonomous, 2 teleop, 3 utility), `>opMode` string ("" none); PWM motors `SimDevice` `PWMMotorController[<ch>]`
  `<Throttle`; battery `Systemcore` `>vin_voltage`.
- `ScrimmageIMU` values in rad, rad/s, m/s^2: `>yaw`, `>angle_x`, `>angle_y`, `>angle_z`, `>rate_x`, `>rate_y`,
  `>rate_z`, `>accel_x`, `>accel_y`, `>accel_z`.
- Every skip names what it waits for: `vendor("rev"|"phoenix6"|"grapple"|...)` gives "waiting for <vendor>'s WPILib
  2027 release"; Java gives "Java moves to WPILib 2027 in P3".
- American spellings; new user-facing strings through `i18n.t`.
- Never `uv run` in the repo root; the worktree has its own `.venv`.

## Review Focus

1. A robot program that never creates an `OnboardIMU`: the `ScrimmageIMU` device still exists and nothing errors.
2. A PWM motor whose `PWMMotorController[n]` device has not appeared yet (the robot creates it late): command is 0,
   no KeyError.
3. A scenario file or MCP call that says mode "test": runs as utility, no validation error.
4. The bridge's physics task raising before a robot connects: the session ends with that error, not a 30 s
   "didn't connect".
5. A machine without the pinned artifacts for its platform (Windows wheels not built yet): the wheel tool says which
   artifact is missing and exits non-zero, before installing anything.

---

### Task 1: The 2027 environment and wheel tool

**Files:**
- Create: `tools/robotpy2027.toml`, `tools/robotpy_wheels.py`, `tests/test_robotpy_wheels.py`
- Modify: `pyproject.toml` (requires-python, extras), `lockstep/pyproject.toml` (pins, entry-point group)

**Interfaces:**
- Produces: `artifacts_for(lock: dict, system: str, python: str) -> list[str]` (artifact names),
  `pip_args(wheel_dir: Path) -> list[str]`, CLI `python tools/robotpy_wheels.py install [--dir D]` and
  `download --dir D`.

- [ ] **Step 1: Write the failing tests** in `tests/test_robotpy_wheels.py`:
  - `test_linux_313_gets_meson_other_and_pure`: with the real `tools/robotpy2027.toml`,
    `artifacts_for(lock, "Linux", "3.13") == ["pypi-meson-Linux-X64-3.13", "pypi-other-Linux-X64", "pypi-pure"]`.
  - `test_windows_313`: `["pypi-meson-Windows-X64-3.13", "pypi-other-Windows-X64", "pypi-pure"]`.
  - `test_unsupported_python_names_the_versions`: `artifacts_for(lock, "Linux", "3.11")` raises `SystemExit` whose
    text contains "3.12".
  - `test_pip_args_never_reach_pypi_for_robotpy`: `pip_args(d)` contains `--no-index` and `--find-links` with `d`,
    and `--reinstall`/`--force-reinstall`.
  - `test_missing_artifact_named_before_install` (Review Focus 5): `download` with a fake `gh` (monkeypatched runner)
    listing no Windows artifact exits non-zero naming `pypi-meson-Windows-X64-3.13`, and no install command ran.
- [ ] **Step 2: Run** `.venv/bin/pytest tests/test_robotpy_wheels.py -q` — Expected: FAIL (module missing).
- [ ] **Step 3: Implement.** `robotpy2027.toml`: `repo = "robotpy/mostrobotpy"`, `run = 50689351030`,
  `pythons = ["3.12", "3.13", "3.14"]`, per-system artifact patterns with `{py}`; the RobotPy packages to install
  (`robotpy`, `robotpy-hal`, `robotpy-wpilib`, `pyntcore`, `robotpy-wpimath`, `robotpy-halsim-ws`,
  `robotpy-halsim-ds-socket`, `robotpy-commands-v2`, `robotpy-native-wpihal`, ... as listed by the artifacts) and
  `robotpy-cli==2027.0.1b2` from PyPI. `download` runs `gh run download <run> -R <repo> -n <name> -D <dir>` per
  artifact after checking `gh api .../artifacts` lists all of them. `install` = download then
  `pip install --no-index --find-links <dir> --force-reinstall <packages>` (uv when present:
  `uv pip install --no-cache --reinstall`).
- [ ] **Step 4: Pins.** `pyproject.toml`: `requires-python = ">=3.12"`; `robotpy` extra and `dev` extra drop
  robotpy-rev/phoenix6/libgrapplefrc. `lockstep/pyproject.toml`: build requires and dependency
  `robotpy-native-wpihal>=2027.0.0a8.post1,<2028` / `robotpy-hal>=2027.0.0a8.post1,<2028`; group
  `robotpy_sim.2027`.
- [ ] **Step 5: Worktree venv.** `uv venv .venv -p 3.14`, `python tools/robotpy_wheels.py install`,
  `uv pip install -e ".[dev,nt,mcp,cad,bench]"`, then `playwright install chromium` if missing.
  Run `.venv/bin/python -c "import wpilib, hal, ntcore; print(wpilib.__version__)"` — Expected: `2027.0.0a8.post1`
  and `.venv/bin/python -c "import hal; print(hal.load_one_extension)"` works (beta, not PyPI a8).
- [ ] **Step 6: Run** the Task 1 tests — Expected: PASS. Commit.

### Task 2: Lockstep extension on the 2027 HAL, with ScrimmageIMU

**Files:**
- Modify: `lockstep/src/scrimmage_lockstep.cpp`, `lockstep/scrimmage_lockstep/__init__.py`,
  `tests/lockstep_probe/robot.py`, `tests/lockstep_probe/pyproject.toml`, `tests/test_lockstep_ext.py`
- Bump: lockstep version 0.8.0 -> 0.9.0; `scrimmage/session.py` `LOCKSTEP_VERSION` etc. to (0, 9, 0)

**Interfaces:**
- Produces: WebSocket device `("SimDevice", "ScrimmageIMU")` with the Global Constraints keys, created at extension
  init. `scrimmage_lockstep.load_extension()`.

- [ ] **Step 1: Write the failing tests** in `tests/test_lockstep_ext.py`:
  - port the existing tests to the 2027 probe (probe uses `__init__`, `robot_periodic`, `wpilib.Timer.get_timestamp`);
  - `test_imu_values_reach_onboard_imu`: the probe logs `OnboardIMU(FLAT).get_yaw()` and `get_gyro_rate_z()` each
    loop; the test sends `>yaw = 0.5`, `>rate_z = 1.25` to `ScrimmageIMU`, steps, and reads them back from the
    probe's console within 1e-9;
  - `test_imu_device_exists_without_an_imu` (Review Focus 1): a probe run that never creates an IMU still reports
    `ScrimmageIMU` and steps normally.
- [ ] **Step 2: Run** `.venv/bin/pytest tests/test_lockstep_ext.py -q` — Expected: FAIL (build/old API).
- [ ] **Step 3: Implement** the spike changes (headers `wpi/hal/...`, ns timing, enum spellings,
  `HAL_CancelNotifierAlarm(handle, true, &status)`), plus `ScrimmageIMU`: `HAL_SIM_VALUE_INPUT` doubles, a
  value-changed callback per value calling the matching `HALSIM_SetIMU{Yaw,AngleX,..,GyroRateX,..,AccelX,..}`.
  `__init__.py`: `load_extension`, `hal.load_one_extension`.
- [ ] **Step 4: Run** `uv pip install --no-cache --no-deps --no-build-isolation --reinstall ./lockstep` then the
  tests — Expected: PASS. Commit.

### Task 3: Bindings on the 2027 WebSocket keys

**Files:**
- Modify: `scrimmage/bindings.py` (MotorBinding PWM, GyroBinding), `scrimmage/hal_drive.py`, `scrimmage/world.py:517`,
  `scrimmage/bridge.py:79-81`, `scrimmage/assembler/test_session.py`, `scrimmage/parts/ids.py`,
  `scrimmage/assembler/templates.py:80-126`, `tests/fake_robot.py`, `tests/fake_robot_main.py`
- Test: the existing binding/world/bridge tests plus new cases in `tests/test_bindings_2027.py`

**Interfaces:**
- Produces: motor `pwm = <ch>` reads `("SimDevice", f"PWMMotorController[{ch}]")` `<Throttle`; gyro
  `onboard = true` writes `("SimDevice", "ScrimmageIMU")` with `>yaw` (rad, CCW+, unwrapped from 0), `>angle_z`
  (same), `>rate_z` (rad/s), `>angle_x/_y` and `>rate_x/_y` from the body attitude, `>accel_*` 0 except
  `>accel_z = 9.81`; battery `("Systemcore", "")` `>vin_voltage`.

- [ ] **Step 1: Write the failing tests** in `tests/test_bindings_2027.py`:
  - `test_pwm_motor_reads_throttle`: hal has `PWMMotorController[0]` `<Throttle 0.5` -> `read_command == 0.5`;
  - `test_pwm_motor_before_device_appears_is_zero` (Review Focus 2);
  - `test_onboard_gyro_writes_scrimmage_imu`: a body turned +30 deg -> `>yaw` = `math.radians(30)` within 1e-9;
  - `test_battery_goes_to_systemcore`: `World` updates contain `("Systemcore", "", {">vin_voltage": ...})` and no
    `RoboRIO`;
  - `test_builtin_types_are_2027s`: `BUILTIN_WS_TYPES` has `Systemcore`, `DutyCycle`, `Gyro`; not `RoboRIO`, `AO`,
    `Relay`, `dPWM`, `Accel`.
- [ ] **Step 2: Run** them — Expected: FAIL.
- [ ] **Step 3: Implement.** `device` gyros (named SimDevice gyros, e.g. vendor ones) keep working; `onboard = true`
  is the new choice and the config templates use it. `hal_drive.py` and the fake robot write the 2027 keys.
- [ ] **Step 4: Run** the new tests and `tests/test_bindings*.py tests/test_world*.py tests/test_bridge.py
  tests/test_hal_drive*.py` — Expected: PASS (update pinned 2026 key expectations in those tests). Commit.

### Task 4: DS modes: robotMode, opMode and "utility"

**Files:**
- Modify: `scrimmage/driverstation.py`, `scrimmage/assembler/live.py`, `scrimmage/mcp_server.py:246`,
  `scrimmage/scenario.py` (mode validation), static `drive.js`, `scenario.js`, `steps.js`, `report.js`,
  `scrimmage/locales/en-GB.json`
- Test: `tests/test_driverstation.py` (or the existing DS test file), `tests/test_scenario*.py`

**Interfaces:**
- Produces: `MODES = ("disabled", "auto", "teleop", "utility")`; `normalize_mode(m: str) -> str` maps "test" to
  "utility"; DS frame `{">enabled", ">robotMode", ">opMode": "", ">ds", ...}` with no `>autonomous`/`>test`;
  `real_ds_report` reads `>robotMode` (falls back to nothing else).

- [ ] **Step 1: Write the failing tests:** `test_frame_uses_robot_mode` (auto -> 1, teleop -> 2, utility -> 3,
  disabled -> `>enabled` false with the last mode), `test_frame_has_no_old_mode_keys`,
  `test_test_mode_is_utility` (Review Focus 3: scenario step `mode = "test"` validates and runs as utility; MCP
  `set_mode("test")` accepted), `test_real_ds_report_reads_robot_mode`.
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement**; the UI shows "Utility"; i18n strings via `t(...)` and the locale file
  (`scrimmage i18n check` passes).
- [ ] **Step 4: Run** the DS, scenario, live and i18n tests — Expected: PASS. Commit.

### Task 5: Scrimmage's own RobotPy calls, the physics-task error, the odometry topic

**Files:**
- Modify: `scrimmage/nt_reader.py`, `scrimmage/bridge.py` (`_physics`), `scrimmage/session.py` (`_wait_ready`),
  `scrimmage/config.py:21` (`DEFAULT_ODOMETRY`), `shims/python/ws_can_shim.py`
- Test: `tests/test_nt_and_recorder.py`, `tests/test_session.py`

- [ ] **Step 1: Write the failing tests:** `test_physics_error_ends_the_session` (Review Focus 4: a Bridge whose
  `_setup_nt` raises `RuntimeError("boom")` makes `Session` start fail within 5 s with "boom" in the message);
  `test_nt_link_publishes_ground_truth` runs on 2027 pyntcore (existing test, now failing on the camelCase calls).
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement:** snake_case calls; `_physics` stores its exception and sets `done`; `_wait_ready` raises
  it. Find the 2027 Field2d topic by running the ported kitbot (Task 6 can supply it; until then check
  `telemetry.log("Field", field2d)` with `nt_list`) and set `DEFAULT_ODOMETRY` to it; update the three configs'
  `odometry =` lines.
- [ ] **Step 4: Run** — Expected: PASS. Commit.

### Task 6: The repo's robot programs on the 2027 API

**Files:**
- Modify: `examples/robotpy_kitbot/robot.py`, `examples/robotpy_elevator_arm/robot.py`,
  `examples/robotpy_hubshift/robot.py`, `tests/{match_probe_py,pneumatics_probe_py,sensors_probe_py,can_robot}/robot.py`,
  each project's `pyproject.toml` (`robotpy_version`), `configs/kitbot.toml`, `configs/elevator_arm.toml`
  (`gyro = { onboard = true }`), `examples/robotpy_hubshift/hubshift.toml`, docs snippets that show these robots
- Test: `tests/test_e2e.py`, `test_examples_hubshift.py`, `test_match_robot_e2e.py`, `test_pneumatics_robot_e2e.py`,
  `test_sensors_robot_e2e.py` (non-vendor parts), `test_scenario_runs.py`

- [ ] **Step 1: Run** those tests — Expected: FAIL (2026 API).
- [ ] **Step 2: Port** each program (snake_case; `__init__` for `robotInit`; `*_start`; `QuadratureEncoder`;
  `wpilib_drivers.PWMSparkMax`; `OnboardIMU(FLAT)` with yaw in radians; `telemetry.log` for SmartDashboard;
  `wpimath` flat imports). The kitbot keeps its behavior: `scenarios/kitbot_auto.toml` passes unchanged.
- [ ] **Step 3: Run** the tests — Expected: PASS. Commit.

### Task 7: Vendor and Java skips

**Files:**
- Modify: `tests/conftest.py` (markers `vendor(name)`, `java` skip reason), the vendor/Java tests listed by
  `grep -l "rev\|phoenix6\|libgrapplefrc\|photon\|java_" tests/*.py`, `.github/workflows/ci.yml` (remove `java`,
  `windows-java`; `all-tests` needs)
- Test: `tests/test_vendor_skips.py`

- [ ] **Step 1: Write the failing test** `test_every_vendor_test_names_its_wait`: collect with `--collect-only -q
  -rs`-style run of the vendor-marked tests and assert each skip reason matches
  `waiting for (REV|CTRE Phoenix 6|Grapple|PhotonVision|Studica|AdvantageKit|PathPlanner)'s WPILib 2027 release` or
  `Java moves to WPILib 2027 in P3`.
- [ ] **Step 2: Run** — Expected: FAIL.
- [ ] **Step 3: Implement** the marker in conftest (skip at collection with the reason); mark the tests; remove the
  java CI jobs.
- [ ] **Step 4: Run** the whole suite in the worktree:
  `.venv/bin/pytest -q -x --ignore=tests/test_lockstep_windows_dll.py > /tmp/.../p1-suite.txt` and fix what's left.
  Expected: all pass or skip with a named reason. Commit.

### Task 8: CI, docs, Windows DLL

**Files:**
- Modify: `.github/workflows/ci.yml` (Python 3.12/3.13; `python tools/robotpy_wheels.py install` with `GH_TOKEN`
  in each test job; the import smoke test without vendors; `--expect linux-3.12=4`), `tools/ci_durations.py`/
  `tests/durations.json` only if keys name the Python version, `examples/ci/scrimmage.yml`, README (version line
  1125-1126, install, robot API notes), `docs/getting-started/install.md`, `docs/getting-started/run-your-robot-code.md`
- Then: `lockstep/scrimmage_lockstep/lib/win_amd64/*` via `python lockstep/tools/update_windows_dll.py` after the
  `windows-dll` job is green on HEAD.

- [ ] **Step 1:** push the branch, open a draft PR, watch CI (`gh pr checks <n> --watch`).
- [ ] **Step 2:** if the pinned run has no Windows wheels yet, rule: pin a later run that has them, or hold the PR
  until they appear (ledger it).
- [ ] **Step 3:** refresh the DLL, commit, CI green.
- [ ] **Step 4:** whole-branch review, fixes, merge on green.
