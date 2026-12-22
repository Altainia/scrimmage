"""Two Bench ideas placed outlet to inlet, their bounds overlapping: a ball in both is held by one of them at a time
(its log's held_by), counted once, and its log's outcome agrees with the counts (testrange/ideas.py IdeaWatch)."""
from handoff_fixtures import TRAY_OUT
from range_fixtures import KITBOT, drive, range_cfg
from test_bench_part_physics import PLATE, R, ball_at


def _two_plates(tmp_path):
    from scrimmage.world import World
    (tmp_path / "a.toml").write_text(TRAY_OUT)
    (tmp_path / "b.toml").write_text(PLATE.replace('name = "tray"', 'name = "tray2"'))
    parts = KITBOT + [
        {"name": "intake", "bench": "a.toml", "attach": "drive.top", "pos": [-0.2, 0.0, 0.4]},
        {"name": "second", "bench": "b.toml", "attach": "drive.top", "pos": [0.2, 0.0, 0.4]}]
    cfg = range_cfg(part=parts)
    w = World({**cfg, "range": {**cfg["range"], "floor_balls": True}}, tmp_path)
    w.test_range.reset(floor_balls=False)
    drive(w, 0.3)
    return w


def test_a_ball_rolling_from_one_idea_into_the_next_is_held_once(tmp_path):
    w = _two_plates(tmp_path)
    r = w.test_range
    ball_at(w, 0, (0.0, 0.0, 0.005 + R + 0.002), vel=(1.0, 0, 0))   # on A's plate, rolling toward its outlet and B
    dt = w.model.opt.timestep
    holders, after_outlet = [], set()
    for _ in range(int(0.8 / dt)):
        drive(w, dt)
        c, log = r.counts(), r.ball_log()[0]
        assert c["ledger"]["robot"] == 0
        assert c["held"] + c["on_field"] == 1, (c, log)           # one ball in play, counted once
        assert c["held"] == (log["held_by"] is not None), (c, log)
        assert (log["outcome"] == "held") == (log["held_by"] is not None), (c, log)
        assert log["held_by"] in (None, "intake", "second")
        if not holders or holders[-1] != log["held_by"]:
            holders.append(log["held_by"])
        if log["idea_outlet"] == "out":
            after_outlet.add(log["held_by"])
    assert holders[:2] == ["intake", "second"], holders     # A held it, then B took it over
    assert "intake" not in after_outlet                     # through A's outlet: A lets go
    assert "second" in after_outlet                         # ... and B, whose bounds it is in, holds it
