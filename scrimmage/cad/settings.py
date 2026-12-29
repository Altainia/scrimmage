"""The import file (`<name>.import.toml`): what the student chose for one CAD source, kept so a re-import can
reconcile it with a changed CAD file. Geometric choices (anchors, axes, mount points) are in CAD coordinates."""

from __future__ import annotations

import contextlib
import copy
import errno
import os
import re
import tempfile
import time
import tomllib
import uuid
from dataclasses import dataclass, field, fields
from pathlib import Path

import numpy as np

from .. import i18n, teamfolders
from ..parts.toml_writer import _toml_value
from . import CadError
from .bodies import default_bodies
from .frame import RobotFrame, default_frame
from .inventor_materials import is_generic, part_tab_material
from .inventor_suggest import Note, Suggestion, suggest
from .matching import fingerprint, match
from .names import sanitize, unique
from .source import Source
from .. import tomltext

COLLISIONS = ("none", "wheel", "shaped", "simple")
# what a body can carry, in words for the notes that say what was dropped (N_(): body_things() translates them)
BODY_THINGS = {"joint": i18n.N_("joint"), "motor": i18n.N_("motor"), "encoder": i18n.N_("encoder"),
               "gyro": i18n.N_("gyro"), "mounts": i18n.N_("mounts")}


def body_things(keys: list[str]) -> list[str]:
    """BODY_THINGS' words for `keys` ("joint", "motor", ...), in the Language."""
    return [i18n.translated(BODY_THINGS[k]) for k in keys]


@dataclass
class PieceSettings:
    body: str
    material: str | None = None             # None: not chosen yet, built as aluminum
    infill: float | None = None
    custom_density: float | None = None
    mass: float | None = None
    left_out: bool = False
    fp: dict = field(default_factory=dict)


@dataclass
class JointSettings:
    kind: str                               # "hinge" | "slide"
    anchor: list[float]                     # CAD meters
    axis: list[float]                       # CAD
    range: tuple[float, float] | None = None
    spring: tuple[float, float] | None = None       # (stiffness, rest)
    damping: float = 0.0
    frictionloss: float = 0.0
    limit_solref: tuple[float, float] | None = None     # the range's stops: (timeconst, dampratio); None: MuJoCo's
    suggested: bool = False                 # guessed from an Inventor export, not yet confirmed by the student

    def __post_init__(self):
        if self.kind not in ("hinge", "slide"):
            raise CadError(i18n.t("A joint is a hinge or a slide, not {kind}.", kind=repr(self.kind)))
        for name in ("range", "spring", "limit_solref"):
            v = getattr(self, name)
            if v is not None:
                setattr(self, name, (float(v[0]), float(v[1])))


@dataclass
class MotorSettings:
    motor: str
    count: int = 1
    ratio: float = 1.0
    spool_diameter: float | None = None
    invert: bool = False
    efficiency: float = 1.0


@dataclass
class EncoderSettings:
    on: str = "joint"
    invert: bool = False

    def __post_init__(self):
        if self.on not in ("joint", "motor"):
            raise CadError(i18n.t("An encoder is on the joint or the motor, not {on}.", on=repr(self.on)))


@dataclass
class MountSettings:
    name: str
    point: list[float]
    normal: list[float]


