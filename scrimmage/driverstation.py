"""Driver Station state that scrimmage sends to the robot program when it, not a human, is the DS, and what the robot
reports back when the real FRC Driver Station app drives it instead."""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

from .i18n import t
from .protocol import frame

MODES = ("disabled", "auto", "teleop", "utility")
MODE_ALIASES = {"test": "utility"}   # 2026's test mode is WPILib 2027's utility mode; files and tools may say either
ROBOT_MODES = {"auto": 1, "teleop": 2, "utility": 3}   # halsim_ws's >robotMode (HAL_RobotMode); 0 is unknown
PHASES = ("auto", "teleop")   # the modes with a match timer
STATIONS = ("red1", "red2", "red3", "blue1", "blue2", "blue3")
MATCH_KEYS = ("station", "fms", "timer", "auto_seconds", "teleop_seconds")
GAME_DATA_MAX = 64            # the HAL keeps up to 64 bytes
REAL_DS_DRIVING = "the FRC Driver Station is driving"   # the words every real-DS refusal ends with (tests check them)
REAL_DS_WAITING = "waiting for the Driver Station"      # a real-DS session before (or without) a connected DS
REAL_DS_SILENT = "connected (Driver Station silent)"    # connected, but no DS packet for over SILENT_S


def normalize_mode(mode):
    """`mode` with an old name replaced by its WPILib 2027 one ("test" -> "utility"); anything else as it is."""
    return MODE_ALIASES.get(mode, mode) if isinstance(mode, str) else mode


def pick_opmode(options: list, mode: str, name: str | None, kept: str | None = None) -> dict | None:
    """The opmode to select for `mode` among the robot's reported ones (`<opModes`: {id, name, group, description,
    robotMode}). WPILib keys an opmode by its mode and name, so only the mode's own count. With `name`, that one;
    without, the `kept` one (the DS's last selection) if it is one of the mode's, else the mode's only one. None: the
    robot reports none for the mode (a TimedRobot reports none at all), so the DS selects nothing. ValueError: `name`
    isn't one of the mode's, or the mode has several and nothing says which."""
    want = ROBOT_MODES.get(mode)
    of_mode = [o for o in options if o.get("robotMode") == want] if want is not None else []
    if name is None:
        name = kept if any(o.get("name") == kept for o in of_mode) else None
        if name is None:
            if len(of_mode) > 1:
                raise ValueError(t("the robot has {count} {mode} opmodes ({names}): choose one",
                                   count=len(of_mode), mode=mode, names=", ".join(o["name"] for o in of_mode)))
            return of_mode[0] if of_mode else None
    if not options:
        raise ValueError(t("the robot reports no opmodes, so there is no {name}", name=repr(name)))
    for o in of_mode:
        if o.get("name") == name:
            return o
    modes = {v: k for k, v in ROBOT_MODES.items()}
    others = sorted({modes.get(o.get("robotMode"), "unknown") for o in options if o.get("name") == name})
    if others:
        raise ValueError(t("the robot's opmode {name} is for {modes}, not {mode}", name=repr(name),
                           modes=" and ".join(others), mode=mode))
    raise ValueError(t("the robot has no opmode called {name}; it has {names}", name=repr(name),
                       names=", ".join(o["name"] for o in options)))


def opmode_name(options: list, opmode_id) -> str | None:
    """The name of the reported opmode with id `opmode_id` (`>opMode`), or None for none ("", "0") or unknown."""
    return next((o.get("name") for o in options if o.get("id") == opmode_id and opmode_id not in ("", "0")), None)


class SettingError(ValueError):
    """A bad match setting or game data: "<where> <detail>". `key` is the setting it is about (None: the table
    itself) and `detail` the message without its where, so a page can place it on its field and show it there
    without reading the words."""

    def __init__(self, where: str, detail: str, key: str | None = None):
        super().__init__(f"{where} {detail}")
        self.key, self.detail = key, detail


def check_game_data(value, where: str) -> str:
    if not isinstance(value, str):
        raise SettingError(where, t("game_data must be text, not {value}", value=repr(value)), "game_data")
    if len(value.encode("utf-8")) > GAME_DATA_MAX:
        raise SettingError(where, t("game_data must be at most {most} bytes ({most} plain letters, digits or "
                                    "punctuation)", most=GAME_DATA_MAX), "game_data")
    return value


@dataclass(frozen=True)
class MatchSettings:
    """A [match] table: the station, FMS attached, and the match timer with each phase's length in seconds."""

    station: str = "blue1"
    fms: bool = False
    timer: bool = False
    auto_seconds: float = 20.0
    teleop_seconds: float = 140.0

    def merged(self, table: dict, where: str) -> MatchSettings:
        """A copy with `table`'s keys applied over these values. A bad key or value raises a ValueError that starts
        with `where`."""
        if not isinstance(table, dict):
            raise SettingError(where, t("must be a table, not {value}", value=repr(table)))
        changes = {}
        for key, v in table.items():
            if key not in MATCH_KEYS:
                raise SettingError(where, t("has no key {key}; the keys are {keys}", key=repr(key),
                                            keys=", ".join(MATCH_KEYS)))
            said = {"key": key, "value": repr(v)}
            if key == "station":
                if v not in STATIONS:
                    raise SettingError(where, t("station must be one of {stations}, not {value}", **said,
                                                stations=", ".join(STATIONS)), key)
            elif key in ("fms", "timer"):
                if not isinstance(v, bool):
                    raise SettingError(where, t("{key} must be true or false, not {value}", **said), key)
            else:
                if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0:
                    raise SettingError(where, t("{key} must be a positive number of seconds, not {value}", **said),
                                       key)
                v = float(v)
            changes[key] = v
        return replace(self, **changes)


