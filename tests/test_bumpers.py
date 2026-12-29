"""Bumpers: a part.toml geom marked `bumper = true` (it touches things like a bumper, and inspection leaves it out of
the frame and the reach), the stock chassis's bumper height and its gaps (an opening in a side's bumper, so a
mechanism can deploy through it), and a ball rolling through a gap to an intake behind it."""
from __future__ import annotations

from pathlib import Path

import mujoco
import pytest

from scrimmage.inspection.measure import measure
from scrimmage.parts.assemble import ROBOT_BITS, assemble
from scrimmage.parts.model import PartError, Where, part_from_dict, part_to_dict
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


# ------------------------------------------------------------------------- the stock chassis: height and gaps

def bumper_boxes(p) -> list[tuple[tuple, tuple]]:
    """The chassis's bumper boxes as (pos, size), rounded to the micrometer, in the order built."""
    return [(tuple(round(v, 6) for v in g.pos), tuple(round(v, 6) for v in g.size))
            for g in p.bodies[0].geoms if g.bumper]


def test_the_chassis_bumpers_are_marked_and_unchanged_by_default():
    """No gaps: the four boxes as they always were (front and back W + 2b wide, the sides L long), 0.12 m tall,
    their bottom bumper_clearance up."""
    from scrimmage.parts.stock import build_stock
    p = build_stock("chassis", {}, "w")
    assert bumper_boxes(p) == [((0.39, 0.0, 0.08), (0.08, 0.86, 0.12)), ((-0.39, 0.0, 0.08), (0.08, 0.86, 0.12)),
                               ((0.0, 0.39, 0.08), (0.7, 0.08, 0.12)), ((0.0, -0.39, 0.08), (0.7, 0.08, 0.12))]


def test_bumper_height_and_clearance_set_the_bumpers_span():
    from scrimmage.parts.stock import build_stock
    p = build_stock("chassis", {"bumper_height": 0.14, "bumper_clearance": 0.05}, "w")
    assert {(round(pos[2] - s[2] / 2, 6), round(pos[2] + s[2] / 2, 6)) for pos, s in bumper_boxes(p)} == {(0.05, 0.19)}


def test_a_front_gap_splits_the_front_bumper_around_it():
    """A 0.3 m gap in the middle of the front: the front bumper (y -0.43..0.43) becomes two 0.28 m pieces, at
    y -0.43..-0.15 and 0.15..0.43; the other sides stay whole."""
    from scrimmage.parts.stock import build_stock
    p = build_stock("chassis", {"bumper_gaps": [{"side": "front", "width": 0.3}]}, "w")
    boxes = bumper_boxes(p)
    assert boxes[:2] == [((0.39, -0.29, 0.08), (0.08, 0.28, 0.12)), ((0.39, 0.29, 0.08), (0.08, 0.28, 0.12))]
    assert boxes[2:] == [((-0.39, 0.0, 0.08), (0.08, 0.86, 0.12)), ((0.0, 0.39, 0.08), (0.7, 0.08, 0.12)),
                         ((0.0, -0.39, 0.08), (0.7, 0.08, 0.12))]


def test_gaps_off_center_on_each_side_and_two_on_one_side():
    """offset is along the side from its middle: + toward the robot's left on the front and back, + toward the front
    on the left and right. A gap reaching a side's end leaves one piece; two gaps on a side leave three."""
    from scrimmage.parts.stock import build_stock
    p = build_stock("chassis", {"bumper_gaps": [
        {"side": "left", "width": 0.2, "offset": 0.25},          # x 0.15..0.35: up to the side's front end
        {"side": "back", "width": 0.1, "offset": -0.2},          # y -0.25..-0.15
        {"side": "back", "width": 0.1, "offset": 0.2}]}, "w")    # y 0.15..0.25
    boxes = bumper_boxes(p)
    assert boxes == [((0.39, 0.0, 0.08), (0.08, 0.86, 0.12)),
                     ((-0.39, -0.34, 0.08), (0.08, 0.18, 0.12)), ((-0.39, 0.0, 0.08), (0.08, 0.3, 0.12)),
                     ((-0.39, 0.34, 0.08), (0.08, 0.18, 0.12)),
                     ((-0.1, 0.39, 0.08), (0.5, 0.08, 0.12)),
                     ((0.0, -0.39, 0.08), (0.7, 0.08, 0.12))]


