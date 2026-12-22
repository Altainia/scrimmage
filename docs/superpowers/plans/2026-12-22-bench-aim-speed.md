# Piece 2d: aim and the Drive speed line — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `scrimmage launcher aim` aims a robot whose `[shooter] launcher_part` is a Bench idea from that idea's fit
file, and the Drive tab says why a session with Bench ideas runs slower than real time, naming the costliest part.

**Architecture:** Aim: `testrange/aim.py` loses its `launcher_part` refusal. A launcher idea's model is the fit
beside its Bench file (`bench.fit.default_out`), with the exit point taken from the lead shaft's body on the robot,
and one `_launch_state` dispatch replaces the two `launch_state` call sites. Speed: `IdeaContacts` times its
`law.apply`, and `World.step` times itself, both only when the robot has ideas. A new `SpeedWatch` keeps 1 s of
samples and gives the costliest part. Live's state message carries it as `slow`, and the Drive HUD shows it next to
`{factor}× real time`.

**Tech Stack:** Python 3.11+, MuJoCo, the assembler's ES-module web app, Playwright browser tests.

**Spec:** `docs/superpowers/specs/2026-12-21-bench-on-robot-design.md`, section "Piece 2", paragraphs **Aim** and
**Speed** (the authority). This plan builds on branch `bench-handoffs` (piece 2c).

## Global Constraints

- Every user-facing Python string goes through `scrimmage.i18n.t`. Web-app strings go through `t` from
  `static/i18n.js`. Both are in the one catalog, `scrimmage/locales/en-GB.json`, with en-GB entries only where
  spelling differs (`tests/test_en_gb_catalog.py`; `python -m scrimmage i18n check en-GB` finds nothing).
- American spellings in source, docs and messages.
- A robot without a Bench idea, and a `[shooter]` without `launcher_part`, behave bit-for-bit as before: the same
  aim tables, the same physics, the same Drive line.
