# Hand-offs between Bench ideas and the counted path (bench-on-robot piece 2c) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `[shooter] intake_part` and `[shooter] launcher_part` let a Bench idea on the robot be the counted path's start, its end, or both. A ball at an intake idea's first outlet is collected into the path, or waits there when the path is full. The path's last stage places its ball at a launcher idea's inlet. The launcher idea's first outlet records the exit as a launch.

**Architecture:** A new module `scrimmage/testrange/handoff.py` holds the two ports, which are resolved from the idea's `IdeaParts` when `parse_shooter` runs (they are frame-coordinate boxes and points on `<part>.frame`), and `IdeaLauncherFeed`, which stands in for the launcher at the end of `BallPath`. `BallPath` gains an outlet collect beside its intake-zone collect, and a hand-off object beside its shooter. With `launcher_part`, no launcher model is built (`RangeRuntime.shooter is None`), and the runtime steps the path itself. `IdeaWatch` learns two things. While the path refuses its outlet, a stall is waiting, not a jam. It also reports which balls came through which outlet in each step, so the runtime can log a launcher idea's exit as a launch.

**Tech Stack:** Python 3.11+, MuJoCo 4, numpy, pytest.

**Spec:** docs/superpowers/specs/2026-12-21-bench-on-robot-design.md, "Piece 2". This plan covers:
- **Hand-offs**: the paragraph and all its bullets;
- the "waiting for the path" note in **Ball states and notes**;
- "A launcher idea's ball leaves the robot physically ...".

It does not cover:
- **2d:** Aim and the Drive speed line;
- **Piece 3:** the GUI.

Builds on branch `bench-part` (piece 2b): `testrange/ideas.py` (IdeaContacts, IdeaWatch, IdeaPreload), `parts/bench_part.py`, `bench/build.py` IdeaParts.

## Global Constraints

- Two things step exactly as before, bit for bit: a robot without an idea, and a `[shooter]` without `intake_part`/`launcher_part`. Every existing range, ball-path, launcher and bench-part test passes unchanged: tests/test_range_ledger_golden.py, tests/test_range_ballpath.py, tests/test_range_launch.py, tests/test_bench_part_*.py, tests/test_bench_equivalence*.py (whatever 2b named it).
- Every user-facing string goes through `scrimmage.i18n.t`. Code values (keys, `[tables]`, `key = value`) are placeholders, as in shooter.py (`kind_setting="kind = ..."`). en-GB entries go in scrimmage/locales/en-GB.json only where a word from en-GB.spellings.json appears. tests/test_en_gb_catalog.py, tests/test_i18n_calls.py and `scrimmage i18n check en-GB` must pass.
- Use American spellings in code and docs.
- A message about a config key names the key (`[shooter] intake_part: ...`, through `_err`).
- Honesty rule:
  - "jam": only when a ball was seen to stall beside a turning shaft's wheel.
  - "waiting": a ball the counted path refused.
  - "left": a ball leaving anywhere but a hand-off point or outlet.
  - None of these take a ball out of play.
- Docs change in the same task as the behavior: docs/parts.md "### Bench ideas on a robot" and docs/test-range.md "## `[shooter]`" / "## Lanes, stages, the hopper and the intake".
- Test command (never `uv run`): `PYTHONPATH=$PWD:$PWD/tests /home/altainia/code/scrimmage/.venv/bin/python -m pytest -q -p no:cacheprovider <files>`

## Decisions this plan makes (my calls)

