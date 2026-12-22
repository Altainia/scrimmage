# Infinite zones (sources and sinks) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A field source keeps balls coming (lying in a floor area, or held by the robot) and a sink takes balls out
of play; every ball that leaves play is recycled, so a driver can practice intake or shooting without end.

**Architecture:** New `scrimmage/testrange/recycle.py` holds `Source`, `Sink`, their parsers, and the `Recycler`
that `RangeRuntime` runs before and after physics. A range file's `[[source]]`/`[[sink]]` and a config's
`[[range.source]]`/`[[range.sink]]` parse into `Range.sources`/`Range.sinks`. The build reserves `keep` parked slots
per source (`RangeLayout.source_slots`). Counts gain `made`/`sunk` only when there are zones, and the Drive overlay
shows one line for them.

**Tech Stack:** Python 3.11+, MuJoCo, NumPy, the assembler's ES-module web app.

**Spec:** docs/superpowers/specs/2026-12-22-infinite-zones-design.md

## Global Constraints

- A range or robot without sources and sinks: the same model (same bodies, same ball count), the same counts keys,
  the same overlay, the same warnings.
- Python strings through `scrimmage.i18n.t`, web strings through `t` from `static/i18n.js`; key names and literal
  values as placeholders (`{source_table}`), never inside the translated words. `scrimmage/locales/en-GB.json` entries
  only where the British spelling differs. American spellings everywhere.
- Lengths in a range file are meters, as `[[station]]`'s are (inches only where the range file's own unit rules
  already allow them: follow `station.py`'s parsing helpers).
- Tests: `PYTHONPATH=$PWD:$PWD/tests /home/altainia/code/scrimmage/.venv/bin/python -m pytest -q -p no:cacheprovider <files>`
  from the worktree root. Never `uv run`.

## Decisions (my calls, from the spec)

1. Tables in a range file next to `[[station]]`; in a config/scenario as `[[range.source]]`/`[[range.sink]]`, appended
   to the file's. Names unique within sources and within sinks, across file and config.
2. Defaults: `at = "floor"`, `size = [1.0, 1.0]`, `keep = 6` (1..50), `interval = 0.5` (>= 0.05), sink
   `height = 0.3` (> 0). `kind` defaults to the range's.
3. `at = "robot"`: at most one; refuses `center`/`size`; needs a counted ball path, `keep` <= its capacity; checked
   when `RangeRuntime` is made (the robot is known there), as a `PartError`/`ValueError` the session shows.
4. A sink overlapping a floor source: a warning in `Range.warnings` style, not an error.
5. Reserve: `keep` slots per source after the idea preload slots, before the soft pool.
6. The pool: per kind, FIFO, every ball that left play this run (SCORED, OUT, STUCK, sunk). Never a station's unfed
   slot or a spare robot slot. A source takes its reserve first, then the pool.
7. A floor spot is clear: no in-play ball center within 2 radii, and `mujoco.mj_ray` straight down from z = 3 m hits
   no geom whose body's root is the robot's root body. 8 tries per interval; none clear: wait.
8. RNG: `np.random.default_rng(seed + 1)`, reset with the range.
9. Sinks run after `balls.after_step`; they take in-play balls with `held_by` None, any kind, center inside the area
   (x, y) and below `height`; state SPARE, parked, `sunk[name] += 1`, and the ball joins the pool.
10. A recycled ball: `Balls.put` at rest (floor) or `BallPath.store` (robot); its log restarts (the flight fields as
    `mark_released` clears them; outcome field). Goal counts stay.
11. Counts: `made` and `sunk` dicts only when the range has zones. Overlay: one line `t("made {made} · sunk {sunk}")`,
    totals; shown even with no goals.
12. Tape: sources green, sinks red, drawn as `zones.add_zones` draws a zone's edges.

## Review Focus

1. A long run: a robot that scores every ball keeps getting balls back (the pool never runs dry), for a run longer
   than the reserve alone would last. Test in Task 2.
2. A ball isn't made inside the robot or on another ball: the robot parked over a floor source blocks it. Test in
   Task 2.
3. A Bench idea holding a ball over a sink keeps it (`held_by`). Test in Task 2.
4. Reset (the Drive tab's reset, a scenario's second run) puts the counts and the pool back to their start: same
   balls made in the same places for the same seed. Test in Task 2.
5. No zones: same model and counts as before, on the 2026 field and a station range. Tests in Tasks 1 and 2.

---

