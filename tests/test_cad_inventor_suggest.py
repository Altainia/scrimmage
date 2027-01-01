"""Suggestions from a recorded Inventor export: bodies, joints, the tree, loops, couplings and notes."""

import dataclasses
import math

import numpy as np
import pytest

from inventor_helpers import RECORDED
from scrimmage.cad.bodies import default_bodies
from scrimmage.cad.inventor_export import EXPORT_SUFFIX, GROUND, ExportJoint
from scrimmage.cad.inventor_suggest import Suggestion, suggest
from scrimmage.cad.source import load_source


def source(name):
    return load_source(RECORDED / f"{name}{EXPORT_SUFFIX}")


def run(name, change=None) -> Suggestion:
    src = source(name)
    if change:
        change(src.inventor)
    return suggest(src.inventor, src)


def joint_of(s: Suggestion, body: str):
    return next(j for j in s.joints if j.body == body)


def on_z_axis_through(j, x, y):
    assert np.allclose(np.abs(j.axis), [0, 0, 1])
    assert j.anchor[0] == pytest.approx(x, abs=1e-6) and j.anchor[1] == pytest.approx(y, abs=1e-6)


def test_suggest_arm():
    s = run("arm")
    assert s.bodies == {"Base": ["Base:1"], "Arm": ["Arm:1"]} and list(s.bodies)[0] == s.root == "Base"
    assert len(s.joints) == 1
    j = s.joints[0]
    assert (j.body, j.parent, j.kind) == ("Arm", "Base", "hinge")
    on_z_axis_through(j, 0, 0)
    assert j.anchor[2] == pytest.approx(0.02)          # the pin's circle
    assert j.because == ["Insert:1"] and j.range is None
    assert s.couplings == [] and s.loops == [] and s.notes == []


def test_suggest_flywheel():
    s = run("flywheel")
    assert s.bodies == {"Frame": ["Frame:1"],
                        "Wheel": ["Shaft:1", "Spacer:1", "Wheel:1", "Spacer:2", "Pulley:1"]}
    assert len(s.joints) == 1
    j = s.joints[0]
    assert (j.body, j.parent, j.kind) == ("Wheel", "Frame", "hinge")
    assert np.allclose(np.abs(j.axis), [0, 0, 1])
    assert s.notes == []


def test_suggest_slide2():
    s = run("slide2")
    assert list(s.bodies) == ["Rail", "Stage1", "Stage2"]
    assert [(j.body, j.parent, j.kind) for j in s.joints] == [("Stage1", "Rail", "slide"),
                                                              ("Stage2", "Stage1", "slide")]
    for j in s.joints:
        assert np.allclose(np.abs(j.axis), [1, 0, 0])
    assert s.notes == []


def test_suggest_fourbar():
    s = run("fourbar")
    assert s.root == "Ground"
    assert sorted((j.body, j.parent, j.kind) for j in s.joints) == [
        ("Coupler", "Crank", "hinge"), ("Crank", "Ground", "hinge"), ("Rocker", "Ground", "hinge")]
    assert len(s.loops) == 1
    loop = s.loops[0]
    assert {loop["body1"], loop["body2"]} == {"Coupler", "Rocker"}
    assert loop["point"][:2] == pytest.approx([0.1, 0.06], abs=1e-6)
    assert s.notes == []


def test_suggest_gears():
    s = run("gears")
    exp_ratio = next(c for c in source("gears").inventor.constraints if c.type == "rotate_rotate").ratio
    assert [j.kind for j in s.joints] == ["hinge", "hinge"]
    assert len(s.couplings) == 1
    c = s.couplings[0]
    assert (c["a"], c["b"]) == ("Gear", "Pinion")         # the export's (a, b) order
    assert c["ratio"] < 0 and abs(c["ratio"]) == pytest.approx(exp_ratio)
    assert s.notes == []


def test_suggest_belt():
    s = run("belt")
    assert len(s.couplings) == 1
    c = s.couplings[0]
    assert (c["a"], c["b"]) == ("BigPulley", "SmallPulley") and c["ratio"] == pytest.approx(1.5)
    assert s.notes == []


def test_suggest_rackpinion():
    s = run("rackpinion")
    hinge, slide = joint_of(s, "Pinion"), joint_of(s, "Rack")
    assert (hinge.kind, slide.kind) == ("hinge", "slide")
    assert len(s.couplings) == 1
    c = s.couplings[0]
    assert (c["a"], c["b"]) == ("Pinion", "Rack")
    assert abs(c["ratio"]) == pytest.approx(0.02)          # the pitch radius, m/rad
    # the rack sits at +y of the pinion: turning about the hinge axis moves it along axis x (0, 1, 0)
    sense = np.sign(np.cross(hinge.axis, [0, 1, 0]) @ slide.axis)
    assert np.sign(c["ratio"]) == sense
    assert s.notes == []