@dataclass
class BodySettings:
    parent: str | None = None
    joint: JointSettings | None = None
    mass: float | None = None
    collision: str = "none"
    part: str | None = None                 # set on the root body of a part
    motor: MotorSettings | None = None
    encoder: EncoderSettings | None = None
    gyro: bool = False
    mounts: list[MountSettings] = field(default_factory=list)
    # its pieces are a bumper: built as bumper geoms (parts/model.py Geom.bumper), touching things as a simple box
    # when its collision is none; written to the import file only while true
    bumper: bool = False
    # its pieces are the robot's frame: built as frame geoms (parts/model.py Geom.frame), which inspection measures the
    # frame perimeter by, touching things as a simple box when its collision is none; written only while true. Not a
    # bumper too (a bumper is never part of the frame)
    frame: bool = False
    # a wheel's Drive wheel (tread) choice: True or False set by hand, None (not written) to let the build decide by
    # the floor (cad/build.py, a wheel that rests on the floor is a drive wheel's tread). Only a wheel's cylinder is
    # ever a tread
    tread: bool | None = None

    def __post_init__(self):
        if self.tread is not None and not isinstance(self.tread, bool):
            raise CadError(i18n.t("tread is true, false or none (left out: by the floor), not {value}.",
                                  value=repr(self.tread)))
        if not isinstance(self.bumper, bool):
            raise CadError(i18n.t("bumper is true or false, not {value}.", value=repr(self.bumper)))
        if not isinstance(self.frame, bool):
            raise CadError(i18n.t("frame is true or false, not {value}.", value=repr(self.frame)))
        if self.bumper and self.frame:
            raise CadError(i18n.t("A body is a bumper or the frame, not both: a bumper isn't part of the frame. "
                                  "Remove {setting} or {other}.", setting="bumper = true", other="frame = true"))
        if self.collision not in COLLISIONS:
            raise CadError(i18n.t("Collision is one of {collisions}, not {collision}.",
                                  collisions=', '.join(COLLISIONS), collision=repr(self.collision)))


@dataclass
class PartSettings:
    folder: str
    total_mass: float | None = None
    # the body this part hung on in the CAD when it was made its own part (set_part); the build writes where that body
    # ends up ("<part>.<body>") into the folder's import-origin.toml, so the robot can attach it there
    attach: str | None = None

    def __post_init__(self):
        if self.attach is not None and (not isinstance(self.attach, str) or not self.attach):
            raise CadError(i18n.t("attach must name a body, such as \"{arm_b}\", not {attach}: fix it or remove it.",
                                  attach=repr(self.attach), arm_b="arm_B"))


@dataclass
class ImportFile:
    name: str
    import_id: str
    source: str
    units: str
    frame: RobotFrame
    pieces: dict[str, PieceSettings] = field(default_factory=dict)
    bodies: dict[str, BodySettings] = field(default_factory=dict)
    couplings: list[dict] = field(default_factory=list)
    loops: list[dict] = field(default_factory=list)
    parts: dict[str, PartSettings] = field(default_factory=dict)
    # part name -> the folder (as PartSettings.folder spells it) the last build wrote it to; build.write_parts keeps
    # it, so a later build removes exactly the folders it wrote for parts it no longer makes
    written: dict[str, str] = field(default_factory=dict)
    # an Inventor source: the stamp (Source.stamp) of the inventor.json last imported, so opening the export after
    # Inventor sent it again re-imports it (part_session._open_export); None for other sources and older files
    export: str | None = None
    # an Inventor source: its assembly's identity (part_files.assembly_identity), so the import file follows the
    # assembly's export when it moves (part_files.find_import_for_export); None for other sources and older files
    assembly: str | None = None

    def to_dict(self) -> dict:
        """Plain data in the file's layout (no None values; tuples as lists)."""
        top = _plain(self)
        for b in top.get("bodies", {}).values():    # suggested, bumper, frame: written only while true (absent: false)
            if not b.get("joint", {}).get("suggested", True):
                del b["joint"]["suggested"]
            for flag in ("bumper", "frame"):
                if b.get(flag) is False:
                    del b[flag]
        for c in top.get("couplings", []) + top.get("loops", []):
            if c.get("suggested") is False:
                del c["suggested"]
        head = {k: top.pop(k) for k in ("name", "import_id", "source", "units", "frame")}
        for k in ("export", "assembly"):
            if k in top:
                head[k] = top.pop(k)
        return {"import": head, **top}

    @classmethod
    def from_dict(cls, d: dict) -> "ImportFile":
        """Build from `to_dict`'s layout. A wrong or unknown key raises CadError naming its path."""
        _expect_dict(d, "")
        _no_unknown(d, {"import", "pieces", "bodies", "couplings", "loops", "parts", "written"}, "")
        head = d.get("import")
        _expect_dict(head, "import")
        _no_unknown(head, {"name", "import_id", "source", "units", "frame", "export", "assembly"}, "import")
        for k in ("export", "assembly"):
            if k in head and not isinstance(head[k], str):
                raise CadError(i18n.t("import.{key} must be text.", key=k))
        flat = {k: head[k] for k in head if k != "frame"}
        for k in ("pieces", "bodies", "parts", "written"):
            _expect_dict(d.get(k, {}), k)
        for k, v in d.get("written", {}).items():
            if not isinstance(v, str):
                raise CadError(i18n.t("written.{key} must be text (a folder).", key=k))
        kw = dict(
            frame=_build(RobotFrame, head.get("frame", {}), "import.frame"),
            pieces={k: _build(PieceSettings, v, f"pieces.{k}") for k, v in d.get("pieces", {}).items()},
            bodies={k: _build_body(v, f"bodies.{k}") for k, v in d.get("bodies", {}).items()},
            parts={k: _build(PartSettings, v, f"parts.{k}") for k, v in d.get("parts", {}).items()},
            couplings=_list_of_dicts(d.get("couplings", []), "couplings"),
            loops=_list_of_dicts(d.get("loops", []), "loops"),
            written=dict(d.get("written", {})),
        )
        for k in ("name", "import_id", "source", "units"):
            if k not in flat:
                raise CadError(i18n.t("The import file is missing import.{key}.", key=k))
            if not isinstance(flat[k], str):
                raise CadError(i18n.t("import.{key} must be text.", key=k))
        return cls(**flat, **kw)


