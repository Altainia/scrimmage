"""The Robot tab's Shooter section (#338, #365): the robot file's [shooter] as the section shows it (settings) and
the robot edit op `shooter` that changes it (apply). The section edits the hopper's capacity, the stages, the intake
zone and the beam breaks, and adds or removes the whole section (#338); and the launcher's settings (#365): where
they come from (written here, a launcher setup file `setup`, or a Bench fit `fit`), the lanes, and the launcher
model's [shooter.wheels], [shooter.hood], [shooter.air] (a disc shooter's [shooter.layout]). The Bench idea ends
(intake_part, launcher_part) are set by the idea part's Hand-off and only shown here.

An edit only writes what it is asked; whether the result is a shooter is the loader's call (testrange/shooter.py),
whose refusals name the same field ids as these: "[shooter]/<key path>" ("hopper.capacity", "stage.0.path_length",
"intake.pos", "beam_break.1.dio", "lanes.1", "wheels.durometer"; list indices from 0), "[shooter]/section" for the
section as a whole. Which keys each kind of shooter takes comes from the loader's own tables (LAUNCHER_KEYS)."""

from __future__ import annotations

import dataclasses
import math
import os
from pathlib import Path

import tomlkit
from tomlkit.items import AoT, InlineTable, Table

from .. import i18n
from ..disc import inputs as disc_inputs
from ..launcher.inputs import DEFAULT_PRESET, PRESETS as LAUNCHER_PRESETS, Air, Hood, LauncherConfigError, Wheels
from ..launcher.inputs import apply_measured
from ..testrange.ballpath import DISC_CAPACITY, PIECE_CAPACITY
from ..testrange.shooter import (BEAM_KEYS, DEFAULT_MIN_SURFACE_SPEED, INLINE_SECTIONS, INTAKE_KEYS, PART_KEYS,
                                 SECTION_FIELD, SHOOTER_KEYS, STAGE_KEYS, _setup_file)
from ..testrange.shooter_disc import (DISC_INLINE_SECTIONS, DISC_PART_KEYS, DISC_SHOOTER_KEYS, DISC_WHEEL_KEYS,
                                      disc_setup_file)
from ..testrange.shooter_piece import PIECE_SHOOTER_KEYS, PIECE_WHEEL_KEYS
from .edits import EditError
from .tomlutil import _inline_text, ensure_newline_end, insert_aot_item, insert_table, leaf, remove_aot_item
from .tomlutil import plain as _plain, remove_table as _remove_table, set_value as _set_value

# The stock parts a shooter runs in, and the [shooter] kind each takes (testrange/shooter.py SHOOTER_KINDS)
LAUNCHER_STOCKS = {"launcher": "ball", "disc_shooter": "disc", "pinch_shooter": "piece"}
SPINNER_STOCKS = ("roller", "flywheel")     # shooter.STAGE_SOURCES: what carries the balls along a stage
EDITED = ("kind", "part", "hopper", "stage", "intake", "beam_break",      # the rest is shown, set in the file
          "lanes", "setup", "fit", "wheels", "hood", "air", "layout")
STAGE_LENGTH = 0.3          # m: a new stage's path_length
ZONE_SIZE = [0.15, 0.5, 0.15]   # m: a new intake zone's depth, width and height
ZONE_RATE = 8.0             # balls per second: a new intake zone's (configs/range_practice.toml's)
FRACTION = 0.5              # a beam break moved onto a stage: halfway along it
ROUND = 1e-6                # m: a length as written (a drag's float noise dropped)
# What a new [shooter] of each kind starts with beyond its part and stage: the launcher model's keys the loader
# can't do without (the tread, the hood's friction; a disc shooter's fence), set in the file afterward. The values are
# the samples' (tests/range_fixtures.py, configs/disc_robot.toml, tests/test_range_piece_shooter.py).
STARTERS = {
    "ball": [("wheels", [("preset", "35A"), ("width", 0.05)]), ("hood", [("friction", 0.3)])],
    "disc": [("wheels", [("preset", "urethane-60a-4in")]), ("layout", [("fence", "wedgetop")])],
    "piece": [("wheels", [("preset", "60A")])],
}


def _names(cls) -> list[str]:
    return [f.name for f in dataclasses.fields(cls)]


