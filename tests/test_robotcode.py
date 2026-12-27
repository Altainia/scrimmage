import os
import platform
import shutil
import stat
import sys
from pathlib import Path

import pytest

from scrimmage import robotcode
from scrimmage.robotcode import Check, ProjectInfo, checklist, detect, program_table, run_fix
from fs_helpers import fake_gradlew

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def test_detect_java_phoenix_tuner():
    i = detect(EXAMPLES / "java_swerve")
    assert i.kind == "java" and "Phoenix 6" in i.vendors and "Java (GradleRIO)" in i.summary
    assert "WPILib-New-Commands" not in i.vendors


def test_detect_rev_and_robotpy():
    assert "REVLib" in detect(EXAMPLES / "java_maxswerve").vendors
    i = detect(EXAMPLES / "robotpy_kitbot")
    assert i.kind == "robotpy" and "RobotPy" in i.summary
    assert detect(EXAMPLES / "robotpy_maxswerve").kind == "robotpy"


def test_detect_not_a_project(tmp_path):
    i = detect(tmp_path)
    assert i.kind is None and "nothing here" in i.summary and "no build.gradle or robot.py" in i.summary
    assert detect(tmp_path / "gone").kind is None


def test_program_table_uses_code_folder(monkeypatch):
    monkeypatch.setenv("SCRIMMAGE_CODE", str(EXAMPLES))
    t = program_table(detect(EXAMPLES / "java_swerve"))
    assert t["cwd"] == "{code}/java_swerve"
    assert t["command"] == ["./gradlew", "-I", "{scrimmage_java}/scrimmage.init.gradle", "run"]


def test_program_table_robotpy_python(tmp_path, monkeypatch):
    monkeypatch.delenv("SCRIMMAGE_CODE", raising=False)
    monkeypatch.setenv("SCRIMMAGE_FOLDERS", str(tmp_path / "none.json"))
    (tmp_path / "robot.py").write_text("")
    cmd = program_table(detect(tmp_path))["command"]
    assert cmd == ["{python}", "-m", "robotpy", "sim", "--nogui", "--ws-client", "--scrimmage-lockstep"]
    py = tmp_path / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    py.parent.mkdir(parents=True)
    py.write_text("")
    i = detect(tmp_path)
    assert i.python == py
    assert program_table(i)["command"][0] == py.relative_to(tmp_path).as_posix()


def test_checklist_ids_and_realtime_note():
    c = {x.id: x for x in checklist(detect(EXAMPLES / "java_swerve"))}
    assert {"wpilib", "jdk", "agent", "gradle_built", "lockstep", "realtime"} <= set(c)
    assert c["realtime"].ok is None and "Phoenix" in c["realtime"].message
    assert "robotpy" not in c


def test_checklist_names_a_wpilib_2026_java_project():
    """java_fastmode is still a WPILib 2026 project (it waits for PathPlanner's 2027 release); java_kitbot and
    java_swerve are 2027 ones."""
    old = {x.id: x for x in checklist(detect(EXAMPLES / "java_fastmode"))}["wpilib"]
    assert old.ok is False and "WPILib 2026" in old.message and old.fix is None
    assert "PathplannerLib" in old.message and "2027 release" in old.message, old.message
    for example in ("java_kitbot", "java_swerve"):
        new = {x.id: x for x in checklist(detect(EXAMPLES / example))}["wpilib"]
        assert new.ok is True and "WPILib 2027" in new.message, example


def test_checklist_offers_no_build_for_a_wpilib_2026_java_project(tmp_path):
    """Gradle 8 on JDK 25 only fails with a stack trace; the wpilib row already says what to do."""
    (tmp_path / "build.gradle").write_text('plugins {\n    id "edu.wpi.first.GradleRIO" version "2026.2.1"\n}\n')
    c = {x.id: x for x in checklist(detect(tmp_path))}
    assert c["wpilib"].ok is False
    assert c["gradle_built"].ok is False and c["gradle_built"].fix is None