def _plain(x):
    if hasattr(x, "__dataclass_fields__"):
        return {f.name: _plain(getattr(x, f.name)) for f in fields(x) if getattr(x, f.name) is not None}
    if isinstance(x, dict):
        return {k: _plain(v) for k, v in x.items() if v is not None}
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    if isinstance(x, np.generic):
        return x.item()
    return x


def _expect_dict(v, path):
    if not isinstance(v, dict):
        raise CadError(i18n.t("{path} must be a table.", path=path) if path else
                       i18n.t("The import file must be a table."))


def _no_unknown(d, known, path):
    for k in d:
        if k not in known:
            raise CadError(i18n.t("{key} is not a setting the import file knows.", key=f"{path}.{k}" if path else k))


def _list_of_dicts(v, path):
    if not isinstance(v, list) or not all(isinstance(x, dict) for x in v):
        raise CadError(i18n.t("{path} must be a list of tables.", path=path))
    return copy.deepcopy(v)


def _build(cls, d, path):
    _expect_dict(d, path)
    _no_unknown(d, {f.name for f in fields(cls)}, path)
    try:
        return cls(**d)
    except CadError as e:
        raise CadError(f"{path}: {e}") from None
    except (TypeError, ValueError, IndexError) as e:
        raise CadError(i18n.t("{path}: not valid ({error}).", path=path, error=e)) from None


def _build_body(d, path):
    _expect_dict(d, path)
    _no_unknown(d, {f.name for f in fields(BodySettings)}, path)
    d = dict(d)
    for key, cls in (("joint", JointSettings), ("motor", MotorSettings), ("encoder", EncoderSettings)):
        if key in d:
            d[key] = _build(cls, d[key], f"{path}.{key}")
    if "mounts" in d:
        if not isinstance(d["mounts"], list):
            raise CadError(i18n.t("{path}.mounts must be a list of tables.", path=path))
        d["mounts"] = [_build(MountSettings, m, f"{path}.mounts") for m in d["mounts"]]
    try:
        return BodySettings(**d)
    except CadError as e:
        raise CadError(f"{path}.collision: {e}") from None


def _portable(source_path: Path, base: Path) -> str:
    text = str(source_path).replace("\\", "/")
    if text.startswith("{") or not Path(text).is_absolute():
        return text
    rel = teamfolders.relativize(Path(text))
    if rel.startswith("{"):
        return rel
    try:
        return Path(text).relative_to(base).as_posix()
    except ValueError:
        return text


