"""Choices follow a moved Inventor export (spec: Choices follow a moved export): an import file records its
assembly's identity (`assembly` in [import]); when no import file names an export, one with the same identity is
adopted (copied in from parts\\ beside the assembly when the CAD folder was set later), its source rewritten.

Every test has its own folders.json and cache folder in tmp_path; the user's real ones are never read or written."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from scrimmage.assembler.part_files import assembly_identity, find_import_for_export, part_path
from scrimmage.assembler.part_session import open_part
from scrimmage.cad.settings import ImportFile, dumps_import, read_import, write_import
from inventor_helpers import EXPORTER, RECORDED


@pytest.fixture(autouse=True)
def _folders(tmp_path, monkeypatch):
    monkeypatch.delenv("SCRIMMAGE_CAD", raising=False)
    monkeypatch.delenv("SCRIMMAGE_CODE", raising=False)
    monkeypatch.setenv("SCRIMMAGE_FOLDERS", str(tmp_path / "folders.json"))
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path / "cache"))


def _export(dest: Path, asm_file: Path | None, identity: str | None = None) -> Path:
    """The recorded arm export copied to `dest`, its assembly file `asm_file` (and recorded identity)."""
    shutil.copytree(RECORDED / "arm.scrimmage-inventor", dest)
    path = dest / "inventor.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["assembly"] = {"name": "Arm", "file": "" if asm_file is None else str(asm_file)}
    if identity is not None:
        raw["assembly"]["identity"] = identity
    path.write_text(json.dumps(raw, indent=1), encoding="utf-8", newline="\n")
    return dest


def _open(folder: Path):
    s = open_part(folder, 0)
    try:
        assert s.imp is not None, s.read_only_reason
        return s.path
    finally:
        s.close()


def _choose_steel(imp_path: Path) -> None:
    imp = read_import(imp_path)
    imp.pieces["Base:1"].material = "steel"
    write_import(imp, imp_path)


def _tree(folder: Path) -> dict:
    return {str(p.relative_to(folder)): (p.read_bytes() if p.is_file() else None) for p in sorted(folder.rglob("*"))}


@pytest.mark.skipif(sys.platform != "win32", reason="the Inventor exporter runs on Windows only")
def test_identity_matches_csharp(tmp_path):
    assert EXPORTER.is_file(), f"{EXPORTER} is missing: run tools/build_inventor.py"
    cad = tmp_path / "CAD"
    cad.mkdir()
    (tmp_path / "folders.json").write_text(json.dumps({"cad": str(cad) + "\\"}), encoding="utf-8")
    env = dict(os.environ, SCRIMMAGE_FOLDERS=str(tmp_path / "folders.json"), SCRIMMAGE_CACHE=str(tmp_path / "cache"))
    env.pop("SCRIMMAGE_CAD", None)
    files = [str(cad / "Sub" / "R&D Träger.iam"),
             str(tmp_path / "cad" / "Sub" / "Arm.IAM").replace("\\", "/"),     # other case, "/" separators
             str(tmp_path / "CAD2" / "Arm.iam")]                                # a sibling: outside
    for f in files:
        r = subprocess.run([str(EXPORTER), "--identity", f], capture_output=True, encoding="utf-8", timeout=60,
                           env=env)
        assert r.returncode == 0, r.stderr
        assert assembly_identity(f, Path(str(cad) + "\\")) == json.loads(r.stdout)["identity"]
    assert assembly_identity(files[0], cad) == "{cad}/sub/r&d träger.iam"
    assert assembly_identity(files[1], cad) == "{cad}/sub/arm.iam"
    assert assembly_identity(files[2], cad) == files[2].lower()
    assert assembly_identity(files[2], None) == files[2].lower()


def _moved_into_cad(tmp_path, monkeypatch, keep_old: bool, drop_key: bool):
    cad = tmp_path / "CAD"
    monkeypatch.setenv("SCRIMMAGE_CAD", str(cad))
    asm = cad / "Robot" / "Arm.iam"
    old = _export(cad / "Robot" / "Arm.scrimmage-inventor", asm)       # an export from before: beside the assembly
    imp_path = _open(old)
    assert imp_path == (cad / "parts" / "Arm.import.toml").resolve()
    assert read_import(imp_path).assembly == "{cad}/robot/arm.iam"
    _choose_steel(imp_path)
    if drop_key:                                                        # an import file from before the key
        imp = read_import(imp_path)
        imp.assembly = None
        write_import(imp, imp_path)
    before = _tree(old)
    if not keep_old:
        shutil.rmtree(old)
    new = _export(cad / "Inventor" / "Arm.scrimmage-inventor", asm, "{cad}/robot/arm.iam")
    assert find_import_for_export(new, cad / "parts") == ((cad / "parts" / "Arm.import.toml"),
                                                           (cad / "parts" / "Arm.import.toml"))
    assert _open(new) == imp_path
    imp = read_import(imp_path)
    assert imp.pieces["Base:1"].material == "steel"
    assert imp.source == "{cad}/Inventor/Arm.scrimmage-inventor"
    assert imp.assembly == "{cad}/robot/arm.iam"
    assert not (cad / "parts" / "Arm_2.import.toml").exists()
    if keep_old:
        assert _tree(old) == before                                     # the old export is left alone
    # opened again: it names this export now
    assert find_import_for_export(new, cad / "parts") == ((cad / "parts" / "Arm.import.toml"), None)


def test_export_moved_into_cad_keeps_choices(tmp_path, monkeypatch):
    _moved_into_cad(tmp_path, monkeypatch, keep_old=False, drop_key=False)


def test_old_export_still_there_still_adopted(tmp_path, monkeypatch):
    # an import file without the key: the identity is read from the export at its recorded source
    _moved_into_cad(tmp_path, monkeypatch, keep_old=True, drop_key=True)


def test_old_file_without_key_and_old_export_gone_not_adopted(tmp_path, monkeypatch):
    cad = tmp_path / "CAD"
    monkeypatch.setenv("SCRIMMAGE_CAD", str(cad))
    asm = cad / "Robot" / "Arm.iam"
    old = _export(cad / "Robot" / "Arm.scrimmage-inventor", asm)
    imp_path = _open(old)
    imp = read_import(imp_path)
    imp.assembly = None
    write_import(imp, imp_path)
    shutil.rmtree(old)
    new = _export(cad / "Inventor" / "Arm.scrimmage-inventor", asm)
    assert find_import_for_export(new, cad / "parts") == (cad / "parts" / "Arm_2.import.toml", None)


def test_cad_set_later_copies_choices(tmp_path, monkeypatch):
    robot = tmp_path / "Robot"
    asm = robot / "Arm.iam"
    old = _export(robot / "Arm.scrimmage-inventor", asm)
    imp_path = _open(old)
    assert imp_path == (robot / "parts" / "Arm.import.toml").resolve()
    _choose_steel(imp_path)
    (robot / "parts" / "Arm.source").mkdir()
    (robot / "parts" / "Arm.source" / "note.txt").write_text("kept", encoding="utf-8")
    beside = _tree(robot / "parts")
    cad = tmp_path / "CAD"
    monkeypatch.setenv("SCRIMMAGE_CAD", str(cad))
    new = _export(cad / "Inventor" / "Arm.scrimmage-inventor", asm, str(asm).lower())
    assert find_import_for_export(new, cad / "parts") == (cad / "parts" / "Arm.import.toml", imp_path)
    got = _open(new)
    assert got == (cad / "parts" / "Arm.import.toml").resolve()
    imp = read_import(got)
    assert imp.pieces["Base:1"].material == "steel"
    assert imp.source == "{cad}/Inventor/Arm.scrimmage-inventor"
    assert imp.assembly == str(asm).lower()
    assert (cad / "parts" / "Arm.source" / "note.txt").read_text(encoding="utf-8") == "kept"
    # the old copy is left alone (the session built nothing there either)
    assert _tree(robot / "parts") == beside


def test_other_assembly_same_name_not_adopted(tmp_path, monkeypatch):
    cad = tmp_path / "CAD"
    monkeypatch.setenv("SCRIMMAGE_CAD", str(cad))
    old = _export(cad / "A" / "Arm.scrimmage-inventor", cad / "A" / "Arm.iam")
    imp_path = _open(old)
    _choose_steel(imp_path)
    shutil.rmtree(old)
    new = _export(cad / "Inventor" / "Arm.scrimmage-inventor", cad / "B" / "Arm.iam")
    got = _open(new)
    assert got == (cad / "parts" / "Arm_2.import.toml").resolve()
    assert read_import(got).assembly == "{cad}/b/arm.iam"
    assert read_import(imp_path).source == "{cad}/A/Arm.scrimmage-inventor"       # the other one untouched


def test_recorded_identity_wins(tmp_path, monkeypatch):
    """A teammate's export of the same synced assembly from their own sync path: the recorded identity matches."""
    cad = tmp_path / "CAD"
    monkeypatch.setenv("SCRIMMAGE_CAD", str(cad))
    old = _export(cad / "Robot" / "Arm.scrimmage-inventor", cad / "Robot" / "Arm.iam")
    imp_path = _open(old)
    shutil.rmtree(old)
    new = _export(cad / "Inventor" / "Arm.scrimmage-inventor", Path("D:/Other Sync/CAD/Robot/Arm.iam"),
                  "{cad}/robot/arm.iam")
    assert _open(new) == imp_path


