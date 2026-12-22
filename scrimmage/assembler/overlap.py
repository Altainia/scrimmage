"""A Bench idea's shapes inside another part's geometry: a ball can be caught there (plan decision 11).

At the start pose each idea shape geom (contype 8, conaffinity 0: it touches nothing natively) is tried against every
other robot geom that collides natively (contype or conaffinity non-zero) or is another idea's shape, leaving out its
own part's geoms. A world box test first, then mujoco.mj_geomDistance: deeper than DEPTH is inside (so a flush
mounting face doesn't warn). One warning per pair of parts, on the idea's tree row (field `<idea>/overlap`; of two
ideas, the one first in the robot), naming the first pair of geoms found."""

from __future__ import annotations

import mujoco
import numpy as np

from .. import i18n
from .snap import _ideas
from .validate import FieldError

DEPTH = 0.002   # m: a geom this far or less into another is a mounting face, not a place a ball can be caught


def _world_boxes(m, d) -> tuple[np.ndarray, np.ndarray]:
    """Every geom's box in world coordinates (lo, hi), from its own box m.geom_aabb (center, half size)."""
    c, half = m.geom_aabb[:, :3], m.geom_aabb[:, 3:]
    R = d.geom_xmat.reshape(-1, 3, 3)
    center = d.geom_xpos + np.einsum("gij,gj->gi", R, c)
    ext = np.einsum("gij,gj->gi", np.abs(R), half)
    return center - ext, center + ext


def _name_in(m, g: int, part: str) -> str:
    """A robot geom's name without its part's prefix; an unnamed geom goes by its body's name."""
    for name in (m.geom(g).name, m.body(m.geom_bodyid[g]).name):
        if name:
            return name[len(part) + 1:] if name.startswith(part + ".") else name
    return str(g)


def idea_overlaps(world) -> list[FieldError]:
    """The warnings of the robot's idea shapes inside other parts ([] for a robot without a Bench idea)."""
    ideas = _ideas(world) if getattr(world, "parts", None) is not None else {}
    if not ideas:
        return []
    m = world.model
    d = mujoco.MjData(m)
    mujoco.mj_kinematics(m, d)
    parts = {i.name for i in world.parts.instances}
    root = m.body_rootid[m.body(world.parts.robot_body).id]
    shape = {}            # idea shape geom -> (its part, its shape's name)
    for name, inst in ideas.items():
        for g, s in inst.part.idea_parts.shape_of_geom.items():
            shape[m.geom(f"{name}.{g}").id] = (name, s)
    others = {}           # every geom an idea shape may be inside -> its part
    for g in range(m.ngeom):
        b = m.geom_bodyid[g]
        if m.body_rootid[b] != root:
            continue
        part = m.body(b).name.split(".", 1)[0]
        if part in parts and (g in shape or m.geom_contype[g] or m.geom_conaffinity[g]):
            others[g] = part
    lo, hi = _world_boxes(m, d)
    order = {i.name: k for k, i in enumerate(world.parts.instances)}
    found, out = set(), []
    for g1, (p1, s1) in shape.items():
        for g2, p2 in others.items():
            pair = frozenset((p1, p2))
            if p2 == p1 or pair in found:
                continue
            if np.any(lo[g1] > hi[g2]) or np.any(lo[g2] > hi[g1]):
                continue
            if mujoco.mj_geomDistance(m, d, g1, g2, 0.0, None) >= -DEPTH:
                continue
            found.add(pair)
            idea, geom = p1, g1
            if g2 in shape and order[p2] < order[p1]:        # two ideas: the warning goes on the first
                idea, geom = p2, g2
            other, other_geom = (p2, g2) if idea == p1 else (p1, g1)
            what = shape[other_geom][1] if other_geom in shape else _name_in(m, other_geom, other)
            out.append(FieldError(f"{idea}/overlap", i18n.t(
                "{part}'s {shape} is inside {other}'s {geom}: a ball can be caught there",
                part=idea, shape=shape[geom][1], other=other, geom=what), code="overlap"))
    out.sort(key=lambda w: order[w.field.split("/", 1)[0]])
    return out
