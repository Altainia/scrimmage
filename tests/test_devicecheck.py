import asyncio
import json
import re
import tomllib
from pathlib import Path

import pytest

from scrimmage.devicecheck import check_devices, device_notes
from scrimmage.protocol import HalState
from scrimmage.scenario import load_scenario
from scrimmage.scenario_runner import NO_CHECKS_NOTE, run_scenario
from scrimmage.world import World

ROOT = Path(__file__).resolve().parents[1]
SWERVE = ROOT / "configs" / "swerve.toml"


@pytest.fixture(scope="module")
def world():
    return World(tomllib.loads(SWERVE.read_text()), SWERVE.parent)


def hal_with(world, ids_swapped=None, drop=(), extra=()):
    """A HalState holding every Phoenix device the world binds, ids changed per ids_swapped, minus `drop`."""
    hal = HalState()
    for typ, name in [m.device_key for m in world.motors] + [e.device_key for e in world.encoders] \
            + [g.device_key for g in world.gyros]:
        m = re.search(r"\[(\d+)\]$", name)
        ident = int(m[1])
        if ident in drop:
            continue
        ident = (ids_swapped or {}).get(ident, ident)
        hal.devices[(typ, re.sub(r"\[\d+\]$", f"[{ident}]", name))] = {}
    for typ, name in extra:
        hal.devices[(typ, name)] = {}
    return hal


def row(rows, slot):
    return next(r for r in rows if r.slot == slot)


def test_all_match(world):
    rows = check_devices(world, hal_with(world), robot_time=5)
    assert rows and all(r.status == "ok" for r in rows)
    assert device_notes(rows) == []


def test_missing_with_suggestion(world):
    rows = check_devices(world, hal_with(world, ids_swapped={3: 13}), robot_time=5)
    r = row(rows, "fr.drive")
    assert r.status == "missing" and r.suggest[0].endswith("13")
    assert r.expected == "TalonFX 3" and r.made is None
    assert "fr.drive expects TalonFX 3, but the robot code made no TalonFX 3; it made TalonFX 13, which nothing uses" \
        in device_notes(rows)
    # the same device is not listed twice: the extra row exists but its note is folded into the missing one
    assert any(x.status == "extra" and x.made == "TalonFX 13" for x in rows)
    assert len(device_notes(rows)) == 1


def test_late_device_not_missing_early(world):
    hal = hal_with(world, drop={3})
    assert row(check_devices(world, hal, robot_time=0.5), "fr.drive").status == "waiting"
    assert row(check_devices(world, hal, robot_time=5), "fr.drive").status == "missing"
    assert device_notes(check_devices(world, hal, robot_time=0.5)) == []


def test_extra_and_other_type(world):
    hal = hal_with(world, drop={3}, extra=[("ScrimmageREV", "SparkMax[3]"), ("ScrimmageREV", "SparkMax[40]")])
    rows = check_devices(world, hal, robot_time=5)
    r = row(rows, "fr.drive")
    assert r.status == "other_type" and r.made == "SPARK MAX 3" and "part inspector" in r.note
    assert any(x.slot is None and x.status == "extra" and x.made == "SPARK MAX 40" for x in rows)


def test_other_binding_kinds_are_not_checked():
    w = World(tomllib.loads((ROOT / "configs" / "kitbot.toml").read_text()), ROOT / "configs")
    rows = check_devices(w, HalState(), robot_time=5)
    assert rows and all(r.status == "not_checked" for r in rows)
    assert device_notes(rows) == []


def _run_ghost(tmp_path, duration):
    text = (ROOT / "tests" / "fake_robot.toml").read_text()
    text += '\n[[motor]]\nname = "ghost"\nctre = "TalonFX:3"\njoint = "left_center"\nmotor = "CIM"\ngear_ratio = 10.71\n'
    robot = tmp_path / "robot.toml"
    robot.write_text(text.replace('"models/kitbot.xml"', f'"{(ROOT / "tests" / "models" / "kitbot.xml").as_posix()}"')
                     .replace('cwd = "."', f'cwd = "{(ROOT / "tests").as_posix()}"'))
    scn = tmp_path / "scn.toml"
    scn.write_text(f'config = "{robot.as_posix()}"\n[[step]]\nname = "idle"\nmode = "disabled"\nduration = {duration}\n')
    return asyncio.run(run_scenario(load_scenario(scn), tmp_path / "out"))


