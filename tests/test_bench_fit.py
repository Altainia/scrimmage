"""Making a Bench fit (scrimmage/bench/fit.py, `scrimmage bench fit`): the idea run at each wheel speed (and hood
angle), reduced to the table the robot's fitted shooter reads."""

import math
import shutil
import tomllib
from pathlib import Path

import pytest

from scrimmage.__main__ import main
from scrimmage.bench.fit import backspin_rps, default_speeds, make_fit
from scrimmage.bench.fitfile import load_fit
from scrimmage.bench.run import run_bench
from scrimmage.bench.spec import BenchError, parse_bench, with_overrides

BENCH = Path(__file__).resolve().parents[1] / "examples" / "bench"
HOODED = BENCH / "hooded.toml"          # one speed-controlled shaft "shooter" at 66.7 rps, hood curve "hood" (140)


def test_backspin_is_signed_about_the_horizontal_axis_across_the_shot():
    w = 2 * math.pi * 5.0
    assert backspin_rps((3.0, 0.0, 3.0), (0.0, -w, 0.0)) == pytest.approx(5.0)     # going +x, spin about -y
    assert backspin_rps((-3.0, 0.0, 3.0), (0.0, w, 0.0)) == pytest.approx(5.0)     # going -x, spin about +y
    assert backspin_rps((0.0, 3.0, 3.0), (w, 0.0, 0.0)) == pytest.approx(5.0)      # going +y, spin about +x
    assert backspin_rps((3.0, 0.0, 3.0), (0.0, w, 0.0)) == pytest.approx(-5.0)     # topspin


def test_default_speeds_bracket_the_ideas_own():
    s = default_speeds(50.0)
    assert len(s) == 6 and s[0] == pytest.approx(20.0) and s[-1] == pytest.approx(60.0) and s[0] < 50.0 < s[-1]


def test_a_fit_matches_a_plain_bench_run_at_its_point():
    """A table point is what the idea does at that wheel speed: the same as the Bench run there."""
    fit = make_fit(HOODED, speeds=[40.0, 66.7], pieces=2)
    assert [p.rps for p in fit.points] == [40.0, 66.7]
    raw = tomllib.loads(HOODED.read_text(encoding="utf-8"))
    one = run_bench(parse_bench(with_overrides(raw, {"inlet.feed.count": 1}), HOODED.parent))
    first = one.pieces[0]
    p = fit.points[1]
    assert p.exit_speed == pytest.approx(first.speed, rel=0.01)
    assert p.counted >= 1 and p.out_fraction == pytest.approx(1.0)
    assert p.energy_j > 0.0 and 0.0 < p.contact_s < 0.5
    assert fit.points[0].exit_speed < p.exit_speed                    # slower wheel, slower shot
    assert fit.lead_shaft == "shooter" and fit.hood == "fixed" and fit.wheel_diameter == pytest.approx(0.1016)
    assert fit.piece["diameter"] == pytest.approx(0.178, rel=0.01)


def test_the_lead_shaft_must_be_named_when_ambiguous(tmp_path):
    with pytest.raises(BenchError, match="ball"):
        make_fit(BENCH / "pinch_car.toml", speeds=[10.0], pieces=1)       # a rigid car, not a ball
    text = HOODED.read_text(encoding="utf-8")
    two = tmp_path / "two.toml"
    two.write_text(text + "\n[shaft.feeder]\nmotor = \"NEO550\"\nwheel_inertia = 0.0001\ntarget_rps = 10.0\n"
                   "kP = 0.1\n", encoding="utf-8")
    with pytest.raises(BenchError, match="feeder") as e:
        make_fit(two, speeds=[40.0], pieces=1)
    assert "shooter" in str(e.value)


def test_an_articulated_fit_sets_the_hood_curves_end():
    fit = make_fit(HOODED, speeds=[50.0, 66.7], hood=("hood", [45.0, 55.0]), pieces=1)
    assert fit.hood == "articulated" and fit.hood_curve == "hood"
    assert sorted({p.hood_deg for p in fit.points}) == [45.0, 55.0] and len(fit.points) == 4
    low = [p.elevation_deg for p in fit.points if p.hood_deg == 45.0]
    high = [p.elevation_deg for p in fit.points if p.hood_deg == 55.0]
    assert min(high) > max(low)
    with pytest.raises(BenchError, match="hood"):
        make_fit(HOODED, speeds=[50.0], hood=("wheel", [45.0]), pieces=1)   # not a curve


def test_bench_fit_cli_writes_the_file(tmp_path, capsys):
    idea = tmp_path / "hooded.toml"
    shutil.copy(HOODED, idea)
    assert main(["bench", "fit", str(idea), "--speeds", "40:66.7:2", "--pieces", "1"]) in (0, None)
    fit = load_fit(tmp_path / "hooded.fit.toml")
    assert len(fit.points) == 2 and fit.idea == "hooded.toml"
    assert "hooded.fit.toml" in capsys.readouterr().out


