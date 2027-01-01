"""A range in the MuJoCo model: its goals and obstacles as static boxes, its balls (or discs) as free bodies, and the
config's [range] section.

Goals are thin boxes (FIELD_BITS, so the robot and the balls hit them) on one static body per goal, welded to the
world. Balls are `ball.<i>`: the range's floor balls first, in file order, then one parked slot per ball the robot
can hold, then each [[station]]'s pool (Station.pool() slots, in file order), then each Bench idea's preload, then
each [[source]]'s reserve (testrange/recycle.py), all parked. A station's chute is body
`element.<station>.chute` (build_elements.add_chute). The ball count is fixed when the model is built (the live view
drops frames whose body count changes), so a ball out of play is parked: PARK_Z under its own (x, y), with
PARKED_BITS (it touches nothing). A range with a soft kind then adds its soft pool, rings `soft.<k>` parked the same
way (testrange/soft.py); one without builds none.

Ball contact: MuJoCo's soft contact is a damped spring, solref = (time constant T, damping ratio zeta), solimp =
(dmin, dmax, width, mid, power) its impedance d, which grows from dmin to dmax as the penetration grows to `width`.
The contact's reference acceleration is -b v - k d r, with b = 2 / (dmax T) and k = 1 / (dmax^2 T^2 zeta^2), and
MuJoCo moves a fraction d of the way to it; so the contact is a spring of natural frequency w = (d / dmax) / (T zeta)
with damping ratio zeta, whatever d.

- zeta gives the ball's restitution e. A two-way damped spring bounces with e = exp(-zeta pi / sqrt(1 - zeta^2)),
  but a contact only pushes, so the ball leaves when the spring force reaches zero, at its fastest, not when the
  spring is back at its length: e = exp(-zeta (pi - 2 asin zeta) / sqrt(1 - zeta^2)) (Schwager and Poeschel, "Coefficient
  of restitution and linear-dashpot model revisited", Granular Matter 9, 465-469, 2007). zeta solves that.
- The spring's frequency is set in seconds, so the contact doesn't depend on the timestep: it runs from W_SOFT (at
  dmin, a gentle contact of about 12 ms, the ball sinking about 1 cm at 4.4 m/s; real foam squashes more) up to
  W_STIFF (at dmax), d growing linearly over STIFFEN ball diameters of penetration, so a fast ball stiffens the
  contact before it can pass through a 2 cm plate. T = 1 / (zeta W_STIFF) (never below MuJoCo's 2 timesteps) and
  dmin = dmax W_SOFT T zeta. The stiffening is bounded by W_STIFF * timestep <= 1: past that the contact gains
  energy or blows up (MuJoCo's own T = 2 timesteps puts e = 0.6 at about 3100 rad/s). So a range needs a timestep of
  at most MAX_TIMESTEP, and a ball's restitution at most MAX_RESTITUTION (e = 1 is zeta = 0, an infinite T).
- What that guarantees at a 1 ms step, for the shipped ball presets and e from 0.3 to 0.95 (measured; checked by
  tests/test_range_model.py):
  - A drop from 1 m rebounds at 0.33, 0.64, 0.88 and 0.96 for e = 0.3, 0.6, 0.87 and 0.95: within 0.05 of e, and
    closer at smaller steps (0.29 and 0.60 at 0.5 ms).
  - A normal hit on a 2 cm plate at up to 50 m/s bounces back; it never passes through.
  - On a fast hit the rebound can run up to about 0.07 of the impact speed above e (e = 0.6 rebounding at 0.67 at
    40 m/s). That error comes from the step, not the model: a ball at 40 m/s moves 4 cm per step, so it is already
    up to 4 cm into the plate, the spring compressed, at the step that first sees the contact; how far depends on
    where in the step it arrives. It shrinks with the timestep.

Discs: a disc range's pieces are also `ball.<i>` bodies (the ledger is the same), each a cylinder geom of the disc's
radius and height with the disc's diagonal inertia (Ixx, Ixx, Izz), body z its axis; a disc at rest lies flat, its
center half its height above the carpet. Its contact is the ball's, with restitution DISC_RESTITUTION, and it
stiffens over STIFFEN of the disc's height rather than its diameter: a disc meets a plate flat or on its rim, and a
rim hit has only the rim's few centimeters to stop in.

Other kinds (scrimmage/testrange/pieces.py): every slot is built by its kind (RangeLayout.kinds): the floor pieces
by theirs, the robot's slots by Range.piece's (piece_kind), a station's pool by its station's. A ball or disc kind is
the one geom above. A rigid kind's body is an ordinary free body: its mass, its full inertia tensor about its center
of mass (the body's origin), and its solids as geoms `ball.<i>.<k>` (spheres, boxes and convex meshes: a hollow
coral is a ring of slices), each mesh added once per kind and shared by its slots. Its contact is MuJoCo's own
(RIGID_SOLREF, firmer than MuJoCo's default, weighted RIGID_SOLMIX; default solimp) with its surface's sliding
friction and the ball's torsional and rolling friction (rigid_contact). A floor piece is set down turned by its tip
and rotation, its lowest point FLOOR_DROP above the carpet, so it settles.

- A goal with a rect opening and a `slot` is built as a frame (four bars `frame` wide around the opening, on the wall
  face), a box behind it (four walls just outside the opening's edges, `depth` deep) and a back wall closing the box.
- An [[obstacle]] is one static box, `<name>.box`, on its own body welded to the world.

MuJoCo mixes two geoms' solref and solimp by their solmix weights; the ball's (and a rigid piece's, RIGID_SOLMIX) is
far above every other geom's, so its values govern its contacts with the carpet, the walls, the goals and the robot
(a geom with a higher priority, such as a climber hook, uses its own instead). Friction and condim take the
larger of the two geoms' values: the ball's are the low ones, so the carpet's rolling friction stops a rolling ball.
A ball against a rigid piece weighs the two alike (RIGID_SOLMIX = BALL_SOLMIX), so that contact's solref and solimp
are the average of the two: softer than either alone. No built-in field has both a ball kind and a rigid kind loose
together, so none mixes them.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import mujoco
import numpy as np

from .. import i18n
from ..disc.inputs import Disc
from ..i18n import N_
from ..launcher.inputs import Ball
from ..measure.file import MeasureError
from ..measure.use import is_measurement, open_file
from ..parts.field import FIELD_BITS
from .pieces import PieceKind, piece_color
from .spec import BUILTIN_RANGES, Goal, Obstacle, Range, RangeError, RectOpening, load_range
from .station import DEFAULT_SEED, check_seed, with_overrides

BALL_BITS = {"contype": 4, "conaffinity": 7}       # touches the field, the robot and other balls
LAUNCHED_BITS = {"contype": 4, "conaffinity": 5}   # touches the field and balls, not the robot
PARKED_BITS = {"contype": 0, "conaffinity": 0}     # touches nothing
PARK_Z = -20.0                                     # m: a parked ball's height, under its own (x, y)

PLATE = 0.02                    # m, every goal plate's thickness
BALL_SOLMIX = 1e6               # every other geom has MuJoCo's default solmix, 1
BALL_DMAX = 0.95                # MuJoCo's default dmax
# A rigid piece's contact: a hard plastic or rubber piece barely gives. MuJoCo's default (a 20 ms time constant) is so
# soft that a coral squeezed hard between two pads creeps down them at several cm/s while the arm swings, far inside
# its friction cone. estimate: a 4 ms time constant, critically damped (4 timesteps at MAX_TIMESTEP; MuJoCo needs at
# least 2), the stiffest that stays well clear of that limit; it held a coral squeezed at 4 V and 8 V through a fast
# swing on default pads (tests/test_blocks_held.py). Its weight is the ball's, so it governs the piece's contacts with
# the carpet, the field and the robot (whose geoms have solmix 1); against a ball the two mix evenly.
RIGID_SOLREF = (0.004, 1.0)
RIGID_SOLMIX = BALL_SOLMIX
W_SOFT = math.pi / 0.012        # rad/s: a gentle contact's frequency (a 12 ms half period)
W_STIFF = 1000.0                # rad/s: the contact's frequency at its stiffest
STIFFEN = 0.75                  # the penetration, in ball diameters, over which d grows linearly from dmin to dmax
MAX_TIMESTEP = 1.0 / W_STIFF    # s: a range's largest timestep (W_STIFF * timestep <= 1)
MAX_RESTITUTION = 0.95          # the contact model's largest ball restitution (checked to 40 m/s)
# A foam ball on polycarbonate (estimate): sliding, torsional, rolling. The carpet's are higher, and MuJoCo takes
# the larger of two geoms' frictions, so on the carpet the carpet's apply.
BALL_FRICTION = [0.5, 0.005, 0.0001]
FUNNEL_RGBA = [0.85, 0.85, 0.9, 0.45]
BODY_RGBA = [0.35, 0.36, 0.4, 1.0]
PLATE_FRICTION = [0.3, 0.005, 0.0001]   # as the field's walls
# estimate: a polyethylene disc on polycarbonate and aluminum; no measurement found. 0.4 is the middle of the
# 0.3-0.5 guessed for it, and the disc preset's rim_damping_ratio 0.25 bounces at 0.44 (scrimmage/disc/presets.toml).
DISC_RESTITUTION = 0.4
SLOT_PITCH = 0.2                # m between parked slots' (x, y), in rows of SLOT_ROW from the blue right corner
SLOT_ROW = 80

RANGE_KEYS = ("file", "start", "preload", "floor_balls", "ball", "piece", "station", "seed", "source", "sink")


@dataclass
class RangeLayout:
    ball_names: list[str]       # ball.0 ...: the floor balls (n_floor), the robot's slots, then the stations' pools
    n_floor: int                # 0 when built with floor_balls off: the world has no floor ball bodies
    goal_bodies: list[str]      # one static body per goal, named as the goal
    robot_slots: range = range(0)   # the ball indices parked for the robot to hold (preload, the intake)
    # station name -> the ball indices of its pool (Station.pool() each, after the robot's slots, in file order)
    station_slots: dict[str, range] = field(default_factory=dict)
    # platform name -> the qpos addresses of its two hinges (build_elements.platform_joints); the tilt is their sum
    platforms: dict[str, tuple[int, int]] = field(default_factory=dict)
    # bar name -> its pipe's geom names (not its posts): what a robot hangs from. A chain is listed too, with no geom
    # names (R6): it is a hold as a bar is, and `chains` has its flex
    bars: dict[str, list[str]] = field(default_factory=dict)
    # chain name -> its testrange.chain.ChainLayout (its flex, vertex bodies, ends and link)
    chains: dict = field(default_factory=dict)
    # switch name -> the qpos address of its hinge (build_elements.switch_joint)
    switches: dict[str, int] = field(default_factory=dict)
    # hinged or sliding element name -> the qpos address of its joint (build_elements.moving_joint), 0 at rest
    moving: dict[str, int] = field(default_factory=dict)
    # rod name -> the Rod (what a piece's seated depth along it is measured against)
    rods: dict = field(default_factory=dict)
    kinds: list[str] = field(default_factory=list)     # each ball.<i>'s piece kind (Range.kinds)
    # Bench idea part name -> its preload's ball indices, after the stations' pools (testrange/ideas.py IdeaPreload)
    idea_slots: dict[str, range] = field(default_factory=dict)
    # [[source]] name -> its reserve's ball indices (recycle.reserve each, its kind), after the ideas' preloads; empty
    # for a range without sources
    source_slots: dict[str, range] = field(default_factory=dict)
    # the soft pool's rings (testrange/soft.py), soft.0 ...: POOL_SIZE per soft kind, after the balls; empty without one
    soft: list[str] = field(default_factory=list)
    soft_kinds: list[str] = field(default_factory=list)     # each ring's piece kind


@dataclass(frozen=True, eq=False)
class RangeSection:
    """The config's [range], checked against the range and the robot."""
    range: Range
    start: str | None
    preload: int
    floor_balls: bool
    capacity: int               # balls the robot holds (hopper, stages and launcher); 0 without a [shooter]
    seed: int = DEFAULT_SEED    # the stations' spreads' random seed

    def start_pose(self) -> tuple[float, float, float] | None:
        return None if self.start is None else self.range.starts[self.start]


