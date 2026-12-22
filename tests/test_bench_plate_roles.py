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


# ----------------------------------------------------------------------------------- a belt follows its shaft

import math  # noqa: E402

import mujoco  # noqa: E402
import numpy as np  # noqa: E402

from scrimmage.bench.build import build_bench  # noqa: E402
from scrimmage.bench.run import run_bench  # noqa: E402
from scrimmage.bench.squishy import SquishyContacts  # noqa: E402

PULLEY = 0.05        # choice: m, a 2 in pulley
RPS = 5.0            # choice: the belt then runs at 5 x pi x 0.05 = 0.785 m/s
BELT_TOL = 0.1       # choice: m/s, as test_bench_surface_speed's rigid NOTE


def _belt_raw(piece: str, rps: float | None = RPS, duration: float = 1.5, motor: bool = True,
              inlet_v=(0.0, 0.0, 0.0), outlet: bool = False) -> dict:
    shaft = {"wheel_inertia": 0.001}
    if motor:
        shaft |= {"motor": "KrakenX60", "gearing": 10.0, "target_rps": rps, "kP": 2.0}
    z = 0.076 if piece == "2026-fuel" else 0.03
    raw = {"bench": {"name": "belt"}, "piece": {"preset": piece}, "shaft": {"s": shaft},
           "plate": [{"name": "belt", "center": [0.0, 0.0, -0.05], "size": [5.0, 1.0, 0.1], "role": "belt",
                      "shaft": "s", "pulley_diameter": PULLEY}],
           "inlet": [{"name": "drop", "center": [0.0, 0.0, z], "size": [0.001] * 3, "count": 1,
                      "velocity": list(inlet_v)}],
           "run": {"duration": duration}}
    if outlet:
        raw["outlet"] = [{"name": "end", "center": [1.0, 0.0, z], "size": [0.1, 1.0, 0.3]}]
    return raw


def _mean_vx(raw: dict, t_end: float, window: float = 0.1) -> float:
    result = run_bench(parse_bench(raw, HERE), trace_hz=100.0)
    (piece,) = result.pieces
    path = np.array(piece.path)
    assert path[-1, 0] >= t_end - 1e-6, piece.status
    a = path[np.argmin(np.abs(path[:, 0] - (t_end - window)))]
    b = path[np.argmin(np.abs(path[:, 0] - t_end))]
    return float((b[1] - a[1]) / (b[0] - a[0]))


def test_a_belt_runs_at_its_shafts_surface_speed():
    v = _mean_vx(_belt_raw("2024-note"), 1.5)
    assert v == pytest.approx(RPS * math.pi * PULLEY, abs=BELT_TOL)


def test_a_belt_on_a_shaft_turning_back_carries_back():
    raw = _belt_raw("2024-note")
    raw["shaft"]["s"] = {"wheel_inertia": 0.001, "motor": "KrakenX60", "gearing": 10.0, "voltage": -3.0}
    assert _mean_vx(raw, 1.5) < -0.3


def test_a_belt_carries_a_ball():
    raw = _belt_raw("2026-fuel", duration=2.0)
    piece = parse_bench(raw, HERE).piece
    k = float(np.mean(piece.inertia)) / (piece.mass * (piece.ball.diameter / 2) ** 2)
    belt = RPS * math.pi * PULLEY
    assert k / (1 + k) * belt < _mean_vx(raw, 2.0) < belt


def test_a_belts_load_reaches_its_shaft():
    raw = _belt_raw("2026-fuel")
    raw["wheel"] = [{"name": "w", "shaft": "s", "center": [0.0, 2.0, 0.5], "diameter": 0.1, "width": 0.05}]
    bench = parse_bench(raw, HERE)
    built = build_bench(bench)
    m, lay = built.model, built.layout
    d = mujoco.MjData(m)
    sq = SquishyContacts(built, bench)
    r = bench.piece.ball.diameter / 2
    q, v = lay.piece_qpos[0], lay.piece_qvel[0]
    d.qpos[q:q + 3] = (0.0, 0.0, r - 0.004)
    d.qpos[q + 3:q + 7] = [1, 0, 0, 0]
    d.qvel[v:v + 6] = (0.2, 0.0, 0.0, 0.0, 0.0, 0.0)
    dof = lay.shaft_dof["s"]
    d.qvel[dof] = 2 * math.pi * RPS
    mujoco.mj_forward(m, d)
    from scrimmage.bench.build import set_belt_speeds
    set_belt_speeds(m, d, lay)
    d.qfrc_applied[:] = 0.0
    d.xfrc_applied[:] = 0.0
    sq.apply(d)
    f = d.xfrc_applied[lay.piece_bodies[0], :3]
    assert abs(f[0]) > 0.1                          # the belt really pulls the ball
    assert d.qfrc_applied[dof] == pytest.approx(-f[0] * PULLEY / 2, rel=1e-9)


