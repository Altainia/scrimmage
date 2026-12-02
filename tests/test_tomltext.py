"""tomltext.loads(): a Windows path in double quotes gets a hint, whether TOML rejects it or mangles it."""

from __future__ import annotations

import tomllib

import pytest

from scrimmage import tomltext
from scrimmage.assembler.doc import ConfigDoc
from scrimmage.config import ConfigError, load_config_text

HINT = "forward slashes"


@pytest.mark.parametrize("text", [
    r'path = "C:\Users\me\robot.toml"',       # \U wants eight hex digits: "Invalid hex value"
    r'path = "D:\Robot\x"',                   # \R is no escape: "Unescaped '\' in a string"
])
def test_an_escape_error_on_a_backslash_line_says_how_to_write_the_path(text):
    with pytest.raises(tomllib.TOMLDecodeError) as e:
        tomltext.loads("a = 1\n" + text + "\n")
    assert HINT in str(e.value)
    assert "line 2" in str(e.value)            # tomllib's own message is kept


def test_an_error_elsewhere_gets_no_hint():
    with pytest.raises(tomllib.TOMLDecodeError) as e:
        tomltext.loads('path = "C:/team"\nb = = 2\n')
    assert HINT not in str(e.value)


def test_a_path_the_escapes_mangled_is_an_error_naming_its_key():
    # "\t" and "\r" are escapes TOML knows, so this reads without an error: as "C:", a tab, "eam", a CR, "obot.toml".
    with pytest.raises(tomllib.TOMLDecodeError) as e:
        tomltext.loads('[robot]\nfiles = ["ok.toml", "C:\\team\\robot.toml"]\n')
    msg = str(e.value)
    assert "robot.files[1]" in msg and r'"C:\team\robot.toml"' in msg and HINT in msg


@pytest.mark.parametrize("text", [
    r"path = 'C:\team\robot.toml'",            # a literal string: no escapes
    'path = "C:/team/robot.toml"',
    'path = "C:\\\\team\\\\robot.toml"',       # escaped backslashes
    'note = "Q: what\\nA: this"',              # a newline, but not right after a drive letter
])
def test_paths_written_the_right_ways_read_as_written(text):
    assert tomltext.loads(text)


def test_the_robot_config_reports_the_hint(tmp_path):
    with pytest.raises(ConfigError, match=HINT):
        load_config_text('[robot_program]\ncommand = ["C:\\team\\robot.py"]\n', tmp_path / "r.toml")


def test_the_editor_s_read_only_reason_has_the_hint(tmp_path):
    f = tmp_path / "r.toml"
    f.write_text('[robot]\nmodel = "C:\\Users\\me\\m.xml"\n', encoding="utf-8")
    doc = ConfigDoc(f)
    assert doc.doc is None and HINT in doc.read_only_reason
