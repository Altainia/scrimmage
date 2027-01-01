"""$SCRIMMAGE_FAILURE_FILE (#300): a program that starts scrimmage in a console window that closes when it ends (the
Inventor add-in's Send to Scrimmage) names a file there, and scrimmage writes the end of what it printed on stderr to
it when it stops with an error, so the program can show why. Nothing is written when it succeeds."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from scrimmage import __main__ as cli


def _run(tmp_path: Path, *args: str) -> tuple[subprocess.CompletedProcess, Path]:
    failure = tmp_path / "failure.txt"
    env = dict(os.environ, **{cli.FAILURE_FILE_ENV: str(failure)})
    r = subprocess.run([sys.executable, "-m", "scrimmage", *args], env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=120, cwd=tmp_path)
    return r, failure


def test_an_error_exit_writes_what_it_said(tmp_path):
    r, failure = _run(tmp_path, "edit", str(tmp_path / "nowhere.scrimmage-inventor"))
    assert r.returncode == 2
    said = failure.read_text(encoding="utf-8")
    assert "nowhere.scrimmage-inventor not found" in said
    assert "nowhere.scrimmage-inventor not found" in r.stderr        # the console still shows it


def test_success_writes_nothing(tmp_path):
    r, failure = _run(tmp_path, "--version")
    assert r.returncode == 0 and not failure.exists()


def test_a_crash_writes_its_traceback_and_children_dont_inherit_it(tmp_path, monkeypatch):
    failure = tmp_path / "failure.txt"
    monkeypatch.setenv(cli.FAILURE_FILE_ENV, str(failure))
    seen = {}

    def crash(argv):
        seen["env"] = os.environ.get(cli.FAILURE_FILE_ENV)
        print("starting", file=sys.stderr)
        raise RuntimeError("the robot file is broken")
    monkeypatch.setattr(cli, "_main", crash)
    with pytest.raises(RuntimeError):
        cli.main([])
    said = failure.read_text(encoding="utf-8")
    assert "starting" in said and "RuntimeError: the robot file is broken" in said
    assert seen["env"] is None                                       # what scrimmage starts doesn't write it


def test_only_the_last_lines_are_kept(tmp_path, monkeypatch):
    failure = tmp_path / "failure.txt"
    monkeypatch.setenv(cli.FAILURE_FILE_ENV, str(failure))

    def chatty(argv):
        for i in range(500):
            print(f"line {i}", file=sys.stderr)
        sys.exit(2)
    monkeypatch.setattr(cli, "_main", chatty)
    with pytest.raises(SystemExit):
        cli.main([])
    lines = failure.read_text(encoding="utf-8").splitlines()
    assert lines[-1] == "line 499" and len(lines) == cli.FAILURE_LINES


def test_text_it_cant_encode_doesnt_change_the_exit(tmp_path, monkeypatch):
    failure = tmp_path / "failure.txt"
    monkeypatch.setenv(cli.FAILURE_FILE_ENV, str(failure))

    def odd(argv):
        sys.stderr.keep("a lone surrogate \udc80 in a path\n")
        sys.exit(2)
    monkeypatch.setattr(cli, "_main", odd)
    with pytest.raises(SystemExit) as e:
        cli.main([])
    assert e.value.code == 2                                         # not the file write's UnicodeEncodeError
    assert "a lone surrogate" in failure.read_text(encoding="utf-8")


def test_no_stderr_at_all_is_left_alone(tmp_path, monkeypatch):
    """Under pythonw there is no stderr (None): printing to it must still do nothing, not raise."""
    failure = tmp_path / "failure.txt"
    monkeypatch.setenv(cli.FAILURE_FILE_ENV, str(failure))
    monkeypatch.setattr(sys, "stderr", None)

    def quiet(argv):
        print("nobody sees this", file=sys.stderr)
        sys.exit(2)
    monkeypatch.setattr(cli, "_main", quiet)
    with pytest.raises(SystemExit) as e:
        cli.main([])
    assert e.value.code == 2
