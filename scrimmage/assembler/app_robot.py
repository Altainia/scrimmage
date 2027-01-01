"""The App's Robot tab (RobotMixin): the robot document's state (its parts, CAD placement, mass and center of
gravity), its 3D view and part library, and its edits, undo and redo.
A mixin of server.py's App: it has no __init__ (App.__init__ sets every attribute it uses) and never imports server.py.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
import tomllib
from pathlib import Path

import mujoco
import numpy as np
import tomlkit

from .. import i18n, teamfolders
from ..config import ConfigError
from ..checks import shown
from ..inspection.report import line_dict, render, warnings
from ..inspection.spec import DEFAULT_BATTERY, DEFAULT_BUMPERS, SEASONS, choose_season
from ..bench.spec import BenchError, load_bench
from ..parts.assemble import PLACEMENT_KEYS, bench_path
from ..world import dio_channels
from . import edits, library, scenario_edits, scenario_rename, scenario_validate, shooter_edits, snap, validate
from ..cad.settings import FileChanged as HeldFileChanged, replace_file
from .doc import FileChanged
from .edits import EditError
from .live import LiveError, UnsavedRecording
from .server_common import (_FOLDER_PLACEHOLDER, ApiError, _plain, _nothing_to, _cant, _chassis_root_body,
                            _stock_defaults, _fe, _hand_written, words_key)
from .view import model_view
from .. import tomltext


def _is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _inspection(w) -> dict | None:
    """The robot's inspection at its start pose (a config with [inspection]), its lines' numbers in SI and their
    words in the Units and Language settings, with `over` (the Robot tab's warnings) and `report` (the lines
    `scrimmage inspect` prints); None without the section."""
    mon = w.inspection if w is not None else None
    if mon is None or mon.start is None:
        return None
    r = mon.start
    return {"season": r.season.year, "reason": r.reason,
            "lines": [line_dict(x, True) for x in r.lines],
            "over": [shown(x) for x in warnings(r)], "report": render(r)}


def _inspection_settings(doc) -> dict | None:
    """The robot document's [inspection] as written (kg; None for a key it leaves out) and what the Inspection
    section offers: the seasons (newest first), the one the field gives with no season set, and the estimates used
    for a weight that isn't set. None while the file doesn't parse."""
    if doc is None or doc.doc is None:
        return None
    raw = doc.doc.unwrap()
    sec = raw.get("inspection") if isinstance(raw.get("inspection"), dict) else {}
    try:
        field = choose_season({k: v for k, v in raw.items() if k != "inspection"})[0].year
    except (ConfigError, ValueError):       # a [range] that isn't a table: the robot's errors say so
        field = max(SEASONS)
    return {"present": "inspection" in raw, **{k: sec.get(k) for k in edits.INSPECTION_KEYS},
            "seasons": sorted(SEASONS, reverse=True), "field_season": field,
            "defaults": {"battery_mass": DEFAULT_BATTERY, "bumper_mass": DEFAULT_BUMPERS}}


def _intake_zone(w) -> dict | None:
    """[shooter.intake]'s zone at the start pose, for the Robot tab's 3D view to draw and drag: {pos (its center),
    quat, size (full, m), origin and axes (its mount's frame: pos = axes^T (center - origin); axes' columns are the
    frame's x, y, z)}, all in the world; None without one."""
    cfg = getattr(getattr(w, "test_range", None), "shooter_config", None)
    zone = getattr(cfg, "intake", None)
    if zone is None:
        return None
    m = w.model
    d = mujoco.MjData(m)
    mujoco.mj_kinematics(m, d)
    b = m.body(zone.body).id
    Rb = d.xmat[b].reshape(3, 3)
    axes = Rb @ np.asarray(zone.axes, float)
    q = np.zeros(4)
    mujoco.mju_mat2Quat(q, axes.ravel())
    return {"pos": [float(v) for v in d.xpos[b] + Rb @ np.asarray(zone.center, float)],
            "quat": [float(v) for v in q], "size": [float(v) for v in zone.size],
            "origin": [float(v) for v in d.xpos[b] + Rb @ np.asarray(zone.mount_pos, float)],
            "axes": [[float(v) for v in row] for row in axes]}


def _launcher_marks(w) -> dict | None:
    """A ball shooter's lanes and wheels on its stock launcher part at the start pose, for the Robot tab's 3D view to
    draw while the Shooter section is open: {origin (the shaft's center), axis (along the shaft, unit), up (the
    part's up, unit), lanes (m along the shaft), wheels (the wheels' centers; None for a roller or a Bench fit, whose
    tread is the idea's), roller, width (the wheels' or the roller's, m), ball_diameter, wheel_diameter}, in the
    world; None without one (a launcher idea, a disc or piece shooter: their wheels are the part's own)."""
    cfg = getattr(getattr(w, "test_range", None), "shooter_config", None)
    if cfg is None or getattr(cfg, "kind", "ball") != "ball" or cfg.part is None or cfg.setup is None:
        return None
    m = w.model
    d = mujoco.MjData(m)
    mujoco.mj_kinematics(m, d)
    b = m.body(f"{cfg.part}.wheel").id
    R = d.xmat[b].reshape(3, 3)
    wheels = cfg.setup.wheels
    fitted = cfg.fit is not None
    return {"origin": [float(v) for v in d.xpos[b]], "axis": [float(v) for v in R[:, 1]],
            "up": [float(v) for v in R[:, 2]], "lanes": [float(x) for x in cfg.lanes],
            "wheels": None if fitted or wheels.roller else [float(x) for x in wheels.positions],
            "roller": bool(wheels.roller) and not fitted, "width": float(wheels.width),
            "ball_diameter": float(cfg.setup.ball.diameter), "wheel_diameter": float(wheels.diameter)}


class RobotMixin:
    """The Robot tab: the robot document's state, view, library, edits and history."""

    # -- robot ------------------------------------------------------------------------------
    def _robot_words(self) -> None:
        """When the Language or Units setting changed since the robot was validated: its errors, warnings and read-only
        reason again, in its words (the file is the same), and the reason no robot is attached (scenario mode:
        _reword_missing). Lock held."""
        if self._robot_lang == words_key() or (self.robot is None and self.robot_missing is None):
            return
        self._reword_missing()
        d = self.robot
        if d is not None:
            if d.doc is not None:
                d.read_only_reason = None   # only _revalidate words it while the file parses
            else:
                d.reword()
        self._revalidate()

    def state(self) -> dict:
        self._robot_words()
        d = self.robot
        parts = []
        other = ""
        if d is not None and d.doc is not None:
            for p in edits.parts(d.doc):
                entry = {"name": _plain(p.get("name")), "stock": _plain(p.get("stock")),
                         "path": _plain(p.get("path")), "attach": _plain(p.get("attach")),
                         "pos": _plain(p.get("pos", [0.0, 0.0, 0.0])), "rot": _plain(p.get("rot", [0.0, 0.0, 0.0])),
                         "params": {k: _plain(v) for k, v in p.items() if k not in PLACEMENT_KEYS},
                         "ids": _plain(p.get("ids", {})),
                         "cad_pos": self._cad_pos(d.doc, _plain(p.get("path")), _plain(p.get("attach"))),
                         "cad": self._cad_info(d.doc, _plain(p.get("path")))}
                if "bench" in p:    # a Bench idea: its mass and preload are in `idea`, with what its file says
                    mass, preload = _plain(p.get("mass")), _plain(p.get("preload", 0))
                    entry["bench"] = _plain(p.get("bench"))
                    entry["params"] = {}
                    entry["idea"] = {**self._idea_summary(entry["bench"]),
                                     "mass": float(mass) if _is_number(mass) else None,
                                     "preload": preload if isinstance(preload, int) and not isinstance(preload, bool)
                                     else 0}
                parts.append(entry)
            rest = tomlkit.parse(d.text)
            rest.pop("part", None)
            other = tomlkit.dumps(rest)
        elif d is not None:
            other = d.text
        reason = d.read_only_reason if d is not None else self.robot_missing
        out = {"version": self.robot_version, "path": str(d.path) if d is not None else None,
               "display_path": self._display(d.path) if d is not None else "",
               "read_only": reason is not None, "read_only_reason": reason, "parts": parts,
               "errors": _fe(self.result.errors), "warnings": _fe(self.result.warnings),
               "other_sections": other, "can_undo": d is not None and d.can_undo,
               "can_redo": d is not None and d.can_redo,
               "scenario_open": self.scenario is not None,
               "mass_kg": None, "bodies": None, "joints": None, "part_bodies": None, "com": None,
               "range": self._range_file(), "start": self._range_start(),
               "practice": edits.practice_mode(d.doc) if d is not None and d.doc is not None else None}
        w = self.result.world if self.result.ok else None
        if w is not None and w.parts is not None:
            m = w.model
            root = int(m.body_rootid[w.robot_body])
            out["mass_kg"] = float(m.body_subtreemass[w.robot_body])
            out["part_bodies"] = {i.name: [b.name for b in i.part.bodies] for i in w.parts.instances}
            out["bodies"] = sum(1 for b in range(1, m.nbody) if int(m.body_rootid[b]) == root)
            out["joints"] = sum(1 for j in range(m.njnt) if int(m.body_rootid[m.jnt_bodyid[j]]) == root
                                and int(m.jnt_type[j]) != int(mujoco.mjtJoint.mjJNT_FREE))
            out["com"] = self._robot_com(w)
        for entry in parts:     # a Bench idea's Snap targets: the world's boxes (none while the robot has errors)
            if "idea" in entry:
                entry["idea"]["targets"] = (snap.targets(w, entry["name"]) if w is not None and w.parts is not None
                                            else [])
        out["inspection"] = _inspection(w)
        out["inspection_settings"] = _inspection_settings(d)
        out["shooter_settings"] = (shooter_edits.settings(d.doc, w, d.path.parent)
                                   if d is not None and d.doc is not None else None)
        if d is not None and d.doc is not None and any("bench" in p for p in edits.parts(d.doc)):
            out["shooter"] = self._shooter_ends(d.doc)    # only with an idea: a robot without one keeps its keys
        return out

    @staticmethod
    def _shooter_ends(doc) -> dict | None:
        """The robot document's [shooter] ends as written: {intake_part, launcher_part, intake_zone: it has a
        [shooter.intake]}; None without a [shooter]."""
        sec = doc.unwrap().get("shooter")
        if not isinstance(sec, dict):
            return None
        return {"intake_part": sec.get("intake_part") if isinstance(sec.get("intake_part"), str) else None,
                "launcher_part": sec.get("launcher_part") if isinstance(sec.get("launcher_part"), str) else None,
                "intake_zone": isinstance(sec.get("intake"), dict)}

    def _idea_file(self, bench) -> Path | None:
        """The file a [[part]] `bench` names (parts.assemble.bench_path, beside the robot config), or None."""
        if not isinstance(bench, str) or not bench.strip() or self.robot is None:
            return None
        try:
            return bench_path(self.robot.path.parent, bench)
        except teamfolders.TeamFolderError:
            return None

    def _idea_files(self, file: Path) -> list[Path]:
        """A Bench idea file and the files it `include`s, theirs too, each once (the include list of each file is
        kept by its stat)."""
        out: list[Path] = []
        todo = [file]
        while todo and len(out) < 64:
            f = todo.pop(0)
            if f in out:
                continue
            out.append(f)
            try:
                st = f.stat()
            except OSError:
                continue
            key = (str(f), st.st_mtime_ns, st.st_size, st.st_ino)
            inc = self._idea_includes.get(key)
            if inc is None:
                try:
                    raw = tomltext.loads(f.read_text(encoding="utf-8")).get("include")
                except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
                    raw = None
                inc = [(f.parent / i).resolve() for i in raw if isinstance(i, str)] if isinstance(raw, list) else []
                if len(self._idea_includes) > 64:
                    self._idea_includes.clear()
                self._idea_includes[key] = inc
            todo.extend(inc)
        return out

    def _idea_summary(self, path: str) -> dict:
        """What a [[part]] `bench = path` idea file says, for the inspector and Device IDs even while the robot has
        errors: {file (absolute; None when a team folder isn't set), slots ({motorized shaft: "motor"}), inlets,
        outlets (their names), error (why it doesn't load, else None)}. Kept by its files' stats."""
        file = self._idea_file(path)
        if file is None:
            why = i18n.t("{bench} must be a Bench idea's file", bench="bench")
            if isinstance(path, str) and path.strip():
                try:
                    bench_path(self.robot.path.parent, path)
                except teamfolders.TeamFolderError as e:     # an unset team folder: say which
                    why = str(e)
            return {"file": None, "slots": {}, "inlets": [], "outlets": [], "error": why}
        look = []
        for f in self._idea_files(file):
            try:
                st = f.stat()
                look.append((str(f), st.st_mtime_ns, st.st_size, st.st_ino))
            except OSError:
                look.append((str(f), None))
        key = (tuple(look), words_key())
        out = self._ideas.get(key)
        if out is None:
            out = {"file": str(file), "slots": {}, "inlets": [], "outlets": [], "error": None}
            try:
                b = load_bench(file)
            except (BenchError, OSError) as e:
                out["error"] = str(e)
            else:
                out["slots"] = {n: "motor" for n, sh in b.shafts.items() if sh.motor is not None}
                out["inlets"] = [i.name for i in b.inlets]
                out["outlets"] = [o.name for o in b.outlets]
            if len(self._ideas) > 64:
                self._ideas.clear()
            self._ideas[key] = out
        return dict(out)

    def _range_file(self) -> str | None:
        """The robot document's [range] file as written (a built-in range's name or a path); None: the plain field."""
        raw = self.robot.doc.unwrap() if self.robot is not None and self.robot.doc is not None else {}
        sec = raw.get("range") if isinstance(raw.get("range"), dict) else None
        return sec.get("file") if sec is not None and isinstance(sec.get("file"), str) else None

    def _range_start(self) -> str | None:
        """The robot document's [range] start (a named start of its field) as written; None when it names none."""
        raw = self.robot.doc.unwrap() if self.robot is not None and self.robot.doc is not None else {}
        sec = raw.get("range") if isinstance(raw.get("range"), dict) else None
        return sec.get("start") if sec is not None and isinstance(sec.get("start"), str) else None

    def _robot_com(self, w) -> dict:
        """The robot's center of gravity at its start pose: subtree_com of the robot body in that body's frame (m;
        for a chassis root, its origin is on the floor at the frame center). Kept until the world changes."""
        if self._com is None or self._com[0] is not w:
            m = w.model
            d = mujoco.MjData(m)
            mujoco.mj_kinematics(m, d)
            mujoco.mj_comPos(m, d)
            b = w.robot_body
            x, y, z = d.xmat[b].reshape(3, 3).T @ (d.subtree_com[b] - d.xpos[b])
            self._com = (w, {"height": float(z), "forward": float(x), "left": float(y)})
        return self._com[1]

    def _part_folder(self, path) -> Path | None:
        """The folder a [[part]] `path` names (relative to the robot config, or {cad}/...), or None."""
        if not isinstance(path, str) or not path.strip():
            return None
        try:
            p = Path(teamfolders.expand(path)).expanduser()
        except teamfolders.TeamFolderError:
            return None
        return p if p.is_absolute() else self._base_dir() / p

    def _part_files(self, path, bench=None) -> list[Path]:
        """The files a [[part]] `path` reads: its part.toml, the plugin overlay beside it and the meshes it names (not
        the folder around them, which may be the robot's own, with its tests and their runs). A Bench idea's part
        (`bench`): its idea file and the files it includes."""
        if bench is not None:
            file = self._idea_file(bench)
            return self._idea_files(file) if file is not None else []
        folder = self._part_folder(path)
        if folder is None:
            return []
        toml = folder if folder.suffix == ".toml" else folder / "part.toml"
        files = [toml, toml.parent / "scrimmage-edits.toml"]
        try:
            st = toml.stat()
        except OSError:
            return files
        key = (str(toml), st.st_mtime_ns, st.st_size, st.st_ino)
        meshes = self._part_meshes.get(key)
        if meshes is None:
            try:
                raw = tomltext.loads(toml.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
                raw = {}
            bodies = raw.get("body") if isinstance(raw.get("body"), list) else []
            meshes = sorted({g["mesh"] for b in bodies if isinstance(b, dict)
                             for g in (b.get("geom") if isinstance(b.get("geom"), list) else [])
                             if isinstance(g, dict) and isinstance(g.get("mesh"), str)})
            if len(self._part_meshes) > 64:
                self._part_meshes.clear()
            self._part_meshes[key] = meshes
        return files + [toml.parent / m for m in meshes]

    def _parts_look(self) -> tuple | None:
        """Each file the robot document's parts read, with its time, size and file id, to see Import again."""
        d = self.robot
        if d is None or d.doc is None:
            return None
        out = []
        for p in edits.parts(d.doc):
            for f in self._part_files(p.get("path"), _plain(p.get("bench"))):
                try:
                    st = f.stat()
                    out.append((str(f), st.st_mtime_ns, st.st_size, st.st_ino))
                except OSError:
                    out.append((str(f), None))      # not there (an overlay a part doesn't have), or being replaced
        return tuple(out)

    def _cad_pos(self, doc, path, attach) -> list[float] | None:
        """Where the part folder `path` attached to `attach` sits where the CAD has it (edits.cad_offset), or None:
        not from a CAD import, a target that isn't a body (a mount: known while the robot loads), or one with no CAD
        placement."""
        folder = self._part_folder(path)
        marker = library.cad_marker(folder) if folder is not None else None
        if marker is None or not isinstance(attach, str) or "." not in attach:
            return None
        inst, body = attach.split(".", 1)
        target = next((p for p in edits.parts(doc) if p.get("name") == inst), None)
        if target is None:
            return None
        w = self._robot_world()
        if w is not None and w.parts is not None and any(
                i.name == inst and any(mt.name == body for mt in i.part.mounts) for i in w.parts.instances):
            return None     # a mount wins over a body of the same name
        tfolder = self._part_folder(_plain(target.get("path")))
        return edits.cad_offset(marker, body, library.cad_marker(tfolder) if tfolder is not None else None,
                                chassis_root=_plain(target.get("stock")) == "chassis" and body == _chassis_root_body())

    def _cad_info(self, doc, path) -> dict | None:
        """{import_id, part, hangs_on} for a part folder from a CAD import, else None. hangs_on: what the CAD hangs it
        on, as an attach target: "<instance>.<body>" when a part from the same import with that name is in the robot,
        else the marker's "<part>.<body>"; None when the robot carries it."""
        folder = self._part_folder(path)
        marker = library.cad_marker(folder) if folder is not None else None
        if marker is None:
            return None
        hangs_on = marker["attach"]
        if hangs_on is not None:
            part, body = hangs_on.split(".")
            for p in edits.parts(doc):
                f = self._part_folder(_plain(p.get("path")))
                m = library.cad_marker(f) if f is not None else None
                if m is not None and m["import_id"] == marker["import_id"] and m["part"] == part:
                    hangs_on = f"{_plain(p.get('name'))}.{body}"
                    break
        return {"import_id": marker["import_id"], "part": marker["part"], "hangs_on": hangs_on}

    def wait_state(self, since: int | None) -> dict:
        return self._wait(since, lambda: self.robot_version, self.state)

    def view(self) -> dict:
        with self._lock:
            w = self._robot_world()
            if self.robot is None or self.robot.read_only_reason is not None or w is None or w.parts is None:
                return {}
            if self._view is None:
                self._view = model_view(w)
                zone = _intake_zone(w)
                if zone is not None:      # only a robot with one: a robot without keeps its view JSON as it was
                    self._view["intake_zone"] = zone
                marks = _launcher_marks(w)
                if marks is not None:
                    self._view["launcher_marks"] = marks
            return self._view

    def _base_dir(self) -> Path:
        return (self.robot or self.scenario or self.test).path.parent

    def library(self) -> dict:
        """Read from disk on every call (the page asks again whenever it gets focus back, #218), outside the lock: a
        big team folder takes a while (60 part folders and 20 ideas: about 90 ms), and edits needn't wait for it."""
        with self._lock:
            base = self._base_dir()
            extra = list(self.extra_folders)
        dirs = [base, base / "parts", *extra]   # parts/ is where the FreeCAD exporter puts them
        # Bench ideas: in the config's folder, each of its immediate subfolders (ideas/) and the added folders
        try:
            subs = sorted(p for p in base.iterdir() if p.is_dir() and not p.name.startswith("."))
        except OSError:
            subs = []
        return {"stock": library.stock(), "folders": library.folders(dirs, base),
                "ideas": library.ideas([base, *subs, *extra], base)}

    def add_folder(self, path) -> dict:
        if not isinstance(path, str) or not path.strip():
            raise ApiError(400, i18n.t("path must be a folder path"))
        p = Path(path).expanduser()
        with self._lock:
            if not p.is_absolute():
                p = self._base_dir() / p
            p = p.resolve()
            if not p.is_dir():
                raise ApiError(400, i18n.t("{path} is not a folder", path=p))
            if p not in self.extra_folders:
                self.extra_folders.append(p)
        return {"ok": True}

    def _require_robot_writable(self) -> None:
        self._robot_words()
        if self.robot is None:
            raise ApiError(409, self.robot_missing)
        if self.robot.read_only_reason is not None:
            raise ApiError(409, self.robot.read_only_reason)

    def _stock_of(self, name) -> str | None:
        for p in edits.parts(self.robot.doc):
            if p.get("name") == name:
                return _plain(p.get("stock"))
        return None

    def _apply(self, op: str, b: dict):
        name = b.get("name")
        if op == "add":
            path = b.get("path")
            pos = b.get("pos")
            if pos is None:     # a part from a CAD import goes where the CAD has it
                pos = self._cad_pos(self.robot.doc, path, b.get("attach"))
            if isinstance(path, str) and path.strip() and not _FOLDER_PLACEHOLDER.search(path):
                portable = self._portable((self._base_dir() / Path(path).expanduser()).resolve(), self._base_dir())
                path = portable if portable.startswith("{") else path
            bench = b.get("bench")
            if isinstance(bench, str) and bench.strip() and not _FOLDER_PLACEHOLDER.search(bench):
                portable = self._portable((self._base_dir() / Path(bench).expanduser()).resolve(), self._base_dir())
                bench = portable if portable.startswith("{") else bench
            return lambda doc: edits.add_part(doc, name=name, stock=b.get("stock"), path=path, bench=bench,
                                              attach=b.get("attach"), pos=pos, rot=b.get("rot"),
                                              params=b.get("params"), ids=b.get("ids"),
                                              defaults=_stock_defaults(b.get("stock")))
        if op == "remove":
            return lambda doc: edits.remove_part(doc, name)
        if op == "rename":
            return lambda doc: edits.rename_part(doc, name, b.get("new_name"))
        if op == "attach":
            return lambda doc: edits.set_attach(doc, name, b.get("attach"), b.get("pos"), b.get("rot"))
        if op == "params":
            defaults = _stock_defaults(self._stock_of(name))
            return lambda doc: edits.set_params(doc, name, b.get("params") or {}, defaults)
        if op == "ids":
            return lambda doc: edits.set_ids(doc, name, b.get("ids") or {})
        if op == "start":
            keys = ("range", "pose", "named", "keep_pose", "floor_balls")
            return lambda doc: edits.set_start(doc, {k: b[k] for k in keys if k in b}, self.robot.path.parent)
        if op == "practice":
            return lambda doc: edits.set_practice(doc, b.get("mode"))
        if op == "battery":
            return lambda doc: edits.set_battery(doc, {k: b[k] for k in ("nominal_voltage", "resistance") if k in b})
        if op == "inspection":
            return lambda doc: edits.set_inspection(doc, {k: b[k] for k in ("on", "key", "value") if k in b})
        if op == "shooter":
            world = self.result.world if self.result is not None and self.result.ok else None
            mounts = ([f"{i.name}.{m.name}" for i in world.parts.instances for m in i.part.mounts]
                      if world is not None and world.parts is not None else [])
            rng = world.parts.range if world is not None and world.parts is not None else None
            piece = getattr(getattr(rng, "range", None), "piece_kind", None)
            dios = dio_channels(world) if world is not None else set()
            cfg_dir = self.robot.path.parent
            return lambda doc: shooter_edits.apply(doc, b, mounts=mounts, taken_dios=dios, piece=piece,
                                                   cfg_dir=cfg_dir)
        if op == "match":    # the config's [match], as the scenario's row edits its own
            return lambda doc: scenario_edits.set_match(doc, b.get("key"), b.get("value"), where="match")
        if op == "match_devices":
            return lambda doc: edits.match_devices(doc, b.get("matches"))
        if op == "motor":
            world = self.result.world if self.result is not None and self.result.ok else None
            motor_slots = {m.name for m in world.motors} if world is not None else None
            return lambda doc: edits.set_motor(doc, b.get("slot"), motor_slots=motor_slots,
                                               **{k: b[k] for k in ("neutral", "invert") if k in b})
        if op == "snap":
            world = self.result.world if self.result is not None and self.result.ok else None
            mine = b.get("mine")

            def fn(doc):
                p = next((x for x in edits.parts(doc) if x.get("name") == name), None)
                if p is None or "bench" not in p:
                    raise EditError(f"{name}/snap", i18n.t("only a Bench idea part snaps; {name} isn't one",
                                                           name=repr(name)))
                if world is None or world.parts is None:
                    raise EditError(f"{name}/snap", i18n.t("Snap needs the robot to load; fix its errors first"))
                part = {k: _plain(p.get(k)) for k in ("name", "pos", "rot") if k in p}
                try:
                    pos = snap.snapped_pos(world, part, (mine.get("kind"), mine.get("box"))
                                           if isinstance(mine, dict) and mine.get("box") is not None else None,
                                           b.get("target"))
                except ValueError as e:
                    raise EditError(f"{name}/snap", str(e)) from None
                edits.set_pos(doc, name, pos)
            return fn
        if op == "handoff":
            removed: list[str] = []
            fn = lambda doc: removed.extend(edits.set_handoff(doc, name, b.get("role")))  # noqa: E731
            fn.removed = removed      # what the committed edit removed, for its answer
            return fn
        raise ApiError(400, i18n.t("unknown op {op} (add, remove, rename, attach, params, ids, start, practice, battery, inspection, shooter, match, match_devices, motor, handoff, snap)",
                                   op=repr(op)))

    def edit(self, body: dict) -> tuple[int, dict]:
        with self._lock:
            self._check_fresh(body, lambda: self.robot_version)
            self._require_robot_writable()
            fn = self._apply(body.get("op"), body)
            status, out = self._commit(fn)
            if body.get("op") == "handoff" and out.get("ok"):
                out["removed"] = list(fn.removed)
            if body.get("op") == "rename" and out.get("ok") and body.get("new_name") != body.get("name"):
                out["scenarios"], out["tests"] = self._naming_files(body.get("name"), body.get("new_name"))
            if body.get("op") == "match_devices" and out.get("ok"):
                out["restarting"], problem = self._restart_live()
                if problem is not None:
                    out["restart_problem"] = problem
            return status, out

    # -- a rename followed into the scenario files (issue #219) and the block tests (#389) --------------------------
    def _rename_folders(self) -> list[Path]:
        """Where the scenarios and block tests that use the robot are looked for, as the Scenario tab's config list
        looks for a scenario's robots the other way round: the robot's folder, the working folder, its configs/ and
        scenarios/, and the open scenario's and the open test's folders."""
        out = [self.robot.path.parent, self.cwd, self.cwd / "configs", self.cwd / "scenarios"]
        if self.scenario is not None:
            out.append(self.scenario.path.parent)
        if self.test is not None:
            out.append(self.test.path.parent)
        return out

    def _file_renames(self, old: str, new: str) -> list[tuple[str, Path, bytes, str, list[dict]]]:
        """(kind: "scenario" or "test", file, its bytes, the text renamed, the changes) of each scenario, then each
        block test, that uses the robot and names part `old`, the robot now having `new` instead. Called with
        self._lock held."""
        w = self._robot_world()
        if w is None:
            return []
        folders = self._rename_folders()
        out = []
        for kind, files, rewrite, names_of in (
                ("scenario", scenario_rename.scenarios_of(self.robot.path, folders), scenario_rename.rewrite,
                 scenario_rename.names_of),
                ("test", scenario_rename.tests_of(self.robot.path, folders), scenario_rename.rewrite_test,
                 scenario_rename.test_names_of)):
            names = names_of(w) if files else None      # the robot's names only when a file may need them
            for f in files:
                try:
                    raw = f.read_bytes()
                    text = raw.decode("utf-8")
                except (OSError, UnicodeDecodeError):
                    continue
                renamed, changes = rewrite(text, old, new, names)
                if changes:
                    out.append((kind, f, raw, renamed, changes))
        return out

    def _naming_files(self, old: str, new: str) -> tuple[list[dict], list[dict]]:
        """The rename's answer: (scenarios, tests), each [{path (shown, "/"-separated), file (absolute), stamp (the
        bytes' sha256, for the update to check the file is as listed), changes}]: the scenarios and the block tests
        that still name part `old`."""
        out: dict[str, list[dict]] = {"scenario": [], "test": []}
        for kind, f, raw, _, ch in self._file_renames(old, new):
            out[kind].append({"path": Path(self._display(f)).as_posix(), "file": str(f),
                              "stamp": hashlib.sha256(raw).hexdigest(), "changes": ch})
        return out["scenario"], out["test"]

    def rename_in_scenarios(self, body: dict) -> tuple[int, dict]:
        """POST /api/robot/scenarios/rename: rewrite part `old`'s names to `new` in the listed scenario and block test
        files (the rename's answer's file and stamp each). A file that isn't one of the robot's scenarios or tests
        naming the part, or that changed since it was listed, is refused and left as it is. The open scenario's update
        is its own edit (the Scenario tab's Undo takes it back); none of it is on the robot's undo stack."""
        old, new, files = body.get("old"), body.get("new"), body.get("files")
        if not (isinstance(old, str) and isinstance(new, str) and isinstance(files, list)
                and all(isinstance(x, dict) and isinstance(x.get("file"), str) and isinstance(x.get("stamp"), str)
                        for x in files)):
            raise ApiError(400, i18n.t("body must be {old, new, files: [{file, stamp}]}"))
        with self._lock:
            self._sync()
            self._require_robot_writable()
            have = {_plain(p.get("name")) for p in edits.parts(self.robot.doc)}
            if new not in have or old in have:
                return 200, {"ok": False, "errors": [{"field": "status", "message": i18n.t(
                    "the robot has no part {new} in place of {old} now (was the rename undone?); no file was "
                    "changed", new=new, old=old)}]}
            found = {f: (raw, text, ch) for _, f, raw, text, ch in self._file_renames(old, new)}
            done, refused = [], []
            for x in files:
                f = Path(x["file"]).resolve()
                shown = Path(self._display(f)).as_posix()
                if f not in found:
                    refused.append({"path": shown, "file": str(f), "message": i18n.t(
                        "not a scenario or test file of this robot that names {old}; left as it is", old=old)})
                    continue
                raw, text, changes = found[f]
                if hashlib.sha256(raw).hexdigest() != x["stamp"]:
                    refused.append({"path": shown, "file": str(f), "message": i18n.t(
                        "it changed on disk since it was listed; nothing was written to it")})
                    continue
                try:
                    self._write_scenario(f, raw, text)
                except (FileChanged, HeldFileChanged):
                    refused.append({"path": shown, "file": str(f), "message": i18n.t(
                        "it changed on disk since it was listed; nothing was written to it")})
                    continue
                except (OSError, EditError) as e:
                    refused.append({"path": shown, "file": str(f), "message": i18n.t(
                        "can't write the file: {why}", why=getattr(e, "message", e))})
                    continue
                done.append({"path": shown, "file": str(f), "changes": changes})
            return 200, {"ok": True, "files": done, "refused": refused}

    def _write_scenario(self, f: Path, raw: bytes, text: str) -> None:
        """Write `text` over the scenario or test file `f`, still `raw` on disk: the open scenario through its
        document (its own undo step), another file atomically (the open test then reads it at once). Called with
        self._lock held."""
        sc = self.scenario
        if sc is not None and sc.path == f:
            sc.commit(text)          # FileChanged when the file changed meanwhile
            self._scenario_changed(scenario_validate.check(sc.text, sc.path))
            return
        self._replace_listed(f, raw, text)
        if self.test is not None and self.test.path == f:
            self.test.reload_if_changed()

    def _replace_listed(self, f: Path, raw: bytes, text: str) -> None:
        """Write `text` over `f` atomically, refused (FileChanged) when `f` is no longer `raw`."""
        fd = tempfile.NamedTemporaryFile(dir=f.parent, delete=False, prefix=f.name + ".", suffix=".tmp")
        try:
            with fd:
                fd.write(text.encode("utf-8"))
                fd.flush()
                os.fsync(fd.fileno())
            os.chmod(fd.name, f.stat().st_mode & 0o7777)
            replace_file(fd.name, f, lambda: f.read_bytes() == raw)
        except BaseException:
            try:
                os.unlink(fd.name)
            except FileNotFoundError:
                pass
            raise

    def _restart_live(self) -> tuple[bool, str | None]:
        """Ask the live session on the robot document to restart after its IDs changed: (restarting, why not, when
        it couldn't: an unsaved recording). The restart runs on its own thread; /api/robot/devices' restart says
        how it went. Called with self._lock held."""
        st = self.live.status()
        if st["state"] not in ("starting", "running", "paused") or st["config"] is None \
                or Path(st["config"]) != self.robot.path.resolve():
            return False, None
        try:
            self.live.restart()
        except UnsavedRecording as e:
            return False, f"the running robot wasn't restarted with the new IDs: {e}"
        except LiveError:
            return False, None    # it ended meanwhile
        return True, None

    def _commit(self, fn) -> tuple[int, dict]:
        """Apply the edit `fn` to the robot document and write it when the result validates, or, while the file has
        errors, when it adds none (_robot_refusal; one undo step). Called with self._lock held, the document
        writable."""
        try:
            candidate = self.robot.apply(fn)
        except EditError as e:
            return 200, {"ok": False, "errors": [{"field": e.field, "message": e.message}]}
        except (TypeError, ValueError, AttributeError) as e:   # malformed JSON values from a client
            return 200, {"ok": False, "errors": [{"field": "status", "message": f"bad edit: {e}"}]}
        res = validate.check(candidate, self.robot.path)
        refused = self._robot_refusal(candidate, res)
        if refused is not None:
            return 200, {"ok": False, "errors": refused}
        if res.ok and res.world.parts is None:
            return 200, {"ok": False, "errors": [{"field": "status", "message": _hand_written()}]}
        try:
            self.robot.commit(candidate)
        except FileChanged as e:
            self._sync()
            raise ApiError(409, e.message) from None
        except EditError as e:
            return 200, {"ok": False, "errors": [{"field": e.field, "message": e.message}]}
        except OSError as e:
            return 200, {"ok": False, "errors": [{"field": "status", "message": i18n.t("can't write the file: {why}",
                                                                                       why=e)}]}
        self._view = self._scenario_view = self._signals = None
        self.result = res
        self.robot.read_only_reason = self._read_only_for(res)   # None, unless the edit removed the last part
        self._robot_lang = words_key()
        self._parts_seen = self._parts_look()
        if self.test is not None:      # its palette and problems: an edit can change the field or the parts
            self.test.refresh(self._robot_world(), self._robot_problem())
        self._revalidate_scenario(bump=True)
        self._changed.notify_all()
        return 200, {"ok": True, "version": self.robot.version}

    def history(self, which: str, body: dict) -> tuple[int, dict]:
        with self._lock:
            self._check_fresh(body, lambda: self.robot_version)
            self._require_robot_writable()
            target = self.robot.peek_undo() if which == "undo" else self.robot.peek_redo()
            if target is None:
                return 200, {"ok": False, "errors": [{"field": "status", "message": _nothing_to(which)}]}
            res = validate.check(target, self.robot.path)   # the world may have changed (a deleted part folder)
            errs = self._robot_refusal(target, res)        # the edits' rule: no error added
            if errs is None and res.ok and res.world.parts is None:
                errs = [{"field": "status", "message": _hand_written()}]
            if errs is not None:
                return 200, {"ok": False, "errors": [{"field": e["field"], "message": _cant(which, e["message"])}
                                                      for e in errs]}
            try:
                self.robot.undo() if which == "undo" else self.robot.redo()
            except FileChanged as e:
                self._sync()
                raise ApiError(409, e.message) from None
            except OSError as e:
                raise ApiError(500, i18n.t("can't write the file: {why}", why=e)) from None
            self._revalidate()
            self._revalidate_scenario(bump=True)
            return 200, {"ok": True, "version": self.robot.version}
