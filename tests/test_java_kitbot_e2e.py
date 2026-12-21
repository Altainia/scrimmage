"""The Java kitbot (examples/java_kitbot, WPILib 2027, no vendor library) under scrimmage, through the Gradle init
script: real Gradle, real GradleRIO, in lockstep."""

import asyncio
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from fs_helpers import gradle_build

from scrimmage import java_tools, robot_process
from scrimmage.robot_process import RUN_TOKEN_ARG
from scrimmage.session import Session

ROOT = Path(__file__).resolve().parent.parent
KITBOT = ROOT / "examples" / "java_kitbot"
pytestmark = pytest.mark.java


@pytest.fixture(scope="module", autouse=True)
def built_agent():
    java_tools.build_agent()


@pytest.fixture(scope="module", autouse=True)
def warm_gradle(built_agent):
    """Download dependencies and compile once, so the timed session starts don't race a cold Gradle cache."""
    r = gradle_build(KITBOT)   # a download failure is tried again
    assert r.returncode == 0, "gradlew build failed:\n" + (r.stdout + r.stderr)[-3000:]


def test_java_kitbot_auto_scenario_passes_in_lockstep(tmp_path):
    out = tmp_path / "out"
    r = subprocess.run([sys.executable, "-m", "scrimmage", "run", str(ROOT / "scenarios" / "java_kitbot_auto.toml"),
                        "--out", str(out)], capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout + r.stderr[-3000:]
    data = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert data["passed"] and data["lockstep"], data
    # the robot's own odometry, read from its Field2d logged through WPILib 2027's Telemetry as "Field"
    last = (out / "run.csv").read_text(encoding="utf-8").strip().splitlines()[-1].split(",")
    header = (out / "run.csv").read_text(encoding="utf-8").splitlines()[0].split(",")
    row = dict(zip(header, last))
    assert not math.isnan(float(row["odo_x"])) and float(row["odo_x"]) == pytest.approx(4.27, abs=0.3), row
    assert float(row["odo_y"]) == pytest.approx(-1.0, abs=0.3), row


# A kitbot that also prints the match data in teleop: once, and again when the game data changes.
MATCH_PROBE = """package first.robot;

import org.wpilib.driverstation.MatchState;

public class MatchProbe extends Robot {
  private String gameData = null;

  @Override
  public void teleopPeriodic() {
    super.teleopPeriodic();
    String data = MatchState.getGameData().orElse("");
    if (!data.equals(gameData)) {
      gameData = data;
      System.out.printf("match data='%s' alliance=%s%n", data,
          MatchState.getAlliance().map(Enum::name).orElse("none"));
    }
  }
}
"""
MATCH_LINE = re.compile(r"match data='([^']*)' alliance=(\w+)")


async def prints_until(s: Session, want: tuple, timeout: float = 10.0) -> list[tuple]:
    """MatchProbe's prints, once `want` (game data, alliance) is among them. Each try also waits 50 ms of wall time:
    in lockstep 0.1 s of robot time can pass faster than the console reaches scrimmage."""
    got = []
    for _ in range(int(timeout / 0.1)):
        got = MATCH_LINE.findall("\n".join(l["text"] for l in s.console()["lines"]))
        if want in got:
            return got
        await s.advance(0.1)
        await asyncio.sleep(0.05)
    raise AssertionError(f"no {want} print within {timeout} s; got {got}")


def test_init_script_runs_the_kitbot_its_way(tmp_path):
    """One session on a copy of the kitbot whose build.gradle hard-codes wpi.sim.envVar("HALSIMWS_PORT", ...): it still
    connects (the init script overrides that, with a note), in lockstep, with the agent loaded, the template's sim GUI
    and DS socket off, and scrimmage's run token on the robot JVM's command line (where Windows finds it). The copy
    starts MatchProbe, which prints the match data in teleop: set_match reaches it (spec M7 for Java)."""
    proj = tmp_path / "java_kitbot"
    shutil.copytree(KITBOT, proj, ignore=shutil.ignore_patterns("build", ".gradle"))
    bg = proj / "build.gradle"
    bg.write_text(bg.read_text() + '\nwpi.sim.envVar("HALSIMWS_PORT", "3999")\n')
    (proj / "src" / "main" / "java" / "first" / "robot" / "MatchProbe.java").write_text(MATCH_PROBE)
    main = proj / "src" / "main" / "java" / "first" / "Main.java"
    assert "first.robot.Robot::new" in main.read_text()
    main.write_text(main.read_text().replace("first.robot.Robot::new", "first.robot.MatchProbe::new"))
    cfg = tmp_path / "java_kitbot.toml"
    cfg.write_text((ROOT / "configs" / "java_kitbot.toml").read_text()
                   .replace('cwd = "../examples/java_kitbot"', f'cwd = "{proj.as_posix()}"'))

    async def main():
        s = Session(cfg, nt=False)
        try:
            st = await s.start()
            assert st["lockstep"] is True and st["realtime_reason"] is None, st
            want = ("ignoring the project's Gradle setting HALSIMWS_PORT=3999", "scrimmage agent: loaded")
            for _ in range(100):   # Gradle forwards the JVM's output a little behind the connection
                text = "\n".join(l["text"] for l in s.console()["lines"])
                if all(w in text for w in want):
                    break
                await asyncio.sleep(0.1)
            assert all(w in text for w in want), text[-3000:]
            # the HAL prints an extension's file stem: lib<name> on Linux, <name> on Windows
            assert "halsim_gui" not in text and "halsim_ds_socket" not in text, text[-3000:]
            assert "halsim_scrimmage_lockstep" in text, text[-3000:]
            if sys.platform.startswith("linux"):
                arg = f"{RUN_TOKEN_ARG}{s.robot._token}".encode()
                cmdlines = [Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
                            for pid in robot_process._token_pids(s.robot._token)]
                assert any(arg in c for c in cmdlines), cmdlines
            x0 = s.state()["pose"]["x"]
            s.set_mode("auto")
            await s.advance(2.0)
            assert s.state()["pose"]["x"] < x0 - 0.5   # the auto's first step drives it forward, toward -x (2027 frame)
            s.set_mode("teleop")
            await prints_until(s, ("", "BLUE"))      # the defaults: no game data, blue1 (2027's Alliance is BLUE/RED)
            s.set_match(station="red2", game_data="R")
            await prints_until(s, ("R", "RED"))
            assert s.state()["match"]["game_data"] == "R"
            s.set_match(game_data="")
            got = await prints_until(s, ("", "RED"))
            assert got == [("", "BLUE"), ("R", "RED"), ("", "RED")], got
        finally:
            await s.stop()
    asyncio.run(main())
