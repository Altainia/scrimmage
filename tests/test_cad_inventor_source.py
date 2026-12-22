"""An Inventor export folder (`<name>.scrimmage-inventor/`) as a CAD source of the Part tab."""

import json
import os
import shutil
import time
from pathlib import Path

import numpy as np
import pytest

from scrimmage.assembler.bench_session import SessionError
from scrimmage.assembler.part_files import import_for_source, is_part_target, parts_dir_for
from scrimmage.assembler.part_session import open_part
from scrimmage.cad.inventor_materials import part_tab_material
from scrimmage.cad.mass import MATERIALS
from scrimmage.cad.settings import new_import, read_import, reimport
from scrimmage.cad.source import load_source
from inventor_helpers import RECORDED

DATA = RECORDED


@pytest.fixture(autouse=True)
def _no_team_folders(tmp_path, monkeypatch):
    monkeypatch.delenv("SCRIMMAGE_CAD", raising=False)
    monkeypatch.delenv("SCRIMMAGE_CODE", raising=False)
    monkeypatch.setenv("SCRIMMAGE_FOLDERS", str(tmp_path / "folders.json"))


def _copy(name: str, tmp_path: Path) -> Path:
    dest = tmp_path / "cad" / f"{name}.scrimmage-inventor"
    shutil.copytree(DATA / f"{name}.scrimmage-inventor", dest)
    return dest


def _edit_json(folder: Path, fn) -> None:
    path = folder / "inventor.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    fn(raw)
    path.write_text(json.dumps(raw, indent=1), encoding="utf-8", newline="\n")


def _signed_volume(v, f) -> float:
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6)


def test_load_inventor_source():
    src = load_source(DATA / "flywheel.scrimmage-inventor")
    assert src.kind == "inventor" and src.inventor is not None
    assert {p.key for p in src.pieces} == {p.key for p in src.inventor.pieces if p.mesh}
    assert src.units == "m" and len(src.pieces) == 6
    # each piece is its part mesh moved by its transform: arm's Arm:1 sits 0.02 m up
    arm = load_source(DATA / "arm.scrimmage-inventor")
    a = next(p for p in arm.pieces if p.key == "Arm:1")
    assert a.name == "Arm" and a.group == () and a.v[:, 2].min() == pytest.approx(0.02, abs=1e-6)
    assert a.v.dtype == np.float64 and a.f.dtype == np.int32


def test_load_inventor_reads_each_mesh_once(monkeypatch):
    """Pieces sharing a part mesh (the flywheel's two spacers) read and weld it once."""
    from scrimmage.cad import source
    real, read = source.read_mesh, []

    def counted(exp, ep):
        read.append(ep.mesh)
        return real(exp, ep)
    monkeypatch.setattr(source, "read_mesh", counted)
    src = load_source(DATA / "flywheel.scrimmage-inventor")
    assert sorted(read) == sorted({p.mesh for p in src.inventor.pieces if p.mesh}) and len(src.pieces) == 6
    s1, s2 = (p for p in src.pieces if p.key in ("Spacer:1", "Spacer:2"))
    assert s1.f is not s2.f and s1.v is not s2.v


def test_load_inventor_source_groups():
    src = load_source(DATA / "tiny.scrimmage-inventor")
    assert src.groups == ["Arm Assy:1"]
    assert next(p for p in src.pieces if p.key == "Arm Assy:1/Arm:1").group == ("Arm Assy:1",)


def test_part_tab_material():
    for name in ("Aluminum 6061", "Aluminum 6061-T6", "Aluminum-6061"):
        assert part_tab_material(name) == "aluminum"
    for name in ("Steel", "Steel, Mild", "Stainless Steel"):
        assert part_tab_material(name) == "steel"
    assert part_tab_material("Polycarbonate") == "polycarbonate"
    assert part_tab_material("HDPE") == "hdpe"
    assert part_tab_material("Nylon") == "nylon"
    assert part_tab_material("PLA") == "pla"
    for name in ("Generic", "Default", None, "", "Unobtainium", "ABS Plastic"):
        assert part_tab_material(name) is None
    from scrimmage.cad import inventor_materials
    assert set(inventor_materials.TABLE.values()) <= set(MATERIALS)


