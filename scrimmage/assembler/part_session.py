"""The Part tab's session: one CAD import (`<name>.import.toml`), or one plugin-made part folder, kept in step with
the files on disk.

Import mode (`PartSession`). The import file holds the student's choices (scrimmage/cad/settings.py); the CAD source
it names (`{cad}/...` expanded, else relative to the import file's folder) is read once into memory and again only
on Import again or a dropped file. Every edit is saved at once and goes on a 50-step undo history. One build worker
thread per session ("part-build") then runs `build_parts` and `write_parts` on a copy of the latest settings; edits
made while it builds win (a build made stale before it is written is thrown away and the newest settings built).
`write_parts` records the folders it wrote in the copy's `written`; the worker puts that record on the session's
latest settings (never a stale copy: an edit's undo keeps the newest record too) and saves the import file under the
session lock, noting the file's signature so the save isn't taken for an outside edit.

A poll thread ("part-poll") every 0.25 s picks up outside edits of the import file (they go on the undo history
and rebuild); a file that stops reading as an import file makes the session read-only, saying why, until it reads
again. A source that can't be read (the `cad` extra missing, the file moved) makes it read-only too, with the
CadError's plain message, until Import again or a dropped file reads one.

Plugin mode (`plugin_session.PluginSession`, on the same `_Session` base): a part folder without an
`import-origin.toml` marker (the FreeCAD add-on's).

Every change bumps one `version`, which the page long-polls. An edit is refused (409) when the settings changed
after the version the page sent (`_changed_at`): a build finishing doesn't make the page's version stale.
Lock order: the App's lock, then a session's; a session never takes the App's lock.
"""

from __future__ import annotations

import base64
import copy
import dataclasses
import logging
import shutil
import threading
import time
import tomllib
from pathlib import Path

import numpy as np

from .. import i18n, teamfolders
from ..cad import CadError
from ..cad.axis import fit_axis, piece_axis
from ..cad.bodies import assembly_diagonal, is_hardware
from ..cad.build import MARKER, BuildResult, _resolve, body_home, build_parts, part_folder, write_parts
from ..cad.checklist import checklist
from ..cad.edits import EditError, apply_edit
from ..cad.frame import to_robot
from ..cad.inventor_export import is_export
from ..cad.mass import MATERIALS, density, mesh_inertial
from ..cad.matching import match
from ..cad.names import sanitize
from ..cad.settings import FileChanged, file_lock, new_import, read_import, reimport, suggestion_for, write_import
from ..cad.source import load_source
from ..motors import MOTORS
from ..parts.grip import GRIP_MATERIALS, set_grip
from ..parts.model import PartError
from ..parts.overlay import OVERLAY
from .bench_session import SessionError
# part_files' names, used here and re-exported (the App's mixins, app_files.py, and the tests use them as part_session.<name>)
from .part_files import (CAD_SUFFIXES, MAX_UPLOAD, MESH_FOLDER, SUFFIX, export_identity,  # noqa: F401
                         find_import_for_export, free_import, import_for_source,
                         is_part_target, part_file_folder, parts_dir_for, save_upload, save_uploads, source_text, upload_name,
                         upload_set, upload_stem)
from .. import tomltext

POLL_PERIOD = 0.25
POLL_SECONDS = 25.0
SAVE_TRIES = 5          # a re-import or a build's record put again on settings another tab saved meanwhile
HISTORY = 50
PIECE_OPS = ("set_material", "move_pieces", "new_body", "leave_out")
log = logging.getLogger("scrimmage.assembler")


def need_step() -> str:
    """Why a plugin part can't take a per-piece edit, in the user's language."""
    return i18n.t("per-piece materials need the STEP: import it instead")


def materials() -> dict:
    """GET /api/part/materials: the materials (key -> label, density, printed), the motor names and the grip materials
    a body's Grip picker offers ([key, label, friction estimate], parts/grip.py's order)."""
    return {"materials": {k: {**dataclasses.asdict(m), "label": i18n.translated(m.label)} for k, m in MATERIALS.items()},
            "motors": sorted(MOTORS),
            "grips": [[k, i18n.translated(label), mu] for k, (label, mu) in GRIP_MATERIALS.items()]}


def _changed() -> str:
    """Why an edit made on settings no longer current is refused (409), in the user's language."""
    return i18n.t("the import changed (another tab, or an outside edit); the page has reloaded it")


def _sig(*paths: Path):
    out = []
    for p in paths:
        try:
            st = p.stat()
            out.append((st.st_mtime_ns, st.st_size, st.st_ino))
        except OSError:
            out.append(None)
    return tuple(out)


def _floats(x) -> list[float]:
    return [float(v) for v in x]


def _mesh(v, f) -> dict:
    vert = np.ascontiguousarray(v, dtype="<f4")
    face = np.ascontiguousarray(f, dtype="<i4")
    return {"vert": base64.b64encode(vert.tobytes()).decode(), "face": base64.b64encode(face.tobytes()).decode()}


