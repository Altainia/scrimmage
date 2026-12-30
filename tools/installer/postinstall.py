"""The Windows installer's install step, run by the installed Python (`{app}\\python\\python.exe {app}\\postinstall.py`):

    install --root DIR --components scrimmage[,robot][,inventor] --documents DIR [--plugins-to DIR] [--key NAME]
            [--log FILE]
    uninstall --root DIR [--plugins-to DIR] [--key NAME]
    status --root DIR [--plugins-to DIR]
    modify --root DIR --add PARTS --remove PARTS [--documents DIR] [--plugins-to DIR] [--key NAME] [--log FILE]

install: pip, offline (`--no-index --find-links root\\wheels`, pinned by root\\wheels\\constraints.txt), installs
`root\\app` editable with the extras mcp,cad,bench plus matplotlib, and with robot also robotpy,nt, RobotPy 2027 (every
package root\\app\\tools\\robotpy2027.toml pins), the lockstep wheel and every vendor library robotcode recognizes that
has a WPILib 2027 release (WAITING_VENDORS don't yet). Then it marks root\\app as an installed copy
(INSTALLED_BY_SETUP), copies root\\app\\examples to documents\\Scrimmage\\examples when that isn't there yet, installs
the Inventor add-in (taking it over from the Inventor-only installer: its Apps-list entry `--key`, default
ScrimmageInventor, is removed when it names the same bundle) or, without inventor, removes this Scrimmage's add-in, and
deletes root\\wheels.
Exit 0 when done; 1 when it failed (pip's last log lines and the log's path on stderr; root\\wheels is kept); 2 when
Scrimmage is installed but installing the Inventor add-in failed; 3 when Scrimmage is installed but removing its add-in
(inventor unticked on an update) failed (for 2 and 3, the reason and what to do on stderr, e.g. Inventor is running).

uninstall: removes the add-in bundle only when its Contents\\settings.json names this Scrimmage
(root\\python\\Scripts\\scrimmage.exe); someone else's add-in is left alone.

status: prints the installed parts on one line, comma-separated in the order robot,inventor (an empty line when
neither), read from the computer: robot is a scrimmage_lockstep-*.dist-info in root\\python\\Lib\\site-packages, inventor
is an add-in bundle in the plugins folder that names this Scrimmage. Exit 0; exit 1 with a message on stderr when the
install is broken (root\\python\\python.exe, root\\app or root\\app\\INSTALLED_BY_SETUP is missing).

modify: PARTS is a comma list of robot and inventor, possibly empty. It refuses a broken install (the same check as
status; the message says to choose Repair) and appends to the log (default root\\install.log) under a "Scrimmage modify"
line. Adding robot runs the same pip arguments as install with robot (robot_install_args), then deletes root\\wheels
(pip failing, or the lockstep wheel or RobotPy's list missing, is exit 1: choose Repair; root\\wheels is kept); adding
inventor installs the add-in, removing it removes this Scrimmage's add-in (only one naming this Scrimmage).
--documents is accepted and unused (nothing to copy). Removing robot runs the hidden `robot-walk --root DIR` through
root's own Python (the installed distributions reachable from the Robot roots but not from the base roots, as JSON),
then pip uninstall -y those and pip check; either failing is exit 1 (choose Repair). Exit 0 done, 1 failed, 2 the
Inventor add-in install failed, 3 its removal failed.

Standard library only: it runs before Scrimmage is installed. Its messages are the installer's (English)."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

MARKER = "INSTALLED_BY_SETUP"          # scrimmage/installed.py's MARKER
EXTRAS = "mcp,cad,bench"
ROBOT_EXTRAS = "robotpy,nt"
# robotcode._PIP_VENDORS names -> their PyPI distribution, where they differ
PYPI_NAMES = {"pathplannerlib": "robotpy-pathplannerlib"}
# the vendor libraries installed with Robot code (Commands v2 is RobotPy's own, in the lock file)
ROBOT_PACKAGES: tuple[str, ...] = ("robotpy-rev", "phoenix6", "robotpy-navx")
# vendors robotcode recognizes whose WPILib 2027 release isn't out (their tests skip by name): each moves to
# ROBOT_PACKAGES, and constraints.txt gains its pins, when it is
WAITING_VENDORS = ("photonlibpy", "robotpy-pathplannerlib", "libgrapplefrc-py")
ROBOTPY_LOCK = ("tools", "robotpy2027.toml")   # in root\app: the RobotPy packages and their version
LOCKSTEP_WHEELS = "scrimmage_lockstep-*.whl"
DEFAULT_KEY = "ScrimmageInventor"      # the Inventor-only installer's Apps-list entry
BUNDLE = "Scrimmage.bundle"
SETTINGS = "settings.json"
LOG_LINES = 20

# run by the installed Python as `python -c INVENTOR_SCRIPT install|uninstall <plugins folder> <apps key>`
INVENTOR_SCRIPT = '''
import sys
from pathlib import Path
from scrimmage import inventor_tools as t
action, to, key = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
try:
    if action == "install":
        bundle = t.install(to=to)
        t._remove_apps_entry(key, bundle)
        print(f"Installed the Inventor add-in in {bundle}. Restart Inventor to see Send to Scrimmage.")
    else:
        t.uninstall(to=to, key=key)
        print(f"Removed the Inventor add-in from {to}.")
except (t.InventorError, OSError) as e:
    print(e, file=sys.stderr)
    sys.exit(2)
'''


def robotpy_packages(app: Path) -> list[str]:
    """RobotPy 2027's packages as name==version, from app's tools\\robotpy2027.toml (tools/robotpy_wheels.py's lock)."""
    lock = tomllib.loads(app.joinpath(*ROBOTPY_LOCK).read_text(encoding="utf-8"))
    return [f"{name}=={lock['version']}" for name in lock["packages"]]


def _python(root: Path) -> Path:
    return root / "python" / "python.exe"


def _scrimmage(root: Path) -> Path:
    return root / "python" / "Scripts" / "scrimmage.exe"


def _plugins_dir() -> Path:
    appdata = os.environ.get("APPDATA")
    return (Path(appdata) if appdata else Path.home() / "AppData" / "Roaming") / "Autodesk" / "ApplicationPlugins"


def _env() -> dict[str, str]:
    """The environment for the installed Python: no PYTHONPATH/PYTHONHOME or pip settings of the user's own Python
    (pip config files ignored too), no user site-packages."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("PIP_", "PYTHON"))}
    env.update(PIP_CONFIG_FILE=os.devnull, PIP_NO_INPUT="1", PIP_DISABLE_PIP_VERSION_CHECK="1",
               PYTHONNOUSERSITE="1", PYTHONIOENCODING="utf-8")
    return env


def _run_pip(root: Path, args: list[str], log: Path) -> int:
    with open(log, "a", encoding="utf-8", errors="replace") as f:
        f.write(f"> pip {subprocess.list2cmdline(args)}\n")
        f.flush()
        return subprocess.run([str(_python(root)), "-m", "pip", *args], stdout=f, stderr=subprocess.STDOUT,
                              stdin=subprocess.DEVNULL, env=_env()).returncode


def _run_inventor(root: Path, action: str, plugins_to: Path, key: str, log: Path) -> int:
    """`scrimmage inventor install|uninstall` through the installed Scrimmage (inventor_tools), so the add-in's
    settings.json names root\\python\\Scripts\\scrimmage.exe."""
    if not _python(root).is_file():
        print(f"{_python(root)} is missing.", file=sys.stderr)
        return 1
    r = subprocess.run([str(_python(root)), "-c", INVENTOR_SCRIPT, action, str(plugins_to), key],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
                       env=_env())
    with open(log, "a", encoding="utf-8", errors="replace") as f:
        f.write(f"> inventor {action} {plugins_to} {key}\n{r.stdout}{r.stderr}")
    if r.stdout:
        print(r.stdout, end="")
    if r.stderr:
        print(r.stderr, end="", file=sys.stderr)
    return r.returncode


def _same_file(a: str | Path, b: str | Path) -> bool:
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def _ours(root: Path, bundle: Path) -> bool:
    """The add-in bundle names this Scrimmage (the one the full installer put in root)."""
    try:
        named = json.loads((bundle / "Contents" / SETTINGS).read_text(encoding="utf-8")).get("scrimmage")
    except (OSError, ValueError, AttributeError):
        return False
    return isinstance(named, str) and bool(named) and _same_file(named, _scrimmage(root))


def _uninstall_rule(root: Path, plugins_to: Path, key: str, log: Path) -> int:
    bundle = plugins_to / BUNDLE
    if not bundle.is_dir() or not _ours(root, bundle):
        return 0
    return _run_inventor(root, "uninstall", plugins_to, key, log)


def _tail(log: Path) -> str:
    try:
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    return "\n".join(lines[-LOG_LINES:])


DOCUMENTS_FOLDERS = ("examples", "scenarios", "configs")   # copied to Documents\Scrimmage for students to change


def _copy_to_documents(root: Path, documents: Path) -> None:
    """Copy each of app\\'s DOCUMENTS_FOLDERS to Documents\\Scrimmage when it isn't there yet (a first install, or an
    update from a version that copied fewer): one already there is the student's and is never touched. They go side by
    side because the scenarios name ../configs and the configs ../examples."""
    for name in DOCUMENTS_FOLDERS:
        source, dest = root / "app" / name, documents / "Scrimmage" / name
        if dest.exists() or not source.is_dir():
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.parent / f".{name}.new"
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.copytree(source, tmp)
        tmp.rename(dest)


def robot_install_args(root: Path, robot: bool = True) -> list[str]:
    """pip's arguments for installing root\\app (install and modify share them) with EXTRAS and, with robot, ROBOT_EXTRAS,
    the lockstep wheel, RobotPy 2027 and the vendor libraries. ValueError (the message to show) when a file it needs is
    missing."""
    wheels, app = root / "wheels", root / "app"
    extras = EXTRAS + ("," + ROBOT_EXTRAS if robot else "")
    args = ["install", "--no-index", "--find-links", str(wheels), "--constraint", str(wheels / "constraints.txt"),
            "--no-warn-script-location", "-e", f"{app}[{extras}]", "matplotlib"]
    if robot:
        lockstep = sorted(wheels.glob(LOCKSTEP_WHEELS))
        if not lockstep:
            raise ValueError(f"The lockstep wheel ({LOCKSTEP_WHEELS}) is missing from {wheels}.")
        try:
            robotpy = robotpy_packages(app)
        except (OSError, tomllib.TOMLDecodeError, KeyError) as e:
            raise ValueError(f"RobotPy's package list ({app.joinpath(*ROBOTPY_LOCK)}) can't be read: {e}") from e
        args += [str(lockstep[-1]), *robotpy, *ROBOT_PACKAGES]
    return args


def _install(a) -> int:
    root = Path(os.path.abspath(a.root))
    components = {c.strip() for c in a.components.split(",") if c.strip()}
    unknown = components - {"scrimmage", "robot", "inventor"}
    if "scrimmage" not in components or unknown:
        print(f"--components must name scrimmage, and only scrimmage, robot and inventor: {a.components}",
              file=sys.stderr)
        return 1
    log = Path(os.path.abspath(a.log)) if a.log else root / "install.log"
    plugins_to = Path(os.path.abspath(a.plugins_to)) if a.plugins_to else _plugins_dir()
    wheels, app = root / "wheels", root / "app"
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(f"Scrimmage install into {root}: {','.join(sorted(components))}\n", encoding="utf-8")
        try:
            args = robot_install_args(root, robot="robot" in components)
        except ValueError as e:
            print(e, file=sys.stderr)
            return 1
        if _run_pip(root, args, log) != 0:
            print("Installing Scrimmage's Python packages failed. The last lines of the log:\n"
                  f"{_tail(log)}\n\nThe whole log: {log}", file=sys.stderr)
            return 1
        (app / MARKER).write_text("Installed by the Scrimmage installer (ScrimmageSetup).\n", encoding="utf-8")
        _copy_to_documents(root, Path(os.path.abspath(a.documents)))
        if "inventor" in components:
            addin = _run_inventor(root, "install", plugins_to, a.key, log)
        else:
            addin = _uninstall_rule(root, plugins_to, a.key, log)
        shutil.rmtree(wheels, ignore_errors=True)
    except OSError as e:
        print(f"Installing Scrimmage failed: {e}. The log: {log}", file=sys.stderr)
        return 1
    if addin != 0 and "inventor" in components:
        print("Scrimmage is installed, but the Inventor add-in step didn't finish (above). Close Inventor, then in "
              "the Scrimmage terminal run: scrimmage inventor install", file=sys.stderr)
        return 2
    if addin != 0:
        print("Scrimmage is installed, but removing its Inventor add-in didn't finish (above). Close Inventor, then "
              "run the Scrimmage installer again, or in the Scrimmage terminal run: scrimmage inventor uninstall",
              file=sys.stderr)
        return 3
    return 0


def _broken(root: Path) -> str | None:
    """A message naming what an installed Scrimmage in root is missing (python.exe, app or its marker), or None."""
    for path in (_python(root), root / "app", root / "app" / MARKER):
        if not path.exists():
            return f"{path} is missing, so Scrimmage in {root} is broken."
    return None


def installed_parts(root: Path, plugins_to: Path) -> list[str]:
    """The optional parts the computer really has, in the order robot, inventor."""
    parts = []
    if any((root / "python" / "Lib" / "site-packages").glob("scrimmage_lockstep-*.dist-info")):
        parts.append("robot")
    bundle = plugins_to / BUNDLE
    if bundle.is_dir() and _ours(root, bundle):
        parts.append("inventor")
    return parts


def _status(a) -> int:
    root = Path(os.path.abspath(a.root))
    problem = _broken(root)
    if problem:
        print(problem, file=sys.stderr)
        return 1
    plugins_to = Path(os.path.abspath(a.plugins_to)) if a.plugins_to else _plugins_dir()
    print(",".join(installed_parts(root, plugins_to)))
    return 0


PARTS = ("robot", "inventor")


def _parts(text: str) -> set[str]:
    return {p.strip() for p in text.split(",") if p.strip()}


def _canon(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def robot_only(dists: dict[str, list[str]], provides_extras: dict[str, list[str]], base_roots: list[str],
               robot_roots: list[str]) -> list[str]:
    """The installed distributions (sorted canonical names) reachable from robot_roots but not from base_roots.
    dists maps a canonical name to its Requires-Dist strings, provides_extras to its Provides-Extra names. A root or
    requirement may carry extras (`scrimmage[nt]`) and a marker: the requirements applying under those extras are
    followed. A root of a robot_roots entry with extras counts only the requirements that exist because of them (so
    `scrimmage[robotpy,nt]` doesn't reach scrimmage's base requirements, nor scrimmage). Names not installed are skipped.
    pip's vendored packaging does the parsing and marker evaluation (imported here: pip is the installed Python's)."""
    from pip._vendor.packaging.requirements import Requirement

    def applies(req, extra: str) -> bool:
        return req.marker is None or req.marker.evaluate({"extra": extra})

    def children(name: str, extras: frozenset[str], extra_only: bool):
        if name in provides_extras:
            extras = extras & {_canon(e) for e in provides_extras[name]}
        for text in dists[name]:
            req = Requirement(text)
            under = [e for e in extras if applies(req, e)]
            if extra_only:
                if under and not applies(req, ""):
                    yield req
            elif under or applies(req, ""):
                yield req

    def reach(roots: list[str], extra_only: bool) -> set[str]:
        seen: set[tuple[str, frozenset[str]]] = set()
        todo = []
        for root in roots:
            req = Requirement(root)
            todo.append((_canon(req.name), frozenset(_canon(e) for e in req.extras), extra_only and bool(req.extras)))
        names: set[str] = set()
        while todo:
            name, extras, only = todo.pop()
            if name not in dists or (name, extras) in seen:
                continue
            seen.add((name, extras))
            names.add(name)
            for req in children(name, extras, only):
                todo.append((_canon(req.name), frozenset(_canon(e) for e in req.extras), False))
        return names

    return sorted(reach(robot_roots, True) - reach(base_roots, False))


def _installed_dists() -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """(canonical name -> Requires-Dist strings, canonical name -> Provides-Extra names) of the running Python."""
    import importlib.metadata as md
    dists: dict[str, list[str]] = {}
    extras: dict[str, list[str]] = {}
    for d in md.distributions():
        name = d.metadata["Name"]
        if name:
            dists[_canon(name)] = list(d.requires or [])
            extras[_canon(name)] = d.metadata.get_all("Provides-Extra") or []
    return dists, extras


def _robot_roots(root: Path) -> tuple[list[str], list[str]]:
    """(base roots, robot roots): what a fresh install without Robot code installs, and what Robot code adds."""
    base = [f"scrimmage[{EXTRAS}]", "matplotlib", "pip", "setuptools", "wheel"]
    names = [re.split(r"[=<>!~\s\[;]", p, maxsplit=1)[0] for p in robotpy_packages(root / "app")]
    return base, [f"scrimmage[{ROBOT_EXTRAS}]", "scrimmage-lockstep", *names, *ROBOT_PACKAGES]


def _robot_walk_cmd(a) -> int:
    """Hidden subcommand, run by root's own Python: print the JSON list of distributions only Robot code needs."""
    try:
        dists, extras = _installed_dists()
        base, robot = _robot_roots(Path(os.path.abspath(a.root)))
        print(json.dumps(robot_only(dists, extras, base, robot)))
    except Exception as e:  # any failure is reported, not a traceback
        print(f"{type(e).__name__}: {e}", file=sys.stderr)
        return 1
    return 0


