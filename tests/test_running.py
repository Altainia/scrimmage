"""A second `scrimmage edit` on a part already open hands over to the Scrimmage running it (running.py): the
registry of running servers, the hand-over, and what the live server does with it."""

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from scrimmage.assembler import running, server
from scrimmage.assembler.part_files import import_for_source, part_path, parts_dir_for
from scrimmage.assembler.server import App
from inventor_helpers import RECORDED
from test_cad_inventor_source import _send_arm2

DATA = Path(__file__).resolve().parent / "data" / "cad"


@pytest.fixture(autouse=True)
def _own(tmp_path, monkeypatch):
    monkeypatch.delenv("SCRIMMAGE_CAD", raising=False)
    monkeypatch.delenv("SCRIMMAGE_CODE", raising=False)
    monkeypatch.setenv("SCRIMMAGE_FOLDERS", str(tmp_path / "folders.json"))
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("SCRIMMAGE_RECENT", str(tmp_path / "recent.json"))
    monkeypatch.setenv("SCRIMMAGE_RUNNING", str(tmp_path / "running"))
    monkeypatch.chdir(tmp_path)


def _copy(name: str, tmp_path: Path) -> Path:
    dest = tmp_path / "cad" / f"{name}.scrimmage-inventor"
    shutil.copytree(RECORDED / f"{name}.scrimmage-inventor", dest)
    return dest


def _wait(pred, timeout=20.0):
    end = time.monotonic() + timeout
    while not pred():
        assert time.monotonic() < end
        time.sleep(0.05)


def _dead_pid() -> int:
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


@pytest.fixture
def apps():
    started = []

    def make(path, **kw):
        app = App(path, open_browser=False, **kw)
        started.append(app)
        app.start()
        return app
    yield make
    for a in started:
        a.stop()


def _edit(target: Path, *extra: str, timeout=60) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "scrimmage", "edit", str(target), *extra],
                          capture_output=True, text=True, timeout=timeout, cwd=target.parent)


# ---------------------------------------------------------------- the registry

def test_register_find_unregister(tmp_path):
    imp = tmp_path / "parts" / "arm.import.toml"
    running.register(imp, 4321, "tok")
    rec = running.find(imp, include_self=True)
    assert rec == {"pid": os.getpid(), "port": 4321, "path": str(imp.resolve()), "token": "tok"}
    assert running.find(tmp_path / "parts" / "other.import.toml", include_self=True) is None
    assert running.find(imp) is None                  # a process never hands over to itself
    # the record is in the per-user folder, never beside the import file
    assert len(list((tmp_path / "running").iterdir())) == 1 and not (tmp_path / "parts").exists()
    running.register(None, 4321, "tok")                 # nothing open: no record
    assert running.find(imp, include_self=True) is None
    running.register(imp, 4321, "tok")
    running.unregister(4321)
    assert not list((tmp_path / "running").iterdir())


def test_a_stale_record_is_ignored_and_removed(tmp_path):
    imp = tmp_path / "parts" / "arm.import.toml"
    folder = tmp_path / "running"
    folder.mkdir()
    pid = _dead_pid()
    (folder / f"{pid}.json").write_text(json.dumps({"pid": pid, "port": 1, "path": str(imp.resolve()),
                                                    "token": "x"}), encoding="utf-8")
    (folder / "junk.json").write_text("not json", encoding="utf-8")
    assert running.find(imp) is None
    assert not (folder / f"{pid}.json").exists()
    assert not (folder / "junk.json").exists()


def test_a_record_whose_server_refuses_is_removed(tmp_path):
    """A live pid (this one, as if reused) but nothing listening on the port: the hand-over fails and the record
    goes."""
    imp = tmp_path / "parts" / "arm.import.toml"
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()                                           # a port nobody listens on
    running.register(imp, port, "tok")
    rec = running.find(imp, include_self=True)
    assert running.hand_over(rec, open_browser=False, inventor=True) == ("gone", None)
    assert running.find(imp, include_self=True) is None


def test_part_path_matches_what_edit_opens(tmp_path):
    folder = _copy("arm", tmp_path)
    expect = import_for_source(folder, parts_dir_for(folder)).resolve()
    assert part_path(folder) == expect
    step = tmp_path / "climber.step"
    shutil.copy(DATA / "climber.step", step)
    assert part_path(step) == (tmp_path / "parts" / "climber.import.toml").resolve()
    assert part_path(step, tmp_path / "robot" / "parts") == (tmp_path / "robot" / "parts" / "climber.import.toml").resolve()
    robot = tmp_path / "robot.toml"
    robot.write_text("[robot]\n", encoding="utf-8")
    assert part_path(robot) is None
    assert part_path(tmp_path / "missing.step") is None


