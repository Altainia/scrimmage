"""Install RobotPy 2027's beta, pinned in tools/robotpy2027.toml, and the lockstep extension built against it.

RobotPy numbers WPILib v2027.1-1.0-beta 2027.1.0b1; PyPI also has 2027.0.0a8.post1 builds that don't work with it, so
every RobotPy package is pinned to the beta (the robotpy meta package, which would pin them, isn't published for it).
The lockstep extension builds against the beta's HAL: a constraints file holds the build's HAL at the same version.

    python tools/robotpy_wheels.py install     # RobotPy 2027's beta and the lockstep extension
    python tools/robotpy_wheels.py lockstep    # only the lockstep extension (after it changes)

Each installs into the Python that runs it, so `<a robot project's python> tools/robotpy_wheels.py lockstep` installs
the extension there.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

LOCK = Path(__file__).resolve().parent / "robotpy2027.toml"
LOCKSTEP = Path(__file__).resolve().parent.parent / "lockstep"


def load_lock(path: Path = LOCK) -> dict:
    with open(path, "rb") as f:
        return tomllib.load(f)


def this_python() -> str:
    return f"{sys.version_info.major}.{sys.version_info.minor}"


def check_python(lock: dict, python: str) -> None:
    """SystemExit naming the Pythons the beta is built for, unless `python` ("3.13") is one."""
    if python not in lock["pythons"]:
        raise SystemExit(f"RobotPy's 2027 beta is built for Python {', '.join(lock['pythons'])}, not {python}")


def requirements(lock: dict) -> list[str]:
    """Every RobotPy package at the pinned version, then what they need that RobotPy doesn't build."""
    return [f"{name}=={lock['version']}" for name in lock["packages"]] + list(lock["pypi"])


def _run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=True, **kw)


def _pip(python: str) -> list[str]:
    uv = shutil.which("uv")
    if uv:
        return [uv, "pip", "install", "--python", python, "--no-cache"]
    return [python, "-m", "pip", "install", "--no-cache-dir"]


def install(lock: dict, python: str = sys.executable) -> None:
    """RobotPy 2027's beta into `python`, from PyPI, in one resolve."""
    check_python(lock, this_python())
    _run(_pip(python) + requirements(lock))


def install_lockstep(lock: dict, python: str = sys.executable) -> None:
    """The lockstep extension into `python`, built in isolation as usual, against the beta's HAL: the constraints
    file pins the RobotPy packages to the beta for the install and for the build (pip's build subprocess reads
    PIP_CONSTRAINT; uv takes --build-constraint)."""
    with tempfile.TemporaryDirectory() as tmp:
        cons = Path(tmp) / "robotpy-2027-constraints.txt"
        cons.write_text("".join(f"{name}=={lock['version']}\n" for name in lock["packages"]), encoding="utf-8")
        pip = _pip(python)
        if Path(pip[0]).stem == "uv":
            _run(pip + ["-c", str(cons), "--build-constraint", str(cons), str(LOCKSTEP)])
        else:
            _run(pip + [str(LOCKSTEP)], env={**os.environ, "PIP_CONSTRAINT": str(cons)})


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=("install", "lockstep"))
    a = ap.parse_args(argv)
    lock = load_lock()
    if a.command == "install":
        install(lock)
    install_lockstep(lock)
    print(json.dumps({"robotpy": lock["version"], "python": this_python()}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
