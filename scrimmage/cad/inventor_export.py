"""The Inventor export format (`inventor.json` + `meshes/*.stl`) and its loader.

The C# add-in writes an export folder `<name>.scrimmage-inventor/`; this module reads it. Everything in it is in
meters, kilograms and kg m^2, in the top assembly's space (a mesh is in its part's own coordinates). JSON keys are
the dataclass field names; `transform` is 16 numbers, row-major.
"""

import json
import struct
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .. import i18n
from . import CadError

EXPORT_FILE = "inventor.json"
FORMAT = 1
EXPORT_SUFFIX = ".scrimmage-inventor"
CONSTRAINT_TYPES = ("mate", "flush", "angle", "tangent", "insert", "rotate_rotate", "rotate_translate", "other")
JOINT_TYPES = ("rigid", "rotational", "slider", "cylindrical", "planar", "ball")
GROUND = "@ground"     # a constraint or joint end on the top assembly's own origin or work features


@dataclass
class ExportPiece:
    key: str
    name: str
    part_file: str
    group: tuple[str, ...]
    transform: np.ndarray               # (4, 4)
    mesh: str | None                    # path under meshes/
    material: str | None
    density: float | None
    mass: float
    com: tuple[float, float, float]
    inertia: tuple[float, ...]          # xx, yy, zz, xy, xz, yz about the COM, assembly axes
    mass_overridden: bool
    grounded: bool
    suppressed: bool
    content_center: bool


@dataclass
class ExportGroup:
    key: str
    name: str
    flexible: bool
    grounded: bool


@dataclass
class ExportConstraint:
    name: str
    type: str
    a: str                              # a piece or group key, or GROUND
    b: str
    geom_a: dict
    geom_b: dict
    offset: float | None
    angle: float | None
    solution: str | None
    suppressed: bool
    ratio: float | None
    distance: float | None
    reverse: bool
    sick: str | None = None             # Inventor's health when not up to date (#299): "lost", "error", ...


@dataclass
class ExportJoint:
    name: str
    type: str
    a: str                              # a piece or group key, or GROUND
    b: str
    origin: tuple
    axis: tuple
    limits: tuple[float, float] | None   # rad or m, from the joint's zero (Inventor's own measure)
    suppressed: bool
    position: float | None = None       # where the joint is now, from its zero: the CAD shows the parts there
    locked: bool = False                # held still by Inventor's Lock command
    sick: str | None = None             # as ExportConstraint.sick


@dataclass
class ExportDof:
    key: str
    translations: list[tuple]
    rotations: list[tuple]
    center: tuple


@dataclass
class InventorExport:
    folder: Path
    assembly_name: str
    assembly_file: str
    inventor_version: str
    pieces: list[ExportPiece] = field(default_factory=list)
    groups: list[ExportGroup] = field(default_factory=list)
    constraints: list[ExportConstraint] = field(default_factory=list)
    joints: list[ExportJoint] = field(default_factory=list)
    dof: list[ExportDof] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    # the assembly's identity as the exporter recorded it (assembly.identity, see part_files.assembly_identity), so
    # teammates' copies of one synced assembly match; None in exports from before it
    assembly_identity: str | None = None


def is_export(folder: Path) -> bool:
    return (Path(folder) / EXPORT_FILE).is_file()


def _bad(key: str, why: str) -> CadError:
    return CadError(i18n.t("{file} is not a valid Inventor export ({key}: {why}): send it from Inventor again.",
                           file=EXPORT_FILE, key=key, why=why))


def _vec(d: dict, k: str, n: int, where: str) -> tuple:
    v = d.get(k)
    if not isinstance(v, (list, tuple)) or len(v) != n:
        raise _bad(where, i18n.t("{field} must be a list of {n} numbers", field=k, n=n))
    try:
        return tuple(float(x) for x in v)
    except (TypeError, ValueError):
        raise _bad(where, i18n.t("{field} must be a list of {n} numbers", field=k, n=n)) from None


def _num(d: dict, k: str, where: str) -> float:
    v = d.get(k)
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise _bad(where, i18n.t("{field} must be a number", field=k))
    return float(v)


