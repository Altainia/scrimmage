"""The 3D view JSON of a compiled bench."""

import json
import tomllib
from pathlib import Path

import pytest

from scrimmage.assembler.bench_view import bench_view
from scrimmage.bench.build import build_bench
from scrimmage.bench.spec import parse_bench

EXAMPLES = Path(__file__).resolve().parent.parent / "examples" / "bench"


def _view(name):
    p = EXAMPLES / f"{name}.toml"
    bench = parse_bench(tomllib.loads(p.read_text()), p.parent)
    built = build_bench(bench)
    return built, bench_view(built, bench)


def test_bounce_bar_shapes_and_boxes():
    built, v = _view("bounce_bar")
    assert {g["instance"] for g in v["geoms"]} == {"wheel.bottom", "wheel.top", "plate.feeder", "bar.kicker"}
    assert {b["instance"] for b in v["boxes"]} == {"inlet.feed", "outlet.goal"}
    assert len(v["geoms"]) == len(built.layout.shape_of_geom)      # no piece or probe geom
    assert set(v["bounds"]) == {"lo", "hi"}
    for g in v["geoms"]:
        assert {"type", "size", "pos", "quat", "rgba", "mesh"} <= set(g)
    json.dumps(v)


def test_hooded_curves_have_several_geoms():
    _, v = _view("hooded")
    for inst in ("curve.flare", "curve.hood"):
        assert sum(g["instance"] == inst for g in v["geoms"]) > 1


def test_an_inlet_is_drawn_as_the_room_a_piece_takes():
    """bounce bar's inlet is a 1 mm spawn box: drawn grown by the 0.15 m ball (its diameter), so it shows where the pieces start;
    `spawn` keeps the key's own box. pinch car's box-shaped car grows by its own extent each way."""
    built, v = _view("bounce_bar")
    feed = next(b for b in v["boxes"] if b["instance"] == "inlet.feed")
    size = [h - l for l, h in zip(feed["lo"], feed["hi"])]
    assert size == pytest.approx([0.001 + 2 * built.layout.inlet_margin] * 3, abs=1e-9) and size[0] > 0.15
    assert [(l + h) / 2 for l, h in zip(feed["lo"], feed["hi"])] == pytest.approx([-0.25, 0.0, 0.001])
    assert [h - l for l, h in zip(feed["spawn"]["lo"], feed["spawn"]["hi"])] == pytest.approx([0.001] * 3)
    goal = next(b for b in v["boxes"] if b["instance"] == "outlet.goal")
    assert "spawn" not in goal
    _, v = _view("pinch_car")
    inlet = next(b for b in v["boxes"] if b["instance"].startswith("inlet."))
    size = [h - l for l, h in zip(inlet["lo"], inlet["hi"])]
    spawn = [h - l for l, h in zip(inlet["spawn"]["lo"], inlet["spawn"]["hi"])]
    assert all(s > sp + 0.02 for s, sp in zip(size, spawn)), (size, spawn)


def test_shafts_have_rods():
    """Each shaft with a wheel is drawn as a rod on its wheels' axis line, past the outer wheel faces by 2 cm each end."""
    import numpy as np
    _, v = _view("pinch_car")
    rods = {r["instance"]: r for r in v["shafts"]}
    assert set(rods) == {"shaft.top", "shaft.bottom"}
    for name, z in (("top", 0.045), ("bottom", -0.045)):
        r = rods[f"shaft.{name}"]
        assert r["radius"] == pytest.approx(0.006)
        a, b = np.array(r["a"]), np.array(r["b"])
        for p in (a, b):   # on the wheel's axis line: through (0, 0, z) along y
            assert p[0] == pytest.approx(0.0, abs=1e-9) and p[2] == pytest.approx(z, abs=1e-9)
        assert sorted([a[1], b[1]]) == pytest.approx([-0.06, 0.06])   # 0.08 m wide wheel + 0.02 m each end
    json.dumps(v)


def test_a_shaft_without_wheels_has_no_rod():
    p = EXAMPLES / "pinch_car.toml"
    raw = tomllib.loads(p.read_text())
    raw["shaft"]["spare"] = {"motor": "KrakenX60", "target_rps": 40, "kP": 0.5, "wheel_inertia": 0.001}
    bench = parse_bench(raw, p.parent)
    v = bench_view(build_bench(bench), bench)
    assert "shaft.spare" not in {r["instance"] for r in v["shafts"]}


