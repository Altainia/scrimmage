"""Makes the CAD robot fixtures in tests/data/cad: robot2026_drivetrain.step and robot2026_intake.step, the two CAD
files tests/test_cad_robot_e2e.py imports and drives as one robot. Outputs are committed; only re-run this to change
them:

    freecad.cmd tests/make_cad_robot.py

The FreeCAD snap can't write outside $HOME's non-hidden folders, so this writes under
~/snap/freecad/common/cadfix/ and copies into tests/data/cad/ (run from the repo root). Sizes are millimeters.

Both are drawn in robot coordinates: x forward, y left, z up, the floor under the frame's center at 0.

- The drivetrain (top assembly Drivetrain) is a whole robot: a 27 x 27 in frame of 2 x 1 in tube (686 mm, a 108 in
  perimeter) 75 mm off the carpet, a 400 mm wide, 300 mm deep notch in the front of the frame, four 6 in wheels
  (sub-assemblies wheel_<side>_<end>, each a tread and its axle), a belly pan, and bumpers (sub-assembly bumpers)
  85 mm thick and 127 mm tall, their bottom 70 mm up, with a 400 mm gap in front of the notch.
- The intake (top assembly Intake) is a mechanism for that notch: a frame (two side plates, a tray 30 to 40 mm up, a
  round lip in front of the tray, a back plate and a lid over the tray) and a 60 mm roller (sub-assembly roller: its tube and axle) across the bumper gap,
  its underside 140 mm up: it pulls a 150 mm FUEL in under it and up over the lip onto the tray
  (examples/blocks/intake's geometry).
"""
import math
import os
import shutil

import FreeCAD as App
import Import
import Part

OUT = os.path.expanduser("~/snap/freecad/common/cadfix")
DEST = os.path.join(os.getcwd(), "tests", "data", "cad")
os.makedirs(OUT, exist_ok=True)
V = App.Vector

HALF = 343.0                       # half the frame
TUBE_W, TUBE_H, TUBE_Z = 25.4, 50.8, 75.0
WHEEL_R, WHEEL_W, WHEEL_X, WHEEL_Y = 76.2, 38.1, 240.0, 285.0
BUMPER_T, BUMPER_H, BUMPER_Z = 85.0, 127.0, 70.0
GAP, NOTCH = 400.0, 300.0
ROLLER_X, ROLLER_Z, ROLLER_R = 395.0, 170.0, 30.0
LIP_X = ROLLER_X - 130.0
TRAY_BACK = HALF - NOTCH + 10.0


def new(name):
    doc = App.newDocument(name)
    top = doc.addObject("App::Part", name)
    top.Label = name
    return doc, top


def group(doc, parent, name):
    a = doc.addObject("App::Part", name)
    a.Label = name
    parent.addObject(a)
    return a


def solid(doc, parent, name, shape):
    o = doc.addObject("Part::Feature", name)
    o.Shape = shape
    o.Label = name
    parent.addObject(o)
    return o


def box(doc, parent, name, x0, x1, y0, y1, z0, z1):
    return solid(doc, parent, name, Part.makeBox(x1 - x0, y1 - y0, z1 - z0, V(x0, y0, z0)))


def cyl_y(doc, parent, name, r, y0, y1, x, z):
    """A cylinder along y from y0 to y1, its axis at (x, z)."""
    return solid(doc, parent, name, Part.makeCylinder(r, y1 - y0, V(x, y0, z), V(0, 1, 0)))


def export(doc, top, name):
    doc.recompute()
    path = os.path.join(OUT, name)
    Import.export([top], path)
    shutil.copy(path, os.path.join(DEST, name))
    App.closeDocument(doc.Name)