# Each kind's keys of [shooter] in the loader's order, and its launcher model's sub-tables with the keys [shooter] can
# set in each: the model's own keys less what the part gives (PART_KEYS, DISC_PART_KEYS; a ball hood's exit angle is
# the part's too), "preset" where the model takes one. A disc's [air] aero is the range's.
KIND_KEYS = {"ball": SHOOTER_KEYS, "disc": DISC_SHOOTER_KEYS, "piece": PIECE_SHOOTER_KEYS}
LAUNCHER_KEYS = {
    "ball": {"wheels": ["preset", *(k for k in _names(Wheels) if ("wheels", k) not in PART_KEYS)],
             "hood": [k for k in _names(Hood) if ("hood", k) not in PART_KEYS and k != "exit_angle_deg"],
             "air": ["preset", *_names(Air)]},
    "disc": {"wheels": list(DISC_WHEEL_KEYS),
             "layout": [k for k in disc_inputs._LAYOUT_KEYS if ("layout", k) not in DISC_PART_KEYS],
             "air": [k for k in _names(disc_inputs.DiscAir) if k != "aero"]},
    "piece": {"wheels": list(PIECE_WHEEL_KEYS), "air": ["preset", *_names(Air)]},
}
SECTIONS = {"ball": INLINE_SECTIONS, "disc": DISC_INLINE_SECTIONS, "piece": ("wheels", "air")}
SOURCES = {"ball": ["inline", "setup", "fit"], "disc": ["inline", "setup"], "piece": ["inline"]}
PINCH_FENCE = ("fence", "fence_friction")      # a disc pinch layout has no fence
# A sub-table's preset and the keys a preset fills ("Custom" writes them): the wheels' tread, the air, a disc fence.
CUSTOM = {"wheels": ("preset", ("durometer", "friction")),
          "air": ("preset", tuple(_names(Air))),
          "layout": ("fence", ("fence_friction",))}
LENGTHS = ("lanes", "wheels.width", "wheels.positions")     # written to ROUND


def fid(where: str) -> str:
    return f"{SECTION_FIELD}/{where}"


# The model's own default for a key left out ("hood.flare_deg": 30.0), shown as a box's placeholder.
_MODELS = {"ball": {"wheels": Wheels, "hood": Hood, "air": Air}, "piece": {"air": Air},
           "disc": {"layout": disc_inputs.Layout, "air": disc_inputs.DiscAir}}


def _key_defaults(kind: str) -> dict:
    out = {}
    for section, cls in _MODELS.get(kind, {}).items():
        for f in dataclasses.fields(cls):
            if isinstance(f.default, (int, float)) and not isinstance(f.default, bool):
                out[f"{section}.{f.name}"] = f.default
    return out


def _presets(kind: str) -> dict:
    """{section: {name: {key: value}}}: each preset the kind's sub-tables take, with the values Custom writes."""
    if kind == "disc":
        return {"wheels": {n: {k: v[k] for k in CUSTOM["wheels"][1] if k in v}
                           for n, v in disc_inputs.PRESETS.get("wheels", {}).items()},
                "fence": {n: {"fence_friction": v["friction"]} for n, v in disc_inputs.PRESETS.get("fence", {}).items()}}
    return {"wheels": {n: {k: v[k] for k in CUSTOM["wheels"][1] if k in v}
                       for n, v in LAUNCHER_PRESETS.get("wheels", {}).items()},
            "air": {n: {k: v[k] for k in CUSTOM["air"][1] if k in v} for n, v in LAUNCHER_PRESETS.get("air", {}).items()}}


def _starter(kind: str, section: str) -> dict:
    return dict(next((pairs for name, pairs in STARTERS[kind] if name == section), []))


def _part_params(world, name) -> dict:
    if world is None or world.parts is None:
        return {}
    inst = next((i for i in world.parts.instances if i.name == name), None)
    return dict(getattr(inst, "stock_params", None) or {})


def _launcher_keys(kind: str, sec: dict, world) -> dict:
    keys = {k: list(v) for k, v in LAUNCHER_KEYS.get(kind, LAUNCHER_KEYS["ball"]).items()}
    if kind == "disc" and _part_params(world, sec.get("part")).get("layout") == "pinch":
        keys["layout"] = [k for k in keys["layout"] if k not in PINCH_FENCE]
    return keys


def _setup_path(sec: dict, cfg_dir: Path | None) -> Path:
    return Path(cfg_dir if cfg_dir is not None else ".") / sec["setup"]


def file_values(sec: dict, kind: str, keys: dict, cfg_dir: Path | None) -> dict:
    """The setup file's [wheels], [hood], [air] (a disc's [layout]) as the loader reads them (their measurement files
    applied), each to the keys [shooter] can set: {section: {key: value}}. A ValueError (the loader's words) when the
    file can't be read."""
    path = _setup_path(sec, cfg_dir)
    if kind == "disc":
        raw = disc_setup_file(path)
    else:
        raw = _setup_file(path)
        try:
            raw, _ = apply_measured(raw, path)
        except LauncherConfigError as e:
            raise ValueError(str(e)) from None
    out = {}
    for section, allowed in keys.items():
        table = raw.get(section)
        out[section] = {k: v for k, v in table.items() if k in allowed} if isinstance(table, dict) else {}
    return out


