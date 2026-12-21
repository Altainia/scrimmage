"""tools/robotpy_wheels.py: installs the pinned RobotPy 2027 beta from PyPI, then the lockstep extension against it."""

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


BETA = "2027.1.0b1"     # RobotPy's number for WPILib v2027.1-1.0-beta


def test_every_robotpy_package_is_pinned_to_the_beta(lock):
    reqs = rw.requirements(lock)
    pinned = {r.split("==")[0]: r.split("==")[1] for r in reqs if "==" in r}
    for name in ("wpilib", "robotpy-hal", "robotpy-native-wpihal", "robotpy-halsim-ws", "robotpy-halsim-ds-socket",
                 "robotpy-commands-v2", "pyntcore", "robotpy-wpimath", "wpilib-drivers", "robotpy-telemetry"):
        assert pinned[name] == BETA, name
    assert "robotpy-cli==2027.0.1b2" in reqs and "pytest-reraise" in reqs


def test_unsupported_python_names_the_versions(lock):
    with pytest.raises(SystemExit) as e:
        rw.check_python(lock, "3.11")
    assert "3.12" in str(e.value) and "3.11" in str(e.value)


def _fake_run(monkeypatch, calls, envs=None):
    def fake_run(cmd, **kw):
        calls.append(cmd)
        if envs is not None:
            envs.append(dict(kw.get("env") or {}))
            if kw.get("env") and "PIP_CONSTRAINT" in kw["env"]:   # read it while it exists
                envs[-1]["constraints"] = Path(kw["env"]["PIP_CONSTRAINT"]).read_text(encoding="utf-8")
    monkeypatch.setattr(rw, "_run", fake_run)


def test_install_takes_every_package_from_pypi_in_one_pip_command(lock, monkeypatch):
    """One resolve, from PyPI, pinned: no GitHub CLI, no downloaded folder."""
    calls = []
    _fake_run(monkeypatch, calls)
    monkeypatch.setattr(rw.shutil, "which", lambda name: None)     # plain pip
    rw.install(lock, python="/x/python")
    assert len(calls) == 1
    pip = calls[0]
    assert pip[:4] == ["/x/python", "-m", "pip", "install"]
    assert pip[-len(rw.requirements(lock)):] == rw.requirements(lock)
    assert "--no-index" not in pip and "--find-links" not in pip
    assert not any(c[0] == "gh" for c in calls)


def test_lockstep_builds_against_the_installed_beta_hal(lock, monkeypatch):
    """The extension's isolated build fetches the HAL from PyPI: a constraints file holds it at the installed beta,
    for the install and (PIP_CONSTRAINT reaches pip's build subprocess) for the build."""
    calls, envs = [], []
    _fake_run(monkeypatch, calls, envs)
    monkeypatch.setattr(rw.shutil, "which", lambda name: None)
    rw.install_lockstep(lock, python="/x/python")
    pip = calls[-1]
    assert pip[:4] == ["/x/python", "-m", "pip", "install"] and pip[-1] == str(rw.LOCKSTEP)
    assert "--no-build-isolation" not in pip
    cons = envs[-1]["constraints"].splitlines()
    assert f"robotpy-hal=={BETA}" in cons and f"robotpy-native-wpihal=={BETA}" in cons


def test_lockstep_under_uv_pins_the_build_too(lock, monkeypatch):
    calls = []
    seen = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        seen.append(Path(cmd[cmd.index("--build-constraint") + 1]).read_text(encoding="utf-8"))
    monkeypatch.setattr(rw, "_run", fake_run)
    monkeypatch.setattr(rw.shutil, "which", lambda name: "/u/uv" if name == "uv" else None)
    rw.install_lockstep(lock, python="/x/python")
    uv = calls[-1]
    assert uv[:3] == ["/u/uv", "pip", "install"]
    assert uv[uv.index("-c") + 1] == uv[uv.index("--build-constraint") + 1]
    assert f"robotpy-hal=={BETA}" in seen[-1].splitlines()


def test_lockstep_command_reinstalls_only_the_extension(monkeypatch):
    seen = []
    monkeypatch.setattr(rw, "install_lockstep", lambda lock, python=sys.executable: seen.append("lockstep"))
    monkeypatch.setattr(rw, "install", lambda lock, python=sys.executable: seen.append("robotpy"))
    assert rw.main(["lockstep"]) == 0
    assert seen == ["lockstep"]
    seen.clear()
    assert rw.main(["install"]) == 0      # the quick start's one step: RobotPy, then the extension
    assert seen == ["robotpy", "lockstep"]


def test_the_lockstep_package_asks_for_the_beta_or_later():
    """PyPI also has 2027.0.0a8.post1 builds that don't match WPILib's beta: the extension never takes those."""
    import tomllib
    meta = tomllib.loads((ROOT / "lockstep" / "pyproject.toml").read_text(encoding="utf-8"))
    assert f"robotpy-hal>={BETA},<2028" in meta["project"]["dependencies"]
    assert any(r.startswith(f"robotpy-native-wpihal>={BETA},<2028") for r in meta["build-system"]["requires"])
