"""The built-in ranges for moving elements and collisions: the 2026 TRENCH (2026-trench), the 2016 DEFENSES
(2016-defenses), and the 2020 CONTROL PANEL wheel in terrain-library."""

from __future__ import annotations

import math
from dataclasses import replace

import mujoco
import pytest

from range_fixtures import range_cfg
from scrimmage.parts.field import FIELD_BITS
from scrimmage.testrange.build_elements import ELEMENT_GROUP, add_element
from scrimmage.testrange.elements import IN, Box, Hinged, Sliding
from scrimmage.testrange.spec import load_range
from scrimmage.world import World

G = 9.81


def _element(rng: str, name: str):
    return next(e for e in load_range(rng, ".").elements if e.name == name)


def _alone(e):
    """A carpet and the one element, at a 1 ms step: its joint is the model's only one."""
    spec = mujoco.MjSpec()
    spec.option.timestep = 0.001
    spec.worldbody.add_geom(name="carpet", type=mujoco.mjtGeom.mjGEOM_PLANE, size=[10, 10, 0.1], group=ELEMENT_GROUP,
                            **FIELD_BITS)
    add_element(spec, e)
    m = spec.compile()
    return m, mujoco.MjData(m)


def _push(m, d, seconds: float, force: float) -> float:
    """A steady generalized force on the lone joint for `seconds`; its position after (rad or m from rest)."""
    for _ in range(round(seconds / m.opt.timestep)):
        d.qfrc_applied[0] = force
        mujoco.mj_step(m, d)
    return float(d.qpos[0])


def test_trench_clearance():
    rng = load_range("2026-trench", ".")
    arm = next(e for e in rng.elements if e.name == "trench_arm")
    assert isinstance(arm, Box)
    assert arm.base_height / IN == pytest.approx(22.25, abs=0.01)
    w = World(range_cfg(range={"file": "2026-trench", "start": "approach"}), None)   # the start isn't refused
    m, d = w.model, w.data
    mujoco.mj_forward(m, d)
    body = m.body("element.trench_arm").id
    (g,) = [g for g in range(m.ngeom) if m.geom_bodyid[g] == body]
    underside = d.geom_xpos[g][2] - m.geom_size[g][2]
    assert underside / IN == pytest.approx(22.25, abs=0.01)
    # the approach start is 1.5 m before the TRENCH's near face, centered on the opening, facing through it (+x)
    x, y, heading = rng.starts["approach"]
    riser = next(e for e in rng.elements if e.name == "trench_riser")
    near = riser.center[0] - riser.size[0] / 2.0
    opening = riser.center[1] - riser.size[1] / 2.0          # from the guardrail (y = 0) to the riser
    assert heading == 0.0 and near - x == pytest.approx(1.5, abs=0.01)
    assert opening / IN == pytest.approx(50.34, abs=0.01) and y == pytest.approx(opening / 2.0, abs=1e-4)


def test_trench_range_is_the_full_fields_trench():
    """2026-trench's boxes are those of the 2026 field's TRENCH beside the blue HUB's BUMP against the y = 0
    guardrail, the same size in the same place."""
    alone = load_range("2026-trench", ".")
    full = {e.name: e for e in load_range("2026", ".").elements}
    assert {e.name: e for e in alone.elements} == \
        {f"trench_{p}": replace(full[f"trench_blue_right_{p}"], name=f"trench_{p}") for p in ("riser", "arm", "tags")}


DEFENSE_JOINTS = {"portcullis": "slide", "sally_port": "hinge", "drawbridge": "hinge", "cheval_1": "hinge",
                  "cheval_2": "hinge", "cheval_3": "hinge", "cheval_4": "hinge"}


def test_defenses_build():
    rng = load_range("2016-defenses", ".")
    assert {"portcullis", "sally_port", "drawbridge", "cheval_de_frise"} <= set(rng.starts)
    w = World(range_cfg(range={"file": "2016-defenses", "start": "portcullis"}), None)
    for name, kind in DEFENSE_JOINTS.items():
        assert w.model.joint(f"element.{name}.{kind}") is not None
    for _ in range(500):            # everything settles on its stops or springs without flying apart
        mujoco.mj_step(w.model, w.data)
    for name, kind in DEFENSE_JOINTS.items():
        j = w.model.joint(f"element.{name}.{kind}")
        assert abs(w.data.qvel[j.dofadr[0]]) < 0.05, name

    # the portcullis: 5 lb (22.2 N) to lift, its weight (C2), within 5 %
    p = _element("2016-defenses", "portcullis")
    assert isinstance(p, Sliding) and p.axis == "z" and p.breakaway == 0.0
    lift = 5.0 * 4.4482
    assert p.mass * G == pytest.approx(lift, rel=0.05)
    m, d = _alone(p)
    assert _push(m, d, 1.0, 0.95 * lift) < 0.001        # 5 % under doesn't lift it
    mujoco.mj_resetData(m, d)
    assert _push(m, d, 1.0, 1.05 * lift) > 0.05         # 5 % over does

    # the sally port: 1.5 lb (6.7 N) at its outer edge, the door's width from the hinge, to open toward -x
    s = _element("2016-defenses", "sally_port")
    assert isinstance(s, Hinged) and s.hinge == "left"
    handle = s.size[1]
    assert s.breakaway / handle == pytest.approx(1.5 * 4.4482, rel=0.01)
    m, d = _alone(s)
    assert abs(math.degrees(_push(m, d, 1.0, -0.95 * s.breakaway))) < 0.2
    mujoco.mj_resetData(m, d)
    assert math.degrees(_push(m, d, 1.0, -1.05 * s.breakaway)) < -1.0

    # the drawbridge: upright on its bottom hinge, lowering toward -x; its spring stands it back up
    b = _element("2016-defenses", "drawbridge")
    assert isinstance(b, Hinged) and b.hinge == "bottom" and b.ground and b.range_deg == (-90.0, 0.0)
    m, d = _alone(b)
    d.qpos[0] = math.radians(-80.0)
    assert math.degrees(_push(m, d, 5.0, 0.0)) > -5.0

    # the cheval de frise: four plates on a horizontal center hinge, resting on alternate sides, pressed level
    plates = [_element("2016-defenses", f"cheval_{k}") for k in range(1, 5)]
    assert all(e.hinge == "center" and e.axis == "y" for e in plates)
    assert [math.copysign(1.0, e.rest_deg) for e in plates] == [1.0, -1.0, 1.0, -1.0]
    m, d = _alone(plates[0])
    level = -math.radians(plates[0].rest_deg)
    assert _push(m, d, 2.0, -3.0) < level             # a robot's press tilts it past level


