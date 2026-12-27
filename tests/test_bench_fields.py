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
    text = (DOCS / "bench.md").read_text(encoding="utf-8")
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
    assert set(p["choices"]) == {"pieces", "materials", "treads", "motors", "controls", "units", "plate_roles"}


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


def test_shown_when_names_real_keys_and_values():
    for dotted, f in FIELDS.items():
        for key, want in (f.shown_when or {}).items():
            other = FIELDS.get(f"{f.section}.{key}")
            assert other is not None, (dotted, key)
            if want in ("set", "unset"):
                continue
            assert isinstance(want, list) and want, (dotted, key)
            assert other.choices, (dotted, key)
            assert set(want) <= set(_choice_values(other)), (dotted, key, want)


def test_when_tables_name_real_keys_and_values():
    for dotted, f in FIELDS.items():
        for value, rule in (f.when or {}).items():
            vals = _choice_values(f)
            assert value == "set" or (vals is not None and value in vals), (dotted, value)
            assert set(rule) <= {"requires", "forbids"}, (dotted, value)
            for key in [*rule.get("requires", []), *rule.get("forbids", [])]:
                assert f"{f.section}.{key}" in FIELDS, (dotted, value, key)
            assert not set(rule.get("requires", [])) & set(rule.get("forbids", [])), (dotted, value)


def test_every_optional_choice_says_what_unset_means():
    for dotted, f in FIELDS.items():
        if f.choices and f.default is None:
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


def _switched(values: dict, f, value) -> dict:
    """`values` with choice `f` set to `value` (None: the pseudo-value "set" of a key naming a shaft), as the shape
    editor's mode switch writes it: the choice, its requires seeded (a shaft named by the first shaft), its forbids
    removed."""
    rule = f.when["set" if value is None else value]
    out = {k: v for k, v in values.items() if k not in rule.get("forbids", [])}
    if value is not None:
        out[f.key] = value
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
        for value in ("belt", "part", "floor", "belt"):
            start = _switched(start, FIELDS["plate.role"], value)
            problems = []
            spec.parse_bench({**base, "plate": [start]}, ex, problems)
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
        assert f.vector in (None, "velocity")


def test_payload_carries_metadata():
    p = fields_payload()["fields"]
    assert p["shaft.target_rps"]["group"] == "Control" and p["shaft.target_rps"]["group_label"] == "Control"
    assert p["shaft.target_rps"]["shown_when"] == {"control": ["speed"]}
    assert p["shaft.target_rps"]["seed"] == 40.0
    assert p["shaft.coupled_to"]["unset"] == "not coupled"
    assert p["shaft.control"]["when"]["voltage"]["forbids"][0] == "target_rps"
    assert p["shaft.control"]["derived"][0] == {"if_set": "target_rps", "value": "speed"}
    assert p["wheel.center"]["axes"] is True and p["wheel.center"]["axis"] is None
    assert p["wheel.diameter"]["measures"] == "diameter"
    assert p["inlet.velocity"]["vector"] == "velocity"
    assert p["bench.name"]["group"] is None
