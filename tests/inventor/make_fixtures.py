"""Build the Inventor fixture assemblies through the running Inventor's API (pywin32).

`make(app, name, folder) -> Path` builds fixture `name` as `folder/<name>/<name>.iam` (its parts beside it) and
closes every document it made; `make_all(app, folder)` builds them all. Run as a script to build them into a folder
and print each occurrence's degrees of freedom as Inventor sees them:

    python tests/inventor/make_fixtures.py OUT_DIR [NAME...]

Inventor's API is in cm and radians. Every part is an extrusion of sketched profiles, placed at (or near) where its
constraints put it, so the solver has little to move and picks the intended solution. Documents are created
invisible; documents the user has open are never touched.
"""
import math
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from inventor_helpers import _c, _cast  # noqa: E402

AXES = {   # extrusion axis -> (in-plane x, in-plane y), whose cross product is the axis
    "x": ((0, 1, 0), (0, 0, 1)),
    "y": ((0, 0, 1), (1, 0, 0)),
    "z": ((1, 0, 0), (0, 1, 0)),
}
TOL = 1e-6


def _pt(app, p):
    return app.TransientGeometry.CreatePoint(*p)


def _close(a, b, tol=TOL):
    return all(abs(x - y) < tol for x, y in zip(a, b))


def _xyz(p):
    return (p.X, p.Y, p.Z)


class Part:
    """A part document being built: extrusions of rectangles, polygons and circles along a world axis."""

    def __init__(self, app, path: Path, material: str | None = "Aluminum 6061"):
        c = _c()
        self.app, self.path = app, path
        tpl = app.FileManager.GetTemplateFile(c.kPartDocumentObject, c.kMetricSystemOfMeasure)
        self.doc = _cast(app.Documents.Add(c.kPartDocumentObject, tpl, False), "PartDocument")
        self.cd = self.doc.ComponentDefinition
        self.material = material

    def extrude(self, axis: str, lo: float, hi: float, loops, cut: bool = False):
        """Extrude closed `loops` from `axis`=lo to `axis`=hi. A loop is ("poly", [(u, v), ...]),
        ("rect", (u0, v0), (u1, v1)) or ("circle", (u, v), r), in the plane's (u, v) = AXES[axis]."""
        c, tg = _c(), self.app.TransientGeometry
        ux, vy = AXES[axis]
        n = tuple(ux[i - 2] * vy[i - 1] - ux[i - 1] * vy[i - 2] for i in range(3))   # (ux x vy) cyclic

        def world(u, v, w=lo):
            return tuple(u * ux[i] + v * vy[i] + w * n[i] for i in range(3))

        wp = self.cd.WorkPlanes.AddFixed(_pt(self.app, world(0, 0)), tg.CreateUnitVector(*ux), tg.CreateUnitVector(*vy))
        wp.Visible = False
        sk = self.cd.Sketches.Add(wp)

        def sk2(u, v):
            return sk.ModelToSketchSpace(_pt(self.app, world(u, v)))

        for loop in loops:
            kind = loop[0]
            if kind == "rect":
                (u0, v0), (u1, v1) = loop[1], loop[2]
                loop = ("poly", [(u0, v0), (u1, v0), (u1, v1), (u0, v1)])
                kind = "poly"
            if kind == "poly":
                pts = loop[1]
                first = prev = None
                for i, (u, v) in enumerate(pts):
                    nxt = pts[(i + 1) % len(pts)]
                    a = prev.EndSketchPoint if prev is not None else sk2(u, v)
                    b = first.StartSketchPoint if i == len(pts) - 1 else sk2(*nxt)
                    prev = sk.SketchLines.AddByTwoPoints(a, b)
                    if first is None:
                        first = prev
            elif kind == "circle":
                sk.SketchCircles.AddByCenterRadius(sk2(*loop[1]), loop[2])
            else:
                raise ValueError(kind)
        feats = self.cd.Features.ExtrudeFeatures
        op = c.kCutOperation if cut else c.kJoinOperation
        ext = feats.CreateExtrudeDefinition(sk.Profiles.AddForSolid(), op)
        ext.SetDistanceExtent(hi - lo, c.kPositiveExtentDirection)
        feats.Add(ext)
        return self

    def save(self, mass_kg: float | None = None):
        if self.material:
            set_material(self.app, self.doc, self.material)
        if mass_kg is not None:
            self.cd.MassProperties.Mass = mass_kg
        self.doc.SaveAs(str(self.path), False)
        return self.doc


def set_material(app, doc, name: str):
    try:
        local = doc.MaterialAssets.Item(name)
    except Exception:  # noqa: BLE001
        local = app.ActiveMaterialLibrary.MaterialAssets.Item(name).CopyTo(doc)
    doc.ActiveMaterial = local


