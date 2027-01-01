"""A rectangular drive base: frame, bumpers and a heading marker, with corner mounts for modules.

The bumpers are four boxes, bumper_height tall with their bottom bumper_clearance above the carpet: the front and
back ones W + 2b wide (they cover the corners), the sides L long. A gap in `bumper_gaps` is an opening in one side's
bumper (the rules allow a break in the bumpers, so a mechanism can deploy inside the frame through it): that side's
box is split into the pieces around its gaps, and nothing is there, so a ball rolls through. A gap's `offset` is from
the side's middle along it, + toward the robot's left on the front and back and + toward the front on the sides. A
gap's optional `depth` also cuts a notch that deep into the frame plate behind it (a U-shaped frame), so a mechanism
can sit inside the frame and a ball reach it: the plate is built as the boxes around its notches, each marked
frame = true, so inspection still measures the frame perimeter as the whole outline."""

from __future__ import annotations

from . import Param, Stock, register
from ...i18n import N_, t

YELLOW = [1.0, 0.9, 0.1, 1.0]
BLUE = [0.1, 0.25, 0.85, 1.0]
GRAY = [0.65, 0.65, 0.68, 1.0]


SIDES = ("front", "back", "left", "right")
OPPOSITE = {"front": "back", "back": "front", "left": "right", "right": "left"}
MIN_PIECE = 1e-6       # m: a piece shorter than this (a gap reaching a side's end, or two gaps touching) isn't built


def _side_span(side: str, L: float, W: float, b: float) -> float:
    """Half the length of a side's bumper: the front and back cover the corners."""
    return (W + 2 * b) / 2 if side in ("front", "back") else L / 2


def _gaps_fit(gaps: list[dict], q: dict) -> str | None:
    """None when every gap is on its side's bumper and no two on a side overlap; else the first problem, naming the
    gap (bumper_gaps[i])."""
    seen: dict[str, list[tuple[int, float, float]]] = {}
    for i, g in enumerate(gaps):
        half = _side_span(g["side"], q["length"], q["width"], q["bumper"])
        lo, hi = g["offset"] - g["width"] / 2, g["offset"] + g["width"] / 2
        if lo < -half - 1e-9 or hi > half + 1e-9:
            return t("{gap} reaches past the {side} bumper's end: the gap spans {lo} to {hi} m, the bumper {start} to "
                     "{end} m (offset is from the side's middle)", gap=f"bumper_gaps[{i}]", side=g["side"],
                     lo=f"{lo:.4g}", hi=f"{hi:.4g}", start=f"{-half:.4g}", end=f"{half:.4g}")
        for j, a, z in seen.get(g["side"], []):
            if lo < z - 1e-9 and a < hi - 1e-9:
                return t("{gap} overlaps {other} on the {side} bumper: move one, or make them one gap",
                         gap=f"bumper_gaps[{i}]", other=f"bumper_gaps[{j}]", side=g["side"])
        seen.setdefault(g["side"], []).append((i, lo, hi))
        if "depth" in g:
            across = q["length"] if g["side"] in ("front", "back") else q["width"]
            frame_half = q["width"] / 2 if g["side"] in ("front", "back") else q["length"] / 2
            if g["depth"] >= across - 1e-9:
                return t("{gap}'s notch is as deep as the frame or deeper: depth {depth} m, the frame {across} m "
                         "from {side} to {other}", gap=f"bumper_gaps[{i}]", depth=f"{g['depth']:.4g}",
                         across=f"{across:.4g}", side=g["side"], other=OPPOSITE[g["side"]])
            if lo < -frame_half - 1e-9 or hi > frame_half + 1e-9:
                return t("{gap}'s notch is wider than the frame's {side} side: it spans {lo} to {hi} m, the frame "
                         "{start} to {end} m", gap=f"bumper_gaps[{i}]", side=g["side"], lo=f"{lo:.4g}",
                         hi=f"{hi:.4g}", start=f"{-frame_half:.4g}", end=f"{frame_half:.4g}")
    return None


