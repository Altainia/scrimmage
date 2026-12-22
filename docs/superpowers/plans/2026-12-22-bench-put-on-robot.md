# Put on a robot… (Bench idea placement GUI) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A student puts a Bench idea on a robot entirely from the GUI: Bench tab **Put on a robot…** → the Robot tab
with **Add** filled in → place it (nudges, **Snap** to an inlet/outlet), pick its **Hand-off**, give its device IDs,
and see overlap warnings in the tree.

**Architecture:** Server side, the Robot tab's state learns a third part source (`bench`) with a small `idea`
summary, the library gains a **Bench ideas** list, and the assembler gets three new edit ops (`snap`, `handoff`, plus
`add` taking `bench`), all through `RobotMixin._apply` → `ConfigDoc.apply` (tomlkit, one undo step each) →
`validate.check`, which also adds overlap warnings. Client side, library.js / tree.js / inspector.js / view3d.js grow
a bench branch; the Bench tab gets a button and dialog that open the robot config (`/api/app/open`) and hand the idea
to the reloaded Robot tab through the URL hash.

**Tech Stack:** Python 3.11+, MuJoCo 4 (`mj_kinematics`, `mj_geomDistance`), tomlkit, vanilla ES modules + three.js,
pytest + Playwright.

**Spec:** /home/altainia/code/scrimmage-aim/docs/superpowers/specs/2026-12-21-bench-on-robot-design.md,
"### Piece 3: Put on a robot… (the GUI)", plus piece 2's "Put on a robot… asks about each moving plate and each plate
under an inlet" (its "Floor plates and moving plates"). Builds on branch `bench-aim-speed` (pieces 2b, 2c, 2d).

## Global Constraints

- Web strings through `t` from `static/i18n.js` (or `data-i18n` / `data-i18n-title` / `data-i18n-aria-label` in
  index.html); Python strings through `scrimmage.i18n.t`; key names and literal values as placeholders
  (`{intake_part_setting}`), never inside the translated words.
- `scrimmage/locales/en-GB.json` entries only where the British spelling differs. American spellings everywhere.
- Robots/configs without bench parts behave and render exactly as before: same state JSON keys and values, same
  view JSON, same warnings, same library entries plus an empty `ideas` list.
- Every robot-config edit goes through `RobotMixin._apply` → `self.robot.apply(fn)` (tomlkit, comments and order
  kept) → `validate.check` → `commit`: one undo/redo step each. No hand-rolled TOML. Bench-file edits (plate roles) go
  through the existing `POST /api/bench/edit` `set {values}` op.
- Tests: `PYTHONPATH=$PWD:$PWD/tests /home/altainia/code/scrimmage/.venv/bin/python -m pytest -q -p no:cacheprovider <files>`
  run from the worktree root. Never `uv run`.
- Browser tests wait on the page they end on: after anything that reloads (`/api/app/open`), wrap the click in
  `page.expect_navigation()` and only then wait for the new page's state (a past flake waited on a page about to
  reload).
- The API contract docstring at the top of `scrimmage/assembler/server.py` is updated for every new route, op and
  state key.

## Decisions (my calls)

1. **Bench ideas list scope** (my call): Bench files (`bench_session._is_bench`) directly in the config's folder,
   in each of its immediate subfolders, and in the session's `extra_folders`; the common layout is `ideas/` beside
   the robot, and `../ideas` is reached by the existing **Add folder…**.
2. **Non-ball idea** (my call): listed with its Add button disabled and the reason under it, the text of
   `bench_part.check_piece`'s message, so the library and the config refusal say the same thing. An idea that
   doesn't parse is listed with its error, like a broken part folder. A ball mismatch with the field is left to the
   Add's own validation error (it names both pieces).
3. **A Bench idea can't be the root** (my call): on a robot with no parts the Add dialog says so and its OK button
   is disabled, in place of "this will be the robot's root part".
4. **Bench part state** (my call): `params` is `{}` for a bench part; its `mass` and `preload` go in
   `idea: {file, mass, preload, slots, inlets, outlets}`, read from the idea file itself (cached by mtime/size/inode,
   like `_part_meshes`), so the inspector and Device IDs work while the robot has errors. `mass`/`preload` are still
   written by the existing `params` op.
5. **Snap math** (my call, server side): the frame body `<part>.frame` at the start pose gives `x_F, R_F`; for our
   point `c` (box center, frame coords) and target world point `T`, `d = (T - R_F c) - x_F` and
   `pos' = pos + R_rot R_F^T d` with `R_rot` from `parts.model.quat_from_rpy(rot)`; `rot` and `attach` are kept.
   Done in Python so the client never re-implements the rpy convention. Rounded to 1e-6 m as the nudges are.
