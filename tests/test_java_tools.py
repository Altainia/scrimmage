import hashlib
import io
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from scrimmage import java_tools
from scrimmage.config import load_config


def _fake_jdk(path: Path, suffix: str, version: str = "25.0.5.1") -> Path:
    (path / "bin").mkdir(parents=True)
    for tool in ("java", "javac", "jar"):
        (path / "bin" / (tool + suffix)).write_text("#!/bin/sh\n", encoding="utf-8")
    (path / "release").write_text(f'IMPLEMENTOR="Eclipse Adoptium"\nJAVA_VERSION="{version}"\n', encoding="utf-8")
    return path


def _seed_asm(cache: Path) -> None:
    """Start a test's own cache with the ASM jar already in the usual cache, if it is there and sound: CI restores
    that jar from its cache, and a test that fetched its own copy each run met Maven Central's 429 (2026-12-22)."""
    have = java_tools.asm_jar_path()
    try:
        data = have.read_bytes()
    except OSError:
        return
    if hashlib.sha256(data).hexdigest() == java_tools.ASM_SHA256:
        cache.mkdir(parents=True, exist_ok=True)
        (cache / have.name).write_bytes(data)


@pytest.fixture
def no_wpilib(tmp_path, monkeypatch):
    """No WPILib JDK anywhere find_jdk looks (the folders are under tmp_path/none)."""
    monkeypatch.delenv("JAVA_HOME", raising=False)
    monkeypatch.setattr(java_tools, "WPILIB_GLOB", str(tmp_path / "none" / "wpilib" / "*" / "jdk"))
    monkeypatch.setattr(java_tools, "XDG_WPILIB_GLOB", str(tmp_path / "none" / "xdg" / "wpilib" / "*" / "jdk"))
    monkeypatch.setattr(java_tools, "WINDOWS_WPILIB_GLOB", str(tmp_path / "none" / "Public" / "wpilib" / "*" / "jdk"))


def test_find_jdk_prefers_java_home(tmp_path, monkeypatch):
    jdk = _fake_jdk(tmp_path / "jdk", ".exe" if sys.platform == "win32" else "")
    monkeypatch.setenv("JAVA_HOME", str(jdk))
    assert java_tools.find_jdk() == jdk


def test_find_jdk_on_windows_looks_where_the_wpilib_installer_puts_it(tmp_path, monkeypatch):
    monkeypatch.setattr(java_tools.sys, "platform", "win32")
    monkeypatch.delenv("JAVA_HOME", raising=False)
    monkeypatch.setattr(java_tools, "WPILIB_GLOB", str(tmp_path / "home" / "wpilib" / "*" / "jdk"))
    monkeypatch.setattr(java_tools, "WINDOWS_WPILIB_GLOB", str(tmp_path / "Public" / "wpilib" / "*" / "jdk"))
    with pytest.raises(java_tools.JavaToolError, match=r"Public"):
        java_tools.find_jdk()
    _fake_jdk(tmp_path / "Public" / "wpilib" / "2026" / "jdk", ".exe", "17.0.16")
    jdk = _fake_jdk(tmp_path / "Public" / "wpilib" / "2027" / "jdk", ".exe")
    assert java_tools.find_jdk() == jdk


def test_find_jdk_on_windows_looks_for_exe_files(tmp_path, monkeypatch, no_wpilib):
    monkeypatch.setattr(java_tools.sys, "platform", "win32")
    monkeypatch.setattr(java_tools, "WPILIB_GLOB", str(tmp_path / "wpilib" / "*" / "jdk"))
    monkeypatch.setattr(java_tools, "WINDOWS_WPILIB_GLOB", str(tmp_path / "Public" / "wpilib" / "*" / "jdk"))
    monkeypatch.setenv("JAVA_HOME", str(_fake_jdk(tmp_path / "unix", "")))
    with pytest.raises(java_tools.JavaToolError):
        java_tools.find_jdk()
    jdk = _fake_jdk(tmp_path / "windows", ".exe")
    monkeypatch.setenv("JAVA_HOME", str(jdk))
    assert java_tools.find_jdk() == jdk


