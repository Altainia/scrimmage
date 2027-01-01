"""A soft NOTE in the world (spec D8): a ring of RING_SEGMENTS capsules joined by ball joints, swapped in for a rigid
NOTE near a robot (the soft-note spike's candidate (b)).

The ring:
- segment j is body `<name>.s<j>`, a capsule `<name>.g<j>` along the ring's center line, its frame at the capsule's
  middle with x along the ring's tangent and z along the kind's axis. s0 carries the free joint `<name>.free`; each
  later segment hangs from the one before by a ball joint `<name>.j<j>` at its start, with a bending and twisting
  spring and a damper. The equality `<name>.close` connects the last segment's end to s0's start, and the pair is
  excluded from contact.
- The ring lies in the plane across the kind's axis through the kind's body origin (its center of mass), so a rigid
  slot's pose maps onto it: a ring built at `pos` is the rigid NOTE at `pos`, unturned.
- Its squash across the tube is MuJoCo's soft contact: a negative solref (stiffness k, damping b, per unit of the
  contact's effective mass) with an impedance that ramps up with depth (ring_contact, K6-R1). Its bending is the ball
  joints' springs.

Its numbers follow a rule, not a fit at build time (R10). The spike fitted the ring once, at `stiffness` FIT_STIFFNESS
and restitution 0.3 (FIT_CONTACT_K, FIT_JOINT_K). The world scales from there:
- the contact stiffness and the joint stiffness are in proportion to the kind's `stiffness`. The contact
  stiffness is also scaled by FIT_MASS / the kind's mass: MuJoCo's negative solref is per unit of the contact's
  effective mass, so without it a NOTE twice as heavy would squeeze twice as hard (R10, extended in task 5's review);
- the contact damping is damping_scale(stiffness) x the closed form 2 zeta(e) sqrt(k), zeta(e) = -ln e /
  sqrt(pi^2 + ln^2 e). The scale is a shipped table over stiffness (DAMPING_SCALES), fitted offline once
  (tests/fit_soft_damping.py), never at build time;
- the joint damping gives one segment swinging about its joint a damping ratio of JOINT_ZETA.

MuJoCo's soft contact is not a plain spring: with impedance d a static load sees d / (1 - d) times the stiffness an
impact does, so a shallow contact's d = SOFT_DMIN = 0.2 keeps the squeeze and the drop within 1.25x of each other.
That is also why the closed form alone gives too much damping, and why the scale was measured (R10).
tests/test_range_soft.py checks the rule against both of the spike's fitted foams.

A real foam densifies past about 60 % of its squash, so the contact does too (K6-R1, ring_contact): the impedance
ramps from SOFT_DMIN to dmax over RAMP_WIDTH tube radii of depth, and the solref is scaled by f = dmax / SOFT_DMIN
(f^2 on the spring, f on the damping) so a shallow contact is exactly the one above. At depth the impact spring grows
by up to f^2 and the static one by f^2 (1 - SOFT_DMIN) / (1 - dmax). dmax is capped by stiffness so the stiffest
contact's frequency per unit mass stays at W_RING (and never below SOFT_DMIN). It keeps a roller or a hard hit from
pushing the ring through a thin plate.

A geom with `priority` would set the contact's solref and solimp too, so a priority part would meet the ring with
its own stiff contact. pair_rings gives each robot body with a priority geom explicit pairs with the rings instead,
with the ring's squash and MuJoCo's own friction rule (K6-R2; parts/assemble.py calls it before compiling).

A range with a soft kind builds POOL_SIZE rings per soft kind, `soft.<k>`, parked under the floor with PARKED_BITS
(build.add_range); a parked ring is held in place (ParkedRings) and may sleep.
"""

from __future__ import annotations

import math
import weakref
from dataclasses import dataclass

import mujoco
import numpy as np

from .. import i18n, units
from ..flexcontact import PAIR_SUFFIX
from .build import BALL_BITS, BALL_FRICTION, PARKED_BITS, RIGID_SOLMIX
from .pieces import SOFT_SEGMENTS, PieceKind, piece_color, ring_basis, ring_diameters

RING_SEGMENTS = SOFT_SEGMENTS  # source: soft-note spike, candidate (b)
POOL_SIZE = 2  # choice: spec D8
SOFT_REACH = 0.25  # choice: spec D8
SOFT_LINGER = 0.25  # choice: spec D8
SOFT_DMIN = 0.2  # source: K5 spike (SOFT_SOLIMP's d): a static squeeze within 1.25x of an impact
SOFT_DMAX = 0.95  # source: MuJoCo's default dmax (build.BALL_DMAX)
RAMP_WIDTH = 1.0  # estimate: the ramp's width in tube radii; the foam densifies past about 60 % squeeze
RAMP_MID, RAMP_POWER = 0.9, 6.0  # choice: flat to about half the width, hard by 0.9 of it
W_RING = 700.0  # choice: rad/s, the stiffest contact's frequency per unit mass (stable at 700, not 1000)
FIT_STIFFNESS = 2000.0  # source: soft-note spike, chain soft fit
FIT_CONTACT_K = 11211.4  # source: soft-note spike, chain soft fit
FIT_JOINT_K = 0.10276  # source: soft-note spike, chain soft fit
FIT_MASS = 0.235  # source: soft-note spike: the fit's NOTE mass (the 2024-note preset's)
JOINT_ZETA = 0.3  # source: spike
# The contact damping's scale on the closed form, by stiffness (N/m): what makes a 1 m drop at e = 0.3 come back at
# 0.3, interpolated in log(stiffness) and held at the ends (damping_scale).
DAMPING_SCALES = (  # source: fitted offline by tests/fit_soft_damping.py, 2026-11-12 (K6-R1's ramp); rerun with
    # PYTHONPATH=<repo> .venv/bin/python tests/fit_soft_damping.py
    (1000.0, 0.9173), (2000.0, 0.8722), (6000.0, 0.9112), (20000.0, 1.0750))
CLOSE_SOLREF = (0.004, 1.0)  # source: spike's closing connect
POOL_PREFIX = "soft"  # the pool's rings are soft.0, soft.1, ...
# the guard (K6-R7): a last resort that resets a blown-up ring and says so, never a fix
GUARD_SPEED = 25.0  # choice: m/s; the spike's rollers never passed 7 m/s, a robot drives under 5, a launched
#   NOTE is rigid
GUARD_RESET_SPEED = 7.0  # choice: m/s, the fastest roller surface the spike saw


