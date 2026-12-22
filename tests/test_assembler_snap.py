"""Snap (scrimmage/assembler/snap.py): one Bench idea's inlet or outlet box moved onto another's, or onto the
[shooter.intake] zone, by changing only the idea's pos."""

import tomllib
from pathlib import Path

import mujoco
import numpy as np
import pytest
import tomlkit

from assembler_idea_fixtures import with_two_ideas, write_idea_robot
from scrimmage.assembler import snap
from scrimmage.world import World


def world_of(text: str, folder: Path) -> World:
    return World(tomllib.loads(text), folder)


def part_of(text: str, name: str) -> dict:
    return next(p for p in tomllib.loads(text)["part"] if p["name"] == name)


def with_part(text: str, name: str, **keys) -> str:
    doc = tomlkit.parse(text)
    p = next(p for p in doc["part"] if p["name"] == name)
    for k, v in keys.items():
        p[k] = v
    return tomlkit.dumps(doc)


def world_center(w: World, part: str, kind: str, box: str) -> np.ndarray:
    m = w.model
    d = mujoco.MjData(m)
    mujoco.mj_kinematics(m, d)
    inst = next(i for i in w.parts.instances if i.name == part)
    boxes = inst.part.idea_parts.inlet_boxes if kind == "inlet" else inst.part.idea_parts.outlet_boxes
    lo, hi = boxes[box]
    f = m.body(f"{part}.frame").id
    return d.xpos[f] + d.xmat[f].reshape(3, 3) @ ((np.asarray(lo) + np.asarray(hi)) / 2.0)


def zone_center(w: World) -> np.ndarray:
    m = w.model
    d = mujoco.MjData(m)
    mujoco.mj_kinematics(m, d)
    z = w.test_range.shooter_config.intake
    b = m.body(z.body).id
    return d.xpos[b] + d.xmat[b].reshape(3, 3) @ np.asarray(z.center)


@pytest.fixture
def two(tmp_path):
    cfg = write_idea_robot(tmp_path / "r", shooter=True)
    return with_two_ideas(cfg), cfg.parent


def test_snap_puts_my_outlet_on_their_inlet_with_rotation(two):
    text, folder = two
    w = world_of(text, folder)
    before = world_center(w, "launch", "inlet", "feed")
    pos = snap.snapped_pos(w, part_of(text, "tray"), ("outlet", "out"),
                           {"part": "launch", "kind": "inlet", "box": "feed"})
    text2 = with_part(text, "tray", pos=pos)
    w2 = world_of(text2, folder)
    assert np.allclose(world_center(w2, "tray", "outlet", "out"), world_center(w2, "launch", "inlet", "feed"),
                       atol=1e-5)
    assert np.allclose(world_center(w2, "launch", "inlet", "feed"), before, atol=1e-9)
    assert part_of(text2, "tray")["rot"] == [0, 0, 30]
    assert part_of(text2, "tray")["attach"] == "drive.top"
    assert all(round(v, 6) == v for v in pos)


def test_snap_puts_my_inlet_on_their_outlet_on_a_rotated_mount(two):
    """launch hangs on a pitched arm and is turned on it: its inlet goes onto tray's outlet."""
    text, folder = two
    w = world_of(text, folder)
    pos = snap.snapped_pos(w, part_of(text, "launch"), ("inlet", "feed"),
                           {"part": "tray", "kind": "outlet", "box": "out"})
    w2 = world_of(with_part(text, "launch", pos=pos), folder)
    assert np.allclose(world_center(w2, "launch", "inlet", "feed"), world_center(w2, "tray", "outlet", "out"),
                       atol=1e-5)


def test_snap_to_the_intake_zone_puts_my_inlet_on_its_center(two):
    text, folder = two
    w = world_of(text, folder)
    targets = snap.targets(w, "tray")
    zone = next(t for t in targets if t["part"] is None)
    assert zone["kind"] == "outlet" and zone["box"] == "intake"
    pos = snap.snapped_pos(w, part_of(text, "tray"), ("inlet", "feed"), zone)
    w2 = world_of(with_part(text, "tray", pos=pos), folder)
    assert np.allclose(world_center(w2, "tray", "inlet", "feed"), zone_center(w2), atol=1e-5)


def test_targets_are_the_other_ideas_boxes_and_the_zone(two):
    text, folder = two
    w = world_of(text, folder)
    got = [(t["part"], t["kind"], t["box"]) for t in snap.targets(w, "tray")]
    assert got == [("launch", "inlet", "feed"), ("launch", "outlet", "out"), (None, "outlet", "intake")]
    assert all(isinstance(t["label"], str) and t["label"] for t in snap.targets(w, "tray"))


def test_a_target_on_a_part_hanging_on_me_is_refused(two):
    text, folder = two
    text = with_part(text, "launch", attach="tray.frame", pos=[0.3, 0.0, 0.1], rot=[0.0, 0.0, 0.0])
    w = world_of(text, folder)
    assert all(t["part"] != "launch" for t in snap.targets(w, "tray"))
    assert all(t["part"] != "tray" for t in snap.targets(w, "tray"))
    with pytest.raises(ValueError, match="launch"):
        snap.snapped_pos(w, part_of(text, "tray"), ("outlet", "out"),
                         {"part": "launch", "kind": "inlet", "box": "feed"})
    with pytest.raises(ValueError):
        snap.snapped_pos(w, part_of(text, "tray"), ("inlet", "feed"),
                         {"part": "tray", "kind": "outlet", "box": "out"})


def test_snap_refuses_a_box_that_doesnt_meet_the_target(two):
    """An inlet goes on an outlet and an outlet on an inlet; a box the idea doesn't have is refused by name."""
    text, folder = two
    w = world_of(text, folder)
    with pytest.raises(ValueError, match="inlet"):
        snap.snapped_pos(w, part_of(text, "tray"), ("inlet", "feed"),
                         {"part": "launch", "kind": "inlet", "box": "feed"})
    with pytest.raises(ValueError, match="nope"):
        snap.snapped_pos(w, part_of(text, "tray"), ("outlet", "nope"),
                         {"part": "launch", "kind": "inlet", "box": "feed"})
    with pytest.raises(ValueError, match="nope"):
        snap.snapped_pos(w, part_of(text, "tray"), ("outlet", "out"),
                         {"part": "launch", "kind": "inlet", "box": "nope"})


def test_no_zone_target_without_a_shooter_intake(tmp_path):
    cfg = write_idea_robot(tmp_path / "r")
    text = with_two_ideas(cfg)
    w = world_of(text, cfg.parent)
    assert all(t["part"] is not None for t in snap.targets(w, "tray"))
    with pytest.raises(ValueError):
        snap.snapped_pos(w, part_of(text, "tray"), ("inlet", "feed"),
                         {"part": None, "kind": "outlet", "box": "intake"})