def _refused(e: EditError) -> tuple[int, dict]:
    return 400, {"ok": False, "field": e.field, "message": e.message, "error": e.message,
                 "errors": [{"field": e.field, "message": e.message}]}


def open_part(path: Path, version: int, parts_dir: Path | None = None,
              source: Path | None = None) -> "_Session":
    """The session for an import file, a CAD source (a file or a folder of meshes: its import file in `parts_dir`,
    default the parts/ folder next to it, is created when there is none) or a part folder; with `source`, `path` is
    the import file to make from it. CadError when an import-made folder's import file is gone."""
    path = Path(path).resolve()
    if source is not None:
        return PartSession(path, version, source=source)
    path = part_file_folder(path) or path   # a part folder's part.toml: the folder
    if path.is_dir() and (path / "part.toml").is_file():
        if not (path / MARKER).is_file():
            from .plugin_session import PluginSession
            return PluginSession(path, version)
        try:
            rel = tomltext.loads((path / MARKER).read_text(encoding="utf-8"))["import"]
            imp = (path / rel).resolve()
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError, KeyError, TypeError):
            raise CadError(i18n.t("{name}'s {marker} can't be read: open the CAD file again to remake it.",
                                  name=path.name, marker=MARKER)) from None
        if not imp.is_file():
            raise CadError(i18n.t("{name} was made from {rel}, which is gone: open the CAD file again to remake it.",
                                  name=path.name, rel=rel))
        return PartSession(imp, version)
    if path.is_file() and path.name.lower().endswith(".toml"):
        return PartSession(path, version)
    if path.is_dir() and is_export(path):
        return _open_export(path, version, parts_dir or parts_dir_for(path))
    return PartSession(import_for_source(path, parts_dir or path.parent / "parts"), version, source=path)


def _open_export(folder: Path, version: int, parts_dir: Path) -> "PartSession":
    """The session for an Inventor export folder (its import file in `parts_dir`, find_import_for_export's): an import
    file for the same assembly that names another place (the export moved, or the CAD folder was set since) is
    adopted first (_adopt); the import file records the assembly's identity; and the export is read again and
    reconciled at once when the inventor.json read isn't the one the import file was last reconciled with
    (ImportFile.export: Inventor sent it again since, or an import file from before the stamp), which a tab already
    open on the import file follows as an outside edit (_sync reads the source again for it)."""
    imp, adopt = find_import_for_export(folder, parts_dir)
    ident = export_identity(folder)
    refused = None
    if adopt is not None:
        why = _adopt(Path(folder).resolve(), imp, adopt, ident)
        if why is not None and not imp.is_file():
            # a fresh import here would name this export, so the old choices would never be looked for again:
            # nothing is made, and the next open tries again
            def refused(old=adopt, name=imp.name, why=why) -> str:
                return i18n.t("Your choices for this assembly are in {old}, but they couldn't be brought over to "
                              "{name} ({why}). Check that the folder can be written, then open the export again.",
                              old=str(old), name=name, why=why)
    made = imp.is_file()
    session = PartSession(imp, version, source=folder, refused=refused)
    with session._lock:     # recorded when it can be (an older import file, a new one); a refused save changes nothing
        if (session.imp is not None and session.read_only_reason is None and ident is not None
                and session.imp.assembly != ident):
            new = copy.deepcopy(session.imp)
            new.assembly = ident
            try:
                if session._save(new):
                    session.imp = new
            except SessionError as e:
                log.warning("couldn't record the assembly in %s: %s", session.path, e)
    if made:
        with session._lock:
            stale = (session.imp is not None and session.src is not None and session.src.stamp is not None
                     and session.imp.export != session.src.stamp)
        if stale:
            try:
                session.reimport({})
            except SessionError:
                pass        # the session says why it can't (read_only_reason, the build's message)
    return session


