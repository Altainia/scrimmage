"""Studica's NavX3 (robotpy-navx 2027): how Scrimmage names one and talks to its simulated SimDevice.

In simulation StudicaLib registers a SimDevice per NavX3 the robot code opens: "NavX3[3]" for CAN id 3 on CAN_S0 (the
constructor's default bus), "NavX3[1:7]" for id 7 on CAN_S1 (the CANPort's number, a colon, the id), "NavX3[USB port 1]"
for `Navx.usb(UsbPort.USB1)`, "NavX3[USB]" for `Navx.usb()` and "NavX3[/dev/ttyACM0]" for `Navx.fromSerialDevice`.
halsim_ws_client splits a SimDevice name at its first colon into the message's type and device, so the CAN_S1 one
arrives as type "NavX3[1", device "7]": HalState joins it back, and frames for it are split the same way."""

import json
import re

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


# ------------------------------------------------------------------ the gyro binding

import math  # noqa: E402
import tomllib  # noqa: E402
from pathlib import Path  # noqa: E402

import mujoco  # noqa: E402

from scrimmage.bindings import _studica_device  # noqa: E402
from scrimmage.world import World  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def world_with(extra: str) -> World:
    """The hand-written kitbot model (tests/models/kitbot.xml) with only the bindings in `extra`."""
    text = (ROOT / "tests" / "fake_robot.toml").read_text().split("[[motor]]")[0]
    return World(tomllib.loads(text + extra), ROOT / "tests")


NAVX = '[[gyro]]\nstudica = "{spec}"\nbody = "chassis"\n'


def navx_values(w: World, device: str = "NavX3[3]") -> dict:
    return {(t, d): data for t, d, data in w.sensor_updates(HalState())}[("SimDevice", device)]


@pytest.mark.parametrize("spec,device", [("NavX3:3", "NavX3[3]"), ("NavX3:3@CAN_S0", "NavX3[0:3]"),
                                         ("NavX3:7@CAN_S1", "NavX3[1:7]"), ("NavX3:62@can_d19", "NavX3[24:62]"),
                                         ("NavX3:USB1", "NavX3[USB port 1]"), ("NavX3:USB", "NavX3[USB]"),
                                         ("NavX3:/dev/ttyACM0", "NavX3[/dev/ttyACM0]")])
def test_a_navx3_binding_names_the_simdevice_studicalib_registers(spec, device):
    assert _studica_device({"studica": spec}) == device


@pytest.mark.parametrize("spec,said", [("NavX3:63", "0-62"), ("NavX3:x", "NavX3:<id>"), ("NavX:3", "NavX3:<id>"),
                                       ("NavX3:USB4", "USB0 to USB3"), ("NavX3:USB1@CAN_S1", "takes no CAN bus"),
                                       ("NavX3:3@canivore", "isn't a CAN port")])
def test_a_bad_navx3_binding_says_what_to_write(spec, said):
    with pytest.raises(ValueError, match=re.escape(said)):
        _studica_device({"studica": spec})


def test_a_navx3_reports_the_robots_heading_ccw_positive_from_zero_where_it_started():
    w = world_with(NAVX.format(spec="NavX3:3"))
    w.set_robot_pose(2.0, 1.0, 180.0)
    v0 = navx_values(w)
    assert v0[">Connected"] is True
    assert v0[">Yaw"] == pytest.approx(0.0, abs=1e-6) and v0[">Angle"] == pytest.approx(0.0, abs=1e-6)
    w.set_robot_pose(2.0, 1.0, 180.0 + 30.0)          # a 30 degree turn left
    v = navx_values(w)
    assert v[">Yaw"] == pytest.approx(30.0, abs=0.01) and v[">Angle"] == pytest.approx(30.0, abs=0.01)
    # getRotation3d() reads the 6-axis quaternion: a turn of 30 degrees about +Z
    assert (v[">Quaternion6 W"], v[">Quaternion6 Z"]) == pytest.approx((math.cos(math.radians(15)),
                                                                         math.sin(math.radians(15))), abs=1e-4)
    assert (v[">Quaternion6 X"], v[">Quaternion6 Y"]) == pytest.approx((0.0, 0.0), abs=1e-4)
    assert [v[f">Quaternion9 {c}"] for c in "WXYZ"] == [v[f">Quaternion6 {c}"] for c in "WXYZ"]
    assert (v[">Pitch"], v[">Roll"]) == pytest.approx((0.0, 0.0), abs=0.01)