def _ball_diameter(world) -> float | None:
    """The range's ball's diameter (m): a new lane goes this far past the last one."""
    ball = getattr(getattr(getattr(world, "parts", None), "range", None), "ball", None)
    return float(ball.diameter) if ball is not None else None


def _launcher(sec: dict, kind: str, world, cfg_dir: Path | None) -> dict:
    """The Launcher subsection's settings (see settings)."""
    idea = sec.get("launcher_part")
    keys = _launcher_keys(kind, sec, world)
    sections = ["air"] if idea is not None else list(SECTIONS.get(kind, INLINE_SECTIONS))
    source = "fit" if "fit" in sec else "setup" if "setup" in sec else "inline"
    fv, error = None, None
    if source == "setup" and isinstance(sec.get("setup"), str):
        try:
            fv = file_values(sec, kind, {k: keys[k] for k in sections}, cfg_dir)
        except ValueError as e:
            error = str(e)
    inlets = None
    if idea is not None and world is not None and world.parts is not None:
        inst = next((i for i in world.parts.instances if i.name == idea), None)
        ideas = getattr(getattr(inst, "part", None), "idea", None)
        inlets = len(ideas.inlets) if ideas is not None else None
    lanes = sec.get("lanes")
    presets = _presets(kind)
    return {"source": source, "sources": [] if idea is not None else SOURCES.get(kind, ["inline"]),
            "setup": sec.get("setup") if isinstance(sec.get("setup"), str) else None,
            "fit": sec.get("fit") if isinstance(sec.get("fit"), str) else None,
            "file_values": fv, "file_error": error,
            "inline": {k: dict(sec[k]) if isinstance(sec.get(k), dict) else None for k in sections},
            "sections": sections, "keys": {k: keys[k] for k in sections}, "wheel_keys": keys.get("wheels", []),
            "lane_positions": [float(x) for x in lanes] if isinstance(lanes, list) and lanes
            and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in lanes) else [0.0],
            "lanes_editable": kind == "ball",
            "inlets": inlets,
            "presets": {k: list(v) for k, v in presets.items()}, "preset_values": presets,
            "defaults": {"air": DEFAULT_PRESET.get("air") if kind != "disc" else None},
            "key_defaults": _key_defaults(kind)}


def _stocks(raw: dict) -> list[tuple[str, str]]:
    """The robot's [[part]] (name, stock) for each stock part, in its order."""
    out = []
    for p in raw.get("part", []) if isinstance(raw.get("part"), list) else []:
        if isinstance(p, dict) and isinstance(p.get("name"), str) and isinstance(p.get("stock"), str):
            out.append((p["name"], p["stock"]))
    return out


def _editable(sec) -> bool:
    """[shooter] written as tables the section can change: a [shooter] table whose hopper, intake and launcher model
    sub-tables are tables (or inline ones) and whose stages and beam breaks are [[...]] arrays of tables."""
    if not isinstance(sec, Table):
        return False
    tables = (Table, InlineTable)
    ok = {"hopper": tables, "intake": tables, "stage": (AoT,), "beam_break": (AoT,),
          "wheels": tables, "hood": tables, "air": tables, "layout": tables}
    return all(k not in sec or isinstance(sec[k], types) for k, types in ok.items())


def _shown(key: str, value) -> str:
    """A read-only key as the file writes it: `lanes = [...]`, or a sub-table with its header."""
    if isinstance(value, dict):
        return "\n".join([f"[shooter.{key}]", *(f"{k} = {_inline_text(v)}" for k, v in value.items())])
    return f"{key} = {_inline_text(value)}"