def test_find_jdk_reports_where_it_looked(tmp_path, monkeypatch, no_wpilib):
    monkeypatch.setenv("JAVA_HOME", str(tmp_path / "nope"))
    monkeypatch.setattr(java_tools, "WPILIB_GLOB", str(tmp_path / "wpilib" / "*" / "jdk"))
    with pytest.raises(java_tools.JavaToolError, match=r"JAVA_HOME.*wpilib"):
        java_tools.find_jdk()


def test_find_jdk_on_linux_looks_where_wpilib_2027_installs(tmp_path, monkeypatch, no_wpilib):
    """WPILib 2027's Linux installer puts each year under $XDG_DATA_HOME/wpilib (~/.local/share/wpilib)."""
    monkeypatch.setattr(java_tools.sys, "platform", "linux")
    monkeypatch.setattr(java_tools, "XDG_WPILIB_GLOB", str(tmp_path / "xdg" / "wpilib" / "*" / "jdk"))
    jdk = _fake_jdk(tmp_path / "xdg" / "wpilib" / "2027" / "jdk", "")
    assert java_tools.find_jdk() == jdk


def test_xdg_wpilib_glob_follows_xdg_data_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    assert java_tools._xdg_wpilib_glob() == str(tmp_path / "data" / "wpilib" / "*" / "jdk")
    monkeypatch.setenv("XDG_DATA_HOME", "relative/data")   # not absolute: ignored, as WPILib's installer does
    assert java_tools._xdg_wpilib_glob() == str(Path.home() / ".local" / "share" / "wpilib" / "*" / "jdk")
    monkeypatch.delenv("XDG_DATA_HOME")
    assert java_tools._xdg_wpilib_glob() == str(Path.home() / ".local" / "share" / "wpilib" / "*" / "jdk")


def test_find_jdk_takes_the_newest_wpilib_year_wherever_it_is(tmp_path, monkeypatch, no_wpilib):
    monkeypatch.setattr(java_tools.sys, "platform", "linux")
    monkeypatch.setattr(java_tools, "WPILIB_GLOB", str(tmp_path / "home" / "wpilib" / "*" / "jdk"))
    monkeypatch.setattr(java_tools, "XDG_WPILIB_GLOB", str(tmp_path / "xdg" / "wpilib" / "*" / "jdk"))
    _fake_jdk(tmp_path / "xdg" / "wpilib" / "2027" / "jdk", "")
    newer = _fake_jdk(tmp_path / "home" / "wpilib" / "2028" / "jdk", "", "25.0.9")
    assert java_tools.find_jdk() == newer


def test_find_jdk_refuses_wpilib_2026s_jdk_17(tmp_path, monkeypatch, no_wpilib):
    """WPILib 2027 robot code needs JDK 25: an older WPILib's JDK 17 is passed over and named in the error."""
    monkeypatch.setattr(java_tools, "WPILIB_GLOB", str(tmp_path / "home" / "wpilib" / "*" / "jdk"))
    old = _fake_jdk(tmp_path / "home" / "wpilib" / "2026" / "jdk", ".exe" if sys.platform == "win32" else "", "17.0.16")
    with pytest.raises(java_tools.JavaToolError, match=r"JDK 25") as e:
        java_tools.find_jdk()
    assert f"{old} is Java 17" in str(e.value)
    assert "WPILib 2027" in str(e.value)


def test_find_jdk_passes_over_a_java_home_that_is_too_old(tmp_path, monkeypatch, no_wpilib):
    suffix = ".exe" if sys.platform == "win32" else ""
    monkeypatch.setenv("JAVA_HOME", str(_fake_jdk(tmp_path / "jdk17", suffix, "17.0.16")))
    monkeypatch.setattr(java_tools, "WPILIB_GLOB", str(tmp_path / "home" / "wpilib" / "*" / "jdk"))
    jdk = _fake_jdk(tmp_path / "home" / "wpilib" / "2027" / "jdk", suffix)
    assert java_tools.find_jdk() == jdk