class Asm:
    """An assembly document being built in `folder`; tracks every document it opened so `close` can close them."""

    def __init__(self, app, folder: Path, name: str):
        c = _c()
        self.app, self.folder, self.name = app, folder, name
        folder.mkdir(parents=True, exist_ok=True)
        tpl = app.FileManager.GetTemplateFile(c.kAssemblyDocumentObject, c.kMetricSystemOfMeasure)
        self.doc = _cast(app.Documents.Add(c.kAssemblyDocumentObject, tpl, False), "AssemblyDocument")
        self.cd = self.doc.ComponentDefinition
        self.made = []      # part / subassembly documents to close after the assembly

    @property
    def cons(self):
        return self.cd.Constraints

    def part(self, name: str, material: str | None = "Aluminum 6061") -> Part:
        p = Part(self.app, self.folder / f"{name}.ipt", material)
        self.made.append(p.doc)
        return p

    def add(self, path: Path, at=(0, 0, 0), rot_z: float = 0.0, matrix=None, grounded: bool = False):
        """Place `path` rotated `rot_z` radians about Z, then moved to `at` (or by `matrix`, a 4x4 row-major list)."""
        tg = self.app.TransientGeometry
        m = tg.CreateMatrix()
        if matrix is not None:
            m.PutMatrixData([float(x) for row in matrix for x in row])
        else:
            if rot_z:
                m.SetToRotation(rot_z, tg.CreateVector(0, 0, 1), tg.CreatePoint(0, 0, 0))
            m.SetTranslation(tg.CreateVector(*at))
        occ = self.cd.Occurrences.Add(str(path), m)
        if grounded:
            occ.Grounded = True
        return occ

    def save(self) -> Path:
        iam = self.folder / f"{self.name}.iam"
        self.doc.Update()
        self.doc.SaveAs(str(iam), False)
        return iam

    def close(self):
        self.doc.Close(True)
        for d in self.made:
            d.Close(True)


# ---- geometry of an occurrence: found by where it is in the PART's own coordinates (so wherever the solver has
# moved the occurrence), returned as the proxy in the assembly ----------------------------------------------------

def _native(proxy):
    """The part's own face or edge behind a proxy (its geometry is in the part's coordinates)."""
    kind = "FaceProxy" if proxy.Type == _c().kFaceProxyObject else "EdgeProxy"
    return _cast(proxy, kind).NativeObject


def _faces(occ):
    for body in occ.SurfaceBodies:
        yield from body.Faces


def _edges(occ):
    for body in occ.SurfaceBodies:
        yield from body.Edges


def plane(occ, normal, at, near=None):
    """The planar face with outward `normal` whose plane passes through `at` (nearest to `near` when several)."""
    c = _c()
    found = []
    for f in _faces(occ):
        if f.SurfaceType != c.kPlaneSurface:
            continue
        g = _cast(_native(f).Geometry, "Plane")
        n, p = _xyz(g.Normal), _xyz(g.RootPoint)
        if _native(f).IsParamReversed:      # the surface's normal is not always the face's outward one
            n = tuple(-x for x in n)
        if _close(n, normal) and abs(sum((p[i] - at[i]) * n[i] for i in range(3))) < TOL:
            found.append(f)
    return _pick(found, near, f"{occ.Name}: no plane {normal} through {at}")


def cylinder(occ, point, axis, radius, near=None):
    """The cylindrical face of `radius` whose axis is the line through `point` along `axis`."""
    c = _c()
    found = []
    for f in _faces(occ):
        if f.SurfaceType != c.kCylinderSurface:
            continue
        g = _cast(_native(f).Geometry, "Cylinder")
        a, b = _xyz(g.AxisVector), _xyz(g.BasePoint)
        if abs(g.Radius - radius) > TOL or not (_close(a, axis) or _close(a, tuple(-x for x in axis))):
            continue
        d = [b[i] - point[i] for i in range(3)]
        along = sum(d[i] * axis[i] for i in range(3))
        if all(abs(d[i] - along * axis[i]) < TOL for i in range(3)):
            found.append(f)
    return _pick(found, near, f"{occ.Name}: no cylinder r={radius} through {point} along {axis}")


def circle(occ, center, radius):
    """The circular edge of `radius` centered at `center`."""
    c = _c()
    for e in _edges(occ):
        if e.GeometryType != c.kCircleCurve:
            continue
        g = _cast(_native(e).Geometry, "Circle")
        if abs(g.Radius - radius) < TOL and _close(_xyz(g.Center), center):
            return e
    raise AssertionError(f"{occ.Name}: no circle r={radius} at {center}")


def line(occ, start, end):
    """The straight edge from `start` to `end` (either way round)."""
    c = _c()
    for e in _edges(occ):
        if e.GeometryType != c.kLineSegmentCurve:
            continue
        a, b = _xyz(_native(e).StartVertex.Point), _xyz(_native(e).StopVertex.Point)
        if (_close(a, start) and _close(b, end)) or (_close(a, end) and _close(b, start)):
            return e
    raise AssertionError(f"{occ.Name}: no edge {start}-{end}")


def work_plane(occ, i: int):
    """Origin work plane `i` of the occurrence (1 YZ, 2 XZ, 3 XY) as a proxy in the assembly."""
    c = _c()
    kind = "AssemblyComponentDefinition" if occ.DefinitionDocumentType == c.kAssemblyDocumentObject \
        else "PartComponentDefinition"
    return occ.CreateGeometryProxy(_cast(occ.Definition, kind).WorkPlanes.Item(i))


def _pick(found, near, why):
    if not found:
        raise AssertionError(why)
    if near is None or len(found) == 1:
        return found[0]
    return min(found, key=lambda f: sum((a - b) ** 2 for a, b in zip(_xyz(_native(f).PointOnFace), near)))


