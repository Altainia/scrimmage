"""The fixture assemblies (tests/inventor/make_fixtures.py), built and exported through the user's running Inventor:
the pieces of each fixture (their constraints, joints and degrees of freedom: test_inventor_export_live.py)."""
import numpy as np
import pytest

from inventor_helpers import fixture_exports, inventor_app, open_documents  # noqa: F401

PIECES = {
    "arm": ["Base:1", "Arm:1"],
    "flywheel": ["Frame:1", "Shaft:1", "Spacer:1", "Wheel:1", "Spacer:2", "Pulley:1"],
    "slide2": ["Rail:1", "Stage1:1", "Stage2:1"],
    "fourbar": ["Ground:1", "Crank:1", "Coupler:1", "Rocker:1"],
    "gears": ["Plate:1", "Gear:1", "Pinion:1"],
    "belt": ["Plate:1", "BigPulley:1", "SmallPulley:1"],
    "rackpinion": ["Base:1", "Pinion:1", "Rack:1"],
    "loose": ["Base:1", "Pin:1"],
    "jointed": ["Base:1", "Arm:1", "Carriage:1"],
    "rigidsub": ["Base:1", "GearBox:1/Plate:1", "GearBox:1/Gear:1", "GearBox:1/Pinion:1"],
    "unconstrained": ["Base:1", "Box:1", "Rod:1"],
    "mirrored": ["Base:1", "Bracket:1", "Bracket:2"],
    "carriage": ["Base:1", "Carriage:1", "Hub:1", "Lever:1"],
    "twoarms": ["Plate:1", "Left:1", "Right:1"],
}


@pytest.mark.inventor
def test_fixture_pieces(fixture_exports):
    assert sorted(fixture_exports) == sorted(PIECES)
    for name, keys in PIECES.items():
        exp = fixture_exports[name]
        assert exp.assembly_name == name
        assert [p.key for p in exp.pieces] == keys, name
        # one grounded part at the top, listed first (rigidsub's GearBox also grounds its own Plate inside)
        assert [p.key for p in exp.pieces if p.grounded and not p.group] == [keys[0]], name
        assert all(p.mesh and p.mass > 0 for p in exp.pieces), name
        assert exp.problems == [], name


@pytest.mark.inventor
def test_fixture_details(fixture_exports, inventor_app):
    sub = fixture_exports["rigidsub"]
    assert [(g.key, g.flexible) for g in sub.groups] == [("GearBox:1", False)]
    assert all(p.group == ("GearBox:1",) for p in sub.pieces[1:])
    fly = {p.key: p for p in fixture_exports["flywheel"].pieces}
    assert fly["Pulley:1"].mass_overridden and fly["Pulley:1"].mass == pytest.approx(0.1)
    assert fly["Frame:1"].material == "Aluminum 6061"
    assert fly["Spacer:1"].mesh == fly["Spacer:2"].mesh
    left, right = fixture_exports["mirrored"].pieces[1:]
    assert np.linalg.det(left.transform[:3, :3]) == pytest.approx(1)
    assert np.linalg.det(right.transform[:3, :3]) == pytest.approx(-1)    # placed mirrored
    assert left.mesh == right.mesh
    assert not [f for f in open_documents(inventor_app) if "inventor-fixtures" in f]   # all closed again
