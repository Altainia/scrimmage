"""Where the Part tab's files go: the import file a CAD source gets (`<name>.import.toml` in parts/, never one
already taken), how the import file stores the source's path, and the CAD files sent to the page (one STEP, STL or
OBJ file, or several meshes read as one folder) copied into the import's `<name>.source/` folder. None of it needs a
session; part_session re-exports every name here.
"""

from __future__ import annotations

import os
import shutil
import uuid
from pathlib import Path
from urllib.parse import unquote

from .. import i18n, teamfolders
from ..cad import CadError
from ..cad.build import _resolve
from ..cad.names import sanitize
from ..cad.settings import read_import, replace_file
from ..cad.inventor_export import is_export, load_export
from ..cad.source import MESH_SUFFIXES, STEP_SUFFIXES
from .bench_session import SessionError

CAD_SUFFIXES = STEP_SUFFIXES + MESH_SUFFIXES
MAX_UPLOAD = 512 * 1024 * 1024
SUFFIX = ".import.toml"


# ---------------------------------------------------------------- where things go

def source_text(source: Path, import_path: Path) -> str:
    """A source path as the import file stores it: `{cad}/...` under a team folder, else relative to the import
    file's folder ("/"-separated), else absolute (another drive)."""
    p = Path(source).resolve()
    rel = teamfolders.relativize(p)
    if rel.startswith("{"):
        return rel
    try:
        return Path(os.path.relpath(p, Path(import_path).parent.resolve())).as_posix()
    except ValueError:
        return p.as_posix()


def _taken(path: Path) -> bool:
    """Whether parts/<name>.import.toml can't be a new import: it, its <name>.source/ or its default part folder
    parts/<name>/ (say one FreeCAD made) is already there."""
    stem = path.name[:-len(SUFFIX)]
    return path.exists() or path.with_name(stem + ".source").exists() or path.with_name(stem).exists()


def free_import(parts_dir: Path, name: str) -> Path:
    """parts_dir/<name>.import.toml, or <name>_2... when that is taken."""
    path, n = Path(parts_dir) / f"{name}{SUFFIX}", 2
    while _taken(path):
        path, n = Path(parts_dir) / f"{name}_{n}{SUFFIX}", n + 1
    return path


def _series(parts_dir: Path, name: str):
    """parts_dir/<name>.import.toml, <name>_2..., each taken one (see _taken) and then the first free one, last."""
    path, n = Path(parts_dir) / f"{name}{SUFFIX}", 2
    while _taken(path):
        yield path
        path, n = Path(parts_dir) / f"{name}_{n}{SUFFIX}", n + 1
    yield path


def _names(path: Path, source: Path) -> bool:
    """Whether the import file at `path` (if there is one) has `source` (resolved) as its source."""
    try:
        return path.is_file() and _resolve(read_import(path).source, path).resolve() == source
    except (CadError, OSError):
        return False


def import_for_source(source: Path, parts_dir: Path) -> Path:
    """The import file for a CAD source: an existing parts_dir/<stem>.import.toml (or _2, ...) that names it, else
    the first free one (see free_import). An Inventor export folder's is find_import_for_export's."""
    source = Path(source).resolve()
    if source.is_dir() and is_export(source):
        return find_import_for_export(source, parts_dir)[0]
    *taken, free = _series(parts_dir, sanitize(source.stem if source.is_file() else source.name))
    return next((p for p in taken if _names(p, source)), free)


# ---------------------------------------------------------------- an Inventor export that moved

def _full_path(path: str) -> str:
    """`path` as a full path (`~` expanded, separators normalised, no trailing separator but a drive's root), as
    the C# AssemblyIdentity.FullPath has it."""
    if path == "~" or (len(path) > 1 and path[0] == "~" and path[1] in "\\/"):
        path = str(Path.home()) + path[1:]
    return os.path.abspath(path)


def assembly_identity(assembly_file: str, cad: Path | None) -> str:
    """Which assembly an export is (spec: Which assembly an export is), exactly as the C# AssemblyIdentity.Of:
    inside the CAD folder `cad` (at any depth, compared case-insensitively; not the CAD folder itself) "{cad}/" and
    the path relative to it with "/" separators, else the full path; lower-cased either way."""
    full = _full_path(assembly_file)
    rel = None
    if cad is not None and str(cad):
        try:
            root = _full_path(str(cad))
        except (ValueError, OSError):
            root = None
        if root is not None:
            if not root.endswith(("\\", "/")):
                root += os.sep
            if len(full) > len(root) and full[:len(root)].lower() == root.lower():
                rel = full[len(root):]
    return ("{cad}/" + rel.replace("\\", "/") if rel is not None else full).lower()


def _export_identity(folder: Path, cad: Path | None) -> str | None:
    """The identity of the export in `folder`: the one it recorded (the exporter's own, so teammates' copies of one
    synced assembly agree), else worked out from its assembly file; None when it can't be read, or records neither
    an identity nor a full assembly path (which then matches nothing)."""
    try:
        exp = load_export(folder)
    except CadError:
        return None
    return _identity_of(exp, cad)


