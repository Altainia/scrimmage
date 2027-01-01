"""The RobotPy launch helper that moves a robot program's NetworkTables server to its simulation's own address
(serve.py, run by the robot's Python, not imported by scrimmage)."""

from __future__ import annotations

from pathlib import Path

SERVE = Path(__file__).resolve().parent / "serve.py"
NT_PORT = 5810
NT_PORT_ENV = "SCRIMMAGE_NT_PORT"   # serve.py's: the port, when the config's [telemetry] nt_port isn't 5810


def wrappable(command: list[str]) -> bool:
    """Is `command` `<python> -m robotpy ...`, which wrap() can launch through the helper?"""
    return len(command) >= 3 and command[1:3] == ["-m", "robotpy"]


def wrap(command: list[str]) -> list[str]:
    """`<python> -m robotpy ...` as `<python> <serve.py> -m robotpy ...`; any other command as it is."""
    if not wrappable(command):
        return list(command)
    return [command[0], str(SERVE), *command[1:]]
