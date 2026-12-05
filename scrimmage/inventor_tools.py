"""Inventor add-in support (`scrimmage inventor`): install the prebuilt add-in from inventor/dist/, remove it, and run
the console exporter.

The add-in and the exporter are built by tools/build_inventor.py into inventor/dist/, which is committed, so they ship
with the scrimmage git checkout (install scrimmage with `pip install -e <checkout>`) and need no .NET SDK."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

from . import i18n, installed

DIST = Path(__file__).resolve().parent.parent / "inventor" / "dist"
EXPORTER = "ScrimmageInventorExport.exe"
BUNDLE = "Scrimmage.bundle"
PACKAGE = "PackageContents.xml"
SETTINGS = "settings.json"
# what goes into the bundle's Contents folder (the console exporter stays in dist/)
ADDIN_FILES = ("Scrimmage.Inventor.AddIn.dll", "Scrimmage.Inventor.AddIn.deps.json", "Scrimmage.Inventor.Core.dll",
               "Scrimmage.Inventor.Common.dll", "Scrimmage.Inventor.addin")
# the Apps-list entry ScrimmageInventorSetup.exe registers (in HKCU); uninstall removes it too
APPS_LIST = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
APPS_KEY = "ScrimmageInventor"
OLDEST = 2025         # Inventor 2025 is the first to load .NET 8 add-ins


class InventorError(RuntimeError):
    pass


def _program_files() -> Path:
    return Path(os.environ.get("ProgramW6432") or os.environ.get("ProgramFiles") or r"C:\Program Files")


def find_inventor(program_files: Path | None = None) -> Path | None:
    """The newest `<Program Files>\\Autodesk\\Inventor 20xx` folder of Inventor 2025 or later, or None."""
    autodesk = Path(program_files if program_files is not None else _program_files()) / "Autodesk"
    found = []
    for d in autodesk.glob("Inventor 20*") if autodesk.is_dir() else ():
        m = re.fullmatch(r"Inventor (20\d\d)", d.name)
        if m and d.is_dir() and int(m.group(1)) >= OLDEST:
            found.append((int(m.group(1)), d))
    return max(found)[1] if found else None


def plugins_dir() -> Path:
    """%APPDATA%\\Autodesk\\ApplicationPlugins, where Inventor looks for add-in bundles of every version."""
    appdata = os.environ.get("APPDATA")
    return (Path(appdata) if appdata else Path.home() / "AppData" / "Roaming") / "Autodesk" / "ApplicationPlugins"


def scrimmage_executable() -> Path | None:
    """The `scrimmage` console script of this Scrimmage: beside the running interpreter (a venv's Scripts folder), or
    in Scripts\\ beside it (a base Python such as the Windows installer's python\\), else `scrimmage` on PATH."""
    here = Path(sys.executable).parent
    for folder in (here, here / "Scripts"):
        for name in ("scrimmage.exe", "scrimmage"):
            if (folder / name).is_file():
                return (folder / name).resolve()
    found = shutil.which("scrimmage")
    return Path(found).resolve() if found else None


def _dist_files() -> list[Path]:
    files = [DIST / n for n in ADDIN_FILES if (DIST / n).is_file()]
    if not (DIST / PACKAGE).is_file() or not any(p.suffix == ".addin" for p in files):
        if (how := installed.how_to_get("scrimmage")) is not None:
            raise InventorError(i18n.t("The Inventor add-in is missing from this Scrimmage ({folder}): {how}.",
                                       folder=DIST, how=how))
        raise InventorError(i18n.t("The Inventor add-in isn't built in {folder}: it ships with the Scrimmage git "
                                   "checkout (install Scrimmage with pip install -e <checkout>).", folder=DIST))
    return files


def _check_computer(program_files: Path | None) -> None:
    if sys.platform != "win32":
        raise InventorError(i18n.t("The Inventor add-in installs on Windows only (Inventor runs on Windows)."))
    if find_inventor(program_files) is None:
        raise InventorError(i18n.t("No Inventor {year} or later is installed on this computer (looked in {folder}). "
                                   "The add-in needs Inventor {year} or later.", year=OLDEST,
                                   folder=Path(program_files if program_files is not None else _program_files())
                                   / "Autodesk"))


def install(to: Path | None = None, program_files: Path | None = None) -> Path:
    """Copy the add-in into <to>/Scrimmage.bundle (default: %APPDATA%\\Autodesk\\ApplicationPlugins): the add-in
    files in Contents\\ with a settings.json naming this Scrimmage, PackageContents.xml beside Contents. An older copy
    is replaced as a whole (built beside it, then renamed in). Returns the bundle folder."""
    _check_computer(program_files)
    files = _dist_files()
    dest = Path(to if to is not None else plugins_dir()) / BUNDLE
    exe = scrimmage_executable()
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.parent / f".{BUNDLE}.new-{uuid.uuid4().hex[:8]}"
    old = dest.parent / f".{BUNDLE}.old-{uuid.uuid4().hex[:8]}"
    try:
        (tmp / "Contents").mkdir(parents=True)
        shutil.copy2(DIST / PACKAGE, tmp / PACKAGE)
        for f in files:
            shutil.copy2(f, tmp / "Contents" / f.name)
        (tmp / "Contents" / SETTINGS).write_text(json.dumps({"scrimmage": str(exe) if exe else None}, indent=2) + "\n",
                                                 encoding="utf-8")
        moved = False
        try:
            if dest.exists():
                dest.rename(old)
                moved = True
            tmp.rename(dest)
        except OSError as e:
            if moved:
                old.rename(dest)
            raise InventorError(i18n.t("Couldn't replace {folder} ({why}). If Inventor is running, close it and "
                                       "install again.", folder=dest, why=e.strerror or e)) from None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.rmtree(old, ignore_errors=True)
    return dest


def _same_folder(a: str | Path, b: str | Path) -> bool:
    return os.path.normcase(os.path.abspath(a)).rstrip("\\/") == os.path.normcase(os.path.abspath(b)).rstrip("\\/")


def _remove_apps_entry(key: str, bundle: Path) -> None:
    """Delete HKCU\\...\\Uninstall\\<key>, the Apps-list entry ScrimmageInventorSetup.exe makes, when it is there and
    its InstallLocation is `bundle` (an entry for a bundle elsewhere, e.g. the real one while `--to` names another
    folder, is left alone)."""
    if sys.platform != "win32":
        return
    import winreg
    path = APPS_LIST + "\\" + key
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
            location, _ = winreg.QueryValueEx(k, "InstallLocation")
    except FileNotFoundError:
        return
    except OSError as e:
        raise InventorError(i18n.t("Couldn't read the Apps-list entry {key} ({why}).", key=key,
                                   why=e.strerror or e)) from None
    if not isinstance(location, str) or not location or not _same_folder(location, bundle):
        return
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
    except FileNotFoundError:
        pass
    except OSError as e:
        raise InventorError(i18n.t("Couldn't remove the Apps-list entry {key} ({why}).",
                                   key=key, why=e.strerror or e)) from None


def uninstall(to: Path | None = None, key: str | None = None) -> bool:
    """Remove <to>/Scrimmage.bundle (default: in %APPDATA%\\Autodesk\\ApplicationPlugins) and the installer's
    Apps-list entry `key` (default ScrimmageInventor; tests pass their own) when its InstallLocation is that bundle.
    False when the add-in wasn't there."""
    dest = Path(to if to is not None else plugins_dir()) / BUNDLE
    was = dest.exists()
    if was:
        try:
            shutil.rmtree(dest)
        except OSError as e:
            raise InventorError(i18n.t("Couldn't remove {folder} ({why}). If Inventor is running, close it and try "
                                       "again.", folder=dest, why=e.strerror or e)) from None
    _remove_apps_entry(key or APPS_KEY, dest)
    return was


def _run_exporter(args: list[str]) -> subprocess.CompletedProcess:
    # stdout (the progress lines) goes straight to the console; stderr is kept for the error message
    return subprocess.run(args, stdout=None, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")


def export(file: Path, out_dir: Path) -> Path:
    """Export the assembly `file` through the running Inventor into `out_dir` (a `.scrimmage-inventor` folder), as
    the add-in's button does. InventorError with the exporter's message when it fails."""
    if sys.platform != "win32":
        raise InventorError(i18n.t("Exporting from Inventor works on Windows only (Inventor runs on Windows)."))
    exe = DIST / EXPORTER
    if not exe.is_file():
        if (how := installed.how_to_get("scrimmage")) is not None:
            raise InventorError(i18n.t("The Inventor exporter is missing from this Scrimmage ({folder}): {how}.",
                                       folder=DIST, how=how))
        raise InventorError(i18n.t("The Inventor exporter isn't built in {folder}: it ships with the Scrimmage git "
                                   "checkout (install Scrimmage with pip install -e <checkout>).", folder=DIST))
    file, out_dir = Path(file).resolve(), Path(out_dir).resolve()
    r = _run_exporter([str(exe), str(file), str(out_dir)])
    if r.returncode != 0:
        lines = [ln for ln in (r.stderr or "").splitlines() if ln.strip()]
        if r.returncode == 2 and lines:
            raise InventorError(lines[-1])
        raise InventorError(i18n.t("The Inventor exporter failed (exit {code}): {why}", code=r.returncode,
                                   why=" ".join(lines) or i18n.t("no message")))
    return out_dir
