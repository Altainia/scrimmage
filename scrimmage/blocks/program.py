"""The test file: a student's blocks as TOML (`<name>.test.toml`).

    [test]
    robot = "climber_box.toml"          # required: a robot config, relative to this file
    hooks = ["climber.hook_A"]          # optional: robot bodies that count as hooks
    hopper = ["feeder.hopper"]          # optional: robot bodies that hold balls (counted by in_hopper); [] is
                                        # kept: no hopper, and Setup preselects none
    time_limit = 60.0                   # optional, s
    match = true                        # optional: play the range's [game] as a match (phases, the pause, points);
                                        # the match sets the run's length, so time_limit can't be given with it
    chart = ["tilt", "climber.crank"]   # optional: signals shown by default

    [[block]]
    do = "spin"
    motor = "climber.crank"
    volts = 6.0

An optional `[setup]` table sets the field up for the test: ball or piece (the field's game piece: a ball preset, or
any piece or ball preset), seed, station (a human player's settings by name), floor_spread (several placements of
the robot on the floor) and partner (a passive partner robot: `{ ahead_in = 60, heading_deg = 0, brake = true }`, its
center that far ahead of the robot's start along the robot's heading, turned heading_deg from it; or hanging from a
chain, `{ hang = "chain_blue_center", along_in = 35 }`; or false for none, even when the robot config has a [partner]),
and start (where the robot starts: `{ hook = "climber.hook_A", bar = "rung1" }` slides it straight ahead from the
field's start until that hook touches that bar, then forward_in, left_in and turn_deg move it from there, or from the
field's start without a hook and bar: placement.py), and game_data (the field's game data for a match, such as 2026's
`"R"`: which alliance's goals turn off first in the range's [game] windows; none: every goal stays on).

A `repeat` block holds its blocks as `[[block.body]]` tables (`[[block.body.body]]` one level in). Anything else at
the top of the file is refused, naming it: a `[range]` (the field is the robot config's) says to put it in the robot
file. Only the file's shape is checked here (kinds, types, ranges); names are checked against the robot elsewhere.
"""

from __future__ import annotations

import json
import math
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .. import i18n
from ..climb.run import SETTLE_S
from ..launcher.inputs import PRESETS
from ..measure.use import is_measurement
from ..sensors.colors import NAMED_COLORS
from ..testrange.station import MAX_STOCK, OVERRIDE_KEYS, stock_too_big
from .. import tomltext

TIME_LIMIT = 60.0        # s: the whole run ends here
MOVE_TIMEOUT = 5.0       # s: a move gives up after this long
WAIT_TIMEOUT = 10.0      # s: a wait until gives up after this long
DRIVE_TIMEOUT = 10.0     # s: a drive for a distance gives up after this long
DRIVE_VOLTS = 4.0        # V: drive's default
REPEAT_MAX = 20          # a repeat until stops after this many rounds
MAX_VOLTS = 12.0
MAX_TIMES = 100
MAX_DEPTH = 4            # repeats inside repeats, counting the top level
MAX_PLACEMENTS = 25      # the floor spread's placements: the product of its axes' lengths
MAX_SEED = 2147483647
MAX_HOPPER = 1000        # balls: in_hopper's count
MAX_SCORED = 1000        # balls: scored's count
MAX_TURN = 720.0         # degrees
AIMED_DEG = 2.0          # degrees: aimed's default within_deg
CYLINDER_TO = ("extend", "retract", "off")     # set_cylinder's states ("off": C9, by the valve's kind)
CYLINDER_IS = ("extended", "retracted")
PRESSURE_SIDES = ("stored", "working")
MAX_CLEARS_IN = 19.6     # in: clears' at_least_in; clearance is measured out to 0.5 m (19.7 in), clearance.py
SENSOR_IS = ("on", "off")

UNITS = ("deg", "in", "m")
DO_KINDS = ("spin", "move", "drive", "stop", "wait", "wait_until", "repeat", "expect",
            "start_feeding", "stop_feeding", "feed_one", "turn", "aim", "set_cylinder")
COND_KINDS = ("joint", "touch", "tilt", "piece_in", "hanging_from", "level", "in_hopper", "station_empty",
              "made_it_in", "held", "rests_on", "seated", "scored", "aimed", "cylinder", "pressure",
              "element", "clears", "partner_lifted", "partner_moved", "sensor", "sees_tag", "in_zone", "match",
              "points")
MATCH_PHASES = ("auto", "pause", "teleop")
POINTS_PHASES = ("auto", "teleop", "endgame", "total")
ZONE_IS = ("in", "out")
DRIVE_DIRECTIONS = ("forward", "back", "left", "right")
_OPPOSITE = {"back": "forward", "left": "right", "right": "left"}     # where a minus distance goes instead
SPREAD_AXES = ("offset_in", "distance_in", "angle_deg", "rotation_deg", "tip_deg")
SETUP_KEYS = ("ball", "piece", "seed", "station", "floor_spread", "partner", "start", "game_data")
START_SETUP_KEYS = ("hook", "bar", "forward_in", "left_in", "turn_deg")
PARTNER_SETUP_KEYS = ("ahead_in", "heading_deg", "brake", "hang", "along_in", "across_in")
_STATION_LISTS = ("spread_position", "spread_rotation_deg")


