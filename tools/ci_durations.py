"""Refresh tests/durations.json, the seconds per test file the CI shards are balanced on (tests/shard_plugin.py).

    python tools/ci_durations.py                 # the latest green CI run on main: print old and new shard totals
    python tools/ci_durations.py --run 123 --write

Downloads the run's shard reports (artifacts shard-report-*) with the GitHub CLI (`gh`), takes each platform's
Python 3.13 times and, with --write, rewrites tests/durations.json. Run it when a run's summary shows the shards
drifting apart by more than a few minutes."""

from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DURATIONS = ROOT / "tests" / "durations.json"
PYTHON = "3.13"
SHARDS = {"linux": 5, "windows": 5}   # as .github/workflows/ci.yml runs them


def merge(reports: list[dict]) -> dict[str, dict[str, float]]:
    """{platform: {file: seconds}} from the Python 3.13 shard reports, rounded to 0.1 s and never below 0.1. A whole
    job's report (no shard: the java jobs') is left out: the files it runs are skipped in the shards."""
    out: dict[str, dict[str, float]] = {}
    for report in reports:
        if report.get("python") != PYTHON or report.get("shard") is None:
            continue
        times = out.setdefault(report["platform"], {})
        for f, s in report.get("seconds", {}).items():
            times[f] = max(round(float(s), 1), 0.1)
    return {p: dict(sorted(t.items())) for p, t in sorted(out.items())}


def dump(durations: dict[str, dict[str, float]]) -> str:
    return json.dumps(durations, indent=1, sort_keys=True) + "\n"


def _gh(*args: str) -> str:
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True, encoding="utf-8").stdout


def _latest_green_run() -> str:
    out = _gh("run", "list", "--workflow", "CI", "--branch", "main", "--status", "success", "--limit", "1",
              "--json", "databaseId")
    runs = json.loads(out)
    if not runs:
        sys.exit("no green CI run on main")
    return str(runs[0]["databaseId"])


def _totals(durations: dict[str, dict[str, float]], platform: str) -> list[float]:
    spec = importlib.util.spec_from_file_location("shard_plugin", ROOT / "tests" / "shard_plugin.py")
    plugin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin)
    times = durations.get(platform, {})
    files = sorted(times)
    return [sum(times[f] for f in s) / 60 for s in plugin.assign(files, times, SHARDS[platform])]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run", help="the CI run's id (default: the latest green run on main)")
    ap.add_argument("--write", action="store_true", help="rewrite tests/durations.json")
    args = ap.parse_args(argv)
    run = args.run or _latest_green_run()
    with tempfile.TemporaryDirectory() as tmp:
        _gh("run", "download", run, "--pattern", "shard-report-*", "--dir", tmp)
        reports = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(Path(tmp).rglob("*.json"))]
    new = merge(reports)
    old = json.loads(DURATIONS.read_text(encoding="utf-8")) if DURATIONS.exists() else {}
    for platform in sorted(SHARDS):
        if platform not in new:
            print(f"{platform}: no Python {PYTHON} reports in run {run}; kept as it was")
            new[platform] = old.get(platform, {})
            continue
        before = ", ".join(f"{t:.1f}" for t in _totals(old, platform))
        after = ", ".join(f"{t:.1f}" for t in _totals(new, platform))
        print(f"{platform}: shard minutes on the old times [{before}], on run {run}'s [{after}]")
    if args.write:
        DURATIONS.write_text(dump(new), encoding="utf-8")
        print(f"wrote {DURATIONS.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