def export_identity(folder: Path) -> str | None:
    """The identity of the export in `folder` with this computer's CAD folder (see _export_identity)."""
    return _export_identity(Path(folder), teamfolders.folders().get("cad"))


def _identity_of(exp, cad: Path | None) -> str | None:
    if exp.assembly_identity:
        return exp.assembly_identity
    f = exp.assembly_file
    if not f or not os.path.isabs(_full_path(f) if f.startswith("~") else f):
        return None
    try:
        return assembly_identity(f, cad)
    except (ValueError, OSError):
        return None


def _identity_of_import(path: Path, cad: Path | None) -> str | None:
    """The assembly identity an import file is for: its `assembly`, else (an older file) the identity of the export
    at its recorded source, when that is still there. None otherwise."""
    try:
        imp = read_import(path)
    except CadError:
        return None
    if imp.assembly:
        return imp.assembly
    try:
        src = _resolve(imp.source, path)
    except CadError:
        return None
    return _export_identity(src, cad) if src.is_dir() and is_export(src) else None


def _match(parts_dir: Path, name: str, source: Path, ident: str | None) -> tuple[Path | None, bool, Path]:
    """In parts_dir's <name> series: the import file naming `source` (found, True), else one for the assembly
    `ident` (found, False), else (None, False); and the series' first free file."""
    *taken, free = _series(parts_dir, name)
    for p in taken:
        if _names(p, source):
            return p, True, free
    if ident is not None:
        cad = teamfolders.folders().get("cad")
        for p in taken:
            if p.is_file() and _identity_of_import(p, cad) == ident:
                return p, False, free
    return None, False, free


def find_import_for_export(folder: Path, parts_dir: Path) -> tuple[Path, Path | None]:
    """The import file for the Inventor export in `folder`, and the import file to adopt into it (None when it
    already names this export, or is new). Without side effects: open_part adopts (_open_export), part_path only
    looks. In order:
    - an import file in parts_dir (<assembly name>.import.toml, _2, ...) naming this export;
    - else one there for the same assembly (assembly_identity): adopted in place, (path, path);
    - else, when a CAD folder is set, the same two in parts/ beside the assembly (where its choices were before
      the CAD folder was set): the import file is then parts_dir's first free one, adopted by copying that one in;
    - else the first free one (a new import)."""
    source = Path(folder).resolve()
    try:
        exp = load_export(source)
    except CadError:                                # opening it says what is wrong
        return next(p for p in _series(parts_dir, sanitize(source.name)) if not _taken(p) or _names(p, source)), None
    name = sanitize(exp.assembly_name)
    cad = teamfolders.folders().get("cad")
    ident = _identity_of(exp, cad)
    found, named, free = _match(parts_dir, name, source, ident)
    if found is not None:
        return found, None if named else found
    if cad is not None and exp.assembly_file and os.path.isabs(exp.assembly_file):
        beside = Path(exp.assembly_file).parent / "parts"
        if beside.resolve() != Path(parts_dir).resolve():
            old, _, _ = _match(beside, name, source, ident)
            if old is not None:
                return free_import(parts_dir, old.name[:-len(SUFFIX)]), old
    return free, None


def parts_dir_for(export_folder: Path) -> Path:
    """Where an Inventor export's import file and parts go: the CAD team folder's parts/ when this computer has one,
    else parts/ beside the export."""
    cad = teamfolders.folders().get("cad")
    if cad is not None:
        return Path(cad).expanduser() / "parts"
    return Path(export_folder).parent / "parts"


def part_path(target: Path, parts_dir: Path | None = None) -> Path | None:
    """The part `scrimmage edit target` opens, as open_part finds it, without making anything: the import file (for
    an import file, a CAD file or an Inventor export folder, its import file in `parts_dir` as open_part's default
    has it; for an import-made part folder, the import file it was made from) or a plugin part folder. None for
    anything else (a robot config, a session, a missing file) and an import-made folder whose marker can't be read.
    The key a running Scrimmage is found by (running.py)."""
    from ..cad.build import MARKER
    from .server_common import classify     # (server_common imports this module)
    p = Path(target).resolve()
    try:
        if p.is_dir() and (p / "part.toml").is_file():
            if not (p / MARKER).is_file():
                return p
            from .. import tomltext
            return (p / tomltext.loads((p / MARKER).read_text(encoding="utf-8"))["import"]).resolve()
        if p.is_dir() and is_export(p):
            return find_import_for_export(p, parts_dir or parts_dir_for(p))[0].resolve()
        if p.is_file() and p.suffix.lower() in CAD_SUFFIXES:
            return import_for_source(p, parts_dir or p.parent / "parts").resolve()
        if p.is_file() and p.name.lower().endswith(".toml") and classify(p) == "import":
            return p
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return None


