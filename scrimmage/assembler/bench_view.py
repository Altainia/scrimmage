"""A compiled bench as JSON for the 3D view: its shapes, inlets and outlets at their start pose (no pieces), its
shafts as rods, and the CAD parts whose motor slots tie them to a shaft's line (for the shape editor's handles)."""

from __future__ import annotations

import mujoco
import numpy as np

from ..bench import cad as cadmod
from ..bench.build import Built
from ..bench.spec import Bench
from .view import _TYPES, _mesh, _quat


def _instance(geom_name: str, shape: str) -> str:
    """The shape's dotted entry key. Geoms are named `<section>:<name>[:...]`; a CAD part's belong to `cad.<name>`."""
    parts = geom_name.split(":")
    return f"cad.{parts[1]}" if parts[0] == "cad" else f"{parts[0]}.{shape}"


def _room(m, lay, name: str):
    """An inlet's box grown by the piece's own size: where a piece spawned anywhere in the inlet can be, as
    build.check_clear tests it (the probe geom, grown by the piece's extent, plus a ball's radius). Every example's
    inlet is 1 mm or so, a spawn point a box that small can't show; this box is the piece's size. None without a
    probe (no pieces)."""
    g = lay.inlet_probes.get(name)
    if g is None:
        return None
    half = m.geom_size[g] + lay.inlet_margin
    return [float(v) for v in m.geom_pos[g] - half], [float(v) for v in m.geom_pos[g] + half]


ROD_RADIUS = 0.006   # m: a shaft's rod
ROD_MARGIN = 0.02    # m: how far it runs past its outermost wheel faces


def _anchors(bench: Bench) -> dict[str, list[tuple[str, np.ndarray, np.ndarray]]]:
    """Per [[cad]] entry key, the joints its slots give to shafts that something else also lies on: a [[wheel]], or
    another [[cad]]'s slot (build._add_shafts holds every wheel and joint of a shaft on one line, so a part can only
    move along it): [(the shaft, a point on the joint's axis, the axis)]. A part alone on a wheelless shaft sets that
    line."""
    wheeled = {w.shaft for w in bench.wheels}
    out: dict[str, list] = {}
    for c in bench.cads:
        held = wheeled | {s for o in bench.cads if o is not c for s in o.slots.values()}
        if not any(s in held for s in c.slots.values()):
            continue
        out[f"cad.{c.name}"] = [(shaft, np.array(p, float), np.array(ax, float))
                                for shaft, _, p, ax in cadmod.place(c).anchors if shaft in held]
    return out


def _line(joints) -> list[float] | None:
    """The axis of the one line every joint lies on, or None when they don't share one (as _add_shafts checks)."""
    (_, o, axis), rest = joints[0], joints[1:]
    for _, p, ax in rest:
        off = p - o
        if abs(float(ax @ axis)) < 1 - 1e-9 or np.linalg.norm(off - (off @ axis) * axis) > 1e-6:
            return None
    return [float(v) for v in axis]


def _cads(bench: Bench) -> dict[str, dict]:
    """Each [[cad]] whose slots drive a shaft held to a line (_anchors): {"line": the axis its joints share, or None
    (no handles), "joints": [{"shaft", "offset": a point on the joint's axis, from the part's center}]} (a move
    keeps the offsets, so the editor puts a moved part's joint back on its shaft's line: bench_handles.js)."""
    centers = {f"cad.{c.name}": np.array(c.center, float) for c in bench.cads}
    return {k: {"line": _line(j) if j else None,
                "joints": [{"shaft": s, "offset": [float(v) for v in p - centers[k]]} for s, p, _ in j]}
            for k, j in _anchors(bench).items()}


def _rods(bench: Bench) -> list[dict]:
    """Each shaft with a [[wheel]] as a rod along its wheels' common axis (the loader holds them on one line),
    spanning the outermost wheel faces plus ROD_MARGIN each end; `anchored` when a [[cad]] slot also drives it (its
    joint is on that line too, and isn't moved with the rod)."""
    anchored = {s for c in bench.cads for s in c.slots.values()}
    out = []
    for name in bench.shafts:
        wheels = [w for w in bench.wheels if w.shaft == name]
        if not wheels:
            continue
        origin, axis = np.array(wheels[0].center, float), np.array(wheels[0].axis, float)
        along = [float((np.array(w.center, float) - origin) @ axis) for w in wheels]
        lo = min(s - w.width / 2 for s, w in zip(along, wheels)) - ROD_MARGIN
        hi = max(s + w.width / 2 for s, w in zip(along, wheels)) + ROD_MARGIN
        out.append({"instance": f"shaft.{name}", "a": [float(v) for v in origin + lo * axis],
                    "b": [float(v) for v in origin + hi * axis], "radius": ROD_RADIUS,
                    "anchored": name in anchored})
    return out


def bench_view(built: Built, bench: Bench) -> dict:
    """`built` is compiled from `bench` (its shafts' rods and the CAD parts' lines come from the spec)."""
    m, lay = built.model, built.layout
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    meshes: list[dict] = []
    remap: dict[int, int] = {}
    geoms = []
    for g, shape in sorted(lay.shape_of_geom.items()):
        kind = _TYPES.get(int(m.geom_type[g]), "box")
        idx = None
        if kind == "mesh":
            did = int(m.geom_dataid[g])
            if did not in remap:
                remap[did] = len(meshes)
                meshes.append(_mesh(m, did))
            idx = remap[did]
        name = mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, g) or ""
        geoms.append({"instance": _instance(name, shape), "type": kind, "size": [float(v) for v in m.geom_size[g]],
                      "pos": [float(v) for v in d.geom_xpos[g]], "quat": _quat(d.geom_xmat[g]),
                      "rgba": [float(v) for v in m.geom_rgba[g]], "mesh": idx})
    boxes = [{"instance": f"{kind}.{name}", "lo": [float(v) for v in lo], "hi": [float(v) for v in hi]}
             for kind, table in (("inlet", lay.inlet_boxes), ("outlet", lay.outlet_boxes))
             for name, (lo, hi) in table.items()]
    for b in boxes:
        if b["instance"].startswith("inlet."):
            room = _room(m, lay, b["instance"].split(".", 1)[1])
            if room is not None:   # drawn as the room a piece takes there; `spawn` is the key's own box
                b["spawn"] = {"lo": b["lo"], "hi": b["hi"]}
                b["lo"], b["hi"] = room
    lo, hi = lay.bounds
    return {"geoms": geoms, "meshes": meshes, "boxes": boxes, "shafts": _rods(bench), "cads": _cads(bench),
            "bounds": {"lo": [float(v) for v in lo], "hi": [float(v) for v in hi]}}
