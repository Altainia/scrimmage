"""The headless Chromium the browser tests share (the `browser` fixture), through Playwright.

The tests that use it are marked `browser`. They skip, with a reason, when `playwright` isn't importable, when no
usable Chromium is found, or when SCRIMMAGE_SKIP_BROWSER=1. With SCRIMMAGE_REQUIRE_BROWSER=1 (set on CI) a missing
playwright or Chromium fails them instead, so CI can't pass with the browser tests silently skipped.

Chromium: CI runs `python -m playwright install --with-deps chromium` for the pinned playwright version (see the
`dev` extra in pyproject.toml), and the tests then use that build. Locally the order is:
  1. SCRIMMAGE_CHROMIUM=<path to a chrome / chrome-headless-shell executable> (always wins);
  2. the build the installed playwright expects, when it is in the cache (~/.cache/ms-playwright, or
     PLAYWRIGHT_BROWSERS_PATH);
  3. the newest cached chromium_headless_shell-* / chromium-* build, whatever its revision (an older or newer
     Chromium is fine for these tests).
WebGL goes through SwiftShader (software), so no GPU is needed.
"""
import glob
import os
import re
import signal
import subprocess
import sys
import threading
from pathlib import Path

import pytest

GL_ARGS = ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"]


def _find_chromium(sync_playwright) -> str | None:
    env = os.environ.get("SCRIMMAGE_CHROMIUM")
    if env:
        return env if Path(env).is_file() else None
    try:
        with sync_playwright() as p:
            default = p.chromium.executable_path
        if default and Path(default).is_file():
            return default
    except Exception:
        pass
    root = Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or Path.home() / ".cache" / "ms-playwright")
    for pattern in ("chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell",
                    "chromium-*/chrome-linux*/chrome"):
        found = sorted(glob.glob(str(root / pattern)), key=lambda s: int(re.search(r"-(\d+)/", s).group(1)))
        if found:
            return found[-1]
    return None


def _unavailable(reason: str):
    """Skip for a missing browser, or fail when SCRIMMAGE_REQUIRE_BROWSER=1."""
    if os.environ.get("SCRIMMAGE_REQUIRE_BROWSER") == "1":
        pytest.fail(f"SCRIMMAGE_REQUIRE_BROWSER=1 but the browser tests can't run: {reason}")
    pytest.skip(reason)


@pytest.fixture(scope="module")
def browser():
    if os.environ.get("SCRIMMAGE_SKIP_BROWSER") == "1":
        pytest.skip("SCRIMMAGE_SKIP_BROWSER=1")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        _unavailable("playwright is not installed (pip install -e '.[dev]')")
    exe = _find_chromium(sync_playwright)
    with sync_playwright() as p:
        try:
            b = p.chromium.launch(headless=True, args=GL_ARGS, **({"executable_path": exe} if exe else {}))
        except Exception as e:  # no browser installed, or one that cannot start
            _unavailable(f"no usable Chromium (run `python -m playwright install chromium` or set SCRIMMAGE_CHROMIUM): "
                        f"{str(e).splitlines()[0]}")
        yield b
        close_browser(b)


# Browser.close on Windows has hung with Chromium's main process gone and one of its renderers left running
# (job 161961065002): Playwright gives Chromium 30 s, then ends its process tree (taskkill /T), then waits with no
# time limit for the pipe to Chromium to close, and a renderer whose parent had already exited is in no tree but
# still holds that pipe. So the processes Chromium names just before the close, and theirs, are ended if the close
# is still waiting after CLOSE_GRACE_S.
CLOSE_GRACE_S = 40.0


def close_browser(b, grace: float = CLOSE_GRACE_S) -> None:
    """b.close(), ending Chromium's processes (and their children, orphans too) should it still wait after `grace`."""
    try:
        cdp = b.new_browser_cdp_session()
        pids = [int(p["id"]) for p in cdp.send("SystemInfo.getProcessInfo")["processInfo"]]
        cdp.detach()
    except Exception:  # noqa: BLE001 - a browser that can't say: closed as before
        pids = []
    done = threading.Event()

    def watch():
        if done.wait(grace) or not pids:
            return
        ids = _with_descendants(pids)
        sys.stderr.write(f"\nbrowser_harness: Browser.close still waiting after {grace:.0f} s; ending Chromium's "
                         f"processes left running: {sorted(ids)}\n")
        sys.stderr.flush()
        _kill(ids)

    threading.Thread(target=watch, daemon=True, name="browser-close-watch").start()
    try:
        b.close()
    finally:
        done.set()


def _parents() -> dict[int, tuple[int, int]]:
    """Every process's (parent id, start time). On Windows an orphan keeps its dead parent's id, and ids are reused,
    so a process that started before the one now holding its parent's id isn't that one's child: the start times
    (Windows file times) tell them apart. On Linux an orphan is re-parented, and the start time is 0."""
    if sys.platform == "win32":
        cmd = ["powershell", "-NoProfile", "-Command",
               'Get-CimInstance Win32_Process | ForEach-Object { "$($_.ProcessId) $($_.ParentProcessId) '
               '$(if ($_.CreationDate) { $_.CreationDate.ToFileTimeUtc() } else { 0 })" }']
    else:
        cmd = ["ps", "-eo", "pid=,ppid="]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout
    except Exception:  # noqa: BLE001 - the named processes are still ended
        return {}
    table = {}
    for line in out.splitlines():
        p = line.split()
        if len(p) in (2, 3) and all(s.isdigit() for s in p):
            table[int(p[0])] = (int(p[1]), int(p[2]) if len(p) == 3 else 0)
    return table


def _with_descendants(pids, table: dict[int, tuple[int, int]] | None = None) -> set[int]:
    """`pids` and every process one of them started, and every process those started, and so on. A process whose
    parent id names one of them but that started before it is another program's orphan whose parent's id was reused:
    left alone. (A named process already gone has no start time; whatever names it as parent counts.)"""
    table = _parents() if table is None else table
    ids, grew = set(pids), True
    while grew:
        more = {c for c, (p, started) in table.items()
                if p in ids and c not in ids and c != os.getpid() and started >= table.get(p, (0, 0))[1]}
        ids |= more
        grew = bool(more)
    return ids


def _kill(ids) -> None:
    if sys.platform == "win32":
        if ids:
            subprocess.run(["taskkill", "/F", *[a for i in sorted(ids) for a in ("/PID", str(i))]],
                           capture_output=True, timeout=60)
        return
    for i in ids:
        try:
            os.kill(i, signal.SIGKILL)
        except OSError:
            pass


def close_context(ctx) -> None:
    """Close a browser context, dropping its routes first. A test's route handler (one that answers with
    route.fetch()) can still be running when its context closes; its "Response has been disposed" then surfaces in
    whatever Playwright call comes next, which is the next test's new_context. Every test closes contexts here."""
    for page in ctx.pages:
        page.unroute_all(behavior="ignoreErrors")
    ctx.unroute_all(behavior="ignoreErrors")
    ctx.close()


def page_units(page, system: str) -> None:
    """Set the Units setting from the open page (as the Settings menu does): saved, and applied there at once."""
    assert page.evaluate("async (s) => (await import('./units.js')).set(s)", system) is None
    assert page.evaluate("async () => (await import('./units.js')).units.system") == system