1. **Only a full path refuses an intake idea.** `[intake]` is refused with `intake_part`, so there is no pickup `rate`. Only a full path (`held() >= capacity`) refuses a ball. Reason: the spec refuses `[intake]` ("the idea's physics sets the pickup"), and `rate` is one of `[intake]`'s keys. The idea's own shapes space the balls.
2. **Several balls at the outlet.** Each step, every in-play ball of the shooter's kind whose center is in the first outlet box is collected while there is room, nearest the box's center first. Reason: the intake zone takes one per pickup only because of `rate`. Without `rate`, holding back a ball the path has room for would be a false wait.
3. **Lane.** A collected ball goes where the intake zone's goes today (`_store`: the emptiest lane, lowest index on a tie). Reason: the spec says "as the intake zone collects today". With one lane, this is the same as "the first lane".
4. **Waiting note.** The note is given once per wait episode, with its start time: `{part}: a ball is waiting at its outlet at {t} s; the hopper is full`. An episode is consecutive steps in which a ball sat in the outlet box and the path was full. Reason: this matches the jam note's "once per stall" and its `at {t} s`.
5. **Stalls during a wait.** While the path refuses an intake idea's outlet, no ball in that idea can be noted as jammed. Each step, the stall clock of every ball in it restarts. Reason: a backed-up queue stalls every ball behind the outlet, and the honest word for each one is "waiting". A real jam is still caught `jam_time` after the wait ends.
6. **Handed-off ball's state.** A ball handed to a launcher idea's inlet has no spin. If the inlet's `velocity` is zero, the ball moves with the robot only. Reason: the spec gives only a direction and the stage's speed. A counted stage has no spin model.
7. **Launcher keys refused.** With `launcher_part`, these are refused: `part`, `fit`, `setup`, `[wheels]`, `[hood]`. A `[[shooter.beam_break]] at = "launcher"` is also refused, with a pointer to a `[[sensor]]` beam on the idea's bodies. `[shooter.air]` stays (ball flight reads it, default preset `default`). `lanes` stays, for the lane count and the spacing check only (no launcher width to check against). Its default is `[0.0]`. Reason: the launcher model's entry doesn't exist. Lane positions still key `busy_lanes`, so they must stay distinct.
8. **Outlets and inlets required.** An `intake_part` idea needs an outlet, and a `launcher_part` idea needs an outlet and exactly `len(lanes)` inlets. Each is an error naming the key. Reason: the first outlet is the hand-off point, or the exit record.
9. **One idea per end.** `intake_part` and `launcher_part` can't name the same part. Reason: an idea with the path running from its own outlet to its own inlet has no meaning the spec gives.
10. **When an exit counts as a launch.** Only the `launcher_part` idea's first outlet records an exit as a launch. Ideas that are the whole path (no `[shooter]`) keep 2b's `idea_outlet` record, with `fired` unchanged. Reason: only `launcher_part` says which idea is the launcher, and the spec adds no other key.
11. **The exit record.**
    - `exit_speed` is the ball's speed when its center enters the box: the same number as `idea_exit_speed`.
    - `spin_rpm` is the backspin, ω·unit(v × ẑ) in rpm. It stays NaN for an exit within 1e-9 of vertical.
    - `robot_pose` and `robot_velocity` are as a launch logs them.
    - `hood_deg`, `shooter_rps` and `exit_slip` stay NaN.
    - `launcher_status = "launched"`.
    - Flight tracking (first hit, apex, nearest goal) re-arms from the exit.
    Reason: these are the fields "as a launch does today" that have a meaning here.
12. **Aim with a launcher idea.** `scrimmage launcher aim` / `testrange/aim.py load_model` refuses `launcher_part` with a clear message. Reason: Aim is piece 2d. Until then it must refuse, not crash on `shooter.part`.
13. **Wrong shooter kind.** With `kind = "disc"` or `"piece"`, the existing "unknown key ... for a disc shooter" refusal covers the new keys. Reason: ideas take only balls (bench_part.check_piece).

## Review Focus

