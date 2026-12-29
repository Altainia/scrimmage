"""End-to-end: a swerve drivetrain imported from CAD, driven by the Test tab's drive and turn blocks.

tests/data/cad/robot2026_swerve.step (made by tests/make_cad_robot.py) is imported the way a student does it in the
Part tab (each edit one choice there: scrimmage/cad/edits.py's apply_edit), as tests/test_cad_robot_e2e.py imports
the CAD tank drive. Its frame is the root; each module is a sub-assembly, so the import makes it one body, and the
student splits its wheel off as a body of its own (New body from the wheel's pieces), hangs the module on the frame
on a hinge about its vertical steer shaft and the wheel on the module on a hinge about its axle, and puts a motor on
both. The floor rule (cad/build.py on_floor) makes the four wheels treads, so the blocks (scrimmage/blocks/drive.py)
see a swerve drive: a tread wheel whose parent turns on a vertical hinge, a motor on every wheel and steer joint.

Every test needs the cad extra (cascadio, trimesh); none needs a robot program. FreeCAD is only needed to remake the
STEP file.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("cascadio")
pytest.importorskip("trimesh")

from test_cad_robot_e2e import _hinge, import_step  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
STEP = ROOT / "tests" / "data" / "cad" / "robot2026_swerve.step"
HALF_FRAME = 0.343        # m: the CAD frame is 686 mm square
MODULES = [f"{end}_{side}" for end in ("front", "back") for side in ("left", "right")]


# A click on a shaft gives its axis either way along it: these hinges point the other way (the front right steer
# down, the back left axle -y, to the right), so the blocks have to sign each joint by its own axis.
FLIPPED = {"steer_front_right", "wheel_back_left"}


def _flip(joint: dict, name: str) -> dict:
    return {**joint, "axis": [-x for x in joint["axis"]]} if name in FLIPPED else joint


def _steer_hinge(piece) -> dict:
    """A hinge about the steer shaft `piece`, as "Pick the axis" takes it from a click on its round side, its axis
    pointing up."""
    from scrimmage.cad.axis import fit_axis
    tv = piece.v[piece.f]
    n = np.cross(tv[:, 1] - tv[:, 0], tv[:, 2] - tv[:, 0])
    area = np.linalg.norm(n, axis=1)
    side = int(np.argmin(np.abs(n[:, 2]) / np.maximum(area, 1e-30) - 1e-6 * area / area.max()))
    point, axis = fit_axis(piece, side, "round")
    axis = [float(x) for x in axis]
    if axis[2] < 0:
        axis = [-x for x in axis]
    return {"kind": "hinge", "anchor": [float(x) for x in point], "axis": axis}


def swerve_edits(src) -> list[tuple[str, dict]]:
    pieces = {p.key: p for p in src.pieces}
    out = [
        ("set_frame", {"confirmed": True}),          # z up, x forward, the floor under the wheels: "Looks right"
        ("set_material", {"pieces": list(pieces), "material": "aluminum"}),
    ]
    for mod in MODULES:
        wheel = [k for k in pieces if f"/wheel_{mod}/" in k]
        out += [
            ("new_body", {"pieces": wheel, "name": f"wheel_{mod}"}),       # the wheel, split off its module
            ("set_joint", {"body": f"module_{mod}", "parent": "frame",
                           "joint": _flip(_steer_hinge(pieces[f"Swerve/module_{mod}/steer_shaft_{mod}"]),
                                          f"steer_{mod}")}),
            ("set_joint", {"body": f"wheel_{mod}", "parent": f"module_{mod}",
                           "joint": _flip(_hinge(pieces, f"Swerve/module_{mod}/wheel_{mod}/tread_{mod}"),
                                          f"wheel_{mod}")}),
            # an MK4i L2's gearing: a Kraken on the wheel at 6.75, a Kraken on the steer at 150/7
            ("set_motor", {"body": f"wheel_{mod}", "settings": {"motor": "KrakenX60", "count": 1, "ratio": 6.75}}),
            ("set_motor", {"body": f"module_{mod}", "settings": {"motor": "KrakenX60", "count": 1,
                                                                  "ratio": 150 / 7}}),
            ("set_collision", {"body": f"wheel_{mod}", "mode": "wheel"}),
        ]
    return out + [
        ("set_collision", {"body": "frame", "mode": "shaped"}),
        ("set_total", {"part": "swerve", "kg": 45.0}),
    ]


def _ids() -> str:
    """PWM channels for the eight motors (a block test drives them with no robot program)."""
    slots = [f"{b}_{mod}_motor" for mod in MODULES for b in ("wheel", "module")]
    return ", ".join(f'{s} = "PWM:{i}"' for i, s in enumerate(slots))


ROBOT = f"""\
[model]
timestep = 0.001
[battery]
nominal_voltage = 12.5
resistance = 0.02
[robot]
start_pose = [3.0, 3.0, 30.0]       # on the plain field, turned so "forward" isn't the field's +x

[[part]]
name = "swerve"
path = "parts/swerve"
ids = {{ {_ids()} }}
"""


@pytest.fixture(scope="module")
def cad_swerve(tmp_path_factory) -> Path:
    """The robot config, with the import's part folder beside it in parts/."""
    folder = tmp_path_factory.mktemp("cad_swerve")
    parts = folder / "parts"
    parts.mkdir()
    problems = [m for m in import_step(STEP, "swerve", parts, swerve_edits) if "coacd" in m or "simple box" in m]
    assert not problems, problems
    cfg = folder / "robot.toml"
    cfg.write_text(ROBOT, encoding="utf-8")
    return cfg


