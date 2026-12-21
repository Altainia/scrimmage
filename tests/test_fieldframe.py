"""scrimmage/fieldframe.py: the WPILib 2027 field frame (center origin, turned 180 degrees) against the world's
2026 corner frame."""
import math
from types import SimpleNamespace

import pytest

from scrimmage import fieldframe as ff

DEFAULT = (16.54, 8.07)
FIELD_2024 = (16.541, 8.211)


def _close(a, b):
    assert len(a) == len(b)
    for u, v in zip(a, b):
        assert u == pytest.approx(v, abs=1e-9)


def test_world_corner_is_field_far_corner():
    _close(ff.to_field(0.0, 0.0, 0.0, DEFAULT), (8.27, 4.035, 180.0))


def test_world_center_is_field_origin():
    _close(ff.to_field(8.27, 4.035, 90.0, DEFAULT), (0.0, 0.0, -90.0))


def test_heading_normalized_to_half_open_range():
    assert ff.heading_to_field(0.0) == 180.0
    assert ff.heading_to_field(180.0) == 0.0
    assert ff.heading_to_field(-90.0) == 90.0
    assert ff.heading_to_world(181.0) == pytest.approx(1.0)


@pytest.mark.parametrize("size", [DEFAULT, FIELD_2024])
@pytest.mark.parametrize("pose", [(2.0, 4.035, 0.0), (0.0, 0.0, 179.0), (15.0, 1.0, -45.0), (8.0, 7.9, 180.0)])
def test_round_trip(pose, size):
    _close(ff.to_world(*ff.to_field(*pose, size), size), pose)
    _close(ff.to_field(*ff.to_world(*pose, size), size), pose)


def test_points_and_vectors():
    _close(ff.point_to_field(2.0, 1.0, DEFAULT), (6.27, 3.035))
    _close(ff.point_to_world(6.27, 3.035, DEFAULT), (2.0, 1.0))
    _close(ff.vector_to_field(1.5, -2.0), (-1.5, 2.0))
    _close(ff.vector_to_world(1.5, -2.0), (-1.5, 2.0))


def _yaw(q):
    w, x, y, z = q
    return math.degrees(math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))


def test_quaternion_turns_180_about_z():
    assert abs(_yaw(ff.quat_to_field(1.0, 0.0, 0.0, 0.0))) == pytest.approx(180.0)
    h = math.radians(30) / 2
    assert _yaw(ff.quat_to_field(math.cos(h), 0.0, 0.0, math.sin(h))) == pytest.approx(-150.0)
    tilted = (math.cos(0.2), math.sin(0.2), 0.0, 0.0)       # rolled about x: the roll axis turns with the frame
    w, x, y, z = ff.quat_to_field(*tilted)
    assert (w, z) == pytest.approx((0.0, math.cos(0.2)))
    assert (x, y) == pytest.approx((0.0, math.sin(0.2)))
    assert ff.quat_to_world(*ff.quat_to_field(*tilted)) == pytest.approx(tilted)


def test_field_size_of_a_world():
    assert ff.field_size(SimpleNamespace(parts=None)) == DEFAULT
    assert ff.field_size(SimpleNamespace(parts=SimpleNamespace(range=None))) == DEFAULT
    rng = SimpleNamespace(field_length=16.541, field_width=8.211)
    assert ff.field_size(SimpleNamespace(parts=SimpleNamespace(range=rng))) == FIELD_2024


def test_size_of_range():
    assert ff.size_of_range(None) == DEFAULT
    assert ff.size_of_range(SimpleNamespace(field_length=1.0, field_width=2.0)) == (1.0, 2.0)


def test_size_for_config_reads_the_range(tmp_path):
    assert ff.size_for_config({}, tmp_path) == DEFAULT
    assert ff.size_for_config({"range": {"file": "2024"}}, tmp_path) == FIELD_2024
    assert ff.size_for_config({"range": {"file": "2022-hangar"}}, tmp_path) == DEFAULT
