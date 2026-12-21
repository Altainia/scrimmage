# WPILib 2027 P4: Driver Station (opmodes) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A WPILib 2027 robot program built on OpModeRobot runs in scrimmage: scrimmage's Driver Station selects one
of the opmodes the robot reports, from MCP, scenarios and the Drive tab. The real-DS reports name the opmode.

**Architecture:** The robot reports `<opModes` (a list of {id, name, group, description, robotMode}) on its
("DriverStation", "") HALSim device, and a DS selects one by sending `>opMode` with the id as a string (allwpilib
v2027.1-1.0-beta `simulation/halsim_ws_core/.../WSProvider_DriverStation.cpp`). `driverstation.pick_opmode` resolves
a mode plus an optional opmode name against that list; `DriverStationState` remembers the choice and sends its id.

**Tech Stack:** Python 3.12+, RobotPy 2027 beta, HALSim WebSocket, the web app's plain JS.

**Spec:** docs/superpowers/specs/2026-12-20-wpilib-2027-port-design.md (P4).

## Global Constraints

- WPILib 2027 only. American spellings in code and docs; en-GB entries go in scrimmage/locales/en-GB.json.
- Every user-facing string goes through `t()` / i18n like its neighbors.

## Rulings made while planning

- **The FRC DS link is not faked on Linux.** The spec expected the 2027 DS packet format in allwpilib's beta source.
  It isn't there: `halsim_ds_socket` hands the link to mrclib, a closed library, which refuses the 2026 format
  ("Rejected unsupported V1 (NI DS) UDP packet"). The only public description I found is a third-party DS's notes
  from disassembly. With the DS socket loaded, the robot reads its DS data from mrclib (setting HAL sim data in the
  robot program doesn't reach it, checked), and mrclib's NT server (port 6810) carries match info and opmodes but
  not the control word (checked). So the real-DS end-to-end tests stay skipped with the reason "the FRC Driver
  Station 2027 link is checked by hand (its protocol is in mrclib, which isn't published)", and the link goes on
  the hands-on Windows checklist in docs/driver-station.md. Reverse-engineering mrclib is the owner's call.
- **Choosing an opmode:** a mode with exactly one opmode of that robotMode picks it; with several, set_mode needs a
  name and says which exist; a robot that reports none (TimedRobot) gets `>opMode ""` as before. Disabling keeps the
  selection (a real DS keeps it). An opmode name implies its mode, so `set_mode("auto", opmode="Left side")` and
  the Drive tab's picker agree.

## Review Focus

1. A TimedRobot program (no `<opModes`) behaves exactly as before: `>opMode ""`, set_mode("auto") works.
2. The robot restarts (restart_robot): the selection is kept by name and resolved against the new list.
3. An opmode name that the robot doesn't have, or of another mode, is refused with the names it has.
4. Disabled then enabled again: the same opmode runs (the robot creates a fresh instance, per WPILib).
5. Real DS: the report's `opmode` is the name, or None when the id is "0"/"" or unknown.

---

### Task 1: pick_opmode and DriverStationState

**Files:** Modify scrimmage/driverstation.py. Test tests/test_opmodes.py (new).

- `pick_opmode(options: list[dict], mode: str, name: str | None) -> dict | None` (ValueError with a translated
  message for an unknown name, a name of another mode, or several of the mode with no name).
- `DriverStationState.set_mode(mode, opmode=None, options=None)`; `opmode_name` kept; `frames()` sends the id of the
  kept name against `self.options` (refreshed by the bridge from the HAL report before each frame), "" if none.
- Tests: one auto → picked; two autos, no name → ValueError naming both; name of teleop for auto → ValueError;
  unknown name → ValueError; no options → None and `>opMode ""`; disabled keeps the id; options changing ids
  (restart) → the new id by name.

### Task 2: Session, MCP, live command, state

**Files:** scrimmage/session.py, scrimmage/bridge.py, scrimmage/mcp_server.py, scrimmage/assembler/live.py.

- `Session.set_mode(mode, opmode=None)`; state() gains `"opmode"` (name or None) and `"opmodes"`
  ([{name, group, mode}], the robot's list) for both scrimmage's DS and the real DS.
- MCP `set_mode(mode, opmode=None)`; the live `mode` command takes an optional `opmode` string.
- `real_ds_report` gains `"opmode"`.
- Test: tests/test_opmodes_e2e.py with tests/opmode_probe_py: the list shows up; auto with two autos refuses; auto
  "Right side" prints "opmode=Right side periodic"; teleop picks "Drive"; disable then teleop runs Drive again.

### Task 3: Scenarios

**Files:** scrimmage/scenario.py (STEP_KEYS gains "opmode", a string), scrimmage/scenario_runner.py, docs.

- Test: a scenario with an auto step naming "Left side" passes a console check; a bad name fails with the message.

### Task 4: Drive tab picker

**Files:** scrimmage/assembler/static/drive.js, index.html, locales.

- An "Opmode" select beside the mode buttons, filled from state.opmodes for the chosen mode, hidden when the robot
  reports none; choosing sends `{cmd: "mode", mode, opmode}`.
- Test: tests/test_drive_browser.py: with the opmode probe the select lists "Left side" and "Right side" for Auto,
  and choosing "Right side" shows it running.

### Task 5: Docs and skip reason

- docs/driver-station.md: opmodes; the hands-on checklist for the FRC Driver Station 2027 link.
- conftest's real_ds skip reason and tests/test_vendor_skips.py's REASON pattern updated.
