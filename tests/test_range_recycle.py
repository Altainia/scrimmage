"""Field sources and sinks (scrimmage/testrange/recycle.py): the [[source]] and [[sink]] tables, their checks, and the
config's [[range.source]] / [[range.sink]], added to the range file's."""
import tomllib
from pathlib import Path

import pytest

from scrimmage.checks import shown
from scrimmage.testrange.spec import RangeError, load_range, parse_range

ROOT = Path(__file__).resolve().parents[1]
HEAD = '''
[range]
name = "t"
ball = "2026-fuel"
'''
SOURCE = '[[source]]\nname = "s"\ncenter = [3.0, 4.0]\n'


def parse(tmp_path, text):
    return parse_range(tomllib.loads(text), tmp_path / "r.toml")


def with_center(bad, center):
    """The bad line, and a center unless it is the bad one."""
    return bad + "\n" + ("" if bad.startswith("center") else f"center = {center}\n")


def section(tmp_path, text):
    from scrimmage.assembler.templates import new_config
    from scrimmage.testrange.build import parse_range_section

    return parse_range_section(tomllib.loads(new_config("standin") + '\n[range]\nfile = "2026"\n' + text), tmp_path)


def f27(x, y):
    """A world point (the 2026 corner frame) in WPILib 2027's field frame, as a config's zone center is written."""
    from scrimmage.parts.field import FIELD_LENGTH, FIELD_WIDTH

    return [round(FIELD_LENGTH / 2 - x, 6), round(FIELD_WIDTH / 2 - y, 6)]


def test_a_floor_source_parses_with_its_defaults(tmp_path):
    rng = parse(tmp_path, HEAD + SOURCE)
    (s,) = rng.sources
    assert (s.name, s.center) == ("s", (3.0, 4.0))
    assert (s.at, s.size, s.keep, s.interval, s.kind) == ("floor", (1.0, 1.0), 6, 0.5, None)


def test_a_source_takes_its_settings(tmp_path):
    (s,) = parse(tmp_path, HEAD + SOURCE + 'size = [2.0, 0.5]\nkeep = 50\ninterval = 0.05\nkind = "2026-fuel"\n'
                 ).sources
    assert (s.size, s.keep, s.interval, s.kind) == ((2.0, 0.5), 50, 0.05, "2026-fuel")


def test_a_robot_source_parses(tmp_path):
    (s,) = parse(tmp_path, HEAD + '[[source]]\nname = "r"\nat = "robot"\nkeep = 3\n').sources
    assert (s.at, s.center, s.size, s.keep) == ("robot", None, None, 3)


def test_a_sink_parses(tmp_path):
    (k,) = parse(tmp_path, HEAD + '[[sink]]\nname = "k"\ncenter = [1.0, 1.0]\n').sinks
    assert (k.name, k.center, k.size, k.height) == ("k", (1.0, 1.0), (1.0, 1.0), 0.3)


@pytest.mark.parametrize("bad, words", [
    ('keep = 0', "keep"), ('keep = 51', "keep"), ('keep = 2.5', "keep"), ('interval = 0.01', "interval"),
    ('at = "air"', "at"), ('center = [99.0, 1.0]', "inside"), ('size = [0.0, 1.0]', "size"),
    ('colour = "red"', "unknown key"), ('kind = "nope"', "kind")])
def test_a_bad_source_is_refused(tmp_path, bad, words):
    with pytest.raises(RangeError, match=r"\[\[source\]\] #1") as e:
        parse(tmp_path, HEAD + '[[source]]\nname = "s"\n' + with_center(bad, "[3.0, 4.0]"))
    assert words in str(e.value)


def test_a_source_needs_a_center_on_the_floor(tmp_path):
    with pytest.raises(RangeError, match=r"\[\[source\]\] #1 's' is missing required key 'center'"):
        parse(tmp_path, HEAD + '[[source]]\nname = "s"\n')


def test_an_area_reaching_off_the_field_is_refused(tmp_path):
    with pytest.raises(RangeError, match=r"inside the field"):
        parse(tmp_path, HEAD + '[[source]]\nname = "s"\ncenter = [0.2, 4.0]\n')


@pytest.mark.parametrize("bad, words", [
    ('height = 0', "height"), ('size = [1.0]', "size"), ('center = [1.0, 99.0]', "inside"),
    ('keep = 3', "unknown key")])
def test_a_bad_sink_is_refused(tmp_path, bad, words):
    with pytest.raises(RangeError, match=r"\[\[sink\]\] #1") as e:
        parse(tmp_path, HEAD + '[[sink]]\nname = "k"\n' + with_center(bad, "[1.0, 1.0]"))
    assert words in str(e.value)


@pytest.mark.parametrize("key", ["center", "size"])
def test_a_robot_source_takes_no_area(tmp_path, key):
    with pytest.raises(RangeError, match=rf"\[\[source\]\] #1 'r'.*{key}"):
        parse(tmp_path, HEAD + f'[[source]]\nname = "r"\nat = "robot"\n{key} = [3.0, 4.0]\n')


def test_two_robot_sources_are_refused(tmp_path):
    text = HEAD + '[[source]]\nname = "a"\nat = "robot"\n[[source]]\nname = "b"\nat = "robot"\n'
    with pytest.raises(RangeError, match=r"\[\[source\]\] #2 'b'.*one.*'a'"):
        parse(tmp_path, text)


def test_source_names_are_unique(tmp_path):
    with pytest.raises(RangeError, match=r"\[\[source\]\] #2 's' shares its name"):
        parse(tmp_path, HEAD + SOURCE + SOURCE)
    with pytest.raises(RangeError, match=r"\[\[sink\]\] #2 'k' shares its name"):
        parse(tmp_path, HEAD + '[[sink]]\nname = "k"\ncenter = [1.0, 1.0]\n' * 2)
    rng = parse(tmp_path, HEAD + SOURCE + '[[sink]]\nname = "s"\ncenter = [1.0, 1.0]\n')   # a source and a sink may
    assert (rng.sources[0].name, rng.sinks[0].name) == ("s", "s")