1. **The robot moves during a hand-off.** A ball handed to a launcher idea's inlet while the robot drives or turns must move with the frame's point velocity at the inlet, plus the stage's speed along the inlet's direction. It must not be left behind. Task 4: `test_a_handed_off_ball_moves_with_the_robot`.
2. **Reset with a wait under way.** `World.reset` (or the bridge's reset when the robot connects) during a wait episode must clear the episode and its note. Task 3: `test_reset_clears_the_wait`.
3. **Reversed stages with an intake idea.** Reversing the first stage returns the ball to the hopper, as today. It never comes back out into the intake idea. Task 2: `test_reversing_keeps_a_collected_ball_in_the_hopper`.
4. **A ball that never reaches the outlet.** A handed-off ball that falls back out of the launcher idea is "left", not a launch: `fired` stays 0. Task 5: `test_a_ball_that_falls_out_of_the_launcher_idea_left`.
5. **A ball counted twice, or lost.** With both keys set, a ball passes from the intake idea through the path to the launcher idea. It must count as held exactly once at every step from the intake idea to its exit, never twice and never zero. Task 6: `test_both_ends_hold_the_ball_once_all_the_way`.

## File Structure

- Create `scrimmage/testrange/handoff.py`: `OutletPort`, `InletPorts` (frozen dataclasses), `outlet_port(...)`, `inlet_ports(...)` (parsing from the built idea), `IdeaLauncherFeed` (runtime).
- Modify `scrimmage/testrange/shooter.py`: SHOOTER_KEYS, the `ShooterConfig` fields, and the two branches in `parse_shooter`.
- Modify `scrimmage/testrange/ballpath.py`: the outlet collect, the `handoff` argument, and a `collect() -> bool` return.
- Modify `scrimmage/testrange/ideas.py`: `IdeaWatch.path_refused`, `IdeaWatch.exits`, and an `inlet_release` helper shared with IdeaPreload.
- Modify `scrimmage/testrange/balls.py`: `Balls.mark_released` (place()'s tracking half, which place() then calls).
- Modify `scrimmage/testrange/runtime.py`: wiring, and the idea launch log.
- Modify `scrimmage/testrange/aim.py`: the refusal.
- Modify `scrimmage/blocks/run.py`: the goals gate.
- Create `tests/handoff_fixtures.py`, plus the test files named per task.
- Modify docs/parts.md and docs/test-range.md.

---

### Task 1: The two keys parse, with their refusals

**Files:**
- Create: `scrimmage/testrange/handoff.py` (the ports and their parsing only)
- Modify: `scrimmage/testrange/shooter.py` (SHOOTER_KEYS, ShooterConfig, parse_shooter, _beam_breaks)
- Create: `tests/handoff_fixtures.py`, `tests/test_handoff_config.py`
- Docs: docs/test-range.md "## `[shooter]`": the two keys, what each refuses, the lane and inlet rule

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class OutletPort: part: str; body: str  # "<part>.frame"; outlet: str; lo: tuple[float, float, float]; hi: tuple[float, float, float]` (frame coordinates, from `IdeaParts.outlet_boxes[first outlet]`)
  - `@dataclass(frozen=True) class InletPorts: part: str; body: str; outlet: str  # its first outlet, the exit record; centers: tuple[tuple[float, float, float], ...]; directions: tuple[tuple[float, float, float], ...]  # unit inlet velocity, or zeros` (one per lane, in the Bench's inlet order)
  - `outlet_port(sec: dict, by_name: dict) -> OutletPort | None` and `inlet_ports(sec: dict, by_name: dict, n_lanes: int) -> InletPorts | None`. Both raise `_err(...)` ValueErrors.
  - `ShooterConfig` gains `intake_part: OutletPort | None = None`, `launcher_part: InletPorts | None = None` and `air: Air | None = None` (set only with `launcher_part`). `part: str | None` and `setup: Setup | None` are None with `launcher_part`; `hood`, `hood_range` and `hood_angle` get the unused values `"fixed"`, `(0.0, 0.0)` and `0.0`.
- Test fixtures (tests/handoff_fixtures.py), reused by every later task:
  - `TRAY_OUT`: test_bench_part_physics.PLATE + test_bench_part_states.OUTLET (outlet `out`, center [0.22, 0, 0.08], size [0.1, 0.3, 0.2]).
  - `LAUNCH`: PLATE, plus `[[inlet]] name="feed" center=[-0.1, 0, 0.005+R+0.01] size=[0.01]*3 count=1 velocity=[1,0,0]`, plus OUTLET.
  - `handoff_cfg(tmp_path, intake: str | None = None, launcher: str | None = None, **shooter) -> dict`. It writes `intake.toml` / `shooter.toml`. Its parts are: KITBOT; `STAGE_PARTS[:2]` (hopper_floor PWM 5, feeder PWM 6); LAUNCHER only when `launcher is None`; idea `intake` at `drive.top` pos [0.25, 0, 0.4]; idea `shooter` at `drive.top` pos [-0.25, 0, 0.45]. Its `[shooter]` is SHOOTER without `intake`, plus `intake_part="intake"` / `launcher_part="shooter"`. With a launcher idea, `part`, `wheels` and `hood` are dropped and `lanes = [0.0]`. Overrides are merged in, and a None removes a key.
  - `handoff_world(tmp_path, ...)` builds with floor balls, resets them off and settles 0.3 s (as test_bench_part_physics.world).

- [ ] **Step 1: Write the failing tests** in `tests/test_handoff_config.py` (`cfg = handoff_cfg(...)`; `parse = lambda cfg: parse_shooter(cfg, assemble(cfg, tmp_path), tmp_path)`):
  - `test_intake_part_names_the_first_outlet`: `c.intake is None`, `c.intake_part.part == "intake"`, `.body == "intake.frame"`, `.outlet == "out"`. `np.allclose(c.intake_part.lo, [0.17, -0.15, -0.02])` and `np.allclose(hi, [0.27, 0.15, 0.18])`.
  - `test_launcher_part_builds_no_launcher_model`: `c.part is None`, `c.setup is None`. `c.launcher_part.centers == ((-0.1, 0.0, 0.005 + R + 0.01),)`, `.directions == ((1.0, 0.0, 0.0),)`, `.outlet == "out"`. `c.air.density` equals `_build_section("air", {"preset": "default"}).density`. `c.lanes == (0.0,)`.
  - `test_handoff_refusals`, parametrized (shooter overrides → `pytest.raises(ValueError, match=...)`):
    - `{"intake": SHOOTER["intake"]}` with an intake idea → `r"\[shooter\] intake: .*intake_part = \"intake\".*leave \[shooter.intake\] out"`
    - `{"intake_part": "feeder"}` → `r"\[shooter\] intake_part: part 'feeder' is a stock roller part; it must be a Bench idea part"`
    - `{"intake_part": "nope"}` → `r"\[shooter\] intake_part: no such part 'nope'"`
    - an intake idea of PLATE alone → `r"\[shooter\] intake_part: the idea 'intake' has no outlet"`
    - each of `part`, `fit`, `setup`, `wheels`, `hood` with a launcher idea → `r"\[shooter\] {key} is the launcher model's; with launcher_part = \"shooter\" the idea is the launcher"`
    - `{"lanes": [-0.08, 0.08]}` with LAUNCH → `r"\[shooter\] lanes: lane count 2 isn't the idea 'shooter''s inlet count 1"`
    - a launcher idea without an outlet → `r"\[shooter\] launcher_part: the idea 'shooter' has no outlet"`
    - `{"intake_part": "shooter", "launcher_part": "shooter"}` → `r"intake_part and launcher_part both name 'shooter'"`
    - `{"beam_break": [{"at": "launcher", "dio": 7}]}` with a launcher idea → `r"beam_break #1: at 'launcher'.*\[\[sensor\]\]"`
    - `{"stage": []}` with a launcher idea → `r"\[shooter\] stage: at least one"` (a stage stays required)
  - `test_without_the_keys_nothing_changes`: `parse(shooter_cfg())` has `intake_part is None`, `launcher_part is None`, `air is None`, `part == "launcher"`.
  - `test_disc_shooter_refuses_the_keys`: `shooter_cfg(shooter={"kind": "disc", "intake_part": "intake"})` on a disc range → `match=r"unknown key 'intake_part' for a disc shooter"`. Use the disc fixture of tests/test_disc_launcher.py, if there is a cheap one. Otherwise drop this test and leave it to the existing key check.
- [ ] **Step 2: Run them and see them fail** (ImportError / unknown key).
- [ ] **Step 3: Implement.**
  - In handoff.py: `outlet_port` and `inlet_ports`. They find the instance in `by_name`, check `inst.part.idea is not None`, and read `inst.part.idea_parts.outlet_boxes` / `inst.part.idea.inlets`. A direction is `v / |v|`, or zeros when `|v| < 1e-12`.
  - In shooter.py:
    - Add `"intake_part"` and `"launcher_part"` to SHOOTER_KEYS.
    - Branch early in the ball path of `parse_shooter`, after the unknown-key loop:
      - With `launcher_part`, refuse LAUNCHER_ONLY = ("part", "fit", "setup", "wheels", "hood"). Check lanes for spacing only (the existing pairwise check). Build `air` with `_build_section("air", sec.get("air", {"preset": "default"}))`, and return without `parse_setup`.
      - With `intake_part`, refuse `intake` and skip `_intake`.
    - Pass `launcher=""` to `_stages` when there is no launcher part.
    - `_beam_breaks` gains `launcher_idea: str | None` for the refusal.
- [ ] **Step 4: Run the tests and see them pass**, then the guards: `tests/test_handoff_config.py tests/test_range_ballpath.py tests/test_range_launch.py tests/test_fitted_launcher.py tests/test_en_gb_catalog.py tests/test_i18n_calls.py`.
- [ ] **Step 5: Commit** `Hand-offs: [shooter] intake_part and launcher_part parse, with their refusals`.

### Task 2: An intake idea's outlet feeds the counted path

**Files:**
- Modify: `scrimmage/testrange/ballpath.py`, `scrimmage/testrange/runtime.py`
- Create: `tests/test_handoff_intake.py`
- Docs: docs/test-range.md "## Lanes, stages, the hopper and the intake". The diagram gets `intake zone or intake idea's first outlet -->`, plus the collect rule (decisions 1-3).

**Interfaces:**
- Consumes: `ShooterConfig.intake_part: OutletPort`.
- Produces:
  - `BallPath.collect(pose=None) -> bool`: True when, this step, a ball sat in the intake idea's outlet box and the path was full (the refusal). It always returns False for the intake zone and for no intake.
  - `BallPath._collect_outlet() -> bool`.

- [ ] **Step 1: Write the failing tests** (`w = handoff_world(tmp_path, intake=TRAY_OUT)`; balls are placed in the frame of `intake.frame`, like test_bench_part_physics.ball_at with that body; `OUT = (0.22, 0, 0.08)`):
  - `test_a_ball_at_the_outlet_goes_into_the_counted_path`: `ball_at(w, 0, OUT)`, then `drive(w, 0.002)`. Then:
    - `counts["ledger"]["robot"] == 1` and `counts["held"] == 1`;
    - `log["outcome"] == "held"`, `log["held_by"] is None`, `log["idea_outlet"] == "out"`, `log["lane"] == 0`;
    - `w.test_range.ball_path.held() == 1`;
    - no notes.
  - `test_a_ball_elsewhere_in_the_idea_stays_physical`: `ball_at(w, 0, (0, 0, 0.005 + R + 0.005))`, then `drive(w, 0.5)`. Then `ledger["robot"] == 0`, `log["held_by"] == "intake"`.
  - `test_every_ball_at_the_outlet_is_taken_nearest_first`:
    - Two balls, at `(0.22, 0.07, 0.08)` and `(0.22, -0.08, 0.08)`, with `hopper={"capacity": 1}`. After one step, ball 0 is `robot` and ball 1 is `field`.
    - With capacity 4, both are `robot`, with lanes 0 and 1.
  - `test_reversing_keeps_a_collected_ball_in_the_hopper` (Review Focus 3): collect one, then `drive(w, 1.0, p5=-1.0)`. Then `ledger["robot"] == 1`, `held_by is None`, and `w.test_range.ball_path.hopper[0]` holds it.
  - `test_the_intake_zone_is_not_built`: `w.test_range.ball_path.config.intake is None`. A ball placed where SHOOTER's zone was (drive.center + [0.45, 0, 0.08]) with `p7` unbound stays `field` after 0.5 s.
- [ ] **Step 2: Run them and see them fail.**
- [ ] **Step 3: Implement.**
  - `BallPath.__init__` resolves `self._outlet_body = m.body(port.body).id` and keeps the port's lo and hi as arrays.
  - `collect` dispatches to `_collect_outlet` when `config.intake_part` is set. `_collect_outlet` puts the in-play `of_shooter` balls' centers into the frame (`(xpos - frame_pos) @ R`, the same xpos IdeaWatch reads) and selects those inside `[lo, hi]`. It stores them nearest the box center first while `held() < capacity` (`_store`). It returns `bool(any left over)`.
  - RangeRuntime.after_physics keeps its order (watches, then collect) and holds the return value for Task 3.
- [ ] **Step 4: Run the tests and see them pass,** plus `tests/test_range_ballpath.py tests/test_bench_part_states.py`.
- [ ] **Step 5: Commit** `Hand-offs: a ball at an intake idea's first outlet goes into the counted path`.

### Task 3: A refused ball is waiting, not jammed

**Files:**
- Modify: `scrimmage/testrange/ideas.py` (IdeaWatch), `scrimmage/testrange/runtime.py`
- Create: `tests/test_handoff_waiting.py`
- Docs: docs/parts.md "Held, jammed, left" gains "waiting", with the example note and decision 5.

**Interfaces:**
- Consumes: `BallPath.collect() -> bool` (Task 2).
- Produces: `IdeaWatch.path_refused(refused: bool, t_s: float) -> None`. Call it every step on the intake idea's watch, right after `collect()`.
  - On a False→True edge it appends `("waiting", "full", t_s)` to `_notes`.
  - While True it sets `anchor_t[k] = t_s` for every inside ball.
  - `reset()` clears the episode flag.
  - `notes()` renders the waiting entry as `i18n.t("{part}: a ball is waiting at its outlet at {t} s; the hopper is full", part=..., t=f"{t_s:.2f}", lang=lang)`.

- [ ] **Step 1: Write the failing tests.** The jam fixture is `PINCH_OUT`: test_bench_part_states.PINCH, plus an outlet `out` centered on the pinched ball's rest point, size [0.2, 0.3, 0.2]. The roller is on `ids={"roller": "PWM:4"}`. Capacity is 1 with `[range] preload = 1` (the path is full from the start).
  - `test_a_refused_ball_is_waiting_not_jammed`: place the ball where PINCH pinches it, then `drive(w, 2.0, p4=1.0)`. Then:
    - `[n for n in notes if "waiting" in n] == ["intake: a ball is waiting at its outlet at 0.30 s; the hopper is full"]` (the settle ends at 0.30 s; if the settle time differs, assert the regex `^intake: a ball is waiting at its outlet at \d+\.\d\d s; the hopper is full$` and exactly one);
    - `not any("jammed" in n for n in notes)`;
    - the ball is `field`, `held_by == "intake"`.
  - `test_the_same_stall_with_room_is_collected`: the same with capacity 2. After one step the ball is `robot`, and there is no note.
  - `test_a_second_wait_is_noted_again`: after the first wait, free one place (`ball_path.hopper[0].popleft()` → `balls.set_state(i, BallState.SCORED)`), so the waiting ball is collected. Place a second ball at the outlet and wait 0.5 s. Now there are two waiting notes, with increasing times.
  - `test_reset_clears_the_wait` (Review Focus 2): during the wait, `w.test_range.reset()`, then `w.test_range.notes() == []`.
  - `test_a_stall_away_from_the_outlet_is_still_a_jam`: the PINCH ball beside the outlet, not in it (outlet moved to x = 0.3, off the ball), path full, roller on for 2 s. The jam note `intake: a ball jammed at ` is present, and there is no waiting note. A stall that isn't at the outlet is unaffected. This holds because `path_refused` is only True while a ball is in the box.
- [ ] **Step 2: Run them and see them fail.**
- [ ] **Step 3: Implement.** RangeRuntime keeps `self._intake_watch`: the IdeaWatch whose name is `config.intake_part.part`, or None. In `after_physics`: `refused = self.ball_path.collect()`, then `if self._intake_watch is not None: self._intake_watch.path_refused(refused, float(d.time))`.
- [ ] **Step 4: Run the tests and see them pass,** plus `tests/test_bench_part_states.py tests/test_en_gb_catalog.py tests/test_i18n_calls.py`.
- [ ] **Step 5: Commit** `Hand-offs: a ball the counted path refuses waits at the idea's outlet, noted as waiting`.

### Task 4: The counted path's last stage hands its ball to a launcher idea

**Files:**
- Modify: `scrimmage/testrange/handoff.py` (IdeaLauncherFeed), `scrimmage/testrange/ideas.py` (`inlet_release`, used by IdeaPreload too), `scrimmage/testrange/ballpath.py`, `scrimmage/testrange/runtime.py`
- Create: `tests/test_handoff_launcher.py`
- Docs: docs/test-range.md "## Lanes ...": the diagram gets `... --> launcher model or launcher idea's inlet k`, plus the free-inlet rule. docs/parts.md: the "Not yet" bullet loses hand-offs.

**Interfaces:**
- Consumes: `ShooterConfig.launcher_part: InletPorts`.
- Produces:
  - `ideas.inlet_release(m, d, frame: int, center: np.ndarray, velocity: np.ndarray) -> tuple[np.ndarray, np.ndarray]`: the world position and velocity (the frame's point velocity at the inlet + `R @ velocity`). IdeaPreload.step calls it with the same arithmetic in the same order, so tests/test_bench_part_preload.py passes unchanged.
  - `class IdeaLauncherFeed: __init__(self, port: InletPorts, model, data, balls, lanes: tuple[float, ...])`.
    - `busy_lanes(d: float) -> set[float]`: the lane positions whose inlet has an in-play ball's center within `d`.
    - `place(i: int, lane: int, speed: float) -> None`: `balls.place(i, pos, vel, zeros, BALL_BITS)` with `inlet_release(..., speed * direction[lane])`.
    - `positions() -> list` (always []).
  - `BallPath(config, balls, shooter, handoff: IdeaLauncherFeed | None = None)`. With a handoff, `step` takes `busy` from it and calls `handoff.place(fed, lane, u[-1])` in place of `shooter.feed`. `lanes_state` and `_occupied` read the handoff's `positions` / `busy_lanes`.
  - RangeRuntime with `launcher_part`:
    - `self.shooter is None`;
    - `self.ball_path = BallPath(config, balls, None, IdeaLauncherFeed(...))`;
    - `air = config.air`;
    - `self._base` = `<launcher_part>.frame`;
    - `reset()` resets and preloads the path whenever `self.ball_path is not None`;
    - `before_physics` calls `self.ball_path.step(dt, float(d.time))` where `_shoot` would run (before `_prev` is recorded).

- [ ] **Step 1: Write the failing tests** (`w = handoff_world(tmp_path, launcher=LAUNCH, range={"preload": 1})`; `INLET = (-0.1, 0, 0.005 + R + 0.01)` in the `shooter.frame`):
  - `test_no_launcher_model_is_built`: `w.test_range.shooter is None`, `w.test_range.supply_at(12.0) == 0.0`, and after reset `ledger["robot"] == 1`.
  - `test_place_puts_the_ball_at_the_inlet`:
    - On a standing robot with heading 1.2 rad, `feed.place(i, 0, 1.6)` puts `balls.position(i)` at `to_world(w, INLET)` to 1e-12.
    - `balls.velocity(i)` minus the frame's point velocity equals `R @ [1.6, 0, 0]` to 1e-12.
    - `state[i] == "field"`.
  - `test_a_handed_off_ball_moves_with_the_robot` (Review Focus 1): `drive(w, 1.0, p0=1.0, p1=-1.0)` (straight ahead: the right side is inverted), then `place`. The velocity minus `R @ [1.6, 0, 0]` equals `mj_objectVelocity`'s point velocity at the inlet to 1e-9, and its norm is > 0.5 m/s.
  - `test_the_last_stage_hands_off_its_ball`: `drive(w, 2.0, p5=1.0, p6=1.0)`. Then `ledger["robot"] == 0`, the ball's `held_by == "shooter"` or its `idea_outlet == "out"`, and `w.test_range.ball_path.held() == 0`.
  - `test_a_stopped_last_stage_holds_its_ball`: `drive(w, 2.0, p5=1.0, p6=0.0)`. Then `ledger["robot"] == 1`.
  - `test_a_busy_inlet_holds_the_lane`:
    - Rest a ball under the inlet: `ball_at(w, 1, (-0.1, 0, 0.005 + R + 0.005))`, frame `shooter.frame`, with the inlet within a diameter of it. Then `drive(w, 1.0, p5=1.0, p6=1.0)`. After that, `ledger["robot"] == 1` and `ball_path.path[0][0][2] == pytest.approx(0.25)` (waiting at the feeder's end).
    - Then move ball 1 away (`balls.park(1); balls.set_state(1, BallState.OUT)`) and `drive(w, 0.05, p5=1.0, p6=1.0)`. Now `ledger["robot"] == 0`.
  - `test_lane_k_feeds_inlet_k`: LAUNCH2 has two inlets at y = ±0.1 (`feed_a` then `feed_b`), with `lanes=[-0.08, 0.08]`. `feed.place(i, 1, 1.0)` puts ball i at the second inlet's world center to 1e-12.
- [ ] **Step 2: Run them and see them fail.**
- [ ] **Step 3: Implement** to the interfaces above. `reset_robot` returns early as now, because `shooter is None`. `unload_launcher` is untouched: with a handoff, `in_launcher` is always empty.
- [ ] **Step 4: Run the tests and see them pass,** plus `tests/test_bench_part_preload.py tests/test_range_ballpath.py tests/test_range_launch.py tests/test_range_ledger_golden.py`.
- [ ] **Step 5: Commit** `Hand-offs: the counted path's last stage places its ball at a launcher idea's inlet`.

### Task 5: A launcher idea's first outlet records the exit as a launch

**Files:**
- Modify: `scrimmage/testrange/ideas.py` (IdeaWatch.exits), `scrimmage/testrange/balls.py` (mark_released), `scrimmage/testrange/runtime.py` (`_idea_launch`)
- Create: `tests/test_handoff_exit.py`
- Docs: docs/parts.md: a launcher idea's exit is in the ball log as a launch (decisions 10-11). docs/test-range.md "### Launching a ball": one paragraph for the idea.

**Interfaces:**
- Produces:
  - `IdeaWatch.exits: list[tuple[int, str]]`: (ball, outlet name) for the balls whose center entered an outlet box during the last `update`. It is cleared at the start of each update.
  - `Balls.mark_released(i: int) -> None`: place()'s log and tracking half (first_hit None, apex from the current z, nearest goal, `_released[i] = d.time`). place() calls it, so test_range_ledger_golden stays the same.
  - `RangeRuntime._idea_launch(i: int) -> None`: sets fired_t, exit_speed, spin_rpm (decision 11), robot_pose, robot_velocity and launcher_status, calls `mark_released(i)`, and does `fired += 1`. Called in after_physics, right after the launcher idea's watch updates, for each exit through `config.launcher_part.outlet`. It reads `world.robot_pose()` and the robot body's `mj_objectVelocity` without calling `mj_kinematics`, so nothing later in the step sees changed kinematics.

- [ ] **Step 1: Write the failing tests** (`handoff_world(tmp_path, launcher=LAUNCH)`; the robot has heading 0, so the frame's +x is world +x):
  - `test_the_first_outlet_records_a_launch`:
    - Place ball 0 at the outlet's back face, `(0.165, 0, 0.08)` in the frame, with world velocity (3, 0, 1) and world ω (0, -20, 0) (backspin for +x motion). Then `drive(w, 0.01)`.
    - The log has `launcher_status == "launched"` and `fired_t == pytest.approx(log["idea_out_t"])`.
    - `exit_speed == log["idea_exit_speed"]` and `spin_rpm == pytest.approx(20 * 60 / (2 * math.pi), rel=2e-2)` (190.99 rpm).
    - `robot_pose[2] == pytest.approx(0.0, abs=0.5)`, `hood_deg is None`, `shooter_rps is None`.
    - `counts["fired"] == 1`, and the ball is `field` (it keeps flying).
  - `test_a_second_outlet_is_not_a_launch`: LAUNCH plus outlet `side` (center [0, 0.22, 0.08], size [0.3, 0.1, 0.2]). A ball through `side` gets `idea_outlet == "side"`, `launcher_status is None`, `fired == 0`.
  - `test_an_idea_that_is_not_the_launcher_never_launches`: TRAY_OUT as a plain idea part with no `[shooter]` (range_cfg + one idea part). A ball through `out` leaves `fired == 0` and `launcher_status is None` (decision 10).
  - `test_a_ball_that_falls_out_of_the_launcher_idea_left` (Review Focus 4): place a ball at INLET with velocity (-1.5, 0, 0) (toward the tray's back edge), then `drive(w, 1.0)`. The notes contain `a ball left shooter out its back, not through its outlet` (prefix match) and `fired == 0`.
  - `test_flight_tracking_restarts_at_the_exit`: after the launch, `log["apex_z"] >= ` the exit's z, and `log["nearest_goal"]` is the 2026 goal nearest the exit point.
- [ ] **Step 2: Run them and see them fail.**
- [ ] **Step 3: Implement.** Backspin: world ω = rotation of the ball's qpos quaternion applied to `qvel[_v[i, 3:6]]`; `n = cross(v, [0, 0, 1])`; NaN when `|n| < 1e-9 * |v|`; otherwise `ω·n/|n| * 60 / 2π`.
- [ ] **Step 4: Run the tests and see them pass,** plus `tests/test_bench_part_states.py tests/test_range_launch.py tests/test_range_ledger_golden.py`.
- [ ] **Step 5: Commit** `Hand-offs: a launcher idea's first outlet records the exit as a launch`.

### Task 6: Both ends together, and the consumers that assumed a launcher part

**Files:**
- Modify: `scrimmage/testrange/aim.py` (load_model refusal), `scrimmage/blocks/run.py:529` (goals gate: `tr.ball_path is not None`)
- Create: `tests/test_handoff_both.py`
- Docs: docs/parts.md "### Bench ideas on a robot": a "Hand-offs" bullet with both keys and a config example (the spec's), "No `[shooter]`: the ideas are the whole path", and "Not yet" reduced to aiming and the speed line. docs/test-range.md "## `[shooter]`": a "both set" example.

**Interfaces:**
- Consumes: Tasks 1-5.
- Produces: no new names.

- [ ] **Step 1: Write the failing tests** (`handoff_world(tmp_path, intake=TRAY_OUT, launcher=LAUNCH)`):
  - `test_both_ends_hold_the_ball_once_all_the_way` (Review Focus 5):
    - `ball_at` the intake outlet, then step at `p5=1, p6=1` for 3 s. At every step until the ball's `idea_outlet == "out"` on the launcher side (its `held_by` went `intake` → None in the robot → `shooter`), `counts["held"] == 1` and `counts["on_field"] == 0`.
    - The sequence of where it is goes: `intake`, then `robot` (path), then `shooter`. Record `(log.held_by, state)` per step and compress the runs.
    - At the end, `fired == 1`.
  - `test_aim_refuses_a_launcher_idea`: write the config to tmp_path as TOML. `load_model(path, "hub")` raises `AimError` with `match=r"launcher_part = \"shooter\""`.
  - `test_a_block_run_reports_goals_with_a_launcher_idea`: a minimal block test on the handoff config. `result.goals` is a dict, not None. If no cheap block-test fixture exists, assert the gate through `tests/test_blocks_*`'s helper; otherwise unit-test the gate expression.
  - `test_ideas_without_a_shooter_pass_balls_physically`: two ideas with no `[shooter]`. `w.test_range.ball_path is None`, and a ball through `intake`'s outlet stays `field` (nothing handed off).
- [ ] **Step 2: Run them and see them fail** (aim: AttributeError on `shooter.part`; goals: None).
- [ ] **Step 3: Implement.**
  - The aim refusal: `i18n.t("{config_path}: {shooter_table} {launcher_part_setting}: the aiming table is made from a launcher part's model; aiming a launcher idea comes with its fit", ...)`.
  - The gate change in blocks/run.py.
  - Grep for other `test_range.shooter` / `ShooterConfig.part` readers (blocks/aim.py `_frame` already handles `shooter is None`; world.py's `getattr` chain is safe).
- [ ] **Step 4: Full verification:** `tests/test_handoff_*.py tests/test_bench_part_*.py tests/test_range_*.py tests/test_launcher_aim.py tests/test_fitted_launcher.py tests/test_en_gb_catalog.py tests/test_i18n_calls.py`, then `scrimmage i18n check en-GB`, then the whole suite with `-x -n auto`, if xdist is installed.
- [ ] **Step 5: Commit** `Hand-offs: both ends together; aim and block runs with a launcher idea; docs`.
