# Plate roles and shaft-driven belts (bench-on-robot piece 2a) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every Bench plate says what it is on a robot (`role = "part" | "floor" | "belt"`), and a belt's surface speed
follows a shaft, on the Bench, with the shaft feeling the belt's load.

**Architecture:** A format change in the Bench parser (spec.py, spec_shapes.py, fields.toml); the build records each
belt plate's geom, shaft and pulley radius in the layout; each step the run sets the geom's MuJoCo surfacevel from the
shaft's speed, and the belt's friction on pieces goes back to the shaft as a torque (squishy: the same step; rigid and
flex: from the step's contact forces). Piece 2b reads `role` to decide what goes on a robot; nothing here touches the
robot.

**Tech Stack:** Python 3.11+, MuJoCo 4, numpy, tomlkit (editor), pytest.

**Spec:** docs/superpowers/specs/2026-12-21-bench-on-robot-design.md ("Floor plates and moving plates": the owner's
choice, the `role` table).

## Global Constraints

- `role`: `part` (default) | `floor` | `belt`. `belt` needs `shaft` and `pulley_diameter` (m, or `pulley_diameter_in`)
  and refuses `surface_speed`; `shaft` or `pulley_diameter` without `role = "belt"` is an error.
- A belt's speed = shaft rps x pi x pulley diameter; a positive shaft speed moves the surface along the plate's +x.
- On the Bench, `part` and `floor` behave exactly as plates do today (a `surface_speed` included); results of every
  existing bench file are unchanged (the oracle test, tests/test_bench_squishy_oracle.py, stays green).
- Every user-facing string through i18n, placeholders for key names and literal values; American spellings.
- Tests: `PYTHONPATH=$PWD /home/altainia/code/scrimmage/.venv/bin/python -m pytest -q -p no:cacheprovider ...`;
  never `uv run` in the repo root.

## Review Focus

1. A belt whose shaft has no motor (a free roller) or is coupled to another shaft: the belt follows whatever the
   shaft does; a free shaft is dragged by the balls. Test in Task 2.
2. A belt shaft that also carries wheels (a roller and its belt on one shaft): both loads reach the one dof. Covered
   by Task 2's reaction test summing both.
3. A bench file that names `role = "belt"` with a `shaft` defined in an `include`d file: the shaft check uses every
   shaft name in the merged file, as a wheel's does. Test in Task 1.
4. The moving-plate warning: a `belt` is driven, not a stand-in, so it gives no surface warning; `part` and `floor`
   with `surface_speed` still warn. Test in Task 1.
5. The Bench editor's plate form offers `role` (three choices), `shaft` (the idea's shafts) and `pulley_diameter`
   (a length with an inch form). Test in Task 3 against `fields_payload()`.

---

### Task 1: The format

**Files:**
- Modify: `scrimmage/bench/spec.py` (`Plate`, the plate key list near line 266, the shaft-name check near line 634,
  `surface_warning`'s callers so belts don't warn)
- Modify: `scrimmage/bench/spec_shapes.py` (`_parse_plate`)
- Modify: `scrimmage/bench/fields.toml`, `scrimmage/bench/fields.py` (a fixed choice kind `plate_roles`)
- Test: `tests/test_bench_plate_roles.py` (new)

**Interfaces:**
- Produces: `PLATE_ROLES = ("part", "floor", "belt")` in `scrimmage/bench/spec.py`; `Plate.role: str = "part"`,
  `Plate.shaft: str | None = None`, `Plate.pulley_diameter: float | None = None`.

- [ ] **Step 1: Write the failing tests** in `tests/test_bench_plate_roles.py`, each parsing a small bench (a FUEL
  piece, one inlet, one outlet, one shaft `s` with `wheel_inertia = 0.001`, one plate) through `parse_bench`:
  - `test_a_plate_is_a_part_by_default`: `plate.role == "part"`, `shaft is None`, `pulley_diameter is None`.
  - `test_a_floor_plate_keeps_its_surface_speed`: `role = "floor"`, `surface_speed = 1.0` parses; the surface
    warning is in the bench's warnings.
  - `test_a_belt_names_its_shaft_and_pulley`: `role = "belt"`, `shaft = "s"`, `pulley_diameter_in = 2` gives
    `pulley_diameter == pytest.approx(0.0508)`; no surface warning.
  - `test_a_belt_without_a_shaft_or_pulley_is_refused`: each missing one raises `BenchError` whose message names the
    missing key.
  - `test_a_belt_with_a_surface_speed_is_refused`: `BenchError` naming `surface_speed`.
  - `test_shaft_or_pulley_without_belt_is_refused`: `role = "floor"` with `shaft = "s"` raises, message names `role`.
  - `test_an_unknown_role_is_refused`: `role = "conveyor"` raises, the message lists `part, floor, belt`.
  - `test_a_belt_on_an_undefined_shaft_is_refused`: `shaft = "nope"` raises, the message lists the defined shafts;
    the error's key is `plate.<name>.shaft`.
  - `test_a_belt_shaft_from_an_include_is_found` (Review Focus 3): the shaft in an included file (written to
    `tmp_path`), the plate in the main one, parses.
