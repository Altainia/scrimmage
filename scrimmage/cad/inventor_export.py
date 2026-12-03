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
    a: str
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


@dataclass
class ExportJoint:
    name: str
    type: str
    a: str
    b: str
    origin: tuple
    axis: tuple
    limits: tuple[float, float] | None
    suppressed: bool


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


def is_export(folder: Path) -> bool:
    return (Path(folder) / EXPORT_FILE).is_file()


def _bad(key: str, why: str) -> CadError:
    return CadError(i18n.t("{file} is not a valid Inventor export ({key}: {why}): send it from Inventor again.",
                           file=EXPORT_FILE, key=key, why=why))


def _tuple(x) -> tuple:
    return tuple(float(v) for v in x)


def _opt(d: dict, k: str):
    v = d.get(k)
    return None if v is None else float(v)


def _piece(d: dict) -> ExportPiece:
    try:
        tr = np.array(d["transform"], dtype=np.float64).reshape(4, 4)
        return ExportPiece(
            key=str(d["key"]), name=str(d.get("name", d["key"])), part_file=str(d.get("part_file", "")),
            group=tuple(d.get("group", ())), transform=tr, mesh=d.get("mesh"), material=d.get("material"),
            density=_opt(d, "density"), mass=float(d.get("mass", 0.0)), com=_tuple(d.get("com", (0, 0, 0))),
            inertia=_tuple(d.get("inertia", (0,) * 6)), mass_overridden=bool(d.get("mass_overridden", False)),
            grounded=bool(d.get("grounded", False)), suppressed=bool(d.get("suppressed", False)),
            content_center=bool(d.get("content_center", False)))
    except (KeyError, ValueError, TypeError) as e:
        raise _bad("pieces/" + str(d.get("key", "?") if isinstance(d, dict) else "?"), repr(e)) from None


def _constraint(d: dict, ends: set[str]) -> ExportConstraint:
    name = str(d.get("name", "?"))
    try:
        typ = str(d["type"])
        a, b = str(d["a"]), str(d["b"])
        c = ExportConstraint(
            name=name, type=typ, a=a, b=b, geom_a=dict(d.get("geom_a") or {}), geom_b=dict(d.get("geom_b") or {}),
            offset=_opt(d, "offset"), angle=_opt(d, "angle"), solution=d.get("solution"),
            suppressed=bool(d.get("suppressed", False)), ratio=_opt(d, "ratio"), distance=_opt(d, "distance"),
            reverse=bool(d.get("reverse", False)))
    except (KeyError, ValueError, TypeError) as e:
        raise _bad("constraints/" + name, repr(e)) from None
    if typ not in CONSTRAINT_TYPES:
        raise _bad("constraints/" + name, i18n.t("unknown type {type}", type=typ))
    for end in (a, b):
        if end not in ends:
            raise _bad("constraints/" + name, i18n.t("{end} is not a piece or subassembly", end=end))
    return c


def _joint(d: dict) -> ExportJoint:
    name = str(d.get("name", "?"))
    try:
        lim = d.get("limits")
        return ExportJoint(name=name, type=str(d["type"]), a=str(d["a"]), b=str(d["b"]),
                           origin=_tuple(d.get("origin", (0, 0, 0))), axis=_tuple(d.get("axis", (0, 0, 1))),
                           limits=None if lim is None else (float(lim[0]), float(lim[1])),
                           suppressed=bool(d.get("suppressed", False)))
    except (KeyError, ValueError, TypeError, IndexError) as e:
        raise _bad("joints/" + name, repr(e)) from None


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
    try:
        pieces = [_piece(d) for d in raw.get("pieces", [])]
        groups = [ExportGroup(key=str(g["key"]), name=str(g.get("name", g["key"])),
                              flexible=bool(g.get("flexible", False)), grounded=bool(g.get("grounded", False)))
                  for g in raw.get("groups", [])]
        dof = [ExportDof(key=str(d["key"]), translations=[_tuple(t) for t in d.get("translations", [])],
                         rotations=[_tuple(t) for t in d.get("rotations", [])],
                         center=_tuple(d.get("center", (0, 0, 0)))) for d in raw.get("dof", [])]
        name, file = str(asm.get("name", folder.name)), str(asm.get("file", ""))
    except (KeyError, ValueError, TypeError, AttributeError) as e:
        raise _bad("groups/dof/assembly", repr(e)) from None
    ends = {p.key for p in pieces} | {g.key for g in groups}
    constraints = [_constraint(d, ends) for d in raw.get("constraints", [])]
    joints = [_joint(d) for d in raw.get("joints", [])]
    return InventorExport(folder=folder, assembly_name=name, assembly_file=file,
                          inventor_version=str(raw.get("inventor_version", "")), pieces=pieces, groups=groups,
                          constraints=constraints, joints=joints, dof=dof,
                          problems=[str(p) for p in raw.get("problems", [])])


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
