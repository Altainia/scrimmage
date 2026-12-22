"""The part library for the GUI: stock parts with parameter metadata, and part folders.

A part folder the Part tab built from a CAD import has an `import-origin.toml` marker (scrimmage/cad/build.py):
`cad_marker` reads it, and the folder's entry carries it as `cad`, so the robot can place the part where the CAD has it
and attach it to what it hangs on in the CAD. Each stock part names its `root_body` (the chassis's is where an import
part's own root goes). `ideas` lists the Bench ideas a robot can carry (`[[part]] bench = "<idea>.toml"`).
"""

from __future__ import annotations

import math
import os
import tomllib
from pathlib import Path

from .. import i18n
from ..cad.build import MARKER
from ..parts.model import PartError, load_part
from ..parts.stock import REGISTRY, _load_all, build_stock
from .. import tomltext

_GROUPS = {"chassis": "Chassis", "mechanisms": "Mechanisms", "swerve": "Drivetrain", "differential": "Drivetrain"}


def group(stock) -> str:
    """The library group a stock part is listed under: Chassis, Drivetrain or Mechanisms."""
    return _GROUPS.get(stock.build.__module__.rsplit(".", 1)[-1], "Mechanisms")


def _param(p) -> dict:
    default = list(p.default) if p.kind == "pair" else p.default
    return {"name": p.name, "kind": p.kind, "unit": p.unit, "default": default, "min": p.min,
            "max": None if callable(p.max) else p.max, "max_depends": callable(p.max),
            "choices": list(p.choices) if p.choices is not None else None, "doc": p.shown_doc(), "positive": p.positive}


_KINDS: dict[str, dict[str, str]] = {}


def _slot_kinds(s) -> dict[str, str]:
    """{slot: kind} in the stock part's declared slot order, from the part built with default parameters."""
    if s.name not in _KINDS:
        kinds = build_stock(s.name, {}, s.name).slot_kinds()
        _KINDS[s.name] = {n: kinds[n] for n in s.slots if n in kinds} | kinds
    return _KINDS[s.name]


_ROOTS: dict[str, str] = {}


def root_body(name: str) -> str:
    """The stock part's root body (built with default parameters): "chassis" for the chassis."""
    if name not in _ROOTS:
        _ROOTS[name] = build_stock(name, {}, name).bodies[0].name
    return _ROOTS[name]


def stock() -> list[dict]:
    """The stock parts for the page, their docs in the user's language (N_() text, translated now)."""
    _load_all()
    return [{"name": s.name, "group": group(s), "doc": s.shown_doc(), "note": s.shown_note(),
             "params": [_param(p) for p in s.params], "slots": _slot_kinds(s), "mounts": list(s.mounts),
             "root_body": root_body(s.name)}
            for s in sorted(REGISTRY.values(), key=lambda s: s.name)]


def _rel(folder: Path, base: Path | None) -> str:
    """`folder` as the robot file names it: "/"-separated relative to `base` (the page writes it into the robot file,
    which must work on Linux too), absolute on another drive."""
    if base is not None:
        try:
            return Path(os.path.relpath(folder, base)).as_posix()
        except ValueError:
            pass
    return str(folder.resolve())


def cad_marker(folder: Path) -> dict | None:
    """{import_id, part, origins: {body: [x, y, z]}, attach} from a part folder's import-origin.toml: each body's
    origin in the robot frame (m), and attach "<part>.<body>" (the body of another part from the same import it hangs on
    in the CAD; None when the robot carries it). part is the folder's part name (its part.toml's; None when unreadable).
    None when the folder has no marker or it can't be read (a hand-edited one with a bad origin or attach too)."""
    try:
        raw = tomltext.loads((Path(folder) / MARKER).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return None
    iid, origins = raw.get("import_id"), raw.get("origins")
    if not isinstance(iid, str) or not isinstance(origins, dict):
        return None
    attach = raw.get("attach")
    if attach is not None and not (isinstance(attach, str) and attach.count(".") == 1):
        return None
    out = {}
    for body, o in origins.items():
        if not (isinstance(o, list) and len(o) == 3 and all(isinstance(x, (int, float)) and not isinstance(x, bool)
                                                            and math.isfinite(x) for x in o)):
            return None
        out[body] = [float(x) for x in o]
    try:
        part = tomltext.loads((Path(folder) / "part.toml").read_text(encoding="utf-8")).get("part", {}).get("name")
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError, AttributeError):
        part = None
    return {"import_id": iid, "part": part if isinstance(part, str) else None, "origins": out, "attach": attach}