def test_a_sink_over_a_source_warns(tmp_path):
    rng = parse(tmp_path, HEAD + SOURCE + '[[sink]]\nname = "k"\ncenter = [3.5, 4.0]\n')
    assert len(rng.sinks) == 1
    (w,) = [shown(w) for w in rng.warnings if "'k'" in shown(w)]
    assert "'s'" in w
    apart = parse(tmp_path, HEAD + SOURCE + '[[sink]]\nname = "k"\ncenter = [4.0, 4.0]\n')     # edges touching
    assert not [w for w in apart.warnings if "'k'" in shown(w)]


def test_a_configs_range_adds_zones_to_the_file(tmp_path):
    sec = section(tmp_path, '[[range.source]]\nname = "s"\ncenter = [5.27, 0.035]\n'
                            '[[range.sink]]\nname = "k"\ncenter = [-1.73, 0.035]\nheight = 0.5\n')
    base = load_range("2026", ROOT)
    assert sec.range.name == base.name and len(sec.range.goals) == len(base.goals)
    assert [s.name for s in sec.range.sources] == ["s"] and sec.range.sources[0].keep == 6
    assert [(k.name, k.height) for k in sec.range.sinks] == [("k", 0.5)]


def test_a_configs_bad_zone_names_its_key(tmp_path):
    from scrimmage.parts.model import PartError

    with pytest.raises(PartError, match=r"\[\[range\.source\]\] #1 's' keep"):
        section(tmp_path, '[[range.source]]\nname = "s"\ncenter = [5.27, 0.035]\nkeep = 0\n')
    with pytest.raises(PartError, match=r"^\[range\] source: source must be an array of tables"):
        section(tmp_path, 'source = 3\n')


def test_a_config_zone_named_as_the_files_is_refused(tmp_path):
    from scrimmage.parts.model import PartError
    from scrimmage.testrange.recycle import with_zones

    (tmp_path / "r.toml").write_text(HEAD + SOURCE, encoding="utf-8")
    rng = load_range("r.toml", tmp_path)
    with pytest.raises(RangeError, match=r"\[\[range\.source\]\] #1 's' shares its name"):
        with_zones(rng, [{"name": "s", "center": f27(5.0, 4.0)}], [])
    from scrimmage.testrange.build import parse_range_section

    cfg = {"range": {"file": "r.toml", "source": [{"name": "s", "center": f27(5.0, 4.0)}]}}
    with pytest.raises(PartError, match=r"\[\[range\.source\]\] #1 's' shares its name"):
        parse_range_section(cfg, tmp_path)
    with pytest.raises(PartError, match=r"\[\[range\.sink\]\] #2 'k' shares its name"):
        section(tmp_path, '[[range.sink]]\nname = "k"\ncenter = [5.27, 0.035]\n' * 2)


def test_a_config_robot_source_with_the_files_is_refused(tmp_path):
    from scrimmage.testrange.recycle import with_zones

    (tmp_path / "r.toml").write_text(HEAD + '[[source]]\nname = "a"\nat = "robot"\n', encoding="utf-8")
    rng = load_range("r.toml", tmp_path)
    with pytest.raises(RangeError, match=r"\[\[range\.source\]\] #1 'b'.*one.*'a'"):
        with_zones(rng, [{"name": "b", "at": "robot"}], [])


def test_a_config_sink_over_the_files_source_warns(tmp_path):
    from scrimmage.testrange.recycle import with_zones

    (tmp_path / "r.toml").write_text(HEAD + SOURCE, encoding="utf-8")
    rng = with_zones(load_range("r.toml", tmp_path), [], [{"name": "k", "center": f27(3.0, 4.5)}])
    assert len([w for w in rng.warnings if "'k'" in shown(w)]) == 1


def test_without_zones_the_range_is_as_before(tmp_path):
    rng = load_range("2026", ROOT)
    assert rng.sources == () and rng.sinks == ()
    sec = section(tmp_path, "")
    assert sec.range.sources == () and sec.range.sinks == ()
    assert sec.range.warnings == rng.warnings


# ------------------------------------------------------------------------------------------------ in the world

import mujoco  # noqa: E402
import numpy as np  # noqa: E402

from range_fixtures import range_2026, range_cfg, shooter_cfg  # noqa: E402
from scrimmage.protocol import HalState  # noqa: E402
from scrimmage.testrange.balls import BallState  # noqa: E402
from scrimmage.testrange.build import BALL_BITS  # noqa: E402

AWAY = (1.5, 1.5, 0.0)          # a robot pose clear of the zones below (the intake range's field is 16.5 x 8.1 m)
AREA = (6.0, 4.0)               # a floor source's center, on open carpet
HUB = (4.625, 4.035)            # hub_blue's opening center (scrimmage/testrange/ranges/2026.toml)
RIM = 1.829


def zone_world(cfg: dict, away: bool = True):
    """A World on `cfg`, the robot moved clear of the zones (unless `away` is false) and the range reset there."""
    from scrimmage.world import World

    w = World(cfg, None)
    if away:
        w.set_robot_pose(*AWAY)
        w.test_range.reset()
    return w


def intake_range(**zones) -> dict:
    """The intake range's [range] with `zones` (source=[...], sink=[...])."""
    return {"file": "intake", "floor_balls": True, **zones}


def advance(w, seconds):
    hal = HalState()
    for _ in range(int(round(seconds / w.model.opt.timestep))):
        w.step(hal)


def in_area(w, center=AREA, size=(1.0, 1.0)) -> list[int]:
    """The in-play balls whose center is inside the area."""
    b = w.test_range.balls
    pos = b.positions()
    return [i for i in np.flatnonzero(b.field).tolist()
            if abs(pos[i, 0] - center[0]) <= size[0] / 2 and abs(pos[i, 1] - center[1]) <= size[1] / 2]


def made_balls(w) -> list[int]:
    """The in-play balls that came from a source (their log's origin)."""
    b = w.test_range.balls
    return [i for i in np.flatnonzero(b.field).tolist() if b.log[i].origin == "source"]


