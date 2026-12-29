"""browser_harness.close_browser: a Browser.close that keeps waiting on Chromium's processes ends them (an orphaned
renderer too) instead of hanging the test run; one that closes in time ends nothing."""
import re
import subprocess
import sys
import time

import browser_harness

# A "browser" process that starts a "renderer" and exits at once, leaving it an orphan: its parent's id is all that
# ties it to the browser (as on Windows, where the orphan keeps its dead parent's id; on Linux it is re-parented, so
# the fake names the renderer itself, as Chromium's process list does).
SPAWN = ("import subprocess, sys; r = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'], "
         "stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); "
         "print(r.pid, flush=True)")


class FakeBrowser:
    """close() waits for the renderer to go, as Playwright waits for the pipe it holds."""

    def __init__(self, renderer: int, close_s: float | None = None):
        self.renderer, self.close_s = renderer, close_s

    def new_browser_cdp_session(self):
        browser = self

        class Session:
            def send(self, method):
                assert method == "SystemInfo.getProcessInfo"
                return {"processInfo": [{"type": "renderer", "id": browser.renderer}]}

            def detach(self):
                pass
        return Session()

    def close(self):
        start = time.monotonic()
        while self.close_s is None or time.monotonic() - start < self.close_s:
            if not _alive(self.renderer):
                return
            time.sleep(0.05)


def _alive(pid: int) -> bool:
    if sys.platform == "win32":
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
        return str(pid) in out
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().split()[2] != "Z"
    except FileNotFoundError:
        return False


def _orphan() -> int:
    out = subprocess.run([sys.executable, "-c", SPAWN], capture_output=True, text=True, timeout=30).stdout
    return int(out.split()[0])


def test_a_close_still_waiting_after_the_grace_ends_the_processes_it_waits_on(capfd):
    renderer = _orphan()
    start = time.monotonic()
    browser_harness.close_browser(FakeBrowser(renderer), grace=1.0)
    # the orphan would live 600 s: a close back well before that was let go by its end, not by waiting it out (on a
    # Windows runner listing the processes through PowerShell alone can take 20 s)
    assert time.monotonic() - start < 300
    assert not _alive(renderer)
    # the renderer, and any process it started: on Windows a venv's python.exe is a launcher that starts the real one
    err = capfd.readouterr().err
    said = re.search(r"ending Chromium's processes left running: \[([\d, ]+)\]", err)
    assert said and renderer in {int(s) for s in said.group(1).split(", ")}, err


def test_a_close_that_finishes_in_time_ends_nothing():
    renderer = _orphan()
    try:
        browser_harness.close_browser(FakeBrowser(renderer, close_s=0.1), grace=1.0)
        time.sleep(1.5)
        assert _alive(renderer)
    finally:
        browser_harness._kill({renderer})


def test_the_processes_children_are_ended_with_it():
    """Chromium's crash handler is a child of the browser process Chromium's list doesn't name."""
    parent = subprocess.Popen([sys.executable, "-c", SPAWN + "; import time; time.sleep(600)"], stdout=subprocess.PIPE,
                              text=True)
    child = int(parent.stdout.readline())
    try:
        assert child in browser_harness._with_descendants([parent.pid])
    finally:
        browser_harness._kill({child, parent.pid})
        parent.wait(10)


def test_an_older_orphan_whose_parents_id_was_reused_is_left_alone():
    """On Windows an orphan keeps its dead parent's id, and ids are reused: a program's orphan that started before a
    Chromium process took that id isn't Chromium's child (start times as in browser_harness._parents)."""
    table = {100: (1, 5000),    # a Chromium process, started at 5000
             200: (100, 6000),  # its child, started after it
             300: (200, 7000),  # and that one's child
             400: (100, 4000)}  # another program's orphan, whose parent (gone) had id 100 before Chromium did
    assert browser_harness._with_descendants([100], table) == {100, 200, 300}


def test_a_named_process_already_gone_still_takes_its_children():
    """A renderer Chromium named that has already exited has no start time: whatever names it as parent goes."""
    assert browser_harness._with_descendants([100], {200: (100, 6000)}) == {100, 200}
