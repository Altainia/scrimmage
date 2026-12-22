"""Robots carrying Bench ideas at the ends of the counted ball path (`[shooter] intake_part` / `launcher_part`)."""

from __future__ import annotations

import copy
from pathlib import Path

from range_fixtures import KITBOT, LAUNCHER, SHOOTER, STAGE_PARTS, drive, range_cfg
from test_bench_part_physics import PLATE, R
from test_bench_part_states import OUTLET

# A tray whose outlet `out` is the hand-off point (centre [0.22, 0, 0.08], size [0.1, 0.3, 0.2]).
TRAY_OUT = PLATE + OUTLET
# A launcher idea: one inlet `feed` just above the plate, sending a ball along +x, and the outlet `out`.
LAUNCH = PLATE + f"""
[[inlet]]
name = "feed"
center = [-0.1, 0, {0.005 + R + 0.01}]
size = [0.01, 0.01, 0.01]
count = 1
velocity = [1, 0, 0]
""" + OUTLET


def handoff_cfg(tmp_path: Path, intake: str | None = None, launcher: str | None = None, **shooter) -> dict:
    """A robot whose [shooter] names a Bench idea for the intake (`intake` is its text) and/or the launcher
    (`launcher`); the other end is the stock part. Writes intake.toml / shooter.toml into `tmp_path`. `shooter`
    overrides are merged into [shooter], a None value removing that key."""
    parts = copy.deepcopy(KITBOT) + copy.deepcopy(STAGE_PARTS[:2])
    if launcher is None:
        parts.append(copy.deepcopy(LAUNCHER))
    sec = copy.deepcopy(SHOOTER)
    sec.pop("intake", None)
    if intake is not None:
        (tmp_path / "intake.toml").write_text(intake)
        parts.append({"name": "intake", "bench": "intake.toml", "attach": "drive.top", "pos": [0.25, 0.0, 0.4]})
        sec["intake_part"] = "intake"
    if launcher is not None:
        (tmp_path / "shooter.toml").write_text(launcher)
        parts.append({"name": "shooter", "bench": "shooter.toml", "attach": "drive.top", "pos": [-0.25, 0.0, 0.45]})
        sec["launcher_part"] = "shooter"
        for k in ("part", "wheels", "hood"):
            sec.pop(k)
        sec["lanes"] = [0.0]
    sec.update(copy.deepcopy(shooter))
    return range_cfg(part=parts, shooter={k: v for k, v in sec.items() if v is not None})


def handoff_world(tmp_path: Path, intake: str | None = None, launcher: str | None = None, **shooter):
    """A World on handoff_cfg with floor balls built, then reset off and settled 0.3 s: spare balls to place."""
    from scrimmage.world import World
    cfg = handoff_cfg(tmp_path, intake, launcher, **shooter)
    w = World({**cfg, "range": {**cfg["range"], "floor_balls": True}}, tmp_path)
    w.test_range.reset(floor_balls=False)
    drive(w, 0.3)
    return w
