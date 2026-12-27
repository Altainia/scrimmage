"""The RobotPy REV helper (lockstep/scrimmage_lockstep/rev.py) against fake `rev`, `hal`, `wpilib` and `wpimath` modules.

The helper drives REVLib 2027's simulation: these tests check its rules (each SPARK's frame, followers, the raw
absolute position, dt, rebuilding only on a motor change, the iterate guard). The fakes model just enough of REVLib
2027's SparkSim: `iterate` takes the plant's velocity (and position) and returns the voltage REV's firmware applied,
in the SPARK's frame, a follower applying its leader's; the sensor sims belong to the SPARK, as REV's sim state does.
"""

import enum
import importlib.util
import math
import sys
import threading
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PKG_DIR = ROOT / "lockstep" / "scrimmage_lockstep"
P = "scrimmage rev helper: "


# ---------------------------------------------------------------------------------------------------- fakes


class Value:
    def __init__(self, v):
        self.v = v

    def get(self):
        return self.v

    def set(self, v):
        self.v = v


class Sensor:
    """A SparkAbsoluteEncoderSim / SparkLimitSwitchSim stand-in."""

    def __init__(self):
        self.position = 0.0
        self.velocity = 0.0
        self.pressed = False

    def set_position(self, p):
        self.position = p

    def get_position(self):
        return self.position

    def set_velocity(self, v):
        self.velocity = v

    def get_velocity(self):
        return self.velocity

    def set_pressed(self, p):
        self.pressed = p

    def get_pressed(self):
        return self.pressed


BUS = 12.0   # V: the fake firmware's bus (REV's simulated battery)
# WPILib's CANPort, as robotpy's wpilib.CANPort: an enum whose value is the port's number
CANPort = enum.IntEnum("CANPort", [("CAN_S0", 0), ("CAN_S1", 1), ("CAN_S2", 2), ("CAN_S3", 3), ("CAN_S4", 4),
                                   ("CAN_D0", 5)])


def make_rev(missing=()):
    rev = types.ModuleType("rev")
    sparks = {}   # (CAN port, device id) -> SPARK, as the fake firmware's CAN buses see them

    class SparkBaseConfigAccessor:
        def __init__(self):
            self.inverted, self.leader, self.follow_inverted = False, 0, False

        def get_inverted(self):
            if isinstance(self.inverted, Exception):
                raise self.inverted
            return self.inverted

        def get_follower_mode_leader_id(self):
            return self.leader

        def get_follower_mode_inverted(self):
            return self.follow_inverted

    class SparkLowLevel:
        class MotorType:
            BRUSHLESS = "BRUSHLESS"
            BRUSHED = "BRUSHED"

    class SparkBase(SparkLowLevel):
        config_accessor = property(lambda self: self._config)

        def __init__(self, can_port, device_id, type):
            self.can_port = CANPort[can_port] if isinstance(can_port, str) else can_port
            self.device_id, self.motor_type = device_id, type
            self._config = SparkBaseConfigAccessor()
            self.duty = 0.0
            # REV's sim state belongs to the device: every SparkSim of this SPARK sees the same sensors
            self.abs, self.fwd, self.rev = Sensor(), Sensor(), Sensor()
            sparks.setdefault((self.can_port, device_id), self)

        def get_device_id(self):
            return self.device_id

        def get_can_port(self):
            return self.can_port

        def set_throttle(self, duty):
            self.duty = duty

    class SparkMax(SparkBase):
        pass

    class SparkFlex(SparkBase):
        pass

    class SparkSim:
        """REVLib 2027's: iterate hands over the plant's state and returns the voltage the firmware applied, in the
        SPARK's frame (before any inversion); a follower applies its leader's, unsigned by the follow inversion."""
        created = []

        def __init__(self, spark, motor):
            self.spark, self.motor = spark, motor
            self.iterations = []    # (velocity, position or None)
            self.fail = None
            SparkSim.created.append(self)

        def iterate(self, velocity, position=None):
            if self.fail:
                raise self.fail
            self.iterations.append((velocity, position))
            leader = self.spark.config_accessor.leader
            src = self.spark if leader == 0 else sparks.get((self.spark.can_port, leader))   # on its own bus
            return 0.0 if src is None else src.duty * BUS

        def get_absolute_encoder_sim(self):
            return self.spark.abs

        def get_forward_limit_switch_sim(self):
            return self.spark.fwd

        def get_reverse_limit_switch_sim(self):
            return self.spark.rev

    class SparkMaxSim(SparkSim):
        def iterate(self, velocity, position=None):  # robotpy-rev: each sim class may define its own iterate
            return super().iterate(velocity, position)

    class SparkFlexSim(SparkSim):
        pass

    class REVSimNoise:
        def __init__(self):
            self.seed = None

        def set_seed(self, seed):
            self.seed = seed

    class REVSim:
        auto_write = True
        _noise = REVSimNoise()

        @staticmethod
        def auto_write_robot_controller_voltage(on):
            REVSim.auto_write = on

        @staticmethod
        def noise():
            return REVSim._noise

    for cls in (SparkBaseConfigAccessor, SparkLowLevel, SparkBase, SparkMax, SparkFlex, SparkSim, SparkMaxSim,
                SparkFlexSim, REVSimNoise, REVSim):
        setattr(rev, cls.__name__, cls)
    rev.SparkAbsoluteEncoderSim = rev.SparkLimitSwitchSim = Sensor
    for name in missing:
        delattr(rev, name)
    return rev


