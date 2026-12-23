"""The passive partner robot: a robot config's [partner] and the Test tab's [setup] partner
(scrimmage/parts/partner.py), its signals (partner.height, tilt and moved), the partner_lifted and partner_moved
conditions, and its start check (Review Focus 3)."""

from __future__ import annotations

import math
import shutil
import tomllib
from pathlib import Path
from types import SimpleNamespace

import mujoco
import pytest

from scrimmage.assembler.signals import signals
from scrimmage.assembler.templates import new_config
from scrimmage.blocks.conditions import Watch, describe
from scrimmage.blocks.palette import palette, problems
from scrimmage.blocks.program import Cond, TestFileError, dumps, loads
from scrimmage.blocks.run import TestRun, setup_config, world_for
from scrimmage.checks import ScenarioError, resolve_signal
from scrimmage.parts.model import PartError
from scrimmage.parts.partner import IN, SIGNALS
from scrimmage.protocol import HalState
from scrimmage.world import World



def _world(tmp_path, extra: str = "") -> World:
    return World(tomllib.loads(new_config("standin") + extra), tmp_path)


def _settle(w: World, seconds: float) -> None:
    for _ in range(round(seconds / w.model.opt.timestep)):
        w.step(HalState())


def _program(folder, setup: str, blocks: str = "", robot: str = ""):
    (folder / "robot.toml").write_text(new_config("standin") + robot, encoding="utf-8")
    path = folder / "t.test.toml"
    path.write_text(f'[test]\nrobot = "robot.toml"\n\n[setup]\n{setup}\n{blocks}', encoding="utf-8")
    return loads(path.read_text(encoding="utf-8"), path)


def _push(folder, brake: bool, seconds: float = 2.0) -> tuple[World, object, list, list]:
    """The stand-in drives at 6 V into a partner 40 in ahead of its start: (world, result, the partner's height
    above the carpet and its gap to the robot along x, at each sample)."""
    program = _program(folder, f"partner = {{ ahead_in = 40, brake = {'true' if brake else 'false'} }}",
                       f'[[block]]\ndo = "drive"\nseconds = {seconds}\nvolts = 6.0\n')
    w = world_for(program)
    zs, gaps = [], []

    def see(t, row):
        zs.append(float(w.data.xpos[w.partner.body][2]))
        gaps.append(float(w.data.xpos[w.partner.body][0] - w.data.xpos[w.robot_body][0]))

    return w, TestRun(w, program).run(on_sample=see), zs, gaps


def test_partner_builds_and_settles(tmp_path):
    w = _world(tmp_path, "\n[partner]\nstart = [4.27, 0.035, 180]\n")   # world (4, 4, 0)
    m = w.model
    bodies = [m.body(b).name for b in range(m.nbody) if m.body(b).name.startswith("partner.")]
    assert bodies == ["partner.chassis", "partner.rails", *(f"partner.{s}_{i}" for s in ("left", "right")
                                                            for i in (1, 2, 3))]
    chassis = m.body("partner.chassis").id
    # not the robot: its own root, none of its treads or bindings
    assert w.robot_body_name == "drive.chassis" and m.body_rootid[chassis] == chassis != m.body_rootid[w.robot_body]
    assert all(not g.startswith("partner.") for g in w.parts.tread_geoms)
    assert all(b["joint"].startswith("dt.") for b in w.parts.bindings["motor"])
    assert m.joint("partner.free").type == mujoco.mjtJoint.mjJNT_FREE
    assert float(m.body_subtreemass[chassis]) == pytest.approx(60.0)
    # every colliding geom touches the robot, the field and balls; its own bodies never touch each other
    mine = [g for g in range(m.ngeom) if m.body_rootid[m.geom_bodyid[g]] == chassis]
    colliding = [g for g in mine if m.geom_contype[g] or m.geom_conaffinity[g]]
    assert len(colliding) == 1 + 4 + 6       # the frame, 4 bumpers, 6 wheels
    assert all((m.geom_contype[g], m.geom_conaffinity[g]) == (3, 3) for g in colliding)
    partner_bodies = {m.body(n).id for n in bodies}
    excluded = {frozenset((int(a), int(b))) for a, b in zip(m.exclude_signature >> 16, m.exclude_signature & 0xFFFF)}
    assert all(frozenset((a, b)) in excluded for a in partner_bodies for b in partner_bodies if a < b)
    wheels = w.parts.partner.wheels
    # braked: each wheel shares its side's back-EMF damping, 2 CIMs at 10.71:1, 90 % efficient, over 3 wheels
    assert len(wheels) == 6
    assert all(m.dof_damping[m.jnt_dofadr[m.joint(j).id]] == pytest.approx(0.293, abs=0.001) for j in wheels)
    pal = palette(w, [])
    assert pal["partner"] is True and set(SIGNALS) <= set(pal["signals"])
    assert not any(j["name"].startswith("partner.") for j in pal["joints"])     # no block turns its wheels

    _settle(w, 1.0)
    assert w.partner.height() == pytest.approx(0.0, abs=0.02)
    assert w.partner.tilt() < 1.0 and w.partner.moved() == pytest.approx(0.0, abs=0.02)
    assert float(w.data.qvel[m.jnt_dofadr[m.joint("partner.free").id] + 2]) == pytest.approx(0.0, abs=1e-3)
    assert w.data.xpos[chassis][:2] == pytest.approx([4.0, 4.0], abs=1e-3)

    w.move_object("partner.chassis", 5.0, 3.0, 0.2, 90.0)      # moved and lifted: the readings follow
    assert w.partner.height() == pytest.approx(0.2 / IN, abs=0.1)
    assert w.partner.moved() == pytest.approx(math.hypot(1.0, 1.0) / IN, abs=0.1)
    session = SimpleNamespace(world=w)
    assert resolve_signal("partner.height", w).read(session) == pytest.approx(w.partner.height())
    assert set(w.partner.state()) == {"height_in", "tilt_deg", "moved_in"}
    assert set(SIGNALS) <= set(signals(w)["fixed"])
    w.reset()                                                   # back at its start, on its wheels
    assert w.data.xpos[chassis] == pytest.approx([4.0, 4.0, 0.0], abs=1e-9)
    _settle(w, 1.0)
    assert w.partner.height() == pytest.approx(0.0, abs=0.02) and w.partner.moved() < 0.05


