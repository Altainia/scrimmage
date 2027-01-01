"""What an Inventor export suggests for the Part tab: bodies, joints, couplings, loops, and notes for the student.

From the motion of the whole assembly (inventor_kinematics.py), after a symmetric part's spin about its own axis is
dropped:
  - Each rigid set is a body, named after its heaviest piece. A set of lone spinners (`Motion.lone_spinners`: left
    turning on its own axis) made only of hardware (`is_hardware`, `content_center`) and not moved by an Inventor
    rotational or slider joint joins the body it is constrained to, else the nearest one; any other hardware keeps
    its body and joint. A set no constraint touches joins the nearest body, with a note.
  - The tree is breadth-first from the root (the body held still: the grounded one). Of the bodies one level up that a
    body is constrained to, its parent is the first it turns on by a single rotation, else the first it slides on by a
    single translation, else the first. A body whose one freedom on a moving parent is a slide along an axis mate
    between them (a wheel on a turning shaft held only by that mate) goes with the parent, with a note. A body with
    exactly one rotation relative to its tree parent is a hinge, one translation a slide; anything else is a "moves
    loosely" note.
    Inventor Joints are turned into the constraints they stand for before solving, and a rotational or slider joint
    gives its pair's hinge or slide (origin, axis, limits) as it is, the limits measured from where the CAD shows
    the joint (Inventor measures them from the joint's zero). A cylindrical joint gives a hinge, with a note that
    Inventor lets it slide too. A locked joint (Inventor's Lock) still gives its hinge or slide, with a note.
  - A constraint between two bodies that aren't parent and child closes a ring: a hinge there is a loop at its
    anchor, anything else a note, unless the ring's constraints hold nothing the others don't (a flush between the
    ends of two shafts that are already held along their axes).
  - Rotate-Rotate between two hinges is a coupling with Inventor's ratio (negative when `reverse`: they turn opposite
    ways); Rotate-Translate between a hinge and a slide is `distance / 2 pi` m/rad, signed by where the slide sits.
  - Notes: a rigid subassembly with motion inside (make it Flexible), each export problem, each constraint the
    kinematics couldn't read, and pieces where Inventor's own degrees of freedom disagree with the engine (solved
    again with locked joints held, as Inventor holds them).
Nothing constrained at all: the plain `default_bodies` split and one note.
"""

import math
from dataclasses import dataclass, field, replace

import numpy as np

from .. import i18n
from .bodies import _nearest, assembly_diagonal, default_bodies, is_hardware
from .inventor_export import GROUND, ExportConstraint, ExportJoint, InventorExport
from .inventor_kinematics import COUPLINGS, RIGID_TOL, _end_units, _geom, _perp, _twists, _unit, drop_self_spin, \
    relative, solve, units
from .names import sanitize, unique
from .source import Source

FEW = 3                 # more folded hardware than this gets one note saying so


@dataclass
class SuggestedJoint:
    body: str
    parent: str
    kind: str                               # "hinge" | "slide"
    anchor: list[float]                     # CAD meters
    axis: list[float]
    range: tuple[float, float] | None       # degrees (hinge) or meters (slide), from an Inventor joint's limits
    because: list[str]                      # the constraint or joint names it comes from


@dataclass
class Note:
    text: str
    keys: list[str] = field(default_factory=list)


@dataclass
class Suggestion:
    bodies: dict[str, list[str]]            # body name -> piece keys, root first
    root: str
    joints: list[SuggestedJoint] = field(default_factory=list)
    couplings: list[dict] = field(default_factory=list)     # {"a": body, "b": body, "ratio": b turns per a}
    loops: list[dict] = field(default_factory=list)         # {"body1", "body2", "point"}
    notes: list[Note] = field(default_factory=list)


def _clean(v) -> list[float]:
    return [round(float(x), 9) + 0.0 for x in v]


