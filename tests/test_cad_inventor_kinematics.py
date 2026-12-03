"""Kinematics from a recorded Inventor export: rigid units, constraint rows, the motion of the whole assembly."""

import dataclasses
import time

import numpy as np

from inventor_helpers import recorded
from scrimmage.cad.inventor_export import GROUND, ExportConstraint, InventorExport
from scrimmage.cad.inventor_kinematics import Motion, constraint_rows, drop_self_spin, relative, solve, units

FIXTURES = ("arm", "flywheel", "slide2", "fourbar", "gears", "belt", "rackpinion", "loose", "jointed", "rigidsub",
            "unconstrained", "mirrored", "tiny")


def motion(name, spin=False):
    exp = recorded(name)
    u = units(exp)
    m = solve(exp, u)
    return exp, u, (drop_self_spin(exp, u, m) if spin else m)


def set_of(m: Motion, key: str) -> set[str]:
    return next(s for s in m.rigid if key in s)


def test_rigidsub_is_one_unit():
    u = units(recorded("rigidsub"))
    assert set(u) == {"Base:1", "GearBox:1"}
    assert sorted(u["GearBox:1"]) == ["GearBox:1/Gear:1", "GearBox:1/Pinion:1", "GearBox:1/Plate:1"]


def test_rigidsub_both_grounded_units_fixed():
    _, _, m = motion("rigidsub")
    assert m.modes.shape[1] == 0 and m.rigid == [{"Base:1", "GearBox:1"}]
    assert m.ground is None


def test_flexible_group_contributes_children():
    u = units(recorded("tiny"))
    assert u == {"Base:1": ["Base:1"], "Arm Assy:1/Arm:1": ["Arm Assy:1/Arm:1"]}


def test_arm_one_rotation():
    _, _, m = motion("arm")
    base, arm = set_of(m, "Base:1"), set_of(m, "Arm:1")
    assert base != arm
    rel = relative(m, base, arm)
    assert len(rel) == 1
    kind, axis, point = rel[0]
    assert kind == "rotation"
    assert abs(abs(axis[2]) - 1) < 1e-6
    assert np.hypot(point[0], point[1]) < 1e-6      # on the pin axis (x = y = 0)


def test_flywheel_spacers_drop():
    _, _, m = motion("flywheel")
    assert set_of(m, "Spacer:1") == {"Spacer:1"} and set_of(m, "Pulley:1") == {"Pulley:1"}
    assert set_of(m, "Shaft:1") == {"Shaft:1", "Wheel:1"}
    _, _, d = motion("flywheel", spin=True)
    shaft = set_of(d, "Shaft:1")
    assert shaft == {"Shaft:1", "Wheel:1", "Spacer:1", "Spacer:2", "Pulley:1"}
    assert set_of(d, "Frame:1") == {"Frame:1"}
    assert d.modes.shape[1] == 1
    (kind, axis, point), = relative(d, set_of(d, "Frame:1"), shaft)
    assert kind == "rotation" and abs(abs(axis[2]) - 1) < 1e-6 and np.hypot(point[0], point[1]) < 1e-6


def test_fourbar_one_freedom():
    _, _, m = motion("fourbar")
    assert m.modes.shape == (24, 1)
    assert len(m.rigid) == 4


def test_slide2_two_translations():
    _, _, m = motion("slide2")
    rail, s1, s2 = set_of(m, "Rail:1"), set_of(m, "Stage1:1"), set_of(m, "Stage2:1")
    assert len({frozenset(s) for s in (rail, s1, s2)}) == 3
    (k1, d1, p1), = relative(m, rail, s1)
    (k2, d2, p2), = relative(m, s1, s2)
    assert k1 == k2 == "translation" and p1 is None and p2 is None
    assert abs(abs(float(np.dot(d1, d2))) - 1) < 1e-6 and abs(abs(d1[0]) - 1) < 1e-6


def test_loose_two_freedoms():
    _, _, m = motion("loose")
    rel = relative(m, set_of(m, "Base:1"), set_of(m, "Pin:1"))
    assert sorted(k for k, _, _ in rel) == ["rotation", "translation"]
    for _, axis, _ in rel:
        assert abs(abs(axis[2]) - 1) < 1e-6


def test_loose_spin_dropped_leaves_the_slide():
    _, _, d = motion("loose", spin=True)
    rel = relative(d, set_of(d, "Base:1"), set_of(d, "Pin:1"))
    assert [k for k, _, _ in rel] == ["translation"]


