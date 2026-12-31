"""docs/guide/match.md: every [match] key and game_data is in its tables with the code's defaults, the set_match tool and its
parameters are documented, the error messages are the code's, and the robot code uses the calls the live probes make.
The command-line pages, the Drive tab doc and the scenario editor doc point at it."""

from __future__ import annotations

import dataclasses
import inspect
import re
import tomllib
from pathlib import Path

import pytest

from scrimmage import mcp_server
from scrimmage.driverstation import MATCH_KEYS, STATIONS, MatchSettings, check_game_data

ROOT = Path(__file__).resolve().parent.parent
DOC = ROOT / "docs" / "guide" / "match.md"


def text() -> str:
    return DOC.read_text(encoding="utf-8")


def flat(s: str) -> str:
    """The text with its line wrapping undone, so a phrase is found however the doc wraps it."""
    return " ".join(s.split())


def table_rows(doc: str) -> dict[str, list[str]]:
    """The key tables' rows by their first column's key: | `station` | `"blue1"` | ..."""
    out = {}
    for line in doc.splitlines():
        if m := re.match(r"\| `(\w+)` \|", line):
            out[m.group(1)] = [c.strip() for c in line.split("|")[1:-1]]
    return out


def test_every_key_is_in_a_table_with_its_default():
    rows = table_rows(text())
    defaults = dataclasses.asdict(MatchSettings())
    for key in MATCH_KEYS:
        assert key in rows, f"docs/guide/match.md's tables leave out the [match] key {key!r}"
        want = defaults[key]
        shown = rows[key][1]
        if isinstance(want, bool):
            assert shown == f"`{str(want).lower()}`", (key, shown)
        elif isinstance(want, str):
            assert shown == f'`"{want}"`', (key, shown)
        else:
            assert shown == f"`{want:g}`", (key, shown)
    assert "game_data" in rows
    assert ", ".join(f"`{s}`" for s in STATIONS[:-1]) + f" or `{STATIONS[-1]}`" in flat(text())


def test_the_example_parses():
    blocks = re.findall(r"```toml\n(.*?)```", text(), re.S)
    assert blocks
    for b in blocks:
        raw = tomllib.loads(b)
        MatchSettings().merged(raw["match"], "[match]")
        for step in raw["step"]:
            if "game_data" in step:
                check_game_data(step["game_data"], "step")


def test_set_match_is_documented_with_its_parameters():
    doc = text()
    params = list(inspect.signature(mcp_server.set_match).parameters)
    assert params == ["station", "fms", "timer", "game_data", "auto_seconds", "teleop_seconds"]
    row = next(line for line in doc.splitlines() if line.startswith("| `set_match` |"))
    for p in params:
        assert f"`{p}`" in row, p
    agents = (ROOT / "docs" / "command-line" / "agents.md").read_text(encoding="utf-8")
    readme_row = next(line for line in agents.splitlines() if line.startswith("| `set_match` |"))
    for p in params:
        assert f"`{p}`" in readme_row, p
    assert "docs/guide/match.md" in readme_row


def test_set_match_tells_agents_wpilib_2027s_game_data_calls():
    """An agent writing robot code from set_match's description gets WPILib 2027's names, not 2026's."""
    words = mcp_server.set_match.__doc__
    assert "getGameData" in words and "get_game_data" in words and "getGameSpecificMessage" not in words


def test_the_scenario_page_lists_every_scenario_key():
    page = (ROOT / "docs" / "command-line" / "scenarios.md").read_text(encoding="utf-8")
    block = page.split("## The file", 1)[1].split("```toml\n", 1)[1].split("```", 1)[0]
    raw = tomllib.loads(block)
    assert set(raw["match"]) == set(MATCH_KEYS)
    assert "game_data" in raw["step"][0]


@pytest.mark.parametrize("table", [
    {"station": "red4"}, {"alliance": "red"}, {"timer": "yes"}, {"auto_seconds": 0},
])
def test_the_error_messages_are_the_codes(table):
    with pytest.raises(ValueError) as e:
        MatchSettings().merged(table, "[match]")
    msg = str(e.value)
    doc = flat(text())   # the doc wraps long messages
    if "station" in table or "alliance" in table:
        assert msg in doc, msg                                    # in full
    else:
        assert msg.removeprefix("[match] ").split(", not")[0] in doc, msg   # without the value


def test_the_game_data_message_is_the_codes():
    with pytest.raises(ValueError) as e:
        check_game_data("x" * 65, "step 2 (shift):")
    assert str(e.value) in flat(text())


def test_the_robot_code_matches_the_live_probes():
    doc = text()
    py = (ROOT / "tests" / "match_probe_py" / "robot.py").read_text(encoding="utf-8")
    for call in ("MatchState.get_game_data()", "MatchState.get_alliance()", "MatchState.get_location()",
                 "RobotState.is_fms_attached()", "MatchState.get_match_time()"):     # WPILib 2027 (RobotPy)
        assert call in py and call in doc, call
    # the Java kitbot's MatchProbe, which compiles against WPILib 2027
    java = (ROOT / "tests" / "test_java_kitbot_e2e.py").read_text(encoding="utf-8")
    for call in ("import org.wpilib.driverstation.MatchState;", "MatchState.getGameData()", "MatchState.getAlliance()"):
        assert call in java and call in doc, call
    snippet = re.search(r"```java\n(.*?)```", doc, re.S).group(1)
    assert "edu.wpi.first" not in snippet and "DriverStation" not in snippet, snippet   # WPILib 2026's names


def test_the_other_docs_point_here():
    for name in ("drive.md", "scenario-editor.md"):
        assert "match.md" in (ROOT / "docs" / "guide" / name).read_text(encoding="utf-8"), name
    scenarios = (ROOT / "docs" / "command-line" / "scenarios.md").read_text(encoding="utf-8")
    assert "(../guide/match.md)" in scenarios and "game_data" in scenarios
    drive = flat((ROOT / "docs" / "guide" / "drive.md").read_text(encoding="utf-8"))
    for words in ("**Enter**", "aren't saved", "**Auto length**"):
        assert words in drive, words
    doc = flat(text())
    assert "`scrimmage serve` ignores `[match]`" in doc
    for words in ("press **Enter** or leave the box", "**aren't saved**", "**Auto length and Teleop length** are in seconds", "## In the Robot tab"):
        assert words in doc, words
