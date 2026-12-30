"""Bench ideas on a robot (`[[part]] bench = ...`, docs/reference/parts.md "Bench ideas"): the range's balls touch each idea's
shapes through the Bench's own squishy law (bench/squishy.py), once per World step before mj_step.

An idea's geoms touch nothing natively (bench/build.py IDEA_BITS); ball on ball stays MuJoCo's (the range's law).
`IdeaContacts.step` runs only when some in-play ball is inside the idea's reach, tested on the positions of the
step before (a broadphase: the box around its shapes, inlets and outlets, grown by a ball diameter and REACH), so an
idea with no ball near costs that test alone. A ball is in the idea (IdeaWatch) while its center is within one ball
diameter of that box, so a ball resting on the idea's top plate is in it and a floor ball beside the robot is not. The
forces go into the balls' rows of xfrc_applied, which the range's Balls zeroes at the next step (mark_forced); the
reactions go into qfrc_applied through mj_applyFT onto the idea's bodies, so the robot feels them."""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

import mujoco
import numpy as np

from .. import i18n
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


REACH = 0.1   # m past a ball diameter from the idea's box: the broadphase's slack for a fast ball (0.1 m in a step)


class _Built:
    def __init__(self, model, layout):
        self.model, self.layout = model, layout


class IdeaContacts:
    """One idea on the robot: part `name`, its Bench `idea`, its IdeaParts `parts` (names before the part prefix)."""

    def __init__(self, m: mujoco.MjModel, name: str, idea, parts, balls, slots: np.ndarray):
        self.name = name
        self.cost_s = 0.0     # the wall seconds inside the law's apply (the ball contacts), summed over the run
        self.idea, self.parts = idea, parts
        self.frame = m.body(f"{name}.frame").id
        self.slots = np.asarray(slots, dtype=int)        # the range ball slots this idea's law acts on
        self.balls = balls
        dia = 2.0 * float(balls.radius[self.slots[0]]) if len(self.slots) else 0.0
        blo, bhi = (np.asarray(v, float) for v in parts.box)
        self.in_lo, self.in_hi = blo - dia, bhi + dia     # a ball centered in here is in the idea (IdeaWatch)
        self.layout = IdeaLayout(
            shape_of_geom={m.geom(f"{name}.{g}").id: s for g, s in parts.shape_of_geom.items()},
            piece_bodies=[int(b) for b in balls.bodies[self.slots]],
            piece_geoms=[int(g) for g in balls.geoms[self.slots]],
            piece_qvel=[int(v) for v in balls._v[self.slots, 0]],
            bounds=(blo - dia - REACH, bhi + dia + REACH),
            cad_wheels=parts.cad_wheels, cad_material=parts.cad_material,
            belts={m.geom(f"{name}.{g}").id: belt for g, belt in parts.belts.items()},
            shaft_dof={j: int(m.joint(f"{name}.{j}").dofadr[0]) for j in parts.shaft_bodies.values()})
        if self.layout.belts:
            m.flg_surfacevel = True   # the compiler sets it only for a nonzero surfacevel; a belt starts at zero
        self.law = SquishyContacts(_Built(m, self.layout), idea, frame_body=self.frame, ball_pairs=False)
        self.lo, self.hi = self.layout.bounds
        self._bodies = np.array(self.layout.piece_bodies, dtype=int)

    def inside(self, d: mujoco.MjData) -> np.ndarray:
        """The slots (indices into `self.slots`) whose ball center is inside the idea's reach, in the frame's
        coordinates, at the positions `d` holds now."""
        c = (d.xpos[self._bodies] - d.xpos[self.frame]) @ d.xmat[self.frame].reshape(3, 3)
        return np.flatnonzero(np.all((c >= self.lo) & (c <= self.hi), axis=1))

    def step(self, m: mujoco.MjModel, d: mujoco.MjData) -> None:
        """This step's belts and contacts; call it in the range's before_physics, after the balls' own forces."""
        if self.layout.belts:
            set_belt_speeds(m, d, self.layout)
        if not len(self.inside(d)):
            return
        t0 = time.perf_counter()
        self.law.apply(d)
        self.cost_s += time.perf_counter() - t0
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