def _adopt(folder: Path, path: Path, adopt: Path, ident: str | None) -> str | None:
    """Make the import file `adopt` (one for the same assembly naming another place) `folder`'s, at `path`: its
    source rewritten to `folder` (as source_text stores it) and its assembly set. From elsewhere (parts/ beside the
    assembly, when the CAD folder was set since), it and its <name>.source/ folder are copied to `path` (built part
    folders aren't: the next build makes them again); the old copy, like the old export, is left alone. Saved only
    over what was read (a file changed meanwhile is left as it is). None when done (or another tab did it), else
    why it couldn't be (nothing then written)."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with file_lock(path):
            moved = adopt.resolve() != path.resolve()
            if moved and path.exists():
                return                                      # another tab made it meanwhile: that one is used
            seen = _sig(path)
            imp = read_import(adopt)
            imp.source = source_text(folder, path)
            if ident is not None:
                imp.assembly = ident
            write_import(imp, path, unchanged=lambda: _sig(path) == seen)
            old = adopt.with_name(adopt.name[:-len(SUFFIX)] + ".source")
            new = path.with_name(path.name[:-len(SUFFIX)] + ".source")
            if moved and old.is_dir() and not new.exists():
                try:
                    shutil.copytree(old, new)
                except OSError as e:     # the choices are in: <name>.source/ only holds sent CAD files
                    log.warning("couldn't copy %s to %s: %s", old, new, e)
    except FileChanged:
        return None                         # another tab changed it meanwhile: the session follows that one
    except (CadError, OSError) as e:
        log.warning("couldn't adopt %s for %s: %s", adopt, folder, e)
        return str(e) if isinstance(e, CadError) else str(e.strerror or e)
    return None


# ---------------------------------------------------------------- what both modes share

class _Session:
    mode = ""

    def __init__(self, version: int):
        self.version = version
        self._changed_at = version            # the version at which the settings last changed
        self._lock = threading.RLock()
        self._cond = threading.Condition(self._lock)
        self._undo: list = []
        self._redo: list = []
        self._messages: list[str] = []
        self._closed = False
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        # a new export handed over by a second `scrimmage edit` (running.py): how many, and whether the last came
        # from Inventor; the state's `sent`, so the page says so. _seen: the newest version a page's poll had seen.
        self.sent = {"count": 0, "inventor": False}
        self._seen = -1

    def _start(self, *targets) -> None:
        for name, fn in targets:
            t = threading.Thread(target=fn, daemon=True, name=name)
            self._threads.append(t)
            t.start()

    def _bump(self, changed: bool = False) -> None:
        self.version += 1
        if changed:
            self._changed_at = self.version
        self._cond.notify_all()

    def _push(self, old) -> None:
        self._undo = [*self._undo, old][-HISTORY:]
        self._redo = []

    def _check_open(self) -> None:
        if self._closed:
            raise SessionError(409, i18n.t("the part was closed"))

    def _fresh(self, body: dict) -> None:
        v = body.get("version")
        if not isinstance(v, int) or isinstance(v, bool):
            raise SessionError(400, i18n.t("version (the integer from the state) is required"))
        if v < self._changed_at:
            raise SessionError(409, _changed())

    def _poll(self) -> None:
        while not self._stop.wait(POLL_PERIOD):
            try:
                with self._lock:
                    if not self._closed:
                        self._sync()
            except Exception:   # never let one bad read stop the session following the files
                log.exception("part session poll")

    def wait_state(self, since: int | None) -> dict:
        end = time.monotonic() + POLL_SECONDS
        with self._cond:
            if since is not None and since > self._seen:
                self._seen = since
                self._cond.notify_all()
            while since is not None and self.version == since and not self._closed and time.monotonic() < end:
                self._cond.wait(1.0)
            return self.state()

    def export_sent(self, inventor: bool) -> int:
        """A new export was handed over (and read again, in import mode): the state says so. The version it shows."""
        with self._cond:
            self.sent = {"count": self.sent["count"] + 1, "inventor": bool(inventor)}
            self._bump()
            return self.version

    def page_saw(self, version: int, timeout: float) -> bool:
        """Whether a page polls on from `version` (or newer) within `timeout` s: an open page answers a change at
        once, a closed tab never does (its last long poll still waits on the server)."""
        end = time.monotonic() + timeout
        with self._cond:
            while self._seen < version and not self._closed:
                left = end - time.monotonic()
                if left <= 0:
                    return False
                self._cond.wait(left)
            return self._seen >= version

    def close(self) -> None:
        self._stop.set()
        with self._cond:
            self._closed = True
            self._cond.notify_all()
        for t in self._threads:
            if t is not threading.current_thread():
                t.join(timeout=30)

    def axis(self, body: dict) -> dict:
        raise SessionError(400, i18n.t("a part from the CAD plugin has no CAD file to measure: import the STEP instead"))

    def reimport(self, body: dict) -> tuple[int, dict]:
        raise SessionError(400, i18n.t("a part from the CAD plugin has no CAD file to read again: import the STEP instead"))

    def replace_source(self, path: Path, again: bool = False) -> tuple[int, dict]:
        raise SessionError(400, i18n.t("a part from the CAD plugin has no CAD file to replace: import the STEP instead"))

    def source_folder(self) -> Path:
        raise SessionError(400, i18n.t("a part from the CAD plugin has no CAD file to replace: import the STEP instead"))


# ---------------------------------------------------------------- import mode

@dataclasses.dataclass(frozen=True)
class GripStep:
    """A grip change on the import's undo history (ruling P29): `grip` is what Undo (or Redo) writes back for part
    `part`'s body `body` (None: no grip). A grip lives in the built folder's own edits, not in the import file."""
    part: str
    body: str
    grip: str | float | None


class PartSession(_Session):
    mode = "import"

    def __init__(self, import_path: Path, version: int = 0, source: Path | None = None, refused=None):
        """Open `import_path`; when it doesn't exist yet, it is made from `source` (a CAD file or mesh folder) once
        that reads (so a missing `cad` extra leaves nothing behind). `refused` (a function wording why, or None): a
        missing import file isn't made; the part is read-only with that reason until the file appears."""
        super().__init__(version)
        self.path = Path(import_path).resolve()
        self.imp = None
        self.src = None
        self._pending = Path(source).resolve() if source is not None else None   # the source of an import to make
        self._file_problem: str | None = None
        self._src_problem: str | None = None
        # functions wording each again when the Language setting changes (_reword), or None for one only a new read
        # of the CAD file or a build can word again (docs/guide/settings.md, known gaps)
        self._file_words = self._src_words = None
        self._words_lang = i18n.current_language()
        self._sig = None
        self._info: dict = {}                   # piece key -> (volume, com in CAD coordinates, hardware)
        self._src_n = 0                         # counts source reads (the view's cache key)
        self._view_key = self._view = None
        self._guessed: set[str] = set()
        # an Inventor source: what inventor_suggest says of it (worked out at each read), and the notes the checklist
        # shows (the suggestion's own, and a re-import's); never in the import file
        self._suggestion = None
        self._notes: list = []
        self._result: BuildResult | None = None
        self._build = {"state": "idle", "message": None}
        self._gen = self._built_gen = 0
        with self._lock:
            if self.path.exists():
                self._sync()
            elif refused is not None:
                self._file_words = refused
                self._file_problem = refused()
            else:
                self._make()
        self._start(("part-poll", self._poll), ("part-build", self._work))

    @property
    def read_only_reason(self) -> str | None:
        self._reword()
        return self._file_problem or self._src_problem

    def _reword(self) -> None:
        """Why the part can't be edited, again in the Language setting when it changed since (an import file deleted
        or with a TOML error, a team folder this computer hasn't set, a CAD file with no pieces). A CAD file that
        can't be read and the build's messages keep their words until it is read or built again."""
        lang = i18n.current_language()
        if lang == self._words_lang:
            return
        self._words_lang = lang
        if self._file_problem is not None and self._file_words is not None:
            self._file_problem = self._file_words()
        if self._src_problem is not None and self._src_words is not None:
            self._src_problem = self._src_words()

    def _stem(self) -> str:
        n = self.path.name
        return n[:-len(SUFFIX)] if n.endswith(SUFFIX) else sanitize(self.path.stem)

    # -- the source ---------------------------------------------------------------------------------
    def _source_path(self, imp=None) -> Path | None:
        """Where the settings' source is (R9: {cad}/{code} expanded, else beside the import file); the source to
        make an import from while there are no settings yet. None (with _src_problem) for an unknown team folder."""
        imp = imp or self.imp
        if imp is None:
            return self._pending
        try:
            return _resolve(imp.source, self.path)
        except CadError as e:
            self._src_problem = str(e)

            def again(text: str = str(e), source=imp.source) -> str:
                try:
                    _resolve(source, self.path)
                except CadError as e2:
                    return str(e2)
                return text
            self._src_words = again
            return None

    def _read(self, path: Path | None, units: str | None):
        """The source read from `path`, or None with _src_problem saying why (and the build marked failed)."""
        if path is None:
            return None
        try:
            src = load_source(path, units)
        except CadError as e:
            self._src_problem, self._src_words = str(e), None
            self._build = {"state": "failed", "message": str(e)}
            return None
        if not src.pieces:
            self._src_words = lambda: i18n.t("{name} has no pieces to import: export the parts, not an empty file.",
                                             name=path.name)
            self._src_problem = self._src_words()
            return None
        return src

    def _try_read(self, imp, units: str | None):
        """The source `imp` names, read with `units`; 400 with the reason when it can't be (nothing changes)."""
        keep = self._src_problem, self._src_words, self._build
        path = self._source_path(imp)
        src = self._read(path, units) if path is not None else None
        problem = self._src_problem
        self._src_problem, self._src_words, self._build = keep
        if src is None:
            raise SessionError(400, problem or i18n.t("the CAD file can't be read"))
        return src

    def _use(self, src) -> None:
        """Make `src` (just read) the source: its pieces' volumes, centers and hardware guesses are kept."""
        self.src, self._src_problem, self._src_words, self._src_n = src, None, None, self._src_n + 1
        diag = assembly_diagonal(src.pieces)
        self._info = {}
        for p in src.pieces:
            i = mesh_inertial(p.v, p.f, 1.0)
            self._info[p.key] = (float(i.mass), np.asarray(i.com, float), is_hardware(p, diag))
        self._suggestion = suggestion_for(src)
        self._notes = list(self._suggestion.notes) if self._suggestion is not None else []

    def _make(self) -> None:
        """A first import of the pending source (nothing is written while it can't be read, nor when another tab
        made the import file meanwhile: the session follows that one)."""
        src = self._read(self._pending, None)
        if src is None:
            self._bump()
            return
        self._use(src)
        self._try_commit(None, new_import(src, self._stem(), Path(source_text(self._pending, self.path)),
                                          self.path.parent, self._suggestion), [])

    # -- keeping in step with the import file ---------------------------------------------------------
    def _save(self, imp) -> bool:
        """Save `imp` as the import file, only over the file this session last read or wrote (the save is
        conditional, under the file's lock: a save that waits out a held file never lands on what another tab or
        program wrote meanwhile). False, with nothing written and that file picked up (_sync), when it changed."""
        seen = self._sig if self._sig is not None else (None,)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with file_lock(self.path):
                write_import(imp, self.path, unchanged=lambda: _sig(self.path) == seen)
                self._sig = _sig(self.path)
        except FileChanged:
            self._sync()
            return False
        except OSError as e:
            raise SessionError(500, i18n.t("can't save {path}: {why}", path=self.path.name, why=e.strerror or e)) from None
        return True

    def _try_commit(self, old, new, msgs: list[str], push: bool = True) -> bool:
        """Make `new` the settings: saved, on the history (when `push`), rebuilt. False, with nothing changed but
        the import file another tab wrote picked up, when the file changed since this session read it."""
        if not self._save(new):
            return False
        if push and old is not None:
            self._push(old)
        self.imp, self._messages = new, msgs
        self._schedule()
        self._bump(changed=True)
        return True

    def _commit(self, old, new, msgs: list[str], push: bool = True) -> None:
        """_try_commit, refused (409) when the file changed: the edit was made on settings no longer current."""
        if not self._try_commit(old, new, msgs, push):
            raise SessionError(409, _changed())

    def _schedule(self) -> None:
        """A build of the newest settings (lock held). Says "building" at once when the worker will take it up (the
        same test as _work's), so the edit's own answer says so and a grip set before the worker wakes is refused."""
        self._gen += 1
        if (self._build["state"] != "building" and self.imp is not None and self.src is not None
                and self.read_only_reason is None):
            self._build = {"state": "building", "message": None}
        self._cond.notify_all()

    def _sync(self) -> None:
        """Pick up an outside edit of the import file (lock held)."""
        sig = _sig(self.path)
        if sig == self._sig or (sig == (None,) and self.imp is None):   # (not made yet: the source didn't read)
            return
        self._sig = sig
        if sig == (None,):
            self._file_words = lambda: i18n.t("{name} was deleted; put it back, or open the CAD file again to make a "
                                              "new one", name=self.path.name)
            self._file_problem = self._file_words()
            self._bump()
            return
        try:
            new = read_import(self.path)
        except CadError as e:
            def again(why=e) -> str:        # the file read again, for its problem in the new words
                try:
                    read_import(self.path)
                except CadError as e2:
                    why = e2
                except OSError:
                    pass
                return i18n.t("{why} Fix it in a text editor.", why=why)
            self._file_words = again
            self._file_problem = i18n.t("{why} Fix it in a text editor.", why=e)
            self._bump()
            return
        self._file_problem = self._file_words = None
        old = self.imp
        if old is not None:
            new.written = {**old.written, **new.written}   # never forget a folder a build wrote
            self._push(old)
        self.imp, self._messages = new, []
        if old is None or (old.source, old.units, old.export) != (new.source, new.units, new.export)                 or self.src is None or not set(new.pieces) <= {p.key for p in self.src.pieces}:
            # (a re-import elsewhere, say another tab opening an Inventor export sent again, read a changed source)
            path = self._source_path()
            src = self._read(path, new.units) if path is not None else None
            if src is not None:
                self._use(src)
        self._schedule()
        self._bump(changed=True)

    # -- the build worker -----------------------------------------------------------------------------
    def _work(self) -> None:
        while True:
            with self._cond:
                while not self._stop.is_set() and (self._gen == self._built_gen or self.imp is None
                                                   or self.src is None or self.read_only_reason is not None):
                    self._cond.wait()
                if self._stop.is_set():
                    return
                gen, imp, src = self._gen, copy.deepcopy(self.imp), self.src
                if self._build["state"] != "building":
                    self._build = {"state": "building", "message": None}
                    self._bump()
            result, err = None, None
            try:
                result = build_parts(imp, src)
                with self._lock:
                    if gen != self._gen or self._stop.is_set():
                        continue   # an edit came in: build the newest settings instead
                write_parts(result, imp, self.path)
            except CadError as e:
                err = str(e)
            except Exception as e:   # a bug: say so, keep the session
                log.exception("part build")
                err = i18n.t("The build failed ({why}); this is a bug in Scrimmage: please report it.",
                             why=f"{type(e).__name__}: {e}")
            with self._cond:
                self._built_gen = gen
                if err is not None:
                    self._result, self._build = None, {"state": "failed", "message": err}
                else:
                    self._result = result
                    for _ in range(SAVE_TRIES):
                        self._sync()   # an outside edit first: the record goes on the newest settings
                        if self.imp is None or self._file_problem is not None or self.imp.written == imp.written:
                            break
                        new = copy.copy(self.imp)
                        new.written = dict(imp.written)
                        try:
                            if self._save(new):
                                self.imp.written = new.written
                                break
                        except SessionError as e:
                            err = e.message
                            break
                    self._build = {"state": "failed" if err else "building" if self._gen != gen else "idle",
                                   "message": err}
                self._bump()

    # -- state ----------------------------------------------------------------------------------------
    def _piece_mass(self, ps, volume) -> float | None:
        if ps.mass:
            return float(ps.mass)
        if volume is None:
            return None
        try:
            return volume * density(ps.material or "aluminum", ps.infill, ps.custom_density)
        except CadError:
            return volume * density("aluminum")

    def state(self) -> dict:
        with self._lock:
            imp, src = self.imp, self.src
            out = {"version": self.version, "mode": "import", "path": str(self.path),
                   "name": imp.name if imp else self._stem(), "source": imp.source if imp else None,
                   "source_copied": self._copied(),
                   "units": imp.units if imp else None,
                   "frame": dataclasses.asdict(imp.frame) if imp else None, "pieces": [], "bodies": [], "parts": [],
                   "couplings": [], "loops": [], "checklist": [], "messages": list(self._messages),
                   "build": dict(self._build),
                   "can_undo": bool(self._undo), "can_redo": bool(self._redo),
                   "read_only_reason": self.read_only_reason, "sent": dict(self.sent),
                   # spec, Into the Part tab: parts from Inventor go beside the assembly with no CAD folder set
                   "cad_folder_tip": (src is not None and src.kind == "inventor"
                                      and teamfolders.folders().get("cad") is None)}
            if imp is None:
                return out
            R, t = to_robot(imp.frame)
            names = {p.key: (p.name, list(p.group)) for p in src.pieces} if src else {}
            sums: dict[str, list] = {n: [] for n in imp.bodies}
            for key, ps in imp.pieces.items():
                vol, com, hw = self._info.get(key, (None, None, False))
                mass = self._piece_mass(ps, vol)
                name, group = names.get(key, (key.rsplit("/", 1)[-1], []))
                out["pieces"].append({"key": key, "name": name, "group": group, "body": ps.body,
                                      "material": ps.material, "infill": ps.infill,
                                      "custom_density": ps.custom_density, "mass": mass, "typed_mass": ps.mass,
                                      "left_out": ps.left_out, "volume": vol, "hardware": hw})
                if not ps.left_out and ps.body in sums and mass is not None and com is not None:
                    sums[ps.body].append((mass, R @ com + t))
            out["couplings"] = copy.deepcopy(imp.couplings)
            out["loops"] = copy.deepcopy(imp.loops)
            grips = self._grips()
            # a wheel's automatic Drive wheel (tread) choice, from the last build (cad/build.py's floor rule)
            treads = self._result.treads if self._result is not None else {}
            for name, bs in imp.bodies.items():
                got = sums[name]
                total = sum(m for m, _ in got)
                com = _floats(sum(m * c for m, c in got) / total) if total > 0 else None
                d = {k: dataclasses.asdict(v) if dataclasses.is_dataclass(v) else v
                     for k, v in ((f.name, getattr(bs, f.name)) for f in dataclasses.fields(bs))}
                d["mounts"] = [dataclasses.asdict(m) for m in bs.mounts]
                d["typed_mass"] = d.pop("mass")
                out["bodies"].append({"name": name, **d, "mass": float(bs.mass) if bs.mass else total, "com": com,
                                      "grip": grips.get(name), "tread_auto": treads.get(name)})
            built = self._result.parts if self._result is not None else {}
            for name, ps in imp.parts.items():
                b = built.get(name)
                out["parts"].append({"name": name, "folder": ps.folder, "total_mass": ps.total_mass,
                                     "mass": float(b.mass) if b else None, "com": _floats(b.com) if b else None})
            if src is not None:
                out["checklist"] = [dataclasses.asdict(i) for i in
                                    checklist(imp, src, self._result or BuildResult(), self._guessed,
                                              {k: v[0] for k, v in self._info.items()}, self._notes)]
            return out

    def state_and_settings(self) -> tuple:
        """The state and a copy of the settings (the ImportFile, or None) it shows, read together."""
        with self._lock:
            return self.state(), copy.deepcopy(self.imp)

    def view(self) -> dict:
        """Every piece's mesh in robot coordinates (left-out pieces too); cached per source read and frame."""
        with self._lock:
            if self.imp is None or self.src is None:
                return {"pieces": []}
            key = (self._src_n, dataclasses.astuple(self.imp.frame))
            if key != self._view_key:
                R, t = to_robot(self.imp.frame)
                self._view = {"pieces": [{"key": p.key, **_mesh(p.v @ R.T + t, p.f)} for p in self.src.pieces]}
                self._view_key = key
            return self._view

    # -- requests -------------------------------------------------------------------------------------
    def _writable(self, body: dict) -> None:
        self._check_open()
        self._sync()
        self._fresh(body)
        if self.read_only_reason is not None:
            raise SessionError(409, self.read_only_reason)

    def edit(self, body: dict) -> tuple[int, dict]:
        op, args = body.get("op"), body.get("args", {})
        if not isinstance(op, str):
            raise SessionError(400, i18n.t("op (the edit's name) is required"))
        if not isinstance(args, dict):
            raise SessionError(400, i18n.t("args must be a JSON object"))
        with self._lock:
            self._writable(body)
            if op == "set_grip":
                return self._set_grip(args)
            try:
                new, msgs = apply_edit(self.imp, op, args)
            except EditError as e:
                return _refused(e)
            src = self._try_read(new, new.units) if new.units != self.imp.units else None   # mesh files are scaled as read
            self._commit(self.imp, new, msgs)
            if src is not None:
                self._use(src)
            return 200, self.state()

    def _set_grip(self, a: dict) -> tuple[int, dict]:
        """set_grip {body, grip}: the grip material (parts/grip.py; None: the default friction) in the own edits of
        the built folder holding `body`, which a rebuild keeps (write_parts). Not in the import file, so nothing is
        rebuilt and it isn't on the undo history (lock held)."""
        name = a.get("body")
        if not isinstance(name, str) or name not in self.imp.bodies:
            return _refused(EditError("body", i18n.t("There is no body called {name}: pick one from the list.",
                                                     name=name)))
        if "grip" not in a:
            return _refused(EditError("grip", i18n.t("Say the grip material, or {grip_setting} for the default "
                                                     "friction.", grip_setting="grip = none")))
        try:
            part, home = body_home(self.imp, name)
        except CadError as e:
            return _refused(EditError("body", str(e)))
        if home != name:
            return _refused(EditError("body", i18n.t("{name} is built into {home}'s body (it has no joint of its own): set the grip on {home}.",
                                                     name=name, home=home)))
        folder = part_folder(self.imp, part, self.path)
        # not while a build runs: write_parts copies the folder's edits before it swaps the new folder in
        if not (folder / "part.toml").is_file() or self._build["state"] == "building":
            return _refused(EditError("body", i18n.t("{part} isn't built yet: wait for the build, then set the grip.",
                                                     part=part)))
        before = self._grips().get(name)
        try:
            set_grip(folder, name, a["grip"])
        except PartError as e:
            return _refused(EditError("grip", str(e)))
        except OSError as e:
            raise SessionError(500, i18n.t("can't save {path}: {why}", path=folder / OVERLAY, why=e.strerror or e)) from None
        self._push(GripStep(part, name, before))      # ruling P29: Undo puts the previous grip back
        self._messages = []
        self._bump(changed=True)
        return 200, self.state()

    def _grip_step(self, step: "GripStep", other: list) -> None:
        """Undo or redo a grip change: `step`'s grip written again, and the grip it replaces put on `other` (lock
        held)."""
        folder = part_folder(self.imp, step.part, self.path)
        if self._build["state"] == "building":
            raise SessionError(409, i18n.t("{part} is being built: wait for the build, then undo the grip.",
                                           part=step.part))
        now = self._grips().get(step.body)
        try:
            set_grip(folder, step.body, step.grip)
        except PartError as e:
            raise SessionError(400, str(e)) from None
        except OSError as e:
            raise SessionError(500, i18n.t("can't save {path}: {why}", path=folder / OVERLAY, why=e.strerror or e)) from None
        other.append(GripStep(step.part, step.body, now))

    def _grips(self) -> dict:
        """Import body -> its grip in its built folder's own edits (None: none, or a body built into another's)."""
        out: dict = {}
        read: dict = {}
        for name in self.imp.bodies:
            try:
                part, home = body_home(self.imp, name)
            except CadError:
                return {}
            if home != name:
                continue
            if part not in read:
                try:
                    f = part_folder(self.imp, part, self.path) / OVERLAY
                    read[part] = tomltext.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
                except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError, CadError):
                    read[part] = {}
            own = read[part].get("body", {}).get(name, {})
            out[name] = own.get("grip") if isinstance(own, dict) else None
        return out

    def history(self, which: str, body: dict) -> tuple[int, dict]:
        with self._lock:
            self._writable(body)
            stack, other = (self._undo, self._redo) if which == "undo" else (self._redo, self._undo)
            if not stack:
                return 200, {**self.state(), "ok": False}
            if isinstance(stack[-1], GripStep):
                self._grip_step(stack[-1], other)
                stack.pop()
                self._messages = []
                self._bump(changed=True)
                return 200, self.state()
            new = copy.deepcopy(stack[-1])
            new.written = dict(self.imp.written)   # the build's record is never undone
            new.export = self.imp.export            # nor which Inventor export the source is (it isn't read again)
            new.assembly = self.imp.assembly        # nor its assembly
            src = None
            if (new.source, new.units) != (self.imp.source, self.imp.units):
                src = self._try_read(new, new.units)
            if not self._save(new):
                raise SessionError(409, _changed())
            if src is not None:
                self._use(src)
            stack.pop()
            other.append(self.imp)
            self.imp, self._messages = new, []
            self._schedule()
            self._bump(changed=True)
            return 200, self.state()

    def axis(self, body: dict) -> dict:
        with self._lock:
            self._check_open()
            pieces = {p.key: p for p in self.src.pieces} if self.src is not None else {}
            p, tri, kind = pieces.get(body.get("piece")), body.get("triangle"), body.get("kind")
            if p is None:
                raise SessionError(400, i18n.t("there is no such piece: click on a piece"))
            if tri is not None and (isinstance(tri, bool) or not isinstance(tri, int)):
                raise SessionError(400, i18n.t("triangle must be a whole number (the triangle clicked)"))
            if kind not in ("round", "flat"):
                raise SessionError(400, i18n.t("kind is round or flat"))
            if tri is None and kind == "flat":
                raise SessionError(400, i18n.t("a flat face has to be clicked in the view: hide what is in the way"))
            try:
                point, d = piece_axis(p) if tri is None else fit_axis(p, tri, kind)
            except CadError as e:
                raise SessionError(400, str(e)) from None
            return {"point": _floats(point), "axis": _floats(d)}

    def reimport(self, body: dict, path: Path | None = None, again: bool = False) -> tuple[int, dict]:
        """Read the source again (or `path`, a new one, in its place) and reconcile the settings with it. `again`
        says `path` is the same source exported again (Import again on a copied source): its units are kept, as
        for an ordinary re-import."""
        with self._lock:
            self._check_open()
            self._sync()
            self._reword()
            if self._file_problem is not None:
                raise SessionError(409, self._file_problem)
            if "version" in body:
                self._fresh(body)
            if path is None:
                path = self._source_path()
            units = self.imp.units if self.imp is not None and (again or path == self._source_path()) else None
        if path is None:
            raise SessionError(400, self._src_problem or i18n.t("this import names no CAD file"))
        try:
            src = load_source(path, units)   # outside the lock: a big STEP takes a while
        except CadError as e:
            with self._lock:
                self._src_problem, self._src_words = str(e), None
                self._build = {"state": "failed", "message": str(e)}
                self._bump()
            raise SessionError(400, str(e)) from None
        with self._lock:
            self._check_open()
            for _ in range(SAVE_TRIES):
                self._sync()     # another tab's save while the source was read: reconcile those settings
                self._use(src)
                if self.imp is None:
                    self._pending = Path(path).resolve()
                    new, msgs, base = new_import(src, self._stem(), Path(source_text(path, self.path)),
                                                 self.path.parent, self._suggestion), [], None
                else:
                    base = copy.deepcopy(self.imp)
                    base.source, base.units = source_text(path, self.path), src.units
                    new, msgs = reimport(base, src, self._suggestion, self._notes)
                if self._try_commit(self.imp, new, msgs):
                    if base is not None:
                        # the checklist asks to check the pieces matched by shape alone (by their new keys)
                        m = match([{"key": k, "fp": p.fp} for k, p in base.pieces.items()], src.pieces)
                        self._guessed = {m.pairs[k] for k in m.guessed}
                    return 200, self.state()
            raise SessionError(409, _changed())

    def replace_source(self, path: Path, again: bool = False) -> tuple[int, dict]:
        return self.reimport({}, path, again)

    def _copied(self) -> bool:
        """Whether the source is a copy in parts/<name>.source/ (a dropped or chosen file): Import again then asks
        for the new export, as re-reading the copy would find nothing new."""
        if self.imp is None:
            return False
        try:
            src = _resolve(self.imp.source, self.path).resolve()
        except CadError:
            return False
        return src.is_relative_to(self.source_folder().resolve())

    def source_folder(self) -> Path:
        """Where a dropped file goes: parts/<import name>.source/ next to the import file."""
        name = sanitize(self.imp.name) if self.imp is not None else self._stem()   # a hand-edited name stays inside
        return self.path.parent / f"{name}.source"
