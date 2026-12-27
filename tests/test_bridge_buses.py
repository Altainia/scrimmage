"""What the bridge says about CAN buses: a binding without a bus that matches a device on several buses gets a warning
with the fix, and the other warnings name a device's bus only when the robot uses more than one."""

import asyncio
import json
import logging
import tomllib

from scrimmage.bridge import Bridge, missing_device_warnings, missing_rev_warnings, rev_unhelped
from scrimmage.protocol import HalState
from scrimmage.world import World

XML = """<mujoco><worldbody><body name="arm"><freejoint/><geom type="box" size="0.1 0.1 0.1" mass="1"/>
<body name="link"><joint name="shoulder" type="hinge" axis="0 1 0"/><geom type="box" size="0.1 0.1 0.1" mass="1"/>
</body></body></worldbody></mujoco>"""
TALON = '[[motor]]\nname = "fl_drive"\nctre = "TalonFX:1"\njoint = "shoulder"\nmotor = "KrakenX60"\ngear_ratio = 6.75\n'
SPARK = '[[motor]]\nname = "arm"\nrev = "SparkMax:3"\njoint = "shoulder"\n'


def bridge(tmp_path, bindings: str, extra: str = "") -> Bridge:
    (tmp_path / "m.xml").write_text(XML)
    cfg = tomllib.loads('[model]\nmjcf = "m.xml"\ntimestep = 0.001\n[robot]\nbody = "arm"\n' + extra + bindings)
    return Bridge(World(cfg, tmp_path), "127.0.0.1", 0, nt=False, speed=None, held=True)


def made(hal: HalState, typ: str, *devices: str) -> None:
    for dev in devices:
        hal.apply(json.dumps({"type": typ, "device": dev, "data": {}}))


def said(caplog, text: str) -> list[str]:
    return [r.getMessage() for r in caplog.records if text in r.getMessage()]


def test_a_busless_binding_on_two_buses_is_left_unbound_with_the_fix_said_once(caplog, tmp_path):
    caplog.set_level(logging.WARNING, logger="scrimmage")
    b = bridge(tmp_path, TALON)
    made(b.hal, "CANMotor", "Talon FX (v6)[can_s1][1]", "Talon FX (v6)[can_s2][1]")
    assert b.hal.resolve("CANMotor", "Talon FX (v6)[1]") is None     # the binding's lookup: left unbound
    asyncio.run(b._on_tick(0.1))
    asyncio.run(b._on_tick(0.2))
    assert said(caplog, "Scrimmage knows which") == [
        "motor fl_drive: TalonFX:1 is on CAN_S1 and CAN_S2: add @CAN_S1 or @CAN_S2 to it in the config so Scrimmage "
        "knows which; it is left unbound"]


def test_a_second_bus_after_the_first_lookup_says_which_one_was_kept(caplog, tmp_path):
    caplog.set_level(logging.WARNING, logger="scrimmage")
    b = bridge(tmp_path, TALON)
    made(b.hal, "CANMotor", "Talon FX (v6)[can_s1][1]")
    assert b.hal.resolve("CANMotor", "Talon FX (v6)[1]") == "Talon FX (v6)[can_s1][1]"
    asyncio.run(b._on_tick(0.1))
    assert said(caplog, "Scrimmage knows which") == []
    made(b.hal, "CANMotor", "Talon FX (v6)[can_s2][1]")
    asyncio.run(b._on_tick(0.2))
    asyncio.run(b._on_tick(0.3))
    assert said(caplog, "Scrimmage knows which") == [
        "motor fl_drive: TalonFX:1 is on CAN_S1 and CAN_S2: add @CAN_S1 or @CAN_S2 to it in the config so Scrimmage "
        "knows which; Scrimmage kept the one on CAN_S1"]


def test_revlibs_own_sparks_on_two_buses_are_two_sparks():
    hal = HalState()
    made(hal, "SimDevice", "SPARK MAX [1,3]", "SPARK MAX [2,3]")
    both = [("ScrimmageREV", "SparkMax[1,3]"), ("ScrimmageREV", "SparkMax[2,3]")]
    assert rev_unhelped(hal, both) == both
    hal = HalState()
    made(hal, "SimDevice", "SPARK MAX [1,3]")
    assert rev_unhelped(hal, both) == both[:1]
    assert rev_unhelped(hal, [("ScrimmageREV", "SparkMax[3]")]) == [("ScrimmageREV", "SparkMax[3]")]


def test_a_busless_rev_binding_of_a_bussed_spark_is_bound(caplog, tmp_path):
    caplog.set_level(logging.WARNING, logger="scrimmage")
    b = bridge(tmp_path, SPARK)
    made(b.hal, "ScrimmageREV", "SparkMax[2,3]")
    b._rev_seen(("ScrimmageREV", "SparkMax[2,3]"))
    assert said(caplog, "nothing in the config binds it") == []
    assert missing_rev_warnings(b.hal, b._rev_expected) == []


def test_rev_left_out_with_a_bus_leaves_out_only_that_bus(caplog, tmp_path):
    caplog.set_level(logging.WARNING, logger="scrimmage")
    b = bridge(tmp_path, SPARK, '[robot_program]\ncommand = ["x"]\nnot_modeled = ["SparkMax:7@CAN_S1"]\n')
    made(b.hal, "ScrimmageREV", "SparkMax[1,7]", "SparkMax[2,7]")
    b._rev_seen(("ScrimmageREV", "SparkMax[1,7]"))
    assert said(caplog, "nothing in the config binds it") == []
    b._rev_seen(("ScrimmageREV", "SparkMax[2,7]"))
    assert said(caplog, "nothing in the config binds it") == [
        'the robot program created SPARK MAX 7 on CAN_S2, but nothing in the config binds it: it runs in REV\'s '
        'simulation with no physics (bind it with rev = "SparkMax:7@CAN_S2")']


