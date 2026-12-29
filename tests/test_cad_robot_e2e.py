"""End-to-end: a robot built from two CAD files, driven by a robot program.

tests/data/cad/robot2026_drivetrain.step and robot2026_intake.step (made by tests/make_cad_robot.py) are imported the
way a student does it in the Part tab (each edit is one choice there: scrimmage/cad/edits.py's apply_edit), each into
its own part folder. The drivetrain is the robot's root: a CAD frame with a notch, four CAD wheels on hinges (a motor
on each front wheel, the back wheel chained to it), and CAD bumpers marked "It's a bumper" with a gap in front of the
notch. The intake is a CAD roller and tray in the notch. One robot config puts them together, and
examples/robotpy_range (WPILib only: PWM 0/1 drive, 5 intake) drives it in teleop on the intake range: it drives at
the ball, the CAD roller pulls the ball through the bumper gap onto the CAD tray, and it turns.

The drive test needs RobotPy, robotpy-halsim-ws and the lockstep extension (python tools/robotpy_wheels.py lockstep);
every test needs the cad extra (cascadio, trimesh). The Test tab's drive and turn blocks drive the same robot with no
robot program. FreeCAD is only needed to remake the STEP files.
"""

from __future__ import annotations

import asyncio
import math
import tomllib
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("cascadio")
pytest.importorskip("trimesh")

ROOT = Path(__file__).resolve().parents[1]
CAD = ROOT / "tests" / "data" / "cad"
PROGRAM = ROOT / "examples" / "robotpy_range"
HALF_FRAME = 0.343        # m: the CAD frame is 686 mm square
BUMPER = 0.085            # m: the CAD bumpers' thickness


# ------------------------------------------------------------------------------------- the student's Part tab edits

def _round_side(piece) -> int:
    """A triangle on a cylinder's round side (every shaft here turns about y): where a student clicks for "Pick the
    axis"."""
    tv = piece.v[piece.f]
    n = np.cross(tv[:, 1] - tv[:, 0], tv[:, 2] - tv[:, 0])
    area = np.linalg.norm(n, axis=1)
    side = np.abs(n[:, 1]) / np.maximum(area, 1e-30)
    return int(np.argmin(side - 1e-6 * area / area.max()))


def _hinge(pieces: dict, key: str) -> dict:
    """A hinge on the pin, axle or wheel `key`, as "Pick the axis" takes it from a click on its round side, its axis
    pointing +y (left), so a positive voltage turns every one the same way."""
    from scrimmage.cad.axis import fit_axis
    point, axis = fit_axis(pieces[key], _round_side(pieces[key]), "round")
    axis = [float(x) for x in axis]
    if axis[1] < 0:
        axis = [-x for x in axis]
    return {"kind": "hinge", "anchor": [float(x) for x in point], "axis": axis}


def drivetrain_edits(src) -> list[tuple[str, dict]]:
    pieces = {p.key: p for p in src.pieces}
    out = [
        ("set_frame", {"confirmed": True}),          # z up, x forward, the floor under the wheels: "Looks right"
        ("set_material", {"pieces": list(pieces), "material": "aluminum"}),
        ("set_material", {"pieces": [k for k in pieces if "/bumpers/" in k], "material": "plywood"}),
    ]
    for w in ("wheel_left_front", "wheel_left_back", "wheel_right_front", "wheel_right_back"):
        out += [("set_joint", {"body": w, "parent": "frame", "joint": _hinge(pieces, f"Drivetrain/{w}/{w}_tread")}),
                ("set_collision", {"body": w, "mode": "wheel"})]
    for side in ("left", "right"):
        # one two-NEO gearbox a side on the front wheel, a chain to the back wheel; the right side is inverted, as
        # the robot code's right side is
        out += [("set_motor", {"body": f"wheel_{side}_front", "settings": {"motor": "NEO", "count": 2, "ratio": 10.71,
                                                                          "invert": side == "right"}}),
                ("add_coupling", {"a": f"wheel_{side}_front", "b": f"wheel_{side}_back", "ratio": 1.0})]
    return out + [
        ("set_collision", {"body": "frame", "mode": "shaped"}),      # piece by piece: the notch stays open
        ("set_bumper", {"body": "bumpers", "bumper": True}),         # "It's a bumper"
        ("set_collision", {"body": "bumpers", "mode": "shaped"}),    # as shaped: the gap stays open
        ("set_total", {"part": "drivetrain", "kg": 40.0}),
    ]


