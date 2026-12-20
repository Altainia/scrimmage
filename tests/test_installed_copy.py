"""An installed copy (the Windows installer's `app\\` with its INSTALLED_BY_SETUP marker) never tells a student to
`pip install` or `git pull`: each message that would says what to do instead ("run the newest Scrimmage installer",
or for robot code "run the Scrimmage installer and tick Robot code"). Without the marker (a checkout) the messages
are today's. Also: `scrimmage edit`'s first console line and `scrimmage --version`."""
from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

from scrimmage import installed

ROOT = Path(__file__).resolve().parent.parent
NEWEST = "run the newest Scrimmage installer"
ROBOT = "run the Scrimmage installer and tick Robot code"
KEEP_OPEN = "Scrimmage is running. Keep this window open while you use it; close it to stop Scrimmage."


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    monkeypatch.setattr(installed, "_root", lambda: tmp_path)
    return tmp_path


@pytest.fixture
def installed_copy(checkout):
    (checkout / installed.MARKER).write_text("", encoding="utf-8")
    return checkout


def test_not_installed_without_marker(checkout):
    assert installed.MARKER == "INSTALLED_BY_SETUP"
    assert installed.is_installed() is False
    assert installed.how_to_get("scrimmage") is None and installed.how_to_get("robot code") is None


def test_installed_with_marker(installed_copy):
    assert installed.is_installed() is True
    assert installed.how_to_get("scrimmage") == NEWEST
    assert installed.how_to_get("robot code") == ROBOT


def test_the_real_root_is_the_folder_holding_the_package():
    import scrimmage
    assert installed._root() == Path(scrimmage.__file__).resolve().parent.parent


def _messages(monkeypatch, tmp_path) -> dict[str, tuple[str, str]]:
    """Each changed message site -> (its text, the installed text it must carry)."""
    from scrimmage import bridge, cad, nt_reader, robotcode, session
    from scrimmage.bench import cad as bench_cad
    from scrimmage.bench.spec import BenchError
    from scrimmage.cad import build as cad_build
    from scrimmage.freecad_tools import FreeCADError
    from scrimmage import freecad_tools, inventor_tools
    from scrimmage.launcher import report
    from scrimmage.sensors import runtime

    out: dict[str, tuple[str, str]] = {}
    out["bridge robotpy rev fix"] = (bridge.robotpy_rev_fix(), ROBOT)
    out["bridge rev unavailable"] = (bridge.rev_unavailable_message("unavailable: no SparkSim", "python"), ROBOT)

    monkeypatch.setattr(robotcode.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(OSError("no")))
    own = robotcode.ProjectInfo(tmp_path, "robotpy", [], False, None, "")
    out["robotcode robotpy"] = (robotcode._check_robotpy(own).message, ROBOT)

    from importlib import metadata
    robot = SimpleNamespace(robot_program=SimpleNamespace(
        command=[sys.executable, "-m", "robotpy", "sim", "--scrimmage-lockstep"]), raw={}, path="robot.toml")
    java = SimpleNamespace(robot_program=SimpleNamespace(command=["gradlew.bat", "simulateJava"]), raw={"rev": 1},
                           path="robot.toml")

    def missing(name):
        raise metadata.PackageNotFoundError(name)
    with monkeypatch.context() as m:
        m.setattr(metadata, "version", missing)
        out["session lockstep missing"] = (session.lockstep_version_problem(robot), ROBOT)
        m.setattr(metadata, "version", lambda name: "0.1.0")
        out["session lockstep too old"] = (session.lockstep_version_problem(robot), ROBOT)
        out["session lockstep too old (java)"] = (session.lockstep_version_problem(java), ROBOT)
        m.setattr(session, "lockstep_platform", lambda: "windows")
        out["session lockstep update note"] = (session.lockstep_update_note(robot), ROBOT)

    out["sensors runtime python"] = (runtime._missing_device_words("tof", "LaserCAN", 5, 2.0, [], "python", None),
                                     ROBOT)
    out["sensors runtime other"] = (runtime._missing_device_words("tof", "LaserCAN", 5, 2.0, [], None, None), ROBOT)

    monkeypatch.setitem(sys.modules, "coacd", None)
    monkeypatch.setattr(bench_cad, "TEMP_CACHE", tmp_path / "temp-cache")
    from test_bench_cad import concave_l
    concave_l(tmp_path / "ell.obj")
    with pytest.raises(BenchError) as e:
        bench_cad.convex_pieces(tmp_path / "ell.obj", "m")
    out["bench coacd"] = (str(e.value), NEWEST)
    out["cad build coacd"] = (cad_build.coacd_note("base_plate"), NEWEST)

    out["launcher report matplotlib"] = (report.no_matplotlib(), NEWEST)
    out["nt_reader"] = (nt_reader.no_ntcore(), ROBOT)
    from scrimmage import scenario_runner
    said = scenario_runner.nt_checks_unavailable(False, False)
    out["scenario nt checks (machine)"] = (str(said), ROBOT)
    out["scenario nt checks (shown)"] = (said.words(), ROBOT)
    no_nt = SimpleNamespace(_require_started=lambda: None, bridge=SimpleNamespace(nt_link=None))
    with pytest.raises(session.SessionError) as e:
        session.Session._nt(no_nt)
    out["session nt"] = (str(e.value), ROBOT)
    out["cad missing extra"] = (cad.missing_extra(), NEWEST)

    monkeypatch.setattr(freecad_tools, "__file__", str(tmp_path / "nowhere" / "freecad_tools.py"))
    with pytest.raises(FreeCADError) as e:
        freecad_tools.addon_dir()
    out["freecad add-on"] = (str(e.value), NEWEST)

    monkeypatch.setattr(inventor_tools, "DIST", tmp_path / "no-dist")
    with pytest.raises(inventor_tools.InventorError) as e:
        inventor_tools._dist_files()
    out["inventor add-in"] = (str(e.value), NEWEST)
    monkeypatch.setattr(inventor_tools.sys, "platform", "win32")
    with pytest.raises(inventor_tools.InventorError) as e:
        inventor_tools.export(tmp_path / "a.iam", tmp_path / "out")
    out["inventor exporter"] = (str(e.value), NEWEST)
    return out