def test_a_one_bus_robots_unbound_spark_names_no_bus(caplog, tmp_path):
    caplog.set_level(logging.WARNING, logger="scrimmage")
    b = bridge(tmp_path, SPARK)
    made(b.hal, "ScrimmageREV", "SparkMax[0,3]", "SparkMax[0,7]")
    b._rev_seen(("ScrimmageREV", "SparkMax[0,7]"))
    assert said(caplog, "nothing in the config binds it") == [
        'the robot program created SPARK MAX 7, but nothing in the config binds it: it runs in REV\'s simulation with '
        'no physics (bind it with rev = "SparkMax:7")']


def test_a_bussed_binding_whose_device_is_on_another_bus_says_so():
    hal = HalState()
    made(hal, "CANMotor", "Talon FX (v6)[can_s2][1]", "Talon FX (v6)[can_s1][2]")
    assert missing_device_warnings(hal, [("CANMotor", "Talon FX (v6)[can_s1][1]")]) == [
        "config expects TalonFX:1 on CAN_S1, but the robot program made it on CAN_S2: use @CAN_S2 in that binding"]
    made(hal, "ScrimmageREV", "SparkMax[2,3]")
    assert missing_rev_warnings(hal, [("ScrimmageREV", "SparkMax[1,3]")], agent="loaded") == [
        "config expects SparkMax:3 on CAN_S1, but the robot program made it on CAN_S2: use @CAN_S2 in that binding"]


def test_missing_device_lists_name_buses_only_on_a_robot_with_several():
    hal = HalState()
    made(hal, "CANMotor", "Talon FX (v6)[can_s0][2]")
    (one,) = missing_device_warnings(hal, [("CANMotor", "Talon FX (v6)[1]")])
    assert one.endswith("(the robot has Talon FX (v6)[2])"), one
    made(hal, "CANMotor", "Talon FX (v6)[can_s1][4]")
    (two,) = missing_device_warnings(hal, [("CANMotor", "Talon FX (v6)[1]")])
    assert two.endswith("(the robot has Talon FX (v6)[2] on CAN_S0, Talon FX (v6)[4] on CAN_S1)"), two
    rev = HalState()
    made(rev, "ScrimmageREV", "SparkMax[0,5]")
    (msg,) = missing_rev_warnings(rev, [("ScrimmageREV", "SparkMax[3]")], agent="loaded")
    assert msg.endswith("(the robot has SparkMax[5])"), msg


def test_the_english_warnings_keep_their_bus_phrase_in_english(monkeypatch):
    # These warnings are English sentences (not yet in the catalog): a translated "on <bus>" inside one would mix
    # languages, so the phrase is written in the source's English whatever the Language setting.
    from scrimmage import i18n
    from scrimmage.bridge import unbound_rev_message
    real = i18n.t
    monkeypatch.setattr(i18n, "t", lambda source, /, **kw: real(source, **kw)
                        if i18n.current_language() == i18n.SOURCE else "TRANSLATED")
    hal = HalState()
    made(hal, "CANMotor", "Talon FX (v6)[can_s0][2]", "Talon FX (v6)[][4]")
    made(hal, "ScrimmageREV", "SparkMax[1,5]")
    with i18n.fixed("en-GB"):
        (phoenix,) = missing_device_warnings(hal, [("CANMotor", "Talon FX (v6)[1]")])
        (rev,) = missing_rev_warnings(hal, [("ScrimmageREV", "SparkMax[3]")], agent="loaded")
        unbound = unbound_rev_message("SparkMax[1,5]", several=True)
    assert phoenix.endswith("(the robot has Talon FX (v6)[2] on CAN_S0, Talon FX (v6)[4] on the default bus "
                            "(CANBus()))"), phoenix
    assert rev.endswith("(the robot has SparkMax[5] on CAN_S1)"), rev
    assert unbound.startswith("the robot program created SPARK MAX 5 on CAN_S1,"), unbound


def test_listings_show_buses_only_on_a_robot_with_several():
    hal = HalState()
    made(hal, "CANMotor", "Talon FX (v6)[can_s0][1]")
    made(hal, "SimDevice", "ScrimmageIMU")
    assert hal.shown("Talon FX (v6)[can_s0][1]") == "Talon FX (v6)[1]"
    assert hal.shown("ScrimmageIMU") == "ScrimmageIMU"
    made(hal, "CANMotor", "Talon FX (v6)[can_s1][1]")
    assert hal.shown("Talon FX (v6)[can_s0][1]") == "Talon FX (v6)[can_s0][1]"


def test_a_busless_rev_bindings_values_are_resent_when_its_helper_appears(tmp_path):
    # The binding is bus-less (SparkMax[3]); the v7 helper names the bus (SparkMax[0,3]). Values sent before the helper
    # existed were dropped, so its first sight must resend them though the cache knows them by the bus-less name.
    b = bridge(tmp_path, SPARK)
    updates = [("ScrimmageREV", "SparkMax[3]", {"<x": 1.0})]
    assert b.cache.frames(updates) != []
    assert b.cache.frames(updates) == []
    made(b.hal, "ScrimmageREV", "SparkMax[0,3]")
    b._rev_seen(("ScrimmageREV", "SparkMax[0,3]"))
    assert b.cache.frames(updates) != []
