"""The rule both Inventor buttons share (inventor/Scrimmage.Inventor.Common): the team's CAD folder as Scrimmage reads
it, an assembly's identity, and where its export goes. Run through the console exporter's hidden subcommands
(`--cad`, `--set-cad`, `--identity`, `--place`, `--occupant`), which never touch Inventor.

Every run gets its own folders.json and cache folder in tmp_path; the user's real ones are never read or written."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from scrimmage import teamfolders

ROOT = Path(__file__).resolve().parent.parent
EXPORTER = ROOT / "inventor" / "dist" / "ScrimmageInventorExport.exe"

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="the Inventor exporter runs on Windows only")


def _env(tmp_path: Path, **extra: str | None) -> dict:
    env = dict(os.environ)
    env["SCRIMMAGE_FOLDERS"] = str(tmp_path / "folders.json")
    env["SCRIMMAGE_CACHE"] = str(tmp_path / "cache")
    env.pop("SCRIMMAGE_CAD", None)
    for k, v in extra.items():
        if v is None:
            env.pop(k, None)
        else:
            env[k] = v
    return env


def run(tmp_path: Path, *args: str, env: dict | None = None) -> dict:
    assert EXPORTER.is_file(), f"{EXPORTER} is missing: run tools/build_inventor.py"
    r = subprocess.run([str(EXPORTER), *args], capture_output=True, encoding="utf-8", timeout=60,
                       env=env if env is not None else _env(tmp_path))
    assert r.returncode == 0, f"exit {r.returncode}\nstdout: {r.stdout}\nstderr: {r.stderr}"
    return json.loads(r.stdout)


def _store(tmp_path: Path) -> Path:
    return tmp_path / "folders.json"


def _cad(tmp_path: Path, cad: Path) -> None:
    _store(tmp_path).write_text(json.dumps({"cad": str(cad)}), encoding="utf-8")


def test_cad_unset_when_no_file(tmp_path):
    assert run(tmp_path, "--cad") == {"cad": None, "env": False}


@pytest.mark.parametrize("text", ["not json", "[1]", '{"cad": 3}', '{"cad": ""}'])
def test_cad_bad_file_is_unset(tmp_path, text):
    _store(tmp_path).write_text(text, encoding="utf-8")
    assert run(tmp_path, "--cad") == {"cad": None, "env": False}


def test_set_cad_keeps_other_keys(tmp_path):
    _store(tmp_path).write_text(json.dumps({"code": "C:/c", "n": 3}), encoding="utf-8")
    assert run(tmp_path, "--set-cad", "D:\\Team CAD") == {"cad": "D:\\Team CAD"}
    assert json.loads(_store(tmp_path).read_text(encoding="utf-8")) == {"code": "C:/c", "cad": "D:\\Team CAD"}
    assert run(tmp_path, "--cad") == {"cad": "D:\\Team CAD", "env": False}
    assert run(tmp_path, "--set-cad", "") == {"cad": None}
    assert json.loads(_store(tmp_path).read_text(encoding="utf-8")) == {"code": "C:/c"}
    assert [p.name for p in tmp_path.iterdir()] == ["folders.json"]      # no temp file left behind


def test_set_cad_makes_the_store_folder(tmp_path):
    env = _env(tmp_path, SCRIMMAGE_FOLDERS=str(tmp_path / "new" / "folders.json"))
    assert run(tmp_path, "--set-cad", "D:\\CAD", env=env) == {"cad": "D:\\CAD"}
    assert json.loads((tmp_path / "new" / "folders.json").read_text(encoding="utf-8")) == {"cad": "D:\\CAD"}


def test_cad_env_wins(tmp_path):
    _cad(tmp_path, Path("D:/filed"))
    env = _env(tmp_path, SCRIMMAGE_CAD="E:\\from env")
    assert run(tmp_path, "--cad", env=env) == {"cad": "E:\\from env", "env": True}


def test_cad_home_expanded(tmp_path):
    _store(tmp_path).write_text(json.dumps({"cad": "~/Team CAD"}), encoding="utf-8")
    env = _env(tmp_path, USERPROFILE=str(tmp_path / "home"))
    assert run(tmp_path, "--cad", env=env)["cad"] == str(tmp_path / "home" / "Team CAD")


def test_cache_folder_rule(tmp_path):
    """Without SCRIMMAGE_FOLDERS the store is folders.json in the cache folder: SCRIMMAGE_CACHE, else an old
    ~/.cache/scrimmage while there's no %LOCALAPPDATA%\\scrimmage, else %LOCALAPPDATA%\\scrimmage."""
    home, local = tmp_path / "home", tmp_path / "local"
    env = _env(tmp_path, SCRIMMAGE_FOLDERS=None, SCRIMMAGE_CACHE=None, USERPROFILE=str(home), LOCALAPPDATA=str(local))
    assert run(tmp_path, "--cad", env=env)["cad"] is None
    (home / ".cache" / "scrimmage").mkdir(parents=True)
    (home / ".cache" / "scrimmage" / "folders.json").write_text('{"cad": "D:\\\\old"}', encoding="utf-8")
    assert run(tmp_path, "--cad", env=env)["cad"] == "D:\\old"
    (local / "scrimmage").mkdir(parents=True)
    (local / "scrimmage" / "folders.json").write_text('{"cad": "D:\\\\new"}', encoding="utf-8")
    assert run(tmp_path, "--cad", env=env)["cad"] == "D:\\new"
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "folders.json").write_text('{"cad": "D:\\\\cache"}', encoding="utf-8")
    assert run(tmp_path, "--cad", env=dict(env, SCRIMMAGE_CACHE=str(cache)))["cad"] == "D:\\cache"