class Fakes:
    def __init__(self, rev_missing=()):
        self.rev = make_rev(rev_missing)
        self.devices = {}
        self.callbacks = []
        self.now = 0.0
        fakes = self

        class SimDevice:
            class Direction:
                INPUT, OUTPUT, BIDIR = 0, 1, 2

            def __init__(self, name):
                self.name = name
                self.ok = name not in fakes.devices
                self.values = {}
                if self.ok:
                    fakes.devices[name] = self

            def __bool__(self):
                return self.ok

            def create_double(self, name, direction, initial):
                v = self.values[name] = Value(initial)
                return v

            create_boolean = create_double

        self.hal = types.ModuleType("hal")
        self.hal.SimDevice = SimDevice
        self.hal_sim = types.ModuleType("hal.simulation")
        self.hal_sim.register_sim_periodic_before_callback = lambda cb: self.callbacks.append(cb) or ("SimCB", cb)
        self.hal.simulation = self.hal_sim
        self.wpilib = types.ModuleType("wpilib")
        # the robot's clock, in nanoseconds
        self.wpilib.RobotController = types.SimpleNamespace(get_time=lambda: round(fakes.now * 1e9))
        self.wpilib.CANPort = CANPort

        class DCMotor:
            def __init__(self, name, n):
                self.name, self.n = name, n

            @staticmethod
            def neo(n=1):
                return DCMotor("neo", n)

            @staticmethod
            def neo550(n=1):
                return DCMotor("neo550", n)

            @staticmethod
            def neo_vortex(n=1):
                return DCMotor("neo_vortex", n)

        self.wpimath = types.ModuleType("wpimath")
        self.wpimath.DCMotor = DCMotor

    def modules(self):
        return {"rev": self.rev, "hal": self.hal, "hal.simulation": self.hal_sim, "wpilib": self.wpilib,
                "wpimath": self.wpimath}

    def device(self, spark):
        kind = "SparkFlex" if isinstance(spark, self.rev.SparkFlex) else "SparkMax"
        return self.devices[f"ScrimmageREV:{kind}[{spark.get_can_port().value},{spark.get_device_id()}]"].values

    def sim(self, spark):
        """The helper's (latest) SparkSim for this SPARK."""
        return [s for s in self.rev.SparkSim.created if s.spark is spark][-1]


def load_package(monkeypatch):
    """Import scrimmage_lockstep (and so scrimmage_lockstep.rev) from the source tree, fresh, as `scrimmage_lockstep`."""
    for name in ("scrimmage_lockstep", "scrimmage_lockstep.rev"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    spec = importlib.util.spec_from_file_location("scrimmage_lockstep", PKG_DIR / "__init__.py",
                                                  submodule_search_locations=[str(PKG_DIR)])
    pkg = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "scrimmage_lockstep", pkg)
    spec.loader.exec_module(pkg)
    return pkg


