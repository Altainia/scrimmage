"""Lists of things from FRC seasons, newest season first.

A built-in field (`2026-bump`) or a game piece preset (`2024-note`) is named for its season. Every list the editor
shows of them (the Test tab's fields, the piece and ball presets) is sorted here, so they all read the same way: the
latest season at the top, alphabetical within a season, and the undated ones (a stand-in ladder, a reef branch) after,
in the order they came.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from typing import TypeVar

T = TypeVar("T")
_YEAR = re.compile(r"(\d{4})(?![0-9])")


def year_of(name: str | None) -> int | None:
    """The season a name starts with (`2026-bump` -> 2026), or None."""
    m = _YEAR.match(name) if isinstance(name, str) else None
    return int(m.group(1)) if m else None


def newest_first(items: Iterable[T], key: Callable[[T], str | None] = lambda x: x) -> list[T]:
    """`items` with the dated ones newest season first (alphabetical within a season), then the undated ones in their
    order. `key` gives an item's name."""
    items = list(items)
    dated = sorted((x for x in items if year_of(key(x)) is not None), key=lambda x: (-year_of(key(x)), key(x)))
    return dated + [x for x in items if year_of(key(x)) is None]