def test_a_free_belt_is_dragged_by_a_ball():
    raw = _belt_raw("2026-fuel", motor=False, inlet_v=(1.0, 0.0, 0.0), duration=1.0)
    result = run_bench(parse_bench(raw, HERE), trace_hz=100.0)
    m = result.built.model
    adr = int(m.jnt_qposadr[m.joint("shaft:s").id])
    turned = result.trace[-1][1][adr] - result.trace[0][1][adr]   # rad: a ball rolling +x turns it forward
    assert turned > 0.2 * 2 * math.pi


@pytest.mark.parametrize("piece", ["2026-fuel", "2024-note"])
def test_belts_pass_the_energy_check(piece):
    result = run_bench(parse_bench(_belt_raw(piece, duration=5.0, outlet=True), HERE))
    (p,) = result.pieces
    assert p.status == "out", p.status
    assert result.energy and all(e.ok for e in result.energy), result.energy


def test_the_editor_offers_the_plate_roles():
    from scrimmage.bench.fields import fields_payload
    p = fields_payload()
    assert p["fields"]["plate.role"]["choices"] == "plate_roles"
    assert p["choices"]["plate_roles"] == ["part", "floor", "belt"]
    assert p["fields"]["plate.pulley_diameter"]["length"] is True
    assert p["fields"]["plate.shaft"]["choices"] == "shafts"


def test_a_loaded_belt_shows_its_load_on_the_shaft():
    """A belt shaft's stats read its pieces as a wheel shaft's do: the speed drop and the work per piece."""
    raw = _belt_raw("2026-fuel", duration=3.0, outlet=True)
    raw["shaft"]["s"] |= {"kP": 0.05}
    raw["inlet"][0] |= {"count": 3, "rate": 2.0}
    result = run_bench(parse_bench(raw, HERE))
    stats = result.shafts["s"]
    assert stats.energy_per_piece_j > 0.0, stats
    assert stats.drop_pct > 0.0, stats
    assert all("s" in p.touches for p in result.pieces if p.status == "out")


def test_a_ball_against_a_belts_end_doesnt_turn_it():
    """A push on the belt's end face goes through the pulley's axle: only the pull along the belt's surface turns
    its shaft."""
    raw = _belt_raw("2026-fuel")
    bench = parse_bench(raw, HERE)
    built = build_bench(bench)
    m, lay = built.model, built.layout
    d = mujoco.MjData(m)
    sq = SquishyContacts(built, bench)
    r = bench.piece.ball.diameter / 2
    q = lay.piece_qpos[0]
    d.qpos[q:q + 3] = (2.5 + r - 0.004, 0.0, -0.05)   # pressed 4 mm into the belt's +x end, level with its middle
    d.qpos[q + 3:q + 7] = [1, 0, 0, 0]
    mujoco.mj_forward(m, d)
    d.qfrc_applied[:] = 0.0
    d.xfrc_applied[:] = 0.0
    sq.apply(d)
    assert d.xfrc_applied[lay.piece_bodies[0], 0] > 1.0     # the end face pushes the ball away
    assert d.qfrc_applied[lay.shaft_dof["s"]] == pytest.approx(0.0, abs=1e-9)


def test_a_note_pushed_against_a_belts_end_doesnt_turn_it():
    raw = _belt_raw("2024-note", motor=False, duration=1.0, inlet_v=(-1.0, 0.0, 0.0))
    # the belt's top at z = 0 from x = -0.5 to 0.5; the NOTE slides on a floor beyond its +x end, into that end
    raw["plate"][0] |= {"center": [0.0, 0.0, -0.05], "size": [1.0, 1.0, 0.1]}
    raw["plate"].append({"name": "floor", "center": [1.0, 0.0, -0.105], "size": [1.0, 1.0, 0.01]})
    raw["inlet"][0]["center"] = [0.8, 0.0, -0.07]
    result = run_bench(parse_bench(raw, HERE), trace_hz=100.0)
    m = result.built.model
    adr = int(m.jnt_qposadr[m.joint("shaft:s").id])
    turned = abs(result.trace[-1][1][adr] - result.trace[0][1][adr])
    assert turned < 0.01 * 2 * math.pi, turned
