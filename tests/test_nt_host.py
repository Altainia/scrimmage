"""$SCRIMMAGE_NT_HOST: robot programs scrimmage starts serve NetworkTables on that loopback address (port 5810 still),
and scrimmage reads them there, so test processes running at once on one network (tools/test_local.py's shards on
Windows) each have a port 5810 of their own. Also the Driver Station ports' lock (fake_ds.ds_ports_lock), as those
ports can't move."""

import json
import re
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

import fake_ds
from scrimmage import nt_reader

ROOT = Path(__file__).resolve().parents[1]


def _open(host: str, port: int = 5810) -> bool:
    with socket.socket() as s:
        s.settimeout(2)
        return s.connect_ex((host, port)) == 0


def test_nt_host_is_the_env_var_else_the_default(monkeypatch):
    monkeypatch.delenv(nt_reader.NT_HOST_ENV, raising=False)
    assert nt_reader.nt_host() == "localhost" and nt_reader.nt_host("127.0.0.1") == "127.0.0.1"
    monkeypatch.setenv(nt_reader.NT_HOST_ENV, "127.0.0.41")
    assert nt_reader.nt_host() == "127.0.0.41" and nt_reader.nt_host("127.0.0.1") == "127.0.0.41"


def test_the_lockstep_package_and_scrimmage_name_the_same_env_var():
    sys.path.insert(0, str(ROOT / "lockstep"))
    try:
        import scrimmage_lockstep
    finally:
        sys.path.remove(str(ROOT / "lockstep"))
    assert scrimmage_lockstep.NT_HOST_ENV == nt_reader.NT_HOST_ENV
    agent = (ROOT / "scrimmage/java/agent/src/scrimmage/agent/ScrimmageAgent.java").read_text(encoding="utf-8")
    assert f'NT_HOST_ENV = "{nt_reader.NT_HOST_ENV}"' in agent


# What a robot program does once the lockstep package has loaded: its own start (RobotBase's) comes after.
SERVE = """
import os, socket, sys, time
sys.path.insert(0, sys.argv[1])
import ntcore, scrimmage_lockstep
scrimmage_lockstep.serve_networktables()
ntcore.NetworkTableInstance.get_default().start_server()   # the robot's own, on every address: does nothing now
print("serving", flush=True)
time.sleep(60)
"""


def test_the_lockstep_package_starts_the_server_on_the_address_and_the_robots_own_start_does_nothing(tmp_path):
    pytest.importorskip("ntcore")
    host = "127.0.0.42"
    env = {**os.environ, nt_reader.NT_HOST_ENV: host}
    p = subprocess.Popen([sys.executable, "-c", SERVE, str(ROOT / "lockstep")], cwd=tmp_path, env=env,
                         stdout=subprocess.PIPE, text=True)
    try:
        assert p.stdout.readline().strip() == "serving"
        end = time.monotonic() + 10
        while not _open(host) and time.monotonic() < end:
            time.sleep(0.1)
        assert _open(host)
        assert not _open("127.0.0.1")   # not on every address, so another process can have 5810 elsewhere
    finally:
        p.kill()
        p.wait(10)


def _run_kitbot(out: Path, host: str | None, scenario: str = "kitbot_auto.toml") -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k != nt_reader.NT_HOST_ENV}
    if host:
        env[nt_reader.NT_HOST_ENV] = host
    return subprocess.run([sys.executable, "-m", "scrimmage", "run", str(ROOT / "scenarios" / scenario),
                           "--out", str(out)], cwd=ROOT, env=env, capture_output=True, text=True, timeout=600)


def _read_the_robots_odometry(out: Path) -> None:
    """The kitbot's own pose (its Field2d, over NetworkTables) at the end of the run: 2 m ahead and 1 m left."""
    lines = (out / "run.csv").read_text(encoding="utf-8").strip().splitlines()
    row = dict(zip(lines[0].split(","), lines[-1].split(",")))
    assert float(row["odo_x"]) == pytest.approx(4.27, abs=0.3), row
    assert float(row["odo_y"]) == pytest.approx(-1.0, abs=0.3), row


@pytest.fixture
def another_robot_on_5810():
    """Port 5810 on 127.0.0.1 taken, as another test process's robot program would take it: a session started on
    127.0.0.1 then refuses to start ("NetworkTables port 5810 is already in use")."""
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", 5810))
        except OSError:
            pytest.skip("port 5810 is in use on 127.0.0.1 already")
        s.listen()
        yield


@pytest.mark.usefixtures("another_robot_on_5810")
def test_a_robot_program_on_its_own_address_runs_beside_another_on_5810(tmp_path):
    """With $SCRIMMAGE_NT_HOST, a RobotPy scenario runs while another robot program holds 127.0.0.1:5810: the robot
    serves NetworkTables on its own address (the lockstep package says so in its console) and scrimmage connects
    there. Without it the run refuses to start (the next test)."""
    pytest.importorskip("wpilib")
    pytest.importorskip("scrimmage_lockstep")
    host, out = "127.0.0.43", tmp_path / "out"
    r = _run_kitbot(out, host)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-3000:]
    assert json.loads((out / "report.json").read_text(encoding="utf-8"))["passed"]
    console = (out / "robot.log").read_text(encoding="utf-8", errors="replace")
    assert f"NetworkTables serves on {host}" in console, console[-3000:]
    _read_the_robots_odometry(out)


