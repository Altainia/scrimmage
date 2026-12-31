"""MCP server: lets an agent run a robot program in scrimmage and "step, look, poke".

Run as `scrimmage-mcp` (stdio). Register it with an MCP client, e.g. Claude Code:
    claude mcp add scrimmage -- /path/to/.venv/bin/scrimmage-mcp

stdout carries the MCP protocol, so nothing here may print to it; logging goes to stderr.
"""

from __future__ import annotations

import asyncio
import functools
import json
import logging
import math
import signal
import sys
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import i18n
from .config import ConfigError
from .lockstep import parse_speed
from .scenario import ScenarioError, load_scenario, runs_folder
from .scenario_runner import REAL_DS_REFUSED, run_scenario as _run_scenario
from .session import Session, SessionError

MAX_ADVANCE = 60.0
MAX_IMAGES = 6

INSTRUCTIONS = """\
scrimmage simulates a WPILib (FRC) robot program in a physics world. Typical loop:
start_session(config=<robot config .toml>) -> set_mode("auto") -> advance(seconds) -> screenshot("top") / get_state()
-> edit robot code -> restart_robot() -> repeat. The simulation is held (paused, robot code included) between calls,
so take your time (except robots with Phoenix 6 devices, and sessions the FRC Driver Station app drives
(start_session(real_ds=true)): they run in real time and keep running between calls). Every result includes t, the simulated time in seconds. Pokes (set_pose, push, move_body) change
physics only; the robot's own odometry isn't told. run_scenario runs a scenario file's checks and returns its report.
Field positions and directions (get_state's pose, set_pose, push, move_body, a camera's lookat and azimuth, scenario
pose checks) are in WPILib 2027's field frame: meters from the field's center, +x toward the blue alliance wall,
degrees counterclockwise from +x.

The component bench (bench_check, bench_run, bench_sweep, bench_compare, bench_gallery, bench_focus, bench_fit) tries a mechanism idea with
game pieces, no robot or session needed: write a bench file (TOML) with your own file tools, following {bench_docs}
(examples, each written as a student's idea: {bench_examples}), then bench_check it and bench_run it. Pass absolute
paths. A Bench tab (`scrimmage edit <folder>`) may be showing the session: bench_focus pins the numbers you are
talking about there. bench_fit turns a ball shooter idea into the table a robot's [shooter] fit shoots from.

Block tests (test_run, test_sweep, test_spread) try a mechanism on a robot with no robot program: write a test file
(<name>.test.toml) with your own file tools, then test_run it. test_sweep tries one number in the test or the robot at
several values; test_spread tries the floor ball at each placement of the test's floor spread. Pass absolute paths.
Each run is kept next to the test file, where the app's Test tab can replay it.

Results are in fixed units whatever the web app's Units setting (Imperial or Metric): numbers are SI unless a key
names its unit (min_in, extension_m); run_scenario's messages are in meters, the bench headlines in m/s, N and m,
and the words of test_run, test_sweep and test_spread in inches and psi (a drive's distance, a block whose unit is
"m" and Setup's partner overlap in meters). Files written for people (report.md, summary.txt, pictures) follow the
setting.
"""


def _instructions() -> str:
    """INSTRUCTIONS with the bench docs' and examples' full paths when scrimmage runs from its checkout (pip install
    -e), so an agent started in another folder can find them; else where they are in the repository."""
    root = Path(__file__).resolve().parent.parent
    docs, examples = root / "docs" / "reference" / "bench.md", root / "examples" / "bench"
    if docs.is_file() and examples.is_dir():
        return INSTRUCTIONS.format(bench_docs=str(docs), bench_examples=str(examples))
    return INSTRUCTIONS.format(bench_docs="docs/reference/bench.md in the scrimmage repository",
                               bench_examples="examples/bench/ there")


INSTRUCTIONS = _instructions()

server = MCPServer(name="scrimmage", instructions=INSTRUCTIONS)
_session: Session | None = None
_session_lock: asyncio.Lock | None = None  # start_session / stop_session run one at a time
_lock_loop: asyncio.AbstractEventLoop | None = None


def _lock() -> asyncio.Lock:
    """The session lock, created on first use in the running loop (a lock is bound to one loop)."""
    global _session_lock, _lock_loop
    loop = asyncio.get_running_loop()
    if _session_lock is None or _lock_loop is not loop:
        _session_lock, _lock_loop = asyncio.Lock(), loop
    return _session_lock


def _tool():
    """Register an MCP tool (server.tool()) that runs inside i18n.machine(): what it returns is American English
    whatever the Language setting, as its numbers are in fixed units (L2), while the files it writes for people follow
    the setting. Every tool is registered through this, so none is missed (tests/test_mcp_language.py lists them);
    its work in a worker thread enters the guard again (_in_thread: a thread doesn't inherit it)."""
    def register(fn):
        @functools.wraps(fn)
        async def guarded(*args, **kwargs):
            with i18n.machine():
                return await fn(*args, **kwargs)
        guarded.machine_guard = True
        server.tool()(guarded)
        return guarded
    return register


async def _in_thread(fn, *args):
    """`fn(*args)` in a worker thread, inside i18n.machine() there too."""
    def work():
        with i18n.machine():
            return fn(*args)
    return await asyncio.to_thread(work)


def _json(d: Any) -> str:
    return json.dumps(d, separators=(",", ":"), default=str)


def _fail(e: Exception) -> ToolError:
    if isinstance(e, SessionError):
        return ToolError(_json(e.to_dict()))
    return ToolError(str(e))