def test_a_floor_source_keeps_its_area_filled():
    w = zone_world(shooter_cfg(range=intake_range(source=[{"name": "s", "center": f27(*AREA)}])))
    rt = w.test_range
    # its reserve: its keep and as many again as the robot holds, so the area refills while the robot is full
    assert len(w.parts.layout.source_slots["s"]) == 6 + 4
    here = in_area(w)
    assert len(here) == 6 and rt.recycler.made == {"s": 6}
    b = rt.balls
    assert all(abs(b.position(i)[2] - b.rest_z_of(i)) < 1e-9 for i in here)
    for i in here[:2]:              # the intake takes two
        rt.ball_path.store(i)
    assert len(in_area(w)) == 4
    advance(w, 1.0 + 0.002)
    assert len(in_area(w)) == 6 and rt.recycler.made == {"s": 8}
    assert rt.ball_path.held() == 2
    c = rt.counts()
    assert c["made"] == {"s": 8} and c["sunk"] == {}


def test_a_robot_source_tops_up_the_robot():
    cfg = shooter_cfg(shooter={"hopper": {"capacity": 5}},
                      range=intake_range(source=[{"name": "r", "at": "robot", "keep": 3}]))
    w = zone_world(cfg)
    rt = w.test_range
    assert len(w.parts.layout.source_slots["r"]) == 3
    assert rt.ball_path.held() == 3 and rt.recycler.made == {"r": 3}
    lane = next(k for k, h in enumerate(rt.ball_path.hopper) if h)
    i = rt.ball_path.hopper[lane].popleft()          # shot out of the field
    rt.balls.set_state(i, BallState.OUT)
    rt.balls.park(i)
    advance(w, 0.5 + 0.002)
    assert rt.ball_path.held() == 3 and rt.recycler.made == {"r": 4}
    assert rt.balls.state[i] == BallState.ROBOT and rt.balls.log[i].origin == "source"


def test_a_robot_source_without_a_ball_path_is_refused():
    from scrimmage.parts.model import PartError
    from scrimmage.world import World

    with pytest.raises(PartError, match=r'\[\[range\.source\]\] #1 \'r\' \(at = "robot"\).*\[shooter\]'):
        World(range_cfg(range=intake_range(source=[{"name": "r", "at": "robot", "keep": 2}])), None)


def test_a_robot_source_over_capacity_is_refused():
    from scrimmage.parts.model import PartError
    from scrimmage.world import World

    with pytest.raises(PartError, match=r'\[\[range\.source\]\] #1 \'r\' \(at = "robot"\) keep = 5 is more.*capacity = 4'):
        World(shooter_cfg(range=intake_range(source=[{"name": "r", "at": "robot", "keep": 5}])), None)


def test_scored_balls_come_back(tmp_path):
    """Review focus 1: a robot that scores every ball keeps getting balls back, past what its reserve alone holds. On
    the 2026 range without its hubs' exits (#273): with them a scored ball comes back out of the hub instead."""
    cfg = shooter_cfg(range={"file": str(range_2026(tmp_path, exits=False)), "floor_balls": False,
                             "source": [{"name": "r", "at": "robot", "keep": 2}]})
    w = zone_world(cfg)
    rt = w.test_range
    assert len(w.parts.layout.source_slots["r"]) == 2
    path, b = rt.ball_path, rt.balls
    for _ in range(10):
        assert path.held() == 2
        lane = next(k for k, h in enumerate(path.hopper) if h)
        i = path.hopper[lane].popleft()             # shot, as a launch would: into the hub from above
        b.place(i, np.array([HUB[0], HUB[1], RIM + 0.2]), np.zeros(3), np.zeros(3), BALL_BITS)
        for _ in range(3000):
            advance(w, 0.001)
            if b.state[i] == BallState.SCORED:
                break
        assert b.state[i] == BallState.SCORED
        advance(w, 0.5 + 0.002)
    assert path.held() == 2
    assert rt.recycler.made == {"r": 12} and rt.counts()["goals"]["hub_blue"] == 10


def test_a_sink_takes_a_ball_and_a_source_reuses_it():
    cfg = range_cfg(range=intake_range(source=[{"name": "s", "center": f27(*AREA), "keep": 1}],
                                       sink=[{"name": "k", "center": f27(10.0, 2.0)}]))
    w = zone_world(cfg)
    rt, b = w.test_range, w.test_range.balls
    assert len(w.parts.layout.source_slots["s"]) == 1      # no [shooter]: the robot holds none
    (i,) = in_area(w)
    b.put(i, (10.0, 2.0, b.rest_z_of(i)), BALL_BITS)          # rolled into the sink
    advance(w, 0.002)
    assert b.state[i] == BallState.SPARE and rt.recycler.sunk == {"k": 1}
    advance(w, 0.5)
    assert in_area(w) == [i] and rt.recycler.made == {"s": 2}       # its reserve used up: the sunk ball again
    assert b.log[i].origin == "source" and b.log[i].outcome == "on_field"
    assert rt.counts()["sunk"] == {"k": 1}


def test_a_ball_flying_over_a_sink_stays():
    cfg = range_cfg(range=intake_range(sink=[{"name": "k", "center": f27(10.0, 2.0), "height": 0.3}]))
    w = zone_world(cfg)
    rt, b = w.test_range, w.test_range.balls
    i = 0                                                   # the intake range's floor ball
    b.place(i, np.array([10.0, 2.0, 1.0]), np.zeros(3), np.zeros(3), BALL_BITS)
    advance(w, 0.002)
    assert b.state[i] == BallState.FIELD and rt.recycler.sunk == {"k": 0}
    advance(w, 0.6)                                         # it falls into it
    assert b.state[i] == BallState.SPARE and rt.recycler.sunk == {"k": 1}


def test_a_held_ball_over_a_sink_stays():
    """Review focus 3: a ball a Bench idea holds over a sink is not taken."""
    cfg = range_cfg(range=intake_range(sink=[{"name": "k", "center": f27(10.0, 2.0)}]))
    w = zone_world(cfg)
    rt, b = w.test_range, w.test_range.balls
    b.put(0, (10.0, 2.0, b.rest_z_of(0)), BALL_BITS)
    b.log[0].held_by = "tray"
    advance(w, 0.01)
    assert b.state[0] == BallState.FIELD and rt.recycler.sunk == {"k": 0}


def robot_touches(w) -> list[int]:
    """The balls touching the robot now."""
    m, d = w.model, w.data
    mujoco.mj_forward(m, d)
    root = m.body_rootid[w.robot_body]
    b = w.test_range.balls
    out = []
    for c in d.contact[:d.ncon]:
        g1, g2 = int(c.geom1), int(c.geom2)
        for g, other in ((g1, g2), (g2, g1)):
            i = int(b.ball_of_geom(g))
            if i >= 0 and m.body_rootid[m.geom_bodyid[other]] == root:
                out.append(i)
    return out