def damping_ratio_for(e: float) -> float:
    """A damped spring's damping ratio for restitution e (0 < e < 1): -ln e / sqrt(pi^2 + ln^2 e)."""
    le = math.log(e)
    return -le / math.sqrt(math.pi ** 2 + le * le)


def damping_scale(stiffness: float) -> float:
    """DAMPING_SCALES at `stiffness` (N/m): linear in log(stiffness) between its rows, held at its ends."""
    xs = [math.log(s) for s, _ in DAMPING_SCALES]
    return float(np.interp(math.log(stiffness), xs, [v for _, v in DAMPING_SCALES]))


@dataclass(frozen=True)
class RingParams:
    contact_k: float    # the soft contact's stiffness (MuJoCo's negative solref units)
    contact_b: float    # its damping
    joint_k: float      # each ball joint's bending and twisting stiffness, N m/rad
    joint_b: float      # its damping, N m s/rad


@dataclass(frozen=True)
class _Dims:
    big_r: float        # the tube's center-line radius, (diameter + inner_diameter) / 4
    r: float            # the tube's radius, (diameter - inner_diameter) / 4
    half: float         # each capsule's half-length, big_r sin(pi / n)
    m: float            # each segment's mass
    inertia: tuple[float, float, float]     # each segment's, about its own axes (x along the capsule)


def _dims(kind: PieceKind) -> _Dims:
    """The ring's sizes from the kind (pieces.ring_diameters; a soft kind always has a hole, pieces._check_soft)."""
    outer, inner = ring_diameters(kind)
    assert inner is not None, "a soft ring needs a hole"
    big_r, r = (outer + inner) / 4.0, (outer - inner) / 4.0
    n = RING_SEGMENTS
    half = big_r * math.sin(math.pi / n)
    m = kind.mass / n
    length = 2.0 * half
    # a solid capsule's inertia, taken as a cylinder's of its length (the spike's)
    ixx = 0.5 * m * r * r
    iyy = m * (3.0 * r * r + length * length) / 12.0
    return _Dims(big_r, r, half, m, (ixx, iyy, iyy))


def ring_params(kind: PieceKind) -> RingParams:
    """The ring's contact and joint numbers for the kind's `stiffness` and `restitution` (R10)."""
    scale = kind.stiffness / FIT_STIFFNESS
    k = FIT_CONTACT_K * scale * (FIT_MASS / kind.mass)
    kj = FIT_JOINT_K * scale
    d = _dims(kind)
    i_joint = d.inertia[1] + d.m * d.half * d.half      # a segment about its joint: I_seg + m (l/2)^2
    b = damping_scale(kind.stiffness) * 2.0 * damping_ratio_for(kind.restitution) * math.sqrt(k)
    return RingParams(contact_k=k, contact_b=b,
                      joint_k=kj, joint_b=2.0 * JOINT_ZETA * math.sqrt(kj * i_joint))


def ring_contact(kind: PieceKind) -> tuple[list[float], list[float]]:
    """The ring's capsules' (solref, solimp) for the kind (K6-R1; see the module docstring). ring_params stays
    unscaled: the scale f is the geom's alone (K6-R9)."""
    p, r = ring_params(kind), _dims(kind).r
    # never below SOFT_DMIN: a light, stiff kind already past W_RING keeps K5's flat contact rather than a softening one
    dmax = max(SOFT_DMIN, min(SOFT_DMAX, SOFT_DMIN * W_RING / math.sqrt(p.contact_k)))
    f = dmax / SOFT_DMIN
    return ([-p.contact_k * f * f, -p.contact_b * f],
            [SOFT_DMIN, dmax, RAMP_WIDTH * r, RAMP_MID, RAMP_POWER])


def _quat_of(rot: np.ndarray) -> np.ndarray:
    q = np.zeros(4)
    mujoco.mju_mat2Quat(q, np.ascontiguousarray(rot, dtype=float).ravel())
    return q


