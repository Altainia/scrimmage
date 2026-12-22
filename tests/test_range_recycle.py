"""Field sources and sinks (scrimmage/testrange/recycle.py): the [[source]] and [[sink]] tables, their checks, and the
config's [[range.source]] / [[range.sink]], added to the range file's."""
import tomllib
from pathlib import Path

import pytest

from scrimmage.checks import shown
from scrimmage.testrange.spec import RangeError, load_range, parse_range

ROOT = Path(__file__).resolve().parents[1]
HEAD = '''
[range]
name = "t"
ball = "2026-fuel"
'''
SOURCE = '[[source]]\nname = "s"\ncenter = [3.0, 4.0]\n'


def parse(tmp_path, text):
    return parse_range(tomllib.loads(text), tmp_path / "r.toml")


def with_center(bad, center):
    """The bad line, and a center unless it is the bad one."""
    return bad + "\n" + ("" if bad.startswith("center") else f"center = {center}\n")


def section(tmp_path, text):
    from scrimmage.assembler.templates import new_config
    from scrimmage.testrange.build import parse_range_section

    return parse_range_section(tomllib.loads(new_config("standin") + '\n[range]\nfile = "2026"\n' + text), tmp_path)


def test_a_floor_source_parses_with_its_defaults(tmp_path):
    rng = parse(tmp_path, HEAD + SOURCE)
    (s,) = rng.sources
    assert (s.name, s.center) == ("s", (3.0, 4.0))
    assert (s.at, s.size, s.keep, s.interval, s.kind) == ("floor", (1.0, 1.0), 6, 0.5, None)


def test_a_source_takes_its_settings(tmp_path):
    (s,) = parse(tmp_path, HEAD + SOURCE + 'size = [2.0, 0.5]\nkeep = 50\ninterval = 0.05\nkind = "2026-fuel"\n'
                 ).sources
    assert (s.size, s.keep, s.interval, s.kind) == ((2.0, 0.5), 50, 0.05, "2026-fuel")


def test_a_robot_source_parses(tmp_path):
    (s,) = parse(tmp_path, HEAD + '[[source]]\nname = "r"\nat = "robot"\nkeep = 3\n').sources
    assert (s.at, s.center, s.size, s.keep) == ("robot", None, None, 3)


def test_a_sink_parses(tmp_path):
    (k,) = parse(tmp_path, HEAD + '[[sink]]\nname = "k"\ncenter = [1.0, 1.0]\n').sinks
    assert (k.name, k.center, k.size, k.height) == ("k", (1.0, 1.0), (1.0, 1.0), 0.3)


@pytest.mark.parametrize("bad, words", [
    ('keep = 0', "keep"), ('keep = 51', "keep"), ('keep = 2.5', "keep"), ('interval = 0.01', "interval"),
    ('at = "air"', "at"), ('center = [99.0, 1.0]', "inside"), ('size = [0.0, 1.0]', "size"),
    ('colour = "red"', "unknown key"), ('kind = "nope"', "kind")])
def test_a_bad_source_is_refused(tmp_path, bad, words):
    with pytest.raises(RangeError, match=r"\[\[source\]\] #1") as e:
        parse(tmp_path, HEAD + '[[source]]\nname = "s"\n' + with_center(bad, "[3.0, 4.0]"))
    assert words in str(e.value)


def test_a_source_needs_a_center_on_the_floor(tmp_path):
    with pytest.raises(RangeError, match=r"\[\[source\]\] #1 's' is missing required key 'center'"):
        parse(tmp_path, HEAD + '[[source]]\nname = "s"\n')


def test_an_area_reaching_off_the_field_is_refused(tmp_path):
    with pytest.raises(RangeError, match=r"inside the field"):
        parse(tmp_path, HEAD + '[[source]]\nname = "s"\ncenter = [0.2, 4.0]\n')


@pytest.mark.parametrize("bad, words", [
    ('height = 0', "height"), ('size = [1.0]', "size"), ('center = [1.0, 99.0]', "inside"),
    ('keep = 3', "unknown key")])
def test_a_bad_sink_is_refused(tmp_path, bad, words):
    with pytest.raises(RangeError, match=r"\[\[sink\]\] #1") as e:
        parse(tmp_path, HEAD + '[[sink]]\nname = "k"\n' + with_center(bad, "[1.0, 1.0]"))
    assert words in str(e.value)


@pytest.mark.parametrize("key", ["center", "size"])
def test_a_robot_source_takes_no_area(tmp_path, key):
    with pytest.raises(RangeError, match=rf"\[\[source\]\] #1 'r'.*{key}"):
        parse(tmp_path, HEAD + f'[[source]]\nname = "r"\nat = "robot"\n{key} = [3.0, 4.0]\n')