def test_new_import_materials_and_frame(tmp_path):
    src = load_source(DATA / "flywheel.scrimmage-inventor")
    imp = new_import(src, "flywheel", DATA / "flywheel.scrimmage-inventor", tmp_path)
    ps = imp.pieces
    assert ps["Frame:1"].material == "aluminum"
    assert ps["Shaft:1"].material == "steel"
    assert ps["Spacer:1"].material is None and ps["Spacer:1"].custom_density is None     # Generic: still guessed
    # ABS has no Part tab material: its own density, as a custom one
    assert ps["Wheel:1"].material == "custom" and ps["Wheel:1"].custom_density == pytest.approx(1060)
    assert imp.frame.up == "+y" and imp.frame.front != "+y"
    assert imp.units == "m"


def test_part_name_from_assembly(tmp_path):
    folder = _copy("tiny", tmp_path)
    shutil.move(folder, tmp_path / "cad" / "renamed.scrimmage-inventor")
    folder = tmp_path / "cad" / "renamed.scrimmage-inventor"
    path = import_for_source(folder, tmp_path / "parts")
    assert path.name == "Tiny.import.toml"
    s = open_part(folder, 0)
    try:
        assert s.path == (tmp_path / "cad" / "parts" / "Tiny.import.toml").resolve()
        assert s.imp.name == "Tiny" and "Tiny" in s.imp.parts
        # a second open finds the same import file
        assert import_for_source(folder, tmp_path / "cad" / "parts") == s.path
    finally:
        s.close()


def test_mass_override_kept(tmp_path):
    src = load_source(DATA / "flywheel.scrimmage-inventor")
    imp = new_import(src, "flywheel", DATA / "flywheel.scrimmage-inventor", tmp_path)
    assert imp.pieces["Pulley:1"].mass == pytest.approx(0.1)
    assert imp.pieces["Frame:1"].mass is None


def test_source_missing_mesh_is_problem(tmp_path):
    folder = _copy("arm", tmp_path)

    def drop(raw):
        raw["pieces"][1]["mesh"] = None
    _edit_json(folder, drop)
    (folder / "meshes" / "Arm.stl").unlink()
    src = load_source(folder)
    assert [p.key for p in src.pieces] == ["Base:1"]
    assert any("Arm:1" in line for line in src.inventor.problems)
    # the Part tab still opens on it
    s = open_part(folder, 0)
    try:
        assert s.read_only_reason is None and list(s.imp.pieces) == ["Base:1"]
        assert any("Arm:1" in line for line in s.src.inventor.problems)
    finally:
        s.close()


def test_source_missing_mesh_problem_not_repeated(tmp_path):
    folder = _copy("arm", tmp_path)

    def drop(raw):
        raw["pieces"][1]["mesh"] = None
        raw["problems"] = ["Arm:1: the part has no solid body, so it has no mesh"]
    _edit_json(folder, drop)
    src = load_source(folder)
    assert sum("Arm:1" in line for line in src.inventor.problems) == 1


def test_mirrored_piece_positive_volume():
    src = load_source(DATA / "mirrored.scrimmage-inventor")
    flipped = [p for p in src.inventor.pieces if np.linalg.det(p.transform[:3, :3]) < 0]
    assert [p.key for p in flipped] == ["Bracket:2"]
    pieces = {p.key: p for p in src.pieces}
    v1 = _signed_volume(pieces["Bracket:1"].v, pieces["Bracket:1"].f)
    v2 = _signed_volume(pieces["Bracket:2"].v, pieces["Bracket:2"].f)
    assert v1 > 0 and v2 > 0 and v2 == pytest.approx(v1, rel=1e-6)
    # the mirror really is a mirror: Bracket:2's x runs the other way
    assert pieces["Bracket:2"].v[:, 0].max() == pytest.approx(0.1, abs=1e-6)