def test_the_robot_over_a_source_blocks_it():
    """Review focus 2: no ball is made inside the robot."""
    cfg = range_cfg(range=intake_range(source=[{"name": "s", "center": f27(*AREA), "size": [0.4, 0.4],
                                                "keep": 3}]))
    w = zone_world(cfg, away=False)
    w.set_robot_pose(*AREA, 0.0)          # over the whole area
    w.test_range.reset()
    rt = w.test_range
    assert rt.recycler.made == {"s": 0} and in_area(w, size=(0.4, 0.4)) == []
    advance(w, 0.6)
    assert rt.recycler.made == {"s": 0}
    w.set_robot_pose(*AWAY)
    advance(w, 0.5 + 0.002)
    assert rt.recycler.made == {"s": 1}


def test_a_robot_over_part_of_a_source_gets_no_ball_touching_it():
    """Its corners and slanted edges too: at headings from 0 to 84 degrees, six seeds each."""
    cfg = range_cfg(range=intake_range(source=[{"name": "s", "center": f27(*AREA), "size": [2.0, 2.0],
                                                "keep": 40}]))
    w = zone_world(cfg, away=False)
    for seed in range(6):
        for heading in range(0, 90, 7):
            w.set_robot_pose(*AREA, float(heading))
            w.test_range.reset(seed=seed)
            assert w.test_range.recycler.made["s"] >= 10
            assert robot_touches(w) == [], (seed, heading)


def test_a_moving_robot_gets_no_ball_made_into_it():
    """The spots are checked against where the robot is now, not where the last step left it."""
    cfg = range_cfg(range=intake_range(source=[{"name": "s", "center": f27(*AREA), "size": [2.0, 2.0],
                                                "keep": 40, "interval": 0.05}]))
    w = zone_world(cfg, away=False)
    w.set_robot_pose(AREA[0] - 1.5, AREA[1], 0.0)
    w.test_range.reset()
    rt, b = w.test_range, w.test_range.balls
    for i in made_balls(w):                 # an empty area, so the source makes a ball every interval
        b.set_state(i, BallState.OUT)
        b.park(i)
    m, d = w.model, w.data
    hits = []
    put = b.put

    def watched(i, pos, bits, quat=None):
        put(i, pos, bits, quat)
        hits.extend(k for k in robot_touches(w) if k == i)

    b.put = watched
    hal = HalState()
    for _ in range(1500):                   # the robot slid through the area at 2 m/s
        d.qvel[w.free_dadr] = 2.0
        w.step(hal)
    assert rt.recycler.made["s"] > 40 and hits == []


def test_a_source_on_a_bump_makes_no_ball_inside_it():
    """A raised fixed element (the 2026 bump) is no place for a ball at carpet height; the carpet beside it is."""
    on = range_cfg(range={"file": "2026", "floor_balls": False,
                          "source": [{"name": "s", "center": f27(4.625, 5.557), "size": [0.8, 0.8]}]})
    w = zone_world(on)
    assert w.test_range.recycler.made == {"s": 0}
    beside = range_cfg(range={"file": "2026", "floor_balls": False,
                              "source": [{"name": "s", "center": f27(5.5, 5.557), "size": [0.8, 0.8], "keep": 10}]})
    w = zone_world(beside)
    b = w.test_range.balls
    made = made_balls(w)
    assert len(made) >= 5
    mujoco.mj_forward(w.model, w.data)
    for c in w.data.contact[:w.data.ncon]:
        if b.ball_of_geom(c.geom1) >= 0 or b.ball_of_geom(c.geom2) >= 0:
            assert c.dist > -1e-3
    advance(w, 0.2)
    assert all(np.linalg.norm(b.velocity(i)) < 0.5 for i in made)


def test_an_idea_robots_area_fills_while_its_idea_holds_balls(tmp_path):
    """A Bench idea holds balls in play (held_by): the floor reserve has room for a keep more."""
    from test_bench_part_physics import LIPS, PLATE
    from range_fixtures import KITBOT

    (tmp_path / "idea.toml").write_text(PLATE + LIPS)
    tray = {"name": "intake", "bench": "idea.toml", "attach": "drive.top", "pos": [0.0, 0.0, 0.4]}
    cfg = range_cfg(part=[*KITBOT, tray],
                    range=intake_range(source=[{"name": "s", "center": f27(*AREA), "keep": 3}]))
    from scrimmage.world import World

    w = World(cfg, tmp_path)
    w.set_robot_pose(*AWAY)
    advance(w, 0.3)                         # the robot settles on the carpet
    w.test_range.reset()
    rt, b = w.test_range, w.test_range.balls
    assert len(w.parts.layout.source_slots["s"]) == 3 + 3
    d, frame = w.data, w.model.body("intake.frame").id
    for k, i in enumerate(in_area(w)[:2]):   # the idea picks two up
        at = d.xpos[frame] + d.xmat[frame].reshape(3, 3) @ np.array([0.07 * (2 * k - 1), 0.0, 0.006 + 0.075])
        b.place(i, at, np.zeros(3), np.zeros(3), BALL_BITS)
    advance(w, 1.0 + 0.002)
    assert sum(b.log[i].held_by == "intake" for i in range(b.n)) == 2
    assert len(in_area(w)) == 3 and rt.recycler.made == {"s": 5}


def test_balls_are_not_made_on_each_other():
    cfg = range_cfg(range=intake_range(source=[{"name": "s", "center": f27(*AREA), "keep": 20, "interval": 0.05}]))
    w = zone_world(cfg)
    b = w.test_range.balls
    near = []                               # each made ball's least gap to an in-play ball, less their radii, then
    put = b.put

    def watched(i, pos, bits, quat=None):
        others = [k for k in np.flatnonzero(b.field).tolist() if k != i]
        gaps = [np.linalg.norm(b.position(k) - np.array(pos)) - b.radius[k] - b.radius[i] for k in others]
        near.append(min(gaps) if gaps else np.inf)
        put(i, pos, bits, quat)

    b.put = watched
    w.test_range.reset()                    # the reset fills it while spots are clear, then a ball each 0.05 s
    advance(w, 2.0)
    assert len(near) >= 15 and len(made_balls(w)) >= 15
    assert min(near) >= -1e-9


