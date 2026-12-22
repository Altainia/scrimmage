"""Bench ideas on a robot (`[[part]] bench = ...`, docs/parts.md "Bench ideas"): the range's balls touch each idea's
shapes through the Bench's own squishy law (bench/squishy.py), once per World step before mj_step.

An idea's geoms touch nothing natively (bench/build.py IDEA_BITS); ball on ball stays MuJoCo's (the range's law).
`IdeaContacts.step` runs only when some in-play ball is inside the idea's bounds, tested on the positions of the
step before (a broadphase: the bounds carry BOUNDS_MARGIN), so an idea with no ball near costs that test alone. The
forces go into the balls' rows of xfrc_applied, which the range's Balls zeroes at the next step (mark_forced); the
reactions go into qfrc_applied through mj_applyFT onto the idea's bodies, so the robot feels them."""
from __future__ import annotations

from dataclasses import dataclass, field

import mujoco
import numpy as np

from ..bench.build import set_belt_speeds
from ..bench.squishy import SquishyContacts


@dataclass
class IdeaLayout:
    """SquishyContacts' view of one idea in the World (BenchLayout's fields it reads), ids in the World's model."""
    shape_of_geom: dict[int, str]
    piece_bodies: list[int]
    piece_geoms: list[int]
    piece_qvel: list[int]
    bounds: tuple[np.ndarray, np.ndarray]           # in the frame body's coordinates
    cad_wheels: dict = field(default_factory=dict)
    cad_material: dict = field(default_factory=dict)
    belts: dict[int, tuple[str, float]] = field(default_factory=dict)   # geom -> (shaft joint, pulley radius)
    shaft_dof: dict[str, int] = field(default_factory=dict)             # shaft joint (unprefixed) -> its dof


class _Built:
    def __init__(self, model, layout):
        self.model, self.layout = model, layout


class IdeaContacts:
    """One idea on the robot: part `name`, its Bench `idea`, its IdeaParts `parts` (names before the part prefix)."""

    def __init__(self, m: mujoco.MjModel, name: str, idea, parts, balls, slots: np.ndarray):
        self.name = name
        self.idea, self.parts = idea, parts
        self.frame = m.body(f"{name}.frame").id
        self.slots = np.asarray(slots, dtype=int)        # the range ball slots this idea's law acts on
        self.balls = balls
        self.layout = IdeaLayout(
            shape_of_geom={m.geom(f"{name}.{g}").id: s for g, s in parts.shape_of_geom.items()},
            piece_bodies=[int(b) for b in balls.bodies[self.slots]],
            piece_geoms=[int(g) for g in balls.geoms[self.slots]],
            piece_qvel=[int(v) for v in balls._v[self.slots, 0]],
            bounds=(np.asarray(parts.bounds[0], float), np.asarray(parts.bounds[1], float)),
            cad_wheels=parts.cad_wheels, cad_material=parts.cad_material,
            belts={m.geom(f"{name}.{g}").id: belt for g, belt in parts.belts.items()},
            shaft_dof={j: int(m.joint(f"{name}.{j}").dofadr[0]) for j in parts.shaft_bodies.values()})
        if self.layout.belts:
            m.flg_surfacevel = True   # the compiler sets it only for a nonzero surfacevel; a belt starts at zero
        self.law = SquishyContacts(_Built(m, self.layout), idea, frame_body=self.frame, ball_pairs=False)
        self.lo, self.hi = self.layout.bounds
        self._bodies = np.array(self.layout.piece_bodies, dtype=int)

    def inside(self, d: mujoco.MjData) -> np.ndarray:
        """The slots (indices into `self.slots`) whose ball center is inside the idea's bounds, in the frame's
        coordinates, at the positions `d` holds now."""
        c = (d.xpos[self._bodies] - d.xpos[self.frame]) @ d.xmat[self.frame].reshape(3, 3)
        return np.flatnonzero(np.all((c >= self.lo) & (c <= self.hi), axis=1))

    def step(self, m: mujoco.MjModel, d: mujoco.MjData) -> None:
        """This step's belts and contacts; call it in the range's before_physics, after the balls' own forces."""
        if self.layout.belts:
            set_belt_speeds(m, d, self.layout)
        if not len(self.inside(d)):
            return
        self.law.apply(d)
        touched = sorted({t.piece for t in self.law.touches})
        if touched:
            self.balls.mark_forced(self.slots[touched])


def idea_contacts(world, built, balls, rng) -> list[IdeaContacts]:
    """One IdeaContacts per bench part of `built` (parts/assemble.py Built), on the range's balls of its ball
    kind (parts/bench_part.py check_ball made sure that is the idea's ball)."""
    out = []
    kind = rng.piece_kind
    slots = np.array([i for i, k in enumerate(built.layout.kinds) if k == kind], dtype=int) \
        if built.layout.kinds else np.arange(balls.n)
    for inst in built.instances:
        if inst.part.idea is not None:
            out.append(IdeaContacts(world.model, inst.name, inst.part.idea, inst.part.idea_parts, balls, slots))
    return out