def _notch(g: dict, L: float, W: float) -> tuple[float, float, float, float]:
    """A gap's frame notch as (x0, x1, y0, y1) in the chassis frame."""
    lo, hi, d = g["offset"] - g["width"] / 2, g["offset"] + g["width"] / 2, g["depth"]
    return {"front": (L / 2 - d, L / 2, lo, hi), "back": (-L / 2, -L / 2 + d, lo, hi),
            "left": (lo, hi, W / 2 - d, W / 2), "right": (lo, hi, -W / 2, -W / 2 + d)}[g["side"]]


def plate_geoms(p: dict) -> list[dict]:
    """The frame plate, frame = true: one L x W box, or with notches the boxes around them. The plate is cut on a grid
    through every notch's edges; each x strip's filled cells are joined along y, and neighboring strips with the
    same pieces are joined along x."""
    L, W, fh = p["length"], p["width"], p["frame_height"]
    notches = [_notch(g, L, W) for g in p["bumper_gaps"] if "depth" in g]
    if not notches:
        return [{"box": [L, W, 0.04], "pos": [0, 0, fh], "color": GRAY, "frame": True}]
    xs = sorted({-L / 2, L / 2, *(v for n in notches for v in n[:2])})
    ys = sorted({-W / 2, W / 2, *(v for n in notches for v in n[2:])})

    def cut(x0, x1, y0, y1):
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        return any(n[0] < cx < n[1] and n[2] < cy < n[3] for n in notches)

    strips = []        # (x0, x1, [(y0, y1), ...])
    for x0, x1 in zip(xs, xs[1:]):
        if x1 - x0 <= MIN_PIECE:
            continue
        runs: list[list[float]] = []
        for y0, y1 in zip(ys, ys[1:]):
            if y1 - y0 <= MIN_PIECE or cut(x0, x1, y0, y1):
                continue
            if runs and abs(runs[-1][1] - y0) < 1e-12:
                runs[-1][1] = y1
            else:
                runs.append([y0, y1])
        if strips and strips[-1][2] == runs and abs(strips[-1][1] - x0) < 1e-12:
            strips[-1][1] = x1
        else:
            strips.append([x0, x1, runs])
    return [{"box": [x1 - x0, y1 - y0, 0.04], "pos": [(x0 + x1) / 2, (y0 + y1) / 2, fh], "color": GRAY,
             "frame": True} for x0, x1, runs in strips for y0, y1 in runs]


def _pieces(half: float, gaps: list[dict]) -> list[tuple[float, float]]:
    """(start, end) along a side of the bumper left around its gaps, in order."""
    cuts = sorted((g["offset"] - g["width"] / 2, g["offset"] + g["width"] / 2) for g in gaps)
    out, at = [], -half
    for lo, hi in cuts:
        if lo - at > MIN_PIECE:
            out.append((at, lo))
        at = max(at, hi)
    if half - at > MIN_PIECE:
        out.append((at, half))
    return out


def bumper_geoms(p: dict) -> list[dict]:
    """The bumper boxes: front, back, left, right, each side's pieces in order along it (+y on the front and back,
    +x on the sides)."""
    L, W, b, bh = p["length"], p["width"], p["bumper"], p["bumper_height"]
    z = p["bumper_clearance"] + bh / 2          # the boxes' center: their bottom is bumper_clearance up
    out = []
    for side in SIDES:
        half = _side_span(side, L, W, b)
        for lo, hi in _pieces(half, [g for g in p["bumper_gaps"] if g["side"] == side]):
            mid, n = (lo + hi) / 2, hi - lo
            if side in ("front", "back"):
                x = (L / 2 + b / 2) * (1 if side == "front" else -1)
                box, pos = [b, n, bh], [x, mid, z]
            else:
                y = (W / 2 + b / 2) * (1 if side == "left" else -1)
                box, pos = [n, b, bh], [mid, y, z]
            # friction: estimate, parts/assemble.py BUMPER_FRICTION's (fabric, on walls, robots and the HDPE alike)
            out.append({"box": box, "pos": pos, "color": BLUE, "friction": 0.3, "bumper": True})
    return out