def test_reset_starts_the_zones_over():
    """Review focus 4: the same balls made in the same places for the same seed, the counts back to zero."""
    cfg = shooter_cfg(range=intake_range(source=[{"name": "s", "center": f27(*AREA)}],
                                         sink=[{"name": "k", "center": f27(10.0, 2.0)}]))
    w = zone_world(cfg)
    rt, b = w.test_range, w.test_range.balls
    first = {i: b.position(i).copy() for i in made_balls(w)}
    i = next(iter(first))
    b.put(i, (10.0, 2.0, b.rest_z_of(i)), BALL_BITS)
    advance(w, 0.6)
    assert rt.recycler.sunk == {"k": 1} and rt.recycler.made["s"] == 7
    rt.reset()
    assert rt.recycler.made == {"s": 6} and rt.recycler.sunk == {"k": 0}
    again = {i: b.position(i).copy() for i in made_balls(w)}
    assert again.keys() == first.keys() and all(np.allclose(again[i], first[i]) for i in first)
    rt.reset(seed=7)
    other = {i: b.position(i).copy() for i in made_balls(w)}
    assert not all(np.allclose(other[i], first[i]) for i in first)


def test_reset_all_puts_the_robot_and_the_field_back_and_keeps_the_clock():
    """The Drive tab's Reset all (World.reset_all): the robot at its start pose, each ball as the run began (the
    source's first fill again, same seed), every count back to zero, and the simulated time going on (the robot
    program keeps running)."""
    cfg = shooter_cfg(range=intake_range(source=[{"name": "s", "center": f27(*AREA)}],
                                         sink=[{"name": "k", "center": f27(10.0, 2.0)}]))
    w = zone_world(cfg, away=False)
    rt, b = w.test_range, w.test_range.balls
    start = w.robot_pose()
    first = {i: b.position(i).copy() for i in made_balls(w)}
    i = next(iter(first))
    b.put(i, (10.0, 2.0, b.rest_z_of(i)), BALL_BITS)
    w.set_robot_pose(*AWAY)
    advance(w, 0.6)
    assert rt.recycler.sunk == {"k": 1}
    t = w.time
    w.reset_all()
    assert w.time == pytest.approx(t)
    assert np.allclose(w.robot_pose(), start, atol=1e-6)
    assert rt.recycler.made == {"s": 6} and rt.recycler.sunk == {"k": 0}
    counts = rt.counts()
    assert counts["score"] == 0 and counts["fired"] == 0
    again = {i: b.position(i).copy() for i in made_balls(w)}
    assert again.keys() == first.keys() and all(np.allclose(again[i], first[i]) for i in first)
    advance(w, 0.1)
    assert w.time > t


def test_the_test_tabs_ball_table_lists_the_balls_the_report_lists():
    """The Test tab's pieces (blocks/run_notes.py piece_log) are the scenario report's ball rows: a ball a source made
    that nothing touched isn't listed, and a ball a sink took is listed as sunk, where it was taken."""
    from scrimmage.blocks.run_notes import piece_log

    cfg = shooter_cfg(range=intake_range(source=[{"name": "s", "center": f27(*AREA)}],
                                         sink=[{"name": "k", "center": f27(10.0, 2.0)}]))
    w = zone_world(cfg)
    rt, b = w.test_range, w.test_range.balls
    i = made_balls(w)[0]
    b.put(i, (10.0, 2.0, b.rest_z_of(i)), BALL_BITS)
    advance(w, 0.6)
    assert rt.recycler.sunk == {"k": 1}
    rows = [p for p in piece_log(rt) if p["origin"] == "source"]
    assert [(p["id"], p["outcome"]) for p in rows] == [(i, "sunk")]
    assert rows[0]["kind"] and rows[0]["last_pos"] is not None


def test_a_ball_made_again_is_a_new_life_and_its_feed_stays_with_its_own_life():
    """Balls.life_of numbers a ball's lives (0 the first); the Test tab's pieces carry it, and a feed row is attached
    only to the piece of the same ball and life (review: a remade ball got its old feed on every row)."""
    from scrimmage.blocks.run_notes import attach_feeds, piece_log

    w = zone_world(shooter_cfg(range=intake_range(source=[{"name": "s", "center": f27(*AREA)}])))
    rt, b = w.test_range, w.test_range.balls
    i = made_balls(w)[0]
    first = b.log[i]
    b.put(i, (AREA[0] + 3.0, AREA[1], b.rest_z_of(i)), BALL_BITS)   # moved off: it took part
    advance(w, 0.01)
    b.restart_log(i)                                                 # made again
    b.put(i, (AREA[0] + 3.0, AREA[1] + 1.0, b.rest_z_of(i)), BALL_BITS)
    advance(w, 0.01)
    assert b.life_of(first) == 0 and b.life_of(b.log[i]) == 1
    rows, _, lives = rt.taking_part(lives=True)
    assert [life for r, life in zip(rows, lives) if r["id"] == i] == [0, 1]
    pieces = [p for p in piece_log(rt) if p["id"] == i]
    assert [p["life"] for p in pieces] == [0, 1]
    attach_feeds(pieces, [{"ball": i, "life": 0, "outcome": "in", "body": "hopper", "why": None}])
    assert pieces[0]["feed"] == {"outcome": "in", "body": "hopper", "why": None} and pieces[1]["feed"] is None


def test_a_disc_source_lays_its_discs_flat():
    from scrimmage.world import World

    cfg = range_cfg(range={"file": "2013", "floor_balls": False,
                           "source": [{"name": "s", "center": f27(*AREA), "keep": 4}]})
    w = World(cfg, None)
    w.set_robot_pose(*AWAY)
    w.test_range.reset()
    b = w.test_range.balls
    made = made_balls(w)
    assert len(made) == 4
    disc = w.test_range.range.disc
    for i in made:
        assert b.position(i)[2] == pytest.approx(disc.height / 2)
    advance(w, 0.3)
    assert sorted(in_area(w)) == sorted(made)
    assert all(abs(b.position(i)[2] - disc.height / 2) < 0.005 for i in made)


