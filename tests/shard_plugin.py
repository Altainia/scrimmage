"""Run one share of the test suite: `pytest --shard K/N` (1 <= K <= N) keeps the test files of shard K of N and
deselects the rest. CI runs the N shards as parallel jobs.

Files, not tests, are split, so a module's fixtures are set up once, as in a whole run. Files are packed longest first,
each into the shard with the least time so far, on the seconds per file recorded in tests/durations.json for this
platform (`python tools/ci_durations.py --write` refreshes it from a green CI run). A file not in it counts as the
median, so a new file still runs, in exactly one shard. Every shard computes the same split from the same collected
files, so together they run everything once.

`--shard-report PATH` (with or without --shard) writes a JSON report at the end: the files collected and the files
this shard ran, seconds per file, failures, reruns and collection errors. tools/ci_summary.py reads every shard's
report to say whether the whole run passed and ran everything.

apply_reruns(items) gives tests marked `browser` or `realtime` two reruns (pytest-rerunfailures) when
SCRIMMAGE_RERUN_FLAKY=1 (CI sets it); without it a failure is a failure."""

from __future__ import annotations

import json
import os
import statistics
import sys
from pathlib import Path

import pytest

DURATIONS = Path(__file__).with_name("durations.json")
FLAKY_KINDS = ("browser", "realtime")
RERUNS, RERUNS_DELAY = 2, 1
MESSAGE_CHARS = 300


def file_key(nodeid: str) -> str:
    """The test file of a node id, with / separators: "tests/a.py::C::t[x]" -> "tests/a.py"."""
    return nodeid.split("::", 1)[0].replace("\\", "/")


def platform_name() -> str:
    return "windows" if sys.platform == "win32" else "linux"


def load_durations(path: Path, platform: str) -> dict[str, float]:
    """Seconds per test file on `platform` ("linux" or "windows"); {} when the file or the platform is missing."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    return {k: float(v) for k, v in data.get(platform, {}).items()}


def assign(files: list[str], seconds: dict[str, float], n: int) -> list[list[str]]:
    """Split `files` into n lists: longest first (ties by name), each to the shard with the least total so far (ties:
    the lowest index). A file without a time counts as the median of the given files' times (1.0 when none has one)."""
    known = [seconds[f] for f in files if f in seconds]
    default = statistics.median(known) if known else 1.0
    weight = {f: seconds.get(f, default) for f in files}
    shards: list[list[str]] = [[] for _ in range(n)]
    totals = [0.0] * n
    for f in sorted(set(files), key=lambda f: (-weight[f], f)):
        i = min(range(n), key=lambda i: (totals[i], i))
        shards[i].append(f)
        totals[i] += weight[f]
    return shards


def apply_reruns(items) -> None:
    """Two reruns for each `browser` or `realtime` test when SCRIMMAGE_RERUN_FLAKY=1 (CI); none otherwise."""
    if os.environ.get("SCRIMMAGE_RERUN_FLAKY") != "1":
        return
    for item in items:
        if any(kind in item.keywords for kind in FLAKY_KINDS):
            item.add_marker(pytest.mark.flaky(reruns=RERUNS, reruns_delay=RERUNS_DELAY))


def _parse_shard(text: str) -> tuple[int, int]:
    try:
        k, n = (int(x) for x in text.split("/"))
    except ValueError:
        raise pytest.UsageError(f"--shard takes K/N, as in 2/4, not {text!r}") from None
    if not 1 <= k <= n:
        raise pytest.UsageError(f"--shard {text}: K must be 1 to N")
    return k, n


def _message(report) -> str:
    text = str(report.longrepr) if report.longrepr is not None else ""
    crash = getattr(report.longrepr, "reprcrash", None)
    if crash is not None and getattr(crash, "message", None):
        text = crash.message
    lines = [line for line in text.splitlines() if line.strip()]
    return (lines[0] if lines else "")[:MESSAGE_CHARS]


def pytest_addoption(parser):
    group = parser.getgroup("shard")
    group.addoption("--shard", default=None, metavar="K/N", help="run shard K of N (split by test file)")
    group.addoption("--shard-report", default=None, metavar="PATH", help="write this run's shard report (JSON)")


class _Shard:
    """This run's shard and what it saw; registered as a plugin by pytest_configure."""

    def __init__(self, config, shard: tuple[int, int] | None):
        self.config = config
        self.shard = shard
        self.files_all: list[str] = []
        self.files_mine: list[str] = []
        self.collection_errors: list[str] = []
        self.seconds: dict[str, float] = {}
        self.failed: list[dict] = []
        self.reruns: list[dict] = []

    def pytest_collectreport(self, report):
        if report.failed:
            self.collection_errors.append(file_key(report.nodeid))

    @pytest.hookimpl(trylast=True)
    def pytest_collection_modifyitems(self, config, items):
        files = sorted({file_key(i.nodeid) for i in items} | set(self.collection_errors))
        self.files_all = files
        if self.shard is None:
            self.files_mine = files
            return
        k, n = self.shard
        mine = set(assign(files, load_durations(DURATIONS, platform_name()), n)[k - 1])
        self.files_mine = sorted(mine)
        dropped = [i for i in items if file_key(i.nodeid) not in mine]
        if dropped:
            config.hook.pytest_deselected(items=dropped)
            items[:] = [i for i in items if file_key(i.nodeid) in mine]

    def pytest_runtest_logreport(self, report):
        f = file_key(report.nodeid)
        self.seconds[f] = self.seconds.get(f, 0.0) + (report.duration or 0.0)
        if report.outcome == "rerun":
            self.reruns.append({"nodeid": report.nodeid, "message": _message(report)})
        elif report.failed:
            self.failed.append({"nodeid": report.nodeid, "when": report.when, "message": _message(report)})

    def pytest_sessionfinish(self, session, exitstatus):
        path = self.config.getoption("--shard-report")
        if not path:
            return
        report = {
            "shard": f"{self.shard[0]}/{self.shard[1]}" if self.shard else None, "platform": platform_name(),
            "python": f"{sys.version_info.major}.{sys.version_info.minor}",
            "files_all": self.files_all, "files_mine": self.files_mine,
            "seconds": {f: round(s, 2) for f, s in sorted(self.seconds.items())},
            "failed": self.failed, "reruns": self.reruns,
            "collection_errors": sorted(set(self.collection_errors)), "exitstatus": int(exitstatus),
        }
        Path(path).write_text(json.dumps(report, indent=1), encoding="utf-8")


def pytest_configure(config):
    text = config.getoption("--shard")
    config.pluginmanager.register(_Shard(config, _parse_shard(text) if text else None), "scrimmage-shard")
