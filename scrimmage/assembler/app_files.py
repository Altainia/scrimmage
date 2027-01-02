"""The App's files and settings (FilesMixin): the start page's state, the Units, Language and Theme settings,
the team folders, Browse, and opening or making a robot config, scenario, measurement file, session or CAD
import (a dropped CAD file too).
A mixin of server.py's App: it has no __init__ (App.__init__ sets every attribute it uses) and never imports server.py.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from .. import i18n, settings, teamfolders, tomltext, units
from ..blocks.program import TestFileError
from ..cad import CadError
from ..cad.names import sanitize
from ..measure.use import SUFFIX
from . import bench_session, measure_session, part_session, recent, templates
from .app_tests import part_test_files
from .bench_session import SessionError
from .server_common import ApiError, unset_folder, classify, remember_opened


ROBOT_TEMPLATES = ("swerve", "swerve-rev", "differential")


def _robot_part(robot: Path) -> Path | None:
    """The first part folder a robot file uses (a [[part]] whose `path` is a folder holding part.toml): its
    import file when the folder was made from CAD (import-origin.toml names it), else the folder. None for none."""
    try:
        raw = tomltext.loads(robot.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    parts = raw.get("part")
    for p in parts if isinstance(parts, list) else []:
        rel = p.get("path") if isinstance(p, dict) else None
        if not isinstance(rel, str):
            continue
        try:
            folder = (robot.parent / teamfolders.expand(rel)).resolve()    # {cad}/... in the team's CAD folder
        except teamfolders.TeamFolderError:
            continue                                                   # a team folder this computer hasn't set

        if not (folder / "part.toml").is_file():
            continue
        try:
            imp = (folder / tomltext.loads((folder / part_session.MARKER).read_text(encoding="utf-8"))["import"]).resolve()
            return imp if imp.is_file() else folder
        except (OSError, UnicodeDecodeError, ValueError, KeyError, TypeError):
            return folder
    return None


def _not_opened(path: Path) -> str | None:
    """What runs `path` when the editor doesn't open it (a climb script, a range file), else None."""
    kind = classify(path)
    if kind == "climb":
        return i18n.t("{name} is a climb script, which the editor doesn't open: play it with {command} (docs/guide/climbing.md)",
                      name=path.name, command=f"scrimmage climb run <robot config> --script {path.name}")
    if kind == "range":
        return i18n.t("{name} is a range file (a season's field: its goals, pieces and starts), which the editor doesn't "
                      "open: check it with {check}, or use it from a robot config's {range_table} (docs/guide/test-range.md)",
                      name=path.name, check=f"scrimmage range check {path.name}", range_table="[range]")
    return None


def _test_part(test: Path, robot: Path) -> Path | None:
    """The CAD import a test was made from by the Part tab's Test it (app_tests.test_from_part): the test is
    `<name>.test.toml` beside its stand-in `<name>-standin.toml`, and the import, named `<name>`, is in `parts/` there
    (or beside them). None for any other test: the Test tab then has no "Back to the part"."""
    end = ".test.toml"
    if not test.name.endswith(end):
        return None
    name = test.name[:-len(end)]
    if robot.name != f"{name}-standin.toml" or robot.parent.resolve() != test.parent.resolve():
        return None
    for cand in sorted((test.parent / "parts").glob("*.import.toml")) + sorted(test.parent.glob("*.import.toml")):
        try:
            head = tomltext.loads(cand.read_text(encoding="utf-8")).get("import")
        except (OSError, UnicodeDecodeError, ValueError):
            continue
        if isinstance(head, dict) and isinstance(head.get("name"), str) and (sanitize(head["name"]) or "part") == name:
            return cand.resolve()
    return None


def _part_test(imp_path: Path) -> dict | None:
    """The test the Part tab's Test it makes (or made) for the import at `imp_path`: {path, exists}, for the page's
    Setup and Test tabs on the part's page (and its Robot and Drive, the stand-in's, once the test exists)."""
    try:
        head = tomltext.loads(imp_path.read_text(encoding="utf-8")).get("import")
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    name = head.get("name") if isinstance(head, dict) else None
    if not isinstance(name, str):
        return None
    _, test = part_test_files(imp_path, name)
    return {"path": str(test), "exists": test.is_file()}