### Task 1: The tables: parsing, checks, the config's [range] overlay

**Files:**
- Create: `scrimmage/testrange/recycle.py` (`Source`, `Sink`, `parse_sources`, `parse_sinks`)
- Modify: `scrimmage/testrange/spec.py` (`Range.sources`, `Range.sinks`; `_TOP` gains `source`, `sink`;
  `parse_range` calls the parsers), `scrimmage/testrange/build.py` (`RANGE_KEYS` gains `source`, `sink`;
  `parse_range_section` appends them)
- Test: `tests/test_range_recycle.py` (new)

**Interfaces:**
- Produces: `@dataclass(frozen=True) Source(name: str, at: str, center: tuple[float, float] | None, size:
  tuple[float, float] | None, keep: int, interval: float, kind: str | None)`; `Sink(name, center, size, height)`;
  `parse_sources(path, tables, kinds, default_kind, size) -> tuple[Source, ...]`, `parse_sinks(path, tables, size) ->
  tuple[Sink, ...]` raising `RangeError`; `Range.sources`, `Range.sinks` (default `()`); `with_zones(rng, sources,
  sinks) -> Range` for the config overlay (names unique across both).

- [ ] **Step 1: Write the failing tests**

```python
def test_a_floor_source_parses_with_its_defaults(tmp_path):
    rng = parse(tmp_path, HEAD + '[[source]]\nname = "s"\ncenter = [3.0, 4.0]\n')
    (s,) = rng.sources
    assert (s.at, s.size, s.keep, s.interval, s.kind) == ("floor", (1.0, 1.0), 6, 0.5, None)

def test_a_sink_parses(tmp_path):
    (k,) = parse(tmp_path, HEAD + '[[sink]]\nname = "k"\ncenter = [1.0, 1.0]\n').sinks
    assert (k.size, k.height) == ((1.0, 1.0), 0.3)

@pytest.mark.parametrize("bad, words", [
    ('keep = 0', "keep"), ('keep = 51', "keep"), ('interval = 0.01', "interval"), ('at = "air"', "at"),
    ('center = [99.0, 1.0]', "inside"), ('size = [0.0, 1.0]', "size"), ('colour = "red"', "unknown key"),
    ('kind = "nope"', "kind")])
def test_a_bad_source_is_refused(tmp_path, bad, words): ...  # RangeError naming [[source]] 1 and the key

def test_a_robot_source_takes_no_area(tmp_path): ...       # center on at = "robot" refused
def test_two_robot_sources_are_refused(tmp_path): ...
def test_source_names_are_unique(tmp_path): ...
def test_a_sink_over_a_source_warns(tmp_path): ...        # rng.warnings has it; still parses
def test_a_configs_range_adds_zones_to_the_file(tmp_path):  # parse_range_section on [range] file="2026" plus
    ...                                                      # [[range.source]]: the 2026 range with one source
def test_a_config_zone_named_as_the_files_is_refused(tmp_path): ...
def test_without_zones_the_range_is_as_before(): ...       # load_range("2026") sources == sinks == ()
```

- [ ] **Step 2: Run them; they fail** (no `recycle` module / no `sources`).
- [ ] **Step 3: Implement** the dataclasses and parsers in `recycle.py` (follow `station.py`'s `_station` for the
  number checks and messages), wire `spec.py` and `build.py`. The robot-source checks that need the robot (decision 3)
  are Task 2's.
- [ ] **Step 4: Run** `tests/test_range_recycle.py tests/test_range_stations.py tests/test_i18n_sweep.py
  tests/test_i18n_typed.py`; all pass.
- [ ] **Step 5: Commit** "Range: sources and sinks: the tables and their checks".

### Task 2: The pool and the Recycler: making, sinking, recycling