class TestFileError(ValueError):
    """A test file (or test JSON) that can't be read. One about a block also has its `place` (0-based, outermost
    first, as problems() gives them) and its `problem`, the message without the block's words (for the Test tab)."""
    __test__ = False     # not a pytest class

    def __init__(self, message: str, place: list[int] | None = None, problem: str | None = None):
        super().__init__(message)
        self.place, self.problem = place, problem


@dataclass(frozen=True)
class Cond:
    kind: str
    args: dict


@dataclass(frozen=True)
class Block:
    do: str
    args: dict = field(default_factory=dict)
    body: list = field(default_factory=list)


@dataclass
class Program:
    path: Path
    robot: Path
    hooks: list = field(default_factory=list)
    time_limit: float = TIME_LIMIT
    chart: list | None = None
    blocks: list = field(default_factory=list)
    setup: dict = field(default_factory=dict)
    hopper: list | None = None      # None: the file names none; []: the student cleared it (kept, so Setup
                                    # doesn't preselect one again)
    match: bool = False             # play the range's [game] as a match: the match's length is the run's


def found_setup(program: Program) -> dict:
    """The test's setup with a ball that is a measurement file (`ball = "fuel.measure.toml"`, relative to the test
    file) given as its whole path, for the config it goes into; a TestFileError when the file isn't there or isn't a
    ball measurement."""
    ball = program.setup.get("ball")
    if not is_measurement(ball):
        return program.setup
    from ..measure.file import MeasureError
    from ..measure.use import open_file
    try:
        mf = open_file(ball, Path(program.path).parent, f"{program.path}: [setup]", "ball", ("ball",),
                       i18n.N_("a ball"))
    except MeasureError as e:
        raise TestFileError(str(e)) from None
    return {**program.setup, "ball": str(mf.path.resolve())}


# ---- reading --------------------------------------------------------------------------------------------------------

class _Where(str):
    """A block's place in words ("block 2 inside block 3 (repeat)"), knowing its `trail`."""
    trail: tuple = ()


def _place(trail: tuple) -> str:
    """trail: 1-based block numbers, outermost first."""
    s = i18n.t("block {n}", n=trail[-1])
    for n in reversed(trail[:-1]):
        s = i18n.t("{block} inside block {n}", block=s, n=n)
    where = _Where(i18n.t("{place} (repeat)", place=s) if len(trail) > 1 else s)
    where.trail = trail
    return where


def _fail(where: str, problem: str) -> TestFileError:
    """The TestFileError "<where>: <problem>", with the block's place when `where` is one (_place)."""
    trail = getattr(where, "trail", None)
    return TestFileError(i18n.t("{where}: {problem}", where=where, problem=problem),
                         place=[n - 1 for n in trail] if trail else None, problem=problem if trail else None)


def _num(v, where: str, what: str) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise _fail(where, i18n.t("{what} must be a number, not {value}", what=what, value=repr(v)))
    return float(v)


def _time(v, where: str, what: str) -> float:
    x = _num(v, where, what)
    if x < 0:
        raise _fail(where, i18n.t("{what} can't be negative", what=what))
    return x


def _volts(v, where: str, what: str = "volts") -> float:
    x = _num(v, where, what)
    if abs(x) > MAX_VOLTS:
        raise _fail(where, i18n.t("{what} must be between -12 and 12", what=what))
    return x


def _text(v, where: str, what: str) -> str:
    if not isinstance(v, str) or not v:
        raise _fail(where, i18n.t("{what} must be a name in quotes", what=what))
    return v


def _points(v, where: str) -> float:
    """A number of points to reach (0 or more)."""
    n = _num(v, where, "at_least")
    if n < 0:
        raise _fail(where, i18n.t("at_least can't be negative"))
    return n


def _whole(v, where: str, what: str, hi: int) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= hi:
        raise _fail(where, i18n.t("{what} must be a whole number from 1 to {high}", what=what, high=hi))
    return v


def _unit(v, where: str) -> str:
    if v is None:
        raise _fail(where, i18n.t("say the unit (\"{deg}\", \"{inch}\" or \"{m}\")", deg="deg", inch="in",
                                  m="m"))
    if v not in UNITS:
        raise _fail(where, i18n.t("the unit must be \"{deg}\", \"{inch}\" or \"{m}\", not {value}", value=repr(v),
                                  deg="deg", inch="in", m="m"))
    return v


def _keys(t: dict, allowed: tuple, where: str) -> None:
    extra = [k for k in t if k not in allowed]
    if extra:
        raise _fail(where, i18n.t("{value} isn't something this kind of block uses; it uses {names}",
                                  value=repr(extra[0]), names=', '.join(allowed)))


def _one_of(t: dict, names: tuple, where: str) -> str:
    have = [n for n in names if n in t]
    if len(have) != 1:
        raise _fail(where, i18n.t("give exactly one of {names}", names=' or '.join(names)))
    return have[0]