def axis_mate(cons, a, b):
    """Mate the axes of two cylindrical faces (removes 4 freedoms)."""
    c = _c()
    return cons.AddMateConstraint(a, b, 0, c.kInferredLine, c.kInferredLine)


# ---- the fixtures ----------------------------------------------------------------------------------------------

def _plate_with_holes(a: Asm, name, u0, v0, u1, v1, holes, z0=0.0, z1=1.0, material="Aluminum 6061"):
    return a.part(name, material).extrude(
        "z", z0, z1, [("rect", (u0, v0), (u1, v1))] + [("circle", h, r) for h, r in holes]).save()


def _disc(a: Asm, name, r, bore, z0=0.0, z1=1.0, material="Aluminum 6061", mass_kg=None):
    return a.part(name, material).extrude("z", z0, z1, [("circle", (0, 0), r), ("circle", (0, 0), bore)]) \
        .save(mass_kg)


def arm(a: Asm):
    """Base (grounded) with a pivot bore; an arm whose bore is inserted on it: the arm turns about +Z at the
    origin."""
    _plate_with_holes(a, "Base", -3, -3, 3, 3, [((0, 0), 0.5)], 0, 2)
    _plate_with_holes(a, "Arm", -1, -1, 1, 12, [((0, 0), 0.5)])
    base = a.add(a.folder / "Base.ipt", grounded=True)
    arm_ = a.add(a.folder / "Arm.ipt", at=(0, 0, 2))
    a.cons.AddInsertConstraint(circle(arm_, (0, 0, 0), 0.5), circle(base, (0, 0, 2), 0.5), True, 0)


def flywheel(a: Asm):
    """A U-shaped frame (grounded) whose two legs carry coaxial bores on the Z axis; a shaft in both bores (axis
    mates) and flush with the outer face of the first leg; spacer, wheel, spacer stacked on the shaft between the
    legs (inserts), the wheel clocked to the shaft (flush origin planes); an unclocked pulley inserted on the second
    leg's outer face (it spins freely about the shaft). The pulley's mass is overridden."""
    f = a.part("Frame")
    f.extrude("y", -3, 3, [("poly", [(0, -4), (0, 3), (1, 3), (1, -3), (9, -3), (9, 3), (10, 3), (10, -4)])])
    f.extrude("z", -1, 11, [("circle", (0, 0), 0.6)], cut=True).save()
    a.part("Shaft", "Steel").extrude("z", 0, 12, [("circle", (0, 0), 0.6)]).save()
    _disc(a, "Spacer", 1.2, 0.6, 0, 1, material=None)
    _disc(a, "Wheel", 2.5, 0.6, 0, 6, material="ABS Plastic")
    _disc(a, "Pulley", 1.5, 0.6, 0, 1.5, material=None, mass_kg=0.1)
    frame = a.add(a.folder / "Frame.ipt", grounded=True)
    shaft = a.add(a.folder / "Shaft.ipt")
    s1 = a.add(a.folder / "Spacer.ipt", at=(0, 0, 1))
    wheel = a.add(a.folder / "Wheel.ipt", at=(0, 0, 2))
    s2 = a.add(a.folder / "Spacer.ipt", at=(0, 0, 8))
    pulley = a.add(a.folder / "Pulley.ipt", at=(0, 0, 10))
    z = (0, 0, 1)
    shaft_face = cylinder(shaft, (0, 0, 0), z, 0.6)
    axis_mate(a.cons, shaft_face, cylinder(frame, (0, 0, 0), z, 0.6, near=(0, 0.6, 0.5)))
    axis_mate(a.cons, shaft_face, cylinder(frame, (0, 0, 0), z, 0.6, near=(0, 0.6, 9.5)))
    a.cons.AddFlushConstraint(plane(shaft, (0, 0, -1), (0, 0, 0)), plane(frame, (0, 0, -1), (0, 0, 0)), 0)
    a.cons.AddInsertConstraint(circle(s1, (0, 0, 0), 0.6), circle(frame, (0, 0, 1), 0.6), True, 0)
    a.cons.AddInsertConstraint(circle(wheel, (0, 0, 0), 0.6), circle(s1, (0, 0, 1), 0.6), True, 0)
    a.cons.AddInsertConstraint(circle(s2, (0, 0, 0), 0.6), circle(wheel, (0, 0, 6), 0.6), True, 0)
    a.cons.AddFlushConstraint(work_plane(wheel, 1), work_plane(shaft, 1), 0)
    a.cons.AddInsertConstraint(circle(pulley, (0, 0, 0), 0.6), circle(frame, (0, 0, 10), 0.6), True, 0)


