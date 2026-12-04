"""A first import of an Inventor export seeds the Part tab from its suggestions; the student confirms them, and a
re-import keeps what the student chose."""

import json
import shutil
from pathlib import Path

import pytest

from inventor_helpers import RECORDED
from scrimmage.assembler.part_session import open_part
from scrimmage.cad.build import BuildResult
from scrimmage.cad.checklist import checklist
from scrimmage.cad.edits import apply_edit
from scrimmage.cad.settings import ImportFile, dumps_import, new_import, read_import, reimport, write_import
from scrimmage.cad.source import load_source

GUESS = "Check the hinge Scrimmage guessed from Inventor: "


@pytest.fixture(autouse=True)
def _no_team_folders(tmp_path, monkeypatch):
    monkeypatch.delenv("SCRIMMAGE_CAD", raising=False)
    monkeypatch.delenv("SCRIMMAGE_CODE", raising=False)
    monkeypatch.setenv("SCRIMMAGE_FOLDERS", str(tmp_path / "folders.json"))


def _copy(name: str, tmp_path: Path) -> Path:
    dest = tmp_path / "cad" / f"{name}.scrimmage-inventor"
    shutil.copytree(RECORDED / f"{name}.scrimmage-inventor", dest)
    return dest


def _edit_json(folder: Path, fn) -> None:
    path = folder / "inventor.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    fn(raw)
    path.write_text(json.dumps(raw, indent=1), encoding="utf-8", newline="\n")


def _texts(imp, src, notes=()):
    return [i.text for i in checklist(imp, src, BuildResult(), notes=notes)]


def test_seed_flywheel_suggested(tmp_path):
    src = load_source(RECORDED / "flywheel.scrimmage-inventor")
    imp = new_import(src, "flywheel", RECORDED / "flywheel.scrimmage-inventor", tmp_path)
    assert list(imp.bodies) == ["Frame", "Wheel"]
    assert imp.bodies["Frame"].parent is None and imp.bodies["Frame"].part == "flywheel"
    wheel = imp.bodies["Wheel"]
    assert wheel.parent == "Frame" and wheel.joint.kind == "hinge" and wheel.joint.suggested is True
    assert {k for k, p in imp.pieces.items() if p.body == "Wheel"} == {"Shaft:1", "Spacer:1", "Wheel:1",
                                                                        "Spacer:2", "Pulley:1"}
    items = [i for i in checklist(imp, src, BuildResult()) if i.text.startswith(GUESS)]
    assert len(items) == 1
    assert items[0].level == "check" and items[0].target == {"kind": "body", "keys": ["Wheel"]}
    assert items[0].text.startswith(GUESS + "Wheel turns about ")


def test_seed_couplings_and_loops_suggested(tmp_path):
    src = load_source(RECORDED / "belt.scrimmage-inventor")
    imp = new_import(src, "belt", RECORDED / "belt.scrimmage-inventor", tmp_path)
    assert imp.couplings == [{"a": "BigPulley", "b": "SmallPulley", "ratio": 1.5, "suggested": True}]
    assert "Check the coupling Scrimmage guessed from Inventor between BigPulley and SmallPulley" in _texts(imp, src)
    src = load_source(RECORDED / "fourbar.scrimmage-inventor")
    imp = new_import(src, "fourbar", RECORDED / "fourbar.scrimmage-inventor", tmp_path)
    assert [lp["suggested"] for lp in imp.loops] == [True]
    assert "Check the loop Scrimmage guessed from Inventor between Rocker and Coupler" in _texts(imp, src)
    imp = apply_edit(imp, "confirm", {"loop": ["Rocker", "Coupler"]})[0]
    assert "suggested" not in imp.loops[0]
    assert not any("loop Scrimmage guessed" in t for t in _texts(imp, src))