def _world(cfg_path: Path):
    from scrimmage.world import World
    cfg = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
    return World(cfg, cfg_dir=cfg_path.parent), cfg


def test_the_cad_swerve_builds_four_steered_tread_wheels_the_blocks_see_as_a_swerve(cad_swerve):
    """The frame is the root; each module hangs on it on a vertical hinge and its wheel on the module; the floor rule
    makes the four wheels (and only they) treads; and the blocks see a swerve drive on them, its modules at the CAD's
    places, 255 mm from the center each way. The Test tab offers the drive blocks on it, a drive left included."""
    from scrimmage.blocks.drive import drivetrain
    from scrimmage.blocks.palette import palette, problems
    from scrimmage.blocks.program import loads
    from scrimmage.hal_drive import driven_joints

    world, _ = _world(cad_swerve)
    m = world.model
    assert m.body(world.robot_body).name == "swerve.frame"
    assert sorted(m.body(m.geom(n).bodyid[0]).name for n in world.parts.tread_geoms) == sorted(
        f"swerve.wheel_{mod}" for mod in MODULES)
    dt = drivetrain(world, driven_joints(world))
    assert dt is not None and dt.kind == "swerve", dt
    assert sorted(mod.steer for mod in dt.modules) == sorted(f"swerve.module_{mod}" for mod in MODULES)
    places = {mod.steer: mod.pos for mod in dt.modules}
    for mod in MODULES:
        sx = 1 if mod.startswith("front") else -1
        sy = 1 if mod.endswith("left") else -1
        assert places[f"swerve.module_{mod}"] == pytest.approx([sx * 0.255, sy * 0.255], abs=0.002), places
    offered = palette(world, [])
    assert offered["drive"] is True and offered["drive_kind"] == "swerve"
    left = loads('[test]\nrobot = "robot.toml"\n[[block]]\ndo = "drive"\ndirection = "left"\ndistance = 1\n',
                 "t.test.toml")
    assert problems(left, world) == []


def test_the_cad_swerve_passes_inspection_on_its_frame_perimeter_and_weight(cad_swerve):
    """Inspection measures the CAD frame's 686 mm square (108 in, under 2026's 110 in) and weighs the 45 kg import
    less the estimated battery and bumpers, under 2026's 115 lb: no line is over."""
    from scrimmage.inspection.measure import measure
    from scrimmage.inspection.report import inspect_world

    world, cfg = _world(cad_swerve)
    assert measure(world).perimeter == pytest.approx(8 * HALF_FRAME, abs=0.01)
    found = inspect_world(world, cfg, 2026)
    assert {line.key for line in found.lines} >= {"weight", "perimeter"}
    assert found.over == [], [line.warning for line in found.over]


def _block_run(cfg_path: Path, blocks: str):
    """A block test on the CAD swerve, and the robot's (forward, left, yaw degrees) from start to end, in its start
    frame, as tests/test_blocks_drive.py measures the stock drivetrains."""
    from scrimmage.blocks.program import loads
    from scrimmage.blocks.run import TestRun
    from test_blocks_drive import moved

    world, _ = _world(cfg_path)
    r = TestRun(world, loads(f'[test]\nrobot = "robot.toml"\n{blocks}', "t.test.toml")).run()
    assert r.status == "finished", r.outcome
    return moved(world, r)


def test_the_drive_block_drives_the_cad_swerve_its_distance_straight_ahead(cad_swerve):
    """drive forward 0.5 m: 0.5 m ahead within the stock drivetrains' tolerance (8 cm), straight, heading kept."""
    dx, dy, dyaw = _block_run(cad_swerve, '[[block]]\ndo = "drive"\ndirection = "forward"\ndistance = 0.5\n')
    assert dx == pytest.approx(0.5, abs=0.08) and abs(dy) < 0.1 and abs(dyaw) < 5, (dx, dy, dyaw)


def test_the_drive_block_drives_the_cad_swerve_sideways_left_keeping_its_heading(cad_swerve):
    """drive left 0.5 m, which only a swerve can: the modules point left and the robot goes 0.5 m left (8 cm), not
    ahead, its heading kept."""
    dx, dy, dyaw = _block_run(cad_swerve, '[[block]]\ndo = "drive"\ndirection = "left"\ndistance = 0.5\n')
    assert dy == pytest.approx(0.5, abs=0.08) and abs(dx) < 0.1 and abs(dyaw) < 5, (dx, dy, dyaw)


@pytest.mark.parametrize("degrees", [90, -90])
def test_the_turn_block_turns_the_cad_swerve_its_angle_and_holds_it(cad_swerve, degrees):
    """turn 90 degrees either way, then wait 2 s: the modules point along the turn and the robot has turned its angle
    within 3 degrees, as the stock swerve does, within 7 s as the CAD tank drive must."""
    _, _, dyaw = _block_run(cad_swerve, f'[[block]]\ndo = "turn"\ndegrees = {degrees}\ntimeout = 7\n'
                                        '[[block]]\ndo = "wait"\nseconds = 2\n')
    assert dyaw == pytest.approx(degrees, abs=3)