def _assert_in_report(tmp_path, rep, line):
    assert line in rep.notes
    assert line in json.loads((tmp_path / "out" / "report.json").read_text(encoding="utf-8"))["notes"]
    assert line in (tmp_path / "out" / "report.md").read_text(encoding="utf-8")
    assert line in rep.summary()


def test_scenario_report_says_the_code_made_none_of_the_devices(tmp_path):
    """The fake robot makes no Phoenix devices at all: the report says so, not just the terminal."""
    rep = _run_ghost(tmp_path, 2.5)
    _assert_in_report(tmp_path, rep, "the robot code made none of the devices the robot file expects (TalonFX 3)")


def test_scenario_report_names_a_device_not_made_before_the_run_ended(tmp_path):
    rep = _run_ghost(tmp_path, 1.0)
    _assert_in_report(tmp_path, rep, "ghost's TalonFX 3 wasn't made yet when the run ended")


def test_waiting_row_is_reported_only_at_the_end(world):
    rows = check_devices(world, hal_with(world, drop={3}), robot_time=0.5)
    assert device_notes(rows) == []
    assert "fr.drive's TalonFX 3 wasn't made yet when the run ended" in device_notes(rows, final=True)


def test_nothing_made_is_one_line(world):
    notes = device_notes(check_devices(world, HalState(), robot_time=5))
    assert len(notes) == 1 and notes[0].startswith("the robot code made none of the devices the robot file expects (TalonFX 1")


def test_other_type_does_not_point_at_a_device_another_slot_binds(world):
    # SPARK MAX 3 made, and the config binds it to another slot: not offered as the wrong-type device
    w = World(tomllib.loads(SWERVE.read_text()), SWERVE.parent)
    hal = hal_with(w, drop={3}, extra=[("ScrimmageREV", "SparkMax[3]")])
    w.motors[0].device_key = ("ScrimmageREV", "SparkMax[3]")
    rows = check_devices(w, hal, robot_time=5)
    assert row(rows, "fr.drive").status == "missing"


def test_scenario_with_no_checks_says_so(tmp_path):
    # a first PASS that tested nothing is misleading (the starter scenario has only a commented-out check)
    rep = _run_ghost(tmp_path, 1.0)
    _assert_in_report(tmp_path, rep, NO_CHECKS_NOTE)


def test_scenario_with_checks_has_no_such_note(tmp_path):
    robot = (ROOT / "tests" / "fake_robot.toml").read_text()
    cfg = tmp_path / "robot.toml"
    cfg.write_text(robot.replace('"models/kitbot.xml"', f'"{(ROOT / "tests" / "models" / "kitbot.xml").as_posix()}"')
                   .replace('cwd = "."', f'cwd = "{(ROOT / "tests").as_posix()}"'))
    scn = tmp_path / "scn.toml"
    scn.write_text(f'config = "{cfg.as_posix()}"\n[[step]]\nname = "idle"\nmode = "disabled"\nduration = 0.5\n'
                   '  [[step.check]]\n  always = {{ signal = "battery", min = 1.0 }}\n'.replace("{{", "{").replace("}}", "}"))
    rep = asyncio.run(run_scenario(load_scenario(scn), tmp_path / "out"))
    assert NO_CHECKS_NOTE not in rep.notes


