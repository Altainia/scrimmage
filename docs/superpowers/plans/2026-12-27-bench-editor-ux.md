# Bench shape editor UX Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the Bench tab's shape editor readable and direct:
- orbit about the pointer, an axis triad and axis markers;
- a grouped inspector with help behind "?", settings shown only when they apply, and honest "(not set)" wording;
- shafts as folders, with rods, hide/show and a two-way hover;
- a velocity speed + angles mode;
- drag handles to move, resize and turn shapes.

**Architecture:**
- Field metadata (group, axis, when a field applies, unset wording, seeds) is added to `scrimmage/bench/fields.toml`
  and sent to the page by the existing fields payload.
- The page reads it generically. Hiding, grouping, mode switches and axis markers never hard-code a key list in JS.
- Every edit, including a drag, goes through `setKeys` in `bench.js`: one atomic `set` edit with dotted keys, where
  `None` removes a key. So the file stays the single source of truth and Undo stays one step per action.

**Tech Stack:** Python 3.11+ server (tomlkit edits), three.js with vendored OrbitControls, Playwright browser tests.

**Spec:** docs/superpowers/specs/2026-12-27-bench-editor-ux-design.md (read it first; it binds).

## Global Constraints

- Precondition: branch `bench-editor-fixes` (stale error, symmetric steps, min/max, inlet default) is merged to
  main. Rebase this branch onto main before Task 1, and read what it added to fields.toml and bench_fields.js
  (`limit`, step, min, max).
- No bench file format change and no physics change. Every edit writes today's keys.
- Field metadata lives in `scrimmage/bench/fields.toml`. JS never lists keys by name for grouping, hiding, axis
  markers or seeds.
- Every edit goes through `setKeys(pairs, version, file, field)` (static/bench.js:246). A value of `null` removes the
  key (server `bench_edits.set_value`). One user action is one edit and one Undo step.
- A setting that doesn't apply is hidden, even if the file holds a value for it (owner's ruling). A hidden value that
  makes the idea invalid has its error shown on the visible field that rules it out.
- Axis colors: X red, Y green, Z blue. The bench frame: "x forward, y across, z up" (docs/bench.md:156); the triad's
  labels use those words.
- Lengths show in the Units setting (in. or mm), angles in degrees, speeds in m/s. Every new word goes through
  `t()`/`i18n.t`, in American spelling; add en-GB entries only for words spelled differently.
- Gestures, in this order:
  1. a press on a handle edits;
  2. Ctrl (⌘ on macOS) + press on a face of the selected shape resizes that face;
  3. Shift + press on a face of the selected shape moves the shape along that face's axis;
  4. everything else is the camera: left orbits, Shift/Ctrl-left and right pan, the wheel zooms toward the pointer.
- Drags snap to the field's step and clamp to its min/max; a drag never sends a value the loader would refuse. Esc
  cancels a drag, which sends nothing.
- Included (read-only) entries get no handles and no mode-switch edits.
- Tests: `env PYTHONPATH=$PWD:$PWD/tests .venv/bin/python -m pytest -q -p no:cacheprovider <files>` from the worktree
  root. Don't use `-n`. Browser tests use tests/browser_harness.py.
- Commits end with `Co-Authored-By:` and the implementer's model line.

## Review Focus

1. A hand-written file with a hidden conflicting key (control = "free" plus target_rps = 40). The error shows on
   `control`, naming target_rps, and choosing a control clears it. Test in Task 3.
2. Undo right after a drag, and right after a mode switch, restores the file exactly (byte for byte, comments kept).
   Tests in Tasks 3 and 6.
3. Metric Units: drag labels, snapping and the velocity read-outs use mm, cm or m and m/s, and a dragged value
   round-trips without drift. Test in Task 6 (with Units = metric).
4. A wheel on a shared shaft: no drag gesture can send an off-axis center or a changed axis for one wheel. Test in
   Task 6.
5. A velocity of [0, 0, 0] in speed + angles mode: the angles show 0/0 (or the last non-zero direction), typing a
   speed writes along that direction, and nothing shows NaN. Test in Task 5.

---

### Task 1: Field metadata

