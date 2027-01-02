"""The bench's 2013 Frisbee (`preset = "2013-frisbee"`, issue 233): a piece preset in launcher/presets.toml with the
disc launcher model's 2013 disc numbers (disc/presets.toml), rigid and flying with drag only."""

import tomllib
from pathlib import Path

import pytest

from scrimmage.bench import report
from scrimmage.bench.build import build_bench
from scrimmage.bench.problems import collect_problems
from scrimmage.bench.run import run_bench
from scrimmage.bench.spec import parse_bench
from scrimmage.disc.inputs import disc_preset
from scrimmage.launcher.inputs import PRESETS
from scrimmage.testrange.pieces import kind_preset

BENCH = '''
[bench]
name = "frisbee toss"
author = "Sam"
idea = "toss a 2013 Frisbee flat out of a slot"
[piece]
{piece}
[[inlet]]
name = "hand"
center = [0.0, 0.0, 0.0]
size = [0.001, 0.001, 0.001]
count = 1
velocity = [6.0, 0.0, 2.0]
[[outlet]]
name = "shot"
center = [0.45, 0.0, 0.0]
size = [0.1, 1.0, 3.0]
[flight]
outlet = "shot"
height = 0.5
target_distance = 3.0
target_height = 1.0
[run]
duration = 0.3
'''


def _text(piece: str = 'preset = "2013-frisbee"') -> str:
    return BENCH.format(piece=piece)


def test_the_piece_preset_has_the_disc_models_numbers():
    # one disc, two tables: the bench's piece preset must agree with the disc launcher model's 2013 disc
    disc, kind = disc_preset("2013-frisbee"), kind_preset("2013-frisbee")
    assert "2013-frisbee" in PRESETS["piece"]
    table = PRESETS["piece"]["2013-frisbee"]
    assert table["diameter"] == disc.diameter and table["length"] == disc.height
    assert kind.mass == disc.mass
    assert kind.inertia[:3] == pytest.approx((disc.ixx, disc.ixx, disc.izz))
    assert kind.extent == pytest.approx(disc.diameter, rel=1e-3) and kind.flat
    assert kind.shape == "cylinder" and kind.form == "rigid" and kind.label == "frisbee"


def test_a_bench_file_naming_the_frisbee_loads_checks_and_runs(tmp_path):
    f = tmp_path / "frisbee.toml"
    f.write_text(_text(), encoding="utf-8")
    bench, problems = collect_problems(f)
    assert bench is not None and not [p for p in problems if p.severity == "error"], problems
    piece, disc = bench.piece, disc_preset("2013-frisbee")
    assert piece.kind == "rigid" and piece.shape == "cylinder" and piece.name == "2013-frisbee"
    assert piece.mass == disc.mass and piece.inertia == pytest.approx((disc.ixx, disc.ixx, disc.izz))
    built = build_bench(bench)
    body = built.layout.piece_bodies[0]
    assert built.model.body_mass[body] == pytest.approx(disc.mass)
    # thrown by hand and flown in [flight]: drag only, so it lands somewhere ahead
    result = run_bench(bench)
    lands = report.landings(result)
    assert len(lands) == 1 and lands[0][1].floor[0] > 2.0 and lands[0][1].flight_time > 0.3


def test_the_frisbee_may_say_it_is_a_disc():
    # `shape = "disc"` is the bench's word for a short cylinder, which the preset is
    bench = parse_bench(tomllib.loads(_text('preset = "2013-frisbee"\nshape = "disc"')), Path("."))
    assert bench.piece.shape == "cylinder"
