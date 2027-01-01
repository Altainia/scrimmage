"""Every relative link in the repo's Markdown files points at a file that exists, and every #anchor at a heading the
target has (GitHub's anchor rules). Moving a page breaks links silently otherwise."""

import os
import re
from pathlib import Path
from urllib.parse import unquote

import pytest

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache"}
FENCE = re.compile(r"^ {0,3}(```|~~~).*?^ {0,3}\1[^\n]*$", re.S | re.M)
INLINE_CODE = re.compile(r"(`+)(?!`).*?(?<!`)\1(?!`)", re.S)
LINK = re.compile(r"!?\[(?:[^\[\]]|\[[^\[\]]*\])*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
REF_DEF = re.compile(r"^ {0,3}\[[^\]]+\]:\s*<?(\S+?)>?(?:\s+\"[^\"]*\")?\s*$", re.M)
HEADING = re.compile(r"^ {0,3}(#{1,6})\s+(.*?)\s*#*\s*$", re.M)
HTML_ID = re.compile(r"<a\s+(?:name|id)=\"([^\"]+)\"", re.I)


def _markdown_files() -> list[Path]:
    found = []
    for folder, dirs, files in os.walk(ROOT):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not (d.startswith(".") and d != ".github"))
        found += [Path(folder) / f for f in sorted(files) if f.endswith(".md")]
    return found


def _prose(text: str) -> str:
    """The text with code blocks and inline code taken out (links in them aren't links)."""
    return INLINE_CODE.sub("", FENCE.sub("", text))


def slug(heading: str) -> str:
    """GitHub's anchor for a heading's text: links and markup reduced to their words, lower case, punctuation other
    than - and _ dropped, spaces to hyphens."""
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", heading)   # [words](url) -> words
    parts = re.split(r"(`[^`]*`)", text)                       # inline HTML tags go, outside code (`<name>` stays)
    text = "".join(p[1:-1] if p.startswith("`") else re.sub(r"<[^>]+>", "", p) for p in parts)
    text = text.replace("`", "").replace("*", "")
    text = re.sub(r"(?<!\w)_+|_+(?!\w)", "", text)              # _emphasis_, not snake_case
    return re.sub(r"[^\w\- ]", "", text.strip().lower()).replace(" ", "-")


def anchors(md: Path) -> set[str]:
    text = md.read_text(encoding="utf-8")
    found, seen = set(HTML_ID.findall(text)), {}
    for _, heading in HEADING.findall(FENCE.sub("", text)):
        base = slug(heading)
        n = seen.get(base, 0)
        seen[base] = n + 1
        found.add(base if n == 0 else f"{base}-{n}")
    return found


def _targets(md: Path) -> list[str]:
    text = _prose(md.read_text(encoding="utf-8"))
    return LINK.findall(text) + REF_DEF.findall(text)


FILES = _markdown_files()


def test_finds_the_docs():
    names = {p.relative_to(ROOT).as_posix() for p in FILES}
    assert {"README.md", "docs/README.md", "docs/getting-started/install.md", "docs/guide/bench-tab.md"} <= names


def test_slug_follows_github():
    assert slug("5. (Optional) Connect Claude Code") == "5-optional-connect-claude-code"
    assert slug("The `[shooter]` table") == "the-shooter-table"
    assert slug("Fit for a robot…") == "fit-for-a-robot"
    assert slug("REV robots (SPARK MAX and SPARK Flex)") == "rev-robots-spark-max-and-spark-flex"
    assert slug("bench_fit and the [Bench tab](docs/x.md)") == "bench_fit-and-the-bench-tab"
    assert slug("`[piece.<name>]`: a kind of piece") == "piecename-a-kind-of-piece"


@pytest.mark.parametrize("md", FILES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_relative_links_resolve(md):
    problems = []
    for target in _targets(md):
        if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", target) or target.startswith("//"):
            continue   # http:, https:, mailto: ...
        path, _, anchor = target.partition("#")
        dest = (md.parent / unquote(path)).resolve() if path else md
        if not dest.exists():
            problems.append(f"{target}: no such file")
        elif anchor and dest.suffix == ".md" and unquote(anchor) not in anchors(dest):
            problems.append(f"{target}: {dest.name} has no heading with that anchor")
    assert not problems, f"{md.relative_to(ROOT)}:\n  " + "\n  ".join(problems)
