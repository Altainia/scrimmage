"""scrimmage's REV SPARK helper for RobotPy robots (a port of the Java agent's ScrimmageRev), for REVLib 2027.

Every SPARK the robot program creates is registered here (`install()` wraps `rev.SparkMax.__init__` and
`rev.SparkFlex.__init__` in place, so `import rev` and `from rev import SparkMax` both see it). REVLib 2027 runs each
SPARK's own firmware on WPILib's simulated clock, 1 ms at a time, so its control modes, closed loops, limits, current
limiting and following are REV's. Once per robot loop, before simulationPeriodic, the helper hands each SPARK's
SparkSim the motor's real state from scrimmage's physics (`iterate(velocity, position)`: REV then never runs its own
built-in plant on it) and reads back the voltage it applied, exchanged through a HAL SimDevice
"ScrimmageREV:SparkMax[bus,id]" / "ScrimmageREV:SparkFlex[bus,id]" per SPARK (bus: WPILib's CANPort value, as in
REVLib's own "SPARK MAX [0,3]"; "SparkMax[id]" if robotpy-rev can't say the SPARK's bus):

- inputs (written by scrimmage): position (motor shaft rotations since the start, physical frame; NaN until
  scrimmage writes it), velocity (motor shaft rpm, physical frame), vbus (V), current (A; REV's firmware works out
  its own current from the motor model, so this one is unused), absRotations (absolute-encoder magnet rotations,
  unwrapped), fwdLimit, revLimit, motor (model code: 1 NEO, 2 NEO 550, 3 NEO Vortex, else the SPARK's usual motor);
- output (read by scrimmage): motorVoltage, the voltage across the physical motor (after the SPARK's inversion and
  follower mirroring).

REV's simulated battery follows the robot controller's input voltage, which scrimmage writes (the helper turns off
REVLib's own writing of it), and REV's sensor noise is seeded so runs repeat. `SparkMaxSim.iterate` /
`SparkFlexSim.iterate` called by the robot program are ignored and counted (scrimmage's physics owns the
simulation), unless REV is unavailable. Nothing here raises into the robot program: a problem is said once on the
console and the helper stops (or drops the one SPARK).
"""

from __future__ import annotations

import functools
import math
import sys
import threading
import weakref

HELPER_PREFIX = "scrimmage rev helper: "
REPORT_FIRST_DELAY = 0.1  # robot s after the first ignored write, so even short runs have a summary
REPORT_PERIOD = 5.0       # robot s between summaries, while the count changes
_GUARD_KEY = "SparkSim.iterate"  # the same key as the Java agent's
NOISE_SEED = 5098                 # REV's sensor noise draws from this, so a run repeats

_lock = threading.Lock()
_inside = threading.local()      # .on: the helper itself is driving REV's simulation (this thread)
_installed = False
_pending: list = []              # guarded by _lock
_started = False                 # guarded by _lock
_unavailable = False             # written under _lock
_api: _Api | None = None
_known = weakref.WeakSet()       # every SPARK registered (guarded by _lock)
_driven = weakref.WeakSet()      # the SPARKs the helper drives or is about to (guarded by _lock)
_sim_spark = weakref.WeakKeyDictionary()  # a SparkSim the robot built (after install) -> its SPARK
_callback = None                 # the SimPeriodicBefore registration, kept for the life of the program
# robot thread only (the sim-periodic callback)
_sparks: list[_Spark] = []
_last_time: float | None = None
_last_failure: str | None = None
# the iterate guard's summary
_counts: dict[str, int] = {}
_first_caller: dict[str, str] = {}
_last_printed = -1
_next_report: float | None = None   # robot time the summary may next print (robot thread only)


def _say(text: str) -> None:
    print(HELPER_PREFIX + text, flush=True)


def _version() -> str:
    try:
        from importlib.metadata import version
        return version("scrimmage-lockstep")
    except Exception:
        return "unknown"