def suggestion_for(src: Source) -> Suggestion | None:
    """What an Inventor export suggests (inventor_suggest.suggest); None for any other source."""
    if src.kind != "inventor" or src.inventor is None:
        return None
    return suggest(src.inventor, src)


def _suggested_joint(sj) -> JointSettings:
    return JointSettings(sj.kind, list(sj.anchor), list(sj.axis), sj.range, suggested=True)


def new_import(src: Source, name: str, source_path: Path, base: Path,
               suggestion: Suggestion | None = None) -> ImportFile:
    """The defaults for a first import: the default bodies, all welded to the first (the root of part `name`). An
    Inventor export is seeded from its suggestion instead (`suggestion`, else worked out here): its bodies, and its
    joints, couplings and loops marked suggested, for the student to confirm."""
    sug = suggestion if suggestion is not None else suggestion_for(src)
    bodies = sug.bodies if sug is not None else default_bodies(src)
    first = next(iter(bodies))
    fps = {p.key: fingerprint(p) for p in src.pieces}
    pieces = {k: _seeded(src, k, PieceSettings(body=b, fp=fps[k])) for b, keys in bodies.items() for k in keys}
    for k in fps.keys() - pieces.keys():                # (a suggestion leaves out no piece; kept safe all the same)
        pieces[k] = _seeded(src, k, PieceSettings(body=first, fp=fps[k]))
    order = {p.key: i for i, p in enumerate(src.pieces)}
    pieces = dict(sorted(pieces.items(), key=lambda kv: order[kv[0]]))
    settings = {b: BodySettings(parent=None if b == first else first, part=name if b == first else None)
                for b in bodies}
    couplings, loops = [], []
    if sug is not None:
        for sj in sug.joints:
            settings[sj.body].parent = sj.parent
            settings[sj.body].joint = _suggested_joint(sj)
        couplings = [{**c, "suggested": True} for c in sug.couplings]
        loops = [{**lp, "suggested": True} for lp in sug.loops]
    folder = teamfolders.relativize(Path(base) / name)
    frame = default_frame(src, up="+y" if src.kind == "inventor" else "+z")     # Inventor's assemblies are Y up
    return ImportFile(name=name, import_id=uuid.uuid4().hex, source=_portable(Path(source_path), Path(base)),
                      units=src.units, frame=frame, pieces=pieces, bodies=settings, couplings=couplings, loops=loops,
                      parts={name: PartSettings(folder=folder if folder.startswith("{") else name)},
                      export=src.stamp)


def _seeded(src: Source, key: str, ps: PieceSettings) -> PieceSettings:
    """`ps` with what an Inventor export says of piece `key`: the Part tab material its material is (one the Part
    tab hasn't, with a density: that density as a custom material; Generic: nothing, so the checklist asks), and the
    mass the student typed in Inventor (only an overridden one: a computed one is the volume times the density)."""
    if src.inventor is None:
        return ps
    ep = next((p for p in src.inventor.pieces if p.key == key), None)
    if ep is None:
        return ps
    known = part_tab_material(ep.material)
    if known is not None:
        ps.material = known
    elif not is_generic(ep.material) and ep.density is not None and ep.density > 0:
        ps.material, ps.custom_density = "custom", float(ep.density)
    if ep.mass_overridden and ep.mass > 0:
        ps.mass = float(ep.mass)
    return ps


# ---------------------------------------------------------------- the file

_BARE = re.compile(r"^[A-Za-z0-9_-]+$")


def _key(k: str) -> str:
    return k if _BARE.match(k) else _toml_value(k)


def _is_tables(v) -> bool:
    return isinstance(v, list) and bool(v) and all(isinstance(x, dict) for x in v)