def _need() -> Session:
    if _session is None:
        raise ToolError("no session: call start_session(config=...) first")
    return _session


def _check_seconds(seconds: float) -> None:
    if isinstance(seconds, bool) or not 0 < seconds <= MAX_ADVANCE:  # NaN fails the comparison too
        raise ToolError(f"seconds must be > 0 and at most {MAX_ADVANCE:g} per call")


@_tool()
async def start_session(config: str, attach: bool = False, viewer: bool = False, replace: bool = False,
                        speed: str | float = "max", sim_mode: str | None = None, real_ds: bool | None = None) -> str:
    """Start simulating a robot program. config: path to a robot config TOML (model, bindings, [robot_program]);
    a relative path is resolved against the MCP server's working directory, so prefer an absolute path.
    attach: wait for a robot program you start yourself instead of launching one. viewer: open a 3D window.
    speed: "max" (default) or a real-time factor (a number), used while advancing. replace: stop a running session
    first. sim_mode: "fast" or "phoenix", overriding the config's [robot_program] sim_mode (fast mode needs robot
    code that checks Scrimmage.fastMode()). real_ds: true lets the FRC Driver Station app drive the robot (the robot
    program listens for it; scrimmage then runs in real time and refuses set_mode, set_joystick and set_match), false
    makes scrimmage the Driver Station; leave it out for the config's [driver_station] real. The session starts held
    at t=0, disabled."""
    global _session
    async with _lock():
        if _session is not None:
            if not replace:
                raise ToolError("a session is already running: call stop_session first, or pass replace=true")
            old, _session = _session, None
            await old.stop()
        try:
            s = Session(Path(config).expanduser(), attach=attach, viewer=viewer, speed=parse_speed(str(speed)),
                        sim_mode=sim_mode, real_ds=real_ds, who="the agent's session")
            result = await s.start()
        except (SessionError, ConfigError, ValueError) as e:
            raise _fail(e) from None
        _session = s
        return _json(result)


@_tool()
async def stop_session() -> str:
    """Stop the session and the robot program."""
    global _session
    async with _lock():
        if _session is not None:
            old, _session = _session, None
            await old.stop()
    return _json({"stopped": True})


@_tool()
async def restart_robot() -> str:
    """Restart the robot program (e.g. after editing its code) and reset the world to t=0, disabled. The game data
    and match settings stay: a restart is the same match."""
    try:
        return _json(await _need().restart_robot())
    except SessionError as e:
        raise _fail(e) from None


@_tool()
async def session_status() -> str:
    """Whether a session is running, lockstep is active, and which HAL devices the robot program created;
    nt_address is where its robot program serves NetworkTables (port 5810), where a dashboard connects."""
    return _json(_session.status() if _session is not None else {"session": None})


@_tool()
async def robot_parts() -> str:
    """The robot's part instances (name, source, attach, slots with kind and device ID, mounts, joints) when it is
    built from [[part]] entries; an error for a hand-written [model] mjcf robot."""
    tree = _need().world.part_tree()
    if tree is None:
        raise ToolError("this robot uses a hand-written model, not parts")
    return _json(tree)


@_tool()
async def inspect_robot(season: int | None = None) -> str:
    """The session's robot against a season's size and weight rules, as `scrimmage inspect` does: measured at the
    robot's start pose, not the live one: with an [inspection] section and no season given, the measurement the session's
    world took when it was made; otherwise a fresh world from the session's config. season: the year whose rules to
    use; leave it out for the config's [inspection] season, else its [range] file's year, else the newest. Returns
    {season, reason, lines: [{key, rule, measured, limit, over, estimate, text}], notes, not_checked, advice,
    monitor}:
    numbers in SI (m, kg), over > 0 when over the limit by that much, estimate when it rests on an estimated battery or
    bumper mass. monitor: with an [inspection] section, the live session's breach notes since its last reset
    (height, reach or diameter over a match limit during the run); null without the section."""
    s = _need()
    from .config import build_world
    from .inspection.report import inspect_world, line_dict
    from .inspection.spec import check_override
    mon = s.world.inspection if s.world is not None else None
    # With an [inspection] section the world measured the robot as it was made: use that unless another season is asked.
    known = mon.start if mon is not None and season is None else None

    def work():
        if season is not None:
            check_override(season, "season")
        return known or inspect_world(build_world(s.config), s.config.raw, season)
    try:
        r = await _in_thread(work)
    except (ConfigError, ValueError) as e:
        raise _fail(e) from None
    return _json({"season": r.season.year, "reason": r.reason,
                  "lines": [line_dict(x, False) for x in r.lines],
                  "notes": [str(n) for n in r.notes], "not_checked": list(r.not_checked), "advice": str(r.advice) if r.advice is not None else None,
                  "monitor": [str(n) for n in mon.notes(mon.episode)] if mon is not None else None})


@_tool()
async def advance(seconds: float) -> str:
    """Run the simulation forward by `seconds` (at most 60), then hold it again. Returns the state and any new
    robot console lines."""
    _check_seconds(seconds)
    try:
        return _json(await _need().advance(seconds))
    except SessionError as e:
        raise _fail(e) from None


@_tool()
async def set_mode(mode: str, opmode: str | None = None) -> str:
    """Set the Driver Station mode: disabled, auto, teleop or utility (WPILib 2027's name for test mode; "test" is
    taken too). Takes effect on the next advance. A WPILib 2027 OpModeRobot runs nothing until an opmode is
    selected: get_state lists the robot's under "opmodes"; `opmode` names one of the mode's (with only one, it is
    picked by itself). Disabling keeps the selection."""
    try:
        return _json(_need().set_mode(mode, opmode))
    except SessionError as e:
        raise _fail(e) from None


