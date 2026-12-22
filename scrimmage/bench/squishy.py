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

A step with BATCH_MIN contacts or more runs the same laws on all of them as numpy arrays at once (`_apply_batch`,
`_forces_batch`, `_implicit_batch`); a step with fewer runs them one by one (`_apply_scalar`). Both give the frozen
reference's results (tests/test_bench_squishy_oracle.py, tests/test_bench_squishy_batch.py).

The contact point is c - (r - x/2) n: the middle of the overlap along the normal n (from the surface to the ball's
center c), which for a ball pressed x into a flat face is the middle of its flattened patch.
"""

import math
import os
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
BOX_SLACK = 1e-5      # m: the box prefilter keeps a ball this much farther from a box than its radius
_MERGE_COS = math.cos(math.radians(MERGE_DEG))
_ZERO = (0.0, 0.0, 0.0)

# Per-contact vector math is on 3-tuples (or 3-lists) of Python floats: numpy's per-call overhead on 3-vectors was most
# of a packed bench's run time (tools/squishy_speed.py). tests/test_bench_squishy_oracle.py holds the results to the
# numpy version's (tests/squishy_oracle.py) within float noise.
#
# A step with BATCH_MIN contacts or more (shape contacts after merging, plus ball pairs closer than a diameter) runs
# them as one numpy batch instead (`_forces_batch`): numpy's overhead is then paid once per step, not per contact.
# The crossover, timed per step on states from the runs (tools/squishy_speed.py's files, 1 ms): on the packed lane
# (plates only) the batch is ahead from 6-8 contacts (110 vs 107 us at 6, 131 vs 114 at 8, 267 vs 164 at 24); on
# hooded_fuel (wheels on shafts, whose MuJoCo calls stay per contact) it is still 30 us behind at 4, the most that
# bench reaches. Whole runs moved less than their noise for BATCH_MIN 6 to 12.
# SCRIMMAGE_SQUISHY_BATCH_MIN, read at import, overrides it (0 batches every step; a huge value, 1e9 say, never does).


def _batch_min(value: str | None, default: int = 8) -> int:
    """BATCH_MIN from SCRIMMAGE_SQUISHY_BATCH_MIN's value: a count (1e9 is read as 1000000000), or the default if unset."""
    if value is None or not value.strip():
        return default
    try:
        n = float(value)
    except ValueError:
        n = math.nan
    if not (n >= 0 and math.isfinite(n)):
        raise ValueError(i18n.t("{variable} must be a contact count of 0 or more (like 8, or 1e9 to never batch), "
                                "not {value}", variable="SCRIMMAGE_SQUISHY_BATCH_MIN", value=repr(value)))
    return int(n)


BATCH_MIN = _batch_min(os.environ.get("SCRIMMAGE_SQUISHY_BATCH_MIN"))
_ROT1, _ROT2 = np.array([1, 2, 0]), np.array([2, 0, 1])
# 0-d constants for the batched path: numpy takes a 0-d array operand far faster than a Python float (same value)
_Z0, _ONE, _TWO, _TOL, _SPIN_MIN = np.array(0.0), np.array(1.0), np.array(2.0), np.array(1e-12), np.array(1e-9)