def test_not_modeled_devices_and_slots_are_left_out(world):
    """[robot_program] not_modeled: a mechanism the config leaves out on purpose. The robot code's devices for it are
    not "extra" (no row, no note), and a slot named there that is left unbound gets no "has no device ID" warning;
    devices and slots not named still do."""
    from scrimmage.bindings import parse_not_modeled
    from scrimmage.bridge import Bridge
    raw = tomllib.loads(SWERVE.read_text())
    raw["robot_program"] = {**raw.get("robot_program", {}), "not_modeled": ["TalonFX:40", "SimMotor:shooter",
                                                                           "SparkMax:41", "fl.encoder"]}
    del next(p for p in raw["part"] if p["name"] == "fl")["ids"]["encoder"]
    del next(p for p in raw["part"] if p["name"] == "fr")["ids"]["encoder"]
    w = World(raw, SWERVE.parent)
    assert w.not_modeled == {("TalonFX", 40, None), ("ScrimmageMotor", "shooter", None), ("SPARK MAX", 41, None)}
    assert w.warnings == ["fr.encoder has no device ID, so it won't report"]
    made = [("SimDevice", "Talon FX (v6)[40]"), ("SimDevice", "Talon FX (v6)[42]"), ("ScrimmageMotor", "shooter"),
            ("ScrimmageMotor", "intake"), ("ScrimmageREV", "SparkMax[41]")]
    rows = check_devices(w, hal_with(w, extra=made), robot_time=5)
    assert sorted(r.made for r in rows if r.status == "extra") == ["ScrimmageMotor:intake", "TalonFX 42"]
    b = Bridge(w)
    for dev in [("ScrimmageMotor", "shooter"), ("ScrimmageMotor", "intake")]:
        b._scrimmage_seen(dev)
    b._rev_seen(("ScrimmageREV", "SparkMax[41]"))
    assert b._scrimmage_unbound == {("ScrimmageMotor", "intake")} and b._rev_unbound == set()
    with pytest.raises(ValueError, match="not_modeled: 'TalonFX:x' isn't a device ID or a slot"):
        parse_not_modeled(["TalonFX:x"])
    with pytest.raises(ValueError, match="not_modeled must be a list"):
        parse_not_modeled("TalonFX:3")


def test_not_modeled_entries_that_leave_nothing_out_are_warned():
    """A not_modeled entry that matches nothing in the robot is a mistake worth saying: a slot whose part or slot
    doesn't exist, a slot that has a device ID after all, a device the config binds. A device the config doesn't
    bind (the robot code's own) and an unbound slot say nothing."""
    raw = tomllib.loads(SWERVE.read_text())
    del next(p for p in raw["part"] if p["name"] == "fr")["ids"]["encoder"]
    raw["robot_program"] = {**raw.get("robot_program", {}), "not_modeled": [
        "nope.encoder", "fl.nothing", "fl.encoder", "TalonFX:1", "CANcoder:9", "TalonFX:40", "fr.encoder"]}
    w = World(raw, SWERVE.parent)
    said = [x for x in w.warnings if "not_modeled" in x]
    assert said[0].startswith("[robot_program] not_modeled: 'nope.encoder' names no part of the robot (its parts: ")
    assert said[1].startswith("[robot_program] not_modeled: 'fl.nothing': fl has no slot 'nothing' (its slots: drive, ")
    assert said[2:] == [
        "[robot_program] not_modeled: 'fl.encoder' has a device ID, so there is nothing to leave out",
        "[robot_program] not_modeled: 'TalonFX:1' is bound in this config, so there is nothing to leave out",
        "[robot_program] not_modeled: 'CANcoder:9' is bound in this config, so there is nothing to leave out"]
    assert len(said) == 5 and not any("fr.encoder" in x for x in w.warnings)


def _bussed(hal: HalState, bus_of) -> HalState:
    """`hal`'s devices, each on the bus `bus_of(name)` names (the names robot code made in 2027)."""
    from scrimmage.canbus import with_bus
    out = HalState()
    for (typ, name), vals in hal.devices.items():
        out.devices[(typ, with_bus(name, bus_of(name)))] = vals
    return out


def _swerve(**changes):
    """The swerve world, with part ids changed: {"fl": {"drive": "TalonFX:1@CAN_S1"}}, and other raw keys."""
    raw = tomllib.loads(SWERVE.read_text())
    for part, ids in changes.pop("ids", {}).items():
        target = next(p for p in raw["part"] if p["name"] == part)["ids"]
        for slot, spec in ids.items():
            target[slot] = {**target[slot], "ctre": spec} if isinstance(target[slot], dict) else spec
    for key, table in changes.items():
        raw[key] = {**raw.get(key, {}), **table}
    return World(raw, SWERVE.parent)


