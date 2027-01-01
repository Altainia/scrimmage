"""The repository's committed Claude Code settings (#303): only the Scrimmage bench tools are allowed, so a
kickoff's permission prompts don't land on the projector, and nothing else changes how Claude Code behaves for a
developer (no edit rules, no server approval: they still choose whether to use the scrimmage server)."""

import fnmatch
import json
import subprocess
from pathlib import Path

from scrimmage import mcp_server

ROOT = Path(__file__).resolve().parents[1]
SETTINGS = ROOT / ".claude" / "settings.json"


def test_the_committed_settings_allow_only_the_bench_tools():
    assert json.loads(SETTINGS.read_text(encoding="utf-8")) == {"permissions": {"allow": ["mcp__scrimmage__bench_*"]}}


def test_the_rule_matches_the_servers_bench_tools_and_nothing_else():
    names = [t.name for t in mcp_server.server._tool_manager.list_tools()]
    matched = sorted(n for n in names if fnmatch.fnmatchcase(f"mcp__scrimmage__{n}", "mcp__scrimmage__bench_*"))
    assert matched == ["bench_check", "bench_compare", "bench_fit", "bench_focus", "bench_gallery", "bench_run",
                       "bench_sweep"]


def test_only_settings_json_is_committed_under_claude():
    tracked = subprocess.run(["git", "ls-files", ".claude"], cwd=ROOT, capture_output=True, text=True, check=True)
    assert tracked.stdout.split() == [".claude/settings.json"]
    ignored = subprocess.run(["git", "check-ignore", "--no-index", ".claude/settings.local.json", ".claude/x.json"],
                             cwd=ROOT, capture_output=True, text=True)
    assert ignored.stdout.split() == [".claude/settings.local.json", ".claude/x.json"]
