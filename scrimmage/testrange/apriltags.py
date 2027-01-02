"""A range's AprilTag layout (spec D5): WPILib's `AprilTagFieldLayout` JSON, read, checked and drawn.

`[range] apriltags = "2024-crescendo"` names a layout scrimmage ships (BUILTIN_LAYOUTS, copied from WPILib at a pinned
tag: see apriltags/README.md), or a path to a layout JSON file, in either of WPILib's two forms, told apart by their
keys (FORMATS):
- WPILib 2026's AprilTagFieldLayout (`field` = {length, width}, `tags`), in the 2026 corner frame (the origin at the
  blue alliance wall's right corner, x toward red, z up). That is the world's frame (fieldframe.py), so it is used as
  it is.
- WPILib 2027's field (org.wpilib.fields.Field: `field-dimensions` = {length, width}, `field-tags`), in the 2027
  field frame (the origin at the field's center, x toward blue). Its tags are turned into the world's frame
  (fieldframe.point_to_world, quat_to_world: allwpilib fields/README.md's migration rule, run backward).
A file with both sets of keys, or neither, is refused. A tag's outward normal is its pose's +x.

`parse_apriltags` reads and checks it (the file's field must match the range's within FIELD_MATCH; every tag's center
lies in the field or at most OUTSIDE_REACH outside it) and sets each tag's face point (R6): a wall-mounted tag's
center can sit a little inside the solid it hangs on (2024's SPEAKER tags are 3.8 cm inside the wall obstacle), so the
tag is drawn, and seen by a camera, at its center pushed out along its normal past any solid it lies at most
MOUNT_DEPTH inside. A tag deeper in a solid than that is warned about. A box or obstacle is tested as its box; a mesh
element as its convex parts, by their own faces (Hulls).

`add_apriltags` draws each tag as its real tag36h11 pattern for its ID (tag36h11.py): a black square in a white border,
with the pattern's white cells as white boxes 1 mm in front of it (neighboring cells joined into rectangles, about 9 a
tag) and the border 1 mm behind it, its front at the face point. Seen from the front, the pattern's top is the tag's +z
and its right the tag's +y. All are visual-only geoms that touch nothing. An ID outside the family (0 to 586) is drawn
as the plain black square.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .. import i18n
from ..teamfolders import TeamFolderError, expand
from .tag36h11 import pattern

TAG_36H11_SIZE_IN = 6.5  # source: FRC 2024 and later 36h11 tags
FIELD_MATCH = 0.05  # source: spec D5
OUTSIDE_REACH = 0.3  # source: spec D5
MOUNT_DEPTH = 0.10  # choice: R6
FACE_CLEARANCE = 0.001  # m: a face point is this far out of the solid it was pushed out of
ON_FACE = FACE_CLEARANCE / 2  # m: a tag center this near a solid's face, either side, is on it (issue 433)
THICKNESS = 0.002  # m: a drawn tag's thickness (visual only)
BORDER_RATIO = 10 / 8  # source: the tag36h11 family: the 8-cell tag has a 1-cell white margin on each side
CELLS = 8              # source: the tag36h11 family: the black square is 8 x 8 cells
LAYER = 0.001          # m: the white border's front is at the face point, the black square's this far in front of it,
                       # and the pattern's white cells' this far in front of that: apart enough for a picture's depth
                       # test, and the border clear of the solid the tag hangs on (FACE_CLEARANCE out of it)
BLACK = [0.02, 0.02, 0.02, 1.0]     # choice
WHITE = [0.95, 0.95, 0.95, 1.0]     # choice
IN = 0.0254

# source: WPILib 2026 AprilTagFieldLayout JSON and WPILib 2027 org.wpilib.fields.Field JSON (fields-java
# 2027.1-1.0-beta): (frame, field key, tags key)
FORMATS = (("2026", "field", "tags"), ("2027", "field-dimensions", "field-tags"))

_DIR = Path(__file__).with_name("apriltags")
BUILTIN_LAYOUTS: dict[str, Path] = {name: _DIR / f"{name}.json"
                                    for name in ("2024-crescendo", "2026-rebuilt-welded", "2026-rebuilt-andymark")}


def _rotate(q: tuple[float, float, float, float], v: tuple[float, float, float]) -> np.ndarray:
    """The unit quaternion q = (w, x, y, z) turning vector v."""
    w, x, y, z = q
    r = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
                  [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
                  [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])
    return r @ np.asarray(v, float)


@dataclass(frozen=True)
class Tag:
    id: int
    pos: tuple[float, float, float]         # m, the tag's center in the field (WPILib's Pose3d translation)
    quat: tuple[float, float, float, float]  # (w, x, y, z), the Pose3d rotation
    face: tuple[float, float, float]        # m, where the tag is drawn and seen: pos pushed out of its mount (R6)

    @property
    def normal(self) -> np.ndarray:
        """The tag's outward normal: its +x, rotated."""
        return _rotate(self.quat, (1.0, 0.0, 0.0))