def intake_edits(src) -> list[tuple[str, dict]]:
    pieces = {p.key: p for p in src.pieces}
    return [
        ("set_frame", {"skip": True, "confirmed": True}),            # "This isn't a whole robot": robot coordinates
        ("set_material", {"pieces": list(pieces), "material": "polycarbonate"}),
        ("set_joint", {"body": "roller", "parent": "intake_frame", "joint": _hinge(pieces, "Intake/roller/roller_axle")}),
        # positive volts turn it about +y: its underside moves back, pulling the ball in
        ("set_motor", {"body": "roller", "settings": {"motor": "NEO", "count": 1, "ratio": 3.0}}),
        ("set_collision", {"body": "roller", "mode": "wheel"}),
        ("set_collision", {"body": "intake_frame", "mode": "shaped"}),
        ("set_total", {"part": "intake", "kg": 2.5}),
    ]


def import_step(step: Path, name: str, parts: Path, edits) -> list[str]:
    """Import `step` as `name` into the folder `parts`, apply the edits, build and write the part folder and the
    import file, as the Part tab does. Returns the edits' and the build's messages."""
    from scrimmage.assembler.part_files import source_text
    from scrimmage.cad.build import build_parts, write_parts
    from scrimmage.cad.edits import apply_edit
    from scrimmage.cad.settings import new_import, write_import
    from scrimmage.cad.source import load_source

    src = load_source(step)
    imp_path = parts / f"{name}.import.toml"
    imp = new_import(src, name, Path(source_text(step, imp_path)), parts)
    messages = []
    for op, args in edits(src):
        imp, msgs = apply_edit(imp, op, args)
        messages += msgs or []
    result = build_parts(imp, src)
    write_parts(result, imp, imp_path)
    write_import(imp, imp_path)
    return messages + [str(m) for m in result.messages]


ROBOT = f"""\
[model]
timestep = 0.001
[battery]
nominal_voltage = 12.5
resistance = 0.02
[lockstep]
step = 0.005
[range]
file = "intake"           # one FUEL on the carpet 1.5 m ahead of the start
start = "facing_ball"
[robot_program]
command = ["{{python}}", "-m", "robotpy", "sim", "--nogui", "--ws-client", "--scrimmage-lockstep"]
cwd = "{PROGRAM.as_posix()}"

[[part]]
name = "drivetrain"
path = "parts/drivetrain"
ids = {{ wheel_left_front_motor = "PWM:0", wheel_right_front_motor = "PWM:1" }}

[[part]]
name = "intake"
path = "parts/intake"
attach = "drivetrain.frame"   # where the CAD has it: drawn in robot coordinates
ids = {{ roller_motor = "PWM:5" }}
"""


@pytest.fixture(scope="module")
def cad_robot(tmp_path_factory) -> Path:
    """The robot config, with the two imports' part folders beside it in parts/."""
    folder = tmp_path_factory.mktemp("cad_robot")
    parts = folder / "parts"
    parts.mkdir()
    for step, name, edits in ((CAD / "robot2026_drivetrain.step", "drivetrain", drivetrain_edits),
                              (CAD / "robot2026_intake.step", "intake", intake_edits)):
        problems = [m for m in import_step(step, name, parts, edits) if "coacd" in m or "simple box" in m]
        assert not problems, problems
    cfg = folder / "robot.toml"
    cfg.write_text(ROBOT, encoding="utf-8")
    return cfg


