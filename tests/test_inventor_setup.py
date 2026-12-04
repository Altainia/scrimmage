"""ScrimmageInventorSetup.exe (inventor/Scrimmage.Inventor.Setup): installs the add-in without Python or Scrimmage,
registers it in Windows' Apps list, and removes it. Run from inventor/dist through its command line.

Nothing here touches the real ApplicationPlugins folder, the real Apps-list entry or the real folders.json: every run
gets a temp --to and --home, its own key `ScrimmageInventorTest-<uuid>` (deleted afterwards), a temp
SCRIMMAGE_FOLDERS/SCRIMMAGE_CACHE, and SCRIMMAGE_SETUP_FAKE_RUNNING=0 so a real Inventor running on this computer
doesn't change the outcome."""
import json
import os
import subprocess
import sys
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from scrimmage import inventor_tools, teamfolders

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="the installer runs on Windows only")

ROOT = Path(__file__).resolve().parent.parent
SETUP = ROOT / "inventor" / "dist" / "ScrimmageInventorSetup.exe"
UNINSTALL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
CONTENTS = {"Scrimmage.Inventor.AddIn.dll", "Scrimmage.Inventor.AddIn.deps.json", "Scrimmage.Inventor.Core.dll",
            "Scrimmage.Inventor.Common.dll", "Scrimmage.Inventor.addin"}


class Box:
    def __init__(self, tmp_path: Path, key: str):
        self.tmp = tmp_path
        self.to = tmp_path / "ApplicationPlugins"
        self.home = tmp_path / "setup home"
        self.key = key
        self.bundle = self.to / "Scrimmage.bundle"

    def env(self, running: str = "0") -> dict:
        env = dict(os.environ)
        env["SCRIMMAGE_FOLDERS"] = str(self.tmp / "folders.json")
        env["SCRIMMAGE_CACHE"] = str(self.tmp / "cache")
        env["SCRIMMAGE_SETUP_FAKE_RUNNING"] = running
        # the defaults (--to, --home) come from these: a run that forgot its own folders still stays in tmp_path
        env["APPDATA"] = str(self.tmp / "AppData" / "Roaming")
        env["LOCALAPPDATA"] = str(self.tmp / "AppData" / "Local")
        env.pop("SCRIMMAGE_CAD", None)
        return env

    def run(self, command: str, *extra: str, running: str = "0", where: bool = True) -> subprocess.CompletedProcess:
        assert SETUP.is_file(), f"{SETUP} is missing: run tools/build_inventor.py"
        args = [str(SETUP), command, "--to", str(self.to)]
        if where:
            args += ["--key", self.key, "--home", str(self.home)]
        return subprocess.run([*args, *extra], capture_output=True, encoding="utf-8", timeout=120,
                              env=self.env(running))

    def ok(self, command: str, *extra: str) -> subprocess.CompletedProcess:
        r = self.run(command, *extra)
        assert r.returncode == 0, f"exit {r.returncode}\nstdout: {r.stdout}\nstderr: {r.stderr}"
        return r

    def status(self) -> dict:
        out = self.tmp / "status.json"
        r = self.run("/status", "--out", str(out), where=False)
        assert r.returncode == 0, r.stderr
        return json.loads(out.read_text(encoding="utf-8"))

    def values(self) -> dict | None:
        import winreg
        try:
            k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL + "\\" + self.key)
        except FileNotFoundError:
            return None
        with k:
            out, i = {}, 0
            while True:
                try:
                    name, value, _ = winreg.EnumValue(k, i)
                except OSError:
                    return out
                out[name] = value
                i += 1


@pytest.fixture
def box(tmp_path):
    import winreg
    b = Box(tmp_path, f"ScrimmageInventorTest-{uuid.uuid4()}")
    yield b
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL + "\\" + b.key)
    except FileNotFoundError:
        pass


def test_install_writes_the_bundle(box):
    box.ok("/install")
    pkg = ET.parse(box.bundle / "PackageContents.xml").getroot()
    assert pkg.get("AppVersion") == "1.1.0"
    names = {p.name for p in (box.bundle / "Contents").iterdir()}
    assert names == CONTENTS                                   # no settings.json: an add-in-only install
    assert (box.bundle / "Contents" / "Scrimmage.Inventor.AddIn.dll").read_bytes() == \
        (inventor_tools.DIST / "Scrimmage.Inventor.AddIn.dll").read_bytes()
    assert [p.name for p in box.to.iterdir()] == ["Scrimmage.bundle"]     # nothing left beside it