def slide2(a: Asm):
    """A two-stage slide along X: base (grounded) with a lip; stage 1 on the base and stage 2 on stage 1, each held
    by two mates on flat faces (its bottom on the stage below, its side against that stage's lip)."""
    a.part("Rail").extrude("x", 0, 30, [("poly", [(0, 0), (6, 0), (6, 1), (1, 1), (1, 3), (0, 3)])]).save()
    a.part("Stage1").extrude("x", 0, 25, [("poly", [(1, 1), (5, 1), (5, 2), (2, 2), (2, 4), (1, 4)])]).save()
    a.part("Stage2").extrude("x", 0, 20, [("rect", (2, 2), (5, 3))]).save()
    rail = a.add(a.folder / "Rail.ipt", grounded=True)
    st1 = a.add(a.folder / "Stage1.ipt", at=(2, 0, 0))
    st2 = a.add(a.folder / "Stage2.ipt", at=(5, 0, 0))
    a.cons.AddMateConstraint(plane(st1, (0, 0, -1), (0, 0, 1)), plane(rail, (0, 0, 1), (0, 0, 1)), 0)
    a.cons.AddMateConstraint(plane(st1, (0, -1, 0), (0, 1, 0)), plane(rail, (0, 1, 0), (0, 1, 0)), 0)
    a.cons.AddMateConstraint(plane(st2, (0, 0, -1), (0, 0, 2)), plane(st1, (0, 0, 1), (0, 0, 2)), 0)
    a.cons.AddMateConstraint(plane(st2, (0, -1, 0), (0, 2, 0)), plane(st1, (0, 1, 0), (0, 2, 0)), 0)


def _link(a: Asm, name, length):
    """A flat bar along +X from a bore at the origin to a bore at (length, 0), 1 cm thick."""
    return _plate_with_holes(a, name, -0.6, -0.6, length + 0.6, 0.6, [((0, 0), 0.3), ((length, 0), 0.3)])


def fourbar(a: Asm):
    """A planar crank-rocker: ground link A(0,0)-D(10,0) (grounded), crank A-B(0,4), coupler B-C(10,6), rocker
    D-C, pins along Z. Inserts at A, B and D; the loop closes at C with an axis mate."""
    B, C, D = (0, 4), (10, 6), (10, 0)
    coupler_len = math.hypot(C[0] - B[0], C[1] - B[1])
    _link(a, "Ground", 10)
    _link(a, "Crank", 4)
    _link(a, "Coupler", coupler_len)
    _link(a, "Rocker", 6)
    ground = a.add(a.folder / "Ground.ipt", grounded=True)
    crank = a.add(a.folder / "Crank.ipt", at=(0, 0, 1), rot_z=math.pi / 2)
    coupler = a.add(a.folder / "Coupler.ipt", at=(*B, 2), rot_z=math.atan2(C[1] - B[1], C[0] - B[0]))
    rocker = a.add(a.folder / "Rocker.ipt", at=(*D, 1), rot_z=math.pi / 2)
    a.cons.AddInsertConstraint(circle(crank, (0, 0, 0), 0.3), circle(ground, (0, 0, 1), 0.3), True, 0)
    a.cons.AddInsertConstraint(circle(coupler, (0, 0, 0), 0.3), circle(crank, (4, 0, 1), 0.3), True, 0)
    a.cons.AddInsertConstraint(circle(rocker, (0, 0, 0), 0.3), circle(ground, (*D, 1), 0.3), True, 0)
    z = (0, 0, 1)
    axis_mate(a.cons, cylinder(coupler, (coupler_len, 0, 0), z, 0.3), cylinder(rocker, (6, 0, 0), z, 0.3))


def _gear_pair(a: Asm, plate_at=(0, 0, 0)):
    """Plate with two bores; Gear (r 4) at the origin and Pinion (r 2) at (6, 0) inserted on them, coupled by a
    Rotate-Rotate constraint, ratio 2 (the pinion turns twice per gear turn), opposite senses. Returns the plate."""
    _plate_with_holes(a, "Plate", -5, -5, 9, 5, [((0, 0), 0.4), ((6, 0), 0.4)])
    _disc(a, "Gear", 4, 0.4)
    _disc(a, "Pinion", 2, 0.4, material="Steel")
    plate = a.add(a.folder / "Plate.ipt", grounded=True)
    gear = a.add(a.folder / "Gear.ipt", at=(0, 0, 1))
    pinion = a.add(a.folder / "Pinion.ipt", at=(6, 0, 1))
    a.cons.AddInsertConstraint(circle(gear, (0, 0, 0), 0.4), circle(plate, (0, 0, 1), 0.4), True, 0)
    a.cons.AddInsertConstraint(circle(pinion, (0, 0, 0), 0.4), circle(plate, (6, 0, 1), 0.4), True, 0)
    z = (0, 0, 1)
    a.cons.AddRotateRotateConstraint(cylinder(gear, (0, 0, 0), z, 4), cylinder(pinion, (0, 0, 0), z, 2), 2.0, False)
    return plate


def gears(a: Asm):
    _gear_pair(a)


def belt(a: Asm):
    """Plate with two bores 12 apart; a big pulley (r 3) and a small one (r 2) inserted on them, coupled by a
    Rotate-Rotate constraint, ratio 1.5, same sense (a belt)."""
    _plate_with_holes(a, "Plate", -4, -4, 16, 4, [((0, 0), 0.4), ((12, 0), 0.4)])
    _disc(a, "BigPulley", 3, 0.4)
    _disc(a, "SmallPulley", 2, 0.4)
    plate = a.add(a.folder / "Plate.ipt", grounded=True)
    big = a.add(a.folder / "BigPulley.ipt", at=(0, 0, 1))
    small = a.add(a.folder / "SmallPulley.ipt", at=(12, 0, 1))
    a.cons.AddInsertConstraint(circle(big, (0, 0, 0), 0.4), circle(plate, (0, 0, 1), 0.4), True, 0)
    a.cons.AddInsertConstraint(circle(small, (0, 0, 0), 0.4), circle(plate, (12, 0, 1), 0.4), True, 0)
    z = (0, 0, 1)
    a.cons.AddRotateRotateConstraint(cylinder(big, (0, 0, 0), z, 3), cylinder(small, (0, 0, 0), z, 2), 1.5, True)


