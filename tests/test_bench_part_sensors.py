"""Sensors mount on a Bench idea's bodies by name (`<part>.frame`, `<part>.<shaft>`) and see the balls in it."""
from range_fixtures import KITBOT, drive, range_cfg
from scrimmage.world import World
from test_bench_part_physics import LIPS, PLATE, R, ball_at


def test_a_beam_break_on_an_idea_sees_its_ball(tmp_path):
    (tmp_path / "idea.toml").write_text(PLATE + LIPS)
    z = 0.005 + R
    beam = {"name": "bin", "kind": "beam", "body": "intake.frame", "from": [0.0, 0.14, z], "to": [0.0, -0.14, z]}
    cfg = range_cfg(part=[*KITBOT, {"name": "intake", "bench": "idea.toml", "attach": "drive.top",
                                    "pos": [0.0, 0.0, 0.4]}], sensor=[beam])
    w = World({**cfg, "range": {**cfg["range"], "floor_balls": True}}, tmp_path)
    w.test_range.reset(floor_balls=False)
    drive(w, 0.2)
    assert not w.sensors.reading("bin").on
    ball_at(w, 0, (0, 0, z + 0.003))
    drive(w, 0.5)
    assert w.sensors.reading("bin").on