def damping_ratio(e: float) -> float:
    """The contact damping ratio whose push-only bounce has restitution e, for 0 < e < 1 (see the module
    docstring); a ValueError outside that."""
    if not 0.0 < e < 1.0:
        raise ValueError(i18n.t("a damping ratio needs a restitution above 0 and below 1, not {error}", error=repr(e)))

    def bounce(z):
        return math.exp(-z * (math.pi - 2.0 * math.asin(z)) / math.sqrt(1.0 - z * z))
    lo, hi = 0.0, 1.0 - 1e-9
    for _ in range(60):
        mid = (lo + hi) / 2.0
        lo, hi = (mid, hi) if bounce(mid) > e else (lo, mid)
    return (lo + hi) / 2.0


def restitution(piece: Ball | Disc) -> float:
    """The piece's restitution in the world's contacts: a ball's own, a disc's DISC_RESTITUTION."""
    return DISC_RESTITUTION if isinstance(piece, Disc) else piece.restitution


def check_timestep(timestep: float) -> None:
    """A ValueError when the timestep is too long for the range's ball contacts (see the module docstring)."""
    if timestep > MAX_TIMESTEP + 1e-12:
        raise ValueError(i18n.t("a range needs a timestep of at most {max_timestep} s, not {timestep}: its ball "
                                "contacts are stiff enough to stop a fast ball at a 2 cm plate, and a longer step "
                                "lets them gain energy or let the ball through",
                                max_timestep=f"{MAX_TIMESTEP:g}", timestep=f"{timestep:g}"))


