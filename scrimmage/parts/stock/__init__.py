"""The stock part library: Python builders with typed, documented parameters.

A builder takes validated parameters and returns part.toml-shaped data; build_stock() validates both."""

from __future__ import annotations

import importlib
import json
import math
from dataclasses import dataclass
from typing import Any, Callable

from ...i18n import N_, t, translated
from ..assemble import TREAD_DAMPING, TREAD_STIFFNESS
from ..model import Part, PartError, part_from_dict

KINDS = ("float", "int", "str", "bool", "ratio", "pair", "vec3", "text", "gaps")
GAP_KEYS = ("side", "width", "offset", "depth")      # a gap's keys (kind "gaps"); depth is optional


@dataclass(frozen=True)
class Param:
    """One parameter of a stock part.

    kind: float | int | str | bool | ratio (a named choice or a number > 0) | pair ([min, max], min < max) | vec3 ([x, y, z], three finite numbers)
    | text (any string, empty allowed; the builder checks what it means)
    | gaps (a list of tables { side = <one of choices>, width = <m, > 0>, offset = <m, default 0>, depth = <m, > 0,
    optional> }: openings along a side, such as the chassis's bumper gaps and the frame notches behind them; `check`
    says whether they fit).
    min: inclusive lower bound. max: inclusive upper bound, or a callable(checked) -> float for a limit that
    depends on other parameters. The callable receives a dict of the parameters declared before this one, already
    checked and converted (not the later ones), so declare dependent parameters after the ones they depend on.
    """
    name: str
    unit: str
    default: Any
    doc: str
    kind: str = "float"
    min: float | None = None
    max: float | Callable[[dict], float] | None = None
    choices: tuple | None = None
    positive: bool = False
    doc_keys: tuple = ()        # (placeholder, what a student types) pairs that fill `doc`'s {placeholders}
    # check(value, params) -> a problem in words (t(), without the "{where}: " prefix) or None: a rule the kind's own
    # checks can't say, given the converted value and the parameters declared before this one (as a callable max)
    check: Callable[[Any, dict], str | None] | None = None

    def shown_doc(self, lang: str | None = None) -> str:
        """`doc` (N_() text) in `lang` (default: the Language setting), its typed keys and values filled in."""
        return translated(self.doc, lang=lang, **dict(self.doc_keys))

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError(f"{self.name}: unknown kind {self.kind!r}; kinds: {', '.join(KINDS)}")
        if self.kind in ("str", "ratio", "gaps") and not self.choices:
            raise ValueError(f"{self.name}: kind {self.kind!r} needs choices")
        if self.choices is not None:
            object.__setattr__(self, "choices", tuple(self.choices))


@dataclass(frozen=True)
class Stock:
    name: str
    doc: str
    params: tuple[Param, ...]
    build: Callable[[dict], dict]
    slots: tuple[str, ...]
    mounts: tuple[str, ...]
    note: str = ""
    doc_keys: tuple = ()        # (placeholder, what a student types) pairs for `doc`'s {placeholders}
    note_keys: tuple = ()       # the same for `note`

    def shown_doc(self, lang: str | None = None) -> str:
        """`doc` (N_() text) in `lang` (default: the Language setting), its typed keys and values filled in."""
        return translated(self.doc, lang=lang, **dict(self.doc_keys))

    def shown_note(self, lang: str | None = None) -> str:
        return translated(self.note, lang=lang, **dict(self.note_keys))


# A drivetrain's wheels: their geoms say tread = true, and the assembler reads these two (parts/assemble.py).
TREAD_PARAMS = (
    Param("tread_stiffness", "N/m", TREAD_STIFFNESS, N_("each wheel's tread stiffness (estimate: TPU or Colson-like "
          "tread on a 4 in wheel, about 1e5 to 3e5)"), positive=True),
    Param("tread_damping", "", TREAD_DAMPING, N_("the tread contact's damping ratio (1 is critical: no bounce)"),
          positive=True),
)

REGISTRY: dict[str, Stock] = {}


def register(stock: Stock) -> Stock:
    REGISTRY[stock.name] = stock
    return stock


def _finite(x) -> bool:
    """math.isfinite, but False for an int too large for a float (which isfinite would raise on)."""
    try:
        return math.isfinite(x)
    except OverflowError:
        return False


