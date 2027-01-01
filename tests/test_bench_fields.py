"""The bench's field table: plain-word help, units and choices for every key."""

from pathlib import Path

from scrimmage.bench.fields import FIELDS, choices, fields_payload

DOCS = Path(__file__).resolve().parent.parent / "docs"


def test_every_parser_key_has_help():
    from scrimmage.bench.spec import _SECTIONS
    for section, (keys, _) in _SECTIONS.items():
        for k in keys:
            f = FIELDS[f"{section}.{k}"]
            assert f.help and len(f.help) <= 120


def test_lengths_match_parser():
    from scrimmage.bench.spec import _SECTIONS
    for section, (_, lengths) in _SECTIONS.items():
        assert {k for k in _SECTIONS[section][0] if FIELDS[f"{section}.{k}"].length} == set(lengths)


def test_no_field_the_parser_lacks():
    from scrimmage.bench.spec import _SECTIONS
    assert set(FIELDS) == {f"{s}.{k}" for s, (keys, _) in _SECTIONS.items() for k in keys}


def test_every_field_is_in_the_docs():
    text = (DOCS / "reference" / "bench.md").read_text(encoding="utf-8")
    for dotted, f in FIELDS.items():
        assert f"`{f.key}`" in text, dotted


def test_choices():
    assert "2026-fuel" in choices("pieces", {})
    assert "40A" in choices("treads", {})
    assert "KrakenX60" in choices("motors", {})
    assert choices("shafts", {"shaft": {"top": {}, "bottom": {}}}) == ["top", "bottom"]
    assert choices("outlets", {"outlet": [{"name": "shot"}, {"name": "drop"}]}) == ["shot", "drop"]
    assert choices("controls", {}) == ["speed", "voltage", "free"]
    assert choices("units", {}) == ["m", "mm", "in"]
    assert "polycarbonate" in choices("materials", {})
    assert FIELDS["wheel.tread"].choices == "treads" and FIELDS["wheel.shaft"].choices == "shafts"


def test_payload_leaves_out_raw_dependent_choices():
    p = fields_payload()
    assert p["fields"]["wheel.diameter"]["unit"] == "m" and p["fields"]["wheel.diameter"]["length"] is True
    assert set(p["choices"]) == {"pieces", "materials", "treads", "motors", "controls", "units", "plate_roles",
                                 "piece_kinds", "piece_shapes", "piece_presets"}


# Extra tables so every limited key the loader reads is read at least once (a belt plate, a sprung bar, a curve by
# its two ends, a flight with its target and ring, a [run]).
_EXTRA = """
[[plate]]
name = "belt"
center = [0.0, 0.0, -0.5]
size = [0.2, 0.1, 0.01]
role = "belt"
shaft = "top"
pulley_diameter = 0.05

[[bar]]
name = "sprung"
center = [0.0, 0.0, -0.8]
axis = [0.0, 1.0, 0.0]
length = 0.2
diameter = 0.02
spring = 100.0
travel = 0.01

[[curve]]
name = "ends"
center = [0.0, 0.0, -1.2]
radius_start = 0.2
radius_end = 0.3
start_deg = 0
end_deg = 90
width = 0.1

[flight]
outlet = "goal"
height = 0.5
target_distance = 3.0
target_height = 2.0
ring_diameter = 0.5

[run]
duration = 1.0
jam_distance = 0.01
"""