def _emit(lines: list[str], d: dict, path: list[str], array: bool = False) -> None:
    head = ".".join(_key(p) for p in path)
    if path:
        lines += ["", f"[[{head}]]" if array else f"[{head}]"]
    for k, v in d.items():
        if not isinstance(v, dict) and not _is_tables(v):
            lines.append(f"{_key(k)} = {_toml_value(v)}")
    for k, v in d.items():
        if isinstance(v, dict):
            _emit(lines, v, path + [k])
        elif _is_tables(v):
            for item in v:
                _emit(lines, item, path + [k], array=True)


def dumps_import(imp: ImportFile) -> str:
    lines: list[str] = []
    _emit(lines, imp.to_dict(), [])
    return "\n".join(lines).lstrip("\n") + "\n"


REPLACE_WAITS = (0.05, 0.1, 0.2, 0.3, 0.35)   # seconds between tries: about 1 s in all


class FileChanged(Exception):
    """A conditional write found the file changed since the writer last read it (another tab or program wrote it):
    nothing was written."""


LOCK_WAIT = 5.0      # seconds a writer waits for another's lock on the same file
LOCK_STALE = 30.0    # a lock file older than this is left over from a writer that stopped, and is taken over


@contextlib.contextmanager
def file_lock(path):
    """Hold `<path>.lock` (made exclusively) while reading-and-writing `path`, so two Scrimmage sessions (threads or
    processes) never interleave a check and a write of it. TimeoutError (an OSError) after LOCK_WAIT."""
    lock = Path(str(path) + ".lock")
    end = time.monotonic() + LOCK_WAIT
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except (FileExistsError, PermissionError):   # (Windows: PermissionError while the lock is being deleted)
            try:
                if time.time() - lock.stat().st_mtime > LOCK_STALE:
                    os.unlink(lock)
                    continue
            except OSError:
                pass
            if time.monotonic() > end:
                raise TimeoutError(errno.EBUSY, i18n.t("another Scrimmage window is saving it")) from None
            time.sleep(0.02)
    try:
        yield
    finally:
        os.close(fd)
        try:
            os.unlink(lock)
        except OSError:
            pass


