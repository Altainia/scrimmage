"""A WPILib 2027 OpModeRobot (tests/opmode_probe_py) in a scrimmage session: the opmodes it reports show up in the
state, and scrimmage's Driver Station selects the one named, or the only one of a mode."""

import asyncio
from pathlib import Path

import pytest

pytest.importorskip("wpilib")
pytest.importorskip("halsim_ws")

from scrimmage.session import Session, SessionError  # noqa: E402

PROBE = Path(__file__).resolve().parent / "opmode_probe_py"
CONFIG = f"""
[model]
timestep = 0.001

[lockstep]
step = 0.005

[robot]
start_pose = [3.0, 0.0, 0.0]

[robot_program]
command = ["{{python}}", "-m", "robotpy", "sim", "--nogui", "--ws-client", "--scrimmage-lockstep"]
cwd = "{PROBE.as_posix()}"

[telemetry]
nt = false

[[part]]
name = "drive"
stock = "chassis"
length = 0.66
width = 0.6
mass = 47.0
frame_height = 0.1
"""


def printed(s: Session, start: int) -> list[str]:
    return [line["text"] for line in s.console(start)["lines"] if line["text"].startswith("opmode=")]


@pytest.fixture(scope="module")
def run(tmp_path_factory) -> dict:
    cfg = tmp_path_factory.mktemp("opmodes") / "opmode_probe.toml"
    cfg.write_text(CONFIG)

    async def main():
        s = Session(cfg, nt=False)
        out = {}
        try:
            await s.start()
            await s.advance(0.2)
            out["state"] = s.state()
            try:
                s.set_mode("auto")
                out["refused"] = None
            except SessionError as e:
                out["refused"] = str(e)
            mark = s.console(0)["next"]
            out["right"] = s.set_mode("auto", opmode="Right side")
            await s.advance(1.5)
            out["right_printed"] = printed(s, mark)
            mark = s.console(0)["next"]
            out["drive"] = s.set_mode("teleop")
            await s.advance(1.5)
            out["drive_printed"] = printed(s, mark)
            out["disabled"] = s.set_mode("disabled")
            await s.advance(0.5)
            mark = s.console(0)["next"]
            s.set_mode("teleop")
            await s.advance(1.5)
            out["again_printed"] = printed(s, mark)
            return out
        finally:
            await s.stop()
    return asyncio.run(main())


def test_the_state_lists_the_robots_opmodes(run):
    assert sorted(run["state"]["opmodes"], key=lambda o: o["name"]) == [
        {"name": "Drive", "group": "Teleop", "mode": "teleop"},
        {"name": "Left side", "group": "Auto", "mode": "auto"},
        {"name": "Right side", "group": "Auto", "mode": "auto"}]
    assert run["state"]["opmode"] is None


def test_auto_with_two_auto_opmodes_needs_a_name(run):
    assert "Left side" in run["refused"] and "Right side" in run["refused"]


def test_the_named_opmode_runs(run):
    assert run["right"]["opmode"] == "Right side"
    assert "opmode=Right side periodic" in run["right_printed"]
    assert "opmode=Left side periodic" not in run["right_printed"]


def test_teleop_picks_its_only_opmode(run):
    assert run["drive"]["opmode"] == "Drive"
    assert "opmode=Drive periodic" in run["drive_printed"]


def test_disabling_keeps_the_opmode_and_enabling_runs_it_again(run):
    assert run["disabled"]["opmode"] == "Drive"
    assert "opmode=Drive periodic" in run["again_printed"]


def test_a_scenario_step_runs_its_opmode(tmp_path):
    from scrimmage.scenario import load_scenario_text
    from scrimmage.scenario_runner import run_scenario
    (tmp_path / "probe.toml").write_text(CONFIG)
    sc = load_scenario_text('config = "probe.toml"\n\n[[step]]\nmode = "auto"\nopmode = "Left side"\n'
                            'duration = 1.5\n', tmp_path / "left.toml")

    async def main():
        s = Session(tmp_path / "probe.toml", nt=False)
        await s.start()
        try:
            report = await run_scenario(sc, tmp_path / "out", session=s)
            return report, printed(s, 0)
        finally:
            await s.stop()
    report, lines = asyncio.run(main())
    assert report.steps[0].to_dict()["opmode"] == "Left side"
    assert "opmode=Left side periodic" in lines


def test_a_scenario_step_with_an_opmode_the_robot_hasnt_fails_its_opmode_check(tmp_path):
    from scrimmage.scenario import load_scenario_text
    from scrimmage.scenario_runner import run_scenario
    (tmp_path / "probe.toml").write_text(CONFIG)
    sc = load_scenario_text('config = "probe.toml"\n\n[[step]]\nmode = "auto"\nopmode = "Middle"\nduration = 1.0\n',
                            tmp_path / "middle.toml")

    async def main():
        s = Session(tmp_path / "probe.toml", nt=False)
        await s.start()
        try:
            return await run_scenario(sc, tmp_path / "out", session=s)
        finally:
            await s.stop()
    report = asyncio.run(main())
    assert not report.passed
    failed = [c for c in report.steps[0].checks if not c.passed]
    assert [c.check for c in failed] == ["opmode"] and "Middle" in str(failed[0].message), failed
    assert not any(c.check == "robot program running" and not c.passed for c in report.implicit), report.implicit