- The timing must not slow a robot with no idea: no `perf_counter` call happens unless the robot has a Bench idea.
- A message that names a config key says it (`[shooter] launcher_part = "shooter"`, as the current refusal does).
- Copy fixed by the spec: `slower than real time: intake's ball contacts`, and `Fit for a robot…` (the Bench tab
  button's label, `static/index.html:130`).
- Tests run with `PYTHONPATH=$PWD:$PWD/tests /home/altainia/code/scrimmage/.venv/bin/python -m pytest -q -p no:cacheprovider <files>`
  (never `uv run`).
- Docs change in the same task as the behavior they describe.

## Decisions (my calls)

1. **Which fit.** A launcher idea's fit is `bench.fit.default_out(<the part's bench path>)`, where the path is the
   `[[part]]` entry's `bench` resolved against the config's folder. This is the file `bench fit` and the Bench tab
   write. There is no new config key (my call: the spec names `<idea>.fit.toml`, and `[shooter] fit` stays refused
   with `launcher_part`, as `LAUNCHER_ONLY` has it).
2. **Placed vs alone.** Only an idea placed by `launcher_part` aims. A Bench idea used alone (no `[shooter]`) has no
   counted launch, so `aim` keeps its `no [shooter]` refusal (my call: with nothing counted there is no robot launcher
   to aim).
3. **Fit checks.** The fit must name this Bench file (`fit.idea_path.resolve() == bench_path.resolve()`). If it
   doesn't, that is an error. The range's ball is checked against the fit's piece with `parse_fit`'s tolerances and
   message. An idea changed since it was fitted only gives a warning, which the CLI prints. The fit's
   wheel-diameter and inertia checks don't apply (my call: the idea is the source of both, so there is no part to
   disagree with).
4. **Exit point.** The fit has no exit position, so the ball leaves tangent to the lead shaft (`fit.lead_shaft`'s
   body `<part>.<lead>` at the start pose), at radius `fit.wheel_diameter/2 + ball radius`, at the shot's
   elevation. This is `launch_state`'s geometry with the hood gap set to one ball. The idea frame's rotation in the
   robot frame turns the position, the velocity and the spin axis (my call: this reuses a proven geometry, its error
   is within a ball radius, and the table is UNCALIBRATED anyway).
5. **Hood.** On the robot an idea's curve is fixed geometry. An articulated fit aims at one angle: its `hood_curve`'s
   `end_deg - 90` as the Bench file has it now. If that angle is outside `fit.hood_range` (±1e-9), it is an error
   (`fit it again`). A fixed fit's single row angle (the `hood_deg` column) is the median `elevation_deg` of its
   points that got out. The lookup ignores it (`_fit_shot` passes None for a fixed hood), so the column is there for
   reference (my call: `AimRow.hood_deg` is "exit angle above horizontal", and NaN would break the CSV and Java
   output).
6. **Lane.** `model.lane` is the lead shaft's lateral offset in the robot frame (my call: the inlets are the lanes in,
   but the shot leaves at the wheel).
7. **kind.** With `launcher_part` and `kind = "piece"`, aim refuses: a fit is a ball's (`parse_fit` is ball-only).
8. **What "costliest" compares.** Three kinds of cost over the window: each idea's `SquishyContacts.apply` time
   (`contacts`, named by part), the rest of `World.step` (`physics`), and the rest of the wall time (`rest`: the
   robot program and the app). The largest is named (my call: comparing ideas only with each other would blame an
   idea even when the robot program is the bottleneck).
9. **"Below 1", numerically.** Over a 1 s wall window (the Drive tab's `RTF_WINDOW`), slow means
   `sim/wall < 0.95 × min(1, chosen speed)`, where max speed counts as 1. A chosen 0.5× never reads as "slower than
   real time" (my call: 0.95 absorbs the jitter of 50 ms state messages, and blaming a part for a speed the user
   chose would be wrong).
10. **"Falls behind" in real time.** Behind real time, the bridge skips ahead, so `sim/wall` stays near 1. In a
    real-time session (`bridge.frees_clock` or real DS), "behind" means `bridge.physics_skipped` grew within the
    window, and the line then shows whatever the factor reads. The window is reset on pause, on stop and on a session
    start (my call: a skip is the bridge's own "fell behind" event, which it already logs).
11. **Scope of the line.** `slow` is computed only for a robot with Bench ideas. Without ideas it is `None` and the HUD
    is unchanged (Global Constraints). Only the live Drive session gets the line: watched scenario runs show no
    factor today.

## Review Focus

1. **A launcher idea whose fit is missing, unreadable, or another idea's.** The user expects one line naming the
   config key, the fit path, and how to make it (`Fit for a robot…` on the Bench tab, or `scrimmage bench fit
   <idea>`), with no traceback. Pinned in Task 1 (`test_aim_without_a_fit_says_make_one`,
   `test_aim_refuses_a_fit_of_another_idea`).
2. **A rotated idea** (`rot` yaws or pitches the part). The table's shot should leave along the idea's turned +x, not
   the robot's. An idea facing backward should be refused, as the launcher part is. Pinned in Task 1
   (`test_a_backward_idea_is_refused`).
3. **A paused or stepping Drive session.** Wall time passes and sim time doesn't, so this must never read as slow.
   Pinned in Task 3 (`test_paused_samples_never_read_slow`).
4. **A Phoenix 6 or real-DS session that falls behind.** The factor still shows about 1.00× because physics skips
   ahead, and the reason must still show. Pinned in Task 3 (`test_a_skip_in_the_window_is_behind`).
5. **A robot with no idea.** No timing calls, the same HUD, the same aim. Pinned in Task 2
   (`test_a_robot_without_ideas_never_reads_the_clock`) and by the existing `tests/test_aim_fit.py`,
   `tests/test_launcher_aim.py` and `tests/test_drive_browser.py` passing unchanged.

---

### Task 1: Aim from a launcher idea's fit

**Files:**
- Modify: `scrimmage/testrange/aim.py` (the `launcher_part` refusal at `load_model` lines 178-182; `_land`;
  `_SurfaceAim.path` around line 461; `AimModel`)
- Modify: `scrimmage/testrange/fitted.py` (extract two helpers from `parse_fit`; its behavior is unchanged)
- Modify: `scrimmage/__main__.py:_aim` (print `model.warnings`)
- Test: `tests/test_handoff_aim.py` (new); `tests/test_handoff_both.py` (replace
  `test_aim_refuses_a_launcher_idea`)
- Docs: `docs/test-range.md` (the paragraph at line 267, "With a launcher idea there is no launcher model…"),
  `docs/parts.md` (the hand-offs bullet at line 218 that quotes the refusal), `docs/launcher.md` ("###
  `scrimmage launcher aim`": a launcher idea aims from `<idea>.fit.toml`), `docs/bench.md` ("## Fit for a robot":
  one sentence saying that a `launcher_part` idea's aim reads this file)

**Interfaces:**
- Produces:
  - `fitted.check_fit_ball(fit: Fit, ball, name: str) -> None`. It raises the existing ValueError text ("fit {name}
    is for a … ball").
  - `fitted.idea_warnings(fit: Fit, name: str) -> list[str]`. It returns the existing "isn't there" and "changed
    since it was fitted" warnings. `parse_fit` calls both.
  - `aim.IdeaExit` (frozen dataclass): `height: float` (the shaft axis's height above the floor, m), `turn:
    np.ndarray` (3x3, the idea frame in the robot frame), `radius: float` (`wheel_diameter/2 + ball radius`).
  - `AimModel.exit: IdeaExit | None = field(default=None, compare=False)` and `AimModel.warnings: tuple[str, ...] =
    field(default=(), compare=False)`.
  - `aim.idea_launch_state(shot: ExitedBall, exit: IdeaExit) -> tuple[pos, vel, axis]`, in the frame `launch_state`
    uses.
  - `aim._launch_state(model: AimModel, shot: ExitedBall, setup: Setup)` dispatches to `idea_launch_state` when
    `model.exit` is set, and to `launch_state` otherwise. Both current call sites (`fly(...)` in `_land`, and
    `fly_path(*launch_state(...))` in `_SurfaceAim.path`) go through it. `_land` calls `fly_state(*_launch_state(...),
    shot.spin, setup.ball, setup.air, setup.goal)`.

- [ ] **Step 1: Write the failing tests** in `tests/test_handoff_aim.py`. The fixture `_idea_robot(tmp_path,
  fit=True, rot=None, text=None)` writes `examples/bench/hooded_fuel.toml`'s text as `shooter.toml` through
  `handoff_cfg(tmp_path, launcher=text)` with `lanes = [0.0]` (it has one inlet). With `fit`, it writes
  `bench.fitfile.write_fit(dataclasses.replace(FIT, idea="shooter.toml",
  idea_sha256=idea_sha256(text)), tmp_path / "shooter.fit.toml")`, where `FIT = load_fit(examples/bench/hooded_fuel.fit.toml)`.
  It dumps the config to `robot.toml` with tomlkit and returns that path.

```python
def test_a_launcher_idea_aims_from_its_fit(tmp_path):
    path = _idea_robot(tmp_path)
    model = aim.load_model(path, "hub_blue")
    assert model.fit is not None and model.exit is not None and model.warnings == ()
    assert model.hood_angles == (40.0,)          # hooded_fuel's hood curve: end_deg 130 - 90
    rows = aim.aim_table(path, "hub_blue", [3.0], model=model)
    assert rows[0].status == "ok"
    lo, hi = FIT.rps_range
    assert lo <= rows[0].wheel_rps <= hi
    landing = aim.fly_row(model, rows[0])
    assert abs(landing.at_goal[0] - (3.0 - model.forward)) <= aim.HIT_TOLERANCE
    assert "UNCALIBRATED" in aim.calibration(model) and "shooter.fit.toml" in aim.calibration(model)