def _cond(v, where: str) -> Cond:
    if not isinstance(v, dict) or not v:
        raise _fail(where, i18n.t("a condition is a table like {tilt_above_form}",
                                  tilt_above_form="{ tilt = { above = 10 } }"))
    if len(v) != 1:
        raise _fail(where, i18n.t("one condition per block (this has {names})", names=', '.join(map(str, v))))
    kind, t = next(iter(v.items()))
    if kind not in COND_KINDS:
        raise _fail(where, i18n.t("{kind} isn't a condition; use {names}",
                                  kind=repr(kind), names=', '.join(COND_KINDS)))
    if kind in ("hanging_from", "level", "station_empty"):
        key = {"hanging_from": "bar", "level": "level", "station_empty": "station"}[kind]
        return Cond(kind, {key: _text(t, where, kind)})
    if not isinstance(t, dict):
        raise _fail(where, i18n.t("{kind} needs a table with its settings", kind=kind))
    if kind == "joint":
        _keys(t, ("name", "above", "below", "unit"), where)
        side = _one_of(t, ("above", "below"), where)
        return Cond(kind, {"name": _text(t.get("name"), where, "name"), side: _num(t[side], where, side),
                           "unit": _unit(t.get("unit"), where)})
    if kind == "in_hopper":
        _keys(t, ("at_least", "at_most"), where)
        side = _one_of(t, ("at_least", "at_most"), where)
        n = t[side]
        if isinstance(n, bool) or not isinstance(n, int) or not 0 <= n <= MAX_HOPPER:
            raise _fail(where, i18n.t("{side} must be a whole number from 0 to {high}", side=side, high=MAX_HOPPER))
        return Cond(kind, {side: n})
    if kind == "made_it_in":
        _keys(t, ("at_least",), where)
        if "at_least" not in t:
            raise _fail(where, i18n.t("made_it_in needs at_least, a percent"))
        pct = _num(t["at_least"], where, "at_least")
        if not 0 <= pct <= 100:
            raise _fail(where, i18n.t("at_least is a percent, from 0 to 100"))
        return Cond(kind, {"at_least": pct})
    if kind == "scored":
        _keys(t, ("goal", "at_least"), where)
        return Cond(kind, {"goal": _text(t.get("goal"), where, "goal"),
                           "at_least": _whole(t.get("at_least"), where, "at_least", MAX_SCORED)})
    if kind == "aimed":
        _keys(t, ("turret", "at", "within_deg"), where)
        within = _num(t.get("within_deg", AIMED_DEG), where, "within_deg")
        if within <= 0:
            raise _fail(where, i18n.t("within_deg must be more than 0"))
        return Cond(kind, {"turret": _text(t.get("turret"), where, "turret"), "at": _text(t.get("at"), where, "at"),
                           "within_deg": within})
    if kind == "cylinder":
        _keys(t, ("cylinder", "is"), where)
        if t.get("is") not in CYLINDER_IS:
            raise _fail(where, i18n.t("is must be \"{extended}\" or \"{retracted}\", not {value}",
                                      value=repr(t.get('is')), extended="extended", retracted="retracted"))
        return Cond(kind, {"cylinder": _text(t.get("cylinder"), where, "cylinder"), "is": t["is"]})
    if kind == "pressure":
        _keys(t, ("side", "above", "below"), where)
        side = t.get("side", "stored")
        if side not in PRESSURE_SIDES:
            raise _fail(where, i18n.t("side must be \"{stored}\" or \"{working}\", not {side}", side=repr(side),
                                      stored="stored", working="working"))
        limit = _one_of(t, ("above", "below"), where)
        psi = _num(t[limit], where, limit)
        if psi < 0:
            raise _fail(where, i18n.t("{limit} is a pressure in psi and can't be negative", limit=limit))
        return Cond(kind, {"side": side, limit: psi})
    if kind == "element":     # in the element's unit: degrees for a hinged one, inches for a sliding one
        _keys(t, ("element", "above", "below"), where)
        side = _one_of(t, ("above", "below"), where)
        return Cond(kind, {"element": _text(t.get("element"), where, "element"), side: _num(t[side], where, side)})
    if kind == "clears":
        _keys(t, ("element", "at_least_in"), where)
        at = _num(t.get("at_least_in"), where, "at_least_in")
        if at <= 0:
            raise _fail(where, i18n.t("at_least_in must be more than 0"))
        if at > MAX_CLEARS_IN:
            raise _fail(where, i18n.t("at_least_in can be at most {high}: clearance is measured out to 0.5 m (19.7 in)",
                                      high=f"{MAX_CLEARS_IN:g}"))
        return Cond(kind, {"element": _text(t.get("element"), where, "element"), "at_least_in": at})
    if kind == "sensor":        # a [[sensor]] of the robot is on (broken, near, seeing a piece) or off
        _keys(t, ("sensor", "is", "sees"), where)
        if t.get("is") not in SENSOR_IS:
            raise _fail(where, i18n.t("is must be \"{on}\" or \"{off}\", not {value}", value=repr(t.get('is')),
                                      on="on", off="off"))
        sees = t.get("sees")
        if sees is not None and sees not in NAMED_COLORS:
            raise _fail(where, i18n.t("sees must be one of the colors {names}, not {sees}",
                                      names=', '.join(NAMED_COLORS), sees=repr(sees)))
        return Cond(kind, {"sensor": _text(t.get("sensor"), where, "sensor"), "is": t["is"], "sees": sees})
    if kind == "sees_tag":      # a camera [[sensor]] sees this AprilTag (any tag, with no tag)
        _keys(t, ("camera", "tag"), where)
        tag = t.get("tag")
        if tag is not None and (isinstance(tag, bool) or not isinstance(tag, int) or tag < 0):
            raise _fail(where, i18n.t("tag must be a tag's ID, a whole number of 0 or more, not {value}",
                                      value=repr(tag)))
        return Cond(kind, {"camera": _text(t.get("camera"), where, "camera"), "tag": tag})
    if kind == "partner_lifted":
        _keys(t, ("at_least_in", "level_within_deg"), where)
        a = {"at_least_in": _num(t.get("at_least_in"), where, "at_least_in")}
        if a["at_least_in"] <= 0:
            raise _fail(where, i18n.t("at_least_in must be more than 0"))
        level = t.get("level_within_deg")
        if level is not None:
            level = _num(level, where, "level_within_deg")
            if level <= 0:
                raise _fail(where, i18n.t("level_within_deg must be more than 0"))
        return Cond(kind, {**a, "level_within_deg": level})
    if kind == "in_zone":       # the robot's center in (or out of) one of the range's [[zone]]s
        _keys(t, ("zone", "is"), where)
        is_ = t.get("is", "in")
        if is_ not in ZONE_IS:
            raise _fail(where, i18n.t("is must be \"{in_}\" or \"{out}\", not {value}", value=repr(is_), in_="in",
                                      out="out"))
        return Cond(kind, {"zone": _text(t.get("zone"), where, "zone"), "is": is_})
    if kind == "match":         # the match is in this phase now
        _keys(t, ("phase",), where)
        if t.get("phase") not in MATCH_PHASES:
            raise _fail(where, i18n.t("phase must be one of {names}, not {value}", names=', '.join(MATCH_PHASES),
                                      value=repr(t.get("phase"))))
        return Cond(kind, {"phase": t["phase"]})
    if kind == "points":        # the points so far, in a phase or in all of them, are at least N
        _keys(t, ("phase", "at_least"), where)
        phase = t.get("phase", "total")
        if phase not in POINTS_PHASES:
            raise _fail(where, i18n.t("phase must be one of {names}, not {value}", names=', '.join(POINTS_PHASES),
                                      value=repr(phase)))
        return Cond(kind, {"phase": phase, "at_least": _points(t.get("at_least"), where)})
    if kind == "partner_moved":
        _keys(t, ("at_least_in",), where)
        at = _num(t.get("at_least_in"), where, "at_least_in")
        if at <= 0:
            raise _fail(where, i18n.t("at_least_in must be more than 0"))
        return Cond(kind, {"at_least_in": at})
    if kind == "tilt":
        _keys(t, ("above", "below"), where)
        side = _one_of(t, ("above", "below"), where)
        return Cond(kind, {side: _num(t[side], where, side)})
    if kind == "touch":
        _keys(t, ("robot", "field"), where)
        return Cond(kind, {"robot": _text(t.get("robot"), where, "robot"),
                           "field": _text(t.get("field"), where, "field")})
    if kind == "rests_on":
        _keys(t, ("piece", "on"), where)
        return Cond(kind, {"piece": _text(t.get("piece", "any"), where, "piece"),
                           "on": _text(t.get("on"), where, "on")})
    if kind == "seated":
        _keys(t, ("piece", "on", "at_least_in"), where)
        at = _num(t.get("at_least_in", 0.0), where, "at_least_in")
        if at < 0:
            raise _fail(where, i18n.t("at_least_in can't be negative"))
        return Cond(kind, {"piece": _text(t.get("piece", "any"), where, "piece"),
                           "on": _text(t.get("on"), where, "on"), "at_least_in": at})
    if kind == "held":
        _keys(t, ("piece", "by"), where)
        return Cond(kind, {"piece": _text(t.get("piece", "any"), where, "piece"),
                           "by": _text(t.get("by"), where, "by")})
    _keys(t, ("body", "piece"), where)
    return Cond(kind, {"body": _text(t.get("body"), where, "body"),
                       "piece": _text(t.get("piece", "any"), where, "piece")})


