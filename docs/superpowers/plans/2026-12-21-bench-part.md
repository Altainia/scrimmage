# A Bench idea as a robot part (bench-on-robot piece 2b) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `[[part]] bench = "<idea>.toml"` puts a Bench idea on a robot as live geometry in the one World. The range's balls touch it through the Bench's squishy law. The ball log and notes say a ball is held, jammed or has left the idea, and an idea can be preloaded.

**Architecture:** The Bench's own builders (bench/build.py, bench/cad.py) gain a parent body, so the same code puts an idea's shapes under a part's `frame` body. A small `Part` carries the idea's motor slots and couplings, and the rest of parts/assemble.py is reused as it is. `SquishyContacts` gains a frame-relative broadphase and an option to leave ball–ball contacts native. The range runtime calls it once per World step, with the range's balls as its pieces. An `IdeaWatch` per idea keeps the ledger marks and notes.

**Tech Stack:** Python 3.11+, MuJoCo 4 (MjSpec), numpy, pytest.

**Spec:** docs/superpowers/specs/2026-12-21-bench-on-robot-design.md, "Piece 2". Of its parts, this plan covers:
- the config and what carries over;
- floor, belt and part plates on the robot;
- the ball check;
- contacts;
- ball states and notes, except the "waiting" note, which needs hand-offs;
- preload;
- sensors;
- the equivalence test.

It doesn't cover these (they come later):
- **2c:** hand-offs (`[shooter] intake_part` / `launcher_part`), the waiting note, and a launcher idea's exit as a launch.
- **2d:** aim and the Drive speed line.
- **Piece 3:** the GUI.

## Global Constraints

- One World, one MuJoCo model, the 1 ms step (`[model] timestep`).
- The squishy law stays the Bench's code (bench/squishy.py), not a copy. The Bench and the robot share it.
- A robot without an idea steps exactly as before, bit for bit: tests/test_range_ledger_golden.py and every range test pass unchanged.
- The Bench's own results don't change: tests/test_bench_reference.py, tests/test_bench_squishy_oracle.py, and all `-k bench` tests pass.
- American spellings in code and docs. Every user-facing string goes through i18n, with en-GB entries only where the spelling differs.
- A note says "jam" only when a ball was seen to stall while a nearby shaft turned. A ball beside stopped rollers is held; a ball that left anywhere but an outlet "left", never "jammed".
- Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Tests: `PYTHONPATH=$PWD /home/altainia/code/scrimmage/.venv/bin/python -m pytest -q -p no:cacheprovider <files>`.

## My calls (not in the spec; documented in docs/parts.md)

- **Weight:** the idea's weight is the part's optional `mass` key (kg). Without it the frame body counts as 1 kg, with a warning naming the key. Each shaft body keeps the Bench's 0.5 kg (`WHEEL_BODY_MASS`), and a springy bar keeps its rod mass.
- **Names:**
  - The fixed shapes sit on body `<part>.frame`. Each shaft is body and hinge `<part>.<shaft>`, and its motor slot is `<shaft>`. A springy bar is body and slide `<part>.bar:<name>`.
  - A shaft named `frame` is refused on a robot.
  - Shape geoms keep their Bench names (`plate:<name>`, `wheel:<name>`, …), prefixed `<part>.`.