def test_two_robot_sources_are_refused(tmp_path):
    text = HEAD + '[[source]]\nname = "a"\nat = "robot"\n[[source]]\nname = "b"\nat = "robot"\n'
    with pytest.raises(RangeError, match=r"\[\[source\]\] #2 'b'.*one.*'a'"):
        parse(tmp_path, text)


def test_source_names_are_unique(tmp_path):
    with pytest.raises(RangeError, match=r"\[\[source\]\] #2 's' shares its name"):
        parse(tmp_path, HEAD + SOURCE + SOURCE)
    with pytest.raises(RangeError, match=r"\[\[sink\]\] #2 'k' shares its name"):
        parse(tmp_path, HEAD + '[[sink]]\nname = "k"\ncenter = [1.0, 1.0]\n' * 2)
    rng = parse(tmp_path, HEAD + SOURCE + '[[sink]]\nname = "s"\ncenter = [1.0, 1.0]\n')   # a source and a sink may
    assert (rng.sources[0].name, rng.sinks[0].name) == ("s", "s")


def test_a_sink_over_a_source_warns(tmp_path):
    rng = parse(tmp_path, HEAD + SOURCE + '[[sink]]\nname = "k"\ncenter = [3.5, 4.0]\n')
    assert len(rng.sinks) == 1
    (w,) = [shown(w) for w in rng.warnings if "'k'" in shown(w)]
    assert "'s'" in w
    apart = parse(tmp_path, HEAD + SOURCE + '[[sink]]\nname = "k"\ncenter = [4.0, 4.0]\n')     # edges touching
    assert not [w for w in apart.warnings if "'k'" in shown(w)]


def test_a_configs_range_adds_zones_to_the_file(tmp_path):
    sec = section(tmp_path, '[[range.source]]\nname = "s"\ncenter = [3.0, 4.0]\n'
                            '[[range.sink]]\nname = "k"\ncenter = [10.0, 4.0]\nheight = 0.5\n')
    base = load_range("2026", ROOT)
    assert sec.range.name == base.name and len(sec.range.goals) == len(base.goals)
    assert [s.name for s in sec.range.sources] == ["s"] and sec.range.sources[0].keep == 6
    assert [(k.name, k.height) for k in sec.range.sinks] == [("k", 0.5)]


def test_a_configs_bad_zone_names_its_key(tmp_path):
    from scrimmage.parts.model import PartError

    with pytest.raises(PartError, match=r"\[\[range\.source\]\] #1 's' keep"):
        section(tmp_path, '[[range.source]]\nname = "s"\ncenter = [3.0, 4.0]\nkeep = 0\n')
    with pytest.raises(PartError, match=r"^\[range\]: source must be an array of tables"):
        section(tmp_path, 'source = 3\n')


def test_a_config_zone_named_as_the_files_is_refused(tmp_path):
    from scrimmage.parts.model import PartError
    from scrimmage.testrange.recycle import with_zones

    (tmp_path / "r.toml").write_text(HEAD + SOURCE, encoding="utf-8")
    rng = load_range("r.toml", tmp_path)
    with pytest.raises(RangeError, match=r"\[\[range\.source\]\] #1 's' shares its name"):
        with_zones(rng, [{"name": "s", "center": [5.0, 4.0]}], [])
    from scrimmage.testrange.build import parse_range_section

    cfg = {"range": {"file": "r.toml", "source": [{"name": "s", "center": [5.0, 4.0]}]}}
    with pytest.raises(PartError, match=r"\[\[range\.source\]\] #1 's' shares its name"):
        parse_range_section(cfg, tmp_path)
    with pytest.raises(PartError, match=r"\[\[range\.sink\]\] #2 'k' shares its name"):
        section(tmp_path, '[[range.sink]]\nname = "k"\ncenter = [3.0, 4.0]\n' * 2)


def test_a_config_robot_source_with_the_files_is_refused(tmp_path):
    from scrimmage.testrange.recycle import with_zones

    (tmp_path / "r.toml").write_text(HEAD + '[[source]]\nname = "a"\nat = "robot"\n', encoding="utf-8")
    rng = load_range("r.toml", tmp_path)
    with pytest.raises(RangeError, match=r"\[\[range\.source\]\] #1 'b'.*one.*'a'"):
        with_zones(rng, [{"name": "b", "at": "robot"}], [])


def test_a_config_sink_over_the_files_source_warns(tmp_path):
    from scrimmage.testrange.recycle import with_zones

    (tmp_path / "r.toml").write_text(HEAD + SOURCE, encoding="utf-8")
    rng = with_zones(load_range("r.toml", tmp_path), [], [{"name": "k", "center": [3.0, 4.5]}])
    assert len([w for w in rng.warnings if "'k'" in shown(w)]) == 1


def test_without_zones_the_range_is_as_before(tmp_path):
    rng = load_range("2026", ROOT)
    assert rng.sources == () and rng.sinks == ()
    sec = section(tmp_path, "")
    assert sec.range.sources == () and sec.range.sinks == ()
    assert sec.range.warnings == rng.warnings