def _block(t, trail: tuple) -> Block:
    where = _place(trail)
    if not isinstance(t, dict):
        raise _fail(where, i18n.t("a block is a table with {do_setting}", do_setting="do = \"...\""))
    do = t.get("do")
    if do is None:
        raise _fail(where, i18n.t("says nothing about what to do ({do_setting}, ...)", do_setting="do = \"spin\""))
    if do not in DO_KINDS:
        kinds = ", ".join(DO_KINDS)
        raise _fail(where, i18n.t("\"{do}\" isn't a block; use {kinds}", do=do, kinds=kinds))
    if len(trail) > MAX_DEPTH:
        raise _fail(where, i18n.t("blocks go at most {depth} deep inside each other", depth=MAX_DEPTH))
    t = {k: v for k, v in t.items() if k != "do"}
    a: dict = {}
    body: list = []
    if do == "spin":
        _keys(t, ("motor", "volts"), where)
        a = {"motor": _text(t.get("motor"), where, "motor"), "volts": _volts(t.get("volts"), where)}
    elif do == "move":
        _keys(t, ("joint", "to", "unit", "timeout"), where)
        a = {"joint": _text(t.get("joint"), where, "joint"), "to": _num(t.get("to"), where, "to"),
             "unit": _unit(t.get("unit"), where)}
        if "timeout" in t:
            a["timeout"] = _time(t["timeout"], where, "timeout")
    elif do == "drive":
        _keys(t, ("distance", "seconds", "direction", "volts", "timeout"), where)
        k = _one_of(t, ("distance", "seconds"), where)
        a = {k: _time(t[k], where, k) if k == "seconds" else _num(t[k], where, k)}
        if "direction" in t:
            if t["direction"] not in DRIVE_DIRECTIONS:
                raise _fail(where, i18n.t("direction must be one of {names}, not {direction}",
                                          names=', '.join(DRIVE_DIRECTIONS), direction=repr(t['direction'])))
            if t["direction"] in _OPPOSITE and k == "distance" and a[k] < 0:
                raise _fail(where, i18n.t("drive {direction} with a minus distance goes {value}; use one or the other",
                                          direction=t['direction'], value=_OPPOSITE[t['direction']]))
            a["direction"] = t["direction"]
        if "volts" in t:
            a["volts"] = _volts(t["volts"], where)
        if "timeout" in t:
            if k == "seconds":
                raise _fail(where, i18n.t("timeout goes with distance, not seconds"))
            a["timeout"] = _time(t["timeout"], where, "timeout")
    elif do == "stop":
        _keys(t, ("motor",), where)
        a = {"motor": _text(t.get("motor"), where, "motor")}
    elif do == "wait":
        _keys(t, ("seconds",), where)
        a = {"seconds": _time(t.get("seconds"), where, "seconds")}
    elif do == "wait_until":
        _keys(t, ("until", "timeout"), where)
        a = {"until": _cond(t.get("until"), where)}
        if "timeout" in t:
            a["timeout"] = _time(t["timeout"], where, "timeout")
    elif do in ("start_feeding", "stop_feeding", "feed_one"):
        _keys(t, ("station", "timeout") if do == "feed_one" else ("station",), where)
        a = {"station": _text(t.get("station"), where, "station")}
        if "timeout" in t:
            a["timeout"] = _time(t["timeout"], where, "timeout")
    elif do == "aim":
        _keys(t, ("turret", "at"), where)
        a = {"turret": _text(t.get("turret"), where, "turret"), "at": _text(t.get("at"), where, "at")}
    elif do == "set_cylinder":
        _keys(t, ("cylinder", "to"), where)
        if t.get("to") not in CYLINDER_TO:
            raise _fail(where, i18n.t("to must be \"{extend}\", \"{retract}\" or \"{off}\", not {to}",
                                      to=repr(t.get('to')), extend="extend", retract="retract", off="off"))
        a = {"cylinder": _text(t.get("cylinder"), where, "cylinder"), "to": t["to"]}
    elif do == "turn":
        _keys(t, ("degrees", "volts", "timeout"), where)
        deg = _num(t.get("degrees"), where, "degrees")
        if deg == 0:
            raise _fail(where, i18n.t("degrees can't be 0"))
        if abs(deg) > MAX_TURN:
            raise _fail(where, i18n.t("degrees must be between -720 and 720"))
        a = {"degrees": deg}
        if "volts" in t:
            a["volts"] = _volts(t["volts"], where)
        if "timeout" in t:
            a["timeout"] = _time(t["timeout"], where, "timeout")
    elif do == "repeat":
        _keys(t, ("times", "until", "max", "body"), where)
        k = _one_of(t, ("times", "until"), where)
        if k == "times":
            if "max" in t:
                raise _fail(where, i18n.t("max goes with until, not times"))
            a = {"times": _whole(t["times"], where, "times", MAX_TIMES)}
        else:
            a = {"until": _cond(t["until"], where)}
            if "max" in t:
                a["max"] = _whole(t["max"], where, "max", MAX_TIMES)
        raw = t.get("body", [])
        if not isinstance(raw, list):
            raise _fail(where, i18n.t("body is a list of blocks ({block_body_table})",
                                      block_body_table="[[block.body]]"))
        body = [_block(b, trail + (i,)) for i, b in enumerate(raw, 1)]
    else:   # expect
        _keys(t, ("that", "throughout"), where)
        a = {"that": _cond(t.get("that"), where)}
        if "throughout" in t:
            if not isinstance(t["throughout"], bool):
                raise _fail(where, i18n.t("throughout must be true or false"))
            a["throughout"] = t["throughout"]
    return Block(do, a, body)