# ---------------------------------------------------------------- the live server

def test_the_server_registers_its_part(tmp_path, apps):
    folder = _copy("arm", tmp_path)
    app = apps(folder)
    rec = running.find(part_path(folder), include_self=True)
    assert rec is not None and rec["port"] == app.port and rec["token"] == app.token
    app.stop()
    assert running.find(part_path(folder), include_self=True) is None


def test_hand_over_with_no_page_opens_the_browser_once(tmp_path, apps, monkeypatch):
    folder = _copy("arm", tmp_path)
    opened = []
    monkeypatch.setattr(server.webbrowser, "open", lambda url: opened.append(url))
    monkeypatch.setattr(server, "PAGE_WAIT", 0.5)
    app = apps(folder)
    rec = running.find(part_path(folder), include_self=True)
    assert running.hand_over(rec, open_browser=True, inventor=True) == ("sent", None)
    _wait(lambda: opened)
    time.sleep(1.0)
    assert opened == [f"http://127.0.0.1:{app.port}/#token={app.token}"]
    # --no-browser: nothing opened
    opened.clear()
    assert running.hand_over(rec, open_browser=False, inventor=True) == ("sent", None)
    _wait(lambda: app.part.sent["count"] == 2)
    time.sleep(1.0)
    assert opened == []


def test_hand_over_with_a_page_open_opens_no_browser(tmp_path, apps, monkeypatch):
    folder = _copy("arm", tmp_path)
    opened = []
    monkeypatch.setattr(server.webbrowser, "open", lambda url: opened.append(url))
    monkeypatch.setattr(server, "PAGE_WAIT", 2.0)
    app = apps(folder)
    stop = threading.Event()
    seen = []

    def page():          # the Part tab's long poll
        since = None
        while not stop.is_set():
            st = app.part.wait_state(since)
            since = st["version"]
            seen.append(st["sent"])
    t = threading.Thread(target=page, daemon=True)
    t.start()
    try:
        _send_arm2(folder)
        rec = running.find(part_path(folder), include_self=True)
        assert running.hand_over(rec, open_browser=True, inventor=True) == ("sent", None)
        _wait(lambda: app.part.sent["count"] == 1)
        _wait(lambda: any(s["count"] == 1 for s in seen))
        time.sleep(2.5)
        assert opened == []
        assert seen[-1] == {"count": 1, "inventor": True}
        with app.part._lock:
            assert "Arm:2" in app.part.imp.pieces       # re-imported before the page is told
    finally:
        stop.set()
        with app.part._cond:
            app.part._bump()


def test_hand_over_to_a_server_now_on_another_file(tmp_path, apps):
    """A record that names a part the server no longer has open (the student opened another): refused, so the new
    `edit` starts its own."""
    folder = _copy("arm", tmp_path)
    app = apps(folder)
    rec = dict(running.find(part_path(folder), include_self=True))
    rec["path"] = str(tmp_path / "parts" / "other.import.toml")
    assert running.hand_over(rec, open_browser=False, inventor=True) == ("gone", None)
    assert running.find(part_path(folder), include_self=True) is not None    # the live server's record stays


# ---------------------------------------------------------------- `scrimmage edit` handing over

def test_second_edit_hands_over_and_exits(tmp_path, apps, monkeypatch):
    folder = _copy("arm", tmp_path)
    opened = []
    monkeypatch.setattr(server.webbrowser, "open", lambda url: opened.append(url))
    app = apps(folder)
    v0 = app.part.state()["version"]
    _send_arm2(folder)
    t0 = time.monotonic()
    r = _edit(folder, "--no-browser")
    assert r.returncode == 0, r.stdout + r.stderr
    assert time.monotonic() - t0 >= 1.5                     # a pause, so the console line can be read
    assert "Sent to the Scrimmage already open for arm." in r.stdout, r.stdout
    assert f"http://127.0.0.1:{app.port}/#token={app.token}" in r.stdout     # --no-browser: the URL to open
    _wait(lambda: app.part.sent["count"] == 1)
    with app.part._lock:
        assert "Arm:2" in app.part.imp.pieces and app.part.version > v0
    assert opened == []