def settings(doc, world, cfg_dir: Path | None = None) -> dict:
    """What the Shooter section shows: whether there is a [shooter] (`present`) and the section can edit it
    (`editable`), the parts it can pick (launchers [{name, kind}], spinners: stock rollers and flywheels for a
    stage, rollers for the intake, mounts for the zone), ball_diameter (the range's ball's, m; None without a world
    or a ball), and the section as written: kind, part, hopper {capacity
    (None: left out), default}, stages [{name, part, path_length}], intake (None, or {part, at, pos, size, rate,
    min_surface_speed}), beam_breaks [{at, fraction, lane, dio, active_low}] (None for a key left out), lanes (how
    many), read_only [{key, text}] in the file's order, intake_part, launcher_part; and launcher, the launcher's
    settings: {source ("inline", "setup" or "fit"), sources (the ones this kind takes; none with launcher_part),
    setup, fit (the paths as written), file_values ({section: {key: value}} the setup file gives, or None),
    file_error (why the setup file couldn't be read, or None), inline ({section: the sub-table as written, or None}),
    sections (the sub-tables this kind takes: wheels, hood, air; a disc's wheels, layout, air; with launcher_part
    only air), keys ({section: the keys [shooter] can set there}), wheel_keys, lane_positions (lanes as written,
    [0.0] when left out), lanes_editable (a ball shooter's), inlets (with launcher_part: the idea's inlet count),
    presets ({wheels, air or fence: [names]}), preset_values ({...: {name: the values Custom writes}}), defaults
    ({air: the preset an [air] without one takes}), key_defaults ({"hood.flare_deg": the model's value for a key left
    out})}. `cfg_dir` is the robot file's folder: the setup file is found
    from it."""
    raw = doc.unwrap()
    stocks = _stocks(raw)
    mounts = ([f"{i.name}.{m.name}" for i in world.parts.instances for m in i.part.mounts]
              if world is not None and world.parts is not None else [])
    sec = raw.get("shooter")
    out = {"present": "shooter" in raw, "editable": _editable(doc.get("shooter")),
           "launchers": [{"name": n, "kind": LAUNCHER_STOCKS[s]} for n, s in stocks if s in LAUNCHER_STOCKS],
           "spinners": [n for n, s in stocks if s in SPINNER_STOCKS],
           "rollers": [n for n, s in stocks if s == "roller"], "mounts": mounts,
           "intake_default_speed": DEFAULT_MIN_SURFACE_SPEED,
           "ball_diameter": _ball_diameter(world)}
    if not isinstance(sec, dict):
        return out
    kind = sec.get("kind", "ball")
    hopper = sec.get("hopper") if isinstance(sec.get("hopper"), dict) else {}
    get = lambda t, keys: {k: t.get(k) for k in keys} if isinstance(t, dict) else None   # noqa: E731
    lanes = sec.get("lanes")
    out.update({
        "kind": kind, "part": sec.get("part"),
        "hopper": {"capacity": hopper.get("capacity"),
                   "default": DISC_CAPACITY if kind == "disc" else PIECE_CAPACITY if kind == "piece" else 0},
        "stages": [get(s, STAGE_KEYS) for s in sec.get("stage", []) if isinstance(s, dict)]
        if isinstance(sec.get("stage"), list) else [],
        "intake": get(sec.get("intake"), INTAKE_KEYS),
        "beam_breaks": [get(b, BEAM_KEYS) for b in sec.get("beam_break", []) if isinstance(b, dict)]
        if isinstance(sec.get("beam_break"), list) else [],
        "lanes": len(lanes) if isinstance(lanes, list) and lanes else 1,
        "read_only": [{"key": k, "text": _shown(k, v)} for k, v in sec.items()
                      if k not in (EDITED if out["editable"] else ("kind", "part"))],
        "intake_part": sec.get("intake_part"), "launcher_part": sec.get("launcher_part"),
        "launcher": _launcher(sec, kind, world, cfg_dir),
    })
    return out


# -- the op ----------------------------------------------------------------------------------------------------------
def _section(doc) -> Table:
    sec = doc.get("shooter")
    if sec is None:
        raise EditError(fid("section"), i18n.t("the robot has no {shooter_table}: add one first",
                                               shooter_table="[shooter]"))
    if not _editable(sec):
        raise EditError(fid("section"), i18n.t("{shooter_table} isn't written as tables the Robot tab edits ({tables}, "
                                               "...); edit the file by hand", shooter_table="[shooter]",
                                               tables="[shooter], [shooter.hopper], [[shooter.stage]]"))
    return sec


def _index(arr, i, where: str) -> int:
    n = len(arr) if arr is not None else 0
    if isinstance(i, bool) or not isinstance(i, int) or not 0 <= i < n:
        raise EditError(fid(where), i18n.t("there is no {table} number {number}", table=where, number=repr(i)))
    return i


def _tidy(v):
    """A length as written: to ROUND, never -0 (a list's each)."""
    if isinstance(v, list):
        return [_tidy(x) for x in v]
    if isinstance(v, float) and math.isfinite(v):
        r = round(v / ROUND) * ROUND
        return float(f"{r:.10g}") or 0.0
    return v


def _put(table, key: str, value, order: tuple) -> None:
    """Set `key` (None removes it) in its place among `order`."""
    if value is None:
        if key in table:
            del table[key]
        return
    earlier = tuple(reversed(order[:order.index(key)]))
    _set_value(table, key, _plain(value), earlier)


def _kind(sec) -> str:
    k = sec.get("kind", "ball")
    return k if k in KIND_KEYS else "ball"