def check_contact(ball: Ball | Disc, timestep: float) -> None:
    """A ValueError when the ball contact model doesn't hold for this ball (or disc) or timestep (see the module
    docstring)."""
    check_timestep(timestep)
    if not 0.0 < restitution(ball) <= MAX_RESTITUTION:
        raise ValueError(i18n.t("the ball's restitution {restitution} is outside the range's contact model (above "
                                "0 and at most {max_restitution}): a bouncier ball gains energy on fast hits",
                                restitution=f"{restitution(ball):g}", max_restitution=f"{MAX_RESTITUTION:g}"))


def ball_contact(ball: Ball | Disc, timestep: float) -> dict:
    """The ball (or disc) geom's MuJoCo contact keywords (see the module docstring); a ValueError from
    check_contact."""
    check_contact(ball, timestep)
    zeta = damping_ratio(restitution(ball))
    tc = max(2.0 * timestep, 1.0 / (zeta * W_STIFF))   # MuJoCo raises a time constant below 2 steps to 2 steps
    rho = W_SOFT * tc * zeta                          # d / dmax at the gentle frequency
    size = ball.height if isinstance(ball, Disc) else ball.diameter
    return {"solref": [tc, zeta], "solimp": [rho * BALL_DMAX, BALL_DMAX, STIFFEN * size, 0.5, 1.0],
            "solmix": BALL_SOLMIX, "condim": 6, "friction": list(BALL_FRICTION)}


