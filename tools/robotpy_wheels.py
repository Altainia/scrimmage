"""Install the RobotPy 2027 beta wheels pinned in tools/robotpy2027.toml.

RobotPy's 2027 beta isn't on PyPI yet; its CI builds the wheels. This downloads the pinned run's artifacts for this
platform and Python with the GitHub CLI into a cache folder (one per run, kept for the next install) and installs
every wheel from that folder only, so PyPI's same-numbered alpha 8 can't take their place. The lockstep extension
builds against those wheels' HAL, so it is installed from here too: pip finds the HAL in the cache, and passes the
folder on to the extension's isolated build.

    python tools/robotpy_wheels.py install [--dir DIR]    # RobotPy 2027's beta and the lockstep extension
    python tools/robotpy_wheels.py lockstep [--dir DIR]   # only the lockstep extension (after it changes)
    python tools/robotpy_wheels.py download [--dir DIR]   # download only

Each installs into the Python that runs it, so `<a robot project's python> tools/robotpy_wheels.py lockstep` installs
the extension there. The cache is SCRIMMAGE_WHEEL_CACHE if set, else the user's cache folder.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

LOCK = Path(__file__).resolve().parent / "robotpy2027.toml"
LOCKSTEP = Path(__file__).resolve().parent.parent / "lockstep"


def load_lock(path: Path = LOCK) -> dict:
    with open(path, "rb") as f:
        return tomllib.load(f)


def cache_dir(lock: dict) -> Path:
    """Where the pinned run's wheels are kept: <cache>/robotpy-2027/run-<run>, every platform's and Python's together
    (pip picks by the wheels' tags)."""
    base = os.environ.get("SCRIMMAGE_WHEEL_CACHE")
    if base:
        root = Path(base)
    elif sys.platform == "win32":
        root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "scrimmage" / "cache"
    else:
        root = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "scrimmage"
    return root / "robotpy-2027" / f"run-{lock['run']}"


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


def _gh(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    """A GitHub CLI command; without gh, or not signed in, one line on what to do rather than a traceback."""
    try:
        return _run(cmd, **kw)
    except FileNotFoundError:
        why = "the GitHub CLI (gh) isn't installed"
    except subprocess.CalledProcessError as e:
        last = (e.stderr or "").strip().splitlines()[-1:]
        why = f"gh failed ({last[0] if last else f'exit code {e.returncode}'})"
    raise SystemExit(f"Downloading RobotPy 2027's beta wheels needs the GitHub CLI signed in to any GitHub account: "
                     f"{why}. Install gh (https://cli.github.com), run `gh auth login`, or set GH_TOKEN; then "
                     "try again.")


def list_artifacts(lock: dict) -> list[str]:
    out = _gh(["gh", "api", "--paginate", f"repos/{lock['repo']}/actions/runs/{lock['run']}/artifacts",
               "--jq", ".artifacts[] | select(.expired | not) | .name"], capture_output=True, text=True).stdout
    return out.split()


def _marker(dest: Path, name: str) -> Path:
    return dest / f".{name}.wheels"      # the wheel file names an artifact brought: it is here, skip it next time


def _have(dest: Path, name: str) -> bool:
    """The artifact was downloaded and every wheel it brought is still there."""
    m = _marker(dest, name)
    return m.is_file() and all((dest / w).is_file() for w in m.read_text(encoding="utf-8").split())


def download(lock: dict, dest: Path, system: str, python: str) -> list[Path]:
    """This platform's artifacts' wheels, in `dest` itself (pip's --find-links doesn't look into subfolders): any
    artifact not downloaded before is fetched, after checking every one exists. Returns the wheel files."""
    want = artifacts_for(lock, system, python)
    todo = [n for n in want if not _have(dest, n)]
    if todo:
        have = set(list_artifacts(lock))
        missing = [n for n in todo if n not in have]
        if missing:
            raise SystemExit(f"mostrobotpy run {lock['run']} has no artifact {', '.join(missing)} (not built yet, or "
                             f"expired): pin a run that has it in {LOCK.name}")
    for name in todo:
        part = dest / ".download" / name
        shutil.rmtree(part, ignore_errors=True)
        _gh(["gh", "run", "download", str(lock["run"]), "-R", lock["repo"], "-n", name, "-D", str(part)])
        names = []
        for whl in sorted(part.rglob("*.whl")):
            shutil.move(str(whl), str(dest / whl.name))
            names.append(whl.name)
        shutil.rmtree(part, ignore_errors=True)
        _marker(dest, name).write_text("\n".join(names), encoding="utf-8")
    return sorted(dest / w for n in want for w in _marker(dest, n).read_text(encoding="utf-8").split())


def pip_args(wheel_dir: Path) -> list[str]:
    """Install options for the downloaded wheels: from `wheel_dir` only, replacing any same-numbered PyPI copy."""
    return ["--no-index", "--find-links", str(wheel_dir), "--force-reinstall", "--no-deps"]


def _pip(python: str) -> list[str]:
    uv = shutil.which("uv")
    if uv:
        return [uv, "pip", "install", "--python", python, "--no-cache"]
    return [python, "-m", "pip", "install", "--no-cache-dir"]


def install(lock: dict, dest: Path, python: str = sys.executable) -> None:
    """RobotPy 2027's beta into `python`: the wheels from `dest` only, then what they need from PyPI."""
    wheels = download(lock, dest, platform.system(), this_python())
    pip = _pip(python)
    args = pip_args(dest)
    if pip[1:2] == ["pip"] and Path(pip[0]).stem == "uv":   # uv spells it --reinstall
        args = ["--reinstall" if a == "--force-reinstall" else a for a in args]
    _run(pip + args + [str(w) for w in wheels])
    _run(pip + list(lock["pypi"]))


def constraints(dest: Path, wheels: list[Path]) -> Path:
    """A constraints file pinning each of `wheels` (this platform's and Python's) to its file in the cache. PyPI has
    its own 2027.0.0a8.post1 wheels, different builds with the same names, and pip prefers an index's copy over
    --find-links: this makes the downloaded ones the only choice."""
    lines = [f"{w.name.split('-')[0].replace('_', '-').lower()} @ {w.resolve().as_uri()}" for w in wheels]
    path = dest / f"constraints-{platform.system()}-{this_python()}.txt"
    path.write_text("\n".join(sorted(lines)) + "\n", encoding="utf-8")
    return path


def install_lockstep(lock: dict, dest: Path, python: str = sys.executable) -> None:
    """The lockstep extension into `python`, built in isolation as usual, against the downloaded RobotPy 2027 HAL:
    the constraints file pins every RobotPy package to its cached wheel, for the install and for the build (pip's
    build subprocess reads PIP_CONSTRAINT; uv takes --build-constraint)."""
    cons = constraints(dest, download(lock, dest, platform.system(), this_python()))
    pip = _pip(python)
    if Path(pip[0]).stem == "uv":
        _run(pip + ["-c", str(cons), "--build-constraint", str(cons), "--find-links", str(dest), str(LOCKSTEP)])
    else:
        _run(pip + ["--find-links", str(dest), str(LOCKSTEP)], env={**os.environ, "PIP_CONSTRAINT": str(cons)})


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=("install", "lockstep", "download"))
    ap.add_argument("--dir", type=Path, help="where the wheels are kept (default: the cache folder for this run)")
    a = ap.parse_args(argv)
    lock = load_lock()
    dest = a.dir or cache_dir(lock)
    dest.mkdir(parents=True, exist_ok=True)
    if a.command == "download":
        for w in download(lock, dest, platform.system(), this_python()):
            print(w)
        return 0
    if a.command == "install":
        install(lock, dest)
    install_lockstep(lock, dest)
    print(json.dumps({"run": lock["run"], "python": this_python(), "system": platform.system()}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
