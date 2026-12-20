"""The shard plugin (tests/shard_plugin.py): `--shard K/N` runs one of N shares of the suite, split by file on the
recorded times in tests/durations.json, and `--shard-report PATH` writes what this shard collected, ran, failed and
reran. CI runs the suite as several such shards at once; every file must land in exactly one."""

import json
import random

import pytest

from shard_plugin import assign, file_key, load_durations

pytest_plugins = ["pytester"]


def test_file_key_of_parametrized_and_class_ids():
    assert file_key("tests/a.py::C::t[x-1]") == "tests/a.py"
    assert file_key("tests\\a.py::t") == "tests/a.py"
    assert file_key("tests/a.py") == "tests/a.py"


def test_every_file_in_exactly_one_shard():
    rng = random.Random(7)
    files = [f"tests/test_{i}.py" for i in range(50)]
    seconds = {f: rng.uniform(0.1, 300) for f in files}
    for n in range(1, 8):
        shards = assign(files, seconds, n)
        assert len(shards) == n
        flat = [f for s in shards for f in s]
        assert sorted(flat) == sorted(files) and len(flat) == len(set(flat))


def test_assignment_is_deterministic():
    rng = random.Random(3)
    files = [f"tests/test_{i}.py" for i in range(30)]
    seconds = {f: float(rng.randint(1, 20)) for f in files}   # many ties
    shuffled = files[:]
    rng.shuffle(shuffled)
    assert assign(files, seconds, 4) == assign(shuffled, seconds, 4) == assign(files, dict(seconds), 4)


def test_balances_by_seconds():
    seconds = {"a": 10, "b": 6, "c": 5, "d": 4, "e": 1}
    shards = assign(list(seconds), seconds, 2)
    # longest first, each to the lighter shard: a | b c, then d to a (10 < 11), e to b c
    assert shards == [["a", "d"], ["b", "c", "e"]]


def test_unknown_file_still_runs_once():
    seconds = {"a": 1.0, "b": 2.0, "c": 30.0}
    shards = assign(["a", "b", "c", "new"], seconds, 2)
    assert sum(s.count("new") for s in shards) == 1
    # weighted as the median (2.0), not as 0: it goes with the short files, not alone
    assert next(s for s in shards if "new" in s) != ["new"]


def test_more_shards_than_files():
    shards = assign(["a", "b"], {"a": 1.0, "b": 2.0}, 4)
    assert sorted(f for s in shards for f in s) == ["a", "b"]
    assert sum(1 for s in shards if not s) == 2


def test_load_durations_by_platform(tmp_path):
    p = tmp_path / "durations.json"
    p.write_text(json.dumps({"linux": {"tests/a.py": 1.5}, "windows": {"tests/a.py": 3.0}}), encoding="utf-8")
    assert load_durations(p, "windows") == {"tests/a.py": 3.0}
    assert load_durations(p, "darwin") == {}
    assert load_durations(tmp_path / "missing.json", "linux") == {}


def _project(pytester, n_files=4):
    for i in range(n_files):
        pytester.makepyfile(**{f"test_f{i}": f"""
            import pytest
            @pytest.mark.parametrize("x", [1, 2])
            def test_one(x):
                assert x
            class TestC:
                def test_two(self):
                    pass
        """})


def _report(pytester, *args):
    path = pytester.path / "report.json"
    result = pytester.runpytest("-p", "shard_plugin", "--shard-report", str(path), *args)
    return result, json.loads(path.read_text(encoding="utf-8"))


def test_shard_option_runs_only_its_files(pytester):
    _project(pytester)
    r1, rep1 = _report(pytester, "--shard", "1/2")
    r2, rep2 = _report(pytester, "--shard", "2/2")
    o1, o2 = r1.parseoutcomes(), r2.parseoutcomes()
    assert o1["passed"] + o2["passed"] == 4 * 3
    assert rep1["files_all"] == rep2["files_all"] == [f"test_f{i}.py" for i in range(4)]
    assert sorted(rep1["files_mine"] + rep2["files_mine"]) == rep1["files_all"]
    assert not set(rep1["files_mine"]) & set(rep2["files_mine"])
    assert rep1["shard"] == "1/2" and rep1["platform"] in ("linux", "windows") and rep1["python"].count(".") == 1
    assert set(rep1["seconds"]) == set(rep1["files_mine"])
    assert rep1["failed"] == [] and rep1["reruns"] == [] and rep1["collection_errors"] == []
    assert rep1["exitstatus"] == 0