def test_a_navx3_s_angle_keeps_counting_past_a_turn_and_its_yaw_wraps():
    w = world_with(NAVX.format(spec="NavX3:3"))
    for turn in range(0, 400, 20):
        w.set_robot_pose(2.0, 1.0, 180.0 + turn)
        v = navx_values(w)
    assert v[">Angle"] == pytest.approx(380.0, abs=0.01)
    assert v[">Yaw"] == pytest.approx(20.0, abs=0.01)


def test_a_navx3_s_rates_are_radians_per_second_in_its_own_axes():
    w = world_with(NAVX.format(spec="NavX3:3"))
    q, d = w.free_qadr, w.free_dadr
    w.data.qvel[d + 3:d + 6] = [0.0, 0.0, 1.5]        # turning left at 1.5 rad/s
    mujoco.mj_forward(w.model, w.data)
    v = navx_values(w)
    assert v[">Angular Velocity Z"] == pytest.approx(1.5, abs=1e-6)
    assert (v[">Angular Velocity X"], v[">Angular Velocity Y"]) == pytest.approx((0.0, 0.0), abs=1e-6)
    assert q is not None


def test_a_navx3_s_linear_acceleration_leaves_gravity_out_and_follows_the_robot():
    """At rest it reads 0 (gravity left out, as the NavX3's linear acceleration is); speeding up along the field's +x
    with the robot facing -x reads as a deceleration along its own X."""
    w = world_with(NAVX.format(spec="NavX3:3"))
    w.set_robot_pose(2.0, 1.0, 180.0)
    d = w.free_dadr
    v = navx_values(w)
    assert [v[f">Acceleration {c}"] for c in "XYZ"] == pytest.approx([0.0, 0.0, 0.0], abs=1e-6)
    w.data.time += 0.1
    w.data.qvel[d:d + 3] = [1.0, 0.0, 0.0]            # 1 m/s faster in 0.1 s: 10 m/s^2 along world +x
    mujoco.mj_forward(w.model, w.data)
    v = navx_values(w)
    assert [v[f">Acceleration {c}"] for c in "XYZ"] == pytest.approx([-10.0, 0.0, 0.0], abs=1e-3)


def test_a_navx3_s_compass_and_temperature_are_plausible_constants():
    v = navx_values(world_with(NAVX.format(spec="NavX3:3")))
    assert v[">Temperature"] == pytest.approx(25.0)
    norm = math.sqrt(sum(v[f">Compass {c}"] ** 2 for c in "XYZ"))
    assert v[">Compass Norm"] == pytest.approx(norm) and 25.0 < norm < 65.0     # Earth's field, in microtesla


def test_a_navx3_gyro_s_device_key_is_its_simdevice():
    w = world_with(NAVX.format(spec="NavX3:7@CAN_S1"))
    assert w.gyros[0].device_key == ("SimDevice", "NavX3[1:7]")


def test_a_gyro_takes_studica_or_another_device_not_both():
    with pytest.raises(ValueError, match="only one"):
        world_with('[[gyro]]\nstudica = "NavX3:3"\nctre = "Pigeon2:3"\nbody = "chassis"\n')


# ------------------------------------------------------------------ a part's gyro slot, not_modeled, short names

from scrimmage.bindings import device_key_of, parse_not_modeled  # noqa: E402
from scrimmage.canbus import short_name  # noqa: E402
from scrimmage.parts.assemble import assemble  # noqa: E402
from scrimmage.parts.model import PartError  # noqa: E402


def chassis(gyro) -> dict:
    return {"part": [{"name": "drive", "stock": "chassis", "ids": {"gyro": gyro}}]}


@pytest.mark.parametrize("gyro", ["NavX3:3", "NavX3:7@CAN_S1", "NavX3:USB1", "NavX3:USB", "NavX3:/dev/ttyACM0"])
def test_a_gyro_slot_takes_a_navx3_short_form(gyro):
    (binding,) = assemble(chassis(gyro), ROOT / "tests").bindings["gyro"]
    assert binding == {"studica": gyro, "name": "drive.gyro", "body": "drive.chassis"}


