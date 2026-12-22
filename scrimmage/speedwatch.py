"""What a slow live session with Bench ideas spends its time on (the Drive tab's slower-than-real-time line).

Over a window of wall time it compares three costs: each idea's ball contacts (`contacts`, named by its part), the
rest of World.step (`physics`) and the rest of the wall time (`rest`: the robot program and the app), less the time the pacing waited (World.idle_s,
world.idle_sleep): waiting isn't a cost. It is slow when
the simulated time fell below SLOW of the chosen speed (max speed counts as 1), or, in a real-time session, when the
bridge skipped ahead within the window. Only a robot with Bench ideas has a watch (World.timed)."""
from __future__ import annotations

import collections
from dataclasses import dataclass

WINDOW = 1.0   # s of wall time (the Drive tab's RTF_WINDOW)
SLOW = 0.95    # below this share of the chosen speed is slow: it absorbs the jitter of the state messages


@dataclass(frozen=True)
class _Sample:
    wall: float
    sim: float
    skipped: float
    step: float
    idle: float
    ideas: tuple[float, ...]


class SpeedWatch:
    def __init__(self, world) -> None:
        self._world = world
        self._names = [idea.name for idea in world.test_range.ideas]
        self._samples: collections.deque[_Sample] = collections.deque()

    @classmethod
    def for_world(cls, world) -> SpeedWatch | None:
        return cls(world) if getattr(world, "timed", False) else None

    def sample(self, wall: float, sim: float, skipped: float) -> None:
        w = self._world
        self._samples.append(_Sample(wall, sim, skipped, w.step_cost_s, w.idle_s,
                                     tuple(idea.cost_s for idea in w.test_range.ideas)))
        while len(self._samples) > 2 and self._samples[0].wall < wall - WINDOW:
            self._samples.popleft()

    def reset(self) -> None:
        self._samples.clear()

    def slow(self, speed: float | None, realtime: bool) -> dict | None:
        if len(self._samples) < 2:
            return None
        a, b = self._samples[0], self._samples[-1]
        wall = b.wall - a.wall
        if wall < WINDOW / 2:
            return None
        behind = realtime and b.skipped > a.skipped
        if not behind and (b.sim - a.sim) / wall >= SLOW * min(1.0, speed or 1.0):
            return None
        contacts: dict[str, float] = {}
        for name, before, after in zip(self._names, a.ideas, b.ideas):
            contacts[name] = contacts.get(name, 0.0) + after - before
        step = b.step - a.step
        rest = max(0.0, wall - step - (b.idle - a.idle))
        best = {"what": "contacts", "part": None}
        cost = -1.0
        for name, c in contacts.items():   # the first of equal ideas wins
            if c > cost:
                best, cost = {"what": "contacts", "part": name}, c
        for what, c in (("physics", step - sum(contacts.values())), ("rest", rest)):
            if c > cost:   # on a tie: contacts, then physics, then rest
                best, cost = {"what": what, "part": None}, c
        return best