def _robot_walk(root: Path, log: Path) -> list[str]:
    """The names to uninstall to remove Robot code, from `root\\python\\python.exe postinstall.py robot-walk`.
    ValueError (the message to show) when that fails."""
    if not _python(root).is_file():
        raise ValueError(f"{_python(root)} is missing.")
    r = subprocess.run([str(_python(root)), "-I", str(Path(__file__).resolve()), "robot-walk", "--root", str(root)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
                       env=_env())
    with open(log, "a", encoding="utf-8", errors="replace") as f:
        f.write(f"> robot-walk\n{r.stdout}{r.stderr}")
    try:
        names = json.loads(r.stdout)
    except ValueError:
        names = None
    if r.returncode != 0 or not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise ValueError(f"Working out which packages only Robot code needs failed: {r.stderr.strip() or r.stdout.strip()}")
    return names


def _modify(a) -> int:
    root = Path(os.path.abspath(a.root))
    add, remove = _parts(a.add), _parts(a.remove)
    if (add | remove) - set(PARTS) or add & remove:
        print(f"--add and --remove must name robot and inventor, each at most once: add {a.add!r}, remove "
              f"{a.remove!r}", file=sys.stderr)
        return 1
    problem = _broken(root)
    if problem:
        print(f"{problem} Run the installer again and choose Repair.", file=sys.stderr)
        return 1
    log = Path(os.path.abspath(a.log)) if a.log else root / "install.log"
    plugins_to = Path(os.path.abspath(a.plugins_to)) if a.plugins_to else _plugins_dir()
    addin = 0
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, "a", encoding="utf-8") as f:
            f.write(f"Scrimmage modify in {root}: add {','.join(sorted(add)) or '-'}, "
                    f"remove {','.join(sorted(remove)) or '-'}\n")
        if "robot" in remove:
            try:
                names = _robot_walk(root, log)
            except ValueError as e:
                print(f"{e}\nRemoving Robot code failed. Run the installer again and choose Repair. The log: {log}",
                      file=sys.stderr)
                return 1
            if (names and _run_pip(root, ["uninstall", "-y", *names], log) != 0) or _run_pip(root, ["check"], log) != 0:
                print("Removing Robot code failed. Run the installer again and choose Repair. The last lines of the "
                      f"log:\n{_tail(log)}\n\nThe whole log: {log}", file=sys.stderr)
                return 1
        if "robot" in add:
            try:
                args = robot_install_args(root)
            except ValueError as e:
                print(f"{e}\nAdding Robot code failed. Run the installer again and choose Repair.", file=sys.stderr)
                return 1
            if _run_pip(root, args, log) != 0:
                print("Adding Robot code failed. Run the installer again and choose Repair. The last lines of the "
                      f"log:\n{_tail(log)}\n\nThe whole log: {log}", file=sys.stderr)
                return 1
            shutil.rmtree(root / "wheels", ignore_errors=True)
        if "inventor" in add:
            addin = 2 if _run_inventor(root, "install", plugins_to, a.key, log) != 0 else 0
        elif "inventor" in remove:
            addin = 3 if _uninstall_rule(root, plugins_to, a.key, log) != 0 else 0
    except OSError as e:
        print(f"Changing Scrimmage's parts failed: {e}. The log: {log}", file=sys.stderr)
        return 1
    if addin == 2:
        print("The Inventor add-in step didn't finish (above). Close Inventor, then in the Scrimmage terminal run: "
              "scrimmage inventor install", file=sys.stderr)
    elif addin == 3:
        print("Removing the Inventor add-in didn't finish (above). Close Inventor, then run the Scrimmage installer "
              "again, or in the Scrimmage terminal run: scrimmage inventor uninstall", file=sys.stderr)
    return addin