def test_two_cad_imports_build_one_robot_on_the_cad_drivetrain_with_cad_bumpers(cad_robot):
    """The drivetrain import is the robot's root (it gets the free joint) and the intake hangs on its frame; the
    bumpers' pieces are bumper geoms, so inspection measures the 686 mm frame without them, and the wheels' motors and
    the roller's are bound to the program's PWM channels."""
    import mujoco

    from scrimmage.inspection.measure import measure
    from scrimmage.world import World

    cfg = tomllib.loads(cad_robot.read_text(encoding="utf-8"))
    world = World(cfg, cfg_dir=cad_robot.parent)
    m = world.model
    assert [i.name for i in world.parts.instances] == ["drivetrain", "intake"]
    assert m.body(world.robot_body).name == "drivetrain.frame"
    bodies = {m.body(b).name for b in range(m.nbody)}
    assert {"drivetrain.wheel_left_front", "drivetrain.wheel_right_back", "intake.intake_frame",
            "intake.roller"} <= bodies
    # the five bumper pieces, each touching things as shaped with the bumpers' friction, and the bumpers' look
    bumpers = [m.geom(n) for n in world.parts.bumper_geoms]
    touching = [g for g in bumpers if m.geom_contype[g.id] or m.geom_conaffinity[g.id]]
    assert len(bumpers) == 6 and len(touching) == 5, world.parts.bumper_geoms
    assert all(m.geom_bodyid[g.id] == world.robot_body and g.friction[0] == pytest.approx(0.3) for g in touching)
    measures = measure(world)
    # the frame's outline, 4 x 0.686 m (108 in), within the few mm the tubes' collision meshes add: bumpers left out
    # (with them it would be 4 x 0.856 m)
    assert measures.perimeter == pytest.approx(8 * HALF_FRAME, abs=0.01)
    assert sorted((b.device, b.name) for b in world.motors if b.kind == "PWM") == [
        ("0", "drivetrain.wheel_left_front_motor"), ("1", "drivetrain.wheel_right_front_motor"),
        ("5", "intake.roller_motor")]
    assert mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, "drivetrain.wheel_left_front") >= 0
    # the four CAD wheels rest on the floor, so they are drive wheels' treads (the stock drivetrains' contact); the
    # intake's roller, 14 cm up, is a plain wheel
    assert sorted(m.body(m.geom(n).bodyid[0]).name for n in world.parts.tread_geoms) == [
        f"drivetrain.wheel_{s}_{e}" for s in ("left", "right") for e in ("back", "front")]
    # and the blocks see a tank drive on them, as on a stock drivetrain
    from scrimmage.blocks.drive import drivetrain
    from scrimmage.hal_drive import driven_joints
    dt = drivetrain(world, driven_joints(world))
    assert dt is not None and dt.kind == "tank", dt


