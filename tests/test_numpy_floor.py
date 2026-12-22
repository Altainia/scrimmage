"""pyproject's numpy floor covers the numpy API the code uses (np.vecdot is numpy 2.0)."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_numpy_floor_covers_vecdot():
    uses = [p for p in (ROOT / "scrimmage").rglob("*.py") if "np.vecdot" in p.read_text(encoding="utf-8")]
    if not uses:
        return
    deps = re.search(r"^dependencies = \[(.*?)\]", (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M | re.S)
    numpy = [d for d in re.findall(r'"([^"]+)"', deps.group(1)) if re.match(r"numpy\b", d)]
    assert numpy, "numpy is not a dependency"
    floor = re.search(r">=\s*(\d+)", numpy[0])
    assert floor and int(floor.group(1)) >= 2, f"{numpy[0]!r} allows numpy 1.x, but {uses[0].name} calls np.vecdot"