def test_the_shot_leaves_tangent_to_the_lead_shaft():
    exit = aim.IdeaExit(height=0.5, turn=np.eye(3), radius=0.1)
    shot = ExitedBall(index=0, status="launched", t_enter=0.0, t_exit=0.0, speed=10.0, spin=0.0,
                      launch_deg=40.0, yaw_deg=0.0, lane=0.0, energy=ZERO)
    pos, vel, axis = aim.idea_launch_state(shot, exit)
    assert pos == pytest.approx([-0.1 * math.sin(math.radians(40)), 0.0, 0.5 + 0.1 * math.cos(math.radians(40))])
    assert vel == pytest.approx(10.0 * np.array([math.cos(math.radians(40)), 0.0, math.sin(math.radians(40))]))
    assert axis == pytest.approx([0.0, -1.0, 0.0])

def test_a_yawed_idea_turns_the_shot():   # exit.turn a 30° yaw: vel's heading is 30°
    ...  # assert math.degrees(math.atan2(vel[1], vel[0])) == pytest.approx(30.0)

def test_a_backward_idea_is_refused(tmp_path):
    with pytest.raises(aim.AimError, match="faces backward"):
        aim.load_model(_idea_robot(tmp_path, rot=[0, 0, 180]), "hub_blue")

def test_aim_without_a_fit_says_make_one(tmp_path):
    with pytest.raises(aim.AimError) as e:
        aim.load_model(_idea_robot(tmp_path, fit=False), "hub_blue")
    msg = str(e.value)
    assert 'launcher_part = "shooter"' in msg and "shooter.fit.toml" in msg and "Fit for a robot…" in msg
    assert "scrimmage bench fit" in msg

