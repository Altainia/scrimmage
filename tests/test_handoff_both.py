"""Both ends of the counted path Bench ideas (`[shooter] intake_part` and `launcher_part`), and the consumers that
assumed a launcher part: the aiming table and a block run's goal counts."""

import pytest
import tomlkit

from handoff_fixtures import LAUNCH, TRAY_OUT, handoff_cfg, handoff_world
from range_fixtures import KITBOT, STAGE_PARTS, drive, range_cfg
from scrimmage.testrange.aim import AimError, load_model
from test_bench_part_physics import R, ball_at

OUT = (0.22, 0.0, 0.08)     # TRAY_OUT's outlet `out`, in the intake idea's frame


def _state(w, i):
    return w.test_range.balls.state[i].value


def test_both_ends_hold_the_ball_once_all_the_way(tmp_path):
    w = handoff_world(tmp_path, intake=TRAY_OUT, launcher=LAUNCH)
    r, dt = w.test_range, w.model.opt.timestep
    # inside the intake idea short of its outlet, rolling into it (placed in the outlet, it is taken the first step)
    ball_at(w, 0, (0.0, 0.0, 0.005 + R + 0.002), vel=(1.5, 0, 0))
    seen, launched_at = [], None
    for step in range(int(round(3.0 / dt))):
        drive(w, dt, p5=1.0, p6=1.0)
        counts, log = r.counts(), r.ball_log()[0]
        if launched_at is None and counts["fired"] == 1:
            launched_at = step
            assert log["idea_outlet"] == "out" and log["launcher_status"] == "launched", log
        if launched_at is not None and log["held_by"] is not None:
            break   # LAUNCH throws at about 1 m/s along +x, into the intake idea's tray ahead of it: a new story
        where = (log["held_by"], _state(w, 0))
        if not seen or seen[-1] != where:
            seen.append(where)
        if launched_at is None:     # held once: by the intake idea, the path, then the launcher idea
            assert counts["held"] == 1 and counts["on_field"] == 0, (step, counts, log)
        else:                       # from the launch step on: through the launcher idea's outlet, no longer held
            assert counts["held"] == 0 and counts["fired"] == 1, (step, counts, log)
    assert launched_at is not None, seen
    assert step > launched_at + 10, (step, launched_at)     # it flew free a while
    assert seen == [("intake", "field"), (None, "robot"), ("shooter", "field"), (None, "field")], seen
    assert r.counts()["fired"] == 1


def test_aim_needs_a_launcher_ideas_fit(tmp_path):
    path = tmp_path / "robot.toml"
    path.write_text(tomlkit.dumps(handoff_cfg(tmp_path, intake=TRAY_OUT, launcher=LAUNCH)), encoding="utf-8")
    with pytest.raises(AimError, match=r"launcher_part = \"shooter\"") as e:
        load_model(path, "hub_blue")
    assert "Fit for a robot…" in str(e.value)


def test_a_block_run_reports_goals_with_a_launcher_idea(tmp_path):
    from scrimmage.blocks.program import loads
    from scrimmage.blocks.run import TestRun, world_for
    (tmp_path / "robot.toml").write_text(tomlkit.dumps(handoff_cfg(tmp_path, intake=TRAY_OUT, launcher=LAUNCH)),
                                         encoding="utf-8")
    program = loads('[test]\nrobot = "robot.toml"\n\n[[block]]\ndo = "wait"\nseconds = 0.1\n',
                    tmp_path / "idle.test.toml")
    world = world_for(program)
    assert world.test_range.shooter is None
    result = TestRun(world, program).run()
    assert isinstance(result.goals, dict), result.goals
    assert result.goals == world.test_range.counts()["goals"]


def test_ideas_without_a_shooter_pass_balls_physically(tmp_path):
    from scrimmage.world import World
    (tmp_path / "intake.toml").write_text(TRAY_OUT)
    (tmp_path / "shooter.toml").write_text(LAUNCH)
    parts = KITBOT + STAGE_PARTS[:2] + [
        {"name": "intake", "bench": "intake.toml", "attach": "drive.top", "pos": [0.25, 0.0, 0.4]},
        {"name": "shooter", "bench": "shooter.toml", "attach": "drive.top", "pos": [-0.25, 0.0, 0.45]}]
    cfg = range_cfg(part=parts)
    w = World({**cfg, "range": {**cfg["range"], "floor_balls": True}}, tmp_path)
    w.test_range.reset(floor_balls=False)
    drive(w, 0.3)
    assert w.test_range.ball_path is None
    ball_at(w, 0, OUT)
    drive(w, 0.5)
    assert _state(w, 0) == "field"
    assert w.test_range.ball_log()[0]["idea_outlet"] == "out"
    assert w.test_range.counts()["ledger"]["robot"] == 0
