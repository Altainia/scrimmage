"""HalState keeps each device's CAN bus, so one kind and id on two buses are two devices, and resolves a bus-less
name (what a binding without `@<bus>` asks for) to the one bus it is pinned to at its first lookup."""

import json

import pytest

from scrimmage.protocol import HalState


def msg(typ, dev, data=None):
    return json.dumps({"type": typ, "device": dev, "data": data or {}})


def test_two_talons_with_one_id_on_two_buses_are_two_devices():
    hal = HalState()
    hal.apply(msg("CANMotor", "Talon FX (v6)[can_s1][1]", {"<motorVoltage": 1.0}))
    hal.apply(msg("CANMotor", "Talon FX (v6)[can_s2][1]", {"<motorVoltage": 2.0}))
    assert ("CANMotor", "Talon FX (v6)[can_s1][1]") in hal.devices
    assert ("CANMotor", "Talon FX (v6)[can_s2][1]") in hal.devices
    assert len(hal.devices) == 2
    assert hal.get("CANMotor", "Talon FX (v6)[can_s2][1]", "<motorVoltage") == 2.0


def test_a_busless_name_resolves_to_the_only_bus():
    hal = HalState()
    hal.apply(msg("CANMotor", "Talon FX (v6)[can_s1][1]", {"<motorVoltage": 1.5}))
    assert ("CANMotor", "Talon FX (v6)[1]") in hal.devices
    assert hal.devices.get(("CANMotor", "Talon FX (v6)[1]")) == {"<motorVoltage": 1.5}
    assert hal.devices[("CANMotor", "Talon FX (v6)[1]")] == {"<motorVoltage": 1.5}
    assert hal.get("CANMotor", "Talon FX (v6)[1]", "<motorVoltage") == 1.5
    assert hal.resolve("CANMotor", "Talon FX (v6)[1]") == "Talon FX (v6)[can_s1][1]"
    assert list(hal.devices) == [("CANMotor", "Talon FX (v6)[can_s1][1]")]   # iteration sees the canonical key
    assert hal.ambiguous() == []


def test_a_busless_name_with_two_buses_at_first_lookup_is_unbound_and_reported():
    hal = HalState()
    hal.apply(msg("CANMotor", "Talon FX (v6)[can_s1][1]"))
    hal.apply(msg("CANMotor", "Talon FX (v6)[can_s2][1]"))
    assert hal.ambiguous() == []   # nothing has looked it up yet
    assert hal.resolve("CANMotor", "Talon FX (v6)[1]") is None
    assert ("CANMotor", "Talon FX (v6)[1]") not in hal.devices
    assert hal.devices.get(("CANMotor", "Talon FX (v6)[1]")) is None
    assert hal.ambiguous() == [("Talon FX (v6)[1]", ["can_s1", "can_s2"], None)]


def test_a_second_bus_after_the_pin_keeps_the_first_and_is_reported():
    hal = HalState()
    hal.apply(msg("CANMotor", "Talon FX (v6)[can_s1][1]", {"<motorVoltage": 1.0}))
    assert hal.get("CANMotor", "Talon FX (v6)[1]", "<motorVoltage") == 1.0
    hal.apply(msg("CANMotor", "Talon FX (v6)[can_s2][1]", {"<motorVoltage": 2.0}))
    assert hal.resolve("CANMotor", "Talon FX (v6)[1]") == "Talon FX (v6)[can_s1][1]"
    assert hal.get("CANMotor", "Talon FX (v6)[1]", "<motorVoltage") == 1.0
    assert hal.ambiguous() == [("Talon FX (v6)[1]", ["can_s1", "can_s2"], "can_s1")]


def test_sub_devices_follow_their_motors_pin():
    hal = HalState()
    for bus in ("can_s1", "can_s2"):
        if bus == "can_s2":
            assert hal.resolve("CANMotor", "Talon FX (v6)[1]") == "Talon FX (v6)[can_s1][1]"
        hal.apply(msg("CANMotor", f"Talon FX (v6)[{bus}][1]"))
        hal.apply(msg("CANEncoder", f"Talon FX (v6)[{bus}][1]/Rotor Sensor", {">position": bus}))
        hal.apply(msg("CANDIO", f"Talon FX (v6)[{bus}][1]/Fwd Limit"))
    assert hal.resolve("CANEncoder", "Talon FX (v6)[1]/Rotor Sensor") == "Talon FX (v6)[can_s1][1]/Rotor Sensor"
    assert hal.resolve("CANDIO", "Talon FX (v6)[1]/Fwd Limit") == "Talon FX (v6)[can_s1][1]/Fwd Limit"
    assert hal.get("CANEncoder", "Talon FX (v6)[1]/Rotor Sensor", ">position") == "can_s1"
    assert hal.ambiguous() == [("Talon FX (v6)[1]", ["can_s1", "can_s2"], "can_s1")]


