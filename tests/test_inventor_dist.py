"""The committed inventor/dist/ records which Inventor's interop it was built against and which source it was built
from (no Inventor needed): changing the C# without rebuilding dist with tools/build_inventor.py fails here."""
import importlib.util
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "inventor" / "dist"


def _build_tool():
    spec = importlib.util.spec_from_file_location("tools_build_inventor", ROOT / "tools" / "build_inventor.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


build = _build_tool()


def _lines():
    return (DIST / "BUILT_AGAINST.txt").read_text(encoding="utf-8").splitlines()


def test_built_against_names_a_supported_inventor():
    line = _lines()[0].strip()
    m = re.fullmatch(r"Inventor (20\d\d) (\d+(\.\d+){3})", line)
    assert m, line
    assert int(m.group(1)) >= 2025


def test_the_committed_dist_was_built_from_this_source():
    recorded = dict(line.split(" ", 1) for line in _lines()[1:] if line.strip())
    assert recorded.get("sources") == build.source_hash(), (
        "inventor/dist was built from other source than inventor/'s (a .cs, .csproj, .addin, .xml, "
        ".png icon or Directory.Build.props changed since): rebuild it with `python tools/build_inventor.py` and commit inventor/dist")


def test_source_hash_ignores_line_ends_and_build_output(tmp_path):
    root = tmp_path / "inventor"
    shutil.copytree(build.INVENTOR, root, ignore=shutil.ignore_patterns("bin", "obj", "dist", ".vs"))
    first = build.source_hash(root)
    assert first == build.source_hash()
    for p in root.rglob("*.cs"):
        p.write_bytes(p.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    for junk in ("Scrimmage.Inventor.Core/obj/Gen.cs", "Scrimmage.Inventor.Core/bin/x.xml", "dist/PackageContents.xml"):
        (root / junk).parent.mkdir(parents=True, exist_ok=True)
        (root / junk).write_text("junk", encoding="utf-8")
    assert build.source_hash(root) == first
    cs = next(root.rglob("Launch.cs"))
    cs.write_text(cs.read_text(encoding="utf-8") + "\n// changed\n", encoding="utf-8")
    assert build.source_hash(root) != first


def test_no_autodesk_dll_in_dist():
    assert not [p.name for p in DIST.iterdir() if p.name.lower().startswith("autodesk.")]