def test_relative_assembly_file_matches_nothing(tmp_path, monkeypatch):
    cad = tmp_path / "CAD"
    monkeypatch.setenv("SCRIMMAGE_CAD", str(cad))
    old = _export(cad / "Robot" / "Arm.scrimmage-inventor", None)
    imp_path = _open(old)
    assert read_import(imp_path).assembly is None
    shutil.rmtree(old)
    new = _export(cad / "Inventor" / "Arm.scrimmage-inventor", None)
    assert find_import_for_export(new, cad / "parts") == (cad / "parts" / "Arm_2.import.toml", None)


def test_part_path_and_open_agree(tmp_path, monkeypatch):
    robot = tmp_path / "Robot"
    asm = robot / "Arm.iam"
    old = _export(robot / "Arm.scrimmage-inventor", asm)
    assert part_path(old) == (robot / "parts" / "Arm.import.toml").resolve()
    assert not (robot / "parts").exists()                               # side-effect free
    assert _open(old) == part_path(old)
    cad = tmp_path / "CAD"
    monkeypatch.setenv("SCRIMMAGE_CAD", str(cad))
    new = _export(cad / "Inventor" / "Arm.scrimmage-inventor", asm)
    before = part_path(new)
    assert before == (cad / "parts" / "Arm.import.toml").resolve()
    assert not (cad / "parts").exists()                                 # nothing copied by part_path
    assert _open(new) == before
    assert part_path(new) == before