@_tool()
async def set_match(station: str | None = None, fms: bool | None = None, timer: bool | None = None,
                    game_data: str | None = None, auto_seconds: float | None = None,
                    teleop_seconds: float | None = None) -> str:
    """Set what the Driver Station tells the robot about the match; leave out what shouldn't change. Sent on the
    next advance, in any mode (no wait for Teleop, unlike the Drive tab's box); get_state reports it under "match".

    station: the alliance and driver station, red1-red3 or blue1-blue3 (getAlliance, getLocation).
    fms: whether the field (FMS) is attached (isFMSAttached).
    timer: true counts the match time down in sim time while enabled, from auto_seconds when Auto starts and from
        teleop_seconds when Teleop starts; it holds while disabled. false sends -1 (getMatchTime).
    game_data: the field's game data, up to 64 bytes (64 plain letters, digits or punctuation), e.g. "R"
        (getGameData, or get_game_data in RobotPy); "" clears it.
    auto_seconds, teleop_seconds: each phase's length, from the next time it starts (2026: 20 and 140)."""
    try:
        return _json(_need().set_match(station, fms, timer, game_data, auto_seconds, teleop_seconds))
    except SessionError as e:
        raise _fail(e) from None


@_tool()
async def set_joystick(port: int, axes: list[float] | None = None, buttons: list[bool] | None = None,
                       povs: list[int] | None = None) -> str:
    """Set a joystick (port 0-5): axes in [-1, 1], buttons (index 0 = button 1), POV angles (-1 = centered)."""
    try:
        return _json(_need().set_joystick(port, axes, buttons, povs))
    except SessionError as e:
        raise _fail(e) from None


@_tool()
async def get_state() -> str:
    """Ground-truth pose (the field frame: m from the field's center, degrees CCW from +x), speed, battery voltage, motor commands/currents, joint positions, the
    match data the Driver Station sends (see set_match); with pneumatic cylinders, the air (stored and working psi,
    compressor on, each rod's extension_m in meters); with a [partner] robot, its height_in, tilt_deg and moved_in
    from where it settled; with [[sensor]]s, each one's reading (kind, on, distance_m in meters, the named color a
    color sensor sees), read again after set_pose or move_body."""
    try:
        return _json(_need().state())
    except SessionError as e:
        raise _fail(e) from None


@_tool()
async def get_hal(device_filter: str = "") -> str:
    """Raw HAL values the robot program reported, by "type/device"; device_filter matches a substring."""
    try:
        return _json(_need().hal(device_filter))
    except SessionError as e:
        raise _fail(e) from None


@_tool()
async def get_console(since: int = 0) -> str:
    """Robot program console lines (with simulated timestamps) from line index `since`; returns `next`."""
    try:
        return _json(_need().console(since))
    except SessionError as e:
        raise _fail(e) from None


@_tool()
async def nt_list(prefix: str = "/") -> str:
    """List the robot's NetworkTables topics under a prefix."""
    try:
        return _json(_need().nt_list(prefix))
    except SessionError as e:
        raise _fail(e) from None


@_tool()
async def nt_get(topics: list[str]) -> str:
    """Read NetworkTables values (e.g. "/Telemetry/Gyro deg"). Values lag the simulation by up to ~0.1 s."""
    try:
        return _json(_need().nt_get(topics))
    except SessionError as e:
        raise _fail(e) from None


@_tool()
async def set_pose(x: float, y: float, heading_deg: float) -> str:
    """Teleport the robot to (x, y, heading_deg) in the field frame (physics only; the robot's odometry isn't reset).
    For a parts robot the pose is where the start-pose frame goes; get_state reports the root body, which may be
    offset from it."""
    try:
        return _json(_need().set_pose(x, y, heading_deg))
    except SessionError as e:
        raise _fail(e) from None


@_tool()
async def push(force_n: float, direction_deg: float, duration_s: float) -> str:
    """Push the robot with a horizontal force (N) toward direction_deg (the field frame's, CCW from +x) for duration_s
    of simulated time (at most 60). This advances time."""
    _check_seconds(duration_s)
    try:
        return _json(await _need().push(force_n, direction_deg, duration_s))
    except SessionError as e:
        raise _fail(e) from None


@_tool()
async def move_body(name: str, x: float, y: float, z: float | None = None, yaw_deg: float | None = None) -> str:
    """Move an object in the world (a free body or a named static geom such as "obstacle") to x, y (the field frame)
    and yaw_deg (CCW from the field's +x); z, its height, and its heading stay when not given."""
    try:
        return _json(_need().move_body(name, x, y, z, yaw_deg))
    except SessionError as e:
        raise _fail(e) from None


@_tool()
async def screenshot(view: str = "follow", width: int = 960, height: int = 600, paths: bool = True,
                     camera: dict | None = None) -> list:
    """A picture of the world (width/height 16-4096). view: "follow" (camera behind the robot), "top" (whole field;
    ground-truth path in green, odometry in orange), "camera:<name>" (a camera in the model), or "free"
    (camera={lookat:[x,y,z], distance, azimuth, elevation}; lookat and azimuth in the field frame)."""
    s = _need()
    try:
        png = await s.screenshot_png(view, width=width, height=height, paths=paths, camera=camera)
    except SessionError as e:
        raise _fail(e) from None
    return [_json({"t": round(s.t, 4), "view": view}), Image(data=png, format="png")]


