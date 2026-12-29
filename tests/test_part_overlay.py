"""The plugin overlay (scrimmage-edits.toml): edits that survive a re-export of the part folder."""

import importlib
import shutil
import sys
import tomllib
from pathlib import Path

import numpy as np
import pytest

from scrimmage.bench.cad import write_obj
from scrimmage.parts.model import PartError, load_part, part_from_dict, part_to_dict

ADDON = Path(__file__).resolve().parent.parent / "freecad" / "Scrimmage"

PART = """
[part]
name = "arm"
format = 1

[[body]]
name = "base"
mass = 2.0
geom = [{ box = [0.2, 0.2, 0.1] }]

[[body]]
name = "arm"
parent = "base"
mass = 1.0
com = [0.1, 0, 0]
inertia = [0.01, 0.02, 0.03]
geom = [{ mesh = "meshes/arm.obj", collide = false }]
joint = { name = "pivot", hinge = "y", range = [-90, 90] }

[[body]]
name = "wrist"
parent = "arm"
mass = 0.5
geom = [{ box = [0.05, 0.05, 0.05] }]
"""


def cuboid(lx, ly, lz):
    """A closed box mesh from (0,0,0) to (lx,ly,lz): (vertices, triangles)."""
    v = np.array([[x, y, z] for x in (0, lx) for y in (0, ly) for z in (0, lz)], dtype=float)
    f = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1],
                  [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
    return v, f


@pytest.fixture
def folder(tmp_path):
    d = tmp_path / "arm"
    (d / "meshes").mkdir(parents=True)
    (d / "part.toml").write_text(PART)
    write_obj(d / "meshes" / "arm.obj", *cuboid(0.4, 0.1, 0.05))
    return d


def edit(folder, text):
    (folder / "scrimmage-edits.toml").write_text(text)
    part = load_part(folder)
    return part, part.warnings


def body(part, name):
    return next(b for b in part.bodies if b.name == name)


def test_no_overlay_is_unchanged(folder):
    raw = tomllib.loads((folder / "part.toml").read_text())
    assert part_to_dict(load_part(folder)) == part_to_dict(part_from_dict(raw, "x", folder))


def test_overlay_changes_mass_and_joint_range(folder):
    part, w = edit(folder, "[body.arm]\nmass = 3.0\n[body.arm.joint]\nrange = [-10, 45]\ndamping = 0.5\n"
                           "frictionloss = 0.1\nspring = { stiffness = 2.0, rest = 5.0 }\n")
    a = body(part, "arm")
    assert w == [] and a.mass == 3.0 and a.joint.range == (-10, 45) and a.joint.damping == 0.5
    assert a.joint.frictionloss == 0.1 and a.joint.spring == (2.0, 5.0)
    assert a.com == (0.1, 0, 0) and a.inertia == pytest.approx((0.03, 0.06, 0.09))     # scaled by 3
    assert body(part, "base").mass == 2.0


def test_mass_without_inertia_just_sets_mass(folder):
    part, _ = edit(folder, "[body.base]\nmass = 5.0\n")
    assert body(part, "base").mass == 5.0 and body(part, "base").inertia is None


def test_missing_body_warns_not_errors(folder):
    part, w = edit(folder, "[body.hook_B]\nmass = 1.0\n[body.arm]\nmass = 4.0\n")
    assert w == ["scrimmage-edits.toml: body hook_B is no longer in the part; its edits were dropped"]
    assert body(part, "arm").mass == 4.0


def test_total_mass_scales_the_bodies_not_set(folder):
    part, _ = edit(folder, "total_mass = 10.0\n[body.base]\nmass = 4.0\n")
    assert body(part, "base").mass == 4.0
    assert body(part, "arm").mass == pytest.approx(6.0 * 1.0 / 1.5)
    assert body(part, "wrist").mass == pytest.approx(6.0 * 0.5 / 1.5)
    assert body(part, "arm").inertia == pytest.approx((0.04, 0.08, 0.12))


def test_added_slots_and_mounts(folder):
    part, _ = edit(folder, '[[motor]]\nslot = "pivot"\njoint = "pivot"\nmotor = "KrakenX60"\ngearing = 50\n'
                           '[[encoder]]\nslot = "enc"\njoint = "pivot"\n[[gyro]]\nslot = "gyro"\nbody = "base"\n'
                           '[[mount]]\nname = "tip"\nbody = "wrist"\npos = [0.1, 0, 0]\n')
    assert [m.slot for m in part.motors] == ["pivot"] and part.motors[0].gearing == 50
    assert [e.slot for e in part.encoders] == ["enc"] and [g.slot for g in part.gyros] == ["gyro"]
    assert part.mounts[0].name == "tip" and part.mounts[0].pos == (0.1, 0, 0)


def test_collision_none_and_simple(folder):
    part, _ = edit(folder, '[body.base]\ncollision = "none"\n[body.arm]\ncollision = "simple"\n')
    assert not any(g.collide for g in body(part, "base").geoms)
    colliding = [g for g in body(part, "arm").geoms if g.collide]
    assert len(colliding) == 1 and colliding[0].shape == "box"
    assert sorted(colliding[0].size) == pytest.approx([0.05, 0.1, 0.4])
    assert colliding[0].pos == pytest.approx((0.2, 0.05, 0.025))
    assert any(g.shape == "mesh" and not g.collide for g in body(part, "arm").geoms)    # the looks stay


def test_collision_wheel_about_the_hinge(folder):
    part, _ = edit(folder, '[body.arm]\ncollision = "wheel"\n')
    (g,) = [g for g in body(part, "arm").geoms if g.collide]
    assert g.shape == "cylinder" and g.friction == 1.2 and g.condim == 4
    assert g.axis == "y" or g.rot != (0, 0, 0)
    assert g.size[0] == pytest.approx(np.hypot(0.4, 0.05)) and g.size[1] == pytest.approx(0.1)


def test_collision_wheel_needs_a_hinge(folder):
    text = (folder / "part.toml").read_text().replace("geom = [{ box = [0.05, 0.05, 0.05] }]",
                                                      'geom = [{ mesh = "meshes/arm.obj", collide = false }]')
    (folder / "part.toml").write_text(text)
    part, w = edit(folder, '[body.wrist]\ncollision = "wheel"\n')
    assert any("wrist" in x and "hinge" in x for x in w)
    assert [g.shape for g in body(part, "wrist").geoms if g.collide] == ["box"]


def test_collision_without_a_mesh_warns_and_stays(folder):
    part, w = edit(folder, '[body.base]\ncollision = "simple"\n')
    assert any("base" in x and "no mesh" in x for x in w)
    assert body(part, "base").geoms[0].size == (0.2, 0.2, 0.1)


def test_collision_shaped_uses_convex_pieces(folder):
    part, w = edit(folder, '[body.arm]\ncollision = "shaped"\n')
    colliding = [g for g in body(part, "arm").geoms if g.collide]
    assert w == [] and colliding and all(g.shape == "mesh" and g.size.startswith("meshes/_overlay/")
                                         and (folder / g.size).is_file() for g in colliding)
    stamp = {p: p.stat().st_mtime_ns for p in (folder / "meshes" / "_overlay").iterdir()}
    again = [g.size for g in body(load_part(folder), "arm").geoms if g.collide]      # reused, not split again
    assert again == [g.size for g in colliding]
    assert stamp == {p: p.stat().st_mtime_ns for p in (folder / "meshes" / "_overlay").iterdir()}


def test_total_mass_with_every_body_set_is_ignored_with_a_note(folder):
    _, w = edit(folder, "total_mass = 9.0\n[body.base]\nmass = 1\n[body.arm]\nmass = 1\n[body.wrist]\nmass = 1\n")
    assert any("total_mass was ignored" in x for x in w)


def test_overlay_notes_reach_world_warnings(folder, tmp_path):
    from scrimmage.world import World
    (folder / "scrimmage-edits.toml").write_text("[body.hook_B]\nmass = 1.0\n")
    w = World({"part": [{"name": "arm", "path": "arm"}]}, folder.parent)
    assert any("arm: scrimmage-edits.toml: body hook_B is no longer in the part; its edits were dropped" in x
               for x in w.warnings)


def test_bad_collision_word_is_a_part_error(folder):
    (folder / "scrimmage-edits.toml").write_text('[body.arm]\ncollision = "round"\n')
    with pytest.raises(PartError, match="collision"):
        load_part(folder)


def test_unknown_key_is_a_part_error(folder):
    (folder / "scrimmage-edits.toml").write_text('[body.arm]\nmas = 1\n')
    with pytest.raises(PartError, match="mas"):
        load_part(folder)


def addon_module(name):
    sys.path.insert(0, str(ADDON))
    try:
        return importlib.import_module(name)
    finally:
        sys.path.remove(str(ADDON))


def test_install_keeps_the_overlay(tmp_path):
    export = addon_module("scrimmage_part.export")
    out, tmp = tmp_path / "x", tmp_path / ".x.tmp"
    out.mkdir()
    tmp.mkdir()
    (out / "part.toml").write_text("old")
    (out / "scrimmage-edits.toml").write_text("[body.a]\nmass = 1\n")
    (tmp / "part.toml").write_text("new")
    export._install(str(tmp), str(out))
    assert (out / "part.toml").read_text() == "new"
    assert (out / "scrimmage-edits.toml").read_text() == "[body.a]\nmass = 1\n"
    assert [p.name for p in tmp_path.iterdir()] == ["x"]


def test_install_without_an_overlay_adds_none(tmp_path):
    export = addon_module("scrimmage_part.export")
    out, tmp = tmp_path / "x", tmp_path / ".x.tmp"
    out.mkdir()
    tmp.mkdir()
    (out / "part.toml").write_text("old")
    (tmp / "part.toml").write_text("new")
    export._install(str(tmp), str(out))
    assert sorted(p.name for p in out.iterdir()) == ["part.toml"]


def test_overlay_stiffens_a_joints_stops(folder):
    """The Part tab's Stops picker in plugin mode: the overlay's limit_solref reaches the part's joint."""
    part, w = edit(folder, "[body.arm.joint]\nrange = [-10, 45]\nlimit_solref = [0.004, 1.0]\n")
    assert w == [] and body(part, "arm").joint.limit_solref == (0.004, 1.0)


# ---------------------------------------------------------------- drive wheels (treads)

WHEELS = """
[[body]]
name = "drive"
parent = "base"
mass = 0.3
geom = [{ mesh = "meshes/arm.obj", collide = false },
        { cylinder = [0.05, 0.04], axis = "y", friction = 0.9, condim = 4, tread = true }]
joint = { name = "drive_axle", hinge = "y" }

[[body]]
name = "roller"
parent = "base"
mass = 0.2
geom = [{ mesh = "meshes/arm.obj", collide = false },
        { cylinder = [0.03, 0.3], axis = "y", friction = 1.2, condim = 4, name = "roller_tire" }]
joint = { name = "roller_axle", hinge = "y" }
"""


@pytest.fixture
def wheels(folder):
    """The arm folder with two plugin wheels: `drive`, a tread (it rests on the floor), and `roller`, not one."""
    (folder / "part.toml").write_text(PART + WHEELS)
    return folder


def cylinders(part, name):
    return [g for g in body(part, name).geoms if g.collide and g.shape == "cylinder"]


def test_tread_edits_set_and_clear_a_wheels_tread(wheels):
    part, w = edit(wheels, "[body.drive]\ntread = false\n[body.roller]\ntread = true\n")
    assert w == []
    (d,), (r,) = cylinders(part, "drive"), cylinders(part, "roller")
    assert not d.tread and d.friction == 0.9                    # only the tread mark changes
    assert r.tread and r.name is None and r.friction == 1.2     # a tread is named <body>.tread<i>: its name goes
    assert not any(g.tread for g in body(part, "roller").geoms if not g.collide)


def test_no_tread_edit_keeps_the_plugins_treads(wheels):
    part, _ = edit(wheels, "[body.drive]\nmass = 0.4\n")
    assert [g.tread for g in cylinders(part, "drive")] == [True]
    assert [g.tread for g in cylinders(part, "roller")] == [False]


def test_a_tread_edit_on_a_body_with_no_wheel_cylinder_warns_and_is_ignored(wheels):
    part, w = edit(wheels, "[body.base]\ntread = true\n")
    assert w == ["scrimmage-edits.toml: body base has no wheel cylinder (one that touches things), so tread was "
                 "ignored; set it to touch things as a wheel first"]
    assert not any(g.tread for g in body(part, "base").geoms)


def test_a_tread_edit_must_be_true_or_false(wheels):
    (wheels / "scrimmage-edits.toml").write_text('[body.drive]\ntread = "yes"\n')
    with pytest.raises(PartError, match="tread"):
        load_part(wheels)


def test_a_wheel_refit_keeps_the_plugins_tread_unless_tread_is_set(wheels):
    part, _ = edit(wheels, '[body.drive]\ncollision = "wheel"\n[body.roller]\ncollision = "wheel"\n')
    (d,), (r,) = cylinders(part, "drive"), cylinders(part, "roller")
    assert d.tread and not r.tread
    assert d.size[1] == pytest.approx(0.1)                      # refitted to the mesh, not the plugin's cylinder
    part, _ = edit(wheels, '[body.drive]\ncollision = "wheel"\ntread = false\n'
                           '[body.arm]\ncollision = "wheel"\ntread = true\n')
    assert [g.tread for g in cylinders(part, "drive")] == [False]
    assert [g.tread for g in cylinders(part, "arm")] == [True]  # the plugin made no wheel of it: it's set here


def test_a_tread_mark_drops_a_bumper_or_frame_mark_on_the_cylinder(wheels):
    text = (wheels / "part.toml").read_text().replace('name = "roller_tire"', "frame = true")
    (wheels / "part.toml").write_text(text)
    part, w = edit(wheels, "[body.roller]\ntread = true\n")
    (r,) = cylinders(part, "roller")
    assert w == [] and r.tread and not r.frame and not r.bumper


def test_the_freecad_addons_floor_rule_is_cad_builds():
    """The add-on doesn't import scrimmage, so it keeps its own copy of the CAD import's drive wheel rule
    (cad/build.py on_floor): the same constants, and the same answer on wheels flat, raised, tilted and upright."""
    from scrimmage.cad import build
    from scrimmage.parts.model import Geom
    export = addon_module("scrimmage_part.export")
    assert export.FLOOR_TOUCH == build.FLOOR_TOUCH and export.FLAT_AXLE == build.FLAT_AXLE
    cases = [((0, 1, 0), 0.0508), ((0, 1, 0), 0.0508 + 0.006), ((0, 1, 0), 0.0508 + 0.007), ((0, 1, 0), 0.0),
             ((0, 1, 0.2), 0.055), ((0, 1, 0.3), 0.06), ((0, 0, 1), 0.02), ((1, 0, 0), 0.2)]
    for axis, z in cases:
        g = Geom("cylinder", (0.0508, 0.04))
        want = build.on_floor(g, axis, (0.0, 0.0, z))
        assert export.on_floor(axis, z, 0.0508, 0.04) == want, (axis, z)
    assert [export.on_floor(a, z, 0.0508, 0.04) for a, z in cases] == [True, True, False, True, True, False, False,
                                                                       False]


def test_the_freecad_panels_contact_marks_include_bumper_and_frame():
    """The panel's Contact choice lists export.CONTACT after its blank (panel.py needs the GUI to import)."""
    export = addon_module("scrimmage_part.export")
    assert export.CONTACT == ("wheel", "collide", "bumper", "frame")
    assert "exporter.CONTACT" in (ADDON / "scrimmage_part" / "panel.py").read_text()


# ---------------------------------------------------------------- bumpers and the frame

MARKED = """
[[body]]
name = "bump"
parent = "base"
mass = 0.4
geom = [{ mesh = "meshes/arm.obj", collide = false, bumper = true }, { box = [0.4, 0.1, 0.05], bumper = true }]
joint = { name = "bump_slide", slide = "x" }
"""

# what the FreeCAD add-on writes for a whole-robot Assembly's root body: its look (the unmarked pieces), the bumper
# pieces' look and box, and two frame rails' boxes (marks are per component, so one body holds all three kinds)
ROBOT = """
[part]
name = "robot"
format = 1

[[body]]
name = "chassis"
mass = 20.0
geom = [{ mesh = "meshes/chassis.obj", collide = false },
        { mesh = "meshes/chassis.bumper.obj", collide = false, bumper = true },
        { box = [0.8, 0.1, 0.1], pos = [0, 0.45, 0.1], bumper = true },
        { box = [0.7, 0.05, 0.05], pos = [0, 0.3, 0.05], frame = true },
        { box = [0.7, 0.05, 0.05], pos = [0, -0.3, 0.05], frame = true }]
"""


@pytest.fixture
def marked(folder):
    """The arm folder with `bump`, a body the plugin made a bumper (its look and its box marked)."""
    (folder / "part.toml").write_text(PART + MARKED)
    return folder


@pytest.fixture
def robot(tmp_path):
    d = tmp_path / "robot"
    (d / "meshes").mkdir(parents=True)
    (d / "part.toml").write_text(ROBOT)
    write_obj(d / "meshes" / "chassis.obj", *cuboid(0.7, 0.6, 0.1))
    write_obj(d / "meshes" / "chassis.bumper.obj", *cuboid(0.8, 0.1, 0.1))
    return d


def marks(part, name):
    return [(g.shape, g.collide, g.bumper, g.frame) for g in body(part, name).geoms]


PLUGIN_MARKS = [("mesh", False, False, False), ("mesh", False, True, False), ("box", True, True, False),
                ("box", True, False, True), ("box", True, False, True)]


def test_unset_keys_keep_the_plugins_marks_geom_by_geom(robot):
    """A body the plugin marked both ways piece by piece always loads, and with no bumper or frame key its marks stay
    exactly, a collision refit included: the refit fits only the unmarked look and replaces only unmarked colliding
    geoms."""
    part, w = edit(robot, "[body.chassis]\nmass = 21.0\n")
    assert w == [] and marks(part, "chassis") == PLUGIN_MARKS
    part, w = edit(robot, '[body.chassis]\ncollision = "simple"\n')
    assert w == [] and marks(part, "chassis") == PLUGIN_MARKS + [("box", True, False, False)]
    assert sorted(body(part, "chassis").geoms[-1].size) == pytest.approx([0.1, 0.6, 0.7])    # chassis.obj only
    part, w = edit(robot, '[body.chassis]\ncollision = "none"\n')
    assert w == [] and marks(part, "chassis") == PLUGIN_MARKS


def test_frame_or_bumper_false_clears_only_that_mark(robot):
    part, w = edit(robot, "[body.chassis]\nframe = false\n")
    assert w == [] and marks(part, "chassis") == PLUGIN_MARKS[:3] + [("box", True, False, False)] * 2
    part, w = edit(robot, "[body.chassis]\nbumper = false\n")       # its look too: every geom carrying it
    assert w == [] and marks(part, "chassis") == ([PLUGIN_MARKS[0]] * 2 + [("box", True, False, False)]
                                                  + PLUGIN_MARKS[3:])


def test_bumper_or_frame_true_marks_the_unmarked_colliding_geoms(robot):
    part, w = edit(robot, "[body.chassis]\nbumper = true\nframe = false\n")
    assert w == [] and marks(part, "chassis") == PLUGIN_MARKS[:2] + [("box", True, True, False)] * 3
    part, w = edit(robot, "[body.chassis]\nframe = true\nbumper = false\n")
    assert w == [] and marks(part, "chassis") == [PLUGIN_MARKS[0]] * 2 + [("box", True, False, True)] * 3
    # set true, a mark leaves the geoms carrying the other alone (a bumper never joins the frame perimeter)
    part, w = edit(robot, "[body.chassis]\nframe = true\n")
    assert w == [] and marks(part, "chassis") == PLUGIN_MARKS


def test_a_marked_body_that_only_shows_touches_as_a_simple_box(marked):
    part, w = edit(marked, "[body.base]\nbumper = true\n[body.arm]\nbumper = true\n")
    assert w == []
    assert marks(part, "base") == [("box", True, True, False)]
    assert marks(part, "arm") == [("mesh", False, False, False), ("box", True, True, False)]
    assert sorted(body(part, "arm").geoms[1].size) == pytest.approx([0.05, 0.1, 0.4])   # fitted to its mesh


def test_a_frame_key_on_a_body_other_than_the_first_warns(marked):
    part, w = edit(marked, "[body.base]\nframe = true\n[body.wrist]\nframe = true\n")
    assert [g.frame for g in body(part, "base").geoms] == [True]
    assert w == ["scrimmage-edits.toml: body wrist is marked as the frame, but it isn't the part's first body, base, "
                 "and inspection measures the frame on the robot's own body only: take frame off it, or mark the frame "
                 "on base"]


def test_the_overlay_setting_a_body_a_bumper_and_the_frame_is_an_error(marked):
    (marked / "scrimmage-edits.toml").write_text("[body.base]\nbumper = true\nframe = true\n")
    with pytest.raises(PartError, match="bumper or the frame"):
        load_part(marked)
    part, w = edit(marked, "[body.bump]\nframe = true\n")        # the plugin's bumper stays a bumper
    assert marks(part, "bump") == [("mesh", False, True, False), ("box", True, True, False)]
    assert len(w) == 1 and "body bump is marked as the frame, but it isn't the part's first body" in w[0]
    (marked / "scrimmage-edits.toml").write_text('[body.base]\nbumper = "yes"\n')
    with pytest.raises(PartError, match="bumper must be true or false"):
        load_part(marked)


def test_a_collision_refit_keeps_the_plugins_bumper_geoms(marked):
    part, w = edit(marked, '[body.bump]\ncollision = "none"\n')
    assert w == [] and marks(part, "bump") == [("mesh", False, True, False), ("box", True, True, False)]


def test_a_wheel_cant_be_marked_a_bumper_or_the_frame(wheels):
    part, w = edit(wheels, "[body.drive]\nbumper = true\n[body.roller]\nframe = true\n")
    assert w == [f"scrimmage-edits.toml: body {n} is a wheel (it has a wheel cylinder), so {k} was ignored: a wheel "
                 "isn't a bumper or the frame" for n, k in (("drive", "bumper"), ("roller", "frame"))]
    assert not any(g.bumper or g.frame for n in ("drive", "roller") for g in body(part, n).geoms)
    assert len(body(part, "drive").geoms) == 2


# a root with an unmarked colliding chassis box beside the plugin's bumper pieces (BUMPERS) or frame rails (RAILS)
ROOT_BOX = '{ box = [0.7, 0.6, 0.1], pos = [0, 0, 0.05] }'
BUMPERS = ('{ mesh = "meshes/chassis.bumper.obj", collide = false, bumper = true }, '
           '{ box = [0.7, 0.1, 0.1], pos = [0, 0.45, 0.05], bumper = true }')
RAILS = ('{ box = [0.7, 0.05, 0.05], pos = [0, 0.3, 0.05], frame = true }, '
         '{ box = [0.7, 0.05, 0.05], pos = [0, -0.3, 0.05], frame = true }')


def _root(robot, pieces: str) -> Path:
    (robot / "part.toml").write_text(f'[part]\nname = "robot"\nformat = 1\n\n[[body]]\nname = "chassis"\nmass = 20.0\n'
                                     f'geom = [{ROOT_BOX}, {pieces}]\n')
    return robot


def _perimeter(folder: Path) -> float:
    from scrimmage.inspection.measure import measure
    from scrimmage.world import World
    w = World({"part": [{"name": "robot", "path": str(folder)}], "robot": {"start_pose": [0.0, 0.0, 0.0]},
               "field": {"obstacle": False}}, folder.parent)
    m = measure(w)
    assert m.frame_plate
    return m.perimeter


def test_frame_true_on_a_root_with_plugin_bumpers_leaves_the_bumpers_out_of_the_frame(robot):
    """frame = true marks the unmarked colliding geoms; the plugin's bumper pieces stay bumpers, so inspection's frame
    outline is the chassis's 0.7 x 0.6, not stretched to the bumper at y 0.45."""
    _root(robot, BUMPERS)
    part, w = edit(robot, "[body.chassis]\nframe = true\n")
    assert w == [] and marks(part, "chassis") == [("box", True, False, True), ("mesh", False, True, False),
                                                  ("box", True, True, False)]
    assert _perimeter(robot) == pytest.approx(2 * (0.7 + 0.6), abs=1e-6)


def test_bumper_true_on_a_root_with_plugin_frame_rails_keeps_the_rails_the_frame(robot):
    _root(robot, RAILS)
    part, w = edit(robot, "[body.chassis]\nbumper = true\n")
    assert w == [] and marks(part, "chassis") == [("box", True, True, False), ("box", True, False, True),
                                                  ("box", True, False, True)]
    assert _perimeter(robot) == pytest.approx(2 * (0.7 + 0.65), abs=1e-6)


def test_a_false_key_clears_that_mark_from_every_geom_carrying_it(robot):
    _root(robot, BUMPERS)
    part, w = edit(robot, "[body.chassis]\nbumper = false\n")
    assert w == [] and not any(g.bumper for g in body(part, "chassis").geoms)
