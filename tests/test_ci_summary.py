"""tools/ci_summary.py: the `all tests` job's one verdict on a CI run. It passes only when every job passed, every
expected shard reported, each group's shards ran every collected file exactly once and nothing failed. Reruns are
listed, never hidden, and don't fail the run."""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "ci_summary.py"


def _tool():
    spec = importlib.util.spec_from_file_location("scrimmage_ci_summary", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


FILES = ["tests/a.py", "tests/b.py", "tests/c.py", "tests/d.py"]
GREEN = {"test": {"result": "success"}, "windows": {"result": "success"}}


def shard(k, n, mine, platform="linux", python="3.13", files=FILES, **extra):
    report = {"shard": f"{k}/{n}", "platform": platform, "python": python, "files_all": list(files),
              "files_mine": list(mine), "seconds": {f: 1.0 for f in mine}, "failed": [], "reruns": [],
              "collection_errors": [], "exitstatus": 0}
    report.update(extra)
    return report


def two_groups():
    return [shard(1, 2, FILES[:2]), shard(2, 2, FILES[2:]),
            shard(1, 2, FILES[:3], platform="windows"), shard(2, 2, FILES[3:], platform="windows")]


EXPECT = {"linux-3.13": 2, "windows-3.13": 2}


def test_all_green():
    ok, text = _tool().summarize(two_groups(), EXPECT, GREEN)
    assert ok, text
    assert "all passed" in text.lower()


def test_missing_shard_report_fails():
    reports = [shard(1, 4, FILES[:1]), shard(3, 4, FILES[2:3]), shard(4, 4, FILES[3:])]
    ok, text = _tool().summarize(reports, {"linux-3.13": 4}, GREEN)
    assert not ok
    assert "2/4" in text and "linux-3.13" in text


def test_a_group_with_no_reports_fails():
    ok, text = _tool().summarize(two_groups(), {**EXPECT, "windows-3.11": 2}, GREEN)
    assert not ok and "windows-3.11" in text


def test_file_run_by_no_shard_fails():
    reports = [shard(1, 2, FILES[:2]), shard(2, 2, FILES[2:3])]
    ok, text = _tool().summarize(reports, {"linux-3.13": 2}, GREEN)
    assert not ok and "tests/d.py" in text


def test_file_run_by_two_shards_fails():
    reports = [shard(1, 2, FILES[:3]), shard(2, 2, FILES[2:])]
    ok, text = _tool().summarize(reports, {"linux-3.13": 2}, GREEN)
    assert not ok and "tests/c.py" in text


def test_shards_that_collected_different_files_fail():
    reports = [shard(1, 2, FILES[:2]), shard(2, 2, FILES[2:], files=FILES + ["tests/e.py"])]
    ok, text = _tool().summarize(reports, {"linux-3.13": 2}, GREEN)
    assert not ok and "tests/e.py" in text


def test_a_failed_job_fails():
    ok, text = _tool().summarize(two_groups(), EXPECT, {**GREEN, "windows-java": {"result": "failure"}})
    assert not ok and "windows-java" in text


def test_a_cancelled_or_skipped_job_fails():
    ok, _ = _tool().summarize(two_groups(), EXPECT, {**GREEN, "java": {"result": "cancelled"}})
    assert not ok
    ok, _ = _tool().summarize(two_groups(), EXPECT, {**GREEN, "java": {"result": "skipped"}})
    assert not ok


def test_a_failed_test_is_listed_by_shard():
    reports = two_groups()
    reports[3]["failed"] = [{"nodeid": "tests/d.py::test_x", "when": "call", "message": "assert 1 == 2"}]
    reports[3]["exitstatus"] = 1
    ok, text = _tool().summarize(reports, EXPECT, GREEN)
    assert not ok
    assert "tests/d.py::test_x" in text and "windows-3.13 2/2" in text and "assert 1 == 2" in text


def test_collection_error_counts_as_failure():
    reports = two_groups()
    reports[0]["collection_errors"] = ["tests/a.py"]
    ok, text = _tool().summarize(reports, EXPECT, GREEN)
    assert not ok and "tests/a.py" in text


def test_reruns_are_listed_but_do_not_fail():
    reports = two_groups()
    reports[1]["reruns"] = [{"nodeid": "tests/c.py::test_page", "message": "TimeoutError: 30000ms"}]
    ok, text = _tool().summarize(reports, EXPECT, GREEN)
    assert ok, text
    assert "tests/c.py::test_page" in text and "TimeoutError" in text and "linux-3.13 2/2" in text


def test_the_command_line_reads_a_folder_and_writes_the_summary(tmp_path):
    reports = tmp_path / "reports"
    for i, report in enumerate(two_groups()):
        folder = reports / f"shard-report-{i}"
        folder.mkdir(parents=True)
        (folder / "shard-report.json").write_text(json.dumps(report), encoding="utf-8")
    summary = tmp_path / "summary.md"
    env = {**os.environ, "NEEDS_JSON": json.dumps(GREEN), "GITHUB_STEP_SUMMARY": str(summary)}
    args = [sys.executable, str(TOOL), str(reports), "--expect", "linux-3.13=2", "--expect", "windows-3.13=2"]
    r = subprocess.run(args, env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "all passed" in summary.read_text(encoding="utf-8").lower()
    r = subprocess.run(args + ["--expect", "linux-3.11=2"], env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 1


def test_a_whole_job_report_lists_its_reruns_and_failures_without_joining_a_shard_group():
    """The java and windows-java jobs run part of the suite unsharded (shard null): their reruns and failures are on
    the page, and they don't count as unexpected shards of linux-3.13 or windows-3.13."""
    java = shard(1, 1, ["tests/test_java_e2e.py"], files=["tests/test_java_e2e.py"], shard=None, job="java")
    java["reruns"] = [{"nodeid": "tests/test_java_e2e.py::test_java_maxswerve_auto_scenario", "message": "pose"}]
    ok, text = _tool().summarize(two_groups() + [java], EXPECT, GREEN)
    assert ok, text
    assert "test_java_maxswerve_auto_scenario" in text and "java" in text
    java["failed"] = [{"nodeid": "tests/test_java_e2e.py::test_x", "when": "call", "message": "boom"}]
    ok, text = _tool().summarize(two_groups() + [java], EXPECT, GREEN)
    assert not ok and "tests/test_java_e2e.py::test_x" in text