def test_control_panel_spins():
    e = _element("terrain-library", "control_panel")
    assert isinstance(e, Hinged) and e.shape == "disc" and e.hinge == "center" and e.range_deg is None
    assert e.diameter / IN == pytest.approx(32.0) and e.base_height / IN == pytest.approx(30.25)
    m, d = _alone(e)
    mujoco.mj_forward(m, d)
    assert d.xaxis[0] == pytest.approx([0.0, 0.0, 1.0])        # vertical axis
    assert math.degrees(_push(m, d, 6.0, 2.0)) > 3 * 360.0     # three turns under a steady 2 N m


def test_test_setup_lists_them():
    from scrimmage.assembler.test_session import field_choices
    files = [f["file"] for f in field_choices()]
    assert "2026-trench" in files and "2016-defenses" in files


def test_drawbridge_preload_takes_2_lb_to_start():
    """Manual 2.2.2.1: about 2 lb at the top edge to begin to move the drawbridge, at most 5 lb once moving. Its
    spring is wound up against the closed stop (`preload_in_lb`): just under the 2 lb holds it shut, just over
    opens it, and held flat its top edge takes about 5 lb."""
    b = _element("2016-defenses", "drawbridge")
    edge = b.size[2]                                   # the top edge, 37 in up from the hinge
    start = 2.0 * 4.4482216152605 * edge               # N m
    assert b.preload == pytest.approx(start, rel=1e-6) and b.rest_deg == b.range_deg[1]
    m, d = _alone(b)
    mujoco.mj_forward(m, d)
    assert d.qfrc_spring[0] == pytest.approx(start, rel=1e-6)    # pressing it into the closed stop at rest
    assert abs(math.degrees(_push(m, d, 1.0, -0.9 * start))) < 0.5
    mujoco.mj_resetData(m, d)
    assert math.degrees(_push(m, d, 1.0, -1.1 * start)) < -5.0
    mujoco.mj_resetData(m, d)
    d.qpos[0] = math.radians(-90.0)
    mujoco.mj_forward(m, d)
    flat = (d.qfrc_spring[0] - d.qfrc_bias[0]) / edge / 4.4482216152605      # lb at the top edge to hold it flat
    assert flat == pytest.approx(5.0, abs=0.3)


@pytest.mark.parametrize("extra, message", [
    ({"preload": 2.0}, "preload is a spring's push at rest: give the spring's stiffness too"),
    ({"preload": 2.0, "stiffness": 1.0, "rest_deg": -10.0}, "preload presses the element against a stop: put rest_deg "
                                                          "at one end of range_deg"),
    ({"preload": 2.0, "preload_in_lb": 3.0, "stiffness": 1.0}, "has both preload and preload_in_lb; give one"),
    ({"preload": -1.0, "stiffness": 1.0}, "preload must be 0 or more"),
])
def test_preload_needs_a_spring_and_a_stop(tmp_path, extra, message):
    from scrimmage.testrange.spec import RangeError
    door = {"name": "door", "kind": "hinged", "center": [1.0, 1.0], "size": [0.01, 1.0, 1.0], "hinge": "bottom",
            "range_deg": [-90.0, 0.0], "mass": 2.0, **extra}
    lines = ["[range]", 'name = "t"', 'ball = "2026-fuel"', "[[element]]"]
    lines += [f"{k} = {v!r}".replace("'", '"') for k, v in door.items()]
    f = tmp_path / "r.toml"
    f.write_text("\n".join(lines) + "\n")
    with pytest.raises(RangeError, match=message):
        load_range(str(f), ".")


def test_sliding_preload_in_pounds():
    """A sliding element's preload is a force: `preload_lb` in pounds, toward the stop the rest is on (here the low
    one, so it pushes -)."""
    e = Sliding(name="s", center=(0.0, 0.0), yaw_deg=0.0, size=(0.1, 0.1, 0.1), axis="z", range=(0.0, 0.3), mass=1.0,
                stiffness=100.0, preload=-10.0)
    m, d = _alone(e)
    mujoco.mj_forward(m, d)
    assert d.qfrc_spring[0] == pytest.approx(-10.0)