def test_confirm_clears(tmp_path):
    folder = _copy("flywheel", tmp_path)
    s = open_part(folder, 0)
    try:
        def guesses():
            return [i for i in s.state()["checklist"] if i["text"].startswith(GUESS)]
        assert s.imp.bodies["Wheel"].joint.suggested is True and len(guesses()) == 1
        code, _ = s.edit({"version": s.state()["version"], "op": "confirm", "args": {"body": "Wheel"}})
        assert code == 200
        assert s.imp.bodies["Wheel"].joint.suggested is False and guesses() == []
        assert "suggested" not in dumps_import(s.imp)
        code, _ = s.history("undo", {"version": s.state()["version"]})
        assert code == 200
        assert s.imp.bodies["Wheel"].joint.suggested is True and len(guesses()) == 1
    finally:
        s.close()


def test_set_joint_clears(tmp_path):
    src = load_source(RECORDED / "flywheel.scrimmage-inventor")
    imp = new_import(src, "flywheel", RECORDED / "flywheel.scrimmage-inventor", tmp_path)
    j = imp.bodies["Wheel"].joint
    spec = {"kind": "hinge", "anchor": j.anchor, "axis": j.axis, "damping": 0.1}
    out = apply_edit(imp, "set_joint", {"body": "Wheel", "parent": "Frame", "joint": spec})[0]
    assert out.bodies["Wheel"].joint.suggested is False
    assert not any(t.startswith(GUESS) for t in _texts(out, src))


def test_reimport_keeps_choices(tmp_path):
    folder = _copy("jointed", tmp_path)
    src = load_source(folder)
    imp = new_import(src, "jointed", folder, tmp_path)
    imp = apply_edit(imp, "confirm", {"body": "Arm"})[0]
    arm = imp.bodies["Arm"].joint

    def move(raw):
        raw["joints"][0]["origin"] = [0.03, 0.0, 0.01]
    _edit_json(folder, move)
    out, msgs = reimport(imp, load_source(folder))
    assert out.bodies["Arm"].joint == arm and out.bodies["Arm"].joint.suggested is False
    assert out.bodies["Carriage"].joint == imp.bodies["Carriage"].joint
    assert msgs == ["Inventor now suggests a different joint for Arm; the joint set here was kept: check it."]


def test_reimport_new_body_suggested(tmp_path):
    folder = _copy("jointed", tmp_path)
    full = (folder / "inventor.json").read_text(encoding="utf-8")

    def drop(raw):
        raw["pieces"] = [p for p in raw["pieces"] if p["key"] != "Carriage:1"]
        raw["joints"] = [j for j in raw["joints"] if j["type"] != "slider"]
        raw["dof"] = [d for d in raw["dof"] if d["key"] != "Carriage:1"]
    _edit_json(folder, drop)
    src = load_source(folder)
    imp = new_import(src, "jointed", folder, tmp_path)
    assert list(imp.bodies) == ["Base", "Arm"]
    imp = apply_edit(imp, "confirm", {"body": "Arm"})[0]
    (folder / "inventor.json").write_text(full, encoding="utf-8", newline="\n")
    out, msgs = reimport(imp, load_source(folder))
    assert msgs == []
    assert out.pieces["Carriage:1"].body == "Carriage"
    carriage = out.bodies["Carriage"]
    assert carriage.parent == "Base" and carriage.joint.kind == "slide" and carriage.joint.suggested is True
    assert out.bodies["Arm"].joint.suggested is False


def test_reimport_new_body_brings_its_coupling(tmp_path):
    folder = _copy("belt", tmp_path)
    full = (folder / "inventor.json").read_text(encoding="utf-8")

    def drop(raw):
        raw["pieces"] = [p for p in raw["pieces"] if p["key"] != "SmallPulley:1"]
        raw["constraints"] = [c for c in raw["constraints"] if "SmallPulley:1" not in (c["a"], c["b"])]
        raw["dof"] = [d for d in raw["dof"] if d["key"] != "SmallPulley:1"]
    _edit_json(folder, drop)
    imp = new_import(load_source(folder), "belt", folder, tmp_path)
    assert imp.couplings == []
    imp = apply_edit(imp, "confirm", {"body": "BigPulley"})[0]
    (folder / "inventor.json").write_text(full, encoding="utf-8", newline="\n")
    out, msgs = reimport(imp, load_source(folder))
    assert msgs == [] and out.bodies["SmallPulley"].joint.suggested is True
    assert out.couplings == [{"a": "BigPulley", "b": "SmallPulley", "ratio": 1.5, "suggested": True}]