def test_find_jdk_says_plainly_when_a_jdk_has_no_release_file(tmp_path, monkeypatch, no_wpilib):
    jdk = _fake_jdk(tmp_path / "jdk", ".exe" if sys.platform == "win32" else "")
    (jdk / "release").unlink()
    monkeypatch.setenv("JAVA_HOME", str(jdk))
    with pytest.raises(java_tools.JavaToolError) as e:
        java_tools.find_jdk()
    assert f"{jdk} has no readable release file, so its Java version is unknown" in str(e.value)


def test_jdk_major_reads_the_release_file(tmp_path):
    assert java_tools._jdk_major(_fake_jdk(tmp_path / "a", "", "25.0.5.1")) == 25
    assert java_tools._jdk_major(_fake_jdk(tmp_path / "b", "", "17.0.16")) == 17
    assert java_tools._jdk_major(_fake_jdk(tmp_path / "c", "", "1.8.0_402")) == 8
    assert java_tools._jdk_major(tmp_path / "nothing") is None


def test_scrimmage_java_placeholder(tmp_path):
    p = tmp_path / "r.toml"
    p.write_text('[robot_program]\ncommand = ["./gradlew", "-I", "{scrimmage_java}/scrimmage.init.gradle", "simulateJava"]\n')
    cmd = load_config(p).robot_program.command
    assert Path(cmd[2]) == java_tools.JAVA_DIR / "scrimmage.init.gradle"   # "/"-joined: one path on Windows too


@pytest.mark.java
def test_build_agent_produces_jar_with_premain_and_asm(tmp_path, monkeypatch):
    _seed_asm(tmp_path)
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path))
    jar = java_tools.build_agent()
    assert jar == java_tools.agent_jar_path() and jar.exists()
    with zipfile.ZipFile(jar) as z:
        mf = z.read("META-INF/MANIFEST.MF").decode()
        assert "Premain-Class: scrimmage.agent.ScrimmageAgent" in mf
        assert "Class-Path: asm-9.10.1.jar" in mf
        assert f"Scrimmage-Agent-Version: {java_tools.AGENT_VERSION}" in mf
        assert "scrimmage/agent/ScrimmageRev.class" in z.namelist()
    assert java_tools.agent_missing_message("r.toml", ["./gradlew", "-I", "scrimmage.init.gradle"]) is None
    assert java_tools.asm_jar_path().exists()


@pytest.mark.java
def test_cli_java_build_and_path(tmp_path):
    _seed_asm(tmp_path)
    env = {**os.environ, "SCRIMMAGE_CACHE": str(tmp_path)}
    r = subprocess.run([sys.executable, "-m", "scrimmage", "java", "build"], capture_output=True, text=True,
                       env=env, timeout=300)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip().splitlines()[0].endswith("scrimmage-agent.jar")
    assert r.stdout.strip().splitlines()[1].endswith("fastmode-maven")
    r = subprocess.run([sys.executable, "-m", "scrimmage", "java", "path"], capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout.strip().endswith("scrimmage.init.gradle")


def test_fetch_asm_rejects_wrong_sha_and_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path))
    monkeypatch.setattr(java_tools.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b"not asm"))
    with pytest.raises(java_tools.JavaToolError, match="sha256"):
        java_tools._fetch_asm()
    assert list(tmp_path.iterdir()) == []


def test_fetch_asm_download_failure_is_actionable(tmp_path, monkeypatch):
    import urllib.error
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path))

    def boom(*a, **k):
        raise urllib.error.URLError("offline")
    monkeypatch.setattr(java_tools.urllib.request, "urlopen", boom)
    with pytest.raises(java_tools.JavaToolError, match=r"could not download ASM.*offline.*network"):
        java_tools._fetch_asm()


def test_fetch_asm_accepts_good_bytes_atomically(tmp_path, monkeypatch):
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path))
    monkeypatch.setattr(java_tools, "ASM_SHA256", hashlib.sha256(b"asm").hexdigest())
    monkeypatch.setattr(java_tools.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b"asm"))
    assert java_tools._fetch_asm().read_bytes() == b"asm"
    assert [p.name for p in tmp_path.iterdir()] == [java_tools.asm_jar_path().name]


def test_path_getters_do_not_create_the_cache(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(cache))
    java_tools.agent_jar_path(), java_tools.asm_jar_path()
    assert not cache.exists()