def test_installed_messages_never_say_pip_or_git(installed_copy, monkeypatch, tmp_path):
    for site, (text, says) in _messages(monkeypatch, tmp_path).items():
        assert "pip install" not in text and "git pull" not in text and "pip " not in text, (site, text)
        assert "checkout" not in text, (site, text)
        assert says in text, (site, text)


def test_checkout_messages_unchanged(checkout, monkeypatch, tmp_path):
    from scrimmage import bridge, cad
    from scrimmage.launcher import report
    assert cad.missing_extra() == 'Reading CAD files needs the cad extra: pip install "scrimmage[cad]"'
    assert report.no_matplotlib() == "charts need matplotlib: pip install matplotlib" == report.NO_MATPLOTLIB
    assert bridge.robotpy_rev_fix() == ("add `--scrimmage-lockstep` to `[robot_program] command`, or update "
                                        "scrimmage-lockstep (`pip install ./lockstep`)")
    texts = _messages(monkeypatch, tmp_path)
    assert f" -m pip install {ROOT / 'lockstep'}" in texts["session lockstep missing"][0]
    assert "pip install scrimmage[bench]" in texts["bench coacd"][0]
    assert "pip install -e <checkout>" in texts["inventor add-in"][0]
    assert "install scrimmage[nt] (pyntcore)" in texts["scenario nt checks (machine)"][0]
    assert "install scrimmage[nt] (pyntcore)" in texts["scenario nt checks (shown)"][0]
    assert "install scrimmage[nt]" in texts["session nt"][0]
    for site, (text, says) in texts.items():
        assert says not in text, (site, text)


def test_project_venv_messages_keep_pip(installed_copy, monkeypatch, tmp_path):
    """A robot project's own .venv isn't the installer's: its RobotPy and lockstep steps stay pip commands."""
    from scrimmage import robotcode, session
    venv = tmp_path / ".venv" / "python.exe"
    monkeypatch.setattr(robotcode.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(OSError("no")))
    info = robotcode.ProjectInfo(tmp_path, "robotpy", [], False, venv, "")
    assert "-m pip install" in robotcode._check_robotpy(info).message
    assert "-m pip install" in session.lockstep_install(str(venv)) and session.lockstep_installer_step(str(venv)) is None


def test_project_venv_robot_rev_and_sensor_advice_keep_pip(installed_copy, tmp_path):
    """REV and LaserCAN advice for a RobotPy robot on its project's .venv names pip (the installer can't update that
    Python); on Scrimmage's own Python it names the installer step."""
    from scrimmage import bridge
    from scrimmage.sensors import runtime
    venv = str(tmp_path / ".venv" / "Scripts" / "python.exe")
    assert installed.robot_code_step(venv) is None and installed.robot_code_step(sys.executable) == ROBOT
    state = "unavailable: no SparkSim"
    assert ROBOT not in bridge.rev_unavailable_message(state, "python", venv)
    assert "pip install" in bridge.rev_unavailable_message(state, "python", venv)
    assert ROBOT in bridge.rev_unavailable_message(state, "python", sys.executable)
    assert "pip install ./lockstep" in bridge.robotpy_rev_fix(venv) and ROBOT in bridge.robotpy_rev_fix(sys.executable)
    words = runtime._missing_device_words("tof", "LaserCAN", 5, 2.0, [], "python", None, venv)
    assert ROBOT not in words and "pip install ./lockstep" in words
    assert ROBOT in runtime._missing_device_words("tof", "LaserCAN", 5, 2.0, [], "python", None, sys.executable)


def test_session_hands_the_bridge_the_robot_python():
    from scrimmage import session
    def fake(command):
        return SimpleNamespace(config=SimpleNamespace(robot_program=SimpleNamespace(command=command)),
                               robot_language=lambda: session.robot_language(command))
    assert session.Session.robot_python(fake([".venv/Scripts/python.exe", "-m", "robotpy", "sim"])) \
        == ".venv/Scripts/python.exe"
    assert session.Session.robot_python(fake(["./gradlew", "simulateJava"])) is None