@dataclass(frozen=True)
class AprilTagLayout:
    name: str
    tags: tuple[Tag, ...]
    length: float   # m, the layout's field
    width: float
    size: float     # m, the tags' side (the black square)

    @property
    def ids(self) -> list[int]:
        return sorted(t.id for t in self.tags)

    def tag(self, id: int) -> Tag:
        for t in self.tags:
            if t.id == id:
                return t
        raise KeyError(id)


def _number(r, path: Path, who: str, table, key: str) -> float:
    v = table.get(key) if isinstance(table, dict) else None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise r.err(i18n.t("apriltags file {path}: {who} has no number '{key}'", path=path, who=who, key=key))
    return float(v)


def _layout_path(r, ref: str, base_dir: Path) -> Path:
    if ref in BUILTIN_LAYOUTS:
        return BUILTIN_LAYOUTS[ref]
    try:
        path = Path(base_dir) / expand(ref)
    except TeamFolderError as e:
        raise r.err(i18n.t("apriltags '{ref}': {why}", ref=ref, why=e)) from None
    if not path.is_file():
        raise r.err(i18n.t("apriltags '{ref}' is not a layout scrimmage ships ({builtins}) and there is no file {path}",
                           ref=ref, builtins=", ".join(BUILTIN_LAYOUTS), path=path))
    return path


def _format(r, path: Path, raw) -> tuple[str, str, str]:
    """Which of FORMATS the layout file is, from its keys: (frame, field key, tags key)."""
    found = [f for f in FORMATS if isinstance(raw, dict) and (f[1] in raw or f[2] in raw)]
    if len(found) == 1:
        return found[0]
    (_, field_26, tags_26), (_, field_27, tags_27) = FORMATS
    if found:
        raise r.err(i18n.t("apriltags file {path} mixes WPILib 2026's keys ('{field_2026}', '{tags_2026}') with "
                           "WPILib 2027's ('{field_2027}', '{tags_2027}'); keep one layout's keys", path=path,
                           field_2026=field_26, tags_2026=tags_26, field_2027=field_27, tags_2027=tags_27))
    raise r.err(i18n.t("apriltags file {path} is not an AprilTag layout: it has neither WPILib 2026's list "
                       "'{tags_2026}' nor WPILib 2027's list '{tags_2027}'", path=path, tags_2026=tags_26,
                       tags_2027=tags_27))