def _signed(axis: np.ndarray) -> np.ndarray:
    """`axis` turned so its largest component is positive (a found axis has no sense of its own)."""
    return -axis if axis[np.argmax(np.abs(axis))] < 0 else axis


MOVING_JOINTS = ("rotational", "slider", "cylindrical")     # Inventor Joints that give a hinge or slide


def _range(j: ExportJoint) -> tuple[float, float] | None:
    """A rotational (degrees) or slider (m) joint's limits as the import file has them: from where the CAD shows
    it, not from the joint's zero as Inventor measures them. None without limits, and for a cylindrical joint (its
    limits are along the slide, not about the hinge it gives)."""
    if j.limits is None or j.type not in ("rotational", "slider"):
        return None
    at = j.position or 0.0
    lo, hi = (x - at for x in j.limits)
    if j.type == "rotational":
        lo, hi = math.degrees(lo), math.degrees(hi)
    return tuple(_clean((lo, hi)))


def _joint_constraints(j: ExportJoint) -> list[ExportConstraint]:
    """The constraints an Inventor joint stands for, named after it, so the kinematics sees it like any other."""
    o, d = list(j.origin), _unit(j.axis)
    u1, _ = _perp(d)

    def plane(n):
        return {"kind": "plane", "point": o, "normal": list(n)}
    line = {"kind": "line", "point": o, "direction": list(d)}
    circle = {"kind": "circle", "point": o, "normal": list(d)}
    point = {"kind": "point", "point": o}
    pairs = {"rotational": [("insert", circle)], "slider": [("mate", line), ("mate", plane(u1))],
             "cylindrical": [("mate", line)], "planar": [("mate", plane(d))], "ball": [("mate", point)],
             "rigid": [("mate", plane(e)) for e in np.eye(3)]}[j.type]
    return [ExportConstraint(name=j.name, type=t, a=j.a, b=j.b, geom_a=g, geom_b=g, offset=None, angle=None,
                             solution=None, suppressed=False, ratio=None, distance=None, reverse=False)
            for t, g in pairs]


def _plain(exp: InventorExport, src: Source) -> Suggestion:
    """Nothing is constrained: the Part tab's own split, no joints, one note."""
    bodies = default_bodies(src)
    grounded = {p.key for p in exp.pieces if p.grounded}
    root = next((b for b, ks in bodies.items() if set(ks) & grounded), next(iter(bodies), ""))
    bodies = {root: bodies[root], **{b: ks for b, ks in bodies.items() if b != root}} if root else bodies
    notes = [Note(i18n.t("Nothing in {assembly} is constrained in Inventor, so Scrimmage suggested no joints: set up "
                         "the bodies and joints here, or constrain it in Inventor and send it again.",
                         assembly=exp.assembly_name))]
    notes += _problem_notes(exp)
    return Suggestion(bodies, root, notes=notes)


def _problem_notes(exp: InventorExport) -> list[Note]:
    keys = [p.key for p in exp.pieces]
    out = [Note(i18n.t("From the Inventor export: {problem}", problem=p), [k for k in keys if k in p])
           for p in exp.problems]
    sick = [c for c in [*exp.constraints, *exp.joints] if c.sick and not c.suppressed]
    if sick:
        ends = list(dict.fromkeys(k for c in sick for k in (c.a, c.b) if k != GROUND))
        out.append(Note(i18n.tn("Inventor marks {names} as sick (a lost reference or an error), but Scrimmage used it "
                                "as it is: fix it in Inventor and send again.",
                                "Inventor marks {names} as sick (lost references or errors), but Scrimmage used "
                                "them as they are: fix them in Inventor and send again.", len(sick),
                                names=", ".join(c.name for c in sick)), ends))
    return out