@pytest.mark.parametrize("gaps, message", [
    ("wide", r"bumper_gaps must be a list of gaps"),
    ([{"side": "top", "width": 0.3}], r"bumper_gaps\[0\]: side must be one of front, back, left, right, not 'top'"),
    ([{"side": "front"}], r"bumper_gaps\[0\]: missing width"),
    ([{"side": "front", "width": 0}], r"bumper_gaps\[0\]: width must be greater than 0"),
    ([{"side": "front", "width": 0.3, "offset": "left"}], r"bumper_gaps\[0\]: offset must be a number"),
    ([{"side": "front", "width": 0.3, "wide": 1}], r"bumper_gaps\[0\]: unknown key 'wide'; allowed: side, width, "
                                                   r"offset"),
    ([{"side": "front", "width": 0.3, "offset": 0.3}],
     r"bumper_gaps\[0\] reaches past the front bumper's end: the gap spans 0.15 to 0.45 m, the bumper -0.43 to "
     r"0.43 m"),
    ([{"side": "right", "width": 0.3}, {"side": "right", "width": 0.2, "offset": 0.2}],
     r"bumper_gaps\[1\] overlaps bumper_gaps\[0\] on the right bumper"),
])
def test_a_gap_that_is_wrong_or_doesnt_fit_names_the_gap(gaps, message):
    from scrimmage.parts.stock import build_stock
    with pytest.raises(PartError, match=message) as e:
        build_stock("chassis", {"bumper_gaps": gaps}, Where("parts[0] 'drive'", "drive"))
    assert e.value.fields == (("drive", "param:bumper_gaps"),)      # the Robot tab shows it on the gaps' field


def test_a_gap_is_a_real_opening_in_the_model(tmp_path):
    """The assembled robot has no bumper geom where the gap is: nothing of the robot is at the front face's middle,
    below the frame, so a ball can roll in."""
    b = assemble({"part": [{"name": "drive", "stock": "chassis", "bumper_gaps": [{"side": "front", "width": 0.3}]}]},
                 tmp_path)
    m = b.model
    front = [n for n in b.bumper_geoms if abs(float(m.geom_pos[m.geom(n).id][0]) - 0.39) < 1e-6]
    assert len(front) == 2
    assert sorted(round(float(m.geom_pos[m.geom(n).id][1]), 6) for n in front) == [-0.29, 0.29]


# ------------------------------------------------------------------------------- a range intake behind a gap

def gap_intake_world(gaps):
    """The ball-path fixture robot (tests/range_fixtures.py: the kitbot chassis, its front bumper's face 0.41 m ahead
    of its center, the frame's front edge 0.33 m) with its intake zone inside the frame, x 0.22 to 0.30 m, and its
    frame plate raised (frame_height 0.2: the plate's bottom 0.18 m up, above a 0.15 m ball), so a ball that gets
    past the bumpers can roll under the frame to the zone. `gaps`: the chassis's bumper_gaps."""
    from range_fixtures import shooter_cfg
    cfg = shooter_cfg(shooter={"intake": {"part": "intake", "at": "drive.center", "pos": [0.26, 0.0, 0.08],
                                          "size": [0.08, 0.30, 0.16], "rate": 8.0}})
    cfg["part"][0].update(frame_height=0.2, bumper_gaps=gaps)
    return World(cfg, None)


def drive_at_a_ball(w) -> int:
    """Put a spare ball 0.3 m ahead of the front bumper's middle and drive into it for 0.8 s with the intake running
    inward (the bumper meets it at about 0.3 s; by 0.8 s the robot has driven 1.2 m, short of the 2026 field's
    elements ahead of it); the ball's index."""
    import math
    import numpy as np
    from range_fixtures import drive
    from scrimmage.testrange.build import BALL_BITS
    i = w.parts.layout.n_floor
    x, y, yaw = w.robot_pose()
    body = w.data.xpos[w.model.body("drive.chassis").id]
    ahead = 0.41 + 0.075 + 0.3
    w.test_range.balls.put(i, np.array([body[0] + ahead * math.cos(yaw), body[1] + ahead * math.sin(yaw), 0.075]),
                           BALL_BITS)
    drive(w, 0.8, p0=0.5, p1=-0.5, p7=0.5)
    return i


def test_an_intake_inside_the_frame_collects_a_ball_through_a_front_gap():
    from scrimmage.testrange.balls import BallState
    w = gap_intake_world([{"side": "front", "width": 0.36}])
    i = drive_at_a_ball(w)
    assert w.test_range.balls.state[i] == BallState.ROBOT and w.test_range.ball_path.held() == 1


def test_without_the_gap_the_bumper_stops_the_ball_before_the_intake():
    """The same robot with its front bumper whole: the ball is pushed along ahead of the bumper, never reaching the
    zone behind it."""
    from scrimmage.testrange.balls import BallState
    w = gap_intake_world([])
    i = drive_at_a_ball(w)
    assert w.test_range.balls.state[i] == BallState.FIELD and w.test_range.ball_path.held() == 0
    import math
    import numpy as np
    x, y, yaw = w.robot_pose()
    rel = w.test_range.balls.positions()[i][:2] - w.data.xpos[w.model.body("drive.chassis").id][:2]
    ahead = float(rel @ np.array([math.cos(yaw), math.sin(yaw)]))
    assert ahead > 0.41 + 0.07                      # still in front of the bumper's face


def test_gaps_as_long_as_each_side_take_the_chassis_bumpers_away():
    """docs/part-tab.md's advice for a CAD robot with its own bumpers on the stock chassis."""
    from scrimmage.parts.stock import build_stock
    p = build_stock("chassis", {"bumper_gaps": [{"side": "front", "width": 0.86}, {"side": "back", "width": 0.86},
                                                {"side": "left", "width": 0.7}, {"side": "right", "width": 0.7}]}, "w")
    assert bumper_boxes(p) == []