def slot_xy(j: int) -> tuple[float, float]:
    """Slot j's parking (x, y): inside the field's outline, away from the floor balls."""
    return 0.25 + SLOT_PITCH * (j % SLOT_ROW), 0.25 + SLOT_PITCH * (j // SLOT_ROW)


def _quat(rot: np.ndarray) -> list[float]:
    q = np.zeros(4)
    mujoco.mju_mat2Quat(q, np.ascontiguousarray(rot, dtype=float).ravel())
    return list(q)


def _rpy(rpy_deg) -> np.ndarray:
    """Roll about x, then pitch about y, then yaw about z (fixed axes)."""
    r, p, y = (math.radians(a) for a in rpy_deg)
    cr, sr, cp, sp, cy, sy = math.cos(r), math.sin(r), math.cos(p), math.sin(p), math.cos(y), math.sin(y)
    rx = np.array([[1, 0, 0], [0, cr, -sr], [0, sr, cr]])
    ry = np.array([[cp, 0, sp], [0, 1, 0], [-sp, 0, cp]])
    rz = np.array([[cy, -sy, 0], [sy, cy, 0], [0, 0, 1]])
    return rz @ ry @ rx


def _plates(goal: Goal) -> list[tuple[str, np.ndarray, np.ndarray, list[float], list[float]]]:
    """(name, local center, local rotation (columns: the box's axes), half sizes, rgba) in the goal's frame; the
    body's walls come back in the goal frame too, built level in the heading-only frame."""
    out = []
    if goal.slot is not None:
        out += _slot_plates(goal)
    v = goal.opening.vertices()
    n = 0 if goal.slot is not None else len(v)
    throat = goal.throat_across_flats()
    for k in range(n):
        a, b = v[k], v[(k + 1) % n]
        side = float(np.linalg.norm(b - a))
        t = np.array([*(b - a) / side, 0.0])
        mid = (a + b) / 2
        u = np.array([*mid / np.linalg.norm(mid), 0.0])          # the side's outward normal (a regular polygon)
        rim_mid = np.array([*mid, 0.0])
        if goal.funnel is not None:
            # the wall plane holds the rim side and the throat side; its inner face on that plane
            inset, depth = (goal.opening.across_flats - throat) / 2.0, goal.funnel.depth
            slant = math.hypot(inset, depth)
            inner = (-depth * u + inset * np.array([0.0, 0.0, 1.0])) / slant
            face = rim_mid + (-inset * u + np.array([0.0, 0.0, -depth])) / 2.0
            rot = np.column_stack([t, np.cross(inner, t), inner])
            out.append((f"funnel_{k}", face - inner * PLATE / 2, rot, [side / 2, slant / 2, PLATE / 2], FUNNEL_RGBA))
        else:
            # a square bar just outside the side, its top flush with the rim
            rot = np.column_stack([t, u, np.cross(t, u)])
            center = rim_mid + u * PLATE / 2 - np.array([0.0, 0.0, PLATE / 2])
            out.append((f"rim_{k}", center, rot, [side / 2, PLATE / 2, PLATE / 2], FUNNEL_RGBA))
    if goal.body is not None:
        # level from the carpet, whatever the tilt: undo the tilt so these come out in the heading-only frame
        level = goal.rotation().T @ _rpy((0.0, 0.0, goal.heading_deg))
        sx, sy = goal.body.size
        h = goal.body.height
        walls = [((sx / 2 - PLATE / 2, 0.0), [PLATE / 2, sy / 2, h / 2]),
                 ((-sx / 2 + PLATE / 2, 0.0), [PLATE / 2, sy / 2, h / 2]),
                 ((0.0, sy / 2 - PLATE / 2), [sx / 2 - PLATE, PLATE / 2, h / 2]),
                 ((0.0, -sy / 2 + PLATE / 2), [sx / 2 - PLATE, PLATE / 2, h / 2])]
        for k, ((x, y), half) in enumerate(walls):
            center = level @ np.array([x, y, h / 2 - goal.rim_height])
            out.append((f"body_{k}", center, level, half, BODY_RGBA))
    for p in goal.plates:
        out.append((p.name, np.array(p.pos, dtype=float), _rpy(p.rpy_deg), [PLATE / 2, p.size[0] / 2, p.size[1] / 2],
                    BODY_RGBA))
    return out


def _slot_plates(goal: Goal) -> list[tuple[str, np.ndarray, np.ndarray, list[float], list[float]]]:
    """A slot goal's frame, box and back wall, as _plates's tuples. In the goal's frame the opening lies in the x-y
    plane at z = 0, a scoring piece comes from +z, and the box runs back along -z."""
    o, s = goal.opening, goal.slot
    assert isinstance(o, RectOpening)
    hx, hy, f, t, depth = o.height / 2.0, o.width / 2.0, s.frame, PLATE, s.depth
    eye = np.eye(3)
    z_face = -t / 2.0               # the frame's front face on the opening's plane
    z_box = -depth / 2.0
    frame = [("frame_top", (hx + f / 2, 0.0), [f / 2, hy + f, t / 2]),
             ("frame_bottom", (-hx - f / 2, 0.0), [f / 2, hy + f, t / 2]),
             ("frame_left", (0.0, hy + f / 2), [hx, f / 2, t / 2]),
             ("frame_right", (0.0, -hy - f / 2), [hx, f / 2, t / 2])]
    box = [("box_top", (hx + t / 2, 0.0), [t / 2, hy + t, depth / 2]),
           ("box_bottom", (-hx - t / 2, 0.0), [t / 2, hy + t, depth / 2]),
           ("box_left", (0.0, hy + t / 2), [hx, t / 2, depth / 2]),
           ("box_right", (0.0, -hy - t / 2), [hx, t / 2, depth / 2])]
    out = [(name, np.array([x, y, z_face]), eye, half, BODY_RGBA) for name, (x, y), half in frame]
    out += [(name, np.array([x, y, z_box]), eye, half, FUNNEL_RGBA) for name, (x, y), half in box]
    out.append(("back", np.array([0.0, 0.0, -depth - t / 2]), eye, [hx + t, hy + t, t / 2], BODY_RGBA))
    return out


def add_obstacle(spec: mujoco.MjSpec, obstacle: Obstacle) -> None:
    body = spec.worldbody.add_body(name=obstacle.name)    # no joint: welded to the world
    body.add_geom(name=f"{obstacle.name}.box", type=mujoco.mjtGeom.mjGEOM_BOX, pos=list(obstacle.pos),
                  quat=_quat(obstacle.rotation()), size=[c / 2.0 for c in obstacle.size], rgba=list(BODY_RGBA),
                  friction=list(PLATE_FRICTION), **FIELD_BITS)


def add_goal(spec: mujoco.MjSpec, goal: Goal) -> None:
    body = spec.worldbody.add_body(name=goal.name)    # no joint: welded to the world
    rot = goal.rotation()
    for name, center, local_rot, half, rgba in _plates(goal):
        body.add_geom(name=f"{goal.name}.{name}", type=mujoco.mjtGeom.mjGEOM_BOX, pos=list(goal.to_world(center)),
                      quat=_quat(rot @ local_rot), size=list(half), rgba=list(rgba), friction=list(PLATE_FRICTION),
                      **FIELD_BITS)


def add_range(spec: mujoco.MjSpec, rng: Range, n_slots: int, *, floor_balls: bool = True,
              idea_preloads: dict[str, int] | None = None, ideas: bool = False) -> RangeLayout:
    """The range's goals, field elements, stations' chutes and ball bodies into `spec`: the floor balls on the carpet
    (none when `floor_balls` is false: 360 parked balls would still cost each physics step about as much as the
    robot), then `n_slots` parked slots for the balls the robot holds, then each station's parked pool. The layout's
    `platforms` is filled in once the model is compiled (assemble), and so are its `bars` and `switches`. Last come
    `idea_preloads`' slots: each Bench idea part's `preload` balls (Range.piece's kind), parked, and then each
    [[source]]'s reserve (recycle.reserve: its keep, and on the floor as many again as the robot's `n_slots`, and a
    keep more when the robot carries Bench ideas, `ideas`), of its kind, parked. A range with sources or sinks has their areas taped on the carpet too."""
    from .build_elements import add_chute, add_element   # build_elements imports this module
    for goal in rng.goals:
        add_goal(spec, goal)
    for obstacle in rng.obstacles:
        add_obstacle(spec, obstacle)
    for e in rng.elements:     # before the balls, which must come last (see Balls)
        add_element(spec, e)
    for st in rng.stations:
        if st.chute is not None:
            add_chute(spec, st, st.kind_of(rng))
    from .zones import add_zones
    add_zones(spec, rng.zones)       # tape on the carpet, touching nothing
    if rng.sources or rng.sinks:
        from .recycle import zone_tape
        add_zones(spec, zone_tape(rng))     # the floor sources' areas green, the sinks' red
    if rng.apriltags is not None:
        from .apriltags import add_apriltags
        add_apriltags(spec, rng.apriltags)      # visual only, before the balls
    timestep = spec.option.timestep
    # each slot's kind, in ball order: the floor pieces, the robot's slots (Range.piece's kind), the stations' pools
    n_floor = len(rng.floor_balls) if floor_balls else 0
    floor_kinds = (list(rng.floor_kinds) if len(rng.floor_kinds) == len(rng.floor_balls)
                   else [rng.piece_kind] * len(rng.floor_balls))
    turns = rng.floor_turns if len(rng.floor_turns) == len(rng.floor_balls) else None
    kinds = floor_kinds[:n_floor] + [rng.piece_kind] * n_slots
    for st in rng.stations:
        kinds += [st.kind_of(rng).name] * st.pool()
    idea_preloads = idea_preloads or {}
    kinds += [rng.piece_kind] * sum(idea_preloads.values())
    if rng.sources:
        from .recycle import reserve, source_kind
        for s in rng.sources:
            kinds += [source_kind(rng, s)] * reserve(s, n_slots, ideas)
    places = []
    for i in range(n_floor):
        z, quat = rest_pose(rng, kinds[i], None if turns is None else turns[i])
        z += float(rng.floor_heights[i]) if len(rng.floor_heights) == len(rng.floor_balls) else 0.0   # staged up
        places.append(((*(float(c) for c in rng.floor_balls[i]), z), quat, BALL_BITS))
    places += [((*slot_xy(j), PARK_Z), None, PARKED_BITS) for j in range(len(kinds) - n_floor)]
    made: dict[str, dict] = {}
    names = []
    for i, ((pos, quat, bits), kind) in enumerate(zip(places, kinds)):
        name = f"ball.{i}"
        if kind not in made:
            made[kind] = _slot_body(spec, rng, kind, name, timestep)
        how = made[kind]
        b = spec.worldbody.add_body(name=name, pos=[float(c) for c in pos])
        if quat is not None:
            b.quat = quat
        if how["round"]:
            b.mass, b.ipos, b.inertia, b.explicitinertial = how["mass"], [0, 0, 0], list(how["inertia"]), True
            b.add_freejoint(name=name)
            b.add_geom(name=name, density=0, **how["geom"], **how["contact"], **bits)
        else:
            b.mass, b.ipos, b.fullinertia, b.explicitinertial = how["mass"], [0, 0, 0], list(how["inertia"]), True
            b.add_freejoint(name=name)
            for k, geom in enumerate(how["geoms"]):
                b.add_geom(name=f"{name}.{k}", density=0, **geom, rgba=how["rgba"], **how["contact"], **bits)
        names.append(name)
    station_slots, start = {}, n_floor + n_slots
    for st in rng.stations:
        station_slots[st.name] = range(start, start + st.pool())
        start += st.pool()
    idea_slots = {}
    for name, n in idea_preloads.items():
        idea_slots[name] = range(start, start + n)
        start += n
    source_slots = {}
    for s in rng.sources:
        n = reserve(s, n_slots, ideas)
        source_slots[s.name] = range(start, start + n)
        start += n
    soft_names, soft_kinds = _add_soft_pool(spec, rng, kinds, len(kinds) - n_floor)
    return RangeLayout(ball_names=names, n_floor=n_floor, goal_bodies=[g.name for g in rng.goals],
                       robot_slots=range(n_floor, n_floor + n_slots), station_slots=station_slots, kinds=kinds,
                       soft=soft_names, soft_kinds=soft_kinds, idea_slots=idea_slots, source_slots=source_slots)


def _add_soft_pool(spec: mujoco.MjSpec, rng: Range, kinds: list[str], n_parked: int) -> tuple[list[str], list[str]]:
    """The soft pool, after the balls (so the balls' bodies stay consecutive): POOL_SIZE rings for each soft kind
    that has a slot, parked with PARKED_BITS at PARK_Z under the slots after the parked balls' (testrange/soft.py,
    imported only when there is one). Their names and kinds."""
    soft_kinds = [k for k in dict.fromkeys(kinds) if k in rng.kinds and rng.kinds[k].soft]
    if not soft_kinds:
        return [], []
    from .soft import POOL_PREFIX, POOL_SIZE, add_ring
    names, of = [], []
    for kind in soft_kinds:
        for _ in range(POOL_SIZE):
            k = len(names)
            names.append(f"{POOL_PREFIX}.{k}")
            of.append(kind)
            add_ring(spec, names[-1], rng.kinds[kind], (*slot_xy(n_parked + k), PARK_Z), PARKED_BITS)
    return names, of


def kind_piece(rng: Range, name: str) -> Ball | Disc | None:
    """Kind `name`'s Ball or Disc in the world (None for a rigid kind): Range.piece for the kind it is (piece_kind),
    each other ball or disc kind's own."""
    kind = rng.kinds[name] if name in rng.kinds else None
    if name == rng.piece_kind and not isinstance(rng.piece, PieceKind):
        return rng.piece
    return None if kind is None else kind.ball if kind.form == "ball" else kind.disc


def default_tip(kind: PieceKind) -> float:
    """The tip a piece lies at when nothing says: 90 for a flat kind (lying flat), 0 for any other (on its side)."""
    return 90.0 if kind.flat else 0.0


def rest_pose(rng: Range, name: str, turn=None) -> tuple[float, list[float] | None]:
    """A piece of kind `name` set down on the carpet at `turn` (tip_deg, rotation_deg; the kind's default lying when
    None): its center's height and its quaternion (w, x, y, z), None for a ball and for a disc lying flat (unturned:
    body z is a disc's axis)."""
    piece = kind_piece(rng, name)
    if isinstance(piece, Ball):
        return piece.diameter / 2.0, None
    kind = rng.kinds[name]
    tip, rotation = (float(turn[0]), float(turn[1])) if turn is not None else (default_tip(kind), 0.0)
    if isinstance(piece, Disc) and tip == 90.0:
        return piece.height / 2.0, None
    quat = kind.orient(tip, rotation)
    return kind.rest_height(quat), [float(c) for c in quat]


def rigid_contact(kind: PieceKind) -> dict:
    """A rigid piece's geoms' MuJoCo contact keywords: its surface's sliding friction, the ball's torsional and
    rolling friction, a firm contact (RIGID_SOLREF, MuJoCo's default solimp) weighted RIGID_SOLMIX so it governs the
    piece's contacts with every other geom (priority 0)."""
    return {"condim": 6, "friction": [kind.friction, BALL_FRICTION[1], BALL_FRICTION[2]],
            "solref": list(RIGID_SOLREF), "solmix": RIGID_SOLMIX}


def _slot_body(spec: mujoco.MjSpec, rng: Range, name: str, first: str, timestep: float) -> dict:
    """How the slots of kind `name` are built: a ball or disc as one geom ("round"), a rigid piece as its solids,
    each mesh added once (named after the kind's first slot, `first`) and shared by every slot of the kind."""
    piece = kind_piece(rng, name)
    # Its drawn color: the kind's own (a field's `color`), else its form's (pieces.py's BALL_RGBA and the others).
    rgba = [*piece_color(rng.kinds[name]), 1.0]
    if isinstance(piece, Disc):
        r = piece.diameter / 2.0
        return {"round": True, "mass": piece.mass, "inertia": [piece.ixx, piece.ixx, piece.izz],
                "contact": ball_contact(piece, timestep),
                "geom": {"type": mujoco.mjtGeom.mjGEOM_CYLINDER, "size": [r, piece.height / 2.0, 0], "rgba": rgba}}
    if isinstance(piece, Ball):
        r = piece.diameter / 2.0
        return {"round": True, "mass": piece.mass, "inertia": [piece.inertia_factor * piece.mass * r * r] * 3,
                "contact": ball_contact(piece, timestep),
                "geom": {"type": mujoco.mjtGeom.mjGEOM_SPHERE, "size": [r, 0, 0], "rgba": rgba}}
    kind = rng.kinds[name]
    return {"round": False, "mass": kind.mass, "inertia": list(kind.inertia), "contact": rigid_contact(kind),
            "geoms": kind_geoms(spec, kind, first), "rgba": rgba}


def kind_geoms(spec: mujoco.MjSpec, kind: PieceKind, prefix: str) -> list[dict]:
    """A rigid kind's solids as MuJoCo geom keywords in its body frame (the center of mass at the origin): spheres,
    boxes and convex meshes, each mesh added to `spec` once as `<prefix>.mesh.<k>`. The range's slots and the
    bench's pieces are built from this, so the two collide as the same solids."""
    geoms = []
    for k, s in enumerate(kind.solids):
        if s.kind == "mesh":
            mesh = f"{prefix}.mesh.{k}"
            spec.add_mesh(name=mesh, uservert=[float(c) for c in np.asarray(s.vertices, dtype=float).ravel()])
            geoms.append({"type": mujoco.mjtGeom.mjGEOM_MESH, "meshname": mesh})
        elif s.kind == "sphere":
            geoms.append({"type": mujoco.mjtGeom.mjGEOM_SPHERE, "size": [s.size[0], 0, 0], "pos": list(s.pos)})
        else:
            geoms.append({"type": mujoco.mjtGeom.mjGEOM_BOX, "size": list(s.size), "pos": list(s.pos),
                          "quat": list(s.quat)})
    return geoms


def _capacity(cfg: dict) -> int | None:
    """[shooter] hopper capacity (the balls the whole robot holds; a disc shooter's default is DISC_CAPACITY, a piece
    shooter's PIECE_CAPACITY), or None without a [shooter]."""
    from ..parts.model import PartError
    shooter = cfg.get("shooter")
    if shooter is None:
        return None
    from .ballpath import DISC_CAPACITY, PIECE_CAPACITY
    hopper = shooter.get("hopper", {}) if isinstance(shooter, dict) else None
    kind = shooter.get("kind") if isinstance(shooter, dict) else None
    default = DISC_CAPACITY if kind == "disc" else PIECE_CAPACITY if kind == "piece" else 0
    cap = hopper.get("capacity", default) if isinstance(hopper, dict) else None
    if isinstance(cap, bool) or not isinstance(cap, int) or cap < 0:
        raise PartError(i18n.t("{shooter_table} hopper capacity must be a whole number of balls, not {cap}",
                               cap=repr(cap), shooter_table="[shooter]"),
                        fields=(("[shooter]", "hopper.capacity"),))
    return cap


def parse_range_section(cfg: dict, cfg_dir: Path | None) -> RangeSection | None:
    """The config's [range] (None without one), with every mistake a PartError naming the key."""
    from ..parts.model import PartError, model_timestep
    sec = cfg.get("range")
    if sec is None:
        return None
    if not isinstance(sec, dict):
        raise PartError(i18n.t("{range_table} must be a table", range_table="[range]"))
    for k in sec:
        if k not in RANGE_KEYS:
            raise PartError(i18n.t("{range_table}: unknown key {key}; allowed: {range_keys}", key=repr(k),
                                   range_keys=', '.join(RANGE_KEYS), range_table="[range]"))
    ref = sec.get("file")
    if not isinstance(ref, str):
        raise PartError(i18n.t("{range_table} file must be a built-in range's name ({builtin_ranges}) or a path "
                               "relative to the config, not {ref}", builtin_ranges=', '.join(BUILTIN_RANGES),
                               ref=repr(ref), range_table="[range]"))
    ball, piece = sec.get("ball"), sec.get("piece")
    if ball is not None and not isinstance(ball, str):
        raise PartError(i18n.t("{range_table} ball must be a ball preset's name, not {ball}", ball=repr(ball),
                               range_table="[range]"))
    if piece is not None and not isinstance(piece, str):
        raise PartError(i18n.t("{range_table} piece must be a piece or ball preset's name, not {piece}",
                               piece=repr(piece), range_table="[range]"))
    if ball is not None and piece is not None:
        raise PartError(i18n.t("{range_table}: give ball or piece, not both", range_table="[range]"))
    asked = "ball" if ball is not None else "piece" if piece is not None else None
    if is_measurement(ball):   # checked here, so a mistake names the config's [range] and the path as written
        try:
            mf = open_file(ball, Path(cfg_dir) if cfg_dir is not None else Path("."), "[range]", "ball", ("ball",),
                           N_("a ball"))
        except MeasureError as e:
            raise PartError(str(e)) from None
        ball = str(mf.path.resolve())
    try:
        rng = load_range(ref, Path(cfg_dir) if cfg_dir is not None else Path("."), ball, piece)
    except RangeError as e:
        if asked is not None:       # the file's own fault or the piece's: the file read with its own says which
            try:
                load_range(ref, Path(cfg_dir) if cfg_dir is not None else Path("."))
            except RangeError as own:
                raise PartError(f"[range] file: {own}") from None
        raise PartError(f"[range] {asked or 'file'}: {e}") from None
    if "station" in sec:
        try:
            rng = with_overrides(rng, sec["station"])
        except RangeError as e:
            raise PartError(f"[range] station: {e}") from None
    if "source" in sec or "sink" in sec:
        from .recycle import with_zones
        try:
            rng = with_zones(rng, sec.get("source", []), sec.get("sink", []))
        except RangeError as e:
            raise PartError(str(e)) from None
    try:
        seed = check_seed(sec.get("seed", DEFAULT_SEED))
    except ValueError as e:
        raise PartError(f"[range] {e}") from None
    timestep = model_timestep(cfg, MAX_TIMESTEP)
    for name, kind in rng.kinds.items():     # every ball and disc kind's contact; a rigid piece's needs the timestep
        piece = kind_piece(rng, name)
        try:
            if piece is not None:
                check_contact(piece, timestep)
            else:
                check_timestep(timestep)
        except ValueError as e:
            if kind.form == "ball":
                raise PartError(i18n.t("{range_table} ({file}, ball {preset}): {error}", file=rng.path.name,
                                       preset=repr(kind.preset or name), error=e, range_table="[range]")) from None
            raise PartError(i18n.t("{range_table} ({file}, piece {preset}): {error}", file=rng.path.name,
                                   preset=repr(kind.preset or name), error=e, range_table="[range]")) from None
    start = sec.get("start")
    if start is not None:
        if not isinstance(start, str) or start not in rng.starts:
            raise PartError(i18n.t("{range_table} start: {start} isn't a start of range {name}; its starts: {starts}",
                                   start=repr(start), name=repr(rng.name),
                                   starts=', '.join(rng.starts) or i18n.t("none"), range_table="[range]"))
        if cfg.get("robot", {}).get("start_pose") is not None:
            raise PartError(i18n.t("{range_table} start and {robot_table} start_pose both place the robot: give one",
                                   range_table="[range]", robot_table="[robot]"))
    preload = sec.get("preload", 0)
    if isinstance(preload, bool) or not isinstance(preload, int) or preload < 0:
        raise PartError(i18n.t("{range_table} preload must be a whole number of balls (0 or more), not {preload}",
                               preload=repr(preload), range_table="[range]"))
    floor = sec.get("floor_balls", True)
    if not isinstance(floor, bool):
        raise PartError(i18n.t("{range_table} floor_balls must be true or false, not {floor}", floor=repr(floor),
                               range_table="[range]"))
    capacity = _capacity(cfg)
    if preload > 0 and capacity is None:
        raise PartError(i18n.t("{range_table} {preload_setting}: the robot has no {shooter_table} to hold balls; set "
                               "{preload_zero}", range_table="[range]",
                               preload_setting="preload = {}".format(preload), shooter_table="[shooter]",
                               preload_zero="preload = 0"))
    capacity = capacity or 0
    if preload > capacity:
        raise PartError(i18n.t("{range_table} {preload_setting} is more balls than the robot holds ({shooter_table} "
                               "hopper {capacity_setting})", range_table="[range]",
                               preload_setting="preload = {}".format(preload), shooter_table="[shooter]",
                               capacity_setting="capacity = {}".format(capacity)),
                        fields=(("[shooter]", "hopper.capacity"),))
    return RangeSection(range=rng, start=start, preload=preload, floor_balls=floor, capacity=capacity, seed=seed)