def test_lockstep_into_scrimmages_own_python_refused_when_installed(installed_copy, monkeypatch, tmp_path):
    from scrimmage import robotcode, session

    def no_pip(*a, **k):
        raise AssertionError("pip must not run in an installed copy's own Python")
    monkeypatch.setattr(robotcode, "_stream", no_pip)
    monkeypatch.setattr(robotcode, "_lockstep_state", lambda python: (None, False))
    monkeypatch.setattr(session, "lockstep_platform", lambda: "windows")
    own = robotcode.ProjectInfo(tmp_path, "robotpy", [], False, None, "")
    check = robotcode._check_lockstep(own)
    assert check.ok is False and check.fix is None and ROBOT in check.message, check
    r = robotcode.run_fix("install_lockstep", own, lambda s: None)
    assert r.ok is False and r.fix is None and ROBOT in r.message and "pip" not in r.message, r
    # a project's own .venv keeps its button
    venv = robotcode.ProjectInfo(tmp_path, "robotpy", [], False, tmp_path / ".venv" / "python.exe", "")
    assert robotcode._check_lockstep(venv).fix == "install_lockstep"


def test_edit_prints_keep_window_open_line_first():
    p = subprocess.Popen([sys.executable, "-m", "scrimmage", "edit", "--no-browser", "--port", "0"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, text=True,
                         encoding="utf-8", cwd=ROOT)
    try:
        first = p.stdout.readline().rstrip("\n")
        second = p.stdout.readline().rstrip("\n")
    finally:
        p.kill()
        p.wait(30)
    assert first == KEEP_OPEN
    assert second.startswith("http://127.0.0.1:")


def test_dash_s_reaches_what_scrimmage_starts(monkeypatch):
    """The installer's shortcut runs `python -s -P -m scrimmage edit` (no cmd to set PYTHONNOUSERSITE, Ruling W14):
    -s reaches the robot program and the other Pythons Scrimmage starts as PYTHONNOUSERSITE=1."""
    from scrimmage import __main__ as cli
    monkeypatch.setenv("PYTHONNOUSERSITE", "")  # recorded, so main() setting it is undone after the test
    monkeypatch.delenv("PYTHONNOUSERSITE")
    # every real flag, with -s on: a first import inside main() reads sys.flags.verbose
    flags = {n: getattr(sys.flags, n) for n in dir(sys.flags)
             if not n.startswith("_") and not callable(getattr(sys.flags, n))}
    monkeypatch.setattr(cli.sys, "flags", SimpleNamespace(**{**flags, "no_user_site": 1}))
    with pytest.raises(SystemExit):
        cli.main(["--version"])
    import os
    assert os.environ.get("PYTHONNOUSERSITE") == "1"


def test_version_matches_pyproject():
    import scrimmage
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    assert scrimmage.__version__ == version
    r = subprocess.run([sys.executable, "-m", "scrimmage", "--version"], capture_output=True, text=True, timeout=120,
                       stdin=subprocess.DEVNULL)
    assert r.returncode == 0 and r.stdout.strip() == f"scrimmage {version}", (r.stdout, r.stderr)


PY = [sys.executable, "-m", "robotpy", "sim"]
PH = {"part": [{"ids": {"valve": "PH:1"}}]}


@pytest.mark.parametrize("command, raw, words", [
    (PY, PH, "binds valves on a REV Pneumatic Hub"),
    (["gradlew.bat", "simulateJava"], {}, "runs a Java robot"),
    (PY, {"rev": "SparkMax:3"}, "binds REV SPARKs on a RobotPy robot"),
    (PY + ["--scrimmage-lockstep"], {}, "runs a RobotPy robot with --scrimmage-lockstep"),
])
@pytest.mark.parametrize("have", [None, "0.1.0"])
def test_every_lockstep_reason_has_its_installed_sentence(installed_copy, monkeypatch, command, raw, words, have):
    """Each reason (Pneumatic Hub, Java, REV, --scrimmage-lockstep), missing or too old, is a whole sentence of its own
    with the installer step where the checkout's pip command goes."""
    from importlib import metadata
    from scrimmage import session

    def version(name):
        if have is None:
            raise metadata.PackageNotFoundError(name)
        return have
    monkeypatch.setattr(metadata, "version", version)
    cfg = SimpleNamespace(robot_program=SimpleNamespace(command=command), raw=raw, path="robot.toml")
    text = session.lockstep_version_problem(cfg)
    if have is None and words == "runs a Java robot":
        assert text is None   # a Java robot without the package runs in real time, as before
        return
    tail = "but it isn't installed: " if have is None else f"(installed: {have}): "
    assert text.startswith(f"robot.toml {words}, which needs scrimmage-lockstep ") and text.endswith(tail + ROBOT), text
    assert "pip" not in text and "`" not in text, text
