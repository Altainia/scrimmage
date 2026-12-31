"""A range at run time: the World's hook for everything on the test range (its balls, the shooter, the ball path
inside the robot, and the balls the launcher shoots back into the world).

World.step calls before_physics after its motor loop (the supply current it returns goes on the shared battery,
which leaves the shooter's external bindings out of its own total, so the shooter is charged once), then mj_step,
then after_physics (where the intake collects). World.reset calls reset().

Stations: a range with [[station]]s has a Feeder (feeder.py), stepped in before_physics after the launches and before
the step's starting positions are recorded, so a fed ball's first step already moves. Its seed is a setting like
start and preload (reset(seed=...)).

Exits: a range with a goal that has [[goal.exit]]s has an Exits (exits.py): it takes the goal's scored pieces in
after_physics, right after the ledger's work (before the sinks and the pool see them), and lets each out in
before_physics after the sources, once its delay has passed.

Sources and sinks: a range with [[source]]s or [[sink]]s has a Recycler (recycle.py): its sources make balls in
before_physics after the feeder, and its sinks take them in after_physics once the ledger and the Bench ideas' watches
have had the step; every ball that leaves play joins its pool there. Its seed is the stations' (plus 1).

Launches: before_physics steps the launcher model first, and every ball it launched in this step is placed in the
world (launch.py) before the step's starting positions are recorded and the flight forces applied, so its first
step already flies and can score. The launcher model's clock and the world's both start at 0 on reset, but the exit
is placed from the launcher's own time at the step's start (read before it steps), so the two never need to agree:
a ball that left at launcher time t_exit, f of the way through the step, is placed where it would have been at the
step's start, moved back along its velocity, and mj_step carries it to where it is at the step's end. A ball the
launcher finishes with (launched, or stuck) leaves the ball path and takes its new state in the same call, so the
ledger and the ball path's held() always agree.

Sleeping: a range world turns on MuJoCo's sleeping (mjENBL_SLEEP, MuJoCo 3.4 and later), so the balls resting on the
carpet cost almost nothing until something touches them. Only ball trees and the soft pool's rings may sleep (the
robot and anything else never do). A sleeping ball wakes when an awake body touches it, when a force is applied to
it, and when its qpos or qvel is written (parking, placing); checked on MuJoCo 3.4.0 and 3.17.0, and two runs stay
bit-identical.

Instability (K6-R7, K6-P7): when a step's positions, velocities or accelerations go bad, MuJoCo resets the whole
state, time included, and counts it in its BADQPOS, BADQVEL or BADQACC warning. after_physics reads those counts after
each step, as the bench does, and a rise is kept with the step's start time (`unstable`), so a silent restart becomes
a note (notes(): one per run, at the first). MuJoCo's own reset stays.
"""

from __future__ import annotations

import math

import mujoco
import numpy as np

from .. import i18n
from ..bindings import Update
from ..disc.inputs import DiscAir
from ..launcher.inputs import _build_section
from ..protocol import HalState
from .ballpath import BallPath
from .balls import BallState, Balls, log_dict
from .build import BALL_BITS, LAUNCHED_BITS
from .feeder import Feeder
from .launch import LAUNCH_CLEAR_MAX_S, LAUNCH_CLEAR_S, exit_state, exit_state_disc, exit_state_piece
from .shooter import Shooter, parse_shooter
from .shooter_disc import DiscShooter
from .shooter_piece import PieceShooter
from .station import DEFAULT_SEED, check_seed


# MuJoCo's warnings that come with its own reset of the whole state (mj_checkPos, mj_checkVel, mj_checkAcc)
_BAD = (mujoco.mjtWarning.mjWARN_BADQPOS, mujoco.mjtWarning.mjWARN_BADQVEL, mujoco.mjtWarning.mjWARN_BADQACC)