def _cross_rows(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Row-wise cross product of two (k, 3) arrays, the same arithmetic as `_cross` (np.cross costs far more)."""
    return a.take(_ROT1, axis=1) * b.take(_ROT2, axis=1) - a.take(_ROT2, axis=1) * b.take(_ROT1, axis=1)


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


def _implicit_batch(s: np.ndarray, a: np.ndarray, scale) -> np.ndarray:
    """`_implicit` on arrays, lane by lane: each lane runs the scalar's Newton steps from the scalar's start and
    stops (keeps its x) at the step that meets the scalar's own test, |step| <= 1e-12 s, or after 50. `scale` is a
    float or an array of one per lane. A lane with a <= 0 or s <= 0 is returned as s."""
    s = np.asarray(s, dtype=float)
    out = s.copy()
    a = np.asarray(a, dtype=float)
    ok = (a > _Z0) & (s > _Z0)
    if ok.all():
        live, ss, aa, sc = slice(None), s, a, scale if isinstance(scale, np.ndarray) else np.array(float(scale))
    else:
        live = np.flatnonzero(ok)
        if not len(live):
            return out
        ss, aa = s[live], a[live]
        sc = scale[live] if isinstance(scale, np.ndarray) else np.array(float(scale))
    x = np.maximum(ss - aa, ss / (_ONE + aa / sc))
    tol = _TOL * ss
    done = None
    for _ in range(50):
        t = np.tanh(x / sc)
        step = (x + aa * t - ss) / (_ONE + aa * (_ONE - t * t) / sc)
        stop = np.abs(step) <= tol
        if done is None:
            x = x - step
            done = stop
        else:
            x = np.where(done, x, x - step)
            done |= stop
        if done.all():
            break
    out[live] = np.minimum(np.maximum(x, _Z0), ss)
    return out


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
        # per geom, for the batched path: a shape's mu against foam, and whether it needs the per-contact work (a
        # moving body, a moving surface or a wheel tread)
        self._geom_mu = np.zeros(m.ngeom)
        self._geom_plain = np.zeros(m.ngeom, dtype=bool)
        for g, sf in self.surface.items():
            self._geom_mu[g] = sf.mu
            self._geom_plain[g] = not (sf.moving or sf.surface or sf.wheels is not None)
        self.n_contacts = 0   # the latest step's contact count, as weighed against BATCH_MIN
        self._upper: dict[int, np.ndarray] = {}   # per active count, the pairs a < b
        self._shape_of = {g: sf.shape for g, sf in self.surface.items()}
        self._any_special = not bool(self._geom_plain[self.geoms].all()) if len(self.geoms) else False
        self._half_cache: dict[tuple[int, int], tuple[np.ndarray, np.ndarray]] = {}
        self._scale_cache: dict[int, np.ndarray] = {}
        self._six = np.arange(6)
        b = self.ball   # the law's constants as 0-d arrays, for the batched path (see _Z0)
        self._k = {"r": np.array(self.r), "2r": np.array(2 * self.r), "inv_m": np.array(1.0 / self.mass),
                   "I": np.array(self.inertia), "inv_I": np.array(1.0 / self.inertia), "dt": np.array(self.dt),
                   "D": np.array(b.diameter), "roll": np.array(3.0 / 16.0 * (1.0 - b.restitution ** 2)),
                   "K": np.array(b.stiffness_n), "q": np.array(0.25 * b.diameter),
                   "exp": np.array(b.stiffness_exponent),
                   "damp": np.array(C._damping(b.restitution)), "half": np.array(0.5)}
        self._setup_near()

    def _setup_near(self) -> None:
        """The prefilter's constants (`_near`), from the model, the shape geoms, the piece geoms and r."""
        m, pg = self.m, self.piece_geoms
        # a piece's reach: its bounding sphere (on a robot the range's balls need not be the idea's ball's size)
        self._reach = max([self.r] + [float(v) for v in m.geom_rbound[pg]])
        # the box shapes (a ball only: the box test is a sphere's)
        spheres = bool(len(pg)) and bool(np.all(m.geom_type[pg] == mujoco.mjtGeom.mjGEOM_SPHERE))
        self._box_cols = (np.flatnonzero(m.geom_type[self.geoms] == mujoco.mjtGeom.mjGEOM_BOX) if spheres and
                          len(self.geoms) else np.zeros(0, dtype=int))
        self._box_half = m.geom_size[self.geoms[self._box_cols]] if len(self._box_cols) else np.zeros((0, 3))
        self._box_reach2 = (self._reach + BOX_SLACK) ** 2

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
        return np.flatnonzero(((c >= self.lo) & (c <= self.hi)).all(axis=1))

    def _shape_contacts(self, d: mujoco.MjData, active: np.ndarray, cl: list) -> list[tuple]:
        """The active pieces' contacts with shapes after merging, piece by piece (c its center in cl): (k, x, n, geom)
        each, k the piece's place in `active`, deepest first per body (n a 3-tuple). Only the pairs the prefilter
        (`_near`) passes are measured (mj_geomDistance)."""
        out: list[tuple] = []
        if not len(self.geoms):
            return out
        ki, gi = np.nonzero(self._near(d, active))
        m, fromto = self.m, self._fromto
        pg = self.piece_geoms[active].tolist()
        prev, run = -1, 0   # the piece of the latest contact, and how many in a row are its
        for k, g in zip(ki.tolist(), self.geoms[gi].tolist()):
            dist = mujoco.mj_geomDistance(m, d, pg[k], g, DIST_MAX, fromto)
            if dist >= 0.0:
                continue
            c = cl[k]
            ax, ay, az = c[0] - fromto[0], c[1] - fromto[1], c[2] - fromto[2]  # deepest point back to the center
            length = math.sqrt(ax * ax + ay * ay + az * az)
            if length < 1e-12:
                continue
            if k != prev:
                if run > 1:
                    self._merge(out, run)
                prev, run = k, 0
            out.append((k, -dist, (ax / length, ay / length, az / length), g))
            run += 1
        if run > 1:
            self._merge(out, run)
        return out

    def _merge(self, out: list[tuple], run: int) -> None:
        """Merge the last `run` contacts of `out` (one piece's): per body, deepest first, a contact whose normal is
        within MERGE_DEG of a deeper one's dropped."""
        found: dict[int, list] = {}
        surface = self.surface
        for t in out[-run:]:
            found.setdefault(surface[t[3]].body, []).append(t)
        if len(found) == run:
            return   # one contact per body: nothing to sort or merge
        del out[-run:]
        for per_body in found.values():
            per_body.sort(key=lambda t: -t[1])
            kept: list[tuple] = []
            for t in per_body:
                if all(_dot(t[2], kt[2]) < _MERGE_COS for kt in kept):
                    kept.append(t)
            out += kept

    def _near(self, d: mujoco.MjData, active: np.ndarray) -> np.ndarray:
        """(active pieces, shape geoms): whose bounding spheres overlap (vectorized prefilter), and for a box shape
        and a ball, whose ball comes within its radius of the box (a box's bounding sphere is far bigger than the
        box when it is a long plate). Never drops a pair that touches (BOX_SLACK of slack)."""
        c = d.geom_xpos[self.piece_geoms[active]]
        diff = c[:, None, :] - d.geom_xpos[self.geoms][None, :, :]
        box = self._box_cols
        if len(box) == len(self.geoms):   # every shape a box: the box test alone
            return self._box_gap2(d, diff, self.geoms) < self._box_reach2
        near = np.sqrt(np.vecdot(diff, diff)) < self._reach + self.geom_rbound[None, :]
        if len(box):
            near[:, box] &= self._box_gap2(d, diff[:, box], self.geoms[box]) < self._box_reach2
        return near

    def _box_gap2(self, d: mujoco.MjData, diff: np.ndarray, boxes: np.ndarray) -> np.ndarray:
        """The squared distance from each piece center to each box outside it, diff the centers less the boxes'."""
        q = np.vecdot(diff[:, :, None, :], d.geom_xmat[boxes].reshape(-1, 3, 3).transpose(0, 2, 1))  # in its frame
        out = np.maximum(np.abs(q) - self._box_half, 0.0)
        return np.vecdot(out, out)

    def _pair_candidates(self, c_all: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Ball pairs (a < b, indices into the active pieces) closer than a diameter, and their center distances."""
        if not self.ball_pairs or len(c_all) < 2:
            return np.zeros(0, dtype=int), np.zeros(0, dtype=int), np.zeros(0)
        diff = c_all[:, None, :] - c_all[None, :, :]
        dist = np.sqrt(np.vecdot(diff, diff))
        upper = self._upper.get(len(c_all))
        if upper is None:
            upper = self._upper[len(c_all)] = np.triu(np.ones((len(c_all),) * 2, dtype=bool), k=1)
        a, b = np.nonzero((dist < 2 * self.r) & upper)
        return a, b, dist[a, b]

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
        m = self.m
        mujoco.mj_kinematics(m, d)
        mujoco.mj_comPos(m, d)
        mujoco.mj_comVel(m, d)
        loads = dict.fromkeys(self.shape_names, 0.0)
        self.touches = []
        active = self._active(d)
        if not len(active):
            self.n_contacts = 0
            return loads
        c_all = d.geom_xpos[self.piece_geoms[active]].copy()
        qv = self.qvel[active][:, None] + self._six
        vel = d.qvel[qv]
        R = d.xmat[self.bodies[active]].reshape(-1, 3, 3)
        w_all = np.vecdot(R, vel[:, None, 3:6])  # each ball's spin, from its own frame to the world's
        cl = c_all.tolist()
        shape = self._shape_contacts(d, active, cl)
        pairs = self._pair_candidates(c_all)
        self.n_contacts = n = len(shape) + len(pairs[0])
        if n and n >= BATCH_MIN:
            F, T = self._apply_batch(d, active, c_all, vel[:, 0:3], w_all, shape, pairs, loads)
        else:
            F, T = self._apply_scalar(d, active, cl, vel[:, 0:3].tolist(), w_all.tolist(), shape, pairs, loads)
        body = self.bodies[active]
        Fa = np.asarray(F)
        # xfrc_applied's torque is about the body's center of mass; the forces above are about the ball's center
        d.xfrc_applied[body] += np.concatenate((Fa, np.asarray(T) + _cross_rows(c_all - d.xipos[body], Fa)), axis=1)
        return loads

    # ------------------------------------------------------------------------------------- the scalar path

    def _apply_scalar(self, d, active, cl, vl, wl, shape, pairs, loads):
        """The step's contacts one by one (fewer than BATCH_MIN of them). Returns the forces and torques on the
        active pieces, about their centers, as lists of 3-lists."""
        m, ball, r, dt = self.m, self.ball, self.r, self.dt
        F = [[0.0, 0.0, 0.0] for _ in active]
        T = [[0.0, 0.0, 0.0] for _ in active]
        act = active.tolist()
        for k, x, n, g in shape:
            i, c, v, w = act[k], cl[k], vl[k], wl[k]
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
            Fk, Tk = F[k], T[k]
            Fk[0] += f[0]; Fk[1] += f[1]; Fk[2] += f[2]  # noqa: E702
            Tk[0] += t[0]; Tk[1] += t[1]; Tk[2] += t[2]  # noqa: E702
            loads[s.shape] += N
            self.touches.append(Touch(i, s.shape, None, N, np.array(p)))
            if s.moving:
                mujoco.mj_applyFT(m, d, np.array((-f[0], -f[1], -f[2])), np.array((-roll[0], -roll[1], -roll[2])),
                                  np.array(p), s.body, d.qfrc_applied)
            if s.belt_dof is not None:   # the belt's pull on the ball, back through its pulley to its shaft
                self._belt_pull(d, s, g, f, n)
            if s.moving or sv:   # a moving surface does work on the ball
                self.work_on_piece[i] += (_dot(f, v_o) + _dot(roll, w_o)) * dt
        self._piece_pairs(active, cl, vl, wl, F, T, pairs)
        return F, T

    def _belt_pull(self, d, s: _Surface, g: int, f, n) -> None:
        """A belt's pull on the ball (force f at normal n), back through its pulley to its shaft."""
        xm = d.geom_xmat[g]
        fn = _dot(f, n)   # only the pull along the surface: a push on its end goes through the axle
        ft = (f[0] - fn * n[0], f[1] - fn * n[1], f[2] - fn * n[2])
        d.qfrc_applied[s.belt_dof] -= (ft[0] * xm[0] + ft[1] * xm[3] + ft[2] * xm[6]) * s.belt_radius

    def _piece_pairs(self, active, cl, vl, wl, F, T, pairs) -> None:
        """Ball on ball: two of the same ball in series, each taking half the approach x at the same force, so the
        law is one rigid-surface contact at x / 2; the rolling loss acts on the balls' relative spin with each
        ball's patch (a squeeze of x across it). The surface at the contact moves with the other ball, so each
        does work on the other."""
        ball, r, dt = self.ball, self.r, self.dt
        for a, b, dab in zip(*(p.tolist() for p in pairs)):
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

    # ------------------------------------------------------------------------------------ the batched path

    def _apply_batch(self, d, active, C_, V, W, shape, pairs, loads):
        """The step's contacts as one numpy batch, one row per contact: the shape contacts in the scalar's order
        (piece by piece), then the ball pairs (onto a, as `_piece_pairs`). The same law as `_apply_scalar`, the same
        touches in the same order and the same side effects; a row whose normal force is 0 pushes nothing and is
        left out of the touches, loads and work. Returns the forces and torques on the active pieces, about their
        centers."""
        m, ball, dt = self.m, self.ball, self.dt
        ks, xs, ns, gs = zip(*shape) if shape else ((), (), (), ())
        pa, pb, dab = pairs
        if len(dab) and not (dab >= _TOL).all():   # a zero-distance pair has no normal: skipped, as the scalar does
            keep = dab >= _TOL
            pa, pb, dab = pa[keep], pb[keep], dab[keep]
        S, Q = len(ks), len(pa)
        L = S + Q
        kk = np.concatenate((np.array(ks, dtype=int), pa))
        X = np.empty(L)   # the squeeze: a shape contact's x, a pair's across both balls
        X[:S] = xs
        z = self._k
        X[S:] = z["2r"] - dab
        n = np.empty((L, 3))
        if S:
            n[:S] = ns
        Cb = C_[pb]
        n[S:] = (C_[pa] - Cb) / dab[:, None]
        Ck = C_[kk]
        P = Ck - (z["r"] - X / _TWO)[:, None] * n
        Vo = np.zeros((L, 3))   # the other surface's velocity at the contact point, and the other body's spin
        Wo = np.zeros((L, 3))
        if Q:
            PB = P[S:] - Cb
            Wb = W[pb]
            Vo[S:] = V[pb] + _cross_rows(Wb, PB)
            Wo[S:] = Wb
        G = np.array(gs, dtype=int)
        special = np.flatnonzero(~self._geom_plain[G]).tolist() if S and self._any_special else []
        jac = []
        for j in special:
            g = gs[j]
            s = self.surface[g]
            p = tuple(P[j].tolist())
            v_o, w_o = self._body_velocity(d, s.body, p) if s.moving else (_ZERO, _ZERO)
            sv = float(m.geom_surfacevel[g, 0]) if s.surface else 0.0
            if sv:   # a moving plate's surface runs along the geom's own x, as MuJoCo moves it for rigid pieces
                xm = d.geom_xmat[g]
                v_o = (v_o[0] + sv * xm[0], v_o[1] + sv * xm[3], v_o[2] + sv * xm[6])
            Vo[j] = v_o
            Wo[j] = w_o
            other = self._body_dof(d, s.body, p) if s.moving else None
            if other is not None:
                jac.append((j, other))
        pc = P - Ck
        Wk = W[kk]
        Vk = V[kk]
        wx = _cross_rows(Wk, pc)
        rel = Vk + wx - Vo
        rn = np.vecdot(rel, n)
        half, twice = self._halves(S, Q)   # a pair is two contacts in series, each at half the squeeze
        N = self._normal_batch(X * half, -rn * half)
        Nl = N.tolist()
        for j in special:
            s = self.surface[gs[j]]
            if s.wheels is not None:
                k_w = C.wheel_stiffness(s.wheels, math.sqrt(ball.diameter * 2 * xs[j]))
                Nl[j] = C.contact_force(xs[j], -float(rn[j]), ball, k_w)
                N[j] = Nl[j]
        on = N > _Z0
        if not on.all():
            N = np.where(on, N, _Z0)   # pushes nothing (a NaN as well): its forces come out 0

        mu = np.empty(L)
        mu[:S] = self._geom_mu[G]
        mu[S:] = PIECE_FRICTION
        lin = np.zeros(L)   # the other body's response: a ball's 1 / m + rho^2 / I and 1 / I
        rot = np.zeros(L)
        if Q:
            lin[S:] = z["inv_m"] + np.vecdot(PB, PB) / z["I"]
            rot[S:] = z["inv_I"]
        body = None
        if jac:   # a shaft or bar's one dof
            body = (np.zeros((L, 3)), np.zeros((L, 3)), np.zeros(L))
            for j, (_, jp, jr, inv) in jac:
                body[0][j], body[1][j], body[2][j] = jp, jr, inv
        f, t, roll = self._forces_batch(n, pc, rel, rn, Wk, Wo, N, mu, X * twice, lin, rot, body)

        # scatter: each contact onto its piece (a pair's onto a), then each pair's reaction onto b. A row with no
        # normal force adds zeros.
        F = np.zeros((len(active), 3))
        T = np.zeros((len(active), 3))
        np.add.at(F, kk, f)
        np.add.at(T, kk, t)
        if Q:
            fp, rp = f[S:], roll[S:]
            np.add.at(F, pb, -fp)
            np.add.at(T, pb, _cross_rows(PB, -fp) - rp)

        # per shape contact: its load and touch; a moving body's reaction, a belt's pull, a wheel's slip, the work
        act = active.tolist()
        touches = self.touches
        surf = self.surface
        names = self._shape_of
        for k, g, nj, pj in zip(ks, gs, Nl, P):
            if nj > 0.0:
                sh = names[g]
                loads[sh] += nj
                touches.append(Touch(act[k], sh, None, nj, pj))
        for j in special:
            if not Nl[j] > 0.0:
                continue
            g = gs[j]
            s = surf[g]
            i = act[ks[j]]
            if s.wheels is not None:
                k = ks[j]
                self.wheel_slip[i] = self._slip(ns[j], tuple(P[j].tolist()), tuple(C_[k].tolist()),
                                                tuple(V[k].tolist()), tuple(W[k].tolist()), tuple(Vo[j].tolist()))
                self.wheel_slip_t[i] = d.time
            if s.moving:
                mujoco.mj_applyFT(m, d, -f[j], -roll[j], P[j].copy(), s.body, d.qfrc_applied)
            if s.belt_dof is not None:
                self._belt_pull(d, s, g, f[j].tolist(), ns[j])
            if s.moving or (s.surface and m.geom_surfacevel[g, 0]):
                fj, rj = f[j].tolist(), roll[j].tolist()
                self.work_on_piece[i] += (_dot(fj, Vo[j].tolist()) + _dot(rj, Wo[j].tolist())) * dt

        # pairs: each ball does work on the other (a pair with no normal force does none); two touches share one point
        if Q:
            ia, ib = active[pa], active[pb]
            dt0 = z["dt"]
            np.add.at(self.work_on_piece, ia, (np.vecdot(fp, Vo[S:]) + np.vecdot(rp, Wo[S:])) * dt0)
            np.add.at(self.work_on_piece, ib, (-np.vecdot(fp, Vk[S:] + wx[S:]) - np.vecdot(rp, Wk[S:])) * dt0)
            for a_, b_, nq, pt in zip(ia.tolist(), ib.tolist(), Nl[S:], P[S:]):
                if nq > 0.0:
                    touches.append(Touch(a_, None, b_, nq, pt))
                    touches.append(Touch(b_, None, a_, nq, pt))
        return F, T

    def _halves(self, S: int, Q: int) -> tuple[np.ndarray, np.ndarray]:
        """For S shape contacts then Q pairs: the factor from the squeeze to one contact's (1, a pair's 1/2) and from
        the squeeze to the rolling loss's (2, a pair's 1). Cached; never written."""
        h = self._half_cache.get((S, Q))
        if h is None:
            half = np.ones(S + Q)
            half[S:] = 0.5
            h = self._half_cache[(S, Q)] = (half, half + half)
        return h

    def _scales(self, K: int) -> np.ndarray:
        """FRICTION_SLIP_SPEED for K lanes, then ROLL_SPIN_SCALE for K. Cached; never written."""
        sc = self._scale_cache.get(K)
        if sc is None:
            sc = self._scale_cache[K] = np.repeat((C.FRICTION_SLIP_SPEED, ROLL_SPIN_SCALE), K)
        return sc

    def _normal_batch(self, x: np.ndarray, x_rate: np.ndarray) -> np.ndarray:
        """`C.contact_force(x, x_rate, ball)` (a rigid surface, x > 0) on arrays, in the same arithmetic order."""
        z = self._k
        spring = z["K"] * (_TWO * x / z["q"]) ** z["exp"]
        return np.maximum(spring * (_ONE + z["damp"] * (_TWO * x_rate)), _Z0)

    def _forces_batch(self, n, pc, rel, rn, w, w_o, N, mu, roll_delta, lin, rot, body):
        """`_forces` on arrays, one row per contact: the force on the ball, its torque about the ball's center and
        the rolling torque alone, each (k, 3). pc is the contact point from the ball's center, rel the ball's
        surface velocity there relative to the other surface's, rn its part along n. The other body's response
        along the law's own direction is lin (rot for spin): a ball's 1 / m + rho^2 / I and 1 / I, 0 for a shape;
        for a shaft or bar, body = (jacp, jacr, inverse mass) rows give (jac . u)^2 / M (zero rows elsewhere)."""
        slip = rn[:, None] * n - rel   # -(rel - rn n), the other surface's slip against the ball's
        sm = np.sqrt(np.vecdot(slip, slip))
        fric = sm > _TOL
        u = slip / np.where(fric, sm, _ONE)[:, None]
        w_rel = w - w_o
        w_roll = w_rel - np.vecdot(w_rel, n)[:, None] * n
        wr = np.sqrt(np.vecdot(w_roll, w_roll))
        spin = wr > _SPIN_MIN
        ur = w_roll / np.where(spin, wr, _ONE)[:, None]
        if body is not None:
            jp, jr, inv = body
            j = np.vecdot(jp, u)
            lin = lin + j * j * inv
            j = np.vecdot(jr, ur)
            rot = rot + j * j * inv
        z = self._k
        k = z["inv_m"] + np.vecdot(pc, pc) / z["I"] + lin
        M = z["roll"] * (z["half"] * np.sqrt(z["D"] * roll_delta)) * N
        # both regularized laws in one Newton solve: the slips (scale FRICTION_SLIP_SPEED), then the spins
        K = len(N)
        scale = self._scales(K)
        s = np.concatenate((np.where(fric, sm, _Z0), np.where(spin, wr, _Z0)))
        dt = z["dt"]
        th = np.tanh(_implicit_batch(s, np.concatenate((dt * k * mu * N, dt * (z["inv_I"] + rot) * M)), scale) / scale)
        f = N[:, None] * n + u * (mu * N * th[:K])[:, None]
        roll = -ur * (M * th[K:])[:, None]
        t = _cross_rows(pc, f) + roll
        return f, t, roll