def _strings(v, where: str, what: str) -> list:
    if not isinstance(v, list) or not all(isinstance(x, str) and x for x in v):
        raise _fail(where, i18n.t("{what} must be a list of names in quotes", what=what))
    return list(v)


def _setup(raw: dict) -> dict:
    """The `[setup]` table, checked: ball or piece, seed, station settings, the floor spread, the partner, the start
    and the game data. What the field has
    (which stations, whether it has a range at all) is checked when the world is built."""
    where = "[setup]"
    extra = [k for k in raw if k not in SETUP_KEYS]
    if extra:
        raise _fail(where, i18n.t("\"{value}\" isn't a setting; settings are {names}",
                                  value=extra[0], names=', '.join(SETUP_KEYS)))
    out: dict = {}
    if "ball" in raw:
        ball = raw["ball"]
        if not isinstance(ball, str) or (ball not in PRESETS["ball"] and not is_measurement(ball)):
            raise _fail(where, i18n.t("ball {ball} isn't a ball; balls: {names}, or a ball measurement file "
                                      "(\"{fuel_measure_toml}\")", ball=repr(ball), names=', '.join(PRESETS['ball']),
                                      fuel_measure_toml="fuel.measure.toml"))
        out["ball"] = ball
    if "piece" in raw:
        if "ball" in raw:
            raise _fail(where, i18n.t("give ball or piece, not both"))
        piece = raw["piece"]
        if not isinstance(piece, str) or (piece not in PRESETS["piece"] and piece not in PRESETS["ball"]):
            raise _fail(where, i18n.t("piece {piece} isn't a piece; pieces: {names}",
                                      piece=repr(piece), names=', '.join([*PRESETS['piece'], *PRESETS['ball']])))
        out["piece"] = piece
    if "seed" in raw:
        seed = raw["seed"]
        if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= MAX_SEED:
            raise _fail(where, i18n.t("seed must be a whole number from 0 to {high}, not {seed}",
                                      high=MAX_SEED, seed=repr(seed)))
        out["seed"] = seed
    if "station" in raw:
        stations = raw["station"]
        if not isinstance(stations, dict):
            raise _fail(where, i18n.t("station is a table of station names, like {station_setting}",
                                      station_setting="station = { feeder = { interval = 1.0 } }"))
        out["station"] = {name: _station_setup(name, t) for name, t in stations.items()}
    if "floor_spread" in raw:
        spread = raw["floor_spread"]
        if not isinstance(spread, dict):
            raise _fail(where, i18n.t("floor_spread is a table like {floor_spread_setting}",
                                      floor_spread_setting="floor_spread = { offset_in = [-6, 0, 6] }"))
        out["floor_spread"] = _floor_spread(spread)
        n = placement_count(out)
        if n > MAX_PLACEMENTS:
            raise _fail(where, i18n.t("the floor spread tries {count} placements; at most {high}",
                                      count=n, high=MAX_PLACEMENTS))
    if "partner" in raw:
        out["partner"] = _partner_setup(raw["partner"])
    if "start" in raw:
        out["start"] = _start_setup(raw["start"])
    if "game_data" in raw:
        from ..driverstation import SettingError, check_game_data
        try:
            out["game_data"] = check_game_data(raw["game_data"], where)
        except SettingError as e:
            raise _fail(where, e.detail) from None
    return out


