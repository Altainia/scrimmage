"""A goal's exits at run time: a piece a goal with `[[goal.exit]]`s scored comes back out into play (the 2026 HUB
sends its FUEL back into the NEUTRAL ZONE through four exits).

    [[goal.exit]]
    pos = [0.675, 0.418, -1.012]   # the piece's center as it leaves, in the goal's frame (as a [[goal.plate]]'s pos:
                                   # from the opening's center at the rim, +x along heading_deg, z up), m
    heading_deg = 29.7             # the way it leaves, about z, in the goal's frame (default 0: along its +x)
    pitch_deg = 21.0               # down from horizontal, -90 to 90 (default 0)
    speed = 1.5                    # m/s along that direction (default 0: it is only set down there)
    delay = 1.0                    # s from scoring to coming out (default 0)

The scoring step (Balls.after_step) parks the piece `scored`, as a goal without exits does; `see` then gives it the
goal's next exit, the goal's exits taking turns in their order (the first piece the goal scores leaves by its first
exit, the next by its second, and so on round: deterministic, and an even share for each), and keeps it off the
[[source]]s' pool (it isn't out of play for good). `step`, before the physics step, lets out every piece whose exit's
delay since it scored has passed, in the order they are due: it starts a new life (Balls.restart_log, origin "exit"),
so its earlier one keeps its goal and scored time for the points, and is placed at the exit moving along it, no spin,
with BALL_BITS. A piece waits, still parked, while its exit is blocked: another piece in play nearer the release point
than their two radii, or a solid it would collide with within recycle.GAP of it there (a robot backed up against the
exit; recycle.touches). A reset empties every goal.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import mujoco
import numpy as np

from .balls import Balls
from .build import BALL_BITS
from .recycle import solids, touches
from .spec import Range

EPS = 1e-6      # s: a piece due within this of now is due now (the step clock's rounding)


@dataclass
class Released:
    """One piece let out of an exit."""
    ball: int
    goal: str
    exit: int                                   # the exit's index in the goal's [[goal.exit]]s
    t: float                                    # sim time it was let out
    release: tuple[float, float, float]         # where it was put (m)
    velocity: tuple[float, float, float]        # its velocity then (m/s)


class Exits:
    def __init__(self, balls: Balls, rng: Range):
        self.balls = balls
        self.goals = {g.name: g for g in rng.goals if g.exits}
        # each exit's release point and velocity in the world, per goal
        self._ways = {name: [self._way(g, e) for e in g.exits] for name, g in self.goals.items()}
        self._solids = solids(balls)
        self.reset()

    @staticmethod
    def _way(goal, e) -> tuple[np.ndarray, np.ndarray]:
        h, p = math.radians(e.heading_deg), math.radians(e.pitch_deg)
        local = np.array([math.cos(p) * math.cos(h), math.cos(p) * math.sin(h), -math.sin(p)])
        return goal.to_world(np.array(e.pos, dtype=float)), e.speed * (goal.rotation() @ local)

    def reset(self) -> None:
        """Every goal empty and its turns back to its first exit. Call it after Balls.clear()."""
        self._turn = {name: 0 for name in self.goals}
        self._queue: list[tuple[float, int, int, str, int]] = []   # (due, order, ball, goal, exit)
        self._order = 0
        self.released: list[Released] = []

    # ------------------------------------------------------------------------------------------------ each step

    def see(self, events: list[tuple[int, str]]) -> None:
        """After the scoring step (Balls.after_step's events): each piece a goal with exits scored waits for its turn
        at the goal's next exit, off the sources' pool."""
        b = self.balls
        for i, what in events:
            if what != "scored":
                continue
            log = b.log[i]
            goal = self.goals.get(log.goal)
            if goal is None:
                continue
            k = self._turn[goal.name]
            self._turn[goal.name] = (k + 1) % len(goal.exits)
            self._queue.append((log.scored_t + goal.exits[k].delay, self._order, i, goal.name, k))
            self._order += 1
            if b.left_play is not None and i in b.left_play:
                b.left_play.remove(i)
        self._queue.sort()

    def step(self, t: float) -> list[Released]:
        """Before the physics step at sim time `t`: let out every piece that is due and whose exit is clear."""
        if not self._queue or self._queue[0][0] > t + EPS:
            return []
        b = self.balls
        mujoco.mj_kinematics(b.model, b.data)       # the solids where they are now (after a step: where it began)
        out: list[Released] = []
        waiting = []
        for item in self._queue:
            due, _, i, name, k = item
            if due > t + EPS:
                waiting.append(item)
                continue
            pos, v = self._ways[name][k]
            if self._blocked(i, pos):
                waiting.append(item)
                continue
            b.restart_log(i, origin="exit")
            b.place(i, pos, v, (0.0, 0.0, 0.0), BALL_BITS)
            r = Released(ball=int(i), goal=name, exit=k, t=float(t), release=tuple(float(c) for c in pos),
                         velocity=tuple(float(c) for c in v))
            self.released.append(r)
            out.append(r)
        self._queue = waiting
        return out

    def _blocked(self, i: int, pos: np.ndarray) -> bool:
        b = self.balls
        f = np.flatnonzero(b.field)
        if len(f) and (np.linalg.norm(b._qpos[f, :3] - pos, axis=1) < b.radius[f] + b.radius[i]).any():
            return True
        return touches(b, self._solids, i, pos, np.array([1.0, 0.0, 0.0, 0.0]), float(b.radius[i]))

    def waiting(self) -> int:
        """Pieces inside the goals now, waiting to come out."""
        return len(self._queue)