def _loader_limits() -> dict[str, str]:
    """Each key's limit as the loader checks it ("positive", "nonneg"), recorded while it reads the examples."""
    import tomllib
    from unittest import mock
    from scrimmage.bench import spec
    seen: dict[str, str | None] = {}
    num, vec = spec._Table.num, spec._Table.vec

    def note(t, key, positive=False, nonneg=False):
        lim = "positive" if positive else "nonneg" if nonneg else None
        dotted = f"{t.section}.{key}"
        assert seen.get(dotted, lim) == lim, dotted
        seen[dotted] = lim

    def num2(self, key, default=spec._REQ, *, positive=False, nonneg=False, length=False):
        note(self, key, positive, nonneg)
        return num(self, key, default, positive=positive, nonneg=nonneg, length=length)

    def vec2(self, key, n=3, default=spec._REQ, *, positive=False, length=False):
        note(self, key, positive)
        return vec(self, key, n, default, positive=positive, length=length)

    ex = DOCS.parent / "examples" / "bench"
    with mock.patch.object(spec._Table, "num", num2), mock.patch.object(spec._Table, "vec", vec2):
        for f in sorted(ex.glob("*.toml")):
            if not f.name.endswith(".fit.toml"):
                spec.load_bench(f)
        raw = tomllib.loads((ex / "bounce_bar.toml").read_text(encoding="utf-8"))
        extra = tomllib.loads(_EXTRA)
        for k in ("plate", "bar", "curve"):
            raw[k] = raw.get(k, []) + extra[k]
        raw["flight"], raw["run"] = extra["flight"], extra["run"]
        raw["flight"]["outlet"] = raw["outlet"][0]["name"]
        spec.parse_bench(raw, ex)
        raw["piece"] = {"kind": "squishy", "shape": "sphere", "size": [0.15], "mass": 0.2, "stiffness_n": 20.0,
                        "stiffness_exponent": 1.5, "restitution": 0.5, "inertia_factor": 0.4, "inertia": [1e-4] * 3}
        spec.parse_bench(raw, ex)
    return {k: v for k, v in seen.items() if v}


def test_limits_match_the_loader():
    """fields.toml's `limit` (what the shape editor's - button keeps to) is what the loader refuses outside of."""
    from scrimmage.bench.spec import _SECTIONS
    loader = _loader_limits()
    marked = {d: f.limit for d, f in FIELDS.items() if f.limit}
    # a limit the loader has on a key fields.toml lists (keys outside _SECTIONS, as `flex`'s own, aren't fields)
    assert {d: v for d, v in loader.items() if d in FIELDS} == marked
    assert all(f.limit in (None, "positive", "nonneg") for f in FIELDS.values())
    assert set(marked) <= {f"{s}.{k}" for s, (keys, _) in _SECTIONS.items() for k in keys}
    assert fields_payload()["fields"]["plate.size"]["limit"] == "positive"


def test_the_page_shows_the_same_keys_as_field_lengths():
    """bench_fields.js's FIELD_KEYS (shown in ft or m, a 0.5 ft or 0.1 m step) are fields.py's (flight.at was
    missing: shown in mm with a 10 mm step)."""
    import json
    import re
    from scrimmage.bench.fields import FIELD_KEYS
    js = (DOCS.parent / "scrimmage" / "assembler" / "static" / "bench_fields.js").read_text(encoding="utf-8")
    m = re.search(r"const FIELD_KEYS = (\[[^\]]*\]);", js)
    assert m and set(json.loads(m.group(1))) == set(FIELD_KEYS)


# -- the shape editor's metadata: groups, axes, when a field applies, unset wording, seeds -------------------------

def test_every_key_has_a_group():
    for dotted, f in FIELDS.items():
        if f.section != "bench":
            assert f.group, dotted


def test_every_group_has_a_label():
    from scrimmage.bench.fields import group_label
    for f in FIELDS.values():
        if f.group:
            assert group_label(f.group), f.group


def _choice_values(f) -> list[str] | None:
    """A choice key's words, or None for one whose words come from the idea (shafts, outlets)."""
    if f.choices in ("shafts", "outlets"):
        return None
    return choices(f.choices, {})


def _alternatives(f) -> list[dict]:
    """A key's shown_when as a list of AND tables (a list in fields.toml is any one of them)."""
    sw = f.shown_when
    return [] if sw is None else sw if isinstance(sw, list) else [sw]


def test_shown_when_names_real_keys_and_values():
    for dotted, f in FIELDS.items():
        for alt in _alternatives(f):
            assert alt, dotted
            for key, want in alt.items():
                other = FIELDS.get(f"{f.section}.{key}")
                assert other is not None, (dotted, key)
                if want in ("set", "unset"):
                    continue
                if isinstance(want, dict):   # { not_in = "<choices kind>" }
                    assert set(want) == {"not_in"} and choices(want["not_in"], {}), (dotted, key)
                    continue
                assert isinstance(want, list) and want, (dotted, key)
                if isinstance(other.default, bool):   # a flag: true or false
                    assert all(isinstance(w, bool) for w in want), (dotted, key)
                    continue
                assert other.choices, (dotted, key)
                assert set(want) <= set(_choice_values(other)), (dotted, key, want)


