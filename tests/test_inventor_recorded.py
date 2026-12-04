"""The recorded fixture exports under tests/data/inventor/ load and their meshes read (no Inventor needed)."""
import numpy as np
import pytest

from inventor_helpers import RECORDED, recorded
from scrimmage.cad.inventor_export import read_mesh
from test_inventor_fixtures_live import PIECES


def test_every_fixture_is_recorded():
    names = {p.name.split(".")[0] for p in RECORDED.glob("*.scrimmage-inventor")}
    assert set(PIECES) <= names


@pytest.mark.parametrize("name", sorted(PIECES))
def test_recorded_export_loads(name):
    exp = recorded(name)
    assert exp.assembly_name == name
    assert exp.assembly_file == f"{name}.iam"                 # no local path committed
    assert [p.key for p in exp.pieces] == PIECES[name]
    for p in exp.pieces:
        assert "/" not in p.part_file and "\\" not in p.part_file
        v, f = read_mesh(exp, p)
        assert len(f) > 0 and np.isfinite(v).all()
        assert np.ptp(v, axis=0).max() < 0.5                  # meters: every fixture part is under 50 cm
    size = sum(f.stat().st_size for f in exp.folder.rglob("*") if f.is_file())
    assert size < 2 * 1024 * 1024
