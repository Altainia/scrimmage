"""The equivalence harness (bench-on-robot design, "Equivalence test"): an idea run on the Bench, and the same idea
on a standing kitbot in the World, fed and driven the same way.

On the Bench: `run_bench` on the idea with every inlet spread zeroed. On the robot: the idea placed in front of the
kitbot (clear of its chassis and bumpers), its lowest bound 5 cm above the carpet, the robot on open carpet (CLEAR); each motorized shaft on a PWM
device, driven every step with the Bench's own controller (bench/run.py's `_Shafts`: its VelocityController or its
fixed voltage) at the robot shaft's speed; once the shafts are at speed (or after SPIN_UP_TIMEOUT), as the Bench
waits, each inlet's balls are placed one by one at the inlet's center, due at k / rate after that and only while no
ball's center is within a diameter (the Bench's spawn rule), with the inlet's velocity and spin turned with the
frame. Each run returns its balls: spawn time, exit time and speed, for those that came out through an outlet."""
from __future__ import annotations

import copy
import dataclasses
from pathlib import Path

import mujoco
import numpy as np

from range_fixtures import BATTERY, KITBOT
from scrimmage.bench.build import add_idea
from scrimmage.bench.run import SPIN_UP_TIMEOUT, _Shafts, run_bench
from scrimmage.bench.spec import load_bench
from scrimmage.protocol import HalState, pwm_key
from scrimmage.testrange.build import BALL_BITS
from scrimmage.world import World

SLACK = 0.5     # s the robot runs past the Bench's last event
# open carpet on the 2026 field (between its bumps, clear of the hubs): the robot facing +x, an idea up to ~3.5 m
# long in front of it touches no field element (the range's balls touch those natively)
CLEAR = (6.0, 1.5, 0.0)


def unspread(bench):
    return dataclasses.replace(bench, inlets=tuple(dataclasses.replace(i, spread_speed=0.0, spread_position=0.0,
                                                                         spread_time=0.0) for i in bench.inlets))


def bench_run(path: Path) -> list[dict]:
    result = run_bench(unspread(load_bench(path)))
    return [{"t_in": p.t_in, "t_out": p.t_out if p.status == "out" else None,
             "speed": p.speed if p.status == "out" else None, "end": p.path[-1][1:] if p.path else None}
            for p in result.pieces], result


def _bounds(bench):
    spec = mujoco.MjSpec()
    spec.compiler.degree = False
    return add_idea(spec, spec.worldbody.add_body(name="frame"), bench).bounds


class _Layout:
    def __init__(self, dofs):
        self.shaft_dof = dofs


class _Built:
    def __init__(self, dofs):
        self.layout = _Layout(dofs)


def robot_run(path: Path, duration: float) -> tuple[list[dict], World]:
    bench = unspread(load_bench(path))
    lo, hi = _bounds(bench)
    motors = [n for n, s in bench.shafts.items() if s.motor is not None and s.control != "free"]
    ids = {n: f"PWM:{3 + k}" for k, n in enumerate(motors)}
    entry = {"name": "idea", "bench": path.name, "attach": "drive.center",
             "pos": [0.55 - float(lo[0]), 0.0, 0.05 - float(lo[2])], "ids": ids}
    cfg = {"part": copy.deepcopy(KITBOT) + [entry], "range": {"file": "2026", "floor_balls": True},
           "battery": dict(BATTERY)}
    w = World(cfg, path.parent)
    w.test_range.reset(floor_balls=False)       # spare balls to place
    w.set_robot_pose(*CLEAR)
    m, d = w.model, w.data
    hal = HalState()
    for _ in range(300):                        # the robot settles on the carpet
        w.step(hal)
    dofs = {n: int(m.joint(f"idea.{n}").dofadr[0]) for n in bench.shafts}
    sh = _Shafts(bench, _Built(dofs))
    frame = m.body("idea.frame").id
    balls = w.test_range.balls
    t0, t_ready, spawned = float(d.time), None, []
    queue = []
    for inlet in bench.inlets:
        queue += [(k / inlet.rate, inlet) for k in range(inlet.count)]
    queue.sort(key=lambda it: it[0])
    free = iter(range(balls.n))
    diameter = 2.0 * float(balls.radius[0])
    while float(d.time) - t0 < duration:
        t = float(d.time) - t0
        if t_ready is None and (sh.at_speed(d) or t >= SPIN_UP_TIMEOUT - 1e-12):
            t_ready = t
        R = d.xmat[frame].reshape(3, 3)
        if t_ready is not None and queue and t >= t_ready + queue[0][0] - 1e-12:
            inlet = queue[0][1]
            at = d.xpos[frame] + R @ np.asarray(inlet.center, float)
            play = np.flatnonzero(balls.field)
            if not len(play) or np.min(np.linalg.norm(balls._qpos[play, :3] - at, axis=1)) >= diameter:
                i = next(free)
                balls.place(i, at, R @ np.asarray(inlet.velocity, float), R @ np.asarray(inlet.spin, float),
                            BALL_BITS)
                spawned.append((i, t))
                queue.pop(0)
        for dr in sh.drives:
            dr.model.speed = float(d.qvel[dr.dof])
            volts = dr.ctrl.voltage(dr.model) if dr.ctrl is not None else dr.voltage
            hal.devices[pwm_key(ids[dr.name].split(":")[1])] = {"<Throttle": max(-1.0, min(1.0, volts / w.vbatt))}
        w.step(hal)
    logs = w.test_range.ball_log()
    out = []
    for i, t_in in spawned:
        log = logs[i]
        out_t = None if log["idea_outlet"] is None else log["idea_out_t"] - t0
        end = tuple(R.T @ (balls.position(i) - d.xpos[frame]))
        out.append({"t_in": t_in, "t_out": out_t, "speed": log["idea_exit_speed"] if out_t is not None else None,
                    "end": end})
    return out, w