# the face a ball crossed, by the larger overshoot: past lo in x, y, z, then past hi (the part's +x is its front, +y
# its left, +z its top)
SIDES = ("back", "right", "bottom", "front", "left", "top")
TURNING = 0.5 * 2.0 * math.pi   # rad/s: a shaft turning faster than 0.5 rps drives what it touches


def _left_words(part: str, side: str, t_s: float, lang=None) -> str:
    at = f"{t_s:.2f}"
    if side == "top":
        return i18n.t("a ball left {part} over its top, not through its outlet, at {t} s", part=part, t=at, lang=lang)
    if side == "bottom":
        return i18n.t("a ball left {part} through its bottom, not through its outlet, at {t} s", part=part, t=at,
                      lang=lang)
    if side == "front":
        return i18n.t("a ball left {part} out its front, not through its outlet, at {t} s", part=part, t=at, lang=lang)
    if side == "back":
        return i18n.t("a ball left {part} out its back, not through its outlet, at {t} s", part=part, t=at, lang=lang)
    if side == "left":
        return i18n.t("a ball left {part} out its left side, not through its outlet, at {t} s", part=part, t=at,
                      lang=lang)
    return i18n.t("a ball left {part} out its right side, not through its outlet, at {t} s", part=part, t=at,
                  lang=lang)