@pytest.mark.parametrize("gyro,said", [("NavX3:7@canivore", "isn't a CAN port"), ("NavX3:x", "NavX3:<id>"),
                                       ("NavX3:USB1@CAN_S1", "takes no CAN bus")])
def test_a_bad_navx3_short_form_names_the_slot(gyro, said):
    with pytest.raises(PartError, match=re.escape(said)) as e:
        assemble(chassis(gyro), ROOT / "tests")
    assert "gyro" in str(e.value)


def test_a_navx3_is_a_gyro_not_a_motor():
    with pytest.raises(PartError, match="is a motor slot; NavX3:3 is a gyro"):
        assemble({"part": [{"name": "drive", "stock": "chassis"},
                           {"name": "intake", "path": "parts/intake", "attach": "drive.top",
                            "ids": {"roller": "NavX3:3"}}]}, ROOT / "tests")


def test_not_modeled_and_device_keys_know_a_navx3_on_can():
    devices, _ = parse_not_modeled(["NavX3:3", "NavX3:7@CAN_S1"])
    assert devices == {("NavX3", 3, None), ("NavX3", 7, "can_s1")}
    assert device_key_of("gyro", {"studica": "NavX3:7@CAN_S1"}) == ("NavX3", 7, "can_s1")
    assert device_key_of("gyro", {"studica": "NavX3:USB1"}) == ("NavX3", "USB1", None)    # not on CAN: no bus
    with pytest.raises(ValueError, match="isn't a CAN port"):
        parse_not_modeled(["NavX3:3@canivore"])


@pytest.mark.parametrize("device,short", [("NavX3[3]", "NavX3:3"), ("NavX3[1:7]", "NavX3:7"),
                                          ("NavX3[0:3]", "NavX3:3"), ("NavX3[USB port 1]", None)])
def test_a_navx3_s_short_name_is_what_a_config_writes(device, short):
    assert short_name(device) == short


# ------------------------------------------------------------------ the device check

from scrimmage.devicecheck import check_devices, device_notes  # noqa: E402


def navx_world(gyro: str) -> World:
    return World(chassis(gyro), ROOT / "tests")


def made(*names) -> HalState:
    """A HalState holding NavX3s as halsim_ws_client relays them: (type, device) pairs."""
    hal = HalState()
    for typ, dev in names:
        hal.apply(msg(typ, dev, {">Yaw": 0.0}))
    return hal


@pytest.mark.parametrize("gyro,wire,shown", [("NavX3:3", ("SimDevice", "NavX3[3]"), "NavX3 3"),
                                             ("NavX3:3@CAN_S0", ("SimDevice", "NavX3[3]"), "NavX3 3"),
                                             ("NavX3:7@CAN_S1", ("NavX3[1", "7]"), "NavX3 7"),
                                             ("NavX3:7", ("NavX3[1", "7]"), "NavX3 7"),
                                             ("NavX3:USB1", ("SimDevice", "NavX3[USB port 1]"), "NavX3:USB1"),
                                             ("NavX3:/dev/ttyACM0", ("SimDevice", "NavX3[/dev/ttyACM0]"),
                                              "NavX3:/dev/ttyACM0")])
def test_the_device_check_finds_the_navx3_a_gyro_slot_names(gyro, wire, shown):
    (r,) = check_devices(navx_world(gyro), made(wire), robot_time=5)
    assert (r.slot, r.kind, r.status, r.expected) == ("drive.gyro", "NavX3", "ok", shown)


def test_a_navx3_the_robot_code_made_elsewhere_is_suggested():
    rows = check_devices(navx_world("NavX3:3"), made(("SimDevice", "NavX3[4]")), robot_time=5)
    r = next(r for r in rows if r.slot == "drive.gyro")
    assert r.status == "missing" and r.suggest_ids == ["NavX3:4"]
    assert any(x.status == "extra" and x.made_id == "NavX3:4" for x in rows)