def _opt(d: dict, k: str, where: str):
    if d.get(k) is None:
        return None
    return _num(d, k, where)


def _section(raw: dict, name: str, required: bool = True) -> list:
    v = raw.get(name)
    if v is None and not required:
        return []
    if not isinstance(v, list):
        raise _bad(name, i18n.t("it must be a list"))
    return v


def _entry(d, section: str, i: int) -> tuple[dict, str]:
    if not isinstance(d, dict):
        raise _bad(f"{section}[{i}]", i18n.t("it must be an object"))
    return d, f"{section}/{d.get('key', d.get('name', i))}"


def _piece(d: dict, where: str) -> ExportPiece:
    try:
        tr = np.array(d["transform"], dtype=np.float64).reshape(4, 4)
        return ExportPiece(
            key=str(d["key"]), name=str(d.get("name", d["key"])), part_file=str(d.get("part_file", "")),
            group=tuple(str(g) for g in d.get("group") or ()), transform=tr, mesh=d.get("mesh"),
            material=d.get("material"), density=_opt(d, "density", where), mass=_num(d, "mass", where),
            com=_vec(d, "com", 3, where), inertia=_vec(d, "inertia", 6, where),
            mass_overridden=bool(d.get("mass_overridden", False)), grounded=bool(d.get("grounded", False)),
            suppressed=bool(d.get("suppressed", False)), content_center=bool(d.get("content_center", False)))
    except (KeyError, ValueError, TypeError) as e:
        raise _bad(where, i18n.t("missing or malformed {field}", field=str(e))) from None


def _sick(d: dict) -> str | None:
    v = d.get("sick")
    return None if v is None else str(v)


def _constraint(d: dict, where: str, ends: set[str]) -> ExportConstraint:
    try:
        typ = str(d["type"])
        a, b = str(d["a"]), str(d["b"])
        c = ExportConstraint(
            name=str(d.get("name", "?")), type=typ, a=a, b=b, geom_a=dict(d.get("geom_a") or {}),
            geom_b=dict(d.get("geom_b") or {}), offset=_opt(d, "offset", where), angle=_opt(d, "angle", where),
            solution=d.get("solution"), suppressed=bool(d.get("suppressed", False)),
            ratio=_opt(d, "ratio", where), distance=_opt(d, "distance", where),
            reverse=bool(d.get("reverse", False)), sick=_sick(d))
    except (KeyError, ValueError, TypeError) as e:
        raise _bad(where, i18n.t("missing or malformed {field}", field=str(e))) from None
    if typ not in CONSTRAINT_TYPES:
        raise _bad(where, i18n.t("unknown type {type}", type=typ))
    for end in (a, b):
        if end not in ends:
            raise _bad(where, i18n.t("{end} is not a piece or subassembly", end=end))
    return c


def _joint(d: dict, where: str, ends: set[str]) -> ExportJoint:
    try:
        lim = d.get("limits")
        typ, a, b = str(d["type"]), str(d["a"]), str(d["b"])
        j = ExportJoint(name=str(d.get("name", "?")), type=typ, a=a, b=b, origin=_vec(d, "origin", 3, where),
                        axis=_vec(d, "axis", 3, where),
                        limits=None if lim is None else (float(lim[0]), float(lim[1])),
                        suppressed=bool(d.get("suppressed", False)),
                        position=None if d.get("position") is None else float(d["position"]),
                        locked=bool(d.get("locked", False)), sick=_sick(d))
    except (KeyError, ValueError, TypeError, IndexError) as e:
        raise _bad(where, i18n.t("missing or malformed {field}", field=str(e))) from None
    if typ not in JOINT_TYPES:
        raise _bad(where, i18n.t("unknown type {type}", type=typ))
    for end in (a, b):
        if end not in ends:
            raise _bad(where, i18n.t("{end} is not a piece or subassembly", end=end))
    return j


