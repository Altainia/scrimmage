"""Send to Scrimmage saying why Scrimmage stopped as it started (#300), without Inventor: the console exporter's hidden
`--send-check SECONDS EXE ARG...` starts EXE as the add-in starts Scrimmage (Scrimmage.Inventor.Common.ScrimmageStart)
and prints {"message": str|null}, the message box's text. A real `scrimmage edit` of a missing folder is the failure;
a stand-in program is the one still running (a real edit would open a browser)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
EXPORTER = ROOT / "inventor" / "dist" / "ScrimmageInventorExport.exe"
SCRIMMAGE = Path(sys.executable).with_name("scrimmage.exe")

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="the Inventor exporter runs on Windows only")


def check(tmp_path: Path, seconds: float, *cmd: str) -> dict:
    assert EXPORTER.is_file(), f"{EXPORTER} is missing: run tools/build_inventor.py"
    env = dict(os.environ, TEMP=str(tmp_path), TMP=str(tmp_path))
    r = subprocess.run([str(EXPORTER), "--send-check", str(seconds), *cmd], capture_output=True, encoding="utf-8",
                       timeout=120, env=env)
    assert r.returncode == 0, f"exit {r.returncode}\nstdout: {r.stdout}\nstderr: {r.stderr}"
    return json.loads(r.stdout)


@windows_only
def test_a_failed_start_is_said_with_scrimmages_own_message(tmp_path):
    missing = tmp_path / "gone" / "arm.scrimmage-inventor"
    message = check(tmp_path, 60, str(SCRIMMAGE), "edit", str(missing))["message"]
    assert message.startswith("Scrimmage stopped as it started (exit code 2). It said:")
    assert "arm.scrimmage-inventor not found" in message
    assert f"{SCRIMMAGE} edit {missing}" in message                      # the command that shows it again
    assert not list(tmp_path.glob("scrimmage-send-*.txt"))               # the failure file is deleted


@windows_only
def test_a_program_that_said_nothing_is_said_too(tmp_path):
    message = check(tmp_path, 60, sys.executable, "-c", "import os; os._exit(3)")["message"]
    assert message.startswith("Scrimmage stopped as it started (exit code 3). It didn't say why")


@windows_only
@pytest.mark.parametrize("code", ["0", "-1073741510"])
def test_a_success_or_a_closed_window_says_nothing(tmp_path, code):
    assert check(tmp_path, 60, sys.executable, "-c", f"import os; os._exit({code})")["message"] is None


@windows_only
def test_still_running_at_the_end_of_the_watch_says_nothing(tmp_path):
    assert check(tmp_path, 2, sys.executable, "-c", "import time; time.sleep(30)")["message"] is None


def test_the_inventor_guide_names_the_message():
    start = (ROOT / "inventor" / "Scrimmage.Inventor.Common" / "ScrimmageStart.cs").read_text(encoding="utf-8")
    guide = (ROOT / "docs" / "guide" / "inventor.md").read_text(encoding="utf-8")
    assert "Scrimmage stopped as it started" in start
    assert '**"Scrimmage stopped as it started".**' in guide
    assert "opens and closes at once" not in guide                       # the old workaround is gone