def _relative(path, cfg_dir: Path | None):
    """A picked path as the robot file writes it: relative to its folder, with forward slashes."""
    if not isinstance(path, str) or not path.strip():
        return path
    p = Path(path.strip()).expanduser()
    if p.is_absolute() and cfg_dir is not None:
        try:
            return os.path.relpath(p, cfg_dir).replace(os.sep, "/")
        except ValueError:          # another drive (Windows): as given
            return p.as_posix()
    return path.strip().replace("\\", "/")


def _top(sec, key: str, value) -> None:
    """A plain key of [shooter] (lanes, setup, fit) in its place among the kind's keys; None removes it."""
    order = KIND_KEYS[_kind(sec)]
    if key not in order:
        order = SHOOTER_KEYS
    _put(sec, key, value, order)


def _sub(sec, name: str, create: bool):
    """[shooter.<name>], made (in the kind's order, before the sub-tables that follow it) when `create`; else None."""
    if name in sec:
        return sec[name]
    if not create:
        return None
    order = KIND_KEYS[_kind(sec)]
    later = order[order.index(name) + 1:] if name in order else ()
    insert_table(sec, name, tomlkit.table(), before=tuple(k for k in later if isinstance(sec.get(k), (Table, AoT))))
    return sec[name]


def _drop_empty(sec, name: str) -> None:
    t = sec.get(name)
    if t is not None and not len(t):
        if isinstance(t, Table):
            _remove_table(sec, name)
        else:
            del sec[name]


def _launcher_set(sec, section: str, k: str, value, file_values: dict | None) -> None:
    """[shooter.<section>] <k> = value (None removes it; the sub-table goes with its last key). `<preset>` set
    removes the keys the preset fills; the pseudo-key `custom` writes the current preset's values in their place
    (the one written here, else the setup file's, else the default, else Add a shooter's) and removes the preset."""
    kind = _kind(sec)
    if "launcher_part" in sec:
        allowed = {"air": LAUNCHER_KEYS["ball"]["air"]}
    else:
        allowed = {n: LAUNCHER_KEYS[kind][n] for n in SECTIONS[kind]}
    if section not in allowed:
        raise EditError(fid(section), i18n.t("this shooter has no {table}", table=f"[shooter.{section}]"))
    custom = CUSTOM.get(section)
    if k == "custom" and custom is not None:
        if value is not True:
            raise EditError(fid(f"{section}.custom"), i18n.t("custom is set with true"))
        t = _sub(sec, section, True)
        pkey, filled = custom
        presets = _presets(kind)["fence" if section == "layout" else section]
        fallback = (DEFAULT_PRESET.get(section) if kind != "disc" else None) or _starter(kind, section).get(pkey)
        name = t.get(pkey) or ((file_values or {}).get(section) or {}).get(pkey) or fallback
        if name in presets:
            for key, v in presets[name].items():
                if key not in t:
                    _put(t, key, v, allowed[section])
        if pkey in t:
            del t[pkey]
        return
    if k not in allowed[section]:
        raise EditError(fid(section), i18n.t("{table} has no setting {key}", table=f"[shooter.{section}]", key=repr(k)))
    t = _sub(sec, section, value is not None)
    if t is None:
        return
    if custom is not None and k == custom[0] and value is not None:
        for key in custom[1]:
            if key in t:
                del t[key]
    _put(t, k, _tidy(value) if f"{section}.{k}" in LENGTHS else value, allowed[section])
    _drop_empty(sec, section)


def _set(doc, sec, key, value, cfg_dir: Path | None = None, file_values: dict | None = None) -> None:
    head, _, rest = key.partition(".") if isinstance(key, str) else ("", "", "")
    if key == "lanes":
        _top(sec, "lanes", _tidy(value) if isinstance(value, list) else value)
        return
    if key in ("setup", "fit"):
        _top(sec, key, _relative(value, cfg_dir))
        return
    if head in ("wheels", "hood", "air", "layout") and rest:
        _launcher_set(sec, head, rest, value, file_values)
        return
    if head == "hopper" and rest == "capacity":
        if "hopper" not in sec:
            if value is None:
                return
            _add_table(sec, "hopper", first=True)
        _put(sec["hopper"], "capacity", value, ("capacity",))
        return
    if head == "intake":
        if "intake" not in sec:
            raise EditError(fid("intake"), i18n.t("the shooter has no intake zone: add one first"))
        if rest not in INTAKE_KEYS:
            raise EditError(fid("intake"), i18n.t("{table} has no setting {key}", table="[shooter.intake]",
                                                  key=repr(rest)))
        _put(sec["intake"], rest, _tidy(value) if rest in ("pos", "size") else value, INTAKE_KEYS)
        return
    if head in ("stage", "beam_break"):
        i, _, k = rest.partition(".")
        arr = sec.get(head)
        idx = _index(arr, int(i) if i.isdigit() else i, head)
        keys = STAGE_KEYS if head == "stage" else BEAM_KEYS
        if k not in keys:
            raise EditError(fid(f"{head}.{idx}"), i18n.t("{table} has no setting {key}",
                                                         table=f"[[shooter.{head}]]", key=repr(k)))
        t = arr[idx]
        if head == "stage" and k == "name":
            old = t.get("name")
            for bb in sec.get("beam_break", []):     # a stage's beam breaks follow its new name
                if old is not None and bb.get("at") == f"stage:{old}" and isinstance(value, str):
                    _set_value(bb, "at", f"stage:{value}")
        if head == "beam_break" and k == "at":       # where along a stage: halfway, until the student says
            if isinstance(value, str) and value.startswith("stage:"):
                if "fraction" not in t:
                    _put(t, "fraction", FRACTION, BEAM_KEYS)
            elif "fraction" in t:
                del t["fraction"]
        _put(t, k, _tidy(value) if k == "path_length" else value, keys)
        return
    raise EditError(fid(key if isinstance(key, str) else "section"),
                    i18n.t("the Robot tab doesn't edit {key}; it is set in the file", key=repr(key)))


