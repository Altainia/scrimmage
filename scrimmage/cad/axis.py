"""Fitting an axis from a clicked triangle (numpy only, CAD coordinates in and out).

`round` finds a hinge axis from a hole or round face: grow a region across edges whose normals differ by under 20
degrees (a curved face's facets differ by a few degrees; a cylinder's cap is 90), take the direction every normal is
perpendicular to (the smallest eigenvector of the area-weighted sum of n nT), and put the point on the fitted
circle's center at the region's mid-height. When that region isn't a cylinder, it grows again at 65 degrees, which
takes in a hex or octagon bore's flat walls (60 and 45 degrees apart; 1/2" hex is the usual FRC shaft), and keeps it
only if the walls go all the way round and their corners sit on one circle. `flat` finds a slide direction: grow
coplanar triangles (2 degrees) and return the area-weighted normal and the region's centroid. Meshes have shared
vertex indices, so triangles meet where they share two indices. Bad clicks raise `CadError` in plain words; a NaN axis is never returned.

`piece_axis` is the same round fit for a whole piece (a pin or a shaft picked from the list, as it may be hidden inside
what it holds): every round region is tried, cylinders first and then hex-like bores, and the largest by area wins.
"""

from collections import defaultdict, deque

import numpy as np

from .. import i18n
from . import CadError
from .source import Piece

ROUND_ANGLE_DEG = 20.0
BORE_ANGLE_DEG = 65.0       # the retry for a hex or octagon bore
BORE_GAP_DEG = 90.0         # a bore's walls face every way round: no gap between wall directions wider than this
BORE_SPREAD = 1.25          # and its corners sit on one circle: farthest over nearest, from the fitted center
FLAT_ANGLE_DEG = 2.0
CYLINDER_RATIO = 0.05       # smallest/largest eigenvalue above this is not a cylinder
NOT_ROUND = i18n.N_("that face isn't round; click inside a hole, a hex bore or on a round face, or snap the axis and "
                    "type the pivot point")      # (N_(): raised translated())
NO_ROUND_FACE = i18n.N_("that piece has no round face; pick a pin or a shaft, or snap the axis and type the pivot point")
NOT_A_FACE = i18n.N_("that spot has no surface to measure; click a different part of the piece")


def _edges(p: Piece, valid: np.ndarray) -> dict:
    """Each edge (a frozenset of two vertex indices) -> the valid triangles that have it."""
    edges = defaultdict(list)
    for t, tri in enumerate(p.f):
        if valid[t]:
            for a, b in ((0, 1), (1, 2), (2, 0)):
                edges[frozenset((int(tri[a]), int(tri[b])))].append(t)
    return edges


def _grow(p: Piece, start: int, normals: np.ndarray, valid: np.ndarray, angle_deg: float, edges=None) -> list[int]:
    """Triangles reachable from `start` across shared edges whose normals differ by less than `angle_deg`."""
    if edges is None:
        edges = _edges(p, valid)
    cos_limit = np.cos(np.radians(angle_deg))
    seen = {start}
    queue = deque([start])
    while queue:
        t = queue.popleft()
        tri = p.f[t]
        for a, b in ((0, 1), (1, 2), (2, 0)):
            for u in edges[frozenset((int(tri[a]), int(tri[b])))]:
                if u not in seen and float(normals[t] @ normals[u]) > cos_limit:
                    seen.add(u)
                    queue.append(u)
    return sorted(seen)


def _faces(p: Piece) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """(triangle vertices, unit normals (zero for a degenerate triangle), areas, valid) of every triangle."""
    tv = p.v[p.f]
    cross = np.cross(tv[:, 1] - tv[:, 0], tv[:, 2] - tv[:, 0])
    length = np.linalg.norm(cross, axis=1)
    valid = length > 1e-18
    normals = np.zeros_like(cross)
    normals[valid] = cross[valid] / length[valid, None]
    return tv, normals, length / 2, valid


