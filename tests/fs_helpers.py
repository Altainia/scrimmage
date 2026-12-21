"""File system and process helpers for tests that must also run on Windows."""

import contextlib
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from scrimmage import java_tools

ERROR_PRIVILEGE_NOT_HELD = 1314


def try_symlink(link: Path, target: Path) -> bool:
    """Make `link` point at `target`. False, and nothing made, where this account can't make symlinks: Windows
    without Developer Mode or an administrator's rights."""
    try:
        link.symlink_to(target, target_is_directory=Path(target).is_dir())
    except OSError as e:
        if sys.platform == "win32" and getattr(e, "winerror", None) == ERROR_PRIVILEGE_NOT_HELD:
            return False
        raise
    return True


def interrupt(p: subprocess.Popen) -> bool:
    """Ctrl+C for a child process: SIGINT, True. Windows can't send a console child Ctrl+C on its own, so there the
    child and its children are killed instead (a venv's python.exe is a launcher with the real interpreter as its
    child) and it returns False: the child didn't get to shut down cleanly."""
    if sys.platform != "win32":
        p.send_signal(signal.SIGINT)
        return True
    kill_tree(p.pid)
    p.kill()
    return False


def kill_tree(pid: int) -> None:
    """Kill a process and its children at once, as a crash would: SIGKILL to its process group (POSIX, where the
    robot program leads one), taskkill /T on Windows."""
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True)
    else:
        os.killpg(pid, signal.SIGKILL)


def pid_alive(pid: int) -> bool:
    """Whether process `pid` (on POSIX: its process group, which the robot program leads) is still running. On
    Windows os.kill(pid, 0) would end the process, so there it asks OpenProcess and GetExitCodeProcess."""
    if sys.platform != "win32":
        try:
            os.killpg(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    handle = kernel32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    try:
        code = wintypes.DWORD()
        return bool(kernel32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259   # STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def marked_pids(marker: str) -> list[int]:
    """The running processes whose command line holds `marker` (zombies left out)."""
    if sys.platform == "win32":
        query = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and $_.CommandLine.Contains($env:MARK) }"
                 " | ForEach-Object { $_.ProcessId }")
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", query], capture_output=True,
                           text=True, env={**os.environ, "MARK": marker})
        return [int(line) for line in r.stdout.split() if line.isdigit()]
    out = []
    for name in os.listdir("/proc"):
        if name.isdigit():
            try:
                with open(f"/proc/{name}/cmdline", "rb") as f:
                    if marker.encode() in f.read():
                        with open(f"/proc/{name}/stat") as s:
                            if s.read().rsplit(")", 1)[1].split()[0] != "Z":
                                out.append(int(name))
            except (OSError, IndexError):
                pass
    return out


def fake_gradlew(folder: Path, code: str) -> Path:
    """A stand-in Gradle wrapper in `folder` that runs the Python `code` (in the folder it's started from): `gradlew`
    for POSIX and `gradlew.bat` for Windows, where scrimmage runs the .bat. Both start fake_gradle.py with this
    Python. Returns the `gradlew` path."""
    folder = Path(folder)
    (folder / "fake_gradle.py").write_text(code, encoding="utf-8")
    sh = folder / "gradlew"
    sh.write_bytes(f'#!/bin/sh\nexec "{sys.executable}" "$(dirname "$0")/fake_gradle.py" "$@"\n'.encode())
    sh.chmod(sh.stat().st_mode | 0o111)
    bat = f'@echo off\r\n"{sys.executable}" "%~dp0fake_gradle.py" %*\r\nexit /b %ERRORLEVEL%\r\n'
    (folder / "gradlew.bat").write_bytes(bat.encode())
    return sh


@contextlib.contextmanager
def read_only_dir(folder: Path):
    """No new files in `folder` for this account while the block runs: chmod 555 on POSIX; on Windows, where a
    folder's read-only bit doesn't stop that, an ACL entry denying this user adding files and folders to it. Yields
    False where it can't be made so (root on POSIX ignores the mode; on Windows, an account whose writes the entry
    doesn't stop, as on GitHub's runners, so it checks by trying to make a file there)."""
    folder = Path(folder)
    if sys.platform != "win32":
        folder.chmod(0o555)
        try:
            yield os.geteuid() != 0
        finally:
            folder.chmod(0o755)
        return
    system32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    # the process's own account by its SID ("*S-1-5-..."): %USERDOMAIN%\%USERNAME% need not name it
    who = subprocess.run([str(system32 / "whoami.exe"), "/user", "/fo", "csv", "/nh"], capture_output=True, text=True)
    sid = "*" + who.stdout.strip().split(",")[-1].strip('"') if who.returncode == 0 else ""
    denied = bool(sid) and subprocess.run([str(system32 / "icacls.exe"), str(folder), "/deny", f"{sid}:(WD,AD)"],
                                          capture_output=True).returncode == 0
    if denied:   # a new file and a new folder must both be refused (on GitHub's runners the folder wasn't)
        probe = folder / ".read-only-probe"
        for make, remove in ((lambda: probe.write_bytes(b""), probe.unlink), (probe.mkdir, probe.rmdir)):
            try:
                make()
            except OSError:
                continue
            remove()
            denied = False
            break
    try:
        yield denied
    finally:
        if sid:
            subprocess.run([str(system32 / "icacls.exe"), str(folder), "/remove:d", sid], capture_output=True)


def gradlew(project: Path) -> str:
    """The project's Gradle wrapper to run: gradlew.bat by its full path on Windows (which neither runs the shell
    script nor looks for a program in the working folder), ./gradlew elsewhere (run with cwd=project)."""
    return str(Path(project) / "gradlew.bat") if sys.platform == "win32" else "./gradlew"


GRADLE_DEPENDENCY_ERROR = "Dependency Error!"   # what GradleRIO prints when a library couldn't be downloaded


def gradle_build(project: Path, timeout: float = 900, retry_delay: float = 30) -> subprocess.CompletedProcess:
    """`gradlew build` in a robot project with the WPILib JDK, its output captured. A build GradleRIO says failed for
    a dependency it couldn't download (a vendor's Maven server timing out: dev.studica.com on CI, 2026-12-20) is tried
    again after `retry_delay` s, three tries at most; any other failure is returned at once. The timeout is per try:
    a cold Gradle cache needs the network, so keep it out of a session's start_timeout."""
    env = dict(os.environ, JAVA_HOME=str(java_tools.find_jdk()))
    for attempt in range(3):
        r = subprocess.run([gradlew(project), "build"], cwd=project, env=env, capture_output=True, text=True,
                           timeout=timeout)
        if r.returncode == 0 or GRADLE_DEPENDENCY_ERROR not in (r.stdout or "") + (r.stderr or ""):
            return r
        if attempt < 2:
            time.sleep(retry_delay)
    return r
