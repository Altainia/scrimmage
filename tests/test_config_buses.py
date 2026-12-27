"""A robot config names a device's CAN bus with `@<bus>`: `TalonFX:1@CAN_S1`. The same kind and ID on two buses are
two devices; one given once with a bus and once without is one device, so it is still a duplicate."""

from pathlib import Path

import mujoco
import pytest

from scrimmage.bindings import EncoderBinding, GyroBinding, MotorBinding, binds_rev, device_key_of, parse_not_modeled
from scrimmage.config import ConfigError, build_world, load_config
from scrimmage.parts.assemble import assemble, not_modeled_mistakes
from scrimmage.parts.model import PartError
from scrimmage.sensors.spec import SensorError, device_key, parse_sensors

TESTS = Path(__file__).parent

MODEL = mujoco.MjModel.from_xml_string("""<mujoco><worldbody><body name="b"><freejoint/><geom size=".1"/>
<body name="arm"><joint name="j" type="hinge"/><geom size=".05"/></body></body></worldbody></mujoco>""")


def motor(**ids) -> MotorBinding:
    return MotorBinding({"joint": "j", **ids}, MODEL)


def robot(*parts):
    return {"part": [{"name": "drive", "stock": "chassis", "ids": {"gyro": "Pigeon2:13"}}, *parts]}


def intake(roller):
    return {"name": "intake", "path": "parts/intake", "attach": "drive.top", "ids": {"roller": roller}}


def part_motor_key(roller):
    (cfg,) = assemble(robot(intake(roller)), TESTS).bindings["motor"]
    return MotorBinding({**cfg, "joint": "j"}, MODEL).device_key


@pytest.mark.parametrize("roller", ["TalonFX:1@CAN_S1", {"ctre": "TalonFX:1@can_s1"}])
def test_a_part_id_with_a_bus_names_the_device_on_it(roller):
    assert part_motor_key(roller) == ("CANMotor", "Talon FX (v6)[can_s1][1]")


def test_a_binding_without_a_bus_keeps_todays_name():
    assert part_motor_key("TalonFX:1") == ("CANMotor", "Talon FX (v6)[1]")


def test_a_rev_spark_on_a_port():
    assert motor(rev="SparkMax:3@CAN_S2").device_key == ("ScrimmageREV", "SparkMax[2,3]")
    assert binds_rev({"part": [{"ids": {"roller": "SparkMax:3@CAN_S2"}}]})


@pytest.mark.parametrize("raw,named", [
    ({"motor": [{"rev": "SparkMax:3@CAN_S2"}]}, True),
    ({"motor": [{"rev": " SparkFlex : 3 @ can_s1 "}]}, True),      # spaced, as split_spec reads it
    ({"encoder": [{"rev": "SparkMaxAbs:3@CAN_D0"}]}, True),
    ({"part": [{"ids": {"roller": {"rev": "SparkMax:3@CAN_S2", "motor": "NEO"}}}]}, True),
    ({"part": [{"ids": {"roller": [" SparkMax:3@CAN_S2", "SparkMax:4"]}}]}, True),
    ({"part": [{"ids": {"enc": "SparkFlexAbs:3@CAN_S1"}}]}, True),
    ({"motor": [{"rev": "SparkMax:3"}]}, False),
    ({"motor": [{"rev": 3}]}, False),
    ({"motor": [{"ctre": "TalonFX:3@CAN_S1"}]}, False),
    ({"part": [{"ids": {"roller": "TalonFX:3@CAN_S1"}}]}, False),
])
def test_binds_rev_bus_reads_every_form_a_rev_binding_takes(raw, named):
    from scrimmage.bindings import binds_rev_bus
    assert binds_rev_bus(raw) is named


def test_a_canivore_and_the_default_bus():
    enc = EncoderBinding({"joint": "j", "ctre": "CANcoder:2@canivore"}, MODEL)
    assert enc.device == "CANcoder (v6)[canivore][2]" and enc.device_key == ("CANEncoder", "CANcoder (v6)[canivore][2]")
    assert motor(ctre="TalonFX:1@default").device == "Talon FX (v6)[][1]"
    gyro = GyroBinding({"body": "b", "ctre": "Pigeon2:4@CAN_S3"}, MODEL)
    assert gyro.device_key == ("CANGyro", "Pigeon 2 (v6)[can_s3][4]")


def test_an_explicit_device_still_wins():
    assert motor(ctre="TalonFX:1@CAN_S1", device="Talon FX (v6)[9]").device == "Talon FX (v6)[9]"


def test_a_rev_spark_takes_only_a_can_port():
    with pytest.raises(ValueError, match="CAN_S0"):
        motor(rev="SparkMax:2@canivore")


def test_a_bare_number_is_no_bus():
    with pytest.raises(ValueError, match="CAN_S0"):
        motor(ctre="TalonFX:1@1")
    with pytest.raises(PartError, match="CAN_S0"):
        assemble(robot(intake("TalonFX:1@1")), TESTS)


def test_a_device_without_a_can_bus_takes_none():
    with pytest.raises(PartError, match="@CAN_S1"):
        assemble(robot(intake("PWM:1@CAN_S1")), TESTS)