@_tool()
async def contact_sheet(seconds: float, frames: int = 8, view: str = "follow", width: int = 480, height: int = 300,
                        paths: bool = True, camera: dict | None = None) -> list:
    """Advance `seconds` (at most 60), capturing `frames` (1-16) pictures at equal steps, as one grid image.
    view: "follow", "top", "camera:<name>" or "free" (with camera={...}), as for screenshot. width/height are the
    size of each frame, 16-4096."""
    _check_seconds(seconds)
    s = _need()
    try:
        png = await s.contact_sheet(seconds, frames, view, width=width, height=height, paths=paths, camera=camera)
        state = s.state()
    except SessionError as e:
        raise _fail(e) from None
    return [_json(state), Image(data=png, format="png")]


@_tool()
async def run_scenario(path: str, out_dir: str | None = None, real_ds: bool | None = None) -> list:
    """Run a scenario file (steps, checks, screenshots). Uses the current session if its config matches (the robot
    is restarted); otherwise runs standalone in its own session, beside an open one with another config (each robot
    program has its own NetworkTables address; a robot that must run alone, with Phoenix 6 devices, is refused while
    another simulation runs). Returns the report (with mode "session" or
    "standalone") and up to 6 of its screenshots. out_dir defaults to runs/<scenario>-mcp, relative to the server's
    working directory, and is overwritten each run. real_ds=true is refused: the scenario is the Driver Station.
    Check messages are in meters whatever the Units setting; report.md follows the setting."""
    if real_ds:
        raise ToolError(REAL_DS_REFUSED)
    try:
        sc = load_scenario(Path(path).expanduser())
    except (ScenarioError, ConfigError) as e:
        raise _fail(e) from None
    out = Path(out_dir).expanduser() if out_dir else runs_folder(Path("runs")) / f"{sc.path.stem}-mcp"
    if _session is None:
        use, note = None, "no session is open; ran in a standalone session"
    elif _session.config.path != sc.config_path:
        use, note = None, (f"the open session runs another config ({_session.config.path}); ran in a standalone "
                           "session beside it")
    else:
        speed = "max" if _session.speed is None else _session.speed
        use, note = _session, (f"ran in the open session at its speed ({speed}); the scenario's speed "
                               f"({'max' if sc.speed is None else f'{sc.speed:g}'}) is ignored here")
    try:
        report = await _run_scenario(sc, out, session=use)
        names = [n for step in report.steps for n in step.screenshots]
        shown = names[:MAX_IMAGES]
        images = [Image(data=(out / n).read_bytes(), format="png") for n in shown]
        info = {**report.to_dict(), "out_dir": str(out.resolve()), "mode": "session" if use else "standalone",
                "images_returned": len(images), "images_total": len(names)}
        if use:
            info["speed"] = "max" if use.speed is None else use.speed
        if note:
            info["note"] = note
    except Exception as e:
        raise ToolError(f"run_scenario failed: {e!r}; any partial report is in {out}") from None
    return [_json(info), *images]


# ----------------------------------------------------------------------------------------------------- the bench
# Bench tools never touch the robot session: each builds its own MuJoCo model, and the work (MuJoCo, rendering, file
# writing) runs in a worker thread so the event loop, and any open session, carries on.

def _bench_errors():
    from .bench.run import BenchRunError
    from .bench.spec import BenchError
    from .render import RenderUnavailable
    return (BenchError, BenchRunError, RenderUnavailable, OSError, ValueError)


def _bench_path(path: str) -> Path:
    return Path(path).expanduser().resolve()


async def _bench_call(fn, *args):
    try:
        return await _in_thread(fn, *args)
    except _bench_errors() as e:
        raise ToolError(str(e)) from None


def _bench_recorded(kind: str, files: list[Path], out: Path, folder: Path | None = None):
    """Inside the worker thread: the folder's run lock and run log (source "agent") around one bench job."""
    from .bench import session
    return session.recorded(folder or files[0].parent, kind, files, out, "agent")


def _machine_headlines(result) -> list[str]:
    """A bench run's headlines as they were before the Units setting (meters, m/s, N), whatever the setting: an MCP
    result doesn't change with it (the files the tool writes, summary.txt and the pictures, are in the setting, as the
    Bench tab's)."""
    from . import units
    from .bench.report import headlines
    with units.fixed("metric"):   # report.py's headline helpers write metric exactly as they always did
        return headlines(result)


def _bench_ideas(results, files) -> list[dict]:
    from .bench.report import energy_failures
    return [{"file": str(f), "name": r.bench.name, "author": r.bench.author, "idea": r.bench.idea,
             "headlines": _machine_headlines(r), "energy_failures": energy_failures(r)}
            for f, r in zip(files, results)]


def _warnings(benches) -> list[str]:
    return list(dict.fromkeys(w for b in benches for w in b.warnings))


def _metric_rows(rows) -> list[dict]:
    import math
    return [{**combo, **{k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in row.metrics.items()}}
            for combo, row in rows]


