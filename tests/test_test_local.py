"""tools/test_local.py: the commands it runs (its parallel run itself is checked by running it)."""

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import test_local  # noqa: E402


def _opt(cmd, name):
    """The value after the last `name` (the first -m is python's own: `python -m pytest`)."""
    return cmd[len(cmd) - 1 - cmd[::-1].index(name) + 1]


def test_every_shard_and_the_apart_and_realtime_runs_have_their_own_report_and_temp_folder(tmp_path):
    runs = test_local.commands(3, tmp_path, ["-x"])
    assert [n for n, _ in runs] == ["shard-1-of-3", "shard-2-of-3", "shard-3-of-3", "apart", "realtime"]
    for name, cmd in runs:
        assert _opt(cmd, "--shard-report") == str(tmp_path / f"{name}.json")
        assert _opt(cmd, "--basetemp") == str(tmp_path / "tmp" / name)
        assert cmd[-1] == "-x"   # the extra pytest arguments go to every run
    assert len({_opt(c, "--basetemp") for _, c in runs}) == 5


def test_java_and_freecad_tests_run_apart_realtime_ones_on_their_own_and_the_shards_split_the_rest(tmp_path,
                                                                                                    monkeypatch):
    monkeypatch.setattr(test_local, "isolate_prefix", lambda: ["unshare"])   # (it reads os.getuid: POSIX only)
    runs = dict(test_local.commands(2, tmp_path, [], isolate=True))
    assert _opt(runs["apart"], "-m") == "java or freecad" and "--shard" not in runs["apart"]
    assert _opt(runs["realtime"], "-m") == "realtime and not (java or freecad)" and "--shard" not in runs["realtime"]
    for k in (1, 2):
        cmd = runs[f"shard-{k}-of-2"]
        assert _opt(cmd, "-m") == "not (java or realtime or freecad)" and _opt(cmd, "--shard") == f"{k}/2"


def test_on_a_shared_network_tests_whose_robot_serves_every_address_run_last_alone(tmp_path):
    """Issue 161: a robot program without the lockstep extension or the Java agent serves NetworkTables on every
    address, so it would answer on every other run's 127.0.0.k:5810."""
    runs = dict(test_local.commands(2, tmp_path, []))
    assert _opt(runs["realtime"], "-m") == "(realtime and not (java or freecad)) or nt_any_address"
    assert _opt(runs["apart"], "-m") == "(java or freecad) and not nt_any_address"
    assert _opt(runs["shard-1-of-2"], "-m") == "not (java or realtime or freecad or nt_any_address)"


@pytest.mark.parametrize("isolate", [True, False])
def test_every_mix_of_markers_runs_in_exactly_one_process(tmp_path, monkeypatch, isolate):
    monkeypatch.setattr(test_local, "isolate_prefix", lambda: ["unshare"])
    from itertools import combinations

    from _pytest.mark.expression import Expression
    names = ["java", "freecad", "realtime", "nt_any_address", "browser"]
    runs = test_local.commands(2, tmp_path, [], isolate=isolate)
    exprs = {name: Expression.compile(_opt(cmd, "-m")) for name, cmd in runs if name != "shard-2-of-2"}
    for k in range(len(names) + 1):
        for marks in combinations(names, k):
            def has(name, **kw):
                return name in marks
            chosen = [name for name, e in exprs.items() if e.evaluate(has)]
            assert len(chosen) == 1, (marks, chosen)
            if "nt_any_address" in marks and not isolate:
                assert chosen == ["realtime"], marks


def test_each_runs_temp_folder_can_be_made_and_a_missing_shard_fails_the_run(tmp_path, monkeypatch):
    """main starts every run with the folder its --basetemp goes in already there (pytest makes the basetemp, not its
    parent), and a shard that wrote no report makes the summary fail."""
    seen = []

    class Done:
        returncode = 0

        def __init__(self, cmd, **kw):
            seen.append(Path(_opt(cmd, "--basetemp")).parent.is_dir())

        def poll(self):
            return 0
    monkeypatch.setattr(test_local.subprocess, "Popen", Done)
    monkeypatch.setattr(test_local.time, "sleep", lambda s: None)
    assert test_local.main(["-n", "2", "--out", str(tmp_path), "--no-isolate"]) == 1   # no shard wrote a report
    assert seen == [True, True, True, True]


def test_the_realtime_tests_start_only_once_every_other_run_has_finished(tmp_path, monkeypatch):
    """The realtime tests time the wall clock: with the shards still busy they would run slow and fail."""
    procs, running_at_start = [], {}

    class Slow:
        returncode = 0

        def __init__(self, cmd, **kw):
            self.name = Path(_opt(cmd, "--shard-report")).stem
            self.polls = 0
            running_at_start[self.name] = [p.name for p in procs if p.polls < 3]
            procs.append(self)

        def poll(self):
            self.polls += 1
            return 0 if self.polls >= 3 else None
    monkeypatch.setattr(test_local.subprocess, "Popen", Slow)
    monkeypatch.setattr(test_local.time, "sleep", lambda s: None)
    test_local.main(["-n", "2", "--out", str(tmp_path), "--no-isolate"])
    assert [p.name for p in procs][-1] == "realtime"
    assert running_at_start["realtime"] == []
    assert running_at_start["apart"] == ["shard-1-of-2", "shard-2-of-2"]   # the rest start together


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="network namespaces are Linux's")
def test_with_isolation_each_shard_but_not_the_apart_or_realtime_run_gets_its_own_network(tmp_path):
    runs = dict(test_local.commands(2, tmp_path, [], isolate=True))
    for k in (1, 2):
        assert runs[f"shard-{k}-of-2"][:len(test_local.isolate_prefix())] == test_local.isolate_prefix()
    assert runs["apart"][0] == sys.executable and runs["realtime"][0] == sys.executable


