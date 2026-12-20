"""Make scrimmage.ico (the installer's and the Scrimmage shortcuts' icon) from scrimmage.svg.

    python tools/installer/icon/make_ico.py

Microsoft Edge (on every Windows 10/11) draws the SVG at each size Windows asks an icon for, so the small sizes get a
browser's anti-aliasing rather than a downscale of one big picture; Pillow packs them into one .ico. Run it after
changing scrimmage.svg and commit both files: the installer build only reads the .ico."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)
EDGE = (Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft" / "Edge" / "Application"
        / "msedge.exe")


def render(svg: Path, work: Path) -> list[Image.Image]:
    """Every size in one page and one screenshot (each picture at its own x, all at the top), cut apart."""
    xs, x = [], 0
    for s in SIZES:
        xs.append(x)
        x += s + 8
    imgs = "".join(f'<img src="{svg.as_uri()}" width="{s}" height="{s}" '
                   f'style="position:absolute;left:{x}px;top:0">' for s, x in zip(SIZES, xs))
    page = work / "sizes.html"
    page.write_text(f'<!doctype html><html><body style="margin:0;background:transparent">{imgs}</body></html>',
                    encoding="utf-8")
    png = work / "sizes.png"
    # Edge's helper processes outlive it holding any pipe it was given: no pipes, only the file
    subprocess.run([str(EDGE), "--headless", "--disable-gpu", "--hide-scrollbars", f"--user-data-dir={work / 'edge'}",
                    "--default-background-color=00000000", f"--window-size={x},{max(SIZES)}",
                    f"--screenshot={png}", page.as_uri()], check=True, stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
    sheet = Image.open(png).convert("RGBA")
    return [sheet.crop((x, 0, x + s, s)) for s, x in zip(SIZES, xs)]


def main() -> int:
    svg, ico = HERE / "scrimmage.svg", HERE / "scrimmage.ico"
    if not EDGE.is_file():
        print(f"Microsoft Edge isn't at {EDGE}", file=sys.stderr)
        return 1
    work = Path(tempfile.mkdtemp(prefix="scrimmage-icon-"))
    try:
        images = render(svg, work)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if images[-1].getpixel((0, 0))[3] != 0:
        print("the corners came out opaque: Edge didn't draw a transparent background", file=sys.stderr)
        return 1
    images[-1].save(ico, format="ICO", sizes=[(s, s) for s in SIZES], append_images=images[:-1])
    print(ico)
    return 0


if __name__ == "__main__":
    sys.exit(main())
