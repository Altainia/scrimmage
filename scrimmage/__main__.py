"""scrimmage serve CONFIG [...]   |   scrimmage run SCENARIO [...]"""

from __future__ import annotations

import argparse
import asyncio
import dataclasses
import errno
import logging
import math
import os
import re
import signal
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

from .bindings import binds_rev
from .bridge import Bridge, robot_language
from .config import SIM_MODES, ConfigError, build_world, load_config, set_sim_mode, sim_mode_unused
from .driverstation import real_ds_line, real_ds_report
from . import i18n
from .i18n import languages
from .lockstep import DEFAULT_STEP, parse_speed
from .robot_process import RobotProcess
from .scenario import ScenarioError, load_scenario, runs_folder, validate
from .scenario_runner import REAL_DS_REFUSED, UNSET, run_scenario
from .settings import SYSTEMS, set_language_override, set_override
from . import tomltext


SIM_MODE_HELP = ("fast: set SCRIMMAGE_MODE=fast for the robot program (overrides [robot_program] sim_mode); "
                 "bindings are unchanged, and the robot code must check Scrimmage.fastMode()")
# serve --real-ds without --launch: the robot program is started by hand, so it needs the DS socket line itself
REAL_DS_HAND_START = ("the FRC Driver Station drives this robot: start the robot program listening for it\n"
                      "  RobotPy: add --ds-socket after sim (python -m robotpy sim --ds-socket --ws-client)\n"
                      "  Java: add wpi.sim.addDriverstation() to build.gradle (under scrimmage's init script, set "
                      "SCRIMMAGE_DS_SOCKET=1 instead)")