def test_suggest_loose():
    s = run("loose")
    assert s.bodies == {"Base": ["Base:1"], "Pin": ["Pin:1"]}
    assert s.joints == []
    assert len(s.notes) == 1 and s.notes[0].keys == ["Pin:1"] and "Pin:1" in s.notes[0].text
    assert "loosely" in s.notes[0].text


def test_suggest_jointed():
    s = run("jointed")
    hinge, slide = joint_of(s, "Arm"), joint_of(s, "Carriage")
    assert (hinge.kind, hinge.parent, hinge.because) == ("hinge", "Base", ["Rotational:1"])
    assert hinge.axis == pytest.approx([0, 0, -1]) and hinge.anchor == pytest.approx([0, 0, 0.01])
    assert (slide.kind, slide.parent, slide.because) == ("slide", "Base", ["Slider:1"])
    assert slide.axis == pytest.approx([1, 0, 0])
    assert s.notes == []


def test_jointbuilt_bodies_joints_and_coupling():
    """A mechanism held only by Inventor Joints: Rigid joints make bodies, Rotational and Slider joints hinges and a
    slide, the gears' Rotate-Rotate a coupling; Inventor's own degrees of freedom agree (the locked latch is held
    in Inventor and moves here: no note says so twice)."""
    s = run("jointbuilt")
    assert s.root == "Base" and s.bodies["Base"] == ["Base:1", "Tower:1"] and s.bodies["Roller"] == ["Roller:1", "Tire:1"]
    kinds = {j.body: (j.kind, j.parent) for j in s.joints}
    assert kinds == {"Arm": ("hinge", "Base"), "Roller": ("hinge", "Arm"), "Gear": ("hinge", "Base"),
                     "Pinion": ("hinge", "Base"), "Latch": ("hinge", "Base"), "Spinner": ("hinge", "Base"),
                     "Carriage": ("slide", "Base")}
    assert s.couplings == [{"a": "Gear", "b": "Pinion", "ratio": pytest.approx(-2.0)}]
    texts = [n.text for n in s.notes]
    assert not [t for t in texts if t.startswith(("Inventor holds", "Inventor lets"))], texts
    assert len(texts) == 3, texts


def test_a_range_is_measured_from_where_the_cad_shows_the_joint():
    """The arm was left part way round (a drag): Inventor's 0 to 90 deg, measured from the joint's zero, is the
    range less where the joint is now."""
    s = run("jointbuilt")
    exp = source("jointbuilt").inventor
    at = math.degrees(next(j for j in exp.joints if j.name == "ArmPivot").position)
    assert 1 < at < 89
    assert joint_of(s, "Arm").range == pytest.approx((-at, 90 - at))
    assert joint_of(s, "Carriage").range == pytest.approx((0.0, 0.1))     # left at its zero

    def moved(e):
        k = next(i for i, j in enumerate(e.joints) if j.name == "CarriageSlide")
        e.joints[k] = dataclasses.replace(e.joints[k], position=0.04)
    assert joint_of(run("jointbuilt", moved), "Carriage").range == pytest.approx((-0.04, 0.06))


def test_a_locked_joint_is_suggested_with_a_note():
    s = run("jointbuilt")
    assert joint_of(s, "Latch").kind == "hinge"
    note = next(n for n in s.notes if "LatchPivot" in n.text)
    assert note.text == ("Inventor's joint LatchPivot is locked, but Scrimmage suggested it anyway, so Latch can "
                         "move. If it shouldn't, fix Latch to Base.")
    assert note.keys == ["Latch:1"]


def test_a_locked_joint_unlocked_moves_in_inventor_too():
    """Unlocked, the latch is free in Scrimmage's solve but Inventor's recorded degrees of freedom (taken while it
    was locked) hold it: then the disagreement is a note, worded for an assembly with joints."""
    def unlock(e):
        k = next(i for i, j in enumerate(e.joints) if j.name == "LatchPivot")
        e.joints[k] = dataclasses.replace(e.joints[k], locked=False)
    texts = [n.text for n in run("jointbuilt", unlock).notes]
    assert "Inventor holds Latch:1 still, but Scrimmage found it can move: check its constraints and joints." in texts
    assert not [t for t in texts if "LatchPivot" in t]