def test_a_navx3_on_the_wrong_can_port_says_which_to_write():
    rows = check_devices(navx_world("NavX3:7@CAN_S2"), made(("NavX3[1", "7]")), robot_time=5)
    r = next(r for r in rows if r.slot == "drive.gyro")
    assert r.status == "missing" and "@CAN_S1" in r.note and r.suggest_ids == ["NavX3:7@CAN_S1"]


def test_a_usb_navx3_not_made_waits_then_is_missing_and_names_the_ones_made():
    w = navx_world("NavX3:USB1")
    assert check_devices(w, made(), robot_time=0.5)[0].status == "waiting"
    rows = check_devices(w, made(("SimDevice", "NavX3[USB]")), robot_time=5)
    r = rows[0]
    assert r.status == "missing" and r.suggest_ids == ["NavX3:USB"]
    assert "drive.gyro expects NavX3:USB1, but the robot code made no NavX3:USB1; it made NavX3:USB, which nothing " \
           "uses" in device_notes(rows)
    assert any(x.status == "extra" and x.made_id == "NavX3:USB" for x in rows)


# ------------------------------------------------------------------ the bridge's warnings

from scrimmage.bridge import busless_bindings, missing_navx_warnings, navx_devices  # noqa: E402


def test_a_navx3_the_robot_never_opened_is_warned_about_with_the_ones_it_did():
    w = navx_world("NavX3:3")
    assert navx_devices(w) == [("SimDevice", "NavX3[3]")]
    (said,) = missing_navx_warnings(made(("SimDevice", "NavX3[USB port 1]")), navx_devices(w), "python")
    assert "NavX3:3" in said and "NavX3:USB1" in said
    assert missing_navx_warnings(made(("SimDevice", "NavX3[3]")), navx_devices(w), "python") == []


def test_a_navx3_made_on_another_can_port_says_which_to_write():
    w = navx_world("NavX3:7@CAN_S2")
    (said,) = missing_navx_warnings(made(("NavX3[1", "7]")), navx_devices(w), "python")
    assert "@CAN_S1" in said


def test_a_java_robot_is_told_a_navx3_is_simulated_for_robotpy_only():
    w = navx_world("NavX3:3")
    (said,) = missing_navx_warnings(made(), navx_devices(w), "java")
    assert "RobotPy" in said and "Java" in said


def test_a_navx3_bound_without_a_bus_is_named_when_it_is_on_two():
    assert busless_bindings(navx_world("NavX3:3"))["NavX3[3]"] == ("gyro drive.gyro", "NavX3:3")


def test_a_navx3_table_s_bus_is_checked_where_the_slot_is_named():
    with pytest.raises(PartError, match="ids: gyro: studica = 'NavX3:7@canivore': .*isn't a CAN port"):
        assemble(chassis({"studica": "NavX3:7@canivore"}), ROOT / "tests")
    with pytest.raises(PartError, match=re.escape('write the bus in the ID: studica = "NavX3:7@CAN_S1"')):
        assemble(chassis({"studica": "NavX3:7", "bus": "CAN_S1"}), ROOT / "tests")


# ------------------------------------------------------------------ review fixes

SERIAL = "/dev/serial/by-path/pci-0000:00:14.0-usb-0:1:1.0"     # a by-path name: colons in it


def test_a_busless_navx3_open_on_two_ports_is_left_to_the_ambiguity_warning():
    hal = made(("SimDevice", "NavX3[3]"), ("NavX3[1", "3]"))
    assert missing_navx_warnings(hal, navx_devices(navx_world("NavX3:3")), "python") == []


def test_a_bad_navx3_binding_s_message_gives_each_form_and_a_path_as_the_path_s_example():
    with pytest.raises(ValueError) as e:
        _studica_device({"studica": "NavX3:-1"})
    said = str(e.value)
    assert '"NavX3:USB"' in said and '"NavX3:/dev/ttyACM0"' in said and '(e.g. "NavX3:3")' not in said


@pytest.mark.parametrize("entry,key", [("NavX3:USB1", ("NavX3", "USB1", None)), ("NavX3:USB", ("NavX3", "USB", None)),
                                       (f"NavX3:{SERIAL}", ("NavX3", SERIAL, None))])
