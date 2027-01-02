"""Candidate config text -> the real loader and assembler -> errors and warnings keyed by GUI field."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .. import tomltext
from ..checks import shown
from ..config import ConfigError, build_world, load_config_text
from ..inspection.report import warnings


@dataclass(frozen=True)
class FieldError:
    field: str
    message: str
    code: str | None = field(default=None, compare=False)   # what the error is, for code that mustn't read its words
    detail: str | None = field(default=None, compare=False)  # the message without where it is (a scenario's errors)


_PLACE = re.compile(r"parts\[\d+\] (?=['\"])")     # a named [[part]]'s place in a message: "parts[2] 'dt'"


def identity(e: FieldError) -> tuple[str, str]:
    """What an error is, for the rules that compare a file's errors before and after an edit (the Robot tab's
    app_attach._robot_refusal, the Bench fit's shooter_edits.fit_refusal): its field and its message without the
    places of named parts (parts[2] 'dt' -> parts[] 'dt', #405). Adding or removing a part before another moves the
    other's place in the file, not its error. A part with no name keeps its place: it is all that tells it apart. The
    errors carry no code to compare instead (a PartError has its words and fields only)."""
    return e.field, _PLACE.sub("parts[] ", e.message)


@dataclass
class Result:
    ok: bool
    errors: list[FieldError] = field(default_factory=list)
    warnings: list[FieldError] = field(default_factory=list)
    world: object = None


def _strip_path(message: str, path) -> str:
    for p in {str(path), str(Path(path).resolve())}:
        if message.startswith(p + ": "):
            return message[len(p) + 2:]
    return message


def _placed(fields) -> list[str]:
    """The Robot tab's field ids for an error's or warning's (part, field) pairs (PartError.fields)."""
    return [f"{part}/{name}" for part, name in fields]


def _map_error(message: str, fields=()) -> list[FieldError]:
    """`message` on the fields its error names (spec L3: by its fields, not its words), else on the status line."""
    return [FieldError(f, message) for f in _placed(fields)] or [FieldError("status", message)]


def _map_warning(message: str) -> FieldError:
    """A warning on its field (a parts.model.Noted names it), else on the status line, in the Language setting (a
    checks.Said's words: the tab words them again when the setting changes, #388)."""
    placed = _placed(getattr(message, "fields", ()))
    return FieldError(placed[0] if placed else "status", str(shown(message)))


def _with_each_part(text: str, path, message: str, fields) -> list[FieldError]:
    """The errors of a robot the loader fails on with `message` (about `fields`), each [[part]] checked on its own
    (#391, parts.assemble.part_mistakes): each part's first error, in file order, and one error for the rest of the
    file: the loader's, when it is about no part, else the parts' assembly's own tables' ([field], [range]). The
    loader's error about a part is kept only when the part's own check found nothing there (an error between parts,
    such as a device bound twice). A part's error doesn't depend on another part's, so an edit on one part leaves
    another's as it was: the Robot tab's edit rule (app_attach._robot_refusal) compares them by identity (field and
    message without the parts' places in the file).
    Each is worded now, in the Language setting: the tab checks the file again when the setting changes."""
    first = _map_error(message, fields)
    try:
        raw = tomltext.loads(text)
        from ..parts.assemble import part_mistakes
        own, rest = part_mistakes(raw, Path(path).resolve().parent)
    except Exception:        # a TOML error (the loader's message says so), or a bug-shaped failure: the loader's
        return first
    names = {e.get("name") for e in raw.get("part", ())}
    out: list[FieldError] = []

    def add(found: list[FieldError]) -> None:
        out.extend(f for f in found if f not in out)

    about = {p for p, _ in fields if p in names}     # the parts the loader's error is about
    if not about:
        add(first)                                   # the rest of the file's error
    for err in own:
        add(_map_error(str(err), getattr(err, "fields", ())))
    failed = {p for err in own for p, _ in getattr(err, "fields", ())}
    if about and rest is not None:
        add(_map_error(str(rest), getattr(rest, "fields", ())))
    if about and not about & failed:
        add(first)
    return out


def check(text: str, path) -> Result:
    """Run `text` through load_config_text and build_world; never raises for a bad config. A config with an
    [inspection] section also warns of each limit the robot is over at its start pose (inspection.report.warnings,
    in the Units and Language settings). A Bench idea's shape inside another part warns on the idea's row
    (overlap.idea_overlaps)."""
    try:
        cfg = load_config_text(text, path)
        world = build_world(cfg)
    except ConfigError as e:
        return Result(False, _with_each_part(text, path, _strip_path(str(e), path), e.fields), [], None)
    except Exception as e:   # a bug-shaped failure still must not take the server down
        return Result(False, [FieldError("status", f"{type(e).__name__}: {e}")], [], None)
    from .overlap import idea_overlaps   # here: overlap imports FieldError from this module
    found = [_map_warning(w) for w in world.warnings] + idea_overlaps(world)
    if world.inspection is not None:     # an [inspection] section: its over-limit lines on the status line
        found += [FieldError("status", shown(w)) for w in warnings(world.inspection.start)]
    return Result(True, [], found, world)
