# Expected motion in the team's mechanisms

Status: UNCONFIRMED DRAFT — to be checked by the user or a student

Drafted from `tools/inventor_dof_survey.py` (Inventor 2027, `GetDegreesOfFreedom` plus the constraint list).
Paths are relative to the Chassis Flash Drive folder. A line marked `(inferred)` was worked out from the
degrees of freedom and constraint pairs, not seen by dragging in Inventor; nothing was dragged.

**Results (Task 11, 2026-12-03, Inventor 2027).** Each heading below ends with a "Results" list: what
`suggest` gave on a `scrimmage inventor export` of that assembly, after the two engine fixes of Task 11. Every
comparison is against this UNCONFIRMED draft (ruling R1): a "miss" or "extra" against an `(inferred)` line may be
the draft's fault, not the engine's, and the results say where that is likely. Two things found on the way change
how the draft should be read:

- Inventor's degrees of freedom (the "saw" lines) are not reliable on these assemblies. Every constraint in them
  is healthy in Inventor (one exception, noted under the Firing Mechanism), yet Inventor reports 3T+3R for parts
  that are mated to the grounded part, 0 DOF for a motor held by one axis mate, and 2T+1R for a rack held on all
  sides. Where the draft says "saw" from those numbers, the constraint list is the better witness.
- "Joints found" counts a suggested hinge or slide with the right kind and axis. "Right kind, other parent" means
  it hangs on another body that turns or slides about the same axis (the draft names the grounded part).

How to read the survey: none of these assemblies has a joint; every hinge is a constraint set that leaves
one rotation about a shaft axis. Parts with 3 translation + 3 rotation DOF are not attached to anything
(a missing or failed constraint), not moving parts. The axes below are the assembly's own axes
(X, Y, Z), which only the user can map to the robot's directions.

## Chassis 2026/Intake/Gears For rack and pinion.iam

Nothing is grounded, so all motion is relative.