def test_unwritable_cache_is_a_tool_error(tmp_path, monkeypatch):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(blocker / "sub"))
    with pytest.raises(java_tools.JavaToolError, match="SCRIMMAGE_CACHE"):
        java_tools._fetch_asm()


def test_cli_java_build_without_jdk_exits_2(tmp_path):
    env = {**os.environ, "JAVA_HOME": str(tmp_path / "none"), "HOME": str(tmp_path)}
    env.pop("SCRIMMAGE_CACHE", None)
    r = subprocess.run([sys.executable, "-m", "scrimmage", "java", "build"], capture_output=True, text=True, env=env)
    assert r.returncode == 2
    assert "scrimmage: no JDK 25 found" in r.stderr


def test_fetch_asm_truncated_download_is_a_tool_error(tmp_path, monkeypatch):
    import http.client
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path))

    class Truncated:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            raise http.client.IncompleteRead(b"par")
    monkeypatch.setattr(java_tools.urllib.request, "urlopen", lambda *a, **k: Truncated())
    with pytest.raises(java_tools.JavaToolError, match="could not download ASM"):
        java_tools._fetch_asm()


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes")
def test_written_jars_have_normal_permissions(tmp_path):
    dest = tmp_path / "x.jar"
    old = os.umask(0o022)
    try:
        java_tools._write_atomic(dest, b"x")
    finally:
        os.umask(old)
    assert dest.stat().st_mode & 0o777 == 0o644


def test_agent_missing_message_only_for_java_commands_without_a_built_agent(tmp_path, monkeypatch):
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path))
    java = ["./gradlew", "-I", "/x/scrimmage.init.gradle", "run"]
    msg = java_tools.agent_missing_message("robot.toml", java)
    assert msg and "scrimmage java build" in msg and "robot.toml" in msg
    assert java_tools.agent_missing_message("robot.toml", ["python", "robot.py"]) is None
    _fake_agent_jar(tmp_path / "scrimmage-agent.jar", java_tools.AGENT_VERSION)
    assert java_tools.agent_missing_message("robot.toml", java) is None


JAVA_RUN = ["./gradlew", "-I", "/x/scrimmage.init.gradle", "run"]


def test_a_wpilib_2026_project_is_named_before_gradle_starts(tmp_path):
    """GradleRIO 2026 (edu.wpi.first.GradleRIO) can't run on JDK 25 nor talk to the 2027 lockstep: say so, by name."""
    (tmp_path / "build.gradle").write_text('plugins {\n    id "java"\n    id "edu.wpi.first.GradleRIO" version "2026.2.1"\n}\n')
    msg = java_tools.java_project_problem("robot.toml", JAVA_RUN, tmp_path)
    assert msg and "robot.toml" in msg and "WPILib 2026" in msg and "org.wpilib.GradleRIO" in msg, msg
    (tmp_path / "build.gradle").write_text('plugins {\n    id "java"\n    id "org.wpilib.GradleRIO" version "2027.1-1.0-beta"\n}\n')
    assert java_tools.java_project_problem("robot.toml", JAVA_RUN, tmp_path) is None


def test_a_wpilib_2026_projects_vendor_libraries_are_named(tmp_path):
    """A 2026 project's vendor libraries need their 2027 releases too: the refusal names them (not WPILib's own
    commands library, nor one with no frcYear), so a team knows updating GradleRIO alone won't do."""
    import json

    (tmp_path / "build.gradle").write_text('plugins {\n    id "edu.wpi.first.GradleRIO" version "2026.2.1"\n}\n')
    (tmp_path / "vendordeps").mkdir()
    for name, year in (("CTRE-Phoenix (v6)", "2026"), ("REVLib", "2026"), ("WPILib-New-Commands", "2026"),
                       ("Scrimmage", None), ("NewVendor", "2027")):
        d = {"name": name, "version": "1"} | ({"frcYear": year} if year else {})
        (tmp_path / "vendordeps" / f"{name.split()[0]}.json").write_text(json.dumps(d))
    (tmp_path / "vendordeps" / "broken.json").write_text("{")
    assert java_tools.vendordeps_2026(tmp_path) == ["CTRE-Phoenix (v6)", "REVLib"]
    msg = java_tools.java_project_problem("robot.toml", JAVA_RUN, tmp_path)
    assert "CTRE-Phoenix (v6), REVLib" in msg and "2027 release" in msg, msg
    assert "WPILib-New-Commands" not in msg and "NewVendor" not in msg