# What each of the tab bar's choosers lists (/api/app/files): its group's kinds of file, as classify names them
CHOOSER_KINDS = {"bench": ("session",), "part": ("import",), "test": ("test",), "robot": ("robot", "scenario"),
                 "measure": ("measure",)}
CHOOSER_MAX = 40        # files in one chooser
OTHER_MAX = 200         # other files (not opened here) a folder's listing shows, greyed
RECENT_PLACES = 5       # folders of files opened lately among Browse's places
# Windows' known folders for Browse's places: OneDrive (or a school's policy) can move them out of the home folder
KNOWN_FOLDERS = {"desktop": "B4BFCC3A-DB2C-424C-B029-7FE99A87C641",
                 "documents": "FDD39AD0-238F-46AF-ADB4-6C85480369C7",
                 "downloads": "374DE290-123F-4565-9164-39C4925E467B"}


def _known_folder(key: str) -> Path | None:
    """Where Windows keeps the user's Desktop, Documents or Downloads (SHGetKnownFolderPath); None elsewhere, or when
    Windows doesn't say."""
    if os.name != "nt":
        return None
    import ctypes
    import uuid

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16), ("Data3", ctypes.c_uint16),
                    ("Data4", ctypes.c_ubyte * 8)]
    u = uuid.UUID(KNOWN_FOLDERS[key])
    guid = GUID(u.fields[0], u.fields[1], u.fields[2], (ctypes.c_ubyte * 8).from_buffer_copy(u.bytes[8:]))
    found = ctypes.c_wchar_p()
    try:
        hr = ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(found))
    except (OSError, AttributeError):
        return None
    try:
        return Path(found.value) if hr == 0 and found.value else None
    finally:
        ctypes.windll.ole32.CoTaskMemFree(found)
EXAMPLES_ROOT = Path(__file__).resolve().parents[2] / "examples"   # the examples beside the code
SCAN_MAX = 200          # .toml files read while looking (a big folder isn't read to the end)
ROBOT_KEYS = ("part", "robot", "model", "range", "drivetrain")      # a robot config has one of these at the top


def _looks_like_robot(path: Path) -> bool:
    """A robot file, not just any .toml classify calls "robot" (its last guess): one of ROBOT_KEYS at the top."""
    try:
        raw = tomltext.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError):
        return False
    return any(k in raw for k in ROBOT_KEYS)