def test_a_one_bus_robot_shows_no_bus(world):
    for swapped in (None, {3: 13}):
        today = check_devices(world, hal_with(world, ids_swapped=swapped), robot_time=5)
        on_s0 = check_devices(world, _bussed(hal_with(world, ids_swapped=swapped), lambda n: "can_s0"), robot_time=5)
        assert [r.as_dict() for r in on_s0] == [r.as_dict() for r in today]
        assert device_notes(on_s0) == device_notes(today)


def test_a_two_bus_robot_names_the_bus_in_rows(world):
    fl = {"Talon FX (v6)[1]", "Talon FX (v6)[2]", "CANcoder (v6)[9]"}
    hal = _bussed(hal_with(world, ids_swapped={3: 13}), lambda n: "can_s1" if n in fl else "can_s2")
    rows = check_devices(world, hal, robot_time=5)
    assert row(rows, "fl.drive").status == "ok" and row(rows, "fl.drive").expected == "TalonFX 1 on CAN_S1"
    r = row(rows, "fr.drive")
    assert r.status == "missing" and r.suggest == ["TalonFX 13 on CAN_S2"]
    assert ("fr.drive expects TalonFX 3, but the robot code made no TalonFX 3; it made TalonFX 13 on CAN_S2, which "
            "nothing uses") in device_notes(rows)
    assert any(x.status == "extra" and x.made == "TalonFX 13 on CAN_S2" for x in rows)


def test_a_binding_with_a_bus_is_checked(world):
    w = _swerve(ids={"fl": {"drive": "TalonFX:1@CAN_S1"}})
    hal = _bussed(hal_with(world), lambda n: "can_s1")
    rows = check_devices(w, hal, robot_time=5)
    assert row(rows, "fl.drive").status == "ok" and row(rows, "fl.drive").expected == "TalonFX 1"
    hal = _bussed(hal_with(world), lambda n: "can_s2" if n == "Talon FX (v6)[1]" else "can_s1")
    r = row(check_devices(w, hal, robot_time=5), "fl.drive")
    assert r.status == "missing" and r.expected == "TalonFX 1 on CAN_S1" and r.made == "TalonFX 1 on CAN_S2"
    assert r.note == ("fl.drive expects TalonFX 1 on CAN_S1, but the robot code made it on CAN_S2: use @CAN_S2 in "
                      "fl.drive's ID")


def test_a_busless_binding_of_a_device_on_two_buses_says_how_to_choose(world):
    hal = _bussed(hal_with(world), lambda n: "can_s1")
    hal.devices[("CANMotor", "Talon FX (v6)[can_s2][1]")] = {}
    rows = check_devices(world, hal, robot_time=5)
    r = row(rows, "fl.drive")
    assert r.status == "missing" and r.suggest == ["TalonFX 1 on CAN_S1", "TalonFX 1 on CAN_S2"]
    assert r.note == ("fl.drive expects TalonFX 1, but the robot code made one on CAN_S1 and CAN_S2: add @CAN_S1 or "
                      "@CAN_S2 to it in the config so Scrimmage knows which")
    assert device_notes(rows) == [r.note]     # the two extra rows are the ones it names


def test_a_busless_binding_that_kept_the_first_bus_notes_it_on_both_rows(world):
    hal = _bussed(hal_with(world), lambda n: "can_s1")
    assert hal.resolve("CANMotor", "Talon FX (v6)[1]") == "Talon FX (v6)[can_s1][1]"    # bound first
    hal.devices[("CANMotor", "Talon FX (v6)[can_s2][1]")] = {}
    rows = check_devices(world, hal, robot_time=5)
    r = row(rows, "fl.drive")
    assert r.status == "ok" and r.made == "TalonFX 1 on CAN_S1"
    assert r.note == ("fl.drive: TalonFX 1 on CAN_S1 is there, but the robot code made one on CAN_S2 too: Scrimmage "
                      "kept the one it found first; add @CAN_S1 to fl.drive's ID so Scrimmage knows which")
    (extra,) = [x for x in rows if x.status == "extra"]
    assert extra.made == "TalonFX 1 on CAN_S2"
    assert extra.note == ("the robot code made TalonFX 1 on CAN_S2, but nothing in the config uses it: fl.drive's ID "
                          "names no bus, and Scrimmage kept the one on CAN_S1 for it (add @CAN_S2 to fl.drive's ID to "
                          "use this one)")
    assert device_notes(rows) == [extra.note]
    # the other slots, on one bus each, keep the plain note
    assert row(rows, "fr.drive").note == "fr.drive: TalonFX 3 on CAN_S1 is there"