def test_a_cylindrical_joint_is_a_hinge_with_a_note():
    s = run("jointbuilt")
    j = joint_of(s, "Spinner")
    assert (j.kind, j.range, j.because) == ("hinge", None, ["SpinnerCyl"])
    on_z_axis_through(j, 0.05, 0.04)
    assert ("Inventor's cylindrical joint SpinnerCyl lets Spinner turn and slide; Scrimmage suggested a hinge. Make "
            "it a slide if it slides instead.") in [n.text for n in s.notes]


def test_a_ball_joint_is_a_note_in_good_english():
    s = run("jointbuilt")
    assert "Knob" not in {j.body for j in s.joints}
    assert "Scrimmage has no joint like Inventor's ball joint KnobBall: say how Knob:1 moves." in [n.text for n in s.notes]


def test_jointed_limits_become_the_range():
    def limit(exp):
        exp.joints[0] = dataclasses.replace(exp.joints[0], limits=(0.0, np.pi / 2))
    s = run("jointed", limit)
    assert joint_of(s, "Arm").range == pytest.approx((0.0, 90.0))      # degrees, as the import file has them


def test_suggest_rigidsub_note():
    s = run("rigidsub")
    assert s.bodies == {"Base": ["Base:1", "GearBox:1/Plate:1", "GearBox:1/Gear:1", "GearBox:1/Pinion:1"]}
    assert s.joints == [] and s.couplings == []
    assert len(s.notes) == 1 and "Flexible" in s.notes[0].text and "GearBox" in s.notes[0].text


def test_suggest_unconstrained():
    src = source("unconstrained")
    s = suggest(src.inventor, src)
    assert s.bodies == default_bodies(src)
    assert s.root == "Base" and s.joints == [] and s.couplings == [] and s.loops == []
    assert len(s.notes) == 1


def test_suggest_mirrored():
    s = run("mirrored")
    assert s.bodies == {"Base": ["Base:1", "Bracket:1", "Bracket:2"]} and s.joints == [] and s.notes == []


def test_no_grounded_part_names_the_guess():
    def unground(exp):
        exp.pieces[:] = [dataclasses.replace(p, grounded=False) for p in exp.pieces]
    s = run("arm", unground)
    assert len(s.joints) == 1
    assert len(s.notes) == 1 and s.root in s.notes[0].text and "grounded" in s.notes[0].text


def test_hardware_lone_spinner_joins_its_neighbor():
    def bolt(exp):
        exp.pieces[1] = dataclasses.replace(exp.pieces[1], content_center=True)
    s = run("loose", bolt)
    assert s.bodies == {"Base": ["Base:1", "Pin:1"]} and s.joints == [] and s.notes == []


def test_lone_spinner_stack_is_a_hinge():
    def unclock(exp):
        exp.constraints[:] = [c for c in exp.constraints if c.name != "Flush:2"]
    s = run("flywheel", unclock)
    assert list(s.bodies) == ["Frame", "Wheel"]
    assert [(j.body, j.kind) for j in s.joints] == [("Wheel", "hinge")]
    assert s.notes == []


def test_unconstrained_piece_joins_nearest_body_with_a_note():
    def free(exp):
        exp.constraints[:] = [c for c in exp.constraints if c.name != "Mate:3" and c.name != "Mate:4"]
    s = run("slide2", free)
    assert list(s.bodies) == ["Rail", "Stage1"]
    assert "Stage2:1" in [k for ks in s.bodies.values() for k in ks]
    assert [n.keys for n in s.notes] == [["Stage2:1"]]


def test_skipped_constraint_and_problems_are_notes():
    def damage(exp):
        exp.constraints[0] = dataclasses.replace(exp.constraints[0], type="other")
        exp.problems.append("Arm:1 has a weird face")
    s = run("arm", damage)
    texts = " | ".join(n.text for n in s.notes)
    assert "Insert:1" in texts and "weird face" in texts
    assert any(n.keys == ["Arm:1"] for n in s.notes)


def test_dof_disagreement_is_a_note():
    def held(exp):
        exp.dof[1] = dataclasses.replace(exp.dof[1], rotations=[])       # Inventor: the arm can't move
    s = run("arm", held)
    assert len(s.joints) == 1
    assert len(s.notes) == 1 and s.notes[0].keys == ["Arm:1"]