def install() -> None:
    """Wrap the SPARK constructors and guard SparkSim.iterate; a no-op without robotpy-rev (or when called again)."""
    global _installed
    if _installed:
        return
    broken = None
    try:
        import rev
    except ModuleNotFoundError as e:
        if e.name == "rev":  # robotpy-rev isn't installed: nothing to do
            return
        broken = e
    except Exception as e:  # installed but broken: say so, like a missing API
        broken = e
    _installed = True
    _say(f"loaded (python {_version()})")
    if broken is not None:
        _mark_unavailable(_describe(broken))
        return
    try:
        for name in ("SparkMax", "SparkFlex"):
            cls = getattr(rev, name, None)
            if cls is not None:
                _wrap_init(cls, _spark_created)
        # the base class first: a subclass that inherits its (now wrapped) methods is left alone
        for name in ("SparkSim", "SparkMaxSim", "SparkFlexSim"):
            cls = getattr(rev, name, None)
            if cls is not None:
                _wrap_init(cls, _sim_created)
                if hasattr(cls, "iterate"):
                    _guard_iterate(cls)
    except Exception as e:
        _mark_unavailable(_describe(e))


def _wrap_init(cls, after) -> None:
    """After the class's own constructor, call `after(self, *args, **kwargs)` (never raising into the robot)."""
    original = cls.__init__
    if getattr(original, "_scrimmage_wrapped", False):
        return

    @functools.wraps(original)
    def __init__(self, *args, **kwargs):
        original(self, *args, **kwargs)
        after(self, *args, **kwargs)

    __init__._scrimmage_wrapped = True
    cls.__init__ = __init__


def _spark_created(spark, *args, **kwargs) -> None:
    _register(spark)


def _sim_created(sim, *args, **kwargs) -> None:
    """A SparkSim was built: note its SPARK, and register a SPARK made before install() (robot.py imported before
    load_extension) so the helper drives it."""
    try:
        spark = args[0] if args else next((kwargs[k] for k in ("spark", "spark_max", "spark_flex") if k in kwargs), None)
        if spark is None:
            return
        _sim_spark[sim] = spark
        with _lock:
            known = spark in _known
        if not known:
            _register(spark)
    except Exception as e:
        _fail("noting a SparkSim", e)


def _drives(sim) -> bool:
    """Does the helper drive this SparkSim's SPARK? (A sim built before install() isn't known: no.)"""
    spark = _sim_spark.get(sim)
    with _lock:
        return spark is not None and spark in _driven


def _guard_iterate(cls) -> None:
    original = cls.iterate
    if getattr(original, "_scrimmage_wrapped", False):
        return

    @functools.wraps(original)
    def iterate(self, *args, **kwargs):
        try:
            through = _unavailable or getattr(_inside, "on", False) or not _drives(self)
        except Exception:
            through = True
        if through:
            return original(self, *args, **kwargs)
        try:
            _blocked(_GUARD_KEY)
        except Exception as e:
            _fail("counting a robot-side SparkSim.iterate", e)
        return 0.0  # the volts REVLib 2027's iterate returns, for robot code that uses them

    iterate._scrimmage_wrapped = True
    cls.iterate = iterate


def _register(spark) -> None:
    """Called at the end of every SPARK constructor, with the new SPARK."""
    global _started
    try:
        with _lock:
            if _unavailable or spark in _known:
                return
            _known.add(spark)
            _driven.add(spark)
            _pending.append(spark)
            if _started:
                return
            _started = True
        _start()
    except Exception as e:
        _fail("registering a SPARK", e)


def _start() -> None:
    """Resolve robotpy-rev/WPILib and hook the robot loop; any failure makes REV unavailable, said once."""
    global _api, _callback
    try:
        _api = _Api()
        _api.REVSim.auto_write_robot_controller_voltage(False)   # scrimmage's battery writes it
        _api.REVSim.noise().set_seed(NOISE_SEED)
        _callback = _api.register_callback(_on_loop)
    except _Missing as m:
        _mark_unavailable(str(m))
    except Exception as e:
        _mark_unavailable(_describe(e))


def _mark_unavailable(reason: str) -> None:
    global _unavailable
    with _lock:
        _unavailable = True
        _pending.clear()
    _say("REV sim unavailable: " + reason)


# -------------------------------------------------------------------------------------------- the robot loop


def _on_loop() -> None:
    try:
        now = _api.fpga_time()
    except Exception as e:
        _fail("the REV robot-loop step", e)
        return
    loop_once(now)