def test_when_tables_name_real_keys_and_values():
    for dotted, f in FIELDS.items():
        for value, rule in (f.when or {}).items():
            vals = _choice_values(f)
            assert value in ("set", "unset") or (vals is not None and value in vals), (dotted, value)
            assert set(rule) <= {"requires", "forbids", "only_if"}, (dotted, value)
            for key, want in (rule.get("only_if") or {}).items():   # read on the values as given: set or unset
                assert f"{f.section}.{key}" in FIELDS and want in ("set", "unset"), (dotted, value, key)
            for key in [*rule.get("requires", []), *rule.get("forbids", [])]:
                assert f"{f.section}.{key}" in FIELDS, (dotted, value, key)
            assert not set(rule.get("requires", [])) & set(rule.get("forbids", [])), (dotted, value)


def test_every_optional_choice_says_what_unset_means():
    for dotted, f in FIELDS.items():
        if f.choices and f.default is None and not f.derived:   # a derived one says what it works out to
            assert f.unset, dotted


def test_shaft_modes():
    from scrimmage.bench.fields import effective
    assert effective("shaft", {"target_rps": 40})["control"] == "speed"
    assert effective("shaft", {"voltage": 6})["control"] == "voltage"
    assert effective("shaft", {})["control"] == "free"
    assert effective("shaft", {"control": "free", "target_rps": 40})["control"] == "free"   # given wins
    assert effective("shaft", {"target_rps": 40, "voltage": 6})["control"] == "speed"
    assert effective("plate", {})["role"] == "part" and effective("plate", {"role": "belt"})["role"] == "belt"
    assert effective("shaft", {"target_rps": 40})["target_rps"] == 40   # the values themselves are kept
    when = FIELDS["shaft.control"].when
    limits = ["target_rps", "kP", "kS", "kV", "stator_limit", "supply_limit"]
    assert set(when["voltage"]["requires"]) == {"motor", "voltage"}
    assert when["voltage"]["forbids"] == limits
    assert set(when["speed"]["requires"]) == {"motor", "target_rps", "kP"}
    assert when["speed"]["forbids"] == ["voltage"]
    assert set(when["free"]["forbids"]) == {*limits, "voltage"} and not when["free"].get("requires")


def test_plate_roles_and_coupling():
    role = FIELDS["plate.role"].when
    assert set(role["belt"]["requires"]) == {"shaft", "pulley_diameter"}
    for r in ("part", "floor"):
        assert set(role[r]["forbids"]) == {"shaft", "pulley_diameter"} and not role[r].get("requires")
    assert FIELDS["plate.shaft"].shown_when == {"role": ["belt"]}
    assert FIELDS["plate.pulley_diameter"].shown_when == {"role": ["belt"]}
    coupled = FIELDS["shaft.coupled_to"].when
    assert set(coupled) == {"set"}
    assert coupled["set"]["requires"] == ["ratio"]
    assert set(coupled["set"]["forbids"]) == {"motor", "count", "gearing", "control", "target_rps", "voltage", "kP",
                                             "kS", "kV", "stator_limit", "supply_limit"}
    assert FIELDS["shaft.coupled_to"].unset == "not coupled"
    assert FIELDS["shaft.ratio"].shown_when == {"coupled_to": "set"}
    for k in ("motor", "control"):
        assert FIELDS[f"shaft.{k}"].shown_when == {"coupled_to": "unset"}
    for k in ("count", "gearing"):
        assert FIELDS[f"shaft.{k}"].shown_when["coupled_to"] == "unset"


def _switched(values: dict, f, value, *, unset: bool = False) -> dict:
    """`values` with choice `f` set to `value` (None: the pseudo-value "set" of a key naming a shaft; `unset`: the
    choice left out), as the shape editor's mode switch (bench_modes.js) writes it: the choice, its forbids removed
    where its only_if holds on the values before, its requires seeded (a shaft named by the first shaft) where it holds
    on the values then."""
    rule = f.when["unset" if unset else value if value in f.when else "set"]
    only = rule.get("only_if") or {}
    holds = lambda vals: all((k in vals) == (w == "set") for k, w in only.items())   # noqa: E731
    forbids = rule.get("forbids", []) if holds(values) else []
    out = {k: v for k, v in values.items() if k not in forbids}
    out.pop(f.key, None)
    if value is not None and not unset:
        out[f.key] = value
    if holds(out):
        for k in rule.get("requires", []):
            if k not in out:
                seed = FIELDS[f"{f.section}.{k}"]
                out[k] = "a" if seed.choices == "shafts" else seed.seed
    return out