def test_coupling_off_the_joints_is_a_note():
    def weld(exp):          # the pinion bolted to the plate: no hinge for the coupling to tie
        exp.constraints.append(dataclasses.replace(exp.constraints[0], name="Weld", type="mate", a="Pinion:1",
                                                   geom_a={"kind": "plane", "point": [0.06, 0, 0],
                                                           "normal": [1, 0, 0]},
                                                   geom_b={"kind": "plane", "point": [0.06, 0, 0],
                                                           "normal": [-1, 0, 0]}))
    s = run("gears", weld)
    assert s.couplings == []
    assert any("Rotation:1" in n.text for n in s.notes)


def test_hinged_hardware_keeps_its_hinge():
    def content_center(exp):            # a Content Center (or McMaster-named) arm on its pin: not a lone spinner
        exp.pieces[1] = dataclasses.replace(exp.pieces[1], content_center=True)
    s = run("arm", content_center)
    assert s.bodies == {"Base": ["Base:1"], "Arm": ["Arm:1"]}
    assert [(j.body, j.parent, j.kind) for j in s.joints] == [("Arm", "Base", "hinge")] and s.notes == []


def test_hardware_on_an_inventor_joint_keeps_it():
    def hardware(exp):
        exp.pieces[:] = [dataclasses.replace(p, content_center=p.key != "Base:1") for p in exp.pieces]
    s = run("jointed", hardware)
    assert list(s.bodies) == ["Base", "Arm", "Carriage"]
    assert [(j.body, j.kind, j.because) for j in s.joints] == [("Arm", "hinge", ["Rotational:1"]),
                                                              ("Carriage", "slide", ["Slider:1"])]


def test_symmetric_hardware_on_an_inventor_joint_is_not_folded():
    def symmetric_bolt(exp):            # a lone spinner, but Inventor says it turns on a joint
        i = next(i for i, p in enumerate(exp.pieces) if p.key == "Arm:1")
        exp.pieces[i] = dataclasses.replace(exp.pieces[i], content_center=True, com=(0.0, 0.0, 0.01),
                                            inertia=(1e-3, 1e-3, 2e-3, 0, 0, 0))
    s = run("jointed", symmetric_bolt)
    assert "Arm" in s.bodies and ("Arm", "hinge") in [(j.body, j.kind) for j in s.joints]


def test_coupling_ratio_follows_the_hinge_axes():
    """b = ratio * a in joint coordinates: hinges with opposite axes turn the export's opposite sense into +ratio."""
    def joints(exp):
        exp.constraints[:] = [c for c in exp.constraints if c.type == "rotate_rotate"]
        exp.joints[:] = [ExportJoint("Rotational:1", "rotational", "Gear:1", "Plate:1", (0, 0, 0.01), (0, 0, 1),
                                     None, False),
                         ExportJoint("Rotational:2", "rotational", "Pinion:1", "Plate:1", (0.06, 0, 0.01),
                                     (0, 0, -1), None, False)]
    s = run("gears", joints)
    assert joint_of(s, "Gear").axis == pytest.approx([0, 0, 1])
    assert joint_of(s, "Pinion").axis == pytest.approx([0, 0, -1])
    assert s.couplings == [{"a": "Gear", "b": "Pinion", "ratio": pytest.approx(2.0)}]


def test_parent_is_the_body_it_hinges_on():
    """The lever is constrained to the sliding carriage first and to the hub second: it hangs on the hub, where it is a
    hinge, not on the carriage, where it would turn and slide."""
    s = run("carriage")
    assert sorted((j.body, j.parent, j.kind) for j in s.joints) == [
        ("Carriage", "Base", "slide"), ("Hub", "Base", "hinge"), ("Lever", "Hub", "hinge")]
    on_z_axis_through(joint_of(s, "Lever"), 0, 0)
    assert s.loops == [] and s.notes == []         # the carriage's axis mate holds nothing more (it slides along it)


def test_redundant_ring_is_no_note():
    """A flush between two hinged arms that their inserts already hold level closes no ring: no loop, no note."""
    s = run("twoarms")
    assert [(j.body, j.parent, j.kind) for j in s.joints] == [("Left", "Plate", "hinge"), ("Right", "Plate", "hinge")]
    assert s.loops == [] and s.notes == []


def test_ring_that_holds_something_is_still_a_note():
    """Without the inserts' axial hold on the right arm, the flush is what keeps it level: the ring note stays."""
    def axis_only(exp):
        i = next(k for k, c in enumerate(exp.constraints) if c.name == "Insert:2")
        c = exp.constraints[i]
        line = {"kind": "line", "point": c.geom_a["point"], "direction": c.geom_a["normal"]}
        exp.constraints[i] = dataclasses.replace(c, type="mate", geom_a=line, geom_b=line)
    s = run("twoarms", axis_only)
    assert [n.keys for n in s.notes] == [["Left:1", "Right:1"]]