- **Contact bits:** idea geoms get `IDEA_BITS = {contype: 8, conaffinity: 0}`. No native contact pairs them with anything, but `mj_geomDistance` (the squishy law's) still sees them.
- **No range:** a bench part on a config without `[range]` is allowed. Its shapes are built, and one warning says the field has no balls for it.
- **Root:** a bench part can't be the root part (it needs `attach`).
- **Preload placement:** a `preload` ball enters at the inlet's center with the inlet's `velocity` and `spin`, without the spreads. The next one enters when no in-play ball's center is within one ball diameter of the inlet center. Balls still waiting when the session starts are noted (`intake: 2 of 4 preloaded balls are still waiting at its inlet`).
- **Refresh:** on the robot the squishy step runs only when some in-play ball is inside an idea's bounds. That test uses the ball qpos and the frame pose from the step before, which is fine for a broadphase with `BOUNDS_MARGIN`. With no ball near, the idea costs only that test.

## Review Focus

1. **A ball resting on an idea while the robot drives:** it must ride along (the frame's velocity is the surface's), not slide off at constant speed. Covered by `test_a_ball_rides_on_a_driving_robots_idea` (Task 3).
2. **A robot turned 90° or 180°:** the broadphase and the hold/left tests use frame coordinates, not world axes. Covered by `test_an_idea_on_a_turned_robot_still_touches` (Task 3) and `test_left_direction_is_in_the_parts_frame` (Task 4).
3. **Parked and launched balls far from the idea:** these are never active, and their xfrc rows are left alone. Covered by `test_parked_balls_feel_nothing` (Task 3).
4. **A reset mid-session:** marks, watches and preload restart, and no stale xfrc row is left on a ball. Covered by `test_reset_clears_idea_state` (Task 5).
5. **A ball that is in an idea when the range intake collects it:** it leaves the idea's tallies with no "left" note. Covered by `test_a_collected_ball_isnt_said_to_have_left` (Task 4).

---

### Task 1: The Bench builders under a parent body

**Files:**
- Modify: `scrimmage/bench/build.py` (`_add_shafts`, `_add_static`, `build_bench`; new `add_idea`)
- Modify: `scrimmage/bench/cad.py` (`add_cad`: the `spec.worldbody` uses at ~412 and ~423)
- Test: `tests/test_bench_idea_build.py` (new)

**Interfaces:**
- Produces:
  - `IDEA_BITS: dict` in build.py.
  - `add_idea(spec: mujoco.MjSpec, parent, bench: Bench) -> IdeaParts`, which builds the idea's shapes for a robot. `IdeaParts` is a dataclass:
    - `shaft_bodies: dict[str, str]` (shaft to body name);
    - `bar_bodies: dict[str, str]`;
    - `shape_of_geom: dict[str, str]` (geom name to shape);
    - `belts: dict[str, tuple[str, float]]` (geom name to (shaft joint name, pulley radius));
    - `cad_wheels`, `cad_material` (as `BenchLayout`'s);
    - `inlet_boxes`, `outlet_boxes: dict[str, (lo, hi)]` in the frame's coordinates;
    - `bounds: (lo, hi)` in the frame's coordinates, with `BOUNDS_MARGIN` and the inlet and outlet boxes in it, as `build_bench` computes it.
  - On a robot, `add_idea`:
    - names shaft bodies and hinges `<shaft>` (the Bench keeps `shaft:<shaft>`);
    - adds no coupling equalities (the Part's `Coupling`s do that);
    - skips `role = "floor"` plates;
    - builds a `role = "part"` plate's `surface_speed` as still;
    - builds every geom with `IDEA_BITS`, density 0 and the Bench's sizes, positions and turns.
  - `build_bench` keeps its output. Internally it calls the same shape builders with `parent=spec.worldbody` and the Bench's naming.

- [ ] **Step 1: Write the failing tests** in `tests/test_bench_idea_build.py`:
  - `test_add_idea_puts_the_bench_shapes_under_the_parent`:
    - Build `examples/bench/curved_ramp.toml` with `build_bench`.
    - Build it again with `add_idea` under a body at pos (1, 2, 3), turned 90° about z.
    - Compile both. Every Bench shape geom's world pose under the parent equals the parent's transform of the Bench pose (`np.allclose`, atol 1e-9).
    - Same count of shape geoms.
  - `test_add_idea_names_shafts_by_name_and_skips_floor_plates`:
    - A small bench text with shaft `roller`, a `role = "floor"` plate and a `role = "part"` plate with `surface_speed = 1`.
    - Body `roller` exists. No `plate:<floor>` geom. The part plate's `geom_surfacevel` is 0.
    - Every geom has contype 8, conaffinity 0.
  - `test_add_idea_reports_a_belt`: a `role = "belt"` plate on shaft `roller` with `pulley_diameter = 0.05`. `belts == {"plate:b": ("roller", 0.025)}`.
- [ ] **Step 2: Run them.** Expected: FAIL, `ImportError: cannot import name 'add_idea'`.
- [ ] **Step 3: Implement.**
  - Give `_add_shafts`, `_add_static` and `cad.add_cad` a `parent` and a `robot: bool` (naming and floor skip).
  - `_Shapes.add` takes the bits and the density.
  - `add_idea` computes its boxes from a throwaway compile of a spec holding only the idea under a world-fixed body at the origin. Those boxes are in frame coordinates.
- [ ] **Step 4: Run** the new tests, `tests/test_bench_reference.py`, `tests/test_bench_squishy_oracle.py` and `-k bench`. Expected: all pass.
- [ ] **Step 5: Commit** "Bench: the idea's shapes can be built under a parent body (for a robot part)".

### Task 2: `[[part]] bench = ...` in a robot config

**Files:**
- Create: `scrimmage/parts/bench_part.py` (`part_from_bench`, `check_ball`)
- Modify: `scrimmage/parts/model.py` (`Part.idea: Bench | None = None`, `Part.idea_parts: IdeaParts | None = None`)
- Modify: `scrimmage/parts/assemble.py`:
  - `PLACEMENT_KEYS`;
  - `_instances` (a third source; the keys `mass` and `preload`; `grip` refused; no root);
  - `_fill` (`part.idea`: call `add_idea` under the `frame` body);
  - after compile, the ball check against `section.range`.
- Modify: `scrimmage/locales/*` (new strings)
- Test: `tests/test_bench_part_config.py` (new)

**Interfaces:**
- Consumes: `add_idea`, `IdeaParts`, `IDEA_BITS` (Task 1); `load_bench` (bench/spec.py).
- Produces:
  - `part_from_bench(bench: Bench, name: str, mass: float | None) -> Part`:
    - bodies `[Body("frame", None, mass or 1.0, [], com=(0,0,0), inertia=...)]`;
    - `motors = [MotorSlot(slot=s, joint=s, motor=sh.motor, count=sh.count, gearing=sh.gearing)]` for each shaft with a motor;
    - `couplings` from `coupled_to` and `ratio`;
    - `warnings`: each dropped key once, `"the Bench's {key} for {shaft} is left out; the robot code drives it"`, plus the 1 kg note and the still `surface_speed` note.
  - `Instance.idea_options: dict` (`preload: int`, default 0).
  - `check_ball(name, piece, range_ball, preset) -> None`. It raises `PartError` naming both pieces: `"{part} was tried on the Bench with {bench_piece}, but this field plays {field_piece}"`. The pieces match when the presets are equal, or when diameter, mass, stiffness_n, stiffness_exponent, restitution and inertia_factor are all within `math.isclose(rel_tol=1e-9)`.

- [ ] **Step 1: Write the failing tests** in `tests/test_bench_part_config.py`. Each one writes a config in `tmp_path`, copying `examples/bench/hooded_fuel.toml` beside it; use `tests/range_fixtures.py` (`range_cfg`, `KITBOT`) and the 2026 FUEL range.
  - `test_a_bench_part_builds_its_bodies_and_slots`:
    - Bodies `shooter.frame` and `shooter.<each shaft>` exist, and a hinge `shooter.<shaft>`.
    - With `ids = {<shaft> = "PWM:3"}`, the motor binding `shooter.<shaft>` drives joint `shooter.<shaft>`.
  - `test_dropped_bench_keys_are_warned_once`: `"shooter: the Bench's target_rps for <shaft> is left out; the robot code drives it"` appears once in `World.warnings`.
  - `test_a_bench_part_refuses_grip`: `PartError` with `field == "grip"`.
  - `test_a_bench_part_needs_the_fields_ball`: an idea with `[piece] preset = "2022-cargo"` on a 2026 range raises `PartError` whose message has both `2022-cargo` and the range's piece name.
  - `test_a_bench_part_without_mass_counts_1_kg_and_says_so`: `model.body("shooter.frame").mass == 1.0`, and a warning names `mass`.
  - `test_a_bench_part_cant_be_the_root`: `PartError` with `field == "attach"`.
  - `test_a_bench_part_without_a_range_is_built_and_noted`.
- [ ] **Step 2: Run them.** Expected: FAIL; `bench` is an unknown part key.
- [ ] **Step 3: Implement**, following the Interfaces block. `bench` resolves relative to the config's folder. A `BenchError` from `load_bench` becomes `PartError(where=…, field="bench")`.
- [ ] **Step 4: Run** the new tests plus `tests/test_parts*.py`, `tests/test_part_physics.py` and `tests/test_range_ledger_golden.py`. Expected: all pass.
- [ ] **Step 5: Commit** "Robot parts: a Bench idea as a part (bench = ...)".

### Task 3: The squishy law in the World

**Files:**
- Modify: `scrimmage/bench/squishy.py`:
  - the constructor;
  - `_active` (frame-relative);
  - `_body_dof` (a body without its own dof answers `None`: the response treats it as heavy);
  - `apply` (`ball_pairs` option).
- Create: `scrimmage/testrange/ideas.py`. It has `IdeaContacts`, one per bench part, built from the compiled model and `RangeLayout`: geom ids from `IdeaParts` names with the `<part>.` prefix, and the ball slots of the range's ball kind.
- Modify: `scrimmage/testrange/runtime.py`:
  - `before_physics`: after `apply_rolling_resistance`, for each idea, set the belt speeds, then `apply`, then mark the rows forced.
  - `__init__`: build the `IdeaContacts`.
- Modify: `scrimmage/testrange/balls.py` (`mark_forced(rows)`: the next `apply_flight_forces` zeroes them)
- Modify: `scrimmage/bench/run.py` (construct `SquishyContacts` with the new signature)
- Test: `tests/test_bench_part_physics.py` (new)

**Interfaces:**
- Consumes: Tasks 1 and 2.
- Produces:
  - `SquishyContacts(model, layout, ball: Ball, materials, shapes_info, *, frame_body: int | None = None, ball_pairs: bool = True)`. Or keep `(built, bench)` and add a classmethod `for_robot(...)`. The builder picks, as long as the Bench's call is unchanged in behavior.
    - `layout` needs: `shape_of_geom` (int ids), `piece_bodies`, `piece_geoms`, `piece_qvel`, `bounds`, `cad_wheels`, `cad_material`, `belts`.
    - `frame_body` given: `bounds` are in that body's frame.
  - `IdeaContacts.near(d) -> bool`: the broadphase (see My calls).
  - `IdeaContacts.step(d)`: belt speeds, `apply`, `mark_forced`.
- Robot belts: `m.geom_surfacevel[g, 0] = qvel[shaft dof] * radius` each step, and `m.flg_surfacevel = True` when an idea has a belt. Task 2a's `set_belt_speeds` takes a `{geom id: (dof, radius)}` map, so both callers share it.

- [ ] **Step 1: Write the failing tests** in `tests/test_bench_part_physics.py`. The robot is KITBOT on the 2026 range with no floor balls, `[shooter.hopper] capacity` 0, and a bench part `preload`-free. The tests put balls with `World.move_body` or the range's ball placement (`balls.place`).
  - `test_a_ball_rests_on_an_idea_plate`: a flat 0.3 m plate idea attached 0.4 m above the carpet. A ball dropped from 5 cm above it is at rest on it after 1 s (center z within 2 mm of plate top + r).
  - `test_a_driven_roller_moves_a_ball`: a roller shaft with a NEO on `PWM:3`, driven at 6 V by the test (tests/test_part_physics.py's `drive()` pattern). A ball placed against it gains speed along the roller's surface direction.
  - `test_the_robot_feels_the_idea_grab_a_ball`: in the roller case, the robot root body's `cfrc_ext` or its free-joint `qfrc_applied` is nonzero while touching, and zero after the ball is gone.
  - `test_a_ball_rides_on_a_driving_robots_idea`: the plate idea with a 1 cm lip. The robot driven at 1 m/s forward for 1 s keeps the ball within 2 cm of its start point in the frame.
  - `test_an_idea_on_a_turned_robot_still_touches`: the rest test with the robot's start heading at 90° and 180°.
  - `test_parked_balls_feel_nothing`: the `xfrc_applied` rows of parked balls stay 0 over 200 steps with a ball on the idea.
  - `test_a_belt_on_a_robot_follows_its_shaft`: the shaft turning at 5 rps with a 0.05 m pulley gives `geom_surfacevel` π × 0.25 within 1%, and a ball on it moves that way.
  - `test_no_idea_no_change`: tests/test_range_ledger_golden.py passes. Don't write a new test; list it in this task's run.
- [ ] **Step 2: Run them.** Expected: the rest test FAILs (the ball falls through: no contacts); the others fail similarly.
- [ ] **Step 3: Implement**, following the Interfaces block. `before_physics` runs after `world.step` has zeroed `qfrc_applied`, so the reactions `apply` adds through `mj_applyFT` land on the robot's bodies as they should.
- [ ] **Step 4: Run** the new tests, `tests/test_range_*.py` and `-k bench`. Expected: all pass.
- [ ] **Step 5: Commit** "Robot parts: a Bench idea's shapes touch the range's balls (the Bench's squishy law in the World)".

### Task 4: Held, jammed and left: the ball log and notes

**Files:**
- Create: in `scrimmage/testrange/ideas.py`, `IdeaWatch`, one per idea.
- Modify: `scrimmage/testrange/balls.py`:
  - `BallLog`: `held_by: str | None`, `idea_in_t`, `idea_out_t`, `idea_outlet: str | None`, `idea_exit_speed`;
  - `log_dict`: these fields; outcome `"held"` for a field ball whose `held_by` is set at the end.
- Modify: `scrimmage/testrange/runtime.py`:
  - `after_physics` calls the watches;
  - `counts()`: `held` includes balls in ideas, and `on_field` excludes them;
  - `notes()` appends the watches' notes.
- Test: `tests/test_bench_part_states.py` (new)

**Interfaces:**
- Produces: `IdeaWatch.update(t, d, balls)` and `IdeaWatch.notes(lang) -> list[str]`.
  - **Inside:** a field ball whose center is inside the frame-relative bounds is inside the idea, and `held_by` is the part name.
  - **Leaving through an outlet:** its center is in an outlet box, in frame coordinates, when it leaves the bounds. This sets `idea_outlet`, `idea_out_t` and `idea_exit_speed`.
  - **Leaving anywhere else:** one note per ball, `"a ball left {part} over its {side}, not through its outlet"`, where side is one of top, bottom, front, back, left, right. The side is the bounds face crossed, by the largest overshoot in frame coordinates (+x front, +z top, +y left).
  - **A jam:** the ball's center stays within the idea's `[run] jam_distance` for `jam_time` while a shaft with a wheel geom within `JAM_NEAR` (bench/report.py, 0.05 m) of the ball turns above 0.5 rps. It is noted once per stall: `"{part}: a ball jammed at {shape} at {t} s"` (shape from bench/report.py's nearest-shape rule).
  - **Held:** the same stall with every nearby shaft at 0.5 rps or less is held. No note.
  - None of this changes a ball's state or takes it out of play.
  - A ball the range intake collects (state `robot`) leaves the idea's tallies with no note.

- [ ] **Step 1: Write the failing tests:**
  - `test_a_ball_in_an_idea_counts_as_held`: `counts()["held"] == 1`, `on_field` is one fewer, and `ball_log()` has `held_by == "intake"` and outcome `"held"`.
  - `test_a_ball_through_the_outlet_is_logged_with_its_exit`: `idea_outlet`, `idea_exit_speed > 0`, and no "left" note.
  - `test_a_ball_over_the_top_is_said_to_have_left`: the note text is exact. Neither the note nor `notes()` contains the word "jam".
  - `test_left_direction_is_in_the_parts_frame`: robot heading 90°; a ball pushed out through the frame's +x face says "front".
  - `test_a_stalled_ball_by_a_turning_roller_is_a_jam`: a ball wedged against a plate by a roller driven at 6 V gives one jam note.
  - `test_a_ball_by_stopped_rollers_is_held_not_jammed`: the same stall at 0 V gives no note.
  - `test_a_collected_ball_isnt_said_to_have_left`: an `[intake]` zone overlapping the idea.
- [ ] **Step 2: Run them.** Expected: FAIL (`held_by` is not a log field).
- [ ] **Step 3: Implement**, following the Interfaces block.
- [ ] **Step 4: Run** the new tests, `tests/test_range_*.py` (golden included) and the scenario tests that read counts: `tests/test_scenario*.py`. Expected: all pass.
- [ ] **Step 5: Commit** "Robot parts: a ball in a Bench idea is held by it; jams and leaving are noted honestly".

### Task 5: Preload

**Files:**
- Modify: `scrimmage/testrange/build.py` (`add_range`: N more parked slots per bench part with `preload = N`; the capacity check counts them apart)
- Modify: `scrimmage/testrange/ideas.py` (`IdeaWatch` or a small `IdeaPreload`: places one ball at a time, as in My calls)
- Modify: `scrimmage/testrange/runtime.py` (reset restarts preload, watches and marks)
- Test: `tests/test_bench_part_preload.py` (new)

**Interfaces:**
- Consumes: `Instance.idea_options["preload"]` (Task 2) and the first `[[inlet]]` in `IdeaParts.inlet_boxes` (Task 1).
- A `preload` without an inlet is a `PartError` with `field="preload"`. So is a `preload` on a config with no range.

- [ ] **Step 1: Write the failing tests:**
  - `test_preload_puts_n_balls_in_the_idea`: `preload = 3` on curved_ramp, with no motor commands. After 2 s, 3 balls have `held_by` set and `counts()["held"] == 3`.
  - `test_preload_waits_for_the_inlet_to_clear`: with the inlet blocked by a plate, the second ball waits, and the note says `"2 of 3 preloaded balls are still waiting at its inlet"`.
  - `test_reset_clears_idea_state`: after reset, the balls are re-preloaded, no `xfrc_applied` row of a ball is nonzero before the first step, and the notes are empty.
  - `test_preload_needs_an_inlet`.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the new tests and `tests/test_range_*.py`. Expected: all pass.
- [ ] **Step 5: Commit** "Robot parts: preload balls into a Bench idea".

### Task 6: Sensors on an idea, and the docs

**Files:**
- Modify: `docs/parts.md`: a "Bench ideas" section with:
  - the config example;
  - the carry-over table (from the spec);
  - the My calls above;
  - the ball rule;
  - plate roles on a robot;
  - the held, jam and left words;
  - preload;
  - a beam break on `intake.frame`.
- Modify: `docs/bench.md`: one paragraph pointing to it.
- Modify: `docs/sensors.md`: the body names `<part>.frame` and `<part>.<shaft>`.
- Test: `tests/test_bench_part_sensors.py` (new). If the docs tests (tests/test_range_docs.py and the docs-example tests) parse config examples, the new example must pass them.

- [ ] **Step 1: Write the failing test** `test_a_beam_break_on_an_idea_sees_its_ball`: a beam break mounted on `intake.frame` across the plate idea reads broken with a ball there and clear without.
- [ ] **Step 2: Run it.** Expected: it FAILs only if sensors can't resolve the body; if it passes at once, that is the spec's "nothing new beyond names". Ledger that it passed first (a finding about the code, not the test) and keep it as a guard.
- [ ] **Step 3: Write the docs.**
- [ ] **Step 4: Run** the new test plus the docs tests (`-k docs`). Expected: pass.
- [ ] **Step 5: Commit** "Docs: Bench ideas on a robot".

### Task 7: The equivalence test (the anti-goal's guard)

**Files:**
- Create: `tests/bench_on_robot.py` (a helper). `robot_run(idea: Path, duration: float) -> list[dict]` returns per ball `{exit_speed, transit, out}`. It:
  - puts the idea on a standing KITBOT, its lowest bound 0.05 m above the carpet;
  - uses the matching range ball and `preload` = the sum of the inlet counts;
  - drives each shaft with the Bench's own controller (bench/run.py's `_Shafts` voltage for that shaft's speed each step) through the slot's PWM device.
- Create: `tests/test_bench_on_robot_equivalence.py`
- Create: `tests/bench_on_robot/packed.toml`: the packed idea (tools/squishy_speed/packed_belt.toml with its sloped floor as `role = "part"`).

**Interfaces:**
- Consumes: Tasks 2–5. The comparison is with `run_bench` on the same file, with every inlet spread set to 0 and `rate` high enough that the Bench's inlet rule, not the rate, spaces the balls (as preload does). Bench transit runs from spawn to outlet; robot transit runs from preload placement to `idea_out_t`.

- [ ] **Step 1: Write the tests** `test_curved_ramp_on_a_robot_matches_the_bench`, `test_hooded_fuel_on_a_robot_matches_the_bench` and `test_a_packed_idea_on_a_robot_matches_the_bench`:
  - the same count out;
  - mean exit speed within 3%;
  - mean transit within 5%.
- [ ] **Step 2: Run them.** Expected: pass. If the packed one misses only because of ball–ball contacts, then (per the spec) switch `ball_pairs=True` inside an idea's bounds for range balls. Record the ruling with both sets of numbers. Any other miss is a bug: use systematic-debugging.
- [ ] **Step 3: Run** the whole suite in the background to a log. Expected: green (or only known flakes, each named).
- [ ] **Step 4: Commit** "Bench ideas on a robot: the equivalence test against the Bench".