def test_device_key_of_carries_the_bus():
    assert device_key_of("motor", {"ctre": "TalonFX:1@CAN_S1"}) == ("TalonFX", 1, "can_s1")
    assert device_key_of("motor", {"ctre": "TalonFX:1"}) == ("TalonFX", 1, None)
    assert device_key_of("encoder", {"rev": "SparkMaxAbs:3@can_s2"}) == ("SPARK MAX", 3, "can_s2")
    assert device_key_of("motor", {"scrimmage": "fl"}) == ("ScrimmageMotor", "fl", None)
    assert device_key_of("motor", {"pwm": 1}) is None


def test_not_modeled_entries_carry_their_bus():
    devices, slots = parse_not_modeled(["TalonFX:11@CAN_S3", "SparkMax:4", "SimMotor:fl", "CANcoder:2@default"])
    assert devices == {("TalonFX", 11, "can_s3"), ("SPARK MAX", 4, None), ("ScrimmageMotor", "fl", None),
                       ("CANcoder", 2, "")}
    assert slots == set()
    with pytest.raises(ValueError, match="CAN_S0"):
        parse_not_modeled(["SparkMax:4@canivore"])


def test_lasercan_takes_no_bus_yet():
    with pytest.raises(ValueError, match="LaserCAN takes no bus yet") as e:
        parse_not_modeled(["LaserCAN:5@CAN_S1"])
    assert "@CAN_S1" in str(e.value)
    with pytest.raises(SensorError, match="LaserCAN takes no bus yet"):
        parse_sensors([dist(grapple="LaserCAN:5@CAN_S1")])


def test_not_modeled_bound_warning_goes_by_bus():
    def mistakes(entry, ctre):
        cfg = {"robot_program": {"not_modeled": [entry]}}
        return not_modeled_mistakes(cfg, [], {"motor": [{"ctre": ctre}]})
    assert mistakes("TalonFX:1@CAN_S1", "TalonFX:1@can_s1")
    assert mistakes("TalonFX:1@CAN_S1", "TalonFX:1")            # the bus-less binding may well be that one
    assert mistakes("TalonFX:1", "TalonFX:1")
    assert not mistakes("TalonFX:1@CAN_S1", "TalonFX:1@CAN_S2")
    assert not mistakes("TalonFX:1", "TalonFX:1@CAN_S2")        # leaves out a TalonFX 1 on the other buses


def dist(**kw) -> dict:
    return {"name": "d", "kind": "distance", "body": "a.b", "at": [0, 0, 0], "toward": [1, 0, 0], **kw}


def test_a_canrange_on_a_bus():
    s, = parse_sensors([dist(ctre="CANrange:5@CAN_S1")])
    assert s.device == "CANrange" and s.device_id == 5 and s.device_bus == "can_s1"
    assert device_key(s) == ("CAN", "CANrange (v6)[can_s1][5]")
    s, = parse_sensors([dist(ctre="CANrange:5")])
    assert s.device_bus is None and device_key(s) == ("CAN", "CANrange (v6)[5]")


def test_two_canranges_with_one_id_on_two_buses():
    parse_sensors([dist(ctre="CANrange:5@CAN_S1"), {**dist(ctre="CANrange:5@CAN_S2"), "name": "e"}])
    for other in ("CANrange:5", "CANrange:5@can_s1"):
        with pytest.raises(SensorError, match="a device is one sensor"):
            parse_sensors([dist(ctre="CANrange:5@CAN_S1"), {**dist(ctre=other), "name": "e"}])


def _config_with(tmp_path, extra: str):
    base = (TESTS / "fake_robot.toml").read_text()
    base = base.replace('"models/', f'"{(TESTS / "models").as_posix()}/')
    p = tmp_path / "buses.toml"
    p.write_text(base + "\n" + extra)
    return load_config(p)


MOTOR = """
[[motor]]
name = "{name}"
ctre = "{ctre}"
joint = "left_center"
motor = "KrakenX60"
gear_ratio = 10.0
"""


def two_motors(tmp_path, a, b):
    return build_world(_config_with(tmp_path, MOTOR.format(name="m1", ctre=a) + MOTOR.format(name="m2", ctre=b)))


def test_one_id_on_two_buses_is_two_devices(tmp_path):
    w = two_motors(tmp_path, "TalonFX:1@CAN_S1", "TalonFX:1@CAN_S2")
    assert {m.device for m in w.motors} >= {"Talon FX (v6)[can_s1][1]", "Talon FX (v6)[can_s2][1]"}


@pytest.mark.parametrize("a,b", [("TalonFX:1@CAN_S1", "TalonFX:1"), ("TalonFX:1", "TalonFX:1@CAN_S1"),
                                 ("TalonFX:1", "TalonFX:1"), ("TalonFX:1@CAN_S1", "TalonFX:1@can_s1")])
def test_one_device_bound_twice_is_refused(tmp_path, a, b):
    with pytest.raises(ConfigError, match="is bound by motor m1 and motor m2"):
        two_motors(tmp_path, a, b)


def test_a_device_bound_twice_is_named_as_written(tmp_path):
    with pytest.raises(ConfigError, match=r"TalonFX:1@CAN_S1 is bound by motor m1 and motor m2"):
        two_motors(tmp_path, "TalonFX:1@CAN_S1", "TalonFX:1@can_s1")
    with pytest.raises(ConfigError, match=r"TalonFX:1@CAN_S1 is bound by motor m1 and motor m2"):
        two_motors(tmp_path, "TalonFX:1", "TalonFX:1@CAN_S1")