class FilesMixin:
    """The start page and its dialogs: what is open, the settings and team folders, Browse, Open and New."""

    def app_state(self) -> dict:
        with self._lock:
            mode = self.mode
            p = self.bench.folder if mode == "bench" else self.part.path if mode == "part" \
                else self.measure.path if mode == "measure" \
                else (self.test or self.scenario or self.robot).path if mode == "robot" else None
            unset = self._needs_folder()
            back = self.back if mode == "part" else None
            test = str(self.test.path) if self.test is not None else None
            if mode == "robot" and self.test is not None:
                # the part Test it made the test for, else the first part folder the test's robot uses
                back = _test_part(self.test.path, self.test.robot_path) or _robot_part(Path(self.test.robot_path))
            # a part's way back to the test Test it made for it is Test it again (it gives a motor added since an ID)
            via = mode == "part" and back is not None and back.name.endswith(".test.toml") \
                and _test_part(back, back.parent / f"{back.name[:-len('.test.toml')]}-standin.toml") \
                == Path(self.part.path).resolve()
            part_test = _part_test(Path(self.part.path)) if mode == "part" else None
            standin = mode == "robot" and self.test is not None and \
                Path(self.test.robot_path).name.endswith("-standin.toml")
        # where the New forms start: the open file's folder (a new idea session goes beside the open one, not in it)
        folder = None if p is None else Path(p) if mode == "bench" else Path(p).parent
        session_folder = None if p is None else Path(p).parent
        kind = None if back is None else "test" if back.name.endswith(".test.toml") \
            else "part" if back.name.endswith(".import.toml") or back.is_dir() else "robot"
        return {"mode": mode, "test": test, "path": str(p) if p is not None else None,
                "display_path": self._display(p) if p is not None else "", "recent": recent.recent(),
                "back": {"path": str(back), "display_path": self._display(back), "kind": kind,
                         "via_test_it": via} if back is not None else None,
                "part_test": part_test, "standin": standin,
                "examples": bench_session.examples(), "needs_folder": unset[0] if unset else None,
                "measure_kinds": measure_session.kinds(), "here": str(self.cwd),
                "folder": str(folder) if folder is not None else None,
                "session_folder": str(session_folder) if session_folder is not None else None}

    def _needs_folder(self) -> tuple[str, str] | None:
        """The team folder the open robot file (or the scenario's `config`) names that this computer hasn't set."""
        for d in (self.robot, self.scenario):
            if d is not None and d.doc is not None:
                unset = unset_folder(d.doc.unwrap())
                if unset is not None:
                    return unset
        return None

    def settings_state(self, have: str | None = None) -> dict:
        """`have`: the catalog_version the page already has; the catalog is left out while it is still that one."""
        language = settings.current_language()
        version = i18n.catalog_version(language)
        out = {"units": settings.current_units(), "table": units.table_json(), "language": language,
               "languages": i18n.languages(), "catalog_version": version, "theme": settings.load().theme,
               "warning": settings.problem_words(),
               "first_run": settings.first_run() and not self.ask_later}
        if have != version:
            out["catalog"] = i18n.catalog_json(language)
        return out

    def set_settings(self, body: dict) -> dict:
        """Save the Units, Language or Theme setting (or several). Under `scrimmage --units` or `--language` the menu still
        switches: this run follows it too. `ask_later: true` (the first-run question closed without a choice) saves
        nothing and stops asking until the editor is started again."""
        changes = {}
        try:
            if "units" in body:
                changes["units"] = settings.check_units(body["units"])
            if "language" in body:
                changes["language"] = settings.check_language(body["language"])
            if "theme" in body:
                changes["theme"] = settings.check_theme(body["theme"])
            later = body.get("ask_later") is True
            if not changes and not later:
                raise ValueError("send units, language or theme to change")
            if changes:
                settings.save(**changes)
        except ValueError as e:
            raise ApiError(400, str(e)) from None
        except OSError as e:
            raise ApiError(500, i18n.t("can't save {path}: {why}", path=settings.settings_path(),
                                       why=e.strerror or e)) from None
        if later:
            self.ask_later = True
        if "units" in changes and settings.overridden():
            settings.set_override(changes["units"])
        if "language" in changes and settings.language_overridden():
            settings.set_language_override(changes["language"])
        return self.settings_state()

    def get_folders(self) -> dict:
        known = teamfolders.folders()
        return {**{k: str(v) if v is not None else None for k, v in known.items()},
                "from_env": {k: bool(os.environ.get(f"SCRIMMAGE_{k.upper()}")) for k in teamfolders.FOLDERS}}

    def set_folder(self, body: dict) -> dict:
        """Remember where a team folder is on this computer; what is open is read again with it."""
        name, path = body.get("name"), body.get("path")
        if name not in teamfolders.FOLDERS:
            raise ApiError(400, i18n.t("name must be one of {choices}", choices=', '.join(teamfolders.FOLDERS)))
        p = None
        if path is not None:
            p = self._user_path(path, "a folder path")
            if not p.is_dir():
                raise ApiError(400, i18n.t("{path} is not a folder", path=self._display(p)))
        try:
            teamfolders.set_folder(name, p)
        except OSError as e:
            raise ApiError(500, i18n.t("can't save the team folders: {why}", why=e.strerror or e)) from None
        with self._lock:
            if self.mode == "robot":
                if self.robot is not None and self.robot.doc is not None:
                    self.robot.read_only_reason = None   # recomputed below: it may have been the unset folder
                if not (self.scenario is not None and self._point_robot()):
                    if self.robot is not None:
                        self.robot.version += 1
                    else:
                        self._robot_ver += 1
                self._revalidate()
                self._revalidate_scenario(bump=True)
                return {"ok": True, "robot_version": self.robot_version}
        return {"ok": True}

    def chooser_files(self, group) -> dict:
        """GET /api/app/files?group=G: the files the tab bar's chooser for group G offers to open (CHOOSER_KINDS):
        recent ones of its kinds first (newest first), then those in the working directory (and its parts/ folder,
        for parts; its folders of bench files, for bench), by name; the open file left out. Each {path, name, folder,
        kind, recent}."""
        kinds = CHOOSER_KINDS.get(group)
        if kinds is None:
            raise ApiError(400, i18n.t("group must be one of {choices}, not {value}",
                                       choices=", ".join(CHOOSER_KINDS), value=repr(group)))
        with self._lock:
            mode = self.mode
            here = self.bench.folder if mode == "bench" else self.part.path if mode == "part" \
                else self.measure.path if mode == "measure" \
                else (self.test or self.scenario or self.robot).path if mode == "robot" else None
        here = Path(here).resolve() if here is not None else None
        seen: set[Path] = {here} if here is not None else set()
        out: list[dict] = []

        def add(p: Path, kind: str, is_recent: bool) -> None:
            r = p.resolve()
            if r in seen or len(out) >= CHOOSER_MAX:
                return
            seen.add(r)
            out.append({"path": str(r), "name": r.name, "folder": self._display(r.parent), "kind": kind,
                        "recent": is_recent})

        for e in recent.recent():
            if e["kind"] in kinds and (e["kind"] != "robot" or _looks_like_robot(Path(e["path"]))):
                add(Path(e["path"]), e["kind"], True)
        found = []
        budget = [SCAN_MAX]

        def tomls(d: Path) -> list[Path]:
            try:
                items = sorted((p for p in d.iterdir() if p.suffix.lower() == ".toml" and p.is_file()
                                and not p.name.startswith(".")), key=lambda p: p.name.lower())
            except OSError:
                return []
            items = items[:max(budget[0], 0)]
            budget[0] -= len(items)
            return items

        if group == "bench":
            try:
                dirs = sorted((p for p in self.cwd.iterdir() if p.is_dir() and not p.name.startswith(".")),
                              key=lambda p: p.name.lower())
            except OSError:
                dirs = []
            for d in [self.cwd, *dirs]:
                if any(classify(p) == "bench" for p in tomls(d)):
                    found.append((d, "session"))
        else:
            folders = [self.cwd] + ([self.cwd / "parts"] if group == "part" and (self.cwd / "parts").is_dir() else [])
            for d in folders:
                for p in tomls(d):
                    k = classify(p)
                    if k in kinds and (k != "robot" or _looks_like_robot(p)):
                        found.append((p, k))
            if group == "part" and (self.cwd / "parts").is_dir():
                # part folders with no import file to list (made by hand, by a plugin, or copied in): the folder
                try:
                    subs = sorted((d for d in (self.cwd / "parts").iterdir() if d.is_dir() and not d.name.startswith(".")
                                   and (d / "part.toml").is_file() and not (d / part_session.MARKER).is_file()),
                                  key=lambda d: d.name.lower())
                except OSError:
                    subs = []
                found.extend((d, "import") for d in subs)
        for p, k in found:
            add(p, k, False)
        return {"group": group, "files": out, "here": str(self.cwd)}

    def browse(self, folder) -> dict:
        """A folder's listing for the page's folder explorer (start.js browseList): {dir, parent, crumbs, entries,
        more, places, select}. `folder` may be a file's path: its folder then, with the file as `select`. crumbs:
        the folders from the top down to this one ({name, path}). entries: the folders (part: a part folder or an
        Inventor export), then the .toml files (kind: classify's) and CAD files ("cad"), then up to OTHER_MAX other
        files ("other", shown greyed; `more` counts the rest); hidden ones left out. places: see _places."""
        d = self._user_path(folder, "a folder path") if folder else self.cwd
        select = None
        if d.is_file():
            d, select = d.parent, str(d)
        if not d.is_dir():
            raise ApiError(400, i18n.t("{path} is not a folder", path=self._display(d)))
        try:
            items = sorted(d.iterdir(), key=lambda p: p.name.lower())
        except OSError as e:
            raise ApiError(400, i18n.t("can't read {path}: {why}", path=self._display(d), why=e.strerror or e)) from None
        folders, files, others = [], [], []
        more = 0
        for p in items:
            if p.name.startswith("."):
                continue
            try:
                is_dir, is_file = p.is_dir(), p.is_file()
            except OSError:
                continue
            if is_dir:   # part: a part folder or an Inventor export, which opens as a part
                folders.append({"name": p.name, "path": str(p), "kind": "folder", "part": part_session.is_part_target(p)})
            elif is_file and p.suffix.lower() == ".toml":
                files.append({"name": p.name, "path": str(p), "kind": classify(p)})
            elif is_file and p.suffix.lower() in part_session.CAD_SUFFIXES:
                files.append({"name": p.name, "path": str(p), "kind": "cad"})
            elif is_file:
                if len(others) < OTHER_MAX:
                    others.append({"name": p.name, "path": str(p), "kind": "other"})
                else:
                    more += 1
        crumbs = [{"name": q.name or str(q), "path": str(q)} for q in reversed([d, *d.parents])]
        return {"dir": str(d), "parent": str(d.parent) if d.parent != d else None, "crumbs": crumbs,
                "entries": folders + files + others, "more": more, "places": self._places(), "select": select}

    def _places(self) -> list[dict]:
        """Where the explorer can jump ({key, name, path}; the page words each key): the working folder ("here"),
        home, the Desktop, Documents and Downloads (where Windows keeps them, else in home), the examples, the team's
        CAD and code folders when set, the folders of files opened lately ("recent", a few), and on Windows each drive
        ("drive"). Only folders that are there."""
        out: list[dict] = []
        seen: set[str] = set()

        def add(key: str, path: Path, name: str | None = None) -> None:
            try:
                ok = path.is_dir()
            except OSError:
                ok = False
            if ok and str(path) not in seen:
                seen.add(str(path))
                out.append({"key": key, "name": name or path.name or str(path), "path": str(path)})
        add("here", self.cwd)
        home = Path.home()
        add("home", home)
        for key, sub in (("desktop", "Desktop"), ("documents", "Documents"), ("downloads", "Downloads")):
            known = _known_folder(key)
            add(key, known if known is not None and known.is_dir() else home / sub)
        add("examples", self.cwd / "examples" if (self.cwd / "examples").is_dir() else EXAMPLES_ROOT)
        for name, path in teamfolders.folders().items():
            if path is not None:
                add(name, Path(path))
        n = 0
        for e in recent.recent():
            if n >= RECENT_PLACES:
                break
            p = Path(e["path"])
            folder = p if e["kind"] in ("session",) and p.is_dir() else p.parent
            before = len(out)
            add("recent", folder)
            n += len(out) > before
        if os.name == "nt":
            drives = os.listdrives() if hasattr(os, "listdrives") else [f"{c}:\\" for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if os.path.exists(f"{c}:\\")]
            for dr in drives:
                add("drive", Path(dr), dr.rstrip("\\"))
        return out

    def open_path(self, path, kind: str | None = None, parts_dir: Path | None = None) -> dict:
        """Open a robot config, scenario, bench file (its folder as the session, that file on stage), folder, import
        file, CAD file or part folder (see _load for kind and parts_dir)."""
        p = self._user_path(path, "a file or folder path")
        if not p.exists():
            raise ApiError(400, i18n.t("{path} doesn't exist", path=self._display(p)))
        if p.is_file() and p.suffix.lower() not in (".toml", *part_session.CAD_SUFFIXES):
            raise ApiError(400, i18n.t("{path} is not a robot config, scenario, bench file, CAD file or folder",
                                       path=self._display(p)))
        refused = _not_opened(p) if p.is_file() else None
        if refused:
            raise ApiError(400, refused)
        with self._lock:
            self._check_can_open()
            try:
                with self.bench_jobs.gate():   # no job can queue on the old session while it is replaced
                    self._load(p, kind=kind, parts_dir=parts_dir)
            except OSError as e:
                raise ApiError(400, i18n.t("can't read {path}: {why}", path=self._display(p), why=e.strerror or e)) from None
            except (CadError, TestFileError) as e:
                raise ApiError(400, str(e)) from None
        self.bench_jobs.stop()    # idle (refused above while a job is active); outside the lock: it joins
        self.bench_jobs.clear()
        remember_opened(p)
        self.remember_part()
        return {"ok": True}

    def new_import(self, body: dict) -> dict:
        """New part from CAD: open a Browse-picked source in place (its import file in parts/ next to it, or next
        to the robot config `robot`)."""
        p = self._user_path(body.get("path"), "the CAD file to import")
        if not (p.is_file() and p.suffix.lower() in part_session.CAD_SUFFIXES) and not (
                p.is_dir() and any(f.suffix.lower() in part_session.CAD_SUFFIXES for f in p.iterdir())):
            raise ApiError(400, i18n.t("{path} is not a STEP, STL or OBJ file (or a folder of STL/OBJ files)",
                                       path=self._display(p)))
        parts_dir = None
        if body.get("robot") is not None:
            robot = self._user_path(body.get("robot"), "the robot config the part is for")
            if not robot.is_file() or classify(robot) != "robot":
                raise ApiError(400, i18n.t("{path} is not a robot config", path=self._display(robot)))
            parts_dir = robot.parent / "parts"
        return self.open_path(str(p), kind="import", parts_dir=parts_dir)

    def upload(self, stream, length: int, filename: str | None, files: list | None = None,
               again: bool = False) -> tuple[int, dict]:
        """A dropped CAD file: into the open import's parts/<name>.source/ (re-imported from there), or, with no
        part open, a new import in parts/ (next to the robot config in robot mode, else the working directory).
        `files` ([(name, size)], more than one) is several STL or OBJ files sent one after another: they go in
        .source/meshes/ and are read together, as a folder of them. `again` is Import again on a copied source:
        the settings are kept as for an ordinary re-import."""
        if files is not None and len(files) == 1:
            filename, files = files[0][0], None

        def save(folder: Path) -> Path:
            if files is None:
                return part_session.save_upload(stream, length, filename, folder)
            return part_session.save_uploads(stream, length, files, folder)
        with self._lock:
            part, base = self.part, (self._base_dir() if self.mode == "robot" else self.cwd)
        if part is not None:
            return part.replace_source(save(part.source_folder()), again)
        with self._lock:
            self._check_can_open()
        if files is None:
            name = sanitize(Path(part_session.upload_name(filename)).stem)
        else:
            names = [part_session.upload_name(n) for n, _ in files]
            part_session.upload_set(names)
            name = part_session.upload_stem(names)
        imp = part_session.free_import(base / "parts", name)
        dest = save(imp.with_name(imp.name[:-len(part_session.SUFFIX)] + ".source"))
        with self._lock:
            self._check_can_open()
            with self.bench_jobs.gate():
                self._load(imp, kind="import", source=dest)
        self.bench_jobs.stop()
        self.bench_jobs.clear()
        self.remember_part()
        return 200, self.part.state()

    def _new_folder_of(self, body: dict) -> Path:
        """The folder a New form asks for (`folder`, default where Scrimmage started)."""
        folder = body.get("folder")
        return self.cwd if folder is None else self._user_path(folder, "a folder path")

    def _make_folders(self, folder: Path) -> list[str]:
        """Make `folder` and any missing folders above it; those made, top first, as the page shows paths."""
        missing = []
        for d in (folder, *folder.parents):
            if d.exists():
                break
            missing.append(d)
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise ApiError(400, i18n.t("can't make the folder {path}: {why}", path=self._display(folder),
                                       why=e.strerror or e)) from None
        return [self._display(d) for d in reversed(missing)]

    def make_folder(self, body: dict) -> dict:
        """Browse's New folder: one folder `name` in the folder `dir`."""
        d = self._user_path(body.get("dir"), "a folder path")
        if not d.is_dir():
            raise ApiError(400, i18n.t("{path} is not a folder", path=self._display(d)))
        name = body.get("name")
        name = name.strip() if isinstance(name, str) else ""
        if name in ("", ".", "..") or re.search(r"[/\\\0]", name):
            raise ApiError(400, i18n.t("type a folder name, without / or \\"))
        p = d / name
        try:
            p.mkdir()
        except FileExistsError:
            raise ApiError(400, i18n.t("{path} already exists; choose another name", path=self._display(p))) from None
        except OSError as e:
            raise ApiError(400, i18n.t("can't make the folder {path}: {why}", path=self._display(p),
                                       why=e.strerror or e)) from None
        return {"ok": True, "path": str(p)}

    def new(self, body: dict) -> dict:
        """Write a new robot config (from a template), scenario (for a robot config), measurement file (a kind's
        starter) or session folder, then open it. `path` is relative to `folder` (default: where Scrimmage started)
        and may start with folders; missing ones are made and listed as `made`. A path that exists is refused; a
        robot or scenario path without .toml gets it, and a measurement file's name without .measure.toml gets
        that."""
        kind = body.get("kind")
        if kind == "import":
            return self.new_import(body)
        if kind not in ("robot", "scenario", "session", "measure"):
            raise ApiError(400, i18n.t("kind must be robot, scenario, session, measure or import"))
        name = body.get("path")
        base = self._new_folder_of(body)
        if not isinstance(name, str) or not name.strip():
            raise ApiError(400, i18n.t("path must be {what}", what="a file or folder path"))
        if re.split(r"[/\\]", name)[-1].strip() in ("", ".", ".."):
            raise ApiError(400, i18n.t("{name} has no file name at the end; type one", name=name))
        q = Path(name).expanduser()
        p = (q if q.is_absolute() else base / q).resolve()
        if kind == "measure" and not p.name.lower().endswith(SUFFIX):
            p = p.with_name(p.name.removesuffix(".toml") + SUFFIX)
        elif kind not in ("session", "measure") and p.suffix.lower() != ".toml":
            p = p.with_name(p.name + ".toml")
        if p.exists():
            raise ApiError(400, i18n.t("{path} already exists; choose another name", path=self._display(p)))
        self._check_can_open()
        text = None
        if kind == "robot":
            if body.get("template") not in ROBOT_TEMPLATES:
                raise ApiError(400, i18n.t("template must be one of {choices}", choices=', '.join(ROBOT_TEMPLATES)))
            text = templates.new_config(body["template"])
        elif kind == "scenario":
            robot = self._user_path(body.get("robot"), "the robot config the scenario runs")
            if not robot.is_file() or classify(robot) != "robot":
                raise ApiError(400, i18n.t("{path} is not a robot config", path=self._display(robot)))
            text = templates.new_scenario(self._portable(robot, p.parent))
        elif kind == "measure":
            try:
                text = measure_session.new_text(body.get("measure"))
            except SessionError as e:
                raise ApiError(400, e.message) from None
        made = self._make_folders(p.parent)
        try:
            if text is None:
                p.mkdir()
            else:
                with open(p, "x", encoding="utf-8") as f:
                    f.write(text)
        except FileExistsError:
            raise ApiError(400, i18n.t("{path} already exists; choose another name", path=self._display(p))) from None
        except OSError as e:
            raise ApiError(400, i18n.t("can't write {path}: {why}", path=self._display(p), why=e.strerror or e)) from None
        return {**self.open_path(str(p)), "made": made}
