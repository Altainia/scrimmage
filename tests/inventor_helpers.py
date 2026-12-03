"""Shared by the tests that drive the user's running Inventor (marker `inventor`).

Everything here only creates its own documents (invisible), saves them into the test's temporary folder and closes
them again; documents the user has open are never touched.
"""
import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
EXPORTER = ROOT / "inventor" / "dist" / "ScrimmageInventorExport.exe"
RECORDED = ROOT / "tests" / "data" / "inventor"


def attach():
    """The running Inventor through pywin32 (early-bound, so constants and casts work)."""
    import pythoncom
    import win32com.client
    o = pythoncom.GetActiveObject("Inventor.Application")
    return win32com.client.gencache.EnsureDispatch(o.QueryInterface(pythoncom.IID_IDispatch))


@pytest.fixture(scope="session")
def inventor_app():
    try:
        return attach()
    except Exception as e:  # noqa: BLE001  (pywintypes.com_error and friends)
        pytest.skip(f"no running Inventor to attach to ({e})")


def run_exporter(iam: Path, out: Path) -> Path:
    r = export(iam, out)
    assert r.returncode == 0, f"exporter exit {r.returncode}\nstdout: {r.stdout}\nstderr: {r.stderr}"
    return out


def export(iam: Path, out: Path) -> subprocess.CompletedProcess:
    assert EXPORTER.is_file(), f"{EXPORTER} is missing: run tools/build_inventor.py"
    return subprocess.run([str(EXPORTER), str(iam), str(out)], capture_output=True, text=True, timeout=300)


def _c():
    import win32com.client
    return win32com.client.constants


def _cast(obj, name):
    from win32com.client import CastTo
    return CastTo(obj, name)


def make_part(app, path: Path, size_cm: float | None, material: str | None = None):
    """A cube `size_cm` on a side with one corner at the origin, saved at `path` and left open (invisible).
    size_cm None: a part holding only a sketch (no solid body)."""
    c = _c()
    tpl = app.FileManager.GetTemplateFile(c.kPartDocumentObject, c.kMetricSystemOfMeasure)
    doc = _cast(app.Documents.Add(c.kPartDocumentObject, tpl, False), "PartDocument")
    cd = doc.ComponentDefinition
    tg = app.TransientGeometry
    sk = cd.Sketches.Add(cd.WorkPlanes.Item(3))   # XY
    s = size_cm or 2.0
    sk.SketchLines.AddAsTwoPointRectangle(tg.CreatePoint2d(0, 0), tg.CreatePoint2d(s, s))
    if size_cm is not None:
        ext = cd.Features.ExtrudeFeatures.CreateExtrudeDefinition(sk.Profiles.AddForSolid(), c.kJoinOperation)
        ext.SetDistanceExtent(size_cm, c.kPositiveExtentDirection)
        cd.Features.ExtrudeFeatures.Add(ext)
    if material:
        asset = app.ActiveMaterialLibrary.MaterialAssets.Item(material)
        try:
            local = doc.MaterialAssets.Item(material)
        except Exception:  # noqa: BLE001
            local = asset.CopyTo(doc)
        doc.ActiveMaterial = local
    doc.SaveAs(str(path), False)
    return doc


def _plane_face(occ, normal, at):
    """The planar face of `occ` (assembly space) whose normal is `normal` and whose plane passes through `at`."""
    c = _c()
    for face in occ.SurfaceBodies.Item(1).Faces:
        if face.SurfaceType != c.kPlaneSurface:
            continue
        g = _cast(face.Geometry, "Plane")
        n, p = g.Normal, g.RootPoint
        if (round(n.X, 6), round(n.Y, 6), round(n.Z, 6)) == normal and \
                abs((p.X - at[0]) * n.X + (p.Y - at[1]) * n.Y + (p.Z - at[2]) * n.Z) < 1e-6:
            return face
    raise AssertionError(f"no face with normal {normal} through {at}")


def make_assembly(app, folder: Path, name: str, parts: list[tuple[str, float | None, str | None]]) -> Path:
    """`folder/<name>.iam` holding one occurrence of each (part name, cube size cm or None, material), placed in a
    row along +X; the first is grounded and each cube is mated face to face with the one before it. Every document
    made here is closed again."""
    c = _c()
    tg = app.TransientGeometry
    made = [make_part(app, folder / f"{p}.ipt", size, mat) for p, size, mat in parts]
    tpl = app.FileManager.GetTemplateFile(c.kAssemblyDocumentObject, c.kMetricSystemOfMeasure)
    asm = _cast(app.Documents.Add(c.kAssemblyDocumentObject, tpl, False), "AssemblyDocument")
    try:
        occs = asm.ComponentDefinition.Occurrences
        x, prev = 0.0, None
        for (p, size, _), _doc in zip(parts, made):
            m = tg.CreateMatrix()
            m.SetTranslation(tg.CreateVector(x, 0, 0))
            occ = occs.Add(str(folder / f"{p}.ipt"), m)
            if prev is None:
                occ.Grounded = True
            elif size is not None and prev[1] is not None:
                a = _plane_face(prev[0], (1.0, 0.0, 0.0), (x, 0, 0))
                b = _plane_face(occ, (-1.0, 0.0, 0.0), (x, 0, 0))
                asm.ComponentDefinition.Constraints.AddMateConstraint(a, b, 0)
            prev = (occ, size)
            x += size or 0.0
        iam = folder / f"{name}.iam"
        asm.SaveAs(str(iam), False)
    finally:
        asm.Close(True)
        for d in made:
            d.Close(True)
    return iam


def make_two_cubes(app, folder: Path) -> Path:
    """A 100 mm aluminum cube, grounded, with a 50 mm ABS cube mated to its +X face."""
    return make_assembly(app, folder, "TwoCubes", [("Block", 10.0, "Aluminum 6061"), ("Small", 5.0, "ABS Plastic")])


def open_documents(app) -> dict[str, object]:
    return {str(d.FullFileName).lower(): d for d in app.Documents}


def recorded(name: str):
    """The recorded export of fixture `name` (tests/data/inventor/<name>.scrimmage-inventor), no Inventor needed."""
    from scrimmage.cad.inventor_export import EXPORT_SUFFIX, load_export
    return load_export(RECORDED / f"{name}{EXPORT_SUFFIX}")


def make_fixtures_module():
    """tests/inventor/make_fixtures.py, which builds the fixture assemblies (loaded by path: `inventor` is also the
    name of the repository's C# folder)."""
    spec = importlib.util.spec_from_file_location("inventor_make_fixtures",
                                                  ROOT / "tests" / "inventor" / "make_fixtures.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="session")
def fixture_exports(inventor_app, tmp_path_factory):
    """Every fixture assembly built and exported once per session: name -> InventorExport."""
    from scrimmage.cad.inventor_export import EXPORT_SUFFIX, load_export
    mf = make_fixtures_module()
    root = tmp_path_factory.mktemp("inventor-fixtures")
    out = {}
    for name in mf.FIXTURES:
        iam = mf.make(inventor_app, name, root)
        out[name] = load_export(run_exporter(iam, root / f"{name}{EXPORT_SUFFIX}"))
    return out