def test_aim_refuses_a_fit_of_another_idea(tmp_path):   # the fit's idea = "other.toml"
    ...  # AimError naming both shooter.toml and other.toml

def test_a_stale_fit_aims_with_a_warning(tmp_path):     # the idea text edited after the fit was written
    ...  # model.warnings has one entry containing "changed since it was fitted"

def test_an_articulated_hood_outside_the_fit_is_refused(tmp_path):   # the curve's end_deg set to 175 (85°)
    ...  # AimError containing "fit it again"
```

  In `tests/test_handoff_both.py`, rename `test_aim_refuses_a_launcher_idea` to
  `test_aim_needs_a_launcher_ideas_fit`. It keeps `match=r"launcher_part = \"shooter\""` and adds
  `"Fit for a robot…" in str(e.value)`. LAUNCH has no fit.

- [ ] **Step 2: Run the tests and check they fail.**
  Run: `PYTHONPATH=$PWD:$PWD/tests /home/altainia/code/scrimmage/.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_handoff_aim.py tests/test_handoff_both.py`
  Expected: FAIL. `load_model` raises "aiming a launcher idea comes with its fit", and `IdeaExit` is not defined.

- [ ] **Step 3: Extract `check_fit_ball` and `idea_warnings` in `fitted.py`.** These are the two blocks of
  `parse_fit` moved verbatim. `parse_fit` calls them.

- [ ] **Step 4: Implement the launcher-idea branch of `load_model`** as `_idea_model(config_path, cfg, built,
  shooter, goal) -> AimModel`. It replaces the refusal and is called before the piece and level checks:
  - If `shooter.kind != "ball"`, it raises an AimError that names `[shooter] kind = "piece"` and says that a launcher
    idea's fit is a ball's.
  - The bench path comes from `cfg.raw["part"]`, the entry whose `name` is `shooter.launcher_part.part`. The fit path
    is `default_out(bench_path)`. If the fit is missing, the error is `{config_path}: [shooter] launcher_part =
    "{part}": aiming a launcher idea reads its fit, {fit}, which isn't there: make it with {fit_button} on the Bench
    tab, or {command}`, with `fit_button="Fit for a robot…"` and `command=f"scrimmage bench fit {bench}"` as
    placeholders. A `FitError` or `OSError` is turned into an AimError with the same prefix.
  - Then decisions 3, 5 and 6: `check_fit_ball(fit, built.range.ball, fit_path.name)`, the idea-path check, and the
    hood angle (articulated: the curve read from `bench.spec.load_bench(bench_path)`; fixed: the median elevation).
  - The geometry comes from `mj_kinematics` as today, with `origin = m.body(f"{part}.{fit.lead_shaft}").id` and the
    rotation from `m.body(f"{part}.frame")`. The facing check and its message are the same, with the part name.
  - `setup = parse_setup({"ball": asdict(built.range.ball), "air": asdict(shooter.air), "control":
    CONTROL_PLACEHOLDER, "goal": GOAL_PLACEHOLDER, "feed": {"lanes": [lane]}})`. The launcher model's defaults fill
    the sections it leaves out, and this path never reads them.
  - It returns `AimModel(setup, lane, rim_height, forward, (angle,), goal, boxes, fit=fit, exit=IdeaExit(...),
    warnings=tuple(idea_warnings(fit, fit_path.name)))`.

- [ ] **Step 5: Implement `idea_launch_state` and `_launch_state`, and route both call sites through
  `_launch_state`.** With `phi = radians(shot.launch_deg + 90)`, the idea frame's offset is
  `turn @ [radius cos phi, 0, radius sin phi]`, added to `[0, shot.lane, height]`. The velocity is `turn @` the
  `launch_state` velocity, plus the robot's velocity as `launch_state` adds it. The spin axis is `turn @ [sin yaw,
  -cos yaw, 0]`.

- [ ] **Step 6: In `__main__._aim`, print each `model.warnings` line** as `scrimmage: warning: …` on stderr before
  the label, as `on_unreachable` does.

- [ ] **Step 7: Run the new tests, the old aim tests and the i18n gate.**
  Run: `PYTHONPATH=$PWD:$PWD/tests /home/altainia/code/scrimmage/.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_handoff_aim.py tests/test_handoff_both.py tests/test_aim_fit.py tests/test_launcher_aim.py tests/test_aim_upward.py tests/test_en_gb_catalog.py`
  Expected: PASS. The old aim tests must pass unchanged: no idea means the same tables.

- [ ] **Step 8: Update the four docs** listed under Files. The refusal quote in parts.md and test-range.md becomes
  the fit rule and the missing-fit message. Leave the "Not yet" line in parts.md for Task 4, but drop "Aiming from an
  idea" from it.

- [ ] **Step 9: Commit**: `Aim: a launcher idea aims from its fit; without one, aim says to make it`

### Task 2: What a robot with ideas spends its step on

**Files:**
- Modify: `scrimmage/testrange/ideas.py` (`IdeaContacts.__init__`, `IdeaContacts.step`)
- Modify: `scrimmage/world.py` (`__init__` after `self.test_range` is set; `step`)
- Test: `tests/test_idea_speed_cost.py` (new)

**Interfaces:**
- Produces:
  - `IdeaContacts.cost_s: float`, the cumulative wall seconds inside `self.law.apply(d)`.
  - `World.timed: bool`, which is `bool(self.test_range is not None and self.test_range.ideas)`.
  - `World.step_cost_s: float`, the cumulative wall seconds in `World.step`, kept only when `timed`.
  - Both use `time.perf_counter`, imported as a module (`import time`), so a test can patch `time.perf_counter`
    per module.

- [ ] **Step 1: Write the failing tests**

```python
def test_an_ideas_contacts_are_timed(tmp_path):
    w = handoff_world(tmp_path, intake=TRAY_OUT)          # tests/handoff_fixtures.py
    ball_at(w, 0, (0.0, 0.0, 0.005 + R + 0.002), vel=(1.5, 0, 0))
    drive(w, 0.2)
    idea = w.test_range.ideas[0]
    assert w.timed and idea.cost_s > 0.0 and w.step_cost_s > idea.cost_s

