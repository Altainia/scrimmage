# Infinite zones: endless balls for practice — design

Owner idea (2026-12-21, recorded in docs/superpowers/specs/2026-12-21-bench-on-robot-design.md, Future work): a field
**sink** that removes pieces and a field **source** that makes them, recycling the ball pool, so a driver can practice
only intake, or only shooting, for as long as they like. Its own field-side piece, ordered after piece 2 of the bridge.

Every choice below that the owner hasn't made is marked **(my call)**, for the owner's review.

## Why

A field has a fixed number of balls: the range file's floor balls, the robot's preload, the stations' stock. A driver
practicing intake picks up every floor ball and the field is empty; one practicing shooting shoots the preload and
has nothing more. Today the only way round is a reset. With sources and sinks, the field keeps its balls coming.

## Goals

- **Intake practice:** a floor area that keeps a number of balls lying in it. Pick them up and more appear.
- **Shooting practice:** the robot keeps a number of balls held. Shoot them and more appear in it.
- **A sink:** a floor area that takes balls that roll or are dropped into it out of play, so they can come back.
- Balls that leave play (scored, out of the field, stuck, sunk) go back to a pool the sources draw from. The pool
  never runs dry in a long session.
- Off by default: a range or a robot without sources or sinks behaves and reports exactly as before.

## Non-goals

- A match: human-player rules, timing and alliance returns (docs/test-range.md: restocking "comes up with match
  simulation").
- A GUI for placing zones (my call): a source or sink is a few lines in a range file or the robot's `[range]`; the
  Robot tab's `[range]` editing and a Drive-tab "Practice" switch are future work for the owner to decide.
- Sources inside a Bench idea (a ball appearing at an idea's inlet): an idea is fed by the counted path or the floor.

## Anti-goals

- A ball appearing inside the robot's body or on top of another ball: a source places a ball only where the floor is
  clear.
- Scores that change by recycling: a scored ball's goal count stays when the ball comes back.
- Mixing logs: a recycled ball's flight log starts fresh.

## Approaches

1. **Recycle fixed slots (chosen, my call).** The world's ball bodies are built once (MuJoCo can't add bodies to a
   running model). Each source gets `keep` reserve slots at build time; any ball that leaves play joins a pool, and a
   source takes from its reserve first, then the pool. Cheap, no rebuild, works in live sessions, tests and scenarios.
2. **Rebuild the model with more balls when the pool runs out.** Loses the robot program's state at each rebuild and
   pauses the session. Refused.
3. **A large fixed pool (say 200) with no recycling.** Runs out in a long session and costs contact work for parked
   bodies. Refused.

## The design

### Tables (range file and robot `[range]`)

```toml
[[source]]                 # keeps balls coming
name = "practice"
at = "floor"               # "floor" (default): balls lie in the area | "robot": the robot holds them
center = [3.0, 4.0]        # floor only: the area's center on the field, m
size = [1.0, 1.0]          # floor only: its length along x and y, m (default [1.0, 1.0])
keep = 6                   # how many it keeps there: in the area, or held by the robot (1..50; default 6)
interval = 0.5             # seconds between two balls it makes (>= 0.05; default 0.5)
kind = "fuel"              # optional: the piece kind (default the range's)

[[sink]]                   # takes balls out of play, for the sources
name = "return"
center = [1.0, 1.0]
size = [1.0, 1.0]
height = 0.3               # a ball whose center is below this, m, inside the area, is taken (default 0.3)
```

- In a range file as `[[source]]` and `[[sink]]` (my call: next to `[[station]]`, field things). In a robot config
  or scenario as `[[range.source]]` / `[[range.sink]]`, added to the file's (my call: so a team can practice on the
  built-in 2026 field without copying it). `source` and `sink` join `RANGE_KEYS`.
- Checks (each a `RangeError`/`PartError` naming the table, index and key): `name` a non-empty string, unique among
  sources, and among sinks; `at` one of the two; `center` two numbers inside the field; `size` two positive numbers;
  the area inside the field; `keep` an integer 1..50; `interval` a number >= 0.05; `height` > 0; `kind` a kind the
  range has; unknown keys refused with the allowed list.
- `at = "robot"` (my call): at most one; needs a robot with a counted path (`[shooter]` with the ball path), and
  `keep` at most the path's capacity; refused at load otherwise, naming why. `center` and `size` are refused on it.
- A floor area may overlap a goal's or station's ground; a sink overlapping a source warns (balls made there are
  taken at once) — a warning, not an error (my call).

### The pool (build)

- `RangeLayout.source_slots: dict[str, range]`, `keep` slots per source, of the source's kind, parked, built after the
  idea preload slots and before the soft pool. A robot without sources gets none: the same model as before.

### Each step (runtime)

A `Recycler` (new, `scrimmage/testrange/recycle.py`), made by `RangeRuntime` only when the range has a source or a
sink, with its own seeded RNG (the range seed + 1, my call):

- **Before physics** (after the feeder): each source, once `interval` has passed since its last ball:
  - floor: counts the in-play, unheld balls of its kind whose center is inside the area (x, y). Fewer than `keep`:
    takes the next ball (its reserve first, then the pool, oldest first) and puts it at rest at a random spot inside
    the area, the kind's rest pose and a random turn about vertical. A spot is clear when no in-play ball's center is
    within two radii (the feeder's rule) and a ray straight down from 3 m above it hits no geom of the robot (my
    call). Up to 8 spots are tried; none clear: it waits for the next interval.
  - robot: the path holds fewer than `keep`: stores the next ball in the robot (`BallPath.store`, the preload's way).
  - At reset, each source fills at once (floor: up to `keep` balls, clear spots permitting; robot: up to `keep`, on
    top of the preload).
- **After physics** (after `balls.after_step` has scored and outed): each sink takes every in-play, unheld ball (no
  `held_by`) of any kind whose center is inside the area and below `height`: parked, state SPARE, counted as sunk.
- **The pool:** every ball that left play this run (SCORED, OUT, STUCK, or sunk), in the order it left, joins the
  pool of its kind. A station's unfed slots and the robot's spare preload slots are never in it.
- A ball that comes back: `Balls.put` (or the path's store), and its log starts fresh (`mark_released`'s reset of the
  flight fields; outcome back to field). Goal counts stay.

### Reports

- `RangeRuntime.counts()` gains `"made": {source: n}` and `"sunk": {sink: n}` only when the range has sources or sinks
  (no new keys otherwise).
- The Drive tab's score overlay (live3d.js `setScore`) adds one line when `made` is there:
  `t("made {made} · sunk {sunk}")`, the totals (my call: totals, not one line per zone). A range with sources and
  no goals still shows the overlay with this line.
- The zones are drawn on the carpet as `[[zone]]`'s tape is (my call): sources green, sinks red, so the driver sees
  them. Visual only.

### Docs

- docs/test-range.md: a section "Endless balls: sources and sinks", with an intake practice and a shooting practice
  example on the 2026 field; the restocking line updated.
- docs/drive.md: one paragraph pointing at it.

## Left to the builder

- The ray test's call and its exclusions; where the zone tape is added in the build.
- Exact message wording, within the honesty rule; the i18n keys.
- How the pool's queue is kept (a deque per kind is the expectation).