def test_not_modeled_with_a_bus_leaves_out_only_that_bus(world):
    w = _swerve(robot_program={"not_modeled": ["TalonFX:40@CAN_S1"]})
    hal = _bussed(hal_with(world), lambda n: "can_s1")
    hal.devices[("CANMotor", "Talon FX (v6)[can_s1][40]")] = {}
    hal.devices[("CANMotor", "Talon FX (v6)[can_s2][40]")] = {}
    rows = check_devices(w, hal, robot_time=5)
    assert [r.made for r in rows if r.status == "extra"] == ["TalonFX 40 on CAN_S2"]


def test_rows_carry_config_ids_with_a_bus_only_when_the_robot_uses_several(world):
    """suggest_ids / made_id: what the editor writes for a row's devices (match_devices, "Add as…"), the bus named as
    a config names it, and only when the rows name it (or the slot's own ID names one)."""
    one = check_devices(world, _bussed(hal_with(world, ids_swapped={3: 13}), lambda n: "can_s0"), robot_time=5)
    r = row(one, "fr.drive")
    assert r.suggest == ["TalonFX 13"] and r.suggest_ids == ["TalonFX:13"]
    assert [x.made_id for x in one if x.status == "extra"] == ["TalonFX:13"]
    fl = {"Talon FX (v6)[1]", "Talon FX (v6)[2]", "CANcoder (v6)[9]"}
    two = check_devices(world, _bussed(hal_with(world, ids_swapped={3: 13}),
                                       lambda n: "can_s1" if n in fl else "can_s2"), robot_time=5)
    r = row(two, "fr.drive")
    assert r.suggest == ["TalonFX 13 on CAN_S2"] and r.suggest_ids == ["TalonFX:13@CAN_S2"]
    assert [x.made_id for x in two if x.status == "extra"] == ["TalonFX:13@CAN_S2"]
    assert row(two, "fl.drive").made_id == "TalonFX:1@CAN_S1"
    # a busless binding of one on two buses: either, with its bus
    hal = _bussed(hal_with(world), lambda n: "can_s1")
    hal.devices[("CANMotor", "Talon FX (v6)[can_s2][1]")] = {}
    assert row(check_devices(world, hal, robot_time=5), "fl.drive").suggest_ids == ["TalonFX:1@CAN_S1",
                                                                                    "TalonFX:1@CAN_S2"]
    # a slot whose ID names its bus keeps it, even on a robot that uses only that bus
    w = _swerve(ids={"fr": {"drive": "TalonFX:3@CAN_S1"}})
    r = row(check_devices(w, _bussed(hal_with(world, ids_swapped={3: 13}), lambda n: "can_s1"), robot_time=5),
            "fr.drive")
    assert r.suggest == ["TalonFX 13"] and r.suggest_ids == ["TalonFX:13@CAN_S1"]
    # a SPARK's row names its config kind; a Phoenix default-bus device is @default
    hal = hal_with(world, drop={3}, extra=[("ScrimmageREV", "SparkMax[40]")])
    assert [x.made_id for x in check_devices(world, hal, robot_time=5) if x.status == "extra"] == ["SparkMax:40"]
    hal = _bussed(hal_with(world, ids_swapped={3: 13}), lambda n: "" if n == "Talon FX (v6)[13]" else "can_s1")
    assert row(check_devices(world, hal, robot_time=5), "fr.drive").suggest_ids == ["TalonFX:13@default"]
    # another type with the slot's ID, on the slot's bus: named with it too
    hal = _bussed(hal_with(world, drop={3}, extra=[("ScrimmageREV", "SparkMax[3]")]), lambda n: "can_s1")
    r = row(check_devices(w, hal, robot_time=5), "fr.drive")
    assert r.status == "other_type" and r.made == "SPARK MAX 3" and r.made_id == "SparkMax:3@CAN_S1"
