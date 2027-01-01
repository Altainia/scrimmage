"""The Part tab's plugin mode: a part folder the FreeCAD add-on made (no `import-origin.toml` marker).

Its part.toml is never written (the add-on writes it again on every export); the edits go in the overlay
(`scrimmage-edits.toml`, scrimmage/parts/overlay.py), and only body-level ones: a body's weight, collision, joint
limits, grip material (parts/grip.py), drive wheel (tread) choice and bumper and frame marks, and the part's total
weight. Piece edits are refused: the folder has no
pieces, only the bodies the add-on merged them into. Each edit is checked by applying it to the part before it is
written. A poll every 0.25 s picks up outside writes of part.toml or the overlay (a re-export, a hand edit); one that
doesn't load makes the part read-only with the reason until it loads again. Versions, history and the 409 rule are
part_session's.

Each body in the state has `typed_mass` (the weight typed here, else None) and `changed` (the overlay's keys for it:
"mass", "collision", "grip", "tread", "bumper", "frame" and the joint's "range", "spring", "damping", "frictionloss",
"limit_solref"), so the page can show which values were changed here and which come from the plugin; `grip` is the
body's grip material (None: the default friction). A body with a wheel cylinder (a colliding cylinder: the plugin's own,
or a wheel refit here) has `wheel` true, `tread_auto` whether the plugin made it a drive wheel's tread (the add-on's
floor rule; a refit here of a body the plugin made no wheel of: false), and `tread` the overlay's choice (None: the
plugin's); a body with none has `wheel` false and `tread_auto` None. `bumper` and `frame` are True, False or "mixed"
(the add-on marks piece by piece, so some pieces may be): the overlay's key when it has one, else what the geoms say;
`bumper_plugin` and `frame_plugin` are the plugin's own, and `only_shows` whether nothing of the body's own touches
things (the plugin's collision, or collision none here), so a bumper or frame mark touches as a simple box.
"""

from __future__ import annotations

import copy
import tomllib
import uuid
from pathlib import Path

import numpy as np
import tomlkit

from .. import i18n
from ..checks import shown
from ..cad.edits import EditError
from ..cad.settings import replace_file
from ..parts.grip import grip_friction
from ..parts.model import PartError, load_part, part_from_dict
from ..parts.overlay import JOINT_KEYS, OVERLAY, _rot, apply_overlay
from .bench_session import SessionError
from .part_session import PIECE_OPS, need_step, _floats, _mesh, _refused, _Session, _sig
from .. import tomltext


def _wheel_cylinders(b) -> list:
    """Body `b`'s wheel cylinders: its colliding cylinder geoms (the ones a tread edit marks, parts/overlay.py)."""
    return [g for g in b.geoms if g.shape == "cylinder" and g.collide]


def _treads(part) -> dict[str, bool]:
    """Each body of `part` (the plugin's own, no overlay) -> whether a wheel cylinder of it is a drive wheel's tread."""
    return {b.name: any(g.tread for g in _wheel_cylinders(b)) for b in part.bodies}


def _tri(marked: list[bool]):
    """True when every one is marked, False when none is (or there are none), else "mixed"."""
    return "mixed" if any(marked) and not all(marked) else bool(marked) and all(marked)


def _bumper_state(b):
    """Whether body `b` is a bumper: True, False or "mixed" (some pieces). Over all its geoms but a tread: the add-on
    draws a bumper piece's look apart from the body's, so a body of bumper pieces only has every geom marked, and one
    that also has other pieces has an unmarked look."""
    return _tri([g.bumper for g in b.geoms if not g.tread])


def _frame_state(b):
    """Whether body `b` is the frame: True, False or "mixed", over its colliding geoms but a tread (the frame is
    measured by collision; a frame piece's look stays in the body's)."""
    return _tri([g.frame for g in b.geoms if g.collide and not g.tread])


