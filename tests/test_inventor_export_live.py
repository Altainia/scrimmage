"""The C# exporter (inventor/dist/ScrimmageInventorExport.exe) against the user's running Inventor."""
import numpy as np
import pytest

from inventor_helpers import (export, inventor_app, make_assembly, make_two_cubes, open_documents,  # noqa: F401
                              run_exporter)
from scrimmage.cad.inventor_export import load_export, read_mesh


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
    assert exp.constraints == [] and exp.joints == [] and exp.dof == [] and exp.problems == []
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