def _check(p: Param, v: Any, where: str, params: dict) -> Any:
    """Validate one value. `params` holds the already-checked parameters declared before p (used by callable max)."""
    # each sentence names the parameter and the value: {unit} is " (m)" or "", {value} the value as given
    say = {"where": where, "name": p.name, "unit": f" ({p.unit})" if p.unit else "", "value": repr(v)}

    def bad(message):
        return PartError(message, where=where, field=f"param:{p.name}")

    if p.kind in ("float", "int"):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or (p.kind == "int" and not isinstance(v, int)):
            if p.kind == "int":
                raise bad(t("{where}: {name} must be a whole number{unit}, not {value}", **say))
            raise bad(t("{where}: {name} must be a number{unit}, not {value}", **say))
        if not _finite(v):
            raise bad(t("{where}: {name} must be a finite number{unit}, not {value}", **say))
        if p.positive and not v > 0:
            raise bad(t("{where}: {name} must be greater than 0, got {got}", **say, got=v))
        if p.min is not None and v < p.min:
            raise bad(t("{where}: {name} must be at least {least}, got {got}", **say, least=p.min, got=v))
        hi = p.max(params) if callable(p.max) else p.max
        if hi is not None and v > hi:
            raise bad(t("{where}: {name} must be at most {most}, got {got}", **say, most=round(hi, 6), got=v))
        return float(v) if p.kind == "float" else v
    if p.kind == "bool":
        if not isinstance(v, bool):
            raise bad(t("{where}: {name} must be true or false, not {value}", **say))
        return v
    if p.kind == "str":
        if not isinstance(v, str) or v not in p.choices:
            raise bad(t("{where}: {name} must be one of {choices}, not {value}", **say,
                        choices=", ".join(map(str, p.choices))))
        return v
    if p.kind == "text":
        if not isinstance(v, str):
            raise bad(t("{where}: {name} must be text in quotes, not {value}", **say))
        return v
    if p.kind == "ratio":
        if isinstance(v, str) and v in p.choices:
            return v
        if not isinstance(v, bool) and isinstance(v, (int, float)) and _finite(v) and v > 0:
            return float(v)
        raise bad(t("{where}: {name} must be one of {choices} or a number greater than 0, not {value}", **say,
                    choices=", ".join(map(str, p.choices))))
    if p.kind == "pair":
        ok = (isinstance(v, (list, tuple)) and len(v) == 2
              and all(isinstance(x, (int, float)) and not isinstance(x, bool) and _finite(x) for x in v)
              and v[0] < v[1])
        if not ok:
            raise bad(t("{where}: {name} must be [min, max] with min < max{unit}, not {value}", **say))
        return (float(v[0]), float(v[1]))
    if p.kind == "vec3":
        ok = (isinstance(v, (list, tuple)) and len(v) == 3
              and all(isinstance(x, (int, float)) and not isinstance(x, bool) and _finite(x) for x in v))
        if not ok:
            raise bad(t("{where}: {name} must be [x, y, z], three numbers{unit}, not {value}", **say))
        return [float(x) for x in v]
    if p.kind == "gaps":
        gaps = _gaps(p, v, bad, say)
        problem = p.check(gaps, params) if p.check is not None else None
        if problem:
            raise bad(t("{where}: {problem}", where=where, problem=problem))
        return gaps
    raise AssertionError(p.kind)


def _number_or_none(x) -> bool:
    return not isinstance(x, bool) and isinstance(x, (int, float)) and _finite(x)


def _gaps(p: Param, v: Any, bad, say: dict) -> list[dict]:
    """A "gaps" value checked: a list of {side, width, offset} (offset 0 when not given), each wrong one named by its
    place, `<name>[i]`."""
    if not isinstance(v, (list, tuple)) or not all(isinstance(x, dict) for x in v):
        raise bad(t("{where}: {name} must be a list of gaps like {example}, not {value}", **say,
                    example=f'[{{ side = "{p.choices[0]}", width = 0.3 }}]'))
    out = []
    for i, gap in enumerate(v):
        at = {"where": say["where"], "gap": f"{p.name}[{i}]"}
        for k in gap:
            if k not in GAP_KEYS:
                raise bad(t("{where}: {gap}: unknown key {key}; allowed: {allowed}", **at, key=repr(k),
                            allowed=", ".join(GAP_KEYS)))
        side = gap.get("side")
        if side not in p.choices:
            raise bad(t("{where}: {gap}: side must be one of {choices}, not {value}", **at,
                        choices=", ".join(p.choices), value=repr(side)))
        if "width" not in gap:
            raise bad(t("{where}: {gap}: missing width", **at))
        width, offset = gap["width"], gap.get("offset", 0.0)
        if not _number_or_none(width) or not width > 0:
            raise bad(t("{where}: {gap}: width must be greater than 0 (m), not {value}", **at, value=repr(width)))
        if not _number_or_none(offset):
            raise bad(t("{where}: {gap}: offset must be a number (m), not {value}", **at, value=repr(offset)))
        g = {"side": side, "width": float(width), "offset": float(offset)}
        if "depth" in gap:
            depth = gap["depth"]
            if not _number_or_none(depth) or not depth > 0:
                raise bad(t("{where}: {gap}: depth must be greater than 0 (m), not {value}", **at, value=repr(depth)))
            g["depth"] = float(depth)
        out.append(g)
    return out


