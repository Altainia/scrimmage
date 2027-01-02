"""The AprilTag layout of a range (scrimmage/testrange/apriltags.py, spec D5): read from WPILib's JSON, checked against
the range's field, set into its mounts (R6), built as visual-only geoms, listed by `range check` and sent to the live
view."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from range_fixtures import KITBOT, range_2024_with_tags, range_cfg, spares_world  # noqa: E402
from scrimmage.assembler.view import model_view  # noqa: E402
from scrimmage.blocks import palette  # noqa: E402
from scrimmage.movers import movers  # noqa: E402
from scrimmage.protocol import HalState  # noqa: E402
from scrimmage.sensors.runtime import SensorRuntime  # noqa: E402
from scrimmage.sensors.spec import parse_sensors  # noqa: E402
from scrimmage.testrange import apriltags, check  # noqa: E402
from scrimmage.testrange.spec import BUILTIN_RANGES, RangeError, load_range  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RANGE_2026 = BUILTIN_RANGES["2026"]


def tag_json(tags, length=16.54, width=8.07) -> str:
    """Tags as (id, x, y, z) or (id, x, y, z, yaw_deg)."""
    def pose(x, y, z, yaw=0.0):
        h = math.radians(yaw) / 2.0
        return {"translation": {"x": x, "y": y, "z": z},
                "rotation": {"quaternion": {"W": math.cos(h), "X": 0.0, "Y": 0.0, "Z": math.sin(h)}}}
    return json.dumps({"field": {"length": length, "width": width},
                       "tags": [{"ID": t[0], "pose": pose(*t[1:])} for t in tags]})


def range_with(tmp_path, tags=((1, 8.0, 4.0, 1.0), (2, 9.0, 4.0, 1.0)), *, layout=None, size=None, extra="",
               length=16.54, width=8.07, base="2026") -> Path:
    """A copy of the 2026 range with `apriltags` set: a layout JSON of `tags` in tmp_path, or the text `layout`."""
    if layout is None:
        (tmp_path / "tags.json").write_text(tag_json(tags, length, width), encoding="utf-8")
        layout = "tags.json"
    text = BUILTIN_RANGES[base].read_text(encoding="utf-8")
    lines = f'apriltags = "{layout}"\n' + (f"apriltag_size_in = {size}\n" if size is not None else "") + extra
    out = tmp_path / "r.toml"
    out.write_text(text.replace("\n[range]\n", "\n[range]\n" + lines, 1), encoding="utf-8")
    return out


def load(path: Path):
    return load_range(path.name, path.parent)


def test_the_built_in_layouts_are_shipped():
    assert set(apriltags.BUILTIN_LAYOUTS) == {"2024-crescendo", "2026-rebuilt-welded", "2026-rebuilt-andymark"}
    assert all(p.is_file() for p in apriltags.BUILTIN_LAYOUTS.values())
    assert (apriltags.BUILTIN_LAYOUTS["2024-crescendo"].parent / "LICENSE.md").is_file()


def test_2024_layout_reads_and_matches_the_range(tmp_path):
    rng = load(range_2024_with_tags(tmp_path))
    lay = rng.apriltags
    assert lay.name == "2024-crescendo" and len(lay.tags) == 16 and lay.ids == list(range(1, 17))
    assert lay.size == pytest.approx(6.5 * 0.0254)
    t7 = lay.tag(7)
    assert t7.pos == pytest.approx((-0.0381, 5.5479, 1.4511), abs=1e-3)
    assert t7.normal == pytest.approx([1.0, 0.0, 0.0], abs=1e-9)
    speaker_y = next(g for g in rng.goals if g.name == "speaker_blue").pos[1]
    assert speaker_y == pytest.approx(5.5446) and abs(t7.pos[1] - speaker_y) < 0.01
    assert lay.tag(8).pos[1] == pytest.approx(4.9827, abs=1e-3)


def test_2024_mounted_tags_face_the_field(tmp_path):
    """Review Focus 1: tags 7 and 8's centers are 3.8 cm inside the SPEAKER wall obstacle; their drawn squares are in
    front."""
    rng = load(range_2024_with_tags(tmp_path))
    lay = rng.apriltags
    assert 0.0 < lay.tag(7).face[0] <= 0.002 and 0.0 < lay.tag(8).face[0] <= 0.002    # tag 8 on the widened wall
    for i in range(11, 17):     # the stage cores' tags: on or within 2.5 mm of the 6-sided core's faces, drawn on them
        t = lay.tag(i)
        out = np.array(t.face) - np.array(t.pos)
        assert 0.0 <= out @ t.normal <= 0.0025 + apriltags.FACE_CLEARANCE, i
        assert np.allclose(out, (out @ t.normal) * t.normal)
    assert rng.warnings == ()


def _error(tmp_path, **kw) -> str:
    with pytest.raises(RangeError) as e:
        load(range_with(tmp_path, **kw))
    assert "[range]" in str(e.value)
    return str(e.value)


def test_the_layout_checks(tmp_path):
    msg = _error(tmp_path, length=16.541, width=8.211, base="2026")        # a 2024-size layout on a 2026-size range
    assert "16.541" in msg and "8.211" in msg and "16.54" in msg and "8.07" in msg
    (tmp_path / "a").mkdir()
    msg = _error(tmp_path / "a", tags=[(1, 17.0, 4.0, 1.0)])
    assert "tag 1" in msg and "outside" in msg
    (tmp_path / "b").mkdir()
    msg = _error(tmp_path / "b", tags=[(3, 8.0, 4.0, 1.0), (3, 9.0, 4.0, 1.0)])
    assert "tag 3 twice" in msg
    (tmp_path / "c").mkdir()
    assert "no.json" in _error(tmp_path / "c", layout="no.json")
    (tmp_path / "d").mkdir()
    msg = _error(tmp_path / "d", layout="2023")
    assert all(name in msg for name in apriltags.BUILTIN_LAYOUTS)
    (tmp_path / "e").mkdir()
    assert "apriltag_size_in" in _error(tmp_path / "e", size=0)
    (tmp_path / "e2").mkdir()
    assert "apriltag_size_in" in _error(tmp_path / "e2", size="inf")
    (tmp_path / "f").mkdir()
    (tmp_path / "f" / "bad.json").write_text("{not json", encoding="utf-8")
    assert "bad.json" in _error(tmp_path / "f", layout="bad.json")
    (tmp_path / "g").mkdir()
    (tmp_path / "g" / "bad.json").write_text(json.dumps({"field": {"length": 16.54, "width": 8.07}, "tags": [
        {"ID": 4, "pose": {"translation": {"x": 1, "y": 1, "z": 1}}}]}), encoding="utf-8")
    msg = _error(tmp_path / "g", layout="bad.json")
    assert "bad.json" in msg and "tag 4" in msg
    (tmp_path / "h").mkdir()
    (tmp_path / "h" / "bad.json").write_text(json.dumps({"tags": []}), encoding="utf-8")
    assert "field" in _error(tmp_path / "h", layout="bad.json")
    # a tag 0.2 m outside a wall (wall-mounted) is fine
    (tmp_path / "i").mkdir()
    assert len(load(range_with(tmp_path / "i", tags=[(1, -0.2, 4.0, 1.0)])).apriltags.tags) == 1


def test_a_tag_deep_in_a_solid_is_warned_about(tmp_path):
    """A tag 0.2 m inside a box obstacle (facing +x, out of its +x face 0.2 m away) gets one warning."""
    obstacle = ('\n[[obstacle]]\nname = "crate"\npos = [5.0, 4.0, 0.5]\nsize = [1.0, 1.0, 1.0]\n')
    path = range_with(tmp_path, tags=[(1, 5.3, 4.0, 0.5), (2, 9.0, 4.0, 1.0)])
    path.write_text(path.read_text(encoding="utf-8") + obstacle, encoding="utf-8")
    rng = load(path)
    from scrimmage.checks import shown
    warned = [shown(w) for w in rng.warnings if "tag" in shown(w)]
    assert len(warned) == 1 and "tag 1" in warned[0] and "crate" in warned[0]


def test_the_2026_layouts_fit_the_2026_field(tmp_path):
    for i, name in enumerate(("2026-rebuilt-welded", "2026-rebuilt-andymark")):
        (tmp_path / str(i)).mkdir()
        rng = load(range_with(tmp_path / str(i), layout=name))
        assert len(rng.apriltags.tags) == 32 and rng.apriltags.name == name


def test_tags_add_no_contacts_and_no_readings(tmp_path):
    base = range_cfg(range={"file": str(range_with(tmp_path)), "floor_balls": False})
    plain = range_cfg(range={"file": str(RANGE_2026), "floor_balls": False})
    w, w0 = spares_world(base), spares_world(plain)
    m = w.model
    cells = {tid: len(apriltags.white_cells(tid)) for tid in (1, 2)}
    assert all(cells.values())
    for name in ("apriltag.1", "apriltag.1.border", "apriltag.2", "apriltag.2.border",
                 *(f"apriltag.{tid}.cell.{k}" for tid, count in cells.items() for k in range(count))):
        g = m.geom(name)
        assert int(g.contype[0]) == 0 and int(g.conaffinity[0]) == 0 and int(g.group[0]) == 1
    assert m.ngeom == w0.model.ngeom + 4 + sum(cells.values())

    from test_sensors import attach, body_dir, body_point, step    # noqa: E402
    reads = []
    for world in (w, w0):
        # a sensor 0.5 m before the tag at (8, 4, 1) points at it; something farther along (the red hub) is what it reads
        sensor = {"name": "s", "kind": "distance", "body": "drive.chassis", "sees": "anything", "max_range": 20.0,
                  "at": body_point(world, "drive.chassis", [7.5, 4.0, 1.0]),
                  "toward": body_dir(world, "drive.chassis", [1.0, 0.0, 0.0])}
        attach(world, sensor)
        step(world)
        reads.append(world.sensors.reading("s").distance)
    assert reads[0] == pytest.approx(reads[1]) and reads[0] > 2.0, "the tags 0.5 and 1.5 m ahead are looked through"

    rng = load(range_with(tmp_path))
    assert any("2 AprilTags" in line for line in check.summary("r.toml", rng))
    assert not [n for n in palette._targets(w, set()) if n.startswith("apriltag.")]
    # a tag's drawing (its many geoms) isn't something to move, and so no live view mover either
    assert not [n for n in w.movable_objects() if n.startswith("apriltag.")]
    assert not [mv for mv in movers(w) if mv.name.startswith("apriltag.")]
    assert any(n.startswith("wall_") for n in palette._targets(w, set()))


def test_the_view_labels_tags(tmp_path):
    w = spares_world(range_cfg(range={"file": str(range_with(tmp_path)), "floor_balls": False}))
    view = model_view(w, include_world=True)
    assert [t["id"] for t in view["apriltags"]] == [1, 2]
    t = view["apriltags"][0]
    assert t["face"] == pytest.approx([8.0, 4.0, 1.0])
    assert t["quat"] == [1.0, 0.0, 0.0, 0.0] and t["size"] == pytest.approx(0.1651)
    assert model_view(spares_world(range_cfg()), include_world=True)["apriltags"] == []


def test_the_docs_two_tag_example_loads(tmp_path):
    import re
    doc = (ROOT / "docs" / "reference" / "range-file.md").read_text(encoding="utf-8")
    block = re.search(r"### AprilTags.*?```json\n(.*?)```", doc, re.S).group(1)
    (tmp_path / "practice-tags.json").write_text(block, encoding="utf-8")
    rng = load(range_with(tmp_path, layout="practice-tags.json"))
    assert rng.apriltags.ids == [1, 2]
    assert rng.apriltags.tag(1).normal == pytest.approx([1, 0, 0]) and rng.apriltags.tag(2).normal == pytest.approx([-1, 0, 0])
    assert rng.apriltags.tag(1).face == pytest.approx(rng.apriltags.tag(1).pos)    # above the 0.5 m wall: not inside it
    # the same two tags in WPILib 2027's form, the next json block: the same places and normals
    block27 = re.search(r"### AprilTags.*?```json\n.*?```.*?```json\n(.*?)```", doc, re.S).group(1)
    assert '"field-tags"' in block27
    (tmp_path / "b").mkdir()
    (tmp_path / "b" / "practice-tags.json").write_text(block27, encoding="utf-8")
    rng27 = load(range_with(tmp_path / "b", layout="practice-tags.json"))
    for t in rng.apriltags.tags:
        got = rng27.apriltags.tag(t.id)
        assert got.pos == pytest.approx(t.pos, abs=1e-9) and got.normal == pytest.approx(t.normal, abs=1e-9)


def _with_crate(tmp_path, tags, rpy="[0.0, 0.0, 0.0]"):
    path = range_with(tmp_path, tags=tags)
    path.write_text(path.read_text(encoding="utf-8") + f'\n[[obstacle]]\nname = "crate"\npos = [5.0, 4.0, 0.5]\n'
                    f"size = [1.0, 1.0, 1.0]\nrpy_deg = {rpy}\n", encoding="utf-8")
    return load(path)


def _tag_warnings(rng):
    from scrimmage.checks import shown
    return [shown(w) for w in rng.warnings if "tag" in shown(w)]


def test_a_tag_in_a_yawed_box_is_pushed_out_of_its_face(tmp_path):
    """The depth is measured in the box's own frame: a crate turned 30 degrees, a tag 5 cm inside its +x face."""
    n = np.array([math.cos(math.radians(30)), math.sin(math.radians(30)), 0.0])
    center = np.array([5.0, 4.0, 0.5])
    p = center + n * 0.45
    rng = _with_crate(tmp_path, [(1, *p, 30.0)], rpy="[0.0, 0.0, 30.0]")
    t = rng.apriltags.tag(1)
    assert t.normal == pytest.approx(n)
    assert (np.array(t.face) - center) @ n == pytest.approx(0.501)
    assert _tag_warnings(rng) == []