@dataclass
class Joystick:
    axes: list[float] = field(default_factory=list)
    buttons: list[bool] = field(default_factory=list)
    povs: list[int] = field(default_factory=lambda: [-1])


@dataclass
class DriverStationState:
    """active=False leaves the DS to someone else (the WPILib sim GUI): the bridge then sends no DS frames.
    changed asks the bridge to send on its next tick instead of waiting for the next DS period.

    The match time is worked out in frames(now) from the sim time of the last entry into Auto or Teleop (spec M1):
    a phase's length minus the time since, held while disabled, and -1 with the timer off, before any phase and in
    Test."""

    active: bool = False
    mode: str = "disabled"
    joysticks: dict[int, Joystick] = field(default_factory=dict)
    changed: bool = True
    match: MatchSettings = field(default_factory=MatchSettings)
    game_data: str = ""
    _seen_mode: str = "disabled"            # the mode at the last frame
    _entering: bool = False                 # a phase entry for the next frame to stamp
    _entry: float | None = None             # sim time the current phase started, or None for no countdown
    _length: float = 0.0                    # that phase's length
    _time: float = -1.0                     # the match time in the last frame (timer on)
    _extra_keys: bool = False               # >game_data and >fms go out once either has been set (M2)
    _last_now: float | None = None          # sim time of the last frame: a later frame before it is a clock reset
    _robot_mode: int = ROBOT_MODES["teleop"]   # >robotMode: the last enabled mode's (teleop before any)
    options: list = field(default_factory=list)   # the robot's reported opmodes (<opModes), kept fresh by the bridge
    opmode: str | None = None               # the selected opmode's name; kept while disabled, as a real DS keeps it
    _opmode_mode: int | None = None         # and its robotMode: WPILib keys an opmode by mode and name

    def set_mode(self, mode: str, opmode: str | None = None) -> None:
        """Change the mode. An enabled mode selects an opmode the robot reports (pick_opmode: `opmode` names it);
        disabling keeps the selection. ValueError changes nothing."""
        mode = normalize_mode(mode)
        if mode not in MODES:
            raise ValueError(t("mode must be one of {modes}, not {mode}", modes=", ".join(MODES), mode=repr(mode)))
        if mode != "disabled":
            picked = pick_opmode(self.options, mode, opmode, self.opmode if self._opmode_mode == ROBOT_MODES[mode]
                                 else None)
            self.opmode, self._opmode_mode = ((picked["name"], picked["robotMode"]) if picked is not None
                                              else (None, None))
        elif opmode is not None:
            raise ValueError(t("an opmode is chosen with an enabled mode, not disabled"))
        if mode in PHASES and mode != self.mode:
            self._entering = True
        if mode in ROBOT_MODES:
            self._robot_mode = ROBOT_MODES[mode]
        self.mode = mode
        self.changed = True

    def set_match(self, **changes) -> None:
        """Change any of the [match] settings (MATCH_KEYS). Turning the timer on starts the current phase again."""
        self.use_match(self.match.merged(changes, "set_match:"))

    def use_match(self, new: MatchSettings) -> None:
        """set_match() with the settings already merged (and so checked: MatchSettings.merged)."""
        if new.timer and not self.match.timer:
            self._entry, self._time = None, -1.0
            self._entering = self.mode in PHASES
        self.match = new
        self.changed = True

    def set_game_data(self, s: str) -> None:
        self.game_data = check_game_data(s, "set_game_data:")
        self._extra_keys = True
        self.changed = True

    def set_joystick(self, port: int, axes=None, buttons=None, povs=None) -> None:
        if not 0 <= int(port) <= 5:
            raise ValueError(t("joystick port must be 0-5, not {port}", port=port))
        js = self.joysticks.setdefault(int(port), Joystick())
        if axes is not None:
            js.axes = [float(a) for a in axes]
        if buttons is not None:
            js.buttons = [bool(b) for b in buttons]
        if povs is not None:
            js.povs = [int(p) for p in povs]
        self.changed = True

    def clear_joysticks(self) -> None:
        """Neutral inputs (zero axes, no buttons, POV centered) on every port used so far. The ports stay in the
        dict so the neutral frames go out: dropping them would leave the robot with its last inputs."""
        for js in self.joysticks.values():
            js.axes = [0.0] * len(js.axes)
            js.buttons = [False] * len(js.buttons)
            js.povs = [-1]
        self.changed = True

    def clear(self) -> None:
        """Back to the start of a match (M3): disabled, neutral joysticks, no match time and no game data. The
        match settings stay."""
        self.mode = "disabled"
        self.clear_joysticks()
        self._entering, self._entry, self._time = False, None, -1.0
        self.game_data, self._extra_keys = "", False
        self.changed = True

    @property
    def sends_match_data(self) -> bool:
        """>game_data and >fms are in the frames now (M2: once either has been set in the session)."""
        return self._extra_keys

    @property
    def sent_match_time(self) -> float:
        """The match time in the last frame."""
        return self._time if self.match.timer else -1.0

    def _tick(self, now: float) -> None:
        m, before = self.mode, self._seen_mode
        # The world clock was reset (a reconnect): carry on from the last time. Judged by the last frame's time, not
        # the entry's, so a phase entered at or before the time the clock goes back to carries on too, rather than
        # restarting near its full length.
        reset = self._last_now is not None and now < self._last_now - 1e-9
        if self._entry is not None and (reset or now < self._entry):
            self._entry = now - (self._length - max(self._time, 0.0))
        self._last_now = now
        if m in PHASES and (self._entering or m != before):
            self._entry = now
            self._length = self.match.auto_seconds if m == "auto" else self.match.teleop_seconds
        elif m == "utility":
            self._entry, self._time = None, -1.0
        self._entering = False
        self._seen_mode = m
        # A disable counts the time up to the frame that first sees it, then holds.
        if self._entry is not None and (m in PHASES or before in PHASES):
            self._time = max(0.0, round(self._length - (now - self._entry), 3))

    def frames(self, now: float) -> list[str]:
        """The frames to send at sim time `now`."""
        self._tick(now)
        out = [frame("Joystick", str(p), {">axes": j.axes, ">buttons": j.buttons, ">povs": j.povs})
               for p, j in sorted(self.joysticks.items())]
        m = self.mode
        # Disabled keeps the last mode, as a real DS does: the robot sees "disabled, in autonomous".
        if m != "disabled" and self.opmode is None and self.options:   # a list the robot reported after set_mode
            try:
                late = pick_opmode(self.options, m, None)
            except ValueError:   # several: set_mode's caller chooses
                late = None
            if late is not None:
                self.opmode, self._opmode_mode = late["name"], late["robotMode"]
        chosen = next((o for o in self.options if o.get("name") == self.opmode
                       and o.get("robotMode") == self._opmode_mode), None) if self.opmode else None
        data = {">enabled": m != "disabled", ">robotMode": self._robot_mode,
                ">opMode": str(chosen["id"]) if chosen is not None else "",
                ">ds": True, ">station": self.match.station, ">match_time": self.sent_match_time}
        if self._extra_keys or self.match.fms or self.game_data:
            self._extra_keys = True
            data[">fms"] = self.match.fms
            data[">game_data"] = self.game_data
        data[">new_data"] = True
        out.append(frame("DriverStation", "", data))
        return out


