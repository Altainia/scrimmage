"""The committed inventor/dist/ records which Inventor's interop it was built against (no Inventor needed)."""
import re
from pathlib import Path

DIST = Path(__file__).resolve().parent.parent / "inventor" / "dist"


def test_built_against_names_a_supported_inventor():
    line = (DIST / "BUILT_AGAINST.txt").read_text(encoding="utf-8").strip()
    m = re.fullmatch(r"Inventor (20\d\d) (\d+(\.\d+){3})", line)
    assert m, line
    assert int(m.group(1)) >= 2025


def test_no_autodesk_dll_in_dist():
    assert not [p.name for p in DIST.iterdir() if p.name.lower().startswith("autodesk.")]