def test_the_mount_depth_boundary(tmp_path):
    """0.09 m inside a solid: pushed out, no warning. 0.11 m inside: left where it is, and warned about."""
    rng = _with_crate(tmp_path, [(1, 5.41, 4.0, 0.5)])
    assert rng.apriltags.tag(1).face[0] == pytest.approx(5.501) and _tag_warnings(rng) == []
    (tmp_path / "deep").mkdir()
    rng = _with_crate(tmp_path / "deep", [(1, 5.39, 4.0, 0.5)])
    assert rng.apriltags.tag(1).face == pytest.approx((5.39, 4.0, 0.5))
    assert len(_tag_warnings(rng)) == 1


def test_a_tag_on_a_face_is_drawn_out_of_it(tmp_path):
    """Issue 433: a tag whose center is on a crate's +x face, or a hair (0.3 mm) in front of it, is drawn FACE_CLEARANCE
    out of the face, not in it; one 1 mm in front is left where it is."""
    for k, x in enumerate((5.5, 5.5003)):
        (tmp_path / str(k)).mkdir()
        assert _with_crate(tmp_path / str(k), [(1, x, 4.0, 0.5)]).apriltags.tag(1).face[0] == pytest.approx(5.501)
    (tmp_path / "out").mkdir()
    assert _with_crate(tmp_path / "out", [(1, 5.501, 4.0, 0.5)]).apriltags.tag(1).face[0] == pytest.approx(5.501)
    (tmp_path / "beside").mkdir()      # in front of the face's plane, beside the crate: not on it
    assert _with_crate(tmp_path / "beside", [(1, 5.5003, 5.0, 0.5)]).apriltags.tag(1).face[0] == pytest.approx(5.5003)


