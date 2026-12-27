"""Phoenix 6 2027 names each SimDevice with its CAN bus ("Talon FX (v6)[can_s0][1]"); scrimmage keys devices with
it (lower case) and resolves a bus-less lookup ("Talon FX (v6)[1]", what `ctre = "TalonFX:1"` binds) to it, and
writes back under the name the robot gave."""

import json

from scrimmage.protocol import HalState, OutboundCache


def msg(typ, dev, data):
    return json.dumps({"type": typ, "device": dev, "data": data})


def test_a_phoenix_2027_device_keeps_its_bus_and_answers_to_its_busless_name():
    hal = HalState()
    key, data = hal.apply(msg("CANMotor", "Talon FX (v6)[can_s0][1]", {"<motorVoltage": 1.5}))
    assert key == ("CANMotor", "Talon FX (v6)[can_s0][1]") and data == {"<motorVoltage": 1.5}
    assert hal.get("CANMotor", "Talon FX (v6)[1]", "<motorVoltage") == 1.5
    assert hal.devices[("CANMotor", "Talon FX (v6)[1]")] == {"<motorVoltage": 1.5}
    assert hal.wire_name("CANMotor", "Talon FX (v6)[1]") == "Talon FX (v6)[can_s0][1]"


def test_sub_devices_and_every_kind_keep_the_bus():
    hal = HalState()
    names = (("CANEncoder", "Talon FX (v6)[can_s0][4]/Rotor Sensor"), ("CANEncoder", "CANcoder (v6)[can_s1][2]"),
             ("CANGyro", "Pigeon 2 (v6)[can_s0][3]"), ("CAN", "CANrange (v6)[can_s0][5]"),
             ("CANDIO", "Talon FX (v6)[can_s0][1]/Fwd Limit"), ("CANMotor", "Talon FX (v6)[][7]"))
    for typ, dev in names:
        hal.apply(msg(typ, dev, {}))
    assert set(hal.devices) == set(names)
    for typ, dev in (("CANEncoder", "Talon FX (v6)[4]/Rotor Sensor"), ("CANEncoder", "CANcoder (v6)[2]"),
                     ("CANGyro", "Pigeon 2 (v6)[3]"), ("CAN", "CANrange (v6)[5]"),
                     ("CANDIO", "Talon FX (v6)[1]/Fwd Limit"), ("CANMotor", "Talon FX (v6)[7]")):
        assert (typ, dev) in hal.devices
    assert hal.wire_name("CANEncoder", "CANcoder (v6)[2]") == "CANcoder (v6)[can_s1][2]"
    assert hal.buses() == {"can_s0", "can_s1", ""}


def test_names_without_a_bus_are_left_alone():
    hal = HalState()
    for typ, dev in (("CANMotor", "Talon FX (v6)[1]"), ("SimDevice", "SPARK MAX [0,1]"), ("PWM", "3")):
        assert hal.apply(msg(typ, dev, {}))[0] == (typ, dev)
        assert hal.wire_name(typ, dev) == dev


def test_frames_go_out_under_the_robots_own_name():
    hal = HalState()
    hal.apply(msg("CANEncoder", "Talon FX (v6)[can_s0][1]/Rotor Sensor", {}))
    cache = OutboundCache()
    out = cache.frames([("CANEncoder", "Talon FX (v6)[1]/Rotor Sensor", {">position": 2.0})], wire=hal.wire_name)
    assert [json.loads(f) for f in out] == [{"type": "CANEncoder", "device": "Talon FX (v6)[can_s0][1]/Rotor Sensor",
                                             "data": {">position": 2.0}}]
    assert cache.sent_history("CANEncoder", "Talon FX (v6)[1]/Rotor Sensor", ">position") == [2.0]   # keyed as sent
