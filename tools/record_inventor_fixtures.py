"""Re-record the Inventor fixture exports committed under tests/data/inventor/.

Usage: python tools/record_inventor_fixtures.py [NAME...]   (default: every fixture)

Needs the user's Inventor running (attach only). Builds each fixture of tests/inventor/make_fixtures.py in a
temporary folder (never in the repository), exports it with inventor/dist/ScrimmageInventorExport.exe and copies
the export to tests/data/inventor/<name>.scrimmage-inventor/, replacing the old recording. The assembly's and the
parts' file paths in inventor.json are cut to bare file names so no local path is committed. The .iam/.ipt files
are deleted with the temporary folder.
"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT))

from inventor_helpers import RECORDED, attach, make_fixtures_module, run_exporter  # noqa: E402

from scrimmage.cad.inventor_export import EXPORT_FILE, EXPORT_SUFFIX, load_export  # noqa: E402

MAX_BYTES = 2 * 1024 * 1024


def _bare(path: str) -> str:
    return path.replace("\\", "/").rsplit("/", 1)[-1]


def scrub(export: Path, tmp: Path) -> None:
    """Cut the local paths in `export`/inventor.json down to bare file names."""
    path = export / EXPORT_FILE
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["assembly"]["file"] = _bare(raw["assembly"]["file"])
    if raw["assembly"].get("identity"):
        raw["assembly"]["identity"] = _bare(raw["assembly"]["identity"])
    for p in raw["pieces"]:
        if p.get("part_file"):
            p["part_file"] = _bare(p["part_file"])
    text = json.dumps(raw, indent=1, ensure_ascii=False) + "\n"
    for needle in (str(tmp), str(tmp).replace("\\", "/")):
        assert needle.lower() not in text.lower(), f"{export.name} still names {needle}"
    path.write_text(text, encoding="utf-8", newline="\n")


def record(app, names: list[str]) -> None:
    mf = make_fixtures_module()
    tmp = Path(tempfile.mkdtemp(prefix="scrimmage-inventor-fixtures-"))
    try:
        for name in names:
            iam = mf.make(app, name, tmp)
            out = run_exporter(iam, tmp / "exports" / f"{name}{EXPORT_SUFFIX}")
            scrub(out, tmp)
            dest = RECORDED / f"{name}{EXPORT_SUFFIX}"
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(out, dest)
            exp = load_export(dest)
            size = sum(f.stat().st_size for f in dest.rglob("*") if f.is_file())
            assert size < MAX_BYTES, f"{dest} is {size} bytes"
            print(f"{name}: {len(exp.pieces)} pieces, {size / 1024:.0f} KB -> {dest.relative_to(ROOT)}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    names = sys.argv[1:]
    mf = make_fixtures_module()
    unknown = [n for n in names if n not in mf.FIXTURES]
    if unknown:
        print(f"unknown fixtures: {', '.join(unknown)} (known: {', '.join(mf.FIXTURES)})")
        return 2
    record(attach(), names or list(mf.FIXTURES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