def test_the_cad_robot_drives_and_its_cad_intake_takes_a_ball_through_the_bumper_gap(cad_robot):
    """Teleop as the Drive tab's keyboard plays it: W (the left stick's Y, here at -0.6) drives forward and A (button 0,
    the 1 key) runs the intake. The robot drives on its CAD wheels to the ball 1.5 m ahead; the CAD roller pulls the
    ball in through the bumper gap and up onto the CAD tray, 3 cm off the carpet and inside the frame. Then the right
    stick turns it."""
    pytest.importorskip("wpilib")
    pytest.importorskip("halsim_ws")
    pytest.importorskip("scrimmage_lockstep")
    from scrimmage.session import Session

    async def main():
        s = Session(cad_robot, nt=False)
        try:
            st = await s.start()
            assert st["lockstep"]
            s.set_mode("teleop")
            p0 = (await s.advance(0.2))["pose"]
            s.set_joystick(0, axes=[0.0, -0.6, 0.0, 0.0, 0.0, 0.0], buttons=[True, False])
            p1 = (await s.advance(3.0))["pose"]
            heading = math.radians(p1["heading_deg"])
            forward = (p1["x"] - p0["x"]) * math.cos(heading) + (p1["y"] - p0["y"]) * math.sin(heading)
            assert forward > 1.0, (p0, p1)
            # the ball, in the robot's frame (WPILib 2027 field frame and the world's share x and y up to a shift,
            # so take the world's own robot position)
            ball = s.world.test_range.ball_poses()[0][:3]
            rx, ry = s.world.data.xpos[s.world.robot_body][:2]
            dx, dy = ball[0] - rx, ball[1] - ry
            yaw = math.atan2(s.world.data.xmat[s.world.robot_body][3], s.world.data.xmat[s.world.robot_body][0])
            along = dx * math.cos(yaw) + dy * math.sin(yaw)
            across = -dx * math.sin(yaw) + dy * math.cos(yaw)
            assert 0.0 < along < HALF_FRAME + BUMPER and abs(across) < 0.2, (along, across)   # in the notch
            assert ball[2] > 0.1, ball                       # on the tray (its center 0.115 m up), not the carpet
            s.set_joystick(0, axes=[0.0, 0.0, 1.0, 0.0, 0.0, 0.0])     # L: the right stick's X, axis 2
            h = (await s.advance(0.6))["pose"]["heading_deg"]
            assert abs((h - p1["heading_deg"] + 180) % 360 - 180) > 10, (p1, h)
        finally:
            await s.stop()
    asyncio.run(main())


# ------------------------------------------------------------------- the Test tab's drive and turn blocks on it

def _block_run(cad_robot, blocks: str):
    """A block test on the CAD robot (no robot program), and the robot's (forward, left, yaw degrees) from the run's
    start to its end, in its start frame, as tests/test_blocks_drive.py measures the stock drivetrains."""
    from scrimmage.blocks.program import loads
    from scrimmage.blocks.run import TestRun
    from scrimmage.world import World
    from test_blocks_drive import moved

    cfg = tomllib.loads(cad_robot.read_text(encoding="utf-8"))
    world = World(cfg, cfg_dir=cad_robot.parent)
    r = TestRun(world, loads(f'[test]\nrobot = "robot.toml"\n{blocks}', "t.test.toml")).run()
    assert r.status == "finished", r.outcome
    return moved(world, r)


def test_the_drive_block_drives_the_cad_drivetrain_its_distance_straight_ahead(cad_robot):
    """drive forward 0.5 m on the CAD wheels (its tread wheels make it a tank drive: the front wheels' motors, their
    radius and places from the CAD) ends 0.5 m ahead, within the stock drivetrains' tolerance (8 cm), straight."""
    dx, dy, dyaw = _block_run(cad_robot, '[[block]]\ndo = "drive"\ndirection = "forward"\ndistance = 0.5\n')
    assert dx == pytest.approx(0.5, abs=0.08) and abs(dy) < 0.1 and abs(dyaw) < 5, (dx, dy, dyaw)


@pytest.mark.parametrize("degrees", [90, -90])
def test_the_turn_block_turns_the_cad_drivetrain_its_angle_and_holds_it(cad_robot, degrees):
    """turn 90 degrees either way, then wait 2 s: the CAD robot has turned its angle within 3 degrees, as the stock
    tank and swerve drives do (it slows into its angle rather than coasting past). Its wheels scrub hard, so it
    stalls a few degrees short and its stall push (blocks/run.py, TURN_PUSH_V_S) has to carry it in: within 7 s, not
    the default 10, so a push that creeps up on the angle half a degree a stall (it took 10.3 s, and ran out at 87
    degrees on CI) fails here rather than by a hair on a slower or differently rounding machine."""
    _, _, dyaw = _block_run(cad_robot, f'[[block]]\ndo = "turn"\ndegrees = {degrees}\ntimeout = 7\n'
                                       '[[block]]\ndo = "wait"\nseconds = 2\n')
    assert dyaw == pytest.approx(degrees, abs=3)