def _add_table(sec, name: str, first: bool = False) -> Table:
    """A new [shooter.<name>] sub-table: first (before the other sub-tables) or at the end."""
    t = tomlkit.table()
    if first:
        keys = [k for k in sec if isinstance(sec[k], (Table, AoT))]
        if keys:
            body = sec.value.body
            at = next(i for i, (k, _) in enumerate(body) if k is not None and k.key == keys[0])
            sec.value._insert_at(at, name, t)
            dict.__setitem__(sec, name, t)
            return sec[name]
    if len(sec):
        ensure_newline_end(leaf(sec))
    sec.append(name, t)
    return sec[name]


def _new_table(pairs) -> Table:
    t = tomlkit.table()
    for k, v in pairs:
        t.add(k, _plain(v))
    return t


def _free_name(sec) -> str:
    taken = {s.get("name") for s in sec.get("stage", [])}
    n = len(taken) + 1
    while f"stage{n}" in taken:
        n += 1
    return f"stage{n}"


def _pick(choices: list[str], *avoid: set) -> str | None:
    """The first choice none of `avoid` has; failing that, the first the first set doesn't have; else the first."""
    for sets in (avoid, avoid[:1], ()):
        for c in choices:
            if not any(c in s for s in sets):
                return c
    return None


def _source(sec, to, path, cfg_dir: Path | None) -> None:
    """Where the launcher's settings come from: "fit" (a Bench fit at `path`: setup, [wheels] and [hood] go),
    "setup" (a setup file at `path`: fit goes, what is written here stays as overrides) or "inline" (setup and fit
    go; a setup file's values are written here under what already is, a fit's wheels and hood are Add a shooter's)."""
    if "launcher_part" in sec:
        raise EditError(fid("section"), i18n.t("the Bench idea {name} is the launcher: its settings are the idea's",
                                               name=repr(sec["launcher_part"])))
    kind = _kind(sec)
    if to == "fit" and "fit" not in SOURCES[kind]:
        raise EditError(fid("fit"), i18n.t("a Bench fit is for a ball shooter: this robot's {shooter_table} has "
                                           "{kind}", shooter_table="[shooter]", kind=f'kind = "{kind}"'))
    if to in ("fit", "setup"):
        if not isinstance(path, str) or not path.strip():
            raise EditError(fid(to), i18n.t("pick a file first"))
        other = "setup" if to == "fit" else "fit"
        if other in sec:
            del sec[other]
        _top(sec, to, _relative(path, cfg_dir))
        if to == "fit":
            for name in ("wheels", "hood"):
                if name in sec:
                    if isinstance(sec[name], Table):
                        _remove_table(sec, name)
                    else:
                        del sec[name]
        return
    if to != "inline":
        raise EditError(fid("section"), i18n.t("the launcher's settings come from {inline}, {setup} or {fit}, not "
                                               "{to}", inline="inline", setup="setup", fit="fit", to=repr(to)))
    copied = {}
    if "setup" in sec and isinstance(sec.get("setup"), str):
        try:
            copied = file_values(sec, kind, {n: LAUNCHER_KEYS[kind][n] for n in SECTIONS[kind]}, cfg_dir)
        except ValueError:
            copied = {}         # a file that can't be read has nothing to copy
    elif "fit" in sec:
        copied = {name: dict(pairs) for name, pairs in STARTERS[kind] if name not in sec}
    for name in ("setup", "fit"):
        if name in sec:
            del sec[name]
    for name in SECTIONS[kind]:
        values = {k: v for k, v in (copied.get(name) or {}).items() if k not in (sec.get(name) or {})}
        if values:
            t = _sub(sec, name, True)
            for k, v in values.items():
                _put(t, k, v, LAUNCHER_KEYS[kind][name])