def test_an_idea_with_no_ball_near_costs_no_contact_time(tmp_path):
    w = handoff_world(tmp_path, intake=TRAY_OUT)
    drive(w, 0.1)
    assert w.test_range.ideas[0].cost_s == 0.0 and w.step_cost_s > 0.0

def test_a_robot_without_ideas_never_reads_the_clock(monkeypatch, tmp_path):
    w = World(range_cfg(), tmp_path)                      # range_fixtures: the stock launcher robot
    import scrimmage.world as world_mod
    monkeypatch.setattr(world_mod.time, "perf_counter", lambda: pytest.fail("timed a robot with no idea"))
    drive(w, 0.05)
    assert not w.timed and w.step_cost_s == 0.0
```

  (`monkeypatch.setattr(world_mod.time, …)` patches the shared `time` module, so put the patch only around the
  steps. `drive` must not read `perf_counter` itself. Check with `grep -n perf_counter tests/range_fixtures.py`.)

- [ ] **Step 2: Run the tests and check they fail.**
  Run: `PYTHONPATH=$PWD:$PWD/tests /home/altainia/code/scrimmage/.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_idea_speed_cost.py`
  Expected: FAIL with `AttributeError: 'IdeaContacts' object has no attribute 'cost_s'`.

- [ ] **Step 3: Implement.** In `IdeaContacts.step`, time only `self.law.apply(d)`. That is the call the spec names.
  The early return for no ball inside costs nothing. In `World.step`, the body runs between `t0 =
  time.perf_counter() if self.timed else 0.0` and `if self.timed: self.step_cost_s += time.perf_counter() - t0`.
  Physics is not touched.

- [ ] **Step 4: Run Task 2's tests and the hand-off suite.**
  Run: `PYTHONPATH=$PWD:$PWD/tests /home/altainia/code/scrimmage/.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_idea_speed_cost.py tests/test_handoff_*.py tests/test_bench_idea_build.py`
  Expected: PASS.

- [ ] **Step 5: Commit**: `Bench ideas on a robot: time each idea's ball contacts and the step`

### Task 3: SpeedWatch, and the live state's `slow`

