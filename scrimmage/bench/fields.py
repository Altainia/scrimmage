"""Plain-word help, units and choices for every bench key, read from `fields.toml`.

The Bench tab's forms show these beside each field. `FIELDS` is keyed `"<section>.<key>"`, as the parser's
`spec._SECTIONS` names them; a list or shaft section's key applies to every entry. `_in` inch variants are not
separate fields: `length` says a key has one.

The shape editor's metadata rides along: a key's `group` (its heading), `axis`/`axes`/`measures` (what its axis
marker draws), `shown_when` (when it applies, read against `effective` values), `unset` (what leaving a choice out
means), `seed` (what a mode switch writes when it becomes required), `when` (per choice value, the keys it requires
and forbids), `vector` and `derived` (the rule `effective` fills a left-out key by; bench_fields.js's effectiveOf
reads the same rule from the payload).
"""

import tomllib
from dataclasses import dataclass
from pathlib import Path

from .. import i18n
from ..launcher.inputs import PRESETS
from ..motors import MOTORS
from ..years import newest_first
from .spec import _SECTIONS, MATERIALS, PLATE_ROLES, UNITS

CONTROLS = ("speed", "voltage", "free")
_FIXED = ("pieces", "materials", "treads", "motors", "controls", "units", "plate_roles")  # choices that do not depend on the idea


@dataclass(frozen=True)
class Field:
    section: str
    key: str
    unit: str | None
    help: str
    choices: str | None  # a kind for `choices()`, or None
    length: bool  # also readable as `<key>_in`
    default: object | None
    limit: str | None = None  # "positive" (more than 0) or "nonneg" (0 or more), as the loader checks it
    group: str | None = None  # its heading in the inspector (group_label gives the words)
    axis: str | None = None  # "x", "y" or "z": the axis a single number runs along
    axes: bool = False  # a vector whose components 0, 1, 2 are x, y, z
    measures: str | None = None  # "diameter", "width", "length", "radius" or "thickness": a length along the shape
    shown_when: dict | None = None  # {key: [values]} | {key: "set"} | {key: "unset"}, ANDed, on effective values
    unset: str | None = None  # what leaving this choice out means, after "(not set: ...)"
    seed: object | None = None  # what a mode switch writes when this key becomes required
    when: dict | None = None  # choice value (or "set") -> {"requires": [keys], "forbids": [keys]}
    vector: str | None = None  # "velocity": shown as a speed and direction, or x, y, z
    derived: tuple | None = None  # rules filling it when left out: ({"if_set": key, "value": v} | {"value": v}, ...)


def _load() -> dict[str, Field]:
    raw = tomllib.loads(Path(__file__).with_name("fields.toml").read_text(encoding="utf-8"))
    out = {}
    for section, (keys, lengths) in _SECTIONS.items():
        for key in keys:
            v = raw[section][key]
            out[f"{section}.{key}"] = Field(section=section, key=key, unit=v.get("unit"), help=v["help"],
                                            choices=v.get("choices"), length=key in lengths, default=v.get("default"),
                                            limit=v.get("limit"), group=v.get("group"), axis=v.get("axis"),
                                            axes=bool(v.get("axes", False)), measures=v.get("measures"),
                                            shown_when=v.get("shown_when"), unset=v.get("unset"), seed=v.get("seed"),
                                            when=v.get("when"), vector=v.get("vector"),
                                            derived=tuple(v["derived"]) if "derived" in v else None)
    return out


FIELDS = _load()

# A key's units kind (units.py) by the unit it gives, as the Bench tab's kindOf (static/bench_fields.js): a length is
# "length" (in or mm), a flight's target "field" (ft or m); angles, times, rps and the rest read as the file has them.
KINDS = {"m": "length", "m/s": "speed", "kg": "mass", "N": "force", "N/m": "spring"}
FIELD_KEYS = ("flight.target_distance", "flight.target_height", "flight.at")
IN = 0.0254