def part_file_folder(path: Path) -> Path | None:
    """The part folder whose part.toml `path` is (a file named part.toml with a [part] table: a robot config has
    [[part]] entries instead), else None. Opening it opens the folder."""
    p = Path(path)
    if not (p.is_file() and p.name.lower() == "part.toml"):
        return None
    try:
        import tomllib
        with open(p, "rb") as f:
            return p.parent if isinstance(tomllib.load(f).get("part"), dict) else None
    except (OSError, ValueError):
        return None


def is_part_target(path: Path) -> bool:
    """A CAD file, an Inventor export folder, a folder holding a part.toml, or that part.toml (classify's "import"
    besides the import file itself)."""
    p = Path(path)
    return ((p.is_dir() and ((p / "part.toml").is_file() or is_export(p)))
            or (p.is_file() and p.suffix.lower() in CAD_SUFFIXES) or part_file_folder(p) is not None)



MESH_FOLDER = "meshes"   # several mesh files sent at once go in parts/<name>.source/meshes/, read as one folder


def upload_name(filename: str | None) -> str:
    """The plain name of an uploaded file (only the last part of `filename`, which may be %-encoded); 400 for no
    name or one that isn't a CAD file."""
    name = unquote(filename or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not name or name.startswith(".") or ":" in name or any(ord(ch) < 32 for ch in name):
        raise SessionError(400, i18n.t("the file needs a name (header X-Filename)"))
    if Path(name).suffix.lower() not in CAD_SUFFIXES:
        raise SessionError(400, i18n.t("{name} is not a STEP, STL or OBJ file: export it from CAD as one of those",
                                       name=name))
    return name


def upload_set(names: list[str]) -> None:
    """Several files sent at once must be STL or OBJ files, read together like a folder of them: 400 in one
    sentence for STEP files among them, or two with the same name."""
    steps = [n for n in names if Path(n).suffix.lower() in STEP_SUFFIXES]
    if len(steps) == len(names) and len(names) > 1:
        raise SessionError(400, i18n.t("Use one STEP file at a time: a STEP file already holds the whole assembly."))
    if steps:
        raise SessionError(400, i18n.t("Use a STEP file on its own, or only STL and OBJ files, not both at once."))
    seen = set()
    for n in names:
        if n.lower() in seen:
            raise SessionError(400, i18n.t("Two of the files are called {n}: give each piece its own file name.", n=n))
        seen.add(n.lower())


def _copy_in(stream, length: int, dest) -> None:
    with open(dest, "wb") as f:
        left = length
        while left > 0:
            chunk = stream.read(min(left, 1 << 20))
            if not chunk:
                raise SessionError(400, i18n.t("the upload stopped before the whole file arrived"))
            f.write(chunk)
            left -= len(chunk)


def save_upload(stream, length: int, filename: str | None, folder: Path) -> Path:
    """Copy an uploaded file (`length` bytes of `stream`) into `folder` under its own name (upload_name); 400 for
    a name that isn't a CAD file, 413 for a body over MAX_UPLOAD."""
    name = upload_name(filename)
    if length > MAX_UPLOAD:
        raise SessionError(413, i18n.t("that file is too large to upload (over 512 MB)"))
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / name
    if dest.parent != folder:
        raise SessionError(400, i18n.t("the file needs a plain name"))
    tmp = folder / f".upload-{uuid.uuid4().hex[:8]}.tmp"
    try:
        _copy_in(stream, length, tmp)
        replace_file(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    return dest


def save_uploads(stream, length: int, files: list[tuple[str, int]], folder: Path) -> Path:
    """Several mesh files sent one after another in `stream` (`files` is each one's (name, size), `length` their
    sum) into `folder`/meshes/, replacing what was there, so the set is read as one folder of STL files. 400 as
    for upload_name and upload_set, or when the sizes don't add up; 413 over MAX_UPLOAD."""
    names = [upload_name(n) for n, _ in files]
    upload_set(names)
    sizes = [n for _, n in files]
    if any(isinstance(n, bool) or not isinstance(n, int) or n < 0 for n in sizes) or sum(sizes) != length:
        raise SessionError(400, i18n.t("the files' sizes don't add up to what was sent"))
    if length > MAX_UPLOAD:
        raise SessionError(413, i18n.t("those files are too large to upload (over 512 MB)"))
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    dest, tag = folder / MESH_FOLDER, uuid.uuid4().hex[:8]
    tmp, old = folder / f".upload-{tag}", folder / f".old-{tag}"
    tmp.mkdir()
    try:
        for name, size in zip(names, sizes):
            _copy_in(stream, size, tmp / name)
        if dest.exists():
            replace_file(dest, old)
        try:
            replace_file(tmp, dest)
        except OSError:
            if old.exists():
                replace_file(old, dest)
            raise
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.rmtree(old, ignore_errors=True)
    return dest


def upload_stem(names: list[str]) -> str:
    """A name for a new import made from several files: what their names start with (arm_a.stl and arm_b.stl make
    "arm"), else "stl_parts"."""
    stems = [Path(n).stem for n in names]
    common = os.path.commonprefix(stems).rstrip("_- .0123456789")
    return sanitize(common) if len(common) >= 3 else "stl_parts"