def test_a_bus_written_upper_case_by_the_robot_matches_lower_case_and_writes_back_as_written():
    hal = HalState()
    key, _ = hal.apply(msg("CANMotor", "Talon FX (v6)[CAN_S2][3]"))
    assert key == ("CANMotor", "Talon FX (v6)[can_s2][3]")
    assert list(hal.devices) == [key]
    assert ("CANMotor", "Talon FX (v6)[CAN_S2][3]") in hal.devices
    assert hal.wire_name("CANMotor", "Talon FX (v6)[can_s2][3]") == "Talon FX (v6)[CAN_S2][3]"
    assert hal.wire_name("CANMotor", "Talon FX (v6)[3]") == "Talon FX (v6)[CAN_S2][3]"
    assert hal.buses() == {"can_s2"}


def test_phoenix_default_bus_is_its_own_bus():
    hal = HalState()
    key, _ = hal.apply(msg("CANMotor", "Talon FX (v6)[][7]"))
    assert key == ("CANMotor", "Talon FX (v6)[][7]")
    assert hal.buses() == {""}
    assert hal.resolve("CANMotor", "Talon FX (v6)[7]") == "Talon FX (v6)[][7]"


def test_revlibs_own_spark_names_keep_their_port():
    hal = HalState()
    hal.apply(msg("SimDevice", "SPARK MAX [1,3]"))
    hal.apply(msg("SimDevice", "SPARK MAX [2,3]"))
    assert set(hal.devices) == {("SimDevice", "SPARK MAX [1,3]"), ("SimDevice", "SPARK MAX [2,3]")}
    assert hal.buses() == {"can_s1", "can_s2"}
    assert hal.resolve("SimDevice", "SPARK MAX [3]") is None
    assert hal.ambiguous() == [("SPARK MAX [3]", ["can_s1", "can_s2"], None)]


def test_names_without_a_bus_are_kept_as_given():
    hal = HalState()
    for typ, dev in (("CANMotor", "Talon FX (v6)[1]"), ("PWM", "3"), ("DriverStation", "")):
        assert hal.apply(msg(typ, dev))[0] == (typ, dev)
        assert (typ, dev) in hal.devices and hal.wire_name(typ, dev) == dev
    assert hal.buses() == set()
    assert hal.resolve("PWM", "4") is None


def test_assigning_a_device_directly_is_seen_by_lookups():
    hal = HalState()
    hal.devices[("CANMotor", "Talon FX (v6)[can_s1][4]")] = {"<motorVoltage": 3.0}
    assert hal.get("CANMotor", "Talon FX (v6)[4]", "<motorVoltage") == 3.0
    hal.devices.clear()
    assert hal.resolve("CANMotor", "Talon FX (v6)[4]") is None and hal.buses() == set()


def test_busless_alias_names_the_unpinned_only_bus_without_pinning():
    hal = HalState()
    hal.apply(msg("CANMotor", "Talon FX (v6)[can_s1][1]"))
    assert hal.busless_alias("CANMotor", "Talon FX (v6)[can_s1][1]") == "Talon FX (v6)[1]"
    hal.apply(msg("CANMotor", "Talon FX (v6)[can_s2][1]"))
    assert hal.busless_alias("CANMotor", "Talon FX (v6)[can_s1][1]") is None
    assert hal.resolve("CANMotor", "Talon FX (v6)[1]") is None   # the alias didn't pin can_s1


def test_every_way_of_adding_devices_keeps_canonical_keys():
    from scrimmage.protocol import BusDevices
    upper = ("CANMotor", "Talon FX (v6)[CAN_S2][3]")
    canonical = ("CANMotor", "Talon FX (v6)[can_s2][3]")
    made = BusDevices({upper: {"a": 1}})
    assert list(made) == [canonical] and made.buses() == {"can_s2"}
    assert made[("CANMotor", "Talon FX (v6)[3]")] == {"a": 1}
    added = BusDevices()
    added |= {upper: {"a": 2}}
    assert isinstance(added, BusDevices) and list(added) == [canonical] and added.buses() == {"can_s2"}


def test_removing_a_device_by_any_of_its_names_removes_its_canonical_key():
    from scrimmage.protocol import BusDevices
    devices = BusDevices()
    for name in ("Talon FX (v6)[can_s2][3]", "Talon FX (v6)[can_s2][4]"):
        devices[("CANMotor", name)] = {"a": 1}
    assert devices.pop(("CANMotor", "Talon FX (v6)[3]")) == {"a": 1}
    assert devices.pop(("CANMotor", "Talon FX (v6)[3]"), None) is None
    del devices[("CANMotor", "Talon FX (v6)[CAN_S2][4]")]
    assert list(devices) == [] and devices.buses() == set()
    with pytest.raises(KeyError):
        devices.pop(("CANMotor", "Talon FX (v6)[3]"))


