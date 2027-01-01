"""FreeCAD add-on support: locate the add-on and FreeCAD, install/zip the add-on, run scripts in headless FreeCAD.

The add-on (freecad/Scrimmage) ships from the scrimmage git checkout only (install with `pip install -e`)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
import zipfile
from pathlib import Path

from . import i18n
from .robot_process import kill_tree

ADDON_NAME = "Scrimmage"
MARKER = "INSTALLED_BY.json"
OLDEST = (1, 1)     # the oldest FreeCAD the add-on supports
_NOT_FOUND = ("the FreeCAD add-on ships with the scrimmage git checkout; "
              "install scrimmage with pip install -e <checkout>")


class FreeCADError(RuntimeError):
    pass


def _not_found() -> str:
    """_NOT_FOUND, or in an installed copy (which carries the add-on) its installer step."""
    from .installed import how_to_get
    how = how_to_get("scrimmage")
    return _NOT_FOUND if how is None else f"the FreeCAD add-on is missing from this Scrimmage: {how}"


def addon_dir() -> Path:
    d = Path(__file__).resolve().parent.parent / "freecad" / ADDON_NAME
    if not (d / "package.xml").is_file():
        raise FreeCADError(_not_found())
    return d


def find_freecad() -> str | None:
    """Headless FreeCAD binary: $SCRIMMAGE_FREECAD_CMD, then freecad.cmd, FreeCADCmd, freecadcmd on PATH, then (Windows,
    whose installer doesn't put FreeCAD on PATH) the newest FreeCAD*\\bin\\freecadcmd.exe in Program Files or the
    per-user Programs folder. A set but unusable $SCRIMMAGE_FREECAD_CMD raises FreeCADError naming the variable."""
    env = os.environ.get("SCRIMMAGE_FREECAD_CMD")
    if env:
        found = shutil.which(env)
        if found is None:
            raise FreeCADError(f"SCRIMMAGE_FREECAD_CMD={env} isn't an executable")
        return found
    for name in ("freecad.cmd", "FreeCADCmd", "freecadcmd"):
        found = shutil.which(name)
        if found:
            return found
    if sys.platform == "win32":
        return _windows_install()
    return None


def _version_key(name: str) -> tuple[int, ...]:
    """'FreeCAD 1.1' -> (1, 1), 'v1-0' -> (1, 0): sorts folders named for a version, unnumbered ones first."""
    return tuple(int(n) for n in re.findall(r"\d+", name))


def _windows_freecadcmds() -> list[Path]:
    """Every FreeCAD*\\bin\\freecadcmd.exe in Program Files and the per-user Programs folder."""
    roots = {Path(p) for p in (os.environ.get("ProgramFiles"), os.environ.get("ProgramW6432")) if p}
    if os.environ.get("LOCALAPPDATA"):
        roots.add(Path(os.environ["LOCALAPPDATA"]) / "Programs")   # a just-for-me install
    return [exe for root in roots for exe in root.glob("FreeCAD*/bin/freecadcmd.exe") if exe.is_file()]


def _windows_install() -> str | None:
    found = _windows_freecadcmds()
    if not found:
        return None
    return str(max(found, key=lambda exe: _version_key(exe.parent.parent.name)))


def _windows_freecad_dir() -> Path:
    appdata = os.environ.get("APPDATA")
    return (Path(appdata) if appdata else Path.home() / "AppData" / "Roaming") / "FreeCAD"


def _versioned_dirs(base: Path) -> list[Path]:
    """FreeCAD 1.1+ keeps each version's settings and add-ons in base/v<major>-<minor>: those folders, newest first."""
    dirs = [d for d in base.glob("v*-*") if d.is_dir() and re.fullmatch(r"v\d+-\d+", d.name)]
    return sorted(dirs, key=lambda d: _version_key(d.name), reverse=True)


def installed_version() -> tuple[int, int] | None:
    """The newest FreeCAD 1.1+ in _windows_install()'s places, read from its folder name ('FreeCAD 1.1' -> (1, 1)).
    Only folders named FreeCAD <major>.<minor>... count (the installer's rule, scrimmage.iss's FreeCADVersionOK, so
    both agree on what is installed). None when there is none, it is older than OLDEST, or this isn't Windows."""
    if sys.platform != "win32":
        return None
    keys = []
    for exe in _windows_freecadcmds():
        m = re.match(r"FreeCAD (\d+)\.(\d+)", exe.parent.parent.name)
        if m:
            keys.append((int(m[1]), int(m[2])))
    key = max(keys, default=None)
    return key if key is not None and key >= OLDEST else None


def mod_dirs(base: Path | None = None) -> list[Path]:
    """Where FreeCAD looks for add-ons, newest first. On Windows (or with a base, a FreeCAD user folder, anywhere)
    that is each v<major>-<minor> folder's Mod, then base/Mod. A FreeCAD that is installed but was never started has
    no versioned folder yet, so its own is added when it's newer than every existing one."""
    if base is not None or sys.platform == "win32":
        base = Path(base) if base is not None else _windows_freecad_dir()
        versioned = _versioned_dirs(base)
        dirs = [d / "Mod" for d in versioned]
        version = installed_version()
        if version is not None and (not versioned or version > _version_key(versioned[0].name)):
            dirs.insert(0, base / f"v{version[0]}-{version[1]}" / "Mod")
        return dirs + [base / "Mod"]
    home = Path.home()
    return [home / "snap/freecad/common/Mod",
            home / ".var/app/org.freecad.FreeCAD/data/FreeCAD/Mod",
            home / ".local/share/FreeCAD/Mod"]


def _default_mod_dir(base: Path | None = None) -> Path:
    dirs = mod_dirs(base)
    if base is not None or sys.platform == "win32":
        # the newest version's folder (FreeCAD makes it on first start, without a Mod inside), else the unversioned one;
        # a base is a FreeCAD user folder laid out the Windows way (mod_dirs), wherever this runs
        return dirs[0]
    return next((d for d in dirs if d.exists()), dirs[-1])


def _addon_files(src: Path):
    for p in sorted(src.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc":
            yield p


def _is_link(path: Path) -> bool:
    return os.path.islink(path) or path.is_junction()


def _delete(path: Path) -> None:
    """Delete a copy: a link is unlinked (never followed into its target), a folder is removed with its contents."""
    if _is_link(path):
        try:
            path.unlink()
        except OSError:
            path.rmdir()                      # a junction or directory link on Windows
    else:
        shutil.rmtree(path, ignore_errors=True)


def _remove_copy(path: Path) -> None:
    """Remove an installed copy. A link goes without touching its target; a real folder is renamed aside first, so
    a copy that is in use fails at once, not half-deleted."""
    if _is_link(path):
        _delete(path)
        return
    aside = path.parent / f".{path.name}.old-{uuid.uuid4().hex[:8]}"
    path.rename(aside)
    _delete(aside)


def install(to: Path | None = None, base: Path | None = None) -> Path:
    """Copy the add-on to <to>/Scrimmage (default: the FreeCAD user Mod folder), replacing any previous copy. An
    INSTALLED_BY.json beside it names the scrimmage that installed it, so an uninstall removes only its own."""
    from . import inventor_tools
    src = addon_dir()
    dest = Path(to if to is not None else _default_mod_dir(base)) / ADDON_NAME
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.parent / f".{ADDON_NAME}.new-{uuid.uuid4().hex[:8]}"
    old = dest.parent / f".{ADDON_NAME}.old-{uuid.uuid4().hex[:8]}"
    try:
        shutil.copytree(src, tmp, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        exe = inventor_tools.scrimmage_executable()
        (tmp / MARKER).write_text(json.dumps({"scrimmage": str(exe) if exe else None}), encoding="utf-8")
        moved = False
        if os.path.lexists(dest):
            dest.rename(old)
            moved = True
        try:
            tmp.rename(dest)
        except BaseException:
            if moved:
                old.rename(dest)
            raise
    finally:
        if os.path.lexists(tmp):
            _delete(tmp)
        if os.path.lexists(old):
            _delete(old)
    return dest


def owned_by(copy: Path, owner: Path) -> bool:
    """True when copy's INSTALLED_BY.json names owner (the same file once resolved). False if it's missing or unreadable."""
    try:
        named = json.loads((Path(copy) / MARKER).read_text(encoding="utf-8")).get("scrimmage")
        if not isinstance(named, str):
            return False
        return os.path.normcase(os.path.realpath(named)) == os.path.normcase(os.path.realpath(owner))
    except (OSError, ValueError, AttributeError):
        return False


def uninstall(to: Path | None = None, base: Path | None = None, owner: Path | None = None) -> list[Path]:
    """Remove the add-on from each Mod folder (just `to` if given, else all of mod_dirs(base)): with an owner, only
    copies its marker names. Returns the removed Mod/Scrimmage paths; a copy that can't go raises FreeCADError."""
    removed = []
    for mod in ([Path(to)] if to is not None else mod_dirs(base)):
        copy = mod / ADDON_NAME
        if not os.path.lexists(copy) or (owner is not None and not owned_by(copy, owner)):
            continue
        try:
            _remove_copy(copy)
        except OSError as e:
            raise FreeCADError(i18n.t("Couldn't remove {folder} ({why}).", folder=copy, why=e)) from e
        removed.append(copy)
    return removed


def make_zip(out: Path) -> Path:
    """Zip the add-on with Scrimmage/ as the top folder (for the Addon Manager or a manual unzip into Mod)."""
    src = addon_dir()
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in _addon_files(src):
            z.write(p, f"{ADDON_NAME}/{p.relative_to(src).as_posix()}")
    return out


DONE = "SCRIMMAGE_DONE"
_NOISE = re.compile(r"^(Adding snap-specific PYTHONPATH|FreeCAD \d+\.\d+.*Libs:|\(C\) \d{4}|"
                    r"FreeCAD is free and open-source)")

_PRELUDE = '''\
# (the leading newline before the marker below: FreeCAD 1.1.3 prints progress text such as "(100 %)" without a
# trailing newline, which would otherwise swallow the marker)
import json as _json, os as _os, sys as _sys, traceback as _tb
_sys.path.insert(0, {addon!r})
WORK = {work!r}
ARGS = _json.loads(_os.environ.get("SCRIMMAGE_FREECAD_ARGS", "[]"))
_sys.argv = [{name!r}] + ARGS
try:
    exec(compile(open({body!r}, encoding="utf-8").read(), {body!r}, "exec"), globals())
except SystemExit as _e:
    if _e.code is None or _e.code == 0:
        print("\\n" + {done!r}, flush=True)
    raise
except BaseException:
    _tb.print_exc()
    _sys.stdout.flush(); _sys.stderr.flush()
    _os._exit(3)
print("\\n" + {done!r}, flush=True)
'''


def _clean(text: str) -> str:
    return "\n".join(l for l in text.splitlines() if not _NOISE.match(l)).strip("\n")


def _snap_confined(binary: str) -> bool:
    try:
        return str(Path(binary).resolve()).startswith("/snap/") or Path(binary).parent == Path("/snap/bin")
    except OSError:
        return False


def _work_root(binary: str) -> Path:
    # A snap's FreeCAD can't read scripts from /tmp (private mount) or hidden dirs; ~/snap/freecad/common works
    if _snap_confined(binary):
        return Path.home() / "snap/freecad/common/scrimmage-work"
    return Path(tempfile.gettempdir()) / "scrimmage-work"


def run_freecad(script: str, args: list[str], timeout: float, files: dict | None = None,
                collect=None) -> subprocess.CompletedProcess:
    """Run `script` in headless FreeCAD with the add-on on sys.path. The script sees ARGS (and sys.argv[1:]) and WORK
    (a scratch dir holding `files`, name -> str/bytes). stdout comes back without FreeCAD's banner. `collect(work)`,
    if given, is called with WORK after a successful run, before WORK is deleted (to take files the script wrote).
    Raises FreeCADError on a non-zero exit, a timeout, or no FreeCAD."""
    binary = find_freecad()
    if binary is None:
        raise FreeCADError("FreeCAD not found: install FreeCAD 1.1+ or set SCRIMMAGE_FREECAD_CMD to its freecad.cmd/FreeCADCmd")
    addon = addon_dir()
    root = _work_root(binary)
    work = root / uuid.uuid4().hex
    work.mkdir(parents=True)
    try:
        for name, data in (files or {}).items():
            p = work / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data if isinstance(data, bytes) else data.encode())
        body = work / "_body.py"
        body.write_text(script, encoding="utf-8")
        runner = work / "_run.py"
        runner.write_text(encoding="utf-8", data=_PRELUDE.format(done=DONE, addon=str(addon), work=str(work), name=str(body), body=str(body)))
        env = dict(os.environ, SCRIMMAGE_FREECAD_ARGS=json.dumps(list(args)))
        popen = subprocess.Popen([binary, str(runner)], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 encoding="utf-8", errors="replace", env=env, start_new_session=True)
        try:
            out, err = popen.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            # the whole tree (its session; taskkill /T on Windows): a child still holding the pipes would keep
            # communicate() below waiting
            try:
                kill_tree(popen.pid)
            except OSError:
                pass
            popen.kill()
            out, err = popen.communicate()
            raise FreeCADError(f"FreeCAD timed out after {timeout:g}s:\n{_clean(out)}\n{_clean(err)}") from None
        lines = _clean(out).splitlines()
        finished = DONE in lines
        stdout = "\n".join(l for l in lines if l != DONE) + "\n"
        stderr = _clean(err)
        if popen.returncode != 0 or not finished:
            why = f"exited with {popen.returncode}" if popen.returncode != 0 else "never ran the script (no completion marker)"
            raise FreeCADError(f"FreeCAD {why}:\n{stdout}{stderr}")
        if collect is not None:
            collect(work)
        return subprocess.CompletedProcess(popen.args, popen.returncode, stdout, stderr)
    finally:
        shutil.rmtree(work, ignore_errors=True)
        try:
            root.rmdir()          # only if empty
        except OSError:
            pass


class ExportProblems(Exception):
    """The Assembly can't be exported; `problems` lists why (the add-on's ExportError, carried out of FreeCAD)."""

    def __init__(self, problems: list[str]):
        self.problems = list(problems)
        super().__init__("\n".join(self.problems))


_EXPORT_SCRIPT = """\
import json, os
from scrimmage_part import export
from scrimmage_part.errors import ExportError
try:
    out = export.export(ARGS[0] if os.path.isabs(ARGS[0]) else os.path.join(WORK, ARGS[0]), os.path.join(WORK, "out"))
except ExportError as e:
    out = {"problems": e.problems}
with open(os.path.join(WORK, "summary.json"), "w", encoding="utf-8") as f:
    json.dump(out, f)
"""


def _snap_can_read(path: Path) -> bool:
    """Whether a snap's FreeCAD can read `path` where it is: the snap `home` interface allows $HOME's non-hidden
    entries (any depth below them), not ~/snap/<other snaps>, and nothing outside $HOME (/tmp is private)."""
    try:
        rel = path.resolve().relative_to(Path.home().resolve())
    except ValueError:
        return False
    parts = rel.parts
    if not parts or parts[0].startswith("."):
        return False
    return parts[0] != "snap" or (len(parts) > 1 and parts[1] == "freecad")


def _export_inputs(fcstd: Path, binary: str) -> tuple[str, dict]:
    """(the path FreeCAD opens, files to copy into WORK). In place when FreeCAD can read the file there, so the
    documents it links to are found next to it; otherwise the file and its sibling .FCStd documents are copied."""
    fcstd = fcstd.resolve()
    if not _snap_confined(binary) or _snap_can_read(fcstd):
        return str(fcstd), {}
    files = {f"in/{p.name}": p.read_bytes() for p in sorted(fcstd.parent.iterdir())
             if p.is_file() and p.suffix.lower() == ".fcstd" and p != fcstd}
    files[f"in/{fcstd.name}"] = fcstd.read_bytes()
    return f"in/{fcstd.name}", files


def _not_a_part_folder(out_dir: Path) -> str | None:
    if out_dir.exists() and not (out_dir.is_dir() and (out_dir / "part.toml").is_file()):
        return (f"the export folder {out_dir} exists and isn't a part folder (it has no part.toml); pick an empty "
                "or new folder")
    return None


def _move_into_place(src: Path, out_dir: Path) -> None:
    """Copy the exported folder `src` next to `out_dir` under a temporary name, then rename it into place (replacing
    an existing part folder)."""
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_dir.parent / f".{out_dir.name}.tmp-{uuid.uuid4().hex[:8]}"
    old = out_dir.parent / f".{out_dir.name}.old-{uuid.uuid4().hex[:8]}"
    try:
        shutil.copytree(src, tmp)
        moved = False
        if out_dir.exists():
            out_dir.rename(old)
            moved = True
        try:
            tmp.rename(out_dir)
        except BaseException:
            if moved:
                old.rename(out_dir)
            raise
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.rmtree(old, ignore_errors=True)


def export_part(fcstd: Path, out_dir: Path, timeout: float = 600) -> dict:
    """Export the Assembly in `fcstd` to the part folder `out_dir` with headless FreeCAD; returns the add-on's summary.
    Raises ExportProblems (nothing written) or FreeCADError (no FreeCAD, or it failed)."""
    fcstd, out_dir = Path(fcstd), Path(out_dir).resolve()
    if not fcstd.is_file():
        raise ExportProblems([f"no such FreeCAD file: {fcstd}"])
    bad = _not_a_part_folder(out_dir)
    if bad:
        raise ExportProblems([bad])
    hint = ("install FreeCAD 1.1+ (https://www.freecad.org/downloads.php, or `snap install freecad` on Linux) or set "
            "SCRIMMAGE_FREECAD_CMD to its freecad.cmd/FreeCADCmd")
    try:
        found = find_freecad()
    except FreeCADError as e:
        raise FreeCADError(f"{e}: {hint}") from None
    if found is None:
        raise FreeCADError(f"FreeCAD not found: {hint}")
    result: dict = {}

    def take(work: Path) -> None:       # before WORK is deleted: read the summary and move the folder out
        result.update(json.loads((work / "summary.json").read_text(encoding="utf-8")))
        if "problems" not in result:
            _move_into_place(work / "out", out_dir)

    where, files = _export_inputs(fcstd, found)
    run_freecad(_EXPORT_SCRIPT, [where], timeout, files=files, collect=take)
    if "problems" in result:
        raise ExportProblems(result["problems"])
    summary = dict(result)
    summary["out_dir"] = str(out_dir)
    return summary