def test_partner_touches_robot_and_field(tmp_path):
    w, r, zs, gaps = _push(tmp_path, brake=True)
    assert r.status == "finished", r.outcome
    assert max(r.signals["partner.moved"]) > 2.0
    # the robot's and the partner's bumpers meet (0.43 m from each center) and don't pass through each other
    assert min(gaps) > 0.86 - 0.02
    assert min(zs) > -0.005                                     # never falls through the carpet
    assert "partner.chassis" in w.contact_names()


def test_brake_resists_more_than_coast(tmp_path):
    (tmp_path / "brake").mkdir()
    (tmp_path / "coast").mkdir()
    braked = _push(tmp_path / "brake", brake=True)[1].signals["partner.moved"][-1]
    coasted = _push(tmp_path / "coast", brake=False)[1].signals["partner.moved"][-1]
    # measured: coast 122 in, braked 68 in, a ratio of about 1.8 (the same at 3, 6 and 12 V). Brake mode only shorts
    # the motors, so a braked stock drive resists through back-EMF (about 300 N·s/m on the whole partner), well under
    # its tires' grip: it rolls when shoved, just less far
    assert braked > 0.5 and coasted >= 1.5 * braked


def test_partner_overlap_errors(tmp_path):
    """Review Focus 3: a partner placed overlapping the robot's start or an element on the carpet is refused. A
    config's [partner] is refused in meters, as its start is written, whatever the Units setting (an agent's
    start_session and report.json see it so); the Test tab words Setup's partner in the setting (below)."""
    # the stand-in starts at world (2.0, 4.035), heading 0: a 0.9 m outline; the partner's frame plus bumpers is 0.86 m.
    # [partner] start is in the field frame: world (2.68, 4.035) is field (5.59, 0), world (2.88, 4.035) field (5.39, 0)
    with pytest.raises(PartError) as e:
        _world(tmp_path, "\n[partner]\nstart = [5.59, 0.0, 180]\n")
    assert str(e.value) == "[partner] starts inside the robot (their outlines overlap by 0.20 m)"
    _world(tmp_path, "\n[partner]\nstart = [5.39, 0.0, 180]\n")     # just touching: allowed

    (tmp_path / "gate.toml").write_text("""
[range]
name = "a portcullis"
ball = "2026-fuel"

[start.here]
pose = [2.5, 4.0, 0.0]

[[element]]
name = "portcullis"
kind = "sliding"
center = [5.0, 4.0]
axis = "z"
size = [0.1, 1.0, 0.8]
range = [0, 0.5]
mass = 2.27

[[element]]
name = "door"
kind = "hinged"
center = [5.0, 6.0]
hinge = "top"
size = [0.1, 1.0, 0.5]
base_height = 0.4
range_deg = [0, 90]
mass = 1
""", encoding="utf-8")
    on_range = '\n[range]\nfile = "gate.toml"\nstart = "here"\n'
    with pytest.raises(PartError) as e:
        _world(tmp_path, on_range + "\n[partner]\nstart = [3.07, 0.035, 180]\n")   # world (5.2, 4.0)
    assert str(e.value) == "[partner] starts inside element portcullis (their outlines overlap by 0.10 m)"
    _world(tmp_path, on_range + "\n[partner]\nstart = [3.27, -1.965, 180]\n")     # world (5.0, 6.0), under a raised panel: allowed

    for bad, msg in (("start = [4, 4, 0]\nmass_kg = 50", "unknown key 'mass_kg'; allowed: length, width, mass, "
                      "bumper_clearance, brake, start, hang"),
                     ("mass = 50", r"\[partner\] needs start or hang: start = \[x, y, heading_deg\]"),
                     ("start = [4, 4]", "start must be"),
                     ("start = [4, 4, 0]\nwidth = 0.2", "width must be at least 0.4 m"),
                     ("start = [4, 4, 0]\nmass = 2", "mass must be more than its drive's 2.5 kg"),
                     ("start = [4, 4, 0]\nbrake = 1", "brake must be true")):
        with pytest.raises(PartError, match=msg):
            _world(tmp_path, f"\n[partner]\n{bad}\n")


