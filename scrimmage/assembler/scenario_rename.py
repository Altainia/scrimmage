"""A part renamed in the Robot tab, followed into the scenario files that use the robot (issue #219).

A part-built robot names everything on a part "<part>.<...>" (its motors, joints, bodies, geoms, cameras and hooks),
and a scenario names them in its checks' signals (motor.<motor>.current|command, joint.<joint>.position|velocity,
climb.hook.<hook>.load), its must_touch / never_touch targets and its screenshots' and contact sheets' views
(camera:<camera>). After a rename the scenario still says the old name. rewrite() changes such a name only when it
starts with "<old>." and the robot (as built after the rename) has the same name starting with "<new>.": a key or a
string that merely holds the old name (a description, a console check's text, an nt: topic, another part whose name
starts the same) is left alone, and the rest of the file stays byte for byte as it was (tomlkit)."""

from __future__ import annotations

import os
from pathlib import Path

import mujoco
import tomlkit
from tomlkit.exceptions import TOMLKitError
from tomlkit.items import String, StringType

from .tomlutil import set_value

SIGNAL_CHECKS = ("at_end", "always", "by_time")   # the checks whose table names a `signal`
CONTACT_CHECKS = ("must_touch", "never_touch")
KINDS = ("motor", "joint", "hook", "contact", "camera")


def names_of(world) -> dict[str, set[str]]:
    """The robot's names a scenario can give, by kind: its motors, joints, hooks, contact targets (the geoms and
    bodies a contact check can name) and cameras."""
    from ..terrain.climb import robot_hooks
    m = world.model
    return {"motor": {b.name for b in world.motors},
            "joint": set(world.joint_states()),
            "hook": set(robot_hooks(m, world.robot_body)),
            "contact": set(world.contact_names()),
            "camera": {n for n in (mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_CAMERA, i) for i in range(m.ncam)) if n}}


def _follow(name: str, old: str, new: str, have: set[str]) -> str | None:
    """`name` with the part renamed, when it is one of the part's (`have` holds the new one), else None."""
    if not name.startswith(old + "."):
        return None
    renamed = new + name[len(old):]
    return renamed if renamed in have else None


def renamed_signal(signal: str, old: str, new: str, names: dict[str, set[str]]) -> str | None:
    """A check's signal with the part renamed, or None when it doesn't name the part."""
    for prefix, kind in (("motor.", "motor"), ("joint.", "joint")):
        if signal.startswith(prefix):
            thing, dot, field = signal[len(prefix):].rpartition(".")
            r = _follow(thing, old, new, names[kind]) if dot else None
            return None if r is None else f"{prefix}{r}.{field}"
    if signal.startswith("climb.hook.") and signal.endswith(".load"):
        r = _follow(signal[len("climb.hook."):-len(".load")], old, new, names["hook"])
        return None if r is None else f"climb.hook.{r}.load"
    return None


def _renamed_view(view: str, old: str, new: str, names: dict[str, set[str]]) -> str | None:
    if not view.startswith("camera:"):
        return None
    r = _follow(view[len("camera:"):], old, new, names["camera"])
    return None if r is None else f"camera:{r}"


def _like(old_item, text: str):
    """`text` as a TOML string written as `old_item` was (single or double quotes)."""
    if isinstance(old_item, String):
        t = old_item.type
        return tomlkit.string(text, literal=t in (StringType.SLL, StringType.MLL),
                              multiline=t in (StringType.MLB, StringType.MLL))
    return text


def _set(table, key: str, text: str) -> None:
    old = table.item(key) if hasattr(table, "item") else table[key]
    set_value(table, key, _like(old, text))


def rewrite(text: str, old: str, new: str, names: dict[str, set[str]]) -> tuple[str, list[dict]]:
    """The scenario `text` with part `old`'s names renamed to `new` (names_of the robot after the rename), and the
    changes made, in file order: [{step (from 1), step_name (None without one), old, new}]. A text that isn't a
    scenario tomlkit can read comes back as it was, with no changes."""
    try:
        doc = tomlkit.parse(text)
    except TOMLKitError:
        return text, []
    steps = doc.get("step")
    if not isinstance(steps, list):
        return text, []
    changes: list[dict] = []
    for i, step in enumerate(steps, 1):
        if not isinstance(step, dict):
            continue
        step_name = step.get("name")
        step_name = str(step_name) if isinstance(step_name, str) else None

        def change(table, key: str, renamed: str | None) -> None:
            if renamed is not None:
                changes.append({"step": i, "step_name": step_name, "old": str(table[key]), "new": renamed})
                _set(table, key, renamed)

        checks = step.get("check")
        for c in checks if isinstance(checks, list) else ():
            if not isinstance(c, dict):
                continue
            for kind in SIGNAL_CHECKS:
                spec = c.get(kind)
                if isinstance(spec, dict) and isinstance(spec.get("signal"), str):
                    change(spec, "signal", renamed_signal(str(spec["signal"]), old, new, names))
            for kind in CONTACT_CHECKS:
                if isinstance(c.get(kind), str):
                    change(c, kind, _follow(str(c[kind]), old, new, names["contact"]))
        shots = step.get("screenshot")
        for sh in [*(shots if isinstance(shots, list) else ()), step.get("contact_sheet")]:
            if isinstance(sh, dict) and isinstance(sh.get("view"), str):
                change(sh, "view", _renamed_view(str(sh["view"]), old, new, names))
    return (tomlkit.dumps(doc) if changes else text), changes


def scenarios_of(robot: Path, folders) -> list[Path]:
    """The scenario files (classify's "scenario") directly in `folders` whose `config` names the robot config
    `robot`, each once, in the folders' order and sorted within each."""
    from .. import teamfolders, tomltext
    from .server_common import classify
    robot = Path(robot).resolve()
    out: list[Path] = []
    for folder in folders:
        try:
            files = sorted(p for p in Path(folder).glob("*.toml") if p.is_file())
        except OSError:
            continue
        for p in files:
            p = p.resolve()
            if p in out or p == robot or classify(p) != "scenario":
                continue
            try:
                c = tomltext.loads(p.read_text(encoding="utf-8")).get("config")
                target = (p.parent / teamfolders.expand(c)).resolve() if isinstance(c, str) else None
            except (OSError, UnicodeDecodeError, ValueError, teamfolders.TeamFolderError):
                continue
            if target is not None and (target == robot or _same(target, robot)):
                out.append(p)
    return out


def _same(a: Path, b: Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False