FAMILIES = ("chassis", "mechanisms", "swerve", "differential", "climber")


def _load_all() -> None:
    """Import every stock family module (importing registers its parts). Families added by later tasks may
    not exist yet."""
    for mod in FAMILIES:
        try:
            importlib.import_module(f"{__name__}.{mod}")
        except ModuleNotFoundError as e:
            if e.name != f"{__name__}.{mod}":
                raise


def stock_params(name: str, given: dict, where: str) -> dict:
    """The stock part's parameters, checked and converted, with the defaults filled in."""
    _load_all()
    stock = REGISTRY.get(name)
    if stock is None:
        raise PartError(t("{where}: unknown stock part {name}; stock parts: {parts}", where=where, name=repr(name),
                          parts=", ".join(sorted(REGISTRY))), where=where)
    names = [p.name for p in stock.params]
    for k in given:
        if k not in names:
            raise PartError(t("{where}: unknown parameter {key} for {name}; parameters: {parameters}", where=where,
                              key=repr(k), name=name, parameters=", ".join(names)), where=where, field=f"param:{k}")
    checked: dict = {}
    for p in stock.params:   # each parameter sees only the checked parameters declared before it
        checked[p.name] = _check(p, given.get(p.name, p.default), where, checked)
    return checked


def build_stock(name: str, given: dict, where: str) -> Part:
    checked = stock_params(name, given, where)
    return part_from_dict(REGISTRY[name].build(checked), f"{where} (stock {name})", None)


def _constraints(p: Param) -> str:
    parts = []
    if p.kind == "int":
        parts.append("a whole number")
    if p.kind == "ratio":
        parts.append(f"one of {', '.join(map(str, p.choices))} or a number greater than 0")
    elif p.kind == "str":
        parts.append(f"one of {', '.join(map(str, p.choices))}")
    if p.kind == "pair":
        parts.append("[min, max] with min < max")
    if p.kind == "vec3":
        parts.append("[x, y, z]")
    if p.kind == "gaps":
        parts.append(f"a list of {{ side = {' | '.join(map(str, p.choices))}, width, offset, depth }}")
    if p.positive:
        parts.append("greater than 0")
    if p.min is not None:
        parts.append(f"at least {p.min}")
    if callable(p.max):
        parts.append("limited by other parameters")
    elif p.max is not None:
        parts.append(f"at most {p.max}")
    return ", ".join(parts)


def _toml(v) -> str:
    """A default as a robot file writes it: true/false, a quoted string, a list in brackets, a number."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return json.dumps(v)          # a JSON string is a TOML basic string
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_toml(x) for x in v) + "]"
    return repr(v)


def describe(name: str | None) -> str:
    _load_all()
    if name is None:
        return "\n".join(f"{s.name:20} {s.shown_doc()}" for s in sorted(REGISTRY.values(), key=lambda s: s.name))
    s = REGISTRY.get(name)
    if s is None:
        raise PartError(t("unknown stock part {name}; stock parts: {parts}", name=repr(name),
                          parts=", ".join(sorted(REGISTRY))))
    lines = [f"{s.name}: {s.shown_doc()}", ""]
    if s.note:
        lines += [s.shown_note(), ""]
    lines.append("parameters:")
    for p in s.params:
        value = _toml(p.default)
        if p.unit:
            value += f" {p.unit}"
        constraints = _constraints(p)
        if constraints:
            value += f" ({constraints})"
        lines.append(f"  {p.name} = {value}: {p.shown_doc()}")
    lines += ["", f"slots: {', '.join(s.slots) or 'none'}", f"mounts: {', '.join(s.mounts) or 'none'}"]
    return "\n".join(lines)