def test_no_partner_unchanged(tmp_path):
    w = _world(tmp_path)
    m = w.model
    assert not any(m.body(b).name.startswith("partner.") for b in range(m.nbody))
    assert w.partner is None and w.parts.partner is None
    pal = palette(w, [])
    assert pal["partner"] is False and not set(SIGNALS) & set(pal["signals"])
    assert not set(SIGNALS) & set(signals(w)["fixed"])
    with pytest.raises(ScenarioError, match="partner.height needs a partner robot"):
        resolve_signal("partner.height", w)
    with pytest.raises(ScenarioError, match="the partner signals are"):
        resolve_signal("partner.speed", w)


def test_setup_partner_ahead(tmp_path):
    robot = "\n[partner]\nstart = [8, 2, 0]\nmass = 50\nbrake = false\n"
    program = _program(tmp_path, "partner = { ahead_in = 60 }")
    assert program.setup["partner"] == {"ahead_in": 60.0}
    assert loads(dumps(program), program.path) == program
    raw = tomllib.loads(new_config("standin").replace("[robot]\n", "[robot]\nstart_pose = [5.27, 0.035, -150.0]\n", 1))
    out = setup_config(raw, program.setup)       # start_pose is in the field frame: world (3.0, 4.0, 30 deg)
    assert "partner" not in raw
    w = World(out, tmp_path)
    x, y, _ = w.data.xpos[w.partner.body]
    h = math.radians(30.0)
    assert (x, y) == pytest.approx((3.0 + 60 * IN * math.cos(h), 4.0 + 60 * IN * math.sin(h)), abs=1e-3)
    zz = w.data.xmat[w.partner.body].reshape(3, 3)[:, 0]
    assert math.degrees(math.atan2(zz[1], zz[0])) == pytest.approx(30.0, abs=1e-6)     # facing the robot's way

    # turned from the robot's heading, braked as asked, and the config's own [partner] keeps its other settings
    out = setup_config({**raw, **tomllib.loads(robot)}, {"partner": {"ahead_in": 60.0, "heading_deg": 180.0,
                                                                      "brake": True}})
    assert out["partner"]["start"][2] == pytest.approx(30.0)      # written in the field frame: -150 + 180
    assert out["partner"]["mass"] == 50 and out["partner"]["brake"] is True
    assert "partner" not in setup_config({**raw, **tomllib.loads(robot)}, {"partner": False})
    (tmp_path / "f").mkdir()
    w = world_for(_program(tmp_path / "f", "partner = false", robot=robot))
    assert w.partner is None

    for bad, msg in (("partner = true", "must be a table like partner"), ("partner = { heading_deg = 90 }",
                      "needs ahead_in"), ('partner = { ahead_in = 60, side = "left" }', "'side' isn't something"),
                     ('partner = { ahead_in = 60, brake = "on" }', "brake must be true or false")):
        with pytest.raises(TestFileError, match=msg):
            _program(tmp_path, bad)