def apply(doc, body: dict, *, mounts: list[str], taken_dios: set[int], piece: str | None,
          cfg_dir: Path | None = None) -> None:
    """The op `shooter` on the robot document: body {action, ...}:
        add {part}            a [shooter] for the launcher part `part` (its kind, and the range's piece for a
                              pinch_shooter) with one stage on the first stock roller or flywheel
        remove                the whole [shooter] with its sub-tables
        set {key, value} or {values: {key: value}}   hopper.capacity, stage.<i>.<name|part|path_length>,
                              intake.<key>, beam_break.<i>.<key>, lanes, setup, fit, wheels.<key>, hood.<key>,
                              air.<key>, layout.<key>; None removes the key. Renaming a stage moves its
                              beam breaks; a beam break put on a stage gets fraction 0.5, one taken off loses it.
                              A preset (wheels.preset, air.preset, layout.fence) set removes the keys it fills;
                              <section>.custom = true writes them from the current preset and removes it
        source {to, path}     where the launcher's settings come from: "inline", "setup" or "fit" (_source)
        add_stage, remove_stage {index}, move_stage {index, to}
        add_intake, remove_intake    the zone: on a roller no stage uses, centered on it in its mount's frame
        add_beam, remove_beam {index}  a beam break at the hopper on the first DIO nothing takes
    `mounts` (the robot's, for a zone on a roller attached to nothing), `taken_dios` (the DIO channels the robot's
    devices take) and `piece` (the range's rigid piece) come from the robot as it loads now; `cfg_dir` is the robot
    file's folder (a picked path is written relative to it, the setup file is found from it)."""
    action = body.get("action")
    raw = doc.unwrap()
    stocks = dict(_stocks(raw))
    if action == "add":
        if "shooter" in doc:
            raise EditError(fid("section"), i18n.t("the robot already has a {shooter_table}",
                                                   shooter_table="[shooter]"))
        part = body.get("part")
        if stocks.get(part) not in LAUNCHER_STOCKS:
            raise EditError(fid("part"), i18n.t("{name} isn't a stock launcher, disc_shooter or pinch_shooter part",
                                                name=repr(part)))
        spinner = next((n for n, s in stocks.items() if s in SPINNER_STOCKS), None)
        if spinner is None:
            raise EditError(fid("section"), i18n.t("a shooter needs at least one stage, a stock roller or flywheel "
                                                   "that carries the balls to the launcher: add one first"))
        keys = list(doc.keys())
        if keys and isinstance(doc[keys[-1]], (dict, list)):
            ensure_newline_end(doc[keys[-1]])
        sec = tomlkit.table()
        kind = LAUNCHER_STOCKS[stocks[part]]
        if kind != "ball":
            sec.add("kind", kind)
        sec.add("part", part)
        if kind == "piece" and piece is not None:
            sec.add("piece", piece)
        for name, pairs in STARTERS[kind]:
            sec.add(name, _new_table(pairs))
        doc["shooter"] = sec
        insert_aot_item(doc["shooter"], "stage", _new_table([("name", "feeder"), ("part", spinner),
                                                             ("path_length", STAGE_LENGTH)]))
        return
    sec = _section(doc)
    if action == "remove":
        _remove_table(doc, "shooter")
        return
    if action == "set":
        values = body.get("values")
        pairs = list(values.items()) if isinstance(values, dict) else [(body.get("key"), body.get("value"))]
        fv = None
        if "setup" in sec and isinstance(sec.get("setup"), str):
            kind = _kind(sec)
            try:
                fv = file_values(sec, kind, {n: LAUNCHER_KEYS[kind][n] for n in SECTIONS[kind]}, cfg_dir)
            except ValueError:
                fv = None
        for key, value in pairs:
            _set(doc, sec, key, value, cfg_dir, fv)
        return
    if action == "source":
        _source(sec, body.get("to"), body.get("path"), cfg_dir)
        return
    spinners = [n for n, s in stocks.items() if s in SPINNER_STOCKS]
    rollers = [n for n, s in stocks.items() if s == "roller"]
    in_stages = {s.get("part") for s in sec.get("stage", [])}
    intake = sec.get("intake")
    zone_part = {intake.get("part")} if isinstance(intake, dict) else set()
    if action == "add_stage":
        part = _pick(spinners, in_stages, zone_part)
        if part is None:
            raise EditError(fid("stage"), i18n.t("a stage runs on a stock roller or flywheel: add one first"))
        insert_aot_item(sec, "stage", _new_table([("name", _free_name(sec)), ("part", part),
                                                  ("path_length", STAGE_LENGTH)]), before=("intake", "beam_break"))
        return
    if action == "remove_stage":
        remove_aot_item(sec, "stage", _index(sec.get("stage"), body.get("index"), "stage"))
        return
    if action == "move_stage":
        arr = sec.get("stage")
        i = _index(arr, body.get("index"), "stage")
        to = _index(arr, body.get("to"), "stage")
        if i != to:
            t = arr[i]
            remove_aot_item(sec, "stage", i)
            insert_aot_item(sec, "stage", t, to)
        return
    if action == "add_intake":
        if "intake" in sec:
            raise EditError(fid("intake"), i18n.t("the shooter already has an intake zone"))
        part = _pick(rollers, in_stages)
        if part is None:
            raise EditError(fid("intake"), i18n.t("the intake zone runs on a stock roller: add one first"))
        p = next(x for x in raw.get("part", []) if isinstance(x, dict) and x.get("name") == part)
        at, pos = p.get("attach"), p.get("pos", [0.0, 0.0, 0.0])
        if not isinstance(at, str) or at not in mounts:
            at, pos = (mounts[0] if mounts else None), [0.0, 0.0, 0.0]
        t = _add_table(sec, "intake")
        for k, v in (("part", part), ("at", at), ("pos", [float(x) for x in pos]), ("size", ZONE_SIZE),
                     ("rate", ZONE_RATE)):
            if v is not None:
                t.add(k, _plain(v))
        return
    if action == "remove_intake":
        if "intake" not in sec:
            raise EditError(fid("intake"), i18n.t("the shooter has no intake zone"))
        if isinstance(sec["intake"], Table):
            _remove_table(sec, "intake")
        else:
            del sec["intake"]
        return
    if action == "add_beam":
        mine = {b.get("dio") for b in sec.get("beam_break", [])}
        dio = next(n for n in range(10_000) if n not in taken_dios and n not in mine)
        insert_aot_item(sec, "beam_break", _new_table([("at", "hopper"), ("dio", dio)]))
        return
    if action == "remove_beam":
        remove_aot_item(sec, "beam_break", _index(sec.get("beam_break"), body.get("index"), "beam_break"))
        return
    raise EditError(fid("section"), i18n.t("unknown shooter action {action} (add, remove, set, source, add_stage, "
                                           "remove_stage, move_stage, add_intake, remove_intake, add_beam, "
                                           "remove_beam)", action=repr(action)))