def test_wpilib_2026_build_file_reads_only_the_plugin_id_outside_comments(tmp_path):
    """A 2027 project's comment naming the old id isn't a 2026 project; a 2026 id in Groovy or Kotlin still is."""
    gradle = tmp_path / "build.gradle"
    gradle.write_text('// was id "edu.wpi.first.GradleRIO" version "2026.2.1" before the 2027 update\n'
                      '/* edu.wpi.first.GradleRIO\n   moved to org.wpilib.GradleRIO */\n'
                      'plugins {\n    id "org.wpilib.GradleRIO" version "2027.1-1.0-beta"  // not edu.wpi.first.GradleRIO\n}\n'
                      'def url = "https://example.org/edu.wpi.first.GradleRIO"\n')
    assert java_tools.wpilib_2026_build_file(tmp_path) is None
    gradle.write_text("plugins {\n    id 'java'\n    id 'edu.wpi.first.GradleRIO' version '2026.2.1'\n}\n")
    assert java_tools.wpilib_2026_build_file(tmp_path) == "build.gradle"
    gradle.unlink()
    (tmp_path / "build.gradle.kts").write_text('plugins {\n    java\n    id("edu.wpi.first.GradleRIO") version "2026.2.1"\n}\n')
    assert java_tools.wpilib_2026_build_file(tmp_path) == "build.gradle.kts"


def test_simulate_java_is_named_as_wpilib_2026s_task(tmp_path):
    """GradleRIO 2027 removed simulateJava (its stub fails with "Use run instead")."""
    (tmp_path / "build.gradle").write_text('plugins { id "org.wpilib.GradleRIO" version "2027.1-1.0-beta" }\n')
    msg = java_tools.java_project_problem("robot.toml", [*JAVA_RUN[:-1], "simulateJava"], tmp_path)
    assert msg and "robot.toml" in msg and "simulateJava" in msg and "`run`" in msg, msg


def test_java_project_problem_leaves_other_commands_alone(tmp_path):
    (tmp_path / "build.gradle").write_text('plugins { id "edu.wpi.first.GradleRIO" version "2026.2.1" }\n')
    assert java_tools.java_project_problem("robot.toml", ["python", "robot.py"], tmp_path) is None
    assert java_tools.java_project_problem("robot.toml", JAVA_RUN, tmp_path / "missing") is None


def test_session_refuses_a_wpilib_2026_java_project(tmp_path, monkeypatch):
    from scrimmage.session import Session, SessionError
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path / "cache"))
    _fake_agent_jar(_ensure(tmp_path / "cache") / "scrimmage-agent.jar", java_tools.AGENT_VERSION)
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "build.gradle").write_text('plugins { id "edu.wpi.first.GradleRIO" version "2026.2.1" }\n')
    p = tmp_path / "r.toml"
    p.write_text('[robot_program]\ncommand = ["./gradlew", "-I", "{scrimmage_java}/scrimmage.init.gradle", "run"]\n'
                 'cwd = "proj"\n')
    with pytest.raises(SessionError, match="WPILib 2026"):
        Session(p)


def _ensure(d):
    d.mkdir(parents=True, exist_ok=True)
    return d


def _fake_agent_jar(path, version) -> None:
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\nPremain-Class: scrimmage.agent.ScrimmageAgent\n"
                   + (f"Scrimmage-Agent-Version: {version}\n" if version is not None else ""))