def _read_tags(r, path: Path) -> tuple[tuple[Tag, ...], float, float, str]:
    """The layout file's tags in the world's frame (face = pos until placed), its field's length and width, and the
    frame the file is written in ("2026" or "2027", FORMATS)."""
    from .. import fieldframe

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as e:
        raise r.err(i18n.t("apriltags file {path} can't be read as JSON: {why}", path=path, why=e)) from None
    frame, field_key, tags_key = _format(r, path, raw)
    if not isinstance(raw.get(tags_key), list):
        raise r.err(i18n.t("apriltags file {path} has no list '{key}'", path=path, key=tags_key))
    field = raw.get(field_key)
    if not isinstance(field, dict):
        raise r.err(i18n.t("apriltags file {path} has no '{key}' with its length and width", path=path,
                           key=field_key))
    length = _number(r, path, i18n.t("the field"), field, "length")
    width = _number(r, path, i18n.t("the field"), field, "width")
    tags, seen = [], set()
    for i, t in enumerate(raw[tags_key]):
        if not isinstance(t, dict) or isinstance(t.get("ID"), bool) or not isinstance(t.get("ID"), int):
            raise r.err(i18n.t("apriltags file {path}: tag number {index} has no whole number '{key}'", path=path,
                               index=i + 1, key="ID"))
        tid = t["ID"]
        who = i18n.t("tag {id}", id=tid)
        pose = t.get("pose")
        if not isinstance(pose, dict):
            raise r.err(i18n.t("apriltags file {path}: {who} has no '{key}'", path=path, who=who, key="pose"))
        rotation = pose.get("rotation")
        tr = pose.get("translation")
        q = rotation.get("quaternion") if isinstance(rotation, dict) else None
        if not isinstance(tr, dict) or not isinstance(q, dict):
            raise r.err(i18n.t("apriltags file {path}: {who} needs a pose with a translation and a rotation "
                               "quaternion", path=path, who=who))
        pos = tuple(_number(r, path, who, tr, k) for k in ("x", "y", "z"))
        quat = tuple(_number(r, path, who, q, k) for k in ("W", "X", "Y", "Z"))
        norm = math.sqrt(sum(c * c for c in quat))
        if norm < 1e-9:
            raise r.err(i18n.t("apriltags file {path}: {who} has a zero rotation quaternion", path=path, who=who))
        if tid in seen:
            raise r.err(i18n.t("apriltags file {path} gives tag {id} twice", path=path, id=tid))
        seen.add(tid)
        quat = tuple(c / norm for c in quat)
        if frame == "2027":     # the file's field center frame, into the world's corner frame
            pos = (*fieldframe.point_to_world(pos[0], pos[1], (length, width)), pos[2])
            quat = fieldframe.quat_to_world(*quat)
        tags.append(Tag(tid, pos, quat, pos))
    return tuple(tags), length, width, frame


def _depth(local_p: np.ndarray, local_n: np.ndarray, half: np.ndarray) -> float:
    """How far along the normal a point inside a box (all in its frame) is from leaving it."""
    best = math.inf
    for p, n, h in zip(local_p, local_n, half):
        if abs(n) > 1e-9:
            best = min(best, (math.copysign(h, n) - p) / n)
    return best


class Hulls:
    """A mesh element's convex parts in the field, for the tag tests: a part's own faces, not its axis-aligned box
    (which, for a turned face, reaches well in front of it). The parts' boxes pick the few near a tag; only those get
    their face planes (a·x <= d, outward), made once."""

    def __init__(self, name: str, parts):
        self.name = name
        self.parts = [(np.asarray(v, float), np.asarray(f, int)) for v, f in parts]
        self.lo = np.array([v.min(axis=0) for v, _ in self.parts]).reshape(-1, 3)
        self.hi = np.array([v.max(axis=0) for v, _ in self.parts]).reshape(-1, 3)
        self._planes: dict[int, tuple[np.ndarray, np.ndarray]] = {}

    def near(self, p: np.ndarray, slack: float = 1e-9) -> np.ndarray:
        """The parts whose boxes hold p (or are within `slack` of it)."""
        return np.flatnonzero(np.all((self.lo - slack <= p) & (p <= self.hi + slack), axis=1))

    def _faces(self, i: int) -> tuple[np.ndarray, np.ndarray]:
        if i not in self._planes:
            v, f = self.parts[i]
            a = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
            length = np.linalg.norm(a, axis=1)
            keep = length > 1e-9 * max(float(np.ptp(v, axis=0).max()), 1e-6) ** 2    # not a sliver
            a = a[keep] / length[keep, None]
            d = np.einsum("ij,ij->i", a, v[f[keep, 0]])
            inward = a @ v.mean(axis=0) > d     # a convex part holds its vertices' mean: turn each plane outward
            a[inward], d[inward] = -a[inward], -d[inward]
            self._planes[i] = (a, d)
        return self._planes[i]

    def depth(self, i: int, p: np.ndarray, n: np.ndarray, slack: float = 1e-9) -> float | None:
        """How far along n the point p is from leaving part i (below 0 when it is outside by at most `slack`), or
        None when p isn't inside it (or within `slack` outside it)."""
        a, d = self._faces(i)
        gap = d - a @ p
        if np.any(gap < -slack):
            return None
        along = a @ n
        out = along > 1e-9
        return float(np.min(gap[out] / along[out])) if out.any() else math.inf