def _rz(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def add_ring(spec: mujoco.MjSpec, name: str, kind: PieceKind, pos, bits: dict) -> None:
    """A soft ring of kind `kind` into `spec`, its center at `pos`, unturned (see the module docstring); `bits` its
    geoms' contype and conaffinity."""
    n, d, p = RING_SEGMENTS, _dims(kind), ring_params(kind)
    frame = ring_basis(kind.axis)
    dth = 2.0 * math.pi / n
    th = dth / 2.0
    radius_c = d.big_r * math.cos(math.pi / n)      # each capsule's middle lies on the chord
    c0 = frame @ np.array([radius_c * math.cos(th), radius_c * math.sin(th), 0.0])
    rel_pos = [d.half + d.half * math.cos(dth), d.half * math.sin(dth), 0.0]
    rel_quat = list(_quat_of(_rz(dth)))
    # condim 3 (choice): sliding friction only; a capsule segment's own rolling and twisting friction do nothing for
    # the ring (it bends at its joints), and condim 6 cost a pushed ring twice the solver rows. The squeeze, drop and
    # damping fits are the same at either (tests/test_range_soft.py)
    solref, solimp = ring_contact(kind)
    contact = {"condim": 3, "friction": [kind.friction, *BALL_FRICTION[1:]], "solref": solref, "solimp": solimp,
               "solmix": RIGID_SOLMIX}
    rgba = [*piece_color(kind), 1.0]
    parent = spec.worldbody
    for j in range(n):
        if j == 0:
            body = parent.add_body(name=f"{name}.s0", pos=[float(x) for x in np.asarray(pos, dtype=float) + c0],
                                   quat=list(_quat_of(frame @ _rz(th + math.pi / 2.0))))
            body.add_freejoint(name=f"{name}.free")
        else:
            body = parent.add_body(name=f"{name}.s{j}", pos=list(rel_pos), quat=rel_quat)
            body.add_joint(name=f"{name}.j{j}", type=mujoco.mjtJoint.mjJNT_BALL, pos=[-d.half, 0.0, 0.0],
                           stiffness=[p.joint_k, 0.0, 0.0], damping=[p.joint_b, 0.0, 0.0])
        body.mass, body.ipos, body.inertia, body.explicitinertial = d.m, [0.0, 0.0, 0.0], list(d.inertia), True
        body.add_geom(name=f"{name}.g{j}", type=mujoco.mjtGeom.mjGEOM_CAPSULE, size=[d.r, d.half, 0.0],
                      quat=[math.sqrt(0.5), 0.0, math.sqrt(0.5), 0.0], density=0, rgba=rgba, **contact, **bits)
        parent = body
    eq = spec.add_equality(name=f"{name}.close", type=mujoco.mjtEq.mjEQ_CONNECT, objtype=mujoco.mjtObj.mjOBJ_BODY,
                           name1=f"{name}.s{n - 1}", name2=f"{name}.s0")
    eq.data[:3] = [d.half, 0.0, 0.0]
    eq.solref = list(CLOSE_SOLREF)
    spec.add_exclude(bodyname1=f"{name}.s{n - 1}", bodyname2=f"{name}.s0")


# ------------------------------------------------------------------------------------------- priority parts (K6-R2)


def _colliding(body: mujoco.MjsBody) -> list:
    return [g for g in body.geoms if g.contype or g.conaffinity]


def priority_bodies(roots: list[mujoco.MjsBody]) -> list[mujoco.MjsBody]:
    """The bodies in each root's subtree, the root included, with a colliding geom (contype or conaffinity nonzero)
    of priority above 0, each once."""
    out, seen = [], set()
    for root in roots:
        for body in [root, *root.find_all(mujoco.mjtObj.mjOBJ_BODY)]:
            if body.name not in seen and any(g.priority > 0 for g in _colliding(body)):
                seen.add(body.name)
                out.append(body)
    return out


def _mix(geom, cap) -> tuple[list[float], int]:
    """MuJoCo's own rule for a contact's friction and condim: the higher priority's, or the larger of each at equal
    priority."""
    if geom.priority != cap.priority:
        g = geom if geom.priority > cap.priority else cap
        return [float(x) for x in g.friction], int(g.condim)
    return [float(max(a, b)) for a, b in zip(geom.friction, cap.friction)], int(max(geom.condim, cap.condim))


def pair_rings(spec: mujoco.MjSpec, rings: list[str], bodies: list[mujoco.MjsBody]) -> int:
    """K6-R2: each ring meets each of `bodies` (priority_bodies) through explicit pairs, so a priority part meets the
    NOTE with the ring's squash (its capsules' solref and solimp, ring_contact) rather than its own. Each ring segment
    is excluded from each body, dropping MuJoCo's own contact between them, and each colliding geom of the body gets a
    pair with each capsule, with MuJoCo's friction and condim rule (_mix) and the larger margin and gap. An unnamed
    geom is named "<body>#soft-pair-<k>" first. Returns the pairs added."""
    added = 0
    for body in bodies:
        geoms = _colliding(body)
        for k, g in enumerate(geoms):
            if not g.name:
                g.name = f"{body.name}{PAIR_SUFFIX}{k}"
        for ring in rings:
            for j in range(RING_SEGMENTS):
                spec.add_exclude(bodyname1=f"{ring}.s{j}", bodyname2=body.name)
                cap = spec.geom(f"{ring}.g{j}")
                for g in geoms:
                    mu, condim = _mix(g, cap)
                    spec.add_pair(geomname1=cap.name, geomname2=g.name, condim=condim,
                                  friction=[mu[0], mu[0], mu[1], mu[2], mu[2]], solref=list(cap.solref),
                                  solimp=list(cap.solimp), margin=max(g.margin, cap.margin),
                                  gap=max(g.gap, cap.gap))
                    added += 1
    return added


# ------------------------------------------------------------------------------------------- the ring's state

def _mats(q: np.ndarray) -> np.ndarray:
    """(n, 4) quaternions (w x y z) as (n, 3, 3) rotation matrices (MuJoCo's own, one call each: cheaper than numpy
    on a few rows)."""
    out = np.empty((len(q), 9))
    for k in range(len(q)):
        mujoco.mju_quat2Mat(out[k], q[k])
    return out.reshape(-1, 3, 3)


_P1, _P2 = [1, 2, 0], [2, 0, 1]


def _cross(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Row-wise cross products of (n, 3) arrays (np.cross costs several times more on a few rows)."""
    return a[:, _P1] * b[:, _P2] - a[:, _P2] * b[:, _P1]


def _apply(rot: np.ndarray, v: np.ndarray) -> np.ndarray:
    """(n, 3, 3) @ (n, 3), row by row."""
    return (rot @ v[:, :, None])[:, :, 0]


class Ring:
    """One ring's addresses and constants in a compiled model, worked out once (ring_view caches it): its bodies (s0
    first, consecutive), its joints' qpos and dof rows (consecutive: 7 + 4 per ball joint, 6 + 3), each segment's
    fixed transform from the one before, and its rest shape."""

    def __init__(self, model: mujoco.MjModel, ring: str):
        self.name = ring
        b0 = model.body(f"{ring}.s0").id
        self.bodies = b0 + np.arange(RING_SEGMENTS)
        jnt = model.body_jntadr[self.bodies]
        self.free_q, self.free_v = int(model.jnt_qposadr[jnt[0]]), int(model.jnt_dofadr[jnt[0]])
        self.q = slice(self.free_q, self.free_q + 7 + 4 * (RING_SEGMENTS - 1))
        self.v = slice(self.free_v, self.free_v + 6 + 3 * (RING_SEGMENTS - 1))
        self.tree = int(model.body_treeid[b0])
        self.m = model.body_mass[self.bodies].copy()
        self.mass = float(self.m.sum())
        self._ipos = model.body_ipos[self.bodies].copy()
        self._iframe = _mats(model.body_iquat[self.bodies])
        self._idiag = model.body_inertia[self.bodies].copy()
        # a later segment's frame before its joint turns: the previous one's turned by B and moved by p; its joint
        # sits at a in its own frame. Segment k = R_{k-1} (B_k Q_k), at x_{k-1} + R_{k-1} (p_k + B_k a_k - B_k Q_k a_k)
        b = self.bodies[1:]
        self._bmat = _mats(model.body_quat[b])
        self._a = model.jnt_pos[jnt[1:]].copy()
        self._c = model.body_pos[b] + np.einsum("nij,nj->ni", self._bmat, self._a)   # each anchor in the parent
        self._local = np.zeros((RING_SEGMENTS - 1, 4, 4))      # scratch: each later segment's local transform
        self._local[:, 3, 3] = 1.0
        self.qpos0 = model.qpos0[self.q].copy()
        com, _, _, _ = self._segments(self.qpos0, None)
        c = (self.m[:, None] * com).sum(0) / self.mass
        self.rest = com - c                                     # each segment's center about the ring's
        self.p0 = self.qpos0[:3] - c                            # s0's origin about it, and its quaternion
        self.q0 = self.qpos0[3:7].copy()
        # its inertia about its center at rest, in the NOTE's own frame (built unturned: the world's)
        _, rot0, _, _ = self._segments(self.qpos0, None)
        self.rest_inertia = self._angular(rot0, self.rest, None, None)[1]
        self.geoms = model.body_geomadr[self.bodies].copy()     # one capsule per segment

    def _segments(self, qpos: np.ndarray, qvel: np.ndarray | None):
        """From the ring's own qpos (and qvel) rows: each segment's center of mass (n, 3), rotation (n, 3, 3), and
        with qvel its center's velocity and its angular velocity (n, 3), world frame. The ring's own forward
        kinematics: after mj_step MuJoCo's xipos describe the step's start."""
        n = RING_SEGMENTS
        # each segment's pose as a 4x4 transform: s0's from the free joint, each later one the one before's times its
        # own local transform (B_k Q_k, moved so its joint's anchor stays put)
        t = np.zeros((n, 4, 4))
        t[:, 3, 3] = 1.0
        t[0, :3, :3] = _mats(qpos[None, 3:7])[0]
        t[0, :3, 3] = qpos[:3]
        local = self._local
        local[:, :3, :3] = self._bmat @ _mats(qpos[7:].reshape(-1, 4))     # B_k Q_k
        local[:, :3, 3] = self._c - _apply(local[:, :3, :3], self._a)
        for k in range(1, n):
            np.matmul(t[k - 1], local[k - 1], out=t[k])
        rot, x = t[:, :3, :3], t[:, :3, 3]
        com = x + _apply(rot, self._ipos)
        if qvel is None:
            return com, rot, None, None
        # angular velocity: s0's from the free joint (its own frame), each ball joint's in its child's frame
        rel = np.empty((n, 3))
        rel[0] = rot[0] @ qvel[3:6]
        rel[1:] = _apply(rot[1:], qvel[6:].reshape(-1, 3))
        w = np.cumsum(rel, axis=0)
        # each joint's anchor (s0's origin for s0), and its velocity, carried along the chain
        anchor = np.empty((n, 3))
        anchor[0] = x[0]
        anchor[1:] = x[:-1] + _apply(rot[:-1], self._c)
        step = np.zeros((n, 3))
        step[1:] = _cross(w[:-1], anchor[1:] - anchor[:-1])
        va = qvel[:3] + np.cumsum(step, axis=0)
        return com, rot, va + _cross(w, com - anchor), w

    def _state(self, data: mujoco.MjData, spin: bool, segments=None):
        """The ring's center of mass, Kabsch rotation (w x y z) and center's velocity; with `spin` also its angular
        momentum about the center and its inertia there (world frame), else None for both. `segments`: _segments'
        result for the ring now, if it is already worked out."""
        com, rot, v, w = segments if segments is not None else self._segments(data.qpos[self.q], data.qvel[self.v])
        c = self.m @ com / self.mass
        vc = self.m @ v / self.mass
        r = com - c
        u, _, vt = np.linalg.svd(self.rest.T @ r)              # Kabsch: the rotation taking rest onto r
        s = np.diag([1.0, 1.0, float(np.sign(np.linalg.det(vt.T @ u.T)))])
        quat = _quat_of(vt.T @ s @ u.T)
        if not spin:
            return c, quat, vc, None, None
        ang, total = self._angular(rot, r, v - vc, w)
        return c, quat, vc, ang, total

    def _angular(self, rot: np.ndarray, r: np.ndarray, v_rel: np.ndarray | None, w: np.ndarray | None):
        """The angular momentum about the center (None without velocities) and the summed inertia there, both in the
        world frame, of segments turned by `rot` with centers `r` about the ring's."""
        frame = rot @ self._iframe
        inertia = (frame * self._idiag[:, None, :]) @ frame.transpose(0, 2, 1)     # each segment's, world frame
        mr = self.m[:, None] * r
        total = inertia.sum(0) + float((mr * r).sum()) * np.eye(3) - r.T @ mr       # parallel axes, summed
        if v_rel is None:
            return None, total
        return self.m @ _cross(r, v_rel) + _apply(inertia, w).sum(0), total

    def read(self, data: mujoco.MjData, spin: bool = True):
        """read_rigid, for this ring; the spin only when `spin` (None otherwise)."""
        c, quat, vc, ang, total = self._state(data, spin)
        return c, quat, vc, (None if ang is None else np.linalg.solve(total, ang))

    def momentum(self, data: mujoco.MjData):
        """(center of mass, Kabsch rotation, the center's velocity, the angular momentum about the center): what a
        swap back keeps (SoftPool)."""
        c, quat, vc, ang, _ = self._state(data, True)
        return c, quat, vc, ang

    def speeds(self, data: mujoco.MjData) -> np.ndarray:
        """Each segment's center speed (m/s), shape (16,), from the ring's own kinematics. MuJoCo's cvel is taken
        about the tree's center of mass, so its linear part overstates a spinning segment's speed (K6-R8)."""
        _, _, v, _ = self._segments(data.qpos[self.q], data.qvel[self.v])
        return np.sqrt((v * v).sum(1))

    def read_with_speeds(self, data: mujoco.MjData):
        """read(data, spin=False) and speeds(data) from one pass of the ring's kinematics: (center of mass, Kabsch
        rotation, the center's velocity, each segment's center speed). The guard's per-step read (SoftPool.shadow)."""
        seg = self._segments(data.qpos[self.q], data.qvel[self.v])
        c, quat, vc, _, _ = self._state(data, False, seg)
        v = seg[2]
        return c, quat, vc, np.sqrt((v * v).sum(1))

    def finite(self, data: mujoco.MjData) -> bool:
        """Whether every one of the ring's qpos and qvel rows is finite."""
        return bool(np.isfinite(data.qpos[self.q]).all() and np.isfinite(data.qvel[self.v]).all())

    def write(self, data: mujoco.MjData, pos, quat, vel, ang_vel) -> None:
        """write_rigid, for this ring."""
        rq = _mats(np.asarray(quat, dtype=float)[None])[0]
        arm = rq @ self.p0
        q_s0 = np.zeros(4)
        mujoco.mju_mulQuat(q_s0, np.asarray(quat, dtype=float), self.q0)
        qpos, qvel = np.zeros(self.q.stop - self.q.start), np.zeros(self.v.stop - self.v.start)
        qpos[:3] = np.asarray(pos, dtype=float) + arm
        qpos[3:7] = q_s0
        qpos[7::4] = 1.0                                        # the ball joints at rest
        ang_vel = np.asarray(ang_vel, dtype=float)
        qvel[:3] = np.asarray(vel, dtype=float) + np.cross(ang_vel, arm)
        qvel[3:6] = _mats(q_s0[None])[0].T @ ang_vel             # the free joint's spin: s0's own frame
        data.qpos[self.q] = qpos
        data.qvel[self.v] = qvel


_RINGS: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()     # model -> {ring name: Ring}


def ring_view(model: mujoco.MjModel, ring: str) -> Ring:
    """Ring `ring` of `model`, worked out once per model."""
    rings = _RINGS.setdefault(model, {})
    if ring not in rings:
        rings[ring] = Ring(model, ring)
    return rings[ring]


def ring_rest(model: mujoco.MjModel, ring: str) -> np.ndarray:
    """(RING_SEGMENTS, 3): each segment's center of mass in the NOTE's own frame (its origin the ring's center of
    mass). The ring is built unturned, so the NOTE's frame is the world's turned by nothing."""
    return ring_view(model, ring).rest


def write_rigid(model: mujoco.MjModel, data: mujoco.MjData, ring: str, pos, quat, vel, ang_vel) -> None:
    """Put the ring at the rigid NOTE's pose (its center of mass at `pos`, turned by `quat`, w x y z), moving with
    its velocity field (`vel` at the center, spin `ang_vel`, world frame), its ball joints at rest."""
    ring_view(model, ring).write(data, pos, quat, vel, ang_vel)


def read_rigid(model: mujoco.MjModel, data: mujoco.MjData, ring: str, spin: bool = True):
    """The rigid NOTE that best stands for the ring now: (center of mass, the Kabsch rotation of the segments'
    centers against ring_rest (w x y z), its momentum over its mass, and its spin from its angular momentum about
    the center with the segments' summed inertia there). The spin, a 3x3 solve, is worked out only when `spin`
    (it is None otherwise): a per-step shadow needs only the pose and velocity, a swap back the spin too."""
    return ring_view(model, ring).read(data, spin)


class ParkedRings:
    """The pool's free rings held where they were built (PARK_Z, under the field): a parked ring touches nothing, so it
    falls; after each step each awake free one is put back at rest, as a parked ball slot is (Balls.after_step). One
    asleep was put back the step it fell asleep and hasn't moved since. A ring in use (`free` False, SoftPool) is left
    alone."""

    def __init__(self, model: mujoco.MjModel, data: mujoco.MjData, rings: list[str]):
        self.model, self.data = model, data
        self.rings = [ring_view(model, r) for r in rings]
        self.trees = np.array([r.tree for r in self.rings], dtype=int)
        self.free = np.ones(len(self.rings), dtype=bool)

    def hold(self) -> None:
        d = self.data
        for k in np.flatnonzero(self.free & (d.tree_asleep[self.trees] < 0)):
            ring = self.rings[k]
            d.qpos[ring.q] = ring.qpos0
            d.qvel[ring.v] = 0.0

    def bits(self, k: int, bits: dict) -> None:
        """Ring k's collision bits: its capsules' and its bodies' (MuJoCo's broadphase filters bodies by them)."""
        m, ring = self.model, self.rings[k]
        m.geom_contype[ring.geoms] = m.body_contype[ring.bodies] = bits["contype"]
        m.geom_conaffinity[ring.geoms] = m.body_conaffinity[ring.bodies] = bits["conaffinity"]

    def park(self, k: int) -> None:
        """Ring k back where it was built, at rest, touching nothing, and held there again."""
        ring = self.rings[k]
        self.data.qpos[ring.q] = ring.qpos0
        self.data.qvel[ring.v] = 0.0
        self.bits(k, PARKED_BITS)
        self.free[k] = True


# ------------------------------------------------------------------------------------------------ the swap (R11-R13)

OVERLAP_TOL = 0.001  # choice: m a swap back may leave the rigid NOTE inside a field geom (R13's carpet test's 1 mm)


class SoftPool:
    """The swap between a soft kind's rigid NOTEs (Balls' slots) and the pool's rings (spec D8, rulings R11-R13).

    - Which may turn soft (R12): a slot in play (`field`), of a soft kind, and no longer on LAUNCHED_BITS
      (Balls._full_bits_at infinite): a NOTE held in the robot, or one just launched and still clearing it, stays
      rigid. That is a stated deviation from D8's "or when the shooter launches it": a launched NOTE is never soft, so
      it has nothing to turn back from.
    - Turning soft: at the first step its center is within SOFT_REACH of a colliding robot geom's oriented box
      (geom_aabb in the geom's frame, where MuJoCo last placed it), or is predicted to be within it after the next
      step (its distance less its closing speed toward that box times the timestep), while a ring of its kind is free.
      The prediction guards a coarser timestep: a range refuses one above 0.001 s today (build.MAX_TIMESTEP), where a
      NOTE first touches the bumper at a center distance of about 0.18 m, so only one closing faster than about 73 m/s
      could pass SOFT_REACH and that in one step. At 5 ms the robot's geom poses lag by a step, at most 5 mm at 1 m/s,
      well inside that 73 mm window, so no other term is needed.
      The ring takes the stand-in's pose and momentum; its spin is set from the stand-in's angular momentum (the
      ring's inertia is a few percent below the rigid NOTE's, so the angular momentum is kept and the spin rate moves
      by that much).
    - While soft (R11) the slot stays `field` with PARKED_BITS and its geoms invisible (alpha 0, so pictures and
      sensor rays see the ring alone): after every step, before Balls.after_step, it takes its ring's center, rotation
      and velocity (shadow()), so goals, the ledger, the ball log, the ball path's intake and every contact reader
      (the ring's capsules map to the slot in Balls.ball_of_geom) see one piece. It feels no flight force and no
      rolling resistance. The live view draws it parked (drawn_parked()).
    - Turning rigid again (R13): once its center has been more than SOFT_REACH from every robot geom for SOFT_LINGER,
      the stand-in takes the ring's center, rotation, momentum and its spin from the ring's angular momentum; if its
      rigid shape would reach below the carpet there, it is raised to rest on it and its vertical velocity clipped to
      0 or more. If it would then overlap any other colliding geom (a wall, a field element, another piece) by more
      than OVERLAP_TOL (mj_geomDistance), it stays soft until it is clear. A slot that leaves play (picked up, scored,
      out) releases its ring at once. That overlap check sees geoms only, not a CHAIN's flex, so a NOTE swapped back
      while it touches a chain could start inside its links. Accepted for now (final review Minor 5): the chains hang
      0.72 m up or higher, and a swap back happens only SOFT_REACH clear of the robot, so a NOTE pinned against a
      chain by a robot stays soft. The fix, if it is needed, is to pose the chain's probe on its links near the NOTE
      (blocks/clearance.py).
    - A full pool: a NOTE that comes near while every ring of its kind is in use stays rigid, noted once per reset.
    - The guard (K6-R7, K6-P12), a last resort that is visible, never a fix: after its read each step, a ring in use
      and awake with a segment faster than GUARD_SPEED goes back to its rest shape at its read center and rotation,
      moving at its center's velocity capped at GUARD_RESET_SPEED, with no spin; one whose state is not finite goes
      back to its stand-in's last shadow pose, at rest. Either way its dofs' warm start is zeroed and `resets` counts
      it. notes() has one note per NOTE that blew up, with how many times and the first time's when and why. A
      parked or sleeping ring is never read, so it never trips it.
    """

    def __init__(self, model: mujoco.MjModel, data: mujoco.MjData, balls, layout, robot_root: int):
        self.model, self.data, self.balls = model, data, balls
        self.parked = ParkedRings(model, data, layout.soft)
        self.ring_kind = list(layout.soft_kinds)
        self.kinds = balls.kinds
        self.soft_slot = np.isin(balls.kind, list(dict.fromkeys(self.ring_kind)))      # slots of a soft kind
        geom_body = model.geom_bodyid
        robot = model.body_rootid[geom_body] == robot_root
        g = np.flatnonzero(robot & ((model.geom_contype != 0) | (model.geom_conaffinity != 0)))
        self._robot_root = int(robot_root)
        self._robot_geoms = g
        self._aabb_c, self._aabb_h = model.geom_aabb[g, :3].copy(), model.geom_aabb[g, 3:].copy()
        self._rbound = model.geom_rbound[g].copy()
        self._others = np.flatnonzero(~robot)          # what a swap back may overlap (filtered by its bits then)
        self._dt = float(model.opt.timestep)
        # each slot's rigid inertia about its center of mass, in its body frame (body_iquat turns the diagonal)
        self._ipos = model.body_ipos[balls.bodies].copy()
        rot = np.zeros(9)
        self._inertia = np.zeros((balls.n, 3, 3))
        for i, b in enumerate(balls.bodies.tolist()):
            mujoco.mju_quat2Mat(rot, model.body_iquat[b])
            r = rot.reshape(3, 3)
            self._inertia[i] = r @ np.diag(model.body_inertia[b]) @ r.T
        self._names = list(balls._geom_names)       # the contact names before any swap
        self._slot_of = [-1] * len(self.parked.rings)    # ring -> its slot, -1 free
        self.hidden: dict[int, float] = {}          # a soft slot's geom -> its own alpha, while it is hidden
        self._last = [None] * len(self.parked.rings)    # each ring in use: its last shadow (center, quat)
        self._res, self._fromto = np.zeros(6), np.zeros(6)
        self.reset()

    def reset(self) -> None:
        """Every ring parked and free, every slot rigid and drawn, the notes cleared (World.reset, via
        RangeRuntime.reset)."""
        for k, s in enumerate(self._slot_of):
            if s >= 0:
                self._release(k)
            self.parked.park(k)
        self._far: dict[int, float | None] = {}     # slot in use -> when its center went out of reach, None: in it
        self.balls.soft[:] = False
        self.swaps = 0
        self.resets = 0                             # the guard's resets since the last reset()
        self._blowups: list[tuple[str, float, float | None]] = []   # each: (slot's name, t, speed; None: not finite)
        self._full_noted = False
        self._swapped_kinds: list[str] = []

    # ---- reports ----------------------------------------------------------------------------------------------------

    def in_use(self) -> dict[int, str]:
        """Each soft slot and its ring's name."""
        return {s: self.parked.rings[k].name for k, s in enumerate(self._slot_of) if s >= 0}

    def drawn_parked(self) -> set[int]:
        """The bodies the live view and replays draw at PARK_Z: each soft slot's stand-in, while its ring is in use."""
        return {int(self.balls.bodies[s]) for s in self._slot_of if s >= 0}

    def notes(self, lang: str | None = None) -> list[str]:
        """The full pool's note (once per reset), for each kind that turned soft its uncalibrated numbers, and one
        note for each NOTE the guard reset (K6-R7): how many times, and the first time's when and why (its speed in
        the Units setting, or a state that was not finite)."""
        out = []
        if self._full_noted:
            out.append(i18n.tn("a NOTE came near the robot while the soft pool's {count} NOTE was in use; it stayed "
                               "rigid", "a NOTE came near the robot while all {count} soft NOTEs were in use; it "
                               "stayed rigid", POOL_SIZE, lang=lang))
        for name in self._swapped_kinds:
            kind = self.kinds[name]
            out.append(i18n.t("soft NOTE: its stiffness ({stiffness} N/m) and restitution ({restitution}) are "
                              "UNCALIBRATED estimates; measure them (docs/guide/measuring.md)", lang=lang,
                              stiffness=f"{kind.stiffness:g}", restitution=f"{kind.restitution:g}"))
        first: dict[str, tuple[float, float | None]] = {}
        times: dict[str, int] = {}
        for name, t, speed in self._blowups:        # one note per NOTE, in the order they first blew up
            first.setdefault(name, (t, speed))
            times[name] = times.get(name, 0) + 1
        for name, (t, speed) in first.items():
            n = times[name]
            if speed is None:
                out.append(i18n.tn("soft NOTE {name} blew up at {t} s (its state was not finite); it was reset to "
                                   "its rest shape, so results near then aren't trustworthy",
                                   "soft NOTE {name} blew up {count} times (first at {t} s, its state was not "
                                   "finite); each time it was reset to its rest shape, so results near then aren't "
                                   "trustworthy", n, lang=lang, name=name, t=f"{t:.2f}"))
            else:
                out.append(i18n.tn("soft NOTE {name} blew up at {t} s (a segment at {speed}); it was reset to its "
                                   "rest shape, so results near then aren't trustworthy",
                                   "soft NOTE {name} blew up {count} times (first at {t} s, a segment at {speed}); "
                                   "each time it was reset to its rest shape, so results near then aren't "
                                   "trustworthy", n, lang=lang, name=name, t=f"{t:.2f}",
                                   speed=units.fmt(speed, "speed")))
        return out

    # ---- every step -------------------------------------------------------------------------------------------------

    def shadow(self) -> None:
        """Each soft slot takes its ring's center, rotation and velocity (read_rigid, no spin: the stand-in touches
        nothing, so its spin is left at zero). A ring asleep hasn't moved: its stand-in is put back where it was, at
        rest, without reading the ring again. Each ring read is checked by the guard first (the class docstring)."""
        b, d = self.balls, self.data
        asleep = d.tree_asleep
        for k, s in enumerate(self._slot_of):
            if s < 0:
                continue
            ring = self.parked.rings[k]
            if asleep[ring.tree] >= 0 and self._last[k] is not None:
                pos, quat = self._last[k]
                b._qpos[s, :3], b._qpos[s, 3:] = pos, quat
                b._qvel[s] = 0.0
                continue
            if not ring.finite(d):
                self._guard_reset(k, s, None)
            c, quat, vc, speeds = ring.read_with_speeds(d)
            fastest = float(speeds.max())
            if fastest > GUARD_SPEED:
                cap = float(np.linalg.norm(vc))
                vc = vc * (GUARD_RESET_SPEED / cap) if cap > GUARD_RESET_SPEED else vc
                self._guard_reset(k, s, fastest, (c, quat, vc))
            pos = c - _mat(quat) @ self._ipos[s]
            b._qpos[s, :3] = pos
            b._qpos[s, 3:] = quat
            b._qvel[s, :3] = vc
            b._qvel[s, 3:] = 0.0
            self._last[k] = (pos, quat)

    def _guard_reset(self, k: int, s: int, speed: float | None, state=None) -> None:
        """Ring k (slot s's) back to its rest shape, at rest at its stand-in's last shadow pose (`state` None: its own
        state is not finite), or at `state`'s (center, rotation, velocity) with no spin; its dofs' warm start zeroed,
        counted and noted (K6-P12)."""
        ring, d, b = self.parked.rings[k], self.data, self.balls
        if state is None:
            pos, quat = self._last[k] if self._last[k] is not None else (b._qpos[s, :3].copy(), b._qpos[s, 3:].copy())
            c, vc = np.asarray(pos) + _mat(quat) @ self._ipos[s], np.zeros(3)
        else:
            c, quat, vc = state
        # unchecked for overlap (K6-P12): a ring reset while squashed may blow up and be reset again a few times
        ring.write(d, c, quat, vc, np.zeros(3))
        d.qacc_warmstart[ring.v] = 0.0
        self.resets += 1
        self._blowups.append((b.piece_name(s), float(d.time), speed))

    def update(self) -> None:
        """After the step's ledger work: release the rings of slots out of play, swap back the rings out of reach for
        SOFT_LINGER (and clear of the field), swap in the eligible slots within SOFT_REACH, or predicted within it
        after the next step, while a ring of their kind is free."""
        b = self.balls
        for k, s in enumerate(self._slot_of):
            if s >= 0 and not b.field[s]:
                self._release(k)
        used = [s for s in self._slot_of if s >= 0]
        eligible = np.flatnonzero(b.field & self.soft_slot & ~b.soft & np.isinf(b._full_bits_at))
        if used:
            now = float(self.data.time)
            for s, dd in zip(used, self.distances(np.array(used, dtype=int)).tolist()):
                if dd <= SOFT_REACH:
                    self._far[s] = None
                    continue
                since = self._far[s]
                if since is None:
                    self._far[s] = since = now
                if now - since >= SOFT_LINGER - 0.5 * self._dt:
                    self._swap_back(self._slot_of.index(s))
        if not len(eligible):
            return
        dist, closing = self.distances(eligible, closing=True)
        pred = dist - np.maximum(closing, 0.0) * self._dt
        near = [(p, int(s)) for s, p in zip(eligible.tolist(), pred.tolist()) if p <= SOFT_REACH]
        for _, s in sorted(near):
            kind = str(b.kind[s])
            free = [k for k, f in enumerate(self.parked.free) if f and self.ring_kind[k] == kind]
            if free:
                self._swap_in(s, free[0])
            else:
                self._full_noted = True

    def distances(self, slots: np.ndarray, closing: bool = False):
        """(k,): each slot's center's distance to the nearest colliding robot geom's oriented box (geom_aabb in the
        geom's frame, as MuJoCo last placed it); inf for one beyond the robot's bounding box by more than SOFT_REACH
        (not worked out). With `closing`, also (k,) each one's closing speed toward that box's nearest point (the
        robot's point moving with its geom, from MuJoCo's velocities at the step's start; 0 where the distance is
        inf), and the bounding-box filter is widened by what the NOTE and the robot can move in a step."""
        d, m, g = self.data, self.model, self._robot_geoms
        out = np.full(len(slots), np.inf)
        speed = np.zeros(len(slots))
        if not len(slots) or not len(g):
            return (out, speed) if closing else out
        c = self.balls._qpos[slots, :3]
        xpos = d.geom_xpos[g]
        lo, hi = (xpos - self._rbound[:, None]).min(0), (xpos + self._rbound[:, None]).max(0)
        gap = np.maximum(np.maximum(lo - c, c - hi), 0.0)
        reach = np.full(len(slots), SOFT_REACH)
        if closing:
            res = self._res
            mujoco.mj_objectVelocity(m, d, mujoco.mjtObj.mjOBJ_BODY, self._robot_root, res, 0)
            v_robot = float(np.linalg.norm(res[3:])) + float(np.linalg.norm(res[:3])) * 0.5 * float(
                np.linalg.norm(hi - lo))
            v_note = np.sqrt((self.balls._qvel[slots, :3] ** 2).sum(1))
            reach = reach + (v_note + v_robot) * self._dt
        near = np.flatnonzero(np.sqrt((gap * gap).sum(1)) <= reach)
        if not len(near):
            return (out, speed) if closing else out
        mats = d.geom_xmat[g].reshape(-1, 3, 3)
        rel = c[near][:, None, :] - xpos[None]                                   # (k, G, 3)
        local = np.einsum("kgi,gij->kgj", rel, mats) - self._aabb_c
        o = np.maximum(np.abs(local) - self._aabb_h, 0.0)
        each = np.sqrt((o * o).sum(2))
        out[near] = each.min(1)
        if not closing:
            return out
        res = self._res
        for row, k in enumerate(near.tolist()):
            gi = int(each[row].argmin())
            o_vec = np.sign(local[row, gi]) * o[row, gi]                # center less the box's nearest point, local
            length = float(np.linalg.norm(o_vec))
            if length == 0.0:                       # inside the box: distance 0, it swaps anyway
                continue
            rot, geom = mats[gi], int(g[gi])
            n = rot @ o_vec / length
            p = c[k] - rot @ o_vec                  # the box's nearest point, in the world
            mujoco.mj_objectVelocity(m, d, mujoco.mjtObj.mjOBJ_GEOM, geom, res, 0)
            v_p = res[3:] + np.cross(res[:3], p - xpos[gi])
            speed[k] = -float((self.balls._qvel[slots[k], :3] - v_p) @ n)
        return out, speed

    # ---- the swaps --------------------------------------------------------------------------------------------------

    def _map(self, k: int, s: int) -> None:
        """Ring k's capsules stand for slot s in every contact reader (Balls.ball_of_geom, its first-hit names)."""
        b, ring = self.balls, self.parked.rings[k]
        b._geom_ball[ring.geoms] = s
        name = self._names[int(b.geoms[s])]
        for g in ring.geoms.tolist():
            b._geom_names[g] = name

    def _unmap(self, k: int) -> None:
        b, ring = self.balls, self.parked.rings[k]
        b._geom_ball[ring.geoms] = -1
        for g in ring.geoms.tolist():
            b._geom_names[g] = self._names[g]

    def _swap_in(self, s: int, k: int) -> None:
        """Slot s's NOTE into ring k: its pose and momentum, its angular momentum kept; its own geoms hidden."""
        b, d, ring, m = self.balls, self.data, self.parked.rings[k], self.model
        quat = b._qpos[s, 3:].copy()
        r = _mat(quat)
        arm = r @ self._ipos[s]
        w = r @ b._qvel[s, 3:]                                  # the free joint's spin is in the body's frame
        c, vc = b._qpos[s, :3] + arm, b._qvel[s, :3] + np.cross(w, arm)
        momentum = r @ self._inertia[s] @ r.T @ w
        spin = np.linalg.solve(r @ ring.rest_inertia @ r.T, momentum)
        ring.write(d, c, quat, vc, spin)
        self.parked.free[k] = False
        self.parked.bits(k, BALL_BITS)
        b._bits(s, PARKED_BITS)
        geoms = b._slot_geoms[s]
        self.hidden.update(zip(geoms.tolist(), m.geom_rgba[geoms, 3].tolist()))
        m.geom_rgba[geoms, 3] = 0.0             # invisible: not drawn, and mj_ray passes it by
        b._xfrc[s] = 0.0
        b.soft[s] = True
        self._slot_of[k] = s
        self._last[k] = None
        self._far[s] = None
        self._map(k, s)
        self.swaps += 1
        kind = str(b.kind[s])
        if kind not in self._swapped_kinds:
            self._swapped_kinds.append(kind)

    def _swap_back(self, k: int) -> None:
        """Ring k's NOTE rigid again (R13): its center, rotation, momentum and angular momentum, set on the carpet;
        not while it would overlap another geom (it stays soft and is tried again next step)."""
        b, d, ring = self.balls, self.data, self.parked.rings[k]
        s = self._slot_of[k]
        c, quat, vc, momentum = ring.momentum(d)
        r = _mat(quat)
        w = np.linalg.solve(r @ self._inertia[s] @ r.T, momentum)
        kind = self.kinds[str(b.kind[s])]
        low = float(c[2]) - kind.lowest(quat)                   # its rigid shape's lowest point
        vc = vc.copy()
        if low < 0.0:
            c = c + np.array([0.0, 0.0, -low])
            vc[2] = max(float(vc[2]), 0.0)
        arm = r @ self._ipos[s]
        if not self._clear(s, k, c - arm, r):
            return
        b._qpos[s, :3] = c - arm
        b._qpos[s, 3:] = quat
        b._qvel[s, :3] = vc - np.cross(w, arm)
        b._qvel[s, 3:] = r.T @ w
        b._bits(s, BALL_BITS)
        self._release(k)

    def overlap(self, s: int, k: int, pos, rot: np.ndarray) -> float:
        """The deepest overlap (m, 0 for none) of slot s's rigid geoms, its body at `pos` turned by `rot`, with any
        other colliding geom near it (not the robot's, not ring k's): mj_geomDistance on their poses now."""
        m, d, b = self.model, self.data, self.balls
        geoms = b._slot_geoms[s]
        others = self._others
        others = others[((m.geom_contype[others] != 0) | (m.geom_conaffinity[others] != 0))
                        & (m.geom_bodyid[others] != b.bodies[s])]
        others = others[~np.isin(others, self.parked.rings[k].geoms)]
        reach = float(b.radius[s])
        far = np.linalg.norm(d.geom_xpos[others] - np.asarray(pos), axis=1) - m.geom_rbound[others] > reach
        others = others[~far | (m.geom_rbound[others] == 0.0)]      # rbound 0: a plane, unbounded
        if not len(others):
            return 0.0
        saved = d.geom_xpos[geoms].copy(), d.geom_xmat[geoms].copy()
        q = np.zeros(9)
        for g in geoms.tolist():                # the stand-in's geoms at the trial pose
            mujoco.mju_quat2Mat(q, m.geom_quat[g])
            d.geom_xpos[g] = np.asarray(pos) + rot @ m.geom_pos[g]
            d.geom_xmat[g] = (rot @ q.reshape(3, 3)).ravel()
        deepest = 0.0
        for g in geoms.tolist():
            for o in others.tolist():
                deepest = min(deepest, mujoco.mj_geomDistance(m, d, g, o, OVERLAP_TOL, self._fromto))
        d.geom_xpos[geoms], d.geom_xmat[geoms] = saved
        return -deepest

    def _clear(self, s: int, k: int, pos, rot: np.ndarray) -> bool:
        return self.overlap(s, k, pos, rot) <= OVERLAP_TOL

    def _release(self, k: int) -> None:
        """Ring k parked and free; its slot rigid and drawn again (whatever took it out of play has parked it)."""
        s = self._slot_of[k]
        m = self.model
        geoms = self.balls._slot_geoms[s]
        m.geom_rgba[geoms, 3] = [self.hidden.pop(g) for g in geoms.tolist()]
        self._unmap(k)
        self.parked.park(k)
        self.balls.soft[s] = False
        self._far.pop(s, None)
        self._slot_of[k] = -1
        self._last[k] = None


def _mat(quat) -> np.ndarray:
    r = np.zeros(9)
    mujoco.mju_quat2Mat(r, np.asarray(quat, dtype=float))
    return r.reshape(3, 3)