def test_a_different_import_file_gets_its_own_server(tmp_path, apps):
    arm = _copy("arm", tmp_path)
    fly = _copy("flywheel", tmp_path)
    app = apps(arm)
    p = subprocess.Popen([sys.executable, "-m", "scrimmage", "edit", str(fly), "--no-browser"],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=tmp_path)
    try:
        line = p.stdout.readline()
        while line and not line.startswith("http"):
            line = p.stdout.readline()
        assert line.startswith("http://127.0.0.1:") and f":{app.port}/" not in line, line
        _wait(lambda: running.find(part_path(fly)) is not None)
        assert f":{running.find(part_path(fly))['port']}/" in line       # (pid: the venv's launcher has its own)
        assert app.part.sent["count"] == 0
    finally:
        p.terminate()
        p.wait(10)


# ---------------------------------------------------------------- fix round 1: a live server that doesn't answer

class _Answer500:
    """An HTTP server on 127.0.0.1 that answers every request 500 (a live Scrimmage with a bug)."""

    def __init__(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                self.send_response(500)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *a):
                pass
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def _record(folder: Path, imp: Path, port: int) -> None:
    """A record of a live process (this test's own, as another process sees it) serving `imp` on `port`."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{os.getpid()}-{port}.json").write_text(
        json.dumps({"pid": os.getpid(), "port": port, "path": str(imp.resolve()), "token": "t"}), encoding="utf-8")


def test_a_server_that_answers_500_keeps_its_record(tmp_path):
    imp = tmp_path / "parts" / "arm.import.toml"
    srv = _Answer500()
    try:
        _record(tmp_path / "running", imp, srv.port)
        rec = running.find(imp, include_self=True)
        outcome, _ = running.hand_over(rec, open_browser=False, inventor=True)
        assert outcome == "silent"
        assert running.find(imp, include_self=True) is not None
    finally:
        srv.close()


def test_a_server_that_times_out_keeps_its_record(tmp_path, monkeypatch):
    """Accepted but never answered (say App._lock held a long while): not stale."""
    import socket
    imp = tmp_path / "parts" / "arm.import.toml"
    monkeypatch.setattr(running, "ANSWER_TIMEOUT", 0.5)
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(4)                                 # the connection is accepted (backlog); nothing ever answers
    try:
        _record(tmp_path / "running", imp, s.getsockname()[1])
        rec = running.find(imp, include_self=True)
        assert running.hand_over(rec, open_browser=False, inventor=True)[0] == "silent"
        assert running.find(imp, include_self=True) is not None
    finally:
        s.close()


def test_a_wrong_token_drops_the_record(tmp_path, apps):
    """403: another server on that port (a reused pid and port), not this record's."""
    folder = _copy("arm", tmp_path)
    app = apps(folder)
    imp = part_path(folder)
    running.unregister(app.port)
    _record(tmp_path / "running", imp, app.port)       # token "t": not the app's
    rec = running.find(imp, include_self=True)
    assert running.hand_over(rec, open_browser=False, inventor=True) == ("gone", None)
    assert running.find(imp, include_self=True) is None


def test_edit_with_a_silent_server_exits_non_zero_and_starts_no_second(tmp_path):
    folder = _copy("arm", tmp_path)
    srv = _Answer500()
    try:
        _record(tmp_path / "running", part_path(folder), srv.port)
        r = _edit(folder, "--no-browser")
        assert r.returncode != 0, r.stdout + r.stderr
        assert "http://127.0.0.1:" not in r.stdout                     # no second server
        assert "The Scrimmage already open for arm didn't answer" in r.stdout + r.stderr, r.stdout + r.stderr
        assert running.find(part_path(folder), include_self=True) is not None
    finally:
        srv.close()


def test_a_hand_over_whose_read_fails_says_so(tmp_path, apps, monkeypatch):
    """The new export can't be read (a mesh missing): no "Sent...", no "New export" on the page, the CLI says why and
    exits non-zero; the page shows the part's own error."""
    folder = _copy("arm", tmp_path)
    opened = []
    monkeypatch.setattr(server.webbrowser, "open", lambda url: opened.append(url))
    app = apps(folder)
    (folder / "meshes" / "Arm.stl").unlink()
    rec = running.find(part_path(folder), include_self=True)
    outcome, why = running.hand_over(rec, open_browser=True, inventor=True)
    assert outcome == "failed" and "Arm.stl" in why
    r = _edit(folder, "--no-browser")
    assert r.returncode != 0, r.stdout + r.stderr
    out = r.stdout + r.stderr
    assert "Sent to the Scrimmage" not in out and "http://127.0.0.1:" not in out
    assert "couldn't read the new export" in out and "Arm.stl" in out, out
    time.sleep(1.0)
    st = app.part.state()
    assert st["sent"]["count"] == 0
    assert st["build"]["state"] == "failed" and "Arm.stl" in st["build"]["message"]
    assert opened == []
