"""Studica's NavX3 (robotpy-navx 2027): how Scrimmage names one and talks to its simulated SimDevice.

In simulation StudicaLib registers a SimDevice per NavX3 the robot code opens: "NavX3[3]" for CAN id 3 on CAN_S0 (the
constructor's default bus), "NavX3[1:7]" for id 7 on CAN_S1 (the CANPort's number, a colon, the id), "NavX3[USB port 1]"
for `Navx.usb(UsbPort.USB1)`, "NavX3[USB]" for `Navx.usb()` and "NavX3[/dev/ttyACM0]" for `Navx.fromSerialDevice`.
halsim_ws_client splits a SimDevice name at its first colon into the message's type and device, so the CAN_S1 one
arrives as type "NavX3[1", device "7]": HalState joins it back, and frames for it are split the same way."""

import json

import pytest

from scrimmage.canbus import split_bus, with_bus
from scrimmage.protocol import HalState, frame


def msg(typ, dev, data=None):
    return json.dumps({"type": typ, "device": dev, "data": data or {}})


# ------------------------------------------------------------------ names and buses

@pytest.mark.parametrize("device,bare,bus", [("NavX3[0:3]", "NavX3[3]", "can_s0"), ("NavX3[1:7]", "NavX3[7]", "can_s1"),
                                            ("NavX3[5:62]", "NavX3[62]", "can_d0")])
def test_a_navx3_names_its_bus_by_the_can_ports_number(device, bare, bus):
    assert split_bus(device) == (bare, bus)
    assert with_bus(bare, bus) == device


@pytest.mark.parametrize("device", ["NavX3[3]", "NavX3[USB port 1]", "NavX3[USB]", "NavX3[/dev/ttyACM0]",
                                    "NavX3[25:3]"])
def test_a_navx3_name_without_a_port_is_left_alone(device):
    assert split_bus(device) == (device, None)


def test_a_navx3_takes_only_a_can_port_as_studicalib_does():
    with pytest.raises(ValueError, match="isn't a CAN port"):
        with_bus("NavX3[3]", "canivore")


def test_halsim_s_split_name_is_joined_back_and_frames_split_it_again():
    hal = HalState()
    key, _ = hal.apply(msg("NavX3[1", "7]", {">Yaw": 0.0}))
    assert key == ("SimDevice", "NavX3[1:7]")
    assert hal.get("SimDevice", "NavX3[7]", ">Yaw") == 0.0          # a binding without a bus finds it
    assert json.loads(frame("SimDevice", hal.wire_name("SimDevice", "NavX3[7]"), {">Yaw": 1.0})) == \
        {"type": "NavX3[1", "device": "7]", "data": {">Yaw": 1.0}}


def test_a_navx3_on_can_s0_is_kept_on_can_s0_and_written_back_under_its_own_name():
    """StudicaLib names a NavX3 on CAN_S0 without a port ("NavX3[3]"): HalState keeps it on can_s0, as Phoenix 6 and
    REVLib 2027 name their CAN_S0 devices, so a binding with @CAN_S0 and one without both find it, and a robot with
    NavX3 3 on CAN_S0 and on CAN_S1 has two devices."""
    hal = HalState()
    key, _ = hal.apply(msg("SimDevice", "NavX3[3]", {">Yaw": 0.0}))
    assert key == ("SimDevice", "NavX3[0:3]")
    assert hal.resolve("SimDevice", "NavX3[3]") == "NavX3[0:3]"
    assert hal.wire_name("SimDevice", "NavX3[3]") == "NavX3[3]"
    assert hal.wire_name("SimDevice", "NavX3[0:3]") == "NavX3[3]"
    hal.apply(msg("NavX3[1", "3]", {">Yaw": 0.0}))
    assert ("SimDevice", "NavX3[1:3]") in hal.devices and len([d for d in hal.devices if "NavX3" in d[1]]) == 2


def test_usb_and_serial_navx3s_are_plain_simdevices():
    hal = HalState()
    for dev in ("NavX3[USB port 1]", "NavX3[USB]", "NavX3[/dev/ttyACM0]"):
        key, _ = hal.apply(msg("SimDevice", dev))
        assert key == ("SimDevice", dev)
        assert json.loads(frame("SimDevice", dev, {}))["type"] == "SimDevice"