def test_a_tag_behind_a_perimeter_wall_is_not_warned_about(tmp_path):
    """Tag 1 faces +y from inside the blue wall, farther in (along its normal) than MOUNT_DEPTH: no warning."""
    rng = load(range_with(tmp_path, tags=[(1, -0.05, 4.0, 0.2, 90.0)]))
    assert _tag_warnings(rng) == []


def test_a_size_without_a_layout_is_warned_about(tmp_path):
    path = range_with(tmp_path, layout="x.json", size=5)
    path.write_text(path.read_text(encoding="utf-8").replace('apriltags = "x.json"\n', ""), encoding="utf-8")
    rng = load(path)
    assert rng.apriltags is None
    from scrimmage.checks import shown
    assert [w for w in map(shown, rng.warnings) if "apriltag_size_in" in w and "[range]" in w]


# tag36h11 IDs 0 and 7 as AprilRobotics' reference images draw them (apriltag-imgs, tag36h11/tag36_11_00000.png and
# tag36_11_00007.png, 10 x 10 pixels, top row first, as seen from the front): # black, . white. Typed from the images,
# not made from scrimmage's table, so the table, its bit order and the drawing's turn and mirror are all checked.
REFERENCE = {
    0: ("..........", ".########.", ".#..#.#.#.", ".##...#.#.", ".##..####.", ".#.#.####.", ".##.#..##.",
        ".####.###.", ".########.", ".........."),
    7: ("..........", ".########.", ".####.###.", ".####..##.", ".##.#.###.", ".#.#...##.", ".####...#.",
        ".##.#.###.", ".########.", ".........."),
}


