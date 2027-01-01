"""`terrain sweep`: the fast-mode sample's robot driven straight over the 2026 BUMP (ranges/2026-bump.toml) at a few
speeds by the built-in driver, no robot program.

The stock chassis's bumpers sit 0.02 m up and reach 0.176 m past this robot's front wheel axles (bumper 0.08 m plus
module_inset 0.096 m): an approach angle of atan(0.02 / 0.176) = 6.5 deg. At 1 m/s they stop against the BUMP.
The sweeps here raise the bumpers to CLEARANCE, 0.06 m: atan(0.06 / 0.176) = 18.8 deg, which clears the 15 deg ramp
outright. test_default_bumpers_stop_against_the_bump pins the stock chassis's limit. The angle only says when the
bumper touches the ramp: measured (docs/guide/terrain.md), bumpers from about 0.022 m up ride up it, but at 1 m/s the
HDPE's grip can't drag a robot with less than about 0.046 m of clearance over the crest
(test_low_bumpers_ride_up_the_ramp_and_hang_on_the_crest pins 0.03 m).
"""

from __future__ import annotations

import csv
import math
import re
from pathlib import Path

import copy

import pytest

from range_fixtures import KITBOT, range_cfg
from scrimmage.__main__ import main
from scrimmage.protocol import HalState
from scrimmage.world import World
from scrimmage.terrain.sweep import Limits, Row, SweepError, sweep

ROOT = Path(__file__).resolve().parents[1]
CLEARANCE = 0.06             # m: bumpers this high clear the BUMP's 15 deg ramps (see the module docstring)
OVERHANG = 0.08 + 0.096      # m: configs/fastmode.toml's front bumper face past its front wheel axles
BUMP_DEG = 15.0
ELEVATOR_UP = 0.9            # m of the elevator's 1 m travel


def carpet_of_balls(tmp_path: Path, config: Path) -> Path:
    """`config` with its range's one row of balls made a patch of them, from the far toe to 1.7 m past it: a robot
    that leaves the BUMP's far side in the air lands on FUEL, wherever in there its trajectory (which differs a
    little between machines) brings it down."""
    text = (ROOT / "scrimmage" / "testrange" / "ranges" / "2026-bump.toml").read_text(encoding="utf-8")
    patch = ", ".join(f"[{5.28 + 0.18 * i:.2f}, {2.063 + 0.18 * j:.3f}]" for i in range(10) for j in range(6))
    text, n = re.subn(r"(?m)^at = \[\[.*$", f"at = [{patch}]", text)
    assert n == 1
    (tmp_path / "balls.toml").write_text(text, encoding="utf-8")
    config.write_text(config.read_text().replace('file = "2026-bump"', 'file = "balls.toml"'))
    return config


def bump_config(tmp_path: Path, clearance: float | None = CLEARANCE, balls: bool = True) -> Path:
    """configs/fastmode.toml's robot (its device IDs kept: a team's config, unchanged) on ranges/2026-bump.toml, its
    chassis's bumpers `clearance` up (None: the stock default), with or without the range's row of balls."""
    text = (ROOT / "configs" / "fastmode.toml").read_text()
    text = re.sub(r"(?m)^start_pose = .*$", "", text)      # the range's start places the robot
    if clearance is not None:
        text = text.replace('stock = "chassis"', f'stock = "chassis"\nbumper_clearance = {clearance}', 1)
    text += f'\n[range]\nfile = "2026-bump"\nstart = "approach"\nfloor_balls = {str(balls).lower()}\n'
    path = tmp_path / "fastmode_bump.toml"
    path.write_text(text)
    return path


@pytest.mark.parametrize("on_range", [False, True])
def test_world_external_runs_each_step_before_physics(on_range):
    """World.external is called once a step, after the motors drive and before mj_step, with or without a range:
    a force it puts on the robot's free joint moves the robot."""
    cfg = range_cfg() if on_range else {"part": copy.deepcopy(KITBOT)}
    w = World(cfg, None)
    x0 = w.robot_pose()[0]
    calls = []

    def push_forward(d):
        calls.append(float(d.time))
        d.qfrc_applied[w.free_dadr] += 200.0       # N along world x

    w.external = push_forward
    for _ in range(200):
        w.step(HalState())
    assert len(calls) == 200 and calls[0] == 0.0
    assert w.robot_pose()[0] - x0 > 0.01


def test_the_test_bumpers_clear_the_bump():
    assert math.degrees(math.atan(CLEARANCE / OVERHANG)) == pytest.approx(18.8, abs=0.05)
    assert math.degrees(math.atan(CLEARANCE / OVERHANG)) > BUMP_DEG
    assert math.degrees(math.atan(0.02 / OVERHANG)) < BUMP_DEG