def test_setups_partner_overlap_errors_name_setup(tmp_path):
    """Fix 6: a partner Setup places inside the robot or an element is refused in Setup's words, not [partner]'s."""
    with pytest.raises(TestFileError) as e:
        world_for(_program(tmp_path, "partner = { ahead_in = 20 }"))
    assert str(e.value) == "the partner robot (Setup) starts inside the robot (their outlines overlap by 14.65 in)"
    (tmp_path / "gate.toml").write_text("""
[range]
name = "a portcullis"
ball = "2026-fuel"

[start.here]
pose = [2.5, 4.0, 0.0]

[[element]]
name = "portcullis"
kind = "sliding"
center = [5.0, 4.0]
axis = "z"
size = [0.1, 1.0, 0.8]
range = [0, 0.5]
mass = 2.27
""", encoding="utf-8")
    on_range = '\n[range]\nfile = "gate.toml"\nstart = "here"\n'
    with pytest.raises(TestFileError) as e:
        world_for(_program(tmp_path, "partner = { ahead_in = 106.3 }", robot=on_range))
    assert str(e.value) == ("the partner robot (Setup) starts inside element portcullis (their outlines overlap by "
                            "3.94 in)")
    # the config's own [partner], with Setup leaving it alone, keeps the [partner] words
    with pytest.raises(ValueError, match=r"\[partner\] starts inside the robot"):
        world_for(_program(tmp_path, "", robot="\n[partner]\nstart = [5.59, 0.0, 180]\n"))


def test_a_partner_on_a_floor_piece_or_a_spread_placement_is_refused(tmp_path):
    """B7: the partner's start is checked against the field's floor pieces, as against the robot and the elements
    (Setup's words in the Units setting, a config's [partner] in meters), and a floor spread's placements against the
    partner, before any run."""
    from scrimmage.blocks.spread import on_partner, run_spread
    from scrimmage.parts.partner import PartnerOverlap
    from scrimmage.units import machine_text
    intake = '\n[range]\nfile = "intake"\nstart = "facing_ball"\n'      # the ball 1.5 m (59 in) ahead
    with pytest.raises(TestFileError) as e:
        world_for(_program(tmp_path, "partner = { ahead_in = 59 }", robot=intake))
    assert str(e.value) == ("the partner robot (Setup) starts inside a floor piece (fuel) (their outlines overlap by "
                            "19.83 in)")
    with pytest.raises(PartError) as e:
        _world(tmp_path, intake + "\n[partner]\nstart = [4.77, 0.035, 180]\n")   # world (3.5, 4.0)
    assert isinstance(e.value, PartnerOverlap) and e.value.what == "a floor piece (fuel)"
    assert str(e.value) == "[partner] starts inside a floor piece (fuel) (their outlines overlap by 0.51 m)"
    _world(tmp_path, intake + '\nfloor_balls = false\n\n[partner]\nstart = [4.77, 0.035, 180]\n')   # no ball: allowed

    # 80 in ahead clears the ball where it lies; a spread placement 66 in ahead puts it under the partner
    spread = "partner = { ahead_in = 80 }\nfloor_spread = { distance_in = [30, 66] }"
    program = _program(tmp_path, spread, '[[block]]\ndo = "wait"\nseconds = 0.1\n', robot=intake)
    w = world_for(program)
    assert on_partner(w, {"distance_in": [30, 50]}) is None
    refusal = ("the floor spread's placement 66 in ahead puts the ball under the partner robot: move the partner "
               "farther away in Setup, or leave that placement out")
    assert on_partner(w, program.setup["floor_spread"]) == refusal
    with pytest.raises(TestFileError) as e:
        run_spread(program, tmp_path / "runs")
    assert str(e.value) == refusal
    with machine_text():
        assert on_partner(w, {"offset_in": [0, 20], "distance_in": [62]}).startswith(
            "the floor spread's placement on the center line puts the ball under the partner robot")
    assert not (tmp_path / "runs").exists() or not any((tmp_path / "runs").iterdir())