def build(p: dict) -> dict:
    L, W, fh, inset = p["length"], p["width"], p["frame_height"], p["module_inset"]
    h = 0.30                                   # height the mass is spread over (frame, battery, electronics)
    m = p["mass"]
    geoms = [
        *plate_geoms(p),
        *bumper_geoms(p),
        {"box": [0.1, 0.04, 0.01], "pos": [L / 2 - 0.1, 0, fh + 0.025], "color": YELLOW, "collide": False},
    ]
    cx, cy, cz = p["com_offset"]
    x, y = L / 2 - inset, W / 2 - inset
    return {
        "part": {"name": "chassis", "format": 1},
        "body": [{"name": "chassis", "mass": m, "geom": geoms,
                  "com": [cx, cy, fh + 0.06 + cz],
                  "inertia": [m * (W ** 2 + h ** 2) / 12, m * (L ** 2 + h ** 2) / 12, m * (L ** 2 + W ** 2) / 12]}],
        "gyro": [{"slot": "gyro", "body": "chassis"}],
        "mount": [{"name": "front_left", "body": "chassis", "pos": [x, y, 0]},
                  {"name": "front_right", "body": "chassis", "pos": [x, -y, 0]},
                  {"name": "back_left", "body": "chassis", "pos": [-x, y, 0]},
                  {"name": "back_right", "body": "chassis", "pos": [-x, -y, 0]},
                  {"name": "center", "body": "chassis"},
                  {"name": "top", "body": "chassis", "pos": [0, 0, fh + 0.02]}],
    }


register(Stock(
    "chassis", N_("rectangular drive base with bumpers; modules mount at its corners"),
    (Param("length", "m", 0.7, N_("frame length (front to back), without bumpers"), positive=True),
     Param("width", "m", 0.7, N_("frame width (side to side), without bumpers"), positive=True),
     Param("mass", "kg", 46.0, N_("everything on the chassis that isn't another part (frame, bumpers, battery, electronics)"), positive=True),
     Param("frame_height", "m", 0.12, N_("height of the frame's middle above the floor"), positive=True),
     Param("bumper", "m", 0.08, N_("bumper thickness"), positive=True),
     Param("bumper_clearance", "m", 0.02, N_("height of the bumpers' bottom above the carpet (their vertical offset): "
           "bumpers near the carpet catch on a ramp, higher ones ride up it or clear it (docs/guide/terrain.md)"), positive=True),
     Param("bumper_height", "m", 0.12, N_("height of the bumpers from their bottom to their top"), positive=True),
     Param("bumper_gaps", "m", [], N_("openings in the bumpers, so a mechanism can deploy through one, each "
           "{gap_example}; offset is from the side's middle, + to the robot's left on front and back, + forward on "
           "the sides; depth (optional) cuts a notch that deep into the frame behind the gap"), kind="gaps", choices=SIDES, check=_gaps_fit,
           doc_keys=(("gap_example", '{ side = "front", width = 0.3, offset = 0.0, depth = 0.25 }'),)),
     Param("module_inset", "m", 0.0579, N_("distance from each frame edge to a corner mount (module center)"),
           min=0.0, max=lambda q: min(q["length"], q["width"]) / 2),
     Param("com_offset", "m", [0.0, 0.0, 0.0], N_("moves the chassis's center of mass from its usual place "
           "[forward, left, up]; use it when a part you attach changes where the robot's weight sits"), kind="vec3")),
    build, slots=("gyro",), mounts=("front_left", "front_right", "back_left", "back_right", "center", "top")))