def test_the_zones_are_taped_on_the_carpet():
    from scrimmage.testrange.recycle import SINK_TAPE, SOURCE_TAPE

    def taped(w, rgb):
        return int(np.all(np.abs(w.model.geom_rgba[:, :3] - np.array(rgb)) < 1e-6, axis=1).sum())

    cfg = range_cfg(range=intake_range(source=[{"name": "s", "center": f27(*AREA)}],
                                       sink=[{"name": "k", "center": f27(10.0, 2.0)}]))
    w = zone_world(cfg)
    assert taped(w, SOURCE_TAPE) == 4 and taped(w, SINK_TAPE) == 4


def test_without_zones_the_model_and_counts_are_as_before():
    """Review focus 5: a range without sources or sinks builds no reserve, no tape and no Recycler, and its counts
    have no new keys."""
    from scrimmage.world import World

    keys = {"score", "goals", "fired", "held", "on_field", "ledger"}
    for file in ("2026", "station"):
        plain = World(shooter_cfg(range={"file": file}), None)
        lay = plain.parts.layout
        assert lay.source_slots == {} and plain.test_range.recycler is None
        assert len(lay.ball_names) == lay.n_floor + len(lay.robot_slots) + sum(map(len, lay.station_slots.values()))
        assert set(plain.test_range.counts()) == keys
        zoned = World(shooter_cfg(range={"file": file, "source": [{"name": "s", "center": f27(*AREA), "keep": 2}]}),
                      None)
        assert zoned.model.nbody == plain.model.nbody + 2 + 4          # its keep, and the 4 the robot holds
        assert zoned.model.ngeom == plain.model.ngeom + 2 + 4 + 4       # their geoms, and the area's 4 tape edges
        assert set(zoned.test_range.counts()) == keys | {"made", "sunk"}


def test_a_scenarios_range_takes_zones(tmp_path):
    from scrimmage.assembler.templates import new_config
    from scrimmage.config import load_config
    from scrimmage.scenario import config_for, load_scenario
    from scrimmage.testrange.build import parse_range_section

    cfg = tmp_path / "robot.toml"
    cfg.write_text(new_config("standin") + '\n[range]\nfile = "2026"\n', encoding="utf-8")
    scn = tmp_path / "practice.scenario.toml"
    scn.write_text('config = "robot.toml"\n\n[range]\nfloor_balls = false\n\n[[range.source]]\nname = "s"\n'
                   'center = [5.27, 0.035]\n\n[[range.sink]]\nname = "k"\ncenter = [-1.73, 0.035]\n\n'
                   '[[step]]\nmode = "disabled"\nduration = 0.2\n', encoding="utf-8")
    scenario = load_scenario(scn)
    config = config_for(scenario, load_config(scenario.config_path))
    rng = parse_range_section(config.raw, config.dir).range
    assert [s.name for s in rng.sources] == ["s"] and [k.name for k in rng.sinks] == ["k"]


# ------------------------------------------------------------------------------------------------ per-step cost

def test_a_full_source_counts_once_an_interval(monkeypatch):
    """A full floor source looks at its area once each interval, not each step: one ball every interval still."""
    from scrimmage.testrange.recycle import Recycler

    w = zone_world(range_cfg(range=intake_range(source=[{"name": "s", "center": f27(*AREA)}])))
    rt = w.test_range
    assert len(in_area(w)) == 6
    calls = []
    real = Recycler._count
    monkeypatch.setattr(Recycler, "_count", lambda self, k: calls.append(k) or real(self, k))
    advance(w, 1.0)                     # 1000 steps of 1 ms, interval 0.5 s
    assert 1 <= len(calls) <= 3
    assert rt.recycler.made == {"s": 6} and len(in_area(w)) == 6


def old_after(self) -> None:
    """The Recycler's after() as PR #83 had it, the pool from a scan of every slot: the reference the step's own
    events must match."""
    b = self.balls
    if self.sinks:
        f = np.flatnonzero(b.field & ~b.soft)
        pos = b._qpos[f, :3]
        for k in self.sinks:
            off = np.abs(pos[:, :2] - np.array(k.center))
            inside = f[np.all(off <= np.array(k.size) / 2.0, axis=1) & (pos[:, 2] < k.height)]
            for i in inside.tolist():
                if b.log[i].held_by is not None or not b.field[i]:
                    continue
                at = tuple(float(c) for c in b._qpos[i, :3])
                b.set_state(i, BallState.SPARE)
                b.park(i)
                self.sunk[k.name] += 1
                self._pool_ball(i)
                b.log[i].outcome, b.log[i].last_pos, b.log[i].at_rest = "sunk", at, None    # as after() logs it now
    state = b.state
    left = np.flatnonzero(~b.field & ~self._queued & ((state == BallState.SCORED) | (state == BallState.OUT)
                                                        | (state == BallState.STUCK)))
    for i in left.tolist():
        self._pool_ball(i)


def left_unpooled(rec) -> list[int]:
    """The balls the old scan would pool now: out of play (scored, out, stuck) and not in the pool."""
    b, state = rec.balls, rec.balls.state
    return np.flatnonzero(~b.field & ~rec._queued & ((state == BallState.SCORED) | (state == BallState.OUT)
                                                     | (state == BallState.STUCK))).tolist()