def _drawn(world, layout, tag) -> list[str]:
    """What a look straight at `tag` sees at each of its 10 x 10 cells' centers, top row first: the frontmost of the
    tag's geoms (`apriltag.<id>` and `apriltag.<id>.*`) there, # for black and . for white. Seen from the front, the
    tag's +y is to the right and +z up (its +x, the normal, points at the viewer)."""
    m = world.model
    names = [mujoco_name(m, g) for g in range(m.ngeom)]
    mine = [g for g, n in enumerate(names) if n == f"apriltag.{tag.id}" or n.startswith(f"apriltag.{tag.id}.")]
    rot = np.column_stack([apriltags._rotate(tag.quat, axis) for axis in ((1, 0, 0), (0, 1, 0), (0, 0, 1))])
    cell = layout.size / 8.0
    rows = []
    for r in range(10):
        row = ""
        for c in range(10):
            p = np.asarray(tag.face) + rot @ np.array([0.0, (c - 4.5) * cell, (4.5 - r) * cell])
            best = None
            for g in mine:
                gr = _geom_rot(m, g)
                local = gr.T @ (p - m.geom_pos[g])
                half = m.geom_size[g]
                if abs(local[1]) <= half[1] and abs(local[2]) <= half[2]:
                    front = float(np.asarray(tag.normal) @ (m.geom_pos[g] + gr @ np.array([half[0], 0, 0])))
                    if best is None or front > best[0]:
                        best = (front, g)
            assert best is not None, f"nothing drawn at row {r}, column {c}"
            row += "#" if m.geom_rgba[best[1]][0] < 0.5 else "."
        rows.append(row)
    return rows