def _uninstall(a) -> int:
    root = Path(os.path.abspath(a.root))
    plugins_to = Path(os.path.abspath(a.plugins_to)) if a.plugins_to else _plugins_dir()
    # no log file: the uninstaller removes root afterwards, and a file it didn't install would keep the folder
    return 0 if _uninstall_rule(root, plugins_to, a.key, Path(os.devnull)) == 0 else 1


def main(argv: list[str] | None = None) -> int:
    # what it prints holds paths with the user's name; through a pipe the default is the ANSI code page, and a name
    # outside it must not fail the install
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    p = argparse.ArgumentParser(prog="postinstall.py", description="The Scrimmage installer's install step.")
    sub = p.add_subparsers(dest="command", required=True)
    i = sub.add_parser("install")
    i.add_argument("--root", required=True, help="the install folder (holding python, app and wheels)")
    i.add_argument("--components", required=True, help="scrimmage[,robot][,inventor]")
    i.add_argument("--documents", required=True, help="the Documents folder (examples go to <it>\\Scrimmage)")
    i.add_argument("--plugins-to", help="Inventor's ApplicationPlugins folder (default: in %%APPDATA%%)")
    i.add_argument("--key", default=DEFAULT_KEY, help="the Inventor-only installer's Apps-list entry to take over")
    i.add_argument("--log", help="the install log (default: <root>\\install.log)")
    u = sub.add_parser("uninstall")
    u.add_argument("--root", required=True)
    u.add_argument("--plugins-to")
    u.add_argument("--key", default=DEFAULT_KEY)
    t = sub.add_parser("status")
    t.add_argument("--root", required=True)
    t.add_argument("--plugins-to")
    m = sub.add_parser("modify")
    m.add_argument("--root", required=True)
    m.add_argument("--add", default="", help="comma list of robot, inventor (may be empty)")
    m.add_argument("--remove", default="", help="comma list of robot, inventor (may be empty)")
    m.add_argument("--documents", help="accepted for the installer's uniform command line; unused")
    m.add_argument("--plugins-to")
    m.add_argument("--key", default=DEFAULT_KEY)
    m.add_argument("--log", help="the log to append to (default: <root>\\install.log)")
    w = sub.add_parser("robot-walk")   # internal: _modify runs it with root's Python
    w.add_argument("--root", required=True)
    a = p.parse_args(argv)
    return {"install": _install, "uninstall": _uninstall, "status": _status, "modify": _modify,
            "robot-walk": _robot_walk_cmd}[a.command](a)


if __name__ == "__main__":
    sys.exit(main())