def test_the_pool_from_the_steps_events_matches_a_full_scan(tmp_path):
    """Over a long run where balls are sunk, scored, shot out of the field and stuck in the launcher, the pool built
    from each step's own events holds the same balls in the same order as the old scan of every slot, and the run
    is the same: the same balls made in the same places, the same counts. On the 2026 range without its hubs' exits
    (#273: a ball inside a hub isn't out of play for good, so the old scan's rule doesn't hold there)."""
    import types

    from scrimmage.protocol import pwm_key

    rng = {"file": str(range_2026(tmp_path, exits=False)), "floor_balls": True,
           "source": [{"name": "s", "center": f27(*AREA)}, {"name": "r", "at": "robot", "keep": 2}],
           "sink": [{"name": "k", "center": f27(10.0, 2.0)}]}
    worlds = [zone_world(shooter_cfg(range=rng)) for _ in range(2)]
    ref = worlds[1].test_range.recycler
    ref.after = types.MethodType(old_after, ref)
    hal = HalState()
    for port in (5, 6):                 # the hopper floor and feeder on, the shooter off: its balls jam (stuck)
        hal.devices[pwm_key(str(port))] = {"<Throttle": 1.0}
    pick = np.random.default_rng(5)
    left = {"k": 0, "scored": 0, "out": 0, "stuck": 0}
    for step in range(5000):
        if step % 40 == 0:
            what, u = pick.integers(4), pick.uniform()
            for w in worlds:
                b = w.test_range.balls
                free = in_area(w) if what == 3 else np.flatnonzero(b.field).tolist()     # 3: from the source's area
                if not free:
                    continue
                i = free[int(u * len(free))]
                if what in (0, 3):      # rolled into the sink
                    b.put(i, (10.0 + 0.3 * (u - 0.5), 2.0, b.rest_z_of(i)), BALL_BITS)
                elif what == 1:         # dropped into the hub
                    b.place(i, np.array([HUB[0], HUB[1], RIM + 0.2]), np.zeros(3), np.zeros(3), BALL_BITS)
                else:                   # thrown off the field, over the wall
                    b.place(i, np.array([-0.3, 4.0, 1.0]), np.array([-4.0, 0.0, 0.0]), np.zeros(3), BALL_BITS)
        for w in worlds:
            w.step(hal)
        new, old = (w.test_range.recycler for w in worlds)
        assert left_unpooled(new) == []
        assert {k: list(v) for k, v in new._pool.items()} == {k: list(v) for k, v in old._pool.items()}, step
        assert np.array_equal(new._queued, old._queued)
        for s in ("stuck", "out"):
            left[s] = max(left[s], int(np.count_nonzero(new.balls.state == BallState(s))))
    a, b = (w.test_range for w in worlds)
    assert a.counts() == b.counts()
    assert np.array_equal(a.balls.state, b.balls.state)
    assert np.array_equal(a.balls.positions(), b.balls.positions())
    assert a.ball_log() == b.ball_log() and a.retired_log() == b.retired_log()
    c = a.counts()
    # every way out of play happened, and balls came back from the pool
    assert c["sunk"]["k"] >= 5 and c["goals"]["hub_blue"] + c["goals"].get("hub_red", 0) >= 5
    assert left["stuck"] >= 1 and left["out"] >= 1
    assert c["made"]["r"] > 2 and c["made"]["s"] > 6 + 4 and len(a.retired_log()) >= 5


def test_the_retired_rows_are_kept_not_rebuilt(monkeypatch):
    """scoring_log() reads the retired logs' rows as they were kept when each was retired: read on every step by a
    points condition, it doesn't build a row for each again."""
    import scrimmage.testrange.runtime as runtime
    from scrimmage.testrange.balls import log_dict

    w = zone_world(range_cfg(range=intake_range(source=[{"name": "s", "center": f27(*AREA)}])))
    rt, b = w.test_range, w.test_range.balls
    for i in in_area(w):
        b.set_state(i, BallState.SCORED)
        b.park(i)
        b.restart_log(i)
    assert len(b.retired) == 6
    assert rt.retired_log() == [log_dict(x) for x in b.retired]
    calls = []
    monkeypatch.setattr(runtime, "log_dict", lambda log: calls.append(1) or log_dict(log))
    rows = rt.scoring_log()
    assert len(calls) == len(b.log) and len(rows) == len(b.log) + 6
    assert rows[len(b.log):] == [log_dict(x) for x in b.retired]
    rt.reset()
    assert rt.retired_log() == [] and len(rt.scoring_log()) == len(b.log)


# ------------------------------------------------------------------------------------------------ overnight minors

@pytest.mark.parametrize("bad, key", [
    ("interval = inf", "interval"), ("interval = nan", "interval"), ("center = [nan, 0]", "center"),
    ("center = [3.0, inf]", "center"), ("size = [inf, 1.0]", "size"), ("size = [1.0, nan]", "size")])
def test_a_non_finite_source_number_is_refused(tmp_path, bad, key):
    """Minor: NaN or +-inf is refused as a wrong type is, naming the table and the key."""
    with pytest.raises(RangeError, match=rf"\[\[source\]\] #1 's' {key} must be") as e:
        parse(tmp_path, HEAD + '[[source]]\nname = "s"\n' + with_center(bad, "[3.0, 4.0]"))
    assert "inside the field" not in str(e.value)


@pytest.mark.parametrize("bad, key", [
    ("height = inf", "height"), ("height = nan", "height"), ("center = [nan, 0]", "center"),
    ("size = [1.0, inf]", "size")])
def test_a_non_finite_sink_number_is_refused(tmp_path, bad, key):
    with pytest.raises(RangeError, match=rf"\[\[sink\]\] #1 'k' {key} must be"):
        parse(tmp_path, HEAD + '[[sink]]\nname = "k"\n' + with_center(bad, "[1.0, 1.0]"))


def test_a_configs_non_finite_zone_number_is_refused(tmp_path):
    from scrimmage.parts.model import PartError

    with pytest.raises(PartError, match=r"\[\[range\.source\]\] #1 's' interval must be a number"):
        section(tmp_path, '[[range.source]]\nname = "s"\ncenter = [5.27, 0.035]\ninterval = inf\n')
    with pytest.raises(PartError, match=r"\[\[range\.sink\]\] #1 'k' center must be a list of 2 numbers"):
        section(tmp_path, '[[range.sink]]\nname = "k"\ncenter = [nan, 0]\n')


def test_the_overlap_warning_names_the_tables_as_written(tmp_path):
    """Minor: a config's zone is named [[range.source]] / [[range.sink]] in the warning, a file's [[source]]."""
    from scrimmage.testrange.recycle import with_zones

    rng = parse(tmp_path, HEAD + SOURCE + '[[sink]]\nname = "k"\ncenter = [3.5, 4.0]\n')
    (w,) = [shown(w) for w in rng.warnings if "'k'" in shown(w)]
    assert w.startswith("[[sink]] 'k' overlaps [[source]] 's'"), w
    (tmp_path / "r.toml").write_text(HEAD + SOURCE, encoding="utf-8")
    rng = with_zones(load_range("r.toml", tmp_path), [{"name": "c", "center": f27(8.0, 4.0)}],
                     [{"name": "k", "center": f27(3.5, 4.0)}, {"name": "m", "center": f27(8.5, 4.0)}])
    ws = sorted(shown(w) for w in rng.warnings if "overlaps" in shown(w))
    assert [w.split(":")[0] for w in ws] == ["[[range.sink]] 'k' overlaps [[source]] 's'",
                                             "[[range.sink]] 'm' overlaps [[range.source]] 'c'"], ws