def fit_refusal(robot: Path, fit: Path) -> str | None:
    """Why the Bench fit `fit` can't go on the robot config `robot` (the Bench tab's Use on a robot..., #188), in
    plain words, or None when it can: the source action above on a copy of the file (no [shooter] yet, a Bench idea
    as the launcher, a disc or piece shooter), then the loader on the result (a fit for another ball, the other kind
    of hood), an error the file doesn't have already being the reason. Nothing is written."""
    from . import validate      # here: validate builds the world, which this module's callers don't need
    try:
        text = Path(robot).read_text(encoding="utf-8")
        doc = tomlkit.parse(text)
    except (OSError, UnicodeDecodeError, tomlkit.exceptions.TOMLKitError) as e:
        return i18n.t("it can't be read: {why}", why=e)
    try:
        apply(doc, {"action": "source", "to": "fit", "path": str(fit)}, mounts=[], taken_dios=set(), piece=None,
              cfg_dir=Path(robot).parent)
    except EditError as e:
        return e.message
    after = validate.check(tomlkit.dumps(doc), Path(robot))
    if after.ok:
        return None
    had = {(e.field, e.message) for e in validate.check(text, Path(robot)).errors}
    return next((e.message for e in after.errors if (e.field, e.message) not in had), None)


def follow_rename(doc, old: str, new: str) -> None:
    """A part renamed from `old` to `new`: [shooter] part, the stages' parts, the intake's part and its `at`
    ("<part>.<mount>") follow."""
    sec = doc.get("shooter")
    if not isinstance(sec, dict):
        return
    if sec.get("part") == old:
        _set_value(sec, "part", new)
    for st in sec.get("stage", []) if isinstance(sec.get("stage"), list) else []:
        if isinstance(st, dict) and st.get("part") == old:
            _set_value(st, "part", new)
    it = sec.get("intake")
    if isinstance(it, dict):
        if it.get("part") == old:
            _set_value(it, "part", new)
        at = it.get("at")
        if isinstance(at, str) and at.split(".", 1)[0] == old and "." in at:
            _set_value(it, "at", new + at[len(old):])