@_tool()
async def bench_check(path: str) -> str:
    """Check a bench file (TOML) without running it: unknown keys, bad values, an inlet that overlaps a shape. Fast;
    run it after every edit. path: give an absolute path (a relative one resolves against the MCP server's working
    directory). Returns {"ok": true, "summary": "ok: <name>: 2 wheels, ...", "warnings": [...], "problems":
    [{level, key, message}]} (warnings don't stop a run, e.g. a custom ball borrowing a preset's numbers or a moving
    part overlapping another shape: tell the room); errors are all reported at once, each naming the bad key and
    listing the valid ones."""
    from .bench.compare import check_problems
    bench, summary, problems = await _bench_call(check_problems, _bench_path(path))
    return _json({"ok": True, "summary": summary, "warnings": [p.message for p in problems if p.level == "warning"],
                  "problems": [{"level": p.level, "key": p.key, "message": p.message} for p in problems]})


@_tool()
async def bench_focus(path: str, keys: list[str]) -> str:
    """Pin the numbers you are talking about on the Bench tab (`scrimmage edit <folder>`), if one is open: the fields
    for these keys float to the top of that bench file's page. keys: dotted keys such as "wheel.top.diameter",
    "run.duration" or "bar.kicker.spring"; each is checked against the file (an unknown key or name is an error
    listing the valid ones). path: an absolute path. Returns {"ok": true, "focus": [...]}, newest first."""
    file = _bench_path(path)

    def work():
        from .bench import session
        from .bench.spec import _check_path, _read_toml
        raw = _read_toml(file)
        for k in keys:
            _check_path(raw, k)
        session.bump(file.parent, file, keys)
        return {"ok": True, "focus": session.focus(file.parent, file)}

    return _json(await _bench_call(work))


@_tool()
async def bench_run(path: str, out_dir: str | None = None) -> list:
    """Run a bench file (ignoring its [sweep]): returns the headlines (plain words for the room, UNCALIBRATED last;
    in meters, m/s and N whatever the Units setting, while summary.txt and the pictures follow the setting),
    then the side path picture (the mechanism with every piece's path, green out, red jammed, orange escaped), a top
    view when pieces move across, and the pass contact sheet (frames of one piece going through). Show the room the
    pictures and read them the headlines. path: an absolute path. out_dir (absolute) defaults to
    <file's folder>/<file stem>-results/, where the tables (summary.txt, pieces/shafts/loads CSVs), the pictures and
    pass.gif are written; it is overwritten each run. "warnings" are things to tell the room that didn't stop the
    run; "energy_failures" over 0 means the simulation went wrong (a headline says so): try a smaller [run]
    timestep."""
    file = _bench_path(path)

    def work():
        want = Path(out_dir).expanduser() if out_dir else file.parent / f"{file.stem}-results"
        with _bench_recorded("run", [file], want):
            return _run_locked(file, want)

    def _run_locked(file, want):
        from .bench.pictures import PICTURE_TRACE_HZ, write_pictures
        from .bench.report import energy_failures, write_results
        from .bench.run import run_bench
        from .bench.spec import load_bench
        from .render import RenderUnavailable
        bench = load_bench(file)
        result = run_bench(bench, trace_hz=PICTURE_TRACE_HZ)
        out = write_results(result, want)
        info = {"name": bench.name, "author": bench.author, "idea": bench.idea, "headlines": _machine_headlines(result),
                "warnings": _warnings([bench]), "energy_failures": energy_failures(result),
                "out_dir": str(out.resolve())}
        try:
            pictures = write_pictures(result, out)
        except RenderUnavailable as e:
            info["pictures"] = f"no pictures: {e}"
            pictures = []
        order = {"path_side.png": 0, "path_top.png": 1, "pass.png": 2}
        shown = sorted((p for p in pictures if p.name in order), key=lambda p: order[p.name])
        info["files"] = sorted(p.name for p in out.iterdir())
        return info, [p.read_bytes() for p in shown]

    info, pngs = await _bench_call(work)
    return [_json(info), *(Image(data=png, format="png") for png in pngs)]


@_tool()
async def bench_sweep(path: str, out_dir: str | None = None) -> list:
    """Run every combination of a bench file's [sweep] table (dotted keys, list entries by name, e.g.
    "wheel.top.diameter" = [0.06, 0.08]): returns one row per combination (the swept values, then out, jammed,
    exit_speed, elevation_deg, speed_drop_pct, peak_load_n and more; null where there is nothing to measure) and the
    charts as images. Every combination is checked before the first runs. path: an absolute path. out_dir (absolute)
    defaults to <file's folder>/<file stem>-results/ (results.csv and the chart PNGs)."""
    file = _bench_path(path)

    def work():
        out = Path(out_dir).expanduser() if out_dir else file.parent / f"{file.stem}-results"
        with _bench_recorded("sweep", [file], out):
            return _sweep_locked(file, out)

    def _sweep_locked(file, out):
        from .bench import compare
        from .bench.fields import key_kind
        from .bench.report import bench_estimates, bench_uncalibrated
        from .bench.run import run_bench
        from .bench.spec import BenchError
        from .launcher import report
        bench, benches = compare.sweep_benches(file)
        if not bench.sweep:
            raise BenchError("no [sweep] section: use bench_run for one run")
        rows = compare.rows([(c, run_bench(b)) for c, b in benches])
        out.mkdir(parents=True, exist_ok=True)
        report.write_csv(rows, out / "results.csv", compare.BENCH_METRICS)
        charts = report.write_charts(rows, bench.charts or compare.default_charts(list(bench.sweep)), out, None,
                                     compare.BENCH_METRICS, compare.CHART_KINDS, footer=bench_estimates(bench),
                                     shown=compare.SHOWN, swept=key_kind)
        info = {"rows": _metric_rows(rows), "out_dir": str(out.resolve()), "warnings": _warnings([bench]),
                "uncalibrated": bench_uncalibrated(bench)}
        if charts is None:
            info["charts"] = report.no_matplotlib()
        return info, [p.read_bytes() for p in charts or []][:MAX_IMAGES]

    info, pngs = await _bench_call(work)
    return [_json(info), *(Image(data=png, format="png") for png in pngs)]


