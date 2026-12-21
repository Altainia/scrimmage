# WPILib 2027, P2: field frame at scrimmage's edges — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** every field position a person or robot program gives scrimmage, or reads from it, is in WPILib 2027's
field frame (origin at the field center, turned 180° from 2026's), while the MuJoCo world keeps the 2026 corner frame.

**Architecture:** one module, `scrimmage/fieldframe.py`, holds the transform and the field-size lookup. Each edge
(config start poses, scenario pose checks, Session pokes and state, NT truth/balls/odometry, reports, the web app)
converts through it; internal geometry (ranges, terrain, CAD, bench, named range starts) is untouched. A guard test
lists the edges.

**Tech Stack:** Python 3.12+, pytest, vanilla JS in `scrimmage/assembler/static`, Playwright browser tests.

**Spec:** docs/superpowers/specs/2026-12-20-wpilib-2027-port-design.md (section P2, and "Calls made by Claude").

## Global Constraints

- Transform (spec, checked on 2026-rebuilt-welded tags 1-3): `x27 = L/2 - x26`, `y27 = W/2 - y26`, `yaw27 = yaw26 + 180 deg`.
- L, W are the loaded field's: a `[range]`'s `field_length`/`field_width`, else `parts.field.FIELD_LENGTH`/`FIELD_WIDTH` (16.54 x 8.07).
- The internal world keeps the corner frame: ranges, terrain, CAD imports, bench and named `[range] start`s don't move.
- Headings leave scrimmage normalized to (-180, 180].
- American spellings; user-facing strings go through `i18n.t`.

## Rulings made while planning

- Ruling: `robot_start` and `World.start_pose` hold world-frame poses; a user's `[robot] start_pose` and `[partner] start` are converted at parse — the internal readers (spread, Test-tab partner, `_apply_start_pose`) then need no change — cost if wrong: a second conversion somewhere places robots at the mirrored spot, which the e2e tests show at once.
- Ruling: Session (`state`, `set_pose`, `push`, `move_body`) converts, so MCP and the web app's live pokes share one edge — cost: none beyond the JS also speaking the field frame.
- Ruling: the web app keeps drawing the field as now (blue on the left); its labels, readouts and boxes show field-frame numbers, computed in JS from the floor rectangle's center (the JS has no L/W, and the center is all the transform needs) — cost if wrong: a field whose floor geom isn't centered on (L/2, W/2) shows offset labels; every built-in field is centered.
- Ruling: run.csv's truth columns and the top view's odometry trace fix today's frame mix: run.csv writes both in the field frame; the top-view trace converts odometry into the world frame — cost: run.csv truth columns change meaning for anyone who compares an old file.
- Ruling: AprilTag layout files stay the corner-frame 2024/2026 JSON scrimmage ships; a 2027 center-origin layout file is not read yet (documented) — cost: a team that drops in a 2027 layout gets tags in the wrong place until a later change.
- Ruling: robot programs in examples/ whose constants state field positions (kitbot START_POSE, java_swerve START_POSE, java_fastmode starts/hubs and PathPlanner files) are rewritten in the 2027 frame here, even the Java ones P3 also touches — cost: a rebase conflict between P2 and P3, solved by hand.

## Review Focus

- A `[range] start` (named) pose must not be converted: it is world geometry. A robot given both a named start and a Test-tab partner must still get the partner ahead of it.
- A field with `[range] field = {length, width}` different from the default (ranges/2024.toml, 16.541 x 8.211) must convert with its own size.
- A pose check given only `x`, or only `heading`, still checks just that coordinate after conversion.
- `set_pose` followed by `get_state` returns the pose that was set for an MJCF robot (a parts robot reports its root body, offset as today).
- Ball quaternions on `/MuJoCo/Balls` turn 180° about z with the frame, not just their positions.

---

### Task 1: `scrimmage/fieldframe.py`

**Files:**
- Create: `scrimmage/fieldframe.py`
- Test: `tests/test_fieldframe.py`

**Interfaces:**
- Produces:
  - `Size = tuple[float, float]` (L, W)
  - `DEFAULT_SIZE: Size` = `(FIELD_LENGTH, FIELD_WIDTH)`
  - `to_field(x, y, heading_deg, size) -> (x, y, heading_deg)`; `to_world(...)` likewise (the transform is its own inverse apart from heading normalization).
  - `point_to_field(x, y, size) -> (x, y)`, `point_to_world` likewise; `vector_to_field(vx, vy) -> (-vx, -vy)` (also to world); `heading_to_field(deg)`/`heading_to_world(deg)` (+180, normalized to (-180, 180]).
  - `quat_to_field(w, x, y, z) -> (w, x, y, z)` = 180° about z premultiplied: `(-z, -y, x, w)`.
  - `size_of_range(rng) -> Size` (a `testrange.spec.Range` or `None` → default).
  - `field_size(world) -> Size`: `world.parts.range` if present, else `DEFAULT_SIZE`.
  - `size_for_config(cfg, cfg_dir) -> Size`: the size the config's `[range]` gives (via `parse_range_section`), else default.

- [ ] Step 1: tests: round trip `to_world(*to_field(p, s), s) == p` for several poses and two sizes; `to_field(0, 0, 0, (16.54, 8.07)) == (8.27, 4.035, 180)`; `to_field(8.27, 4.035, 90, ...) == (0, 0, -90)`; heading 0 → 180 (not -180); `quat_to_field(1,0,0,0)` is yaw 180; composing with a yaw-q quaternion gives yaw+180; `field_size` of a stub world with/without `parts.range`.
- [ ] Step 2: run, watch fail (module missing). Step 3: implement. Step 4: pass. Step 5: commit.

### Task 2: start poses (config, partner, editor)

**Files:** modify `scrimmage/parts/assemble.py` (`_start`), `scrimmage/world.py` (start_pose), `scrimmage/parts/partner.py` (`[partner] start`), `scrimmage/blocks/run_setup.py` (`setup_partner` writes the field frame), `scrimmage/assembler/edits.py` (`_pose` bounds: `-L/2..L/2`, `-W/2..W/2`, error words "meters from the field's center"), `scrimmage/assembler/app_code.py` (`_start`/`_named_starts` report field frame), `scrimmage/server_common.py` (`start_sentence`: blue side is `x > 0` in the field frame), `scrimmage/assembler/recorder.py` (recorded start comment), `scrimmage/live.py` `record_start`.
**Tests:** `tests/test_fieldframe_edges.py` (new, one test per edge in this task) and the existing tests that break.

- [ ] Tests first: a parts robot with `start_pose = [-6.27, 0, 180]` lands at world (2.0, 4.035, 0) (root frame); with ranges/2024.toml's field the same field pose lands at (8.2705-(-6.27)…) computed from 16.541 x 8.211; a named `[range] start` is not converted; an MJCF robot's `_apply_start_pose` puts the chassis at the world pose; a Test-tab partner `ahead_in` lands ahead of the robot in the world; `set_start` accepts `[0, 0, 0]` (center) and refuses `[9, 0, 0]` on the default field; `/api/robot/state` `start.pose` for a named start is in the field frame.
- [ ] Implement; fix the tests that computed start_pose from world geometry by wrapping with `fieldframe.to_field`; commit.

### Task 3: Session, MCP and NetworkTables

**Files:** `scrimmage/session.py` (`state()` pose; `set_pose`, `push` direction, `move_body` x/y/yaw; top-view path overlay converts odometry to world), `scrimmage/nt_reader.py` (`publish_truth`, `publish_balls` positions + quaternions, `odometry()` stays raw — callers decide), `scrimmage/bridge.py` (`_log_row`: run.csv truth columns in field frame), `scrimmage/recorder.py` (odometry converted to world when sampled), `scrimmage/mcp_server.py` docstrings ("WPILib 2027 field frame: origin at the field's center, +x toward the blue wall").
**Tests:** add to `tests/test_fieldframe_edges.py`: Session set_pose(0,0,0) puts an MJCF robot at world (L/2, W/2, 180); get_state round-trips it; push direction 0 pushes toward world −x; move_body converts; `publish_truth` writes the field-frame Pose2d; a ball's Pose3d position and quaternion are converted; the recorder's odometry path is in world coordinates.

- [ ] Tests first, watch fail, implement, run affected suites (test_session, test_mcp*, test_nt*, test_world_pokes, test_live*), commit.

### Task 4: scenario checks and reports

**Files:** `scrimmage/checks.py` (`PoseCheck`: compare the field-frame truth with the field-frame target; messages and `measured`/`expected` in the field frame; `OdometryErrorCheck`: compare in the field frame, truth converted), `scrimmage/scenario_runner.py` (tipped note, ball table), `scrimmage/testrange/runtime.py` / `balls.py` (`robot_pose`, `robot_velocity`, `last_pos` reported in the field frame), `scrimmage/blocks/run_notes.py`, `scrimmage/render.py` (free camera `lookat` and azimuth given in the field frame), `scrimmage/terrain/monitor.py` (no change if the note converts).
**Tests:** a PoseCheck with only `x` given; heading wrap (target 180, measured -179 passes); odometry_error with matching field-frame odometry gives ~0; ball rows report converted points; free camera lookat (0,0,0) looks at the field center.

- [ ] Tests first, watch fail, implement, commit.

### Task 5: web app

**Files:** `scrimmage/assembler/static/fieldpick.js` (export `fieldFrame(geom)` returning `{toField(x, y, deg), toWorld(x, y, deg)}` from the floor rectangle's center; grid labels and axis legend in the field frame), `minifield.js`, `drive.js` (`onSetPose`, push direction, object moves), `readouts.js` (already field frame from `state.pose`: no change expected), `code_start.js` (boxes and hint text: "x, y from the field's center; 0° faces the blue wall"), `fieldpick.js` scenario picker (pose checks read/written in field frame), `step_editor.js` (defaults `{x: 0, y: 0}` now mean center: fine), `report.js` (reads converted report values: no change), `index.html` push title, i18n strings for the changed words.
**Tests:** the browser tests that pick on the field (test_assembler_browser, test_robot_code_browser, drive_browser, scenario picker tests) updated to field-frame numbers; a new browser test: picking the field's center in the start picker writes `start_pose = [0, 0, …]`.

- [ ] Tests first, watch fail, implement, commit.

### Task 6: the guard test

**Files:** `tests/test_fieldframe_guard.py`.
- Lists the edge functions (by module and qualified name) and asserts each one's source references `fieldframe`; and scans `scrimmage/mcp_server.py` tool signatures plus `live.py`'s `_parse_cmd` command names for pose-taking parameters (`x`, `y`, `heading*`, `yaw*`, `direction_deg`, `lookat`) and fails if one belongs to a tool or command not in the edge list.
- [ ] Write it, check it fails when an edge's conversion is removed (temporarily), commit.

### Task 7: configs, scenarios, examples and docs in the 2027 frame

**Files:** the 7 configs with `[robot] start_pose`, the 4 examples with active `start_pose`, the `*-standin.toml` template comment and `assembler/templates.py`, the 8 scenarios with pose checks, tests/scenarios/*.toml, examples/robotpy_kitbot/robot.py, examples/java_swerve Constants.java (+ configs/swerve.toml comment), examples/java_fastmode RobotContainer.java starts and Shooter.java hubs, java_fastmode PathPlanner `.path`/`.auto` files (a one-off script converts anchors, control points and rotations), docs (README, parts.md, test-range.md, getting-started/*, sensors.md PhotonLib section → 2027 layout, mcp wording).
- [ ] Convert with a throwaway script using `fieldframe.to_field`, run the e2e tests that drive those configs (kitbot, swerve, maxswerve_py, elevator_arm, fastmode where runnable), commit.

### Task 8: whole suite

- [ ] Full suite (`.venv/bin/python -m pytest -n auto -q`), fix what breaks, final review, PR stacked on P1.