@pytest.mark.parametrize("version", [None, 1, "garbage"])
def test_agent_built_by_an_older_scrimmage_must_be_rebuilt(tmp_path, monkeypatch, version):
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path))
    java = ["./gradlew", "-I", "/x/scrimmage.init.gradle", "run"]
    _fake_agent_jar(tmp_path / "scrimmage-agent.jar", version)
    msg = java_tools.agent_missing_message("robot.toml", java)
    assert msg and "out of date" in msg and "scrimmage java build" in msg and "robot.toml" in msg
    (tmp_path / "scrimmage-agent.jar").write_bytes(b"not a jar")
    assert "out of date" in java_tools.agent_missing_message("robot.toml", java)


def test_agent_missing_message_names_rev_devices_when_the_config_binds_any(tmp_path, monkeypatch):
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path))
    java = ["./gradlew", "-I", "/x/scrimmage.init.gradle", "run"]
    assert "REV" not in java_tools.agent_missing_message("robot.toml", java)
    msg = java_tools.agent_missing_message("robot.toml", java, rev=True)
    assert "REV SPARK" in msg and "scrimmage java build" in msg


@pytest.mark.parametrize("text,binds", [
    ('[[motor]]\nrev = "SparkMax:3"\njoint = "j"\n', True),
    ('[[encoder]]\njoint = "j"\nrev = "SparkFlexAbs:4"\n', True),
    ('[[part]]\ntype = "arm"\nids = { pivot = "SparkFlex:7" }\n', True),
    ('[[part]]\ntype = "arm"\nids = { pivot = { rev = "SparkMax:7", neutral = "coast" } }\n', True),
    ('[[motor]]\nctre = "TalonFX:3"\njoint = "j"\n[[part]]\ntype = "arm"\nids = { pivot = "PWM:1" }\n', False),
])
def test_binds_rev_reads_bindings_and_part_ids(text, binds):
    import tomllib
    from scrimmage.bindings import binds_rev
    assert binds_rev(tomllib.loads(text)) is binds


def test_session_agent_missing_error_names_rev_devices(tmp_path, monkeypatch):
    from scrimmage.session import Session, SessionError
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path / "cache"))
    p = tmp_path / "r.toml"
    p.write_text('[robot_program]\ncommand = ["./gradlew", "-I", "{scrimmage_java}/scrimmage.init.gradle", '
                 '"run"]\n[[motor]]\nrev = "SparkMax:3"\njoint = "j"\n')
    with pytest.raises(SessionError, match="REV SPARK"):
        Session(p)


def _fake_fastmode_maven(cache):
    """A stand-in for what build_fastmode publishes into the cache."""
    d = (cache / "fastmode-maven" / "io" / "github" / "altainia" / "scrimmage" / "scrimmage-fastmode"
         / java_tools.FASTMODE_VERSION)
    d.mkdir(parents=True)
    (d / f"scrimmage-fastmode-{java_tools.FASTMODE_VERSION}.jar").write_bytes(b"jar")
    (d / f"scrimmage-fastmode-{java_tools.FASTMODE_VERSION}.pom").write_text("<project/>")


def _robot_project(path):
    """A stand-in GradleRIO robot project folder."""
    path.mkdir(parents=True, exist_ok=True)
    (path / "build.gradle").write_text('plugins { id "org.wpilib.GradleRIO" }\n')
    return path


def test_vendordep_json_and_maven_folder(tmp_path, monkeypatch):
    import json
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path / "cache"))
    _fake_fastmode_maven(tmp_path / "cache")
    project = _robot_project(tmp_path / "robot")
    out = java_tools.write_vendordep(project)
    assert out == project / "vendordeps" / "Scrimmage.json"
    assert out.read_text().startswith('{\n  "fileName": "Scrimmage.json",\n')   # as WPILib's Spotless formats it
    assert json.loads(out.read_text()) == {
        "fileName": "Scrimmage.json",
        "name": "Scrimmage",
        "version": "0.5.0",
        "uuid": "312a1138-d262-41fe-9cca-bc05120dfa6b",
        "wpilibVersion": "2027.1-1",   # WPILib 2027's key (native-utils refuses the old frcYear/wpilibYear)
        "mavenUrls": ["scrimmage-maven"],
        "jsonUrl": "",
        "javaDependencies": [{"groupId": "io.github.altainia.scrimmage", "artifactId": "scrimmage-fastmode",
                              "version": "0.5.0"}],
        "jniDependencies": [],
        "cppDependencies": [],
    }
    jars = list(project.glob("scrimmage-maven/io/github/altainia/scrimmage/scrimmage-fastmode/0.5.0/*.jar"))
    assert [j.name for j in jars] == ["scrimmage-fastmode-0.5.0.jar"]