def test_not_modeled_takes_a_usb_or_serial_navx3(entry, key):
    assert parse_not_modeled([entry])[0] == {key}
    assert device_key_of("gyro", {"studica": entry}) == key


def test_a_usb_navx3_left_out_on_purpose_is_no_extra_row():
    w = navx_world("NavX3:3")
    hal = made(("SimDevice", "NavX3[3]"), ("SimDevice", "NavX3[USB port 1]"))
    assert any(r.status == "extra" for r in check_devices(w, hal, robot_time=5))
    w.not_modeled = parse_not_modeled(["NavX3:USB1"])[0]
    assert not [r for r in check_devices(w, hal, robot_time=5) if r.status == "extra"]


def test_a_serial_navx3_whose_path_has_colons_is_found():
    """halsim_ws_client splits the name at its first colon, in the path: HalState joins it back, so the device check
    and the warnings find it, and frames to it are split the same way."""
    wire = ("NavX3[/dev/serial/by-path/pci-0000", "00:14.0-usb-0:1:1.0]")
    hal = made(wire)
    assert ("SimDevice", f"NavX3[{SERIAL}]") in hal.devices
    w = navx_world(f"NavX3:{SERIAL}")
    (r,) = check_devices(w, hal, robot_time=5)
    assert r.status == "ok" and r.expected == f"NavX3:{SERIAL}"
    assert missing_navx_warnings(hal, navx_devices(w), "python") == []
    f = json.loads(frame("SimDevice", f"NavX3[{SERIAL}]", {}))
    assert (f["type"], f["device"]) == wire


def test_a_teleport_writes_no_acceleration_spike():
    """set_pose zeroes the robot's velocity outside physics: the step after reads 0, not the jump from the speed it had
    to rest over one step."""
    w = world_with(NAVX.format(spec="NavX3:3"))
    w.set_robot_pose(2.0, 1.0, 180.0)
    d = w.free_dadr
    w.data.qvel[d:d + 3] = [3.0, 0.0, 0.0]
    mujoco.mj_forward(w.model, w.data)
    navx_values(w)
    w.data.time += 0.005
    w.set_robot_pose(0.0, 0.0, 180.0)        # at rest at once
    v = navx_values(w)
    assert [v[f">Acceleration {c}"] for c in "XYZ"] == pytest.approx([0.0, 0.0, 0.0], abs=1e-6)
    w.data.time += 0.005
    w.data.qvel[d:d + 3] = [0.05, 0.0, 0.0]  # then physics again: 10 m/s^2 along world +x, the robot's -X
    mujoco.mj_forward(w.model, w.data)
    v = navx_values(w)
    assert v[">Acceleration X"] == pytest.approx(-10.0, abs=1e-3)


def test_a_navx3_opened_after_connecting_is_written_at_once():
    """StudicaLib registers its SimDevice with no <init, and halsim_ws_client drops values for a device that doesn't
    exist yet: on first sight scrimmage resends all of the NavX3's values, not up to FULL_REFRESH later."""
    import asyncio
    from fake_robot import FakeRobot, next_port, running, wait_until
    from scrimmage.bridge import Bridge

    key = ("SimDevice", "NavX3[3]")

    def navx_frames(robot, start):
        return [m["data"] for m in robot.frames[start:] if (m["type"], m["device"]) == key]

    async def main():
        port = next_port()
        bridge = Bridge(navx_world("NavX3:3"), "127.0.0.1", port, nt=False, speed=None, held=True)
        async with running(bridge):
            async with FakeRobot(port, lockstep=True) as robot:
                await wait_until(lambda: bridge.driver is not None)
                for _ in range(2):
                    assert await bridge.driver.step_once() == "ok"
                assert any(">Temperature" in d for d in navx_frames(robot, 0))   # sent before it existed: lost
                await robot.ws.send(frame(*key, {">Yaw": 0.0}))
                await wait_until(lambda: ("SimDevice", "NavX3[0:3]") in bridge.hal.devices)
                mark = len(robot.frames)
                assert await bridge.driver.step_once() == "ok"
                sent = {k for d in navx_frames(robot, mark) for k in d}
                assert {">Temperature", ">Connected", ">Compass X"} <= sent, sent
    asyncio.run(main())