def loop_once(now: float) -> None:
    """One robot loop: hand every registered SPARK's SparkSim the motor's state (REV's clock runs its firmware)."""
    global _last_time
    _inside.on = True
    try:
        dt = 0.02 if _last_time is None else now - _last_time
        _last_time = now
        _add_pending()
        by_bus_id: dict[tuple[int | None, int], _Spark] = {}
        for s in list(_sparks):
            try:
                s.prepare(dt)
                by_bus_id.setdefault((s.bus, s.id), s)
            except Exception as e:
                _drop(s, e)
        for s in list(_sparks):   # every SPARK's frame first: a follower's depends on its leader's
            try:
                s.resolve(by_bus_id)
            except Exception as e:
                _drop(s, e)
        for s in list(_sparks):
            try:
                s.drive()
            except Exception as e:
                _drop(s, e)
        _maybe_report(now)
    except Exception as e:
        _fail("the REV robot-loop step", e)
    finally:
        _inside.on = False


def _add_pending() -> None:
    with _lock:
        if not _pending:
            return
        fresh = list(_pending)
        _pending.clear()
    for base in fresh:
        try:
            s = _Spark(base)
            if s.device:
                _sparks.append(s)
                continue
        except Exception as e:
            _fail("setting up a SPARK", e)
        _undriven(base)


def _drop(s: _Spark, e: BaseException) -> None:
    _say(f"{s.label} is no longer simulated: {_describe(e)}")
    if s in _sparks:
        _sparks.remove(s)
    _undriven(s.base)
    s.device = None  # robotpy frees the SimDevice with its last reference


def _undriven(spark) -> None:
    """The helper won't drive this SPARK: the robot's own SparkSim.iterate on it goes through again."""
    with _lock:
        _driven.discard(spark)


def _fail(what: str, e: BaseException) -> None:
    global _last_failure
    msg = _describe(e)
    if msg != _last_failure:  # once per distinct problem, not 50 times a second
        _last_failure = msg
        _say(f"REV helper failed in {what}: {msg}")


def _describe(e: BaseException) -> str:
    return type(e).__name__ + (f": {e}" if str(e) else "")


def _can_port(spark) -> int | None:
    """The SPARK's CAN bus as WPILib's CANPort value; None if robotpy-rev can't say (an older one)."""
    try:
        return int(spark.get_can_port().value)
    except Exception:
        return None


def _mod1(x: float) -> float:
    return x - math.floor(x)


def _round(x: float) -> int:
    """Java's Math.round: half up, NaN -> 0 (and +-inf to no motor code)."""
    return math.floor(x + 0.5) if math.isfinite(x) else 0


# -------------------------------------------------------------------------------------------- one SPARK


