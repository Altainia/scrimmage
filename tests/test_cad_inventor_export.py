"""The Inventor export format: loading inventor.json and its STL meshes."""

import json
import shutil
from pathlib import Path

import pytest

from scrimmage.cad import CadError
from scrimmage.cad.inventor_export import EXPORT_FILE, GROUND, is_export, load_export, read_mesh

DATA = Path(__file__).parent / "data" / "inventor"


def copy_tiny(tmp_path):
    dst = tmp_path / "x.scrimmage-inventor"
    shutil.copytree(DATA / "tiny.scrimmage-inventor", dst)
    return dst


def edit(folder, fn):
    p = folder / EXPORT_FILE
    d = json.loads(p.read_text(encoding="utf-8"))
    fn(d)
    p.write_text(json.dumps(d), encoding="utf-8")


def test_load_tiny():
    exp = load_export(DATA / "tiny.scrimmage-inventor")
    assert [p.key for p in exp.pieces] == ["Base:1", "Arm Assy:1/Arm:1"]
    assert exp.groups[0].key == "Arm Assy:1" and exp.groups[0].flexible
    assert exp.constraints[0].type == "mate" and exp.constraints[0].geom_a["kind"] == "plane"
    assert exp.pieces[0].transform.shape == (4, 4)
    assert exp.pieces[1].group == ("Arm Assy:1",) and exp.pieces[0].grounded


def test_read_mesh():
    exp = load_export(DATA / "tiny.scrimmage-inventor")
    v, f = read_mesh(exp, exp.pieces[0])
    assert v.shape == (8, 3) and f.shape == (12, 3) and f.dtype.name == "int32"
    assert v.min(axis=0) == pytest.approx([0, 0, 0]) and v.max(axis=0) == pytest.approx([0.1, 0.1, 0.1])


def test_wrong_format_names_file(tmp_path):
    d = copy_tiny(tmp_path)
    edit(d, lambda j: j.update(format=2))
    with pytest.raises(CadError) as e:
        load_export(d)
    assert "inventor.json" in str(e.value) and "format" in str(e.value)


def test_missing_and_bad_json(tmp_path):
    with pytest.raises(CadError, match="inventor.json"):
        load_export(tmp_path)
    (tmp_path / EXPORT_FILE).write_text("{nope", encoding="utf-8")
    with pytest.raises(CadError, match="inventor.json"):
        load_export(tmp_path)


def test_constraint_end_unknown(tmp_path):
    d = copy_tiny(tmp_path)
    edit(d, lambda j: j["constraints"][0].update(b="Nope:1"))
    with pytest.raises(CadError) as e:
        load_export(d)
    assert "Mate1" in str(e.value) and "Nope:1" in str(e.value)


def test_ground_end(tmp_path):
    """A constraint or joint on the top assembly's own origin or work features is on GROUND."""
    assert GROUND == "@ground"
    d = copy_tiny(tmp_path)

    def fn(j):
        j["constraints"][0].update(a=GROUND)
        j["joints"] = [{"name": "J", "type": "rotational", "a": GROUND, "b": "Arm Assy:1/Arm:1",
                        "origin": [0, 0, 0], "axis": [0, 0, 1]}]

    edit(d, fn)
    exp = load_export(d)
    assert exp.constraints[0].a == GROUND and exp.joints[0].a == GROUND
    edit(d, lambda j: j["dof"][0].update(key=GROUND))     # but it is no piece
    with pytest.raises(CadError, match=GROUND):
        load_export(d)


def test_constraint_type_unknown(tmp_path):
    d = copy_tiny(tmp_path)
    edit(d, lambda j: j["constraints"][0].update(type="weld"))
    with pytest.raises(CadError, match="weld"):
        load_export(d)


def test_is_export(tmp_path):
    assert not is_export(tmp_path)
    (tmp_path / EXPORT_FILE).write_text("{}", encoding="utf-8")
    assert is_export(tmp_path)


def test_keys_round_trip_odd_names(tmp_path):
    d = copy_tiny(tmp_path)
    keys = ["Gear:1", "Flywheel Assembly (old):1/Spacer #2:1", "Träger:1"]

    def fn(j):
        base = j["pieces"][0]
        j["pieces"] = [dict(base, key=k, name=k.split("/")[-1]) for k in keys]
        j["groups"] = [{"key": "Flywheel Assembly (old):1", "name": "Flywheel Assembly (old)", "flexible": True,
                        "grounded": False}]
        j["constraints"] = []
        j["joints"] = []
        j["dof"] = []

    edit(d, fn)
    assert [p.key for p in load_export(d).pieces] == keys


@pytest.mark.parametrize("fn, word", [
    (lambda j: j.update(constraints=[5]), "constraints"),
    (lambda j: j.update(joints=["x"]), "joints"),
    (lambda j: j.update(constraints=None, joints=7), "joints"),
    (lambda j: j.update(problems=3), "problems"),
    (lambda j: j.update(pieces=None), "pieces"),
    (lambda j: j["pieces"][0].pop("mass"), "mass"),
    (lambda j: j["pieces"][0].update(com=[0, 0]), "com"),
    (lambda j: j["pieces"][0].update(inertia=[0] * 5), "inertia"),
    (lambda j: j["dof"][0].update(center=[1]), "center"),
    (lambda j: j["dof"][0].update(key="Nope:1"), "Nope:1"),
    (lambda j: j["dof"][0].update(rotations=[[1, 0]]), "dof"),
    (lambda j: j.update(joints=[{"name": "J", "type": "hinge", "a": "Base:1", "b": "Arm Assy:1/Arm:1",
                                 "origin": [0, 0, 0], "axis": [0, 0, 1]}]), "hinge"),
    (lambda j: j.update(joints=[{"name": "J", "type": "rotational", "a": "Base:1", "b": "Arm Assy:1/Arm:1",
                                 "origin": [0, 0], "axis": [0, 0, 1]}]), "origin"),
])
def test_malformed_gives_cad_error(tmp_path, fn, word):
    d = copy_tiny(tmp_path)
    edit(d, fn)
    with pytest.raises(CadError) as e:
        load_export(d)
    assert word in str(e.value) and "inventor.json" in str(e.value)


def test_valid_joint_loads(tmp_path):
    d = copy_tiny(tmp_path)
    edit(d, lambda j: j.update(joints=[{"name": "J", "type": "rotational", "a": "Base:1",
                                        "b": "Arm Assy:1/Arm:1", "origin": [0, 0, 0], "axis": [0, 0, 1],
                                        "limits": [-1, 1]}]))
    assert load_export(d).joints[0].limits == (-1.0, 1.0)


def test_sick_is_read_and_defaults_to_healthy(tmp_path):
    """#299: Inventor's health of a constraint or joint that isn't up to date ("lost", "error", ...); none is
    healthy, as in exports from before it was written."""
    d = copy_tiny(tmp_path)
    assert load_export(d).constraints[0].sick is None

    def fn(j):
        j["constraints"][0]["sick"] = "lost"
        j["joints"] = [{"name": "J", "type": "rotational", "a": "Base:1", "b": "Arm Assy:1/Arm:1",
                        "origin": [0, 0, 0], "axis": [0, 0, 1], "sick": "error"}]
    edit(d, fn)
    exp = load_export(d)
    assert exp.constraints[0].sick == "lost" and exp.joints[0].sick == "error"
