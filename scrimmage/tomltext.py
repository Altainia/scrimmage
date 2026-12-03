"""Reading TOML that people write, with a hint for Windows paths in double quotes.

In TOML's double-quoted strings a backslash starts an escape, so a path pasted from Windows Explorer breaks:
"C:\\Users\\me" is an error ("Invalid hex value"), and "C:\\team\\robot.toml" is worse: it reads without one, as
"C:", a tab, "eam", a carriage return and "obot.toml". loads() is tomllib.loads that adds how to write the path to
the first kind of error, and makes the second kind one: a string starting with a drive letter and then a character
only an escape gives (a tab, a newline, a carriage return, a backspace or a form feed) can't be a Windows path.
Either way it raises tomllib.TOMLDecodeError, so callers report it as they report any TOML error.
"""

from __future__ import annotations

import re
import tomllib
from typing import Any

from . import i18n

_QUOTED_BACKSLASH = re.compile(r'"[^"\n]*\\')       # a double-quoted string on the line with a backslash in it
_LINE = re.compile(r"\(at line (\d+), column \d+\)")
_MANGLED = re.compile(r"^[A-Za-z]:[\x08\t\n\x0c\r]")


class MangledPathError(tomllib.TOMLDecodeError):
    """A string that was a Windows path before TOML read its backslashes as escapes."""

    def __init__(self, msg: str):
        ValueError.__init__(self, msg)    # not TOMLDecodeError's: from Python 3.14 that wants the document and position


def hint() -> str:
    # the example paths are what a student types, so placeholders, never translated (tests/test_i18n_typed.py)
    return i18n.t("In double quotes a backslash starts an escape: write a Windows path with forward slashes "
                  "({slashes}) or in single quotes ({quoted}).",
                  slashes='"C:/team/robot.toml"', quoted="'C:\\team\\robot.toml'")


def explain(error: Exception, text: str, line: int | None = None) -> str:
    """``error``'s message, with hint() when the line it points at (``line``, or the "(at line N" in a tomllib
    message) has a backslash inside double quotes."""
    msg = str(error)
    if line is None:
        m = _LINE.search(msg)
        line = int(m.group(1)) if m else None
    lines = text.splitlines()
    if line is not None and 1 <= line <= len(lines) and _QUOTED_BACKSLASH.search(lines[line - 1]):
        return f"{msg}. {hint()}"
    return msg


def loads(text: str) -> dict[str, Any]:
    """tomllib.loads(text), with explain()'s hint on an error, and a MangledPathError for a mangled Windows path."""
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        e.args = (explain(e, text), *e.args[1:])
        raise
    bad = _mangled(raw, "")
    if bad is not None:
        key, value = bad
        raise MangledPathError(i18n.t("{key} = {value} isn't a usable path. {hint}", key=key,
                                      value=_shown(value), hint=hint()))
    return raw


def _mangled(v: Any, key: str) -> tuple[str, str] | None:
    """The first (dotted key, string) under ``v`` that is a Windows path TOML's escapes mangled, or None."""
    if isinstance(v, str):
        return (key, v) if _MANGLED.match(v) else None
    items = v.items() if isinstance(v, dict) else enumerate(v) if isinstance(v, list) else ()
    for k, sub in items:
        found = _mangled(sub, f"{key}[{k}]" if isinstance(k, int) else f"{key}.{k}" if key else str(k))
        if found is not None:
            return found
    return None


def _shown(s: str) -> str:
    """``s`` as it reads with its control characters as the escapes that made them."""
    return '"' + s.translate({8: "\\b", 9: "\\t", 10: "\\n", 12: "\\f", 13: "\\r"}) + '"'