def test_seeds_are_valid():
    from scrimmage.bench import spec
    for f in FIELDS.values():
        for rule in (f.when or {}).values():
            for k in rule.get("requires", []):
                need = FIELDS[f"{f.section}.{k}"]
                if need.choices not in ("shafts", "outlets"):
                    assert need.seed is not None, f"{f.section}.{k}"
    assert FIELDS["shaft.voltage"].seed == 6.0 and FIELDS["shaft.target_rps"].seed == 40.0
    assert FIELDS["shaft.kP"].seed == 0.5 and FIELDS["plate.pulley_diameter"].seed == 0.0508
    assert FIELDS["shaft.ratio"].seed == 1.0
    ex = DOCS.parent / "examples" / "bench"
    import tomllib
    base = tomllib.loads((ex / "pinch_car.toml").read_text(encoding="utf-8"))
    base["shaft"]["a"] = base["shaft"]["bottom"]
    control = FIELDS["shaft.control"]
    starts = [{"wheel_inertia": 0.001}, dict(base["shaft"]["top"]), {"motor": "KrakenX60", "voltage": 3.0,
                                                                    "wheel_inertia": 0.001}]
    for start in starts:
        for value in ("speed", "voltage", "free"):
            raw = {**base, "shaft": {**base["shaft"], "top": _switched(start, control, value)}}
            problems = []
            spec.parse_bench(raw, ex, problems)
            assert not problems, (start, value, problems)
        raw = {**base, "shaft": {**base["shaft"], "top": _switched(start, FIELDS["shaft.coupled_to"], None)
                                 | {"coupled_to": "a"}}}
        problems = []
        spec.parse_bench(raw, ex, problems)
        assert not problems, (start, "coupled", problems)
    plate = dict(base["plate"][0])
    for start in (plate, {**plate, "surface_speed": 1.0}):
        cur = start   # each switch starts from the last one's result, so leftovers would show
        for value in ("belt", "part", "floor", "belt"):
            cur = _switched(cur, FIELDS["plate.role"], value)
            problems = []
            spec.parse_bench({**base, "plate": [cur]}, ex, problems)
            assert not problems, (value, problems)


def test_effective_follows_the_loader():
    """The control `effective` gives a valid shaft is the one the loader reads it as."""
    from scrimmage.bench.fields import effective
    from scrimmage.bench.spec_shapes import _parse_shaft
    for raw in ({"wheel_inertia": 0.001}, {"motor": "KrakenX60", "target_rps": 40, "kP": 0.5, "wheel_inertia": 0.001},
                {"motor": "KrakenX60", "voltage": 6, "wheel_inertia": 0.001},
                {"motor": "KrakenX60", "control": "free", "wheel_inertia": 0.001}):
        assert effective("shaft", raw)["control"] == _parse_shaft("s", raw).control, raw


def test_axes_marked():
    for d in ("wheel.center", "plate.size", "plate.rot_deg", "plate.center", "inlet.velocity", "wheel.axis"):
        assert FIELDS[d].axes, d
    assert FIELDS["wheel.diameter"].measures == "diameter"
    assert FIELDS["wheel.width"].measures == "width"
    assert FIELDS["curve.radius"].measures == "radius"
    assert FIELDS["inlet.velocity"].vector == "velocity"
    for f in FIELDS.values():
        assert f.axis in (None, "x", "y", "z") and not (f.axis and f.axes)
        assert f.measures in (None, "diameter", "width", "length", "radius", "thickness")
        assert f.vector in (None, "velocity", "direction")


def test_every_unitless_direction_offers_angles():
    """A direction with no unit (an axis, spring_axis, zero_dir: a point, a size, an angle or a velocity has one) is
    marked `vector = "direction"`, so the editor offers it as two angles; nothing else is."""
    dirs = {d for d, f in FIELDS.items() if f.axes and not f.unit}
    assert dirs == {"wheel.axis", "bar.axis", "bar.spring_axis", "curve.axis", "curve.zero_dir"}
    assert {d for d, f in FIELDS.items() if f.vector == "direction"} == dirs
    assert fields_payload()["fields"]["bar.spring_axis"]["vector"] == "direction"