def test_partner_conditions(tmp_path):
    expect_moved = '[[block]]\ndo = "expect"\nthat = { partner_moved = { at_least_in = 2.0 } }\n'
    program = _program(tmp_path, "partner = { ahead_in = 40 }",
                       '[[block]]\ndo = "drive"\nseconds = 2.0\nvolts = 6.0\n\n' + expect_moved)
    r = TestRun(world_for(program), program).run()
    assert r.status == "finished" and r.checks[0]["passed"], r.outcome
    assert r.checks[0]["text"] == "the partner moved at least 2 in"

    program = _program(tmp_path, "partner = { ahead_in = 60 }", expect_moved)      # nothing pushes it
    r = TestRun(world_for(program), program).run()
    assert r.status == "check failed"
    assert r.checks[0]["failure"].startswith("expected the partner to move at least 2 in, but it moved 0 in")

    lifted = Cond("partner_lifted", {"at_least_in": 4.0, "level_within_deg": 5.0})
    assert describe(lifted) == "the partner is lifted at least 4 in (level within 5°)"
    assert describe(Cond("partner_lifted", {"at_least_in": 4.0, "level_within_deg": None})) == \
        "the partner is lifted at least 4 in"
    program = _program(tmp_path, "partner = { ahead_in = 60 }",
                       '[[block]]\ndo = "wait_until"\ntimeout = 0.5\n'
                       'until = { partner_lifted = { at_least_in = 4.0, level_within_deg = 5.0 } }\n')
    assert program.blocks[0].args["until"] == lifted
    assert loads(dumps(program), program.path) == program
    r = TestRun(world_for(program), program).run()
    assert r.status == "timed out"
    assert r.outcome.startswith("waiting for the partner to be lifted at least 4 in (level within 5°) timed out")
    program = _program(tmp_path, "partner = { ahead_in = 60 }",
                       '[[block]]\ndo = "expect"\nthat = { partner_lifted = { at_least_in = 4.0 } }\n')
    r = TestRun(world_for(program), program).run()
    assert r.status == "check failed"
    assert r.checks[0]["failure"] == "expected the partner lifted at least 4 in, but it was 0 in up, 0.0° from level"

    w = world_for(program)
    _settle(w, 0.5)
    watch = Watch(w, program)
    x, y, z = w.data.xpos[w.partner.body]
    w.move_object("partner.chassis", x, y, z + 0.12, 0.0)          # 4.7 in up, level
    assert watch.holds(lifted)
    w.move_object("partner.chassis", x, y, z + 0.05, 0.0)          # 2 in up
    assert not watch.holds(lifted)
    assert not watch.holds(Cond("partner_moved", {"at_least_in": 0.05}))     # lifted straight up: not moved

    with pytest.raises(TestFileError, match="at_least_in must be more than 0"):
        _program(tmp_path, "", '[[block]]\ndo = "expect"\nthat = { partner_moved = { at_least_in = 0 } }\n')
    with pytest.raises(TestFileError, match="level_within_deg must be more than 0"):
        _program(tmp_path, "", '[[block]]\ndo = "expect"\n'
                               'that = { partner_lifted = { at_least_in = 2, level_within_deg = -1 } }\n')
    alone = _program(tmp_path, "", expect_moved)
    assert [p["message"] for p in problems(alone, world_for(alone))] == [
        "there's no partner robot; add one in Setup"]


def test_setup_partner_words_fall_back_to_the_configs_meters(units):
    """Setup's partner refusal is in the Units setting, from the PartnerOverlap's fields; machine text keeps the
    config's meters, as before the setting. It is found by its type, never by its words (L3)."""
    from scrimmage import units as u
    from scrimmage.blocks.run import partner_overlap, setup_partner_words
    from scrimmage.config import ConfigError
    from scrimmage.parts.model import PartError
    from scrimmage.parts.partner import PartnerOverlap
    overlap = PartnerOverlap("the robot", 0.2)
    assert str(overlap) == "[partner] starts inside the robot (their outlines overlap by 0.20 m)"
    assert setup_partner_words(overlap) == \
        "the partner robot (Setup) starts inside the robot (their outlines overlap by 7.87 in)"
    meters = "the partner robot (Setup) starts inside the robot (their outlines overlap by 0.20 m)"
    with u.machine_text():
        assert setup_partner_words(overlap) == meters
    units("metric")
    assert setup_partner_words(overlap).endswith("overlap by 200 mm)")
    # the ConfigError build_world raises keeps the PartnerOverlap as its context; any other error has none
    try:
        try:
            raise overlap
        except PartError as e:
            raise ConfigError(f"robot.toml: {e}") from None
    except ConfigError as e:
        assert partner_overlap(e) is overlap
    assert partner_overlap(ConfigError("[partner] starts inside the robot (their outlines overlap by 0.20 m)")) is None


# ---- a partner hanging on a chain (K5 D6, R9) -----------------------------------------------------------------------

CHAIN = Path(__file__).resolve().parent / "data" / "chain"
# choice: clear of the core (on the chain's left) and, with the leg dropped, of the truss: check_hanging passes it
CHAIN_HANG = '\n[partner]\nhang = { hold = "chain_blue_center", along = 0.9, across = -0.05 }\n'
LEG2 = "stage_blue_leg2"


