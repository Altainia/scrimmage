"""Squishy contacts: the launcher model's ball laws (`launcher/contact.py`) on MuJoCo geometry.

Squishy pieces (balls) never collide through MuJoCo's own contacts (build.py gives them contype and conaffinity 0).
Each step `SquishyContacts.apply` finds where every ball in the bench touches a shape (`mj_geomDistance`, after a
bounding-sphere prefilter) or another ball, and applies the launcher model's forces, as the spike's hybrid did
(within 1% of the launcher model in the grip regime):

- Normal: the power-law Hunt-Crossley squeeze of one contact, `contact_force(x, x_rate)`. On a wheel tread the
  rubber is a spring in series (`wheel_stiffness` under a patch sqrt(D 2x) across, the durometer from the tread
  preset). Ball on ball: two balls in series, each taking half the approach at the same force.
- Friction: regularized Coulomb (`friction_force`) on the slip at the contact point; mu is the shape material's
  `foam_friction` (a tread preset is a material too).
- Rolling: Tabor's loss (`rolling_loss_torque`) against the ball's rolling relative to the surface, regularized by
  tanh(w / ROLL_SPIN_SCALE) so a ball at rest feels none.
- Both regularized laws are taken implicitly (backward Euler, per contact): the slip (or rolling spin) they act on
  is the one at the step's END, as their own force or torque leaves it, `_implicit`. A gripping contact is a very
  stiff damper (its time constant m mu_slip / (mu N) is tens of microseconds for a squeezed ball), which an explicit
  step of 1e-4 s would chatter across; taken implicitly it gives the force that holds the slip near zero, and a
  sliding contact (the slip far beyond FRICTION_SLIP_SPEED) still gets the full mu N. The response used is the
  ball's own (a force at the contact point moves its surface by 1/m + rho^2/I per newton-second, rho = r - x/2),
  plus the other body's when it moves: the other ball, or a shaft or springy bar through its one dof.
- Merging: contacts with one body whose normals are within MERGE_DEG of a deeper one are dropped, so a faceted
  curve, or a ball on the seam between two coplanar plates, is one contact and not several pushing at once.

The contact point is c - (r - x/2) n: the middle of the overlap along the normal n (from the surface to the ball's
center c), which for a ball pressed x into a flat face is the middle of its flattened patch.
"""

import math
from dataclasses import dataclass

import mujoco
import numpy as np

from .. import i18n
from ..launcher import contact as C
from ..launcher.inputs import PRESETS, Wheels
from .build import PIECE_FRICTION, Built
from .spec import Bench, BenchError

MERGE_DEG = 30.0       # the spike's merge angle: contacts with one body closer than this in normal count once
ROLL_SPIN_SCALE = 0.1  # rad/s: rolling loss is regularized by tanh(w / ROLL_SPIN_SCALE), as the spike did
DIST_MAX = 1e-3       # m: mj_geomDistance stops looking past this; only overlaps (< 0) matter
_MERGE_COS = math.cos(math.radians(MERGE_DEG))
_ZERO = (0.0, 0.0, 0.0)

# Per-contact vector math is on 3-tuples (or 3-lists) of Python floats: numpy's per-call overhead on 3-vectors was most
# of a packed bench's run time (tools/squishy_speed.py). tests/test_bench_squishy_oracle.py holds the results to the
# numpy version's (tests/squishy_oracle.py) within float noise.


def _dot(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b) -> tuple:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _sub(a, b) -> tuple:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _norm(a) -> float:
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def _implicit(s: float, a: float, scale: float) -> float:
    """The slip at the end of a step, s' >= 0, for a regularized law F tanh(s' / scale) acting on a slip s >= 0
    with response k over a step dt, a = dt k F: s' + a tanh(s' / scale) = s (backward Euler). The left side is
    increasing and concave in s', so Newton's method from a point below the root climbs to it without passing it;
    both starts are below the root (tanh(y) <= y, and tanh <= 1)."""
    if a <= 0.0 or s <= 0.0:
        return s
    x = max(s - a, s / (1.0 + a / scale))
    for _ in range(50):
        t = math.tanh(x / scale)
        g = x + a * t - s
        step = g / (1.0 + a * (1.0 - t * t) / scale)
        x -= step
        if abs(step) <= 1e-12 * s:
            break
    return min(max(x, 0.0), s)


