// The Robot tab's intake zone handles (#338): [shooter.intake]'s box in the 3D view (view3d.js) gets the bench shape
// editor's arrows and face squares (handles_core.js), along its mount's own axes. A drag snaps pos (in the mount's
// frame, as the file writes it) and size to 0.5 in or 10 mm a step, keeps each side at least one step, previews the
// box and on release sends one edit: the op shooter's set of intake.pos and intake.size together (one Undo), at the
// robot version the drag began at. The zone doesn't turn here: its axes are its mount's.
//
// zoneSource(meshOf) -> the handles' source (handles_core.js attachHandles ctx.source); meshOf() is the zone's drawn
// box or null. The view's zone (store.view.intake_zone) is {pos, quat, size, origin, axes} in the world (app_robot.py
// _intake_zone): pos = axes^T (center - origin).

import * as THREE from "three";
import { AXES, E, V, geom, snapFrom, scaleAlong } from "./handles_core.js";
import { edit, store } from "./app.js";
import { units } from "./units.js";
import { t } from "./i18n.js";

export const ZONE = "zone";        // the handles' selection: the zone
const STEP = { imperial: 0.0127, metric: 0.01 };   // m: bench_fields.js STEP_SI's length step
const step = () => STEP[units.system] || STEP.metric;
const tidy = (x) => { const r = Math.round(x * 1e6) / 1e6; return r === 0 ? 0 : r; };
const fmtLen = (si) => units.fmt(si, "length");

const zone = () => (store.view && store.view.intake_zone) || null;
const settings = () => store.state && store.state.shooter_settings;

// The zone as the handles see it: its center, turn and full size in the world, its mount's frame, and pos as written.
function stateOf() {
  const z = zone();
  if (!z) return null;
  const R = new THREE.Matrix3().set(...z.axes.flat());
  const q = new THREE.Quaternion(z.quat[1], z.quat[2], z.quat[3], z.quat[0]);   // MuJoCo's w, x, y, z
  const c = V(z.pos), o = V(z.origin);
  const pos = c.clone().sub(o).applyMatrix3(R.clone().transpose()).toArray();
  const dirs = AXES.map((a) => E[a].clone().applyQuaternion(q));
  return { inst: ZONE, section: "inlet", c, mid: c, q, size: [...z.size], pos, dirs, affected: [ZONE] };
}

function specs(st) {
  const moves = AXES.map((axis, k) => ({ kind: "move", axis, keys: ["pos"], dir: st.dirs[k].toArray() }));
  const faces = AXES.flatMap((axis) => ["+", "-"].map((s) => ({ kind: "face", axis, face: `${s}${axis}`, keys: ["size", "pos"] })));
  return [...moves, ...faces];
}

function compute(spec, st, s) {
  const g = geom(spec, st), out = { pairs: [], label: "", M: new THREE.Matrix4() };
  const k = AXES.indexOf(spec.axis), d = step();
  const pos = [...st.pos], size = [...st.size];
  if (spec.kind === "move") {
    pos[k] = snapFrom(st.pos[k], s, d);
    const T = st.dirs[k].clone().multiplyScalar(pos[k] - st.pos[k]);
    out.M.makeTranslation(T.x, T.y, T.z);
    out.label = t("{axis} {value}", { axis: spec.axis, value: fmtLen(pos[k]) });
  } else if (spec.kind === "face") {
    const s0 = st.size[k];
    size[k] = Math.max(snapFrom(s0, s, d), Math.min(d, s0));      // never below a step (or what it was, when less)
    const sign = spec.face[0] === "-" ? -1 : 1;
    pos[k] = st.pos[k] + (sign * (size[k] - s0)) / 2;                 // the other side stays where it is
    const fixed = st.c.clone().addScaledVector(g.dir, -s0 / 2);
    out.M = scaleAlong(g.dir, size[k] / s0, fixed);
    out.label = t("{axis} {value}", { axis: spec.axis, value: fmtLen(size[k]) });
  } else return out;
  if (pos.some((x, j) => x !== st.pos[j])) out.pairs.push(["intake.pos", pos.map(tidy)]);
  if (size.some((x, j) => x !== st.size[j])) out.pairs.push(["intake.size", size.map(tidy)]);
  return out;
}

export function zoneSource(meshOf) {
  return {
    editable: (sel) => sel === ZONE && !!zone() && !!meshOf() && !!(store.state && !store.state.read_only)
      && !!(settings() && settings().editable),
    stateOf,
    specs,
    compute,
    allowed: (pairs) => pairs.every(([key, v]) => key !== "intake.size" || v.every((x) => x > 0)),
    version: () => store.state && store.state.version,
    drawn: () => store.view,
    stamp: () => zone(),
    units: () => units.system,
    modifierDrags: false,     // Shift + drag is the view's pan here: the face drags only while the handles show
    send: async (pairs, version) => {
      const p = pairs();
      if (!p) return false;
      const r = await edit("shooter", { action: "set", values: Object.fromEntries(p), version });
      return r.ok;
    },
  };
}
