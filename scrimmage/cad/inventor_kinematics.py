"""How an Inventor assembly moves, from its assembly constraints (numpy only, no Inventor needed).

Every rigid unit (a part, or a whole non-flexible subassembly) has a twist `(v, w)`: `w` its angular velocity and `v`
the velocity of the body point at the assembly origin, so a point `x` of it moves at `v + w x x`. Each constraint
gives linear rows on the two ends' twists `[twist_a; twist_b]` (always on their difference). The grounded units get
rows forcing their twist to zero. The null space of all the rows, taken together over the whole assembly, is every
way the assembly can move; units whose twists agree in every mode never move relative to each other.

Rows per constraint (on the relative twist; "translation n at p" is `n . (v + w x p) = 0`):

    mate/flush plane-plane        3   translation along the normal, two rotations perpendicular to it
    mate/flush axis-axis          4   two translations and two rotations perpendicular to the axis
    insert axis-axis              5   all but the rotation about the axis
    mate point-plane              1   translation along the normal at the point
    mate point-point              3   three translations at the point
    mate point-axis               2   two translations perpendicular to the axis, at the point
    mate plane-axis               2   (the axis lies in the plane) translation along the normal, rotation about
                                      normal x axis; the rotation about the axis itself keeps it in the plane
    angle                         1   rotation about the common normal of the two directions (2, both rotations
                                      perpendicular to them, when the directions are parallel)
    tangent plane-cylinder/sphere 1   translation along the plane's normal at the axis or center
    tangent cylinder-cylinder     1   translation along the line between the axes
    rotate_rotate/rotate_translate 0  motion couplings, not positions
    other, `unknown` geometry     -   no rows; the constraint is reported in `skipped`

"Axis" is a line, a cylinder, a cone or a circle (its normal through its center). A sphere mates as its center.
"""

from dataclasses import dataclass, field

import numpy as np

from . import CadError
from .inventor_export import GROUND, ExportConstraint, InventorExport, read_mesh

SVD_TOL = 1e-9          # null space: singular values below this times the largest
RIGID_TOL = 1e-7        # two units are rigid together when their twists differ by less than this in every mode
SYM_MOMENTS = 0.02      # two principal moments within 2%
SYM_ANGLE = np.radians(2.0)
SYM_OFFSET = 0.5e-3     # m
STACK_GAP = 1e-3        # m: coaxial spinning units this close along the axis turn as one stack
COUPLINGS = ("rotate_rotate", "rotate_translate")
AXES = ("line", "cylinder", "cone", "circle")


@dataclass
class Motion:
    rigid: list[set[str]]               # sets of units that never move relative to each other
    modes: np.ndarray                   # (6 N, m): null-space basis, unit i's twist in rows 6 i .. 6 i + 5
    skipped: list[str]                  # constraint names that gave no rows (other type, unknown geometry)
    keys: list[str] = field(default_factory=list)   # unit order of `modes`
    fixed: list[str] = field(default_factory=list)  # units held still
    ground: str | None = None           # set when nothing was grounded: the unit chosen to hold still
    # drop_self_spin: units of each rigid set whose symmetric unit kept its spin about its own axis because the spin
    # is its only freedom and nothing coaxial moves (rule c): hardware to fold into a neighbor, or a hinge
    lone_spinners: list[str] = field(default_factory=list)


# --- rows -------------------------------------------------------------------------------------------------------

def _unit(v) -> np.ndarray:
    v = np.asarray(v, dtype=np.float64)
    n = np.linalg.norm(v)
    return v / n if n > 1e-12 else v


