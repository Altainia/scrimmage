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
