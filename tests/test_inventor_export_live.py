"""The C# exporter (inventor/dist/ScrimmageInventorExport.exe) against the user's running Inventor."""
import numpy as np
import pytest

from inventor_helpers import (export, fixture_exports, inventor_app, make_assembly, make_two_cubes,  # noqa: F401
                              open_documents, run_exporter)
from inventor_helpers import _c, _cast, _plane_face, make_fixtures_module, make_part
from scrimmage.cad.inventor_export import GROUND, load_export, read_mesh


@pytest.mark.inventor
def test_export_two_cubes(tmp_path, inventor_app):
    iam = make_two_cubes(inventor_app, tmp_path)
    exp = load_export(run_exporter(iam, tmp_path / "out"))
    assert exp.assembly_name == "TwoCubes"
    a, b = exp.pieces
    assert (a.key, b.key) == ("Block:1", "Small:1")
    assert a.mass == pytest.approx(2.7, rel=0.01)            # 0.1^3 m^3 x 2700
    assert a.grounded and not b.grounded
    assert a.material == "Aluminum 6061" and a.density == pytest.approx(2700, rel=0.01)
    assert b.material == "ABS Plastic"
    assert a.com == pytest.approx((0.05, 0.05, 0.05), abs=1e-6)
    assert b.com == pytest.approx((0.125, 0.025, 0.025), abs=1e-6)
    assert a.inertia[:3] == pytest.approx([2.7 * 0.02 / 12] * 3, rel=0.01)    # m (a^2 + a^2) / 12
    assert b.transform[:3, 3] == pytest.approx([0.1, 0, 0], abs=1e-9)
    v, f = read_mesh(exp, a)
    assert np.ptp(v, axis=0) == pytest.approx([0.1, 0.1, 0.1], abs=1e-4)
    assert len(f) == 12
    v, f = read_mesh(exp, b)
    assert v.min(axis=0) == pytest.approx([0, 0, 0], abs=1e-6)   # its own coordinates, not the assembly's
    mate = one(exp.constraints, type="mate")
    assert {mate.a, mate.b} == {"Block:1", "Small:1"} and mate.solution == "mate" and mate.offset == 0
    assert mate.geom_a["kind"] == mate.geom_b["kind"] == "plane"
    assert mate.geom_a["point"][0] == pytest.approx(0.1) and abs(mate.geom_a["normal"][0]) == pytest.approx(1)
    assert np.dot(mate.geom_a["normal"], mate.geom_b["normal"]) == pytest.approx(-1)   # faces opposed
    dof = {d.key: d for d in exp.dof}
    assert set(dof) == {"Block:1", "Small:1"}
    assert dof["Block:1"].translations == [] and dof["Block:1"].rotations == []
    assert dof["Small:1"].translations and dof["Small:1"].rotations
    assert exp.joints == [] and exp.problems == []
    assert str(iam).lower() not in open_documents(inventor_app)   # the exporter closed what it opened


@pytest.mark.inventor
def test_export_leaves_open_documents_alone(tmp_path, inventor_app):
    iam = make_two_cubes(inventor_app, tmp_path)
    doc = inventor_app.Documents.Open(str(iam), False)
    try:
        exp = load_export(run_exporter(iam, tmp_path / "out"))
        assert len(exp.pieces) == 2
        still = open_documents(inventor_app)
        assert str(iam).lower() in still
        assert not still[str(iam).lower()].Dirty
    finally:
        doc.Close(True)


@pytest.mark.inventor
def test_extract_skips_bodiless(tmp_path, inventor_app):
    iam = make_assembly(inventor_app, tmp_path, "Sketchy", [("Block", 10.0, "Aluminum 6061"), ("Layout", None, None)])
    exp = load_export(run_exporter(iam, tmp_path / "out"))
    block, layout = exp.pieces
    assert block.mesh and layout.mesh is None
    assert any("Layout:1" in p for p in exp.problems)