@pytest.mark.skipif(not test_local.can_isolate(), reason="no unprivileged network namespace here")
def test_an_isolated_command_runs_as_this_user_with_its_own_loopback_and_finds_localhost():
    import socket
    import subprocess
    taken = socket.socket()
    taken.bind(("127.0.0.1", 0))
    taken.listen()
    port = taken.getsockname()[1]   # in use out here: free in the namespace
    code = (f"import os, socket; s = socket.socket(); s.bind(('127.0.0.1', {port})); s.listen(); "
            "assert socket.getaddrinfo('localhost', 1, flags=socket.AI_ADDRCONFIG); print(os.getuid())")
    r = subprocess.run(test_local.isolate_prefix() + [sys.executable, "-c", code], capture_output=True, text=True,
                       timeout=30)
    taken.close()
    assert r.returncode == 0, r.stderr
    assert int(r.stdout) == os.getuid()


def test_on_a_shared_network_each_shard_and_the_apart_run_get_a_loopback_address_of_their_own(tmp_path):
    """Robot programs serve NetworkTables on $SCRIMMAGE_NT_HOST (scrimmage.nt_reader), so shards running at once on
    one network don't take each other's port 5810. The realtime run is alone; isolated shards have their own network."""
    names = [n for n, _ in test_local.commands(3, tmp_path, [])]
    hosts = test_local.nt_hosts(names, isolate=False)
    assert set(hosts) == {"shard-1-of-3", "shard-2-of-3", "shard-3-of-3", "apart"}
    assert len(set(hosts.values())) == 4 and all(h.startswith("127.0.0.") and h != "127.0.0.1" for h in hosts.values())
    assert test_local.nt_hosts(names, isolate=True) == {}
    assert test_local.NT_HOST_ENV == "SCRIMMAGE_NT_HOST"


def test_main_gives_each_run_its_address_in_its_environment(tmp_path, monkeypatch):
    seen = {}

    class Done:
        returncode = 0

        def __init__(self, cmd, env=None, **kw):
            name = Path(_opt(cmd, "--shard-report")).stem
            seen[name] = env.get(test_local.NT_HOST_ENV)
            groups[name] = env.get(test_local.GROUP_ENV)

        def poll(self):
            return 0
    groups = {}
    monkeypatch.delenv(test_local.NT_HOST_ENV, raising=False)
    monkeypatch.setattr(test_local.subprocess, "Popen", Done)
    monkeypatch.setattr(test_local.time, "sleep", lambda s: None)
    test_local.main(["-n", "2", "--out", str(tmp_path), "--no-isolate"])
    assert seen["realtime"] is None
    assert len({seen[n] for n in ("shard-1-of-2", "shard-2-of-2", "apart")} - {None}) == 3
    # each run a gate of its own (scrimmage.simslots): one running alone waits only for its own run's simulations
    assert groups == {name: name for name in seen}
    from scrimmage import simslots
    assert test_local.GROUP_ENV == simslots.GROUP_ENV


def _fake_run(tmp_path, monkeypatch, ok):
    """main over fake runs, each leaving a file in its temp folder and a report, with the summary's verdict ok."""
    class Done:
        returncode = 0

        def __init__(self, cmd, **kw):
            base = Path(_opt(cmd, "--basetemp"))
            base.mkdir(parents=True)
            (base / "left.txt").write_text("x")
            Path(_opt(cmd, "--shard-report")).write_text("{}")

        def poll(self):
            return 0
    monkeypatch.setattr(test_local.subprocess, "Popen", Done)
    monkeypatch.setattr(test_local.time, "sleep", lambda s: None)
    monkeypatch.setattr(test_local.ci_summary, "summarize", lambda *a: (ok, "verdict"))
    return test_local.main(["-n", "2", "--out", str(tmp_path), "--no-isolate"])


def test_a_passing_run_deletes_its_temp_folders_and_keeps_the_logs_and_reports(tmp_path, monkeypatch):
    """The shards' temp folders (Java builds, test robots) come to hundreds of MB a run; nothing in them is needed
    once every test has passed."""
    assert _fake_run(tmp_path, monkeypatch, ok=True) == 0
    assert not (tmp_path / "tmp").exists()
    assert {p.name for p in tmp_path.glob("*.json")} == {"shard-1-of-2.json", "shard-2-of-2.json", "apart.json",
                                                         "realtime.json"}
    assert len(list(tmp_path.glob("*.log"))) == 4


def test_a_failing_run_keeps_its_temp_folders_to_look_at(tmp_path, monkeypatch):
    assert _fake_run(tmp_path, monkeypatch, ok=False) == 1
    assert len(list((tmp_path / "tmp").glob("*/left.txt"))) == 4