def _perp(n: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    a = np.array([1.0, 0, 0]) if abs(n[0]) < 0.9 else np.array([0, 1.0, 0])
    u = _unit(np.cross(n, a))
    return u, np.cross(n, u)


def _trans(n, p) -> np.ndarray:
    return np.r_[n, np.cross(p, n)]


def _rot(k) -> np.ndarray:
    return np.r_[np.zeros(3), k]


def _geom(g: dict):
    """(kind, point, direction) with kind plane/axis/point/sphere, or None when it can't give rows."""
    kind = g.get("kind")
    try:
        p = np.asarray(g["point"], dtype=np.float64)
        if kind == "plane":
            return "plane", p, _unit(g["normal"])
        if kind in AXES:
            return ("cylinder" if kind == "cylinder" else "axis"), p, _unit(g["normal" if kind == "circle"
                                                                              else "direction"])
        if kind == "point":
            return "point", p, None
        if kind == "sphere":
            return "sphere", p, None
    except (KeyError, TypeError, ValueError):
        return None
    return None


def _relative_rows(c: ExportConstraint) -> np.ndarray | None:
    """Rows (k, 6) on twist_a - twist_b; None when the constraint can't be turned into rows."""
    if c.type in COUPLINGS:
        return np.zeros((0, 6))
    if c.type == "other":
        return None
    ga, gb = _geom(c.geom_a), _geom(c.geom_b)
    if ga is None or gb is None:
        return None
    (ka, pa, da), (kb, pb, db) = ga, gb
    axis = {"axis", "cylinder"}
    point = {"point", "sphere"}
    if c.type == "insert":
        if ka in axis and kb in axis:
            u1, u2 = _perp(da)
            return np.array([_trans(u1, pa), _trans(u2, pa), _rot(u1), _rot(u2), _trans(da, pa)])
        return None
    if c.type in ("mate", "flush"):
        if ka == kb == "plane":
            u1, u2 = _perp(da)
            return np.array([_trans(da, pa), _rot(u1), _rot(u2)])
        if ka in axis and kb in axis:
            u1, u2 = _perp(da)
            return np.array([_trans(u1, pa), _trans(u2, pa), _rot(u1), _rot(u2)])
        if ka in point and kb in point:
            return np.array([_trans(e, pa) for e in np.eye(3)])
        if {ka, kb} & point and ({ka, kb} - point) <= {"plane"}:
            n, p = (db, pa) if ka in point else (da, pb)
            return np.array([_trans(n, p)])
        if {ka, kb} & point and ({ka, kb} - point) <= axis:
            d, p = (db, pa) if ka in point else (da, pb)
            u1, u2 = _perp(d)
            return np.array([_trans(u1, p), _trans(u2, p)])
        if {ka, kb} <= {"plane"} | axis:
            n, (p, d) = (da, (pb, db)) if ka == "plane" else (db, (pa, da))
            if abs(float(n @ d)) > np.sin(np.radians(5)):
                return None             # the axis must lie in the plane's family
            return np.array([_trans(n, p), _rot(_unit(np.cross(n, d)))])
        return None
    if c.type == "angle":
        if da is None or db is None:
            return None
        k = np.cross(da, db)
        if np.linalg.norm(k) > 1e-6:
            return np.array([_rot(_unit(k))])
        u1, u2 = _perp(da)
        return np.array([_rot(u1), _rot(u2)])
    if c.type == "tangent":
        if "plane" in (ka, kb) and ({ka, kb} - {"plane"}) <= {"cylinder", "sphere"} and ka != kb:
            n, p = (da, pb) if ka == "plane" else (db, pa)
            return np.array([_trans(n, p)])
        if ka in {"cylinder", "sphere"} and kb in {"cylinder", "sphere"}:
            n = pb - pa
            for d in (da, db):
                if d is not None:
                    n = n - (n @ d) * d
            if np.linalg.norm(n) < 1e-9:
                return None
            return np.array([_trans(_unit(n), pa)])
        return None
    return None


def constraint_rows(c: ExportConstraint, unit_a: str, unit_b: str) -> np.ndarray:
    """The constraint's rows (k, 12) on `[twist_a; twist_b]`. None of them when both ends are in one unit, or
    when the constraint is suppressed, a motion coupling, of type `other` or on `unknown` geometry."""
    r = None if c.suppressed or unit_a == unit_b else _relative_rows(c)
    if r is None or not len(r):
        return np.zeros((0, 12))
    return np.hstack([r, -r])


# --- units and the whole assembly --------------------------------------------------------------------------------

def units(exp: InventorExport) -> dict[str, list[str]]:
    """Unit key -> piece keys. A non-flexible subassembly is one unit (its outermost one, keyed by its group key); a
    flexible one contributes its children; a piece outside any rigid subassembly is its own unit."""
    flexible = {g.key: g.flexible for g in exp.groups}
    out: dict[str, list[str]] = {}
    for p in exp.pieces:
        if p.suppressed:
            continue
        key = next((g for g in p.group if flexible.get(g) is False), p.key)
        out.setdefault(key, []).append(p.key)
    return out


@dataclass
class _Assembly:
    keys: list[str]
    rows: np.ndarray                     # (r, 6 N), ground rows included
    fixed: list[str]
    ground: str | None
    skipped: list[str]
    neighbors: dict[str, set[str]]
    coupled: set[str]                    # units in a motion coupling


def _end_units(exp: InventorExport, units_: dict[str, list[str]]) -> dict[str, str]:
    """Piece key or group key -> unit key (GROUND -> GROUND). A group key names the unit of its grounded piece,
    else of its first piece: a subassembly's own work features move with that."""
    of_piece = {pk: u for u, pks in units_.items() for pk in pks}
    grounded = {p.key for p in exp.pieces if p.grounded}
    out = dict(of_piece)
    out[GROUND] = GROUND
    for g in exp.groups:
        inside = [p.key for p in exp.pieces if g.key in p.group and p.key in of_piece]
        if inside:
            pick = next((k for k in inside if k in grounded), inside[0])
            out[g.key] = of_piece[pick]
    return out


def _assemble(exp: InventorExport, units_: dict[str, list[str]]) -> _Assembly:
    keys = list(units_)
    index = {k: i for i, k in enumerate(keys)}
    end = _end_units(exp, units_)
    rows, skipped = [], []
    ends: dict[str, int] = {k: 0 for k in keys}
    neighbors: dict[str, set[str]] = {k: set() for k in keys}
    touches_ground = False
    coupled: set[str] = set()
    for c in exp.constraints:
        if c.suppressed:
            continue
        ua, ub = end.get(c.a), end.get(c.b)
        if ua is None or ub is None or ua == ub:
            continue                     # a suppressed piece, or both ends in one unit
        r = _relative_rows(c)
        if r is None:
            skipped.append(c.name)
            continue
        for u in (ua, ub):
            if u != GROUND:
                ends[u] += 1
        if c.type in COUPLINGS:
            coupled |= {ua, ub}
        if ua != GROUND and ub != GROUND:
            neighbors[ua].add(ub)
            neighbors[ub].add(ua)
        if not len(r):
            continue
        block = np.zeros((len(r), 6 * len(keys)))
        if ua != GROUND:
            block[:, 6 * index[ua]:6 * index[ua] + 6] += r
        if ub != GROUND:
            block[:, 6 * index[ub]:6 * index[ub] + 6] -= r
        touches_ground |= GROUND in (ua, ub)
        rows.append(block)
    fixed = list(dict.fromkeys(end[p.key] for p in exp.pieces if p.grounded and p.key in end))
    fixed += [end[g.key] for g in exp.groups if g.grounded and g.key in end and end[g.key] not in fixed]
    ground = None
    if not fixed and not touches_ground and keys:
        ground = max(keys, key=lambda k: ends[k])       # first of the most constrained
        fixed = [ground]
    for u in fixed:
        block = np.zeros((6, 6 * len(keys)))
        block[:, 6 * index[u]:6 * index[u] + 6] = np.eye(6)
        rows.append(block)
    a = np.vstack(rows) if rows else np.zeros((0, 6 * len(keys)))
    return _Assembly(keys, a, fixed, ground, skipped, neighbors, coupled)


def _null(a: np.ndarray, n: int) -> np.ndarray:
    if not len(a):
        return np.eye(n)
    _, s, vt = np.linalg.svd(a, full_matrices=True)
    rank = int(np.sum(s > SVD_TOL * s[0])) if len(s) and s[0] > 0 else 0
    return vt[rank:].T


def _modes(asm: _Assembly) -> np.ndarray:
    """The null space of all rows. Units are split into the groups that rows connect (a floating unit is a group of
    its own, with all six freedoms) and each group is solved alone: the same null space, much smaller SVDs."""
    n = len(asm.keys)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    touched = np.zeros(n, dtype=bool)
    for row in asm.rows:
        us = np.unique(np.nonzero(row)[0] // 6)
        touched[us] = True
        for u in us[1:]:
            parent[find(u)] = find(us[0])
    comps: dict[int, list[int]] = {}
    for i in range(n):
        comps.setdefault(find(i), []).append(i)
    cols = []
    for members in comps.values():
        idx = np.concatenate([np.arange(6 * i, 6 * i + 6) for i in members])
        if not touched[members].any():
            sub_null = np.eye(len(idx))
        else:
            sub = asm.rows[:, idx]
            sub = sub[np.abs(sub).max(axis=1) > 0]
            sub_null = _null(sub, len(idx))
        if sub_null.shape[1]:
            full = np.zeros((6 * n, sub_null.shape[1]))
            full[idx] = sub_null
            cols.append(full)
    return np.hstack(cols) if cols else np.zeros((6 * n, 0))


def _twists(modes: np.ndarray) -> np.ndarray:
    return modes.reshape(modes.shape[0] // 6, 6, modes.shape[1])      # (N, 6, m)


def _rigid_sets(keys: list[str], modes: np.ndarray) -> list[set[str]]:
    t = _twists(modes)
    sets: list[tuple[int, set[str]]] = []
    for i, k in enumerate(keys):
        for rep, s in sets:
            if not t.shape[2] or np.linalg.norm(t[i] - t[rep], axis=0).max() < RIGID_TOL:
                s.add(k)
                break
        else:
            sets.append((i, {k}))
    return [s for _, s in sets]


def solve(exp: InventorExport, units: dict[str, list[str]]) -> Motion:
    asm = _assemble(exp, units)
    modes = _modes(asm)
    return Motion(rigid=_rigid_sets(asm.keys, modes), modes=modes, skipped=asm.skipped, keys=asm.keys,
                  fixed=asm.fixed, ground=asm.ground)


# --- symmetric parts spinning on their own axis ------------------------------------------------------------------

def _mass_props(exp: InventorExport, pieces: list[str]):
    """(mass, com, 3x3 inertia tensor about the com) of the pieces together."""
    ps = [p for p in exp.pieces if p.key in set(pieces)]
    m = sum(p.mass for p in ps)
    if m <= 0:
        return 0.0, np.zeros(3), np.zeros((3, 3))
    com = sum(p.mass * np.asarray(p.com) for p in ps) / m
    tensor = np.zeros((3, 3))
    for p in ps:
        xx, yy, zz, xy, xz, yz = p.inertia
        d = np.asarray(p.com) - com
        tensor += np.array([[xx, xy, xz], [xy, yy, yz], [xz, yz, zz]]) + p.mass * (d @ d * np.eye(3) - np.outer(d, d))
    return m, com, tensor


def _spin(exp: InventorExport, pieces: list[str], rows_u: np.ndarray) -> tuple[np.ndarray, int] | None:
    """(the unit's own twist (6,) spinning about its symmetry axis, how many freedoms it has alone) when its
    constraints let it spin that way alone. Symmetric: two principal moments within 2%, the free axis along the odd
    principal axis (within 2 degrees) and through the COM (within 0.5 mm)."""
    m, com, tensor = _mass_props(exp, pieces)
    if m <= 0 or not len(rows_u):
        return None
    vals, vecs = np.linalg.eigh(tensor)
    if vals[-1] <= 0:
        return None
    near = lambda a, b: abs(a - b) <= SYM_MOMENTS * max(abs(a), abs(b))  # noqa: E731
    if near(vals[0], vals[1]) and not near(vals[1], vals[2]):
        odd = vecs[:, 2]
    elif near(vals[1], vals[2]) and not near(vals[0], vals[1]):
        odd = vecs[:, 0]
    else:
        return None                      # no axis of symmetry (or all three alike: no single one)
    free = _null(rows_u, 6)
    if not free.shape[1]:
        return None
    t = np.r_[np.cross(com, odd), odd]
    t /= np.linalg.norm(t)
    proj = free @ (free.T @ t)
    if np.linalg.norm(proj) < 0.99:
        return None
    v, w = proj[:3], proj[3:]
    ww = w @ w
    if ww < 1e-12:
        return None
    d = w / np.sqrt(ww)
    p = np.cross(w, v) / ww
    if abs(d @ odd) < np.cos(SYM_ANGLE) or abs(w @ v) / ww > SYM_OFFSET \
            or np.linalg.norm(np.cross(com - p, d)) > SYM_OFFSET:
        return None
    return proj / np.linalg.norm(proj), free.shape[1]


def _axis(e: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    w, v = e[3:], e[:3]
    ww = w @ w
    return w / np.sqrt(ww), np.cross(w, v) / ww


def _coaxial(a1: tuple[np.ndarray, np.ndarray], a2: tuple[np.ndarray, np.ndarray]) -> bool:
    (d1, p1), (d2, p2) = a1, a2
    if abs(d1 @ d2) < np.cos(SYM_ANGLE):
        return False
    r = p2 - p1
    return r @ r - (r @ d1) ** 2 <= SYM_OFFSET ** 2


def _extent(exp: InventorExport, pieces: list[str], e: np.ndarray, meshes: dict) -> tuple[float, float] | None:
    """Where the unit's meshes reach along its spin axis; None when a mesh can't be read. `meshes` caches the
    vertices by mesh file."""
    d, p = _axis(e)
    lo, hi = np.inf, -np.inf
    for piece in exp.pieces:
        if piece.key not in pieces:
            continue
        if piece.mesh not in meshes:
            try:
                meshes[piece.mesh] = read_mesh(exp, piece)[0]
            except CadError:
                meshes[piece.mesh] = None
        v = meshes[piece.mesh]
        if v is None:
            return None
        s = (v @ piece.transform[:3, :3].T + piece.transform[:3, 3] - p) @ d
        lo, hi = min(lo, s.min()), max(hi, s.max())
    return (lo, hi) if lo <= hi else None


def _touch(a: tuple[float, float] | None, b: tuple[float, float] | None) -> bool:
    return a is None or b is None or (a[0] <= b[1] + STACK_GAP and b[0] <= a[1] + STACK_GAP)


def drop_self_spin(exp: InventorExport, units: dict[str, list[str]], motion: Motion) -> Motion:
    """Clocks the spin of units that turn about their own axis of symmetry (unclocked spacers, pulleys, fasteners),
    then solves again. A spinning unit is
      (a) clocked to a moving set that it moves with apart from its spin and that itself turns about the same axis
          (a spacer on a turning shaft turns with the shaft), one it is constrained to first; else
      (b) clocked to the spinning units on the same axis whose meshes touch along it (a shaft, an unclocked wheel and
          its spacers in bearings): the stack turns as one, keeping one rotation; else
      (c) left spinning when the spin is its only freedom: the spin is never clocked to the still set, and the stack's
          units are listed in `lone_spinners`. A unit with other freedoms too (a pin that also slides) has its spin
          clocked to a set it moves with, a unit it is constrained to, or the ground.
    Units with no constraints, and units in a Rotate-Rotate or Rotate-Translate constraint (their turning matters),
    keep every freedom."""
    asm = _assemble(exp, units)
    keys = asm.keys
    fixed = set(asm.fixed)
    spins: dict[int, tuple[np.ndarray, int]] = {}
    for i, k in enumerate(keys):
        if k in fixed or k in asm.coupled:
            continue
        rows_u = asm.rows[:, 6 * i:6 * i + 6]
        rows_u = rows_u[np.abs(rows_u).max(axis=1) > 0]
        found = _spin(exp, units[k], rows_u)
        if found is not None:
            spins[i] = found
    if not spins:
        return motion
    t = _twists(motion.modes)
    m = t.shape[2]
    index = {k: i for i, k in enumerate(keys)}
    core = [k for i, k in enumerate(keys) if i not in spins]
    sets = [(index[min(s, key=index.__getitem__)], s) for s in _rigid_sets(core, t[[index[k] for k in core]]
                                                                             .reshape(-1, m))]

    def still(rep):
        return not m or np.linalg.norm(t[rep], axis=0).max() < RIGID_TOL

    def moves_with(i, rep, e):
        d = t[i] - t[rep]
        return not m or np.linalg.norm(d - np.outer(e, e @ d), axis=0).max() < RIGID_TOL

    def turns_about(rep, e):
        u, s, _ = np.linalg.svd(t[rep], full_matrices=False)
        b = u[:, s > RIGID_TOL]
        return np.linalg.norm(e - b @ (b.T @ e)) < 1e-6

    extra, clocked = [], set()

    def clock(i, ref, axis):
        row = np.zeros(6 * len(keys))
        row[6 * i + 3:6 * i + 6] = axis
        if ref is not None and keys[ref] not in fixed:
            row[6 * ref + 3:6 * ref + 6] -= axis
        extra.append(row)
        clocked.add(i)

    for i, (e, _) in spins.items():                                          # (a)
        near = asm.neighbors[keys[i]]
        fits = [(not (s & near), rep) for rep, s in sets
                if not still(rep) and moves_with(i, rep, e) and turns_about(rep, e)]
        if fits:
            clock(i, min(fits)[1], _axis(e)[0])
    rest = [i for i in spins if i not in clocked]                            # (b)
    meshes: dict = {}
    reach = {i: _extent(exp, units[keys[i]], spins[i][0], meshes) for i in rest}
    axes = {i: _axis(spins[i][0]) for i in rest}
    parent = {i: i for i in rest}

    def find(i):
        while parent[i] != i:
            i = parent[i]
        return i
    for x, i in enumerate(rest):
        for j in rest[x + 1:]:
            if _coaxial(axes[i], axes[j]) and _touch(reach[i], reach[j]):
                parent[find(j)] = find(i)
    stacks: dict[int, list[int]] = {}
    for i in rest:
        stacks.setdefault(find(i), []).append(i)
    lone = []
    for members in stacks.values():
        head = max(members, key=lambda j: _mass_props(exp, units[keys[j]])[0])
        for j in members:
            if j != head:
                clock(j, head, _axis(spins[head][0])[0])
        e, alone = spins[head]
        if alone == 1:                                                       # (c)
            lone.append(head)
            continue
        near = asm.neighbors[keys[head]]
        fits = [(still(rep), not (s & near), rep) for rep, s in sets if moves_with(head, rep, e)]
        if fits:
            ref = min(fits)[2]
        else:
            others = sorted((index[k] for k in near), key=lambda j: (j in spins, still(j), j))
            ref = others[0] if others else None
        clock(head, ref, _axis(e)[0])
    if extra:
        asm.rows = np.vstack([asm.rows, np.array(extra)])
    modes = _modes(asm)
    rigid = _rigid_sets(keys, modes)
    spinning = [s for s in rigid if any(keys[i] in s for i in lone)]
    return Motion(rigid=rigid, modes=modes, skipped=motion.skipped, keys=keys, fixed=motion.fixed,
                  ground=motion.ground, lone_spinners=[k for k in keys if any(k in s for s in spinning)])


# --- relative motion between two rigid sets ----------------------------------------------------------------------

def relative(motion: Motion, set_a: set[str], set_b: set[str]) -> list[tuple[str, np.ndarray, np.ndarray | None]]:
    """How set_b moves relative to set_a, one entry per independent freedom: `("rotation", axis, point)`,
    `("screw", axis, point)` (a rotation with a translation along its axis tied to it) or
    `("translation", direction, None)`. Axes and directions are unit vectors; a point is the axis' point closest to
    the assembly origin."""
    index = {k: i for i, k in enumerate(motion.keys)}
    t = _twists(motion.modes)
    if not t.shape[2]:
        return []
    a = index[min(set_a, key=index.__getitem__)]
    b = index[min(set_b, key=index.__getitem__)]
    u, s, _ = np.linalg.svd(t[b] - t[a], full_matrices=False)
    basis = u[:, s > RIGID_TOL]
    if not basis.shape[1]:
        return []
    _, sw, vwt = np.linalg.svd(basis[3:], full_matrices=True)
    rank = int(np.sum(sw > RIGID_TOL))
    rot, trans = basis @ vwt[:rank].T, basis @ vwt[rank:].T
    dirs = [_unit(c[:3]) for c in trans.T]
    out = []
    for c in rot.T:
        v, w = c[:3].copy(), c[3:]
        for d in dirs:
            v -= (v @ d) * d
        ww = w @ w
        axis = w / np.sqrt(ww)
        point = np.cross(w, v) / ww
        pitch = (w @ v) / ww
        out.append(("rotation" if abs(pitch) < 1e-6 else "screw", axis, point))
    out += [("translation", d, None) for d in dirs]
    return out