def test_sweep_rows_and_limit_on_the_2026_bump(tmp_path):
    result = sweep(bump_config(tmp_path), "bump", [1.0, 2.0, 3.0, 4.0], {}, Limits())
    rows = result.rows
    assert [r.speed for r in rows] == [1.0, 2.0, 3.0, 4.0]
    assert all(r.crossed for r in rows)
    # faster leaves the ground higher, up to landing on the balls past the bump: from there the bounce off the
    # balls sets the peak, and it differs between machines (3 m/s: 0.12 m here, 0.17 m on CI's runners). At 1 and
    # 2 m/s the robot only hops off the toe's lip and its side bumpers brush the crest: both gaps are about 0.012 m,
    # and which is larger differs between machines (0.0120 and 0.0124 here, 0.0140 and 0.0121 on Windows CI).
    slow, fast = rows[:2], [r for r in rows[2:] if not r.landed_on_balls]
    assert all(r.peak_gap < 0.02 for r in slow) and not any(r.landed_on_balls for r in slow), rows
    assert fast and all(r.peak_gap > max(x.peak_gap for x in slow) + 0.02 for r in fast), rows
    assert rows[-1].peak_gap > rows[0].peak_gap
    assert not any(r.tipped or r.stranded for r in rows[:2])
    assert not rows[-1].passes(Limits())                  # 4 m/s lands on the balls past the bump and tips
    assert rows[0].peak_gap <= Limits().gap            # a crawl is safe, so there is a limit
    assert result.limit_speed is not None
    # the limit is the fastest speed with it and every slower row passing
    passing = [r.passes(Limits()) for r in rows]
    k = passing.index(False) if False in passing else len(rows)
    assert result.limit_speed == rows[k - 1].speed
    assert all(abs(r.peak_pitch) > 10.0 for r in rows)    # at least most of the 15 deg climb


def test_landing_is_past_the_crest_after_the_jump(tmp_path):
    """At 3 m/s the robot jumps off the crest and lands down the far ramp (its front wheels are 0.25 m ahead of its
    CoM). With FUEL there instead of bare carpet, the row says it landed on balls."""
    row = sweep(bump_config(tmp_path, balls=False), "bump", [3.0], {}, Limits()).rows[0]
    assert row.air_time > 0.05
    assert 0.2 < row.landing < 1.0
    assert not row.landed_on_balls
    assert sweep(carpet_of_balls(tmp_path, bump_config(tmp_path)), "bump", [3.0], {}, Limits()).rows[0].landed_on_balls


def test_holding_the_elevator_up_changes_peak_pitch(tmp_path):
    """Top-heavy, the robot pitches further nose down off the crest. No balls: landing on them would decide it."""
    cfg = bump_config(tmp_path, balls=False)
    down = sweep(cfg, "bump", [1.5], {}, Limits()).rows[0]
    up = sweep(cfg, "bump", [1.5], {"elevator.carriage": ELEVATOR_UP}, Limits()).rows[0]
    assert up.peak_pitch > down.peak_pitch + 3.0, (down, up)


def test_default_bumpers_stop_against_the_bump(tmp_path):
    """The stock chassis's 0.02 m bumpers (a 6.5 deg approach angle on this robot) meet the 15 deg ramp: the robot
    stops with its bumper on the ramp, the row says it didn't cross, and so no speed is safe. (Faster, it can bash its
    way over; the limit still needs every slower speed to pass.)"""
    result = sweep(bump_config(tmp_path, clearance=None), "bump", [1.0], {}, Limits())
    row = result.rows[0]
    assert not row.crossed and row.peak_pitch < -3.0          # nose up against the ramp, short of 15 deg
    assert not row.passes(Limits())
    assert result.limit_speed is None


def test_the_bumpers_bottom_not_their_height_decides_whether_they_catch_on_the_ramp(tmp_path):
    """bumper_clearance (the bumpers' vertical offset) is what meets the ramp; bumper_height only moves their top. The
    raised test bumpers (0.06 m up) made short, 0.08 m tall, still cross at 1 m/s; the stock 0.02 m ones made tall,
    0.16 m, still catch on the ramp."""
    def with_height(clearance, height):
        path = bump_config(tmp_path, clearance=clearance)
        path.write_text(path.read_text().replace(f"bumper_clearance = {clearance}",
                                                 f"bumper_clearance = {clearance}\nbumper_height = {height}", 1))
        return sweep(path, "bump", [1.0], {}, Limits()).rows[0]
    assert with_height(CLEARANCE, 0.08).crossed
    caught = with_height(0.02, 0.16)
    assert not caught.crossed and caught.peak_pitch < -3.0


def test_low_bumpers_ride_up_the_ramp_and_hang_on_the_crest(tmp_path):
    """docs/guide/terrain.md's measured table: bumpers 0.03 m up (atan(0.03 / 0.176) = 9.7 deg, under the ramp's 15 deg)
    touch the ramp but slide up it. At 1 m/s the robot then hangs on the crest, its side bumpers across it (under the
    breakover clearance, and the HDPE's 0.6 is all the grip its wheels have); at 1.5 m/s it crosses."""
    assert math.degrees(math.atan(0.03 / OVERHANG)) < BUMP_DEG
    slow, faster = sweep(bump_config(tmp_path, clearance=0.03), "bump", [1.0, 1.5], {}, Limits()).rows
    assert not slow.crossed and slow.peak_pitch < -13.0           # nose up: the whole front climbed the ramp
    assert faster.crossed