def _cad_entry(folder: Path) -> dict | None:
    m = cad_marker(folder)
    return None if m is None else {"import_id": m["import_id"], "part": m["part"], "attach": m["attach"]}


def folders(dirs: list[Path], config_dir: Path | None = None) -> list[dict]:
    """Each subfolder of `dirs` holding a part.toml (or the dir itself), once each even when dirs overlap;
    `config_dir` makes paths relative. A folder that can't be read is skipped."""
    out = []
    seen: set[Path] = set()
    for d in dirs:
        d = Path(d)
        try:
            if not d.is_dir():
                continue
            cands = [d] if (d / "part.toml").is_file() else sorted(p for p in d.iterdir() if (p / "part.toml").is_file())
        except OSError:
            continue
        for c in cands:
            key = c.resolve()
            if key in seen:
                continue
            seen.add(key)
            item = {"name": c.name, "path": _rel(c, config_dir),
                    "slots": {}, "mounts": [], "error": None, "cad": _cad_entry(c)}
            try:
                part = load_part(c)
                item.update(name=part.name, slots=part.slot_kinds(), mounts=[m.name for m in part.mounts])
            except PartError as e:
                item["error"] = str(e)
            out.append(item)
    return out


def ideas(dirs: list[Path], config_dir: Path) -> list[dict]:
    """The Bench ideas (bench files) directly in each of `dirs`, once each even when dirs overlap, sorted by path
    within a dir: {name ([bench] name, else the file's stem), path (as the robot file names it, relative to
    `config_dir`), file (absolute), slots ({motorized shaft: "motor"}), inlets, outlets (their names), error (why it
    doesn't load, else None), why_not (why it can't go on a robot, bench_part.check_piece's words, else None)}."""
    from ..bench.spec import BenchError, _read_toml, load_bench
    from ..parts.bench_part import check_piece
    from .bench_session import _is_bench
    out = []
    seen: set[Path] = set()
    for d in dirs:
        try:
            files = sorted(f for f in Path(d).iterdir()
                           if f.suffix == ".toml" and not f.name.startswith(".") and f.is_file())
        except OSError:
            continue
        for f in files:
            key = f.resolve()
            if key in seen or not _is_bench(f):
                continue
            seen.add(key)
            item = {"name": f.stem, "path": _rel(f, config_dir), "file": str(key), "slots": {}, "inlets": [],
                    "outlets": [], "error": None, "why_not": None}
            try:
                b = load_bench(f)
            except (BenchError, OSError) as e:
                item["error"] = str(e)
                try:
                    name = _read_toml(f).get("bench", {}).get("name")
                except (BenchError, OSError, AttributeError):
                    name = None
                if isinstance(name, str) and name:
                    item["name"] = name
                out.append(item)
                continue
            item.update(name=b.name or f.stem, slots={n: "motor" for n, sh in b.shafts.items() if sh.motor is not None},
                        inlets=[i.name for i in b.inlets], outlets=[o.name for o in b.outlets])
            try:
                check_piece(item["name"], b.piece, item["name"])
            except PartError as e:   # its words without the "<where>: " the config's refusal starts with
                item["why_not"] = str(e).removeprefix(f"{item['name']}: ")
            out.append(item)
    return out