@pytest.mark.usefixtures("another_robot_on_5810")
def test_without_an_address_given_the_run_takes_the_next_free_one_beside_another_on_5810(tmp_path):
    """Issue 204: a session takes the lowest loopback address whose port 5810 is free (scrimmage.simslots), here not
    127.0.0.1, and its robot program serves there (scrimmage's RobotPy helper says so in its console)."""
    pytest.importorskip("wpilib")
    from scrimmage import simslots
    if simslots.one_address():
        pytest.skip("this computer has one loopback address (macOS)")
    out = tmp_path / "out"
    r = _run_kitbot(out, None)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-3000:]
    console = (out / "robot.log").read_text(encoding="utf-8", errors="replace")
    served = re.findall(r"scrimmage: NetworkTables serves on (127\.0\.0\.\d+)", console)
    assert served and served[0] != "127.0.0.1", console[-3000:]
    _read_the_robots_odometry(out)


HELPER = ROOT / "scrimmage" / "robotpy_nt" / "serve.py"


def test_the_robotpy_helper_moves_the_server_then_runs_robotpy(tmp_path):
    """scrimmage.robotpy_nt: `<python> serve.py -m robotpy ...` starts the server on $SCRIMMAGE_NT_HOST, then runs
    robotpy with the rest of the command; with no address it only runs robotpy."""
    pytest.importorskip("ntcore")
    pytest.importorskip("robotpy")
    from scrimmage import robotpy_nt
    assert robotpy_nt.wrap([sys.executable, "-m", "robotpy", "sim"]) == [sys.executable, str(HELPER), "-m",
                                                                          "robotpy", "sim"]
    assert robotpy_nt.wrap(["robotpy", "sim"]) == ["robotpy", "sim"]   # no Python to run it with: as it is
    env = {**os.environ, nt_reader.NT_HOST_ENV: "127.0.0.44"}
    r = subprocess.run([sys.executable, str(HELPER), "-m", "robotpy", "--help"], cwd=tmp_path, env=env,
                       capture_output=True, text=True, timeout=120)
    # robotpy's own --help ends with exit code 1 (its usage line names the program as this Python names it)
    assert "scrimmage: NetworkTables serves on 127.0.0.44" in r.stdout and "RobotPy CLI" in r.stdout, r.stdout
    r = subprocess.run([sys.executable, str(HELPER), "-m", "robotpy", "--help"], cwd=tmp_path,
                       env={k: v for k, v in os.environ.items() if k != nt_reader.NT_HOST_ENV},
                       capture_output=True, text=True, timeout=120)
    assert "NetworkTables serves" not in r.stdout and "RobotPy CLI" in r.stdout, r.stdout


HOLD = """
import sys, time
sys.path.insert(0, sys.argv[1])
import fake_ds
from pathlib import Path
with fake_ds.ds_ports_lock(path=Path(sys.argv[2])):
    print("held", flush=True)
    time.sleep(float(sys.argv[3]))
"""


def _hold(lock: Path, seconds: float) -> subprocess.Popen:
    p = subprocess.Popen([sys.executable, "-c", HOLD, str(ROOT / "tests"), str(lock), str(seconds)],
                         stdout=subprocess.PIPE, text=True)
    assert p.stdout.readline().strip() == "held"
    return p


def test_the_ds_ports_lock_waits_for_another_process_to_let_go(tmp_path):
    lock = tmp_path / "ds.lock"
    other = _hold(lock, 2.0)
    try:
        start = time.monotonic()
        with fake_ds.ds_ports_lock(wait=30, path=lock):
            waited = time.monotonic() - start
            assert other.poll() is not None or other.wait(5) == 0   # it let go first
        assert 0.5 < waited < 20
    finally:
        other.kill()
        other.wait(10)


def test_the_ds_ports_lock_goes_on_after_its_wait_and_is_taken_once_per_process(tmp_path):
    lock = tmp_path / "ds.lock"
    other = _hold(lock, 60.0)
    try:
        start = time.monotonic()
        with fake_ds.ds_ports_lock(wait=0.5, path=lock):   # the other process may be stuck: go on without it
            assert time.monotonic() - start < 10
    finally:
        other.kill()
        other.wait(10)
    with fake_ds.ds_ports_lock(wait=5, path=lock):
        start = time.monotonic()
        with fake_ds.ds_ports_lock(wait=5, path=lock):   # a fixture inside another: no waiting on itself
            assert time.monotonic() - start < 1


@pytest.mark.java
@pytest.mark.usefixtures("another_robot_on_5810")
def test_a_java_robot_program_on_its_own_address_runs_beside_another_on_5810(tmp_path):
    """The same for a Java robot: the agent starts its NetworkTables server on $SCRIMMAGE_NT_HOST."""
    from fs_helpers import gradle_build
    from scrimmage import java_tools
    java_tools.build_agent()
    r = gradle_build(ROOT / "examples" / "java_kitbot")
    assert r.returncode == 0, (r.stdout + r.stderr)[-3000:]
    host, out = "127.0.0.45", tmp_path / "out"
    r = _run_kitbot(out, host, "java_kitbot_auto.toml")
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-3000:]
    console = (out / "robot.log").read_text(encoding="utf-8", errors="replace")
    assert f"scrimmage agent: NetworkTables serves on {host}" in console, console[-3000:]
    _read_the_robots_odometry(out)
