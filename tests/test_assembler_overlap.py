"""An idea's shapes inside another part's geometry warn on the idea's tree row (scrimmage/assembler/overlap.py)."""

from pathlib import Path

import tomlkit

from assembler_idea_fixtures import with_tray, write_idea_robot
from scrimmage.assembler import overlap, validate

REPO = Path(__file__).resolve().parents[1]


def _placed(cfg: Path, **parts) -> str:
    """with_tray(cfg) with tray's pos set to parts["tray"]; another name in `parts` adds ideas/launch.toml there."""
    doc = tomlkit.parse(with_tray(cfg))
    for name, pos in parts.items():
        if name == "tray":
            next(p for p in doc["part"] if p["name"] == "tray")["pos"] = pos
        else:
            doc["part"].append({"name": name, "bench": "ideas/launch.toml", "attach": "drive.top", "pos": pos})
    return tomlkit.dumps(doc)


def _overlaps(res) -> list:
    return [w for w in res.warnings if w.field.endswith("/overlap")]


def test_an_idea_inside_the_chassis_warns_on_its_row(tmp_path):
    cfg = write_idea_robot(tmp_path / "r")
    text = _placed(cfg, tray=[0.0, 0.0, 0.0])        # tray's floor plate sunk 5 mm into the chassis's top
    res = validate.check(text, cfg)
    assert res.ok, res.errors
    assert [w.field for w in _overlaps(res)] == ["tray/overlap"]
    msg = next(w.message for w in res.warnings if w.field == "tray/overlap")
    assert "drive" in msg and "floor" in msg and "a ball can be caught there" in msg, msg


def test_two_ideas_overlapping_warn_once(tmp_path):
    cfg = write_idea_robot(tmp_path / "r")
    text = _placed(cfg, tray=[0.0, 0.0, 0.3], launch=[0.05, 0.0, 0.3])   # both plates in the same place, above it
    res = validate.check(text, cfg)
    assert res.ok, res.errors
    ws = _overlaps(res)
    assert [w.field for w in ws] == ["tray/overlap"], ws
    assert "launch" in ws[0].message, ws[0].message


def test_a_flush_mount_doesnt_warn(tmp_path):
    cfg = write_idea_robot(tmp_path / "r")
    for z in (0.005, 0.004):      # the plate's bottom on the chassis's top, and 1 mm into it: within 2 mm
        res = validate.check(_placed(cfg, tray=[0.0, 0.0, z]), cfg)
        assert res.ok, res.errors
        assert not _overlaps(res), (z, _overlaps(res))


def test_an_idea_clear_of_everything_doesnt_warn(tmp_path):
    cfg = write_idea_robot(tmp_path / "r")
    res = validate.check(with_tray(cfg), cfg)
    assert res.ok and not _overlaps(res), res.warnings


def test_configs_without_ideas_warn_as_before():
    for name in ("kitbot.toml", "swerve.toml", "elevator_arm.toml", "climber_robot.toml", "fastmode_range.toml"):
        path = REPO / "configs" / name
        res = validate.check(path.read_text(), path)
        assert res.ok, (name, res.errors)
        assert not _overlaps(res), name
        assert overlap.idea_overlaps(res.world) == []