def test_payload_carries_metadata():
    p = fields_payload()["fields"]
    assert p["shaft.target_rps"]["group"] == "Control" and p["shaft.target_rps"]["group_label"] == "Control"
    assert p["shaft.target_rps"]["shown_when"] == {"control": ["speed"], "coupled_to": "unset"}   # M1
    assert p["shaft.target_rps"]["seed"] == 40.0
    assert p["shaft.coupled_to"]["unset"] == "not coupled"
    assert p["shaft.control"]["when"]["voltage"]["forbids"][0] == "target_rps"
    assert p["shaft.control"]["derived"][0] == {"if_set": "target_rps", "value": "speed"}
    assert p["wheel.center"]["axes"] is True and p["wheel.center"]["axis"] is None
    assert p["wheel.diameter"]["measures"] == "diameter"
    assert p["inlet.velocity"]["vector"] == "velocity"
    assert p["bench.name"]["group"] is None


# -- fix round 1: group order, either/or forms, piece rules by kind and shape ----------------------------------------

def test_groups_follow_the_brief():
    from scrimmage.bench.fields import GROUPS
    p = fields_payload()
    assert [g["id"] for g in p["groups"]["shaft"]] == ["Motor", "Control", "Inertia", "Coupling"]
    assert [g["id"] for g in p["groups"]["plate"]] == ["Placement", "Size", "Surface", "Role"]
    assert [g["id"] for g in p["groups"]["piece"]] == ["Kind", "Size and mass", "Squish and bounce", "Air"]
    assert [g["id"] for g in p["groups"]["curve"]] == ["Placement", "Arc", "Size", "Surface"]
    assert p["groups"]["shaft"][0]["label"] == "Motor"
    for section in {f.section for f in FIELDS.values()} - {"bench"}:
        used = {f.group for f in FIELDS.values() if f.section == section}
        assert sorted(used) == sorted(GROUPS[section]), section   # every group listed once, none unused


def test_forms_hide_the_other_form_only_when_one_is_set():
    from scrimmage.bench.fields import FORMS, applies
    ends, center = ["a", "b"], ["center", "axis", "length"]
    shown = lambda section, v: {k for k in FIELDS if k.startswith(section + ".") and applies(section, k.split(".")[1], v)}
    s = shown("bar", {"a": [0, 0, 0], "b": [0, 1, 0]})
    assert {f"bar.{k}" for k in ends} <= s and not {f"bar.{k}" for k in center} & s
    s = shown("bar", {"center": [0, 0, 0], "axis": [0, 1, 0], "length": 0.2})
    assert {f"bar.{k}" for k in center} <= s and not {f"bar.{k}" for k in ends} & s
    s = shown("bar", {"a": [0, 0, 0], "center": [0, 0, 0]})           # both: every key shows; the error is the entry's
    assert {f"bar.{k}" for k in ends + center} <= s
    s = shown("bar", {})                                              # neither: the loader's default form (center)
    assert {f"bar.{k}" for k in center} <= s and not {f"bar.{k}" for k in ends} & s
    s = shown("curve", {})                                            # a curve with no radius reads start and end
    assert {"curve.radius_start", "curve.radius_end"} <= s and "curve.radius" not in s
    s = shown("curve", {"radius": 0.3})
    assert "curve.radius" in s and not {"curve.radius_start", "curve.radius_end"} & s
    s = shown("curve", {"radius": 0.3, "radius_end": 0.4})
    assert {"curve.radius", "curve.radius_start", "curve.radius_end"} <= s
    assert {"cad.part", "cad.mesh"} <= shown("cad", {})               # no default: both
    assert "cad.part" not in shown("cad", {"mesh": "x.stl"}) and "cad.mesh" not in shown("cad", {"part": "p"})
    assert {"cad.part", "cad.mesh"} <= shown("cad", {"part": "p", "mesh": "x.stl"})
    # every form key says its form, and no form key also has a cross shown_when
    for f in FIELDS.values():
        if f.form:
            sw = FORMS[f.section][f.form["switch"]]
            assert f.form["value"] in sw["forms"], f.key
    p = fields_payload()["forms"]
    assert p["bar"]["placement"]["forms"]["ends"]["keys"] == ends
    assert p["bar"]["placement"]["forms"]["center"]["keys"] == center
    assert p["bar"]["placement"]["default"] == "center" and p["bar"]["placement"]["label"] == "Given by"
    assert p["bar"]["placement"]["forms"]["center"]["from"] == {"ends": "exact"}
    assert p["bar"]["placement"]["forms"]["ends"]["from"] == {"center": "exact"}
    radius = p["curve"]["radius"]["forms"]
    assert radius["one"]["keys"] == ["radius"] and radius["ends"]["keys"] == ["radius_start", "radius_end"]
    assert radius["ends"]["from"] == {"one": "exact"} and radius["one"]["from"] == {"ends": "when_equal"}
    assert p["curve"]["radius"]["default"] == "ends"
    assert p["cad"]["source"]["default"] is None and p["cad"]["source"]["forms"]["part"]["from"] == {}