def mujoco_name(m, g) -> str:
    import mujoco
    return mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, g) or ""


def _geom_rot(m, g) -> np.ndarray:
    import mujoco
    out = np.zeros(9)
    mujoco.mju_quat2Mat(out, m.geom_quat[g])
    return out.reshape(3, 3)


def test_a_tag_is_drawn_with_its_tag36h11_pattern(tmp_path):
    """Tag 0 facing +x and tag 7 turned to face +y are drawn cell for cell as the reference images show them."""
    w = spares_world(range_cfg(range={"file": str(range_with(tmp_path, tags=((0, 8.0, 4.0, 1.0),
                                                                             (7, 9.0, 4.0, 1.0, 90.0)))),
                                      "floor_balls": False}))
    layout = w.test_range.range.apriltags
    for tid in (0, 7):
        assert _drawn(w, layout, layout.tag(tid)) == list(REFERENCE[tid]), f"tag {tid}"


def test_the_pattern_table_is_tag36h11():
    """The embedded table: 587 codes, and each ID's cells (pattern()) match the reference images."""
    from scrimmage.testrange import tag36h11
    assert len(tag36h11.CODES) == 587 and len(set(tag36h11.CODES)) == 587
    for tid, rows in REFERENCE.items():
        inner = [row[1:9] for row in rows[1:9]]
        assert ["".join("." if v else "#" for v in row) for row in tag36h11.pattern(tid)] == inner
    assert tag36h11.pattern(587) is None and tag36h11.pattern(-1) is None


