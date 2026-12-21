import json

import pytest

from scrimmage.driverstation import DriverStationState


def test_frames_carry_mode_and_joysticks():
    ds = DriverStationState(active=True)
    ds.set_mode("auto")
    ds.set_joystick(0, axes=[0.0, -0.5], buttons=[True, False])
    frames = [json.loads(f) for f in ds.frames(0.0)]
    assert frames[0] == {"type": "Joystick", "device": "0",
                         "data": {">axes": [0.0, -0.5], ">buttons": [True, False], ">povs": [-1]}}
    dsf = frames[-1]["data"]
    assert dsf[">enabled"] is True and dsf[">robotMode"] == 1 and dsf[">opMode"] == ""


@pytest.mark.parametrize("mode, robot_mode", [("auto", 1), ("teleop", 2), ("utility", 3)])
def test_frame_uses_robot_mode(mode, robot_mode):
    """WPILib 2027's halsim_ws reads >robotMode (1 autonomous, 2 teleop, 3 utility) with >enabled."""
    ds = DriverStationState(active=True)
    ds.set_mode(mode)
    dsf = json.loads(ds.frames(0.0)[-1])["data"]
    assert dsf[">enabled"] is True and dsf[">robotMode"] == robot_mode


def test_disabled_keeps_the_last_robot_mode():
    ds = DriverStationState(active=True)
    ds.set_mode("auto")
    ds.set_mode("disabled")
    dsf = json.loads(ds.frames(0.0)[-1])["data"]
    assert dsf[">enabled"] is False and dsf[">robotMode"] == 1


def test_frame_has_no_2026_mode_keys():
    ds = DriverStationState(active=True)
    ds.set_mode("utility")
    dsf = json.loads(ds.frames(0.0)[-1])["data"]
    assert ">autonomous" not in dsf and ">test" not in dsf


def test_test_mode_is_utility():
    """2026's "test" mode is WPILib 2027's utility: the old name is still taken."""
    from scrimmage.driverstation import normalize_mode
    assert normalize_mode("test") == "utility" and normalize_mode("auto") == "auto"
    ds = DriverStationState(active=True)
    ds.set_mode("test")
    assert ds.mode == "utility"


def test_disabled_and_clear():
    ds = DriverStationState(active=True)
    ds.set_mode("teleop")
    ds.set_joystick(1, axes=[1.0])
    ds.clear()
    frames = [json.loads(f) for f in ds.frames(0.0)]
    assert frames[-1]["data"][">enabled"] is False
    assert frames[0]["device"] == "1" and frames[0]["data"][">axes"] == [0.0]  # neutral, not left as it was


def test_clear_joysticks_sends_neutral_inputs_for_used_ports():
    ds = DriverStationState(active=True)
    ds.set_joystick(0, axes=[0.5, -1.0], buttons=[True, False, True], povs=[90])
    ds.changed = False
    ds.clear_joysticks()
    assert ds.changed
    frames = [json.loads(f) for f in ds.frames(0.0)]
    assert frames[0] == {"type": "Joystick", "device": "0",
                         "data": {">axes": [0.0, 0.0], ">buttons": [False, False, False], ">povs": [-1]}}


def test_bad_mode_and_port_list_the_valid_values():
    ds = DriverStationState()
    with pytest.raises(ValueError, match="disabled, auto, teleop, utility"):
        ds.set_mode("autonomous")
    with pytest.raises(ValueError, match="0-5"):
        ds.set_joystick(6, axes=[0.0])


def test_setters_mark_changed():
    ds = DriverStationState()
    ds.changed = False
    ds.set_mode("auto")
    assert ds.changed