def test_vendordep_replaces_an_older_maven_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path / "cache"))
    _fake_fastmode_maven(tmp_path / "cache")
    stale = tmp_path / "robot" / "scrimmage-maven" / "io" / "old.jar"
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b"old")
    java_tools.write_vendordep(_robot_project(tmp_path / "robot"))
    assert not stale.exists()
    assert sorted(p.name for p in (tmp_path / "robot").iterdir()) == ["build.gradle", "scrimmage-maven", "vendordeps"]


def test_a_failed_vendordep_copy_leaves_the_older_maven_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path / "cache"))
    _fake_fastmode_maven(tmp_path / "cache")
    kept = _robot_project(tmp_path / "robot") / "scrimmage-maven" / "io" / "old.jar"
    kept.parent.mkdir(parents=True)
    kept.write_bytes(b"old")

    def full_disk(src, dst, **kw):
        Path(dst).mkdir()
        (Path(dst) / "half").write_bytes(b"")
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(java_tools.shutil, "copytree", full_disk)
    with pytest.raises(java_tools.JavaToolError, match="No space left"):
        java_tools.write_vendordep(tmp_path / "robot")
    assert kept.read_bytes() == b"old"
    assert sorted(p.name for p in (tmp_path / "robot").iterdir()) == ["build.gradle", "scrimmage-maven"]


def test_vendordep_refuses_a_folder_without_build_gradle(tmp_path, monkeypatch):
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path / "cache"))
    _fake_fastmode_maven(tmp_path / "cache")
    (tmp_path / "src").mkdir()
    with pytest.raises(java_tools.JavaToolError, match="no build.gradle"):
        java_tools.write_vendordep(tmp_path / "src")
    assert list((tmp_path / "src").iterdir()) == []


def test_vendordep_without_a_built_library_is_actionable(tmp_path, monkeypatch):
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path / "cache"))
    (tmp_path / "robot").mkdir()
    with pytest.raises(java_tools.JavaToolError, match="scrimmage java build"):
        java_tools.write_vendordep(tmp_path / "robot")
    assert not (tmp_path / "robot" / "vendordeps").exists()


def test_cli_java_vendordep(tmp_path):
    _fake_fastmode_maven(tmp_path / "cache")
    _robot_project(tmp_path / "robot")
    env = {**os.environ, "SCRIMMAGE_CACHE": str(tmp_path / "cache")}
    r = subprocess.run([sys.executable, "-m", "scrimmage", "java", "vendordep", str(tmp_path / "robot")],
                       capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip().endswith("Scrimmage.json")
    assert (tmp_path / "robot" / "scrimmage-maven").is_dir()


def test_cli_java_vendordep_without_a_project_exits_2(tmp_path):
    _fake_fastmode_maven(tmp_path / "cache")
    env = {**os.environ, "SCRIMMAGE_CACHE": str(tmp_path / "cache")}
    r = subprocess.run([sys.executable, "-m", "scrimmage", "java", "vendordep", str(tmp_path / "nope")],
                       capture_output=True, text=True, env=env)
    assert r.returncode == 2
    assert "scrimmage:" in r.stderr and "nope" in r.stderr


@pytest.mark.java
def test_build_fastmode_publishes_the_library(tmp_path, monkeypatch):
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path))
    repo = java_tools.build_fastmode()
    assert repo == tmp_path / "fastmode-maven"
    d = repo / "io/github/altainia/scrimmage/scrimmage-fastmode" / java_tools.FASTMODE_VERSION
    jar = d / f"scrimmage-fastmode-{java_tools.FASTMODE_VERSION}.jar"
    assert (d / f"scrimmage-fastmode-{java_tools.FASTMODE_VERSION}.pom").exists()
    with zipfile.ZipFile(jar) as z:
        names = z.namelist()
    assert "scrimmage/sim/ScrimmageKraken.class" in names
    assert not any("ctre" in n.lower() or "phoenix" in n.lower() for n in names)


