"""Build the Inventor exporter, the Scrimmage add-in and its installer (inventor/ScrimmageInventor.sln) and copy them
into inventor/dist/ (the add-in's DLLs, its .addin manifest and PackageContents.xml, which `scrimmage inventor install`
copies into Inventor; the console exporter `scrimmage inventor export` runs; ScrimmageInventorSetup.exe, one file that
installs the add-in without Python or Scrimmage, published with `dotnet publish`).

Usage: python tools/build_inventor.py [extra dotnet build arguments, e.g. -p:InventorInteropDir=...]

Needs the .NET 8 SDK (or later) and Inventor 2025+ installed (for Autodesk.Inventor.Interop.dll, which is
referenced from the install and never copied into dist/).

dist/BUILT_AGAINST.txt says which Inventor's interop the build references (its first line, written by the build) and
which source it was built from (`sources <sha256>`, added here: source_hash). tests/test_inventor_dist.py recomputes
the hash, so C# changed without rebuilding dist fails there.
"""
import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INVENTOR = ROOT / "inventor"
DIST = INVENTOR / "dist"
EXPORT_OUT = INVENTOR / "Scrimmage.Inventor.Export" / "bin" / "Release" / "net8.0-windows"
ADDIN_OUT = INVENTOR / "Scrimmage.Inventor.AddIn" / "bin" / "Release" / "net8.0-windows"
SETUP_PROJECT = INVENTOR / "Scrimmage.Inventor.Setup" / "Scrimmage.Inventor.Setup.csproj"
SETUP_OUT = INVENTOR / "Scrimmage.Inventor.Setup" / "bin" / "Release" / "net8.0-windows" / "win-x64" / "publish"
SETUP_EXE = "ScrimmageInventorSetup.exe"
NEVER_SHIP = {"autodesk.inventor.interop.dll", "autodesk.inventor.interop.xml"}
# what dist/ must hold: the add-in and the exporter both load Core and Common (the rule they share, without Inventor)
MUST_SHIP = ("Scrimmage.Inventor.AddIn.dll", "Scrimmage.Inventor.Core.dll", "Scrimmage.Inventor.Common.dll",
             "ScrimmageInventorExport.exe", SETUP_EXE)
SKIP_SUFFIXES = {".pdb"}
SOURCE_SUFFIXES = {".cs", ".csproj", ".addin", ".xml", ".props", ".png"}   # the sources dist is built from
BINARY_SUFFIXES = {".png"}                                                # the button icons, hashed as they are
NOT_SOURCE = {"bin", "obj", "dist", ".vs"}                          # folders of build output


def source_hash(root: Path = INVENTOR) -> str:
    """The SHA-256 of the add-in's and exporter's source under `root` (an inventor/ folder): every .cs, .csproj,
    .addin, .xml and .props file and the .png icons outside bin/, obj/ and dist/, by path, CRLF read as LF in the text
    files so a Windows checkout hashes the same. Each file's path and length go in before its bytes."""
    root = Path(root)
    files = sorted(p.relative_to(root).as_posix() for p in root.rglob("*")
                   if p.is_file() and p.suffix.lower() in SOURCE_SUFFIXES
                   and not NOT_SOURCE & set(p.relative_to(root).parts[:-1]))
    h = hashlib.sha256()
    for rel in files:
        data = (root / rel).read_bytes().replace(b"\r\n", b"\n")
        h.update(f"{rel}\0{len(data)}\0".encode())
        h.update(data)
    return h.hexdigest()


def main(argv: list[str]) -> int:
    r = subprocess.run(["dotnet", "build", str(INVENTOR / "ScrimmageInventor.sln"), "-c", "Release", "-nologo",
                        *argv])
    if r.returncode:
        return r.returncode
    # the installer embeds the add-in's files from the add-in's own build output (just built above)
    r = subprocess.run(["dotnet", "publish", str(SETUP_PROJECT), "-c", "Release", "-nologo", *argv])
    if r.returncode:
        return r.returncode
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir()
    for out in (EXPORT_OUT, ADDIN_OUT):
        for f in sorted(out.iterdir()):
            if f.is_file() and f.name.lower() not in NEVER_SHIP and f.suffix.lower() not in SKIP_SUFFIXES:
                shutil.copy2(f, DIST / f.name)
    shutil.copy2(SETUP_OUT / SETUP_EXE, DIST / SETUP_EXE)
    built = DIST / "BUILT_AGAINST.txt"
    if not built.is_file():
        print("error: the build did not write BUILT_AGAINST.txt", file=sys.stderr)
        return 1
    against = built.read_text(encoding="utf-8").strip()
    built.write_text(f"{against}\nsources {source_hash()}\n", encoding="utf-8", newline="\n")
    print("built against:", against)
    shipped = sorted(p.name for p in DIST.iterdir())
    print("inventor/dist:", ", ".join(shipped))
    missing = [n for n in MUST_SHIP if n not in shipped]
    if missing:
        print("error: the build did not make " + ", ".join(missing), file=sys.stderr)
        return 1
    if any(n.lower() in NEVER_SHIP for n in shipped):
        print("error: Autodesk's interop DLL ended up in dist/", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
