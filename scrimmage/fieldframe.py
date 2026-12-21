"""The WPILib 2027 field frame, which people and robot programs see, against the world's frame.

Scrimmage's MuJoCo world keeps the 2026 corner frame: the origin at the blue alliance wall's right corner, +x toward
the red wall. WPILib 2027 puts the origin at the field's center with the frame turned 180 degrees:
    x27 = L/2 - x,  y27 = W/2 - y,  heading27 = heading + 180 deg
(L, W the loaded field's length and width). Every place a field position crosses between the world and a person or a
robot program converts here; the guard test (tests/test_fieldframe_guard.py) lists those places.
"""
from __future__ import annotations

from pathlib import Path

from .parts.field import FIELD_LENGTH, FIELD_WIDTH

Size = tuple[float, float]
DEFAULT_SIZE: Size = (FIELD_LENGTH, FIELD_WIDTH)


def _norm(deg: float) -> float:
    """A heading in (-180, 180]."""
    d = (float(deg) + 180.0) % 360.0 - 180.0
    return 180.0 if d == -180.0 else d


def heading_to_field(deg: float) -> float:
    return _norm(deg + 180.0)


def heading_to_world(deg: float) -> float:
    return _norm(deg + 180.0)


def point_to_field(x: float, y: float, size: Size) -> tuple[float, float]:
    return size[0] / 2 - float(x), size[1] / 2 - float(y)


def point_to_world(x: float, y: float, size: Size) -> tuple[float, float]:
    return size[0] / 2 - float(x), size[1] / 2 - float(y)


def vector_to_field(vx: float, vy: float) -> tuple[float, float]:
    """A direction or velocity (no origin): turned 180 degrees."""
    return -float(vx), -float(vy)


vector_to_world = vector_to_field


def to_field(x: float, y: float, heading_deg: float, size: Size) -> tuple[float, float, float]:
    """A world pose (x, y, heading in degrees) in the field frame."""
    return (*point_to_field(x, y, size), heading_to_field(heading_deg))


def to_world(x: float, y: float, heading_deg: float, size: Size) -> tuple[float, float, float]:
    """A field-frame pose (x, y, heading in degrees) in the world frame."""
    return (*point_to_world(x, y, size), heading_to_world(heading_deg))


def quat_to_field(w: float, x: float, y: float, z: float) -> tuple[float, float, float, float]:
    """An orientation (w, x, y, z) turned 180 degrees about z: the 180-degree quaternion (0, 0, 0, 1) times it."""
    return -float(z), -float(y), float(x), float(w)


def quat_to_world(w: float, x: float, y: float, z: float) -> tuple[float, float, float, float]:
    """quat_to_field's inverse: (0, 0, 0, -1) times it, the same rotation."""
    return float(z), float(y), -float(x), -float(w)


def size_of_range(rng) -> Size:
    """A testrange Range's field size, or the default field's for None."""
    if rng is None:
        return DEFAULT_SIZE
    return float(rng.field_length), float(rng.field_width)


def field_size(world) -> Size:
    """The loaded world's field size: its range's field, else the default field (hand-written models included)."""
    parts = getattr(world, "parts", None)
    return size_of_range(getattr(parts, "range", None) if parts is not None else None)


def size_for_config(cfg: dict, cfg_dir: Path | None) -> Size:
    """The field size a config's [range] gives, read without building it; the default field's without one."""
    sec = cfg.get("range")
    ref = sec.get("file") if isinstance(sec, dict) else None
    if not isinstance(ref, str):
        return DEFAULT_SIZE
    from .testrange.spec import field_size_of
    return field_size_of(ref, Path(cfg_dir) if cfg_dir is not None else Path("."))