def test_the_pattern_is_read_by_an_apriltag_detector():
    """WPILib's AprilTag detector (the apriltag library robot code uses) reads each drawn pattern as its own ID, upright:
    the detection's first corner is the tag's bottom left."""
    robotpy_apriltag = pytest.importorskip("robotpy_apriltag")
    from scrimmage.testrange import tag36h11
    det = robotpy_apriltag.AprilTagDetector()
    assert det.add_family("tag36h11")
    px = 20
    for tid in (0, 1, 7, 16, 32, 586):
        grid = np.full((14, 14), 255, np.uint8)        # 2 more white cells around the 10 x 10 tag
        grid[3:11, 3:11] = [[255 if v else 0 for v in row] for row in tag36h11.pattern(tid)]
        img = np.ascontiguousarray(np.kron(grid, np.ones((px, px), np.uint8)))
        found = det.detect(img)
        assert [d.get_id() for d in found] == [tid]
        corner = found[0].get_corner(0)
        assert corner.x < img.shape[1] / 2 and corner.y > img.shape[0] / 2, (tid, corner.x, corner.y)


# WPILib 2027 replaced AprilTagFieldLayout with its `fields` library (org.wpilib.fields.Field): a field JSON with
# `field-dimensions` and `field-tags`, its poses from the field's center, +x toward the blue wall (allwpilib
# fields/README.md). The README's migration from the old blue-wall corner frame, typed here from it rather than taken
# from scrimmage's fieldframe, so the reader is checked against WPILib's own rule.
def wpilib_2027_field(layout_2026: dict) -> dict:
    length, width = layout_2026["field"]["length"], layout_2026["field"]["width"]
    tags = []
    for t in layout_2026["tags"]:
        tr, q = t["pose"]["translation"], t["pose"]["rotation"]["quaternion"]
        tags.append({"ID": t["ID"], "pose": {
            "translation": {"x": length / 2 - tr["x"], "y": width / 2 - tr["y"], "z": tr["z"]},
            "rotation": {"quaternion": {"W": -q["Z"], "X": -q["Y"], "Y": q["X"], "Z": q["W"]}}}})
    return {"name": "test field", "season": "2024", "game": "test", "program": "frc",
            "field-dimensions": {"length": length, "width": width}, "field-tags": tags}


def range_2024_with_layout(tmp_path, layout: dict | str) -> Path:
    """The built-in 2024 range copied into tmp_path with its apriltags a file holding `layout` (a dict or JSON)."""
    (tmp_path / "field.json").write_text(layout if isinstance(layout, str) else json.dumps(layout), encoding="utf-8")
    text = BUILTIN_RANGES["2024"].read_text(encoding="utf-8")
    assert 'apriltags = "2024-crescendo"' in text
    out = tmp_path / "r.toml"
    out.write_text(text.replace('apriltags = "2024-crescendo"', 'apriltags = "field.json"', 1), encoding="utf-8")
    return out


def _same_rotation(a, b):
    """Unit quaternions a and b turn alike (q and -q are one rotation)."""
    a, b = np.asarray(a), np.asarray(b)
    return min(np.abs(a - b).max(), np.abs(a + b).max()) < 1e-9


def test_a_wpilib_2027_layout_gives_the_same_tags_as_the_2026_one(tmp_path):
    shipped = json.loads(apriltags.BUILTIN_LAYOUTS["2024-crescendo"].read_text(encoding="utf-8"))
    ref = load_range("2024", ROOT).apriltags
    lay = load(range_2024_with_layout(tmp_path, wpilib_2027_field(shipped))).apriltags
    assert lay.name == "field" and lay.ids == ref.ids and (lay.length, lay.width) == (ref.length, ref.width)
    for t in ref.tags:
        got = lay.tag(t.id)
        assert got.pos == pytest.approx(t.pos, abs=1e-9)
        assert got.face == pytest.approx(t.face, abs=1e-9)
        assert _same_rotation(got.quat, t.quat)
        assert got.normal == pytest.approx(t.normal, abs=1e-9)


# Tags 1, 7 and 14 as WPILib 2027 ships them: fields-java 2027.1-1.0-beta, org/wpilib/fields/frc/2024-crescendo.json.
WPILIB_2027_CRESCENDO = {
    1: ((-6.808971999999997, 3.8596280000000003, 1.355852), (-0.8660254037844386, -0.0, 0.0, 0.5000000000000001)),
    7: ((8.3086, -1.4423679999999992, 1.4511020000000001), (-0.0, -0.0, 0.0, 1.0)),
    14: ((2.949708, 0.00035200000000035203, 1.3208), (-0.0, -0.0, 0.0, 1.0)),
}