def test_removing_one_of_two_devices_on_a_bus_keeps_the_bus():
    from scrimmage.protocol import BusDevices
    devices = BusDevices()
    devices[("CANMotor", "Talon FX (v6)[can_s2][3]")] = {}
    devices[("CANEncoder", "Talon FX (v6)[can_s2][3]/Rotor Sensor")] = {}
    del devices[("CANMotor", "Talon FX (v6)[3]")]
    assert devices.buses() == {"can_s2"} and ("CANEncoder", "Talon FX (v6)[3]/Rotor Sensor") in devices


def test_ambiguous_lists_each_base_looked_up_on_several_buses_in_order():
    hal = HalState()
    for bus in ("can_s1", "can_s2"):
        hal.apply(msg("CANMotor", f"Talon FX (v6)[{bus}][2]"))
        hal.apply(msg("CANEncoder", f"CANcoder (v6)[{bus}][5]"))
        hal.apply(msg("SimDevice", f"SPARK MAX [{bus[-1]},9]"))
    hal.apply(msg("CANMotor", "Talon FX (v6)[can_s1][1]"))      # on one bus only: never ambiguous
    assert hal.resolve("CANMotor", "Talon FX (v6)[1]") == "Talon FX (v6)[can_s1][1]"
    assert hal.resolve("CANMotor", "Talon FX (v6)[2]") is None
    assert hal.resolve("CANEncoder", "CANcoder (v6)[5]") is None
    assert hal.ambiguous() == [("CANcoder (v6)[5]", ["can_s1", "can_s2"], None),
                               ("Talon FX (v6)[2]", ["can_s1", "can_s2"], None)]   # SPARK [9]: never looked up
    hal.apply(msg("CANMotor", "Talon FX (v6)[can_s3][1]"))
    assert [base for base, _, _ in hal.ambiguous()] == ["CANcoder (v6)[5]", "Talon FX (v6)[1]", "Talon FX (v6)[2]"]
    assert hal.ambiguous()[1] == ("Talon FX (v6)[1]", ["can_s1", "can_s3"], "can_s1")


def test_writing_to_a_busless_name_pins_it_like_any_lookup():
    # A write-only device (a [[sensor]] CANrange) is looked up first by wire_name: it keeps the bus it was sent on
    hal = HalState()
    hal.apply(msg("CAN", "CANrange (v6)[can_s1][4]"))
    assert hal.wire_name("CAN", "CANrange (v6)[4]") == "CANrange (v6)[can_s1][4]"
    hal.apply(msg("CAN", "CANrange (v6)[can_s2][4]"))
    assert hal.wire_name("CAN", "CANrange (v6)[4]") == "CANrange (v6)[can_s1][4]"
    assert hal.ambiguous() == [("CANrange (v6)[4]", ["can_s1", "can_s2"], "can_s1")]


def test_a_one_bus_listing_keeps_a_busless_name_and_its_bussed_twin_apart():
    from scrimmage.checks import _devices_seen
    hal = HalState()
    hal.apply(msg("CANMotor", "Talon FX (v6)[can_s0][1]"))
    hal.apply(msg("CANMotor", "Talon FX (v6)[2]"))         # a 2026-style name, stored as given
    hal.apply(msg("CANMotor", "Talon FX (v6)[can_s0][2]"))
    shown = sorted(hal.shown(d, t) for t, d in hal.devices)
    assert shown == ["Talon FX (v6)[1]", "Talon FX (v6)[2]", "Talon FX (v6)[can_s0][2]"]
    assert _devices_seen(hal) == ("CANMotor/Talon FX (v6)[1], CANMotor/Talon FX (v6)[2], "
                                  "CANMotor/Talon FX (v6)[can_s0][2]")
    assert hal.shown("Talon FX (v6)[can_s0][2]", "CANEncoder") == "Talon FX (v6)[2]"    # another type: no clash


def test_removing_by_a_busless_name_never_pins_and_a_gone_base_forgets_its_pin():
    from scrimmage.protocol import BusDevices
    devices = BusDevices()
    devices[("CANMotor", "Talon FX (v6)[can_s1][1]")] = {}
    devices[("CANMotor", "Talon FX (v6)[can_s2][1]")] = {}
    assert devices.pop(("CANMotor", "Talon FX (v6)[1]"), None) is None    # ambiguous: nothing removed...
    with pytest.raises(KeyError):
        del devices[("CANMotor", "Talon FX (v6)[1]")]
    assert devices.ambiguous() == []                                       # ...and nothing pinned
    del devices[("CANMotor", "Talon FX (v6)[can_s2][1]")]
    assert devices.resolve("CANMotor", "Talon FX (v6)[1]") == "Talon FX (v6)[can_s1][1]"
    # the base's last device goes: its pin goes too, so the device can come back on another bus
    devices.pop(("CANMotor", "Talon FX (v6)[1]"))
    devices[("CANMotor", "Talon FX (v6)[can_s3][1]")] = {}
    assert devices.resolve("CANMotor", "Talon FX (v6)[1]") == "Talon FX (v6)[can_s3][1]"