PINION_R = 2.0


def rackpinion(a: Asm):
    """Base (grounded) with a bore and a guide lip; a pinion (pitch radius 2) inserted on the bore; a rack held by
    two mates (bottom on the base, back against the lip) so it slides along X, tangent to the pinion; a
    Rotate-Translate constraint, one pitch circumference (4 pi cm) per turn, in the meshing sense (probed by
    driving the pinion: +30 degrees about +Z moves the rack 1.047 cm along -X, as teeth at +Y would)."""
    b = a.part("Base")
    b.extrude("z", 0, 1, [("rect", (-10, -4), (10, 6)), ("circle", (0, 0), 0.4)])
    b.extrude("x", -10, 10, [("rect", (3.5, 1), (4.5, 3))]).save()
    _disc(a, "Pinion", PINION_R, 0.4, material="Steel")
    a.part("Rack", "Steel").extrude("z", 1, 2, [("rect", (-8, 2), (8, 3.5))]).save()
    base = a.add(a.folder / "Base.ipt", grounded=True)
    pinion = a.add(a.folder / "Pinion.ipt", at=(0, 0, 1))
    rack = a.add(a.folder / "Rack.ipt", at=(1, 0, 0))
    a.cons.AddInsertConstraint(circle(pinion, (0, 0, 0), 0.4), circle(base, (0, 0, 1), 0.4), True, 0)
    a.cons.AddMateConstraint(plane(rack, (0, 0, -1), (0, 0, 1)), plane(base, (0, 0, 1), (0, 0, 1), near=(0, 0, 1)), 0)
    a.cons.AddMateConstraint(plane(rack, (0, 1, 0), (0, 3.5, 0)), plane(base, (0, -1, 0), (0, 3.5, 0)), 0)
    a.cons.AddRotateTranslateConstraint(cylinder(pinion, (0, 0, 0), (0, 0, 1), PINION_R),
                                        plane(rack, (1, 0, 0), (8, 0, 0)), 2 * math.pi * PINION_R, False)


def loose(a: Asm):
    """Base (grounded) with a bore; a pin in it by one axis mate only: it can slide along and turn about Z."""
    _plate_with_holes(a, "Base", -3, -3, 3, 3, [((0, 0), 0.5)], 0, 2)
    a.part("Pin", "Steel").extrude("z", -1, 4, [("circle", (0, 0), 0.5)]).save()
    base = a.add(a.folder / "Base.ipt", grounded=True)
    pin = a.add(a.folder / "Pin.ipt")
    z = (0, 0, 1)
    axis_mate(a.cons, cylinder(pin, (0, 0, 0), z, 0.5), cylinder(base, (0, 0, 0), z, 0.5))


def jointed(a: Asm):
    """Base (grounded); an arm on an Inventor Rotational joint at the base's bore (axis Z); a carriage on an
    Inventor Slider joint sliding along the base's -Y top edge (axis X)."""
    c = _c()
    _plate_with_holes(a, "Base", -2, -3, 20, 3, [((0, 0), 0.5)])
    _plate_with_holes(a, "Arm", -1, -1, 1, 10, [((0, 0), 0.5)])
    a.part("Carriage").extrude("z", 0, 1.5, [("rect", (0, 0), (4, 4))]).save()
    base = a.add(a.folder / "Base.ipt", grounded=True)
    arm_ = a.add(a.folder / "Arm.ipt", at=(0, 0, 1))
    car = a.add(a.folder / "Carriage.ipt", at=(7, -3, 1))
    joints = a.cd.Joints
    gi = a.cd.CreateGeometryIntent
    d = joints.CreateAssemblyJointDefinition(c.kRotationalJointType, gi(circle(arm_, (0, 0, 0), 0.5)),
                                             gi(circle(base, (0, 0, 1), 0.5)))
    joints.Add(d)
    # Slider: each origin on a planar face (the carriage's bottom, the base's top) at the middle of the face's -Y
    # edge. Probed: Inventor then slides along those edges (X); FlipOriginDirection keeps the carriage on top of the
    # base instead of turned over into it. (An origin on the bare edges slides along Z instead.)
    d = joints.CreateAssemblyJointDefinition(
        c.kSlideJointType,
        gi(plane(car, (0, 0, -1), (0, 0, 0)), gi(line(car, (0, 0, 0), (4, 0, 0)), c.kMidPointIntent)),
        gi(plane(base, (0, 0, 1), (0, 0, 1)), gi(line(base, (-2, -3, 1), (20, -3, 1)), c.kMidPointIntent)))
    d.FlipOriginDirection = True
    joints.Add(d)