def test_bumpers_slide_over_the_crest_with_their_own_friction(tmp_path):
    """Bumpers 0.05 m up, under the breakover clearance, brush the crest: they slide across it with their own 0.3, not
    the HDPE's 0.6, so at 1 m/s the wheels drag the robot over (it hung there while the bumpers had 0.6). Measured,
    the robot hangs up to about 0.045 m (docs/guide/terrain.md)."""
    row, = sweep(bump_config(tmp_path, clearance=0.05), "bump", [1.0], {}, Limits()).rows
    assert row.crossed and not row.stranded


def test_cli_writes_csv_and_md(tmp_path, capsys):
    out = tmp_path / "out"
    main(["terrain", "sweep", str(bump_config(tmp_path)), "--element", "bump", "--speeds", "1:2:1",
          "--set", "elevator.carriage=0.5", "--out", str(out)])
    with open(out / "sweep.csv", newline="") as f:
        rows = list(csv.DictReader(f))
    assert [float(r["speed"]) for r in rows] == [1.0, 2.0]
    assert {"speed", "peak_gap", "air_time", "landing", "peak_pitch", "peak_roll", "peak_tilt", "tipped", "stranded",
            "landed_on_balls", "crossed", "pass"} <= set(rows[0])
    md = (out / "sweep.md").read_text(encoding="utf-8")
    assert "| speed" in md and "elevator.carriage = 0.5" in md and "speed limit over bump" in md
    printed = capsys.readouterr().out
    assert "speed limit over bump" in printed and str(out / "sweep.csv") in printed


def test_unknown_element_or_joint_errors_clearly(tmp_path, capsys):
    cfg = bump_config(tmp_path)
    with pytest.raises(SweepError, match=r"no element 'bunp'.*elements: bump"):
        sweep(cfg, "bunp", [1.0], {}, Limits())
    with pytest.raises(SweepError, match=r"no joint 'elevator\.carrige'.*joints: .*elevator\.carriage"):
        sweep(cfg, "bump", [1.0], {"elevator.carrige": 0.5}, Limits())
    with pytest.raises(SystemExit) as e:
        main(["terrain", "sweep", str(cfg), "--element", "bump", "--speeds", "1:2:1", "--set", "elevator.carriage"])
    assert e.value.code == 2
    assert "--set" in capsys.readouterr().err


def test_a_differential_drive_is_driven_too(tmp_path):
    """The kitbot (tests/range_fixtures.py, a 6-wheel differential drive) with its bumpers 0.06 m up: they reach
    0.15 m past its front axle, an approach angle of atan(0.06 / 0.15) = 21.8 deg. The driver turns its wheels with
    no azimuth to hold, and it crosses."""
    path = tmp_path / "kitbot_bump.toml"
    path.write_text('''
[[part]]
name = "drive"
stock = "chassis"
length = 0.66
width = 0.6
mass = 47.0
frame_height = 0.1
bumper_clearance = 0.06

[[part]]
name = "dt"
stock = "differential"
attach = "drive.center"
ids = { left = "PWM:0", right = "PWM:1" }

[range]
file = "2026-bump"
start = "approach"
floor_balls = false
''')
    row = sweep(path, "bump", [1.0], {}, Limits()).rows[0]
    assert row.crossed and not (row.tipped or row.stranded)


def test_the_tilt_limit_is_on_tilt_not_pitch_and_roll_apart():
    """Pitch 25 deg with roll 20 deg at once is a tilt of acos(cos 25 cos 20) = 31.6 deg: over a 30 deg limit though
    each is under it. That diagonal is where top-heavy robots tip."""
    tilt = math.degrees(math.acos(math.cos(math.radians(25.0)) * math.cos(math.radians(20.0))))
    assert tilt == pytest.approx(31.6, abs=0.05)
    row = Row(speed=2.0, peak_gap=0.01, air_time=0.0, landing=None, peak_pitch=25.0, peak_roll=20.0, peak_tilt=tilt,
              tipped=False, stranded=False, landed_on_balls=False)
    assert not row.passes(Limits(tilt=30.0))
    assert row.passes(Limits(tilt=32.0))


def test_each_speed_runs_from_a_fresh_world(tmp_path):
    """A row doesn't depend on the runs before it: reset puts the balls back and clears the monitor's latches. The
    first run lands on the FUEL past the bump and scatters it; whether it then tips is chaotic, so the test needs only
    that the first run disturbed the world."""
    cfg = carpet_of_balls(tmp_path, bump_config(tmp_path))
    alone = sweep(cfg, "bump", [3.0], {}, Limits()).rows[0]
    after = sweep(cfg, "bump", [3.5, 3.0], {}, Limits()).rows
    assert after[0].landed_on_balls
    assert after[1] == alone