def test_install_registers_apps_entry(box):
    box.ok("/install")
    v = box.values()
    home_exe = box.home / "ScrimmageInventorSetup.exe"
    assert v["DisplayName"] == "Scrimmage for Inventor"
    assert v["DisplayVersion"] == "1.1.0"
    assert v["Publisher"] == "Scrimmage"
    assert v["UninstallString"] == f'"{home_exe}" /remove'
    assert v["NoModify"] == 1 and v["NoRepair"] == 1
    assert Path(v["InstallLocation"]) == box.bundle
    assert home_exe.read_bytes() == SETUP.read_bytes()


def test_update_keeps_settings_json(box):
    contents = box.bundle / "Contents"
    contents.mkdir(parents=True)
    (contents / "settings.json").write_text('{"scrimmage": "C:/s.exe"}', encoding="utf-8")
    (contents / "stale.dll").write_text("old", encoding="utf-8")
    box.ok("/install")
    assert (contents / "settings.json").read_text(encoding="utf-8") == '{"scrimmage": "C:/s.exe"}'
    assert {p.name for p in contents.iterdir()} == CONTENTS | {"settings.json"}
    assert [p.name for p in box.to.iterdir()] == ["Scrimmage.bundle"]


def test_install_sets_cad(box, monkeypatch):
    (box.tmp / "folders.json").write_text(json.dumps({"code": "C:/code"}), encoding="utf-8")
    cad = box.tmp / "R&D Träger CAD"
    box.ok("/install", "--cad", str(cad))
    monkeypatch.setenv("SCRIMMAGE_FOLDERS", str(box.tmp / "folders.json"))
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(box.tmp / "cache"))
    monkeypatch.delenv("SCRIMMAGE_CAD", raising=False)
    assert teamfolders.folders()["cad"] == cad
    assert json.loads((box.tmp / "folders.json").read_text(encoding="utf-8"))["code"] == "C:/code"


def test_status_reports_version(box):
    assert box.status() == {"installed": False, "version": None}
    box.ok("/install")
    assert box.status() == {"installed": True, "version": "1.1.0"}


def test_remove_deletes_bundle_and_key_not_folders(box):
    (box.tmp / "folders.json").write_text(json.dumps({"cad": "D:/CAD"}), encoding="utf-8")
    box.ok("/install")
    assert box.values() is not None
    box.ok("/remove")
    assert not box.bundle.exists()
    assert box.values() is None
    assert not (box.home / "ScrimmageInventorSetup.exe").exists()
    assert json.loads((box.tmp / "folders.json").read_text(encoding="utf-8")) == {"cad": "D:/CAD"}
    assert box.status() == {"installed": False, "version": None}
    box.ok("/remove")                                          # removing again is fine


def test_inventor_running_changes_nothing(box):
    r = box.run("/install", running="1")
    assert r.returncode == 3, r.stderr
    assert "Close Inventor" in r.stderr
    assert not box.to.exists() or not any(box.to.iterdir())
    assert box.values() is None
    assert not (box.home / "ScrimmageInventorSetup.exe").exists()

    contents = box.bundle / "Contents"
    contents.mkdir(parents=True)
    (contents / "old.dll").write_text("old", encoding="utf-8")
    assert box.run("/install", running="1").returncode == 3
    assert [p.name for p in contents.iterdir()] == ["old.dll"]

    box.ok("/install")
    before = box.values()
    assert box.run("/remove", running="1").returncode == 3
    assert box.bundle.is_dir() and box.values() == before


@pytest.mark.parametrize("bad", [["/nonsense", "@where"], ["/install", "@where", "--to"],
                                 ["/install", "@where", "--bogus", "x"], ["/status", "--to", "@to"],
                                 ["/install", "@where", "/remove"], ["@where"]])
def test_bad_use_exits_2(box, bad):
    where = ["--to", str(box.to), "--key", box.key, "--home", str(box.home)]
    args = [a for b in bad for a in (where if b == "@where" else [str(box.to)] if b == "@to" else [b])]
    r = subprocess.run([str(SETUP), *args], capture_output=True, encoding="utf-8", timeout=60, env=box.env())
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert r.stderr.strip()
    assert box.values() is None
    assert not box.to.exists()


def test_scrimmage_uninstall_removes_key(box):
    box.ok("/install")
    assert box.values() is not None
    assert inventor_tools.uninstall(box.to, key=box.key) is True
    assert not box.bundle.exists()
    assert box.values() is None
    assert inventor_tools.uninstall(box.to, key=box.key) is False


def _apps_entry(key: str, location: str) -> None:
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL + "\\" + key) as k:
        winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, "Scrimmage for Inventor")
        winreg.SetValueEx(k, "InstallLocation", 0, winreg.REG_SZ, location)