def rigidsub(a: Asm):
    """Base (grounded) and a GearBox subassembly (not flexible) holding the gear pair with its Rotate-Rotate,
    fixed to the base by three flush origin planes."""
    sub = Asm(a.app, a.folder, "GearBox")
    try:
        _gear_pair(sub)
        sub_iam = sub.save()
    finally:
        sub.close()
    _plate_with_holes(a, "Base", -6, -6, 10, 6, [], -2, 0)
    base = a.add(a.folder / "Base.ipt", grounded=True)
    box = a.add(sub_iam)
    for i in (1, 2, 3):
        a.cons.AddFlushConstraint(work_plane(box, i), work_plane(base, i), 0)


def unconstrained(a: Asm):
    """Three parts, one grounded, no constraints."""
    _plate_with_holes(a, "Base", 0, 0, 10, 10, [])
    _plate_with_holes(a, "Box", 0, 0, 3, 3, [], 0, 3, material="ABS Plastic")
    a.part("Rod", "Steel").extrude("x", 0, 8, [("circle", (0, 0), 0.5)]).save()
    a.add(a.folder / "Base.ipt", grounded=True)
    a.add(a.folder / "Box.ipt", at=(2, 2, 4))
    a.add(a.folder / "Rod.ipt", at=(1, 8, 6))


def _bracket(a: Asm, name):
    """An L bracket: foot x 0..4, z 0..0.5; upright x 0..0.5, z 0..5; y 0..3. Bores off its symmetry plane
    (foot at y 1, upright at y 2) make it chiral, so a mirror image is not a rotated copy."""
    p = a.part(name)
    p.extrude("y", 0, 3, [("poly", [(0, 0), (0, 4), (0.5, 4), (0.5, 0.5), (5, 0.5), (5, 0)])])
    p.extrude("z", -1, 1, [("circle", (2.5, 1), 0.3)], cut=True)
    p.extrude("x", -1, 1, [("circle", (2, 3), 0.3)], cut=True)
    return p.save()


def mirrored(a: Asm):
    """Base plate (grounded); a bracket at its -X end and, at its +X end, a second occurrence of the same
    Bracket.ipt placed with a mirroring transform (x -> -x, determinant -1; Inventor accepts it and keeps it after
    solving). Each is held by a mate (foot on the plate) and two flushes."""
    _plate_with_holes(a, "Base", -10, -4, 10, 4, [])
    _bracket(a, "Bracket")
    base = a.add(a.folder / "Base.ipt", grounded=True)
    left = a.add(a.folder / "Bracket.ipt", at=(-10, -4, 1))
    right = a.add(a.folder / "Bracket.ipt", matrix=[[-1, 0, 0, 10], [0, 1, 0, -4], [0, 0, 1, 1], [0, 0, 0, 1]])
    for occ, x, n in ((left, -10, -1), (right, 10, 1)):     # the bracket's back (its -X face) on the plate's end
        a.cons.AddMateConstraint(plane(occ, (0, 0, -1), (0, 0, 0)), plane(base, (0, 0, 1), (0, 0, 1)), 0)
        a.cons.AddFlushConstraint(plane(occ, (-1, 0, 0), (0, 0, 0)), plane(base, (n, 0, 0), (x, 0, 0)), 0)
        a.cons.AddFlushConstraint(plane(occ, (0, -1, 0), (0, 0, 0)), plane(base, (0, -1, 0), (0, -4, 0)), 0)


def carriage(a: Asm):
    """Base (grounded) with a bore; a carriage plate with a bore above it, held by two flushes on its side faces so
    it slides along Z; a hub (an arm, not symmetric) inserted on the base's bore and a lever (another arm) inserted
    on the hub, so the lever turns about Z on the hub; the lever's bore is also axis-mated to the carriage's. The
    carriage's constraints come first, so the carriage is the first body the lever is constrained to."""
    _plate_with_holes(a, "Base", -3, -3, 3, 3, [((0, 0), 0.5)])
    _plate_with_holes(a, "Carriage", -3, -3, 3, 3, [((0, 0), 0.5)])
    _plate_with_holes(a, "Hub", -1, -1, 1, 8, [((0, 0), 0.5)])
    _plate_with_holes(a, "Lever", -1, -1, 1, 6, [((0, 0), 0.5)])
    base = a.add(a.folder / "Base.ipt", grounded=True)
    car = a.add(a.folder / "Carriage.ipt", at=(0, 0, 5))
    hub = a.add(a.folder / "Hub.ipt", at=(0, 0, 1))
    lever = a.add(a.folder / "Lever.ipt", at=(0, 0, 2), rot_z=math.pi / 2)
    a.cons.AddFlushConstraint(plane(car, (-1, 0, 0), (-3, 0, 0)), plane(base, (-1, 0, 0), (-3, 0, 0)), 0)
    a.cons.AddFlushConstraint(plane(car, (0, -1, 0), (0, -3, 0)), plane(base, (0, -1, 0), (0, -3, 0)), 0)
    a.cons.AddInsertConstraint(circle(hub, (0, 0, 0), 0.5), circle(base, (0, 0, 1), 0.5), True, 0)
    a.cons.AddInsertConstraint(circle(lever, (0, 0, 0), 0.5), circle(hub, (0, 0, 1), 0.5), True, 0)
    z = (0, 0, 1)
    axis_mate(a.cons, cylinder(lever, (0, 0, 0), z, 0.5), cylinder(car, (0, 0, 0), z, 0.5))