class _Spark:
    def __init__(self, base):
        api = _api
        self.base = base
        self.flex = isinstance(base, api.SparkFlex)
        self.id = int(base.get_device_id())
        self.bus = _can_port(base)
        self.label = ("SPARK Flex " if self.flex else "SPARK MAX ") + str(self.id)
        self.config = base.config_accessor
        where = str(self.id) if self.bus is None else f"{self.bus},{self.id}"
        name = "ScrimmageREV:" + ("SparkFlex[" if self.flex else "SparkMax[") + where + "]"
        device = api.SimDevice(name)
        self.device = device if device else None
        if not self.device:
            _say(f"{self.label} is not simulated: can't create its scrimmage device {name} (two SPARKs with that id?)")
            return
        k_in, k_out = api.SimDevice.Direction.INPUT, api.SimDevice.Direction.OUTPUT
        self.position = device.create_double("position", k_in, math.nan)
        self.velocity = device.create_double("velocity", k_in, 0.0)
        self.vbus = device.create_double("vbus", k_in, 12.0)
        self.current = device.create_double("current", k_in, 0.0)
        self.abs_rotations = device.create_double("absRotations", k_in, 0.0)
        self.motor = device.create_double("motor", k_in, 0.0)
        self.fwd_limit = device.create_boolean("fwdLimit", k_in, False)
        self.rev_limit = device.create_boolean("revLimit", k_in, False)
        self.motor_voltage = device.create_double("motorVoltage", k_out, 0.0)
        self.sim = self.abs_sim = self.fwd_sim = self.rev_sim = None
        self.motor_model: str | None = None  # the DCMotor factory the SparkSim was built with
        self.leader_id = 0                   # 0: not a follower
        self.inverted = self.follow_inverted = self.warned_leader = False
        self.prev_abs = math.nan
        self.frame = 1.0                        # the SPARK's frame against the physical motor's (resolve)

    def prepare(self, dt: float) -> None:
        """Read the config and inputs; (re)build the SparkSim; set the limit switches and absolute encoder."""
        api, config = _api, self.config
        self.leader_id = int(config.get_follower_mode_leader_id())
        self.follow_inverted = bool(config.get_follower_mode_inverted())
        self.inverted = bool(config.get_inverted())
        code = _round(self.motor.get())
        model = {1: "neo", 2: "neo550", 3: "neo_vortex"}.get(code, "neo_vortex" if self.flex else "neo")
        if model != self.motor_model:  # only a different motor: a new SparkSim starts REV's filters over
            sim_cls = api.SparkFlexSim if self.flex else api.SparkMaxSim
            self.sim = sim_cls(self.base, getattr(api.DCMotor, model)(1))
            self.motor_model = model
            self.abs_sim = self.sim.get_absolute_encoder_sim()
            self.fwd_sim = self.sim.get_forward_limit_switch_sim()
            self.rev_sim = self.sim.get_reverse_limit_switch_sim()
        self.fwd_sim.set_pressed(bool(self.fwd_limit.get()))
        self.rev_sim.set_pressed(bool(self.rev_limit.get()))

        # the absolute encoder's raw magnet position, in rotations [0, 1), and rpm: REV's firmware applies the zero
        # offset and inversion the robot configured (REVLib 2027 has no conversion factors)
        r = self.abs_rotations.get()
        self.abs_sim.set_position(_mod1(r))
        if dt > 0:
            self.abs_sim.set_velocity(0.0 if math.isnan(self.prev_abs) else (r - self.prev_abs) / dt * 60.0)
            self.prev_abs = r

    def resolve(self, by_bus_id: dict[tuple[int | None, int], _Spark]) -> None:
        """The SPARK's frame: +1 or -1 from the physical motor's. REV's firmware works before inversion, so a SPARK
        configured inverted, or a follower that follows inverted, turns its motor the other way from what it reports.
        A follower takes its leader's frame (its own inverted setting doesn't count while it follows). A follower's
        leader is the SPARK with the leader id on the follower's own bus: CAN following happens on the wire."""
        top: _Spark | None = self
        sign = 1.0
        depth = 0
        while top is not None and top.leader_id != 0 and depth < 8:
            sign *= -1.0 if top.follow_inverted else 1.0
            nxt = by_bus_id.get((top.bus, top.leader_id))
            if nxt is None or nxt is top:
                if not self.warned_leader:
                    self.warned_leader = True
                    _say(f"{self.label} follows CAN id {top.leader_id}, but the robot program has no SPARK with that "
                         "id; its output stays 0")
                top = None
                break
            top = nxt
            depth += 1
        if top is None or top.leader_id != 0:  # missing leader, or a follower loop: REV drives it at 0
            self.frame = -1.0 if self.inverted else 1.0
        else:
            self.frame = sign * (-1.0 if top.inverted else 1.0)

    def drive(self) -> None:
        """Hand REV the motor's real state in the SPARK's frame (its built-in encoder then follows it exactly, keeping
        any position the robot program set), and send scrimmage the voltage REV applied, on the physical motor."""
        v = self.velocity.get() * self.frame
        rot = self.position.get()
        if math.isnan(rot):  # scrimmage hasn't sent it (yet, or the SPARK is unbound): the velocity alone
            volts = float(self.sim.iterate(v))
        else:
            volts = float(self.sim.iterate(v, rot * self.frame))
        self.motor_voltage.set(volts * self.frame)


# -------------------------------------------------------------------------------------------- the iterate guard


def _blocked(key: str) -> None:
    """A robot-side sim write was ignored: count it and note its first caller. The robot loop prints the summary."""
    with _lock:
        _counts[key] = _counts.get(key, 0) + 1
    if key not in _first_caller:
        _first_caller[key] = _caller()