def test_piece_kind_and_shape():
    from scrimmage.bench.fields import effective
    assert effective("piece", {"preset": "2026-fuel"})["kind"] == "squishy"
    assert effective("piece", {"preset": "2026-fuel"})["shape"] == "sphere"
    assert effective("piece", {"preset": "2024-note"})["kind"] == "rigid"
    assert effective("piece", {"preset": "2024-note"})["shape"] == "ring"
    assert effective("piece", {"preset": "2026-fuel", "kind": "rigid"})["kind"] == "rigid"
    assert effective("piece", {})["kind"] == "rigid" and "shape" not in effective("piece", {})
    assert choices("piece_kinds", {}) == ["squishy", "rigid"]
    assert choices("piece_shapes", {}) == ["sphere", "box", "cylinder", "disc", "ring", "mesh"]
    assert "2024-note" in choices("piece_presets", {}) and "2026-fuel" not in choices("piece_presets", {})


def _shown(section, values):
    from scrimmage.bench.fields import applies
    return {k.split(".")[1] for k in FIELDS if k.startswith(section + ".") and applies(section, k.split(".")[1], values)}


def test_piece_keys_apply_by_kind_and_shape():
    ball = {"stiffness_n", "stiffness_exponent", "inertia_factor", "restitution"}
    rigid = {"stiffness", "drag_coefficient", "spin_damping"}
    s = _shown("piece", {"preset": "2026-fuel"})
    assert ball <= s and not rigid & s and not {"flex", "mesh", "units"} & s and {"size", "mass", "inertia"} <= s
    s = _shown("piece", {"kind": "rigid", "shape": "box"})
    assert rigid <= s and not ball & s and not {"flex", "mesh", "units"} & s
    s = _shown("piece", {"kind": "rigid", "shape": "ring"})
    assert "flex" in s and "restitution" not in s and "inertia" not in s
    assert "restitution" in _shown("piece", {"kind": "rigid", "shape": "ring", "flex": True})
    s = _shown("piece", {"preset": "2024-note"})       # a piece preset: only its own few keys
    assert {"flex", "stiffness"} <= s and not {"size", "mass", "inertia", "mesh", "units"} & s
    assert "restitution" in _shown("piece", {"preset": "2024-note", "flex": True})
    s = _shown("piece", {"kind": "rigid", "shape": "mesh"})
    assert {"mesh", "units", "inertia"} <= s and "size" not in s


_PIECES = [
    {"preset": "2026-fuel"}, {"preset": "2026-fuel", "mass": 0.2, "stiffness_n": 20.0, "restitution": 0.5},
    {"kind": "squishy", "shape": "sphere", "size": [0.15], "mass": 0.2, "stiffness_n": 20.0, "stiffness_exponent": 1.5,
     "restitution": 0.5, "inertia_factor": 0.4, "inertia": [1e-4] * 3},
    {"kind": "rigid", "shape": "box", "size": [0.1, 0.06, 0.04], "mass": 0.2, "stiffness": 3000.0,
     "drag_coefficient": 1.0, "spin_damping": 0.001, "inertia": [1e-4] * 3},
    {"shape": "cylinder", "size": [0.1, 0.05], "mass": 0.2}, {"shape": "disc", "size": [0.2, 0.02], "mass": 0.1},
    {"shape": "ring", "size": [0.3, 0.2, 0.05], "mass": 0.2},
    {"preset": "2024-note", "stiffness": 2000.0, "drag_coefficient": 1.0, "spin_damping": 0.0},
    {"preset": "2024-note", "flex": True, "restitution": 0.3},
]