6. **Which of ours snaps** (my call): target an inlet → our outlet (default our first); target an outlet → our
   inlet (default our first); a select lets the student pick another when there are several.
7. **The counted path's snap target** (my call): only `[shooter.intake]`'s zone center, treated as an outlet (our
   inlet goes on it): it is the one place the counted path physically meets a ball; a `launcher_part` hand-off places
   balls at the idea's inlet wherever it is, so there is nothing to line up there. Snap first, then Hand-off (writing
   `intake_part` removes the zone).
8. **Snap refusals** (my call): a target on this idea, or on a part that hangs on it (it would move with it), is not
   offered and is refused by the op.
9. **Hand-off writes** (my call): "Feeds the shooter's path" sets `intake_part = <name>` and removes `[shooter.intake]`;
   "Fed by the shooter's path" sets `launcher_part = <name>` and removes the launcher model's keys
   (`shooter.LAUNCHER_ONLY`: part, fit, setup, wheels, hood); either clears the other key if it named this part;
   "Neither" removes the key naming this part. One undo step; the notice names what was removed. Other conflicts
   (lane count, a `beam_break at = "launcher"`) are left to validation's own messages.
10. **Rename** (my call): renaming a part also rewrites `[shooter] intake_part` / `launcher_part` naming it (as it
    rewrites `attach`); removing one is left to validation's message.
11. **Overlap** (my call): at the start pose, each idea shape geom (contype 8, conaffinity 0) against every other
    robot geom that collides natively (contype or conaffinity non-zero) or is another idea's shape, excluding its own
    part; AABB first, then `mujoco.mj_geomDistance(m, d, g1, g2, 0, None) < -0.002` (2 mm, so a flush mounting face
    doesn't warn). One warning per pair of parts, on field `<idea>/overlap`, naming the first geom pair.
12. **Put on a robot… robot list** (my call): robot configs (`classify(...) == "robot"`) in the session folder and
    its parent (ideas usually sit in a subfolder of the robot's folder). None found: the dialog says so and offers
    **Start page** (its New robot makes one); nothing else.
13. **Handing the idea to the Robot tab** (my call): the URL hash, `#robot&token=…&add_bench=<absolute idea path>`,
    read once at app.js load (before `setTab` rewrites the hash). No server-side pending state.
14. **Plate questions** (my call): asked for plates with no `role` written whose `surface_speed` is non-zero, or that
    are the first plate a ray straight down from an inlet's center hits (`mj_ray` on the Bench model). The answer is
    written even when it is `part`, so it isn't asked again. Choosing **belt** asks for its shaft (the idea's shafts)
    and pulley diameter (Units setting), and removes `surface_speed`, in the same bench edit.
15. **Library/state `ideas` and view `ideas` keys** (my call): the library always has `ideas` (empty list); the view
    JSON gets `ideas` only when the robot has an idea, so a robot without one gets byte-identical view JSON.

## Review Focus

1. The written `bench` path from Put on a robot…, for a robot in the session's parent and for one in the session
   folder itself: it resolves, from the robot's folder, to the idea file (relative, or `{cad}`-portable as part
   folders are). Tests in Task 6.
2. Snap with a non-zero `rot` on the idea and an attach target whose mount is itself rotated: the two box centers
   coincide afterwards. Test in Task 4.
3. Renaming an idea named by `[shooter] intake_part` keeps the robot valid (the key follows). Test in Task 1.
4. The idea file edited on the Bench tab while the Robot tab is open (a shaft added): the robot reloads it like a
   changed part folder, and Device IDs gain the row. Test in Task 1 (`_parts_look` covers the idea file).
5. A robot without any bench part: state, view and warnings unchanged. Tests in Task 1 (state), Task 4 (view) and
   Task 5 (warnings), each against `configs/kitbot.toml` and `configs/swerve.toml`.

---

### Task 1: The server knows a bench part (state, add, rename, watched file, grip sweep)

