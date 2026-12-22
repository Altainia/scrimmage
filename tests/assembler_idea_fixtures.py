"""A robot folder with Bench ideas beside it (ideas/), for the Robot tab's server and browser tests."""

from __future__ import annotations

from pathlib import Path

import tomlkit

from handoff_fixtures import LAUNCH, TRAY_OUT
from range_fixtures import range_cfg, shooter_cfg
from test_bench_part_physics import R

# A motorized shaft `roller` and one inlet `feed` dropping a ball onto the tray's floor plate.
TRAY_EXTRA = f"""
[shaft.roller]
motor = "NEO"
control = "free"
wheel_inertia = 0.0005

[[wheel]]
name = "roller"
shaft = "roller"
center = [0.1, 0, 0.09]
axis = [0, 1, 0]
diameter = 0.05
width = 0.2
tread = "40A"

[[inlet]]
name = "feed"
center = [-0.1, 0, {0.005 + R + 0.01}]
size = [0.01, 0.01, 0.01]
count = 1
"""
# An idea tried with a rigid piece: listed, but it can't go on a robot (only balls run there for now).
BRICK = """
[bench]
name = "brick"

[piece]
preset = "2025-coral"

[[plate]]
name = "floor"
center = [0, 0, 0]
size = [0.3, 0.3, 0.01]
material = "polycarbonate"
"""


def write_idea_robot(folder: Path, *, shooter: bool = False, rigid: bool = False) -> Path:
    """`folder`/robot.toml (the kitbot on the 2026 range; with `shooter`, the stock launcher, its stages and a
    [shooter] with a [shooter.intake] zone) and its ideas: ideas/tray.toml (a tray with a motorized shaft `roller`,
    an inlet `feed` and an outlet `out`), ideas/launch.toml (named launch) and, with `rigid`, ideas/brick.toml (a rigid piece). The
    robot carries no idea yet. Returns the config's path."""
    folder = Path(folder)
    ideas = folder / "ideas"
    ideas.mkdir(parents=True, exist_ok=True)
    (ideas / "tray.toml").write_text(TRAY_OUT + TRAY_EXTRA, encoding="utf-8")
    (ideas / "launch.toml").write_text(LAUNCH.replace('name = "tray"', 'name = "launch"', 1), encoding="utf-8")
    if rigid:
        (ideas / "brick.toml").write_text(BRICK, encoding="utf-8")
    cfg = shooter_cfg() if shooter else range_cfg()
    path = folder / "robot.toml"
    path.write_text(tomlkit.dumps(cfg), encoding="utf-8")
    return path


def with_tray(cfg: Path) -> str:
    """The config text of `cfg` with the idea ideas/tray.toml on the chassis's top, weighing 2 kg."""
    doc = tomlkit.parse(cfg.read_text())
    doc["part"].append({"name": "tray", "bench": "ideas/tray.toml", "attach": "drive.top", "pos": [0.0, 0.0, 0.3],
                        "mass": 2.0})
    return tomlkit.dumps(doc)


def with_two_ideas(cfg: Path) -> str:
    """The config text of `cfg` with both ideas on: tray on the chassis's top turned 30 degrees (rot [0, 0, 30]),
    and launch on the tip of a stock arm that is itself pitched (its rot [0, 20, 0]), launch turned on it too."""
    doc = tomlkit.parse(cfg.read_text())
    doc["part"].append({"name": "tray", "bench": "ideas/tray.toml", "attach": "drive.top", "pos": [0.0, 0.0, 0.3],
                        "rot": [0.0, 0.0, 30.0], "mass": 2.0})
    doc["part"].append({"name": "arm", "stock": "arm", "attach": "drive.top", "pos": [-0.2, 0.0, 0.5],
                        "rot": [0.0, 20.0, 0.0]})
    doc["part"].append({"name": "launch", "bench": "ideas/launch.toml", "attach": "arm.tip", "pos": [0.0, 0.0, 0.1],
                        "rot": [0.0, 0.0, -15.0], "mass": 1.0})
    return tomlkit.dumps(doc)
