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
    built = build_bench(parse_bench(tomllib.loads(p.read_text()), p.parent))
    return built, bench_view(built)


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