def test_parts_dir_cad_folder(monkeypatch, tmp_path):
    folder = _copy("arm", tmp_path)
    assert parts_dir_for(folder) == folder.parent / "parts"
    team = tmp_path / "team cad"
    monkeypatch.setenv("SCRIMMAGE_CAD", str(team))
    assert parts_dir_for(folder) == team / "parts"


def test_part_tab_tips_setting_the_cad_folder(monkeypatch, tmp_path):
    """Spec, Into the Part tab: with no CAD team folder set, an Inventor part's files go beside the assembly and the
    Part tab shows a one-line tip on setting the CAD folder; with one set, no tip."""
    folder = _copy("arm", tmp_path)
    s = open_part(folder, 0)
    try:
        assert s.state()["cad_folder_tip"] is True
    finally:
        s.close()
    monkeypatch.setenv("SCRIMMAGE_CAD", str(tmp_path / "team cad"))
    s = open_part(folder, 0, parts_dir_for(folder))
    try:
        assert s.state()["cad_folder_tip"] is False
    finally:
        s.close()


def test_export_folder_is_a_part_target(tmp_path):
    folder = _copy("arm", tmp_path)
    assert is_part_target(folder)
    from scrimmage.assembler.server_common import classify
    assert classify(folder) == "import"


def _wait(pred, timeout=10.0):
    end = time.monotonic() + timeout
    while not pred():
        assert time.monotonic() < end
        time.sleep(0.05)


def _send_arm2(folder: Path) -> None:
    """Inventor sending the arm again, now with a second arm (Arm:2) beside the first."""
    def add(raw):
        arm = dict(raw["pieces"][1])
        arm["key"] = "Arm:2"
        tr = list(arm["transform"])
        tr[3] = 0.3
        arm["transform"] = tr
        raw["pieces"].append(arm)
    _edit_json(folder, add)


def _idle(s):
    _wait(lambda: s._gen == s._built_gen and s._build["state"] != "building", 30.0)
    return s._build


def test_open_reimports_when_export_newer(tmp_path):      # Review Focus 3
    folder = _copy("arm", tmp_path)
    s1 = open_part(folder, 0)
    s2 = None
    try:
        body = next(iter(s1.imp.bodies))
        st = s1.state()
        code, _ = s1.edit({"version": st["version"], "op": "set_mass", "args": {"body": body, "kg": 1.25}})
        assert code == 200
        v0 = s1.state()["version"]
        _send_arm2(folder)

        s2 = open_part(folder, 100)
        assert s2.path == s1.path
        assert "Arm:2" in s2.imp.pieces and "Arm:2" in {p.key for p in s2.src.pieces}
        assert s2.imp.bodies[body].mass == 1.25
        assert read_import(s2.path).bodies[body].mass == 1.25
        # the open tab follows the import file: its version moves on, and an edit made on the old one is refused.
        # Wait for Arm:2 itself, not any change: a build's record saved before the re-import (this tab's or the new
        # one's, with the old pieces) is a change the tab follows first
        def has_arm2():
            with s1._lock:
                return "Arm:2" in s1.imp.pieces
        _wait(has_arm2)
        with s1._lock:
            assert s1._changed_at > v0
            assert "Arm:2" in {p.key for p in s1.src.pieces}     # its geometry too, not only the settings
        with pytest.raises(SessionError) as e:
            s1.edit({"version": v0, "op": "set_mass", "args": {"body": body, "kg": 2.0}})
        assert e.value.status == 409
        # both build the new export, without a stale source's complaint
        for s in (s1, s2):
            assert _idle(s) == {"state": "idle", "message": None}
            assert "Arm:2" in {p["key"] for p in s.state()["pieces"]}
    finally:
        s1.close()
        if s2 is not None:
            s2.close()