def test_skipped_unknown():
    exp = recorded("arm")
    c = exp.constraints[0]
    exp.constraints[0] = dataclasses.replace(c, geom_b={"kind": "unknown"})
    m = solve(exp, units(exp))
    assert m.skipped == [c.name]
    assert m.modes.shape[1] == 6     # the arm floats


def test_other_type_and_couplings():
    exp = recorded("gears")
    m = solve(exp, units(exp))
    assert m.skipped == []                       # rotate_rotate: a coupling, not skipped, no rows
    assert m.modes.shape[1] == 2                 # gear and pinion turn independently
    exp.constraints[2] = dataclasses.replace(exp.constraints[2], type="other")
    assert solve(exp, units(exp)).skipped == ["Rotation:1"]


def test_suppressed_constraint_adds_nothing():
    exp = recorded("arm")
    exp.constraints[0] = dataclasses.replace(exp.constraints[0], suppressed=True)
    m = solve(exp, units(exp))
    assert m.modes.shape[1] == 6 and m.skipped == []


def test_unconstrained_parts_are_their_own_sets():
    _, _, m = motion("unconstrained", spin=True)
    assert sorted(map(sorted, m.rigid)) == [["Base:1"], ["Box:1"], ["Rod:1"]]
    assert m.modes.shape[1] == 12


def test_mirrored_and_jointed():
    _, _, m = motion("mirrored")
    assert m.modes.shape[1] == 0 and len(m.rigid) == 1
    _, _, j = motion("jointed")      # joints are not constraints: both float
    assert j.modes.shape[1] == 12


def _c(typ, ga, gb, name="C"):
    return ExportConstraint(name=name, type=typ, a="A", b="B", geom_a=ga, geom_b=gb, offset=0.0, angle=None,
                            solution=None, suppressed=False, ratio=None, distance=None, reverse=False)


PLANE = {"kind": "plane", "point": [0.1, 0.2, 0.3], "normal": [0, 0, 1]}
LINE = {"kind": "line", "point": [0.1, 0.2, 0.3], "direction": [0, 0, 1]}
CYL = {"kind": "cylinder", "point": [0.1, 0.2, 0.3], "direction": [0, 0, 1], "radius": 0.01}
CIRCLE = {"kind": "circle", "point": [0.1, 0.2, 0.3], "normal": [0, 0, 1], "radius": 0.01}
POINT = {"kind": "point", "point": [0.1, 0.2, 0.3]}
INPLANE = {"kind": "line", "point": [0.1, 0.2, 0.3], "direction": [1, 0, 0]}


def test_rows_table():
    def rank(c):
        r = constraint_rows(c, "A", "B")
        assert r.shape[1] == 12
        return np.linalg.matrix_rank(r) if len(r) else 0
    assert rank(_c("mate", PLANE, PLANE)) == 3
    assert rank(_c("flush", PLANE, PLANE)) == 3
    assert rank(_c("mate", LINE, LINE)) == 4
    assert rank(_c("mate", CYL, CYL)) == 4
    assert rank(_c("insert", CIRCLE, CIRCLE)) == 5
    assert rank(_c("mate", POINT, PLANE)) == 1
    assert rank(_c("mate", PLANE, POINT)) == 1
    assert rank(_c("mate", POINT, POINT)) == 3
    assert rank(_c("mate", PLANE, INPLANE)) == 2       # see the module: rotation about the line is kept
    assert rank(_c("angle", PLANE, {"kind": "plane", "point": [0, 0, 0], "normal": [1, 0, 0]})) == 1
    assert rank(_c("tangent", PLANE, CYL | {"direction": [1, 0, 0]})) == 1
    assert rank(_c("tangent", CYL, CYL | {"point": [0.2, 0.2, 0.3]})) == 1
    assert rank(_c("mate", {"kind": "unknown"}, PLANE)) == 0
    assert rank(_c("other", PLANE, PLANE)) == 0
    assert rank(_c("rotate_rotate", CYL, CYL)) == 0


def test_rows_act_on_relative_twist():
    r = constraint_rows(_c("insert", CIRCLE, CIRCLE), "A", "B")
    spin = np.array([0.2, -0.1, 0, 0, 0, 1.0])       # rotation about z through (0.1, 0.2): v = p x w
    assert np.allclose(r @ np.r_[spin, np.zeros(6)], 0)
    same = np.array([1.0, 2, 3, 4, 5, 6])
    assert np.allclose(r @ np.r_[same, same], 0)     # moving together breaks nothing
    assert np.abs(r @ np.r_[np.zeros(6), spin + [0, 0, 1, 0, 0, 0]]).max() > 0.1