def test_a_configs_zone_error_is_prefixed_as_its_other_range_errors(tmp_path):
    """Minor: a config's zone error reads as its [range] station errors do ("[range] station: ..."), and the world's
    error names the config file, with no literal "[range]:" standing in for a path."""
    from scrimmage.assembler.templates import new_config
    from scrimmage.config import ConfigError, build_world, load_config
    from scrimmage.parts.model import PartError

    with pytest.raises(PartError) as e:
        section(tmp_path, '[[range.source]]\nname = "s"\ncenter = [5.27, 0.035]\nkeep = 0\n')
    assert str(e.value).startswith("[range] source: [[range.source]] #1 's' keep must be"), str(e.value)
    with pytest.raises(PartError) as e:
        section(tmp_path, '[[range.sink]]\nname = "k"\ncenter = [5.27, 0.035]\nheight = 0\n')
    assert str(e.value).startswith("[range] sink: [[range.sink]] #1 'k' height must be"), str(e.value)
    with pytest.raises(PartError) as e:
        section(tmp_path, 'source = 3\n')
    assert str(e.value).startswith("[range] source: "), str(e.value)
    cfg = tmp_path / "robot.toml"
    cfg.write_text(new_config("standin") + '\n[range]\nfile = "2026"\n\n[[range.source]]\nname = "s"\n'
                   'center = [5.27, 0.035]\nkeep = 0\n', encoding="utf-8")
    with pytest.raises(ConfigError) as e:
        build_world(load_config(cfg))
    assert str(e.value).startswith(f"{cfg.resolve()}: [range] source: [[range.source]] #1 's' keep"), str(e.value)


def session_on(cfg_range: dict):
    """A stand-in for an open session on the 2026 range with the config's [range] `cfg_range`: what
    _check_session_range reads."""
    from types import SimpleNamespace
    from scrimmage.testrange.build import parse_range_section

    raw = {"range": {"file": "2026", **cfg_range}}
    rng = parse_range_section(raw, ROOT).range
    return SimpleNamespace(world=SimpleNamespace(test_range=SimpleNamespace(range=rng)),
                           config=SimpleNamespace(raw=raw, path=ROOT / "robot.toml"))


def test_an_open_sessions_zones_compare_after_their_defaults():
    """Minor: a scenario that writes a default next to the session's otherwise identical zone is accepted; a real
    difference is still refused."""
    from types import SimpleNamespace
    from scrimmage.scenario import ScenarioError
    from scrimmage.scenario_runner import _check_session_range

    session = session_on({"source": [{"name": "s", "center": f27(6.0, 4.0)}],
                          "sink": [{"name": "k", "center": f27(10.0, 4.0)}]})
    same = SimpleNamespace(range={"source": [{"name": "s", "center": f27(6, 4), "keep": 6, "interval": 0.5,
                                              "at": "floor", "size": [1.0, 1.0], "kind": "2026-fuel"}],
                                  "sink": [{"name": "k", "center": f27(10.0, 4.0), "height": 0.3}]})
    _check_session_range(same, session)
    for scenario_range in ({"source": [{"name": "s", "center": f27(6.0, 4.0), "keep": 5}]},
                           {"source": [{"name": "s", "center": f27(6.5, 4.0)}]},
                           {"sink": [{"name": "k", "center": f27(10.0, 4.0), "height": 0.4}]},
                           {"sink": []}):
        with pytest.raises(ScenarioError, match=r"aren't this session's"):
            _check_session_range(SimpleNamespace(range=scenario_range), session)


def test_untouched_made_balls_are_counted_not_listed():
    """Minor: a ball a source made that nothing touched isn't listed as taking part; it is counted as untouched, as a
    floor ball is. One the robot scores is listed."""
    from types import SimpleNamespace
    from scrimmage.scenario_runner import Report, _capture_range

    w = zone_world(shooter_cfg(range={"file": "2026", "floor_balls": False,
                                      "source": [{"name": "s", "center": f27(*AREA), "keep": 3}]}))
    rt = w.test_range
    advance(w, 0.5)
    made = made_balls(w)
    assert len(made) == 3
    rep = Report("s.toml", "")
    _capture_range(SimpleNamespace(world=w), rep, True)
    assert [b["id"] for b in rep.balls] == [], rep.balls
    assert rep.ball_summary["untouched"] == 3, rep.ball_summary
    i = made[0]         # the robot scores one: it takes part
    rt.balls.place(i, np.array([HUB[0], HUB[1], RIM + 0.2]), np.zeros(3), np.zeros(3), BALL_BITS)
    for _ in range(3000):
        advance(w, 0.001)
        if rt.balls.state[i] == BallState.SCORED:
            break
    assert rt.balls.state[i] == BallState.SCORED
    rep = Report("s.toml", "")
    _capture_range(SimpleNamespace(world=w), rep, True)
    listed = [b["id"] for b in rep.balls]
    assert i in listed and not set(listed) & (set(made) - {i}), rep.balls


def test_a_configs_zone_centers_are_in_the_wpilib_2027_field_frame(tmp_path):
    """[[range.source]] and [[range.sink]] are written as [robot] start_pose is: meters from the field's center, +x
    toward the blue wall (README, field coordinates). The range file's own [[source]] keeps the file's corner frame."""
    sec = section(tmp_path, '[[range.source]]\nname = "s"\ncenter = [2.27, 2.535]\n'
                            '[[range.sink]]\nname = "k"\ncenter = [-1.73, 0.0]\n')
    assert sec.range.sources[0].center == pytest.approx((6.0, 1.5))       # world: the 2026 corner frame
    assert sec.range.sinks[0].center == pytest.approx((10.0, 4.035))
    with pytest.raises(Exception, match=r"must lie inside the field \(-8\.27\.\.8\.27 x -4\.035\.\.4\.035 m"):
        section(tmp_path, '[[range.source]]\nname = "s"\ncenter = [8.0, 0.0]\n')
    assert parse(tmp_path, HEAD + SOURCE).sources[0].center == (3.0, 4.0)
