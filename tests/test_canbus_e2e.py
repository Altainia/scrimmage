"""A robot with one CAN ID on two CAN buses, end to end: real RobotPy robots under scrimmage, each driving two
flywheels whose motor controllers share an ID, one on SystemCore's CAN bus 1 and one on bus 2. The config tells them
apart by bus (`SparkMax:1@CAN_S1`, `SparkMax:1@CAN_S2`), so each flywheel turns at its own controller's duty cycle.

tests/canbus_probe_py (robotpy-rev; lockstep): SPARK MAX 1 on CAN_S1 at duty cycle 0.3, SPARK MAX 1 on CAN_S2 at 0.6.
tests/canbus_probe_phoenix_py (phoenix6; real time, so its tests wait for the values they expect, never for a time):
Talon FX 1 on CAN_S1 at 0.3 and on CAN_S2 at 0.6, plus Talon FX 2 on both buses (on CAN_S2 a little later), which the
config binds without a bus: scrimmage keeps the one it found first, and says how to choose."""

import asyncio
import logging
from dataclasses import dataclass, field
from pathlib import Path

import pytest

pytest.importorskip("wpilib")
pytest.importorskip("halsim_ws")
pytest.importorskip("scrimmage_lockstep")

from scrimmage.session import Session  # noqa: E402

TESTS = Path(__file__).resolve().parent
LOW, HIGH = 0.3, 0.6           # the probes' duty cycles: bus 1's controller, bus 2's
AMBIGUOUS_LOW = 0.2           # the Phoenix probe's Talon FX 2 on bus 1 (on bus 2: 0.8)


def config(tmp: Path, probe: str) -> Path:
    """tests/<probe>.toml, its robot program run from tests/<probe>, written to `tmp`."""
    text = (TESTS / f"{probe}.toml").read_text()
    # as_posix: a Windows path's backslashes are TOML escapes
    text = text.replace(f'cwd = "{probe}"', f'cwd = "{(TESTS / probe).as_posix()}"')
    p = tmp / f"{probe}.toml"
    p.write_text(text)
    return p


@dataclass
class Spun:
    """Each flywheel's speed (rad/s) once they have settled, and what scrimmage logged on the way."""
    speeds: dict[str, float] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    console: str = ""


def settled(history: list[dict[str, float]], steps: int) -> bool:
    """Whether every flywheel turns and has changed by under 1% over the last `steps` samples."""
    if len(history) <= steps:
        return False
    now, then = history[-1], history[-1 - steps]
    return all(abs(v) > 1.0 and abs(v - then[k]) < 0.01 * abs(v) for k, v in now.items())


class Records(logging.Handler):
    """The warnings the "scrimmage" logger (the bridge's) gives while it is attached."""
    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.said: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.said.append(record.getMessage())


def spin(cfg: Path, names: list[str], timeout: float = 30.0, said: str | None = None) -> Spun:
    """Start the robot, enable teleop and advance until the `names` flywheels' speeds have settled and, with `said`,
    scrimmage has logged a warning containing it (a Phoenix robot runs in real time, so this waits on what it expects,
    never for a time)."""
    records, logger = Records(), logging.getLogger("scrimmage")

    async def main() -> Spun:
        s = Session(cfg, nt=False)
        level = logger.level
        logger.addHandler(records)
        logger.setLevel(min(level or logging.WARNING, logging.WARNING))
        try:
            await s.start()
            s.set_mode("teleop")
            history: list[dict[str, float]] = []
            for _ in range(int(timeout / 0.1)):
                await s.advance(0.1)
                joints = s.world.joint_states()
                history.append({n: joints[f"{n}.spin"][1] for n in names})
                if settled(history, 5) and (said is None or any(said in w for w in records.said)):
                    break
            else:
                raise AssertionError(f"the flywheels didn't settle (or no {said!r} warning) within {timeout} s: "
                                     f"{history[-1:]}\n{records.said}\n"
                                     + "\n".join(line["text"] for line in s.console()["lines"])[-3000:])
            joints = s.world.joint_states()
            return Spun(speeds={k.removesuffix(".spin"): v[1] for k, v in joints.items() if k.endswith(".spin")},
                        console="\n".join(line["text"] for line in s.console()["lines"]),
                        warnings=records.said)
        finally:
            await s.stop()
            logger.removeHandler(records)
            logger.setLevel(level)
    return asyncio.run(main())


def assert_own_duty_cycles(spun: Spun, low: str, high: str) -> None:
    """The flywheel on bus 1 turns at its duty cycle (LOW), the one on bus 2 at its own (HIGH): their speeds are in
    the duty cycles' ratio, and far enough apart that neither is the other's."""
    slow, fast = spun.speeds[low], spun.speeds[high]
    assert slow > 0 and fast > 0, spun.speeds
    assert fast > 1.2 * slow, spun.speeds                              # distinct by more than 20%
    assert fast / slow == pytest.approx(HIGH / LOW, rel=0.15), spun.speeds


def test_two_sparks_with_one_id_on_two_buses_turn_their_own_flywheels(tmp_path):
    cfg = config(tmp_path, "canbus_probe_py")
    spun = spin(cfg, ["bus1", "bus2"])
    assert "scrimmage rev helper: loaded (python " in spun.console
    assert "REV helper failed" not in spun.console and "no longer simulated" not in spun.console
    assert_own_duty_cycles(spun, "bus1", "bus2")
    assert not [w for w in spun.warnings if "Scrimmage knows which" in w or "made it on" in w], spun.warnings


@pytest.fixture(scope="module")
def phoenix_run(tmp_path_factory) -> Spun:
    """The Phoenix probe: Talon FX 1 on bus 1 and on bus 2, each its own flywheel; Talon FX 2 bound without a bus."""
    tmp = tmp_path_factory.mktemp("canbus_phoenix")
    cfg = config(tmp, "canbus_probe_phoenix_py")
    # the CAN_S2 Talon FX 2 comes 10 loops into teleop: wait for the warning it brings as well as for the flywheels
    return spin(cfg, ["bus1", "bus2", "busless"], said="Scrimmage knows which")


def test_two_talons_with_one_id_on_two_buses_turn_their_own_flywheels(phoenix_run):
    assert_own_duty_cycles(phoenix_run, "bus1", "bus2")
    assert not [w for w in phoenix_run.warnings if "made it on" in w], phoenix_run.warnings


def test_a_busless_binding_of_an_id_on_two_buses_warns_with_the_fix(phoenix_run):
    """Talon FX 2 is on CAN_S1 and CAN_S2 and the config's binding names neither: the warning says to add @CAN_S1 or
    @CAN_S2. The robot makes the CAN_S2 one 10 loops into teleop, long after scrimmage has bound the binding to the one
    on CAN_S1 (teleop starts only once the session has started and stepped), so it keeps that one: the flywheel turns
    at bus 1's duty cycle. (Both made before scrimmage looks, left
    unbound, is tests/test_bridge_buses.py's.)"""
    said = [w for w in phoenix_run.warnings if "Scrimmage knows which" in w]
    assert len(said) == 1, phoenix_run.warnings
    assert "TalonFX:2" in said[0] and "@CAN_S1" in said[0] and "@CAN_S2" in said[0], said
    assert said[0].endswith("kept the one on CAN_S1"), said
    ratio = phoenix_run.speeds["busless"] / phoenix_run.speeds["bus1"]
    assert ratio == pytest.approx(AMBIGUOUS_LOW / LOW, rel=0.15), phoenix_run.speeds
