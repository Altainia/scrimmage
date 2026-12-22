"""Snap: put one Bench idea's inlet or outlet box on another idea's box, or on [shooter.intake]'s zone, by changing
only the idea's pos (its attach and rot are kept).

An outlet goes on an inlet and an inlet on an outlet: a ball leaves one idea where the next takes it. The zone counts
as an outlet (an idea's inlet goes on it): it is where the counted path meets a ball. A box on this idea, or on a part
that hangs on it (it would move with it), is no target.

The math, at the start pose: the idea's frame body `<part>.frame` is at x_F turned R_F; our box center c (frame
coordinates) is at x_F + R_F c, the target at T. Moving the frame by d = T - (x_F + R_F c) is a change of pos (in the
attach target's frame, R_mount = R_F R_rot^T) of R_rot R_F^T d, R_rot from the part's rot.
"""

from __future__ import annotations

import mujoco
import numpy as np

from .. import i18n
from ..parts.model import quat_from_rpy

ZONE = "intake"     # the zone's box name in a target


def _ideas(world) -> dict:
    """The robot's Bench idea instances by name, in the robot's order."""
    insts = world.parts.instances if world.parts is not None else []
    return {i.name: i for i in insts if getattr(i.part, "idea_parts", None) is not None}


def _hanging_on(world, name: str) -> set[str]:
    """`name` and every part that hangs on it, directly or through others."""
    insts = world.parts.instances if world.parts is not None else []
    out = {name}
    grew = True
    while grew:
        grew = False
        for i in insts:
            if i.name not in out and isinstance(i.attach, str) and i.attach.split(".", 1)[0] in out:
                out.add(i.name)
                grew = True
    return out


def _zone(world):
    """[shooter.intake]'s zone (testrange.shooter.Intake), or None."""
    rng = getattr(world, "test_range", None)
    cfg = getattr(rng, "shooter_config", None)
    return getattr(cfg, "intake", None)


def _boxes(inst, kind: str) -> dict:
    return inst.part.idea_parts.inlet_boxes if kind == "inlet" else inst.part.idea_parts.outlet_boxes


def label(target: dict) -> str:
    if target["part"] is None:
        return i18n.t("the shooter's intake zone")
    if target["kind"] == "inlet":
        return i18n.t("{part}: inlet {name}", part=target["part"], name=target["box"])
    return i18n.t("{part}: outlet {name}", part=target["part"], name=target["box"])


def targets(world, name: str) -> list[dict]:
    """Where idea `name` can snap: every other idea's inlets then outlets ({part, kind, box, label}), in the robot's
    order, leaving out `name` and the parts that hang on it; then the intake zone ({part: None, kind: "outlet",
    box: "intake"}) when there is one and it doesn't ride on those."""
    mine = _hanging_on(world, name)
    out = []
    for inst in _ideas(world).values():
        if inst.name in mine:
            continue
        for kind in ("inlet", "outlet"):
            for box in _boxes(inst, kind):
                out.append({"part": inst.name, "kind": kind, "box": box})
    zone = _zone(world)
    if zone is not None and zone.body.split(".", 1)[0] not in mine:
        out.append({"part": None, "kind": "outlet", "box": ZONE})
    for t in out:
        t["label"] = label(t)
    return out


def _center(d, frame: int, lo, hi) -> np.ndarray:
    return d.xpos[frame] + d.xmat[frame].reshape(3, 3) @ ((np.asarray(lo, float) + np.asarray(hi, float)) / 2.0)


def snapped_pos(world, doc_part: dict, mine: tuple[str, str] | None, target: dict) -> list[float]:
    """The pos that puts the box `mine` ((kind, name); None: our first box of the kind that meets the target) of the
    idea `doc_part` (its [[part]] table: name, pos, rot) on `target` ({part, kind, box}; part None: the intake zone),
    rounded to 1e-6 m. A ValueError says why a target or box is refused."""
    name = doc_part.get("name")
    ideas = _ideas(world)
    if name not in ideas:
        raise ValueError(i18n.t("only a Bench idea part snaps; {name} isn't one", name=repr(name)))
    if not isinstance(target, dict):
        raise ValueError(i18n.t("{target} must be another idea's inlet or outlet, or the shooter's intake zone",
                                target="target"))
    t_part, t_kind, t_box = target.get("part"), target.get("kind"), target.get("box")
    if t_kind not in ("inlet", "outlet"):
        raise ValueError(i18n.t("{target} {kind} must be {inlet} or {outlet}", target="target", kind=repr(t_kind),
                                inlet="inlet", outlet="outlet"))
    if t_part is not None and t_part in _hanging_on(world, name):
        raise ValueError(i18n.t("{target} is on {name} or hangs on it, so it would move with it; snap to "
                                "another idea's box", target=repr(t_part), name=repr(name)))
    m = world.model
    d = mujoco.MjData(m)
    mujoco.mj_kinematics(m, d)
    if t_part is None:
        zone = _zone(world)
        if zone is None or t_kind != "outlet" or t_box != ZONE:
            raise ValueError(i18n.t("the robot has no {intake_table} zone to snap to", intake_table="[shooter.intake]"))
        if zone.body.split(".", 1)[0] in _hanging_on(world, name):
            raise ValueError(i18n.t("the intake zone rides on {name} or a part on it, so it would move with it",
                                    name=repr(name)))
        b = m.body(zone.body).id
        T = d.xpos[b] + d.xmat[b].reshape(3, 3) @ np.asarray(zone.center, float)
    else:
        other = ideas.get(t_part)
        if other is None:
            raise ValueError(i18n.t("{target} isn't a Bench idea part of this robot", target=repr(t_part)))
        boxes = _boxes(other, t_kind)
        if t_box not in boxes:
            raise ValueError(i18n.t("{target} has no {kind} {box}", target=repr(t_part), kind=t_kind,
                                    box=repr(t_box)))
        T = _center(d, m.body(f"{t_part}.frame").id, *boxes[t_box])
    want = "outlet" if t_kind == "inlet" else "inlet"
    inst = ideas[name]
    ours = _boxes(inst, want)
    if mine is None:
        if not ours:
            raise ValueError(i18n.t("{name} has no {kind} to put there", name=repr(name), kind=want))
        mine = (want, next(iter(ours)))
    kind, box = mine
    if kind != want:
        raise ValueError(i18n.t("an outlet goes on an inlet and an inlet on an outlet: our {kind} {box} can't go on "
                                "the target's {target_kind}", kind=kind, box=repr(box), target_kind=t_kind))
    if box not in ours:
        raise ValueError(i18n.t("{name} has no {kind} {box}", name=repr(name), kind=kind, box=repr(box)))
    f = m.body(f"{name}.frame").id
    d_move = T - _center(d, f, *ours[box])
    R_F = d.xmat[f].reshape(3, 3)
    q = np.asarray(quat_from_rpy(doc_part.get("rot", [0.0, 0.0, 0.0])), float)
    R_rot = np.zeros(9)
    mujoco.mju_quat2Mat(R_rot, q)
    pos = np.asarray(doc_part.get("pos", [0.0, 0.0, 0.0]), float) + R_rot.reshape(3, 3) @ R_F.T @ d_move
    return [round(float(v), 6) + 0.0 for v in pos]