def _dof(d: dict, where: str, piece_keys: set[str]) -> ExportDof:
    try:
        key = str(d["key"])
        out = ExportDof(key=key, translations=[], rotations=[], center=_vec(d, "center", 3, where))
        for field_name, dest in (("translations", out.translations), ("rotations", out.rotations)):
            for v in d.get(field_name) or []:
                dest.append(_vec({"v": v}, "v", 3, where))
    except (KeyError, TypeError) as e:
        raise _bad(where, i18n.t("missing or malformed {field}", field=str(e))) from None
    if key not in piece_keys:
        raise _bad(where, i18n.t("{key} is not a piece", key=key))
    return out


def load_export(folder: Path) -> InventorExport:
    folder = Path(folder)
    path = folder / EXPORT_FILE
    if not path.is_file():
        raise CadError(i18n.t("{file} is missing from {folder}: send the assembly from Inventor again.",
                              file=EXPORT_FILE, folder=folder.name))
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise CadError(i18n.t("{file} could not be read ({why}): send the assembly from Inventor again.",
                              file=EXPORT_FILE, why=str(e))) from None
    if not isinstance(raw, dict):
        raise _bad("format", i18n.t("the file is not an object"))
    if raw.get("format") != FORMAT:
        raise CadError(i18n.t("{file} has format {found}, but this Scrimmage reads format {expected}: update "
                              "Scrimmage and the Inventor add-in together.",
                              file=EXPORT_FILE, found=str(raw.get("format")), expected=FORMAT))
    asm = raw.get("assembly") or {}
    if not isinstance(asm, dict):
        raise _bad("assembly", i18n.t("it must be an object"))
    pieces = [_piece(*_entry(d, "pieces", i)) for i, d in enumerate(_section(raw, "pieces"))]
    groups = []
    for i, d in enumerate(_section(raw, "groups", False)):
        d, where = _entry(d, "groups", i)
        if "key" not in d:
            raise _bad(where, i18n.t("missing or malformed {field}", field="key"))
        groups.append(ExportGroup(key=str(d["key"]), name=str(d.get("name", d["key"])),
                                  flexible=bool(d.get("flexible", False)), grounded=bool(d.get("grounded", False))))
    piece_keys = {p.key for p in pieces}
    ends = piece_keys | {g.key for g in groups} | {GROUND}
    constraints = []
    for i, d in enumerate(_section(raw, "constraints", False)):
        d, where = _entry(d, "constraints", i)
        constraints.append(_constraint(d, where, ends))
    joints = []
    for i, d in enumerate(_section(raw, "joints", False)):
        d, where = _entry(d, "joints", i)
        joints.append(_joint(d, where, ends))
    dof = []
    for i, d in enumerate(_section(raw, "dof", False)):
        d, where = _entry(d, "dof", i)
        dof.append(_dof(d, where, piece_keys))
    return InventorExport(folder=folder, assembly_name=str(asm.get("name", folder.name)),
                          assembly_file=str(asm.get("file", "")), inventor_version=str(raw.get("inventor_version", "")),
                          pieces=pieces, groups=groups, constraints=constraints, joints=joints, dof=dof,
                          problems=[str(p) for p in _section(raw, "problems", False)],
                          assembly_identity=ident if isinstance(ident := asm.get("identity"), str) and ident else None)


def read_mesh(exp: InventorExport, piece: ExportPiece) -> tuple[np.ndarray, np.ndarray]:
    """The piece's mesh in its part's own coordinates (meters): vertices (n, 3) float64, faces (m, 3) int32."""
    if not piece.mesh:
        raise CadError(i18n.t("{piece} has no mesh in the Inventor export.", piece=piece.key))
    path = exp.folder / "meshes" / piece.mesh
    try:
        data = path.read_bytes()
        n = struct.unpack_from("<I", data, 80)[0]
        rec = np.frombuffer(data, dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]),
                            count=n, offset=84)
    except (OSError, struct.error, ValueError):
        raise CadError(i18n.t("The mesh {file} of {piece} is missing or is not a binary STL: send it from "
                              "Inventor again.", file=piece.mesh, piece=piece.key)) from None
    pts = rec["v"].reshape(-1, 3).astype(np.float64)
    uniq, inv = np.unique(pts, axis=0, return_inverse=True)
    return uniq, inv.reshape(-1, 3).astype(np.int32)