def _face_point(tag: Tag, boxes, hulls=()) -> tuple[float, float, float]:
    """The tag's center pushed out along its normal past each box or mesh part it lies at most MOUNT_DEPTH inside (one
    it lies deeper in is left alone), plus FACE_CLEARANCE each. A center on a face or just outside it (within
    ON_FACE) counts as inside, so a tag whose pose is its solid's face is drawn FACE_CLEARANCE out of it, not in it."""
    n = tag.normal
    p = np.array(tag.pos, float)
    for _ in range(len(boxes) + sum(len(h.parts) for h in hulls) + 1):     # a push can land in the next solid
        moved = False
        for _, c, rot, half in boxes:
            local = rot.T @ (p - c)
            if np.all(np.abs(local) <= half + ON_FACE):
                d = _depth(local, rot.T @ n, half)
                if -ON_FACE <= d <= MOUNT_DEPTH:
                    p = p + (d + FACE_CLEARANCE) * n
                    moved = True
        for h in hulls:
            for i in h.near(p, ON_FACE):
                d = h.depth(i, p, n, ON_FACE)
                if d is not None and -ON_FACE <= d <= MOUNT_DEPTH:
                    p = p + (d + FACE_CLEARANCE) * n
                    moved = True
        if not moved:
            break
    return float(p[0]), float(p[1]), float(p[2])


def _too_deep(tag: Tag, boxes, hulls=()) -> str | None:
    """The name of the first box or mesh element the tag's center lies in deeper (along its normal) than MOUNT_DEPTH,
    else None."""
    n, p = tag.normal, np.array(tag.pos, float)
    for name, c, rot, half in boxes:
        local = rot.T @ (p - c)
        if np.all(np.abs(local) <= half + 1e-9) and _depth(local, rot.T @ n, half) > MOUNT_DEPTH:
            return name
    for h in hulls:
        for i in h.near(p):
            d = h.depth(i, p, n)
            if d is not None and d > MOUNT_DEPTH:
                return h.name
    return None


def parse_apriltags(r, base_dir: Path, field: tuple[float, float], boxes, perimeter=(), hulls=()) -> tuple[
        AprilTagLayout | None, tuple[str, ...]]:
    """The range's AprilTag layout from its `[range]` reader `r` (keys `apriltags`, `apriltag_size_in`), checked
    against the range's `field` (length, width), and the warnings about it. `boxes` are the field's solids as
    (name, center, rotation, half sizes), the perimeter walls among them (their names in `perimeter`), and `hulls` the
    mesh elements' convex parts (Hulls): a tag is pushed out of any of them it lies at most MOUNT_DEPTH inside, and is
    warned about when it lies deeper in any other.
    No layout (None, ()) when the range gives no `apriltags`."""
    from ..checks import worded

    size_in = r.num("apriltag_size_in", TAG_36H11_SIZE_IN, positive=True, nonnegative=True)    # nonnegative: finite
    if not r.has("apriltags"):
        if r.has("apriltag_size_in"):
            return None, (worded(lambda: i18n.t(
                "{where}: {size_key} is set but {layout_key} is not, so no tags are drawn; add {layout_key} or "
                "remove {size_key}", where=r.where, size_key="apriltag_size_in", layout_key="apriltags")),)
        return None, ()
    ref = r.text("apriltags")
    path = _layout_path(r, ref, base_dir)
    tags, length, width, frame = _read_tags(r, path)
    if abs(length - field[0]) > FIELD_MATCH or abs(width - field[1]) > FIELD_MATCH:
        raise r.err(i18n.t("apriltags '{ref}' is for a {length} x {width} m field, but the range's field is "
                           "{field_length} x {field_width} m; use the layout for this field, or give the range the "
                           "layout's field size", ref=ref, length=f"{length:g}", width=f"{width:g}",
                           field_length=f"{field[0]:g}", field_width=f"{field[1]:g}"))
    for t in tags:
        x, y = t.pos[0], t.pos[1]
        if not (-OUTSIDE_REACH <= x <= field[0] + OUTSIDE_REACH and -OUTSIDE_REACH <= y <= field[1] + OUTSIDE_REACH):
            if frame == "2027":     # said as the file says it
                from .. import fieldframe
                x, y = fieldframe.point_to_field(x, y, (length, width))
            raise r.err(i18n.t("apriltags '{ref}': tag {id} at ({x}, {y}) m is outside the {length} x {width} m "
                               "field by more than {reach} m", ref=ref, id=t.id, x=f"{x:.4g}", y=f"{y:.4g}",
                               length=f"{field[0]:g}", width=f"{field[1]:g}", reach=f"{OUTSIDE_REACH:g}"))
    placed, warnings = [], []
    solid = [b for b in boxes if b[0] not in perimeter]
    for t in tags:
        placed.append(Tag(t.id, t.pos, t.quat, _face_point(t, boxes, hulls)))
        deep = _too_deep(t, solid, hulls)
        if deep is not None:
            warnings.append(worded(lambda t=t, deep=deep, ref=ref: i18n.t(
                "apriltags '{ref}': tag {id} is more than {depth} m inside '{solid}', so it is drawn inside it and "
                "no camera can see it. Move the tag, or the solid", ref=ref, id=t.id, depth=f"{MOUNT_DEPTH:g}",
                solid=deep)))
    name = ref if ref in BUILTIN_LAYOUTS else path.stem
    return AprilTagLayout(name, tuple(placed), length, width, size_in * IN), tuple(warnings)


