"""Shared by the CAD tests."""
from pathlib import Path

# FIRST's 2024 field CAD (88 MB) isn't committed; tests that read it skip when it is missing.
FIELD_STEP = Path("/tmp/claude-1000/-home-altainia-code-scrimmage/3537f469-7b90-4632-aa74-f3b52c0bc63a/scratchpad/kickoff/work/cad/field/FE-2024.STEP")


# ------------------------------------------------------------------ a CAD cart: a pan on four wheels, and a flywheel

def cylinder_mesh(center, radius, length, axis="y", n=24):
    """A closed cylinder's (v, f), `axis` "x", "y" or "z", centered at `center` (m)."""
    import numpy as np
    a = "xyz".index(axis)
    u, w = (i for i in range(3) if i != a)
    v = []
    for s in (-length / 2, length / 2):
        for k in range(n):
            p = [0.0, 0.0, 0.0]
            p[a], p[u], p[w] = s, radius * np.cos(2 * np.pi * k / n), radius * np.sin(2 * np.pi * k / n)
            v.append(p)
    v += [[0.0] * 3, [0.0] * 3]
    v[2 * n][a], v[2 * n + 1][a] = -length / 2, length / 2
    f = []
    for k in range(n):
        k1 = (k + 1) % n
        f += [[k, k1, n + k1], [k, n + k1, n + k], [2 * n, k1, k], [2 * n + 1, n + k, n + k1]]
    return np.asarray(v, float) + np.asarray(center, float), np.asarray(f, np.int64)


def box_mesh(lo, hi):
    import numpy as np
    v = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])], float)
    f = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6],
                  [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
    return v, f


WHEEL_R = 0.0508          # m: 4 in wheels
CART_KG = 40.0            # kg: the cart's total weight
CART_WHEELS = ("wheel_lf", "wheel_lb", "wheel_rf", "wheel_rb")


def cad_cart(tmp_path, lift=None, flywheel=True, vertical=False):
    """A CAD drivetrain as a student imports it: a pan (the root body, 0.6 m square, 2 to 6 cm up) on four 4 in wheels
    at x = +-0.24, y = +-0.3, each set to touch things as a wheel on a hinge about y, and (`flywheel`) a 4 in flywheel
    on a hinge 0.4 m up, also a wheel. `lift`: {wheel: m} raises a wheel's center that much off the floor; `vertical`
    turns wheel_lf's axle upright (it stands on its flat side). The pan weighs CART_KG less 4 kg, every wheel 1 kg,
    the flywheel 0.5 kg. Returns (src, imp) with the floor at the lowest point, confirmed."""
    from scrimmage.cad.edits import apply_edit
    from scrimmage.cad.settings import new_import
    from scrimmage.cad.source import Piece, Source

    lift = lift or {}
    shapes = {"pan": box_mesh([-0.3, -0.27, 0.02], [0.3, 0.27, 0.06])}
    centers = {}
    for name, x, y in (("wheel_lf", 0.24, 0.3), ("wheel_lb", -0.24, 0.3), ("wheel_rf", 0.24, -0.3),
                       ("wheel_rb", -0.24, -0.3)):
        centers[name] = (x, y, WHEEL_R + lift.get(name, 0.0))
        shapes[name] = cylinder_mesh(centers[name], WHEEL_R, 0.04, "z" if vertical and name == "wheel_lf" else "y")
    if flywheel:
        centers["flywheel"] = (0.0, 0.0, 0.4)
        shapes["flywheel"] = cylinder_mesh(centers["flywheel"], WHEEL_R, 0.05, "y")
    src = Source("mesh", tmp_path / "cart.stl", "m", [Piece(k, k, (), v, f) for k, (v, f) in shapes.items()], [])
    imp = new_import(src, "cart", tmp_path / "cart.stl", tmp_path)
    assert next(iter(imp.bodies)) == "pan"
    edits = [("set_frame", {"confirmed": True})]
    for name, c in centers.items():
        axis = [0.0, 0.0, 1.0] if vertical and name == "wheel_lf" else [0.0, 1.0, 0.0]
        edits += [("set_joint", {"body": name, "parent": "pan",
                                 "joint": {"kind": "hinge", "anchor": list(c), "axis": axis}}),
                  ("set_collision", {"body": name, "mode": "wheel"}),
                  ("set_mass", {"body": name, "kg": 0.5 if name == "flywheel" else 1.0})]
    edits.append(("set_mass", {"body": "pan", "kg": CART_KG - 4.0}))
    for op, args in edits:
        imp = apply_edit(imp, op, args)[0]
    return src, imp
