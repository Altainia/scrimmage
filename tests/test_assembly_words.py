"""The warnings a robot's assembly gives (World.warnings: its parts', its Bench ideas', its fit's, its range's) are
worded twice (checks.Said, #388): the machine text is the source's English, and shown() words them in the Language
setting of the moment, so the Robot and Drive tabs follow a Language change without building the robot again."""
import shutil

import pytest

from scrimmage import i18n
from scrimmage.checks import Said, shown
from scrimmage.world import World

from range_fixtures import KITBOT, LAUNCHER, range_cfg
from test_bench_part_config import _idea
from test_measure_use import cylinder_file, robot as cylinder_robot
from test_part_overlay import folder  # noqa: F401  (the fixture)
from test_shooter_fit import FIT, IDEA as FIT_IDEA, fit_cfg


@pytest.fixture
def pseudo(monkeypatch):
    """en-GB as a pseudo catalog: every sentence it has no plural for reads "XX <source>"."""
    real = i18n._entry
    monkeypatch.setattr(i18n, "_entry", lambda key, lang, plural: ("XX " + key.split("\u0004")[-1])
                        if lang == "en-GB" and not plural else real(key, lang, plural))


def _follow(warnings, language) -> list[str]:
    """Each warning is a Said whose shown words change with the Language setting while its machine text stays the
    source's English; the machine texts, for the caller's checks."""
    assert warnings
    language("en-US")
    us = [shown(w) for w in warnings]
    assert all(isinstance(w, Said) for w in warnings), [w for w in warnings if not isinstance(w, Said)]
    assert us == [str(w) for w in warnings] and not any("XX" in w for w in us), us
    language("en-GB")
    gb = [shown(w) for w in warnings]
    assert all("XX " in w for w in gb), gb
    assert [str(w) for w in warnings] == us          # the machine text didn't change
    language("en-US")
    assert [shown(w) for w in warnings] == us
    return us


def test_a_robots_part_idea_binding_and_range_warnings_follow_the_language(tmp_path, language, pseudo):
    _idea(tmp_path)
    launcher = {**LAUNCHER, "ids": {"shooter": "PWM:2"}}          # the hood has no device ID
    idea = {"name": "shooter", "bench": "hooded_fuel.toml", "attach": "drive.top", "pos": [0.0, 0.0, 0.6],
            "ids": {"shooter": "PWM:4"}}                          # no mass; the idea's target_rps is left out
    cfg = range_cfg(part=[*KITBOT, launcher, idea],
                    range={"source": [{"name": "s", "center": [2.27, 2.535]}],
                           "sink": [{"name": "k", "center": [2.27, 2.535]}]},   # a sink over a source
                    robot_program={"command": ["true"], "not_modeled": ["nope.spin", "launcher.shooter"]})
    language("en-GB")                                             # built in another language than it is shown in
    world = World(cfg, tmp_path)
    us = _follow(world.warnings, language)
    for start in ("launcher.hood has no device ID", "shooter: its weight isn't known",
                  "shooter: the Bench's target_rps for shooter is left out",
                  "[robot_program] not_modeled: 'nope.spin' names no part",
                  "[robot_program] not_modeled: 'launcher.shooter' has a device ID",
                  "[[range.sink]] 'k' overlaps [[range.source]] 's'"):
        assert any(w.startswith(start) for w in us), (start, us)
    # a warning about a field keeps the field the Robot tab shows it on
    fields = {w: getattr(w, "fields", ()) for w in world.warnings}
    assert fields[next(w for w in world.warnings if w.startswith("launcher.hood"))] == (("launcher", "ids:hood"),)
    assert fields[next(w for w in world.warnings if "'launcher.shooter'" in w)] == (("launcher", "ids:shooter"),)


def test_an_idea_on_a_field_with_no_balls_says_so_in_the_language(tmp_path, language, pseudo):
    _idea(tmp_path)
    idea = {"name": "shooter", "bench": "hooded_fuel.toml", "attach": "drive.top", "pos": [0.0, 0.0, 0.6],
            "mass": 2.0, "ids": {"shooter": "PWM:4"}}
    world = World({"part": [*KITBOT, idea]}, tmp_path)
    us = _follow(world.warnings, language)
    assert any(w.startswith("shooter: this field has no balls") for w in us), us


def test_a_plugin_overlays_notes_follow_the_language(folder, language, pseudo):  # noqa: F811
    (folder / "scrimmage-edits.toml").write_text("[body.hook_B]\nmass = 1.0\n"
                                                 "[body.wrist.joint]\ndamping = 1.0\n")
    world = World({"part": [{"name": "arm", "path": "arm"}]}, folder.parent)
    us = _follow(world.warnings, language)
    assert us == ["arm: scrimmage-edits.toml: body hook_B is no longer in the part; its edits were dropped",
                  "arm: scrimmage-edits.toml: body wrist has no joint; its joint edits were dropped"], us


def test_a_grip_that_grips_nothing_says_so_in_the_language(folder, language, pseudo):  # noqa: F811
    text = (folder / "part.toml").read_text()
    world = World({"part": [{"name": "arm", "path": "arm", "grip": {"arm": "rubber"}}]}, folder.parent)
    us = _follow(world.warnings, language)
    assert us == ["arm: parts[0] 'arm': body arm has no geom that touches anything, so its grip does nothing"], us
    assert (folder / "part.toml").read_text() == text


def test_a_measured_cylinders_notes_follow_the_language(tmp_path, language, pseudo):
    name = cylinder_file(tmp_path, [0.2] * 3)
    world = World(cylinder_robot(measured=name, friction=12.0), tmp_path)
    us = _follow([w for w in world.warnings if w.startswith("cyl: ")], language)
    assert len(us) == 1 and "the strokes were fit with friction 8 N" in us[0], us


def test_a_stale_fits_warning_follows_the_language(tmp_path, language, pseudo):
    (tmp_path / FIT_IDEA.name).write_text(FIT_IDEA.read_text() + "\n# a change after the fit\n")
    shutil.copy(FIT, tmp_path / FIT.name)
    world = World(fit_cfg(tmp_path / FIT.name), None)
    us = _follow([w for w in world.warnings if "fitted" in w], language)
    assert us == ["the idea hooded_fuel.toml changed since it was fitted into hooded_fuel.fit.toml: fit it again"], us


def test_a_said_warning_is_still_text_for_its_readers(tmp_path):
    """A part's warning is a str as before: joined, compared and put in JSON as its machine text."""
    import json
    _idea(tmp_path)
    world = World({"part": [*KITBOT, {"name": "shooter", "bench": "hooded_fuel.toml", "attach": "drive.top",
                                      "pos": [0.0, 0.0, 0.6], "ids": {"shooter": "PWM:4"}}]}, tmp_path)
    w = next(w for w in world.warnings if "weight isn't known" in w)
    assert json.loads(json.dumps([w])) == [str(w)] and w == str(w)