def twoarms(a: Asm):
    """Plate (grounded) with two bores 8 apart; an arm inserted on each, so each turns about its own Z axis; a flush
    between the arms' top faces, which both inserts already hold level (a redundant constraint)."""
    _plate_with_holes(a, "Plate", -3, -3, 11, 3, [((0, 0), 0.5), ((8, 0), 0.5)])
    _plate_with_holes(a, "Left", -1, -1, 1, 6, [((0, 0), 0.5)])
    _plate_with_holes(a, "Right", -1, -1, 1, 6, [((0, 0), 0.5)])
    plate = a.add(a.folder / "Plate.ipt", grounded=True)
    left = a.add(a.folder / "Left.ipt", at=(0, 0, 1))
    right = a.add(a.folder / "Right.ipt", at=(8, 0, 1))
    a.cons.AddInsertConstraint(circle(left, (0, 0, 0), 0.5), circle(plate, (0, 0, 1), 0.5), True, 0)
    a.cons.AddInsertConstraint(circle(right, (0, 0, 0), 0.5), circle(plate, (8, 0, 1), 0.5), True, 0)
    a.cons.AddFlushConstraint(plane(left, (0, 0, 1), (0, 0, 1)), plane(right, (0, 0, 1), (0, 0, 1)), 0)


JOINTBUILT_DRAG = -math.pi / 4      # the arm is turned this far about +Z as a drag would (the solver settles on less)


def jointbuilt(a: Asm):
    """A mechanism held together only by Inventor Joints, as a team that uses Joints builds one. Base (grounded);
    Tower on it by a Rigid joint; Arm on Tower by a Rotational joint (limits 0 to 90 deg), turned off its zero as a
    drag leaves it; Roller on Arm by a Rotational joint, Tire on Roller by a Rigid joint; Gear and Pinion on Base by
    Rotational joints with a Rotate-Rotate constraint (ratio 2); Latch on Base by a Rotational joint that is locked;
    Spinner on Base by a Cylindrical joint, Knob by a Ball joint; Carriage on Base by a Slider joint (limits 0 to
    10 cm) along the base's -Y edge. Each joint's origins are flipped (FlipOriginDirection) so the parts sit on top,
    as a student presses Flip; every axis is Z but the slide's (X)."""
    c = _c()
    _plate_with_holes(a, "Base", -5, -6, 30, 6,
                      [((0, 0), 0.5), ((12, 0), 0.4), ((18, 0), 0.4), ((25, 0), 0.3), ((5, 4), 0.3), ((5, -3), 0.3)])
    _plate_with_holes(a, "Tower", -2, -2, 2, 2, [((0, 0), 0.5)], 1, 3)
    _plate_with_holes(a, "Arm", -1, -1, 1, 12, [((0, 0), 0.5), ((0, 10), 0.3)])
    _disc(a, "Roller", 2, 0.3, 0, 2)
    _disc(a, "Tire", 2.5, 2, 0, 2, material="ABS Plastic")
    _disc(a, "Gear", 4, 0.4)
    _disc(a, "Pinion", 2, 0.4, material="Steel")
    _plate_with_holes(a, "Latch", -0.6, -0.6, 4, 0.6, [((0, 0), 0.3)])
    _disc(a, "Spinner", 1, 0.3)
    _disc(a, "Knob", 0.8, 0.3)
    a.part("Carriage").extrude("z", 0, 1.5, [("rect", (0, 0), (4, 4))]).save()
    base = a.add(a.folder / "Base.ipt", grounded=True)
    tower = a.add(a.folder / "Tower.ipt")
    arm_ = a.add(a.folder / "Arm.ipt", at=(0, 0, 3))
    roller = a.add(a.folder / "Roller.ipt", at=(0, 10, 4))
    tire = a.add(a.folder / "Tire.ipt", at=(0, 10, 6))
    gear = a.add(a.folder / "Gear.ipt", at=(12, 0, 1))
    pinion = a.add(a.folder / "Pinion.ipt", at=(18, 0, 1))
    latch = a.add(a.folder / "Latch.ipt", at=(25, 0, 1))
    spinner = a.add(a.folder / "Spinner.ipt", at=(5, 4, 1))
    knob = a.add(a.folder / "Knob.ipt", at=(5, -3, 1))
    car = a.add(a.folder / "Carriage.ipt", at=(10.5, -6, 1))
    joints, gi = a.cd.Joints, a.cd.CreateGeometryIntent

    def joint(kind, one, two, name, limits=None):
        d = joints.CreateAssemblyJointDefinition(kind, gi(one), gi(two))
        d.FlipOriginDirection = True
        if limits:
            d.HasAngularPositionLimits = True
            d.AngularPositionStartLimit, d.AngularPositionEndLimit = limits
        j = joints.Add(d)
        j.Name = name
        return j

    joint(c.kRigidJointType, circle(tower, (0, 0, 1), 0.5), circle(base, (0, 0, 1), 0.5), "TowerRigid")
    joint(c.kRotationalJointType, circle(arm_, (0, 0, 0), 0.5), circle(tower, (0, 0, 3), 0.5), "ArmPivot",
          ("0 deg", "90 deg"))
    joint(c.kRotationalJointType, circle(roller, (0, 0, 0), 0.3), circle(arm_, (0, 10, 1), 0.3), "RollerAxle")
    joint(c.kRigidJointType, circle(tire, (0, 0, 0), 2), circle(roller, (0, 0, 2), 2), "TireOnRoller")
    joint(c.kRotationalJointType, circle(gear, (0, 0, 0), 0.4), circle(base, (12, 0, 1), 0.4), "GearAxle")
    joint(c.kRotationalJointType, circle(pinion, (0, 0, 0), 0.4), circle(base, (18, 0, 1), 0.4), "PinionAxle")
    z = (0, 0, 1)
    a.cons.AddRotateRotateConstraint(cylinder(gear, (0, 0, 0), z, 4), cylinder(pinion, (0, 0, 0), z, 2), 2.0, False)
    joint(c.kRotationalJointType, circle(latch, (0, 0, 0), 0.3), circle(base, (25, 0, 1), 0.3), "LatchPivot")         .Locked = True
    joint(c.kCylindricalJointType, circle(spinner, (0, 0, 0), 0.3), circle(base, (5, 4, 1), 0.3), "SpinnerCyl")
    joint(c.kBallJointType, circle(knob, (0, 0, 0), 0.3), circle(base, (5, -3, 1), 0.3), "KnobBall")
    # Slider: as in `jointed`, each origin on a planar face at the middle of its -Y edge
    d = joints.CreateAssemblyJointDefinition(
        c.kSlideJointType,
        gi(plane(car, (0, 0, -1), (0, 0, 0)), gi(line(car, (0, 0, 0), (4, 0, 0)), c.kMidPointIntent)),
        gi(plane(base, (0, 0, 1), (0, 0, 1)), gi(line(base, (-5, -6, 1), (30, -6, 1)), c.kMidPointIntent)))
    d.FlipOriginDirection = True
    d.HasLinearPositionStartLimit = d.HasLinearPositionEndLimit = True
    d.LinearPositionStartLimit, d.LinearPositionEndLimit = "0 cm", "10 cm"
    joints.Add(d).Name = "CarriageSlide"
    # a drag: the arm's placement turned about +Z, the joints solved again (its position is not held, unlike
    # setting the joint's position parameter, which holds the joint there)
    tg = a.app.TransientGeometry
    m = arm_.Transformation
    r = tg.CreateMatrix()
    r.SetToRotation(JOINTBUILT_DRAG, tg.CreateVector(0, 0, 1), tg.CreatePoint(0, 0, 0))
    m.PreMultiplyBy(r)
    arm_.Transformation = m
    a.doc.Update()


