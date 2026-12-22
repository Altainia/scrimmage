"""A plate's role (part, floor or belt): what it is when the idea goes on a robot, and a belt a shaft drives."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from scrimmage.bench.spec import BenchError, load_bench, parse_bench

HERE = Path(__file__).resolve().parent

HEAD = """
[bench]
name = "roles"
[piece]
preset = "2026-fuel"
[shaft.s]
wheel_inertia = 0.001
[[inlet]]
name = "feed"
center = [0.0, 0.0, 0.2]
size = [0.001, 0.001, 0.001]
[[outlet]]
name = "out"
center = [2.0, 0.0, 0.0]
size = [0.1, 0.1, 0.1]
"""


def _plate(**keys) -> str:
    lines = ['[[plate]]', 'name = "p"', 'center = [0.0, 0.0, -0.01]', 'size = [1.0, 0.3, 0.02]']
    for k, v in keys.items():
        lines.append(f"{k} = {v!r}".replace("'", '"'))
    return "\n".join(lines) + "\n"


def _parse(text: str):
    return parse_bench(tomllib.loads(HEAD + text), HERE)


def _refused(text: str) -> BenchError:
    with pytest.raises(BenchError) as e:
        _parse(text)
    return e.value


def test_a_plate_is_a_part_by_default():
    (p,) = _parse(_plate()).plates
    assert (p.role, p.shaft, p.pulley_diameter) == ("part", None, None)


def test_a_floor_plate_keeps_its_surface_speed():
    bench = _parse(_plate(role="floor", surface_speed=1.0))
    (p,) = bench.plates
    assert p.role == "floor" and p.surface_speed == 1.0
    assert any("moves its surface" in w for w in bench.warnings)


def test_a_belt_names_its_shaft_and_pulley():
    bench = _parse(_plate(role="belt", shaft="s", pulley_diameter_in=2))
    (p,) = bench.plates
    assert p.role == "belt" and p.shaft == "s"
    assert p.pulley_diameter == pytest.approx(0.0508)
    assert not any("moves its surface" in w for w in bench.warnings)


@pytest.mark.parametrize("missing", ["shaft", "pulley_diameter"])
def test_a_belt_without_a_shaft_or_pulley_is_refused(missing):
    keys = {"role": "belt", "shaft": "s", "pulley_diameter": 0.05}
    del keys[missing]
    assert missing in str(_refused(_plate(**keys)))


def test_a_belt_with_a_surface_speed_is_refused():
    assert "surface_speed" in str(_refused(_plate(role="belt", shaft="s", pulley_diameter=0.05, surface_speed=1.0)))


@pytest.mark.parametrize("key, value", [("shaft", "s"), ("pulley_diameter", 0.05)])
def test_shaft_or_pulley_without_belt_is_refused(key, value):
    assert "role" in str(_refused(_plate(role="floor", **{key: value})))
    assert "role" in str(_refused(_plate(**{key: value})))


def test_an_unknown_role_is_refused():
    msg = str(_refused(_plate(role="conveyor")))
    assert "part" in msg and "floor" in msg and "belt" in msg


def test_a_belt_on_an_undefined_shaft_is_refused():
    err = _refused(_plate(role="belt", shaft="nope", pulley_diameter=0.05))
    assert "'nope'" in str(err) and "s" in str(err)
    assert err.key == "plate.p.shaft"


def test_a_belt_shaft_from_an_include_is_found(tmp_path):
    (tmp_path / "shafts.toml").write_text("[shaft.s]\nwheel_inertia = 0.001\n")
    main = 'include = ["shafts.toml"]\n' + HEAD.replace("[shaft.s]\nwheel_inertia = 0.001\n", "")
    (tmp_path / "idea.toml").write_text(main + _plate(role="belt", shaft="s", pulley_diameter=0.05))
    (p,) = load_bench(tmp_path / "idea.toml").plates
    assert p.shaft == "s"