def test_python_reads_what_csharp_wrote(tmp_path, monkeypatch):
    monkeypatch.setenv("SCRIMMAGE_FOLDERS", str(_store(tmp_path)))
    monkeypatch.delenv("SCRIMMAGE_CAD", raising=False)
    teamfolders.set_folder("code", tmp_path / "code")
    cad = tmp_path / "Team CAD ä"
    run(tmp_path, "--set-cad", str(cad))
    assert teamfolders.folders() == {"cad": cad, "code": tmp_path / "code"}


def test_csharp_reads_what_python_wrote(tmp_path, monkeypatch):
    monkeypatch.setenv("SCRIMMAGE_FOLDERS", str(_store(tmp_path)))
    monkeypatch.delenv("SCRIMMAGE_CAD", raising=False)
    cad = tmp_path / "Team CAD ä"
    teamfolders.set_folder("cad", cad)
    assert run(tmp_path, "--cad") == {"cad": str(cad), "env": False}


def _asm(folder: Path, name: str = "Arm.iam") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(b"")
    return folder / name


def test_place_beside_without_cad(tmp_path):
    asm = _asm(tmp_path / "Robot")
    out = run(tmp_path, "--place", str(asm))
    assert out == {"folder": str(tmp_path / "Robot" / "Arm.scrimmage-inventor"), "kind": "beside",
                   "identity": str(asm).lower()}


def test_place_beside_when_inside_cad(tmp_path):
    root = tmp_path / "T" / "CAD"
    asm = _asm(root / "Sub")
    # the CAD folder as a teammate typed it: other case, "/" separators, a trailing one
    _store(tmp_path).write_text(json.dumps({"cad": str(root).upper().replace("\\", "/") + "/"}), encoding="utf-8")
    out = run(tmp_path, "--place", str(asm).lower())
    assert out["kind"] == "beside"
    assert Path(out["folder"]) == Path(str(asm).lower()).parent / "arm.scrimmage-inventor"
    assert out["identity"] == "{cad}/sub/arm.iam"


def test_place_in_cad_inventor_folder(tmp_path):
    cad = tmp_path / "CAD"
    cad.mkdir()
    asm = _asm(tmp_path / "Desktop" / "Robot")
    _cad(tmp_path, cad)
    out = run(tmp_path, "--place", str(asm))
    assert out == {"folder": str(cad / "Inventor" / "Arm.scrimmage-inventor"), "kind": "cad",
                   "identity": str(asm).lower()}


def test_place_cad_missing(tmp_path):
    asm = _asm(tmp_path / "Robot")
    _cad(tmp_path, tmp_path / "unplugged")
    out = run(tmp_path, "--place", str(asm))
    assert out == {"folder": str(tmp_path / "Robot" / "Arm.scrimmage-inventor"), "kind": "cad-missing",
                   "identity": str(asm).lower()}


def test_identity_relative_inside_cad(tmp_path):
    cad = tmp_path / "CAD"
    asm = _asm(cad / "Sub", "R&D Träger.iam")
    _cad(tmp_path, cad)
    assert run(tmp_path, "--identity", str(asm)) == {"identity": "{cad}/sub/r&d träger.iam"}


def test_identity_full_path_outside_cad(tmp_path):
    cad = tmp_path / "CAD"
    cad.mkdir()
    _cad(tmp_path, cad)
    asm = tmp_path / "CAD2" / "Arm.iam"            # a sibling whose name starts like the CAD folder's is outside it
    assert run(tmp_path, "--identity", str(asm)) == {"identity": str(asm).lower()}
    assert run(tmp_path, "--identity", str(cad)) == {"identity": str(cad).lower()}


def _export(folder: Path, assembly_file: str | None, identity: str | None = None) -> Path:
    folder.mkdir(parents=True)
    asm = {"name": "x"}
    if assembly_file is not None:
        asm["file"] = assembly_file
    if identity is not None:
        asm["identity"] = identity
    (folder / "inventor.json").write_text(json.dumps({"format": 1, "assembly": asm}), encoding="utf-8")
    return folder


def test_occupant_free_same_other(tmp_path):
    cad = tmp_path / "CAD"
    cad.mkdir()
    _cad(tmp_path, cad)
    asm = str(tmp_path / "Robot" / "Arm.iam")
    assert run(tmp_path, "--occupant", str(tmp_path / "none"), asm) == {"kind": "free", "other": None}
    (tmp_path / "plain").mkdir()
    (tmp_path / "plain" / "notes.txt").write_text("x", encoding="utf-8")
    assert run(tmp_path, "--occupant", str(tmp_path / "plain"), asm) == {"kind": "free", "other": None}
    same = _export(tmp_path / "same", asm.upper())
    assert run(tmp_path, "--occupant", str(same), asm) == {"kind": "same", "other": None}
    other_file = str(tmp_path / "Robot2" / "Arm.iam")
    other = _export(tmp_path / "other", other_file)
    assert run(tmp_path, "--occupant", str(other), asm) == {"kind": "other", "other": other_file}