def test_a_valid_files_keys_all_apply():
    """Every key a file the loader accepts gives is shown: the examples (every entry) and a range of pieces."""
    import tomllib
    from scrimmage.bench import spec
    ex = DOCS.parent / "examples" / "bench"
    for path in sorted(ex.glob("*.toml")):
        if path.name.endswith(".fit.toml"):
            continue
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
        for section, value in raw.items():
            if section not in spec._SECTIONS or section == "bench":
                continue
            entries = value.values() if section == "shaft" else value if isinstance(value, list) else [value]
            for e in entries:
                given = {k.removesuffix("_in") for k in e}
                assert given <= _shown(section, e), (path.name, section, given - _shown(section, e))
    base = tomllib.loads((ex / "pinch_car.toml").read_text(encoding="utf-8"))
    for piece in _PIECES:
        problems = []
        spec.parse_bench({**base, "piece": piece}, ex, problems)
        assert not [p for p in problems if p.level == "error"], (piece, problems)
        assert set(piece) <= _shown("piece", piece), (piece, set(piece) - _shown("piece", piece))


def test_a_hidden_piece_key_is_refused():
    """A piece key that doesn't apply is refused by the loader when given (each case: a key hidden for that piece)."""
    import tomllib
    from scrimmage.bench import spec
    ex = DOCS.parent / "examples" / "bench"
    base = tomllib.loads((ex / "pinch_car.toml").read_text(encoding="utf-8"))
    extra = {"stiffness_n": 20.0, "stiffness_exponent": 1.5, "inertia_factor": 0.4, "restitution": 0.5,
             "stiffness": 3000.0, "drag_coefficient": 1.0, "spin_damping": 0.001, "flex": True, "mesh": "x.stl",
             "units": "mm", "size": [0.1, 0.1, 0.1], "mass": 0.2, "inertia": [1e-4] * 3}
    for piece in _PIECES:
        for key in set(extra) - _shown("piece", piece) - set(piece):
            problems = []
            try:
                spec.parse_bench({**base, "piece": {**piece, key: extra[key]}}, ex, problems)
            except spec.BenchError:   # refused outright
                continue
            assert [p for p in problems if p.level == "error"], (piece, key)


def test_a_virtual_middle_moves_two_keys_of_its_section():
    """`virtual` (the editor's box for the middle of two given keys) names two keys of its own section, and its label
    has words in the payload."""
    from scrimmage.bench.fields import FIELDS, fields_payload
    virtual = {d: f.virtual for d, f in FIELDS.items() if f.virtual}
    assert virtual == {"bar.center": {"label": "middle (moves both ends)", "moves": ["a", "b"],
                                      "help": "halfway between the bar's two ends, [x, y, z]; moving it moves both"}}
    for d, v in virtual.items():
        section = d.split(".")[0]
        assert all(f"{section}.{m}" in FIELDS for m in v["moves"]) and len(v["moves"]) == 2
    assert fields_payload()["fields"]["bar.center"]["virtual"]["label"] == "middle (moves both ends)"


def _shaft_problems(top: dict) -> list:
    import tomllib
    from scrimmage.bench import spec
    ex = DOCS.parent / "examples" / "bench"
    base = tomllib.loads((ex / "pinch_car.toml").read_text(encoding="utf-8"))
    problems = []
    spec.parse_bench({**base, "shaft": {**base["shaft"], "top": top}}, ex, problems)
    return [p for p in problems if p.level == "error"]