def test_no_ground_falls_back_to_most_constrained():
    exp = recorded("fourbar")
    for p in exp.pieces:
        p.grounded = False
    m = solve(exp, units(exp))
    assert m.ground in ("Ground:1", "Crank:1", "Coupler:1", "Rocker:1")
    assert m.modes.shape[1] == 1


def test_ground_end_is_fixed():
    exp = recorded("arm")
    exp.pieces[0].grounded = False
    exp.constraints[0] = dataclasses.replace(exp.constraints[0], b=GROUND)
    m = solve(exp, units(exp))
    assert m.ground is None and m.modes.shape[1] == 6 + 1     # Base floats now, the arm turns on the ground


def test_group_key_end_maps_to_its_unit():
    exp = recorded("tiny")
    exp.constraints[0] = dataclasses.replace(exp.constraints[0], b="Arm Assy:1")
    m = solve(exp, units(exp))
    assert m.modes.shape[1] == 3


def test_largest_fixture_is_fast():
    for name in FIXTURES:
        exp = recorded(name)
        u = units(exp)
        t = time.perf_counter()
        drop_self_spin(exp, u, solve(exp, u))
        assert time.perf_counter() - t < 0.5, name


def test_sixty_floating_fasteners_fast_and_alone():
    exp = recorded("flywheel")
    spacer = next(p for p in exp.pieces if p.key == "Spacer:1")
    extra = []
    for i in range(60):
        tr = spacer.transform.copy()
        tr[:3, 3] += [0.3 + 0.01 * i, 0, 0]
        extra.append(dataclasses.replace(spacer, key=f"Screw:{i}", transform=tr,
                                         com=(0.3 + 0.01 * i, 0.0, 0.015)))
    exp = InventorExport(folder=exp.folder, assembly_name="x", assembly_file="", inventor_version="",
                         pieces=exp.pieces + extra, groups=exp.groups, constraints=exp.constraints)
    u = units(exp)
    t = time.perf_counter()
    d = drop_self_spin(exp, u, solve(exp, u))
    assert time.perf_counter() - t < 1.0
    assert all(set_of(d, f"Screw:{i}") == {f"Screw:{i}"} for i in range(60))
    assert d.modes.shape[1] == 1 + 60 * 6



def test_coupled_parts_keep_turning():
    for name, parts in (("gears", ("Gear:1", "Pinion:1")), ("belt", ("BigPulley:1", "SmallPulley:1")),
                        ("rackpinion", ("Pinion:1",))):
        _, _, d = motion(name, spin=True)
        base = set_of(d, d.fixed[0])
        for k in parts:
            assert [r[0] for r in relative(d, base, set_of(d, k))] == ["rotation"], (name, k)


def test_sixty_inserted_spacers_one_solve_fast():
    exp = recorded("flywheel")
    spacer = next(p for p in exp.pieces if p.key == "Spacer:1")
    insert = next(c for c in exp.constraints if c.name == "Insert:1")
    pieces, cons = list(exp.pieces), list(exp.constraints)
    for i in range(60):
        x = 0.3 + 0.02 * i
        tr = spacer.transform.copy()
        tr[:3, 3] += [x, 0, 0]
        pieces.append(dataclasses.replace(spacer, key=f"S:{i}", transform=tr, com=(x, 0.0, 0.015)))
        ga = dict(insert.geom_a, point=[x, 0.0, 0.01])
        gb = dict(insert.geom_b, point=[x, 0.0, 0.01])
        cons.append(dataclasses.replace(insert, name=f"I:{i}", a=f"S:{i}", geom_a=ga, geom_b=gb))
    exp = InventorExport(folder=exp.folder, assembly_name="x", assembly_file="", inventor_version="",
                         pieces=pieces, groups=exp.groups, constraints=cons)
    u = units(exp)
    t = time.perf_counter()
    m = solve(exp, u)
    d = drop_self_spin(exp, u, m)
    assert time.perf_counter() - t < 1.0
    assert m.modes.shape[1] == 4 + 60 and d.modes.shape[1] == 1
    assert all(f"S:{i}" in set_of(d, "Frame:1") for i in range(60))