@pytest.fixture
def env(monkeypatch, capsys):
    """Fake modules installed; the helper loaded from source and installed (its "loaded" line already read)."""
    fakes = Fakes()
    for name, mod in fakes.modules().items():
        monkeypatch.setitem(sys.modules, name, mod)
    load_package(monkeypatch)
    helper = importlib.import_module("scrimmage_lockstep.rev")
    helper.install()
    capsys.readouterr()
    fakes.helper = helper
    return fakes


def spark(env, id_, flex=False, port="CAN_S0"):
    cls = env.rev.SparkFlex if flex else env.rev.SparkMax
    return cls(port, id_, cls.MotorType.BRUSHLESS)


def step(env, dt=0.02):
    env.now += dt
    env.helper.loop_once(env.now)


# ---------------------------------------------------------------------------------------------------- install


def test_install_is_a_no_op_without_rev(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "rev", None)  # `import rev` raises ImportError
    load_package(monkeypatch)
    helper = importlib.import_module("scrimmage_lockstep.rev")
    helper.install()
    assert capsys.readouterr().out == ""
    assert helper.HELPER_PREFIX == P


def test_install_says_loaded_with_the_package_version(monkeypatch, capsys):
    fakes = Fakes()
    for name, mod in fakes.modules().items():
        monkeypatch.setitem(sys.modules, name, mod)
    load_package(monkeypatch)
    helper = importlib.import_module("scrimmage_lockstep.rev")
    monkeypatch.setattr(helper, "_version", lambda: "9.8.7")
    helper.install()
    helper.install()  # a second call changes nothing
    assert capsys.readouterr().out == P + "loaded (python 9.8.7)\n"


def test_version_is_the_installed_distribution_version(monkeypatch):
    import importlib.metadata
    load_package(monkeypatch)
    helper = importlib.import_module("scrimmage_lockstep.rev")
    try:
        expected = importlib.metadata.version("scrimmage-lockstep")
    except importlib.metadata.PackageNotFoundError:
        expected = "unknown"
    assert helper._version() == expected


def test_load_extension_installs_the_rev_helper(monkeypatch, capsys, tmp_path):
    fakes = Fakes()
    for name, mod in fakes.modules().items():
        monkeypatch.setitem(sys.modules, name, mod)
    fakes.hal.load_one_extension = lambda path: 0
    pkg = load_package(monkeypatch)
    lib = tmp_path / "lib.so"
    lib.write_bytes(b"")
    monkeypatch.setattr(pkg, "library_path", lambda: lib)
    pkg.load_extension()
    assert capsys.readouterr().out.startswith(P + "loaded (python ")
    spark(fakes, 1)
    assert len(fakes.callbacks) == 1


def test_load_extension_survives_a_failing_rev_helper(monkeypatch, tmp_path, caplog):
    fakes = Fakes()
    for name, mod in fakes.modules().items():
        monkeypatch.setitem(sys.modules, name, mod)
    fakes.hal.load_one_extension = lambda path: 0
    pkg = load_package(monkeypatch)
    lib = tmp_path / "lib.so"
    lib.write_bytes(b"")
    monkeypatch.setattr(pkg, "library_path", lambda: lib)
    helper = importlib.import_module("scrimmage_lockstep.rev")

    def boom():
        raise RuntimeError("boom")

    monkeypatch.setattr(helper, "install", boom)
    pkg.load_extension()  # doesn't raise
    assert "boom" in caplog.text


# ---------------------------------------------------------------------------------------------------- registering


