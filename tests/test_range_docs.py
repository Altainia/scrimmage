"""docs/test-range.md: its TOML examples parse, and its complete example builds a World."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from scrimmage.testrange.spec import BUILTIN_RANGES, load_range
from scrimmage.world import World

ROOT = Path(__file__).resolve().parent.parent
DOC = ROOT / "docs" / "test-range.md"
FENCE = re.compile(r"(<!-- complete -->\n)?```toml\n(.*?)```", re.S)


def blocks() -> list[tuple[bool, str]]:
    """(marked complete, text) of every toml block in the doc."""
    return [(m.group(1) is not None, m.group(2)) for m in FENCE.finditer(DOC.read_text(encoding="utf-8"))]


def test_docs_range_examples_parse():
    mine = [(done, text) for done, text in blocks() if text.lstrip().startswith(("[range]", "[shooter]"))]
    assert mine, "docs/test-range.md has no [range] or [shooter] example"
    for _, text in mine:
        tomllib.loads(text)


def test_docs_complete_example_builds_a_world():
    complete = [text for done, text in blocks() if done]
    assert len(complete) == 1, "mark exactly one example <!-- complete -->"
    cfg = tomllib.loads(complete[0])
    assert "range" in cfg and "shooter" in cfg
    w = World(cfg, ROOT)
    assert w.test_range is not None and w.test_range.shooter is not None
    assert w.test_range.counts()["held"] == cfg["range"]["preload"]


def test_docs_range_file_example_loads(tmp_path):
    """The range-file example in the doc is a real range file."""
    files = [text for _, text in blocks() if text.lstrip().startswith("# range file")]
    assert len(files) == 1
    (tmp_path / "mine.toml").write_text(files[0], encoding="utf-8")
    rng = load_range("mine.toml", tmp_path)
    assert rng.goals and rng.starts


def test_docs_names_match_the_code():
    """Keys and commands the doc relies on exist."""
    text = DOC.read_text(encoding="utf-8")
    for name in BUILTIN_RANGES:
        assert f'"{name}"' in text
    for word in ("rolling_resistance", "LAUNCH_CLEAR_S", "/MuJoCo/Balls", "by_time", "robot_env", "launcher aim"):
        assert word in text


def test_docs_name_a_pieces_squeeze_keys_and_how_to_measure_them():
    """The `[piece.<name>]` table's `stiffness`, `restitution` and `soft`, and measuring.md's two NOTE tests."""
    text = DOC.read_text(encoding="utf-8")
    for key in ("`stiffness` (N/m)", "`restitution` (above 0", "`soft = true`"):
        assert key in text
    measuring = (ROOT / "docs" / "measuring.md").read_text(encoding="utf-8")
    for heading, key in (("## NOTE squeeze", "stiffness"), ("## NOTE drop", "restitution")):
        assert heading in measuring
        section = measuring.split(heading, 1)[1].split("\n## ", 1)[0]
        assert f"[piece.note] {key}" in section


def test_climbing_docs_name_the_chain_and_harmony():
    """docs/climbing.md (K5 D11): the chain element, the off-carpet rule, HARMONY and the hanging partner; rope stays
    not modeled, a chain is."""
    text = (ROOT / "docs" / "climbing.md").read_text(encoding="utf-8")
    for word in ('kind = "chain"', "off-carpet", "harmony", "hang"):
        assert word in text, word
    assert "Chain and rope aren't modeled" not in text
    assert "Rope isn't modeled" in text


def test_the_2024_field_docs_say_the_note_turns_soft():
    """K5: docs/test-range.md no longer calls the 2024 NOTE only a rigid stand-in, and has its soft pieces section."""
    text = DOC.read_text(encoding="utf-8")
    assert "a rigid stand-in for the foam ring" not in text
    assert "### Soft pieces" in text and "The pool of 2" in text


PRACTICE = ROOT / "configs" / "fastmode_range_practice.toml"


def _practice_world(text: str) -> World:
    """configs/fastmode_range_practice.toml's text as a World, its [robot_program] dropped (its fast-mode `SimMotor:`
    ids bind with no robot program), reset as a session starts."""
    cfg = tomllib.loads(text)
    cfg.pop("robot_program")
    w = World(cfg, PRACTICE.parent)
    w.test_range.reset()
    return w


def test_the_practice_example_loads_and_its_floor_source_fills_its_area():
    """The example config for practice: an intake-practice floor source on clear carpet and a sink behind the hub;
    it loads as a config, and after a reset the source has made its six balls, all in its area."""
    from scrimmage.config import load_config
    load_config(PRACTICE)
    text = PRACTICE.read_text(encoding="utf-8")
    w = _practice_world(text)
    counts = w.test_range.counts()
    assert counts["made"] == {"intake_practice": 6} and counts["sunk"] == {"behind_the_hub": 0}
    (s,) = w.test_range.range.sources
    b = w.test_range.balls
    inside = [i for i in range(b.n) if b.field[i] and all(abs(b._qpos[i, k] - s.center[k]) <= s.size[k] / 2
                                                          for k in (0, 1))]
    assert len(inside) == 6


def test_the_practice_examples_commented_robot_source_works_uncommented():
    """Shooting practice: the commented-out `at = "robot"` source, uncommented in place of the floor source, loads;
    the robot holds its keep after a reset (the preload counts toward it)."""
    text = PRACTICE.read_text(encoding="utf-8")
    floor, robot = text.split("# [[range.source]]", 1)
    floor = re.sub(r"\[\[range\.source\]\]\n(?:[a-z].*\n)+", "", floor, count=1)
    robot = "[[range.source]]" + re.sub(r"(?m)^# ", "", robot.split("\n\n", 1)[0]) + "\n\n" + robot.split("\n\n", 1)[1]
    w = _practice_world(floor + robot)
    (s,) = w.test_range.range.sources
    assert s.at == "robot"
    assert w.test_range.counts()["held"] == s.keep
