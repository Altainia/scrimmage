"""Inventor's material names, as the Part tab's materials (`cad.mass.MATERIALS` keys).

An Inventor export names each part's material as Inventor's library does ("Aluminum 6061", "Steel, Mild"). Only the
names whose Part tab material is the same stuff are here; anything else (ABS, brass, a team's own library entry)
comes in as a custom material with the density Inventor gave it (settings.new_import), and Inventor's "Generic" or
"Default" is no choice at all, so the Part tab still asks.
"""

from __future__ import annotations

TABLE: dict[str, str] = {
    "aluminum 6061": "aluminum",
    "aluminum 6061-t6": "aluminum",
    "aluminum-6061": "aluminum",
    "aluminum 6061-t651": "aluminum",
    "aluminium 6061": "aluminum",
    "steel": "steel",
    "steel, mild": "steel",
    "steel, carbon": "steel",
    "stainless steel": "steel",
    "stainless steel, 304": "steel",
    "stainless steel, 440c": "steel",
    "polycarbonate": "polycarbonate",
    "pc plastic": "polycarbonate",
    "hdpe": "hdpe",
    "polyethylene, high density": "hdpe",
    "nylon": "nylon",
    "nylon 6/6": "nylon",
    "nylon-6/6": "nylon",
    "pla": "pla",
    "petg": "petg",
    "carbon fiber": "carbon_fiber",
    "plywood": "plywood",
}

GENERIC = frozenset({"generic", "default", ""})


def is_generic(name: str | None) -> bool:
    """Whether `name` is no material at all (Inventor's Generic or Default, or none)."""
    return name is None or name.strip().lower() in GENERIC


def part_tab_material(name: str | None) -> str | None:
    """The `MATERIALS` key for Inventor material `name`; None for Generic, Default, none, or a name not in TABLE."""
    if is_generic(name):
        return None
    return TABLE.get(" ".join(name.strip().lower().split()))