def test_every_import_style_and_construction_registers(env):
    from rev import SparkMax  # noqa: the fake, imported after install()

    class MySpark(env.rev.SparkMax):
        def __init__(self, id_):
            super().__init__("CAN_S0", id_, env.rev.SparkMax.MotorType.BRUSHLESS)
            self.extra = True

    a = SparkMax("CAN_S0", 1, SparkMax.MotorType.BRUSHLESS)
    b = env.rev.SparkMax(can_port="CAN_S0", device_id=2, type=SparkMax.MotorType.BRUSHED)
    c = MySpark(3)
    d = env.rev.SparkFlex("CAN_S0", 4, env.rev.SparkFlex.MotorType.BRUSHLESS)
    assert (a.device_id, a.motor_type) == (1, "BRUSHLESS")
    assert (b.device_id, b.motor_type) == (2, "BRUSHED")  # keyword arguments pass through unchanged
    assert c.extra and c.device_id == 3
    assert len(env.callbacks) == 1  # the first SPARK hooks the robot loop, once
    step(env)
    assert sorted(env.devices) == ["ScrimmageREV:SparkFlex[0,4]", "ScrimmageREV:SparkMax[0,1]",
                                   "ScrimmageREV:SparkMax[0,2]", "ScrimmageREV:SparkMax[0,3]"]
    assert env.sim(d).motor.name == "neo_vortex" and env.sim(a).motor.name == "neo"
    assert isinstance(env.sim(d), env.rev.SparkFlexSim) and isinstance(env.sim(a), env.rev.SparkMaxSim)


def test_the_callback_steps_with_the_robot_clock(env):
    s = spark(env, 1)
    env.now = 1.0
    env.callbacks[0]()
    env.device(s)["absRotations"].set(0.05)
    env.now = 1.05
    env.callbacks[0]()
    assert s.abs.velocity == pytest.approx(0.05 / 0.05 * 60.0)   # dt from the robot's clock (ns)


def test_a_duplicate_device_name_is_not_simulated(env, capsys):
    spark(env, 5)
    spark(env, 5)
    step(env)
    assert capsys.readouterr().out == (P + "SPARK MAX 5 is not simulated: can't create its scrimmage device "
                                       "ScrimmageREV:SparkMax[0,5] (two SPARKs with that id?)\n")


def test_the_helper_name_carries_the_sparks_can_bus(env, capsys):
    """Two SPARK MAX 3s on two buses are two SPARKs: each helper is named for its bus (WPILib's CANPort value), as
    REVLib names its own SimDevice ("SPARK MAX [1,3]")."""
    spark(env, 3, port="CAN_S1")
    spark(env, 3, port="CAN_S2")
    spark(env, 7, port="CAN_D0")
    step(env)
    assert sorted(env.devices) == ["ScrimmageREV:SparkMax[1,3]", "ScrimmageREV:SparkMax[2,3]",
                                   "ScrimmageREV:SparkMax[5,7]"]
    assert capsys.readouterr().out == ""


def test_a_spark_whose_bus_cant_be_read_keeps_the_old_name(env, capsys):
    class NoPort(env.rev.SparkMax):
        def get_can_port(self):
            raise AttributeError("get_can_port")

    NoPort("CAN_S1", 3, env.rev.SparkMax.MotorType.BRUSHLESS)
    step(env)
    assert sorted(env.devices) == ["ScrimmageREV:SparkMax[3]"]
    assert capsys.readouterr().out == ""


def test_missing_rev_api_is_unavailable_once_and_robot_iterate_passes_through(monkeypatch, capsys):
    fakes = Fakes(rev_missing=("SparkFlexSim",))
    for name, mod in fakes.modules().items():
        monkeypatch.setitem(sys.modules, name, mod)
    load_package(monkeypatch)
    helper = importlib.import_module("scrimmage_lockstep.rev")
    helper.install()
    capsys.readouterr()
    a = spark(fakes, 1)
    spark(fakes, 2)
    assert capsys.readouterr().out == P + "REV sim unavailable: no rev.SparkFlexSim\n"
    assert fakes.callbacks == []
    robot_sim = fakes.rev.SparkMaxSim(a, fakes.wpimath.DCMotor.neo(1))
    robot_sim.iterate(1.0)  # the robot's own sim physics keeps working
    assert robot_sim.iterations == [(1.0, None)]


# ---------------------------------------------------------------------------------------------------- the loop