def test_a_shafts_motor_and_control_errors_name_a_shown_key():
    """A shaft the loader refuses for its motor or control says which key, one the inspector shows: a motor with no
    way to drive it under control, a speed or voltage with no motor under motor, a speed with no kP under kP."""
    from scrimmage.bench.fields import applies
    cases = [({"motor": "KrakenX60", "wheel_inertia": 0.001}, "control"),
             ({"target_rps": 40, "kP": 0.5, "wheel_inertia": 0.001}, "motor"),
             ({"voltage": 6, "wheel_inertia": 0.001}, "motor"),
             ({"motor": "KrakenX60", "target_rps": 40, "wheel_inertia": 0.001}, "kP")]
    for top, key in cases:
        got = _shaft_problems(top)
        assert [p.key for p in got] == [f"shaft.top.{key}"], (top, [(p.key, p.message) for p in got])
        assert applies("shaft", key, top), (top, key)


def test_a_coupled_shafts_leftover_speed_hides_the_control_keys():
    """A coupled shaft that also has a target_rps (refused) shows none of the control group: the error is the
    coupled_to field's (the first shown key of their shown_when)."""
    v = {"coupled_to": "bottom", "ratio": 1.0, "target_rps": 40, "wheel_inertia": 0.001}
    shown = _shown("shaft", v)
    assert not {"control", "target_rps", "kP", "kS", "kV", "voltage", "stator_limit", "supply_limit"} & shown, shown
    assert "coupled_to" in shown
    assert [p.key for p in _shaft_problems(v)] == ["shaft.top.target_rps"]


def test_a_cad_part_given_both_ways_shows_every_key_of_both():
    """R1: a [[cad]] with both a part and a mesh shows its slots and tread (a part's) and units (a mesh's)."""
    s = _shown("cad", {"part": "p", "mesh": "x.stl"})
    assert {"part", "mesh", "slots", "tread", "units"} <= s, s
    assert {"slots", "tread"} <= _shown("cad", {"part": "p"}) and not {"slots", "tread"} & _shown("cad", {"mesh": "x.stl"})
    assert "units" in _shown("cad", {"mesh": "x.stl"}) and "units" not in _shown("cad", {"part": "p"})


def test_a_piece_with_no_preset_and_no_shape_shows_its_size_and_inertia():
    """A piece with neither a preset nor a shape (refused: it needs one) still shows size and inertia, so the student
    can fill them in once a shape is picked."""
    s = _shown("piece", {})
    assert {"size", "mass", "inertia", "shape"} <= s, s
    s = _shown("piece", {"kind": "squishy"})
    assert {"size", "inertia"} <= s, s
    assert not {"size", "inertia"} & _shown("piece", {"preset": "2024-note"})


def test_a_motor_or_no_control_never_leaves_a_refused_shaft():
    """Choosing a motor on a free shaft seeds a speed to hold (target_rps and kP) in the same edit; choosing a motor
    on a driven shaft changes only the motor. Leaving control out (its "(not set)") makes a free roller, taking the
    motor and every control key; so does leaving the motor out. The loader takes each result."""
    motor, control = FIELDS["shaft.motor"], FIELDS["shaft.control"]
    free = {"wheel_inertia": 0.001}
    got = _switched(free, motor, "KrakenX60")
    assert got == {**free, "motor": "KrakenX60", "target_rps": 40.0, "kP": 0.5}, got
    assert not _shaft_problems(got)
    volts = {"motor": "KrakenX60", "voltage": 6.0, "wheel_inertia": 0.001}
    assert _switched(volts, motor, "NEO") == {**volts, "motor": "NEO"}
    told_free = {"motor": "KrakenX60", "control": "free", "wheel_inertia": 0.001}
    assert _switched(told_free, motor, "NEO") == {**told_free, "motor": "NEO"}
    driven = {"motor": "KrakenX60", "count": 2, "control": "speed", "target_rps": 40, "kP": 0.5, "kS": 0.1,
              "wheel_inertia": 0.001}
    got = _switched(driven, motor, None, unset=True)
    assert got == free and not _shaft_problems(got), got
    # control left out with its keys still there: only control goes (worked out from them, as its label says)
    got = _switched(driven, control, None, unset=True)
    assert got == {k: v for k, v in driven.items() if k != "control"} and not _shaft_problems(got), got
    volts = {"motor": "KrakenX60", "control": "voltage", "voltage": 6.0, "wheel_inertia": 0.001}
    assert _switched(volts, control, None, unset=True) == {k: v for k, v in volts.items() if k != "control"}
    # with none of them, a motor alone would be refused: it becomes a free roller
    got = _switched(told_free, control, None, unset=True)
    assert got == free and not _shaft_problems(got), got
