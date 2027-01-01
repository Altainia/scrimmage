"""`scrimmage inventor` (scrimmage/inventor_tools.py): install, uninstall and export, with no Inventor needed.

Nothing here touches the real %APPDATA% or Program Files: installs go into tmp_path and Program Files is a folder
made in tmp_path."""
import json
import re
import subprocess
import sys
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from scrimmage import inventor_tools
from scrimmage.__main__ import main

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "inventor" / "dist"
ADDIN_SRC = ROOT / "inventor" / "Scrimmage.Inventor.AddIn"

windows = pytest.mark.skipif(sys.platform != "win32", reason="Inventor add-ins install on Windows only")


def _program_files(tmp_path: Path, *years: int) -> Path:
    pf = tmp_path / "Program Files"
    for y in years:
        (pf / "Autodesk" / f"Inventor {y}").mkdir(parents=True)
    return pf


def test_find_inventor_newest_supported(tmp_path):
    assert inventor_tools.find_inventor(tmp_path / "nothing") is None
    pf = _program_files(tmp_path, 2024, 2025, 2027)
    (pf / "Autodesk" / "Inventor Viewer 2028").mkdir()
    assert inventor_tools.find_inventor(pf) == pf / "Autodesk" / "Inventor 2027"
    assert inventor_tools.find_inventor(_program_files(tmp_path / "old", 2023, 2024)) is None


@windows
def test_install_writes_bundle_and_settings(tmp_path):
    pf = _program_files(tmp_path, 2027)
    dest = inventor_tools.install(tmp_path / "ApplicationPlugins", program_files=pf)
    assert dest == tmp_path / "ApplicationPlugins" / "Scrimmage.bundle"
    pkg = ET.parse(dest / "PackageContents.xml").getroot()
    req = pkg.find(".//RuntimeRequirements")
    assert req.get("SeriesMin") == "Inv2025" and req.get("Platform") == "Inventor"
    contents = dest / "Contents"
    names = {p.name for p in contents.iterdir()}
    assert {"Scrimmage.Inventor.AddIn.dll", "Scrimmage.Inventor.Core.dll", "Scrimmage.Inventor.Common.dll",
            "Scrimmage.Inventor.addin"} <= names
    assert not [n for n in names if n.lower().startswith("autodesk.")]
    assert "ScrimmageInventorExport.exe" not in names         # the add-in only, not the console exporter
    settings = json.loads((contents / "settings.json").read_text(encoding="utf-8"))
    exe = Path(settings["scrimmage"])
    assert exe.is_absolute() and exe.is_file() and exe.stem.lower() == "scrimmage"
    assert exe == inventor_tools.scrimmage_executable()


def test_scrimmage_executable_beside_interpreter(tmp_path, monkeypatch):
    scripts = tmp_path / "venv" / "Scripts"
    scripts.mkdir(parents=True)
    exe_name = "scrimmage.exe" if sys.platform == "win32" else "scrimmage"
    (scripts / exe_name).write_text("")
    monkeypatch.setattr(inventor_tools.sys, "executable", str(scripts / "python.exe"))
    monkeypatch.setattr(inventor_tools.shutil, "which", lambda name: "/elsewhere/scrimmage")
    assert inventor_tools.scrimmage_executable() == (scripts / exe_name).resolve()
    (scripts / exe_name).unlink()
    assert inventor_tools.scrimmage_executable() == Path("/elsewhere/scrimmage").resolve()
    monkeypatch.setattr(inventor_tools.shutil, "which", lambda name: None)
    assert inventor_tools.scrimmage_executable() is None


@windows
def test_install_replaces_older_copy(tmp_path):
    pf = _program_files(tmp_path, 2025)
    plugins = tmp_path / "ApplicationPlugins"
    dest = inventor_tools.install(plugins, program_files=pf)
    (dest / "Contents" / "stale.dll").write_text("old")
    (dest / "Contents" / "settings.json").write_text('{"scrimmage": "C:/old/scrimmage.exe"}')
    again = inventor_tools.install(plugins, program_files=pf)
    assert again == dest
    assert not (dest / "Contents" / "stale.dll").exists()
    assert (dest / "Contents" / "Scrimmage.Inventor.AddIn.dll").is_file()
    assert json.loads((dest / "Contents" / "settings.json").read_text())["scrimmage"] != "C:/old/scrimmage.exe"
    assert sorted(p.name for p in plugins.iterdir()) == ["Scrimmage.bundle"]     # no temporary folders left


@windows
def test_install_refuses_old_inventor(tmp_path):
    pf = _program_files(tmp_path, 2024)
    with pytest.raises(inventor_tools.InventorError, match="2025"):
        inventor_tools.install(tmp_path / "ApplicationPlugins", program_files=pf)
    assert not (tmp_path / "ApplicationPlugins").exists()


def test_install_refuses_off_windows(tmp_path, monkeypatch):
    monkeypatch.setattr(inventor_tools.sys, "platform", "linux")
    with pytest.raises(inventor_tools.InventorError, match="Windows"):
        inventor_tools.install(tmp_path / "ApplicationPlugins", program_files=_program_files(tmp_path, 2027))


