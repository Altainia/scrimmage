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
