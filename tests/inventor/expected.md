# Expected motion in the team's mechanisms

Status: UNCONFIRMED DRAFT — to be checked by the user or a student

Drafted from `tools/inventor_dof_survey.py` (Inventor 2027, `GetDegreesOfFreedom` plus the constraint list).
Paths are relative to the Chassis Flash Drive folder. A line marked `(inferred)` was worked out from the
degrees of freedom and constraint pairs, not seen by dragging in Inventor; nothing was dragged.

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

## Chassis 2026/Intake/Assembly1.iam

Empty (0 occurrences). Nothing is expected to move.
