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

- Bodies: Rack; Rack and intake Outside Plate; Rack and intake (the housing); Spur Gears (sub-assembly with Spur Gear1).
- Joint: Rack and intake -> Spur Gears, hinge about Z (inferred: the gears are free, 3+3 DOF, so the
  intended joint is not yet constraining them).
- Joint: Rack and intake -> Rack, slide in the X-Y plane along the rack's teeth (inferred; the survey shows
  Rack with 2 translations and 1 rotation about Z, which is looser than a rack should be).
- Rack and intake Outside Plate: fixed to Rack and intake (inferred: it shows the same 2T+1R as the Rack, but
  its Flush/Mate pairs are with both).
- Coupling: Spur Gears rotation <-> Rack translation (rack and pinion) (inferred; no constraint states it).
- Loops: none.
- Not a joint: none.

## Chassis 2026/Launcher/Fully Assembled Firing Mechanism.iam

Grounded: Side Plate Modified 2.

- Bodies and hinges, all about X relative to Side Plate Modified 2 (saw 1 rotation DOF about X each):
  - Roller Shaft 1, with Launcher GearPulley 2, HiGrip Wheels, and Kitbot Roller Shaft 3 via Flush:12
    (inferred which wheels sit on which shaft).
  - Roller Shaft 2, with Transition Pulley (Flush:10, Flush:13, Mate:42).
  - Roller Shaft 3 and 4 (Flush:11/12 tie them to 2 and 1).
  - Launcher GearPulley 1, KRAKEN X60 (1 and 2, the motor shaft side), WCP-0899, WCP-1439 Rev2,
    WCP-1444 Rev1 part 2, am-3583 Generic RSL, Brace Shaft 1 and 2.
- Joint: Side Plate Modified 2 -> Side Plate Modified 1, slide along X, 1 translation DOF (seen; it may be
  an unfinished constraint rather than a designed width adjustment (inferred)).
- Couplings (inferred from the Mate/Flush pairs between rotating parts): KRAKEN X60:2 -> Launcher GearPulley:1;
  Launcher GearPulley:2 -> Roller Shaft:1; Roller Shaft:2 -> Transition Pulley; WCP-1444 -> Roller Shaft:2.
  Whether any of these is a belt or gear mesh is not stated by the CAD.
- Loops: the shafts form one connected rotating chain (all rotate about the same X axis).
- Unconstrained, so not a joint: HiGrip Wheels 1-4, Intake Flaps 1-8 and WCP-1534 1 and 2 (each 1T+1R along its
  own axis, looser than a hinge), WCP-1538 (2T+1R), Ball (3T+3R, free object), Brace Shaft 3 (1T along X).
- Fixed (0 DOF, hardware or structure): REV-11-3174, Thin Hood Rails 1 and 2, Brace Shaft 4.

## Chassis 2026/Flywheel Goodness/Flywheel Assembly Plastic.iam

Grounded: Flywheel .25.

- Joint: Flywheel .25 -> VersaHub:1, hinge about Z (seen: 1 rotation DOF about Z; presumed the spinning hub).
- Bodies carried by that hinge: the 6 screws 1-6 (also 1 rotation DOF about Z each, so they only look like
  hinges (inferred); they are hardware).
- Not attached (3T+3R, a separate rigid cluster, not in the ground tree): VersaHub:2, Flywheel Hub:2,
  Flywheel Hub Nut Plate:1, 10-32 nylock nuts 1-6. Expected to be fixed to the spinning hub (inferred).
- Not a joint: 10-32 Screws 1-12 and nylock nuts 7-12 (each 1 rotation DOF about Z, screws in holes).
- Couplings, loops: none.

## Weenie Rollers/Weenie Roller Reux.iam

Grounded: Hopper Weenie Roller Wall:1; Wall:2 is fixed to it (0 DOF).

- Six rollers, each a hinge from Hopper Weenie Roller Wall:1 about X (1 rotation DOF seen on each bearing
  and bar; grouping by the Mate/Flush pairs):
  - A: Steel Hex Bar:3, Hex Bearing 2 and 14, Tiny Pulleys 4 and 6.
  - B: Steel Hex Bar:8, Hex Bearing 4 and 16, Tiny Pulleys 1 and 3.
  - C: Steel Hex Bar:6, Hex Bearing 6 and 19, Tiny Pulleys 2 and 7.
  - D: Steel Hex Bar:10, Hex Bearing 8 and 20, Tiny Pulley 8.
  - E: Steel Hex Bar Longer:1, Hex Bearing 11 and 12, Tiny Pulley 5, WCP-0703, am-5140 45T gear:1.
  - F: Steel Hex Bar Short:1, Hex Bearing 21 and 22, am-5140 45T gear:2, WCP-0940.
- Couplings (inferred): am-5140 gear:1 <-> gear:2 (gears on E and F); the Tiny Pulleys on A-E look like a
  belt or timing group, not stated by the CAD.
- Loops: none.
- Not a joint: Quarter-20 washers 2-13 and Quarter-20 0.5-long bolts 2-13 (each 1 rotation DOF, hardware
  turning with their roller); the 1 x 2 Motor Mount (0 DOF, fixed).

## The Entire Shooter ( Newest )/correct google drive send.iam

Grounded: FRAME THINGY.

- Joints (hinges about Z, relative to FRAME THINGY): main roller:1, main roller:2, Flywheel .25 Complete
  with Flywheel Hub:1, other wheel:1 and :2, spacer:1 and :2 (seen 1 rotation DOF about Z each).
  Hex Bearings 1, 3, 6, 8, 9 also have 2T+1R, looser than a bearing should be (inferred: the bearings
  are meant to stay put and the shafts turn in them).
- Fixed (0 DOF, seen): Spur Gears (the sub-assembly), holder real 2, "i have no idea what to call this",
  another spacer, KRAKEN X60:1. Spur Gears is expected to spin with its hinge (inferred), but it shows
  0 DOF because a Rotation constraint pins it.
- Couplings (seen as constraint types): Rotation:1 Flywheel Hub:1 <-> Flywheel .25 Complete;
  Rotation:2 Spur Gears <-> holder real 2; Rotation:3 Flywheel .25 Complete <-> main roller:1;
  Custom:1 Spur Gears <-> main roller:2 (the one custom constraint).
- Loops: Spur Gears -> holder real 2 -> main roller -> Flywheel (inferred from the Rotation constraints).
- Not a joint: Spur Gear1 inside Spur Gears (3T+3R, unconstrained inner part).

## Chassis 2026/Intake/Assembly1.iam

Empty (0 occurrences). Nothing is expected to move.
