# Bench ideas as live robot mechanisms: design

Date: 2026-12-21. Part 2 of the Bench-to-robot bridge. Part 1 (PR #72, #73) gave the robot a *fitted* shooter: a
table of exit speeds measured on the Bench, looked up when the counted ball path hands a ball to the launcher.

## Intent and why

The owner wants to simulate the whole ball path (intake, hopper or conveyor, shooter) as real physics on a driven
robot. In their words: "A driver should be able to test to see how driving impacts ball intake, which may go back to
the designers if drivers find they need to drive perfectly. And testing how the mechanisms work together is also a
goal."

Today a student can try an intake idea on the Bench, but only against a moving plate that stands in for the robot
driving. On the robot, the ball path is bookkeeping (testrange/ballpath.py): an intake zone box picks up any floor
ball it touches and parks it, hopper lanes are queues, and the launcher is a model or a fit. Nothing in that path can
show that an intake misses balls when the robot comes in at an angle or too fast, or that a hopper jams when the
intake feeds it faster than the shooter empties it.

After this work a student puts a Bench idea on the robot, the robot code drives its motors, and the driver drives
over real balls into it. Students build one mechanism at a time, so an idea can stand for part of the path, with the
counted path doing the rest.

**Success:** a team drives a robot with its Bench intake idea over 2026 FUEL in the Drive tab, in real time on the
owner's machine, and sees the same idea's Bench behavior (balls pulled in at the Bench's speeds, the same jams) plus
what the Bench couldn't show (misses at an angle, at speed, against the bumper).

## Goals

- A Bench idea becomes a robot part: its shapes are robot geometry, each motorized shaft is a motor slot that the
  robot code drives, through the robot's battery.
- Range balls touch an idea's shapes through the Bench's own squishy law, in the World, at the World's 1 ms step.
- Hand-offs: an idea can be the path's start (its first outlet feeds the counted path), its end (the counted path's
  last stage feeds the idea's first inlet), or the whole path (one idea, or several placed outlet-to-inlet).
- Beam breaks see balls inside an idea (the existing `[[sensor]] kind = "beam"` on the idea's bodies).
- The Bench tab's **Put on a robot…** places an idea on a robot with a GUI: attach, nudge in 3D, snap an outlet to an
  inlet, give device IDs. Nobody has to edit a robot config by hand.
- The Drive tab shows when the session runs slower than real time, and why.

## Non-goals

- **A speed optimization pass** (owner, 2026-12-21, after piece 1 reached 3.1x on the packed lane against the 4x
  target): compute a step's squishy contacts all at once as numpy arrays (the law batched across contacts, the
  implicit Newton solve vectorized with a fixed iteration count), checked against `tests/squishy_oracle.py`; and the
  Bench run loop's per-ball speed.
- Rigid pieces and flex NOTEs on the robot. Squishy balls only (every ball preset). An idea whose `[piece]` is rigid
  or flex is refused, with a message that names the piece and says only balls run on a robot for now.
- A physical idea in the middle of a counted path (a counted intake, a physical hopper, a counted launcher). Make a
  neighbor physical too, or put both stages in one idea.
- Changing the Bench itself, except where a piece below says so.
- A cheaper mode for slow computers (option 3 below). Future work.

## Anti-goals (a failure even if it works)

- **An idea that behaves differently on the robot for no physical reason.** With the robot standing still and balls
  fed as the Bench feeds them, an idea must give the Bench's numbers. Differences must come from the robot (its
  motion, its battery, its code, its other parts).
- **A dishonest status.** A note or status says "jam" only when a ball was seen to stall (the rule from PR #73). A
  ball that left an idea where no hand-off takes it is said to have left, not to have jammed.
- **A silent slowdown.** A driver must never think the robot is sluggish when the computer is.
- **A broken existing robot.** Robots without an idea step exactly as before (bit-for-bit: the range golden tests).

## Constraints

- One World, one MuJoCo model, the 1 ms step (`[model] timestep`). The range ball contact needs at most 1 ms.
- The squishy law stays the Bench's code (bench/squishy.py), not a copy. The Bench and the robot share it.
- Phoenix 6 robots and real-DS sessions run in real time; a session that can't keep up falls behind wall time.
- American spellings in code and docs; every user-facing string through i18n; en-GB entries only where spelling
  differs.
- Robot configs are written through the assembler's existing tomlkit path (comments and order kept).

## Approaches

The owner picked each of these in conversation.

1. **Scope.** (A) intakes only, (B) intake and hopper, (C) the full path. **C**, for the reasons in Intent.
2. **How to get there.** (1) fits for every stage, (2) side simulations of each stage, (3) a spike first, then live
   physics. **3**: the spike below settled it.
3. **Physics.** Whole live physics, or a hybrid (live pickup, Bench fits inside the robot). **Whole physics.** The
   hybrid is recorded as future work for teams with less capable hardware.
4. **Placement.** (A) config keys only, (B) a GUI from the Bench tab. **B**: students prefer a GUI. The GUI writes
   the config keys of piece 2, so (A) comes along for free.
5. **Granularity.** All-or-nothing (every stage physical) vs hand-offs to the counted path. **Hand-offs**: students
   build one mechanism at a time.
6. **Where the physics runs.** (1) one World: the idea's shapes are robot geometry and the squishy law runs in the
   World; (2) a side simulation per idea that trades balls with the World. **One World**: a side simulation can't
   show a ball pinched between the intake and the bumper, or a robot that bumps a ball as it reaches it.

## The spike (2026-12-21, throwaway)

- The squishy law at a 1 ms step matches the Bench's 0.1 ms: the curved ramp 2.50 vs 2.48 m/s exit, 0.519 vs 0.516 s
  transit, 4/4 out; hooded FUEL 8.72 vs 8.89 m/s, 10/10 out.
- Computer time at 1 ms: the curved ramp 0.5 s for 1.54 s simulated, hooded FUEL 0.3 s for 2.73 s.
- A packed belt of 12 balls at 1 ms: 1.9x real time, stable (0.2x at 0.1 ms). 81% of the cost is Python overhead in
  `SquishyContacts.apply`; `np.cross` alone is 2.9 s of 6.6 s. A plain 3-vector cross gives 2.8x.
- The 2026 range World alone: 5.1x real time with 360 floor balls, 14.4x without.
- Estimate for a robot with a packed idea at today's cost: about 1.4x real time, too close to 1x. Hence piece 1.

## The design

Three pieces, built and merged in order. Each is its own PR.

### Piece 1: the squishy law's overhead

Make `SquishyContacts.apply` cheap enough that a packed idea leaves the World well above real time.

- Target: the spike's packed belt (12 balls, 1 ms) at **4x real time or better** on the owner's machine, measured by a
  benchmark script kept in the repo (not a CI test: CI runners are slower and noisy).
- Results unchanged: the Bench reference tests (tests/test_bench_reference.py and the example runs) pass within their
  current tolerances. A change in any Bench result beyond float noise is a bug.
- How is the builder's: the spike points at per-contact numpy calls on 3-vectors (`np.cross`, `np.linalg.norm`,
  small allocations). Batching the contacts of a step into arrays, or plain-float 3-vector math, are both fine. No new
  compiled dependency.

### Piece 2: a Bench idea as a live robot part

**Config.** A new part source, beside `stock` and `path`:

```toml
[[part]]
name = "intake"
bench = "../ideas/over_bumper_intake.toml"   # a Bench file, relative to the config
attach = "drive.front"
pos = [0.30, 0, 0.05]
rot = [0, 0, 0]
ids = { roller = "TalonFX:9" }                 # one slot per motorized shaft, named by the shaft
```

`bench` takes the placement keys every part takes (`name`, `attach`, `pos`, `rot`, `ids`); `grip` is refused (the
idea's materials and treads set its friction). The idea's own frame is the part's frame: Bench `+x` is the part's
`+x` before `rot`. My call: no new key for "which way is forward"; `rot` does it, and the GUI shows it.

**What carries over from the Bench file, and what doesn't.**

| Bench | On the robot |
|---|---|
| wheels, fixed plates, bars, curves, CAD shapes | robot geometry on the part's bodies, touched by balls through the squishy law |
| a shaft with a motor | a hinge joint `<part>.<shaft>` and a motor slot named by the shaft (`motor`, `count`, `gearing` kept; inertia from `wheel_inertia` + `added_inertia`) |
| a shaft without a motor | a free hinge (a free roller) |
| `coupled_to`, `ratio` | the same joint equality the Bench builds |
| springy bars | a slide joint with its spring, as on the Bench |
| `control`, `target_rps`, `voltage`, `kP`, `kS`, `kV`, current limits | dropped: the robot code drives the motor |
| the Bench battery (12.5 V, 0.02 ohm) | the robot's battery |
| a moving plate (`surface_speed`) | see "Floor plates and moving plates" below |
| inlets and outlets | not built; their boxes are the hand-off points (below) |
| `[piece]` | must be the range's ball (below) |
| `[flight]`, `[run]`, `[sweep]`, `[[chart]]` | ignored |

Every dropped key is listed once in the session's warnings (`intake: the Bench's target_rps for roller is left out;
the robot code drives it`), so nobody wonders where the Bench's controller went.

**Floor plates and moving plates.** A Bench file has no floor of its own: a plate under the inlet stands in for the
carpet, and a moving plate stands in either for the robot driving or for a belt. On the robot the carpet and the
driving are real, so a floor stand-in built as robot geometry would be a sled bolted under the robot, and a belt the
robot code can't stop would be wrong. The owner chose (2026-12-21) a new Bench key on each plate, set from the GUI:

| `role` | On the Bench | On the robot |
|---|---|---|
| `part` (default) | as today | built as robot geometry; a `surface_speed` stays fixed (none), with a warning |
| `floor` | as today (it stands in for the carpet; a moving one for the robot driving) | left out: the real carpet replaces it |
| `belt` | its surface speed follows a shaft: `shaft = "<name>"` and `pulley_diameter` (m, or `_in`), speed = shaft rps x pi x pulley diameter, so a Bench run drives it through that shaft's motor and controller | the same, through the robot code driving that shaft's motor slot |

`belt` needs `shaft` and `pulley_diameter`, and refuses `surface_speed`; `shaft` and `pulley_diameter` without
`role = "belt"` are errors. A belt's sign follows the shaft (my call: positive shaft speed moves the surface along
the plate's +x; negative runs it back). The Bench editor shows the key for a plate, and **Put on a robot…** asks about
each moving plate and each plate under an inlet ("Is this the floor, a belt, or part of the idea?") before it adds the
part, writing the key into the Bench file. The equivalence test feeds balls onto the carpet where an idea's floor
plate was.

**The ball.** The idea's `[piece]` must be the range's ball: the same preset, or the same diameter, mass and squishy
numbers within float noise. Otherwise the config is refused with both pieces named (`intake was tried on the Bench
with 2022-cargo, but this field plays 2026-fuel`). The squishy law takes its ball numbers from the range's ball.

**Contacts.** The World keeps its native contacts for everything it has today: ball–field, ball–robot, ball–ball.
The idea's shape geoms get a contact bit no ball has natively (they touch neither the field nor the robot's other
parts), so a ball never touches them natively. Each step, `SquishyContacts` finds and applies the contacts between
the idea's shapes and the in-play balls near the idea (a broadphase on the idea's bounds in the robot's frame), with
forces through `xfrc_applied` as on the Bench. Torques on the idea's bodies go into the robot (the robot feels an
intake grabbing a ball).

My call: ball–ball contacts inside an idea stay native (the range's law), not the Bench's series law, so a ball
doesn't change laws as it crosses an invisible box. The equivalence test below decides: if a packed idea's numbers
on a standing robot don't match the Bench within its tolerance, the builder switches the squishy law on for
ball–ball pairs inside an idea's bounds and records why.

**Hand-offs.** The counted path belongs to `[shooter]` (`[intake]`, `[hopper]`, `[[stage]]`). Two new keys there:

```toml
[shooter]
intake_part = "intake"     # the path starts at this idea's first outlet, not the intake zone
launcher_part = "shooter"  # the path's last stage feeds this idea's first inlet, not the launcher model or fit
```

- `intake_part`: a ball whose center enters the idea's first outlet box is collected into the counted path as the
  intake zone collects today (parked, `robot`, into the first lane). The `[intake]` zone is not built.
- `launcher_part`: when the counted path's last stage would hand a ball to the launcher, it places the ball at the
  idea's first inlet instead: at the inlet's center, moving with the robot plus the inlet's `velocity` direction at the
  stage's surface speed. A stage at zero speed holds its ball, as today. The ball is in play from that step.
- Lanes (my call): with `launcher_part`, the idea needs one inlet per counted lane, and lane k feeds inlet k (the
  Bench's order); a count that doesn't match is an error naming both counts. An inlet is free when no in-play ball's
  center is within one ball diameter of the inlet's center; until then the lane holds its ball, as a busy launcher
  holds it today.
- What `[shooter]` keeps (my call): with `launcher_part`, the launcher keys (`part`, `fit`, `setup`, `[wheels]`,
  `[hood]`) are refused with a message saying the idea is the launcher. With `intake_part`, `[intake]` is refused:
  the idea's physics sets the pickup, and `capacity` still limits the counted path. At least one `[[stage]]` stays
  required; two ideas with nothing counted between them need no `[shooter]` (place them outlet to inlet).
- A full path (my call): when the counted path can't take a ball at an intake idea's outlet (full, or its `rate`),
  the ball stays physical where it is and backs up in the idea, with the waiting note below.
- Both set: the counted path runs from the intake idea to the launcher idea.
- No `[shooter]` (or neither key): the ideas are the whole path. Ideas placed outlet-to-inlet pass balls physically;
  nothing is handed off.
- A launcher idea's ball leaves the robot physically. Its first outlet box records the exit (speed, spin, the
  robot's pose) in the ball log as a launch does today; the ball keeps flying.

**Ball states and notes.** A ball inside an idea (its center within the idea's bounds) is in play and physical. The
ball log and counts say it is held by that idea, not on the field: at the end its outcome is `held` (the counted
path's word, so a scenario's "balls held" still means "on the robot"), with a new log field `held_by` naming the part.
How the ledger represents it (a new state or `field` plus a mark) is the builder's, as long as the counts and
outcomes read this way. My call: balls inside ideas don't count toward `[shooter.hopper] capacity`; the idea's own
shapes limit them. A ball inside an idea that moves less than the idea's
`jam_distance` in its `jam_time` (the Bench's `[run]` keys, 1 cm in 1 s by default) is a jam only while a shaft
whose wheels are within the Bench's `JAM_NEAR` of it is turning (my call: above 0.5 rps): it is being driven and
isn't moving. Noted with the idea's name and where it stopped. A ball still beside stopped rollers is held, not
jammed: robot code stops rollers to hold balls. A ball that stalls because the counted path refused it (full, or its
pickup `rate`) is noted as waiting for the path (`intake: a ball is waiting at its outlet; the hopper is full`), not
as a jam. Either way the ball stays physical and in play: the robot code may reverse the rollers. My call: none of
this takes a ball out of play, unlike the launcher model's `stuck`. A ball that leaves an idea anywhere but a hand-off point is reported as having
left it (`a ball left intake over its top, not through its outlet`), never as a jam.

**Preload without a counted path** (my call). A `bench` part takes `preload = N`: at reset N balls enter at its
first inlet, one after another as each clears the inlet (the Bench's own inlet rule), and settle with the shafts
stopped. The ball pool gets N slots per idea. With a `[shooter]`, preload stays the counted path's, as today.

**Sensors.** Beam breaks, distance and color sensors mount on an idea's bodies by name: `<part>.frame` for the fixed
shapes and `<part>.<shaft>` for a shaft's wheels. They already see in-play balls, so nothing new is needed beyond the
body names and a doc example.

**Aim.** A launcher idea aims from its fit file if it has one (`<idea>.fit.toml` from part 1); without one, aim says
the idea needs a fit (`Fit for a robot…` on the Bench tab). The fitted launcher (`[shooter] fit`) stays as it is, the
cheap way to shoot.

**Speed.** The Drive tab already shows `{factor}× real time`. When it is below 1, it adds why, naming the costliest
part (`slower than real time: intake's ball contacts`). The cost per idea is measured from the time spent in
`SquishyContacts.apply`. For a real-time session (Phoenix 6, real DS) that falls behind, the same line shows.

**Equivalence test (the anti-goal's guard).** For the examples `curved_ramp` and `hooded_fuel` and one packed idea:
put the idea on a standing robot, drive its shafts as the Bench drives them, feed balls at the Bench inlet's
positions and speeds, and compare with the Bench run: exit speed within 3%, transit time within 5%, the same count
out. These run in CI.

### Piece 3: Put on a robot… (the GUI)

Mostly reuse of the Robot tab (assembler), which already has a library, **Add**, **Placement** with +/- nudges (10
mm, 5 degrees), **Pick in 3D** and **Device IDs**.

- The Robot tab's library gets a **Bench ideas** list: every Bench file the Bench tab lists for the config's
  folder, shown like **Part folders**. A ball idea is addable; a rigid or flex one is listed with the reason it isn't.
- The Bench tab gets **Put on a robot…** next to **Fit for a robot…**: pick a robot config (the ones in the session's
  folder), then it opens that config in the Robot tab with **Add** filled in for this idea.
- **Placement** for an idea adds **Snap**: pick another idea's inlet or outlet (or, for a `[shooter]` robot, the
  counted path's hand-off), and the part moves so this idea's outlet center sits on that inlet's center (or its inlet
  on that outlet), keeping its rotation. The 3D view draws an idea's inlet and outlet boxes (inlets green, outlets
  blue) so there's something to snap to and to see.
- **Hand-off** in the inspector, for an idea on a robot with a `[shooter]`: "Feeds the shooter's path" (writes
  `intake_part`) or "Fed by the shooter's path" (writes `launcher_part`), or neither.
- Overlap: an idea's shapes inside another part's colliding geoms (or another idea's shapes) get a warning in the
  tree, as other problems do.
- Device IDs: one row per motorized shaft, named by the shaft, as for any part.

## Future work (owner, not now)

- **A cheaper hybrid** (option 3 above): live pickup, Bench fits inside the robot, for teams with less capable
  hardware.
- **Infinite zones** (ordered after piece 2): a field sink that removes pieces and a field source that makes them,
  recycling the ball pool, so a driver can practice only intake, or only shooting, for as long as they like. Its own
  field-side piece.
- Rigid pieces and flex NOTEs on the robot.
- A physical stage in the middle of a counted path.

## Left to the builder

- How piece 1 gets its speed, within its constraints.
- The contact bit's value and the broadphase.
- How the idea's bodies sit under the part (one body per shaft plus a fixed frame body is the expectation).
- Exact message wording, within the honesty rule.
- The benchmark script's place and form.