def test_rev_is_seeded_and_leaves_the_battery_voltage_to_scrimmage(env):
    spark(env, 1)
    assert env.rev.REVSim.auto_write is False          # scrimmage writes the robot controller's input voltage
    assert env.rev.REVSim.noise().seed == env.helper.NOISE_SEED


def test_velocity_and_position_in_the_sparks_frame(env):
    s = spark(env, 1)
    step(env)
    dev = env.device(s)
    dev["velocity"].set(600.0)
    step(env)
    assert env.sim(s).iterations[-1] == (600.0, None)  # no position from scrimmage yet: the velocity alone
    dev["position"].set(2.5)
    step(env)
    assert env.sim(s).iterations[-1] == (600.0, 2.5)
    s.config_accessor.inverted = True  # the SPARK's frame is the physical one negated
    step(env)
    assert env.sim(s).iterations[-1] == (-600.0, -2.5)


def test_motor_voltage_is_the_applied_voltage_on_the_physical_motor(env):
    s = spark(env, 1)
    s.duty = 0.25
    step(env)
    assert env.device(s)["motorVoltage"].get() == pytest.approx(3.0)
    s.config_accessor.inverted = True
    step(env)
    assert env.device(s)["motorVoltage"].get() == pytest.approx(-3.0)


def test_limit_switches(env):
    s = spark(env, 1)
    step(env)
    env.device(s)["fwdLimit"].set(True)
    step(env)
    assert s.fwd.pressed is True and s.rev.pressed is False
    env.device(s)["fwdLimit"].set(False)
    env.device(s)["revLimit"].set(True)
    step(env)
    assert s.fwd.pressed is False and s.rev.pressed is True


def test_the_absolute_encoder_gets_the_raw_magnet_position_and_rpm(env):
    """REV's firmware applies the robot's zero offset and inversion itself."""
    s = spark(env, 1)
    step(env)
    dev = env.device(s)
    dev["absRotations"].set(5.30)
    step(env)
    assert s.abs.position == pytest.approx(0.30)
    assert s.abs.velocity == pytest.approx(5.30 / 0.02 * 60.0)   # from the start's 0
    dev["absRotations"].set(5.32)
    step(env, 0.04)
    assert s.abs.position == pytest.approx(0.32)
    assert s.abs.velocity == pytest.approx(0.02 / 0.04 * 60.0)


def test_the_first_loop_dt_is_0_02_and_dt_le_0_keeps_the_velocity(env):
    s = spark(env, 1)
    env.helper.loop_once(10.0)
    env.device(s)["absRotations"].set(0.01)
    env.helper.loop_once(10.02)
    assert s.abs.velocity == pytest.approx(0.01 / 0.02 * 60.0)
    env.helper.loop_once(10.02)  # dt = 0
    env.helper.loop_once(9.0)    # dt < 0
    assert s.abs.velocity == pytest.approx(0.01 / 0.02 * 60.0)
    assert len(env.sim(s).iterations) == 4   # iterated every loop all the same: REV never runs its own plant on it


def test_followers_drive_their_motors_as_their_leader_does(env):
    leader = spark(env, 1)
    leader.config_accessor.inverted = True
    leader.duty = 0.5
    follower = spark(env, 2)
    follower.config_accessor.leader = 1
    follower.config_accessor.follow_inverted = True
    plain = spark(env, 3)
    plain.config_accessor.leader = 1
    plain.config_accessor.inverted = True   # a follower's own inverted setting doesn't count while it follows
    step(env)
    assert env.device(leader)["motorVoltage"].get() == pytest.approx(-6.0)
    assert env.device(follower)["motorVoltage"].get() == pytest.approx(6.0)
    assert env.device(plain)["motorVoltage"].get() == pytest.approx(-6.0)
    # every follower is iterated too, in its own frame (its leader's, turned round by the follow inversion)
    env.device(follower)["velocity"].set(100.0)
    env.device(plain)["velocity"].set(100.0)
    step(env)
    assert env.sim(follower).iterations[-1] == (100.0, None)
    assert env.sim(plain).iterations[-1] == (-100.0, None)