FIXTURES = {f.__name__: f for f in (arm, flywheel, slide2, fourbar, gears, belt, rackpinion, loose, jointed,
                                     rigidsub, unconstrained, mirrored, carriage, twoarms, jointbuilt)}


def make(app, name: str, folder: Path) -> Path:
    """Build fixture `name` into `folder/<name>/`; returns the .iam. Every document made is closed again."""
    old = app.SilentOperation
    app.SilentOperation = True
    try:
        a = Asm(app, Path(folder) / name, name)
        try:
            FIXTURES[name](a)
            return a.save()
        finally:
            a.close()
    finally:
        app.SilentOperation = old


def make_all(app, folder: Path) -> dict[str, Path]:
    return {name: make(app, name, folder) for name in FIXTURES}


def dof_report(app, iam: Path) -> list[str]:
    """Inventor's degrees of freedom for each occurrence of `iam` (opened invisibly, closed again)."""
    old = app.SilentOperation
    app.SilentOperation = True
    doc = _cast(app.Documents.Open(str(iam), False), "AssemblyDocument")
    out = []
    try:
        def walk(occs, pad):
            for occ in occs:
                tc, tv, rc, rv, center = occ.GetDegreesOfFreedom()
                vec = lambda vs: [tuple(round(x, 3) for x in (v.X, v.Y, v.Z)) for v in (vs or [])]  # noqa: E731
                m = occ.Transformation
                t = tuple(round(m.Cell(i, 4), 3) for i in (1, 2, 3))
                det = _det3([[m.Cell(i, j) for j in (1, 2, 3)] for i in (1, 2, 3)])
                out.append(f"{pad}{occ.Name}: grounded={occ.Grounded} T={tc} {vec(tv)} R={rc} {vec(rv)} "
                           f"at={t} det={det:+.0f}")
                if occ.DefinitionDocumentType == _c().kAssemblyDocumentObject:
                    walk(occ.SubOccurrences, pad + "  ")
        walk(doc.ComponentDefinition.Occurrences, "")
        for con in doc.ComponentDefinition.Constraints:
            out.append(f"constraint {con.Name}: {_health(con)}")
        for j in doc.ComponentDefinition.Joints:
            out.append(f"joint {j.Name}: {_health(j)}")
    finally:
        doc.Close(True)
        app.SilentOperation = old
    return out


def _health(obj):
    v = obj.HealthStatus
    return next((k for k, x in _c().__dicts__[0].items() if x == v and k.endswith("Health")), v)


def _det3(m):
    return (m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
            + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]))


if __name__ == "__main__":
    from inventor_helpers import attach
    out = Path(sys.argv[1])
    names = sys.argv[2:] or list(FIXTURES)
    app = attach()
    for n in names:
        iam = make(app, n, out)
        print(f"== {n}: {iam}")
        for line_ in dof_report(app, iam):
            print("  " + line_)
