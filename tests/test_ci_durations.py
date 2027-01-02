"""tools/ci_durations.py: tests/durations.json (seconds per test file, per platform) rebuilt from a green CI run's
shard reports, so the shards stay balanced as tests are added."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _tool():
    spec = importlib.util.spec_from_file_location("scrimmage_ci_durations", ROOT / "tools" / "ci_durations.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def report(platform, python, seconds):
    return {"shard": "1/2", "platform": platform, "python": python, "seconds": seconds}


def test_merge_takes_313_seconds_per_platform():
    reports = [report("linux", "3.13", {"tests/a.py": 12.34}), report("linux", "3.13", {"tests/b.py": 3.0}),
               report("linux", "3.11", {"tests/a.py": 99.0, "tests/c.py": 5.0}),
               report("windows", "3.13", {"tests/a.py": 20.0})]
    assert _tool().merge(reports) == {"linux": {"tests/a.py": 12.3, "tests/b.py": 3.0},
                                      "windows": {"tests/a.py": 20.0}}


def test_merge_rounds_and_sorts():
    durations = _tool().merge([report("linux", "3.13", {"tests/z.py": 0.04, "tests/a.py": 1.26})])
    assert durations == {"linux": {"tests/a.py": 1.3, "tests/z.py": 0.1}}   # never 0: a file always weighs something
    text = _tool().dump(durations)
    assert list(json.loads(text)["linux"]) == ["tests/a.py", "tests/z.py"]
    assert text == _tool().dump(json.loads(text)) and text.endswith("\n")


def test_the_committed_file_is_in_this_form():
    path = ROOT / "tests" / "durations.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert set(data) == {"linux", "windows"}
    assert path.read_text(encoding="utf-8") == _tool().dump(data)


def test_merge_ignores_whole_job_reports():
    """The java and windows-java jobs run some files whole (no --shard); in the shards those files are skipped, so
    their times there are the shards' own, whichever report comes first."""
    shard = report("windows", "3.13", {"tests/test_java_kitbot_e2e.py": 0.0, "tests/a.py": 2.0})
    whole = {**report("windows", "3.13", {"tests/test_java_kitbot_e2e.py": 39.4}), "shard": None}
    want = {"windows": {"tests/a.py": 2.0, "tests/test_java_kitbot_e2e.py": 0.1}}
    assert _tool().merge([shard, whole]) == want
    assert _tool().merge([whole, shard]) == want