SILENT_S = 1.0     # s of wall time with no DriverStation report from the robot: the real DS has gone silent


def real_ds_report(hal, quiet: float | None = None) -> dict:
    """What the real Driver Station is doing, from the robot program's own ("DriverStation", "") reports (its DS
    socket extension sets them from the DS's packets). Until the latest report has `>ds` true the mode is "waiting".
    game_data is there only if the robot reports it. `quiet`: wall seconds since the robot's last DriverStation
    report (Bridge.ds_quiet; None: not known). The robot reports every DS packet it gets (`>new_data`, about 75 a
    second), so `silent` is true while connected and nothing came for more than SILENT_S: the app stopped or the
    network dropped, while the extension keeps `>ds` true (D5)."""
    d = hal.devices.get(("DriverStation", ""), {})
    connected = d.get(">ds") is True
    if not connected:
        mode = "waiting"
    elif not d.get(">enabled"):
        mode = "disabled"
    else:
        mode = {v: k for k, v in ROBOT_MODES.items()}.get(d.get(">robotMode"), "unknown")   # HAL_RobotMode 0
    out = {"connected": connected, "mode": mode, "estop": bool(d.get(">estop", False)),
           "opmode": opmode_name(d.get("<opModes") or [], d.get(">opMode")),
           "station": d.get(">station"), "fms": bool(d.get(">fms", False)), "match_time": d.get(">match_time", -1.0),
           "silent": connected and quiet is not None and quiet > SILENT_S}
    if ">game_data" in d:
        out["game_data"] = d[">game_data"]
    return out


def real_ds_line(report: dict) -> str:
    """One log line for a real_ds_report: "Driver Station: teleop enabled", "... disabled", "... enabled, mode unknown",
    REAL_DS_SILENT or REAL_DS_WAITING."""
    if not report["connected"]:
        return REAL_DS_WAITING
    if report.get("silent"):
        return REAL_DS_SILENT
    if report["mode"] == "disabled":
        return "Driver Station: disabled (E-stopped)" if report["estop"] else "Driver Station: disabled"
    if report["mode"] == "unknown":
        return "Driver Station: enabled, mode unknown"
    return f"Driver Station: {report['mode']} enabled"
