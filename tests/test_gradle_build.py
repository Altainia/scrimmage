"""fs_helpers.gradle_build: a robot project's `gradlew build` for the Java tests, tried again when GradleRIO says a
dependency couldn't be downloaded (a vendor's Maven server timing out, as dev.studica.com did on CI 2026-12-20), and
never for a real build failure."""

import subprocess

import pytest

import fs_helpers
from fs_helpers import gradle_build

DEP = "Dependency Error!\nGradleRIO detected this build failed due to missing dependencies!\n"


@pytest.fixture
def runs(monkeypatch):
    """Each gradlew run answers the next of `outcomes` (returncode, stdout); the calls are recorded."""
    calls, outcomes = [], []

    def fake_run(args, **kw):
        calls.append((args, kw))
        code, out = outcomes.pop(0)
        return subprocess.CompletedProcess(args, code, out, "")
    monkeypatch.setattr(fs_helpers.subprocess, "run", fake_run)
    monkeypatch.setattr(fs_helpers.java_tools, "find_jdk", lambda: "/jdk")
    return calls, outcomes


def test_a_download_failure_is_tried_again(runs, tmp_path):
    calls, outcomes = runs
    outcomes += [(1, DEP), (0, "BUILD SUCCESSFUL")]
    r = gradle_build(tmp_path, retry_delay=0)
    assert r.returncode == 0 and len(calls) == 2
    args, kw = calls[0]
    assert args[-1] == "build" and kw["cwd"] == tmp_path and kw["env"]["JAVA_HOME"] == "/jdk"


def test_three_tries_at_most(runs, tmp_path):
    calls, outcomes = runs
    outcomes += [(1, DEP)] * 3
    r = gradle_build(tmp_path, retry_delay=0)
    assert r.returncode == 1 and len(calls) == 3


def test_a_real_build_failure_is_not_tried_again(runs, tmp_path):
    calls, outcomes = runs
    outcomes += [(1, "Robot.java:12: error: ';' expected\nBUILD FAILED")]
    r = gradle_build(tmp_path, retry_delay=0)
    assert r.returncode == 1 and len(calls) == 1