def _start_setup(t) -> dict:
    """`[setup] start`: {hook, bar} (both or neither: the robot slides ahead from the field's start until that hook
    touches that bar), then {forward_in, left_in, turn_deg} from there (or from the field's start), each optional."""
    where = "[setup] start"
    if not isinstance(t, dict):
        raise _fail(where, i18n.t("start is a table like {start_setting}",
                                  start_setting='start = { hook = "climber.hook_A", bar = "rung1" }'))
    _keys(t, START_SETUP_KEYS, where)
    if ("hook" in t) != ("bar" in t):
        raise _fail(where, i18n.t("give a hook and a bar together: the robot starts with that hook at that bar"))
    out: dict = {}
    for key in ("hook", "bar"):
        if key in t:
            if not isinstance(t[key], str) or not t[key]:
                raise _fail(where, i18n.t("hook must be a body's name") if key == "hook"
                            else i18n.t("bar must be the name of one of the field's bars"))
            out[key] = t[key]
    for key in ("forward_in", "left_in", "turn_deg"):
        if key in t:
            out[key] = _num(t[key], where, key)
    return out


def _partner_setup(t) -> dict | bool:
    """`[setup] partner`: {ahead_in, heading_deg (0: facing the robot's way), brake (true)}; or hanging from a chain,
    {hang (the chain's name), along_in (inches from its low point along its yaw, default 0), across_in (inches to the
    yaw's left, default 0), brake}, with no ahead_in or
    heading_deg (a hanging partner's place and heading are its chain's, R9); or false for none."""
    where = "[setup] partner"
    if t is False:
        return False
    if not isinstance(t, dict):
        raise TestFileError(i18n.t("{where} must be a table like {partner_setting}, or false for none", where=where,
                                   partner_setting="partner = { ahead_in = 60 }"))
    _keys(t, PARTNER_SETUP_KEYS, where)
    if "hang" in t:
        if not isinstance(t["hang"], str) or not t["hang"]:
            raise _fail(where, i18n.t("hang must be the name of a chain to hang the partner from"))
        placed = [k for k in ("ahead_in", "heading_deg") if k in t]
        if placed:
            raise _fail(where, i18n.t("has {key} and hang: a hanging partner hangs where its chain is, so drop {key}",
                                      key=placed[0]))
        out = {"hang": t["hang"]}
        for key in ("along_in", "across_in"):
            if key in t:
                out[key] = _num(t[key], where, key)
        if "brake" in t:
            if not isinstance(t["brake"], bool):
                raise _fail(where, i18n.t("brake must be true or false"))
            out["brake"] = t["brake"]
        return out
    for key in ("along_in", "across_in"):
        if key in t:
            raise _fail(where, i18n.t("has {key} but no hang: {key} is where a hanging partner hangs on its chain",
                                      key=key))
    if "ahead_in" not in t:
        raise _fail(where, i18n.t("needs ahead_in, how far ahead of the robot's start the partner's center is"))
    out: dict = {"ahead_in": _num(t["ahead_in"], where, "ahead_in")}
    if "heading_deg" in t:
        out["heading_deg"] = _num(t["heading_deg"], where, "heading_deg")
    if "brake" in t:
        if not isinstance(t["brake"], bool):
            raise _fail(where, i18n.t("brake must be true or false"))
        out["brake"] = t["brake"]
    return out