@windows
def test_uninstall(tmp_path):
    plugins = tmp_path / "ApplicationPlugins"
    key = f"ScrimmageInventorTest-{uuid.uuid4()}"            # never the real Apps-list entry (none is made here)
    assert inventor_tools.uninstall(plugins, key=key) is False
    inventor_tools.install(plugins, program_files=_program_files(tmp_path, 2026))
    assert inventor_tools.uninstall(plugins, key=key) is True
    assert not (plugins / "Scrimmage.bundle").exists()


def test_addin_manifest_matches_the_build():
    """The committed .addin names the committed DLL and the ClassId of AddInServer's [Guid], for Inventor 2025+."""
    addin = ET.parse(DIST / "Scrimmage.Inventor.addin").getroot()
    assert (DIST / addin.findtext("Assembly")).is_file()
    assert addin.findtext("SupportedSoftwareVersionGreaterThan") == "28.."     # Inventor 2025 is version 29
    guid = addin.findtext("ClassId").strip("{}").upper()
    src = (ADDIN_SRC / "AddInServer.cs").read_text(encoding="utf-8")
    assert guid in {g.upper() for g in re.findall(r'Guid\("([0-9a-fA-F-]{36})"\)', src)}
    assert (ADDIN_SRC / "Scrimmage.Inventor.addin").read_bytes() == (DIST / "Scrimmage.Inventor.addin").read_bytes()


def _fake_exporter(monkeypatch, code: int, stderr: str = "", stdout: str = ""):
    calls = []

    def run(args):
        calls.append(args)
        return subprocess.CompletedProcess(args, code, stdout, stderr)
    monkeypatch.setattr(inventor_tools, "_run_exporter", run)
    monkeypatch.setattr(inventor_tools.sys, "platform", "win32")
    return calls


def test_cli_export_exit_2_message(monkeypatch, tmp_path, capsys):
    calls = _fake_exporter(monkeypatch, 2, stderr="C:\\x\\Arm.ipt is not an assembly (.iam)\n")
    with pytest.raises(SystemExit) as e:
        main(["inventor", "export", str(tmp_path / "Arm.ipt"), str(tmp_path / "out")])
    assert e.value.code == 2
    err = capsys.readouterr().err
    assert "C:\\x\\Arm.ipt is not an assembly (.iam)" in err
    assert calls and Path(calls[0][0]).name == "ScrimmageInventorExport.exe"


def test_export_other_failure(monkeypatch, tmp_path):
    _fake_exporter(monkeypatch, 1, stderr="export failed: COMException: boom\n")
    with pytest.raises(inventor_tools.InventorError, match="boom"):
        inventor_tools.export(tmp_path / "A.iam", tmp_path / "out")


def test_cli_export_prints_folder(monkeypatch, tmp_path, capsys):
    calls = _fake_exporter(monkeypatch, 0, stdout="wrote 2 pieces\n")
    main(["inventor", "export", str(tmp_path / "A.iam"), str(tmp_path / "out")])
    assert calls[0][1:] == [str((tmp_path / "A.iam").resolve()), str((tmp_path / "out").resolve())]
    assert str((tmp_path / "out").resolve()) in capsys.readouterr().out


def test_cli_install_says_restart(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(inventor_tools, "install", lambda to=None, program_files=None: tmp_path / "Scrimmage.bundle")
    main(["inventor", "install", "--to", str(tmp_path)])
    out = capsys.readouterr().out
    assert str(tmp_path / "Scrimmage.bundle") in out and "Restart Inventor" in out
    assert "on the Assemble tab" in out              # Inventor's ribbon tab, as docs/guide/inventor.md says


def test_the_button_looks_for_scrimmage_exe_only_on_path():
    """cmd.exe would run a scrimmage.cmd or .bat with paths like R&D mis-quoted: the button starts only an .exe."""
    src = (ADDIN_SRC.parent / "Scrimmage.Inventor.Common" / "ScrimmageExe.cs").read_text(encoding="utf-8")
    assert '"scrimmage.exe"' in src and '".cmd"' not in src and '".bat"' not in src


def test_cli_install_error_exits_2(monkeypatch, tmp_path, capsys):
    def refuse(to=None, program_files=None):
        raise inventor_tools.InventorError("no Inventor 2025 or later")
    monkeypatch.setattr(inventor_tools, "install", refuse)
    with pytest.raises(SystemExit) as e:
        main(["inventor", "install", "--to", str(tmp_path)])
    assert e.value.code == 2 and "no Inventor 2025 or later" in capsys.readouterr().err


def test_bundle_version_is_1_1_0():
    """1.1.0: the Export for Scrimmage and Scrimmage settings buttons, exports in the CAD folder."""
    for folder in (ADDIN_SRC, DIST):
        pkg = ET.parse(folder / "PackageContents.xml").getroot()
        assert pkg.get("AppVersion") == "1.1.0"


@windows
def test_install_ships_common_dll(tmp_path):
    dest = inventor_tools.install(tmp_path / "ApplicationPlugins", program_files=_program_files(tmp_path, 2027))
    assert (dest / "Contents" / "Scrimmage.Inventor.Common.dll").is_file()


def test_addin_embeds_the_new_icons():
    """The add-in DLL carries the two new buttons' icons as resources (their logical names are in its bytes)."""
    dll = (DIST / "Scrimmage.Inventor.AddIn.dll").read_bytes()
    for name in (b"send16.png", b"send32.png", b"export16.png", b"export32.png", b"settings16.png",
                 b"settings32.png"):
        assert name in dll, name