def test_a_follower_follows_the_leader_on_its_own_bus(env):
    """CAN following happens on the wire: a follower of 3 on CAN_S2 follows SPARK 3 on CAN_S2, not CAN_S1's."""
    one = spark(env, 3, port="CAN_S1")
    one.duty = 0.25
    two = spark(env, 3, port="CAN_S2")
    two.duty = 0.5
    two.config_accessor.inverted = True
    follower = spark(env, 4, port="CAN_S2")
    follower.config_accessor.leader = 3
    step(env)
    assert env.device(one)["motorVoltage"].get() == pytest.approx(3.0)
    assert env.device(two)["motorVoltage"].get() == pytest.approx(-6.0)
    assert env.device(follower)["motorVoltage"].get() == pytest.approx(-6.0)   # CAN_S2's leader, inverted
    env.device(follower)["velocity"].set(100.0)
    step(env)
    assert env.sim(follower).iterations[-1] == (-100.0, None)   # in its leader's frame


def test_a_leader_on_another_bus_is_not_followed(env, capsys):
    leader = spark(env, 9, port="CAN_S1")
    leader.duty = 0.5
    f = spark(env, 4, port="CAN_S2")
    f.config_accessor.leader = 9
    step(env)
    assert capsys.readouterr().out == (P + "SPARK MAX 4 follows CAN id 9, but the robot program has no SPARK with "
                                       "that id; its output stays 0\n")
    assert env.device(f)["motorVoltage"].get() == 0.0


def test_a_follower_of_a_missing_leader_outputs_0_and_says_so_once(env, capsys):
    f = spark(env, 4)
    f.config_accessor.leader = 9
    step(env)
    step(env)
    assert capsys.readouterr().out == (P + "SPARK MAX 4 follows CAN id 9, but the robot program has no SPARK with "
                                       "that id; its output stays 0\n")
    assert env.device(f)["motorVoltage"].get() == 0.0


def test_rebuild_only_when_the_motor_changes(env):
    s = spark(env, 1)
    step(env)
    step(env)
    sims = lambda: [x for x in env.rev.SparkSim.created if x.spark is s]  # noqa: E731
    assert len(sims()) == 1
    env.device(s)["motor"].set(1.0)  # NEO: a SPARK MAX's usual motor already
    step(env)
    assert len(sims()) == 1
    env.device(s)["motor"].set(2.0)
    step(env)
    step(env)
    assert [x.motor.name for x in sims()] == ["neo", "neo550"]
    f = spark(env, 2, flex=True)
    step(env)
    env.device(f)["motor"].set(3.0)
    step(env)
    assert len([x for x in env.rev.SparkSim.created if x.spark is f]) == 1


def test_a_throwing_spark_is_dropped_and_the_others_continue(env, capsys):
    bad = spark(env, 7)
    good = spark(env, 8)
    good.duty = 1.0
    step(env)
    env.sim(bad).fail = RuntimeError("boom")
    step(env)  # doesn't raise
    out = capsys.readouterr().out
    assert out == P + "SPARK MAX 7 is no longer simulated: RuntimeError: boom\n"
    n = len(env.sim(good).iterations)
    step(env)
    assert len(env.sim(good).iterations) == n + 1
    assert env.device(good)["motorVoltage"].get() == pytest.approx(12.0)
    assert capsys.readouterr().out == ""


def test_a_spark_failing_in_prepare_is_dropped(env, capsys):
    bad = spark(env, 7)
    good = spark(env, 8)
    bad.config_accessor.inverted = ValueError("bad config")
    step(env)
    assert capsys.readouterr().out == P + "SPARK MAX 7 is no longer simulated: ValueError: bad config\n"
    assert len(env.sim(good).iterations) == 1


def test_a_failing_loop_never_raises_and_says_once(env, capsys, monkeypatch):
    spark(env, 1)

    def boom():
        raise RuntimeError("loop broke")

    monkeypatch.setattr(env.helper, "_add_pending", boom)
    step(env)
    step(env)
    assert capsys.readouterr().out == P + "REV helper failed in the REV robot-loop step: RuntimeError: loop broke\n"