**Files:**
- Modify: `scrimmage/assembler/app_robot.py` (`state()` ~60-75, `_part_files`, `_apply` add)
- Modify: `scrimmage/assembler/edits.py` (`add_part` ~91-96, `rename_part` ~157)
- Modify: `scrimmage/blocks/sweep.py` (`_check_grip` ~173-177)
- Modify: `scrimmage/assembler/server.py` (API docstring: `/api/robot/state` parts' `bench`, `idea`; `shooter`)
- Create: `tests/assembler_idea_fixtures.py`
- Test: `tests/test_assembler_edits.py`, `tests/test_assembler_server.py`, `tests/test_blocks_sweep.py`

**Interfaces:**
- Produces: `tests/assembler_idea_fixtures.py: write_idea_robot(folder: Path, *, shooter: bool = False,
  rigid: bool = False) -> Path` — writes `robot.toml` (KITBOT + the 2026 range via `range_fixtures.range_cfg`,
  dumped with tomlkit; with `shooter`, `handoff_fixtures`' `[shooter]` with a `[shooter.intake]`) and
  `ideas/tray.toml` (`handoff_fixtures.TRAY_OUT` plus a motorized shaft `roller` and one `[[inlet]] feed`),
  `ideas/launch.toml` (`LAUNCH`), and with `rigid` `ideas/brick.toml` (a rigid `[piece]`). Returns the config path.
- Produces: robot state part entry `"bench": str | None` (as written); for a bench part `"params": {}` and
  `"idea": {"file": abs str, "mass": float | None, "preload": int, "slots": {shaft: "motor"}, "inlets": [names],
  "outlets": [names], "error": str | None}`; non-bench parts have no `idea` key. Top-level
  `"shooter": None | {"intake_part": str | None, "launcher_part": str | None, "intake_zone": bool}` — only present
  when the doc has an idea part (decision 15's rule: no new keys for robots without one).
- Produces: `edits.add_part(doc, *, name, stock=None, path=None, bench=None, attach=None, pos=None, rot=None,
  params=None, ids=None, defaults=None)`; exactly one of the three, else
  `EditError(f"{name}/part", t("give exactly one of stock, path or bench"))`.

- [ ] **Step 1: Write the failing tests**

```python
# test_assembler_edits.py
def test_add_a_bench_part_writes_bench_and_its_placement(tmp_path):
    cd = doc_for(tmp_path, "kitbot")
    new = cd.apply(lambda d: edits.add_part(d, name="tray", bench="ideas/tray.toml", attach="drive.top",
                                            pos=[0.3, 0, 0.05], ids={"roller": "TalonFX:9"}))
    part = tomllib.loads(new)["part"][-1]
    assert part == {"name": "tray", "bench": "ideas/tray.toml", "attach": "drive.top", "pos": [0.3, 0, 0.05],
                    "ids": {"roller": "TalonFX:9"}}

def test_add_refuses_two_sources():
    with pytest.raises(EditError, match="give exactly one of stock, path or bench"):
        edits.add_part(tomlkit.document(), name="x", stock="arm", bench="a.toml")

def test_rename_an_idea_rewrites_the_shooter_keys(tmp_path):
    # a doc with [shooter] intake_part = "tray"; rename tray -> scoop
    ...
    assert doc["shooter"]["intake_part"] == "scoop"

# test_assembler_server.py
def test_state_of_a_bench_part(served, tmp_path):
    cfg = write_idea_robot(tmp_path / "r", shooter=True)   # with a [[part]] bench = "ideas/tray.toml", mass = 2.0
    c, _ = served(text=cfg.read_text(), name="r/robot.toml")
    _, s = c.get("/api/robot/state")
    p = next(x for x in s["parts"] if x["name"] == "tray")
    assert p["bench"] == "ideas/tray.toml" and p["params"] == {}
    assert p["idea"]["mass"] == 2.0 and p["idea"]["slots"] == {"roller": "motor"}
    assert p["idea"]["inlets"] == ["feed"] and p["idea"]["outlets"] == ["out"]
    assert s["shooter"] == {"intake_part": None, "launcher_part": None, "intake_zone": True}

def test_state_without_an_idea_has_no_new_keys(served):
    for src in ("configs/kitbot.toml", "configs/swerve.toml"):
        c, _ = served(src=src, name=Path(src).name)
        _, s = c.get("/api/robot/state")
        assert "shooter" not in s
        assert all("bench" not in p and "idea" not in p for p in s["parts"])

def test_an_outside_edit_to_the_idea_file_reloads_the_robot(served, tmp_path):
    # add a second motorized shaft "kicker" to ideas/tray.toml on disk; the next state's idea slots list it
    ...
    assert p["idea"]["slots"] == {"roller": "motor", "kicker": "motor"}

# test_blocks_sweep.py
def test_a_bench_part_grip_sweep_is_refused(tmp_path):
    # robot with a bench part "tray"
    with pytest.raises(ValueError, match="tray is a Bench idea; it has no grip"):
        run_sweep(_program(path), {"grip": "tray"}, ["hdpe"], tmp_path / "t-runs")
```

(`bench` and `idea` are added only to bench parts, and `shooter` only when the robot has one, so a robot without
ideas has the same state keys as before; tree.js and inspector.js read `p.bench`.)

- [ ] **Step 2: Run them; they fail** (unknown `bench` kwarg; no `idea`; sweep's stock/path message).

Run: `PYTHONPATH=$PWD:$PWD/tests /home/altainia/code/scrimmage/.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_assembler_edits.py tests/test_assembler_server.py tests/test_blocks_sweep.py`

- [ ] **Step 3: Implement.**
  - `edits.add_part`: the `bench` source; `rename_part` also rewrites `doc["shooter"]["intake_part"|"launcher_part"]`
    equal to the old name (via `_set_value`).
  - `app_robot._apply("add")`: a `bench` string is made portable like `path` (`self._portable(...)`).
  - `app_robot.state()`: bench parts as above, `RobotMixin._idea_summary(path: str) -> dict` (uses
    `parts.assemble.bench_path`, `bench.spec.load_bench`; motorized shafts are `{name: "motor"}`; a load error goes
    in `error`).
  - `_part_files`: for a bench part, the idea file and its `include`d files (so `_parts_look` sees an outside edit).
  - `sweep._check_grip`: `if "bench" in part:` raise `t("can't sweep the grip of {grip}: {name} is a Bench idea; it "
    "has no grip (its materials and treads set its friction)", ...)`.

- [ ] **Step 4: Run the tests; they pass.** Same command, plus `tests/test_bench_part_config.py tests/test_i18n_calls.py`.

- [ ] **Step 5: Commit** — `Robot tab: a Bench idea part in the state, Add and rename; its file is watched; a grip sweep says it has no grip`

---

### Task 2: The library's Bench ideas list and Add for an idea

**Files:**
- Modify: `scrimmage/assembler/library.py` (new `ideas()`), `scrimmage/assembler/app_robot.py` (`library()`)
- Modify: `scrimmage/assembler/static/library.js` (new section after **Part folders**, `openAdd`, `submitAdd`)
- Modify: `scrimmage/assembler/static/tree.js` (~70: the source label)
- Modify: `scrimmage/assembler/static/app.js` (`ideaMeta(path)` beside `folderMeta`)
- Modify: `docs/assembler.md` ("## Adding parts": Bench ideas), `scrimmage/assembler/server.py` (library contract)
- Test: `tests/test_assembler_server.py`, `tests/test_assembler_browser.py`

**Interfaces:**
- Consumes: Task 1's `add_part(bench=...)`, state `bench`/`idea`, `write_idea_robot`.
- Produces: `library.ideas(dirs: list[Path], config_dir: Path) -> list[dict]`, each
  `{"name": [bench] name or stem, "path": relative to config_dir (as `_rel`), "file": abs str, "slots": {...},
  "inlets": [...], "outlets": [...], "error": str | None, "why_not": str | None}`; `/api/robot/library` gains
  `"ideas"`. `app.js: ideaMeta(path) -> entry | null` (normalized like `folderMeta`). Add source `{bench: path}`.
- Produces: `library.js: openAddIdea(entry)` exported (Task 6 calls it).

- [ ] **Step 1: Write the failing tests**

```python
def test_library_lists_bench_ideas(served, tmp_path):
    cfg = write_idea_robot(tmp_path / "r", rigid=True)
    c, _ = served(text=cfg.read_text(), name="r/robot.toml")
    _, lib = c.get("/api/robot/library")
    by = {i["path"]: i for i in lib["ideas"]}
    assert by["ideas/tray.toml"]["why_not"] is None and by["ideas/tray.toml"]["slots"] == {"roller": "motor"}
    assert "only balls run on a robot" in by["ideas/brick.toml"]["why_not"]

def test_library_of_a_robot_without_ideas_is_unchanged_but_for_an_empty_list(served):
    c, _ = served()
    _, lib = c.get("/api/robot/library")
    assert lib["ideas"] == [] and set(lib) == {"stock", "folders", "ideas"}

# browser
def test_add_a_bench_idea_from_the_library(make_page, tmp_path):
    # robot from write_idea_robot (subdir "r"); click Add on "tray" (aria-label "Add tray (Bench idea)"),
    # dialog source reads "Bench idea: ideas/tray.toml", attach drive.top, OK
    # wait: __scrimmage.state.parts has tray with bench, and __scrimmage.scene.instances includes "tray"
    assert page.inner_text('#tree [data-name="tray"] .tree-src') == "Bench idea ideas/tray.toml"
    assert page.is_disabled('button[aria-label="Add brick (Bench idea)"]')

def test_a_bench_idea_cant_be_the_first_part(make_page, tmp_path):
    # an empty robot.toml beside ideas/: Add tray → the dialog says a Bench idea goes on another part; OK disabled
```

- [ ] **Step 2: Run; they fail.**

- [ ] **Step 3: Implement.** `library.ideas` scans decision 1's folders with `bench_session._is_bench` (move it to
  `scrimmage/bench/spec.py` or import it; don't copy), loads each with `load_bench`, sets `why_not` from
  `check_piece`'s message (catch its `PartError`, `str(e)` without the `where`). library.js: a "Bench ideas" section
  (`t("Bench ideas")`), items via `libItem` with `kind: "idea"`, `label t("{name} (Bench idea)")`, disabled by
  `error || why_not` with that text shown. `openAdd` source line `t("Bench idea: {path}")`; with no attach groups,
  decision 3's message `t("A Bench idea goes on another part: add the robot's base first.")` and `#add-ok` disabled.
  tree.js: `p.stock || (p.bench ? t("Bench idea {path}", { path: p.bench }) : t("folder {path}", { path: p.path }))`.

- [ ] **Step 4: Run** `tests/test_assembler_server.py tests/test_assembler_browser.py -k "idea or library"` and
  `tests/test_i18n_pages.py tests/test_i18n_tabs.py`; they pass.

- [ ] **Step 5: Commit** — `Robot tab: a Bench ideas list in the library; Add puts an idea on the robot`

---

### Task 3: The inspector for an idea: source, Bench idea section, Device IDs, Hand-off

**Files:**
- Modify: `scrimmage/assembler/static/inspector.js` (`renderInspector` ~178 meta; `headSection` ~223 source row;
  `paramsSection`; `idsSection`; new `handoffSection`)
- Modify: `scrimmage/assembler/edits.py` (new `set_handoff`), `scrimmage/assembler/app_robot.py` (`_apply` op
  `handoff`; add it to the unknown-op message)
- Modify: `docs/assembler.md` ("## Parameters and device IDs"; Hand-off), `docs/test-range.md` (the hand-off
  section: "or from the Robot tab's Hand-off"), `scrimmage/assembler/server.py`
- Test: `tests/test_assembler_edits.py`, `tests/test_assembler_server.py`, `tests/test_assembler_browser.py`

**Interfaces:**
- Consumes: state `idea`, `shooter` (Task 1).
- Produces: `edits.set_handoff(doc, name: str, role: str | None) -> list[str]` — `role` in `("feeds", "fed", None)`;
  returns the removed keys as written (`["[shooter.intake]"]`, `["part", "fit"]`), for the notice; `EditError` on
  field `f"{name}/handoff"` for another role or no `[shooter]`. Op `handoff {name, role}`; the edit's success body
  gains `"removed": [...]`.

- [ ] **Step 1: Write the failing tests**

```python
def test_feeds_the_path_writes_intake_part_and_drops_the_zone(tmp_path):
    doc = ...  # [shooter] with [shooter.intake] and a comment above it
    assert edits.set_handoff(doc, "tray", "feeds") == ["[shooter.intake]"]
    assert doc["shooter"]["intake_part"] == "tray" and "intake" not in doc["shooter"]

def test_fed_by_the_path_writes_launcher_part_and_drops_the_launcher_keys(tmp_path):
    assert edits.set_handoff(doc, "launch", "fed") == ["part", "fit"]   # the keys this doc has, in LAUNCHER_ONLY order
    assert doc["shooter"]["launcher_part"] == "launch"

def test_neither_removes_only_this_parts_key():
    # intake_part = "tray", launcher_part = "launch": set_handoff(doc, "tray", None) keeps launcher_part

def test_handoff_op_is_one_undo_step(served, tmp_path):
    # POST op handoff feeds → file has intake_part; POST /api/robot/undo → file text equals the original
```

Browser: select `tray` → the inspector shows "Bench idea" with `ideas/tray.toml` (not "Part folder"), a **Mass (kg)**
and **Preload (balls)** field (no "Parameters" heading listing them), Device IDs with one row `roller`; on the
shooter robot, Hand-off radio "Feeds the shooter's path" → wait for the state version to rise → the notice names
`[shooter.intake]` and `__scrimmage.state.shooter.intake_part === "tray"`.

- [ ] **Step 2: Run; they fail.**

- [ ] **Step 3: Implement.** In `renderInspector`, `meta = part.stock ? stockMeta(...) : part.bench ? ideaMetaOf(part)
  : folderMeta(...)` where `ideaMetaOf(part) = {slots: part.idea.slots, params: [], mounts: []}` (state first, so
  it doesn't depend on the library listing it). `headSection`: `t("Bench idea")` and `part.bench`.
  `paramsSection` for a bench part: heading `t("Bench idea")`, Mass (kg; empty = not given, removes the key) and
  Preload (whole number ≥ 0) through `edit("params", {name, params: {mass}})`; `part.idea.error` shown when set.
  `handoffSection` only for a bench part on a robot whose doc has a `[shooter]` (Task 1's state `shooter` is then
  non-null; add a `"present": bool` to it if the implementer finds `null` ambiguous): radios Feeds / Fed by / Neither with `t("Feeds the shooter's path")`, `t("Fed by the shooter's path")`,
  `t("Neither")`, and a hint for each saying what it removes. `set_handoff` uses `tomlutil.remove_table` for the
  sub-table and `pop` for keys, `_set_value` for the new key (after `kind` if present).

- [ ] **Step 4: Run the tests; pass.** Plus `tests/test_handoff_config.py`.

- [ ] **Step 5: Commit** — `Robot tab: the inspector shows a Bench idea's weight, preload, motor IDs and Hand-off`

---

### Task 4: Inlet and outlet boxes in the 3D view, and Snap

**Files:**
- Create: `scrimmage/assembler/snap.py`
- Modify: `scrimmage/assembler/view.py` (`model_view`: `ideas`), `scrimmage/assembler/static/view3d.js` (draw boxes;
  `scene.ideaBoxes` for tests), `scrimmage/assembler/static/inspector.js` (`placementSection`: Snap row),
  `scrimmage/assembler/app_robot.py` (`_apply` op `snap`), `scrimmage/testrange/runtime.py` (keep the parsed
  `ShooterConfig` as `self.shooter_config` if it isn't reachable already)
- Modify: `docs/assembler.md` ("## Attaching and moving parts": Snap, the box colors), `server.py`
- Test: `tests/test_assembler_snap.py` (new), `tests/test_assembler_server.py`, `tests/test_assembler_browser.py`

**Interfaces:**
- Consumes: Task 1's state `idea.inlets/outlets`, `shooter.intake_zone`.
- Produces: `snap.targets(world, name: str) -> list[dict]` — `{"part", "kind": "inlet"|"outlet", "box", "label"}`
  for every other idea's boxes not on `name` or a part hanging on it, plus `{"part": None, "kind": "outlet",
  "box": "intake", ...}` for the zone (decision 7). `snap.snapped_pos(world, doc_part: dict, mine: tuple[str, str],
  target: dict) -> list[float]` — decision 5's math; `ValueError` (i18n) for a refused target. State bench part
  `idea.targets` = `snap.targets(...)` when the world is built, else `[]`. Op `snap {name, mine: {kind, box},
  target: {part, kind, box}}` → `edits.set_attach(doc, name, attach, pos', rot)`.
- Produces: view JSON `ideas: [{"instance", "boxes": [{"kind", "name", "size", "pos", "quat", "mover", "lpos",
  "lquat"}]}]` (frame body's mover, as geoms have), only when the robot has an idea.

- [ ] **Step 1: Write the failing tests**

```python
# test_assembler_snap.py
def test_snap_puts_my_outlet_on_their_inlet_with_rotation(tmp_path):
    # tray on drive.top with rot [0, 0, 30]; launch on a rotated mount (a stock arm's end, its own rot [0, 20, 0])
    w = world_of(cfg)
    pos = snap.snapped_pos(w, part("tray"), ("outlet", "out"), {"part": "launch", "kind": "inlet", "box": "feed"})
    w2 = world_of(with_pos(cfg, "tray", pos))
    assert np.allclose(world_center(w2, "tray", "outlet", "out"), world_center(w2, "launch", "inlet", "feed"),
                       atol=1e-6)
    assert part_of(w2, "tray")["rot"] == [0, 0, 30]

def test_snap_to_the_intake_zone_puts_my_inlet_on_its_center(tmp_path): ...
def test_a_target_on_a_part_hanging_on_me_is_refused(tmp_path):
    # launch attached to tray.frame: not in snap.targets(w, "tray"); snapped_pos raises ValueError
def test_view_json_of_a_robot_without_ideas_is_unchanged(served):
    # kitbot and swerve: "ideas" not in /api/robot/view
```

Browser: on the two-idea robot, `__scrimmage.scene.ideaBoxes` equals 4 (tray: feed, out; launch: feed, out), the
inlet boxes' material color is green and outlets blue (read through a `scene.ideaBoxColors` test hook); select
`tray`, Snap select "launch: inlet feed", press **Snap** → wait for the version → `tray.pos` changed and
`launch`'s pos didn't; Undo puts it back.

- [ ] **Step 2: Run; they fail.**

- [ ] **Step 3: Implement.** `snap.py` builds a fresh `MjData`, `mj_kinematics`, reads `<part>.frame`'s
  `xpos/xmat`; box centers from `inst.part.idea_parts.inlet_boxes/outlet_boxes` (`(lo+hi)/2`); the zone from
  `shooter_config.intake` (`xpos[body] + xmat[body] @ center`). view3d.js draws each box as a translucent
  `BoxGeometry` (inlets `--idea-inlet` green, outlets `--idea-outlet` blue, CSS variables in app.css for both
  themes) on the frame's mover, not pickable, toggled with the mounts button. Snap row: a select of `idea.targets`
  (labels `t("{part}: inlet {name}")`, `t("{part}: outlet {name}")`, `t("the shooter's intake zone")`), our box select
  when there is more than one candidate, and a **Snap** button; hidden when `targets` is empty.

- [ ] **Step 4: Run** the new file, `tests/test_assembler_server.py -k view`, the browser test,
  `tests/test_handoff_intake.py`; pass.

- [ ] **Step 5: Commit** — `Robot tab: an idea's inlets (green) and outlets (blue) in 3D; Snap puts one on another`

---

### Task 5: Overlap warnings in the tree

**Files:**
- Create: `scrimmage/assembler/overlap.py`
- Modify: `scrimmage/assembler/validate.py` (`check`: append after `world.warnings`)
- Modify: `docs/assembler.md` ("## Errors and warnings")
- Test: `tests/test_assembler_overlap.py` (new), `tests/test_assembler_browser.py`

**Interfaces:**
- Produces: `overlap.idea_overlaps(world) -> list[FieldError]` (decision 11; field `f"{idea}/overlap"`, message
  `t("{part}'s {shape} is inside {other}'s {geom}: a ball can be caught there", ...)` with the Bench shape name from
  `idea_parts.shape_of_geom`); `[]` without idea instances (returns before building any data).

- [ ] **Step 1: Write the failing tests**

```python
def test_an_idea_inside_the_chassis_warns_on_its_row(tmp_path):
    # tray at pos [0, 0, 0] on drive.top, sunk into the chassis frame
    res = validate.check(text, cfg)
    assert [w.field for w in res.warnings if w.field.endswith("/overlap")] == ["tray/overlap"]
    assert "drive" in next(w.message for w in res.warnings if w.field == "tray/overlap")

def test_two_ideas_overlapping_warn_once(tmp_path): ...
def test_a_flush_mount_doesnt_warn(tmp_path):   # touching within 2 mm: no warning
def test_configs_without_ideas_warn_as_before():
    for name in ("kitbot.toml", "swerve.toml", "differential.toml"):
        assert not [w for w in validate.check(text, path).warnings if w.field.endswith("/overlap")]
```

Browser: on the sunk robot, the tree row `tray` has `.dot-warning` and the status line counts the warning.

- [ ] **Step 2: Run; they fail.**
- [ ] **Step 3: Implement** with an AABB prefilter from `m.geom_aabb` / `d.geom_xpos`, then `mj_geomDistance`.
- [ ] **Step 4: Run** the new file, `tests/test_assembler_core.py`, `tests/test_bench_part_overlap.py`; pass.
- [ ] **Step 5: Commit** — `Robot tab: an idea's shapes inside another part warn on its tree row`

---

### Task 6: The Bench tab's Put on a robot… (robot choice, plate questions, landing in Add)

**Files:**
- Modify: `scrimmage/assembler/bench_session.py` (`_idea_state`: `robot` options; new `put_options(file)`),
  `scrimmage/assembler/http_handler.py` (`GET /api/bench/robots`), `scrimmage/assembler/server.py` (contract)
- Modify: `scrimmage/assembler/static/index.html` (button `#bench-put` next to `#bench-fit` ~130; dialog
  `#bench-put-dialog`), `scrimmage/assembler/static/bench_dialogs.js` (`initPut`), `bench_stage.js` (enable/title
  as for Fit ~151), `scrimmage/assembler/static/app.js` (read `add_bench` from the hash at load; after
  `loadLibrary()` in `bootRobot`, open Add for it)
- Modify: `docs/bench-tab.md` ("## Other ideas and session tools"), `docs/bench.md` ("## On a robot": one
  sentence), `docs/parts.md` ("### Bench ideas on a robot": "Put on a robot… writes these keys")
- Test: `tests/test_bench_session.py` (or the bench server test file the repo uses for `/api/bench/*`),
  `tests/test_bench_browser.py`

**Interfaces:**
- Consumes: Task 2's `openAddIdea(entry)` and the library's `ideas`.
- Produces: idea state `"robot": {"ok": bool, "why": str | None}` (not ok: errors, or `check_piece`'s message).
  `GET /api/bench/robots?file=F` → `{"robots": [{"path": abs, "display_path"}], "plates": [{"name", "why":
  "moving"|"under_inlet"}], "shafts": [names]}` (decisions 12, 14).

- [ ] **Step 1: Write the failing tests**

```python
def test_robots_and_plate_questions(tmp_path):
    # tmp/robot.toml, tmp/ideas/tray.toml (a plate under inlet feed, a moving plate belt0 with surface_speed 1)
    s = BenchSession(tmp_path / "ideas", lambda: None)
    out = s.put_options("tray.toml")
    assert [Path(r["path"]).name for r in out["robots"]] == ["robot.toml"]
    assert {(p["name"], p["why"]) for p in out["plates"]} == {("floor", "under_inlet"), ("belt0", "moving")}
    # after role = "part" is written for both: plates == []

def test_a_rigid_idea_cant_be_put_on_a_robot(tmp_path):
    assert idea_state["robot"] == {"ok": False, "why": "... only balls run on a robot for now"}
```

Browser (`make_bench_page` on `tmp/ideas`, `tmp/robot.toml` beside it): **Put on a robot…** → the dialog lists
`robot.toml` and asks about `floor` ("Is this the floor, a belt, or part of the idea?") → pick "The floor" →
wait for the idea's version to rise (role written: read the file, `role = "floor"`) → **Open in the Robot tab** inside
`with page.expect_navigation():` → then `page.wait_for_function("__scrimmage.mode === 'robot' && __scrimmage.state")`
and `page.wait_for_selector("#add-dialog[open]")`; `#add-source` reads `Bench idea: ideas/tray.toml`. The same
test then presses OK and asserts the robot file's new `[[part]] bench` is `"ideas/tray.toml"` (relative to the
robot, so it resolves to the idea file). A second test: the robot in the session folder itself (`tmp/ideas/robot.toml`)
→ `bench = "tray.toml"`. A third: no robot config → the dialog says none and shows **Start page**.

- [ ] **Step 2: Run; they fail.**

- [ ] **Step 3: Implement.** `put_options`: robots by `classify` in the folder and its parent, sorted by name;
  plates per decision 14 using `build_bench` and `mujoco.mj_ray` from each inlet center along `-z`, geom names
  `plate:<name>`. Dialog: robot select (radio list), one fieldset per plate question with `t("The floor")`,
  `t("A belt")` (reveals shaft select and pulley diameter, Units-aware via `units.js`), `t("Part of the idea")`;
  answers go in one `/api/bench/edit` `set {values: {"plate.<n>.role": ..., "plate.<n>.shaft": ...,
  "plate.<n>.pulley_diameter": ..., "plate.<n>.surface_speed": null}}`; errors shown in `#bench-put-errors`. Then
  `POST /api/app/open {path}`; on 200 set `location.hash = "robot&token=…&add_bench=" + encodeURIComponent(file)` and
  `location.reload()`; a 409 shows `t("Can't switch right now: {why}")` as Recent does. app.js: `const addBench =
  hashParams().get("add_bench")` beside `token`; in `bootRobot`, after the library arrives, find
  `store.library.ideas` by `file` (decisions 1 and 12 guarantee it is listed: the robot is in the session folder or
  its parent) and `openAddIdea(entry)`; a read-only robot, or no entry, gives a notice saying why.

- [ ] **Step 4: Run** `tests/test_bench_browser.py -k put`, the session test, then the whole affected set:
  `tests/test_assembler_*.py tests/test_bench_*.py tests/test_handoff_*.py tests/test_blocks_sweep.py tests/test_i18n*.py`.
  Expected: all pass (browser tests need Chromium; `tests/deadline_plugin.py` stops one still running after 300 s).

- [ ] **Step 5: Commit** — `Bench tab: Put on a robot… asks about the plates, then opens the robot with Add filled in`