- Bodies (saw): Rack; Rack and intake Outside Plate; Rack and intake (the housing); Spur Gears (sub-assembly with Spur Gear1).
- Joint: Rack and intake -> Spur Gears, hinge about Z (inferred: Spur Gears shows 3T+3R, so no constraint
  holds it yet; OPEN QUESTION for the student: is the pinion meant to turn about the housing's Z axis?)
- Joint: Rack and intake -> Rack, slide (inferred; the survey shows Rack with 2T+1R about Z, looser than a
  rack should be; OPEN QUESTION for the student: which direction does the rack slide?)
- Rack and intake Outside Plate: fixed to Rack and intake (inferred: it shows the same 2T+1R as the Rack).
- Coupling: Spur Gears rotation <-> Rack translation, rack and pinion (inferred; no constraint states it).
- Loops: none (inferred).
- Not a joint: none.

- **Results** (against the unconfirmed draft; export 1 s, 4 pieces, 8 constraints; the user had it open, so it was
  read as it was):
  - Found: Spur Gears turns about Z on the housing (Mate:3, Mate:5 hold Spur Gear1 inside it), as the draft infers.
  - Missed: the Rack's slide. Its constraints hold it still: mated and flush to the housing, and flush to the Outside
    Plate, which is flush to the housing on two sides. The draft's slide is inferred; a constraint is missing in the
    CAD (a checklist note says Inventor lets the Rack move but Scrimmage found it held).
  - Coupling: none (no constraint states it, as the draft says). Nothing is grounded: a note names the guessed base.

## Chassis 2026/Launcher/Fully Assembled Firing Mechanism.iam

Grounded: Side Plate Modified 2 (saw). "Hinge about X" below means the survey showed 1 rotation DOF about X.

- Hinges about X relative to Side Plate Modified 2 (saw 1 rotation DOF, 0 translation): Roller Shafts 1-4,
  Launcher GearPulleys 1 and 2, KRAKEN X60 1 and 2, Transition Pulley, Brace Shafts 1 and 2, WCP-0899,
  WCP-1439 Rev2, WCP-1444 Rev1 part 2, am-3583 Generic RSL.
- Joint: Side Plate Modified 2 -> Side Plate Modified 1, slide along X (saw 1 translation DOF; inferred that
  it is meant to move; OPEN QUESTION for the student: designed width adjustment or an unfinished constraint?)
- Couplings (inferred from Mate/Flush pairs between rotating parts; the CAD does not say belt or gear):
  KRAKEN X60:2 -> Launcher GearPulley:1; Launcher GearPulley:2 -> Roller Shaft:1; Roller Shaft:2 ->
  Transition Pulley; WCP-1444 -> Roller Shaft:2.
- Loops: one connected chain of shafts all turning about X (inferred).
- Loose, so not a joint (saw 1T+1R along their own axes, or free): HiGrip Wheels 1-4, Intake Flaps 1-8,
  WCP-1534 1 and 2, WCP-1538 (2T+1R), Ball (3T+3R), Brace Shaft 3 (1T along X). Which wheels sit on which
  shaft is inferred; OPEN QUESTION for the student.
- Fixed (saw 0 DOF): REV-11-3174, Thin Hood Rails 1 and 2, Brace Shaft 4.

- **Results** (against the unconfirmed draft; export 13 s, 39 pieces, 74 constraints, no Inventor joints):
  - Found (hinge about X): Roller Shafts 1, 2 and 3, Launcher GearPulley 2, Transition Pulley, Brace Shaft 1, and
    KRAKEN X60:2 with Launcher GearPulley 1 as one body (they are rigid together in the constraints, so the
    draft's coupling between them is one body instead).
  - Found, right kind, other parent: KRAKEN X60 1 (with WCP-0899), Brace Shaft 2, am-3583 RSL and WCP-1444 part 2
    hinge about X on Side Plate Modified 1, because that plate slides (below).
  - Found: Side Plate Modified 1 slides along X on Side Plate Modified 2. It is the draft's open question, and it
    is the root of most misses here: with the two plates held together (tried in a scratch copy) every roller
    shaft, motor and pulley hinges about X. Students: if the plates shouldn't slide, add the missing constraint.
  - Missed: Roller Shaft 4 ("moves loosely": it hinges about X relative to the ground, but only through other
    shafts and the sliding plate, never on a body it is constrained to directly); WCP-1439 (a slide along X on
    Roller Shaft 3, plus a pin loop to the sliding plate, instead of a hinge).
  - Extra: Thin Hood Rails 1 and 2 slide along X (the draft says fixed from Inventor's DOF; their constraints are
    two inclined plane mates and one more plane mate, none of which holds X, and Scrimmage adds a "check their
    constraints" note); HiGrip Wheels 1-4 as one body sliding along Roller Shaft 1, and WCP-1534 1 and 2 sliding
    along Roller Shaft 4 (each is held by one axis mate: the draft says loose); WCP-1444 part 1 hinges on Side
    Plate Modified 1 (not in the draft); the Intake Flaps hinge on each other in two chains (6 hinges, 2 loops;
    the draft says loose; Flaps 4 and 7, one per chain, are "moves loosely" notes).
  - Hardware wrongly jointed: none.
  - Couplings: none found, none in the CAD (no Rotate-Rotate constraint): the draft's four are inferred.
  - Loose, as the draft says: WCP-1538 ("moves loosely"), Ball (no constraints: put with the nearest body).
    Brace Shaft 3 moves with Side Plate Modified 1, held by Mate:69, which Inventor marks as having lost its driver
    (the one unhealthy constraint seen; Scrimmage used it).
  - Fixed, as the draft says: REV-11-3174 and Brace Shaft 4 (with the grounded plate).

## Chassis 2026/Flywheel Goodness/Flywheel Assembly Plastic.iam

Grounded: Flywheel .25 (saw).

- Joint: Flywheel .25 -> VersaHub:1, hinge about Z (saw VersaHub:1 with 1 rotation DOF about Z; inferred that
  it is the spinning hub).
- Not attached (saw 3T+3R, a rigid-looking cluster with no path to ground): VersaHub:2, Flywheel Hub:2,
  Flywheel Hub Nut Plate:1, 10-32 nylock nuts 1-6. OPEN QUESTION for the student: should these be fixed to
  the spinning hub, or is the constraint set incomplete?
- Not a joint (saw 1 rotation DOF about Z each, screws in holes; inferred they are hardware): 10-32 Screws
  1-12 and nylock nuts 7-12. They are not part of the hinge; whether they turn with VersaHub:1 is an
  OPEN QUESTION for the student.
- Couplings, loops: none (inferred).

- **Results** (against the unconfirmed draft; export 3 s, 29 pieces, 65 constraints):
  - Found: the hub hinges about Z on Flywheel .25 (one body: VersaHub 1 and 2, Flywheel Hub 2, the Nut Plate and
    all the screws and nuts).
  - Differs from the draft: the "not attached" cluster is attached. Flywheel Hub:2 is mated to Flywheel .25 by an
    axis mate and a face mate (Mate:13, Mate:15), both healthy in Inventor, so the cluster turns with the hub.
    Inventor's 3T+3R for it is the likely culprit, not the engine.
  - Hardware wrongly jointed: none. The 18 loose screws and nuts were put with the hub (one checklist note says so);
    whether they turn with VersaHub 1 is the draft's open question: here they do.
  - Missed, extra, couplings, loops: none.

## Weenie Rollers/Weenie Roller Reux.iam

Grounded: Hopper Weenie Roller Wall:1 (saw); Wall:2 has 0 DOF (saw).

- Saw: Hex Bearings 2, 4, 6, 8, 11, 12, 14, 16, 19, 20, 21, 22, Steel Hex Bars, Tiny Pulleys, washers, bolts,
  the am-5140 gears, WCP-0703 and WCP-0940 each have 1 rotation DOF about X and no translation. 1 x 2 Motor
  Mount has 0 DOF.
- Joints: six rollers each turn as a hinge about X relative to Hopper Weenie Roller Wall:1 (inferred; the
  groupings below are read from the Mate/Flush pairs, not from geometry; OPEN QUESTION for the student):
  - A: Steel Hex Bar:3, Hex Bearing 2 and 14, Tiny Pulleys 4 and 6 (inferred).
  - B: Steel Hex Bar:8, Hex Bearing 4 and 16, Tiny Pulleys 1 and 3 (inferred).
  - C: Steel Hex Bar:6, Hex Bearing 6 and 19, Tiny Pulleys 2 and 7 (inferred).
  - D: Steel Hex Bar:10, Hex Bearing 8 and 20, Tiny Pulley 8 (inferred).
  - E: Steel Hex Bar Longer:1, Hex Bearing 11 and 12, Tiny Pulley 5, WCP-0703, am-5140 gear:1 (inferred).
  - F: Steel Hex Bar Short:1, Hex Bearing 21 and 22, am-5140 gear:2, WCP-0940 (inferred).
- Couplings (inferred): am-5140 gear:1 <-> gear:2; the Tiny Pulleys on A-E may be a belt group; no
  constraint states either.
- Loops: none (inferred).
- Not a joint (inferred, hardware): Quarter-20 washers 2-13 and 0.5-long bolts 2-13 turning with their
  roller; the 1 x 2 Motor Mount (fixed, saw).

- **Results** (against the unconfirmed draft; export 6 s, 55 pieces, 112 constraints):
  - Found: all six rollers hinge about X on Hopper Weenie Roller Wall 1, rollers A-D with exactly the draft's
    parts, washers and bolts turning with their roller (not jointed); Wall 2 and the Motor Mount are fixed.
  - Differs from the draft on E and F: am-5140 gear 1 is not on roller E, and WCP-0940 is not on roller F. Gear 1
    is coaxial with WCP-0940 on the Motor Mount, on an axis of its own beside roller F's gear 2, so the engine
    gives them a seventh hinge (on the grounded side). The draft's groupings here are inferred and are the likely
    culprit. A checklist note says Mate:137 (gear 1's face on roller E's bearing, the only thing that holds gear 1
    along its axis) closes a ring.
  - Hardware wrongly jointed: none. Couplings: none found, none in the CAD (the draft's are inferred).

## The Entire Shooter ( Newest )/correct google drive send.iam

Grounded: FRAME THINGY (saw).

- Hinges about Z relative to FRAME THINGY (saw 1 rotation DOF about Z; inferred as intended): main roller:1
  (also 2T), main roller:2, Flywheel .25 Complete (2T), Flywheel Hub:1 (2T), other wheel:1 and :2 (2T),
  spacer:1 and :2 (spacer:2 also 2T).
- Hex Bearings 1, 3, 6, 8, 9 (saw 2T+1R): looser than a bearing should be (inferred they are meant to
  stay put; OPEN QUESTION for the student).
- Fixed (saw 0 DOF): holder real 2, "i have no idea what to call this", another spacer, KRAKEN X60:1.
- Spur Gears (the sub-assembly) shows 0 DOF (saw), yet gears are expected to turn (inferred). OPEN QUESTION
  for the student: should Spur Gears spin? If so, the cause of the 0 DOF is unknown (a Rotate-Rotate
  constraint couples rotations rather than removing them, so do not assume it).
- Couplings (saw the constraint types, not their ratios): Rotate-Rotate Rotation:1 Flywheel Hub:1 <->
  Flywheel .25 Complete; Rotation:2 Spur Gears <-> holder real 2; Rotation:3 Flywheel .25 Complete <->
  main roller:1; Custom:1 Spur Gears <-> main roller:2 (the one custom constraint).
- Loops: possibly Spur Gears - holder real 2 - main roller - Flywheel (inferred from the couplings; OPEN
  QUESTION for the student).
- Not a joint: Spur Gear1 inside Spur Gears (saw 3T+3R, unconstrained inner part).

- **Results** (against the unconfirmed draft; export 5 s, 19 pieces, 41 constraints):
  - Found (hinge about Z): main roller 1, main roller 2, Flywheel .25 Complete, and Spur Gears (the draft's open
    question: it turns, coupled by Rotation:2). Right kind, other parent: Flywheel Hub 1 on Flywheel .25 Complete,
    other wheels 1 and 2 on main roller 2's body.
  - Couplings: Rotation:1, 2 and 3 found (Flywheel Hub 1 to Flywheel .25 Complete -1.0, Spur Gears to main roller 2
    -0.125, Flywheel .25 Complete to main roller 1 -2.167); Custom:1 is a "couldn't read" note, as expected.
  - Loop: main roller 1 and Flywheel .25 Complete, pinned on their common axis.
  - Differs from the draft: holder real 2 turns with main roller 2, and "i have no idea what to call this" and
    another spacer turn with Spur Gears (the draft says fixed, from Inventor's DOF; holder real 2 is the other end of
    Rotation:2, so it is meant to turn). KRAKEN X60 1 is "moves loosely": it is held by one axis mate (Inventor says
    0 DOF). The Hex Bearings turn with their shafts. A checklist note flags the parts where Inventor's DOF disagrees.
  - Hardware wrongly jointed: none. Extra: none.

## Chassis 2026/Intake/Assembly1.iam

Empty (0 occurrences). Nothing is expected to move.

- **Results**: export 1 s, 0 pieces; no bodies, no joints, one "nothing is constrained" note. Matches.