def test_wpilib_2027s_own_crescendo_tags_land_where_the_2026_layout_puts_them(tmp_path):
    field = {"name": "2024 FRC Crescendo", "season": "2024", "game": "Crescendo", "program": "frc",
             "field-image": {"path": "2024-crescendo.png", "top": 80, "left": 151, "bottom": 1477, "right": 2962},
             "field-dimensions": {"length": 16.541, "width": 8.211},
             "field-tags": [{"ID": i, "pose": {"translation": dict(zip("xyz", p)),
                                               "rotation": {"quaternion": dict(zip("WXYZ", q))}}}
                            for i, (p, q) in WPILIB_2027_CRESCENDO.items()]}
    ref = load_range("2024", ROOT).apriltags
    lay = load(range_2024_with_layout(tmp_path, field)).apriltags
    assert lay.ids == [1, 7, 14]
    for i in lay.ids:
        assert lay.tag(i).pos == pytest.approx(ref.tag(i).pos, abs=1e-5)
        assert lay.tag(i).normal == pytest.approx(ref.tag(i).normal, abs=1e-9)
    assert lay.tag(7).normal == pytest.approx([1.0, 0.0, 0.0], abs=1e-9)    # the world's: facing the red wall


def test_a_wpilib_2027_layout_is_checked_in_its_own_frame(tmp_path):
    def field(at, length=16.541, width=8.211, **extra):
        return {"field-dimensions": {"length": length, "width": width}, **extra,
                "field-tags": [{"ID": i, "pose": {"translation": {"x": x, "y": y, "z": 1.0},
                                                  "rotation": {"quaternion": {"W": 1.0, "X": 0, "Y": 0, "Z": 0}}}}
                               for i, x, y in at]}

    def error(sub, layout) -> str:
        (tmp_path / sub).mkdir()
        with pytest.raises(RangeError) as e:
            load(range_2024_with_layout(tmp_path / sub, layout))
        assert "[range]" in str(e.value)
        return str(e.value)

    # near each wall and corner of the field, in the centered frame: all inside (the corner frame's check refused these)
    (tmp_path / "ok").mkdir()
    corners = [(1, -8.2, -4.0), (2, 8.2, 4.0), (3, -8.2, 4.0), (4, 8.2, -4.0), (5, 0.0, 0.0)]
    assert len(load(range_2024_with_layout(tmp_path / "ok", field(corners))).apriltags.tags) == 5
    msg = error("out", field([(6, 8.9, 0.0)]))       # 0.63 m past the blue wall
    assert "tag 6" in msg and "outside" in msg and "8.9" in msg
    msg = error("size", field([(1, 0.0, 0.0)], length=16.54, width=8.07))
    assert "16.54" in msg and "8.07" in msg and "16.541" in msg
    msg = error("both", field([(1, 0.0, 0.0)], field={"length": 16.541, "width": 8.211}, tags=[]))
    assert "field-tags" in msg and "tags" in msg
    msg = error("neither", {"name": "x"})
    assert "field-tags" in msg and "'tags'" in msg
    msg = error("no-size", {"field-tags": []})
    assert "field-dimensions" in msg


COVER_REACH = 0.3   # m: choice: a solid or drawing this close in front of a tag's face is in a camera's way
COVER_GRID = 11     # rays across each side of the tag's square, its white margin included


def _covers(w, layout) -> dict[int, set[str]]:
    """For each tag, the geoms other than its own drawing that a ray from its face out along its normal, at any of
    COVER_GRID x COVER_GRID points across its square (the white margin included), meets within COVER_REACH (a ray
    from inside a geom meets it too). The robot and the game pieces are left out: they move."""
    import mujoco
    m, d = w.model, w.data
    robot = int(m.body_rootid[w.robot_body])
    names = [mujoco_name(m, g) for g in range(m.ngeom)]
    bodies = [mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_BODY, int(m.body_rootid[m.geom_bodyid[g]])) or ""
              for g in range(m.ngeom)]
    moving = [int(m.body_rootid[m.geom_bodyid[g]]) == robot or bodies[g].startswith(("ball.", "soft."))
              for g in range(m.ngeom)]
    gid = np.zeros(1, np.int32)
    half = layout.size * apriltags.BORDER_RATIO / 2.0 - 0.001
    out: dict[int, set[str]] = {}
    for t in layout.tags:
        n, q = t.normal, t.quat
        right, up = apriltags._rotate(q, (0.0, 1.0, 0.0)), apriltags._rotate(q, (0.0, 0.0, 1.0))
        own = (f"apriltag.{t.id}", f"apriltag.{t.id}.")
        hit: set[str] = set()
        for a in np.linspace(-half, half, COVER_GRID):
            for b in np.linspace(-half, half, COVER_GRID):
                p, gone = np.array(t.face, float) + a * right + b * up, 0.0
                while gone < COVER_REACH:
                    s = mujoco.mj_ray(m, d, p, n, None, 1, -1, gid)
                    if s < 0 or gone + s > COVER_REACH:
                        break
                    g = int(gid[0])
                    if not (names[g] == own[0] or names[g].startswith(own[1]) or moving[g]):
                        hit.add(names[g] or f"geom {g}")
                    step = s + 1e-4
                    p, gone = p + step * n, gone + step
        if hit:
            out[t.id] = hit
    return out


