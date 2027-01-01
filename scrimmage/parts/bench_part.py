"""A Bench idea as a robot part (`[[part]] bench = "<idea>.toml"`, docs/reference/parts.md "Bench ideas").

The idea's shapes, shafts and springy bars are built by the Bench's own builder (bench/build.py add_idea) under the
part's `frame` body when parts/assemble.py fills the part's spec; this module makes the small Part that carries
them: the frame body and its weight, a motor slot per motorized shaft (named by the shaft), the shafts' couplings,
and a warning for each Bench key the robot leaves out. The range's ball must be the idea's (check_ball)."""
from __future__ import annotations

import math

from ..checks import worded
from ..i18n import t
from .model import Body, Coupling, MotorSlot, Part, PartError

DEFAULT_MASS = 1.0   # kg: the frame body's weight when the part gives no `mass` (the idea file has none)
# the Bench's controller and battery keys of a shaft: the robot code drives the motor instead
DROPPED = ("target_rps", "voltage", "kP", "kS", "kV", "stator_limit", "supply_limit")
BALL_KEYS = ("diameter", "mass", "stiffness_n", "stiffness_exponent", "restitution", "inertia_factor")


def part_from_bench(bench, name: str, mass: float | None) -> Part:
    """The Part for idea `bench` (a parsed bench/spec.py Bench) named `name`; `mass` is the part's `mass` key."""
    warnings: list[str] = []
    if mass is None:
        warnings.append(worded(lambda: t(
            "its weight isn't known, so the idea counts as {kg} kg; give the part {mass_setting}",
            kg=f"{DEFAULT_MASS:g}", mass_setting="mass = <kg>")))
    motors, couplings = [], []
    for sname, sh in bench.shafts.items():
        if sh.motor is not None:
            motors.append(MotorSlot(slot=sname, joint=sname, motor=sh.motor, count=sh.count, gearing=sh.gearing))
        for key in DROPPED:
            if getattr(sh, key) not in (None, 0, 0.0):
                warnings.append(worded(lambda key=key, sname=sname: t(
                    "the Bench's {key} for {shaft} is left out; the robot code drives it", key=key, shaft=sname)))
        if sh.coupled_to is not None:   # this shaft turns at ratio x its partner's: b = ratio * a
            couplings.append(Coupling(joints=(sh.coupled_to, sname), ratio=sh.ratio))
    for p in bench.plates:
        if p.role == "part" and p.surface_speed:
            warnings.append(worded(lambda p=p: t(
                "plate {plate}'s surface_speed is left out: on a robot a plate moves only with the robot (make it a "
                "belt, or the floor, in the Bench tab)", plate=p.name)))
    frame = Body("frame", None, DEFAULT_MASS if mass is None else float(mass), [], com=(0.0, 0.0, 0.0))
    part = Part(name=name, bodies=[frame], couplings=couplings, motors=motors, warnings=warnings)
    part.idea = bench
    return part


def check_piece(part: str, piece, where) -> None:
    """Refuse an idea whose piece isn't a ball: only balls run on a robot for now."""
    if piece.kind != "squishy" or piece.ball is None:
        raise PartError(t("{where}: {part} was tried on the Bench with {bench_piece}; only balls run on a robot for "
                          "now", where=where, part=part, bench_piece=piece.name), where=where, field="bench")


def check_ball(part: str, piece, field_ball, field_preset: str | None, where) -> None:
    """Refuse an idea whose piece isn't a ball (check_piece), or whose ball isn't the field's: the same numbers
    within float noise (a preset's name alone isn't enough: `[piece]` may override its numbers)."""
    check_piece(part, piece, where)
    if field_ball is not None and all(math.isclose(getattr(piece.ball, k), getattr(field_ball, k), rel_tol=1e-9)
                                      for k in BALL_KEYS):
        return
    raise PartError(t("{where}: {part} was tried on the Bench with {bench_piece}, but this field plays "
                      "{field_piece}", where=where, part=part, bench_piece=piece.name,
                      field_piece=field_preset or t("no ball")), where=where, field="bench")