def _line(point):
    return {"kind": "line", "point": point, "direction": [0, 0, 1]}


def test_wheel_axis_mated_on_a_turning_shaft_goes_with_it():
    """R13: a wheel held on the turning shaft only by an axis mate (its spin clocked to the shaft's stack, its slide
    along the shaft left free) goes with the shaft, with a note, not on a slide of its own."""
    def axis_only(exp):
        exp.constraints[:] = [c for c in exp.constraints if c.name != "Flush:2"]
        i = next(k for k, c in enumerate(exp.constraints) if c.name == "Insert:2")
        exp.constraints[i] = dataclasses.replace(exp.constraints[i], type="mate", b="Shaft:1",
                                                 geom_a=_line([0, 0, 0.02]), geom_b=_line([0, 0, 0.02]))
    s = run("flywheel", axis_only)
    assert s.bodies == {"Frame": ["Frame:1"],
                        "Shaft": ["Shaft:1", "Spacer:1", "Wheel:1", "Spacer:2", "Pulley:1"]}
    assert [(j.body, j.parent, j.kind) for j in s.joints] == [("Shaft", "Frame", "hinge")]
    assert [n.text for n in s.notes] == [
        "Wheel is held only by an axis mate on Shaft, so Scrimmage put it with Shaft: add a face mate in Inventor if "
        "it should not slide."]
    assert s.notes[0].keys == ["Wheel:1", "Spacer:2"]


def test_a_slide_on_a_still_rail_stays_a_slide():
    """R13 folds only onto a moving body: the loose pin (an axis mate to the still base) stays a note, and the stages
    of slide2 and the rack stay slides."""
    s = run("loose")
    assert s.joints == [] and "loosely" in s.notes[0].text
    assert [j.kind for j in run("slide2").joints] == ["slide", "slide"]
    assert "slide" in [j.kind for j in run("rackpinion").joints]


def test_parent_prefers_the_body_it_hinges_on_to_one_it_slides_on():
    """A wheel that turns with a sliding shaft and is inserted into a hinged pulley moves on each by one freedom: it
    hangs on the pulley, as a hinge, not on the shaft as a slide."""
    def scene(exp):
        exp.pieces[:] = [dataclasses.replace(p, inertia=(1e-3, 2e-3, 3e-3, 0, 0, 0)) for p in exp.pieces]
        by = {c.name: c for c in exp.constraints}
        circle = {"kind": "circle", "point": [0, 0, 0.1], "normal": [0, 0, 1], "radius": 0.006}
        xplane = {"kind": "plane", "point": [0, 0, 0], "normal": [1, 0, 0]}
        exp.constraints[:] = [
            by["Mate:1"], by["Insert:4"],       # the shaft turns and slides on the frame; the pulley turns on it
            dataclasses.replace(by["Flush:2"], name="Flush:3", a="Wheel:1", b="Shaft:1", geom_a=xplane, geom_b=xplane),
            dataclasses.replace(by["Insert:4"], name="Insert:5", a="Wheel:1", b="Pulley:1", geom_a=circle,
                                geom_b=circle)]
    s = run("flywheel", scene)
    assert (joint_of(s, "Wheel").parent, joint_of(s, "Wheel").kind) == ("Pulley", "hinge")


def test_sick_constraints_are_named_in_a_note():
    def sicken(exp):        # #299: Inventor marks them sick (a lost reference, an error); Scrimmage used them anyway
        exp.constraints[0] = dataclasses.replace(exp.constraints[0], sick="lost")
        exp.constraints.append(dataclasses.replace(exp.constraints[0], name="Old", suppressed=True, sick="error"))
    first = source("arm").inventor.constraints[0]
    s = run("arm", sicken)
    sick = [n for n in s.notes if "sick" in n.text]
    assert len(sick) == 1
    assert first.name in sick[0].text and "Old" not in sick[0].text   # a suppressed one isn't used, so isn't named
    assert set(sick[0].keys) == {first.a, first.b} - {GROUND}


def test_sick_joints_are_named_too():
    def sicken(exp):
        exp.joints.append(ExportJoint(name="Hinge", type="rotational", a=exp.pieces[0].key, b=exp.pieces[1].key,
                                      origin=(0, 0, 0), axis=(0, 0, 1), limits=None, suppressed=False, sick="error"))
    s = run("arm", sicken)
    assert any("sick" in n.text and "Hinge" in n.text for n in s.notes)


def test_no_sick_note_when_all_are_healthy():
    assert not [n for n in run("arm").notes if "sick" in n.text]