def test_assembly_key_round_trip(tmp_path):
    from scrimmage.cad.source import load_source
    from scrimmage.cad.settings import new_import
    src = load_source(RECORDED / "arm.scrimmage-inventor")
    imp = new_import(src, "arm", RECORDED / "arm.scrimmage-inventor", tmp_path)
    assert imp.assembly is None
    assert "assembly" not in dumps_import(imp)
    path = tmp_path / "arm.import.toml"
    write_import(imp, path)
    assert read_import(path).assembly is None                           # an older file without it loads
    imp.assembly = "{cad}/robot/r&d träger.iam"
    write_import(imp, path)
    assert 'assembly = "{cad}/robot/r&d träger.iam"' in path.read_text(encoding="utf-8")
    assert read_import(path).assembly == "{cad}/robot/r&d träger.iam"
    assert ImportFile.from_dict(imp.to_dict()).assembly == imp.assembly
    d = imp.to_dict()
    d["import"]["assembly"] = 3
    from scrimmage.cad import CadError
    with pytest.raises(CadError):
        ImportFile.from_dict(d)


@pytest.mark.skipif(sys.platform != "win32", reason="a read-only file refuses a rename onto it on Windows only")
def test_read_only_import_file_without_key_opens(tmp_path, monkeypatch):
    """An older import file (no `assembly`) that can't be written: the key is best-effort, the part opens."""
    import stat
    cad = tmp_path / "CAD"
    monkeypatch.setenv("SCRIMMAGE_CAD", str(cad))
    folder = _export(cad / "Inventor" / "Arm.scrimmage-inventor", cad / "Robot" / "Arm.iam")
    imp_path = _open(folder)
    imp = read_import(imp_path)
    imp.assembly = None
    write_import(imp, imp_path)
    os.chmod(imp_path, stat.S_IREAD)
    try:
        s = open_part(folder, 0)
        try:
            assert s.imp is not None and s.read_only_reason is None
            assert s.imp.assembly is None
        finally:
            s.close()
        assert read_import(imp_path).assembly is None
    finally:
        os.chmod(imp_path, stat.S_IREAD | stat.S_IWRITE)


def test_copy_adoption_failing_makes_nothing_and_retries(tmp_path, monkeypatch):
    """Ruling R5: a copy-adoption whose target can't be written leaves no new import file (which would name this
    export and orphan the choices for good): the part is read-only saying why; a later open adopts."""
    from scrimmage.assembler import part_session
    robot = tmp_path / "Robot"
    asm = robot / "Arm.iam"
    old = _export(robot / "Arm.scrimmage-inventor", asm)
    imp_path = _open(old)
    _choose_steel(imp_path)
    cad = tmp_path / "CAD"
    monkeypatch.setenv("SCRIMMAGE_CAD", str(cad))
    new = _export(cad / "Inventor" / "Arm.scrimmage-inventor", asm)
    target = cad / "parts" / "Arm.import.toml"
    real = part_session.write_import

    def refuse(imp, path, unchanged=None):
        if Path(path) == target:
            raise PermissionError(13, "Access is denied")
        return real(imp, path, unchanged)
    monkeypatch.setattr(part_session, "write_import", refuse)
    s = open_part(new, 0)
    try:
        assert s.imp is None
        why = s.read_only_reason
        assert why is not None and str(imp_path) in why and "couldn't be brought over" in why
        assert "Access is denied" in why
        with pytest.raises(part_session.SessionError) as e:
            s._writable({"version": s.version})
        assert e.value.status == 409
    finally:
        s.close()
    assert not target.exists()
    assert not (cad / "parts" / "Arm_2.import.toml").exists()
    monkeypatch.setattr(part_session, "write_import", real)
    assert _open(new) == target.resolve()
    imp = read_import(target)
    assert imp.pieces["Base:1"].material == "steel"
    assert imp.source == "{cad}/Inventor/Arm.scrimmage-inventor"