def fit_axis(p: Piece, triangle: int, kind: str) -> tuple[np.ndarray, np.ndarray]:
    """(point, unit direction) in CAD coordinates for the face under triangle `triangle`; kind "round" or "flat"."""
    if not 0 <= triangle < len(p.f):
        raise CadError(i18n.t("That click is outside the piece: click on the piece itself."))
    tv, normals, area, valid = _faces(p)
    if not valid[triangle]:
        raise CadError(i18n.translated(NOT_A_FACE))

    if kind == "flat":
        region = _grow(p, triangle, normals, valid, FLAT_ANGLE_DEG)
        d = (normals[region] * area[region, None]).sum(axis=0)
        d /= np.linalg.norm(d)
        centroid = (tv[region].mean(axis=1) * area[region, None]).sum(axis=0) / area[region].sum()
        return centroid, d

    fit = _round(p, normals, area, _grow(p, triangle, normals, valid, ROUND_ANGLE_DEG))
    if fit is None:
        fit = _round(p, normals, area, _grow(p, triangle, normals, valid, BORE_ANGLE_DEG), bore=True)
    if fit is None:
        raise CadError(i18n.translated(NOT_ROUND))
    return fit


def piece_axis(p: Piece) -> tuple[np.ndarray, np.ndarray]:
    """(point, unit direction) in CAD coordinates of the whole piece's largest round face (see the module docstring)."""
    _, normals, area, valid = _faces(p)
    edges = _edges(p, valid)
    for angle, bore in ((ROUND_ANGLE_DEG, False), (BORE_ANGLE_DEG, True)):
        seen = np.zeros(len(p.f), bool)
        best, best_area = None, 0.0
        for t in np.flatnonzero(valid):
            if seen[t]:
                continue
            region = _grow(p, int(t), normals, valid, angle, edges)
            seen[region] = True
            fit = _round(p, normals, area, region, bore=bore)
            if fit is not None and area[region].sum() > best_area:
                best, best_area = fit, float(area[region].sum())
        if best is not None:
            return best
    raise CadError(i18n.translated(NO_ROUND_FACE))


def _round(p: Piece, normals: np.ndarray, area: np.ndarray, region: list[int],
           bore: bool = False) -> tuple[np.ndarray, np.ndarray] | None:
    """(point, direction) of the cylinder `region` is part of, or None when it isn't one. With `bore`, the region
    is a hex-like bore only when its walls go all the way round and its corners sit on one circle."""
    n = normals[region]
    w = area[region]
    vals, vecs = np.linalg.eigh((n.T * w) @ n)        # ascending
    if vals[2] <= 0 or vals[0] > CYLINDER_RATIO * vals[2] or vals[1] <= CYLINDER_RATIO * vals[2]:
        # a flat face (one big eigenvalue) and a saddle or sphere (three) are not cylinders either
        return None
    d = vecs[:, 0]
    d = d if d[np.argmax(np.abs(d))] > 0 else -d       # the same click always gives the same sign
    pts = p.v[np.unique(p.f[region])]
    u = np.cross(d, [1.0, 0, 0] if abs(d[0]) < 0.9 else [0, 1.0, 0])
    u /= np.linalg.norm(u)
    v = np.cross(d, u)
    x, y = pts @ u, pts @ v
    sol, *_ = np.linalg.lstsq(np.stack([2 * x, 2 * y, np.ones_like(x)], 1), x * x + y * y, rcond=None)
    if bore:
        turn = np.sort(np.degrees(np.arctan2(n @ v, n @ u)))
        gaps = np.diff(np.concatenate([turn, turn[:1] + 360]))
        r = np.hypot(x - sol[0], y - sol[1])
        if gaps.max() > BORE_GAP_DEG or r.min() <= 0 or r.max() > BORE_SPREAD * r.min():
            return None
    along = pts @ d
    point = sol[0] * u + sol[1] * v + d * (along.min() + along.max()) / 2
    if not (np.all(np.isfinite(point)) and np.all(np.isfinite(d))):
        return None
    return point, d