def _station_setup(name: str, t) -> dict:
    where = f"[setup] station {name!r}"
    if not isinstance(t, dict):
        raise _fail(where, i18n.t("needs a table of settings"))
    _keys(t, OVERRIDE_KEYS, where)
    out: dict = {}
    for key, v in t.items():
        if key in _STATION_LISTS:
            if not isinstance(v, list) or len(v) != 3:
                raise _fail(where, i18n.t("{key} must be 3 numbers", key=key))
            out[key] = [_time(x, where, key) for x in v]
        elif key == "stock":
            if isinstance(v, bool) or not isinstance(v, int) or v < 0:
                raise _fail(where, i18n.t("stock must be a whole number, 0 (no limit) or more"))
            if v > MAX_STOCK:
                raise _fail(where, stock_too_big(v))
            out[key] = v
        elif key in ("tip_deg", "turn_deg"):
            x = _num(v, where, key)
            if key == "tip_deg" and not -90 <= x <= 90:
                raise _fail(where, i18n.t("tip_deg must be from -90 to 90"))
            out[key] = x
        else:
            x = _time(v, where, key)
            if key == "interval" and x <= 0:
                raise _fail(where, i18n.t("interval must be more than 0"))
            out[key] = x
    return out


def _floor_spread(spread: dict) -> dict:
    where = "[setup] floor_spread"
    _keys(spread, SPREAD_AXES, where)
    out: dict = {}
    for axis, v in spread.items():
        if not isinstance(v, list) or not v:
            raise _fail(where, i18n.t("{axis} must be a list of numbers, like [-6, 0, 6]", axis=axis))
        out[axis] = [_num(x, where, axis) for x in v]
        if axis == "distance_in" and min(out[axis]) <= 0:
            raise _fail(where, i18n.t("distance_in must be more than 0"))
        if axis == "tip_deg" and not 0 <= min(out[axis]) <= max(out[axis]) <= 90:
            raise _fail(where, i18n.t("tip_deg must be from 0 to 90"))
    return out


def placement_count(setup: dict) -> int:
    """How many placements the setup's floor spread tries (1 without one): the product of its axes' lengths."""
    n = 1
    for v in setup.get("floor_spread", {}).values():
        n *= len(v)
    return n


def _program(data: dict, path: Path, head: str = "[test]") -> Program:
    test = data.get("test")
    if not isinstance(test, dict) or "robot" not in test:
        raise TestFileError(i18n.t("{test_table} needs {robot_setting}, which says which robot to test",
                                   test_table="[test]", robot_setting="robot = \"<robot file>.toml\"")
                            if head == "[test]" else i18n.t("the test needs a robot file, which says which robot to "
                                                            "test"))
    _keys(test, ("robot", "hooks", "hopper", "time_limit", "chart", "match"), head)
    robot = test["robot"]
    if not isinstance(robot, str) or not robot:
        raise TestFileError(i18n.t("{head} robot must be the robot file's name in quotes, like \"{my_robot_toml}\"",
                                   head=head, my_robot_toml="my_robot.toml"))
    for k in data:
        # a [range] here was once dropped without a word, so the test ran on the plain field
        if k == "range":
            raise TestFileError(i18n.t("{range_table} doesn't go in a test file: the field is the robot's, so put it "
                                       "in the robot file, {robot} (or pick the field in Setup)",
                                       range_table="[range]", robot=robot))
        if k not in ("test", "setup", "block"):
            raise TestFileError(i18n.t("{key} isn't something a test file has: it has {test_table}, {setup_table} "
                                       "and {block_table} tables", key=f"[{k}]" if isinstance(data[k], dict) else k,
                                       test_table="[test]", setup_table="[setup]", block_table="[[block]]"))
    hooks = _strings(test.get("hooks", []), head, "hooks")
    hopper = _strings(test["hopper"], head, "hopper") if "hopper" in test else None
    chart = _strings(test["chart"], head, "chart") if "chart" in test else None
    match = test.get("match", False)
    if not isinstance(match, bool):
        raise TestFileError(i18n.t("{head}: match must be true or false, not {value}", head=head, value=repr(match)))
    if match and "time_limit" in test:
        raise TestFileError(i18n.t("{head}: a match sets the run's length (the game's phases), so time_limit can't "
                                   "be given with match", head=head))
    limit = _time(test.get("time_limit", TIME_LIMIT), head, "time_limit")
    if limit <= SETTLE_S:
        raise TestFileError(i18n.t("{head}: the time limit must be longer than {settle} s (the robot settles that "
                                   "long before the first block)", head=head, settle=f"{SETTLE_S:g}"))
    raw = data.get("block", [])
    if not isinstance(raw, list):
        raise TestFileError(i18n.t("blocks are written as {block_table} tables", block_table="[[block]]"))
    setup = data.get("setup", {})
    if not isinstance(setup, dict):
        raise TestFileError(i18n.t("{setup_table} must be a table", setup_table="[setup]"))
    return Program(Path(path), Path(robot), hooks, limit, chart,
                   [_block(b, (i,)) for i, b in enumerate(raw, 1)], _setup(setup), hopper, match)


def loads(text: str, path: Path) -> Program:
    try:
        data = tomltext.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise TestFileError(i18n.t("{name} isn't valid TOML: {why}", name=Path(path).name, why=e)) from None
    return _program(data, Path(path))


def load(path) -> Program:
    path = Path(path)
    return loads(path.read_text(encoding="utf-8"), path)


# ---- the browser's JSON shape ---------------------------------------------------------------------------------------