def replace_file(src, dst, unchanged=None) -> None:
    """os.replace, tried again for about a second on PermissionError: on Windows a virus scanner or the search
    indexer briefly holds a file just written (opened without delete sharing), and a rename onto it is refused
    meanwhile. A file still held after that raises as os.replace does. `unchanged` (a function, or None) is asked
    before each try: False raises FileChanged, so a write that waited never lands on a file another writer changed
    meanwhile."""
    for wait in (*REPLACE_WAITS, None):
        if unchanged is not None and not unchanged():
            raise FileChanged(dst)
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def write_import(imp: ImportFile, path: Path, unchanged=None) -> None:
    """Write the file in one step (a temporary file, then a rename). `unchanged`: as for replace_file (FileChanged,
    with nothing written, when it says the file changed)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = dumps_import(imp)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=path.parent, prefix=path.name + ".", suffix=".tmp", delete=False,
                                         encoding="utf-8", newline="\n") as f:
            tmp = f.name
            f.write(text)
        replace_file(tmp, path, unchanged)
    except (OSError, FileChanged):
        if tmp is not None:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        raise


def read_text_held(path: Path) -> str:
    """The file's text, waiting out a brief hold (about a second, as replace_file does): on Windows a file that a save
    is renaming over, or a virus scanner holds, refuses a read for a moment (PermissionError). A file still held
    after that, or another OSError, raises."""
    for wait in (*REPLACE_WAITS, None):
        try:
            return Path(path).read_text(encoding="utf-8")
        except PermissionError:
            if wait is None or Path(path).is_dir():
                raise
            time.sleep(wait)


def read_import(path: Path) -> ImportFile:
    try:
        data = tomltext.loads(read_text_held(path))
    except tomllib.TOMLDecodeError as e:
        raise CadError(i18n.t("{name} isn't valid TOML: {error}", name=Path(path).name, error=e)) from None
    except OSError as e:
        raise CadError(i18n.t("Can't read {name}: {error}", name=Path(path).name, error=e.strerror or e)) from None
    return ImportFile.from_dict(data)


# ---------------------------------------------------------------- reconciling

def _mentions(x, name: str) -> bool:
    if isinstance(x, str):
        return x == name
    if isinstance(x, dict):
        return any(_mentions(v, name) for v in x.values())
    if isinstance(x, (list, tuple)):
        return any(_mentions(v, name) for v in x)
    return False


def drop_couplings(imp: ImportFile, name: str) -> bool:
    """Remove the couplings that name body `name` (couplings link bodies with joints). True if any went."""
    keep = [c for c in imp.couplings if not _mentions(c, name)]
    changed = len(keep) != len(imp.couplings)
    imp.couplings = keep
    return changed


def remove_empty_bodies(imp: ImportFile) -> tuple[ImportFile, list[str]]:
    """A copy of `imp` without the bodies that hold no pieces, and one message per removed body.

    A removed body takes its joint, motor, encoder, gyro, mounts, and any coupling or loop that names it. Its
    children re-parent to its parent. If it was the root (no parent), its first child becomes the new root and
    takes over the part it rooted (a root has no joint, so the heir's joint, motor and encoder are dropped). Used by reimport and by edits that move pieces out of a body."""
    imp = copy.deepcopy(imp)
    messages: list[str] = []
    used = {p.body for p in imp.pieces.values()}
    for name in [n for n in imp.bodies if n not in used]:
        b = imp.bodies.pop(name)
        kids = [n for n, c in imp.bodies.items() if c.parent == name]
        heir = b.parent if b.parent is not None else (kids[0] if kids else None)
        for n in kids:
            imp.bodies[n].parent = b.parent if b.parent is not None else (None if n == heir else heir)
        for ps in imp.parts.values():
            if ps.attach == name:
                ps.attach = b.parent if b.parent is not None else heir
        if b.part is not None:
            if heir is not None and imp.bodies[heir].part is None:
                imp.bodies[heir].part = b.part
            else:
                imp.parts.pop(b.part, None)
        gone = [w for w, has in (("joint", b.joint), ("motor", b.motor), ("encoder", b.encoder), ("gyro", b.gyro),
                                 ("mounts", b.mounts)) if has]
        msg = i18n.t("{name} is no longer in the CAD", name=name)
        if gone:
            words = body_things(gone)
            what = words[0] if len(words) == 1 else i18n.t("{names} and {last}", names=", ".join(words[:-1]),
                                                           last=words[-1])
            msg = i18n.tn("{name} is no longer in the CAD; its {items} was dropped",
                          "{name} is no longer in the CAD; its {items} were dropped", len(gone), name=name,
                          items=what)
        if b.parent is None and heir is not None and imp.bodies[heir].joint is not None:
            hb = imp.bodies[heir]
            hb.joint = hb.motor = hb.encoder = None
            msg = i18n.t("{message}; {heir} is now the root, so its joint was dropped", message=msg, heir=heir)
            messages.append(msg)
            msg = None
            if drop_couplings(imp, heir):
                messages.append(i18n.t("A coupling that used {name} was dropped, because {name} no longer has a joint",
                                       name=heir))
        if msg is not None:
            messages.append(msg)
        for attr in ("couplings", "loops"):
            keep = [c for c in getattr(imp, attr) if not _mentions(c, name)]
            if len(keep) != len(getattr(imp, attr)):
                messages.append(i18n.t("A coupling that used {name} was dropped", name=name) if attr == "couplings"
                                else i18n.t("A loop that used {name} was dropped", name=name))
            setattr(imp, attr, keep)
    return imp, messages


def reimport(imp: ImportFile, src: Source, suggestion: Suggestion | None = None,
             notes: list[Note] | None = None) -> tuple[ImportFile, list[str]]:
    """Reconcile `imp` with a (possibly changed) `src`: pieces keep their settings through `match`, new pieces go to
    their default body, and bodies left empty are removed. Returns a new ImportFile and the messages to show.

    An Inventor export goes by its suggestion (`suggestion`, else worked out here) instead, and the student's choices
    win: a new piece the suggestion puts rigidly with an existing body's pieces joins that body, and other new pieces
    get the suggestion's bodies. A suggestion not confirmed yet is no choice: new bodies, and bodies whose joint is
    still suggested, get the new suggested joint (its parent too, unless that makes a loop), or lose it when none is
    suggested now; suggested couplings and loops are replaced by the new suggestion's. A confirmed or edited joint
    stays, and a differing suggestion for it is a message (and a Note appended to `notes`, for the checklist)."""
    sug = suggestion if suggestion is not None else suggestion_for(src)
    if sug is not None:
        return _reimport_suggested(imp, src, sug, notes)
    out = copy.deepcopy(imp)
    out.export = src.stamp
    messages: list[str] = []
    m = _match_pieces(imp, src, out, messages)
    fps = {p.key: fingerprint(p) for p in src.pieces}
    default = {k: b for b, keys in default_bodies(src).items() for k in keys}
    siblings: dict[str, list[str]] = {}
    for k, b in default.items():
        siblings.setdefault(b, []).append(k)
    for key in m.added:
        want = default[key]
        body = next((out.pieces[k].body for k in siblings[want] if k in out.pieces), None)
        if body is None and want in out.bodies:
            body = want
        if body is None:
            body = unique(sanitize(want), set(out.bodies))
            root = next((n for n, b in out.bodies.items() if b.parent is None), None)
            out.bodies[body] = BodySettings(parent=root)
        out.pieces[key] = _seeded(src, key, PieceSettings(body=body, fp=fps[key]))
    order = {p.key: i for i, p in enumerate(src.pieces)}
    out.pieces = dict(sorted(out.pieces.items(), key=lambda kv: order[kv[0]]))
    out, more = remove_empty_bodies(out)
    return out, messages + more


def _match_pieces(imp: ImportFile, src: Source, out: ImportFile, messages: list[str]):
    """`out.pieces` set to `imp`'s matched pieces under their new keys (a message for each guessed or missing one);
    returns the match."""
    m = match([{"key": k, "fp": p.fp} for k, p in imp.pieces.items()], src.pieces)
    fps = {p.key: fingerprint(p) for p in src.pieces}
    out.pieces = {}
    for old, new in m.pairs.items():
        ps = copy.deepcopy(imp.pieces[old])
        ps.fp = fps[new]
        out.pieces[new] = ps
        if old in m.guessed:
            messages.append(i18n.t("{piece}: matched by shape; check it", piece=old))
    for key in m.missing:
        messages.append(i18n.t("{name} is no longer in the CAD", name=key))
    return m


def _same_joint(b: BodySettings, sj, parent: str) -> bool:
    """Whether body `b`'s joint is the suggested joint `sj` (its parent as `parent` names it here): the same kind on
    the same parent, about the same line (a hinge) or along the same direction (a slide)."""
    j = b.joint
    if j is None or j.kind != sj.kind or b.parent != parent:
        return False
    a, s = np.asarray(j.axis, float), np.asarray(sj.axis, float)
    a, s = a / np.linalg.norm(a), s / np.linalg.norm(s)
    if abs(float(a @ s)) < 1 - 1e-6:
        return False
    if j.kind == "slide":
        return True
    off = np.asarray(sj.anchor, float) - np.asarray(j.anchor, float)
    return float(np.linalg.norm(off - (off @ a) * a)) < 1e-4       # the anchor may sit anywhere on the line


def _below(imp: ImportFile, name: str) -> set[str]:
    """Body `name` and every body hanging on it, however far down."""
    out, grew = {name}, True
    while grew:
        more = {n for n, b in imp.bodies.items() if b.parent in out} - out
        out |= more
        grew = bool(more)
    return out


def _reimport_suggested(imp: ImportFile, src: Source, sug: Suggestion,
                        notes: list[Note] | None) -> tuple[ImportFile, list[str]]:
    out = copy.deepcopy(imp)
    out.export = src.stamp
    messages: list[str] = []
    m = _match_pieces(imp, src, out, messages)
    fps = {p.key: fingerprint(p) for p in src.pieces}
    kept = set(out.pieces)
    root = next((n for n, b in out.bodies.items() if b.parent is None), None)
    bodies = dict(sug.bodies)
    for k in fps.keys() - {k for ks in bodies.values() for k in ks}:     # (a suggestion leaves out no piece)
        bodies.setdefault(sug.root, []).append(k)
    home: dict[str, str] = {}                   # suggested body -> the body here holding its pieces
    new: set[str] = set()
    for b, keys in bodies.items():
        old = next((out.pieces[k].body for k in keys if k in kept), None)
        if old is None:
            old = unique(sanitize(b), set(out.bodies))
            out.bodies[old] = BodySettings(parent=root)
            new.add(old)
        home[b] = old
        for k in keys:
            if k in m.added:
                out.pieces[k] = _seeded(src, k, PieceSettings(body=old, fp=fps[k]))
    # a joint, coupling or loop still marked suggested is no choice of the student's: it follows the new suggestion
    guessed = {n for n, bs in out.bodies.items() if bs.joint is not None and bs.joint.suggested}
    want: dict[str, object] = {}                # body here -> its suggested joint (the first, if several map here)
    for sj in sug.joints:
        body, parent = home[sj.body], home[sj.parent]
        if parent != body:                      # (else the student put both in one body)
            want.setdefault(body, sj)
    for body, sj in want.items():
        bs, parent = out.bodies[body], home[sj.parent]
        if body in new or body in guessed:
            if parent not in _below(out, body):
                bs.parent = parent
            bs.joint = _suggested_joint(sj)
            if sj.kind == "slide" and bs.motor is not None and not bs.motor.spool_diameter:
                bs.motor = None             # a motor on a slide needs a spool
                messages.append(i18n.tn("{name}'s {items} was dropped", "{name}'s {items} were dropped", 1,
                                        name=body, items=body_things(["motor"])[0]))
        elif not _same_joint(bs, sj, parent):
            text = i18n.t("Inventor now suggests a different joint for {body}; the joint set here was kept: check it.",
                          body=body)
            messages.append(text)
            if notes is not None:
                notes.append(Note(text, [k for k, ps in out.pieces.items() if ps.body == body]))
    for body in guessed - want.keys():          # no joint suggested now: back to welded
        bs = out.bodies[body]
        gone = [w for w, has in (("joint", bs.joint), ("motor", bs.motor), ("encoder", bs.encoder)) if has]
        bs.joint = bs.motor = bs.encoder = None
        messages.append(i18n.tn("{name}'s {items} was dropped", "{name}'s {items} were dropped", len(gone),
                                name=body, items=i18n.t(" and ", context="list separator").join(body_things(gone))))
        drop_couplings(out, body)
    # couplings and loops: the suggested ones are replaced by the new suggestion's; a suggested one is added for a
    # new or still guessed body, or where one was suggested before (one the student removed doesn't come back)
    for attr, ends in (("couplings", ("a", "b")), ("loops", ("body1", "body2"))):
        # (pairs either way round: a -> b and b -> a link the same two bodies)
        before = {frozenset(c.get(e) for e in ends) for c in getattr(out, attr) if c.get("suggested")}
        setattr(out, attr, [c for c in getattr(out, attr) if not c.get("suggested")])
        have = {frozenset(c.get(e) for e in ends) for c in getattr(out, attr)}
        for c in getattr(sug, attr):
            pair = tuple(home[c[e]] for e in ends)
            jointed = attr == "loops" or all(out.bodies[n].joint is not None for n in pair)
            fresh = set(pair) & (new | guessed) or frozenset(pair) in before
            if fresh and pair[0] != pair[1] and frozenset(pair) not in have and jointed:
                getattr(out, attr).append({**c, **dict(zip(ends, pair)), "suggested": True})
                have.add(frozenset(pair))
    order = {p.key: i for i, p in enumerate(src.pieces)}
    out.pieces = dict(sorted(out.pieces.items(), key=lambda kv: order[kv[0]]))
    out, more = remove_empty_bodies(out)
    return out, messages + more