# ---------------------------------------------------------------------------------------------------- iterate guard


def robot_simulation_periodic(sim):
    sim.iterate(100.0)


def test_robot_iterate_is_ignored_and_counted(env, capsys):
    s = spark(env, 1)
    robot_sim = env.rev.SparkMaxSim(s, env.wpimath.DCMotor.neo(1))
    robot_simulation_periodic(robot_sim)
    robot_simulation_periodic(robot_sim)
    flex_sim = env.rev.SparkFlexSim(spark(env, 2, flex=True), env.wpimath.DCMotor.neo_vortex(1))
    # REVLib 2027's iterate returns the volts it applied, which robot code may use: an ignored call gives 0 V
    assert flex_sim.iterate(1.0) == 0.0
    assert robot_sim.iterations == [] and flex_sim.iterations == []
    env.helper.report()
    assert capsys.readouterr().out == (P + "ignored 3 robot-side sim writes (SparkSim.iterate from "
                                       "test_rev_py_helper.robot_simulation_periodic)\n")
    env.helper.report()  # nothing new: no line
    assert capsys.readouterr().out == ""
    step(env)
    assert len(env.sim(s).iterations) == 1  # the helper's own calls go through


def test_lambda_callers_are_named_like_the_java_agent(env, capsys):
    s = spark(env, 1)
    robot_sim = env.rev.SparkMaxSim(s, env.wpimath.DCMotor.neo(1))

    def start_sim_thread():
        f = lambda: robot_sim.iterate(1.0)  # noqa: E731
        f()

    start_sim_thread()
    env.helper.report()
    out = capsys.readouterr().out
    assert out.endswith("start_sim_thread (lambda))\n"), out


def test_the_summary_lists_the_top_three(env, capsys):
    for i in range(5):
        env.helper._blocked("b")
    for i in range(5):
        env.helper._blocked("a")
    env.helper._blocked("c")
    env.helper._blocked("c")
    env.helper._blocked("d")
    env.helper.report()
    out = capsys.readouterr().out
    assert out.startswith(P + "ignored 13 robot-side sim writes (a from ")
    assert "; b from " in out and "; c from " in out and "d from" not in out


def test_the_summary_is_printed_by_the_robot_loop_not_a_thread(env, capsys):
    """The ignored-writes summary comes from the robot loop's own thread, between loops, never from a timer thread:
    a line printed from another thread could land between a robot print's text and its newline (CI, 2026-12-20:
    "0.0000scrimmage rev helper: ..."). First 0.1 s of robot time after the first ignored write, then at most every
    5 s while the count changes."""
    s = spark(env, 1)
    robot_sim = env.rev.SparkSim(s, env.wpimath.DCMotor.neo(1))
    step(env)
    capsys.readouterr()
    robot_sim.iterate(100.0)
    assert not any(t.name == "scrimmage-rev-report" for t in threading.enumerate())
    step(env)
    assert capsys.readouterr().out == ""                        # not yet 0.1 s
    for _ in range(5):
        step(env)
    assert capsys.readouterr().out.startswith(P + "ignored 1 robot-side sim writes (SparkSim.iterate from ")
    robot_sim.iterate(100.0)
    for _ in range(200):                                         # 4 s
        step(env)
    assert capsys.readouterr().out == ""
    for _ in range(60):
        step(env)
    assert capsys.readouterr().out.startswith(P + "ignored 2 robot-side sim writes")
    for _ in range(300):
        step(env)
    assert capsys.readouterr().out == ""                        # nothing new: no line


