"""Stage the Windows installer's payload (what tools/installer/scrimmage.iss packs):

    out\\python\\         python.org's NuGet package "python" (the version and SHA-256 in python.txt): its tools\\ folder,
                        a complete CPython 3.13 for Windows x64
    out\\wheels\\         every wheel constraints.txt pins (downloaded for that Python, binary only), the lockstep wheel
                        built from app\\lockstep, and constraints.txt itself
    out\\app\\            the checkout-shaped source tree (APP_FILES: what the code reaches by path from the package)
    out\\postinstall.py  the install step the installer runs with out\\python

    python tools/installer/build.py [OUT] [--python-nuget FILE]     (OUT defaults to tools/installer/out)

Needs the internet (NuGet, PyPI); the installer built from it needs none."""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
NUGET = "https://api.nuget.org/v3-flatcontainer/python/{version}/python.{version}.nupkg"
# what goes into app\: every folder and file scrimmage reaches from its package by path (Path(__file__)...parent),
# plus the project files pip's editable install reads (tests/test_installer_tools.py checks the reaches)
APP_FILES = ("scrimmage", "examples", "configs", "scenarios", "docs", "lockstep", "freecad", "inventor/dist",
             "pyproject.toml", "LICENSE", "README.md")
_SKIP = ("__pycache__", ".pyc", ".egg-info")


def python_pin(path: Path = HERE / "python.txt") -> dict[str, str]:
    """python.txt's `version` and `sha256` lines."""
    pin = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            key, _, value = line.partition(" ")
            pin[key] = value.strip()
    return pin


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _fetch_python(cache: Path) -> Path:
    pin = python_pin()
    nupkg = cache / f"python.{pin['version']}.nupkg"
    if not (nupkg.is_file() and _sha256(nupkg) == pin["sha256"]):
        cache.mkdir(parents=True, exist_ok=True)
        part = nupkg.with_suffix(".part")
        print(f"downloading Python {pin['version']} from NuGet", flush=True)
        with urllib.request.urlopen(NUGET.format(version=pin["version"]), timeout=120) as r, open(part, "wb") as f:
            shutil.copyfileobj(r, f)
        got = _sha256(part)
        if got != pin["sha256"]:
            part.unlink()
            raise SystemExit(f"python.{pin['version']}.nupkg's SHA-256 is {got}, not python.txt's {pin['sha256']}")
        part.replace(nupkg)
    return nupkg


def _unpack_python(nupkg: Path, dest: Path) -> None:
    """The package's tools\\ folder as dest (NuGet zips percent-encode some names)."""
    with zipfile.ZipFile(nupkg) as z:
        for info in z.infolist():
            name = urllib.parse.unquote(info.filename)
            if not name.startswith("tools/") or name.endswith("/"):
                continue
            rel = Path(*name[len("tools/"):].split("/"))
            if rel.is_absolute() or ".." in rel.parts:
                raise SystemExit(f"{nupkg}: unexpected entry {info.filename}")
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, open(target, "wb") as f:
                shutil.copyfileobj(src, f)
    if not (dest / "python.exe").is_file():
        raise SystemExit(f"{nupkg} has no tools/python.exe")


def _app_files() -> list[Path]:
    """APP_FILES' files, relative to the repository: the ones git tracks (a checkout's build output, results and
    caches stay out), or every file when this isn't a git checkout (a source archive)."""
    try:
        listed = subprocess.run(["git", "ls-files", "-z", "--", *APP_FILES], cwd=REPO, capture_output=True,
                                check=True).stdout.decode("utf-8").split("\0")
        files = [Path(f) for f in listed if f and (REPO / f).is_file()]
    except (OSError, subprocess.CalledProcessError):
        files = []
        for entry in APP_FILES:
            p = REPO / entry
            found = [p] if p.is_file() else [f for f in p.rglob("*") if f.is_file()]
            files += [f.relative_to(REPO) for f in found]
    return [f for f in files if not any(s in part for part in f.parts for s in _SKIP)]


def _env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PYTHON")}
    env.update(PIP_DISABLE_PIP_VERSION_CHECK="1", PYTHONNOUSERSITE="1")
    return env


def _run(args: list[str]) -> None:
    print(">", subprocess.list2cmdline(args), flush=True)
    subprocess.run(args, check=True, env=_env(), stdin=subprocess.DEVNULL)


def stage(out: Path, python_nuget: Path | None = None) -> Path:
    """Stage out\\{python,wheels,app} and out\\postinstall.py (each replaced). Returns out."""
    out = Path(out).resolve()
    nupkg = Path(python_nuget) if python_nuget is not None else _fetch_python(out / "cache")
    for d in ("python", "wheels", "app"):
        shutil.rmtree(out / d, ignore_errors=True)
    _unpack_python(nupkg, out / "python")
    for rel in _app_files():
        (out / "app" / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / rel, out / "app" / rel)
    python = str(out / "python" / "python.exe")
    wheels = out / "wheels"
    _run([python, "-m", "pip", "download", "--only-binary", ":all:", "--no-deps", "--dest", str(wheels),
          "--requirement", str(HERE / "constraints.txt")])
    _run([python, "-m", "pip", "wheel", "--no-deps", "--wheel-dir", str(wheels), str(out / "app" / "lockstep")])
    shutil.copy2(HERE / "constraints.txt", wheels / "constraints.txt")
    shutil.copy2(HERE / "postinstall.py", out / "postinstall.py")
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Stage the Scrimmage Windows installer's payload.")
    p.add_argument("out", nargs="?", type=Path, default=HERE / "out")
    p.add_argument("--python-nuget", type=Path, help="a python.<version>.nupkg to use instead of downloading it")
    a = p.parse_args(argv)
    print(stage(a.out, a.python_nuget))
    return 0


if __name__ == "__main__":
    sys.exit(main())
