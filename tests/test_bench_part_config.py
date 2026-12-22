"""`[[part]] bench = "..."`: a Bench idea as a robot part (parts/bench_part.py, parts/assemble.py)."""
import shutil
from pathlib import Path

import mujoco
import pytest

from range_fixtures import KITBOT, range_cfg
from scrimmage.parts.model import PartError
from scrimmage.world import World

EXAMPLES = Path(__file__).resolve().parent.parent / "examples" / "bench"


def _idea(tmp_path, text=None, name="hooded_fuel.toml"):
    p = tmp_path / name
    if text is None:
        shutil.copy(EXAMPLES / name, p)
    else:
        p.write_text(text)
    return p


def _cfg(part: dict, with_range=True) -> dict:
    entry = {"name": "shooter", "bench": "hooded_fuel.toml", "attach": "drive.top", "pos": [0.0, 0.0, 0.6], **part}
    cfg = range_cfg(part=[*KITBOT, entry])
    if not with_range:
        cfg.pop("range")
    return cfg


def test_a_bench_part_builds_its_bodies_and_slots(tmp_path):
    _idea(tmp_path)
    w = World(_cfg({"ids": {"shooter": "PWM:3"}}), tmp_path)
    m = w.model
    assert m.body("shooter.frame").id > 0
    assert m.body("shooter.shooter").id > 0
    assert m.joint("shooter.shooter").type == mujoco.mjtJoint.mjJNT_HINGE
    motors = w.parts.bindings["motor"]
    b = next(b for b in motors if b["name"] == "shooter.shooter")
    assert b["joint"] == "shooter.shooter"


def test_dropped_bench_keys_are_warned_once(tmp_path):
    _idea(tmp_path)
    w = World(_cfg({"ids": {"shooter": "PWM:3"}}), tmp_path)
    msg = "shooter: the Bench's target_rps for shooter is left out; the robot code drives it"
    assert [str(x) for x in w.warnings].count(msg) == 1, w.warnings


def test_a_bench_part_refuses_grip(tmp_path):
    _idea(tmp_path)
    with pytest.raises(PartError) as e:
        World(_cfg({"grip": "aluminum"}), tmp_path)
    assert ("shooter", "grip") in e.value.fields, e.value.fields


def test_a_bench_part_needs_the_fields_ball(tmp_path):
    text = (EXAMPLES / "hooded_fuel.toml").read_text().replace('preset = "2026-fuel"', 'preset = "2022-cargo"')
    _idea(tmp_path, text)
    with pytest.raises(PartError) as e:
        World(_cfg({}), tmp_path)
    assert "2022-cargo" in str(e.value) and "2026-fuel" in str(e.value), str(e.value)
    assert ("shooter", "bench") in e.value.fields, e.value.fields


def test_a_bench_part_needs_the_fields_ball_numbers_not_just_its_name(tmp_path):
    text = (EXAMPLES / "hooded_fuel.toml").read_text().replace('preset = "2026-fuel"',
                                                               'preset = "2026-fuel"\nmass = 0.3')
    _idea(tmp_path, text)
    with pytest.raises(PartError) as e:
        World(_cfg({}), tmp_path)
    assert ("shooter", "bench") in e.value.fields, e.value.fields


def test_a_bench_part_with_a_rigid_piece_says_only_balls_run(tmp_path):
    text = (EXAMPLES / "hooded_fuel.toml").read_text().replace('preset = "2026-fuel"', 'preset = "2025-coral"')
    _idea(tmp_path, text)
    with pytest.raises(PartError) as e:
        World(_cfg({}), tmp_path)
    msg = str(e.value)
    assert "2025-coral" in msg and "only balls run on a robot for now" in msg and "this field plays" not in msg, msg
    with pytest.raises(PartError):
        World(_cfg({}, with_range=False), tmp_path)


def test_a_bench_part_without_mass_counts_1_kg_and_says_so(tmp_path):
    _idea(tmp_path)
    w = World(_cfg({}), tmp_path)
    assert w.model.body("shooter.frame").mass[0] == pytest.approx(1.0)
    assert any("mass" in str(x) and x.startswith("shooter:") for x in map(str, w.warnings)), w.warnings
    w2 = World(_cfg({"mass": 2.5}), tmp_path)
    assert w2.model.body("shooter.frame").mass[0] == pytest.approx(2.5)
    assert not any("counts as 1 kg" in str(x) for x in w2.warnings)


def test_a_bench_part_cant_be_the_root(tmp_path):
    _idea(tmp_path)
    cfg = range_cfg(part=[{"name": "shooter", "bench": "hooded_fuel.toml"}, *KITBOT])
    with pytest.raises(PartError) as e:
        World(cfg, tmp_path)
    assert ("shooter", "attach") in e.value.fields, e.value.fields


def test_a_bench_part_without_a_range_is_built_and_noted(tmp_path):
    _idea(tmp_path)
    w = World(_cfg({}, with_range=False), tmp_path)
    assert w.model.body("shooter.shooter").id > 0
    assert any("no balls" in str(x) for x in w.warnings), w.warnings


def test_a_bench_part_with_a_bad_file_names_its_key(tmp_path):
    _idea(tmp_path, "[bench]\nname = 'x'\n[nonsense]\n")
    with pytest.raises(PartError) as e:
        World(_cfg({}), tmp_path)
    assert ("shooter", "bench") in e.value.fields, e.value.fields