def test_grapple_helper_constants_match_the_runtime():
    """The Java helper's status values are the ones scrimmage writes (scrimmage/sensors/runtime.py), and its reaches
    the checks file's LaserCAN reaches (the long one is a LaserCAN sensor's default max_range)."""
    from scrimmage.sensors import runtime
    from scrimmage.sensors.spec import DEVICE_MAX_RANGE
    src = (Path(java_tools.__file__).parent / "java" / "agent" / "src" / "scrimmage" / "agent"
           / "ScrimmageGrapple.java").read_text()
    consts = {k: int(v) for k, v in re.findall(r"static final int (\w+) = (\d+);", src)}
    assert consts["STATUS_VALID"] == runtime.LASERCAN_STATUS_VALID
    assert consts["STATUS_NO_TARGET"] == runtime.LASERCAN_STATUS_NO_TARGET
    assert consts["SHORT_REACH_MM"] == 1300
    assert consts["LONG_REACH_MM"] == round(DEVICE_MAX_RANGE["LaserCAN"] * 1000) == 4000


def _http_error(code, retry_after=None):
    import email.message
    import urllib.error
    hdrs = email.message.Message()
    if retry_after is not None:
        hdrs["Retry-After"] = retry_after
    return urllib.error.HTTPError(java_tools.ASM_URL, code, "busy", hdrs, None)


def test_fetch_asm_waits_and_tries_again_when_maven_is_busy(tmp_path, monkeypatch):
    # Maven Central answers 429 Too Many Requests at times (CI, 2026-11-26 and 2026-12-22): wait, then try again
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path))
    monkeypatch.setattr(java_tools, "ASM_SHA256", hashlib.sha256(b"asm").hexdigest())
    answers = [_http_error(429, "7"), _http_error(503)]
    def urlopen(*a, **k):
        if answers:
            raise answers.pop(0)
        return io.BytesIO(b"asm")
    waits = []
    monkeypatch.setattr(java_tools.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(java_tools.time, "sleep", waits.append)
    assert java_tools._fetch_asm().read_bytes() == b"asm"
    assert waits == [7, java_tools.ASM_RETRY_WAITS[1]]   # Retry-After when given, else the next wait


def test_fetch_asm_gives_up_after_its_tries_and_says_why(tmp_path, monkeypatch):
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path))
    tries = []
    def urlopen(*a, **k):
        tries.append(1)
        raise _http_error(429, "3600")       # a long Retry-After is capped
    waits = []
    monkeypatch.setattr(java_tools.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(java_tools.time, "sleep", waits.append)
    with pytest.raises(java_tools.JavaToolError, match=r"could not download ASM.*busy"):
        java_tools._fetch_asm()
    assert len(tries) == len(java_tools.ASM_RETRY_WAITS) + 1
    assert all(w <= java_tools.ASM_RETRY_MAX_WAIT for w in waits)


def test_fetch_asm_does_not_retry_a_404(tmp_path, monkeypatch):
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path))
    tries = []
    def urlopen(*a, **k):
        tries.append(1)
        raise _http_error(404)
    monkeypatch.setattr(java_tools.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(java_tools.time, "sleep", lambda s: None)
    with pytest.raises(java_tools.JavaToolError):
        java_tools._fetch_asm()
    assert len(tries) == 1


def test_fetch_asm_waits_its_own_time_when_retry_after_is_not_a_number(tmp_path, monkeypatch):
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path))
    monkeypatch.setattr(java_tools, "ASM_SHA256", hashlib.sha256(b"asm").hexdigest())
    answers = [_http_error(429, "Wed, 23 Dec 2026 07:28:00 GMT"), _http_error(429, "\u00b2")]
    def urlopen(*a, **k):
        if answers:
            raise answers.pop(0)
        return io.BytesIO(b"asm")
    waits = []
    monkeypatch.setattr(java_tools.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(java_tools.time, "sleep", waits.append)
    assert java_tools._fetch_asm().read_bytes() == b"asm"
    assert waits == list(java_tools.ASM_RETRY_WAITS)
