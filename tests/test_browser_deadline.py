"""The browser tests' deadline (tests/deadline_plugin.py): a browser test still running past it stops the run with
its name and every thread's stack, so a hang fails fast instead of holding a CI shard until the job's timeout."""
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent

STUCK = '''import threading
import time

import pytest


def test_slow_but_not_a_browser_test():
    time.sleep(1.5)        # past the deadline: only browser tests have one


@pytest.mark.browser
def test_stuck():
    threading.Event().wait()   # never returns, as a hung BrowserContext.close


def test_after():
    pass
'''


def test_a_browser_test_past_its_deadline_stops_the_run_naming_it(tmp_path):
    (tmp_path / "pytest.ini").write_text("[pytest]\nmarkers =\n    browser: a browser test\n")
    (tmp_path / "test_stuck.py").write_text(STUCK)
    env = {**os.environ, "SCRIMMAGE_BROWSER_DEADLINE": "1", "PYTHONPATH": str(HERE)}
    t0 = time.monotonic()
    r = subprocess.run([sys.executable, "-m", "pytest", "-p", "deadline_plugin", "-p", "no:cacheprovider", "-v",
                        "test_stuck.py"], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120)
    out = r.stdout + r.stderr
    assert r.returncode != 0, out
    assert time.monotonic() - t0 < 60, out
    assert "test_slow_but_not_a_browser_test PASSED" in out, out
    assert "test_stuck.py::test_stuck: still running 1 s after it started" in out, out
    line = STUCK.splitlines().index("    threading.Event().wait()   # never returns, as a hung BrowserContext.close") + 1
    assert f'test_stuck.py", line {line} in test_stuck' in out, out   # its stack names the call that never returned
    assert "Browser, driver and taskkill processes still running" in out, out   # what the hung call waited on
    assert "test_after" not in out, out                              # the run stopped there


SERVER_THEN_STUCK = '''import threading
from pathlib import Path

import pytest

from test_assembler_browser import Server


@pytest.mark.browser
def test_stuck_with_a_server(tmp_path):
    srv = Server(tmp_path, cwd=tmp_path)
    Path({pid_file!r}).write_text(str(srv.proc.pid))
    threading.Event().wait()   # never returns: the deadline ends the run with no teardown and no atexit
'''


def _alive(pid: int) -> bool:
    if sys.platform == "win32":   # there os.kill(pid, 0) ends the process, or raises once it has ended
        from fs_helpers import pid_alive   # its POSIX side asks after a process group; the server leads none
        return pid_alive(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_the_deadline_stops_the_edit_servers_the_tests_started(tmp_path):
    """Past the deadline the run ends at once (os._exit), with no fixture teardown and no atexit, so the edit servers
    a test started were left running, serving a deleted temp folder: the deadline stops them first."""
    (tmp_path / "pytest.ini").write_text("[pytest]\nmarkers =\n    browser: a browser test\n")
    pid_file = tmp_path / "server.pid"
    (tmp_path / "test_server_stuck.py").write_text(SERVER_THEN_STUCK.format(pid_file=str(pid_file)))
    repo = HERE.parent
    env = {**os.environ, "SCRIMMAGE_BROWSER_DEADLINE": "20", "PYTHONPATH": os.pathsep.join([str(repo), str(HERE)]),
           "SCRIMMAGE_RECENT": str(tmp_path / "recent.json"), "SCRIMMAGE_FOLDERS": str(tmp_path / "folders.json")}
    r = subprocess.run([sys.executable, "-m", "pytest", "-p", "deadline_plugin", "-p", "no:cacheprovider", "-v",
                        "test_server_stuck.py"], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=180)
    out = r.stdout + r.stderr
    assert "still running 20 s after it started" in out, out
    pid = int(pid_file.read_text())
    deadline = time.monotonic() + 5
    while _alive(pid) and time.monotonic() < deadline:
        time.sleep(0.1)
    if _alive(pid):
        os.kill(pid, 9)
        raise AssertionError(f"the edit server (pid {pid}) outlived the run:\n{out}")