def _chain_robot(folder, partner: str = "", drop: tuple[str, ...] = ()) -> Path:
    """tests/data/chain in `folder`, its robot config with `partner` added and the obstacles `drop` names left out (a
    truss leg's estimated line passes through a partner hanging 0.9 m along the chain)."""
    import re
    folder.mkdir(parents=True, exist_ok=True)
    for f in CHAIN.iterdir():
        shutil.copy(f, folder)
    rng = folder / "range.toml"
    text = rng.read_text(encoding="utf-8")
    for name in drop:
        text = re.sub(rf'\[\[obstacle\]\]\nname = "{name}".*?\n\n', "", text, flags=re.S)
        assert name not in text
    rng.write_text(text, encoding="utf-8")
    path = folder / "robot.toml"
    path.write_text(path.read_text(encoding="utf-8") + partner, encoding="utf-8")
    return path


def _chain_world(folder, partner: str, drop: tuple[str, ...] = ()):
    from scrimmage.config import build_world, load_config
    return build_world(load_config(_chain_robot(folder, partner, drop)))


def test_hang_errors(tmp_path):
    """Review Focus 5: each mistake in `[partner] hang` is refused, naming [partner]."""
    from scrimmage.config import ConfigError
    for i, (bad, words) in enumerate((
            ('start = [8, 2, 0]\nhang = { hold = "chain_blue_center", along = 0.9 }', "has both start and hang"),
            ('hang = { hold = "nope", along = 0.9 }', "isn't an element of the range; its chains: chain_blue_center"),
            ('hang = { hold = "chain_blue_left", along = 0.9 }', "needs a chain; the range's chains: "
             "chain_blue_center"),
            ('hang = { hold = "chain_blue_center", along = 1.3 }', "along must be at most 1.144 m"),
            ('hang = { hold = "chain_blue_center", along = -1.3 }', "along must be at most 1.144 m"),
            ('hang = { hold = "chain_blue_center", side = 1 }', "unknown key 'side'"))):
        with pytest.raises(ConfigError) as e:
            _chain_world(tmp_path / str(i), f"\n[partner]\n{bad}\n")
        assert "[partner]" in str(e.value) and words in str(e.value), str(e.value)
    # 1.21 - one link (0.066 m) is the last place a link inside the chain is nearest: allowed (parsed only: a partner
    # there would overlap the STAGE's leg)
    from scrimmage.parts.partner import HangTooFar, parse_partner
    from scrimmage.testrange.spec import load_range
    elements = load_range("range.toml", tmp_path / "0").elements
    edge = parse_partner({"partner": {"hang": {"hold": "chain_blue_center", "along": 1.14}}}, elements)
    assert edge.hang.along == 1.14
    with pytest.raises(HangTooFar) as e:
        parse_partner({"partner": {"hang": {"hold": "chain_blue_center", "across": 0.44}}}, elements)
    assert (e.value.key, e.value.limit) == ("across", 0.35) and "across must be at most 0.350 m" in str(e.value)
    parse_partner({"partner": {"hang": {"hold": "chain_blue_center", "across": -0.35}}}, elements)
    with pytest.raises(PartError) as e:            # the plain field has no chain
        _world(tmp_path, '\n[partner]\nhang = { hold = "chain_blue_center", along = 0.9 }\n')
    assert "[partner] hang needs a chain to hang from, and the range has none" in str(e.value)


def test_a_hanging_partner_over_the_robot_is_refused(tmp_path):
    """Review Focus 5: a partner hanging over the robot's start is refused as one standing there would be; only the
    robot's outline is checked (it is off the carpet). Setup's words it in Setup's way."""
    from scrimmage.blocks.run import partner_overlap, setup_partner_words
    from scrimmage.config import ConfigError
    with pytest.raises(ConfigError) as e:
        _chain_world(tmp_path / "config", '\n[partner]\nhang = { hold = "chain_blue_center", along = 0.0 }\n')
    overlap = partner_overlap(e.value)
    assert overlap is not None and overlap.what == "the robot"
    assert "[partner] starts inside the robot (their outlines overlap by 0.57 m)" in str(e.value)
    folder = tmp_path / "setup"
    _chain_robot(folder)
    test = folder / "t.test.toml"
    test.write_text('[test]\nrobot = "robot.toml"\n\n[setup]\npartner = { hang = "chain_blue_center", along_in = 0 }\n',
                    encoding="utf-8")
    with pytest.raises(TestFileError) as e:
        world_for(loads(test.read_text(encoding="utf-8"), test))
    assert str(e.value) == setup_partner_words(overlap)
    assert str(e.value) == "the partner robot (Setup) starts inside the robot (their outlines overlap by 22.6 in)"


