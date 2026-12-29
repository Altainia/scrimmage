"""Bumpers: a part.toml geom marked `bumper = true` (it touches things like a bumper, and inspection leaves it out of
the frame and the reach), the stock chassis's bumper height and its gaps (an opening in a side's bumper, so a
mechanism can deploy through it), and a ball rolling through a gap to an intake behind it."""
from __future__ import annotations

from pathlib import Path

import mujoco
import pytest

from scrimmage.inspection.measure import measure
from scrimmage.parts.assemble import ROBOT_BITS, assemble
from scrimmage.parts.model import PartError, part_from_dict, part_to_dict
from scrimmage.world import World

TESTS = Path(__file__).parent


def write_part(tmp_path, text, name="p"):
    d = tmp_path / name
    d.mkdir(exist_ok=True)
    (d / "part.toml").write_text(f'[part]\nname = "{name}"\nformat = 1\n' + text)
    return d


def chassis_and(tmp_path, text, **entry) -> dict:
    """A config: the stock chassis (0.7 m square frame, 0.08 m bumpers) and the part at tmp_path/p on its top."""
    write_part(tmp_path, text)
    return {"part": [{"name": "drive", "stock": "chassis"}, {"name": "p", "path": "p", "attach": "drive.top", **entry}]}


# ------------------------------------------------------------------------------- a part.toml geom marked bumper

BUMPER_PART = ('[[body]]\nname = "plate"\nmass = 1\n'
               'geom = [{ box = [0.1, 0.1, 0.02] },\n'
               '        { box = [0.1, 0.7, 0.12], pos = [0.45, 0, -0.06], bumper = true }]\n')


def test_a_bumper_geom_is_read_kept_and_written_back():
    p = part_from_dict({"part": {"name": "p"}, "body": [{"name": "b", "mass": 1, "geom": [
        {"box": [0.1, 0.1, 0.1], "bumper": True}, {"box": [0.1, 0.1, 0.1]}]}]}, "part.toml", None)
    assert [g.bumper for g in p.bodies[0].geoms] == [True, False]
    out = part_to_dict(p)["body"][0]["geom"]
    assert out[0]["bumper"] is True and "bumper" not in out[1]


@pytest.mark.parametrize("geom, message", [
    ({"box": [0.1, 0.1, 0.1], "bumper": "yes"}, r"bumper must be true or false"),
    ({"cylinder": [0.05, 0.03], "bumper": True, "tread": True}, r"a geom is a bumper or a wheel's tread, not both"),
])
def test_bad_bumper_settings_say_what_is_wrong(geom, message):
    with pytest.raises(PartError, match=message):
        part_from_dict({"part": {"name": "p"}, "body": [{"name": "b", "mass": 1, "geom": [geom]}]}, "part.toml", None)


def test_an_unnamed_bumper_geom_is_named_by_its_body_and_index_and_a_clash_is_refused():
    with pytest.raises(PartError, match=r"geom name 'b.bumper0' is the name of body 'b''s bumper geom 0"):
        part_from_dict({"part": {"name": "p"}, "body": [{"name": "b", "mass": 1, "geom": [
            {"box": [0.1, 0.1, 0.1], "bumper": True}, {"box": [0.1, 0.1, 0.1], "name": "b.bumper0"}]}]},
            "part.toml", None)


def test_a_bumper_geom_collides_like_a_bumper_and_is_listed(tmp_path):
    """It is in Built.bumper_geoms by its full name, touches the field (the robot's contact bits) and has the stock
    bumpers' low friction (0.3, fabric) unless it gives its own."""
    b = assemble(chassis_and(tmp_path, BUMPER_PART), tmp_path)
    m = b.model
    assert "p.plate.bumper1" in b.bumper_geoms
    g = m.geom("p.plate.bumper1")
    assert (int(m.geom_contype[g.id]), int(m.geom_conaffinity[g.id])) == (ROBOT_BITS["contype"],
                                                                           ROBOT_BITS["conaffinity"])
    assert float(m.geom_friction[g.id][0]) == pytest.approx(0.3)
    # the stock chassis's four bumpers are bumpers too, by their names
    assert {"drive.chassis.bumper1", "drive.chassis.bumper2", "drive.chassis.bumper3",
            "drive.chassis.bumper4"} <= set(b.bumper_geoms)
    own = assemble(chassis_and(tmp_path, BUMPER_PART.replace("bumper = true", "bumper = true, friction = 0.8")),
                   tmp_path)
    assert float(own.model.geom_friction[own.model.geom("p.plate.bumper1").id][0]) == pytest.approx(0.8)


def test_inspection_leaves_a_marked_bumper_out_of_the_reach(tmp_path):
    """A box reaching 0.15 m past the frame's front (0.35 m) is reach; marked bumper = true it isn't (R102: the robot
    may extend outside the frame perimeter with its BUMPERS)."""
    plain = World(chassis_and(tmp_path, BUMPER_PART.replace(", bumper = true", "")), cfg_dir=tmp_path)
    assert measure(plain).reach == pytest.approx(0.15, abs=0.01)
    marked = World(chassis_and(tmp_path, BUMPER_PART), cfg_dir=tmp_path)
    assert measure(marked).reach < 0.02


def test_inspection_leaves_marked_bumpers_out_of_a_frame_without_a_plate(tmp_path):
    """A robot whose root has no box measures its frame as the outline of all its geoms: bumpers aren't in it."""
    text = ('[[body]]\nname = "frame"\nmass = 20\n'
            'geom = [{ cylinder = [0.3, 0.05], pos = [0, 0, 0.1] },\n'
            '        { capsule = [0.05, 0.8], rot = [90, 0, 0], pos = [0.4, 0, 0.1], bumper = true }]\n')
    write_part(tmp_path, text, "root")
    cfg = {"part": [{"name": "r", "path": "root"}]}
    m = measure(World(cfg, cfg_dir=tmp_path))
    assert not m.frame_plate
    assert m.perimeter == pytest.approx(4 * 0.6, abs=1e-6)