**Files:**
- Modify: `scrimmage/bench/fields.toml` (every key), `scrimmage/bench/fields.py` (the `Field` dataclass, `_load`, and
  the payload function the session's `fields()` returns: find it with `grep -n "def fields_payload"`)
- Test: `tests/test_bench_fields.py`

**Interfaces:**
- Produces new optional keys in each `[section.key]` of fields.toml, sent in the fields payload under the same names:
  - `group: str`: a short heading id. The label goes through i18n, as `t(group label)` in the payload.
  - `axis: "x" | "y" | "z"`: per component; for a vector key, use `axes = true`, meaning components 0, 1, 2 are x, y,
    z.
  - `measures: "diameter" | "width" | "length" | "radius" | "thickness"`: a length along a shape dimension, for the
    axis marker.
  - `shown_when: {<key>: [values...]}` | `{<key>: "set"}` | `{<key>: "unset"}`: AND across keys, read against the
    entry's effective values (below).
  - `unset: str`: the wording after "(not set: …)" for an optional choice.
  - `seed: value`: the value a mode switch writes when the key becomes required.
  - `forbids: [keys]` / `requires: [keys]`: on a choice key, per choice value, as `[section.key.when.<value>]`
    sub-tables with `requires` and `forbids` lists.
  - `vector = "velocity"`: marks velocity keys for the mode switch.
- Produces `effective(section, values) -> dict` in fields.py, mirrored in JS as `effectiveOf(section, values)` in
  bench_fields.js. It fills derived values: shaft `control` = control if set, else "speed" if target_rps is set, else
  "voltage" if voltage is set, else "free"; plate `role` defaults to "part". Both sides share one rule table from
  fields.toml (`derived` in `[section.key]`), so they can't drift.

- [ ] **Step 1: Write failing tests** in tests/test_bench_fields.py:
  - `test_every_key_has_a_group`: every Field except `bench.*` has a non-empty group.
  - `test_shown_when_names_real_keys_and_values`: each shown_when key exists in the same section, and each listed
    value is one of that key's choices.
  - `test_every_optional_choice_says_what_unset_means`: every key with choices and no default has `unset`.
  - `test_shaft_modes`: as `assert`s, `effective("shaft", {"target_rps": 40})["control"] == "speed"`,
    `{"voltage": 6}` gives "voltage", and `{}` gives "free". The `when` tables: voltage requires ["voltage"] and
    forbids ["target_rps", "kP", "kS", "kV", "stator_limit", "supply_limit"]; speed requires ["target_rps", "kP"] and
    forbids ["voltage"]; free forbids all six of those plus "voltage".
  - `test_seeds_are_valid`: for every `requires` key, the seed exists. Building a minimal idea with each control and
    its seeds gives no errors (use the loader, `scrimmage/bench/spec.py`).
  - `test_axes_marked`: `wheel.center`, `plate.size` and `plate.rot_deg` have `axes`; `wheel.diameter` measures
    "diameter"; `inlet.velocity` is `vector = "velocity"`.
  - `test_payload_carries_metadata`: the session `fields()` payload has group, shown_when, unset, seed, axes,
    measures and vector for those keys.
- [ ] **Step 2: Run them** and expect them to FAIL: Field has no attribute `group`.
- [ ] **Step 3: Implement.** Write the metadata for every key, following the groups table below. Derive shown_when
  only where the loader refuses or ignores a key otherwise (read spec.py and build.py). List each such rule in the
  report. Fill the shaft `when` tables as tested.
  - Seeds: voltage 6.0, target_rps 40.0, kP 0.5, pulley_diameter 0.0508, coupled ratio 1.0.
  - coupled_to: `unset = "not coupled"`. ratio: `shown_when = {coupled_to = "set"}`.
  - motor, count, gearing and control: `shown_when = {coupled_to = "unset"}`.
  - Plate shaft and pulley_diameter: `shown_when = {role = ["belt"]}`. role = belt requires both.
  - Tighten help that restates its label.

  | section | groups, in order (keys) |
  |---|---|
  | shaft | Motor (motor, count, gearing) · Control (control, target_rps, voltage, kP, kS, kV, stator_limit, supply_limit) · Inertia (wheel_inertia, added_inertia) · Coupling (coupled_to, ratio) |
  | wheel | Shaft (shaft) · Placement (center, axis) · Size (diameter, width) · Surface (tread) |
  | plate | Placement (center, rot_deg) · Size (size) · Surface (material) · Role (role, shaft, pulley_diameter, surface_speed) |
  | bar | Placement (a, b, center, axis) · Size (length, diameter) · Surface (material) |
  | curve | Placement (center, axis, zero_dir) · Arc (radius, radius_start, radius_end, start_deg, end_deg) · Size (width, thickness) · Surface (material) |
  | cad | Source (part, mesh, units) · Placement (center, rot_deg) · Surface (material, tread, slots) |
  | inlet | Placement (center, size) · Feed (count, rate, seed) · Motion (velocity, spin) · Spread (spread_speed, spread_position, spread_time) |
  | outlet | Placement (center, size) |
  | piece | Kind (name, preset, kind, shape, mesh, units) · Size and mass (size, mass, inertia, inertia_factor) · Squish and bounce (stiffness_n, stiffness_exponent, stiffness, restitution, flex) · Air (drag_coefficient, spin_damping) |
  | flight, run, sweep | one group each, named after the section |

  Keys that exist in fields.toml but not in this table go in the nearest group. List them in the report.
- [ ] **Step 4: Run** tests/test_bench_fields.py, test_bench_spec.py and test_bench_server.py. Expect PASS.
- [ ] **Step 5: Commit:** "Bench fields: groups, axes, when a field applies, unset wording, seeds".

### Task 2: View: orbit about the pointer, axis triad, axis markers

**Files:**
- Create: `scrimmage/assembler/static/bench_axes.js` (triad and markers)
- Modify: `scrimmage/assembler/static/bench_edit.js` (initView, around lines 291-343; the field rows' hover/focus
  hooks)
- Test: `tests/test_bench_browser.py`

**Interfaces:**
- Consumes: Task 1's `axes`, `axis` and `measures` in the fields payload.
- Produces:
  - `makeTriad(renderer) -> {render(camera), dispose()}`: drawn in its own small viewport, bottom-left, about 80 px.
  - `showMarker(scene, {instance, kind: "move"|"size"|"turn"|"measure", axis, frame}) -> void` and
    `clearMarker() -> void`.
  - In bench_edit.js: `markAxis(key, component|null)` and `unmarkAxis()`, called from the field rows' mouseenter,
    focusin, mouseleave and focusout. The test hook `window.__scrimmageBench.editor.marker` is `{instance, kind,
    axis}` or null, and `.triad` is true when drawn.

- [ ] **Step 1: Failing browser tests:**
  - `test_shape_editor_orbits_about_the_pointer`: open a pinch example in Edit shape. Drag-orbit starting over the
    top wheel. Assert `editor.pivot()` is within 0.02 m of a point on that wheel, using `cursorOrbit`'s `pivot()`
    exposed on the hook.
  - `test_shape_editor_shows_an_axis_triad`: `editor.triad === true`, and the triad's three labels are in the DOM
    or in the hook as ["x forward", "y across", "z up"], translated.
  - `test_focusing_an_axis_box_marks_that_axis_on_the_shape`: select plate `feeder`. Focus its size z box:
    `marker == {instance: "plate.feeder", kind: "size", axis: "z"}`. Hover the rot_deg y box: kind "turn", axis
    "y". Blur and unhover: marker is null. Focusing wheel `top`'s diameter box: kind "measure", axis null.
- [ ] **Step 2: Run them** and expect them to FAIL.
- [ ] **Step 3: Implement.**
  - Use `cursorOrbit(controls, root)` from orbitpivot.js, as part3d.js:108 does.
  - The triad is a second, small orthographic camera that copies the main camera's rotation, rendered in a scissored
    corner viewport.
  - Each marker is built in the shape's own frame. Size and measure draw a dimension line with end ticks across the
    shape's extent on that axis; move draws an arrow from the center; turn draws a ring about the axis in the
    x-then-y-then-z rot_deg frame (spec, "Calls made after review" 4).
- [ ] **Step 4: Run** test_bench_browser.py. Expect PASS.
- [ ] **Step 5: Commit:** "Bench editor: orbit about the pointer, axis triad, axis markers".

### Task 3: Inspector: help behind "?", groups, settings that apply, unset wording, mode switches

**Files:**
- Modify: `scrimmage/assembler/static/bench_fields.js` (`fieldRow` at line 231; the choice select's empty option at
  line 261), `scrimmage/assembler/static/bench_edit.js` (`drawInspector` at line 151),
  `scrimmage/assembler/static/app.css`
- Create: `scrimmage/assembler/static/bench_modes.js`: the mode-switch edit and the remembered values
- Test: `tests/test_bench_browser.py`, `tests/test_bench_server.py`

**Interfaces:**
- Consumes: Task 1's metadata and `effectiveOf`.
- Produces:
  - `helpButton(def) -> HTMLElement`: a "?" button, with the popover as its `aria-describedby`.
  - `applies(section, name, key) -> boolean`: shown_when against effectiveOf.
  - `switchMode(section, name, key, value) -> Promise<boolean>`: one `setKeys` call that sets `key`, adds each
    `requires` key missing a value (the remembered value, else the seed), and sets each `forbids` key to null,
    remembering what it held.
  - `remembered: Map<"file|section.name.key", value>`: kept for the editor session.

- [ ] **Step 1: Failing tests:**
  - `test_help_is_behind_a_question_mark`: no help paragraph is visible by default. Focusing a field's "?" shows the
    popover, whose text equals the field's help.
  - `test_fields_are_grouped`: a selected shaft shows the headings Motor, Control, Inertia and Coupling in order,
    with separators.
  - `test_only_settings_that_apply_show`:
    - a shaft with control speed shows target_rps and kP, and no voltage box;
    - switching to voltage shows voltage and hides target_rps;
    - with coupled_to set, motor, count, gearing and control are hidden and ratio shows;
    - a plate with role part has no pulley_diameter box.
  - `test_switching_control_is_one_edit_and_one_undo`:
    - speed (target_rps 40, kP 0.5) → voltage writes voltage = 6.0 and removes target_rps and kP in one edit;
    - Undo restores the file byte for byte;
    - voltage → speed restores target_rps = 40 and kP = 0.5 (remembered), not the seeds.
  - `test_unset_says_what_it_means`: shaft control's empty option text contains the unset wording;
    coupled_to's says "not coupled".
  - `test_a_hidden_conflicting_value_shows_its_error_on_the_field_that_rules_it_out` (Review Focus 1): a file with
    control = "free" and target_rps = 40 shows an error under control naming target_rps. Choosing control speed
    clears it.
  - Server test `test_set_with_none_removes_keys_atomically`: one `set` edit with `values = {"shaft.top.voltage":
    6.0, "shaft.top.target_rps": None}` writes one Undo step.
- [ ] **Step 2: Run them** and expect them to FAIL.
- [ ] **Step 3: Implement.** Route a server error whose field is a hidden key to the visible key that hides it: the
  first shown_when key of the hidden field.
- [ ] **Step 4: Run** test_bench_browser.py, test_bench_server.py and the i18n tests. Expect PASS.
- [ ] **Step 5: Commit:** "Bench inspector: help behind ?, groups, only settings that apply, mode switches".

### Task 4: Shafts as folders, rods, hide/show, two-way hover

**Files:**
- Modify: `scrimmage/assembler/bench_view.py` (add `shafts`), `scrimmage/assembler/static/bench_edit.js`
  (`renderEntries` at line 135, `build` at line 365, `add` at line 207, hover at lines 489-556),
  `scrimmage/assembler/static/app.css`
- Test: `tests/test_bench_view.py`, `tests/test_bench_browser.py`

**Interfaces:**
- Produces:
  - `bench_view(...)["shafts"]`: a list of `{"instance": "shaft.<name>", "a": [x,y,z], "b": [x,y,z], "radius": r}`
    for each shaft with at least one wheel. It runs along the wheels' common axis, spanning the outermost wheel
    faces plus 0.02 m each end. r = 0.006 m.
  - `editor.hidden: Set<instance>`, kept per idea in sessionStorage under `bench-hidden:<file>`.
  - Test hooks `editor.listHover` (the instance highlighted by a list hover) and `editor.rowHovered` (the row
    highlighted by a 3D hover).

- [ ] **Step 1: Failing tests:**
  - test_bench_view `test_shafts_have_rods`: the pinch example has shafts `shaft.top` and `shaft.bottom` with a/b
    on their wheel's axis line.
  - Browser `test_wheels_are_listed_under_their_shaft`: the row `wheel.top` is a child of the `shaft.top` folder, and
    the folder collapses. A wheel naming a missing shaft is at top level with its error.
  - `test_a_shaft_rod_is_drawn_and_selects_the_shaft`: clicking the rod's screen position selects `shaft.top`.
  - `test_hide_and_show_parts`:
    - the eye on `plate.feeder` hides it: not drawn, and a click there reaches what's behind;
    - the row is dimmed with a crossed eye;
    - the shaft's eye hides its rod and wheels;
    - Show all restores everything;
    - a reload keeps the hidden set; the file is unchanged.
  - `test_hover_is_two_way`: hovering the `wheel.top` row sets `listHover` to "wheel.top"; hovering the wheel in 3D
    sets `rowHovered` to "wheel.top".
  - `test_add_wheel_on_a_selected_shaft_lands_on_its_axis`: with `shaft.top` selected, Add wheel makes a wheel with
    shaft = "top", on the axis line, past the last wheel, with no errors.
- [ ] **Step 2: Run them** and expect them to FAIL.
- [ ] **Step 3: Implement.** Follow the Part tab's hide implementation (part3d.js, the comment at line 10, and its
  tree eye buttons) for markup and CSS. Reuse the classes.
