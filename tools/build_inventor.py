"""Build the Inventor exporter (inventor/ScrimmageInventor.sln) and copy it into inventor/dist/.

Usage: python tools/build_inventor.py [extra dotnet build arguments, e.g. -p:InventorInteropDir=...]

Needs the .NET 8 SDK (or later) and Inventor 2025+ installed (for Autodesk.Inventor.Interop.dll, which is
referenced from the install and never copied into dist/).
"""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INVENTOR = ROOT / "inventor"
DIST = INVENTOR / "dist"
EXPORT_OUT = INVENTOR / "Scrimmage.Inventor.Export" / "bin" / "Release" / "net8.0-windows"
NEVER_SHIP = {"autodesk.inventor.interop.dll", "autodesk.inventor.interop.xml"}
SKIP_SUFFIXES = {".pdb"}


def main(argv: list[str]) -> int:
    r = subprocess.run(["dotnet", "build", str(INVENTOR / "ScrimmageInventor.sln"), "-c", "Release", "-nologo",
                        *argv])
    if r.returncode:
        return r.returncode
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir()
    for f in sorted(EXPORT_OUT.iterdir()):
        if f.is_file() and f.name.lower() not in NEVER_SHIP and f.suffix.lower() not in SKIP_SUFFIXES:
            shutil.copy2(f, DIST / f.name)
    built = DIST / "BUILT_AGAINST.txt"
    if not built.is_file():
        print("error: the build did not write BUILT_AGAINST.txt", file=sys.stderr)
        return 1
    print("built against:", built.read_text(encoding="utf-8").strip())
    shipped = sorted(p.name for p in DIST.iterdir())
    print("inventor/dist:", ", ".join(shipped))
    if any(n.lower() in NEVER_SHIP for n in shipped):
        print("error: Autodesk's interop DLL ended up in dist/", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