class IdeaWatch:
    """One idea's tallies of the balls inside it, each World step after mj_step (the range's after_physics).

    A ball in play whose center is within one ball diameter of the idea's box (the frame's coordinates) is held by it (its log's
    `held_by`; counts() reads it as held), unless another idea whose bounds it is also in holds it: one idea at a
    time holds a ball, and only that idea lets go of it (claim() hands it to the next one). A center entering an outlet box records the exit (`idea_outlet`, the time
    and the speed): from then the ball has left through the outlet and is no longer held, though it stays in the
    tallies, with no note, until it leaves the bounds (not at an intake idea's hand-off outlet, `handoff_outlet`:
    a ball there is the counted path's or waits there, held). Leaving the bounds without that is noted with the side
    it left by. A ball that stays within the idea's `jam_distance` for its `jam_time` is jammed only while a shaft with a wheel within JAM_NEAR of it turns
    faster than 0.5 rps, noted once per stall (not while the counted path refuses the idea's outlet: that is a wait,
    noted once per episode by `path_refused`); beside stopped rollers it is held, with no note. None of this changes
    a ball's state: the robot code may turn the rollers back. A ball that leaves play (the range's intake collects
    it, it scores) leaves the tallies with no note."""

    def __init__(self, m: mujoco.MjModel, contacts: IdeaContacts):
        from ..bench.report import JAM_NEAR
        self.c = contacts
        self.name = contacts.name
        self.jam_near = JAM_NEAR
        run = contacts.idea.run
        self.jam_time, self.jam_distance = run.jam_time, run.jam_distance
        self.outlets = list(contacts.parts.outlet_boxes.items())
        # an intake idea's hand-off outlet (RangeRuntime sets it): a ball there is the counted path's to collect, or
        # waits there refused, so it stays held
        self.handoff_outlet: str | None = None
        wheel_names = {w.name for w in contacts.idea.wheels} | set(contacts.parts.cad_wheels)
        lay = contacts.layout
        self.shapes = list(lay.shape_of_geom.items())
        self.wheels = [(g, int(m.body_dofadr[m.geom_bodyid[g]])) for g, s in self.shapes
                       if s in wheel_names and m.body_dofnum[m.geom_bodyid[g]]]
        self.reset()

    def reset(self) -> None:
        n = len(self.c.slots)
        self.inside = np.zeros(n, dtype=bool)
        self.through = np.zeros(n, dtype=bool)     # its center entered an outlet box this time inside
        self.gone = np.zeros(n, dtype=bool)        # ... one other than the hand-off outlet: it left, no longer held
        self.anchor = np.zeros((n, 3))              # where it was when it last moved jam_distance (frame coordinates)
        self.anchor_t = np.zeros(n)
        self.jam_noted = np.zeros(n, dtype=bool)
        self._notes: list[tuple] = []               # ("left", side, t), ("jam", shape, t) or ("waiting", "full", t)
        self._refused = False                       # a wait episode is on: the counted path refused a ball here
        self.exits: list[tuple[int, str]] = []      # the last update's (ball, outlet) for each center that entered one

    def update(self, m: mujoco.MjModel, d: mujoco.MjData, balls) -> None:
        slots, t_s = self.c.slots, float(d.time)
        self.exits = []
        f = self.c.frame
        R = d.xmat[f].reshape(3, 3)
        c = (d.xpos[balls.bodies[slots]] - d.xpos[f]) @ R
        lo, hi = self.c.in_lo, self.c.in_hi
        play = balls.field[slots]
        now = play & np.all((c >= lo) & (c <= hi), axis=1)
        for k in np.flatnonzero(now | self.inside).tolist():
            i = int(slots[k])
            log = balls.log[i]
            if not now[k]:      # out of the bounds, or out of play
                if play[k] and not self.through[k]:
                    over = np.concatenate([lo - c[k], c[k] - hi])   # how far past each face: back, front, ...
                    self._notes.append(("left", SIDES[int(np.argmax(over))], t_s))
                self.inside[k] = False
                if log.held_by == self.name:    # another idea may hold it now (bounds that overlap)
                    log.held_by = None
                continue
            if not self.inside[k]:   # it came in
                self.inside[k], self.through[k], self.gone[k], self.jam_noted[k] = True, False, False, False
                self.anchor[k], self.anchor_t[k] = c[k], t_s
                log.idea_in_t = t_s
                if log.held_by is None:    # held by one idea at a time: the first whose bounds it is in
                    log.held_by = self.name
            if not self.through[k]:
                for name, (blo, bhi) in self.outlets:
                    if np.all((c[k] >= blo) & (c[k] <= bhi)):
                        self.through[k] = True
                        log.idea_outlet, log.idea_out_t = name, t_s
                        if name != self.handoff_outlet:     # it left through the outlet: no longer held, though inside
                            self.gone[k] = True
                            if log.held_by == self.name:
                                log.held_by = None
                        log.idea_exit_speed = float(np.linalg.norm(d.qvel[balls._v[i, :3]]))
                        self.exits.append((i, name))
                        break
            if math.dist(c[k], self.anchor[k]) > self.jam_distance:
                self.anchor[k], self.anchor_t[k], self.jam_noted[k] = c[k], t_s, False
            elif t_s - self.anchor_t[k] >= self.jam_time and not self.jam_noted[k]:
                at = self._driven_at(m, d, int(balls.geoms[i]))
                if at is not None:
                    self.jam_noted[k] = True
                    self._notes.append(("jam", at, t_s))

    def claim(self, balls) -> None:
        """Hold each in-play ball inside this idea (not gone through an outlet) that no idea holds: one another idea
        let go of while it is in this one's bounds too (ideas placed outlet to inlet). Call it on every watch after
        all of them have updated."""
        for k in np.flatnonzero(self.inside & ~self.gone & balls.field[self.c.slots]).tolist():
            log = balls.log[int(self.c.slots[k])]
            if log.held_by is None:
                log.held_by = self.name

    def path_refused(self, refused: bool, t_s: float) -> None:
        """Call each step on an intake idea's watch, right after the counted path's `collect()`: `refused` is True while
        a ball sits in the idea's outlet box and the path is full. A False-to-True edge notes the wait once, with its
        start time. While it holds, no ball in the idea is jammed: each one's stall clock restarts."""
        if refused and not self._refused:
            self._notes.append(("waiting", "full", t_s))
        self._refused = refused
        if refused:
            self.anchor_t[self.inside] = t_s

    def _driven_at(self, m, d, ball_geom: int) -> str | None:
        """The shape nearest the ball when a shaft with a wheel within JAM_NEAR of it is turning, else None."""
        if not any(abs(d.qvel[dof]) > TURNING and mujoco.mj_geomDistance(m, d, ball_geom, g, self.jam_near, None)
                   < self.jam_near for g, dof in self.wheels):
            return None
        best, name = self.jam_near, None
        for g, shape in self.shapes:
            dist = mujoco.mj_geomDistance(m, d, ball_geom, g, self.jam_near, None)
            if dist < best:
                best, name = dist, shape
        return name

    def held(self) -> int:
        """The in-play balls this idea holds (their log's held_by names it): inside it and not gone through an
        outlet (one the range's intake took this step is the path's; one waiting at an intake idea's hand-off outlet is
        held). A ball inside two ideas' bounds is held by one of them only, so the ideas' held() never count a ball
        twice."""
        b, slots = self.c.balls, self.c.slots
        return sum(1 for i in slots[self.inside & b.field[slots]].tolist() if b.log[int(i)].held_by == self.name)

    def notes(self, lang=None) -> list[str]:
        out = []
        for kind, what, t_s in self._notes:
            if kind == "left":
                out.append(_left_words(self.name, what, t_s, lang))
            elif kind == "waiting":
                out.append(i18n.t("{part}: a ball is waiting at its outlet at {t} s; the hopper is full",
                                  part=self.name, t=f"{t_s:.2f}", lang=lang))
            else:
                out.append(i18n.t("{part}: a ball jammed at {shape} at {t} s", part=self.name, shape=what,
                                  t=f"{t_s:.2f}", lang=lang))
        return out