class RangeRuntime:
    def __init__(self, world, built, cfg: dict, cfg_dir=None):
        self.world = world
        self.range = built.range
        self.layout = built.layout
        sec = cfg.get("range", {})
        self._config = {"start": sec.get("start"), "preload": sec.get("preload", 0),
                        "floor_balls": sec.get("floor_balls", True), "seed": sec.get("seed", DEFAULT_SEED)}
        self._overrides: dict = {}
        m = world.model
        m.opt.enableflags |= int(mujoco.mjtEnableBit.mjENBL_SLEEP)
        m.tree_sleep_policy[:] = int(mujoco.mjtSleepPolicy.mjSLEEP_NEVER)
        ball_trees = m.body_treeid[[m.body(name).id for name in self.layout.ball_names]]
        m.tree_sleep_policy[ball_trees] = int(mujoco.mjtSleepPolicy.mjSLEEP_ALLOWED)
        config = parse_shooter(cfg, built, cfg_dir) if "shooter" in cfg else None
        self.shooter_config = config    # the parsed [shooter] (None without one): the Robot tab's Snap reads its zone
        if config is not None:
            air = config.air if config.kind == "piece" or config.launcher_part is not None else config.setup.air
        elif self.range.disc is not None:
            air = DiscAir()             # a disc range without a shooter: the disc model's sea-level air
        else:
            air = _build_section("air", {"preset": "default"})
        self.balls = Balls(m, world.data, self.layout, self.range, air)
        from .ideas import IdeaPreload, IdeaWatch, idea_contacts
        self.ideas = idea_contacts(world, built, self.balls, self.range)   # the robot's Bench ideas (none: [])
        self.idea_watches = [IdeaWatch(m, c) for c in self.ideas]
        self.ball_refused = False   # collect()'s last return: an intake idea's ball was refused (the path was full)
        port = getattr(config, "intake_part", None)
        self._intake_watch = next((wt for wt in self.idea_watches if port is not None and wt.name == port.part), None)
        if self._intake_watch is not None:
            self._intake_watch.handoff_outlet = port.outlet
        self._launcher_watch, self._launch_outlet = None, None   # a launcher idea's watch and first outlet
        self.idea_preloads = [IdeaPreload(c.name, c.idea, c.frame, self.layout.idea_slots[c.name], self.balls)
                              for c in self.ideas if c.name in self.layout.idea_slots]
        # the soft pool (testrange/soft.py): a soft kind's NOTE swapped for a ring near the robot; None without one
        self.soft = None
        self.parked_rings = None        # its rings, held under the floor while free
        if self.layout.soft:
            from .soft import SoftPool
            self.soft = SoftPool(m, world.data, self.balls, self.layout, int(m.body_rootid[world.robot_body]))
            self.parked_rings = self.soft.parked
            m.tree_sleep_policy[self.parked_rings.trees] = int(mujoco.mjtSleepPolicy.mjSLEEP_ALLOWED)
        self.disc = config is not None and config.kind == "disc"
        self.piece = config is not None and config.kind == "piece"     # a pinch shooter's rigid piece
        launcher_port = config.launcher_part if config is not None else None
        if config is None or launcher_port is not None:     # a launcher idea: no launcher model is built
            self.shooter = None
        else:
            self.shooter = (DiscShooter(world, config) if self.disc else PieceShooter(world, config) if self.piece
                            else Shooter(world, config))
        if launcher_port is not None:
            from .handoff import IdeaLauncherFeed
            feed = IdeaLauncherFeed(launcher_port, m, world.data, self.balls, config.lanes)
            self.ball_path = BallPath(config, self.balls, None, feed)
            self._base = m.body(launcher_port.body).id      # the frame the idea works in
            # the launcher idea's watch: a ball through its first outlet is launched (_idea_launch)
            self._launch_outlet = launcher_port.outlet
            self._launcher_watch = next(wt for wt in self.idea_watches if wt.name == launcher_port.part)
        elif config is not None:
            self.ball_path = BallPath(config, self.balls, self.shooter)
            # the frame the launcher model works in: the launcher's base (on its shaft), the disc or pinch shooter's
            # channel
            self._base = m.body(f"{config.part}.{'channel' if self.disc or self.piece else 'base'}").id
        else:
            self.ball_path = None
        # the stations' feeder, None on a range without stations
        self.feeder = Feeder(self.balls, self.layout, self.range, self._config["seed"]) if self.range.stations else None
        # the sources and sinks (recycle.py), None on a range without either
        self.recycler = None
        if self.range.sources or self.range.sinks:
            from .recycle import Recycler
            self.recycler = Recycler(self.balls, self.layout, self.range, self.ball_path, self._config["seed"])
        # the goals' exits (exits.py): None on a range with no goal that has any
        self.exits = None
        if any(g.exits for g in self.range.goals):
            from .exits import Exits
            self.exits = Exits(self.balls, self.range)
        self._prev = np.zeros((self.balls.n, 3))
        self.events: list[tuple[int, str]] = []     # the last step's (ball, "stuck" | "scored" | "out")
        self.unstable: list[float] = []             # each step-start time at which MuJoCo reset the state (_BAD)
        self._t0 = float(world.data.time)           # the step's start time (before_physics)
        self._bad = self._bad_count()

    # ------------------------------------------------------------------------------------------------ setup

    def settings(self) -> dict:
        """start, preload, floor_balls and seed: the config's (seed: the [range] seed or DEFAULT_SEED), under the last
        overrides."""
        return {**self._config, **self._overrides}

    def clear_overrides(self) -> None:
        """Back to the config's start, preload, floor_balls and seed at the next reset."""
        self._overrides = {}

    def reset(self, *, start: str | None = None, preload: int | None = None, floor_balls: bool | None = None,
              seed: int | None = None) -> None:
        """Every ball back where the range starts it, the counts and logs cleared, the stations' pools unused and
        their draws restarted from the seed. A value given here overrides the config's [range] key (the seed:
        DEFAULT_SEED) and stays for later plain reset()s (the bridge resets the world when the robot connects) until
        clear_overrides()."""
        given = {"start": start, "preload": preload, "floor_balls": floor_balls, "seed": seed}
        new = {k: v for k, v in given.items() if v is not None}
        if start is not None and start not in self.range.starts:
            raise ValueError(i18n.t("start {start} isn't a start of range {name}; its starts: {starts}",
                                    start=repr(start), name=repr(self.range.name),
                                    starts=', '.join(self.range.starts) or i18n.t("none")))
        if seed is not None:
            check_seed(seed)
        n_slots = len(self.layout.robot_slots)
        if preload is not None and not 0 <= preload <= n_slots:
            raise ValueError(i18n.t("preload {preload}: the robot holds at most {n_slots} balls",
                                    preload=preload, n_slots=n_slots))
        if floor_balls and self.layout.n_floor == 0 and len(self.range.floor_balls):
            raise ValueError(i18n.t("floor_balls: this world was built with {range_table} {floor_balls_off}, so "
                                    "it has no floor balls to put out; set {floor_balls_on} in the config (or "
                                    "the scenario's {range_table})", range_table="[range]",
                                    floor_balls_off="floor_balls = false",
                                    floor_balls_on="floor_balls = true"))
        self._overrides.update(new)
        s = self.settings()
        balls = self.balls
        if self.soft is not None:       # every ring parked, every NOTE rigid, before the balls go back
            self.soft.reset()
        balls.clear()
        if s["floor_balls"]:
            lift = self.range.floor_heights if len(self.range.floor_heights) == len(self.range.floor_balls) \
                else np.zeros(len(self.range.floor_balls))
            for i, (x, y) in enumerate(self.range.floor_balls):     # each at its kind's rest height and turn, staged up
                balls.put(i, (float(x), float(y), balls.rest_z_of(i) + float(lift[i])), BALL_BITS,
                          quat=balls.rest_quat(i))
        if s["start"] is not None:
            self.world.set_robot_pose(*self.range.starts[s["start"]])
        if self.shooter is not None:     # its clock restarts with the world's
            self.shooter.reset()
        if self.ball_path is not None:
            self.ball_path.reset()
            self.ball_path.preload(s["preload"])
        if self.feeder is not None:
            self.feeder.reset(s["seed"])
        for watch in self.idea_watches:
            watch.reset()
        self.ball_refused = False
        for preload in self.idea_preloads:
            preload.reset(float(self.world.data.time))
        if self.exits is not None:
            self.exits.reset()
        if self.recycler is not None:   # last: its floor sources fill around the balls already out and the robot
            self.recycler.reset(s["seed"])
        mujoco.mj_forward(self.world.model, self.world.data)
        self.events = []
        self.unstable = []
        self._t0 = float(self.world.data.time)
        self._bad = self._bad_count()

    def reset_robot(self) -> None:
        """With World.reset_robot (the robot's joints at rest, balls left where they are): the shooter shaft at rest
        in a fresh launcher model, whose balls go back to the front of their lanes' hoppers, so the ledger and the
        robot's count don't change."""
        if self.shooter is None:
            return
        self.ball_path.unload_launcher()
        self.shooter.reset()
        self.shooter.mirror()

    # ------------------------------------------------------------------------------------------------ each step

    def supply_at(self, bus: float) -> float:
        """The supply current (A) the shooter would draw on bus voltage `bus` (World's bus voltage solve)."""
        return self.shooter.supply_at(bus) if self.shooter is not None else 0.0

    def supply_and_slope(self, bus: float) -> tuple[float, float]:
        """supply_at(bus) and its derivative with respect to the bus voltage (A/V)."""
        return self.shooter.supply_and_slope(bus) if self.shooter is not None else (0.0, 0.0)

    def before_physics(self, hal: HalState, vbatt: float, dt: float) -> float:
        """Everything that sets forces before mj_step; the supply current (A) it draws from the battery."""
        current = 0.0
        self._t0 = float(self.world.data.time)
        if self.shooter is not None:
            self._shoot(dt, vbatt)
            current = self.shooter.supply_current()
        elif self.ball_path is not None:            # a launcher idea: the last stage places its ball at an inlet
            self.ball_path.step(dt, float(self.world.data.time))
        if self.feeder is not None:
            self.feeder.step(float(self.world.data.time))
        if self.recycler is not None:
            self.recycler.before(float(self.world.data.time))
        if self.exits is not None:
            self.exits.step(float(self.world.data.time))
        for preload in self.idea_preloads:          # a Bench idea's preload enters at its inlet, as a feed does
            i = preload.step(self.world.model, self.world.data)
            if i is not None and self._launcher_watch is not None and preload.name == self._launcher_watch.name:
                self.ball_path.handoff.handed.add(i)    # a launcher idea's preloaded ball is the robot's: it launches
        self._prev[:] = self.balls._qpos[:, :3]     # after the launches and feeds: a placed ball's first step moves
        self.balls.apply_flight_forces()
        self.balls.apply_rolling_resistance()
        for idea in self.ideas:   # after the balls' own forces: the ideas' contacts add to their rows
            idea.step(self.world.model, self.world.data)
        return current

    def _shoot(self, dt: float, vbatt: float) -> None:
        """Step the launcher model and the ball path; every ball they finish with leaves the path here: a launched
        ball into the world, any other into `stuck`."""
        launcher = self.shooter.launcher
        t0 = launcher.time                          # the launcher's clock at this world step's start
        path = self.ball_path
        done = [(path.take(shot)[0], shot) for shot in self.shooter.step(dt, vbatt)]
        done += path.step(dt, launcher.time)        # turned away at the entry (no_contact, no_wheel)
        if not done:
            return
        motion = self._robot_motion()
        for i, shot in done:
            if shot.status == "launched":
                self._launch(i, shot, t0, motion)
            else:
                self._stuck(i, shot, motion)

    def _robot_motion(self) -> dict:
        """The robot and the launcher base's pose and velocity now (the kinematics refreshed from qpos and qvel:
        after mj_step data.xpos still holds the step's start; mj_step recomputes all of it, so this changes
        nothing else)."""
        m, d = self.world.model, self.world.data
        mujoco.mj_kinematics(m, d)
        mujoco.mj_comPos(m, d)
        mujoco.mj_comVel(m, d)
        base_vel, robot_vel = np.zeros(6), np.zeros(6)
        mujoco.mj_objectVelocity(m, d, mujoco.mjtObj.mjOBJ_XBODY, self._base, base_vel, 0)
        mujoco.mj_objectVelocity(m, d, mujoco.mjtObj.mjOBJ_XBODY, self.world.robot_body, robot_vel, 0)
        x, y, heading = self.world.robot_pose()
        return {"base_pos": d.xpos[self._base].copy(), "base_mat": d.xmat[self._base].reshape(3, 3).copy(),
                "base_vel": base_vel, "robot_pose": (x, y, math.degrees(heading)),
                "robot_velocity": (float(robot_vel[3]), float(robot_vel[4]), math.degrees(float(robot_vel[2])))}

    def _log_exit(self, i: int, shot, motion: dict) -> None:
        """The shot's firing record: the robot, hood and shooter in this world step, the launcher's result."""
        log = self.balls.log[i]
        log.robot_pose, log.robot_velocity = motion["robot_pose"], motion["robot_velocity"]
        log.hood_deg = self.shooter.angle_deg()
        log.shooter_rps = float(self.shooter.rps())
        log.launcher_status = shot.status

    def _launch(self, i: int, shot, t0: float, motion: dict) -> None:
        """A launched ball (or disc) into the world at the exit point, ignoring the robot until it is clear of it
        (launch.py). A disc
        is turned to lie in the channel's plane and spins about its axis (launch.exit_state_disc); its log's
        exit_slip is left unset (the disc launcher reports slip energy, not a slip speed) and its spin_rpm is signed,
        positive counter-clockwise seen from above the channel. A rigid piece from a pinch shooter leaves face-parallel
        to the channel with its pitch spin (launch.exit_state_piece); its spin_rpm is backspin, as a ball's."""
        balls = self.balls
        clear = {"full_bits_after": LAUNCH_CLEAR_S, "stuck_after": LAUNCH_CLEAR_MAX_S}
        if self.piece:
            pos, vel, quat, ang_vel = exit_state_piece(shot, motion["base_pos"], motion["base_mat"],
                                                       motion["base_vel"], t0, self.shooter.config.turn)
            balls.place(i, pos, vel, ang_vel, LAUNCHED_BITS, quat=quat, **clear)
        elif self.disc:
            pos, vel, quat, ang_vel = exit_state_disc(shot, motion["base_pos"], motion["base_mat"],
                                                      motion["base_vel"], t0)
            balls.place(i, pos, vel, ang_vel, LAUNCHED_BITS, quat=quat, **clear)
        else:
            pos, vel, ang_vel = exit_state(shot, self.shooter.launcher.r_path, motion["base_pos"],
                                           motion["base_mat"], motion["base_vel"], t0)
            balls.place(i, pos, vel, ang_vel, LAUNCHED_BITS, **clear)
        self._log_exit(i, shot, motion)
        log = balls.log[i]
        log.fired_t = float(self.world.data.time + (shot.t_exit - t0))
        log.exit_speed, log.spin_rpm = float(shot.speed), float(shot.spin * 60.0 / (2.0 * math.pi))
        if not self.disc:
            log.exit_slip = float(shot.exit_slip)
        balls.fired += 1

    def _idea_launch(self, i: int) -> None:
        """Ball i's center entered the launcher idea's first outlet in this step: the exit is its launch (plan decisions
        10-11). fired_t is now, exit_speed the ball's speed as the watch read it (idea_exit_speed), spin_rpm its
        backspin, ω·unit(v × ẑ) (NaN for an exit within 1e-9 of vertical); the robot's pose and velocity as the step's
        kinematics have them (no mj_kinematics here, so nothing later in the step sees them change); hood_deg,
        shooter_rps and exit_slip stay NaN. The ball keeps flying, its first hit and apex tracked from here."""
        m, d, balls = self.world.model, self.world.data, self.balls
        log = balls.log[i]
        rot = np.zeros(9)
        mujoco.mju_quat2Mat(rot, balls._qpos[i, 3:7])
        omega = rot.reshape(3, 3) @ d.qvel[balls._v[i, 3:6]]          # qvel's angular part is in the body frame
        v = d.qvel[balls._v[i, :3]]
        n = np.cross(v, [0.0, 0.0, 1.0])
        norm = float(np.linalg.norm(n))
        spin = math.nan if norm <= 1e-9 * float(np.linalg.norm(v)) else float(omega @ n) / norm * 60.0 / (2.0 * math.pi)
        robot_vel = np.zeros(6)
        mujoco.mj_objectVelocity(m, d, mujoco.mjtObj.mjOBJ_XBODY, self.world.robot_body, robot_vel, 0)
        x, y, heading = self.world.robot_pose()
        log.fired_t, log.exit_speed, log.spin_rpm = float(d.time), log.idea_exit_speed, spin
        log.robot_pose = (x, y, math.degrees(heading))
        log.robot_velocity = (float(robot_vel[3]), float(robot_vel[4]), math.degrees(float(robot_vel[2])))
        log.launcher_status = "launched"
        balls.mark_released(i)
        balls.fired += 1

    def _stuck(self, i: int, shot, motion: dict) -> None:
        """A ball the launcher model couldn't shoot (no_contact, no_wheel or jammed): out of play, `stuck`."""
        self.balls.set_state(i, BallState.STUCK)
        self.balls.park(i)
        self._log_exit(i, shot, motion)

    def after_physics(self) -> None:
        """After mj_step: a soft NOTE's slot takes its ring's state first (so scoring and leaving the field read it),
        then the ledger's work, the free rings held, the intake, and last the soft swaps (so a NOTE the intake took
        releases its ring in the same step). First of all, a rise in MuJoCo's bad-state counts is kept (`unstable`)."""
        self._see_instability()
        if self.shooter is not None:
            self.shooter.mirror()
        soft = self.soft
        if soft is not None:
            soft.shadow()
        self.events = self.balls.after_step(self._prev)
        if self.exits is not None:      # a piece a goal with exits scored waits to come back out, off the pool
            self.exits.see(self.events)
        for watch in self.idea_watches:   # after the ledger's work (a ball scored is out of play), before the intake
            watch.update(self.world.model, self.world.data, self.balls)
            if watch is self._launcher_watch:     # a launcher idea's first outlet: a handed-off ball's exit is a launch
                handed = self.ball_path.handoff.handed
                for i, name in watch.exits:
                    if name == self._launch_outlet and i in handed:
                        handed.discard(i)
                        self._idea_launch(i)
                # a handed-off ball that left the idea's bounds (or play) some other way is no longer handed off
                handed &= set(watch.c.slots[watch.inside].tolist())
        for watch in self.idea_watches:   # a ball one idea let go of inside another's bounds: the other holds it
            watch.claim(self.balls)
        if self.recycler is not None:     # once the ideas say what they hold: the sinks, and the pool
            self.recycler.after()
        if soft is not None:
            soft.parked.hold()
        if self.ball_path is not None:
            self.ball_refused = self.ball_path.collect()
            if self._intake_watch is not None:
                self._intake_watch.path_refused(self.ball_refused, float(self.world.data.time))
        if soft is not None:
            soft.update()

    def _bad_count(self) -> int:
        """MuJoCo's resets so far: its BADQPOS, BADQVEL and BADQACC warning counts, summed."""
        warning = self.world.data.warning
        return sum(int(warning[w].number) for w in _BAD)

    def _see_instability(self) -> None:
        """MuJoCo's own reset clears its warnings before it counts the one that caused it, so a second reset leaves the
        count where the first did: a clock that went back past the step's start is a reset too."""
        bad = self._bad_count()
        if bad > self._bad or (bad > 0 and float(self.world.data.time) < self._t0):
            self.unstable.append(self._t0)
        self._bad = bad

    def sensor_updates(self, hal: HalState) -> list[Update]:
        return self.ball_path.beam_updates() if self.ball_path is not None else []

    def devices(self) -> list:
        """The range's own devices, for World's duplicate check: the beam breaks (each has a device_key)."""
        return list(self.ball_path.config.beam_breaks) if self.ball_path is not None else []

    # ------------------------------------------------------------------------------------------------ reports

    def counts(self) -> dict:
        state = self.balls.state
        ledger = {s.value: int(np.count_nonzero(state == s)) for s in BallState}
        goals = dict(self.balls.goal_counts)
        in_ideas = sum(w.held() for w in self.idea_watches)   # in play, held by a Bench idea (one each): on the robot
        out = {"score": sum(goals.values()), "goals": goals, "fired": self.balls.fired,
               "held": ledger["robot"] + in_ideas, "on_field": ledger["field"] - in_ideas, "ledger": ledger}
        if self.recycler is not None:       # only with sources or sinks: no new keys otherwise
            out["made"], out["sunk"] = dict(self.recycler.made), dict(self.recycler.sunk)
        return out

    def soft_notes(self, lang: str | None = None) -> list[str]:
        """The soft pool's notes (SoftPool.notes): a full pool, and each soft kind's uncalibrated numbers once one of
        its NOTEs has turned soft. Empty without a pool."""
        return self.soft.notes(lang) if self.soft is not None else []

    def notes(self, lang: str | None = None) -> list[str]:
        """Every note the range has for a report (K6-P7): soft_notes(), a fitted shooter's (Shooter.notes), the Bench
        ideas' (IdeaWatch.notes: jams, and balls that left an idea but by an outlet), then, if
        MuJoCo found the simulation unstable and restarted it, one note at the first time (`unstable`)."""
        shooter = getattr(self.shooter, "notes", None)
        ideas = [n for w in self.idea_watches for n in w.notes(lang)]
        ideas += [n for p in self.idea_preloads for n in p.notes(float(self.world.data.time), lang)]
        return self.soft_notes(lang) + (shooter(lang) if shooter is not None else []) + ideas + [i18n.t("MuJoCo found the simulation unstable at {t} s and restarted it",
                                               lang=lang, t=f"{t:.2f}") for t in self.unstable[:1]]

    def ball_log(self) -> list[dict]:
        """Every ball's log (None for unset values), the in-play balls' last position and rest brought up to date."""
        self.balls.update_log()
        return [log_dict(b) for b in self.balls.log]

    def retired_log(self) -> list[dict]:
        """The logs of the earlier lives of the balls a [[source]] made again (Balls.retired), as ball_log()'s rows, in
        the order they were replaced (copies of the rows kept as each was retired: Balls.retired_rows)."""
        return [dict(row) for row in self.balls.retired_rows]

    def taking_part(self, lives: bool = False) -> tuple:
        """The ball rows a run's table lists, and what it counts under the table instead: (rows, {"untouched": floor
        balls nothing touched, "spare": spares}). A row is a ball_log() or retired_log() row of a ball that took part
        (balls.took_part), by ball id: a ball a [[source]] made, read from where it was made (a robot source's always
        took part), and a ball made again has a row for each life that took part, its earlier ones first. A made ball
        nothing touched counts as an untouched floor ball. The scenario report's ball table and the Test tab's pieces
        both come from here. With `lives`, a third item: each row's life (Balls.life_of: 0, 1, ... per ball)."""
        from .balls import took_part
        logs, retired = self.ball_log(), self.retired_log()
        starts, r = self.range.floor_balls, self.balls.radius      # each piece's own radius
        lift = self.range.floor_heights if len(self.range.floor_heights) == len(starts) else [0.0] * len(starts)
        made_at = self.recycler.made_at if self.recycler is not None else {}

        def took(b):
            i = b["id"]
            if b["origin"] == "source":
                at = made_at.get(i)
                return took_part(b, at[:2] if at else None, float(r[i]), at[2] - float(r[i]) if at else 0.0)
            floor = b["origin"] == "floor" and i < len(starts)
            return took_part(b, starts[i] if floor else None, float(r[i]), float(lift[i]) if floor else 0.0)
        seen: dict[int, int] = {}
        every = []                          # (row, life): each ball's retired lives in order, then its current one
        for b in [*retired, *logs]:
            every.append((b, seen.get(b["id"], 0)))
            seen[b["id"]] = seen.get(b["id"], 0) + 1
        taken = [(b, life) for b, life in every if took(b)]
        taken.sort(key=lambda bl: bl[0]["id"])     # stable: a ball's earlier lives first
        now = sum(1 for b in logs if took(b))
        spare = sum(b["outcome"] == "spare" for b in logs)
        out = ([b for b, _ in taken], {"untouched": len(logs) - now - spare, "spare": spare})
        return (*out, [life for _, life in taken]) if lives else out

    def scoring_log(self) -> list[dict]:
        """ball_log() and then retired_log(): every row a scored piece is in, for the points (a ball scored and made
        again keeps its points, as the goal counts keep it). A points condition reads it each step, so the retired
        rows are the kept ones themselves, not copies: read them, don't change them."""
        return self.ball_log() + self.balls.retired_rows

    def ball_poses(self) -> np.ndarray:
        """(k, 7) x, y, z and quaternion of the balls and discs in play (not the rigid pieces)."""
        b = self.balls
        return self.world.data.qpos[b._q[b.field & (b.ball_form | b.disc_form)]]