def test_a_gallery_leaves_fit_files_out(tmp_path):
    from scrimmage.bench.gallery import gallery_files
    shutil.copy(HOODED, tmp_path / "hooded.toml")
    (tmp_path / "hooded.fit.toml").write_text("[fit]\n", encoding="utf-8")
    assert [p.name for p in gallery_files(tmp_path)] == ["hooded.toml"]


def test_a_speed_the_motor_cant_reach_is_refused():
    """A KrakenX60 at 1:1 turns a 4 in. wheel at about 100 rps at most: a 150 rps point would be the wheel at 100
    written down as 150. The fit stops at that point, naming both speeds."""
    with pytest.raises(BenchError, match=r"150 rps.*only reached 1\d\d rps"):
        make_fit(HOODED, speeds=[150.0], pieces=1)


def test_the_same_speed_twice_is_refused_before_anything_runs():
    with pytest.raises(BenchError, match="40 rps.*more than once"):
        make_fit(HOODED, speeds=[40.0, 40.0, 60.0], pieces=1,
                 progress=lambda n, total: pytest.fail("it ran"))
    with pytest.raises(BenchError, match="50.*more than once"):
        make_fit(HOODED, speeds=[40.0, 60.0], hood=("hood", [50.0, 50.0]), pieces=1,
                 progress=lambda n, total: pytest.fail("it ran"))


def test_new_idea_doesnt_offer_a_fit_file_as_an_example():
    from scrimmage.assembler.bench_session import examples
    assert "hooded_fuel" in examples() and not any(e.endswith(".fit") for e in examples())


def test_a_point_with_nothing_out_is_warned_about_without_calling_it_a_jam():
    from scrimmage.bench.fit import warnings
    from scrimmage.bench.fitfile import Fit, FitPoint
    p = FitPoint(rps=40.0, hood_deg=None, exit_speed=math.nan, exit_speed_sd=math.nan, elevation_deg=math.nan,
                 yaw_deg=math.nan, backspin_rps=math.nan, contact_s=math.nan, energy_j=math.nan, counted=0,
                 out_fraction=0.0)
    fit = Fit(path=Path("x.fit.toml"), idea="x.toml", idea_sha256="0", made="", scrimmage="", lead_shaft="s",
              wheel_diameter=0.1, shaft_inertia=0.001, hood="fixed", hood_curve=None, piece={}, feed_speed=1.0,
              points=(p,))
    (w,) = warnings(fit)
    assert "40 rps" in w and "no ball got out" in w and "jam" not in w


CAD_FLYWHEEL = """
[part]
name = "flywheel"
format = 1

[[body]]
name = "frame"
mass = 1.0
geom = [{ box = [0.3, 0.2, 0.01], pos = [0.0, 0.0, -0.2] }]

[[body]]
name = "wheel"
parent = "frame"
mass = 0.3
joint = { name = "wheel", hinge = "y" }
geom = [{ cylinder = [0.0508, 0.1], axis = "y", friction = 1.2, condim = 4 }]

[[motor]]
slot = "wheel_motor"
joint = "wheel"
motor = "KrakenX60"
"""

CAD_FLYWHEEL_IDEA = """
[bench]
name = "cad_flywheel"

[piece]
preset = "2026-fuel"

[shaft.shooter]
motor = "KrakenX60"
wheel_inertia = 0.002
target_rps = 40.0
kP = 0.2

[[cad]]
name = "launcher"
part = "parts/flywheel"
slots = { wheel_motor = "shooter" }

[[inlet]]
name = "drop"
center = [0.0, 0.0, 0.14]
size = [0.001, 0.001, 0.001]
count = 1

[[outlet]]
name = "shot"
center = [0.0, 0.0, -0.8]
size = [3.0, 1.0, 0.2]

[run]
duration = 1.5
"""


def test_a_fit_reads_the_wheel_diameter_of_a_cad_parts_wheel_on_its_lead_shaft(tmp_path):
    """An idea whose lead shaft turns a CAD part's wheel (a [[cad]] part's slot, no [[wheel]] of its own) records
    that wheel's diameter, as it does a [[wheel]]'s: `scrimmage launcher aim` sizes the shot's exit by it, and a fit
    without one (nan) couldn't aim at all."""
    folder = tmp_path / "parts" / "flywheel"
    folder.mkdir(parents=True)
    (folder / "part.toml").write_text(CAD_FLYWHEEL, encoding="utf-8")
    idea = tmp_path / "cad_flywheel.toml"
    idea.write_text(CAD_FLYWHEEL_IDEA, encoding="utf-8")
    fit = make_fit(idea, speeds=[40.0], pieces=1)
    assert fit.lead_shaft == "shooter" and fit.wheel_diameter == pytest.approx(0.1016)