def _maybe_report(now: float) -> None:
    """From the robot loop (its own thread, between loops): the summary, REPORT_FIRST_DELAY after the first ignored
    write, then at most every REPORT_PERIOD while the count changes. Never from another thread: a line printed there
    can land between a robot print's text and its newline."""
    global _next_report
    with _lock:
        if not _counts:
            return
    if _next_report is None:
        _next_report = now + REPORT_FIRST_DELAY
    if now + 1e-9 < _next_report:
        return
    if report():
        _next_report = now + REPORT_PERIOD


def _caller() -> str:
    """The first frame outside robotpy-rev and this helper: `module.qualname` (lambdas as `outer (lambda)`)."""
    f = sys._getframe(1)
    while f is not None:
        mod = f.f_globals.get("__name__", "?")
        if not (mod == __name__ or mod == "rev" or mod.startswith("rev.") or mod.startswith("scrimmage_lockstep")):
            qual = getattr(f.f_code, "co_qualname", f.f_code.co_name).replace(".<locals>", "")
            if qual.endswith(".<lambda>"):  # like the Java agent's lambda$startSimThread$5 -> startSimThread (lambda)
                qual = qual[: -len(".<lambda>")] + " (lambda)"
            return f"{mod}.{qual}"
        f = f.f_back
    return "?"


def report() -> bool:
    """Print the ignored-writes summary if it changed since the last one; True when it printed."""
    global _last_printed
    with _lock:
        total = sum(_counts.values())
        if total == 0 or total == _last_printed:
            return False
        _last_printed = total
        top = sorted(_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
    listed = "; ".join(f"{k} from {_first_caller.get(k, '?')}" for k, _ in top)
    _say(f"ignored {total} robot-side sim writes ({listed})")
    return True


# -------------------------------------------------------------------------------------------- robotpy-rev / WPILib


class _Missing(Exception):
    pass


class _Api:
    """The robotpy-rev, HAL and WPILib pieces the helper uses, checked up front so a missing one is said plainly."""

    def __init__(self):
        try:
            import hal
            import hal.simulation
            import rev
            import wpilib
            from wpimath import DCMotor
        except ImportError as e:
            raise _Missing(f"can't import {e.name or e}") from e
        self.SparkMax = _need(rev, "rev", "SparkMax", ["get_device_id", "config_accessor"])
        self.SparkFlex = _need(rev, "rev", "SparkFlex", ["get_device_id", "config_accessor"])
        sim_methods = ["iterate", "get_absolute_encoder_sim", "get_forward_limit_switch_sim",
                       "get_reverse_limit_switch_sim"]
        self.SparkMaxSim = _need(rev, "rev", "SparkMaxSim", sim_methods)
        self.SparkFlexSim = _need(rev, "rev", "SparkFlexSim", sim_methods)
        self.REVSim = _need(rev, "rev", "REVSim", ["auto_write_robot_controller_voltage", "noise"])
        _need(rev, "rev", "REVSimNoise", ["set_seed"])
        _need(rev, "rev", "SparkBaseConfigAccessor", ["get_inverted", "get_follower_mode_leader_id",
                                                      "get_follower_mode_inverted"])
        _need(rev, "rev", "SparkAbsoluteEncoderSim", ["set_position", "set_velocity"])
        _need(rev, "rev", "SparkLimitSwitchSim", ["set_pressed"])
        self.DCMotor = DCMotor
        for name in ("neo", "neo550", "neo_vortex"):
            if not hasattr(DCMotor, name):
                raise _Missing(f"no wpimath.DCMotor.{name}")
        self.SimDevice = _need(hal, "hal", "SimDevice", ["create_double", "create_boolean", "Direction"])
        for name in ("INPUT", "OUTPUT"):
            if not hasattr(self.SimDevice.Direction, name):
                raise _Missing(f"no hal.SimDevice.Direction.{name}")
        self.register_callback = _need(hal.simulation, "hal.simulation", "register_sim_periodic_before_callback", [])
        get_time = getattr(_need(wpilib, "wpilib", "RobotController", ["get_time"]), "get_time")
        self.fpga_time = lambda: get_time() / 1e9   # the robot's clock (scrimmage's, under lockstep), in ns


def _need(module, module_name: str, name: str, attrs: list[str]):
    obj = getattr(module, name, None)
    if obj is None:
        raise _Missing(f"no {module_name}.{name}")
    for attr in attrs:
        if not hasattr(obj, attr):
            raise _Missing(f"no {module_name}.{name}.{attr}")
    return obj
