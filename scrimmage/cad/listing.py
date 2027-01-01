"""`scrimmage cad list`: the pieces of a CAD file as rows (name, bounding-box center and size, triangles), grouped by
name, filtered by a name glob or a distance from a point, and as a table or JSON. Positions are in the file's own
axes, in meters; `load_source` is the only reader. Task 3's mesh element uses `matches` for its `select`.

`read` keeps what it read (the rows, the source's kind and the file's unit) in the mesh element's cache (testrange/
mesh.py's MESH_CACHE, keyed by the file's bytes and CACHE_VERSION), so a later listing of the same file, with any
`--match` or `--near`, filters the kept rows and reads nothing. Hashing the 88 MB 2024 field takes about 0.07 s against
about 20 s to read it, so every run hashes the file: a changed file never lists a stale read. An Inventor export folder
isn't kept (its inventor.json isn't in the key)."""

import difflib
import fnmatch
import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .. import i18n
from .inventor_export import is_export
from .source import STEP_UNITS, UNITS, Source, load_source, step_length_unit

Vec = tuple[float, float, float]


@dataclass(frozen=True)
class Row:
    key: str
    name: str
    count: int
    center_m: Vec
    size_m: Vec
    triangles: int


def file_units(src: Source) -> str:
    """The unit the file's own numbers are in: a STEP's (meters when it can't say), or a mesh source's `units`."""
    if src.kind == "step":
        return step_length_unit(src.path) or "m"
    return src.units


def matches(piece_or_row, glob: str) -> bool:
    """True when `glob` (case-sensitive, `*?[]`) fits the piece's name or its key."""
    return fnmatch.fnmatchcase(piece_or_row.name, glob) or fnmatch.fnmatchcase(piece_or_row.key, glob)


def rows(src: Source) -> list[Row]:
    out = []
    for p in src.pieces:
        lo, hi = p.v.min(axis=0), p.v.max(axis=0)
        out.append(Row(p.key, p.name, 1, tuple(float(x) for x in (lo + hi) / 2),
                       tuple(float(x) for x in hi - lo), int(len(p.f))))
    return out


@dataclass(frozen=True)
class Listing:
    """What `read` gives: the rows in file order, the source's kind ("step", "mesh", "inventor"), the file's unit
    (file_units), and whether it came from the cache."""
    rows: list[Row]
    kind: str
    units: str
    cached: bool = False


def _entry(path: Path) -> Path | None:
    """The cache file for this file's listing, or None when it isn't kept (missing, unreadable, an Inventor export)."""
    from ..testrange import mesh
    if not path.exists() or (path.is_dir() and is_export(path)):
        return None
    try:
        return mesh.MESH_CACHE / f"{mesh._digest(path, json.dumps(['cad list', mesh.CACHE_VERSION]))}.list.npz"
    except OSError:
        return None


def _cached(entry: Path) -> Listing | None:
    from ..testrange import mesh
    hit = mesh._read(entry, None)
    if hit is None:
        return None
    meta, arrays = hit
    try:
        keys, names, kind, units = meta["keys"], meta["names"], meta["kind"], meta["units"]
        centers, sizes, triangles = arrays["centers"], arrays["sizes"], arrays["triangles"]
        if not (len(keys) == len(names) == len(centers) == len(sizes) == len(triangles)) or units not in STEP_UNITS:
            return None
        found = [Row(str(k), str(n), 1, tuple(float(x) for x in c), tuple(float(x) for x in s), int(t))
                 for k, n, c, s, t in zip(keys, names, centers, sizes, triangles)]
    except (KeyError, TypeError, ValueError):
        return None
    return Listing(found, str(kind), units, True)


def read(path: Path, cache: bool = True) -> Listing:
    """The file's rows, from the cache when this file (these bytes) was listed before. `cache=False` reads the file
    and replaces the kept read. Raises CadError as load_source does."""
    from ..testrange import mesh
    path = Path(path)
    entry = _entry(path)
    if cache and entry is not None:
        hit = _cached(entry)
        if hit is not None:
            return hit
    src = load_source(path)
    out = Listing(rows(src), src.kind, file_units(src))
    if entry is not None:
        n = len(out.rows)
        mesh._write(entry, {"keys": [r.key for r in out.rows], "names": [r.name for r in out.rows],
                            "kind": out.kind, "units": out.units},
                    {"centers": np.array([r.center_m for r in out.rows], dtype=float).reshape(n, 3),
                     "sizes": np.array([r.size_m for r in out.rows], dtype=float).reshape(n, 3),
                     "triangles": np.array([r.triangles for r in out.rows], dtype=np.int64)})
    return out