def white_cells(tag_id: int) -> list[tuple[int, int, int, int]]:
    """The tag's white cells inside its black square as rectangles (row, column, rows, columns) on its 8 x 8 grid,
    rows top first: each run of white cells along a row, grown down while the rows below repeat it. [] for an ID
    outside the family."""
    cells = pattern(tag_id)
    if cells is None:
        return []
    used = [[False] * CELLS for _ in range(CELLS)]
    out = []
    for r in range(CELLS):
        for c in range(CELLS):
            if not cells[r][c] or used[r][c]:
                continue
            w = 1
            while c + w < CELLS and cells[r][c + w] and not used[r][c + w]:
                w += 1
            h = 1
            while r + h < CELLS and all(cells[r + h][c + k] and not used[r + h][c + k] for k in range(w)):
                h += 1
            for a in range(h):
                for b in range(w):
                    used[r + a][c + b] = True
            out.append((r, c, h, w))
    return out


def add_apriltags(spec, layout: AprilTagLayout) -> None:
    """Each tag as thin boxes facing along its normal at its face point: `apriltag.<id>`, the black square,
    `apriltag.<id>.border`, the white square behind it, and `apriltag.<id>.cell.<k>`, the pattern's white rectangles
    (white_cells) in front of it. They touch nothing (contype and conaffinity 0, group 1, as zone tape)."""
    import mujoco

    cell = layout.size / CELLS
    for t in layout.tags:
        n = t.normal
        face = np.array(t.face, float)
        for name, side, rgba, out in ((f"apriltag.{t.id}", layout.size, BLACK, LAYER),
                                      (f"apriltag.{t.id}.border", layout.size * BORDER_RATIO, WHITE, 0.0)):
            spec.worldbody.add_geom(name=name, type=mujoco.mjtGeom.mjGEOM_BOX,
                                    pos=list(face + (out - THICKNESS / 2.0) * n), quat=list(t.quat),
                                    size=[THICKNESS / 2.0, side / 2.0, side / 2.0], rgba=rgba,
                                    contype=0, conaffinity=0, group=1)
        for k, (r, c, h, w) in enumerate(white_cells(t.id)):
            # in the tag's frame: +y to the right and +z up, seen from the front (its +x, the normal, toward you)
            local = (2 * LAYER - THICKNESS / 2.0, (c + w / 2.0 - CELLS / 2.0) * cell, (CELLS / 2.0 - r - h / 2.0) * cell)
            spec.worldbody.add_geom(name=f"apriltag.{t.id}.cell.{k}", type=mujoco.mjtGeom.mjGEOM_BOX,
                                    pos=list(face + _rotate(t.quat, local)), quat=list(t.quat),
                                    size=[THICKNESS / 2.0, w * cell / 2.0, h * cell / 2.0], rgba=WHITE,
                                    contype=0, conaffinity=0, group=1)
