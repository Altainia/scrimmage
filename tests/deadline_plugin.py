"""A deadline for each run of a browser test (its setup, call and teardown; each rerun counts afresh): past it, the
test run stops with the test's name and every thread's stack, instead of hanging until the CI job's timeout.

Playwright's waits time out on their own, but some of its calls never do (BrowserContext.close, Page.evaluate,
Browser.new_context). A hang in one held a Windows shard for 45 minutes, and the log showed only the test's name
(test_bench_browser.py's Recent switch test). Another thread can't cancel a hung call, so the run ends (exit status
1). The stacks show which call it was, and a list of the browser, driver and taskkill processes still alive (with
their parents) shows what that call was waiting on. The slowest browser test takes about 30 s on a Windows runner.

Browser.close in the browser fixture's teardown once hung this way on Windows (job 161189786193). Playwright's
Browser.close gives Chromium 30 s to close, then force-kills it (a synchronous `taskkill /T /F` on Windows) and waits,
with no time limit, for the browser process's "close" event, which needs the process gone and every one of its pipes
closed. The stack can't tell a hung taskkill from a child process still holding a pipe; the process list can. In
job 161961065002 it showed Chromium's main process gone and one renderer still running, an orphan no tree kill
reaches: the fixture now closes through browser_harness.close_browser, which ends such leftovers itself.
The run ends with os._exit, so no fixture teardown and no atexit runs: what a test started and would have stopped
there, such as an edit server, is stopped by the function it gave at_deadline (it outlived the run otherwise, serving a
deleted temp folder). $SCRIMMAGE_BROWSER_DEADLINE (seconds) overrides the default. conftest.py loads this plugin.
"""
from __future__ import annotations

import faulthandler
import os
import re
import subprocess
import sys
import threading
import time
import traceback

import pytest

DEADLINE_S = 300.0
KINDS = ("browser",)
_DONE = pytest.StashKey[threading.Event]()
_AT_DEADLINE: list = []


def at_deadline(fn) -> None:
    """Have `fn()` run when a browser test's deadline ends the run, just before it ends."""
    _AT_DEADLINE.append(fn)


def deadline() -> float:
    return float(os.environ.get("SCRIMMAGE_BROWSER_DEADLINE") or DEADLINE_S)


def _watch(item, done: threading.Event, limit: float) -> None:
    if done.wait(limit):
        return
    capman = item.config.pluginmanager.getplugin("capturemanager")
    if capman is not None:   # the real stderr, not the test's captured output (lost when the process exits)
        try:
            capman.suspend_global_capture(in_=True)
        except Exception:  # noqa: BLE001 - say it anyway, wherever stderr goes
            pass
    err = sys.stderr
    err.write(f"\n\n{item.nodeid}: still running {limit:.0f} s after it started (the browser tests' deadline, "
              f"tests/deadline_plugin.py). Stopping the test run. Every thread's stack follows, then each paused "
              f"greenlet's: Playwright's sync API runs the test in one, so its stack names the call that never "
              f"returned.\n")
    err.flush()
    faulthandler.dump_traceback(file=err, all_threads=True)
    _dump_greenlets(err)
    err.flush()
    _dump_processes(err)
    err.flush()
    for fn in _AT_DEADLINE:
        try:
            fn()
        except Exception as e:  # noqa: BLE001 - the run ends anyway
            err.write(f"\n(at the deadline, {fn!r} failed: {e})\n")
    err.flush()
    os._exit(1)


def _dump_greenlets(err) -> None:
    """The stack of each paused greenlet (faulthandler shows only the one each thread is running)."""
    try:
        import gc

        import greenlet
    except ImportError:
        return
    for g in gc.get_objects():
        if isinstance(g, greenlet.greenlet) and g.gr_frame is not None:
            err.write("\nPaused greenlet (most recent call last):\n" + "".join(traceback.format_stack(g.gr_frame)))


PROCESS_NAMES = "chrome|headless|node|taskkill|playwright"
PROCESS_LIST = {
    "win32": ["powershell", "-NoProfile", "-Command",
              f"Get-CimInstance Win32_Process | Where-Object {{ $_.Name -match '{PROCESS_NAMES}' }} | "
              "Format-Table ProcessId,ParentProcessId,CreationDate,Name,CommandLine -AutoSize -Wrap | "
              "Out-String -Width 400"],
}


def _dump_processes(err) -> None:
    """The browser, Playwright driver and taskkill processes still running, with their parents' ids."""
    cmd = PROCESS_LIST.get(sys.platform, ["ps", "-eo", "pid,ppid,etime,args"])
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout
    except Exception as e:  # noqa: BLE001 - the stacks above are already out
        err.write(f"\n(couldn't list the processes: {e})\n")
        return
    if sys.platform != "win32":
        lines = out.splitlines()
        out = "\n".join(lines[:1] + [l for l in lines[1:] if re.search(PROCESS_NAMES, l)]) + "\n"
    err.write(f"\nBrowser, driver and taskkill processes still running (parent id = ParentProcessId / PPID):\n{out}")


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_setup(item):
    if any(kind in item.keywords for kind in KINDS):
        done = item.stash[_DONE] = threading.Event()
        threading.Thread(target=_watch, args=(item, done, deadline()), daemon=True, name="browser-test-deadline").start()
    return (yield)


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_teardown(item, nextitem):
    try:
        return (yield)
    finally:
        done = item.stash.get(_DONE, None)
        if done is not None:
            done.set()
