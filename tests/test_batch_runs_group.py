"""Run all in this folder's run processes (assembler/batch_runs.py, issue 393): when a run doesn't end within
STOP_GRACE of its stdin closing, what it started must go with it, also where nothing else takes it (macOS: no
parent-death signal). Each run process leads a process group of its own, and the kill takes that group and the
robot programs' own groups, which the run process lists (robot_process.GROUPS_DIR_ENV)."""
import os
import signal
import sys
import textwrap
import time
import uuid
from pathlib import Path

import pytest

from fs_helpers import marked_pids
from scrimmage.assembler import batch_runs
from scrimmage.assembler.simlock import SimLock

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="process groups: POSIX (Windows: taskkill /T)")


@pytest.fixture
def marker():
    mark = f"scrimmage-i393-{uuid.uuid4().hex}"
    yield mark
    for pid in marked_pids(mark):    # a failing test leaves nothing behind
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


def _batch(monkeypatch, tmp_path: Path, script: str, marker: str) -> batch_runs.BatchRuns:
    """A BatchRuns whose one run process is `script` (ignores its stdin), given `marker` as its argument."""
    run = tmp_path / "stubborn_run.py"
    run.write_text(textwrap.dedent(script))
    monkeypatch.setattr(batch_runs, "STOP_GRACE", 0.5)
    monkeypatch.setattr(batch_runs.scenario_batch, "runs_alone", lambda path, sim_mode: False)
    monkeypatch.setattr(batch_runs, "_command", lambda *a: [sys.executable, str(run), marker])
    return batch_runs.BatchRuns(lambda: None, tmp_path / "runs", SimLock())


def _wait_for(marker: str, n: int, timeout: float = 30.0) -> list[int]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if len(pids := marked_pids(marker)) >= n:
            return pids
        time.sleep(0.05)
    raise AssertionError(f"expected {n} processes marked {marker}, found {marked_pids(marker)}")


def _gone(marker: str, timeout: float = 10.0) -> list[int]:
    deadline = time.monotonic() + timeout
    while (pids := marked_pids(marker)) and time.monotonic() < deadline:
        time.sleep(0.05)
    return pids


def _stop(b: batch_runs.BatchRuns) -> dict:
    b.stop()
    assert b.join(20), "the batch didn't end after Stop"
    return b.state()


def test_a_run_that_ignores_stop_is_killed_with_what_it_started(monkeypatch, tmp_path, marker):
    # the run process and a helper it started (no parent-death signal): both carry the marker
    b = _batch(monkeypatch, tmp_path, """
        import subprocess, sys, time
        subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)", sys.argv[1]])
        while True:
            time.sleep(1)
        """, marker)
    (tmp_path / "a.toml").write_text("")
    b.start(tmp_path, [tmp_path / "a.toml"], ".")
    _wait_for(marker, 2)
    state = _stop(b)
    assert [i["state"] for i in state["items"]] == ["stopped"]
    assert _gone(marker) == []


def test_a_robot_program_in_its_own_session_goes_too(monkeypatch, tmp_path, marker):
    # the run process starts a robot program as a session does (RobotProcess: a session of its own), with no
    # parent-death signal, as on macOS; the run never ends, so it is killed once STOP_GRACE runs out
    b = _batch(monkeypatch, tmp_path, """
        import asyncio, sys
        from scrimmage import robot_process
        robot_process._libc = None     # as on macOS: no PR_SET_PDEATHSIG

        async def main():
            rp = robot_process.RobotProcess([sys.executable, "-c", "import time; time.sleep(600)", sys.argv[1]],
                                            cwd=".")
            await rp.start(1)
            while True:
                await asyncio.sleep(1)
        asyncio.run(main())
        """, marker)
    (tmp_path / "a.toml").write_text("")
    b.start(tmp_path, [tmp_path / "a.toml"], ".")
    pids = _wait_for(marker, 2)
    assert len({os.getpgid(p) for p in pids}) == 2    # the robot program leads a group of its own
    _stop(b)
    assert _gone(marker) == []


def test_kill_takes_the_groups_too(monkeypatch, tmp_path, marker):
    # BatchRuns.kill (the editor closing, when its runs didn't end in time) goes the same way
    b = _batch(monkeypatch, tmp_path, """
        import subprocess, sys, time
        subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)", sys.argv[1]])
        while True:
            time.sleep(1)
        """, marker)
    monkeypatch.setattr(batch_runs, "STOP_GRACE", 600)
    (tmp_path / "a.toml").write_text("")
    b.start(tmp_path, [tmp_path / "a.toml"], ".")
    _wait_for(marker, 2)
    b.stop()
    assert not b.join(1)
    b.kill()
    assert b.join(20)
    assert _gone(marker) == []


def test_a_robot_program_stopped_by_its_run_is_struck_off(tmp_path):
    # the list holds only the groups still going: one the run stopped (and reaped) is taken off it, so a kill never
    # signals a group number that may since be someone else's
    import asyncio
    from scrimmage import robot_process

    groups = tmp_path / "groups"
    groups.mkdir()

    async def go():
        rp = robot_process.RobotProcess([sys.executable, "-c", "import time; time.sleep(600)"], cwd=".")
        await rp.start(1)
        listed = sorted(p.name for p in groups.iterdir())
        await rp.stop()
        return rp, listed
    old = os.environ.get(robot_process.GROUPS_DIR_ENV)
    os.environ[robot_process.GROUPS_DIR_ENV] = str(groups)
    try:
        rp, listed = asyncio.run(go())
    finally:
        if old is None:
            os.environ.pop(robot_process.GROUPS_DIR_ENV, None)
        else:
            os.environ[robot_process.GROUPS_DIR_ENV] = old
    assert len(listed) == 1 and listed[0].isdigit()
    assert list(groups.iterdir()) == []