def key_kind(dotted: str) -> tuple[str, float, str] | None:
    """A swept key's ("wheel.top.diameter", or its inch form "wheel.top.diameter_in") units kind, SI per one of its
    values and the key without `_in`, for showing its values in the Units setting (a sweep's chart and table); None
    for one shown as the file has it."""
    parts = str(dotted).split(".")
    section, k = parts[0], parts[-1]
    inches = k.endswith("_in")
    base_k = k[:-3] if inches else k
    f = FIELDS.get(f"{section}.{base_k}")
    if f is None or f.choices or (inches and not f.length):
        return None
    kind = "field" if f.unit == "m" and f"{section}.{base_k}" in FIELD_KEYS else KINDS.get(f.unit or "")
    if kind is None:
        return None
    return kind, IN if inches else 1.0, ".".join([*parts[:-1], base_k])


def choices(kind: str, raw: dict) -> list[str]:
    """The valid words for a `choices` kind; "shafts" and "outlets" are read from the idea's raw dict."""
    if kind == "pieces":
        return newest_first([*PRESETS["ball"], *PRESETS.get("piece", {})])
    if kind == "materials":
        return list(MATERIALS)
    if kind == "treads":
        return list(PRESETS["wheels"])
    if kind == "motors":
        return list(MOTORS)
    if kind == "shafts":
        return list(raw.get("shaft", {}))
    if kind == "outlets":
        return [o["name"] for o in raw.get("outlet", []) if isinstance(o, dict) and "name" in o]
    if kind == "controls":
        return list(CONTROLS)
    if kind == "units":
        return list(UNITS)
    if kind == "plate_roles":
        return list(PLATE_ROLES)
    raise ValueError(f"unknown choices kind {kind!r}")


def _is_set(values: dict, key: str) -> bool:
    return values.get(key) is not None or values.get(key + "_in") is not None


def effective(section: str, values: dict) -> dict:
    """An entry's `values` (as the file has them) with each left-out key that has a `derived` rule filled as the
    loader reads it: shaft `control` from target_rps or voltage, else free; plate `role` part. bench_fields.js's
    effectiveOf follows the same rules from the payload."""
    out = dict(values)
    for f in FIELDS.values():
        if f.section != section or f.derived is None or values.get(f.key) is not None:
            continue
        for rule in f.derived:
            if "if_set" not in rule or _is_set(values, rule["if_set"]):
                out[f.key] = rule["value"]
                break
    return out


def group_label(group: str) -> str:
    """A group's heading in the current language."""
    return {
        "Motor": i18n.t("Motor"), "Control": i18n.t("Control"), "Inertia": i18n.t("Inertia"),
        "Coupling": i18n.t("Coupling"), "Shaft": i18n.t("Shaft"), "Placement": i18n.t("Placement"),
        "Size": i18n.t("Size"), "Surface": i18n.t("Surface"), "Role": i18n.t("Role"), "Arc": i18n.t("Arc"),
        "Spring": i18n.t("Spring"), "Source": i18n.t("Source"), "Feed": i18n.t("Feed"), "Motion": i18n.t("Motion"),
        "Spread": i18n.t("Spread"), "Kind": i18n.t("Kind"), "Size and mass": i18n.t("Size and mass"),
        "Squish and bounce": i18n.t("Squish and bounce"), "Air": i18n.t("Air"), "Flight": i18n.t("Flight"),
        "Run": i18n.t("Run"),
    }[group]


def fields_payload() -> dict:
    """What the page needs: every field's help and metadata, and the choice lists that do not depend on the idea."""
    return {"fields": {d: {"unit": f.unit, "help": f.help, "choices": f.choices, "length": f.length,
                           "default": f.default, "limit": f.limit, "group": f.group,
                           "group_label": group_label(f.group) if f.group else None, "axis": f.axis, "axes": f.axes,
                           "measures": f.measures, "shown_when": f.shown_when, "unset": f.unset, "seed": f.seed,
                           "when": f.when, "vector": f.vector,
                           "derived": list(f.derived) if f.derived is not None else None}
                       for d, f in FIELDS.items()},
            "choices": {k: choices(k, {}) for k in _FIXED}}