def _cond_json(c: Cond):
    if c.kind in ("hanging_from", "level", "station_empty"):
        return {c.kind: next(iter(c.args.values()))}
    # partner_lifted's level, sensor's sees and sees_tag's tag are optional
    return {c.kind: {k: v for k, v in c.args.items() if v is not None}}


def block_json(b: Block) -> dict:
    """One block as the test's JSON has it (to_json's "blocks" entries)."""
    d: dict = {"do": b.do}
    for k, v in b.args.items():
        d[k] = _cond_json(v) if isinstance(v, Cond) else v
    if b.do == "repeat":
        d["body"] = [block_json(x) for x in b.body]
    return d


def block_defaults() -> dict:
    """The run's defaults for the keys a block has no box for, as the Test tab's Block settings… shows them (one source,
    so the page's placeholders can't drift from what a run does): each timeout by block, a drive's and turn's volts
    and their limit, a repeat until's max and its limit; and Setup's time limit box: the test's default time_limit and
    the settle a time_limit must be longer than."""
    return {"timeout": {"move": MOVE_TIMEOUT, "wait_until": WAIT_TIMEOUT, "feed_one": WAIT_TIMEOUT,
                        "drive": DRIVE_TIMEOUT, "turn": DRIVE_TIMEOUT},
            "volts": DRIVE_VOLTS, "max_volts": MAX_VOLTS, "repeat_max": REPEAT_MAX, "max_times": MAX_TIMES,
            "time_limit": TIME_LIMIT, "settle": SETTLE_S}


def to_json(p: Program) -> dict:
    out = {"robot": p.robot.as_posix(), "hooks": list(p.hooks),
           "hopper": None if p.hopper is None else list(p.hopper),
           "time_limit": None if p.match else p.time_limit,      # a match sets the run's length
           "chart": None if p.chart is None else list(p.chart), "setup": dict(p.setup),
           "blocks": [block_json(b) for b in p.blocks]}
    if p.match:
        out["match"] = True
    return out


def from_json(d: dict, path: Path) -> Program:
    if not isinstance(d, dict):
        raise TestFileError(i18n.t("the test is a table"))
    extra = [k for k in d if k not in ("robot", "hooks", "hopper", "time_limit", "chart", "setup", "blocks", "match")]
    if extra:
        raise TestFileError(i18n.t("the test has something it doesn't use: {value}", value=repr(extra[0])))
    test = {k: d[k] for k in ("robot", "hooks", "hopper", "time_limit", "chart", "match") if d.get(k) is not None}
    data = {"test": test, "block": d.get("blocks", []), "setup": d.get("setup") or {}}
    return _program(data, Path(path), "the test")


# ---- writing --------------------------------------------------------------------------------------------------------

def _value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        return repr(v)
    if isinstance(v, int):
        return str(v)
    if isinstance(v, str):
        return _string(v)
    if isinstance(v, Cond):
        return _value(_cond_json(v))
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_value(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{_key(k)} = {_value(x)}" for k, x in v.items()) + " }" if v else "{}"
    raise TypeError(f"can't write {v!r} to TOML")


def _string(v: str) -> str:
    # json escapes quotes, backslashes and C0 controls; TOML also forbids DEL
    return json.dumps(v, ensure_ascii=False).replace("\x7f", "\\u007f")


def _key(k: str) -> str:
    return k if k.replace("_", "").replace("-", "").isalnum() else _string(k)


def _write_block(b: Block, header: str, out: list) -> None:
    out += ["", f"[[{header}]]", f"do = {_value(b.do)}"]
    out += [f"{_key(k)} = {_value(v)}" for k, v in b.args.items()]
    for x in b.body:
        _write_block(x, header + ".body", out)


def preamble(text: str) -> str:
    """The comment lines at the top of a test file's text, before its first table or key (blank lines among them
    kept, trailing ones dropped), each ending in a newline: what dumps puts back at the top, so a save from the Test
    tab keeps a student's description of the test. Comments further down aren't kept."""
    lines = []
    for line in text.replace("\r\n", "\n").split("\n"):
        s = line.strip()
        if s and not s.startswith("#"):
            break
        lines.append(line.rstrip())
    while lines and not lines[-1]:
        lines.pop()
    return "".join(f"{x}\n" for x in lines)


def dumps(p: Program, head: str = "") -> str:
    """The test file's text for `p`, with `head` (preamble's comment lines) at the top."""
    # Split on "\n" only, as preamble does: splitlines() also breaks on U+2028, U+2029 and U+0085, which TOML allows
    # inside a comment, and would write the rest of such a comment as a line that isn't one.
    out = ([head.rstrip("\n")] if head else []) + ["[test]", f"robot = {_value(p.robot.as_posix())}"]
    if p.hooks:
        out.append(f"hooks = {_value(p.hooks)}")
    if p.hopper is not None:
        out.append(f"hopper = {_value(p.hopper)}")
    if p.match:
        out.append("match = true")
    elif p.time_limit != TIME_LIMIT:
        out.append(f"time_limit = {_value(p.time_limit)}")
    if p.chart is not None:
        out.append(f"chart = {_value(p.chart)}")
    if p.setup:
        out += ["", "[setup]"] + [f"{_key(k)} = {_value(v)}" for k, v in p.setup.items()]
    for b in p.blocks:
        _write_block(b, "block", out)
    return "\n".join(out) + "\n"
