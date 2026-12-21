"""tools/robotpy_wheels.py: installs the pinned RobotPy 2027 beta wheels from mostrobotpy's CI artifacts."""

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("robotpy_wheels", ROOT / "tools" / "robotpy_wheels.py")
rw = importlib.util.module_from_spec(_spec)
sys.modules["robotpy_wheels"] = rw
_spec.loader.exec_module(rw)


@pytest.fixture
def lock():
    return rw.load_lock()


def test_linux_313_gets_meson_other_and_pure(lock):
    assert rw.artifacts_for(lock, "Linux", "3.13") == ["pypi-meson-Linux-X64-3.13", "pypi-other-Linux-X64", "pypi-pure"]


def test_windows_313(lock):
    assert rw.artifacts_for(lock, "Windows", "3.13") == [
        "pypi-meson-Windows-X64-3.13", "pypi-other-Windows-X64", "pypi-pure"]


def test_unsupported_python_names_the_versions(lock):
    with pytest.raises(SystemExit) as e:
        rw.artifacts_for(lock, "Linux", "3.11")
    assert "3.12" in str(e.value)


def test_unsupported_system_is_named(lock):
    with pytest.raises(SystemExit) as e:
        rw.artifacts_for(lock, "Plan9", "3.13")
    assert "Plan9" in str(e.value)


def test_pip_args_never_reach_pypi_for_robotpy(tmp_path):
    args = rw.pip_args(tmp_path)
    assert "--no-index" in args
    assert args[args.index("--find-links") + 1] == str(tmp_path)
    assert "--force-reinstall" in args


def test_missing_artifact_named_before_install(lock, tmp_path, monkeypatch, capsys):
    ran = []

    def fake_run(cmd, **kw):
        ran.append(cmd)
        raise AssertionError("nothing should be downloaded or installed")

    monkeypatch.setattr(rw, "list_artifacts", lambda lock: ["pypi-pure", "pypi-other-Windows-X64"])
    monkeypatch.setattr(rw, "_run", fake_run)
    with pytest.raises(SystemExit) as e:
        rw.download(lock, tmp_path, "Windows", "3.13")
    assert "pypi-meson-Windows-X64-3.13" in str(e.value)
    assert ran == []