def test_a_hanging_partner_ignores_the_floor_checks(tmp_path):
    """A hanging partner is over the floor: its outline isn't checked against floor pieces, elements on the carpet or
    a floor spread's placements, only against the robot's start."""
    from scrimmage.blocks.spread import on_partner
    w = _chain_world(tmp_path, CHAIN_HANG, (LEG2,))
    assert w.parts.partner.hang is not None
    assert on_partner(w, {"offset_in": [0.0, 30.0]}) is None


def test_setup_partner_hangs(tmp_path):
    from scrimmage.blocks.run import setup_partner
    path = _chain_robot(tmp_path)
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    out = setup_partner(raw, {"hang": "chain_blue_center", "along_in": 35.4}, tmp_path)
    assert set(out["partner"]) == {"hang"}
    assert out["partner"]["hang"]["hold"] == "chain_blue_center"
    assert out["partner"]["hang"]["along"] == pytest.approx(0.89916, abs=1e-12)
    # over the config's own standing partner: its start goes, its other settings stay
    own = {**raw, **tomllib.loads("[partner]\nstart = [8, 2, 0]\nmass = 50\n")}
    out = setup_partner(own, {"hang": "chain_blue_center", "along_in": 35.4, "brake": False}, tmp_path)
    assert "start" not in out["partner"] and out["partner"]["mass"] == 50 and out["partner"]["brake"] is False
    from scrimmage.parts.partner import parse_partner
    from scrimmage.testrange.spec import load_range
    assert parse_partner(out, load_range("range.toml", tmp_path).elements).hang.along == pytest.approx(0.89916)
    out = setup_partner(raw, {"hang": "chain_blue_center", "along_in": 35.4, "across_in": -2.0}, tmp_path)
    assert out["partner"]["hang"]["across"] == pytest.approx(-0.0508, abs=1e-12)
    # the test file: hang and along_in, round-tripped; never with ahead_in or heading_deg
    (tmp_path / "p").mkdir()
    program = _program(tmp_path / "p", 'partner = { hang = "chain_blue_center", along_in = 35.4 }')
    assert program.setup["partner"] == {"hang": "chain_blue_center", "along_in": 35.4}
    assert loads(dumps(program), program.path) == program
    program = _program(tmp_path / "p", 'partner = { hang = "chain_blue_center", along_in = 35.4, across_in = -2 }')
    assert program.setup["partner"] == {"hang": "chain_blue_center", "along_in": 35.4, "across_in": -2.0}
    for bad, msg in (('partner = { hang = "chain_blue_center", ahead_in = 60 }', "has ahead_in and hang"),
                     ("partner = { across_in = 3 }", "has across_in but no hang"),
                     ('partner = { hang = "chain_blue_center", heading_deg = 90 }', "has heading_deg and hang"),
                     ("partner = { hang = 3 }", "hang must be the name of a chain"),
                     ("partner = { along_in = 3 }", "has along_in but no hang"),
                     ('partner = { hang = "chain_blue_center", along_in = "x" }', "along_in must be a number")):
        with pytest.raises(TestFileError, match=msg):
            _program(tmp_path / "p", bad)


def test_a_hanging_partner_shows_in_the_palette(tmp_path):
    """Setup's Hangs on lists the field's chains; an off-carpet range charts climb.harmony and each chain's robots."""
    path = _chain_robot(tmp_path)
    rng = (tmp_path / "range.toml").read_text(encoding="utf-8")
    pal = palette(_chain_world(tmp_path / "lowest", ""), [])
    assert pal["chains"] == ["chain_blue_center"]
    assert "climb.harmony" not in pal["signals"]            # lowest-rung: no HARMONY
    (tmp_path / "range.toml").write_text(rng.replace('rule = "lowest-rung"', 'rule = "off-carpet"\nharmony = 2'),
                                         encoding="utf-8")
    from scrimmage.config import build_world, load_config
    pal = palette(build_world(load_config(path)), [])
    assert {"climb.harmony", "climb.hold.chain_blue_center.robots"} <= set(pal["signals"])
    assert palette(_world(tmp_path / "plain"), [])["chains"] == []