def inlet_release(m: mujoco.MjModel, d: mujoco.MjData, frame: int, center: np.ndarray,
                  velocity: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Where a ball enters at an inlet whose center is `center` (the frame body's coordinates), and its velocity:
    the frame's own motion at that point plus `velocity` turned with the frame (both in the world)."""
    R = d.xmat[frame].reshape(3, 3)
    at = d.xpos[frame] + R @ center
    v6 = np.zeros(6)   # the frame's own motion at the inlet: angular, then linear at its origin (world frame)
    mujoco.mj_objectVelocity(m, d, mujoco.mjtObj.mjOBJ_BODY, frame, v6, 0)
    return at, v6[3:] + np.cross(v6[:3], at - d.xpos[frame]) + R @ velocity


class IdeaPreload:
    """A Bench idea part's `preload = N`: at reset its N slots wait, and one by one each enters at the idea's first
    inlet's center, with that inlet's velocity and spin (turned with the frame; no spreads), as soon as no in-play
    ball's center is within one ball diameter of that center. Call `step` before the contacts each World step."""
    WAIT_NOTE = 1.0     # s an inlet stays blocked before the balls still waiting are noted

    def __init__(self, name: str, idea, frame: int, slots: range, balls):
        self.name, self.frame, self.slots, self.balls = name, frame, list(slots), balls
        inlet = idea.inlets[0]
        self.center = np.asarray(inlet.center, float)
        self.velocity = np.asarray(inlet.velocity, float)
        self.spin = np.asarray(inlet.spin, float)
        self.diameter = 2.0 * float(balls.radius[self.slots[0]]) if self.slots else 0.0
        self.reset(0.0)

    def reset(self, t_s: float) -> None:
        self.waiting = list(self.slots)
        self.since = t_s           # when the inlet last took a ball (or the reset)

    def step(self, m: mujoco.MjModel, d: mujoco.MjData) -> int | None:
        """The ball that entered at the inlet this step, or None."""
        if not self.waiting:
            return None
        R = d.xmat[self.frame].reshape(3, 3)
        at = d.xpos[self.frame] + R @ self.center
        balls = self.balls
        play = np.flatnonzero(balls.field)
        if len(play) and np.min(np.linalg.norm(balls._qpos[play, :3] - at, axis=1)) < self.diameter:
            return None
        i = self.waiting.pop(0)
        at, vel = inlet_release(m, d, self.frame, self.center, self.velocity)
        from .build import BALL_BITS
        balls.place(i, at, vel, R @ self.spin, BALL_BITS)
        self.since = float(d.time)
        return i

    def notes(self, t_s: float, lang=None) -> list[str]:
        if not self.waiting or t_s - self.since < self.WAIT_NOTE:
            return []
        return [i18n.t("{part}: {n} of {total} preloaded balls are still waiting at its inlet", part=self.name,
                       n=len(self.waiting), total=len(self.slots), lang=lang)]