class PluginSession(_Session):
    mode = "plugin"

    def __init__(self, folder: Path, version: int = 0):
        super().__init__(version)
        self.path = Path(folder).resolve()
        self._overlay = self.path / OVERLAY
        self.edits: dict = {}
        self.part = None
        self.read_only_reason: str | None = None
        self._problem_lang: str | None = None     # the language read_only_reason is in
        self._sig = None
        self._plugin_treads: dict[str, bool] = {}     # body -> whether the plugin's own part.toml makes it a tread
        self._plugin_marks: dict[str, tuple] = {}     # body -> the plugin's own (bumper, frame, nothing touches)
        self._view_key = self._view = None
        with self._lock:
            self._sync()
        self._start(("part-poll", self._poll))

    def _base(self):
        file = self.path / "part.toml"
        return part_from_dict(tomltext.loads(file.read_text(encoding="utf-8")), str(file), self.path)

    def _sync(self) -> None:
        sig = _sig(self.path / "part.toml", self._overlay)
        if sig == self._sig:
            return
        self._sig = sig
        old = self.edits
        try:
            edits = tomltext.loads(self._overlay.read_text(encoding="utf-8")) if self._overlay.is_file() else {}
            part = load_part(self.path)
            base = self._base()
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError, PartError) as e:
            self.read_only_reason = i18n.t("{why}; fix it in a text editor", why=e)
            self._problem_lang = i18n.current_language()
            self._bump()
            return
        if self.part is not None and edits != old:
            self._push(old)
        self.edits, self.part, self.read_only_reason = edits, part, None
        self._plugin_said(base)
        self._bump(changed=True)

    def _plugin_said(self, base) -> None:
        """Keep what the plugin's own part.toml (`base`, no overlay) says of each body's tread, bumper and frame."""
        self._plugin_treads = _treads(base)
        self._plugin_marks = {b.name: (_bumper_state(b), _frame_state(b), not any(g.collide for g in b.geoms))
                              for b in base.bodies}

    def _marks_of(self, b) -> tuple:
        """Body `b`'s (of self.part) bumper and frame as the page shows them: the overlay's key when it has one (it
        marks the whole body), else what the geoms say (the plugin's marks, piece by piece)."""
        be = self.edits.get("body", {}).get(b.name, {})
        return (be["bumper"] if "bumper" in be else _bumper_state(b), be["frame"] if "frame" in be else _frame_state(b))

    def _write(self, edits: dict) -> None:
        try:
            if edits:
                tmp = self._overlay.with_name(f".{OVERLAY}.{uuid.uuid4().hex[:8]}.tmp")
                tmp.write_text(tomlkit.dumps(edits), encoding="utf-8")
                replace_file(tmp, self._overlay)
            else:
                self._overlay.unlink(missing_ok=True)
        except OSError as e:
            raise SessionError(500, i18n.t("can't save {path}: {why}", path=OVERLAY, why=e.strerror or e)) from None

    def _set(self, edits: dict, push: bool = True) -> tuple[int, dict]:
        try:
            base = self._base()
            part, notes = apply_overlay(base, edits, str(self._overlay))
        except (OSError, tomllib.TOMLDecodeError, PartError) as e:
            m = str(e)
            return 400, {"ok": False, "field": "status", "message": m, "error": m,
                         "errors": [{"field": "status", "message": m}]}
        part.warnings = notes
        if push:
            self._push(self.edits)
        self._write(edits)
        self.edits, self.part, self._messages = edits, part, []
        self._plugin_said(base)
        self._sig = _sig(self.path / "part.toml", self._overlay)
        self._bump(changed=True)
        return 200, self.state()

    def _op(self, op: str, a: dict) -> dict:
        """The overlay with body-level edit `op` applied (args as the import's edits take them)."""
        if op in PIECE_OPS or (op == "set_mass" and a.get("piece") is not None):
            raise EditError("op", need_step())
        edits = copy.deepcopy(self.edits)
        bodies = {b.name: b for b in self.part.bodies}

        def body(field="body") -> dict:
            if a.get(field) not in bodies:
                raise EditError(field, i18n.t("There is no body called {name}: pick one from the list.",
                                              name=a.get(field)))
            return edits.setdefault("body", {}).setdefault(a[field], {})

        def number(v, field, what):
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not np.isfinite(v) or v <= 0:
                raise EditError(field, i18n.t("{what} must be a number above zero: enter one.", what=what))
            return float(v)

        if op == "set_mass":
            if "kg" not in a:
                raise EditError("kg", i18n.t("Say the mass in kg, or {kg_setting} to clear it.",
                                             kg_setting="kg = none"))
            b = body()
            b.pop("mass", None) if a["kg"] is None else b.update(mass=number(a["kg"], "kg", "The mass"))
        elif op == "set_collision":
            if a.get("mode") not in ("none", "wheel", "shaped", "simple"):
                raise EditError("mode", i18n.t("Collision is one of none, wheel, shaped, simple, not {name}: pick one.",
                                               name=repr(a.get('mode'))))
            body()["collision"] = a["mode"]
        elif op == "set_joint":
            spec = a.get("joint")
            if bodies.get(a.get("body")) is not None and bodies[a["body"]].joint is None:
                raise EditError("body", i18n.t("{body} has no joint in the CAD plugin's part: add it there.",
                                               body=a['body']))
            b = body()
            if not isinstance(spec, dict) or any(k not in JOINT_KEYS for k in spec):
                raise EditError("joint", i18n.t("Only the joint's range, spring, damping, friction and stops' stiffness can change here; the rest comes from the CAD plugin."))
            j = b.setdefault("joint", {})
            for k, v in spec.items():
                j.pop(k, None) if v is None else j.__setitem__(k, list(v) if isinstance(v, (list, tuple)) else v)
            if not j:
                b.pop("joint")
        elif op == "set_grip":
            if "grip" not in a:
                raise EditError("grip", i18n.t("Say the grip material, or {grip_setting} for the default friction.",
                                               grip_setting="grip = none"))
            b = body()
            if a["grip"] is None:
                b.pop("grip", None)
            else:
                try:
                    grip_friction(a["grip"], f"body {a['body']}")
                except PartError as e:
                    raise EditError("grip", str(e)) from None
                b["grip"] = a["grip"] if isinstance(a["grip"], str) else float(a["grip"])
        elif op == "set_tread":
            on = a.get("tread")
            if on is not None and not isinstance(on, bool):
                raise EditError("tread", i18n.t("tread is true, false or none (left out: by the floor), not {value}.",
                                                value=repr(on)))
            if on is not None and a.get("body") in bodies and not _wheel_cylinders(bodies[a["body"]]):
                raise EditError("body", i18n.t("{body} doesn't touch things as a wheel: set How it touches things to "
                                               "wheel first.", body=a["body"]))
            b = body()
            b.pop("tread", None) if on is None else b.update(tread=on)
        elif op in ("set_bumper", "set_frame_body"):
            # true or false: the whole body (every colliding geom); none, or the plugin's own choice again: the key
            # goes, and the plugin's marks are back piece by piece
            key = "bumper" if op == "set_bumper" else "frame"
            on = a.get(key)
            if on is not None and not isinstance(on, bool):
                raise EditError(key, i18n.t("{key} is true, false or none (the CAD plugin's), not {value}.", key=key,
                                            value=repr(on)))
            now = bodies.get(a.get("body"))
            if on is not None and now is not None and _wheel_cylinders(now):
                raise EditError(key, i18n.t("{body} is a wheel, and a wheel isn't a bumper or the frame.",
                                            body=a["body"]))
            if on and now is not None:
                other = self._marks_of(now)[1 if key == "bumper" else 0]
                if other is True and key == "bumper":
                    raise EditError(key, i18n.t("{body} is the frame, and a bumper isn't part of the frame: untick "
                                                "It's the frame first.", body=a["body"]))
                if other is True and key == "frame":
                    raise EditError(key, i18n.t("{body} is a bumper, and a bumper isn't part of the frame: untick "
                                                "It's a bumper first.", body=a["body"]))
            b = body()
            plugin = self._plugin_marks.get(a["body"], (False, False, False))[0 if key == "bumper" else 1]
            b.pop(key, None) if on is None or on == plugin else b.update({key: on})
        elif op == "set_total":
            kg = a.get("kg")
            edits.pop("total_mass", None) if kg is None else edits.update(total_mass=number(kg, "kg",
                                                                                            "The total mass"))
        else:
            raise EditError("op", i18n.t("{op} needs the CAD file: import the STEP instead.", op=op))
        edits["body"] = {k: v for k, v in edits.get("body", {}).items() if v}
        if not edits["body"]:
            del edits["body"]
        return edits

    def edit(self, body: dict) -> tuple[int, dict]:
        op, args = body.get("op"), body.get("args", {})
        if not isinstance(op, str) or not isinstance(args, dict):
            raise SessionError(400, i18n.t("op (the edit's name) and args (an object) are required"))
        with self._lock:
            self._check_open()
            self._sync()
            self._fresh(body)
            if self.read_only_reason is not None:
                raise SessionError(409, self.read_only_reason)
            try:
                edits = self._op(op, args)
            except EditError as e:
                return _refused(e)
            return self._set(edits)

    def history(self, which: str, body: dict) -> tuple[int, dict]:
        with self._lock:
            self._check_open()
            self._sync()
            self._fresh(body)
            if self.read_only_reason is not None:
                raise SessionError(409, self.read_only_reason)
            stack, other = (self._undo, self._redo) if which == "undo" else (self._redo, self._undo)
            if not stack:
                return 200, {**self.state(), "ok": False}
            edits = stack.pop()
            other.append(self.edits)
            return self._set(edits, push=False)

    def _poses(self) -> dict:
        """Each body's (rotation, position) in the part frame at zero pose."""
        out: dict = {}
        for b in self.part.bodies:   # part.toml lists a parent before its children
            R0, p0 = out.get(b.parent, (np.eye(3), np.zeros(3)))
            out[b.name] = (R0 @ _rot(b.rot), R0 @ np.asarray(b.pos, float) + p0)
        return out

    def _mark_fields(self, b, be: dict) -> dict:
        """The state's bumper and frame fields of body `b` (`be`: its overlay table)."""
        bumper, frame = self._marks_of(b)
        pb, pf, shows = self._plugin_marks.get(b.name, (False, False, True))
        collision = be.get("collision")
        return {"bumper": bumper, "frame": frame, "bumper_plugin": pb, "frame_plugin": pf,
                "only_shows": collision == "none" or (collision is None and shows)}

    def _reword(self) -> None:
        """Why the part can't be edited, again in the Language setting when it changed since: the files read again
        (lock held)."""
        if self.read_only_reason is not None and self._problem_lang != i18n.current_language():
            self._sig = None
            self._sync()

    def state(self) -> dict:
        with self._lock:
            self._reword()
            out = {"version": self.version, "mode": "plugin", "path": str(self.path),
                   "name": self.part.name if self.part else self.path.name, "source": None, "source_copied": False, "units": "m",
                   "frame": None, "pieces": [], "bodies": [], "parts": [], "couplings": [], "loops": [],
                   "checklist": [],
                   "messages": list(self._messages), "build": {"state": "idle", "message": None},
                   "can_undo": bool(self._undo), "can_redo": bool(self._redo),
                   "read_only_reason": self.read_only_reason, "sent": dict(self.sent)}
            if self.part is None:
                return out
            p, poses, bes = self.part, self._poses(), self.edits.get("body", {})
            total, moment = 0.0, np.zeros(3)
            for b in p.bodies:
                R, x = poses[b.name]
                com = R @ np.asarray(b.com if b.com is not None else (0, 0, 0), float) + x
                total, moment = total + b.mass, moment + b.mass * com
                j = b.joint
                joints = {j.name} if j else set()
                be = bes.get(b.name, {})
                # what was changed here (in the overlay), as the GUI's field names; the rest is the plugin's
                changed = sorted({k for k in ("mass", "collision", "grip", "tread", "bumper", "frame") if k in be}
                                 | set(be.get("joint", {})))
                wheel = bool(_wheel_cylinders(b))
                out["bodies"].append({
                    "name": b.name, "parent": b.parent, "part": p.name if b.parent is None else None,
                    "joint": None if j is None else {"kind": j.kind, "axis": _floats(R @ np.asarray(j.axis, float)),
                                                     "range": j.range, "spring": j.spring, "damping": j.damping,
                                                     "frictionloss": j.frictionloss,
                                                     "limit_solref": j.limit_solref},
                    "motor": [m.slot for m in p.motors if m.joint in joints],
                    "encoder": [e.slot for e in p.encoders if e.joint in joints],
                    "gyro": any(g.body == b.name for g in p.gyros),
                    "mounts": [m.name for m in p.mounts if m.body == b.name],
                    "collision": be.get("collision"), "mass": float(b.mass), "com": _floats(com),
                    "typed_mass": be.get("mass"), "grip": be.get("grip"), "changed": changed,
                    "wheel": wheel, "tread": be.get("tread"),
                    "tread_auto": self._plugin_treads.get(b.name, False) if wheel else None,
                    **self._mark_fields(b, be)})
            out["parts"] = [{"name": p.name, "folder": str(self.path), "total_mass": self.edits.get("total_mass"),
                             "mass": total, "com": _floats(moment / total) if total > 0 else None}]
            out["checklist"] = [{"level": "check", "text": shown(w), "target": {"kind": "frame", "keys": []}}
                                for w in p.warnings]
            return out

    def view(self) -> dict:
        """Each body's mesh geoms, joined, in the part frame (keyed by body name); cached per file signature."""
        from ..bench.cad import read_mesh   # not at the top: it pulls in mujoco
        from ..bench.spec import BenchError
        with self._lock:
            if self.part is None:
                return {"pieces": []}
            if self._view_key != self._sig:
                pieces, poses = [], self._poses()
                for b in self.part.bodies:
                    R, x = poses[b.name]
                    vs, fs, n = [], [], 0
                    for g in b.geoms:
                        if g.shape != "mesh":
                            continue
                        try:
                            v, f = read_mesh(self.path / g.size)
                        except BenchError:
                            continue
                        vs.append((v @ _rot(g.rot).T + np.asarray(g.pos, float)) @ R.T + x)
                        fs.append(f + n)
                        n += len(v)
                    if vs:
                        pieces.append({"key": b.name, **_mesh(np.vstack(vs), np.vstack(fs))})
                self._view, self._view_key = {"pieces": pieces}, self._sig
            return self._view