def test_a_hanging_partner_overlapping_the_field_is_refused(tmp_path):
    """I1: a hanging partner is checked in 3D at the start against what it touches: at 0.9 m along the chain it
    reaches into the STAGE's leg; with the leg dropped, under the chain it reaches 3 mm into the core, and 5 cm to the
    chain's right it is clear."""
    from scrimmage.blocks.run import partner_overlap, setup_partner_words
    from scrimmage.config import ConfigError
    with pytest.raises(ConfigError) as e:
        _chain_world(tmp_path / "leg", CHAIN_HANG)
    overlap = partner_overlap(e.value)
    assert overlap is not None and overlap.what == f"obstacle {LEG2}"
    assert f"[partner] starts inside obstacle {LEG2} (their outlines overlap by 0.2" in str(e.value)
    with pytest.raises(ConfigError) as e:
        _chain_world(tmp_path / "core", '\n[partner]\nhang = { hold = "chain_blue_center", along = 0.9 }\n', (LEG2,))
    core = partner_overlap(e.value)
    assert core.what == "element stage_blue_core" and 0.001 < core.depth < 0.01
    w = _chain_world(tmp_path / "clear", CHAIN_HANG, (LEG2,))
    assert w.parts.partner.hang.across == -0.05
    # Setup's partner there: Setup's words, in the Units setting
    folder = tmp_path / "setup"
    _chain_robot(folder)
    test = folder / "t.test.toml"
    test.write_text('[test]\nrobot = "robot.toml"\n\n[setup]\npartner = { hang = "chain_blue_center", along_in = 35.4, '
                    'across_in = -2 }\n', encoding="utf-8")
    with pytest.raises(TestFileError) as e:
        world_for(loads(test.read_text(encoding="utf-8"), test))
    assert str(e.value).startswith(
        f"the partner robot (Setup) starts inside obstacle {LEG2} (their outlines overlap by ")
    assert str(e.value).endswith(" in)")


def test_a_hanging_partner_at_a_negative_along(tmp_path):
    """M2: along is signed: -0.9 hangs it from the vertex mirroring +0.9's, on the chain's other side of the low
    point."""
    import numpy as np
    from scrimmage.testrange.chain import chain_points
    w = _chain_world(tmp_path, CHAIN_HANG.replace("along = 0.9", "along = -0.9"), ("stage_blue_leg3",))
    m, d = w.model, w.data
    eq = m.equality("partner.hang")
    vertex = m.body(int(m.eq_obj2id[eq.id])).name
    e = next(e for e in w.parts.range.elements if e.name == "chain_blue_center")
    s = chain_points(e)[:, 1] - e.center[1]                      # yaw 90: along the chain is +y
    near = 1 + int(np.argmin(np.abs(s[1:-1] - 0.9)))
    assert vertex == f"element.chain_blue_center.v{40 - near}"
    assert float(d.xpos[w.partner.body][1]) < e.center[1] - 0.8


def test_setups_hanging_partner_past_its_limits_is_worded_in_the_units(tmp_path, units):
    """I3: Setup's along_in (or across_in) past its limit says so in the Units setting, not as the config's meters."""
    from scrimmage import units as u
    folder = tmp_path / "f"
    _chain_robot(folder)
    test = folder / "t.test.toml"

    def refusal(partner: str) -> str:
        test.write_text(f'[test]\nrobot = "robot.toml"\n\n[setup]\npartner = {partner}\n', encoding="utf-8")
        with pytest.raises(TestFileError) as e:
            world_for(loads(test.read_text(encoding="utf-8"), test))
        return str(e.value)
    far = '{ hang = "chain_blue_center", along_in = 50 }'
    assert refusal(far) == (
        "the partner robot (Setup) hangs 50 in from the chain's low point; at most 45.04 in either way")
    assert refusal('{ hang = "chain_blue_center", across_in = -20 }') == (
        "the partner robot (Setup) hangs 20 in to the side of its chain; at most 13.78 in either way")
    with u.machine_text():
        assert refusal(far) == ("the partner robot (Setup) hangs 1.270 m from the chain's low point; at most 1.144 m "
                                "either way")
    units("metric")
    assert refusal(far) == (
        "the partner robot (Setup) hangs 1270 mm from the chain's low point; at most 1144 mm either way")


def test_after_a_reset_all_the_partner_settles_again_before_its_rest_is_taken(tmp_path):
    """Reset all (World.reset_all) keeps the clock: the partner's rest reference waits settle_s from the reset, not
    from t = 0 (review: it was taken on the next step, before the partner settled)."""
    w = _world(tmp_path, "\n[partner]\nstart = [4.27, 0.035, 180]\n")
    _settle(w, w.partner.settle_s + 0.1)
    assert w.partner._rest is not None
    w.reset_all()
    _settle(w, 0.01)
    assert w.partner._rest is None
    _settle(w, w.partner.settle_s)
    assert w.partner._rest is not None