@pytest.mark.inventor
def test_refuses_foreign_folder(tmp_path, inventor_app):
    iam = make_two_cubes(inventor_app, tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    (out / "homework.txt").write_text("mine", encoding="utf-8")
    r = export(iam, out)
    assert r.returncode == 2
    assert r.stderr.strip() and len(r.stderr.strip().splitlines()) == 1
    assert sorted(p.name for p in out.iterdir()) == ["homework.txt"]
    assert (out / "homework.txt").read_text(encoding="utf-8") == "mine"
    assert not [p for p in tmp_path.iterdir() if p.name.startswith("out.")]   # no temporary folder left behind


def one(items, **kw):
    """The single item whose attributes equal `kw`."""
    found = [x for x in items if all(getattr(x, k) == v for k, v in kw.items())]
    assert len(found) == 1, f"{len(found)} items with {kw}: {items}"
    return found[0]


def unit(v):
    return np.linalg.norm(v) == pytest.approx(1)


def along(v, axis):
    """`v` is a unit vector along `axis` (either sense)."""
    return unit(v) and abs(np.dot(v, axis)) == pytest.approx(1)


@pytest.mark.inventor
def test_export_arm_insert(fixture_exports):
    c = one(fixture_exports["arm"].constraints, type="insert")
    assert c.geom_a["kind"] == "circle" and abs(np.dot(c.geom_a["normal"], (0, 0, 1))) == pytest.approx(1)
    assert (c.a, c.b) == ("Arm:1", "Base:1")
    assert c.geom_a["point"] == pytest.approx([0, 0, 0.02]) and c.geom_a["radius"] == pytest.approx(0.005)
    assert c.geom_b["kind"] == "circle" and c.solution == "opposed" and c.offset == 0 and not c.suppressed


@pytest.mark.inventor
def test_export_gears_ratio(fixture_exports):
    gears = one(fixture_exports["gears"].constraints, type="rotate_rotate")
    assert (gears.a, gears.b) == ("Gear:1", "Pinion:1")
    assert gears.ratio == pytest.approx(2.0)
    assert gears.geom_a["kind"] == "cylinder" and gears.geom_a["radius"] == pytest.approx(0.04)
    assert gears.geom_b["kind"] == "cylinder" and gears.geom_b["radius"] == pytest.approx(0.02)
    assert along(gears.geom_a["direction"], (0, 0, 1))
    assert gears.geom_b["point"][:2] == pytest.approx([0.06, 0])
    belt = one(fixture_exports["belt"].constraints, type="rotate_rotate")
    assert belt.ratio == pytest.approx(1.5)
    assert gears.reverse and not belt.reverse       # gears turn opposite ways (Inventor's Reverse); a belt, same way


@pytest.mark.inventor
def test_export_rackpinion_distance(fixture_exports):
    c = one(fixture_exports["rackpinion"].constraints, type="rotate_translate")
    assert (c.a, c.b) == ("Pinion:1", "Rack:1")
    assert c.distance == pytest.approx(2 * np.pi * 0.02)          # the pinion's pitch circumference, m per turn
    assert c.geom_a["kind"] == "cylinder" and along(c.geom_a["direction"], (0, 0, 1))
    assert c.geom_b["kind"] == "plane" and c.geom_b["normal"] == pytest.approx([1, 0, 0])   # the rack's +X end face
    assert c.geom_b["point"][0] == pytest.approx(0.08 + 0.01, abs=0.02)
    mates = [m for m in fixture_exports["rackpinion"].constraints if m.type == "mate"]
    assert len(mates) == 2 and all(m.geom_a["kind"] == "plane" for m in mates)


@pytest.mark.inventor
def test_export_jointed(fixture_exports):
    exp = fixture_exports["jointed"]
    assert sorted(j.type for j in exp.joints) == ["rotational", "slider"]
    rot = one(exp.joints, type="rotational")
    assert {rot.a, rot.b} == {"Arm:1", "Base:1"}
    assert along(rot.axis, (0, 0, 1)) and rot.origin == pytest.approx([0, 0, 0.01])
    slide = one(exp.joints, type="slider")
    assert {slide.a, slide.b} == {"Carriage:1", "Base:1"}
    assert along(slide.axis, (1, 0, 0))                    # along the edge, not the faces' normal (Z)
    assert slide.origin[1:] == pytest.approx([-0.03, 0.01])
    assert rot.limits is None and slide.limits is None and not rot.suppressed
    assert exp.constraints == []


@pytest.mark.inventor
def test_export_dof_loose(fixture_exports):
    dof = {d.key: d for d in fixture_exports["loose"].dof}
    pin = dof["Pin:1"]
    assert len(pin.translations) == 1 and len(pin.rotations) == 1
    assert along(pin.translations[0], (0, 0, 1)) and along(pin.rotations[0], (0, 0, 1))
    assert dof["Base:1"].translations == [] and dof["Base:1"].rotations == []
    mate = one(fixture_exports["loose"].constraints, type="mate")
    assert mate.geom_a["kind"] == mate.geom_b["kind"] == "line" and along(mate.geom_a["direction"], (0, 0, 1))


@pytest.mark.inventor
def test_export_rigidsub_every_level(fixture_exports):
    exp = fixture_exports["rigidsub"]
    flushes = [c for c in exp.constraints if c.type == "flush"]
    assert len(flushes) == 3 and all((c.a, c.b) == ("GearBox:1", "Base:1") for c in flushes)
    assert all(c.geom_a["kind"] == "plane" and c.solution == "flush" for c in flushes)
    inner = one(exp.constraints, type="rotate_rotate")
    assert (inner.a, inner.b) == ("GearBox:1/Gear:1", "GearBox:1/Pinion:1") and inner.ratio == pytest.approx(2)
    assert sorted((c.a, c.b) for c in exp.constraints if c.type == "insert") == [
        ("GearBox:1/Gear:1", "GearBox:1/Plate:1"), ("GearBox:1/Pinion:1", "GearBox:1/Plate:1")]
    assert {d.key for d in exp.dof} == {p.key for p in exp.pieces}


@pytest.mark.inventor
def test_export_flywheel_and_unconstrained(fixture_exports):
    fly = fixture_exports["flywheel"]
    assert sorted(c.type for c in fly.constraints) == ["flush", "flush", "insert", "insert", "insert", "insert",
                                                      "mate", "mate"]
    for c in fly.constraints:
        for g in (c.geom_a, c.geom_b):
            assert g["kind"] in ("plane", "line", "circle", "cylinder")
            assert unit(g.get("normal", g.get("direction")))
    free = fixture_exports["unconstrained"]
    assert free.constraints == [] and free.joints == []
    dof = {d.key: d for d in free.dof}
    assert len(dof["Box:1"].translations) == 3 and len(dof["Box:1"].rotations) == 3


def make_on_origin(app, folder):
    """`OnOrigin.iam`: one cube, not grounded, flushed to the top assembly's three origin planes; a second cube
    inside a (rigid) subassembly flushed to the subassembly's own origin planes."""
    c = _c()
    cube = make_part(app, folder / "Cube.ipt", 2.0, "Aluminum 6061")
    tpl = app.FileManager.GetTemplateFile(c.kAssemblyDocumentObject, c.kMetricSystemOfMeasure)
    docs = []
    try:
        sub = _cast(app.Documents.Add(c.kAssemblyDocumentObject, tpl, False), "AssemblyDocument")
        docs.append(sub)
        inner = sub.ComponentDefinition.Occurrences.Add(str(folder / "Cube.ipt"), app.TransientGeometry.CreateMatrix())
        for i in (1, 2, 3):
            wp = _cast(inner.Definition, "PartComponentDefinition").WorkPlanes.Item(i)
            sub.ComponentDefinition.Constraints.AddFlushConstraint(
                inner.CreateGeometryProxy(wp), sub.ComponentDefinition.WorkPlanes.Item(i), 0)
        sub.SaveAs(str(folder / "Sub.iam"), False)
        asm = _cast(app.Documents.Add(c.kAssemblyDocumentObject, tpl, False), "AssemblyDocument")
        docs.append(asm)
        m = app.TransientGeometry.CreateMatrix()
        m.SetTranslation(app.TransientGeometry.CreateVector(5, 0, 0))
        occ = asm.ComponentDefinition.Occurrences.Add(str(folder / "Cube.ipt"), m)
        asm.ComponentDefinition.Occurrences.Add(str(folder / "Sub.iam"), app.TransientGeometry.CreateMatrix())
        for i in (1, 2, 3):
            wp = _cast(occ.Definition, "PartComponentDefinition").WorkPlanes.Item(i)
            asm.ComponentDefinition.Constraints.AddFlushConstraint(
                occ.CreateGeometryProxy(wp), asm.ComponentDefinition.WorkPlanes.Item(i), 0)
        iam = folder / "OnOrigin.iam"
        asm.SaveAs(str(iam), False)
    finally:
        for d in reversed(docs):
            d.Close(True)
        cube.Close(True)
    return iam


@pytest.mark.inventor
def test_export_constraint_to_origin_is_ground(tmp_path, inventor_app):
    old = inventor_app.SilentOperation
    inventor_app.SilentOperation = True
    try:
        iam = make_on_origin(inventor_app, tmp_path)
    finally:
        inventor_app.SilentOperation = old
    exp = load_export(run_exporter(iam, tmp_path / "out"))
    top = [c for c in exp.constraints if "/" not in c.name]
    assert len(top) == 3 and all(c.type == "flush" for c in top)
    assert all({c.a, c.b} == {"Cube:1", GROUND} for c in top)
    ground = [c.geom_b if c.b == GROUND else c.geom_a for c in top]
    assert all(g["kind"] == "plane" and g["point"] == pytest.approx([0, 0, 0]) for g in ground)
    inner = [c for c in exp.constraints if c.name.startswith("Sub:1/")]
    assert len(inner) == 3 and all({c.a, c.b} == {"Sub:1/Cube:1", "Sub:1"} for c in inner)
    assert exp.problems == []


def _build(app, fn):
    old = app.SilentOperation
    app.SilentOperation = True
    try:
        return fn()
    finally:
        app.SilentOperation = old


@pytest.mark.inventor
def test_export_joint_fallback_says_so(tmp_path, inventor_app, monkeypatch):
    """Without Inventor's rigid body analysis, a joint is read from its first origin: right for a rotational
    joint (axis and point, in the top assembly's space); a slider's axis is only a guess, and problems say so."""
    mf = make_fixtures_module()
    iam = _build(inventor_app, lambda: mf.make(inventor_app, "jointed", tmp_path))
    monkeypatch.setenv("SCRIMMAGE_INVENTOR_NO_JOINT_ANALYSIS", "1")
    exp = load_export(run_exporter(iam, tmp_path / "out"))
    rot = one(exp.joints, type="rotational")
    assert along(rot.axis, (0, 0, 1)) and rot.origin == pytest.approx([0, 0, 0.01])
    slide = one(exp.joints, type="slider")
    assert slide.origin[1:] == pytest.approx([-0.03, 0.01])
    assert [p for p in exp.problems if "Slider:1" in p and "guess" in p] and len(exp.problems) == 1


@pytest.mark.inventor
def test_export_joint_sharing_its_pair(tmp_path, inventor_app):
    """The slider of `jointed` also mated (consistently) to the base, and the whole thing used as a subassembly:
    the analysis still gives the slider's own axis (X), at both levels."""
    mf = make_fixtures_module()

    def build():
        a = mf.Asm(inventor_app, tmp_path / "jc", "jc")
        try:
            mf.jointed(a)
            base, _, car = list(a.cd.Occurrences)
            a.cons.AddMateConstraint(mf.plane(car, (0, 0, -1), (0, 0, 0)), mf.plane(base, (0, 0, 1), (0, 0, 1)), 0)
            inner = a.save()
        finally:
            a.close()
        a = mf.Asm(inventor_app, tmp_path / "js", "js")
        try:
            a.add(inner, at=(0, 5, 0), grounded=True)
            return inner, a.save()
        finally:
            a.close()

    inner, outer = _build(inventor_app, build)
    for iam, prefix, dy in ((inner, "", 0), (outer, "jc:1/", 0.05)):
        exp = load_export(run_exporter(iam, tmp_path / f"{iam.stem}.out"))
        slide = one(exp.joints, type="slider")
        assert {slide.a, slide.b} == {prefix + "Carriage:1", prefix + "Base:1"}
        assert along(slide.axis, (1, 0, 0)) and slide.origin[1:] == pytest.approx([-0.03 + dy, 0.01])
        assert exp.problems == []


@pytest.mark.inventor
def test_export_flexible_subassembly_geometry(tmp_path, inventor_app):
    """Chain.iam: Base, an arm inserted on it, a pin inserted on the arm's tip (along +X in Chain.iam). Placed
    Flexible in the top assembly with the arm turned 90 degrees by a top-level flush: the subassembly's own
    constraint on the pin is exported where the pin now is, not where Chain.iam has it."""
    mf = make_fixtures_module()

    def build():
        sub = mf.Asm(inventor_app, tmp_path, "Chain")
        try:
            mf._plate_with_holes(sub, "Base", -3, -3, 3, 3, [((0, 0), 0.3)])
            mf._link(sub, "Arm", 8)
            mf._disc(sub, "Pin", 1, 0.3)
            base = sub.add(tmp_path / "Base.ipt", grounded=True)
            arm = sub.add(tmp_path / "Arm.ipt", at=(0, 0, 1))
            pin = sub.add(tmp_path / "Pin.ipt", at=(8, 0, 2))
            sub.cons.AddInsertConstraint(mf.circle(arm, (0, 0, 0), 0.3), mf.circle(base, (0, 0, 1), 0.3), True, 0)
            sub.cons.AddInsertConstraint(mf.circle(pin, (0, 0, 0), 0.3), mf.circle(arm, (8, 0, 1), 0.3), True, 0)
            chain = sub.save()
        finally:
            sub.close()
        a = mf.Asm(inventor_app, tmp_path, "Flexed")
        try:
            occ = a.add(chain, grounded=True)
            occ.Flexible = True
            arm = occ.SubOccurrences.Item(2)
            a.cons.AddFlushConstraint(mf.work_plane(arm, 2), a.cd.WorkPlanes.Item(1), 0)
            return a.save()
        finally:
            a.close()

    exp = load_export(run_exporter(_build(inventor_app, build), tmp_path / "out"))
    assert [(g.key, g.flexible) for g in exp.groups] == [("Chain:1", True)]
    pin = {p.key: p for p in exp.pieces}["Chain:1/Pin:1"]
    at = pin.transform[:3, 3]
    assert abs(at[1]) == pytest.approx(0.08) and at[0] == pytest.approx(0, abs=1e-9)    # the arm did turn
    c = one(exp.constraints, a="Chain:1/Pin:1")
    assert c.name == "Chain:1/Insert:2" and c.b == "Chain:1/Arm:1"
    assert c.geom_a["point"] == pytest.approx(at) and c.geom_b["point"] == pytest.approx(at)
    assert exp.problems == []


@pytest.mark.inventor
def test_a_sick_constraint_is_marked(tmp_path, inventor_app):
    """#299: a flush whose offset fights the mate, which Inventor marks inconsistent."""
    iam = make_two_cubes(inventor_app, tmp_path)
    asm = _cast(inventor_app.Documents.Open(str(iam), False), "AssemblyDocument")
    quiet = inventor_app.SilentOperation
    inventor_app.SilentOperation = True           # no dialog about the conflict
    try:
        cd = asm.ComponentDefinition
        block, small = cd.Occurrences.Item(1), cd.Occurrences.Item(2)
        flush = cd.Constraints.AddFlushConstraint(_plane_face(block, (-1.0, 0.0, 0.0), (0, 0, 0)),
                                                  _plane_face(small, (-1.0, 0.0, 0.0), (10, 0, 0)), -10)
        _cast(flush, "FlushConstraint").Offset.Value = -5.0
        asm.Update()
        asm.Save()
    finally:
        inventor_app.SilentOperation = quiet
        asm.Close(True)
    exp = load_export(run_exporter(iam, tmp_path / "out"))
    sick = {c.name: c.sick for c in exp.constraints}
    assert sick == {"Mate:1": None, "Flush:1": "inconsistent"}