def test_reimport_new_piece_joins_its_rigid_body(tmp_path):
    folder = _copy("flywheel", tmp_path)
    full = (folder / "inventor.json").read_text(encoding="utf-8")

    def drop(raw):
        raw["pieces"] = [p for p in raw["pieces"] if p["key"] != "Spacer:2"]
        raw["constraints"] = [c for c in raw["constraints"] if "Spacer:2" not in (c["a"], c["b"])]
        raw["dof"] = [d for d in raw["dof"] if d["key"] != "Spacer:2"]
    _edit_json(folder, drop)
    imp = new_import(load_source(folder), "flywheel", folder, tmp_path)
    imp = apply_edit(imp, "rename_body", {"old": "Wheel", "new": "Flywheel"})[0]
    (folder / "inventor.json").write_text(full, encoding="utf-8", newline="\n")
    out, _ = reimport(imp, load_source(folder))
    assert out.pieces["Spacer:2"].body == "Flywheel" and list(out.bodies) == ["Frame", "Flywheel"]


def test_import_file_round_trip(tmp_path):
    src = load_source(RECORDED / "belt.scrimmage-inventor")
    imp = new_import(src, "belt", RECORDED / "belt.scrimmage-inventor", tmp_path)
    path = tmp_path / "belt.import.toml"
    write_import(imp, path)
    back = read_import(path)
    assert back.bodies["BigPulley"].joint.suggested is True and back.couplings[0]["suggested"] is True
    assert back == imp
    # confirmed: nothing written, and a file without the key reads as confirmed
    imp = apply_edit(imp, "confirm", {"body": "BigPulley"})[0]
    imp = apply_edit(imp, "confirm", {"coupling": ["BigPulley", "SmallPulley"]})[0]
    text = dumps_import(imp)
    assert text.count("suggested") == 1           # SmallPulley's joint only
    write_import(imp, path)
    back = read_import(path)
    assert back.bodies["BigPulley"].joint.suggested is False and "suggested" not in back.couplings[0]
    d = imp.to_dict()
    del d["bodies"]["SmallPulley"]["joint"]["suggested"]
    assert ImportFile.from_dict(d).bodies["SmallPulley"].joint.suggested is False


def test_session_keeps_engine_notes(tmp_path):
    folder = _copy("loose", tmp_path)
    s = open_part(folder, 0)
    try:
        texts = [i["text"] for i in s.state()["checklist"]]
        assert "These move loosely in Inventor; say how they move: Pin:1." in texts
        assert "These move loosely" not in read_import(s.path).to_dict().__repr__()
    finally:
        s.close()
    s = open_part(folder, 0)          # opened again: the notes are worked out again
    try:
        assert "These move loosely in Inventor; say how they move: Pin:1." in [i["text"] for i in
                                                                             s.state()["checklist"]]
    finally:
        s.close()


def test_other_sources_are_not_seeded(tmp_path):
    src = load_source(Path(__file__).parent / "data" / "cad" / "climber.step")
    imp = new_import(src, "climber", Path("climber.step"), tmp_path)
    assert all(b.joint is None for b in imp.bodies.values()) and imp.couplings == [] and imp.loops == []
    assert "suggested" not in dumps_import(imp)


def test_reimport_replaces_an_unconfirmed_joint(tmp_path):
    folder = _copy("jointed", tmp_path)
    imp = new_import(load_source(folder), "jointed", folder, tmp_path)
    assert imp.bodies["Arm"].joint.suggested and imp.bodies["Arm"].joint.anchor != [0.03, 0.0, 0.01]

    def move(raw):
        raw["joints"][0]["origin"] = [0.03, 0.0, 0.01]
    _edit_json(folder, move)
    out, msgs = reimport(imp, load_source(folder))
    assert msgs == []
    arm = out.bodies["Arm"]
    assert arm.parent == "Base" and arm.joint.suggested is True and arm.joint.anchor == [0.03, 0.0, 0.01]


