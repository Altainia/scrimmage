"""Bindings on WPILib 2027's HALSim WebSocket keys: PWM motor controllers, the onboard IMU, the Systemcore battery."""

import math

import mujoco
import pytest

from scrimmage.bindings import GyroBinding, MotorBinding
from scrimmage.bridge import BUILTIN_WS_TYPES
from scrimmage.protocol import HalState, pwm_key

XML = """
<mujoco>
  <worldbody>
    <body name="chassis" pos="0 0 0.1">
      <freejoint name="free"/>
      <geom type="box" size="0.3 0.3 0.05" mass="20"/>
      <body name="wheel">
        <joint name="axle" type="hinge" axis="0 1 0"/>
        <geom type="cylinder" size="0.05 0.02" mass="0.5"/>
      </body>
    </body>
  </worldbody>
</mujoco>
"""


@pytest.fixture
def model():
    return mujoco.MjModel.from_xml_string(XML)


def test_pwm_key_is_the_motor_controller_simdevice():
    assert pwm_key(3) == ("SimDevice", "PWMMotorController[3]")
    assert pwm_key("3") == ("SimDevice", "PWMMotorController[3]")


def test_pwm_motor_reads_throttle(model):
    mb = MotorBinding({"name": "m", "pwm": 0, "joint": "axle", "motor": "NEO"}, model)
    hal = HalState()
    hal.devices[pwm_key(0)] = {"<Throttle": 0.5}
    assert mb.read_command(hal) == 0.5


def test_pwm_motor_before_its_device_appears_is_zero(model):
    mb = MotorBinding({"name": "m", "pwm": 0, "joint": "axle", "motor": "NEO"}, model)
    assert mb.read_command(HalState()) == 0.0
    hal = HalState()
    hal.devices.update({("PWM", "0"): {"<init": True, "<speed": 1.0}})   # 2026's keys mean nothing now
    assert mb.read_command(hal) == 0.0


def _turned(model, deg):
    data = mujoco.MjData(model)
    half = math.radians(deg) / 2
    data.qpos[3:7] = [math.cos(half), 0, 0, math.sin(half)]
    mujoco.mj_forward(model, data)
    return data


def test_onboard_gyro_writes_scrimmage_imu(model):
    gb = GyroBinding({"onboard": True, "body": "chassis"}, model)
    assert gb.device_key == ("SimDevice", "ScrimmageIMU")
    gb.updates(_turned(model, 0))                       # starts at zero wherever it points
    [(typ, dev, vals)] = gb.updates(_turned(model, 30))
    assert (typ, dev) == ("SimDevice", "ScrimmageIMU")
    assert vals[">yaw"] == pytest.approx(math.radians(30), abs=1e-9)
    assert vals[">angle_z"] == pytest.approx(math.radians(30), abs=1e-9)
    assert vals[">rate_z"] == pytest.approx(0.0, abs=1e-9)
    assert vals[">accel_z"] == pytest.approx(9.81, abs=1e-6)


def test_onboard_gyro_rate_is_radians_per_second_ccw(model):
    gb = GyroBinding({"onboard": True, "body": "chassis"}, model)
    data = _turned(model, 0)
    data.qvel[5] = 2.0                                   # free joint: angular velocity about world z
    mujoco.mj_forward(model, data)
    [(_, _, vals)] = gb.updates(data)
    assert vals[">rate_z"] == pytest.approx(2.0, abs=1e-6)


def test_battery_goes_to_systemcore():
    from test_world_battery import heavy_world   # any world with a battery
    keys = {(typ, dev) for typ, dev, _ in heavy_world().sensor_updates(HalState())}
    assert ("Systemcore", "") in keys
    assert not any(typ == "RoboRIO" for typ, _ in keys)


def test_builtin_types_are_2027s():
    assert {"Systemcore", "DutyCycle", "Gyro", "PWM"} <= BUILTIN_WS_TYPES
    assert "SimDevice" not in BUILTIN_WS_TYPES
    assert not {"RoboRIO", "AO", "Relay", "dPWM", "Accel", "BuiltInAccel"} & BUILTIN_WS_TYPES


def _tilted(model, axis, deg):
    data = mujoco.MjData(model)
    half = math.radians(deg) / 2
    data.qpos[3:7] = [math.cos(half), *(math.sin(half) * a for a in axis)]
    mujoco.mj_forward(model, data)
    return data


def test_onboard_accelerometer_reads_gravity_in_the_robots_own_frame(model):
    gb = GyroBinding({"onboard": True, "body": "chassis"}, model)
    g = -float(model.opt.gravity[2])
    [(_, _, nose_down)] = gb.updates(_tilted(model, (0, 1, 0), 30))   # +Y (left) turns the nose down
    assert nose_down[">accel_x"] == pytest.approx(-g * 0.5, abs=1e-6)
    assert nose_down[">accel_y"] == pytest.approx(0.0, abs=1e-6)
    assert nose_down[">accel_z"] == pytest.approx(g * math.cos(math.radians(30)), abs=1e-6)
    [(_, _, left_up)] = gb.updates(_tilted(model, (1, 0, 0), 30))     # +X (forward) lifts the left side
    assert left_up[">accel_x"] == pytest.approx(0.0, abs=1e-6)
    assert left_up[">accel_y"] == pytest.approx(g * 0.5, abs=1e-6)
    assert left_up[">accel_z"] == pytest.approx(g * math.cos(math.radians(30)), abs=1e-6)


def test_the_docs_hal_examples_use_2027_keys():
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    text = "\n".join(p.read_text(encoding="utf-8") for p in [root / "README.md", *sorted((root / "docs").rglob("*.md"))])
    examples = re.findall(r"`hal:([A-Za-z]+)/([^/`]+)/([<>][^`]+)`", text)
    assert examples
    for typ, dev, key in examples:
        assert (typ, key) not in {("PWM", "<speed"), ("PWM", "<init"), ("RoboRIO", ">vin_voltage")}, (typ, dev, key)