def test_checklist_lockstep_not_on_windows_on_arm_for_java(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(platform, "machine", lambda: "ARM64")
    monkeypatch.setattr(robotcode, "_lockstep_state", lambda py: (_ for _ in ()).throw(AssertionError("not asked")))
    c = {x.id: x for x in checklist(detect(EXAMPLES / "java_swerve"))}
    assert c["lockstep"].ok is None
    assert c["lockstep"].message == "not available on this computer: the robot runs in real time"


def test_checklist_robotpy_off_linux_needs_the_package_for_its_helpers(monkeypatch):
    """Off Linux the package is pure Python (no lockstep), but the RobotPy command carries --scrimmage-lockstep and
    the REV and LaserCAN helpers live in it: missing or too old, it offers the install; installed, it's ready (no
    compiled part is expected)."""
    from scrimmage.session import LOCKSTEP_VERSION
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(platform, "machine", lambda: "ARM64")
    info = detect(EXAMPLES / "robotpy_kitbot")
    monkeypatch.setattr(robotcode, "_lockstep_state", lambda py: (None, False))
    c = {x.id: x for x in checklist(info)}
    assert "robotpy" in c
    assert c["lockstep"].ok is False and c["lockstep"].fix == "install_lockstep"
    assert "REV SPARKs and LaserCANs" in c["lockstep"].message and "real time" in c["lockstep"].message
    monkeypatch.setattr(robotcode, "_lockstep_state", lambda py: ("0.1.0", False))
    c = {x.id: x for x in checklist(info)}
    assert c["lockstep"].ok is False and c["lockstep"].fix == "install_lockstep" and "too old" in c["lockstep"].message
    have = ".".join(map(str, LOCKSTEP_VERSION))
    monkeypatch.setattr(robotcode, "_lockstep_state", lambda py: (have, False))   # no library: expected off Linux
    c = {x.id: x for x in checklist(info)}
    assert c["lockstep"].ok is True and have in c["lockstep"].message
    assert c["realtime"].ok is None and "real time" in c["realtime"].message


def _fake_project(tmp_path, code):
    """A Gradle project whose wrapper runs the Python `code` (gradlew, and gradlew.bat for Windows)."""
    (tmp_path / "build.gradle").write_text("")
    fake_gradlew(tmp_path, "import pathlib, sys, time" + "\n" + code)
    return detect(tmp_path)


def test_gradle_build_failure_reported(tmp_path):
    info = _fake_project(tmp_path, "print('Could not resolve com.ctre:foo', file=sys.stderr)\nsys.exit(1)")
    lines = []
    r = run_fix("gradle_build", info, lines.append)
    assert isinstance(r, Check) and r.id == "gradle_built" and r.ok is False
    assert "Could not resolve" in r.detail and any("Could not resolve" in x for x in lines)
    assert "internet" in r.message.lower() and "Traceback" not in r.message


def test_gradle_build_success(tmp_path):
    info = _fake_project(tmp_path, "pathlib.Path('build/libs').mkdir(parents=True)\n"
                         "pathlib.Path('build/libs/robot.jar').touch()\nprint('BUILD SUCCESSFUL')")
    r = run_fix("gradle_build", info, lambda s: None)
    assert r.ok is True


def test_failed_build_does_not_read_as_built(tmp_path):
    # a failed build leaves a build/ folder (and Gradle's tmp files) but no jar and no compiled classes
    info = _fake_project(tmp_path, "for d in ('build/tmp/compileJava', 'build/classes/java/main'):\n"
                         "    pathlib.Path(d).mkdir(parents=True)\nsys.exit(1)")
    r = run_fix("gradle_build", info, lambda s: None)
    assert r.ok is False
    c = {x.id: x for x in checklist(detect(tmp_path))}
    assert c["gradle_built"].ok is False and c["gradle_built"].fix == "gradle_build"
    assert robotcode.built_at(tmp_path) is None


def test_built_reads_jar_or_classes(tmp_path):
    (tmp_path / "build.gradle").write_text("")
    assert robotcode.built_at(tmp_path) is None
    cls = tmp_path / "build" / "classes" / "java" / "main" / "frc" / "robot" / "Robot.class"
    cls.parent.mkdir(parents=True)
    cls.write_bytes(b"")
    assert robotcode.built_at(tmp_path) is not None
    assert {x.id: x for x in checklist(detect(tmp_path))}["gradle_built"].ok is True
    shutil.rmtree(tmp_path / "build")
    (tmp_path / "build" / "libs").mkdir(parents=True)
    (tmp_path / "build" / "libs" / "robot.jar").write_bytes(b"")
    assert robotcode.built_at(tmp_path) is not None


def test_detail_is_last_20_lines(tmp_path):
    info = _fake_project(tmp_path, "for i in range(1, 51):\n    print(f'line{i}')\nsys.exit(1)")
    r = run_fix("gradle_build", info, lambda s: None)
    assert r.detail.splitlines() == [f"line{n}" for n in range(31, 51)]


def test_build_agent_and_lockstep_fixes_use_commands(tmp_path, monkeypatch):
    seen = []

    def fake(cmd, cwd, env, out):
        seen.append(cmd)
        out("ok")
        return 0, ["ok"]
    monkeypatch.setattr(robotcode, "_stream", fake)
    info = ProjectInfo(tmp_path, "robotpy", [], False, Path("/x/python"), "")
    run_fix("install_lockstep", info, lambda s: None)
    # through tools/robotpy_wheels.py, which points pip at RobotPy 2027's HAL wheel for the extension's build
    assert seen[-1] == [str(Path("/x/python")), str(robotcode.WHEELS_TOOL), "lockstep"]
    r = run_fix("build_agent", info, lambda s: None)
    assert r.id == "agent" and seen[-1][-3:] == ["scrimmage", "java", "build"]


def test_unknown_fix_is_plain(tmp_path):
    r = run_fix("nope", detect(tmp_path), lambda s: None)
    assert r.ok is False


def test_robotpy_check_falls_back_to_scrimmage_python(tmp_path, monkeypatch):
    (tmp_path / "robot.py").write_text("")
    seen = []

    class R:
        returncode = 0
        stdout = ""
    monkeypatch.setattr(robotcode.subprocess, "run", lambda cmd, **k: seen.append(cmd) or R())
    c = [x for x in checklist(detect(tmp_path)) if x.id == "robotpy"][0]
    assert c.ok is True and seen[0][0] == sys.executable


def test_a_missing_robotpy_points_at_the_2027_wheels(tmp_path, monkeypatch):
    """RobotPy 2027's beta isn't on PyPI (pip would bring alpha 8): the fix is tools/robotpy_wheels.py."""
    (tmp_path / "robot.py").write_text("")

    class R:
        returncode = 1
        stdout = ""
    monkeypatch.setattr(robotcode.subprocess, "run", lambda cmd, **k: R())
    monkeypatch.setattr(robotcode, "_own_python_step", lambda: None)
    c = [x for x in checklist(detect(tmp_path)) if x.id == "robotpy"][0]
    assert c.ok is False and f'{robotcode.WHEELS_TOOL} install' in c.message and "robotpy[sim]" not in c.message


def test_lockstep_installed_but_import_fails(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(robotcode, "_lockstep_state", lambda py: ("9.0.0", False))
    c = [x for x in checklist(detect(EXAMPLES / "java_swerve")) if x.id == "lockstep"][0]
    assert c.ok is False and c.fix == "install_lockstep" and "doesn't load" in c.message


def test_lockstep_state_runs_import_in_target_python(monkeypatch):
    seen = []

    class R:
        returncode = 1
        stdout = "0.9.0\n"
    monkeypatch.setattr(robotcode.subprocess, "run", lambda cmd, **k: seen.append(cmd) or R())
    assert robotcode._lockstep_state(Path("/p/python")) == ("0.9.0", False)
    assert seen[0][0] == str(Path("/p/python")) and "scrimmage_lockstep" in seen[0][2] and "library_path" in seen[0][2]


def test_fix_stdin_is_empty(tmp_path):
    info = _fake_project(tmp_path, "print('got-input' if sys.stdin.readline() else 'eof')\nsys.exit(1)")
    r = run_fix("gradle_build", info, lambda s: None)
    assert r.detail == "eof"


def test_fix_timeout_is_plain(tmp_path, monkeypatch):
    info = _fake_project(tmp_path, "print('start', flush=True)\ntime.sleep(30)")
    monkeypatch.setattr(robotcode, "GRADLE_TIMEOUT", 0.5)
    r = run_fix("gradle_build", info, lambda s: None)
    assert r.ok is False and "took too long and was stopped" in r.message
    assert "took too long and was stopped" in r.detail


def test_install_lockstep_failure_gives_command(tmp_path, monkeypatch):
    monkeypatch.setattr(robotcode, "_stream", lambda *a, **k: (1, ["boom"]))
    info = ProjectInfo(tmp_path, "robotpy", [], False, Path("/x/python"), "")
    r = run_fix("install_lockstep", info, lambda s: None)
    assert robotcode._typed([str(Path("/x/python")), str(robotcode.WHEELS_TOOL), "lockstep"]) in r.message


def test_install_lockstep_failure_off_linux_asks_for_no_compiler(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(robotcode, "_stream", lambda *a, **k: (1, ["boom"]))
    info = ProjectInfo(tmp_path, "robotpy", [], False, Path("/x/python"), "")
    r = run_fix("install_lockstep", info, lambda s: None)
    assert "compiler" not in r.message and "RobotPy add-on" in r.message
    assert robotcode._typed([str(Path("/x/python")), str(robotcode.WHEELS_TOOL), "lockstep"]) in r.message


def test_install_lockstep_on_windows_while_a_robot_holds_the_dll_says_to_stop_it(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    tail = ["ERROR: Could not install packages due to an OSError: [WinError 5] Access is denied: "
            "'C:\\venv\\Lib\\site-packages\\scrimmage_lockstep\\lib\\win_amd64\\halsim_scrimmage_lockstep.dll'"]
    monkeypatch.setattr(robotcode, "_stream", lambda *a, **k: (1, tail))
    info = ProjectInfo(tmp_path, "robotpy", [], False, Path("/x/python"), "")
    r = run_fix("install_lockstep", info, lambda s: None)
    assert "stop the session" in r.message and "internet" not in r.message


@pytest.mark.parametrize("example", ["robotpy_kitbot", "java_swerve"])
def test_checklist_on_windows_x64_needs_0_9_0_for_lockstep(monkeypatch, example):
    """Windows x64 runs in lockstep from 0.9.0's prebuilt DLL: older is "too old" (it still runs, in real time), and
    installed it's checked like Linux (the DLL there, not a build). Java too; Phoenix 6 still says real time."""
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(platform, "machine", lambda: "AMD64")
    info = detect(EXAMPLES / example)
    monkeypatch.setattr(robotcode, "_lockstep_state", lambda py: ("0.8.0", False))
    c = {x.id: x for x in checklist(info)}
    assert c["lockstep"].ok is False and c["lockstep"].fix == "install_lockstep"
    assert c["lockstep"].message == ("The fast-simulation add-on is too old (0.8.0; this scrimmage needs 0.9.0 or "
                                     "newer): update it to run faster than real time.")
    monkeypatch.setattr(robotcode, "_lockstep_state", lambda py: ("0.9.0", False))
    c = {x.id: x for x in checklist(info)}
    assert c["lockstep"].ok is False and "doesn't load" in c["lockstep"].message
    monkeypatch.setattr(robotcode, "_lockstep_state", lambda py: ("0.9.0", True))
    c = {x.id: x for x in checklist(info)}
    assert c["lockstep"].ok is True and "fast-simulation add-on is installed (0.9.0)" in c["lockstep"].message
    if example == "java_swerve":
        assert "Phoenix" in c["realtime"].message
    else:
        assert c["realtime"].message == "This robot can be paused and run faster than real time."


def test_checklist_on_linux_keeps_the_0_9_0_floor(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(robotcode, "_lockstep_state", lambda py: ("0.9.0", True))
    c = {x.id: x for x in checklist(detect(EXAMPLES / "robotpy_kitbot"))}
    assert c["lockstep"].ok is True


def test_checklist_on_macos_runs_in_real_time(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(robotcode, "_lockstep_state", lambda py: ("0.9.0", False))
    c = {x.id: x for x in checklist(detect(EXAMPLES / "robotpy_kitbot"))}
    assert c["lockstep"].ok is True and "RobotPy add-on" in c["lockstep"].message
    assert "real time" in c["realtime"].message and "paused" not in c["realtime"].message


def test_install_lockstep_failure_on_windows_x64_asks_for_no_compiler(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(platform, "machine", lambda: "AMD64")
    monkeypatch.setattr(robotcode, "_stream", lambda *a, **k: (1, ["boom"]))
    info = ProjectInfo(tmp_path, "robotpy", [], False, Path("/x/python"), "")
    r = run_fix("install_lockstep", info, lambda s: None)
    assert "compiler" not in r.message and "fast-simulation add-on" in r.message


def test_install_lockstep_missing_folder_runs_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(robotcode, "LOCKSTEP_DIR", tmp_path / "nope")
    monkeypatch.setattr(robotcode, "_stream", lambda *a, **k: (_ for _ in ()).throw(AssertionError("ran")))
    info = ProjectInfo(tmp_path, "robotpy", [], False, Path("/x/python"), "")
    r = run_fix("install_lockstep", info, lambda s: None)
    assert r.ok is False and "robotpy_wheels.py lockstep" in r.message and "lockstep folder" in r.message


def test_a_robotpy_project_with_libgrapplefrc_py_lists_the_laser_can(tmp_path):
    (tmp_path / "pyproject.toml").write_text('[tool.robotpy]\nrequires = ["libgrapplefrc-py>=2026", "phoenix6"]\n')
    assert robotcode._robotpy_vendors(tmp_path) == ["Grapple LaserCAN", "Phoenix 6"]


@pytest.mark.parametrize("plat", ["linux", "win32"])
def test_a_python_path_with_a_space_is_quoted_in_the_robotpy_fix(tmp_path, monkeypatch, plat):
    import shlex
    import subprocess as sp
    (tmp_path / "robot.py").write_text("")

    class R:
        returncode = 1
        stdout = ""
    monkeypatch.setattr(robotcode.subprocess, "run", lambda cmd, **k: R())
    monkeypatch.setattr(robotcode, "_own_python_step", lambda: None)
    monkeypatch.setattr(robotcode.sys, "platform", plat)
    python = tmp_path / "my robot" / ".venv" / "bin" / "python"
    c = robotcode._check_robotpy(ProjectInfo(tmp_path, "robotpy", [], False, python, ""))
    want = [str(python), str(robotcode.WHEELS_TOOL), "install"]
    assert (sp.list2cmdline(want) if plat == "win32" else shlex.join(want)) in c.message


@pytest.mark.parametrize("plat", ["linux", "win32"])
def test_a_python_path_with_a_space_is_quoted_in_the_lockstep_fix(tmp_path, monkeypatch, plat):
    import shlex
    import subprocess as sp
    monkeypatch.setattr(robotcode, "LOCKSTEP_DIR", tmp_path / "nope")
    monkeypatch.setattr(robotcode.sys, "platform", plat)
    python = "/x/my robot/python"
    r = run_fix("install_lockstep", ProjectInfo(tmp_path, "robotpy", [], False, Path(python), ""), lambda s: None)
    want = [str(Path(python)), str(robotcode.WHEELS_TOOL), "lockstep"]
    assert (sp.list2cmdline(want) if plat == "win32" else shlex.join(want)) in r.message


@pytest.mark.parametrize("folder, want", [
    (r"C:\Teams\R&D", r'"C:\Teams\R&D"'),
    (r"C:\Teams\bot(2)", r'"C:\Teams\bot(2)"'),
    (r"C:\Teams\A|B;C,D^E<F>G", r'"C:\Teams\A|B;C,D^E<F>G"'),
    ("C:\\Teams\\R&D\\", '"C:\\Teams\\R&D\\\\"'),      # a trailing backslash doubled, so it doesn't escape the quote
    (r"C:\Teams\my robot", r'"C:\Teams\my robot"'),    # spaces: as list2cmdline already did
    (r"C:\Teams\robot", r"C:\Teams\robot"),            # nothing to quote
])
def test_a_folder_with_cmd_punctuation_is_quoted_in_a_command_to_type_on_windows(monkeypatch, folder, want):
    # cmd.exe and PowerShell read & | < > ^ ( ) ; , outside quotes; inside double quotes they are plain characters
    monkeypatch.setattr(robotcode.sys, "platform", "win32")
    assert robotcode._typed(["scrimmage", "edit", folder]) == f"scrimmage edit {want}"