@dataclass
class Touch:
    """One contact applied this step: piece `piece` against shape `shape`, or against piece `other`."""

    piece: int
    shape: str | None
    other: int | None
    normal: float  # N
    point: np.ndarray


@dataclass(frozen=True)
class _Surface:
    shape: str
    body: int
    moving: bool           # the body has dofs (a shaft or a springy bar): it takes a reaction and can do work
    mu: float              # against foam
    wheels: Wheels | None  # a tread: its rubber is in series with the ball
    surface: bool = False  # its surface may move (a plate's surface_speed, or a belt): read the geom's surfacevel
    belt_dof: int | None = None  # a belt: its shaft's dof, which takes the belt's load
    belt_radius: float = 0.0     # m: that shaft's pulley radius


class SquishyContacts:
    """Contact forces for a bench's squishy pieces.

    Contract with the caller, every step:
      1. zero `d.qfrc_applied` and `d.xfrc_applied`;
      2. write anything else (motor torques on shaft dofs, holding forces) into them, before or after `apply`;
      3. call `apply(d)` once;
      4. `mj_step`.
    `apply` only ever ADDS: the forces and torques on piece bodies into `xfrc_applied`, the reactions on moving
    shape bodies (shafts, springy bars) into `qfrc_applied` through `mj_applyFT` (a shaft's hinge gets the torque
    about its axis, a bar's slide the force along it). Static shapes take nothing. `apply` refreshes the positions
    and velocities it reads (`mj_kinematics`, `mj_comPos`, `mj_comVel`) itself, so it can follow `mj_step` directly.

    `work_on_piece[i]` accumulates, over every `apply`, the work (J) done on pool piece i by moving bodies, a force
    at a moving surface point and a rolling torque against a turning body: f . v_surface + T . w_body, times the
    model's timestep (so `apply` must be called once per step). Other pieces count as moving bodies, and so does a
    moving plate's surface (`surface_speed`, MuJoCo's surfacevel), which carries a ball as it carries a rigid piece. A
    still surface does no work; what the contact itself stores and loses is not in it. Zero it to start a new tally.

    `touches` lists this step's contacts (`Touch`), for per-piece loads and impulses.

    On a robot (testrange/ideas.py) `built` is any object with the compiled World's `model` and a `layout` of the
    same fields, its pieces the range's balls; `frame_body` is the idea's frame body, whose frame `layout.bounds`
    are in; and `ball_pairs=False` leaves ball-on-ball contacts to MuJoCo's own (the range's law). A moving shape's
    body with no dof of its own (the frame, welded to the robot) takes its reaction into the robot through
    `mj_applyFT`, and counts as immovable in the implicit friction step (a robot is heavy next to a ball).
    """

    def __init__(self, built: Built, bench: Bench, *, frame_body: int | None = None, ball_pairs: bool = True):
        piece = bench.piece
        if piece.kind != "squishy" or piece.ball is None:
            raise BenchError(i18n.t("{piece_table} '{name}' is {kind}; squishy contacts are for balls only",
                                    name=piece.name, kind=piece.kind, piece_table="[piece]"))
        self.m, self.lay, self.ball = built.model, built.layout, piece.ball
        m, lay = self.m, self.lay
        self.r = self.ball.diameter / 2
        self.dt = m.opt.timestep
        self.surface = self._surfaces(bench)
        self.geoms = np.array(list(self.surface), dtype=int)
        self.geom_rbound = m.geom_rbound[self.geoms] if len(self.geoms) else np.zeros(0)
        self.shape_names = list(dict.fromkeys(s.shape for s in self.surface.values()))
        self.bodies = np.array(lay.piece_bodies, dtype=int)
        self.piece_geoms = np.array(lay.piece_geoms, dtype=int)
        self.qvel = np.array(lay.piece_qvel, dtype=int)
        self.lo, self.hi = lay.bounds
        self.frame_body, self.ball_pairs = frame_body, ball_pairs
        self.work_on_piece = np.zeros(len(self.bodies))
        # each piece's slip on a wheel at its latest wheel contact, as a fraction of the wheel's surface speed (the launcher
        # model's exit slip: 0 grips, 0.1 and more is grip-limited); NaN until it touches a wheel. Reset it at spawn.
        self.wheel_slip = np.full(len(self.bodies), np.nan)
        self.wheel_slip_t = np.full(len(self.bodies), -np.inf)   # when (d.time) that contact was
        self.touches: list[Touch] = []
        self.mass = float(bench.piece.mass)
        self.inertia = float(np.mean(bench.piece.inertia))  # a ball's three moments are equal
        self._jacp = np.zeros((3, m.nv))
        self._jacr = np.zeros((3, m.nv))
        self._fromto = np.zeros(6)
        self._vel6 = np.zeros(6)
        self._point = np.zeros(3)

    def _surfaces(self, bench: Bench) -> dict[int, _Surface]:
        m, lay = self.m, self.lay
        material = {p.name: p.material for p in bench.plates}
        material |= {b.name: b.material for b in bench.bars}
        material |= {c.name: c.material for c in bench.curves}
        material |= lay.cad_material
        wheel = {w.name: w for w in bench.wheels}
        wheel |= lay.cad_wheels  # a part's wheels: diameter, width and tread as a [[wheel]]'s
        out = {}
        for g, shape in lay.shape_of_geom.items():
            body = int(m.geom_bodyid[g])
            moving = bool(m.body_weldid[body] != 0)
            if shape in wheel:
                w = wheel[shape]
                mu = bench.materials[w.tread].foam_friction
                tread = Wheels(diameter=w.diameter, width=w.width, durometer=PRESETS["wheels"][w.tread]["durometer"],
                               friction=mu)
                out[g] = _Surface(shape, body, moving, mu, tread)
            else:
                belt = lay.belts.get(g)
                out[g] = _Surface(shape, body, moving, bench.materials[material[shape]].foam_friction, None,
                                  bool(m.geom_surfacevel[g, 0]) or belt is not None,
                                  None if belt is None else lay.shaft_dof[belt[0]], 0.0 if belt is None else belt[1])
        return out

    # ------------------------------------------------------------------------------------------- geometry

    def _active(self, d: mujoco.MjData) -> np.ndarray:
        """Indices of the pool pieces inside the bench's bounds (parked and escaped pieces are skipped)."""
        c = d.xpos[self.bodies]
        if self.frame_body is not None:   # into the frame's coordinates: R^T (c - p), row by row
            f = self.frame_body
            c = (c - d.xpos[f]) @ d.xmat[f].reshape(3, 3)
        return np.flatnonzero(np.all((c >= self.lo) & (c <= self.hi), axis=1))

    def _shape_candidates(self, d: mujoco.MjData, active: np.ndarray) -> list[np.ndarray]:
        """Per active piece, the shape geoms whose bounding spheres overlap its own (vectorized prefilter)."""
        if not len(self.geoms):
            return [self.geoms] * len(active)
        c = d.geom_xpos[self.piece_geoms[active]]
        gp = d.geom_xpos[self.geoms]
        dist = np.linalg.norm(c[:, None, :] - gp[None, :, :], axis=2)
        near = dist < self.r + self.geom_rbound[None, :]
        return [self.geoms[row] for row in near]

    def _shape_contacts(self, d: mujoco.MjData, i: int, c, geoms: np.ndarray) -> list[tuple]:
        """Piece i's contacts with shapes after merging: (x, n, geom) each, deepest first per body (n a 3-tuple)."""
        found: dict[int, list] = {}
        pg = int(self.piece_geoms[i])
        fromto = self._fromto
        for g in geoms:
            g = int(g)
            dist = mujoco.mj_geomDistance(self.m, d, pg, g, DIST_MAX, fromto)
            if dist >= 0.0:
                continue
            ax, ay, az = c[0] - fromto[0], c[1] - fromto[1], c[2] - fromto[2]  # deepest point back to the center
            length = math.sqrt(ax * ax + ay * ay + az * az)
            if length < 1e-12:
                continue
            found.setdefault(self.surface[g].body, []).append((-dist, (ax / length, ay / length, az / length), g))
        out = []
        for lst in found.values():
            lst.sort(key=lambda t: -t[0])
            kept: list[tuple] = []
            for x, n, g in lst:
                if all(_dot(n, kn) < _MERGE_COS for _, kn, _ in kept):
                    kept.append((x, n, g))
            out += kept
        return out

    # ----------------------------------------------------------------------------------------------- laws

    def _forces(self, n, p, c, v, w, v_o, w_o, N, mu, roll_delta, other):
        """The force on the ball at p (normal N along n plus friction), its torque about c, and the rolling torque
        alone, each a 3-tuple. v, w: the ball's; v_o: the other surface's velocity at p; w_o: the other body's spin.
        `other` is how the other body responds (see `_response`): None when it is still."""
        pc = _sub(p, c)
        wx = _cross(w, pc)
        rel = (v[0] + wx[0] - v_o[0], v[1] + wx[1] - v_o[1], v[2] + wx[2] - v_o[2])
        rn = _dot(rel, n)
        slip = (-(rel[0] - rn * n[0]), -(rel[1] - rn * n[1]), -(rel[2] - rn * n[2]))  # the other surface vs the ball's
        sm = _norm(slip)
        f = (N * n[0], N * n[1], N * n[2])
        rho2 = _dot(pc, pc)
        if sm > 1e-12:
            u = (slip[0] / sm, slip[1] / sm, slip[2] / sm)
            k = 1.0 / self.mass + rho2 / self.inertia + (0.0 if other is None else self._response(other, u, None))
            sm = _implicit(sm, self.dt * k * mu * N, C.FRICTION_SLIP_SPEED)
            ff = C.friction_force(sm, N, mu)
            f = (f[0] + u[0] * ff, f[1] + u[1] * ff, f[2] + u[2] * ff)
        roll = _ZERO
        w_rel = _sub(w, w_o)
        wn = _dot(w_rel, n)
        w_roll = (w_rel[0] - wn * n[0], w_rel[1] - wn * n[1], w_rel[2] - wn * n[2])
        wr = _norm(w_roll)
        if wr > 1e-9:
            u = (w_roll[0] / wr, w_roll[1] / wr, w_roll[2] / wr)
            M = C.rolling_loss_torque(N, self.ball, roll_delta)
            k = 1.0 / self.inertia + (0.0 if other is None else self._response(other, None, u))
            wr = _implicit(wr, self.dt * k * M, ROLL_SPIN_SCALE)
            tm = M * math.tanh(wr / ROLL_SPIN_SCALE)
            roll = (-u[0] * tm, -u[1] * tm, -u[2] * tm)
        t = _cross(pc, f)
        return f, (t[0] + roll[0], t[1] + roll[1], t[2] + roll[2]), roll

    def _slip(self, n, p, c, v, w, v_o) -> float:
        """The ball's slip on a wheel at p: the tangential speed of the wheel's surface relative to the ball's, as a
        fraction of the wheel surface's own tangential speed (NaN when the wheel barely moves there)."""
        wx = _cross(w, _sub(p, c))
        rel = (v[0] + wx[0] - v_o[0], v[1] + wx[1] - v_o[1], v[2] + wx[2] - v_o[2])
        on = _dot(v_o, n)
        speed = _norm((v_o[0] - on * n[0], v_o[1] - on * n[1], v_o[2] - on * n[2]))
        if speed < 0.1:
            return math.nan
        rn = _dot(rel, n)
        return _norm((rel[0] - rn * n[0], rel[1] - rn * n[1], rel[2] - rn * n[2])) / speed

    def _response(self, other, u_lin, u_rot) -> float:
        """How fast the other body's surface at the contact moves along u_lin (m/s per N s of force on it, opposite
        to the ball's), or its spin along u_rot (rad/s per N m s). `other` is ("ball", rho^2), another ball touched
        rho from its center, or ("body", jacp, jacr, inverse mass) for a shaft or bar's one dof."""
        if other[0] == "ball":
            return (1.0 / self.mass + other[1] / self.inertia) if u_lin is not None else 1.0 / self.inertia
        _, jacp, jacr, inv = other
        j = _dot(jacp, u_lin) if u_lin is not None else _dot(jacr, u_rot)
        return j * j * inv

    def _body_dof(self, d: mujoco.MjData, body: int, p: tuple):
        """("body", jacp, jacr, 1 / M) for a moving shape's body at world point p: the point's motion per unit speed
        of the body's one dof (a shaft's hinge or a bar's slide, each hung from the world) and that dof's inverse
        inertia, armature included. A coupled shaft's partner is not counted (the response is overestimated, which
        is the safe side: the step never reverses the slip)."""
        if not self.m.body_dofnum[body]:
            return None   # welded to the robot's own body: heavy next to a ball (see the class docstring)
        self._point[:] = p
        mujoco.mj_jac(self.m, d, self._jacp, self._jacr, self._point, body)
        dof = int(self.m.body_dofadr[body])
        return ("body", tuple(self._jacp[:, dof].tolist()), tuple(self._jacr[:, dof].tolist()),
                1.0 / float(self.m.dof_M0[dof]))

    def _approach_rate(self, n, p, c, v, w, v_o) -> float:
        wx = _cross(w, _sub(p, c))
        return -((v[0] + wx[0] - v_o[0]) * n[0] + (v[1] + wx[1] - v_o[1]) * n[1] + (v[2] + wx[2] - v_o[2]) * n[2])

    def _body_velocity(self, d: mujoco.MjData, body: int, p: tuple) -> tuple[tuple, tuple]:
        """A body's linear velocity at world point p and its angular velocity, 3-tuples."""
        mujoco.mj_objectVelocity(self.m, d, mujoco.mjtObj.mjOBJ_BODY, body, self._vel6, 0)
        v6 = self._vel6.tolist()
        w = (v6[0], v6[1], v6[2])
        wx = _cross(w, _sub(p, d.xipos[body].tolist()))
        return (v6[3] + wx[0], v6[4] + wx[1], v6[5] + wx[2]), w

    # ---------------------------------------------------------------------------------------------- apply

    def apply(self, d: mujoco.MjData) -> dict[str, float]:
        """Add this step's squishy contact forces (see the class docstring for the contract). Returns the total
        normal force (N) on each shape this step, every shape named, 0.0 when untouched."""
        m, ball, r = self.m, self.ball, self.r
        mujoco.mj_kinematics(m, d)
        mujoco.mj_comPos(m, d)
        mujoco.mj_comVel(m, d)
        loads = dict.fromkeys(self.shape_names, 0.0)
        self.touches = []
        active = self._active(d)
        if not len(active):
            return loads
        c_all = d.geom_xpos[self.piece_geoms[active]].copy()
        qv = self.qvel[active][:, None] + np.arange(6)
        vel = d.qvel[qv]
        R = d.xmat[self.bodies[active]].reshape(-1, 3, 3)
        cl = c_all.tolist()
        vl = vel[:, 0:3].tolist()
        wl = np.einsum("kij,kj->ki", R, vel[:, 3:6]).tolist()  # each ball's spin, from its own frame to the world's
        F = [[0.0, 0.0, 0.0] for _ in active]
        T = [[0.0, 0.0, 0.0] for _ in active]
        dt = self.dt

        for k, (i, geoms) in enumerate(zip(active.tolist(), self._shape_candidates(d, active))):
            c, v, w = cl[k], vl[k], wl[k]
            Fk, Tk = F[k], T[k]
            for x, n, g in self._shape_contacts(d, i, c, geoms):
                s = self.surface[g]
                a = r - x / 2
                p = (c[0] - a * n[0], c[1] - a * n[1], c[2] - a * n[2])
                v_o, w_o = self._body_velocity(d, s.body, p) if s.moving else (_ZERO, _ZERO)
                sv = float(m.geom_surfacevel[g, 0]) if s.surface else 0.0
                if sv:
                    # a moving plate's surface runs along the geom's own x, as MuJoCo moves it for rigid pieces
                    xm = d.geom_xmat[g]
                    v_o = (v_o[0] + sv * xm[0], v_o[1] + sv * xm[3], v_o[2] + sv * xm[6])
                x_rate = self._approach_rate(n, p, c, v, w, v_o)
                k_w = None if s.wheels is None else C.wheel_stiffness(s.wheels, math.sqrt(ball.diameter * 2 * x))
                N = C.contact_force(x, x_rate, ball, k_w)
                if N <= 0.0:
                    continue
                other = self._body_dof(d, s.body, p) if s.moving else None
                f, t, roll = self._forces(n, p, c, v, w, v_o, w_o, N, s.mu, 2 * x, other)
                if s.wheels is not None:
                    self.wheel_slip[i] = self._slip(n, p, c, v, w, v_o)
                    self.wheel_slip_t[i] = d.time
                Fk[0] += f[0]; Fk[1] += f[1]; Fk[2] += f[2]  # noqa: E702
                Tk[0] += t[0]; Tk[1] += t[1]; Tk[2] += t[2]  # noqa: E702
                loads[s.shape] += N
                self.touches.append(Touch(i, s.shape, None, N, np.array(p)))
                if s.moving:
                    mujoco.mj_applyFT(m, d, np.array((-f[0], -f[1], -f[2])), np.array((-roll[0], -roll[1], -roll[2])),
                                      np.array(p), s.body, d.qfrc_applied)
                if s.belt_dof is not None:   # the belt's pull on the ball, back through its pulley to its shaft
                    xm = d.geom_xmat[g]
                    fn = _dot(f, n)   # only the pull along the surface: a push on its end goes through the axle
                    ft = (f[0] - fn * n[0], f[1] - fn * n[1], f[2] - fn * n[2])
                    d.qfrc_applied[s.belt_dof] -= (ft[0] * xm[0] + ft[1] * xm[3] + ft[2] * xm[6]) * s.belt_radius
                if s.moving or sv:   # a moving surface does work on the ball
                    self.work_on_piece[i] += (_dot(f, v_o) + _dot(roll, w_o)) * dt

        if self.ball_pairs:
            self._piece_pairs(active, c_all, cl, vl, wl, F, T)
        body = self.bodies[active]
        Fa = np.array(F)
        d.xfrc_applied[body, 0:3] += Fa
        # xfrc_applied's torque is about the body's center of mass; the forces above are about the ball's center
        d.xfrc_applied[body, 3:6] += np.array(T) + np.cross(c_all - d.xipos[body], Fa)
        return loads

    def _piece_pairs(self, active, c_all, cl, vl, wl, F, T) -> None:
        """Ball on ball: two of the same ball in series, each taking half the approach x at the same force, so the
        law is one rigid-surface contact at x / 2; the rolling loss acts on the balls' relative spin with each
        ball's patch (a squeeze of x across it). The surface at the contact moves with the other ball, so each
        does work on the other."""
        if len(active) < 2:
            return
        ball, r, dt = self.ball, self.r, self.dt
        dist = np.linalg.norm(c_all[:, None, :] - c_all[None, :, :], axis=2)
        for a, b in zip(*np.nonzero(np.triu(dist < 2 * r, k=1))):
            a, b = int(a), int(b)
            dab = float(dist[a, b])
            x = 2 * r - dab
            if dab < 1e-12:
                continue
            ca, cb = cl[a], cl[b]
            n = ((ca[0] - cb[0]) / dab, (ca[1] - cb[1]) / dab, (ca[2] - cb[2]) / dab)  # onto a
            h = r - x / 2
            p = (ca[0] - h * n[0], ca[1] - h * n[1], ca[2] - h * n[2])
            vb, wb = vl[b], wl[b]
            pb = _sub(p, cb)
            wxb = _cross(wb, pb)
            v_b = (vb[0] + wxb[0], vb[1] + wxb[1], vb[2] + wxb[2])
            x_rate = self._approach_rate(n, p, ca, vl[a], wl[a], v_b)
            N = C.contact_force(x / 2, x_rate / 2, ball)
            if N <= 0.0:
                continue
            f, t, roll = self._forces(n, p, ca, vl[a], wl[a], v_b, wb, N, PIECE_FRICTION, x, ("ball", _dot(pb, pb)))
            Fa, Ta, Fb, Tb = F[a], T[a], F[b], T[b]
            Fa[0] += f[0]; Fa[1] += f[1]; Fa[2] += f[2]  # noqa: E702
            Ta[0] += t[0]; Ta[1] += t[1]; Ta[2] += t[2]  # noqa: E702
            Fb[0] -= f[0]; Fb[1] -= f[1]; Fb[2] -= f[2]  # noqa: E702
            tb = _cross(pb, (-f[0], -f[1], -f[2]))
            Tb[0] += tb[0] - roll[0]; Tb[1] += tb[1] - roll[1]; Tb[2] += tb[2] - roll[2]  # noqa: E702
            ia, ib = int(active[a]), int(active[b])
            wa = wl[a]
            wxa = _cross(wa, _sub(p, ca))
            va = vl[a]
            v_a = (va[0] + wxa[0], va[1] + wxa[1], va[2] + wxa[2])
            self.work_on_piece[ia] += (_dot(f, v_b) + _dot(roll, wb)) * dt
            self.work_on_piece[ib] += (-_dot(f, v_a) - _dot(roll, wa)) * dt
            pt = np.array(p)
            self.touches.append(Touch(ia, None, ib, N, pt))
            self.touches.append(Touch(ib, None, ia, N, pt))
