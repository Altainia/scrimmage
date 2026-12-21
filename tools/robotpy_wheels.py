"""Install the RobotPy 2027 beta wheels pinned in tools/robotpy2027.toml.

RobotPy's 2027 beta isn't on PyPI yet; its CI builds the wheels. This downloads the pinned run's artifacts for this
platform and Python with the GitHub CLI and installs every wheel in them from that folder only, so PyPI's
same-numbered alpha 8 can't take their place.

    python tools/robotpy_wheels.py install [--dir DIR]   # download, then install into this Python
    python tools/robotpy_wheels.py download --dir DIR    # download only
"""

from __future__ import annotations

import argparse
import json
import platform
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

LOCK = Path(__file__).resolve().parent / "robotpy2027.toml"


def load_lock(path: Path = LOCK) -> dict:
    with open(path, "rb") as f:
        return tomllib.load(f)


def this_python() -> str:
    return f"{sys.version_info.major}.{sys.version_info.minor}"


def artifacts_for(lock: dict, system: str, python: str) -> list[str]:
    """The artifact names for `system` ("Linux", "Windows") and `python` ("3.13"); SystemExit if none are built."""
    if python not in lock["pythons"]:
        raise SystemExit(f"RobotPy's 2027 beta wheels are built for Python {', '.join(lock['pythons'])}, "
                         f"not {python}")
    names = lock["artifacts"].get(system)
    if names is None:
        raise SystemExit(f"RobotPy's 2027 beta wheels are built for {', '.join(lock['artifacts'])}, not {system}")
    return [n.format(py=python) for n in names]


def _run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=True, **kw)


def list_artifacts(lock: dict) -> list[str]:
    out = _run(["gh", "api", "--paginate", f"repos/{lock['repo']}/actions/runs/{lock['run']}/artifacts",
                "--jq", ".artifacts[] | select(.expired | not) | .name"], capture_output=True, text=True).stdout
    return out.split()


def download(lock: dict, dest: Path, system: str, python: str) -> list[Path]:
    """Download this platform's artifacts into `dest`; checks every one exists first. Returns the wheel files."""
    want = artifacts_for(lock, system, python)
    have = set(list_artifacts(lock))
    missing = [n for n in want if n not in have]
    if missing:
        raise SystemExit(f"mostrobotpy run {lock['run']} has no artifact {', '.join(missing)} (not built yet, or "
                         f"expired): pin a run that has it in {LOCK.name}")
    for name in want:
        _run(["gh", "run", "download", str(lock["run"]), "-R", lock["repo"], "-n", name, "-D", str(dest / name)])
    return sorted(dest.rglob("*.whl"))


def pip_args(wheel_dir: Path) -> list[str]:
    """Install options for the downloaded wheels: from `wheel_dir` only, replacing any same-numbered PyPI copy."""
    return ["--no-index", "--find-links", str(wheel_dir), "--force-reinstall", "--no-deps"]


def _pip(python: str) -> list[str]:
    uv = shutil.which("uv")
    if uv:
        return [uv, "pip", "install", "--python", python, "--no-cache"]
    return [python, "-m", "pip", "install", "--no-cache-dir"]


def install(lock: dict, dest: Path, python: str = sys.executable) -> None:
    wheels = download(lock, dest, platform.system(), this_python())
    pip = _pip(python)
    args = pip_args(dest)
    if pip[1:2] == ["pip"] and Path(pip[0]).stem == "uv":   # uv spells it --reinstall
        args = ["--reinstall" if a == "--force-reinstall" else a for a in args]
    for whl in wheels:   # the wheels sit in one folder per artifact: point --find-links at each
        args += ["--find-links", str(whl.parent)]
    _run(pip + args + [str(w) for w in wheels])
    _run(pip + list(lock["pypi"]))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=("install", "download"))
    ap.add_argument("--dir", type=Path, help="where the wheels go (default: a temporary folder for install)")
    a = ap.parse_args(argv)
    lock = load_lock()
    if a.command == "download":
        if a.dir is None:
            ap.error("download needs --dir")
        for w in download(lock, a.dir, platform.system(), this_python()):
            print(w)
        return 0
    if a.dir is not None:
        install(lock, a.dir)
    else:
        with tempfile.TemporaryDirectory() as d:
            install(lock, Path(d))
    print(json.dumps({"run": lock["run"], "python": this_python(), "system": platform.system()}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