def test_a_failure_is_in_the_report(pytester):
    pytester.makepyfile(test_bad="def test_no():\n    assert 1 == 2, 'one is not two'\n")
    result, rep = _report(pytester)
    assert result.ret == 1
    assert rep["shard"] is None
    assert rep["failed"][0]["nodeid"] == "test_bad.py::test_no" and rep["failed"][0]["when"] == "call"
    assert "one is not two" in rep["failed"][0]["message"]


def test_files_come_from_collected_paths(pytester):
    _project(pytester, 3)
    pytester.makepyfile(test_broken="def test_x(:\n    pass\n")
    reports = [_report(pytester, "--shard", f"{k}/2") for k in (1, 2)]
    for result, rep in reports:
        assert result.ret != 0
        assert rep["collection_errors"] == ["test_broken.py"]
        assert "test_broken.py" in rep["files_all"]
    assert sum(rep["files_mine"].count("test_broken.py") for _, rep in reports) == 1


@pytest.mark.parametrize("bad", ["0/2", "3/2", "x", "1/0", "2"])
def test_bad_shard_option_is_a_usage_error(pytester, bad):
    _project(pytester, 1)
    result = pytester.runpytest("-p", "shard_plugin", "--shard", bad)
    assert result.ret == pytest.ExitCode.USAGE_ERROR


def test_no_option_changes_nothing(pytester):
    _project(pytester)
    result = pytester.runpytest("-p", "shard_plugin")
    assert result.parseoutcomes()["passed"] == 4 * 3


# Reruns (apply_reruns): `browser` and `realtime` tests get two more tries on CI, and each rerun is in the report.

_RERUN_CONFTEST = """
from shard_plugin import apply_reruns

def pytest_configure(config):
    config.addinivalue_line("markers", "browser: b")
    config.addinivalue_line("markers", "realtime: r")

def pytest_collection_modifyitems(items):
    apply_reruns(items)
"""


def _flaky_project(pytester, marker: str, fails: int):
    """A test that fails its first `fails` calls, then passes."""
    pytester.makeconftest(_RERUN_CONFTEST)
    mark = f"@pytest.mark.{marker}\n" if marker else ""
    pytester.makepyfile(test_flaky=f"""
import pathlib, pytest
{mark}def test_sometimes(tmp_path_factory):
    count = pathlib.Path(__file__).with_name("count.txt")
    n = int(count.read_text()) if count.exists() else 0
    count.write_text(str(n + 1))
    assert n >= {fails}, "flaked"
""")


def test_a_flaky_browser_test_passes_on_rerun_and_is_reported(pytester, monkeypatch):
    monkeypatch.setenv("SCRIMMAGE_RERUN_FLAKY", "1")
    _flaky_project(pytester, "browser", fails=1)
    result, rep = _report(pytester)
    assert result.ret == 0
    assert [r["nodeid"] for r in rep["reruns"]] == ["test_flaky.py::test_sometimes"]
    assert "flaked" in rep["reruns"][0]["message"]
    assert rep["failed"] == []


def test_a_realtime_test_is_rerun_too(pytester, monkeypatch):
    monkeypatch.setenv("SCRIMMAGE_RERUN_FLAKY", "1")
    _flaky_project(pytester, "realtime", fails=2)
    result, rep = _report(pytester)
    assert result.ret == 0 and len(rep["reruns"]) == 2


def test_a_test_failing_every_time_still_fails(pytester, monkeypatch):
    monkeypatch.setenv("SCRIMMAGE_RERUN_FLAKY", "1")
    _flaky_project(pytester, "browser", fails=99)
    result, rep = _report(pytester)
    assert result.ret == 1
    assert len(rep["reruns"]) == 2 and len(rep["failed"]) == 1


def test_unmarked_tests_are_not_rerun(pytester, monkeypatch):
    monkeypatch.setenv("SCRIMMAGE_RERUN_FLAKY", "1")
    _flaky_project(pytester, "", fails=1)
    result, rep = _report(pytester)
    assert result.ret == 1 and rep["reruns"] == []


def test_no_reruns_without_the_env_var(pytester, monkeypatch):
    monkeypatch.delenv("SCRIMMAGE_RERUN_FLAKY", raising=False)
    _flaky_project(pytester, "browser", fails=1)
    result, rep = _report(pytester)
    assert result.ret == 1 and rep["reruns"] == []