def test_occupant_same_by_recorded_identity_from_a_teammates_sync_path(tmp_path):
    """A teammate exported the same synced assembly from their own sync path: its recorded identity matches."""
    cad = tmp_path / "Mine" / "CAD"
    cad.mkdir(parents=True)
    _cad(tmp_path, cad)
    theirs = _export(tmp_path / "exp", r"C:\Users\Bob\OneDrive\CAD\Sub\Arm.iam", "{cad}/sub/arm.iam")
    assert run(tmp_path, "--occupant", str(theirs), str(cad / "Sub" / "Arm.iam")) == {"kind": "same", "other": None}
    other = _export(tmp_path / "exp2", str(cad / "Sub" / "Arm.iam"), "{cad}/sub/leg.iam")   # the identity decides
    assert run(tmp_path, "--occupant", str(other), str(cad / "Sub" / "Arm.iam")) == {
        "kind": "other", "other": str(cad / "Sub" / "Arm.iam")}


def test_occupant_falls_back_to_the_file_without_identity(tmp_path):
    cad = tmp_path / "CAD"
    cad.mkdir()
    _cad(tmp_path, cad)
    asm = cad / "Sub" / "Arm.iam"
    old = _export(tmp_path / "old", str(asm).upper())
    assert run(tmp_path, "--occupant", str(old), str(asm)) == {"kind": "same", "other": None}
    elsewhere = str(tmp_path / "Elsewhere" / "Arm.iam")
    old2 = _export(tmp_path / "old2", elsewhere)
    assert run(tmp_path, "--occupant", str(old2), str(asm)) == {"kind": "other", "other": elsewhere}


@pytest.mark.parametrize("recorded", ["arm.iam", "Sub/Arm.iam", "", None])
def test_occupant_relative_or_empty_file_without_identity_is_other(tmp_path, monkeypatch, recorded):
    monkeypatch.chdir(tmp_path)          # "arm.iam" would be tmp_path/arm.iam if it were read against the cwd
    exp = _export(tmp_path / "rec", recorded)
    out = run(tmp_path, "--occupant", str(exp), str(tmp_path / "arm.iam"))
    assert out["kind"] == "other"
    assert out["other"] == (recorded or None)


@pytest.mark.parametrize("args", [["--cad", "x"], ["--set-cad"], ["--identity"], ["--place", "a", "b"],
                                  ["--occupant", "a"], ["--find-scrimmage"], ["--nope", "x", "y"]])
def test_bad_use_is_exit_2_with_one_line(tmp_path, args):
    r = subprocess.run([str(EXPORTER), *args], capture_output=True, encoding="utf-8", timeout=60, env=_env(tmp_path))
    assert r.returncode == 2
    assert r.stdout == ""
    assert len(r.stderr.strip().splitlines()) == 1


def test_place_unparseable_cad_is_missing(tmp_path):
    """A CAD folder Windows can't read as a path (here a NUL in it) is treated as missing: the button asks."""
    asm = _asm(tmp_path / "Robot")
    _store(tmp_path).write_text(json.dumps({"cad": "D:\\Team\u0000CAD"}), encoding="utf-8")
    out = run(tmp_path, "--place", str(asm))
    assert out["kind"] == "cad-missing"
    assert out["folder"] == str(tmp_path / "Robot" / "Arm.scrimmage-inventor")


def _find(tmp_path: Path, addin: Path) -> dict:
    empty = tmp_path / "empty-path"
    empty.mkdir(exist_ok=True)
    return run(tmp_path, "--find-scrimmage", str(addin), env=_env(tmp_path, PATH=str(empty)))


@pytest.mark.parametrize("text", ["[]", '"x"', "null", "3", "not json", '{"scrimmage": 3}', "{}"])
def test_find_scrimmage_bad_settings_is_not_found(tmp_path, text):
    """The add-in looks for Scrimmage as Inventor loads it (to show Send to Scrimmage): a settings.json it can't use,
    even one whose root isn't an object, means "not found", never an exception into Inventor."""
    addin = tmp_path / "Contents"
    addin.mkdir()
    (addin / "settings.json").write_text(text, encoding="utf-8")
    assert _find(tmp_path, addin) == {"scrimmage": None}


def test_find_scrimmage_from_settings(tmp_path):
    exe = tmp_path / "venv" / "Scripts" / "scrimmage.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    addin = tmp_path / "Contents"
    addin.mkdir()
    (addin / "settings.json").write_text(json.dumps({"scrimmage": str(exe)}), encoding="utf-8")
    assert _find(tmp_path, addin) == {"scrimmage": str(exe)}
    assert _find(tmp_path, tmp_path / "no such folder") == {"scrimmage": None}