def drivetrain():
    doc, top = new("Drivetrain")
    fr = group(doc, top, "frame")
    z0, z1 = TUBE_Z, TUBE_Z + TUBE_H
    inner, g, back_x = HALF - TUBE_W, GAP / 2, HALF - NOTCH
    box(doc, fr, "rail_left", -HALF, HALF, inner, HALF, z0, z1)
    box(doc, fr, "rail_right", -HALF, HALF, -HALF, -inner, z0, z1)
    box(doc, fr, "rail_back", -HALF, -inner, -inner, inner, z0, z1)
    box(doc, fr, "rail_front_left", inner, HALF, g + TUBE_W, inner, z0, z1)
    box(doc, fr, "rail_front_right", inner, HALF, -inner, -g - TUBE_W, z0, z1)
    box(doc, fr, "notch_left", back_x, HALF, g, g + TUBE_W, z0, z1)
    box(doc, fr, "notch_right", back_x, HALF, -g - TUBE_W, -g, z0, z1)
    box(doc, fr, "notch_back", back_x - TUBE_W, back_x, -g - TUBE_W, g + TUBE_W, z0, z1)
    box(doc, fr, "belly_pan", -inner, back_x - TUBE_W, -inner, inner, z0, z0 + 4.0)
    for name, x, y in (("wheel_left_front", WHEEL_X, WHEEL_Y), ("wheel_left_back", -WHEEL_X, WHEEL_Y),
                       ("wheel_right_front", WHEEL_X, -WHEEL_Y), ("wheel_right_back", -WHEEL_X, -WHEEL_Y)):
        w = group(doc, top, name)
        cyl_y(doc, w, f"{name}_tread", WHEEL_R, y - WHEEL_W / 2, y + WHEEL_W / 2, x, WHEEL_R)
        y_rail = math.copysign(inner, y)
        cyl_y(doc, w, f"{name}_axle", 6.35, min(y, y_rail), max(y, y_rail), x, WHEEL_R)
    bu = group(doc, top, "bumpers")
    b0, b1, out = BUMPER_Z, BUMPER_Z + BUMPER_H, HALF + BUMPER_T
    box(doc, bu, "bumper_back", -out, -HALF, -out, out, b0, b1)
    box(doc, bu, "bumper_left", -HALF, HALF, HALF, out, b0, b1)
    box(doc, bu, "bumper_right", -HALF, HALF, -out, -HALF, b0, b1)
    box(doc, bu, "bumper_front_left", HALF, out, g, out, b0, b1)
    box(doc, bu, "bumper_front_right", HALF, out, -out, -g, b0, b1)
    export(doc, top, "robot2026_drivetrain.step")


def intake():
    doc, top = new("Intake")
    fr = group(doc, top, "intake_frame")
    for side, s in (("left", 1), ("right", -1)):
        y = sorted((s * 185.0, s * 191.0))
        box(doc, fr, f"side_plate_{side}", TRAY_BACK, ROLLER_X + 20.0, y[0], y[1], 40.0, ROLLER_Z + 40.0)
    box(doc, fr, "tray", TRAY_BACK, LIP_X, -184.0, 184.0, 30.0, 40.0)
    cyl_y(doc, fr, "lip", 10.0, -184.0, 184.0, LIP_X, 50.0)
    # the tray's back plate: a ball the roller throws in stops here, not under the frame's notch tube
    box(doc, fr, "back_stop", TRAY_BACK, TRAY_BACK + 6.0, -184.0, 184.0, 40.0, 200.0)
    # a lid over the tray, from the back plate to the lip: the roller throws a ball in fast, and the lid keeps it
    # from going up and over the back (examples/blocks/intake's bin has one)
    box(doc, fr, "lid", TRAY_BACK, LIP_X, -184.0, 184.0, 214.0, 220.0)
    ro = group(doc, top, "roller")
    cyl_y(doc, ro, "roller_tube", ROLLER_R, -180.0, 180.0, ROLLER_X, ROLLER_Z)
    cyl_y(doc, ro, "roller_axle", 6.35, -191.0, 191.0, ROLLER_X, ROLLER_Z)
    export(doc, top, "robot2026_intake.step")


drivetrain()
intake()
