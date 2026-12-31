"""docs/reference/parts.md: its Stock parts section is what `scrimmage parts` and `scrimmage parts <name>` print."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from scrimmage.__main__ import main
from scrimmage.parts.stock import REGISTRY, describe

DOC = Path(__file__).resolve().parent.parent / "docs" / "reference" / "parts.md"
FENCE = re.compile(r"^```(\w*)\n(.*?)^```$", re.M | re.S)
NOT_PASTED = {"disc_shooter", "launcher"}       # the section says so: range-file.md explains them


def section() -> str:
    """The `## Stock parts` section."""
    return re.split(r"^## ", DOC.read_text(encoding="utf-8").split("\n## Stock parts\n", 1)[1], flags=re.M)[0]


def pasted() -> dict[str | None, str]:
    """Each pasted block: the list under None, a part's description under the name in its `###` heading."""
    out = {}
    for chunk in re.split(r"^(?=### )", section(), flags=re.M):
        name = chunk.splitlines()[0].removeprefix("### ") if chunk.startswith("### ") else None
        plain = [body for lang, body in FENCE.findall(chunk) if not lang]      # its toml examples are not output
        if plain:
            assert len(plain) == 1, f"{name or 'the list'}: more than one block without a language"
            out[name] = plain[0]
    return out


def test_every_stock_part_has_a_block():
    describe(None)                                                             # fills the registry
    assert set(pasted()) == {None} | set(REGISTRY) - NOT_PASTED


@pytest.mark.parametrize("name", list(pasted()), ids=lambda name: name or "list")
def test_block_is_what_scrimmage_parts_prints(name, capsys):
    main(["parts"] + ([name] if name else []))
    printed = capsys.readouterr().out
    if name is None:
        printed = "$ scrimmage parts\n" + printed
    assert pasted()[name] == printed, \
        f"docs/reference/parts.md's block for {name or 'the list of stock parts'} has drifted from `scrimmage parts`"