def suggest(exp: InventorExport, src: Source) -> Suggestion:
    pieces = {p.key: p for p in src.pieces}
    order = {p.key: i for i, p in enumerate(src.pieces)}
    eps = {p.key: p for p in exp.pieces}
    joint_of: dict[int, ExportJoint] = {}
    synth = []
    for j in exp.joints:
        if not j.suppressed:
            for c in _joint_constraints(j):
                synth.append(c)
                joint_of[id(c)] = j
    full = replace(exp, constraints=list(exp.constraints) + synth)
    us = units(full)
    end = _end_units(full, us)
    live = [c for c in full.constraints if not c.suppressed and c.a in end and c.b in end and end[c.a] != end[c.b]]
    touched = {end[k] for c in live for k in (c.a, c.b)} - {GROUND}
    if not touched or not pieces:
        return _plain(exp, src)

    motion = drop_self_spin(full, us, solve(full, us))
    t = _twists(motion.modes)
    index = {k: i for i, k in enumerate(motion.keys)}

    def still(unit: str) -> bool:
        return not t.shape[2] or np.linalg.norm(t[index[unit]], axis=0).max() < RIGID_TOL

    still_in_inventor = still
    locked = {id(j) for j in exp.joints if not j.suppressed and j.locked and j.type != "rigid"}
    if locked:      # Inventor holds a locked joint still: compare its degrees of freedom with that motion
        held = [c for j in exp.joints if not j.suppressed
                for c in _joint_constraints(replace(j, type="rigid") if id(j) in locked else j)]
        held_exp = replace(exp, constraints=list(exp.constraints) + held)
        held_motion = drop_self_spin(held_exp, us, solve(held_exp, us))
        th, index_h = _twists(held_motion.modes), {k: i for i, k in enumerate(held_motion.keys)}

        def still_in_inventor(unit: str) -> bool:
            return not th.shape[2] or np.linalg.norm(th[index_h[unit]], axis=0).max() < RIGID_TOL

    def keys_of(units_) -> list[str]:
        return sorted((k for u in units_ for k in us[u] if k in pieces), key=order.__getitem__)

    def mass_of(k: str) -> float:
        return eps[k].mass

    sets = [s for s in motion.rigid if keys_of(s)]
    root_set = next((s for s in sets if still(next(iter(s)))), None) or \
        max(sets, key=lambda s: sum(mass_of(k) for k in keys_of(s)))
    notes: list[Note] = []

    # --- which sets are bodies, which fold into one ------------------------------------------------------------
    diag = assembly_diagonal(src.pieces)
    hardware = {k for k, p in pieces.items() if is_hardware(p, diag) or eps[k].content_center}
    all_hardware = hardware >= set(pieces)
    spinning = set(motion.lone_spinners)
    # a unit moved by an Inventor rotational or slider joint keeps its joint, hardware or not
    jointed = {end[k] for j in exp.joints if not j.suppressed and j.type in MOVING_JOINTS
               for k in (j.a, j.b) if k in end}
    body_sets = [root_set]
    floating, small = [], []
    for s in sets:
        if s is root_set:
            continue
        if not s & touched:
            floating.append(s)
        elif not all_hardware and s <= spinning and not s & jointed and set(keys_of(s)) <= hardware:
            small.append(s)
        else:
            body_sets.append(s)
    members = [set(s) for s in body_sets]                 # body index -> units (its set and what folded into it)
    owner = {u: i for i, m in enumerate(members) for u in m} | {GROUND: 0}

    def body_of(unit: str) -> int | None:
        return owner.get(unit)

    def fold(s: set[str], to: int):
        members[to] |= s
        owner.update({u: to for u in s})

    positional = [c for c in live if c.type not in COUPLINGS and c.name not in motion.skipped]
    near: dict[str, list[str]] = {}                       # unit -> the units it is constrained to, in order
    for c in positional:
        near.setdefault(end[c.a], []).append(end[c.b])
        near.setdefault(end[c.b], []).append(end[c.a])
    folded = [k for s in small for k in keys_of(s)]
    while small:
        placed = []
        for s in small:
            to = next((owner[v] for u in s for v in near.get(u, ()) if v in owner), None)
            if to is not None:
                fold(s, to)
                placed.append(s)
        small = [s for s in small if s not in placed]
        if not placed:
            break
    for s in small + floating:
        heavy = max(keys_of(s), key=mass_of)
        fold(s, _nearest(pieces[heavy], {i: [pieces[k] for k in keys_of(m)] for i, m in enumerate(members)}))
    loose_keys = keys_of(set().union(*floating)) if floating else []

    # --- the tree ---------------------------------------------------------------------------------------------
    edges = []
    for c in positional:
        a, b = body_of(end[c.a]), body_of(end[c.b])
        if a is not None and b is not None and a != b:
            edges.append((a, b, c))
    def one_freedom(p: int, i: int) -> tuple | None:
        """(kind, axis) of body i's single rotation or translation relative to body p, else None."""
        rel = relative(motion, body_sets[p], body_sets[i])
        return rel[0][:2] if len(rel) == 1 and rel[0][0] in ("rotation", "translation") else None

    folded_into: dict[int, int] = {}                     # R13: body -> the body it went with

    def home(i: int) -> int:
        while i in folded_into:
            i = folded_into[i]
        return i

    def on_axis_mate(p: int, i: int, d: np.ndarray) -> bool:
        """Body i is axis-mated to body p along `d`."""
        for a, b, c in edges:
            if {home(a), home(b)} == {p, i} and c.type == "mate":
                ga, gb = _geom(c.geom_a), _geom(c.geom_b)
                if ga and gb and {ga[0], gb[0]} <= {"axis", "cylinder"} and abs(float(ga[2] @ d)) > 1 - 1e-6:
                    return True
        return False

    parent: dict[int, int | None] = {0: None}
    bfs = [0]
    level = [0]
    while len(parent) < len(body_sets):
        while level:
            reached: dict[int, list[int]] = {}          # body -> the bodies of this level it is constrained to
            for here in level:
                for a, b, _ in edges:
                    other = b if a == here else a if b == here else None
                    if other is not None and other not in parent and home(here) not in reached.setdefault(other, []):
                        reached[other].append(home(here))
            for other, ps in reached.items():
                # the one it turns on by a single freedom, else the one it slides on, else the first
                free = {p: one_freedom(p, other) for p in ps}
                p = next((p for p in ps if free[p] and free[p][0] == "rotation"), None)
                if p is None:
                    p = next((p for p in ps if free[p]), ps[0])
                parent[other] = p
                # R13: held on a moving body only by an axis mate, its spin clocked to it: it goes with that body
                if free[p] and free[p][0] == "translation" and not still(next(iter(body_sets[p]))) \
                        and on_axis_mate(p, other, free[p][1]):
                    folded_into[other] = p
                    fold(members[other], p)
                else:
                    bfs.append(other)
            level = list(reached)
        rest = [i for i in range(len(body_sets)) if i not in parent]
        if rest:                        # tied to the rest only by couplings: hang it on the root
            parent[rest[0]] = 0
            bfs.append(rest[0])
            level = [rest[0]]
    if folded_into:                     # a folded body's constraints are its new body's
        edges = [(home(a), home(b), c) for a, b, c in edges if home(a) != home(b)]

    used: set[str] = set()
    name = {}
    for i in bfs:
        heavy = max(keys_of(body_sets[i]), key=lambda k: (mass_of(k), -order[k]))
        name[i] = unique(sanitize(eps[heavy].name), used)
    bodies = {name[i]: keys_of(members[i]) for i in bfs}
    root = name[0]
    if motion.ground is not None or not motion.fixed:
        notes.append(Note(i18n.t("Nothing is grounded in Inventor, so Scrimmage guessed that {body} is the base: "
                                 "pick the base body if it isn't.", body=root), bodies[root]))
    notes += _problem_notes(exp)
    for nm in dict.fromkeys(motion.skipped):
        ends = [k for c in full.constraints if c.name == nm for e in (c.a, c.b) if end.get(e, GROUND) != GROUND
                for k in keys_of([end[e]])]
        notes.append(Note(i18n.t("Scrimmage couldn't read the constraint {name}, so it was left out: check how "
                                 "{pieces} are held.", name=nm, pieces=", ".join(dict.fromkeys(ends))),
                          list(dict.fromkeys(ends))))
    if loose_keys:
        notes.append(Note(i18n.tn("{pieces} has no constraints in Inventor, so it was put with the nearest body: "
                                  "give it a body of its own if it moves.",
                                  "{pieces} have no constraints in Inventor, so they were put with the nearest body: "
                                  "give them a body of their own if they move.",
                                  len(loose_keys), pieces=", ".join(loose_keys)), loose_keys))
    for i, to in folded_into.items():
        heavy = max(keys_of(body_sets[i]), key=lambda k: (mass_of(k), -order[k]))
        notes.append(Note(i18n.t("{body} is held only by an axis mate on {other}, so Scrimmage put it with {other}: "
                                 "add a face mate in Inventor if it should not slide.", body=eps[heavy].name,
                                 other=name[home(to)]), keys_of(body_sets[i])))
    if len(folded) > FEW:
        notes.append(Note(i18n.tn("{count} piece of hardware that is loose in Inventor was put with the part it sits "
                                  "on.", "{count} pieces of hardware that are loose in Inventor were put with the "
                                  "parts they sit on.", len(folded)), folded))
    notes += _flexible_notes(exp, us, eps)

    # --- joints, loops ----------------------------------------------------------------------------------------
    def com(i: int) -> np.ndarray:
        ks = keys_of(body_sets[i])
        m = sum(mass_of(k) for k in ks)
        if m <= 0:
            return np.mean([pieces[k].v.mean(axis=0) for k in ks], axis=0)
        return sum(mass_of(k) * np.asarray(eps[k].com) for k in ks) / m

    def pair(i: int, j: int) -> list[ExportConstraint]:
        return [c for a, b, c in edges if {a, b} == {i, j}]

    def anchor(cons, point, axis, fallback) -> np.ndarray:
        pts = [np.asarray(g["point"], dtype=np.float64) for c in cons for g in (c.geom_a, c.geom_b) if "point" in g]
        p = np.mean(pts, axis=0) if pts else fallback
        if point is None:
            return p
        return point + ((p - point) @ axis) * axis

    def inventor_joint(cons) -> ExportJoint | None:
        return next((joint_of[id(c)] for c in cons if id(c) in joint_of), None)

    def because(cons) -> list[str]:
        return list(dict.fromkeys(c.name for c in cons))

    def pieces_text(i: int) -> str:
        return ", ".join(keys_of(body_sets[i]))

    joints: list[SuggestedJoint] = []
    joint_at: dict[int, SuggestedJoint] = {}
    for i in bfs[1:]:
        p = parent[i]
        cons = pair(i, p)
        ij = inventor_joint(cons)
        rel = relative(motion, body_sets[p], body_sets[i])
        sj = None
        if ij is not None and ij.type in MOVING_JOINTS:
            axis = _unit(ij.axis)
            if body_of(end[ij.a]) == p:
                axis = -axis
            sj = SuggestedJoint(name[i], name[p], "slide" if ij.type == "slider" else "hinge",
                                _clean(ij.origin), _clean(axis), _range(ij), because(cons))
            if ij.type == "cylindrical":
                notes.append(Note(i18n.t("Inventor's cylindrical joint {name} lets {body} turn and slide; Scrimmage "
                                         "suggested a hinge. Make it a slide if it slides instead.",
                                         name=ij.name, body=name[i]), keys_of(body_sets[i])))
            if ij.locked:
                notes.append(Note(i18n.t("Inventor's joint {name} is locked, but Scrimmage suggested it anyway, so "
                                         "{body} can move. If it shouldn't, fix {body} to {parent}.",
                                         name=ij.name, body=name[i], parent=name[p]), keys_of(body_sets[i])))
        elif ij is not None and ij.type != "rigid":
            ks = keys_of(body_sets[i])
            notes.append(Note(i18n.tn("Scrimmage has no joint like Inventor's {type} joint {name}: say how {pieces} "
                                      "moves.",
                                      "Scrimmage has no joint like Inventor's {type} joint {name}: say how {pieces} "
                                      "move.", len(ks), type=ij.type, name=ij.name, pieces=pieces_text(i)), ks))
        elif len(rel) == 1 and rel[0][0] in ("rotation", "translation"):
            kind, axis, point = rel[0]
            axis = _signed(axis)
            sj = SuggestedJoint(name[i], name[p], "hinge" if kind == "rotation" else "slide",
                                _clean(anchor(cons, point, axis, com(i))), _clean(axis), None, because(cons))
        else:
            notes.append(Note(i18n.t("These move loosely in Inventor; say how they move: {pieces}.",
                                     pieces=pieces_text(i)), keys_of(body_sets[i])))
        if sj is not None:
            joints.append(sj)
            joint_at[i] = sj

    freedoms: list[int] = []            # the whole assembly's freedoms, solved once, when a ring first needs it

    def redundant(cons) -> bool:
        """The constraints hold nothing the others don't already hold."""
        if not freedoms:
            freedoms.append(solve(full, us).modes.shape[1])
        rest = [c for c in full.constraints if not any(c is x for x in cons)]
        return solve(replace(full, constraints=rest), us).modes.shape[1] == freedoms[0]

    loops = []
    seen = set()
    for a, b, _ in edges:
        if parent.get(a) == b or parent.get(b) == a or frozenset((a, b)) in seen:
            continue
        seen.add(frozenset((a, b)))
        i, j = sorted((a, b), key=bfs.index)
        cons = pair(i, j)
        ij = inventor_joint(cons)
        rel = relative(motion, body_sets[i], body_sets[j])
        if ij is not None and ij.type == "rotational":
            loops.append({"body1": name[i], "body2": name[j], "point": _clean(ij.origin)})
        elif ij is None and len(rel) == 1 and rel[0][0] == "rotation":
            _, axis, point = rel[0]
            loops.append({"body1": name[i], "body2": name[j], "point": _clean(anchor(cons, point, axis, com(j)))})
        elif not redundant(cons):
            notes.append(Note(i18n.t("{a} and {b} close a ring of constraints ({names}) that Scrimmage can't close "
                                     "with a pin: add a loop or a joint by hand if they must stay together.",
                                     a=name[i], b=name[j], names=", ".join(because(cons))),
                              keys_of(body_sets[i]) + keys_of(body_sets[j])))

    # --- couplings --------------------------------------------------------------------------------------------
    couplings = []
    rigid_groups = {u for u in us if u not in eps}
    for c in exp.constraints:
        if c.suppressed or c.type not in COUPLINGS or c.a not in end or c.b not in end:
            continue
        ua, ub = end[c.a], end[c.b]
        if ua == ub and ua in rigid_groups:
            continue                                    # inside a rigid subassembly: its Flexible note says it
        a, b = body_of(ua), body_of(ub)
        ja, jb = joint_at.get(a), joint_at.get(b)
        kinds = (ja.kind if ja else None, jb.kind if jb else None)
        coupling = None
        if a != b and c.type == "rotate_rotate" and kinds == ("hinge", "hinge") and c.ratio is not None:
            sense = -1.0 if c.reverse else 1.0
            dot = float(np.dot(ja.axis, jb.axis))
            if abs(dot) > 0.5:
                sense *= math.copysign(1.0, dot)
            coupling = {"a": name[a], "b": name[b], "ratio": sense * c.ratio}
        elif a != b and c.type == "rotate_translate" and set(kinds) == {"hinge", "slide"} and c.distance is not None:
            (h, jh), (s, js) = ((a, ja), (b, jb)) if kinds[0] == "hinge" else ((b, jb), (a, ja))
            k, d = np.asarray(jh.axis), np.asarray(js.axis)
            n = com(s) - np.asarray(jh.anchor)
            n = n - (n @ k) * k - (n @ d) * d
            turn = float(np.cross(k, n) @ d)
            sense = math.copysign(1.0, turn) if abs(turn) > 1e-9 else (-1.0 if c.reverse else 1.0)
            coupling = {"a": name[h], "b": name[s], "ratio": round(sense * c.distance / (2 * math.pi), 12)}
        if coupling is None:
            notes.append(Note(i18n.t("The motion constraint {name} isn't between two suggested joints, so it was left "
                                     "out: add a coupling by hand if they should move together.", name=c.name),
                              keys_of([u for u in (ua, ub) if u != GROUND])))
        else:
            couplings.append(coupling)

    notes += _dof_notes(exp, us, motion.ground, still_in_inventor, keys_of)
    return Suggestion(bodies, root, joints, couplings, loops, notes)


