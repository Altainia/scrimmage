"""An idea's shapes built under a parent body (bench/build.py add_idea), as a robot part builds them."""
import tomllib
from pathlib import Path

import mujoco
import numpy as np

from scrimmage.bench.build import IDEA_BITS, add_idea, build_bench
from scrimmage.bench.spec import load_bench, parse_bench
from scrimmage.bench.squishy import SquishyContacts  # noqa: F401 (the module the idea's law comes from)

EXAMPLES = Path(__file__).resolve().parent.parent / "examples" / "bench"

SMALL = """
[bench]
name = "small"
[piece]
preset = "2026-fuel"
[shaft.roller]
motor = "NEO"
control = "voltage"
voltage = 6
wheel_inertia = 0.0005
[[wheel]]
name = "w"
shaft = "roller"
center = [0.0, 0.0, 0.10]
axis = [0, 1, 0]
diameter = 0.05
width = 0.05
tread = "40A"
[[plate]]
name = "carpet"
role = "floor"
center = [0, 0, 0]
size = [0.4, 0.3, 0.01]
material = "polycarbonate"
[[plate]]
name = "ramp"
center = [0.2, 0, 0.05]
size = [0.2, 0.3, 0.01]
material = "polycarbonate"
surface_speed = 1.0
[[plate]]
name = "b"
role = "belt"
shaft = "roller"
pulley_diameter = 0.05
center = [-0.2, 0, 0.05]
size = [0.2, 0.3, 0.01]
material = "polycarbonate"
[[inlet]]
name = "in"
center = [0.3, 0, 0.2]
size = [0.05, 0.05, 0.05]
count = 1
[[outlet]]
name = "out"
center = [-0.3, 0, 0.2]
size = [0.05, 0.05, 0.05]
"""


def _small():
    return parse_bench(tomllib.loads(SMALL), EXAMPLES)


def _under_parent(bench, pos, quat):
    spec = mujoco.MjSpec()
    spec.compiler.degree = False
    parent = spec.worldbody.add_body(name="frame", pos=list(pos), quat=list(quat))
    parent.add_geom(type=mujoco.mjtGeom.mjGEOM_SPHERE, size=[0.01, 0, 0], contype=0, conaffinity=0)
    parts = add_idea(spec, parent, bench)
    m = spec.compile()
    d = mujoco.MjData(m)
    mujoco.mj_kinematics(m, d)
    return m, d, parts


def test_add_idea_puts_the_bench_shapes_under_the_parent():
    bench = load_bench(EXAMPLES / "curved_ramp.toml")
    built = build_bench(bench)
    bm, bd = built.model, mujoco.MjData(built.model)
    mujoco.mj_kinematics(bm, bd)
    pos, quat = np.array([1.0, 2.0, 3.0]), np.array([np.cos(np.pi / 4), 0, 0, np.sin(np.pi / 4)])
    m, d, parts = _under_parent(bench, pos, quat)
    R = np.zeros(9)
    mujoco.mju_quat2Mat(R, quat)
    R = R.reshape(3, 3)
    bench_names = {mujoco.mj_id2name(bm, mujoco.mjtObj.mjOBJ_GEOM, g) for g in built.layout.shape_of_geom}
    assert bench_names == set(parts.shape_of_geom)
    for name in bench_names:
        g, bg = m.geom(name).id, bm.geom(name).id
        assert np.allclose(d.geom_xpos[g], pos + R @ bd.geom_xpos[bg], atol=1e-9), name
        assert np.allclose(d.geom_xmat[g].reshape(3, 3), R @ bd.geom_xmat[bg].reshape(3, 3), atol=1e-9), name


def test_add_idea_names_shafts_by_name_and_skips_floor_plates():
    m, d, parts = _under_parent(_small(), (0, 0, 0), (1, 0, 0, 0))
    assert m.body("roller").id > 0 and m.joint("roller").type == mujoco.mjtJoint.mjJNT_HINGE
    assert parts.shaft_bodies == {"roller": "roller"}
    assert mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, "plate:carpet") == -1
    assert "plate:carpet" not in parts.shape_of_geom
    assert m.geom_surfacevel[m.geom("plate:ramp").id, 0] == 0.0
    for name in parts.shape_of_geom:
        g = m.geom(name).id
        assert (m.geom_contype[g], m.geom_conaffinity[g]) == (IDEA_BITS["contype"], IDEA_BITS["conaffinity"]), name


def test_add_idea_reports_a_belt():
    _, _, parts = _under_parent(_small(), (0, 0, 0), (1, 0, 0, 0))
    assert parts.belts == {"plate:b": ("roller", 0.025)}


def test_add_idea_gives_frame_relative_boxes():
    _, _, parts = _under_parent(_small(), (5, 0, 0), (1, 0, 0, 0))
    lo, hi = parts.inlet_boxes["in"]
    assert np.allclose(lo, [0.275, -0.025, 0.175]) and np.allclose(hi, [0.325, 0.025, 0.225])
    blo, bhi = parts.bounds
    assert np.all(blo <= lo) and np.all(bhi >= hi) and bhi[0] < 1.0   # the frame's, not the world's