def test_math_helpers():
    # a sanity check on the module's tiny helpers (loaded standalone, no fakes needed)
    spec = importlib.util.spec_from_file_location("_rev_helper_standalone", PKG_DIR / "rev.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod._mod1(-0.25) == pytest.approx(0.75) and mod._mod1(2.5) == pytest.approx(0.5)


# ---------------------------------------------------------------------------------------------------- fix round 1


def test_robot_iterate_on_the_base_sparksim_is_ignored(env, capsys):
    s = spark(env, 1)
    robot_sim = env.rev.SparkSim(s, env.wpimath.DCMotor.neo(1))  # robotpy-rev's base class can be built directly
    robot_sim.iterate(100.0)
    assert robot_sim.iterations == []
    env.helper.report()
    assert capsys.readouterr().out.startswith(P + "ignored 1 robot-side sim writes (SparkSim.iterate from ")


def install_after(monkeypatch, capsys, build):
    """Fakes in place, `build(fakes)` run before install() (robot.py imported before load_extension), then install."""
    fakes = Fakes()
    for name, mod in fakes.modules().items():
        monkeypatch.setitem(sys.modules, name, mod)
    load_package(monkeypatch)
    helper = importlib.import_module("scrimmage_lockstep.rev")
    fakes.helper = helper
    built = build(fakes)
    helper.install()
    capsys.readouterr()
    return fakes, built


def test_a_spark_built_before_install_registers_when_a_sim_is_built_for_it(monkeypatch, capsys):
    env, s = install_after(monkeypatch, capsys, lambda f: spark(f, 3))
    assert env.callbacks == []  # not known yet
    robot_sim = env.rev.SparkMaxSim(s, env.wpimath.DCMotor.neo(1))
    assert len(env.callbacks) == 1
    s.duty = 0.5
    step(env)
    assert env.device(s)["motorVoltage"].get() == pytest.approx(6.0)  # driven by the helper
    assert env.sim(s) is not robot_sim and len(env.sim(s).iterations) == 1
    robot_sim.iterate(1.0)  # now the helper drives it: the robot's own physics is ignored
    assert robot_sim.iterations == []
    env.helper.report()
    assert capsys.readouterr().out.startswith(P + "ignored 1 robot-side sim writes")


def test_a_sim_built_before_install_passes_through(monkeypatch, capsys):
    def build(f):
        s = spark(f, 3)
        return f.rev.SparkSim(s, f.wpimath.DCMotor.neo(1))

    env, robot_sim = install_after(monkeypatch, capsys, build)
    robot_sim.iterate(1.0)  # the helper doesn't drive this SPARK: the robot's own physics keeps working
    assert robot_sim.iterations == [(1.0, None)]
    env.helper.report()
    assert capsys.readouterr().out == ""


def test_a_spark_the_helper_does_not_drive_passes_through(env, capsys):
    spark(env, 5)
    dup = spark(env, 5)
    bad = spark(env, 6)
    step(env)
    env.sim(bad).fail = RuntimeError("boom")
    step(env)
    capsys.readouterr()
    for s in (dup, bad):
        robot_sim = env.rev.SparkMaxSim(s, env.wpimath.DCMotor.neo(1))
        robot_sim.fail = None
        robot_sim.iterate(1.0)
        assert robot_sim.iterations == [(1.0, None)]
    assert env.callbacks and len(env.callbacks) == 1
    env.helper.report()
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("code, model", [(math.nan, "neo"), (2.5, "neo_vortex"), (1.5, "neo550"), (math.inf, "neo")])
def test_the_motor_code_rounds_like_java(env, capsys, code, model):
    s = spark(env, 1)
    step(env)
    env.device(s)["motor"].set(code)
    step(env)
    assert env.sim(s).motor.name == model
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("body, reason", [
    ("raise RuntimeError('broken build')", "RuntimeError: broken build"),
    ("import zzz_no_such_module", "ModuleNotFoundError: No module named 'zzz_no_such_module'"),
])
def test_a_broken_robotpy_rev_is_unavailable(monkeypatch, capsys, tmp_path, body, reason):
    (tmp_path / "rev").mkdir()
    (tmp_path / "rev" / "__init__.py").write_text(body + "\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.delitem(sys.modules, "rev", raising=False)
    load_package(monkeypatch)
    helper = importlib.import_module("scrimmage_lockstep.rev")
    monkeypatch.setattr(helper, "_version", lambda: "0.2.0")
    helper.install()  # doesn't raise
    assert capsys.readouterr().out == P + "loaded (python 0.2.0)\n" + P + "REV sim unavailable: " + reason + "\n"
    monkeypatch.delitem(sys.modules, "rev", raising=False)