- [ ] **Step 4: Run** test_bench_view.py and test_bench_browser.py. Expect PASS.
- [ ] **Step 5: Commit:** "Bench editor: shafts as folders with rods, hide and show, two-way hover".

### Task 5: Velocity mode switch

**Files:**
- Modify: `scrimmage/assembler/static/bench_fields.js` (`vectorBoxes` at line 144; the field's label row)
- Test: `tests/test_bench_browser.py`

**Interfaces:**
- Consumes: Task 1's `vector = "velocity"`.
- Produces:
  - `toAngles([x,y,z]) -> {speed, up, left}` and `fromAngles({speed, up, left}) -> [x,y,z]`, exported for tests.
  - up = atan2(z, hypot(x, y)) in degrees; left = atan2(y, x) in degrees; components round to 0.001.
  - Mode per field in sessionStorage under `bench-vmode:<section>.<key>`; the default is "xyz".

- [ ] **Step 1: Failing tests:**
  - `test_velocity_xyz_shows_the_speed`: an inlet with velocity [2, 0, 0] shows the read-out "speed 2.00 m/s".
  - `test_velocity_speed_and_angles_round_trip`:
    - switch to speed + angles: the boxes show 2.00, 0 and 0;
    - type up 20: the file holds [1.879, 0.0, 0.684] (±0.001), and the read-out shows x, y and z;
    - type speed 3: the direction is kept;
    - switch back: the boxes show the components.
  - `test_zero_velocity_has_no_nan` (Review Focus 5): velocity [0, 0, 0] in angles mode shows 0, 0 and 0. Typing
    speed 1 writes [1, 0, 0]; no box anywhere contains "NaN".
- [ ] **Step 2: Run them** and expect them to FAIL.
- [ ] **Step 3: Implement.** The switch sits at the right end of the label row as a two-part segmented control. At
  speed 0, keep the last angles shown.
- [ ] **Step 4: Run** test_bench_browser.py. Expect PASS.
- [ ] **Step 5: Commit:** "Bench inspector: velocity as components or speed and angles".

### Task 6: Handles

**Files:**
- Create: `scrimmage/assembler/static/bench_handles.js`
- Modify: `scrimmage/assembler/static/bench_edit.js` (pointer handlers `onMove`/`onUp` at lines 544-563 and the
  pointerdown at line 340; selection)
- Test: `tests/test_bench_browser.py`

**Interfaces:**
- Consumes: Task 4's shaft rods and `hidden`; Task 1's metadata; the step/min/max from the bug-fix branch.
- Produces:
  - `attachHandles(ctx) -> {update(selection), dispose(), dragging: boolean}`. `ctx` holds the scene, camera,
    renderer, controls, the view payload, `valueOf` and `setKeys`.
  - The handle kinds per entry kind (a pure function `handlesFor(section, values, shaftInfo) -> [{kind:
    "move"|"face"|"turn", axis, face?, keys}]`), exported for tests:
    - plate, inlet, outlet: move ×3, face ×6, turn ×3 for a plate (rot_deg), none for inlet and outlet;
    - wheel alone on its shaft: move ×3, face (rim → diameter, sides → width), turn ×2 about the axes perpendicular
      to its `axis`;
    - wheel on a shared shaft: move ×1 along the shaft axis, face (rim, sides), no turn;
    - shaft rod: move ×3 and turn ×2, carrying every wheel and belt on the shaft in one edit;
    - bar: move ×3, face (ends → length; rim → diameter), turn ×2;
    - curve and cad: move ×3, turn as their rotation keys allow (curve `axis`/`zero_dir`; cad rot_deg ×3), no
      face, unless a key maps cleanly.
  - Test hooks `editor.handles` (a list of `{kind, axis, face, screen: [x,y]}`) and `editor.dragLabel` (string or
    null).

- [ ] **Step 1: Failing tests:**
  - `test_handles_for_kinds`: a node-free check of `handlesFor` through `page.evaluate` for each kind above,
    including the shared-shaft wheel. It gets no off-axis move and no turn.
  - `test_drag_a_face_resizes_that_side_only`: drag plate feeder's +x face 2 cm. size x grows by 0.02 and center x by
    0.01, in one edit. Undo restores both (Review Focus 2). `dragLabel` showed "x 28.00 cm" or the in. equivalent
    during the drag.
  - `test_drag_an_arrow_moves`, `test_drag_a_ring_turns_one_component`: the rot_deg y ring changes only rot_deg[1],
    in 5° steps.
  - `test_drags_snap_and_clamp`: a drag of 3.3 mm with a 10 mm step writes a multiple of the step; dragging past max
    stops at max; nothing is refused.
  - `test_metric_units_drag` (Review Focus 3): with Units = metric, the label is in mm or cm, and the written value
    is exact to the step.
  - `test_ctrl_and_shift_face_drags`: Ctrl+drag a face resizes and Shift+drag a face moves. Ctrl or Shift+drag on
    empty space pans: the camera target moves and the file is unchanged.
  - `test_shared_shaft_wheel_stays_on_axis` (Review Focus 4): no handle drag on a shared-shaft wheel changes its axis
    or moves it off the line. Dragging the shaft rod's move arrow moves both wheels in one edit.
  - `test_esc_cancels_a_drag` and `test_no_handles_on_hidden_or_included_entries`.
  - `test_plain_drag_still_orbits`: a drag starting off the handles leaves the file unchanged and turns the camera.
- [ ] **Step 2: Run them** and expect them to FAIL.
- [ ] **Step 3: Implement.**
  - Handles are three.js meshes in an overlay scene rendered after the main one, at a constant screen size:
    squares about 12 px, arrows 60 px, rings 50 px radius.
  - Picking runs before OrbitControls sees the event: on capture, call `stopImmediatePropagation` on a hit.
  - A drag projects the pointer onto the handle's axis line (move, face) or onto the ring's plane (turn), snaps and
    clamps in SI, previews by moving the meshes locally, and on release sends one `setKeys` with every changed key.
  - Labels use the Units formatter from bench_fields.js.
- [ ] **Step 4: Run** test_bench_browser.py. Expect PASS.
- [ ] **Step 5: Commit:** "Bench editor: drag handles to move, resize and turn".

### Task 7: Docs

**Files:**
- Modify: the Bench tab doc that test_bench_tab_docs.py checks (find it with `grep -n "md" tests/test_bench_tab_docs.py`),
  and docs/bench.md where it describes the editor
- Test: `tests/test_bench_tab_docs.py`

- [ ] **Step 1:** Add to the docs test an assertion that the doc names: the handles and their shortcuts, the axis
  triad, hide and show, shafts as folders and the velocity switch. Run it and expect FAIL.
- [ ] **Step 2:** Write the doc sections in student words. Run all tests/test_bench*.py, tests/test_i18n*.py and
  tests/test_vendor_skips.py. Expect PASS.
- [ ] **Step 3: Commit:** "Docs: the Bench shape editor's handles, triad, folders and velocity modes".