def grouped(rows: list[Row]) -> list[Row]:
    """One row per name, in first-seen order: the count, the combined bounding box, the summed triangles."""
    boxes: dict[str, list] = {}
    for r in rows:
        lo = np.array(r.center_m) - np.array(r.size_m) / 2
        hi = np.array(r.center_m) + np.array(r.size_m) / 2
        if r.name not in boxes:
            boxes[r.name] = [r, lo, hi, 1, r.triangles]
        else:
            b = boxes[r.name]
            b[1], b[2], b[3], b[4] = np.minimum(b[1], lo), np.maximum(b[2], hi), b[3] + 1, b[4] + r.triangles
    return [Row(first.key, first.name, n, tuple(float(x) for x in (lo + hi) / 2), tuple(float(x) for x in hi - lo), tri)
            for first, lo, hi, n, tri in boxes.values()]


def near(rows: list[Row], point: Vec, within: float) -> list[Row]:
    """The rows whose center is within `within` meters of `point`."""
    return [r for r in rows if math.dist(r.center_m, point) <= within]


def sort_rows(rows: list[Row], order: str) -> list[Row]:
    """`order` is "size" (largest bounding-box volume first, ties in file order), "name", or "file" (as read)."""
    if order == "size":
        return sorted(rows, key=lambda r: -(r.size_m[0] * r.size_m[1] * r.size_m[2]))
    if order == "name":
        return sorted(rows, key=lambda r: r.name)
    return list(rows)


def close_names(rows: list[Row], glob: str) -> list[str]:
    """Up to 5 piece names near a glob that matched nothing."""
    bare = glob.translate({ord(c): None for c in "*?[]"})
    return difflib.get_close_matches(bare, list(dict.fromkeys(r.name for r in rows)), n=5)


def _num(x: float) -> str:
    return f"{x:.6g}" if abs(x) >= 1e-9 else "0"


def _xyz(v: Vec, scale: float) -> str:
    return " x ".join(_num(x / scale) for x in v)


def table_lines(rows: list[Row], units: str, guessed: bool = False) -> list[str]:
    """A header, then a line per row. A row with a count covers all its pieces together. `guessed` says the file's
    unit was guessed from its size (an STL or OBJ doesn't carry one)."""
    scale = STEP_UNITS[units]
    shown = i18n.t("{units} (guessed)", units=units) if guessed else units
    lines = [i18n.t("{pieces} pieces in {lines} lines. Center and size in {units}, then in m (the file's own axes).",
                    pieces=sum(r.count for r in rows), lines=len(rows), units=shown)]
    for r in rows:
        name = r.name if r.count == 1 else f"{r.name} {i18n.t('×{count}', count=r.count)}"
        lines.append(i18n.t("{name}  center {center} | {center_m}  size {size} | {size_m}  triangles {triangles}",
                            name=name, center=_xyz(r.center_m, scale), center_m=_xyz(r.center_m, 1.0),
                            size=_xyz(r.size_m, scale), size_m=_xyz(r.size_m, 1.0), triangles=r.triangles))
    return lines


def _r(x: float) -> float:
    return float(f"{x:.7g}")      # 7 digits, a float32 mesh's precision: 0.15000000596 reads 0.15


def to_json(rows: list[Row], units: str, file: str = "") -> dict:
    scale = STEP_UNITS[units]
    return {"file": file, "units": units, "pieces": [
        {"key": r.key, "name": r.name, "center_m": [_r(x) for x in r.center_m],
         "size_m": [_r(x) for x in r.size_m], "center_file": [_r(x / scale) for x in r.center_m],
         "size_file": [_r(x / scale) for x in r.size_m],
         "triangles": r.triangles} for r in rows]}