@_tool()
async def bench_fit(path: str, shaft: str | None = None, speeds: list[float] | None = None,
                    hood_curve: str | None = None, hood_angles: list[float] | None = None, pieces: int | None = None,
                    out: str | None = None) -> list:
    """Fit a ball-shooter bench idea for a robot: run it at each wheel speed (rps of the lead shaft; default 6 from
    40% to 120% of its own target) and, for a hood that moves on the robot, at each exit angle (hood_curve: the idea's
    hood curve; hood_angles: degrees above horizontal), and write the table a robot config's [shooter] fit = "..."
    reads. shaft: the shaft the robot's shooter motor drives (needed when several have a target). pieces: pieces fed
    at each point (default the idea's own). Returns each point (rps, hood_deg, exit_speed m/s, elevation_deg,
    backspin_rps, contact_s, energy_j, counted, out_fraction), warnings, and the file written. path and out:
    absolute; out defaults to <file's folder>/<file stem>.fit.toml."""
    file = _bench_path(path)

    def work():
        import dataclasses
        from .bench import fit as bench_fit
        from .bench.fitfile import write_fit
        from .bench.spec import BenchError
        if (hood_curve is None) != (hood_angles is None):
            raise BenchError("hood_curve and hood_angles go together: a hood that moves needs both")
        target = Path(out).expanduser() if out else bench_fit.default_out(file)
        with _bench_recorded("fit", [file], target):
            fit = bench_fit.make_fit(file, shaft=shaft, speeds=speeds, pieces=pieces, out=target,
                                     hood=(hood_curve, list(hood_angles)) if hood_curve is not None else None)
            write_fit(fit, target)
        points = [{k: (None if isinstance(v, float) and v != v else v) for k, v in dataclasses.asdict(p).items()}
                  for p in fit.points]
        return {"points": points, "warnings": bench_fit.warnings(fit), "fit": str(target.resolve()),
                "use": f'[shooter] fit = "<path to {target.name} from the robot config>"'}, []

    info, _ = await _bench_call(work)
    return [_json(info)]


@_tool()
async def bench_compare(paths: list[str], feed_from: str | None = None, out_dir: str | None = None) -> list:
    """Run two or more bench files with the same piece: the first file's [piece], each file keeping its own [[inlet]]
    (where pieces go in is part of a design), shapes, shafts and outlets; feed_from gives every file that file's
    [piece] and [[inlet]] instead. Returns each idea's headlines, a table row per idea,
    and one picture with their side views side by side (each with its own scale bar). paths, feed_from: absolute
    paths. out_dir (absolute) defaults to <first file's folder>/compare-results/ (compare.csv, compare.png)."""
    files = [_bench_path(p) for p in paths]
    feed = _bench_path(feed_from) if feed_from else None

    def work():
        out = Path(out_dir).expanduser() if out_dir else files[0].parent / "compare-results"
        with _bench_recorded("compare", files, out):
            return _compare_locked(out)

    def _compare_locked(out):
        from PIL import Image as PILImage

        from .bench import compare, gallery
        from .bench.pictures import PICTURE_TRACE_HZ
        from .launcher import report
        from .render import to_png
        results = compare.compare_benches(files, feed, trace_hz=PICTURE_TRACE_HZ)
        rows = compare.rows([({"idea": n}, r) for n, r in zip(compare.idea_labels(results), results)])
        out.mkdir(parents=True, exist_ok=True)
        report.write_csv(rows, out / "compare.csv", compare.BENCH_METRICS)
        pic = gallery.compare_picture(results)
        PILImage.fromarray(pic).save(out / "compare.png")
        info = {"ideas": _bench_ideas(results, files), "rows": _metric_rows(rows),
                "warnings": _warnings([r.bench for r in results]),
                "piece_from": str(feed or files[0]), "feed_from": str(feed) if feed else None,
                "out_dir": str(out.resolve())}
        return info, to_png(pic)

    info, png = await _bench_call(work)
    return [_json(info), Image(data=png, format="png")]


@_tool()
async def bench_gallery(folder: str, out: str | None = None) -> str:
    """Run every bench file in a folder (*.toml, not subfolders; each once, ignoring [sweep]) and write one
    self-contained HTML page: each idea's author, idea line, side path picture and headlines, then a table comparing
    them all. It opens in a browser with no server, for the projector or to share. A file that doesn't run is listed
    with its problem (returned in "problems") rather than stopping the gallery. folder: an absolute path. out
    (absolute) defaults to <folder>/gallery.html."""
    where = _bench_path(folder)

    def work():
        target = Path(out).expanduser() if out else where / "gallery.html"
        with _bench_recorded("gallery", [where], target, where):
            return _gallery_locked(target)

    def _gallery_locked(target):
        from .bench import gallery
        entries = gallery.run_folder(where)
        page = gallery.write_gallery(where, target, entries)
        return {"gallery": str(page.resolve()), "ideas": sum(e.result is not None for e in entries),
                "problems": [{"file": str(e.file), "problem": e.problem} for e in entries if e.problem]}

    return _json(await _bench_call(work))


# ------------------------------------------------------------------------------------------------- block tests
# Like the bench, a block test never touches the robot session: it builds its own world, in a worker thread.