@pytest.mark.parametrize("name", sorted(n for n, p in BUILTIN_RANGES.items()
                                        if "\napriltags = " in p.read_text(encoding="utf-8")))
def test_no_shipped_ranges_geometry_covers_a_tag(name):
    """Issue 433: on every shipped range with tags, nothing but a tag's own drawing lies in front of its face within
    its square (the white margin included) and COVER_REACH, so a picture shows the whole tag to a detector."""
    w = spares_world(range_cfg(range={"file": name, "floor_balls": False}))
    layout = w.test_range.range.apriltags
    assert layout is not None and layout.tags
    assert _covers(w, layout) == {}


def test_the_cover_check_sees_a_box_in_front_of_a_tag(tmp_path):
    """The check itself: a thin box 5 cm in front of half of tag 1, and one the tag's center lies in (deeper than a
    mount), are both found; tag 2, clear, isn't listed."""
    extra = ('\n[[obstacle]]\nname = "board"\npos = [8.05, 4.05, 1.0]\nsize = [0.01, 0.1, 0.1]\n'
             '\n[[obstacle]]\nname = "crate"\npos = [8.0, 4.0, 2.0]\nsize = [1.0, 1.0, 1.0]\n')
    path = range_with(tmp_path, tags=((1, 8.0, 4.0, 1.0), (2, 9.0, 4.0, 1.0), (3, 8.3, 4.0, 2.0)))
    path.write_text(path.read_text(encoding="utf-8") + extra, encoding="utf-8")
    w = spares_world(range_cfg(range={"file": str(path), "floor_balls": False}))
    assert _covers(w, w.test_range.range.apriltags) == {1: {"board.box"}, 3: {"crate.box"}}


def test_wpilibs_detector_reads_every_2024_tag_off_a_picture():
    """Issue 433: a 640 x 480 picture 1.2 m in front of each 2024 tag (the app's free view) has the tag read by WPILib's
    AprilTag detector as its own ID (before the fix, tags 3, 8, 11, 12, 15 and 16 were partly covered and not read)."""
    robotpy_apriltag = pytest.importorskip("robotpy_apriltag")
    from scrimmage import fieldframe
    from scrimmage.render import Renderer, RenderUnavailable
    w = spares_world(range_cfg(range={"file": "2024", "floor_balls": False}))
    size = fieldframe.field_size(w)
    det = robotpy_apriltag.AprilTagDetector()
    assert det.add_family("tag36h11")
    r = Renderer(w)
    missed = []
    try:
        for t in w.test_range.range.apriltags.tags:
            n = t.normal
            camera = {"lookat": [*fieldframe.point_to_field(t.face[0], t.face[1], size), t.face[2]], "distance": 1.2,
                      "azimuth": fieldframe.heading_to_field(math.degrees(math.atan2(-n[1], -n[0]))),
                      "elevation": -5.0}
            try:
                img = r.render("free", width=640, height=480, camera=camera)
            except RenderUnavailable as e:
                pytest.skip(str(e))
            gray = np.ascontiguousarray((img @ [0.299, 0.587, 0.114]).astype(np.uint8))
            if t.id not in [d.get_id() for d in det.detect(gray)]:
                missed.append(t.id)
    finally:
        r.close()
    assert missed == []