def _inside(group: str, key: str, eps: dict) -> bool:
    return key == group or key.startswith(group + "/") or (key in eps and group in eps[key].group)


def _flexible_notes(exp: InventorExport, us: dict[str, list[str]], eps: dict) -> list[Note]:
    """A rigid subassembly (one unit) with a motion constraint or a moving joint inside it."""
    out = []
    names = {g.key: g.name for g in exp.groups}
    for u, ks in us.items():
        if u in eps:
            continue
        found = [c.name for c in exp.constraints if not c.suppressed and c.type in COUPLINGS
                 and _inside(u, c.a, eps) and _inside(u, c.b, eps)]
        found += [j.name for j in exp.joints if not j.suppressed and j.type != "rigid"
                  and _inside(u, j.a, eps) and _inside(u, j.b, eps)]
        if found:
            out.append(Note(i18n.t("{group} has motion inside it in Inventor ({names}), but it is a rigid subassembly, "
                                   "so it moves as one piece: make it Flexible in Inventor and send it again if it "
                                   "should move.", group=names.get(u, u), names=", ".join(found)), list(ks)))
    return out


def _dof_notes(exp: InventorExport, us, ground, still, keys_of) -> list[Note]:
    """Where Inventor's own degrees of freedom (top-level pieces only: a subassembly's are its own) disagree."""
    unit = {k: u for u, ks in us.items() for k in ks}
    eps = {p.key: p for p in exp.pieces}
    held, free = [], []
    for d in exp.dof:
        p = eps.get(d.key)
        u = unit.get(d.key)
        if p is None or p.group or u is None or u == ground or not keys_of([u]):
            continue
        says_free = bool(d.translations or d.rotations)
        if says_free and still(u):
            held.append(d.key)
        elif not says_free and not still(u):
            free.append(d.key)
    out = []
    joints = any(not j.suppressed for j in exp.joints)
    if held:
        out.append(Note(i18n.tn("Inventor lets {pieces} move, but Scrimmage found it held still: check its "
                                "constraints and joints.",
                                "Inventor lets {pieces} move, but Scrimmage found them held still: check their "
                                "constraints and joints.", len(held), pieces=", ".join(held)) if joints else
                        i18n.tn("Inventor lets {pieces} move, but Scrimmage found it held still: check its "
                                "constraints.",
                                "Inventor lets {pieces} move, but Scrimmage found them held still: check their "
                                "constraints.", len(held), pieces=", ".join(held)), held))
    if free:
        out.append(Note(i18n.tn("Inventor holds {pieces} still, but Scrimmage found it can move: check its "
                                "constraints and joints.",
                                "Inventor holds {pieces} still, but Scrimmage found they can move: check their "
                                "constraints and joints.", len(free), pieces=", ".join(free)) if joints else
                        i18n.tn("Inventor holds {pieces} still, but Scrimmage found it can move: check its "
                                "constraints.",
                                "Inventor holds {pieces} still, but Scrimmage found they can move: check their "
                                "constraints.", len(free), pieces=", ".join(free)), free))
    return out