def _test_errors():
    return (ValueError, OSError)    # TestFileError, ConfigError and PartError are ValueErrors


def _test_file(path: str) -> Path:
    file = Path(path).expanduser().resolve()
    if not file.is_file():
        raise ToolError(f"test file not found: {file}")
    return file


def _signal_summary(signals: dict) -> dict:
    """Each signal's min, max and final value; an empty sample (NaN: a seated depth while no piece is on its rod) is
    left out of min and max, and a final one is None (JSON has no NaN)."""
    out = {}
    for name, values in signals.items():
        if name == "t" or not values:
            continue
        have = [v for v in values if not math.isnan(v)]
        final = values[-1]
        out[name] = {"min": min(have, default=None), "max": max(have, default=None),
                     "final": None if math.isnan(final) else final}
    return out


PIECE_KEYS = ("id", "kind", "origin", "fired_t", "exit_speed", "outcome", "goal", "scored_t", "first_hit", "last_pos",
              "at_rest", "feed")


def _pieces(pieces: list[dict]) -> list[dict]:
    """test_run's "pieces": each piece's log cut to the fields a reader needs (result.json keeps all of them)."""
    return [{k: p.get(k) for k in PIECE_KEYS} for p in pieces]


@_tool()
async def test_run(path: str) -> dict:
    """Run a block test (a <name>.test.toml file) on its robot, with no robot program: the blocks drive the motors.
    Returns "status" (finished, check failed, timed out, tipped over, walked off, time limit, repeat limit),
    "outcome" (one plain sentence to read to the room), "passed" (finished with every check passed), "t_end"
    (seconds), "checks" (one plain line each, with whether it passed), "hung" (the bars the robot hung from),
    "signals" (each measured signal's min, max and final value), "counts" (fed, in, stuck, missed, and placed when a
    piece was placed: on a field with a human player station, or for the floor piece ahead of the robot when the test
    has a hopper (in a test that also feeds from a station, once the robot touches it); else null), "feeds" (one row per fed or tracked piece: ball, source (a
    station, or floor), t, outcome "in", "placed" (on a rod or element a seated or rests on check names: why is its
    name), "stuck" or "missed", why, t_outcome, body (the hopper body an "in" piece is in or held by, the robot body
    a stuck piece touches; else null)), "seed" (the stations' seed, or null), "marks" (the moments the replay marks:
    {t, kind "slip", text, ball}, such as when a held piece slipped out), "notes" (what the numbers rest on: each
    gripped body's material and friction, and on a robot with cylinders each valve's conductance; UNCALIBRATED while
    one is an estimate, else measured, naming the file, who, when and how many trials; a soft NOTE that blew up and
    was reset, or MuJoCo restarting an unstable simulation; say them with the outcome), "goals" (on a field with a
    shooter: the balls scored in each goal, else null), "pieces" (each game piece that took part: id, kind, origin
    (floor, preload, station or source), fired_t, exit_speed (m/s), outcome (held, on_field, in_flight, scored,
    out_of_field, stuck, sunk), goal and scored_t when it scored, first_hit (what it touched first after its release),
    last_pos [x, y, z] (m), at_rest; a source's ball made again has a row for each time it took part (its life: 0, 1,
    ...); null for what never happened: where each shot went, scored or not; and feed: {outcome, body, why} from its
    "feeds" row, or null for a piece the run didn't track; a NOTE in a hopper reads outcome on_field but feed.outcome
    "in"), "soft_resets" (how many times a soft NOTE blew up and was reset to its rest shape; 0 is normal, and above 0 a
    note says when, so results near then aren't trustworthy), "air" (on a robot with cylinders: start_psi, end_psi,
    low_psi, low_t, compressor_s, below_working_t (when the tanks fell below working_psi, the cylinders weaker from then
    on; null if never), and working_psi; else null), "air_lines" (the air in words), "clearance" (each field element the
    test measures, in a clears check or a clearance.<element> chart signal: min_in, its smallest clearance in inches,
    and t, when; both null when it was never within 0.5 m (20 in); null when it measures none), "clearance_lines" (those
    in words: "closest to trench: 0.82 in at 3.1 s") and "run_folder", where the run is kept (the app's Test tab replays
    it). path: an absolute path. A bad test file or robot is a plain error naming the block."""
    file = _test_file(path)

    def work():
        from . import units
        with units.machine_text():      # the words as they always were, whatever the Units setting
            return _test_run(file)

    try:
        return await _in_thread(work)
    except _test_errors() as e:
        raise ToolError(str(e)) from None


def _test_run(file) -> dict:
    """test_run's work: run the test, keep the run, and answer."""
    from .blocks import program as blocks_program
    from .blocks import run as blocks_run
    from .blocks import store as blocks_store
    program = blocks_program.load(file)
    result = blocks_run.TestRun(blocks_run.world_for(program), program).run()
    folder = blocks_store.save_run(result, program, blocks_store.runs_dir(file))
    return {"status": result.status, "outcome": result.outcome, "passed": result.passed,
            "t_end": result.t_end,
            "checks": [{"line": c["line"], "passed": c["passed"]} for c in result.checks],
            "hung": list(result.hung), "signals": _signal_summary(result.signals),
            "counts": result.counts, "feeds": result.feeds, "seed": result.seed,
            "marks": list(result.marks), "notes": list(result.notes), "goals": result.goals,
            "pieces": _pieces(result.pieces), "soft_resets": result.soft_resets,
            "air": result.air, "air_lines": blocks_run.air_lines(result),
            "clearance": result.clearance, "clearance_lines": blocks_run.clearance_lines(result),
            "run_folder": str(folder.resolve())}