def default_jobs() -> int:
    """How many scenarios `scrimmage run` runs at once by default: half this computer's cores, at least 1."""
    return max(1, (os.cpu_count() or 2) // 2)


def _jobs(text: str) -> int:
    try:
        n = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a whole number: {text!r}") from None
    if n < 1:
        raise argparse.ArgumentTypeError(f"must be at least 1, not {n}")
    return n


_GLOBAL_ARGS: list[str] = []   # this run's --units / --language, for the scenario runs it starts (_run_parallel)


def _speed(text: str) -> float | None:
    try:
        return parse_speed(text)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from None


def _port(text: str) -> int:
    try:
        n = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a port number: {text!r}") from None
    if not 0 <= n <= 65535:
        raise argparse.ArgumentTypeError(f"port must be 0-65535, not {n}")
    return n


WSAEACCES = 10013   # Windows socket error: the port is held exclusively by another program, or reserved
GLOBAL = ("--units", "--language")


def _leading(argv: list[str]) -> tuple[dict[str, str], list[str]]:
    """The global `--units X` and `--language X` (or `--units=X`) before the command, in either order, and the
    rest: taken off first, so that `scrimmage --units metric measure ...` still reaches measure's own parser."""
    found: dict[str, str] = {}
    while argv:
        if argv[0] in GLOBAL and len(argv) > 1:
            found[argv[0]], argv = argv[1], argv[2:]
        elif argv[0].split("=", 1)[0] in GLOBAL and "=" in argv[0]:
            name, value = argv[0].split("=", 1)
            found[name], argv = value, argv[1:]
        else:
            break
    return found, argv


FAILURE_FILE_ENV = "SCRIMMAGE_FAILURE_FILE"
FAILURE_LINES = 40


class _StderrTail:
    """sys.stderr, also keeping its last FAILURE_LINES lines (for $SCRIMMAGE_FAILURE_FILE)."""

    def __init__(self, stream):
        self._stream, self._lines, self._part = stream, [], ""

    def write(self, text: str) -> int:
        self.keep(text)
        return self._stream.write(text)

    def keep(self, text: str) -> None:
        *done, self._part = (self._part + text).split("\n")
        self._lines = (self._lines + done)[-FAILURE_LINES:]

    def text(self) -> str:
        lines = self._lines + ([self._part] if self._part else [])
        return "\n".join(lines[-FAILURE_LINES:]) + "\n"

    def __getattr__(self, name):
        return getattr(self._stream, name)


def main(argv: list[str] | None = None) -> None:
    """The command line. With $SCRIMMAGE_FAILURE_FILE set (by a program that starts scrimmage in a console window that
    closes when it ends: the Inventor add-in's Send to Scrimmage, #300), the end of what it printed on stderr is also
    written to that file when it stops with an error, so that program can show why. The variable is taken out of the
    environment first: what scrimmage starts never writes it."""
    failure = os.environ.pop(FAILURE_FILE_ENV, None)
    if not failure or sys.stderr is None:      # None: pythonw, nothing to keep
        return _main(argv)
    tail = sys.stderr = _StderrTail(sys.stderr)
    failed = True
    try:
        _main(argv)
        failed = False
    except SystemExit as e:
        failed = e.code not in (0, None)
        if isinstance(e.code, str):
            tail.keep(e.code + "\n")            # Python prints it after this, past the tail
        raise
    except KeyboardInterrupt:                   # stopped, not failed
        failed = False
        raise
    except BaseException:
        import traceback
        tail.keep(traceback.format_exc())       # Python prints it after this, past the tail
        raise
    finally:
        sys.stderr = tail._stream
        if failed:
            try:
                Path(failure).write_text(tail.text(), encoding="utf-8", errors="replace")
            except Exception:                   # noqa: BLE001  (never in place of the real exit)
                pass


def _main(argv: list[str] | None = None) -> None:
    for stream in (sys.stdout, sys.stderr):  # Windows pipes use the code page: print what it can't show as "?"
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    if sys.flags.no_user_site:
        # started with -s (the installer's Scrimmage shortcut): what Scrimmage starts keeps user-site packages out too
        os.environ["PYTHONNOUSERSITE"] = "1"
    ap = argparse.ArgumentParser(prog="scrimmage", description="Simulate a WPILib robot program in a MuJoCo world.")
    from . import __version__
    ap.add_argument("--version", action="version", version=f"scrimmage {__version__}")
    ap.add_argument("--units", choices=SYSTEMS,
                    help="show values in imperial or metric units for this run (default: the Units setting, which "
                         "the editor's Settings menu sets)")
    ap.add_argument("--language", choices=list(languages()),
                    help="show the web app (`edit`, `serve`) and the reports it writes in this language for this run "
                         "(default: the Language setting, which the editor's Settings menu sets); what the other "
                         "commands print and the files they write stay American English")
    sub = ap.add_subparsers(dest="command", required=True)

    sp = sub.add_parser("serve", help="run the world for a robot program you drive yourself (WPILib sim GUI)")
    sp.add_argument("config", type=Path, help="robot config TOML (model, device bindings, [robot_program])")
    sp.add_argument("--launch", action="store_true", help="start the robot program from [robot_program]")
    sp.add_argument("--viewer", action="store_true", help="open the MuJoCo 3D viewer")
    sp.add_argument("--speed", type=_speed, default=1.0,
                    help='real-time factor, or "max" (needs the lockstep extension unless 1; default 1)')
    sp.add_argument("--step", type=float, help=f"lockstep step in seconds (default: [lockstep] step, else {DEFAULT_STEP})")
    sp.add_argument("--sim-mode", choices=SIM_MODES, help=SIM_MODE_HELP)
    sp.add_argument("--log", type=Path, help="write a CSV of ground truth, odometry, motor commands and currents")
    sp.add_argument("--host", default="localhost")
    sp.add_argument("--port", type=int, default=3300)
    sp.add_argument("--no-nt", action="store_true", help="don't use NetworkTables")
    sp.add_argument("--real-ds", action=argparse.BooleanOptionalAction, default=None,
                    help="the FRC Driver Station app drives the robot, or not with --no-real-ds (default: the "
                         "config's [driver_station] real)")
    sp.add_argument("-v", "--verbose", action="store_true")

    rp = sub.add_parser("run", help="run scenario files and write a report for each (exit 0 all passed, 1 one failed, "
                                    "2 one couldn't run)")
    rp.add_argument("scenario", type=Path, nargs="+",
                    help="scenario files, several at once (see -j); each prints its result when it finishes")
    rp.add_argument("-j", "--jobs", type=_jobs, default=None,
                    help=f"with several scenarios, how many run at once (default: half this computer's cores, "
                         f"{default_jobs()} here; 1 runs them one after another). A robot that must run alone "
                         "(Phoenix 6 devices) or runs in real time waits for the others, then runs by itself")
    rp.add_argument("--one-of-several", action="store_true", help=argparse.SUPPRESS)
    rp.add_argument("--out", type=Path, help="report directory (default runs/<scenario>-<timestamp>); with several "
                                             "scenarios, the folder their report directories go in (<out>/<scenario>)")
    rp.add_argument("--sim-mode", choices=SIM_MODES, help=SIM_MODE_HELP)
    rp.add_argument("--speed", type=_speed, default=UNSET, help='override the scenario\'s speed ("max" or a factor)')
    rp.add_argument("--real-ds", action="store_true", help="refused: in a scenario run, the scenario is the Driver Station")
    rp.add_argument("-v", "--verbose", action="store_true")

    jp = sub.add_parser("java", help="Java support: build the agent and the fast-mode library, print the init "
                                     "script path, or add the fast-mode vendordep to a robot project")
    jp.add_argument("-v", "--verbose", action="store_true")
    jsub = jp.add_subparsers(dest="java_command", required=True)
    jsub.add_parser("build", help="compile the agent (downloads ASM once) and the fast-mode library (Gradle) with "
                                  "the WPILib JDK")
    jsub.add_parser("path", help="print the Gradle init script to pass as ./gradlew -I <path> run")
    jv = jsub.add_parser("vendordep", help="copy the built fast-mode library into <project>/scrimmage-maven/ and "
                                           "write <project>/vendordeps/Scrimmage.json (commit both)")
    jv.add_argument("project", type=Path, help="the robot project folder (holding build.gradle)")

    lp = sub.add_parser("launcher", help="model a hooded ball launcher: run one setup, or sweep several")
    lp.add_argument("-v", "--verbose", action="store_true")
    lsub = lp.add_subparsers(dest="launcher_command", required=True)
    for name, text in (("run", "run one setup (ignoring [sweep]) and report it"),
                       ("sweep", "run every combination in the file's [sweep] table and compare them")):
        lc = lsub.add_parser(name, help=text)
        lc.add_argument("file", type=Path, help="launcher setup TOML")
        lc.add_argument("--out", type=Path, help="results folder (default <FILE's folder>/<FILE stem>-results)")

    la = lsub.add_parser("aim", help="an aiming table (wheel speed, hood angle per distance) from a parts robot's "
                                     "launcher model")
    la.add_argument("config", type=Path, help="robot config TOML with a [range] and a [shooter]")
    la.add_argument("--goal", required=True, help="the range's goal to aim at (a name in the range file)")
    la.add_argument("--distances", required=True, help="robot center to goal center, FROM:TO:STEP in meters")
    la.add_argument("--hood-step", type=float, default=2.0, metavar="DEG", help="hood angles tried every DEG (default 2)")
    la.add_argument("--csv", type=Path, help="write the table as CSV")
    la.add_argument("--java", type=Path, help="write the table as a Java class (needs --java-class)")
    la.add_argument("--java-class", help="the Java class's name, with its package: pkg.Name")

    dp = sub.add_parser("disc", help="model a disc (Frisbee) launcher and the disc's flight: run, sweep, or tabulate")
    dp.add_argument("-v", "--verbose", action="store_true")
    dsub = dp.add_subparsers(dest="disc_command", required=True)
    for name, text in (("run", "run one setup (ignoring [sweep]) and report it"),
                       ("sweep", "run every combination in the file's [sweep] table and compare them")):
        dc = dsub.add_parser(name, help=text)
        dc.add_argument("file", type=Path, help="disc launcher setup TOML")
        dc.add_argument("--out", type=Path, help="results folder (default <FILE's folder>/<FILE stem>-results)")
    dt = dsub.add_parser("table", help="exit speed and spin against wheel rpm for one setup")
    dt.add_argument("file", type=Path, help="disc launcher setup TOML")
    dt.add_argument("--rpm", required=True, help="wheel rpm, FROM:TO:STEP (the first wheel group; others keep "
                                                  "their ratio to it)")

    bp = sub.add_parser("bench", help="the component bench: try a mechanism idea with game pieces (docs/reference/bench.md)")
    bp.add_argument("-v", "--verbose", action="store_true")
    bsub = bp.add_subparsers(dest="bench_command", required=True)
    bc = bsub.add_parser("check", help="check a bench file without running it (fast)")
    bc.add_argument("file", type=Path, help="bench file TOML")
    br = bsub.add_parser("run", help="run a bench file: print the headlines, write tables and pictures")
    br.add_argument("file", type=Path, help="bench file TOML")
    br.add_argument("--out", type=Path, help="results folder (default <FILE's folder>/<FILE stem>-results)")
    bv = bsub.add_parser("view", help="run a bench file and play it in the MuJoCo 3D viewer, slowed down")
    bv.add_argument("file", type=Path, help="bench file TOML")
    bv.add_argument("--slow", type=float, default=0.25,
                    help="playback speed as a fraction of real time (default 0.25: four times slower)")
    bw = bsub.add_parser("sweep", help="run every combination in the file's [sweep] table: a table, a CSV and charts")
    bw.add_argument("file", type=Path, help="bench file TOML with a [sweep] table")
    bw.add_argument("--out", type=Path, help="results folder (default <FILE's folder>/<FILE stem>-results)")
    bm = bsub.add_parser("compare", help="run two or more bench files with one piece (the first's), each with its "
                                         "own feed: a table and one picture, side by side")
    bm.add_argument("files", type=Path, nargs="+", help="bench files TOML (two or more)")
    bm.add_argument("--feed-from", type=Path, help="take [piece] and [[inlet]] from this file, for every file "
                                                   "(default: the first file's [piece], each file's own [[inlet]])")
    bm.add_argument("--out", type=Path, help="results folder (default <first FILE's folder>/compare-results)")
    bf = bsub.add_parser("fit", help="fit a shooter idea for a robot: run it at several wheel speeds (and hood "
                                     "angles) and write the table a robot's [shooter] fit reads")
    bf.add_argument("file", type=Path, help="bench file TOML (a ball shooter with an outlet)")
    bf.add_argument("--shaft", help="the shaft the robot's shooter motor drives (needed when several have a target)")
    bf.add_argument("--speeds", metavar="LOW:HIGH:N",
                    help="the shaft's speeds in rps (default: 6 from 40%% to 120%% of the idea's own)")
    bf.add_argument("--hood", metavar="CURVE=LOW:HIGH:N",
                    help="for a hood that moves on the robot: the idea's hood curve and the exit angles to try (deg)")
    bf.add_argument("--pieces", type=int, help="pieces fed at each point (default: the idea's own)")
    bf.add_argument("--out", type=Path, help="the fit file (default <FILE's folder>/<FILE stem>.fit.toml)")
    bg = bsub.add_parser("gallery", help="run every bench file in a folder and write one HTML page of the ideas")
    bg.add_argument("folder", type=Path, help="a folder of bench files (*.toml; subfolders are not read)")
    bg.add_argument("--out", type=Path, help="the HTML file (default <FOLDER>/gallery.html)")

    ap_air = sub.add_parser("air", help="an air budget: how many cylinder cycles the tanks and compressor pay for")
    ap_air.add_argument("config", type=Path, help="robot config TOML with cylinders (and a [pneumatics] table)")
    ap_air.add_argument("--match-seconds", type=float, default=150.0, metavar="S",
                        help="match length for the compressor's air (default 150)")
    ap_air.add_argument("-v", "--verbose", action="store_true")

    tp = sub.add_parser("terrain", help="field elements: find how fast a robot can take one")
    tp.add_argument("-v", "--verbose", action="store_true")
    tsub = tp.add_subparsers(dest="terrain_command", required=True)
    ts = tsub.add_parser("sweep", help="drive the robot straight over a field element at each speed (no robot "
                                       "program) and find the fastest safe one (docs/guide/terrain.md)")
    ts.add_argument("config", type=Path, help="robot config TOML with a [range] whose range file has the element")
    ts.add_argument("--element", required=True, help="the element to drive over (a name in the range file)")
    ts.add_argument("--speeds", required=True, help="FROM:TO:STEP in m/s: FROM, FROM+STEP, ... up to TO")
    ts.add_argument("--set", action="append", default=[], metavar="JOINT=VALUE",
                    help="hold a joint at a position (m or rad) in every run, e.g. elevator.carriage=0.9; "
                         "repeatable")
    ts.add_argument("--gap", type=float, default=0.05, metavar="M", help="peak ground gap allowed (default 0.05)")
    ts.add_argument("--tilt", type=float, default=30.0, metavar="DEG",
                    help="peak tilt allowed: the chassis's up from vertical, pitch and roll together (default 30)")
    ts.add_argument("--out", type=Path,
                    help="results folder (default <CONFIG's folder>/<CONFIG stem>-<element>-sweep)")

    cp = sub.add_parser("climb", help="climbing: play a scripted climb with no robot program")
    cp.add_argument("-v", "--verbose", action="store_true")
    csub = cp.add_subparsers(dest="climb_command", required=True)
    cr = csub.add_parser("run", help="play a climb script on the robot's climbing range and report the timeline, "
                                     "hook loads, swing and outcome (docs/guide/climbing.md)")
    cr.add_argument("config", type=Path, help="robot config TOML with climbers, on a range with a [climb] table")
    cr.add_argument("--script", type=Path, required=True, help="the climb script TOML ([[step]]s)")
    cr.add_argument("--out", type=Path, help="results folder (default <SCRIPT's folder>/<SCRIPT stem>-climb)")

    xp = sub.add_parser("test", help="test a mechanism with blocks: play a test file's blocks with no robot program")
    xp.add_argument("-v", "--verbose", action="store_true")
    xsub = xp.add_subparsers(dest="test_command", required=True)
    xr = xsub.add_parser("run", help="run a test file (<name>.test.toml) and print how it ended and each check "
                                     "(exit 0 finished with every check passed, 1 not, 2 couldn't run)")
    xr.add_argument("file", type=Path, help="the test file")
    xr.add_argument("--out", type=Path, help="folder to keep the run in (default <FILE's folder>/<FILE stem>-runs)")
    xf = xsub.add_parser("spread", help="run a test file once per placement of its [setup] floor_spread and say which "
                                        "placements got the floor ball picked up (exit 0 every one picked up, 1 not, "
                                        "2 couldn't run)")
    xf.add_argument("file", type=Path, help="the test file")
    xf.add_argument("--out", type=Path, help="folder to keep the spread in, as spread-<NNN> (default <FILE's "
                                             "folder>/<FILE stem>-runs)")

    mp = sub.add_parser("model", help="print (or write) the MJCF a parts robot assembles to")
    mp.add_argument("config", type=Path)
    mp.add_argument("-o", "--output", type=Path, help="write the MJCF to this file instead of printing it")
    mp.add_argument("-v", "--verbose", action="store_true")

    np_ = sub.add_parser("inspect", help="compare a robot with a season's weight and size rules (exit 0 within, 1 over, "
                                         "2 a config that won't build)")
    np_.add_argument("config", type=Path)
    np_.add_argument("--season", type=int, help="the season's rules to use (default: the config's [inspection] "
                                                "season, then its range's year, then the newest)")
    np_.add_argument("-v", "--verbose", action="store_true")

    gp = sub.add_parser("range", help="range files (a season's field): check one, or picture it, with no robot")
    gsub = gp.add_subparsers(dest="range_command", required=True)
    gc = gsub.add_parser("check", help="read range files and say what each holds, its warnings, or what is wrong "
                                       "(exit 1 when one has a problem)")
    gc.add_argument("files", nargs="+", metavar="FILE", help="a range file (.toml) or a built-in range's name")
    gc.add_argument("-v", "--verbose", action="store_true")
    gv = gsub.add_parser("view", help="show a range's field from above in the MuJoCo viewer, or write a picture")
    gv.add_argument("file", metavar="FILE", help="a range file (.toml) or a built-in range's name")
    gv.add_argument("--out", type=Path, metavar="PNG", help="write a top-down picture here instead of opening the "
                                                             "viewer")
    gv.add_argument("-v", "--verbose", action="store_true")

    cp = sub.add_parser("cad", help="CAD files: list a file's pieces")
    csub = cp.add_subparsers(dest="cad_command", required=True)
    cl = csub.add_parser("list", help="list a STEP file's (or an STL/OBJ folder's) pieces: name, bounding-box center "
                                      "and size in the file's units and in meters, triangles (exit 1 when --match "
                                      "finds nothing, 2 when the file or an option is wrong)")
    cl.add_argument("file", metavar="FILE", type=Path, help="a STEP file, an STL/OBJ file, or a folder of them")
    cl.add_argument("--match", metavar="GLOB", help="only pieces whose name or key fits this glob")
    cl.add_argument("--near", metavar="X,Y,Z", help="only pieces whose center is within --within meters of this "
                                                    "point (meters, the file's axes)")
    cl.add_argument("--within", type=float, metavar="R", help="the distance for --near, in meters")
    cl.add_argument("--units", dest="cad_units", choices=("m", "mm", "cm", "in", "ft"),
                    help="show the file's numbers in these units (default: the file's own)")
    cl.add_argument("--sort", choices=("size", "name", "file"), default="size",
                    help="order of the lines: largest first by bounding-box volume (default), by name, or as the "
                         "file has them")
    cl.add_argument("--json", action="store_true", help="write the full table as JSON")
    cl.add_argument("-v", "--verbose", action="store_true")

    pp = sub.add_parser("parts", help="list the stock parts, or describe one")
    pp.add_argument("name", nargs="?", help="a stock part name")
    pp.add_argument("-v", "--verbose", action="store_true")

    fp = sub.add_parser("freecad", help="FreeCAD add-on: install it into FreeCAD, zip it, or export a part")
    fp.add_argument("-v", "--verbose", action="store_true")
    fsub = fp.add_subparsers(dest="freecad_command", required=True)
    fi = fsub.add_parser("install", help="copy the add-on into FreeCAD's user Mod folder")
    fi.add_argument("--to", type=Path, help="Mod folder to install into (default: FreeCAD's user Mod folder)")
    fu = fsub.add_parser("uninstall", help="remove the add-on from FreeCAD's user Mod folders")
    fu.add_argument("--to", type=Path, help="Mod folder to remove it from (default: FreeCAD's user Mod folders)")
    fz = fsub.add_parser("zip", help="write the add-on as a zip (Scrimmage/ top folder)")
    fz.add_argument("-o", "--output", type=Path, default=Path("Scrimmage.zip"))
    fe = fsub.add_parser("export", help="export a FreeCAD Assembly to a part folder (part.toml + meshes)")
    fe.add_argument("file", type=Path, help="the .FCStd file holding the Assembly")
    fe.add_argument("out_dir", type=Path, help="the part folder to write (replaced if it already holds a part.toml)")

    np_ = sub.add_parser("inventor", help="Inventor add-in: install it into Inventor 2025 or later, remove it, or "
                                          "export an assembly through the running Inventor (docs/guide/inventor.md)")
    np_.add_argument("-v", "--verbose", action="store_true")
    nsub = np_.add_subparsers(dest="inventor_command", required=True)
    ni = nsub.add_parser("install", help="copy the Send to Scrimmage add-in into Inventor's ApplicationPlugins "
                                         "folder (replacing an older copy); restart Inventor afterwards")
    ni.add_argument("--to", type=Path, help="the ApplicationPlugins folder to install into (default: "
                                            r"%%APPDATA%%\Autodesk\ApplicationPlugins)")
    nu = nsub.add_parser("uninstall", help="remove the add-in from Inventor's ApplicationPlugins folder")
    nu.add_argument("--to", type=Path, help="the ApplicationPlugins folder it was installed into")
    ne = nsub.add_parser("export", help="export an assembly through the running Inventor, as the add-in's button "
                                        "does (exit 2 with Inventor's reason when it can't)")
    ne.add_argument("file", type=Path, help="the assembly (.iam)")
    ne.add_argument("out_dir", type=Path, help="the export folder to write, <name>.scrimmage-inventor (replaced if it "
                                               "already holds an export)")

    ep = sub.add_parser("edit", help="edit a robot config, a scenario, an idea session or a part from CAD in a local "
                                     "web app (3D view, validation, runs); with no FILE, a start page")
    ep.add_argument("file", type=Path, nargs="?",
                    help="robot config or scenario TOML to edit (a scenario has a top-level config key or [[step]]s), "
                         "a bench file or a folder of them (an idea session, on the Bench tab), or a .step/.stp/.stl/"
                         ".obj file, an import file or a part folder (the Part tab), or a <name>.measure.toml "
                         "measurement file (the Measure tab). A range file (a season's field) isn't edited here: "
                         "check it with scrimmage range check FILE and see it with scrimmage range view FILE")
    ep.add_argument("--new", choices=("swerve", "swerve-rev", "differential"), help="write a starting robot config to FILE first")
    ep.add_argument("--new-scenario", action="store_true", help="write a starting scenario to FILE first (with --robot)")
    ep.add_argument("--robot", type=Path, metavar="CONFIG",
                    help="the robot config a --new-scenario uses; with a CAD file, the robot whose parts/ folder "
                         "gets its import file")
    ep.add_argument("--port", type=_port, default=0, help="port on 127.0.0.1 (default: any free port)")
    ep.add_argument("--no-browser", action="store_true", help="print the URL instead of opening a browser")
    ep.add_argument("-v", "--verbose", action="store_true")

    ip = sub.add_parser("i18n", help="translations: list the web app's source text for a new language, or check "
                                     "a catalog in scrimmage/locales/ against it (docs/maintainers/translating.md)")
    ip.add_argument("-v", "--verbose", action="store_true")
    isub = ip.add_subparsers(dest="i18n_command", required=True)
    it = isub.add_parser("template", help="list every source string with the file:line using it (exit 1 for a "
                                          "t()/tn() call without literal strings)")
    it.add_argument("--out", type=Path, help="also write a starter catalog, every entry untranslated, to fill in "
                                             "as scrimmage/locales/<lang>.json")
    ic = isub.add_parser("check", help="list a catalog's broken, mismatched, unused and missing entries (exit 1 "
                                       "for broken or mismatched ones; missing ones show in American English)")
    ic.add_argument("lang", nargs="?", help="the catalog to check (default: every one)")
    for p in (it, ic):
        p.add_argument("--root", type=Path, help="the source folder to read (default: the scrimmage package)")
    ic.add_argument("--locales", type=Path, help="the catalogs' folder (default: scrimmage/locales)")

    # listed here for the help; its arguments (a file, or the form and new commands) are parsed by measure/cli.py
    sub.add_parser("measure", help="measurements: read a <name>.measure.toml file (its averages and fit), print a "
                                   "blank form, or start a file (docs/guide/measuring.md)")

    argv = sys.argv[1:] if argv is None else argv
    leading, argv = _leading(argv)
    _GLOBAL_ARGS[:] = [part for name, value in leading.items() for part in (name, value)]
    if "--units" in leading:   # validated once, by the settings file's own rule (any case), as --language is
        try:
            set_override(leading["--units"])
        except ValueError:
            ap.error(f"argument --units: invalid choice: {leading['--units']!r} (choose from {', '.join(SYSTEMS)})")
    if "--language" in leading:
        try:
            set_language_override(leading["--language"])
        except ValueError:
            ap.error(f"argument --language: invalid choice: {leading['--language']!r} "
                     f"(choose from {', '.join(languages())})")
    if argv[:1] == ["measure"]:
        from .measure.cli import main as measure
        with i18n.fixed():
            code = measure(argv[1:])
        sys.exit(code)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s", datefmt="%H:%M:%S")
    if args.command == "serve":     # the web app's commands follow the Language
        _serve(args, sp)
    elif args.command == "edit":
        _edit(args)
    else:
        # Every other command is American English throughout, what it prints and the files it writes (the spec's
        # non-goal); units still follow --units and the setting. One guard here, so no command is missed. A thread
        # a command starts doesn't inherit it (none builds text today: asyncio.to_thread and Session's render jobs
        # carry the context).
        with i18n.fixed():
            code = _command(args, rp)
        if code is not None:
            sys.exit(code)


def _command(args, rp) -> int | None:
    """The command, other than `edit` and `serve`: its exit code for `run` and `i18n` (the others exit themselves
    when they fail)."""
    if args.command == "java":
        _java(args)
    elif args.command == "freecad":
        _freecad(args)
    elif args.command == "inventor":
        _inventor(args)
    elif args.command == "launcher":
        _launcher(args)
    elif args.command == "disc":
        _disc(args)
    elif args.command == "bench":
        _bench(args)
    elif args.command == "air":
        _air(args)
    elif args.command == "terrain":
        _terrain(args)
    elif args.command == "climb":
        _climb(args)
    elif args.command == "test":
        _test(args)
    elif args.command == "model":
        _model(args)
    elif args.command == "inspect":
        _inspect(args)
    elif args.command == "parts":
        _parts(args)
    elif args.command == "range":
        _range(args)
    elif args.command == "cad":
        _cad(args)
    elif args.command == "i18n":
        from . import i18n_tool
        return i18n_tool.main(args)
    else:
        return _run(args, rp)
    return None


def _java(args) -> None:
    from . import java_tools
    try:
        if args.java_command == "build":
            print(java_tools.build_agent())
            print(java_tools.build_fastmode())
        elif args.java_command == "vendordep":
            print(java_tools.write_vendordep(args.project))
        else:
            print(java_tools.init_script_path())
    except (java_tools.JavaToolError, OSError) as e:
        print(f"scrimmage: {e}", file=sys.stderr)
        sys.exit(2)


def _freecad(args) -> None:
    from . import freecad_tools
    try:
        if args.freecad_command == "install":
            print(freecad_tools.install(args.to))
        elif args.freecad_command == "uninstall":
            removed = freecad_tools.uninstall(args.to)
            for path in removed:
                print(path)
            if not removed:
                print(i18n.t("No FreeCAD add-on to remove."))
        elif args.freecad_command == "export":
            _print_export(freecad_tools.export_part(args.file, args.out_dir))
        else:
            print(freecad_tools.make_zip(args.output))
    except freecad_tools.ExportProblems as e:
        print(f"scrimmage: can't export {args.file}:", file=sys.stderr)
        for p in e.problems:
            print(f"  - {p}", file=sys.stderr)
        sys.exit(2)
    except (freecad_tools.FreeCADError, OSError) as e:
        print(f"scrimmage: {e}", file=sys.stderr)
        sys.exit(2)


def _inventor(args) -> None:
    from . import inventor_tools
    try:
        if args.inventor_command == "install":
            dest = inventor_tools.install(args.to)
            print(i18n.t("Installed the Inventor add-in in {folder}.", folder=dest))
            exe = inventor_tools.scrimmage_executable()
            if exe is None:
                print(i18n.t("Scrimmage itself wasn't found, so the button will look for scrimmage on PATH."))
            else:
                print(i18n.t("The button starts {exe}.", exe=exe))
            print(i18n.t("Restart Inventor, open an assembly, and press Send to Scrimmage on the Assemble tab."))
        elif args.inventor_command == "uninstall":
            if inventor_tools.uninstall(args.to):
                print(i18n.t("Removed the Inventor add-in. Restart Inventor to drop the button."))
            else:
                print(i18n.t("The Inventor add-in wasn't installed."))
        else:
            print(inventor_tools.export(args.file, args.out_dir))
    except (inventor_tools.InventorError, OSError) as e:
        print(i18n.t("scrimmage: {problem}", problem=e), file=sys.stderr)
        sys.exit(2)


def _distances(text: str) -> list[float]:
    """FROM:TO:STEP, both ends included."""
    try:
        lo, hi, step = (float(x) for x in text.split(":"))
    except ValueError:
        raise ValueError(f"--distances {text!r}: want FROM:TO:STEP, three numbers in meters") from None
    if not (0.0 < lo <= hi and step > 0.0 and all(map(math.isfinite, (lo, hi, step)))):
        raise ValueError(f"--distances {text!r}: want 0 < FROM <= TO and STEP > 0")
    n = int((hi - lo) / step + 1e-9) + 1
    if n > 500:
        raise ValueError(f"--distances {text!r}: {n} distances is too many (500 at most)")
    return [round(lo + k * step, 9) for k in range(n)]


def _aim(args) -> None:
    from .testrange import aim
    try:
        if (args.java is None) != (args.java_class is None):
            raise ValueError("--java and --java-class go together")
        if args.java_class is not None and not re.fullmatch(r"([A-Za-z_]\w*\.)*[A-Za-z_]\w*", args.java_class):
            raise ValueError(f"--java-class {args.java_class!r}: want a class name with its package, pkg.Name")
        distances = _distances(args.distances)
        model = aim.load_model(args.config, args.goal, args.hood_step)
        rows = aim.aim_table(args.config, args.goal, distances, hood_step_deg=args.hood_step,
                              on_unreachable=lambda msg: print(f"scrimmage: warning: {msg}", file=sys.stderr),
                              model=model)
        for msg in model.warnings:
            print(f"scrimmage: warning: {msg}", file=sys.stderr)
        label = aim.calibration(model)
        print(label)
        print(aim.to_csv(rows).replace(",", "  "), end="")
        if args.csv is not None:
            args.csv.write_text(aim.to_csv(rows), encoding="utf-8")
            print(f"wrote {args.csv}")
        if args.java is not None:
            # fixed text: the config and output are placeholders, so a regenerated file is the same bytes anywhere
            command = (f"scrimmage launcher aim CONFIG --goal {args.goal} --distances {args.distances}"
                       f"{'' if args.hood_step == 2.0 else f' --hood-step {args.hood_step:g}'} "
                       f"--java FILE --java-class {args.java_class}")
            args.java.write_text(aim.to_java(rows, args.java_class, command, label, surface=not model.level),
                                 encoding="utf-8")
            print(f"wrote {args.java}")
    except (ValueError, OSError) as e:    # AimError, ConfigError and PartError are ValueErrors
        print(f"scrimmage: {e}", file=sys.stderr)
        sys.exit(2)


def _launcher(args) -> None:
    if args.launcher_command == "aim":
        return _aim(args)
    from .launcher import report, sweep
    from .launcher.inputs import LauncherConfigError, load_setup
    try:
        _, swept, charts = load_setup(args.file)
        report.check_charts(charts, list(swept))  # before anything runs
        if args.launcher_command == "sweep":
            if not swept:
                print("scrimmage: no [sweep] section: use 'scrimmage launcher run'", file=sys.stderr)
                sys.exit(2)
            rows, setups = sweep.run_all(args.file)  # parses every combination before the first runs
        else:
            rows, setups = sweep.run_one(args.file)
            # One setup, nothing swept: a line chart (over swept keys) has nothing to draw.
            charts = [c for c in charts if c.get("kind") != "line"]
        out = args.out or args.file.parent / f"{args.file.stem}-results"
        out.mkdir(parents=True, exist_ok=True)
        report.write_csv(rows, out / "results.csv")
        label = report.calibration(setups)
        print(report.format_table(rows, label=label, shown=report.SHOWN))
        print(f"wrote {out / 'results.csv'}")
        paths = report.write_charts(rows, charts, out, [s.goal for s in setups], footer=label, shown=report.SHOWN,
                                    swept=report.key_kind)
    except (LauncherConfigError, OSError) as e:
        print(f"scrimmage: {e}", file=sys.stderr)
        sys.exit(2)
    if paths is None:
        print(report.no_matplotlib())
    else:
        for p in paths:
            print(f"wrote {p}")


def _rpm_range(text: str) -> list[float]:
    from .disc.inputs import DiscConfigError
    try:
        lo, hi, step = (float(x) for x in text.split(":"))
    except ValueError:
        raise DiscConfigError(f"--rpm must be FROM:TO:STEP in wheel rpm, e.g. 3000:6000:500; got {text!r}") from None
    if not (step > 0 and hi >= lo >= 0) or (hi - lo) / step > 200:
        raise DiscConfigError(f"--rpm {text}: needs 0 <= FROM <= TO, STEP above 0, and at most 200 steps")
    return [lo + i * step for i in range(int((hi - lo) / step + 1e-9) + 1)]


def _disc(args) -> None:
    from .disc import report
    from .disc.inputs import DiscConfigError, load_setup
    try:
        if args.disc_command == "table":
            setup, _, _ = load_setup(args.file)
            print(report.exit_table_text(setup, _rpm_range(args.rpm)))
            return
        _, swept, _ = load_setup(args.file)
        if args.disc_command == "sweep" and not swept:
            print("scrimmage: no [sweep] section: use 'scrimmage disc run'", file=sys.stderr)
            sys.exit(2)
        out = args.out or args.file.parent / f"{args.file.stem}-results"
        paths = report.run_and_write(args.file, out, sweep=args.disc_command == "sweep")
    except (DiscConfigError, OSError) as e:
        print(f"scrimmage: {e}", file=sys.stderr)
        sys.exit(2)
    if paths is None:
        from .launcher.report import no_matplotlib
        print(no_matplotlib())
    else:
        for p in paths:
            print(f"wrote {p}")


def _bench(args) -> None:
    from .bench.compare import check_problems
    from .bench.run import BenchRunError, run_bench
    from .bench.spec import BenchError, load_bench
    if args.bench_command in ("sweep", "compare", "gallery"):
        return _bench_many(args)
    if args.bench_command == "fit":
        return _bench_fit(args)
    try:
        if args.bench_command == "view" and not args.slow > 0:
            raise BenchError(f"--slow must be greater than 0, not {args.slow:g}")
        if args.bench_command == "check":
            bench, summary, problems = check_problems(args.file)
            for w in dict.fromkeys(p.message for p in problems if p.level == "warning"):
                print(f"scrimmage: warning: {w}", file=sys.stderr)
            print(summary)
            return
        from .bench.pictures import PICTURE_TRACE_HZ, write_pictures
        from .bench.report import headlines, write_results
        from .render import RenderUnavailable
        if args.bench_command == "view":
            bench = load_bench(args.file)
            _bench_warnings([bench])
            result = run_bench(bench, trace_hz=PICTURE_TRACE_HZ)
            print("\n".join(headlines(result)))
            from .bench.view import play
            play(result, args.slow)
            return
        out = args.out or args.file.parent / f"{args.file.stem}-results"
        with _bench_recorded("run", [args.file], out):
            bench = load_bench(args.file)
            _bench_warnings([bench])
            result = run_bench(bench, trace_hz=PICTURE_TRACE_HZ)
            print("\n".join(headlines(result)))
            out = write_results(result, out)
            try:
                pictures = write_pictures(result, out)
            except RenderUnavailable as e:
                print(f"scrimmage: no pictures: {e}", file=sys.stderr)
                pictures = []
    except (BenchError, BenchRunError, OSError) as e:
        print(f"scrimmage: {e}", file=sys.stderr)
        sys.exit(2)
    print(f"wrote {out}/ (summary.txt, the CSVs" + "".join(f", {p.name}" for p in pictures) + ")")


def _span(text: str, what: str) -> list[float]:
    """LOW:HIGH:N as N evenly spaced values (N 1: LOW)."""
    from .bench.spec import BenchError
    try:
        lo, hi, n = text.split(":")
        lo, hi, n = float(lo), float(hi), int(n)
        if n < 1:
            raise ValueError
    except ValueError:
        raise BenchError(i18n.t("{option} must be LOW:HIGH:N, such as 20:80:6, not {text}", option=what,
                                text=repr(text))) from None
    return [lo] if n == 1 else [lo + (hi - lo) * k / (n - 1) for k in range(n)]


def _bench_fit(args) -> None:
    from .bench import fit as bench_fit
    from .bench.fitfile import write_fit
    from .bench.run import BenchRunError
    from .bench.spec import BenchError
    try:
        speeds = _span(args.speeds, "--speeds") if args.speeds else None
        hood = None
        if args.hood:
            curve, sep, span = args.hood.partition("=")
            if not sep or not curve:
                raise BenchError(i18n.t("{option} must be {form}, such as {example}, not {text}", option="--hood",
                                        form="CURVE=LOW:HIGH:N", example="hood=40:60:5", text=repr(args.hood)))
            hood = (curve, _span(span, "--hood"))
        out = args.out or bench_fit.default_out(args.file)
        with _bench_recorded("fit", [args.file], out):
            fit = bench_fit.make_fit(args.file, shaft=args.shaft, speeds=speeds, hood=hood, pieces=args.pieces,
                                     out=out,
                                     progress=lambda n, total: print(f"  {n}/{total}", file=sys.stderr, end="\r"))
            write_fit(fit, out)
    except (BenchError, BenchRunError, OSError) as e:
        print(f"scrimmage: {e}", file=sys.stderr)
        sys.exit(2)
    for w in bench_fit.warnings(fit):
        print(f"scrimmage: warning: {w}", file=sys.stderr)
    print(bench_fit.table(fit))
    print(f"wrote {out}")


def _bench_recorded(kind: str, files: list[Path], out: Path, folder: Path | None = None):
    """The run lock and the session log (source "cli") around one bench job; says once if it has to wait."""
    from .bench import session

    def waiting(other: dict) -> None:
        print(f"scrimmage: waiting: {other.get('source', 'another process')} is running {other.get('file', '?')}",
              file=sys.stderr)
    return session.recorded(folder or Path(files[0]).resolve().parent, kind, files, out, "cli", waiting)


def _bench_warnings(benches) -> None:
    """Each bench's warnings (a borrowed ball preset, ...) once, as `scrimmage: warning: ...` on stderr."""
    for w in dict.fromkeys(w for b in benches for w in b.warnings):
        print(f"scrimmage: warning: {w}", file=sys.stderr)


def _bench_many(args) -> None:
    """bench sweep, compare and gallery."""
    from PIL import Image

    from .bench import compare, gallery
    from .bench.pictures import PICTURE_TRACE_HZ
    from .bench.report import bench_estimates, headlines
    from .bench.run import BenchRunError
    from .bench.spec import BenchError
    from .launcher import report
    from .render import RenderUnavailable
    if args.bench_command == "sweep":
        kind, files, out = "sweep", [args.file], args.out or args.file.parent / f"{args.file.stem}-results"
    elif args.bench_command == "compare":
        kind, files, out = "compare", args.files, args.out or args.files[0].parent / "compare-results"
    else:
        kind, files, out = "gallery", [args.folder], args.out or args.folder / "gallery.html"
    folder = args.folder if kind == "gallery" else files[0].resolve().parent
    try:
        with _bench_recorded(kind, files, out, folder):
            if args.bench_command == "sweep":
                bench, benches = compare.sweep_benches(args.file)  # every combination checked before the first runs
                if not bench.sweep:
                    raise BenchError("no [sweep] section: use 'scrimmage bench run'")
                _bench_warnings([bench])
                from .bench.run import run_bench
                rows = compare.rows([(c, run_bench(b)) for c, b in benches])
                out.mkdir(parents=True, exist_ok=True)
                report.write_csv(rows, out / "results.csv", compare.BENCH_METRICS)
                print(compare.format_table(rows, bench))
                print(f"wrote {out / 'results.csv'}")
                charts = bench.charts or compare.default_charts(list(bench.sweep))
                from .bench.fields import key_kind
                paths = report.write_charts(rows, charts, out, None, compare.BENCH_METRICS, compare.CHART_KINDS,
                                            footer=bench_estimates(bench), shown=compare.SHOWN, swept=key_kind)
                print(report.no_matplotlib() if paths is None else "\n".join(f"wrote {p}" for p in paths))
            elif args.bench_command == "compare":
                from .bench.run import run_bench
                benches = compare.compare_set(args.files, args.feed_from)  # all checked before the first runs
                _bench_warnings(benches)
                results = [run_bench(b, trace_hz=PICTURE_TRACE_HZ) for b in benches]
                labels = compare.idea_labels(results)
                for label, r in zip(labels, results):
                    print(f"== {label}" + (f" ({r.bench.author})" if r.bench.author else ""))
                    print("\n".join(headlines(r)[:-1]))
                rows = compare.rows([({"idea": label}, r) for label, r in zip(labels, results)])
                print(compare.format_table(rows, results[0].bench))  # one piece for all: one UNCALIBRATED line
                out.mkdir(parents=True, exist_ok=True)
                report.write_csv(rows, out / "compare.csv", compare.BENCH_METRICS)
                print(f"wrote {out / 'compare.csv'}")
                Image.fromarray(gallery.compare_picture(results)).save(out / "compare.png")
                print(f"wrote {out / 'compare.png'}")
            else:
                entries = gallery.run_folder(args.folder)
                out = gallery.write_gallery(args.folder, out, entries)
                for e in entries:
                    if e.problem:
                        print(f"scrimmage: {e.file.name} did not run (listed in the gallery): {e.problem}",
                              file=sys.stderr)
                print(f"wrote {out} ({sum(e.result is not None for e in entries)} of {len(entries)} ideas ran)")
    except (BenchError, BenchRunError, OSError, RenderUnavailable) as e:
        print(f"scrimmage: {e}", file=sys.stderr)
        sys.exit(2)


def _speeds(text: str) -> list[float]:
    """FROM:TO:STEP in m/s: FROM, FROM+STEP, ... up to TO."""
    try:
        lo, hi, step = (float(x) for x in text.split(":"))
    except ValueError:
        raise ValueError(f"--speeds {text!r}: want FROM:TO:STEP, three numbers in m/s") from None
    if not (0.0 < lo <= hi and step > 0.0 and all(map(math.isfinite, (lo, hi, step)))):
        raise ValueError(f"--speeds {text!r}: want 0 < FROM <= TO and STEP > 0")
    n = int((hi - lo) / step + 1e-9) + 1
    if n > 100:
        raise ValueError(f"--speeds {text!r}: {n} speeds is too many (100 at most)")
    return [round(lo + k * step, 9) for k in range(n)]


def _holds(items: list[str]) -> dict[str, float]:
    out = {}
    for item in items:
        name, eq, value = item.partition("=")
        try:
            if not eq or not name.strip():
                raise ValueError
            out[name.strip()] = float(value)
        except ValueError:
            raise ValueError(f"--set {item!r}: want JOINT=VALUE, e.g. elevator.carriage=0.9") from None
        if not math.isfinite(out[name.strip()]):
            raise ValueError(f"--set {item!r}: the value must be a finite number")
    return out


def _air(args) -> None:
    """Exit 0 with the budget, 1 when the robot has no cylinders, 2 on bad input."""
    import tomllib
    from .parts.assemble import assemble
    from .pneumatics.budget import budget, format_budget
    from .pneumatics.runtime import parse_section
    try:
        if not (args.match_seconds > 0.0 and math.isfinite(args.match_seconds)):
            raise ValueError("--match-seconds wants a time above 0 s")
        path = args.config.resolve()
        try:
            cfg = tomltext.loads(path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as e:
            raise ValueError(f"{path}: {e}") from None
        built = assemble(cfg, path.parent)
        config = parse_section(cfg.get("pneumatics"))
    except (ValueError, OSError) as e:    # PartError and ConfigError are ValueErrors
        print(f"scrimmage: {e}", file=sys.stderr)
        sys.exit(2)
    if not built.cylinders:
        print(f"scrimmage: {args.config} has no pneumatic cylinders", file=sys.stderr)
        sys.exit(1)
    print(format_budget(budget(config, built.cylinders, args.match_seconds)))


def _terrain(args) -> None:
    from .terrain import sweep
    try:
        speeds = _speeds(args.speeds)
        holds = _holds(args.set)
        if not (args.gap > 0.0 and math.isfinite(args.gap)) or not (0.0 < args.tilt <= 180.0):
            raise ValueError("--gap wants a distance above 0 m, --tilt an angle above 0 and at most 180 deg")
        result = sweep.sweep(args.config, args.element, speeds, holds, sweep.Limits(gap=args.gap, tilt=args.tilt))
        out = args.out or args.config.parent / f"{args.config.stem}-{args.element}-sweep"
        out.mkdir(parents=True, exist_ok=True)
        sweep.write_csv(result, out / "sweep.csv")
        md = sweep.format_markdown(result, str(args.config))
        (out / "sweep.md").write_text(md, encoding="utf-8")
    except (ValueError, OSError) as e:    # SweepError, ConfigError and PartError are ValueErrors
        print(f"scrimmage: {e}", file=sys.stderr)
        sys.exit(2)
    print(md)
    print(f"wrote {out / 'sweep.csv'}")
    print(f"wrote {out / 'sweep.md'}")


def _climb(args) -> None:
    """Exit 0 when the climb reached the script's goal (or, with no goal, ended at a level), 1 when not, 2 on bad
    input."""
    from .climb import run as climb_run
    from .climb.script import load_script
    try:
        script = load_script(args.script)
        result = climb_run.run_climb(args.config, script)
        out = args.out or args.script.parent / f"{args.script.stem}-climb"
        out.mkdir(parents=True, exist_ok=True)
        climb_run.write_csv(result, out / "timeline.csv")
        md = climb_run.format_markdown(result, str(args.config), str(args.script))
        (out / "summary.md").write_text(md, encoding="utf-8")
    except (ValueError, OSError) as e:    # ScriptError, ConfigError and PartError are ValueErrors
        print(f"scrimmage: {e}", file=sys.stderr)
        sys.exit(2)
    print(md)
    print(f"wrote {out / 'timeline.csv'}")
    print(f"wrote {out / 'summary.md'}")
    sys.exit(0 if result.reached_goal else 1)


def _test(args) -> None:
    """Exit 0 when the test finished with every check passed, 1 when not, 2 when the file or its robot is wrong."""
    if args.test_command == "spread":
        _test_spread(args)
        return
    from .blocks import program as blocks_program
    from .blocks import run as blocks_run
    from .blocks import store as blocks_store
    try:
        if not args.file.is_file():
            raise FileNotFoundError(f"test file not found: {args.file}")
        program = blocks_program.load(args.file)
        result = blocks_run.TestRun(blocks_run.world_for(program), program).run()
    except (ValueError, OSError) as e:    # TestFileError, ConfigError and PartError are ValueErrors
        print(f"scrimmage: {e}", file=sys.stderr)
        sys.exit(2)
    out = args.out if args.out is not None else blocks_store.runs_dir(args.file)
    try:
        folder = blocks_store.save_run(result, program, out)     # names a new shuffle in the outcome
    except OSError as e:
        folder, error = None, e
    print(result.outcome)
    for check in result.checks:
        print(f"  {check['line']}")
    for line in (blocks_run.points_lines(result) + blocks_run.rules_lines(result) + blocks_run.goal_lines(result)
                 + blocks_run.air_lines(result) + blocks_run.clearance_lines(result)):
        print(f"  {line}")
    for f in result.feeds:
        # a fed piece only: the floor piece a hopper test tracks isn't fed, and the piece table says where it stuck
        if f["outcome"] == "stuck" and f["source"] != "floor":
            print("  " + i18n.t("stuck in the robot: a piece from {station} (fed at {t} s) resting on {body}",
                                station=f["source"], t=f"{f['t']:.1f}", body=f["body"]))
    for note in result.notes:
        print(f"  note: {note}")
    lines = blocks_run.piece_lines(result)
    if lines:
        print("  pieces:")
        for line in lines:
            print(f"    {line}")
    if folder is None:
        print(f"scrimmage: couldn't keep the run in {out}: {error}", file=sys.stderr)
        sys.exit(2)
    print(f"kept in {folder}")
    sys.exit(0 if result.passed else 1)


def _test_spread(args) -> None:
    """Exit 0 when every placement got the floor ball picked up, 1 when not, 2 when the file or its robot is wrong."""
    import csv
    import json
    from .blocks import program as blocks_program
    from .blocks import store as blocks_store
    from .blocks.spread import run_spread
    out = args.out if args.out is not None else blocks_store.runs_dir(args.file)
    try:
        if not args.file.is_file():
            raise FileNotFoundError(f"test file not found: {args.file}")
        folder = run_spread(blocks_program.load(args.file), out)
    except (ValueError, OSError) as e:    # TestFileError, ConfigError and PartError are ValueErrors
        print(f"scrimmage: {e}", file=sys.stderr)
        sys.exit(2)
    meta = json.loads((folder / "spread.json").read_text(encoding="utf-8"))
    print(meta["sentence"])
    with open(folder / "table.csv", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            what = "picked up" if row["picked up"] == "yes" else "missed"
            print(f"  {row['placement']}: {what} ({row['outcome']})")
    print(f"kept in {folder}")
    sys.exit(0 if meta["picked"] and all(meta["picked"]) else 1)


def _print_export(s: dict) -> None:
    def names(xs):
        return ", ".join(xs) if xs else "none"
    print(f"exported part {s['part']!r} to {s['out_dir']}")
    print(f"  bodies ({len(s['bodies'])}): {names(s['bodies'])}")
    print(f"  joints ({len(s['joints'])}): {names(s['joints'])}")
    print(f"  loops: {s['loops']}, couplings: {s['couplings']}")
    print(f"  slots: {names(s['slots'])}")
    print(f"  mounts: {names(s['mounts'])}")
    from . import units
    print(f"  mass: {units.fmt(s['mass_kg'], 'mass')}")
    for w in s["warnings"]:
        print(f"warning: {w}")


def _model(args) -> None:
    try:
        config = load_config(args.config)
        world = build_world(config)
        if world.parts is None:
            mjcf = config.dir / config.raw.get("model", {}).get("mjcf", "model.xml")
            raise ConfigError(f"this config uses a hand-written model: {mjcf.resolve()}")
        xml = world.parts.spec.to_xml()
        if args.output is not None:
            args.output.write_text(xml, encoding="utf-8")
        else:
            print(xml)
    except (ConfigError, ValueError, OSError) as e:
        print(f"scrimmage: {e}", file=sys.stderr)
        sys.exit(2)


def _inspect(args) -> None:
    from .inspection.report import inspect_world, render
    from .inspection.spec import check_override
    try:
        if args.season is not None:
            check_override(args.season, "--season")
        config = load_config(args.config)
        result = inspect_world(build_world(config), config.raw, args.season)
    except (ConfigError, ValueError, OSError) as e:
        print(f"scrimmage: {e}", file=sys.stderr)
        sys.exit(2)
    print("\n".join(render(result)))
    if result.over:
        sys.exit(1)


def _range(args) -> None:
    from .render import RenderUnavailable
    from .testrange import check
    from .testrange.spec import RangeError
    if args.range_command == "check":
        bad = False
        for ref in args.files:
            try:
                print("\n".join(check.summary(ref, check.load(ref))))
            except RangeError as e:
                bad = True
                print(f"{ref}: {e}")
        if bad:
            sys.exit(1)
        return
    try:
        rng = check.load(args.file)
    except RangeError as e:
        print(f"scrimmage: {e}", file=sys.stderr)
        sys.exit(1)
    try:
        if args.out is not None:
            print(f"wrote {check.picture(rng, args.out)}")
        else:
            check.view(rng)
    except RenderUnavailable as e:
        print(f"scrimmage: {e}", file=sys.stderr)
        sys.exit(2)
    except (OSError, ValueError) as e:
        print(f"scrimmage: {e}", file=sys.stderr)
        sys.exit(2)


def _cad(args) -> None:
    import json
    from . import i18n
    from .cad import CadError, listing
    from .cad.source import load_source

    def fail(message: str, code: int = 2) -> None:
        print(f"scrimmage: {message}", file=sys.stderr)
        sys.exit(code)

    if (args.near is None) != (args.within is None):
        fail(i18n.t("Give --near and --within together: --near sets the point and --within the distance in meters."))
    point = None
    if args.near is not None:
        try:
            point = tuple(float(x) for x in args.near.split(","))
        except ValueError:
            point = ()
        if len(point) != 3 or not all(math.isfinite(x) for x in point):
            fail(i18n.t("--near takes three numbers, like --near 1.5,2,0.3 (meters)."))
        if not args.within >= 0:
            fail(i18n.t("--within is a distance in meters, 0 or more."))
    try:
        src = load_source(args.file)
    except CadError as e:
        fail(str(e))
    found = listing.rows(src)
    if args.match is not None:
        kept = [r for r in found if listing.matches(r, args.match)]
        if not kept:
            close = listing.close_names(found, args.match)
            if close:
                fail(i18n.t("No piece matches '{glob}'. Close names: {names}.", glob=args.match,
                            names=", ".join(close)), 1)
            fail(i18n.t("No piece matches '{glob}'. Run the command without --match to see every name.",
                        glob=args.match), 1)
        found = kept
    if point is not None:
        found = listing.near(found, point, args.within)
    units = args.cad_units or listing.file_units(src)
    if args.json:
        print(json.dumps(listing.to_json(listing.sort_rows(found, args.sort), units, str(args.file)), indent=2))
    else:
        guessed = src.kind == "mesh" and args.cad_units is None     # an STL/OBJ doesn't carry its unit
        print("\n".join(listing.table_lines(listing.sort_rows(listing.grouped(found), args.sort), units, guessed)))


def _parts(args) -> None:
    from .parts.model import PartError
    from .parts.stock import describe
    try:
        print(describe(args.name))
    except PartError as e:
        print(f"scrimmage: {e}", file=sys.stderr)
        sys.exit(2)


def _edit(args) -> None:
    import os
    import threading
    from .assembler import scenario_validate
    from .assembler.part_files import parts_dir_for
    from .assembler.server import App, remember_opened
    from .blocks.program import TestFileError
    from .cad import CadError
    from .cad.inventor_export import is_export
    from .assembler.templates import new_config, new_scenario

    def fail(msg: str) -> None:
        print(f"scrimmage: {msg}", file=sys.stderr)
        sys.exit(2)

    how = "create one with --new swerve, --new swerve-rev, --new differential or --new-scenario --robot CONFIG"
    if args.file is None and (args.new or args.new_scenario):
        fail(f"{'--new' if args.new else '--new-scenario'} needs FILE, the file to write")
    if args.new and args.new_scenario:
        fail("use --new (a robot config) or --new-scenario (a scenario), not both")
    inventor = args.file is not None and args.file.is_dir() and is_export(args.file)   # an Inventor export folder
    cad = inventor or (args.file is not None and args.file.suffix.lower() in (".step", ".stp", ".stl", ".obj"))
    if args.robot is not None and not args.new_scenario and not cad:
        fail("--robot goes with --new-scenario or a CAD file")
    if cad and args.robot is not None and not args.robot.is_file():
        fail(f"robot config {args.robot} not found")
    if args.new_scenario and args.robot is None:
        fail("--new-scenario needs --robot CONFIG (the robot config the scenario runs)")
    if args.new or args.new_scenario:
        if args.new_scenario:
            if not args.robot.is_file():
                fail(f"robot config {args.robot} not found")
            rel = Path(os.path.relpath(args.robot.resolve(), args.file.resolve().parent)).as_posix()
            text = new_scenario(rel)
        else:
            text = new_config(args.new)
        try:
            with open(args.file, "x", encoding="utf-8") as f:
                f.write(text)
        except FileExistsError:
            fail(f"{args.file} already exists; {'--new' if args.new else '--new-scenario'} won't overwrite it")
        except OSError as e:
            fail(str(e))
        print(f"wrote {args.file}")
        if args.new_scenario:
            res = scenario_validate.check(text, args.file)
            for e in res.errors:   # e.g. the robot config has errors: the editor opens it read-only and says why
                print(f"scrimmage: note: {e.message}", file=sys.stderr)
    elif args.file is not None and not args.file.exists():
        fail(f"{args.file} not found; {how}")
    if args.file is not None and args.file.is_file() and args.file.suffix.lower() == ".toml":
        from .testrange.check import what_it_is
        if what_it_is(args.file) == "range":
            fail(f"{args.file.name} is a range file (a season's field: its goals, pieces and starts), not a robot "
                 f"config, so the editor can't open it. Check it with: scrimmage range check {args.file}; see it "
                 f"with: scrimmage range view {args.file}; use it from a robot config's [range] file = "
                 f"\"{args.file.name}\" (docs/guide/test-range.md)")
        from .assembler.server_common import classify
        if classify(args.file) == "climb":
            from .assembler.app_files import _not_opened
            fail(_not_opened(args.file))
    parts_dir = (args.robot.resolve().parent / "parts" if cad and args.robot is not None
                 else parts_dir_for(args.file.resolve()) if inventor else None)
    if args.file is not None and not args.new and not args.new_scenario and _hand_over(args, parts_dir, inventor):
        return
    try:
        app = App(args.file, open_browser=not args.no_browser, port=args.port, parts_dir=parts_dir)
        url = app.start()
        if args.file is not None:
            remember_opened(args.file)
            app.remember_part()
    except OSError as e:
        if e.errno == errno.EADDRINUSE:
            fail(f"port {args.port} is in use; choose another with --port or leave it out")
        if getattr(e, "winerror", None) == WSAEACCES:
            # Windows' answer for a port another program holds exclusively, or one Windows keeps for itself
            fail(f"port {args.port} is in use (or reserved by Windows); choose another with --port or leave it out")
        fail(str(e))
    except CadError as e:   # an import-made part folder whose import file is gone
        fail(str(e))
    except TestFileError as e:   # a block test that can't be read
        fail(str(e))
    try:
        # Ctrl+C stops the server even when the parent started us with SIGINT ignored (Python then keeps it ignored).
        # Set before the URL is printed, inside the try: a Ctrl+C right after the URL appears must stop us cleanly.
        signal.signal(signal.SIGINT, signal.default_int_handler)
        _console_title("Scrimmage")
        # first, for a student who started Scrimmage from its shortcut: this console window is Scrimmage
        print(i18n.t("Scrimmage is running. Keep this window open while you use it; close it to stop Scrimmage."),
              flush=True)
        print(url, flush=True)
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        app.stop()


def _console_title(title: str) -> None:
    """Name the console window (Windows, when stdout is one: the Start-menu shortcut's window reads "Scrimmage")."""
    if sys.platform != "win32" or sys.stdout is None or not sys.stdout.isatty():
        return
    try:
        import ctypes
        ctypes.windll.kernel32.SetConsoleTitleW(title)
    except (AttributeError, OSError):
        pass


HANDOVER_PAUSE = 2.0   # s the hand-over's line stays on screen before its console window closes
HANDOVER_ERROR_PAUSE = 10.0   # ... and when it went wrong: long enough to read the reason


def _hand_over(args, parts_dir, inventor: bool) -> bool:
    """`scrimmage edit` on a part another Scrimmage already has open (a second Send to Scrimmage): that one reads it
    again and shows it, and this one says so and is done (assembler/running.py). False when there is none to hand
    over to: edit as usual."""
    from .assembler import running
    from .assembler.part_files import SUFFIX, part_path
    target = part_path(args.file, parts_dir)
    if target is None:
        return False
    rec = running.find(target)
    if rec is None:
        return False
    outcome, why = running.hand_over(rec, open_browser=not args.no_browser, inventor=inventor)
    if outcome == "gone":
        return False
    name = target.name[:-len(SUFFIX)] if target.name.endswith(SUFFIX) else target.name
    if outcome == "sent":
        print(i18n.t("Sent to the Scrimmage already open for {name}.", name=name), flush=True)
        if args.no_browser:
            print(running.url(rec), flush=True)
    elif outcome == "failed":
        print(i18n.t("The Scrimmage already open for {name} couldn't read the new export: {why}", name=name, why=why),
              file=sys.stderr, flush=True)
    else:       # alive but not answering: never a second Scrimmage on the same part
        print(i18n.t("The Scrimmage already open for {name} didn't answer. Look at its window: close it to start "
                     "again, then send again.", name=name), file=sys.stderr, flush=True)
    time.sleep(HANDOVER_PAUSE if outcome == "sent" else HANDOVER_ERROR_PAUSE)
    if outcome != "sent":
        sys.exit(1)
    return True


def _log_warnings(world) -> None:
    for w in world.warnings:
        logging.getLogger("scrimmage").warning(w)


def _serve(args, ap) -> None:
    try:
        config = load_config(args.config)
        set_sim_mode(config, args.sim_mode)
        if (unused := sim_mode_unused(config, args.sim_mode, launching=args.launch)) is not None:
            logging.getLogger("scrimmage").warning(unused)
        world = build_world(config)
        real_ds = config.real_ds if args.real_ds is None else args.real_ds
        bridge = Bridge(world, args.host, args.port, log_path=args.log, viewer=args.viewer, nt=not args.no_nt and config.nt,
                        speed=args.speed, step=args.step if args.step is not None else config.step,
                        odometry_topic=config.odometry_topic, nt_port=config.nt_port,
                        sim_mode=config.robot_program.sim_mode if args.launch and config.robot_program else None,
                        real_ds=real_ds)
    except (ConfigError, ValueError) as e:
        ap.error(str(e))
    _log_warnings(world)
    if args.launch and config.robot_program is None:
        ap.error("--launch needs a [robot_program] section in the config")
    if args.launch:
        from . import java_tools
        rp = config.robot_program
        missing = (java_tools.java_project_problem(config.path, rp.command, rp.cwd)
                   or java_tools.agent_missing_message(config.path, rp.command, rev=binds_rev(config.raw)))
        if missing:
            ap.error(missing)
        from .session import ds_ports_problem, lockstep_version_problem, real_ds_program
        if problem := lockstep_version_problem(config):
            ap.error(problem)
        if real_ds:
            if problem := ds_ports_problem():
                ap.error(problem)
            config = dataclasses.replace(config, robot_program=real_ds_program(config.robot_program))
    elif real_ds:
        print(REAL_DS_HAND_START, flush=True)
    # this computer's other simulations (simslots): a launched robot program serves NetworkTables on its own address
    from . import simslots
    from .nt_reader import nt_host
    from .session import alone_reason
    try:
        slot = simslots.claim(alone_reason(config, attach=not args.launch, real_ds=real_ds), "scrimmage serve",
                              port=config.nt_port)
    except simslots.SlotBusy as e:
        print(f"scrimmage: {e}", file=sys.stderr)
        sys.exit(2)
    if args.launch:
        bridge.nt_host = slot.host
    if bridge.want_nt:
        print(f"NetworkTables: {bridge.nt_host or nt_host()}:{config.nt_port} (point a dashboard there)", flush=True)

    robot = follow = None

    async def go() -> None:
        nonlocal robot, follow
        task = asyncio.create_task(bridge.run())
        bridge.agent_state = lambda: robot.agent_state() if robot is not None else None
        bridge.rev_state = lambda: robot.rev_state if robot is not None else None
        bridge.grapple_state = lambda: robot.grapple_state if robot is not None else None
        if config.robot_program is not None:
            bridge.robot_language = robot_language(config.robot_program.command)
        try:
            if args.launch:
                # don't wait forever if the server fails to start (port in use): `await task` raises below
                listening = asyncio.ensure_future(bridge.listening.wait())
                await asyncio.wait({task, listening}, return_when=asyncio.FIRST_COMPLETED)
                listening.cancel()
            if args.launch and bridge.listening.is_set():
                p = config.robot_program
                robot = RobotProcess(p.command, p.cwd, p.env, clock=lambda: world.time, echo=True, nt_host=slot.host,
                                     nt_port=config.nt_port)
                await robot.start(bridge.bound_port)
            if real_ds:
                from .session import DS_LISTEN_TIMEOUT
                rp = config.robot_program
                follow = asyncio.create_task(_follow_real_ds(
                    bridge, rp.start_timeout if rp is not None else DS_LISTEN_TIMEOUT, launched=robot is not None))
                follow.add_done_callback(_follow_ended)
            await task
        finally:
            if follow is not None:
                follow.cancel()
            if robot is not None:
                await robot.stop()

    try:
        asyncio.run(go())
    except KeyboardInterrupt:
        pass
    except (RuntimeError, OSError) as e:  # couldn't launch the robot program, or bind the port
        print(f"scrimmage: {e}", file=sys.stderr)
        sys.exit(2)
    finally:
        slot.release()
    sys.exit(bridge.exit_code)


def _follow_ended(task: asyncio.Task) -> None:
    """_follow_real_ds stopped: log why, unless serve cancelled it on the way out."""
    if not task.cancelled() and (e := task.exception()) is not None:
        logging.getLogger("scrimmage").error("following the real Driver Station stopped: %s", e, exc_info=e)


async def _follow_real_ds(bridge: Bridge, timeout: float, launched: bool) -> None:
    """serve with the real DS: log what the DS is doing, from the robot program's own reports. Once `timeout` wall
    seconds have passed since the launch (or since the robot program connected, when serve didn't launch it), say so
    if the robot program isn't listening for the DS. It looks every 0.1 s, so a state the DS holds for less than that
    (a mode switched there and back) may not be logged; a failure here is logged by _follow_ended."""
    from .checks import shown
    from .session import ds_socket_problem
    log = logging.getLogger("scrimmage")
    check_at = time.monotonic() + timeout if launched else None
    last = None
    while True:
        if check_at is None and bridge.ws is not None:
            check_at = time.monotonic() + timeout
        if check_at is not None and time.monotonic() >= check_at:
            check_at = math.inf
            if (note := ds_socket_problem()) is not None:
                log.warning("%s", shown(note))
        if (line := real_ds_line(real_ds_report(bridge.hal, bridge.ds_quiet()))) != last:
            last = line
            log.info("%s", line)
        await asyncio.sleep(0.1)


def _run(args, ap) -> int:
    if args.real_ds:
        ap.error(REAL_DS_REFUSED)
    if len(args.scenario) == 1:
        try:
            return _run_one(args, ap, args.scenario[0], args.out, several=args.one_of_several)
        except _CantRun as e:   # --one-of-several: worded as among several (_run_parallel starts it so)
            print(i18n.t("scrimmage: {path}: {problem}", path=args.scenario[0], problem=e), file=sys.stderr)
            return 2
    jobs = args.jobs if args.jobs is not None else default_jobs()
    from . import simslots
    if jobs > 1 and simslots.one_address():
        jobs = 1     # macOS: robot programs have one NetworkTables address, so one simulation at a time
    if jobs > 1:
        codes = _run_parallel(args, jobs)
    else:
        # one after another: a file that can't run reported and skipped, then one line each
        codes, stems = [], set()
        for path in args.scenario:
            out = None
            if args.out is not None:
                stem, n = path.stem, 2
                while stem in stems:
                    stem, n = f"{path.stem}-{n}", n + 1
                stems.add(stem)
                out = args.out / stem
            try:
                code = _run_one(args, ap, path, out, several=True)
            except _CantRun as e:
                print(i18n.t("scrimmage: {path}: {problem}", path=path, problem=e), file=sys.stderr)
                code = 2
            codes.append(code)
            print()
    # the CLI prints American English (the en-US guard); the words are wrapped like any other
    words = {0: "PASS ", 1: "FAIL ", 2: "ERROR"}     # as each report's own summary line starts
    passed = codes.count(0)
    print(i18n.tn("{passed} of {count} scenario passed", "{passed} of {count} scenarios passed", len(codes),
                  passed=passed))
    for path, code in zip(args.scenario, codes):
        print(i18n.t("  {result}  {path}", result=words.get(code, "ERROR"), path=path))
    return max(codes)


class _CantRun(Exception):
    """A scenario among several that can't be loaded: reported, and the others still run."""


def _report_dirs(args) -> list[Path]:
    """Each scenario's report folder: <out>/<stem> with --out, else runs/<stem>-<timestamp>; a stem met again gets
    -2, -3, ... (they start at once, so the same second)."""
    stems: set[str] = set()
    when = f"{datetime.now():%Y%m%d-%H%M%S}"
    dirs = []
    for path in args.scenario:
        stem, n = path.stem, 2
        while stem in stems:
            stem, n = f"{path.stem}-{n}", n + 1
        stems.add(stem)
        dirs.append(args.out / stem if args.out is not None else runs_folder(Path("runs")) / f"{stem}-{when}")
    return dirs


def _runs_alone(path: Path, sim_mode: str | None) -> bool:
    """Should this scenario run by itself, with no other at once? Its robot must run alone (simslots: Phoenix 6
    devices, a robot program serving NetworkTables on every address), or runs in real time, which other simulations
    would slow. _CantRun when the file doesn't load."""
    from .scenario_runner import config_for
    from .session import alone_reason, lockstep_platform
    try:
        scenario = load_scenario(path)
        config = config_for(scenario, load_config(scenario.config_path))
        set_sim_mode(config, sim_mode)
    except (ScenarioError, ConfigError, ValueError) as e:
        raise _CantRun(str(e)) from None
    if alone_reason(config, real_ds=False) is not None:
        return True
    rp = config.robot_program
    language = robot_language(rp.command)
    lockstep = lockstep_platform() is not None and (
        (language == "python" and "--scrimmage-lockstep" in rp.command)
        or (language == "java" and any("scrimmage.init.gradle" in c for c in rp.command))
        or (language is None and "--lockstep" in rp.command))    # the test suite's fake robot
    return not lockstep


def _child_command(args, path: Path, out: Path) -> list[str]:
    """`scrimmage run` for one of several scenarios, in a process of its own."""
    cmd = [sys.executable, *(["-s"] if sys.flags.no_user_site else []), "-m", "scrimmage", *_GLOBAL_ARGS, "run",
           str(path), "--out", str(out), "--one-of-several"]
    if args.sim_mode:
        cmd += ["--sim-mode", args.sim_mode]
    if args.speed is not UNSET:
        cmd += ["--speed", "max" if args.speed is None else repr(args.speed)]
    if args.verbose:
        cmd.append("-v")
    return cmd


def _run_parallel(args, jobs: int) -> list[int]:
    """Several scenarios, `jobs` at once, each in a process of its own (`scrimmage run` with one file): each robot
    program serves NetworkTables on its own address (simslots). What each prints comes out whole when it finishes,
    so two runs' lines never mix; the ones that run alone (_runs_alone) come after the others, one at a time. A file
    that can't load is reported first. The exit codes, in the files' order."""
    import subprocess
    import threading
    from concurrent.futures import ThreadPoolExecutor
    dirs = _report_dirs(args)
    codes: list[int | None] = [None] * len(args.scenario)
    together, alone = [], []
    for i, path in enumerate(args.scenario):
        try:
            (alone if _runs_alone(path, args.sim_mode) else together).append(i)
        except _CantRun as e:
            print(i18n.t("scrimmage: {path}: {problem}", path=path, problem=e), file=sys.stderr)
            print()
            codes[i] = 2
    printing = threading.Lock()
    procs: set[subprocess.Popen] = set()
    stopping = threading.Event()

    def one(i: int) -> None:
        if stopping.is_set():
            return
        p = subprocess.Popen(_child_command(args, args.scenario[i], dirs[i]), stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
        procs.add(p)
        try:
            out, err = p.communicate()
        finally:
            procs.discard(p)
        with printing:
            sys.stdout.write(out)
            sys.stdout.flush()
            sys.stderr.write(err)
            sys.stderr.flush()
            print(flush=True)
        codes[i] = p.returncode if p.returncode in (0, 1) else 2

    try:
        with ThreadPoolExecutor(max_workers=min(jobs, max(1, len(together)))) as pool:
            for _ in pool.map(one, together):
                pass
        for i in alone:
            one(i)
    except KeyboardInterrupt:
        stopping.set()
        for p in list(procs):
            p.terminate()
        raise
    return [2 if c is None else c for c in codes]


def _run_one(args, ap, path: Path, out: Path | None, several: bool = False) -> int:
    try:
        scenario = load_scenario(path)
        config = load_config(scenario.config_path)
        world = build_world(config)
        validate(scenario, world)
    except (ScenarioError, ConfigError, ValueError) as e:
        if several:
            raise _CantRun(str(e)) from None
        ap.error(str(e))
    _log_warnings(world)
    if out is None:
        out = runs_folder(Path("runs")) / f"{scenario.path.stem}-{datetime.now():%Y%m%d-%H%M%S}"
    try:
        report = asyncio.run(run_scenario(scenario, out, speed=args.speed, sim_mode=args.sim_mode))
    except Exception as e:  # KeyboardInterrupt and SystemExit go through
        if args.verbose:
            traceback.print_exc()
        print(f"scrimmage: {e}", file=sys.stderr)
        return 2
    print(report.summary())
    print(f"report: {out / 'report.md'}")
    return report.exit_code


if __name__ == "__main__":
    main()