def test_open_reimports_when_export_newer_after_a_builds_record(tmp_path, monkeypatch):
    """The same, when a build's record (with the old pieces) is saved before the re-import lands, as on a slow
    runner: the open tab follows that change first, then the re-import's."""
    from scrimmage.assembler import part_session as ps
    build, reimport = ps.build_parts, ps.PartSession.reimport
    monkeypatch.setattr(ps, "build_parts", lambda *a, **k: (time.sleep(0.3), build(*a, **k))[1])

    def late(self, *a, **k):
        time.sleep(1.0)
        return reimport(self, *a, **k)
    monkeypatch.setattr(ps.PartSession, "reimport", late)
    test_open_reimports_when_export_newer(tmp_path)


def _held_while_another_writes(monkeypatch, path: Path, which: int, mass: float, body_of=None):
    """os.replace onto `path` refused (PermissionError, as Windows does while another tab reads the file) on its
    `which`-th try, and meanwhile another tab writes the import file with a body's mass set to `mass`."""
    from scrimmage.cad import settings
    real, tries = settings.os.replace, []

    def replace(a, b):
        if Path(b) == path:
            tries.append(b)
            if len(tries) == which:
                newer = read_import(path)
                newer.bodies[body_of or next(iter(newer.bodies))].mass = mass
                tmp = path.with_name(path.name + ".other.tmp")
                tmp.write_text(settings.dumps_import(newer), encoding="utf-8", newline="\n")
                real(tmp, path)
                raise PermissionError(13, "Access is denied")
        real(a, b)
    monkeypatch.setattr(settings.os, "replace", replace)
    return tries


def test_a_stale_edit_save_does_not_clobber_a_newer_file(tmp_path, monkeypatch):
    """The save is conditional: an edit whose save waits out a held file, while another tab writes the import file,
    is refused (409) and the newer file kept; the session follows the newer file."""
    folder = _copy("arm", tmp_path)
    s1 = open_part(folder, 0)
    try:
        _idle(s1)
        body = next(iter(s1.imp.bodies))
        _held_while_another_writes(monkeypatch, s1.path, 1, 3.0, body)
        with pytest.raises(SessionError) as e:
            s1.edit({"version": s1.state()["version"], "op": "set_mass", "args": {"body": body, "kg": 2.0}})
        assert e.value.status == 409
        assert read_import(s1.path).bodies[body].mass == 3.0
        with s1._lock:
            assert s1.imp.bodies[body].mass == 3.0
    finally:
        s1.close()


def test_a_stale_build_save_does_not_clobber_a_newer_file(tmp_path, monkeypatch):
    """The build worker's save of its `written` record, held while another tab writes the import file, keeps the other
    tab's settings and puts the record on them."""
    folder = _copy("arm", tmp_path)
    path = import_for_source(folder, parts_dir_for(folder))
    tries = _held_while_another_writes(monkeypatch, path, 2, 3.0)     # 1: the new import, 2: the build's record
    s1 = open_part(folder, 0)
    try:
        assert _idle(s1) == {"state": "idle", "message": None}
        _wait(lambda: len(tries) >= 3)
        on_disk = read_import(s1.path)
        assert next(iter(on_disk.bodies.values())).mass == 3.0 and on_disk.written
    finally:
        s1.close()


def test_export_sent_while_a_tab_is_open_reimports_on_next_open(tmp_path):
    folder = _copy("arm", tmp_path)
    s1 = open_part(folder, 0)
    try:
        _send_arm2(folder)
        # the student keeps editing in the open tab, so the import file is saved after the send
        body = next(iter(s1.imp.bodies))
        code, _ = s1.edit({"version": s1.state()["version"], "op": "set_mass", "args": {"body": body, "kg": 0.75}})
        assert code == 200
        _idle(s1)
        assert s1.path.stat().st_mtime_ns > (folder / "inventor.json").stat().st_mtime_ns
    finally:
        s1.close()
    s2 = open_part(folder, 0)
    try:
        assert "Arm:2" in s2.imp.pieces and s2.imp.bodies[body].mass == 0.75
        assert read_import(s2.path).export == s2.src.stamp is not None
    finally:
        s2.close()