- [ ] **Step 2: Run them**: `pytest tests/test_bench_plate_roles.py`. Expected: FAIL (unknown key `role`).
- [ ] **Step 3: Implement.** `_parse_plate` reads `role` (choice from `PLATE_ROLES`), `shaft` (text), and
  `pulley_diameter` (positive length) and enforces the Global Constraints' rules with i18n messages whose key names
  are placeholders. The shaft-name check sits beside the wheel's (same message shape: "{plate_table} '{name}' names
  shaft {shaft}, which is not defined; shafts: {shafts}"). Belts skip `surface_warning`. `fields.toml` gets
  `[plate.role]` (help: "what the plate is on a robot: part of the idea, the floor it stands in for (left off a
  robot), or a belt a shaft drives", `choices = "plate_roles"`, `default = "part"`), `[plate.shaft]` (`choices =
  "shafts"`), `[plate.pulley_diameter]` (`unit = "m"`, a length).
- [ ] **Step 4: Run** `pytest tests/test_bench_plate_roles.py tests/test_bench_spec*.py tests/test_i18n*.py`. Expected:
  pass (add any new strings to the catalogs the i18n tests ask for).
- [ ] **Step 5: Commit** "Bench: a plate's role (part, floor or belt), and a belt's shaft and pulley".

### Task 2: A belt follows its shaft, and loads it

**Files:**
- Modify: `scrimmage/bench/build.py` (`BenchLayout.belts`, `_add_static`, `flg_surfacevel`)
- Modify: `scrimmage/bench/run.py` (set the belts' surface speed each step; the rigid and flex reaction; the belt's
  power in its shaft's energy)
- Modify: `scrimmage/bench/squishy.py` (`_Surface`: read the geom's live surfacevel; the belt reaction)
- Test: `tests/test_bench_plate_roles.py`

**Interfaces:**
- Consumes: Task 1's `Plate.role`, `Plate.shaft`, `Plate.pulley_diameter`.
- Produces: `BenchLayout.belts: dict[int, tuple[str, float]]` (geom id -> shaft name, pulley radius);
  `set_belt_speeds(m: mujoco.MjModel, d: mujoco.MjData, layout: BenchLayout) -> None` in `scrimmage/bench/build.py`
  (writes `m.geom_surfacevel[g, 0] = qvel[shaft dof] * radius` for every belt; piece 2b calls it from the World too).

- [ ] **Step 1: Write the failing tests:**
  - `test_a_belt_runs_at_its_shafts_surface_speed`: a speed-controlled shaft at `target_rps = 5`, a belt with
    `pulley_diameter = 0.05`, a rigid `2024-note` dropped on it, 1.5 s: the NOTE's speed along x within 0.1 m/s of
    5 x pi x 0.05 (0.785 m/s); a negative `target_rps` carries it back.
  - `test_a_belt_carries_a_ball`: the same with `2026-fuel`: speed between the rolling fraction (k/(1+k), as in
    tests/test_bench_surface_speed.py) and the belt's speed.
  - `test_a_belts_load_reaches_its_shaft` (Review Focus 2): `SquishyContacts.apply` on a ball pressed on a belt
    plate whose shaft turns, the shaft also carrying a wheel the ball doesn't touch: the shaft dof's `qfrc_applied`
    equals `-(f . x_plate) * radius` from the ball's force in `xfrc_applied`, rel 1e-9.
  - `test_a_free_belt_is_dragged_by_a_ball` (Review Focus 1): a shaft with no motor, a ball rolling onto the belt at
    1 m/s: the shaft is turning (|rps| > 0.1) by the end, the right way (positive with the ball moving +x).
  - `test_belts_pass_the_energy_check`: the ball and NOTE runs above end `out` with every `EnergyCheck.ok`.
- [ ] **Step 2: Run them.** Expected: FAIL (the belt doesn't move).
- [ ] **Step 3: Implement.** Build: a belt plate's geom gets `surfacevel` zero and, after compile,
  `m.flg_surfacevel = True` when any belt exists (MuJoCo honors a runtime change; checked 2026-12-21). Run: call
  `set_belt_speeds` after `write_torques`, before `mj_step`. Squishy: `_Surface` reads `m.geom_surfacevel[g, 0]` live
  for every plate geom that has a surface speed or is a belt (replacing piece 1's cached `belt` float), and for a
  belt adds `-(f . x_geom) * radius` to the shaft dof's `qfrc_applied`. Rigid and flex: in `rigid_contacts`, the same
  torque from the step's contact force on a belt geom, applied on the next step (one step late: MuJoCo's contact
  forces are known only after its solve; ledger it as a ruling) and the belt's power into `shaft_energy`.
- [ ] **Step 4: Run** `pytest tests/test_bench_plate_roles.py tests/test_bench_surface_speed.py
  tests/test_bench_squishy.py tests/test_bench_squishy_oracle.py tests/test_bench_run.py`. Expected: pass.
- [ ] **Step 5: Commit** "Bench: a belt plate follows its shaft, and its load goes back to the shaft".

### Task 3: Editor, docs and the full suite

**Files:**
- Modify: `docs/bench.md` (the `[[plate]]` table: `role`, `shaft`, `pulley_diameter`; a short "Belts" paragraph with
  a worked example; a line that `floor` and `part` matter once an idea goes on a robot)
- Test: `tests/test_bench_plate_roles.py`, the docs tests

- [ ] **Step 1: Write the failing test** `test_the_editor_offers_the_plate_roles` (Review Focus 5):
  `fields_payload()["fields"]["plate.role"]["choices"] == "plate_roles"`, `fields_payload()["choices"]["plate_roles"]
  == ["part", "floor", "belt"]`, `fields_payload()["fields"]["plate.pulley_diameter"]["length"] is True`,
  `fields_payload()["fields"]["plate.shaft"]["choices"] == "shafts"`. Run it: it passes if Task 1 did fields.toml
  fully, else FAIL; fix in fields.toml/fields.py.
- [ ] **Step 2: Docs.** Write the table rows and the paragraph; run `pytest tests/test_bench_docs.py
  tests/test_i18n.py`. Expected: pass.
- [ ] **Step 3: Full suite** in the background to the workspace log (about 40 minutes). Expected: all pass.
- [ ] **Step 4: Commit** "Bench docs: plate roles and belts".