# A part folder with a roller on a motor slot (its hinge 5 cm above the part's origin, along y), and one with a
# second roller 0.2216 m below it: on bounce bar's top and bottom wheel lines when placed at z 0.0608.
ROLLER = """
[part]
name = "roller"
format = 1

[[body]]
name = "frame"
mass = 0.5
geom = [{ box = [0.02, 0.02, 0.005], pos = [0.0, 0.0, 0.0] }]

[[body]]
name = "roller"
parent = "frame"
mass = 0.2
pos = [0.0, 0.0, 0.05]
joint = { name = "spin", hinge = "y" }
geom = [{ cylinder = [0.03, 0.04], axis = "y" }]

[[motor]]
slot = "roller_motor"
joint = "spin"
motor = "NEO"
"""
ROLLER2 = ROLLER + """
[[body]]
name = "roller2"
parent = "frame"
mass = 0.2
pos = [0.0, 0.0, -0.1716]
joint = { name = "spin2", hinge = "y" }
geom = [{ cylinder = [0.03, 0.04], axis = "y" }]

[[motor]]
slot = "roller2_motor"
joint = "spin2"
motor = "NEO"
"""
ROLLER_CAD = '\n[[cad]]\nname = "box"\npart = "parts/roller"\ncenter = [0.0, 0.3, 0.0608]\nslots = { roller_motor = "top" }\n'


def write_roller(folder: Path, part: str = ROLLER) -> None:
    (folder / "parts" / "roller").mkdir(parents=True, exist_ok=True)
    (folder / "parts" / "roller" / "part.toml").write_text(part)


def test_a_cad_slot_on_a_wheeled_shaft_is_marked(tmp_path):
    """A shaft a [[cad]] slot drives is `anchored`; the CAD part gives the line its joints share (or None when its
    slots drive two different lines), for the editor's handles (bench_handles.js, ruling R13)."""
    write_roller(tmp_path)
    raw = tomllib.loads((EXAMPLES / "bounce_bar.toml").read_text() + ROLLER_CAD)
    bench = parse_bench(raw, tmp_path)
    v = bench_view(build_bench(bench), bench)
    assert {r["instance"]: r["anchored"] for r in v["shafts"]} == {"shaft.top": True, "shaft.bottom": False}
    assert v["cads"]["cad.box"]["line"] == pytest.approx([0.0, 1.0, 0.0])
    # its joint on the held shaft, from its center (the hinge 5 cm above it): what the editor puts back on the line
    assert v["cads"]["cad.box"]["joints"] == [{"shaft": "top", "offset": pytest.approx([0.0, 0.0, 0.05])}]
    write_roller(tmp_path, ROLLER2)
    raw = tomllib.loads((EXAMPLES / "bounce_bar.toml").read_text()
                       + ROLLER_CAD.replace('roller_motor = "top" }', 'roller_motor = "top", roller2_motor = "bottom" }'))
    bench = parse_bench(raw, tmp_path)
    v = bench_view(build_bench(bench), bench)
    assert v["cads"]["cad.box"]["line"] is None
    json.dumps(v)


def test_the_bench_is_required():
    """bench_view needs the spec as well as the built model: without it there would be no rods and no CAD lines."""
    p = EXAMPLES / "bounce_bar.toml"
    built = build_bench(parse_bench(tomllib.loads(p.read_text()), p.parent))
    with pytest.raises(TypeError):
        bench_view(built)


def test_two_cad_parts_on_a_wheelless_shaft_hold_each_other_to_its_line(tmp_path):
    """Two [[cad]] parts whose slots drive one shaft with no [[wheel]]: the loader holds their joints to one line
    (build._add_shafts), so each gets that line, as a CAD part on a wheeled shaft does (ruling R13). One alone on a
    wheelless shaft sets the line itself and keeps every handle (it isn't listed)."""
    write_roller(tmp_path)
    shaft = '\n[shaft.spare]\nmotor = "KrakenX60"\ntarget_rps = 40\nkP = 0.5\nwheel_inertia = 0.001\n'
    one = ROLLER_CAD.replace('"top"', '"spare"')
    two = one + one.replace('name = "box"', 'name = "box2"').replace("[0.0, 0.3, 0.0608]", "[0.0, 0.6, 0.0608]")
    base = (EXAMPLES / "bounce_bar.toml").read_text() + shaft
    bench = parse_bench(tomllib.loads(base + one), tmp_path)
    assert bench_view(build_bench(bench), bench)["cads"] == {}
    bench = parse_bench(tomllib.loads(base + two), tmp_path)
    v = bench_view(build_bench(bench), bench)
    assert {k: c["line"] for k, c in v["cads"].items()} == {"cad.box": pytest.approx([0.0, 1.0, 0.0]),
                                                           "cad.box2": pytest.approx([0.0, 1.0, 0.0])}
    assert [j["shaft"] for j in v["cads"]["cad.box2"]["joints"]] == ["spare"]