**Files:**
- Create: `scrimmage/speedwatch.py`
- Modify: `scrimmage/assembler/live.py` (`__init__`, session start in `_main`, `_publish_state`, `status`)
- Test: `tests/test_speedwatch.py` (new)

**Interfaces:**
- Consumes: `World.timed`, `World.step_cost_s`, `RangeRuntime.ideas[*].name`, `.cost_s` (Task 2), and
  `Bridge.physics_skipped`.
- Produces:
  - `speedwatch.WINDOW = 1.0` (s of wall time, the Drive tab's `RTF_WINDOW`) and `speedwatch.SLOW = 0.95`.
  - `SpeedWatch.for_world(world) -> SpeedWatch | None`, which is None unless `world.timed`.
  - `SpeedWatch.sample(wall: float, sim: float, skipped: float) -> None`. It reads the world's counters now and
    drops samples older than `WINDOW`, keeping at least 2.
  - `SpeedWatch.reset() -> None`.
  - `SpeedWatch.slow(speed: float | None, realtime: bool) -> dict | None`. It returns `{"what": "contacts", "part":
    "<idea>"}`, `{"what": "physics", "part": None}`, `{"what": "rest", "part": None}`, or None. That is decisions 8-10:
    it is slow when `realtime` and the skipped time grew across the window, or when `sim/wall < SLOW * min(1, speed
    or 1)`. Fewer than 2 samples, or a window shorter than `WINDOW / 2`, gives None.
  - `LiveSession.status()["slow"]`: that dict or None.

- [ ] **Step 1: Write the failing tests** in `tests/test_speedwatch.py`. They use a stub world
  (`SimpleNamespace(timed=True, step_cost_s=…, test_range=SimpleNamespace(ideas=[SimpleNamespace(name="intake",
  cost_s=…), …]))`) whose counters the test advances between samples.

```python
def test_no_watch_without_ideas():
    assert SpeedWatch.for_world(SimpleNamespace(timed=False)) is None

def test_the_costliest_idea_is_named():   # 1 s wall, 0.6 s sim; intake 0.5 s, belt 0.1 s, step 0.8 s in all
    assert watch.slow(1.0, realtime=False) == {"what": "contacts", "part": "intake"}

def test_the_rest_of_the_physics_can_be_costliest():   # ideas 0.1 s, step 0.9 s
    assert watch.slow(1.0, realtime=False) == {"what": "physics", "part": None}

def test_the_robot_program_can_be_costliest():         # step 0.2 s of 1 s wall, sim 0.5 s
    assert watch.slow(None, realtime=False) == {"what": "rest", "part": None}

def test_at_speed_is_not_slow():                       # sim/wall 0.97 at speed 1
    assert watch.slow(1.0, realtime=False) is None

def test_a_chosen_slow_speed_is_not_slow():            # sim/wall 0.5 at speed 0.5
    assert watch.slow(0.5, realtime=False) is None

def test_a_skip_in_the_window_is_behind():             # realtime, sim/wall 1.0, skipped grew 0.1 s
    assert watch.slow(1.0, realtime=True) == {"what": "contacts", "part": "intake"}

def test_paused_samples_never_read_slow():             # reset() then one sample
    assert watch.slow(1.0, realtime=False) is None

def test_old_samples_leave_the_window():               # slow 2 s ago, at speed for the last 1 s: None
    ...
```

- [ ] **Step 2: Run the tests and check they fail.**
  Run: `PYTHONPATH=$PWD:$PWD/tests /home/altainia/code/scrimmage/.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_speedwatch.py`
  Expected: FAIL with `ModuleNotFoundError: scrimmage.speedwatch`.

- [ ] **Step 3: Implement `speedwatch.py`.** Over the window, contacts are the per-idea cost deltas, physics is the
  step-cost delta minus their sum, and rest is the wall delta minus the step-cost delta. The largest wins. On a tie,
  the order is contacts, then physics, then rest (my call: the order the spec's example names).

- [ ] **Step 4: Wire it into `live.py`.**
  - `self._watch = SpeedWatch.for_world(session.world)` when the session starts, and `self._slow = None`.
  - In `_publish_state`, while `session is not None`:
    - If the state is not `"running"` or `self._paused`: `reset()` and `self._slow = None`.
    - Otherwise: `sample(time.monotonic(), session.t, b.physics_skipped)`, then `self._slow =
      self._watch.slow(self._speed, realtime=b.frees_clock or session.real_ds)`.
  - Clear both when the session ends.
  - `status()` adds `"slow": self._slow`. That key is the only change for a robot with no idea: it is always None.

- [ ] **Step 5: Run Task 3's tests and the live suite.**
  Run: `PYTHONPATH=$PWD:$PWD/tests /home/altainia/code/scrimmage/.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_speedwatch.py tests/test_live.py tests/test_live_server.py`
  Expected: PASS. If a live test compares `status()` with an exact dict, add `"slow": None` there.

- [ ] **Step 6: Commit**: `Drive: the live state says what a slow session with Bench ideas spends its time on`

### Task 4: The Drive tab's line, and the docs

**Files:**
- Create: `scrimmage/assembler/static/speedline.js` (pure, importable with no side effects)
- Modify: `scrimmage/assembler/static/drive.js` (`rtfText`'s neighbor `renderHud`, around line 568)
- Modify: `scrimmage/locales/en-GB.json` only if `scrimmage i18n check en-GB` asks for it. None of the three strings
  has a word from the spelling list.
- Test: `tests/test_live_frontend.py` (a module test, in the `live_page` style); `tests/test_drive_browser.py` (one
  HUD test)
- Docs: `docs/drive.md` ("## Simulation controls", the bar paragraph at line 122); `docs/parts.md` (replace the
  "**Not yet.**" bullet at line 224 with a "**Speed.**" bullet: the Drive line, the three kinds and the real-time
  case); `docs/driver-station.md` ("## It runs in real time": one sentence saying the line shows when it falls
  behind)

**Interfaces:**
- Consumes: `state.slow` (Task 3).
- Produces: `export function slowText(slow)`. It returns `""` for null, or one of these three:
  `t("slower than real time: {part}'s ball contacts", { part })`, `t("slower than real time: the rest of the physics")`,
  `t("slower than real time: the robot program and the app")`.

- [ ] **Step 1: Write the failing tests**

```python
def test_slow_text_names_the_costliest_part(live_page):        # test_live_frontend.py
    r = live_page.evaluate("""async () => {
      const { slowText } = await import('./speedline.js');
      return [slowText(null), slowText({what: 'contacts', part: 'intake'}),
              slowText({what: 'physics', part: null}), slowText({what: 'rest', part: null})];
    }""")
    assert r == ["", "slower than real time: intake's ball contacts",
                 "slower than real time: the rest of the physics",
                 "slower than real time: the robot program and the app"]
```

  In `tests/test_drive_browser.py`, `test_the_bar_says_why_it_is_slow` dispatches a live state message with
  `slow: {what: 'contacts', part: 'intake'}` through the page's state handler. Use the same route as
  `test_the_bar_follows_the_frc_driver_station` (line 392); follow how it injects state. It asserts that
  `#drive-hud .hud-slow` has that text. A second message with `slow: null` leaves no `.hud-slow`.

- [ ] **Step 2: Run the tests and check they fail.**
  Run: `PYTHONPATH=$PWD:$PWD/tests /home/altainia/code/scrimmage/.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_live_frontend.py -k slow tests/test_drive_browser.py -k slow`
  Expected: FAIL. `speedline.js` returns 404.

- [ ] **Step 3: Implement `speedline.js`, and in `renderHud` push `h("span", { class: "hud-item hud-slow", text:
  slowText(s.slow) })` after the factor's span** when `isLive(s) && !s.paused && s.slow`. The factor's own text is
  unchanged.

- [ ] **Step 4: Run the i18n gate and the browser tests.**
  Run: `PYTHONPATH=$PWD:$PWD/tests /home/altainia/code/scrimmage/.venv/bin/python -m scrimmage i18n check en-GB && PYTHONPATH=$PWD:$PWD/tests /home/altainia/code/scrimmage/.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_live_frontend.py tests/test_drive_browser.py tests/test_en_gb_catalog.py tests/test_i18n_tabs_browser.py`
  Expected: PASS. `test_drive_browser.py` passing unchanged shows that a robot with no idea has the same bar.

- [ ] **Step 5: Update the three docs** listed under Files. Quote the spec's example line, and describe the rule in
  words: below 95% of real time, or of the chosen speed if that is lower, over the last second, or a real-time
  session that skipped ahead.

- [ ] **Step 6: Commit**: `Drive: the bar says why a session with Bench ideas is slower than real time; docs`