def test_scrimmage_uninstall_leaves_another_bundles_key(box):
    """`scrimmage inventor uninstall --to X` must not drop the Apps entry of the add-in installed elsewhere."""
    (box.bundle / "Contents").mkdir(parents=True)
    _apps_entry(box.key, str(box.tmp / "elsewhere" / "Scrimmage.bundle"))
    assert inventor_tools.uninstall(box.to, key=box.key) is True
    assert not box.bundle.exists()
    assert box.values() is not None
    _apps_entry(box.key, "")
    assert inventor_tools.uninstall(box.to, key=box.key) is False
    assert box.values() is not None


def test_scrimmage_uninstall_removes_key_of_its_bundle(box):
    (box.bundle / "Contents").mkdir(parents=True)
    _apps_entry(box.key, str(box.bundle).upper() + "\\")         # spelled differently, the same folder
    assert inventor_tools.uninstall(box.to, key=box.key) is True
    assert box.values() is None


def test_remove_from_the_setups_own_copy_deletes_it_after_exit(box):
    """The Apps list runs the copy in --home with /remove: that copy is deleted once it has exited, even when it was
    still held for a while (a message box left open), and its folder goes too."""
    import time
    box.ok("/install")
    home_exe = box.home / "ScrimmageInventorSetup.exe"
    assert home_exe.is_file()
    with open(home_exe, "rb"):                                  # holds it (no delete sharing) past the exe's exit
        r = subprocess.run([str(home_exe), "/remove", "--to", str(box.to), "--key", box.key, "--home", str(box.home)],
                           capture_output=True, encoding="utf-8", timeout=120, env=box.env())
        assert r.returncode == 0, r.stderr
        time.sleep(4)
        assert home_exe.exists()
    deadline = time.monotonic() + 40
    while box.home.exists() and time.monotonic() < deadline:
        time.sleep(0.5)
    assert not box.home.exists()
    assert not box.bundle.exists() and box.values() is None
    assert SETUP.is_file()                                       # the dist exe never deletes itself


TEAM_CAD = r"D:\Team CAD"


def test_default_home_keeps_the_legacy_cache(box, monkeypatch):
    r"""Without --home the setup copies itself to %LOCALAPPDATA%\Programs\ScrimmageInventor, never under
    %LOCALAPPDATA%\scrimmage: a folder there would make Scrimmage (C# and Python) stop reading an earlier Scrimmage's
    ~/.cache/scrimmage/folders.json, and the team's folders would be lost. LOCALAPPDATA, APPDATA and USERPROFILE all
    point into tmp_path; SCRIMMAGE_CACHE/SCRIMMAGE_FOLDERS are unset so the default cache rule applies."""
    profile, local = box.tmp / "profile", box.tmp / "AppData" / "Local"
    legacy = profile / ".cache" / "scrimmage"
    legacy.mkdir(parents=True)
    folders = {"cad": TEAM_CAD, "code": r"D:\Team code"}
    (legacy / "folders.json").write_text(json.dumps(folders), encoding="utf-8")
    env = box.env()
    for k in ("SCRIMMAGE_CACHE", "SCRIMMAGE_FOLDERS", "SCRIMMAGE_CODE"):
        env.pop(k, None)
    env["USERPROFILE"] = str(profile)
    exporter = ROOT / "inventor" / "dist" / "ScrimmageInventorExport.exe"

    def cad() -> str | None:
        r = subprocess.run([str(exporter), "--cad"], capture_output=True, encoding="utf-8", timeout=60, env=env)
        assert r.returncode == 0, r.stderr
        return json.loads(r.stdout)["cad"]

    def setup(command: str) -> None:
        r = subprocess.run([str(SETUP), command, "--to", str(box.to), "--key", box.key], capture_output=True,
                           encoding="utf-8", timeout=120, env=env)
        assert r.returncode == 0, f"exit {r.returncode}\nstdout: {r.stdout}\nstderr: {r.stderr}"

    for k in ("SCRIMMAGE_CACHE", "SCRIMMAGE_FOLDERS", "SCRIMMAGE_CAD", "SCRIMMAGE_CODE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("USERPROFILE", str(profile))
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    assert cad() == TEAM_CAD
    setup("/install")
    assert cad() == TEAM_CAD
    assert not (local / "scrimmage").exists()
    home_exe = local / "Programs" / "ScrimmageInventor" / "ScrimmageInventorSetup.exe"
    assert home_exe.read_bytes() == SETUP.read_bytes()
    assert box.values()["UninstallString"] == f'"{home_exe}" /remove'
    assert {k: str(v) for k, v in teamfolders.folders().items()} == folders
    setup("/remove")
    assert not home_exe.exists()
    assert not (local / "scrimmage").exists()
    assert cad() == TEAM_CAD
    assert json.loads((legacy / "folders.json").read_text(encoding="utf-8")) == folders
