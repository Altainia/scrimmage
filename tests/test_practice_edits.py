"""The Drive tab's Practice switch (edits.set_practice, edits.practice_mode): Off, Intake or Shooting writes or removes
the practice zones in the robot config, the presets configs/range_practice.toml uses, on the 2026 field."""
import tomllib
from pathlib import Path

import pytest
import tomlkit

from scrimmage.assembler import edits
from scrimmage.assembler.edits import EditError
from test_assembler_server import served  # noqa: F401  (fixture)

ROOT = Path(__file__).resolve().parents[1]
RANGE = '[range]\nfile = "2026"\n'
MINE = '\n[[range.source]]\nname = "mine"\ncenter = [-3.0, 1.0]\n'


def zones(doc) -> tuple[list[dict], list[dict]]:
    rng = tomllib.loads(tomlkit.dumps(doc)).get("range", {})
    return rng.get("source", []), rng.get("sink", [])


@pytest.mark.parametrize("text,mode", [("", None), ('[range]\nfile = "intake"\n', None), (RANGE, "off"),
                                       (RANGE + MINE, "off")])
def test_the_mode_of_a_config_without_practice_zones(text, mode):
    assert edits.practice_mode(tomlkit.parse(text)) == mode


def test_intake_writes_the_floor_source_and_the_sink_behind_the_hub():
    doc = tomlkit.parse(RANGE)
    edits.set_practice(doc, "intake")
    sources, sinks = zones(doc)
    assert sources == [{"name": "intake_practice", "center": [2.27, 2.535], "size": [1.0, 1.0], "keep": 6,
                        "interval": 0.5}]
    assert sinks == [{"name": "behind_the_hub", "center": [2.47, 0.0], "size": [1.0, 2.0], "height": 0.3}]
    assert edits.practice_mode(doc) == "intake"


def test_shooting_hands_balls_to_the_robot_up_to_its_hopper():
    doc = tomlkit.parse(RANGE + "\n[shooter.hopper]\ncapacity = 5\n")
    edits.set_practice(doc, "intake")
    edits.set_practice(doc, "shooting")
    sources, sinks = zones(doc)
    assert sources == [{"name": "shooting_practice", "at": "robot", "keep": 5, "interval": 0.5}]
    assert [s["name"] for s in sinks] == ["behind_the_hub"]
    assert edits.practice_mode(doc) == "shooting"
    big = tomlkit.parse(RANGE + "\n[shooter.hopper]\ncapacity = 12\n")
    edits.set_practice(big, "shooting")
    assert zones(big)[0][0]["keep"] == 8


def test_off_removes_only_the_practice_zones():
    doc = tomlkit.parse(RANGE + MINE)
    edits.set_practice(doc, "intake")
    edits.set_practice(doc, "off")
    sources, sinks = zones(doc)
    assert [s["name"] for s in sources] == ["mine"] and sinks == []
    assert edits.practice_mode(doc) == "off"


def test_the_same_mode_again_keeps_a_moved_zone():
    doc = tomlkit.parse(RANGE)
    edits.set_practice(doc, "intake")
    doc["range"]["source"][0]["center"] = [1.0, 1.0]
    edits.set_practice(doc, "intake")
    assert zones(doc)[0][0]["center"] == [1.0, 1.0]


def test_the_practice_robot_switches_and_keeps_its_other_comments():
    text = (ROOT / "configs" / "range_practice.toml").read_text()
    doc = tomlkit.parse(text)
    assert edits.practice_mode(doc) == "intake"
    edits.set_practice(doc, "shooting")
    out = tomlkit.dumps(doc)
    assert edits.practice_mode(tomlkit.parse(out)) == "shooting"
    assert "# the 8 preloaded and 4 more from the floor" in out
    edits.set_practice(doc, "off")
    assert zones(doc) == ([], [])
    tomllib.loads(tomlkit.dumps(doc))


@pytest.mark.parametrize("text", ["", '[range]\nfile = "intake"\n'])
def test_practice_needs_the_2026_field(text):
    with pytest.raises(EditError) as e:
        edits.set_practice(tomlkit.parse(text), "intake")
    assert e.value.field == "practice" and "2026" in e.value.message


def test_an_unknown_mode_is_refused():
    with pytest.raises(EditError) as e:
        edits.set_practice(tomlkit.parse(RANGE), "sometimes")
    assert e.value.field == "practice"


def test_the_practice_edit_writes_the_config_and_undo_puts_it_back(served):
    """POST /api/robot/edit {op: practice, mode}: one undo step; the robot's state says the switch's position."""
    c, cfg = served("configs/range_practice.toml")
    state = lambda: c.call("GET", "/api/robot/state")[1]     # noqa: E731
    assert state()["practice"] == "intake"
    before = cfg.read_text()
    st, r = c.post("/api/robot/edit", {"op": "practice", "mode": "shooting"})
    assert st == 200 and r["ok"], r
    assert state()["practice"] == "shooting"
    assert [s["name"] for s in tomllib.loads(cfg.read_text())["range"]["source"]] == ["shooting_practice"]
    st, r = c.post("/api/robot/undo", {})
    assert st == 200 and r["ok"], r
    assert cfg.read_text() == before and state()["practice"] == "intake"
    st, r = c.post("/api/robot/edit", {"op": "practice", "mode": "never"})
    assert st == 200 and not r["ok"] and r["errors"][0]["field"] == "practice", r


def test_a_robot_off_the_2026_field_has_no_practice_switch(served):
    c, _ = served()
    assert c.call("GET", "/api/robot/state")[1]["practice"] is None
