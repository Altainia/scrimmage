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


def test_the_wheels_are_kept_per_run_in_the_cache(lock, monkeypatch, tmp_path):
    monkeypatch.setenv("SCRIMMAGE_WHEEL_CACHE", str(tmp_path))
    assert rw.cache_dir(lock) == tmp_path / "robotpy-2027" / f"run-{lock['run']}"


def _fake_gh(monkeypatch, lock, calls):
    """gh's stand-in: each `gh run download -n NAME -D DIR` leaves one wheel named after the artifact in DIR."""
    def fake_run(cmd, **kw):
        calls.append(cmd)
        if cmd[:3] == ["gh", "run", "download"]:
            d = Path(cmd[cmd.index("-D") + 1])
            d.mkdir(parents=True)
            (d / f"{cmd[cmd.index('-n') + 1]}-0-py3-none-any.whl").write_bytes(b"")
    monkeypatch.setattr(rw, "list_artifacts", lambda lock: rw.artifacts_for(lock, "Linux", "3.13"))
    monkeypatch.setattr(rw, "_run", fake_run)


def test_download_flattens_the_wheels_and_skips_what_it_has(lock, tmp_path, monkeypatch):
    """pip's --find-links doesn't look into subfolders, and a second download (another Python, a reinstall) only
    fetches what is new."""
    calls = []
    _fake_gh(monkeypatch, lock, calls)
    wheels = rw.download(lock, tmp_path, "Linux", "3.13")
    assert sorted(w.parent for w in wheels) == [tmp_path] * 3
    assert sum(c[:3] == ["gh", "run", "download"] for c in calls) == 3
    calls.clear()
    assert rw.download(lock, tmp_path, "Linux", "3.13") == wheels
    assert calls == []


def test_lockstep_installs_isolated_with_the_cached_wheels(lock, tmp_path, monkeypatch):
    """lockstep builds against RobotPy 2027's HAL wheel, which PyPI doesn't have: pip finds it in the cache, and
    passes --find-links on to the isolated build (no scikit-build-core, cmake or ninja needed in the robot's Python)."""
    calls = []
    _fake_gh(monkeypatch, lock, calls)
    monkeypatch.setattr(rw.shutil, "which", lambda name: None)     # plain pip
    monkeypatch.setattr(rw.platform, "system", lambda: "Linux")
    monkeypatch.setattr(rw, "this_python", lambda: "3.13")
    envs = []
    _fake_gh(monkeypatch, lock, calls)
    real = rw._run
    monkeypatch.setattr(rw, "_run", lambda cmd, **kw: (envs.append(kw.get("env")), real(cmd, **kw)))
    rw.install_lockstep(lock, tmp_path, python="/x/python")
    pip = calls[-1]
    assert pip[:4] == ["/x/python", "-m", "pip", "install"]
    assert pip[pip.index("--find-links") + 1] == str(tmp_path)
    assert "--no-build-isolation" not in pip and "--no-index" not in pip
    assert pip[-1] == str(rw.LOCKSTEP)
    # PyPI has its own, different 2027.0.0a8.post1 wheels: every cached wheel is pinned by file, for the install and
    # (PIP_CONSTRAINT reaches pip's build subprocess) for the isolated build
    cons = Path(envs[-1]["PIP_CONSTRAINT"]).read_text(encoding="utf-8").splitlines()
    wheels = sorted(tmp_path.glob("*.whl"))
    assert sorted(cons) == sorted(f"{w.name.split('-')[0].replace('_', '-').lower()} @ {w.as_uri()}" for w in wheels)


def test_lockstep_under_uv_pins_the_build_too(lock, tmp_path, monkeypatch):
    calls = []
    _fake_gh(monkeypatch, lock, calls)
    monkeypatch.setattr(rw.shutil, "which", lambda name: "/u/uv" if name == "uv" else None)
    monkeypatch.setattr(rw.platform, "system", lambda: "Linux")
    monkeypatch.setattr(rw, "this_python", lambda: "3.13")
    rw.install_lockstep(lock, tmp_path, python="/x/python")
    uv = calls[-1]
    assert uv[:3] == ["/u/uv", "pip", "install"]
    assert uv[uv.index("-c") + 1] == uv[uv.index("--build-constraint") + 1]
    assert Path(uv[uv.index("-c") + 1]).read_text(encoding="utf-8").count(" @ file:") == 3


def test_lockstep_command_reinstalls_only_the_extension(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setenv("SCRIMMAGE_WHEEL_CACHE", str(tmp_path))
    monkeypatch.setattr(rw, "install_lockstep", lambda lock, dest, python=sys.executable: seen.append(("lockstep", dest)))
    monkeypatch.setattr(rw, "install", lambda lock, dest, python=sys.executable: seen.append(("robotpy", dest)))
    assert rw.main(["lockstep"]) == 0
    assert seen == [("lockstep", rw.cache_dir(rw.load_lock()))]
    seen.clear()
    assert rw.main(["install"]) == 0      # the quick start's one step: RobotPy, then the extension
    assert [s[0] for s in seen] == ["robotpy", "lockstep"]


def test_a_wheel_gone_from_the_cache_is_fetched_again(lock, tmp_path, monkeypatch):
    calls = []
    _fake_gh(monkeypatch, lock, calls)
    wheels = rw.download(lock, tmp_path, "Linux", "3.13")
    wheels[0].unlink()
    calls.clear()
    assert rw.download(lock, tmp_path, "Linux", "3.13") == wheels and wheels[0].is_file()
    assert sum(c[:3] == ["gh", "run", "download"] for c in calls) == 1


@pytest.mark.parametrize("error", [FileNotFoundError("gh"), rw.subprocess.CalledProcessError(4, ["gh"], stderr="auth")])
def test_without_a_signed_in_gh_it_says_what_to_do(lock, monkeypatch, error):
    """The Robot code page shows this to a student: one line on what to do, not a traceback."""
    def fail(cmd, **kw):
        raise error
    monkeypatch.setattr(rw, "_run", fail)
    with pytest.raises(SystemExit) as e:
        rw.list_artifacts(lock)
    assert "gh auth login" in str(e.value) and "GH_TOKEN" in str(e.value)
