"""The Scrimmages running on this computer, so a second `scrimmage edit` on a part already open hands over to the one
editing it instead of starting another (Send to Scrimmage pressed again in Inventor).

Each `scrimmage edit` server with a part open keeps a record, `<pid>-<port>.json` ({pid, port, path: the import file or
plugin part folder, resolved, token: its session token}), in a per-user folder: `$SCRIMMAGE_RUNNING` (the tests set
it), else running/ in settings.cache_dir() (`%LOCALAPPDATA%\\scrimmage\\running` on Windows). Never beside the
import file: team CAD folders are often in git or OneDrive. The record follows what the server has open (none while
no part is) and goes on a clean shutdown. A record whose process is gone, or whose server doesn't answer with its
token, is stale: it is ignored and deleted.

The hand-over is POST /api/app/handover on 127.0.0.1 with the record's token (server.py). Like the recent list, the
registry is a convenience: a folder that can't be read or written never stops the editor.
"""

from __future__ import annotations

import http.client
import json
import os
import sys
import tempfile
from pathlib import Path

from ..settings import cache_dir

CONNECT_TIMEOUT = 5.0     # s to reach the server
ANSWER_TIMEOUT = 300.0    # s for its answer: it reads the new export first (a big STEP takes a while)


def folder() -> Path:
    if os.environ.get("SCRIMMAGE_RUNNING"):
        return Path(os.environ["SCRIMMAGE_RUNNING"])
    return cache_dir() / "running"


def _key(path) -> str:
    return os.path.normcase(str(Path(path).resolve()))


def _file(pid: int, port: int) -> Path:
    return folder() / f"{pid}-{port}.json"


def register(path: Path | None, port: int, token: str) -> None:
    """This process serves `path` (an import file or plugin part folder) on `port`; None: no part, no record."""
    if path is None:
        unregister(port)
        return
    rec = {"pid": os.getpid(), "port": int(port), "path": str(Path(path).resolve()), "token": token}
    try:
        d = folder()
        d.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(rec, f)
        os.replace(tmp, _file(os.getpid(), port))
    except OSError:
        pass


def unregister(port: int) -> None:
    """This process no longer serves a part on `port`."""
    _drop(_file(os.getpid(), port))


def _drop(file: Path) -> None:
    try:
        file.unlink()
    except OSError:
        pass


def alive(pid: int) -> bool:
    """Whether process `pid` is running. (Never os.kill(pid, 0) on Windows: that terminates it.)"""
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.argtypes, k32.OpenProcess.restype = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE
        k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        h = k32.OpenProcess(0x1000, False, pid)     # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ctypes.get_last_error() == 5     # access denied: it exists (another user's)
        try:
            code = wintypes.DWORD()
            return bool(k32.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259   # STILL_ACTIVE
        finally:
            k32.CloseHandle(h)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _read(file: Path) -> dict | None:
    try:
        rec = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    ok = (isinstance(rec, dict) and isinstance(rec.get("pid"), int) and isinstance(rec.get("port"), int)
          and isinstance(rec.get("path"), str) and isinstance(rec.get("token"), str))
    return rec if ok else None


def find(path: Path, include_self: bool = False) -> dict | None:
    """The record of a live Scrimmage serving `path` (not this process unless `include_self`), or None. Records
    that can't be read or whose process is gone are deleted on the way."""
    try:
        files = sorted(folder().glob("*.json"))
    except OSError:
        return None
    want, found = _key(path), None
    for file in files:
        rec = _read(file)
        if rec is None:
            if not file.name.startswith(".tmp-"):
                _drop(file)
            continue
        if rec["pid"] == os.getpid():
            if include_self and found is None and _key(rec["path"]) == want:
                found = rec
            continue
        if not alive(rec["pid"]):
            _drop(file)
            continue
        if found is None and _key(rec["path"]) == want:
            found = rec
    return found


def hand_over(rec: dict, open_browser: bool, inventor: bool) -> tuple[str, str | None]:
    """Tell the Scrimmage of `rec` that a new export of its part arrived; it reads the source again before it
    answers. (outcome, why):
      ("sent", None)    it read the new export (and tells its page, or opens the browser on itself when no page is
                        open and `open_browser`);
      ("failed", why)   it couldn't read it: `why`, in its words (its page shows the part's own error);
      ("gone", None)    nothing listens there or it refuses the token (the record is stale: deleted), or it no
                        longer has that part open (409: its record stays): edit as usual;
      ("silent", None)  it is there but didn't answer in time, or answered an error: the record stays, and no
                        second Scrimmage should start on the same part."""
    try:
        conn = http.client.HTTPConnection("127.0.0.1", rec["port"], timeout=CONNECT_TIMEOUT)
        try:
            conn.connect()
            conn.sock.settimeout(ANSWER_TIMEOUT)     # a big STEP takes a while to read
            body = json.dumps({"path": rec["path"], "open_browser": bool(open_browser), "inventor": bool(inventor)})
            conn.request("POST", "/api/app/handover", body=body.encode(),
                         headers={"X-Scrimmage-Token": rec["token"], "Content-Type": "application/json",
                                  "Host": f"127.0.0.1:{rec['port']}"})
            r = conn.getresponse()
            status, raw = r.status, r.read()
        finally:
            conn.close()
    except ConnectionRefusedError:
        _drop(_file(rec["pid"], rec["port"]))
        return "gone", None
    except (OSError, http.client.HTTPException):     # a timeout, a reset: alive but not answering
        return "silent", None
    if status == 403:          # not that server (a port another Scrimmage took, a reused pid)
        _drop(_file(rec["pid"], rec["port"]))
        return "gone", None
    if status == 409:
        return "gone", None
    if status != 200:
        return "silent", None
    try:
        answer = json.loads(raw)
    except ValueError:
        return "silent", None
    if isinstance(answer, dict) and answer.get("ok") is False:
        return "failed", str(answer.get("error") or "")
    return "sent", None


def url(rec: dict) -> str:
    return f"http://127.0.0.1:{rec['port']}/#token={rec['token']}"
