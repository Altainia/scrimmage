"""Studica NavX3 RobotPy robots under scrimmage, end to end: tests/navx_probe_py (real RobotPy, real robotpy-navx
2027) opens a NavX3 on CAN_S0, one on CAN_S1 and one on USB port 1; the robot's gyro slot is bound to one of them
(tests/navx_probe_py.toml). Scrimmage spins the robot in place, past a whole turn, and the bound NavX3's getYaw(),
getAngle(), getRotation2d() and getAngularVelocity() follow it, while the other two, never written, stay at 0.
NavX3 has no Java 2027 vendordep yet, so this is RobotPy only.

StudicaLib's simulation judges a reading's freshness by the wall clock, so when the session runs well ahead of real time
a NavX3's getters read None now and then for a loop (#396, Studica-Robotics/NavX#24). The test takes each NavX3's latest
reading that isn't None, and checks that each NavX3 gave one.
"""

import asyncio
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

import pytest

pytest.importorskip("scrimmage_lockstep")

from scrimmage.session import Session  # noqa: E402

TESTS = Path(__file__).resolve().parent
PROBE = TESTS / "navx_probe_py"
SPIN = 1.5               # rad/s, counterclockwise: the robot is set turning at this rate in place every physics step
SPIN_FOR = 5.0           # s: past a whole turn (the carpet's friction takes some off each step), so getAngle() goes on
                         # beyond 360 where getYaw() wraps
LINE = re.compile(r"navx (?P<name>\w+) yaw=(?P<yaw>\S+) angle=(?P<angle>\S+) rot=(?P<rot>\S+) avz=(?P<avz>\S+) "
                  r"ax=(?P<ax>\S+) conn=(?P<conn>\w+)")


def config(tmp: Path, navx_id: str) -> Path:
    text = (TESTS / "navx_probe_py.toml").read_text().replace('cwd = "navx_probe_py"', f'cwd = "{PROBE.as_posix()}"')
    p = tmp / "navx_probe_py.toml"
    p.write_text(text.replace("NAVX_ID", navx_id))
    return p


@dataclass
class Spun:
    """What each NavX3 said (its latest reading with no None) while spinning and after, and the turn Scrimmage made
    (deg)."""
    during: dict[str, dict] = field(default_factory=dict)
    after: dict[str, dict] = field(default_factory=dict)
    turned: float = 0.0
    console: str = ""


def latest(console: list[dict]) -> dict[str, dict]:
    """Each NavX3's latest "navx" line among `console`'s in which no getter read None, its values as floats. A NavX3
    whose every line had a None is left out, so a NavX3 that never reads still fails the test."""
    out: dict[str, dict] = {}
    for line in console:
        if m := LINE.search(line["text"]):
            values = {k: (None if v == "None" else v == "True" if k == "conn" else float(v))
                      for k, v in m.groupdict().items() if k != "name"}
            if None not in values.values():
                out[m["name"]] = values
    return out


def test_latest_skips_lines_that_read_none_and_leaves_out_a_navx3_that_never_reads():
    def line(name: str, yaw: str, rot: str = "0.0000") -> dict:
        return {"text": f"navx {name} yaw={yaw} angle={yaw} rot={rot} avz=0.0000 ax=0.0000 conn=True"}
    got = latest([line("s0", "1.0000"), line("s1", "None"), line("s0", "2.0000"), line("s0", "None", "None"),
                  line("usb", "3.0000"), line("usb", "4.0000", "None"), {"text": "something else"}])
    assert got == {"s0": {"yaw": 2.0, "angle": 2.0, "rot": 0.0, "avz": 0.0, "ax": 0.0, "conn": True},
                   "usb": {"yaw": 3.0, "angle": 3.0, "rot": 0.0, "avz": 0.0, "ax": 0.0, "conn": True}}


def spin(cfg: Path) -> Spun:
    async def main() -> Spun:
        s = Session(cfg, nt=False)
        try:
            await s.start()
            await s.advance(0.5)
            w = s.world
            gyro = w.gyros[0]
            start = gyro._unwrapped
            dadr = w.free_dadr

            def turn(data) -> None:      # set to SPIN about the robot's (level) z before each physics step
                data.qvel[dadr + 5] = SPIN
            w.external = turn
            mark = s.console()["next"]
            await s.advance(SPIN_FOR)
            during = latest(s.console(mark)["lines"])
            w.external = None
            w.data.qvel[dadr:dadr + 6] = 0
            await s.advance(0.5)          # at rest again: every NavX3 has had the last turn written
            mark = s.console()["next"]
            await s.advance(0.1)
            return Spun(during=during, after=latest(s.console(mark)["lines"]),
                        turned=math.degrees(gyro._unwrapped - start),
                        console="\n".join(line["text"] for line in s.console()["lines"]))
        finally:
            await s.stop()
    return asyncio.run(main())


def wrapped(deg: float) -> float:
    return (deg + 180.0) % 360.0 - 180.0


@pytest.mark.parametrize("navx_id,bound", [("NavX3:3", "s0"), ("NavX3:7@CAN_S1", "s1"), ("NavX3:USB1", "usb")])
def test_a_bound_navx3_follows_the_robot_turning_and_the_others_stay_at_zero(tmp_path, navx_id, bound):
    run = spin(config(tmp_path, navx_id))
    # every NavX3 gave a reading with no None, while spinning and after
    assert set(run.during) == {"s0", "s1", "usb"}, run.console[-3000:]
    assert set(run.after) == {"s0", "s1", "usb"}, run.console[-3000:]
    assert 360.0 < run.turned <= math.degrees(SPIN * SPIN_FOR) + 1.0, run.turned      # past a whole turn
    navx = run.during[bound]
    assert navx["conn"] is True
    # rad/s, counterclockwise positive: the rate the robot was set to (each step's friction then takes a little off
    # before the step moves it, which is why it turned somewhat less than SPIN * SPIN_FOR)
    assert navx["avz"] == pytest.approx(SPIN, rel=0.02)
    now = run.after[bound]
    assert now["avz"] == pytest.approx(0.0, abs=0.05)
    assert now["angle"] == pytest.approx(run.turned, abs=0.5)           # continuous: beyond 360
    assert now["yaw"] == pytest.approx(wrapped(run.turned), abs=0.5)    # wrapped to [-180, 180)
    assert now["rot"] == pytest.approx(now["yaw"], abs=0.01)            # getRotation2d() from getYaw()
    assert now["ax"] == pytest.approx(0.0, abs=0.2)                     # at rest: linear acceleration leaves gravity out
    for other in {"s0", "s1", "usb"} - {bound}:
        assert run.after[other]["yaw"] == 0.0 and run.after[other]["angle"] == 0.0, run.after