@_tool()
async def test_sweep(path: str, target: dict, values: list[float | str]) -> dict:
    """Run a block test several times, changing one number each time, to find which value works. target says what
    changes: {"block": [2], "key": "to"} is the "to" of block 3 (a list of positions, counting from 0, goes inside
    repeats, and key is volts, seconds, to or distance); {"robot": "mass"} is the robot's mass (also com_forward,
    com_left, com_up for the center of mass); {"mount": "arm", "axis": "x"} is where a part is mounted (axis x, y,
    z or yaw); {"grip": "claw"} is the grip material of every body of a path part that touches anything, and
    {"grip": "claw.pad"} of one body (values are material names such as "hdpe", "nitrile" or "grip-tape", or a
    measured friction number: "would grip tape help?"; sweeping one pad of several may show no difference, so
    sweep the part); {"setup": "seed"} is the human player's shuffle (a whole number), and {"station": "feeder", "key":
    "interval"} is a station's interval (also stock, spread_yaw_deg, spread_pitch_deg, spread_speed, spread_position,
    spread_rotation_deg; the last two set all three axes). values: the numbers
    (for a grip, material names or numbers) to try, in order (at most 12).
    Returns "rows" (each value's status, outcome, t_end, a passed or failed per check, and soft_resets: how many times
    a soft NOTE blew up and was reset in that run, 0 normally; above 0 that row isn't trustworthy), "sweep_folder"
    (table.csv and sweep.json, each run kept inside; the app's Test tab shows them) and any "problems" to tell the
    room. A value that can't run gets a row saying why; the rest still run. path: an absolute path."""
    file = _test_file(path)

    def work():
        import csv
        from .blocks import program as blocks_program
        from .blocks import store as blocks_store
        from .blocks.sweep import run_sweep
        from . import units
        with units.machine_text():      # refusals too (the file's), as they always were, whatever the settings
            folder = run_sweep(blocks_program.load(file), target, values, blocks_store.runs_dir(file))
        with open(folder / "table.csv", newline="", encoding="utf-8") as f:
            rows = _with_resets(list(csv.DictReader(f)))
        meta = json.loads((folder / "sweep.json").read_text(encoding="utf-8"))
        info = {"rows": rows, "sweep_folder": str(folder.resolve())}
        if meta.get("problems"):
            info["problems"] = meta["problems"]
        return info

    try:
        return await _in_thread(work)
    except _test_errors() as e:
        raise ToolError(str(e)) from None


def _with_resets(rows: list[dict]) -> list[dict]:
    """table.csv's rows with soft_resets a whole number on each (table.csv has the column only when a run had one)."""
    return [{**r, "soft_resets": int(r.get("soft_resets") or 0)} for r in rows]


@_tool()
async def test_spread(path: str) -> dict:
    """Run a block test once per placement of its floor spread (the test file's [setup] floor_spread, e.g.
    floor_spread = { offset_in = [-6, 0, 6], angle_deg = [0, 30] }: every combination, at most 25), to see which
    placements of the floor ball in front of the robot got it picked up (into a hopper body). The axes are offset_in
    (left of the robot's center line +, right -), distance_in (ahead), angle_deg (the robot's approach angle),
    rotation_deg (the piece turned, from the robot's heading for a piece other than a ball) and tip_deg (0 to 90: a
    coral's axis pitched up from lying; 90 stands it on end). Returns "sentence" ("picked up 7 of 9; missed at 6 in
    left at 30° and 6 in right at 30°", or for a coral "picked up 2 of 3; missed standing on end", to read to the
    room), "rows" (each placement's words, its five axes, status, "picked up" yes or no, outcome, and soft_resets: how
    many times a soft NOTE blew up and was reset in that run, 0 normally; above 0 that row isn't trustworthy) and
    "spread_folder" (table.csv and spread.json, each run kept inside; the app's Test tab shows them). path: an
    absolute path."""
    file = _test_file(path)

    def work():
        import csv
        from .blocks import program as blocks_program
        from .blocks import store as blocks_store
        from .blocks.spread import run_spread
        from . import units
        with units.machine_text():      # refusals too ("inside the robot"), as they always were, whatever the setting
            folder = run_spread(blocks_program.load(file), blocks_store.runs_dir(file))
        with open(folder / "table.csv", newline="", encoding="utf-8") as f:
            rows = _with_resets(list(csv.DictReader(f)))
        meta = json.loads((folder / "spread.json").read_text(encoding="utf-8"))
        return {"sentence": meta["sentence"], "rows": rows, "spread_folder": str(folder.resolve())}

    try:
        return await _in_thread(work)
    except _test_errors() as e:
        raise ToolError(str(e)) from None


def _kill_leftover_robot() -> None:
    """Synchronous best-effort cleanup at exit: the event loop is gone, so just kill the robot's process group."""
    s = _session
    proc = s.robot.proc if s is not None and s.robot is not None else None
    if proc is not None and proc.returncode is None:
        from .robot_process import kill_tree
        try:
            kill_tree(proc.pid)
        except (ProcessLookupError, PermissionError, OSError):
            pass


def main() -> None:
    logging.basicConfig(stream=sys.stderr, level=logging.INFO)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # so the finally below runs
    try:
        server.run()
    finally:
        _kill_leftover_robot()


if __name__ == "__main__":
    main()
