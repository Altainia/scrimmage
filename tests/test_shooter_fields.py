"""Each [shooter] mistake names the Robot tab's field it is about (#338): the loader's own check, carried to the Shooter
section by config.ConfigError's fields ("[shooter]/<key path>", list indices from 0)."""

from __future__ import annotations

import copy

import pytest

from range_fixtures import SHOOTER, shooter_cfg
from scrimmage.world import World


def _stages(**changes):
    st = copy.deepcopy(SHOOTER["stage"])
    for i, ch in changes.items():
        st[int(i[1:])].update(ch)
    return st


def _beam(**bb):
    return [{"at": "hopper", "dio": 0}, {"at": "hopper", "dio": 1, **bb}]


CASES = [
    ({"part": "nope"}, "part"),
    ({"hopper": {"capacity": -1}}, "hopper.capacity"),
    ({"hopper": {"capacity": 2.5}}, "hopper.capacity"),
    ({"stage": []}, "stage"),
    ({"stage": _stages(s1={"name": "floor"})}, "stage.1.name"),
    ({"stage": _stages(s0={"name": "launcher"})}, "stage.0.name"),
    ({"stage": _stages(s1={"part": "drive"})}, "stage.1.part"),
    ({"stage": _stages(s0={"path_length": 0})}, "stage.0.path_length"),
    ({"stage": _stages(s1={"color": "red"})}, "stage.1"),
    ({"intake": {**SHOOTER["intake"], "part": "feederx"}}, "intake.part"),
    ({"intake": {**SHOOTER["intake"], "at": "drive.nowhere"}}, "intake.at"),
    ({"intake": {**SHOOTER["intake"], "pos": [0, 0]}}, "intake.pos"),
    ({"intake": {**SHOOTER["intake"], "size": [0.1, 0, 0.1]}}, "intake.size"),
    ({"intake": {**SHOOTER["intake"], "rate": 0}}, "intake.rate"),
    ({"intake": {**SHOOTER["intake"], "min_surface_speed": -1}}, "intake.min_surface_speed"),
    ({"beam_break": _beam(at="stage:nope")}, "beam_break.1.at"),
    ({"beam_break": _beam(fraction=0.5)}, "beam_break.1.fraction"),
    ({"beam_break": _beam(at="stage:floor")}, "beam_break.1.fraction"),
    ({"beam_break": _beam(lane=2)}, "beam_break.1.lane"),
    ({"beam_break": _beam(dio=-1)}, "beam_break.1.dio"),
    ({"beam_break": _beam(active_low="yes")}, "beam_break.1.active_low"),
    ({"feed": 1}, "section"),
    # the launcher's settings (#365)
    ({"lanes": [0.0, 0.01]}, "lanes.1"),
    ({"lanes": [-0.08, 0.3]}, "lanes.1"),
    ({"lanes": "both"}, "lanes"),
    ({"wheels": {**SHOOTER["wheels"], "durometer": 120.0}}, "wheels.durometer"),
    ({"wheels": {**SHOOTER["wheels"], "friction": "grippy"}}, "wheels.friction"),
    ({"wheels": {"preset": "99A", "width": 0.05}}, "wheels.preset"),
    ({"wheels": {**SHOOTER["wheels"], "diameter": 0.1}}, "wheels.diameter"),
    ({"wheels": 3}, "wheels"),
    ({"hood": {"friction": 0.3, "flare_deg": 95.0}}, "hood.flare_deg"),
    ({"hood": {"friction": 0.3, "exit_angle_deg": 40.0}}, "hood.exit_angle_deg"),
    ({"air": {"preset": "default", "lift_max": -1.0}}, "air.lift_max"),
    ({"setup": "nowhere.toml"}, "setup"),
    ({"setup": 3}, "setup"),
    ({"fit": "nowhere.fit.toml", "wheels": None, "hood": None}, "fit"),
]


@pytest.mark.parametrize("shooter,where", CASES, ids=[w for _, w in CASES])
def test_a_shooter_mistake_names_its_field(shooter, where):
    with pytest.raises(ValueError) as e:
        World(shooter_cfg(shooter=shooter), None)
    assert getattr(e.value, "fields", None) == (("[shooter]", where),), str(e.value)


def test_two_beam_breaks_on_one_dio_name_the_second():
    with pytest.raises(ValueError, match="DIO 3") as e:
        World(shooter_cfg(shooter={"beam_break": [{"at": "hopper", "dio": 3}, {"at": "launcher", "dio": 3}]}), None)
    assert ("[shooter]", "beam_break.1.dio") in e.value.fields, e.value.fields


def test_a_beam_break_on_a_digital_inputs_channel_names_the_beam_break():
    cfg = shooter_cfg(shooter={"beam_break": [{"at": "hopper", "dio": 4}]})
    cfg["digital"] = [{"channel": 4, "joint": "launcher.hood"}]
    with pytest.raises(ValueError) as e:
        World(cfg, None)
    assert ("[shooter]", "beam_break.0.dio") in getattr(e.value, "fields", ()), str(e.value)
