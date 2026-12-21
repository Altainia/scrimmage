"""WPILib 2027 opmodes: scrimmage's Driver Station picks one of the opmodes the robot reports (`<opModes`) and sends
its id (`>opMode`), as tests/opmode_probe_py's robot needs before it runs anything."""

import json

import pytest

from scrimmage.driverstation import DriverStationState, pick_opmode, real_ds_report
from scrimmage.protocol import HalState

LEFT = {"id": "100587860222175032", "name": "Left side", "group": "Auto", "description": "", "robotMode": 1}
DRIVE = {"id": "161763294324999124", "name": "Drive", "group": "Teleop", "description": "", "robotMode": 2}
RIGHT = {"id": "133589855971266022", "name": "Right side", "group": "Auto", "description": "", "robotMode": 1}
OPTIONS = [LEFT, DRIVE, RIGHT]


def sent(ds: DriverStationState, now: float = 0.0) -> str:
    frames = [json.loads(f) for f in ds.frames(now)]
    return next(f["data"][">opMode"] for f in frames if f["type"] == "DriverStation")


def test_the_only_opmode_of_a_mode_is_picked():
    assert pick_opmode(OPTIONS, "teleop", None) is DRIVE


def test_a_named_opmode_is_picked():
    assert pick_opmode(OPTIONS, "auto", "Right side") is RIGHT


def test_several_of_a_mode_with_no_name_are_refused_with_their_names():
    with pytest.raises(ValueError) as e:
        pick_opmode(OPTIONS, "auto", None)
    assert "Left side" in str(e.value) and "Right side" in str(e.value) and "opmode" in str(e.value)


def test_a_name_of_another_mode_is_refused():
    with pytest.raises(ValueError, match="Drive"):
        pick_opmode(OPTIONS, "auto", "Drive")


def test_an_unknown_name_is_refused_with_the_names_it_has():
    with pytest.raises(ValueError) as e:
        pick_opmode(OPTIONS, "auto", "Middle")
    assert "Middle" in str(e.value) and "Left side" in str(e.value)


def test_no_opmodes_picks_none_and_a_name_is_refused():
    assert pick_opmode([], "auto", None) is None
    assert pick_opmode([], "utility", None) is None
    with pytest.raises(ValueError, match="no opmodes"):
        pick_opmode([], "auto", "Left side")


def test_a_mode_with_no_opmode_of_its_own_picks_none():
    assert pick_opmode(OPTIONS, "utility", None) is None


def test_a_timed_robot_gets_an_empty_opmode():
    ds = DriverStationState(active=True)
    ds.set_mode("auto")
    assert sent(ds) == ""


def test_the_picked_opmode_id_is_sent_and_kept_when_disabled():
    ds = DriverStationState(active=True)
    ds.options = OPTIONS
    ds.set_mode("auto", "Right side")
    assert sent(ds) == RIGHT["id"] and ds.opmode == "Right side"
    ds.set_mode("disabled")
    assert sent(ds, 0.1) == RIGHT["id"] and ds.opmode == "Right side"
    ds.set_mode("teleop")
    assert sent(ds, 0.2) == DRIVE["id"] and ds.opmode == "Drive"


def test_a_refused_pick_changes_nothing():
    ds = DriverStationState(active=True)
    ds.options = OPTIONS
    ds.set_mode("teleop")
    with pytest.raises(ValueError):
        ds.set_mode("auto")
    assert ds.mode == "teleop" and ds.opmode == "Drive"


def test_new_ids_after_a_restart_are_followed_by_name():
    ds = DriverStationState(active=True)
    ds.options = OPTIONS
    ds.set_mode("auto", "Left side")
    ds.options = [{**LEFT, "id": "7"}, DRIVE, RIGHT]
    assert sent(ds) == "7"
    ds.options = [DRIVE, RIGHT]       # the robot no longer has it: nothing is selected
    assert sent(ds, 0.1) == ""


def test_the_real_ds_report_names_the_opmode():
    hal = HalState()
    hal.devices[("DriverStation", "")] = {">ds": True, ">enabled": True, ">robotMode": 1, ">opMode": RIGHT["id"],
                                          "<opModes": OPTIONS}
    assert real_ds_report(hal)["opmode"] == "Right side"
    hal.devices[("DriverStation", "")][">opMode"] = "0"
    assert real_ds_report(hal)["opmode"] is None


# ------------------------------------------------------------------------------------------------------ scenarios
def scenario(step: str, tmp_path):
    from scrimmage.scenario import load_scenario_text
    return load_scenario_text(f'config = "x.toml"\n\n[[step]]\nduration = 1.0\n{step}\n', tmp_path / "s.toml")


def test_a_scenario_step_names_its_opmode(tmp_path):
    assert scenario('mode = "auto"\nopmode = "Left side"', tmp_path).steps[0].opmode == "Left side"
    assert scenario('mode = "auto"', tmp_path).steps[0].opmode is None


def test_a_scenario_opmode_must_be_a_name_on_an_enabled_step(tmp_path):
    from scrimmage.scenario import ScenarioError
    with pytest.raises(ScenarioError) as e:
        scenario('mode = "auto"\nopmode = 3', tmp_path)
    assert e.value.field == "step0/opmode"
    with pytest.raises(ScenarioError) as e:
        scenario('mode = "disabled"\nopmode = "Left side"', tmp_path)
    assert e.value.field == "step0/opmode"


# ------------------------------------------------------------------------------------------------- review fixes
def test_the_kept_opmode_is_run_again_without_its_name():
    ds = DriverStationState(active=True)
    ds.options = OPTIONS
    ds.set_mode("auto", "Right side")
    ds.set_mode("disabled")
    ds.set_mode("teleop")             # another mode's own opmode
    ds.set_mode("disabled")
    with pytest.raises(ValueError, match="choose one"):
        ds.set_mode("auto")           # the kept one is Drive now: two autos again need a choice
    ds.set_mode("auto", "Left side")
    ds.set_mode("disabled")
    ds.set_mode("auto")
    assert ds.opmode == "Left side" and sent(ds) == LEFT["id"]


def test_one_name_in_two_modes_is_two_opmodes():
    auto = {"id": "11", "name": "Default", "group": "", "description": "", "robotMode": 1}
    tele = {"id": "22", "name": "Default", "group": "", "description": "", "robotMode": 2}
    ds = DriverStationState(active=True)
    ds.options = [auto, tele]
    ds.set_mode("teleop")
    assert sent(ds) == "22"
    ds.set_mode("teleop", "Default")
    assert sent(ds, 0.1) == "22"
    ds.set_mode("auto", "Default")
    assert sent(ds, 0.2) == "11"


def test_a_name_of_another_mode_reads_well():
    with pytest.raises(ValueError) as e:
        pick_opmode(OPTIONS, "auto", "Drive")
    assert "a auto" not in str(e.value) and "teleop" in str(e.value)


def test_a_list_that_comes_later_still_picks_the_modes_only_opmode():
    ds = DriverStationState(active=True)
    ds.set_mode("teleop")             # before the robot reported its opmodes
    assert sent(ds) == ""
    ds.options = OPTIONS
    assert sent(ds, 0.1) == DRIVE["id"] and ds.opmode == "Drive"
    ds.set_mode("disabled")
    ds.options = []
    ds.set_mode("auto")
    ds.options = OPTIONS              # two autos: nothing to pick by itself
    assert sent(ds, 0.2) == "" and ds.opmode is None