**Files:**
- Modify: `scrimmage/testrange/build.py` (`RangeLayout.source_slots`; kinds and slots per decision 5; tape per
  decision 12), `scrimmage/testrange/recycle.py` (`Recycler`), `scrimmage/testrange/runtime.py` (make it, reset it,
  call it in `before_physics` after the feeder and in `after_physics` after `balls.after_step`; `counts()`),
  `scrimmage/testrange/ballpath.py` (public `store(i)`), `scrimmage/testrange/balls.py` (a `restart_log(i)` if
  `put` doesn't already give a fresh log)
- Test: `tests/test_range_recycle.py`

**Interfaces:**
- Consumes: Task 1's `Range.sources/sinks`.
- Produces: `Recycler(balls, layout, rng, ball_path, robot_root: int, seed)` with `reset(seed=None)`,
  `before(t) -> None`, `after() -> None`, `made: dict[str, int]`, `sunk: dict[str, int]`; `RangeLayout.source_slots:
  dict[str, range]`; `counts()["made"]`, `["sunk"]` (only with zones).

- [ ] **Step 1: Write the failing tests** (worlds built as the station tests build theirs; a robot config with
  `[range] file = "intake"` or the 2026 field plus `[[range.source]]`):

```python
def test_a_floor_source_keeps_its_area_filled(...):   # reset: 6 balls in the area; take 2 out (park them as the
    ...                                                 # intake would); after 2 intervals: 6 again; made == 8
def test_a_robot_source_tops_up_the_robot(...):       # keep 3 on a 5-capacity path: held 3 after reset; shoot one
    ...                                                 # (or take it with ball_path.take); after an interval: 3
def test_a_robot_source_without_a_ball_path_is_refused(...): ...   # message names [[range.source]] at = "robot"
def test_a_robot_source_over_capacity_is_refused(...): ...
def test_scored_balls_come_back(...):                 # robot source keep 2, reserve 2: score 10 balls in a row by
    ...                                                 # placing them through the goal; made == 12, goal count 10
def test_a_sink_takes_a_ball_and_a_source_reuses_it(...):
    ...                                                 # put a ball in the sink: state SPARE, sunk 1; a floor source
                                                        # with its reserve used up makes it again
def test_a_held_ball_over_a_sink_stays(...): ...       # balls.log[i].held_by = "tray": not taken
def test_the_robot_over_a_source_blocks_it(...): ...   # robot pose over the area: no ball made under it
def test_balls_are_not_made_on_each_other(...): ...    # every made ball's center >= 2 radii from the others
def test_reset_starts_the_zones_over(...): ...         # same positions for the same seed; made/sunk zeroed
def test_without_zones_the_model_and_counts_are_as_before(...):  # 2026 and "station": same nbody, same counts keys
```

- [ ] **Step 2: Run them; they fail.**
- [ ] **Step 3: Implement** per decisions 5-10. The ray test: `mujoco.mj_ray(m, d, pnt, vec, None, 1, -1, geomid)`
  from `[x, y, 3.0]` down, `geomid` read and its body's `body_rootid` compared to the robot's root body; balls are
  parked far below and in-play balls are the 2-radii check. A recycled floor ball gets a random turn about vertical
  and the kind's rest pose (`build.rest_pose`).
- [ ] **Step 4: Run** `tests/test_range_recycle.py tests/test_range_stations.py tests/test_range_balls.py
  tests/test_handoff_*.py tests/test_bench_part_physics.py` and the i18n guards; all pass.
- [ ] **Step 5: Commit** "Range: sources make balls and sinks take them; every ball that leaves play comes back".

### Task 3: The Drive overlay, docs and an example

**Files:**
- Modify: `scrimmage/assembler/static/live3d.js` (`setScore`), `docs/test-range.md` (new section "Endless balls:
  sources and sinks"; the restocking line at ~1738), `docs/drive.md` (one paragraph), `scrimmage/session.py` (only if
  the readouts drop the new keys)
- Create: an example robot config for practice next to the existing examples (the builder picks the folder that
  holds robot configs with a `[shooter]`), with an intake-practice floor source and a shooting-practice robot source
  commented out
- Test: the live/Drive browser test file that covers `setScore` (search for `setScore` or `.score` in
  `tests/test_*browser*.py`), and the docs tests that check docs/test-range.md

- [ ] **Step 1: Write the failing tests**: a session with a floor source shows `made 6 · sunk 0` in the overlay after
  reset; a session without zones shows the overlay as before (no such line); a range with a source and no goals
  shows the overlay with only that line. The example config loads (`validate`/`load_config`) without errors.
- [ ] **Step 2: Run them; they fail.**
- [ ] **Step 3: Implement** the overlay line (decision 11) and the docs (both examples on the 2026 field: intake
  practice `[[range.source]] center = [...]` in clear carpet, shooting practice `at = "robot"`).
- [ ] **Step 4: Run** the browser test, the docs tests, `tests/test_i18n_sweep.py tests/test_i18n_typed.py
  tests/test_en_gb_catalog.py tests/test_i18n_calls.py`; all pass.
- [ ] **Step 5: Commit** "Drive: the overlay counts balls made and sunk; docs: endless balls for practice".