def test_open_does_not_reimport_an_unchanged_export(tmp_path):
    folder = _copy("arm", tmp_path)
    s1 = open_part(folder, 0)
    _idle(s1)
    s1.close()
    assert read_import(s1.path).export is not None
    before = s1.path.stat().st_mtime_ns
    os.utime(folder / "inventor.json")      # touched, not sent again
    s2 = open_part(folder, 0)
    try:
        assert s2.path.stat().st_mtime_ns == before and not s2._messages
    finally:
        s2.close()


def test_import_file_export_stamp_round_trips(tmp_path):
    from scrimmage.cad.settings import ImportFile, dumps_import, write_import
    from scrimmage.cad.source import export_stamp
    folder = _copy("arm", tmp_path)
    src = load_source(folder)
    imp = new_import(src, "arm", folder, tmp_path)
    assert imp.export == src.stamp == export_stamp(folder)
    path = tmp_path / "arm.import.toml"
    write_import(imp, path)
    assert read_import(path).export == imp.export
    # an import file from before the stamp still loads; it has none (so the next open re-imports once)
    imp.export = None
    assert "export" not in dumps_import(imp)
    write_import(imp, path)
    assert read_import(path).export is None
    with pytest.raises(Exception):
        ImportFile.from_dict({**imp.to_dict(), "import": {**imp.to_dict()["import"], "export": 3}})


def test_reimport_matches_by_key(tmp_path):
    folder = _copy("arm", tmp_path)
    src = load_source(folder)
    imp = new_import(src, "arm", folder, tmp_path)
    imp.pieces["Arm:1"].material = "nylon"
    imp.pieces["Arm:1"].mass = 0.5

    def move(raw):
        tr = list(raw["pieces"][1]["transform"])
        tr[3] += 0.07
        tr[7] -= 0.02
        raw["pieces"][1]["transform"] = tr
    _edit_json(folder, move)
    moved = load_source(folder)
    out, msgs = reimport(imp, moved)
    assert out.pieces["Arm:1"].material == "nylon" and out.pieces["Arm:1"].mass == 0.5
    assert out.pieces["Arm:1"].body == imp.pieces["Arm:1"].body
    assert not msgs


def _edit_parts_dir(monkeypatch, argv):
    """The parts_dir `scrimmage edit` gives the App for `argv` (the App stops it before it serves)."""
    import scrimmage.__main__ as cli
    from scrimmage.assembler import server
    from scrimmage.cad import CadError
    seen = {}

    class FakeApp:
        def __init__(self, path, open_browser=True, port=None, parts_dir=None):
            seen["path"], seen["parts_dir"] = path, parts_dir

        def start(self):
            raise CadError("stop here")
    monkeypatch.setattr(server, "App", FakeApp)
    with pytest.raises(SystemExit):
        cli.main(["edit", *argv, "--no-browser"])
    return seen["parts_dir"]


def test_edit_takes_an_export_folder(monkeypatch, tmp_path):
    folder = _copy("arm", tmp_path)
    assert _edit_parts_dir(monkeypatch, [str(folder)]) == folder.resolve().parent / "parts"
    team = tmp_path / "team"
    monkeypatch.setenv("SCRIMMAGE_CAD", str(team))
    assert _edit_parts_dir(monkeypatch, [str(folder)]) == team / "parts"
    robot = tmp_path / "bot" / "robot.toml"
    robot.parent.mkdir()
    robot.write_text("", encoding="utf-8")
    assert _edit_parts_dir(monkeypatch, [str(folder), "--robot", str(robot)]) == robot.resolve().parent / "parts"