def test_reimport_drops_an_unconfirmed_joint_no_longer_suggested(tmp_path):
    folder = _copy("jointed", tmp_path)
    imp = new_import(load_source(folder), "jointed", folder, tmp_path)

    def unjoint(raw):                   # the arm made rigid with the base in Inventor
        raw["joints"][0]["type"] = "rigid"
    _edit_json(folder, unjoint)
    out, _ = reimport(imp, load_source(folder))
    assert out.bodies["Arm"].joint is None and out.bodies["Carriage"].joint.suggested is True


def test_reimport_drops_an_unconfirmed_coupling(tmp_path):
    folder = _copy("belt", tmp_path)
    imp = new_import(load_source(folder), "belt", folder, tmp_path)
    confirmed = apply_edit(imp, "confirm", {"coupling": ["BigPulley", "SmallPulley"]})[0]

    def uncouple(raw):
        raw["constraints"] = [c for c in raw["constraints"] if c["type"] != "rotate_rotate"]
    _edit_json(folder, uncouple)
    src = load_source(folder)
    assert reimport(imp, src)[0].couplings == []
    assert reimport(confirmed, src)[0].couplings == confirmed.couplings     # a confirmed one stays


def test_reimport_keeps_a_removed_coupling_removed(tmp_path):
    folder = _copy("belt", tmp_path)
    imp = new_import(load_source(folder), "belt", folder, tmp_path)
    for b in ("BigPulley", "SmallPulley"):
        imp = apply_edit(imp, "confirm", {"body": b})[0]
    imp = apply_edit(imp, "remove_coupling", {"a": "BigPulley", "b": "SmallPulley"})[0]
    assert reimport(imp, load_source(folder))[0].couplings == []


def test_a_reversed_pair_replaces_a_suggested_coupling_or_loop(tmp_path):
    """A coupling or loop added between the same two bodies as a suggested one, named the other way round (the
    Inspector's add form puts the selected body first), replaces it, not doubles it."""
    imp = new_import(load_source(RECORDED / "belt.scrimmage-inventor"), "belt", RECORDED / "belt.scrimmage-inventor",
                     tmp_path)
    out = apply_edit(imp, "add_coupling", {"a": "SmallPulley", "b": "BigPulley", "ratio": 0.5})[0]
    assert out.couplings == [{"a": "SmallPulley", "b": "BigPulley", "ratio": 0.5}]
    imp = new_import(load_source(RECORDED / "fourbar.scrimmage-inventor"), "fourbar",
                     RECORDED / "fourbar.scrimmage-inventor", tmp_path)
    (lp,) = imp.loops
    out = apply_edit(imp, "add_loop", {"body1": lp["body2"], "body2": lp["body1"], "point": lp["point"]})[0]
    assert [(x["body1"], x["body2"], "suggested" in x) for x in out.loops] == [(lp["body2"], lp["body1"], False)]


def test_reimport_matches_couplings_and_loops_either_way_round(tmp_path):
    """A re-import's suggested coupling or loop isn't added beside the student's one named the other way round, and a
    suggested one stored the other way round is still the one suggested before."""
    folder = _copy("belt", tmp_path)
    src = load_source(folder)
    imp = new_import(src, "belt", folder, tmp_path)
    imp.couplings = [{"a": "SmallPulley", "b": "BigPulley", "ratio": 0.5}]
    assert reimport(imp, src)[0].couplings == imp.couplings
    for b in ("BigPulley", "SmallPulley"):
        imp = apply_edit(imp, "confirm", {"body": b})[0]
    imp.couplings = [{"a": "SmallPulley", "b": "BigPulley", "ratio": 0.5, "suggested": True}]
    assert [c["suggested"] for c in reimport(imp, src)[0].couplings] == [True]

    folder = _copy("fourbar", tmp_path)
    src = load_source(folder)
    imp = new_import(src, "fourbar", folder, tmp_path)
    (lp,) = imp.loops
    imp.loops = [{"body1": lp["body2"], "body2": lp["body1"], "point": lp["point"]}]
    assert reimport(imp, src)[0].loops == imp.loops
    imp.loops = [{**imp.loops[0], "suggested": True}]
    for b in {n for n, bs in imp.bodies.items() if bs.joint is not None}:
        imp = apply_edit(imp, "confirm", {"body": b})[0]
    assert [x.get("suggested") for x in reimport(imp, src)[0].loops] == [True]
