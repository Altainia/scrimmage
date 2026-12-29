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
PIECE_KINDS = ("squishy", "rigid")  # as spec_piece._parse_piece_shape reads them
PIECE_SHAPES = ("sphere", "box", "cylinder", "disc", "ring", "mesh")
_FIXED = ("pieces", "materials", "treads", "motors", "controls", "units", "plate_roles", "piece_kinds", "piece_shapes",
          "piece_presets")  # choices that do not depend on the idea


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
    when: dict | None = None  # choice value (or "set", "unset") -> {"requires": [keys], "forbids": [keys], "only_if"}
    vector: str | None = None  # "velocity": shown as a speed and direction, or x, y, z; "direction": two angles or x, y, z
    derived: tuple | None = None  # rules filling it when left out: {"if_set": key, "value": v} | {"lookup": key,
    #                               "table": a LOOKUPS name} | {"value": v}, the first that gives a value
    form: dict | None = None  # {"switch": name, "value": form}: one of two ways to give the same thing (FORMS)
    virtual: dict | None = None  # {"label", "moves": [a, b], "help"}: the editor's box for the middle of two given keys


def _load() -> dict[str, Field]:
    raw = _RAW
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
                                            derived=tuple(v["derived"]) if "derived" in v else None,
                                            form=v.get("form"), virtual=v.get("virtual"))
    return out


_RAW = tomllib.loads(Path(__file__).with_name("fields.toml").read_text(encoding="utf-8"))
FIELDS = _load()
GROUPS: dict[str, list[str]] = _RAW["groups"]  # each section's groups, in the inspector's order
FORMS: dict[str, dict] = _RAW["forms"]  # section -> switch -> {default, order, forms: {name: {label, from}}}
# derived rules' { lookup = key, table }: a piece's kind and shape when left out are its preset's
LOOKUPS = {
    "preset_kinds": {**{b: "squishy" for b in PRESETS["ball"]}, **{p: "rigid" for p in PRESETS.get("piece", {})}},
    "preset_shapes": {**{b: "sphere" for b in PRESETS["ball"]},
                      **{p: v["shape"] for p, v in PRESETS.get("piece", {}).items()}},
}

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
    if kind == "piece_kinds":
        return list(PIECE_KINDS)
    if kind == "piece_shapes":
        return list(PIECE_SHAPES)
    if kind == "piece_presets":
        return newest_first(PRESETS.get("piece", {}))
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
            if "lookup" in rule:
                table = LOOKUPS[rule["table"]]
                if values.get(rule["lookup"]) in table:
                    out[f.key] = table[values[rule["lookup"]]]
                    break
            elif "if_set" not in rule or _is_set(values, rule["if_set"]):
                out[f.key] = rule["value"]
                break
    return out


def _holds(eff: dict, key: str, want) -> bool:
    if want == "set":
        return _is_set(eff, key)
    if want == "unset":
        return not _is_set(eff, key)
    if isinstance(want, dict):
        return eff.get(key) not in choices(want["not_in"], {})
    return eff.get(key) in want


def _form_keys(section: str, switch: str, form: str) -> list[str]:
    return [f.key for f in FIELDS.values() if f.section == section and f.form == {"switch": switch, "value": form}]


def applies(section: str, key: str, values: dict) -> bool:
    """Whether key `key` of an entry holding `values` (as the file has them) applies, so the inspector shows it: its
    shown_when holds on the effective values, and for a key of an either/or form, the other form isn't the only one
    given (with neither given, the switch's default form shows; with both, every key does and the entry's error
    says so). bench_fields.js's appliesOf follows the same rules from the payload."""
    f = FIELDS[f"{section}.{key}"]
    eff = effective(section, values)
    sw = f.shown_when
    if sw is not None and not any(all(_holds(eff, k, w) for k, w in alt.items())
                                  for alt in (sw if isinstance(sw, list) else [sw])):
        return False
    if f.form is not None:
        switch = FORMS[section][f.form["switch"]]
        given = [n for n in switch["order"] if any(_is_set(values, k) for k in _form_keys(section, f.form["switch"], n))]
        if len(given) == 1:
            return f.form["value"] == given[0]
        if not given and switch.get("default") is not None:
            return f.form["value"] == switch["default"]
    return True


def group_label(group: str) -> str:
    """A group's heading in the current language. The words are listed here, not read from fields.toml, because
    i18n's scan (i18n_tool.py) finds only literal t() calls; test_every_group_has_a_label keeps the two lists in step."""
    return {
        "Motor": i18n.t("Motor"), "Control": i18n.t("Control"), "Inertia": i18n.t("Inertia"),
        "Coupling": i18n.t("Coupling"), "Shaft": i18n.t("Shaft"), "Placement": i18n.t("Placement"),
        "Size": i18n.t("Size"), "Surface": i18n.t("Surface"), "Role": i18n.t("Role"), "Arc": i18n.t("Arc"),
        "Spring": i18n.t("Spring"), "Source": i18n.t("Source"), "Feed": i18n.t("Feed"), "Motion": i18n.t("Motion"),
        "Spread": i18n.t("Spread"), "Kind": i18n.t("Kind"), "Size and mass": i18n.t("Size and mass"),
        "Squish and bounce": i18n.t("Squish and bounce"), "Air": i18n.t("Air"), "Flight": i18n.t("Flight"),
        "Run": i18n.t("Run"),
    }[group]


def form_label(label: str) -> str:
    """An either/or switch's or form's words, or a virtual box's label, in the current language (literal t() calls,
    as group_label's)."""
    return {
        "Given by": i18n.t("Given by"), "its two ends": i18n.t("its two ends"),
        "center, axis and length": i18n.t("center, axis and length"), "one radius": i18n.t("one radius"),
        "a radius at each end": i18n.t("a radius at each end"), "a part folder": i18n.t("a part folder"),
        "a mesh file": i18n.t("a mesh file"), "middle (moves both ends)": i18n.t("middle (moves both ends)"),
    }[label]


def _forms_payload() -> dict:
    return {section: {name: {"label": form_label("Given by"), "default": sw.get("default"), "order": sw["order"],
                             "forms": {n: {"label": form_label(sw["forms"][n]["label"]),
                                           "keys": _form_keys(section, name, n), "from": sw["forms"][n].get("from", {})}
                                       for n in sw["order"]}}
                      for name, sw in switches.items()}
            for section, switches in FORMS.items()}


def fields_payload() -> dict:
    """What the page needs: every field's help and metadata, and the choice lists that do not depend on the idea."""
    return {"fields": {d: {"unit": f.unit, "help": f.help, "choices": f.choices, "length": f.length,
                           "default": f.default, "limit": f.limit, "group": f.group,
                           "group_label": group_label(f.group) if f.group else None, "axis": f.axis, "axes": f.axes,
                           "measures": f.measures, "shown_when": f.shown_when, "unset": f.unset, "seed": f.seed,
                           "when": f.when, "vector": f.vector,
                           "derived": list(f.derived) if f.derived is not None else None, "form": f.form,
                           "virtual": {**f.virtual, "label": form_label(f.virtual["label"])} if f.virtual else None}
                       for d, f in FIELDS.items()},
            "groups": {s: [{"id": g, "label": group_label(g)} for g in gs] for s, gs in GROUPS.items()},
            "forms": _forms_payload(), "lookups": LOOKUPS,
            "choices": {k: choices(k, {}) for k in _FIXED}}
