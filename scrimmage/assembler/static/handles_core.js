// The drag handles the 3D editors share: arrows to move a shape, squares on its faces to resize it and rings to turn
// it, each dragged, drawn over the view a constant size on screen. The bench shape editor's (bench_handles.js, which
// says what each Bench entry gets and what a drag of it writes) and the Robot tab's intake zone's (view3d.js,
// zone_handles.js) are this. They show only while they are turned on (setShown); whether they show or not,
// Ctrl (⌘ on macOS) + drag on a face of the selected shape resizes that face, Shift + drag on one moves the shape
// along that face's axis, and Ctrl+Shift + drag on one turns it about that face's axis (the ring most along it),
// unless the source says modifierDrags: false (then only while shown). Anything else is the camera's (orbitpivot.js).
//
//   attachHandles(ctx) -> {update(selection), render(), dispose(), dragging, settling, list, label, handleTo(i, amount),
//   pickAt(x, y), colors, setShown(on), shown}
//       ctx: {base (the view, view_base.js createView's: its camera, renderer, host, pick and places on screen),
//       meshesOf(selection) (its drawn objects that show), tip(text | null, event), onPreview(on), requestRender(),
//       source}. The source is what the handles are on:
//         editable(sel)          may `sel` be dragged now
//         stateOf(sel)           its state in SI ({c, mid, q, size, u, ...: what geom and compute read; affected,
//                                carries: what the preview moves}), or null
//         specs(st)              its handles: [{kind: "move" | "face" | "turn", axis, face?, keys, dir?, along?}]
//         compute(spec, st, s)   what a drag by s (m, or degrees for a ring) makes: {pairs, label, M (the preview)}
//         allowed(pairs)         whether a drag's pairs may be sent (inside each key's limit)
//         version()              what the drawn shapes are of (a drag's edit is sent at the version it began at)
//         drawn()                the view payload the shapes were drawn from (a new one: they were drawn again)
//         stamp()                changes when the shapes' values change (the handles are made again)
//         units()                the Units setting (a change makes them again: their labels)
//         send(pairs(), version, firstKey) -> Promise<ok>   the release's one edit; pairs() worked out again then
//         modifierDrags          false: the Ctrl/Shift face drags only while the handles show
//       A press on a handle is seen before the camera's listeners (the host's capture phase) and stops there. A drag
//       follows the pointer along the handle's line (move, resize) or about its ring (turn), previews the shapes
//       moved, and on release sends one edit with every key it changed (one Undo). Esc during a drag cancels it and
//       sends nothing.

import * as THREE from "three";
import { axisColor, ringAxis } from "./bench_axes.js";
import { theme } from "./theme.js";
import { h } from "./app.js";
import { t } from "./i18n.js";

export const WHITE = new THREE.Color(1, 1, 1);   // a hovered handle is its axis color lightened toward white

export const AXES = ["x", "y", "z"];
export const E = { x: new THREE.Vector3(1, 0, 0), y: new THREE.Vector3(0, 1, 0), z: new THREE.Vector3(0, 0, 1) };
export const PX = { move: 60, face: 12, turn: 50 };   // on screen: an arrow's length, a square's side, a ring's radius
export const DEG = Math.PI / 180;
export const isNum = (x) => typeof x === "number" && Number.isFinite(x);
export const vec3 = (v) => Array.isArray(v) && v.length === 3 && v.every(isNum);
export const V = (a) => new THREE.Vector3(...a);

// The axis a direction is most along.
export function dominant(u) {
  const v = vec3(u) ? u : [0, 1, 0];
  let k = 0;
  for (let j = 1; j < 3; j++) if (Math.abs(v[j]) > Math.abs(v[k]) + 1e-12) k = j;
  return AXES[k];
}

// -- where a handle is, and what dragging it by s (meters, or degrees for a ring) makes ---------------------------
export function perpDir(u, axis) {
  const d = E[axis].clone().addScaledVector(u, -E[axis].dot(u));
  if (d.lengthSq() > 1e-12) return d.normalize();
  return new THREE.Vector3().crossVectors(u, Math.abs(u.z) < 0.9 ? E.z : E.x).normalize();
}

export function geom(spec, st) {
  if (spec.kind === "move") {
    const dir = spec.dir ? V(spec.dir).normalize() : spec.along ? st.u.clone() : E[spec.axis].clone();
    return { origin: st.mid.clone(), dir };
  }
  if (spec.kind === "face") {
    const sign = spec.face[0] === "-" ? -1 : 1;
    if (spec.face === "rim") {   // a bar's part way along it, clear of the arrows at its middle
      const dir = spec.dir ? V(spec.dir).normalize() : perpDir(st.u, spec.axis), along = st.section === "bar" ? st.L * 0.3 : 0;
      return { origin: st.mid.clone().addScaledVector(st.u, along).addScaledVector(dir, st.D / 2), dir };
    }
    if (spec.face.endsWith("side")) { const dir = st.u.clone().multiplyScalar(sign); return { origin: st.c.clone().addScaledVector(dir, st.W / 2), dir }; }
    if (spec.face.endsWith("end")) { const dir = st.u.clone().multiplyScalar(sign); return { origin: (sign > 0 ? st.b : st.a).clone(), dir }; }
    const k = AXES.indexOf(spec.axis);
    const dir = E[spec.axis].clone().applyQuaternion(st.q).multiplyScalar(sign);
    return { origin: st.c.clone().addScaledVector(dir, st.size[k] / 2), dir, k };
  }
  let normal;
  if (spec.keys.includes("rot_deg")) normal = ringAxis(spec.axis, st.rot);
  else if (st.section === "curve") normal = E[spec.axis].clone();
  else normal = perpDir(st.u, spec.axis);
  return { origin: st.mid.clone(), normal: normal.normalize() };
}

export const clean = (x) => Math.round(x * 1e9) / 1e9;
export const snap = (x, step) => clean(Math.round(x / step) * step);
// x0 moved by dx, on the step; x0 itself while the move hasn't reached another step (a value off the step isn't
// pulled onto it by a press that doesn't move)
export const snapFrom = (x0, dx, step) => { const y = snap(x0 + dx, step); return y === snap(x0, step) ? x0 : y; };

export function around(m, p) {
  return new THREE.Matrix4().makeTranslation(p.x, p.y, p.z).multiply(m).multiply(new THREE.Matrix4().makeTranslation(-p.x, -p.y, -p.z));
}
export function scaleAlong(d, f, about) {   // stretch by f along unit d, about a point
  const k = f - 1, { x, y, z } = d;
  return around(new THREE.Matrix4().set(1 + k * x * x, k * x * y, k * x * z, 0, k * y * x, 1 + k * y * y, k * y * z, 0,
    k * z * x, k * z * y, 1 + k * z * z, 0, 0, 0, 0, 1), about);
}
export function scaleAcross(u, f, about) {   // stretch by f square to unit u, about a point
  const k = 1 - f, { x, y, z } = u;
  return around(new THREE.Matrix4().set(f + k * x * x, k * x * y, k * x * z, 0, k * y * x, f + k * y * y, k * y * z, 0,
    k * z * x, k * z * y, f + k * z * z, 0, 0, 0, 0, 1), about);
}
export const turnAbout = (q, about) => around(new THREE.Matrix4().makeRotationFromQuaternion(q), about);

// -- the handles in the view -------------------------------------------------------------------------------------------
const isMac = () => /Mac|iPhone|iPad/.test(navigator.platform || "");
function tipOf(spec) {
  const mod = isMac() ? "⌘" : t("Ctrl");
  if (spec.kind === "move") return spec.along ? t("Drag to slide it along its shaft") : t("Drag to move along {axis} (Shift+drag a face)", { axis: spec.axis });
  if (spec.kind === "face") return t("Drag to resize ({key}+drag a face)", { key: mod });
  return t("Drag to turn about {axis}", { axis: spec.axis });
}

export function attachHandles(ctx) {
  const { base, source: src } = ctx;
  const { camera, renderer, canvas, host } = base;
  const overlay = new THREE.Scene();
  const geoms = {
    shaft: new THREE.CylinderGeometry(0.035, 0.035, 0.78, 8).translate(0, 0.39, 0),
    cone: new THREE.ConeGeometry(0.1, 0.22, 14).translate(0, 0.89, 0),
    arrowPick: new THREE.CylinderGeometry(0.13, 0.13, 0.85, 8).translate(0, 0.575, 0),
    square: new THREE.BoxGeometry(1, 1, 1),
    squarePick: new THREE.BoxGeometry(1.5, 1.5, 1.5),
    ring: new THREE.TorusGeometry(1, 0.035, 8, 72),
    ringPick: new THREE.TorusGeometry(1, 0.15, 6, 48),
  };
  const pickMat = new THREE.MeshBasicMaterial({ visible: false });
  const label = h("div", { class: "view-tip bench-drag-label", hidden: true });
  host.append(label);
  let handles = [];        // {spec, origin, dir | normal, obj, pick, mat}
  let hot = null;          // the handle under the pointer
  let drag = null;         // the drag going on
  let held = null;         // a released drag's preview, kept until its edit lands (or is refused)
  let last = {};           // what the handles were made for
  let shown = false;       // drawn and picked (setShown); worked out either way, for the modifier drags
  let ray = null;          // the base's raycaster, from the last rayAt

  // the base's pick and place on screen: by the camera and shapes as they are now, though no frame has been drawn
  // since they moved
  function rayAt(x, y) {
    ray = base.ray(x, y);
    return ray && ray.ray;
  }
  const toScreen = (v) => base.toScreen(v);
  // world length of one pixel at point p
  function pxAt(p) {
    camera.updateMatrixWorld();
    const f = new THREE.Vector3(0, 0, -1).transformDirection(camera.matrixWorld);
    const depth = Math.max(p.clone().sub(camera.position).dot(f), camera.near);
    return (2 * Math.tan((camera.fov * DEG) / 2) * depth) / (canvas.clientHeight || 1);
  }

  // a handle's axis color (the theme's), lightened toward white while hovered
  function tint(hd) {
    hd.mat.color.copy(axisColor(hd.spec.axis));
    if (hd === hot) hd.mat.color.lerp(WHITE, 0.45);
  }
  const stopTheme = theme.onChange(() => { for (const hd of handles) tint(hd); ctx.requestRender(); });

  function clearHandles() {
    for (const hd of handles) { overlay.remove(hd.obj); hd.mat.dispose(); }
    handles = [];
    hot = null;
  }
  function makeObj(spec) {
    const mat = new THREE.MeshBasicMaterial({ color: axisColor(spec.axis), depthTest: false, depthWrite: false, transparent: true, opacity: 0.95 });
    const obj = new THREE.Group();
    let pick;
    if (spec.kind === "move") { obj.add(new THREE.Mesh(geoms.shaft, mat), new THREE.Mesh(geoms.cone, mat)); pick = new THREE.Mesh(geoms.arrowPick, pickMat); }
    else if (spec.kind === "face") { obj.add(new THREE.Mesh(geoms.square, mat)); pick = new THREE.Mesh(geoms.squarePick, pickMat); }
    else { obj.add(new THREE.Mesh(geoms.ring, mat)); pick = new THREE.Mesh(geoms.ringPick, pickMat); }
    obj.add(pick);
    obj.traverse((o) => { o.renderOrder = 20; });
    return { obj, pick, mat };
  }

  function rebuild(sel) {
    clearHandles();
    if (!src.editable(sel)) return;
    const st = src.stateOf(sel);
    if (!st) return;
    for (const spec of src.specs(st)) {
      const g = geom(spec, st);
      const o = makeObj(spec);
      overlay.add(o.obj);
      handles.push({ spec, ...g, ...o });
    }
  }

  // The preview transform now (a drag's, or a released one's until its edit lands).
  const previewM = () => (drag && drag.cur ? drag.cur.M : held ? held.M : null);

  // Each handle where it is (moved with the preview), turned to its line or ring, a constant size on screen.
  function place() {
    const M = previewM();
    for (const hd of handles) {
      const o = M ? hd.origin.clone().applyMatrix4(M) : hd.origin.clone();
      hd.obj.position.copy(o);
      hd.obj.scale.setScalar(pxAt(o) * PX[hd.spec.kind]);
      if (hd.spec.kind === "turn") hd.obj.quaternion.setFromUnitVectors(E.z, M ? hd.normal.clone().transformDirection(M) : hd.normal);
      else hd.obj.quaternion.setFromUnitVectors(E.y, M ? hd.dir.clone().transformDirection(M) : hd.dir);
      hd.obj.updateMatrixWorld(true);
    }
  }

  function pickAt(x, y) {
    if (!shown || !handles.length) return null;
    place();
    if (!rayAt(x, y)) return null;
    const hits = ray.intersectObjects(handles.map((hd) => hd.pick), false);
    return hits.length ? handles.find((hd) => hd.pick === hits[0].object) : null;
  }

  // A point on handle hd that shows on screen and picks it: {screen, world}, or null.
  function grabOf(hd) {
    place();
    const o = hd.obj.position, px = pxAt(o) * PX[hd.spec.kind];
    const cands = [];
    if (hd.spec.kind === "move") {
      const d = new THREE.Vector3(0, 1, 0).applyQuaternion(hd.obj.quaternion);
      for (const f of [0.92, 0.85, 0.7, 0.55, 0.4]) cands.push(o.clone().addScaledVector(d, px * f));
    } else if (hd.spec.kind === "face") cands.push(o.clone());
    else {
      const n = new THREE.Vector3(0, 0, 1).applyQuaternion(hd.obj.quaternion);
      const u1 = new THREE.Vector3(1, 0, 0).applyQuaternion(hd.obj.quaternion), u2 = new THREE.Vector3().crossVectors(n, u1);
      for (let k = 0; k < 24; k++) {
        const a = k * 15 * DEG;
        cands.push(o.clone().addScaledVector(u1, px * Math.cos(a)).addScaledVector(u2, px * Math.sin(a)));
      }
    }
    for (const w of cands) {
      const p = toScreen(w);
      if (p && pickAt(p.x, p.y) === hd) return { screen: p, world: w };
    }
    return null;
  }

  // -- dragging -------------------------------------------------------------------------------------------------------
  // The point on the line p + s d nearest the ray: its s, or null when the line runs along the ray.
  function lineParam(r, p, d) {
    const w0 = p.clone().sub(r.origin);
    const b = d.dot(r.direction), den = 1 - b * b;
    if (den < 1e-6) return null;
    return (b * r.direction.dot(w0) - d.dot(w0)) / den;
  }
  // A ring's angle (radians, about its normal) of the ray's point on its plane, or null when seen edge on.
  function ringAngle(r, dr) {
    const den = dr.n.dot(r.direction);
    if (Math.abs(den) < 0.2) return null;
    const hit = r.origin.clone().addScaledVector(r.direction, dr.n.dot(dr.pivot.clone().sub(r.origin)) / den);
    const v = hit.sub(dr.pivot);
    return Math.atan2(v.dot(dr.u2), v.dot(dr.u1));
  }

  function begin(e, spec, grab) {
    const st = src.stateOf(last.sel);
    if (!st) return false;
    const g = geom(spec, st);
    const r = rayAt(e.clientX, e.clientY);
    if (!r) return false;
    const dr = { spec, st, version: src.version(), id: e.pointerId, s: 0, cur: null, x0: e.clientX, y0: e.clientY };
    if (spec.kind === "turn") {
      dr.pivot = g.origin;
      dr.n = g.normal;
      dr.u1 = Math.abs(dr.n.z) < 0.9 ? new THREE.Vector3().crossVectors(dr.n, E.z).normalize() : new THREE.Vector3().crossVectors(dr.n, E.x).normalize();
      dr.u2 = new THREE.Vector3().crossVectors(dr.n, dr.u1);
      dr.last = ringAngle(r, dr);
      dr.acc = 0;
      if (dr.last === null) {
        // edge on: the ring is a line on screen, and a drag along it turns it, a ring radius a radian, the way its
        // point nearest the camera goes (the tangent at the press would be lost at the line's ends, where it points
        // into the screen)
        const look = new THREE.Vector3(0, 0, -1).transformDirection(camera.matrixWorld);
        const v = look.clone().negate().addScaledVector(dr.n, look.dot(dr.n));   // toward the camera, in the ring's plane
        if (v.lengthSq() < 1e-12) v.copy(dr.u1);
        v.normalize().multiplyScalar(PX.turn * pxAt(dr.pivot));
        const at = dr.pivot.clone().add(v);
        const tan = new THREE.Vector3().crossVectors(dr.n, v).normalize();
        const a = toScreen(at), b = toScreen(at.clone().addScaledVector(tan, pxAt(at) * 10));
        if (!a || !b) return false;
        const len = Math.hypot(b.x - a.x, b.y - a.y) || 1;
        dr.tangent = [(b.x - a.x) / len, (b.y - a.y) / len];
      }
    } else {
      dr.p = grab || g.origin;
      dr.d = g.dir;
      dr.t0 = lineParam(r, dr.p, dr.d);
      if (dr.t0 === null) return false;
    }
    drag = dr;
    held = null;
    try { canvas.setPointerCapture(e.pointerId); } catch { /* a synthetic event */ }
    ctx.tip(null);
    ctx.onPreview(true);
    follow(e);
    return true;
  }

  function follow(e) {
    const dr = drag;
    const r = rayAt(e.clientX, e.clientY);
    if (!r) return;
    if (dr.spec.kind === "turn") {
      if (dr.tangent) dr.s = (((e.clientX - dr.x0) * dr.tangent[0] + (e.clientY - dr.y0) * dr.tangent[1]) / PX.turn) / DEG;
      else {
        const a = ringAngle(r, dr);
        if (a !== null) {
          let d = a - dr.last;
          while (d > Math.PI) d -= 2 * Math.PI;
          while (d < -Math.PI) d += 2 * Math.PI;
          dr.acc += d;
          dr.last = a;
        }
        dr.s = dr.acc / DEG;
      }
    } else {
      const s = lineParam(r, dr.p, dr.d);
      if (s !== null) dr.s = s - dr.t0;
    }
    dr.cur = src.compute(dr.spec, dr.st, dr.s);
    // (a lone wheel's rod with a move or turn; resized, the rod isn't stretched with it)
    preview(dr.spec.kind === "face" ? dr.st.affected : [...dr.st.affected, ...(dr.st.carries || [])], dr.cur.M);
    const box = host.getBoundingClientRect();
    label.textContent = dr.cur.label;
    label.style.left = `${e.clientX - box.left + 14}px`;
    label.style.top = `${e.clientY - box.top + 14}px`;
    label.hidden = false;
    ctx.requestRender();
  }

  // The shapes of `insts` drawn moved by M (null: as they are).
  let previewed = [];
  function preview(insts, M) {
    unpreview();
    if (!M) return;
    for (const inst of insts) {
      for (const m of ctx.meshesOf(inst)) {
        m.updateMatrix();
        m.matrixAutoUpdate = false;
        m.matrix.premultiply(M);
        m.matrixWorldNeedsUpdate = true;
        previewed.push(m);
      }
    }
  }
  function unpreview() {
    for (const m of previewed) { m.matrixAutoUpdate = true; m.updateMatrix(); m.matrixWorldNeedsUpdate = true; }
    previewed = [];
  }

  function end() {
    if (drag) { try { canvas.releasePointerCapture(drag.id); } catch { /* gone */ } }
    drag = null;
    label.hidden = true;
  }
  function cancel() {
    end();
    held = null;
    unpreview();
    ctx.onPreview(false);
    ctx.requestRender();
  }
  function release() {
    const dr = drag;
    end();
    if (!dr.cur || !dr.cur.pairs.length) { cancel(); return; }
    const { spec, s } = dr, inst = dr.st.inst;
    held = { M: dr.cur.M };
    // worked out again from the file when the edit's turn comes; sent at the version the drag began at, so a change
    // made meanwhile elsewhere refuses it instead of being overwritten
    const pairs = () => {
      const st = src.stateOf(inst);
      const r = st && src.compute(spec, st, s);
      return r && r.pairs.length && src.allowed(r.pairs) ? r.pairs : null;
    };
    const mine = held;
    Promise.resolve(src.send(pairs, dr.version, dr.cur.pairs[0][0])).then((ok) => {
      if (held !== mine) return;   // the view was drawn again (the edit landed) or another drag began
      if (!ok) { held = null; unpreview(); update(last.sel); }   // (the idea may have changed meanwhile)
      ctx.onPreview(false);
      ctx.requestRender();
    });
  }

  // A Ctrl (⌘) or Shift press on a face of the selected shape: {spec, grab} to drag, or null (the camera's). With
  // both, a turn about the pressed face's axis: the ring whose axis is most along the face's normal.
  function faceDrag(e) {
    if (!handles.length) return null;
    if (!rayAt(e.clientX, e.clientY)) return null;
    const hits = ray.intersectObjects(ctx.meshesOf(last.sel).filter((m) => m.isMesh), false).filter((x) => x.face);
    if (!hits.length) return null;
    const hit = hits[0];
    const n = hit.face.normal.clone().transformDirection(hit.object.matrixWorld);
    if (n.dot(ray.ray.direction) > 0) n.negate();   // the side facing the camera
    if ((e.ctrlKey || e.metaKey) && e.shiftKey) {   // turn about the pressed side's normal: the ring most along it
      place();
      let ring = null, bd = -1;
      for (const hd of handles) {
        if (hd.spec.kind !== "turn") continue;
        const d = Math.abs(hd.normal.dot(n));
        if (d > bd) { bd = d; ring = hd; }
      }
      return ring ? { spec: ring.spec, grab: null } : null;
    }
    let best = null, bd = 0.6;
    for (const hd of handles) if (hd.spec.kind === "face" && hd.dir.dot(n) > bd) { bd = hd.dir.dot(n); best = hd; }
    if (e.ctrlKey || e.metaKey) {
      // a wheel's or bar's round side, wherever it is pressed: its diameter, out the way the press faces (its one
      // square is on one side only)
      const rim = handles.find((hd) => hd.spec.kind === "face" && hd.spec.face === "rim");
      const st = rim && src.stateOf(last.sel);
      if (rim && st && Math.abs(n.dot(st.u)) < 0.5) {
        const out = hit.point.clone().sub(st.mid);
        out.addScaledVector(st.u, -out.dot(st.u));
        if (out.lengthSq() > 1e-12) return { spec: { ...rim.spec, dir: out.normalize().toArray() }, grab: hit.point.clone() };
      }
      return best ? { spec: best.spec, grab: hit.point.clone() } : null;
    }
    const moves = handles.filter((hd) => hd.spec.kind === "move");
    if (!moves.length) return null;
    if (moves.length === 1) {   // a wheel sharing its shaft: along the shaft only
      const m = moves[0], c = m.dir.dot(n);
      return Math.abs(c) > 0.9 ? { spec: { ...m.spec, dir: (c >= 0 ? m.dir : m.dir.clone().negate()).toArray() }, grab: hit.point.clone() } : null;
    }
    let dir = best ? best.dir.clone() : null;
    if (!dir) {   // no square for this face: the bench axis nearest it
      const k = [0, 1, 2].reduce((a, j) => (Math.abs(n.getComponent(j)) > Math.abs(n.getComponent(a)) ? j : a), 0);
      dir = E[AXES[k]].clone().multiplyScalar(Math.sign(n.getComponent(k)) || 1);
    }
    return { spec: { kind: "move", axis: dominant(dir.toArray()), keys: ["center"], dir: dir.toArray() }, grab: hit.point.clone() };
  }

  // -- listeners: the host's capture phase sees a press before the canvas (OrbitControls, orbitpivot.js) does --------
  function onDown(e) {
    if (e.target !== canvas || e.button !== 0 || drag || !handles.length) return;
    const hd = pickAt(e.clientX, e.clientY);
    // while the last drag's edit is on its way its handles are where it left them: a press on one waits (it isn't
    // the camera's either), so a quick second drag never starts from the shape as it was before the first
    if (held) { if (hd) { e.stopPropagation(); e.preventDefault(); } return; }
    let ok = false;
    if (hd) ok = begin(e, hd.spec, null);
    else if ((e.ctrlKey || e.metaKey || e.shiftKey) && (shown || src.modifierDrags !== false)) {
      const f = faceDrag(e);
      if (f) ok = begin(e, f.spec, f.grab);
    }
    if (ok) { e.stopPropagation(); e.preventDefault(); }
  }
  function onHover(e) {
    if (drag || e.buttons || e.target !== canvas) return;
    const hd = pickAt(e.clientX, e.clientY);
    if (hd !== hot) {
      const was = hot;
      hot = hd;
      if (was) tint(was);
      if (!hot) canvas.style.cursor = "";
      if (hot) tint(hot);
      ctx.requestRender();
    }
    if (hd) {
      e.stopPropagation();   // a handle's own tip, not the shape's name
      canvas.style.cursor = "grab";
      ctx.tip(tipOf(hd.spec), e);
    }
  }
  function onMove(e) { if (drag && e.pointerId === drag.id) { e.stopPropagation(); follow(e); } }
  function onUp(e) { if (drag && e.pointerId === drag.id) { e.stopPropagation(); release(); } }
  function onCancel(e) { if (drag && e.pointerId === drag.id) cancel(); }
  function onKey(e) {
    if (drag && e.key === "Escape") { e.stopPropagation(); e.preventDefault(); cancel(); }
  }
  // The handles for `sel` (an entry key, or null), made again only when it, the view or the idea changed.
  function update(sel) {
    const now = { sel, view: src.drawn(), merged: src.stamp(), ok: src.editable(sel), units: src.units ? src.units() : null };
    const same = now.sel === last.sel && now.view === last.view && now.merged === last.merged && now.ok === last.ok;
    if (same && now.units === last.units) return;
    // a released drag's edit is drawn when the view comes back: until then its preview (and its handles) stay
    if (held && now.view === last.view && now.sel === last.sel) return;
    if (drag) cancel();
    if (now.view !== last.view) { held = null; previewed = []; }   // the shapes were drawn again: the preview went with them
    else if (!same) { held = null; unpreview(); }
    last = now;
    rebuild(sel);
    ctx.requestRender();
  }

  host.addEventListener("pointerdown", onDown, true);
  host.addEventListener("pointermove", onHover, true);
  canvas.addEventListener("pointermove", onMove);
  canvas.addEventListener("pointerup", onUp, true);
  canvas.addEventListener("pointercancel", onCancel);
  window.addEventListener("keydown", onKey, true);

  return {
    update,
    get shown() { return shown; },
    setShown(on) {
      if (shown === !!on) return;
      shown = !!on;
      if (!shown) { hot = null; canvas.style.cursor = ""; ctx.tip(null); }
      ctx.requestRender();
    },
    render() {
      if (!shown || !handles.length) return;
      place();
      const auto = renderer.autoClear;
      renderer.autoClear = false;
      renderer.clearDepth();
      renderer.render(overlay, camera);
      renderer.autoClear = auto;
    },
    get dragging() { return !!drag; },
    get settling() { return !!held; },   // a released drag's edit not drawn yet
    get label() { return drag ? label.textContent : null; },
    get list() {
      return !shown ? [] : handles.map((hd) => {
        const g = grabOf(hd);
        return { kind: hd.spec.kind, axis: hd.spec.axis, face: hd.spec.face || null, keys: hd.spec.keys, screen: g ? [g.screen.x, g.screen.y] : null };
      });
    },
    // Where to drag handle i to move it by `amount` (meters along it, or degrees about it), from its grab point.
    handleTo(i, amount) {
      const hd = handles[i], g = hd && grabOf(hd);
      if (!g) return null;
      let to;
      if (hd.spec.kind === "turn") {
        const n = new THREE.Vector3(0, 0, 1).applyQuaternion(hd.obj.quaternion);
        to = g.world.clone().sub(hd.obj.position).applyAxisAngle(n, amount * DEG).add(hd.obj.position);
      } else to = g.world.clone().addScaledVector(new THREE.Vector3(0, 1, 0).applyQuaternion(hd.obj.quaternion), amount);
      const p = toScreen(to);
      return p ? [p.x, p.y] : null;
    },
    get colors() { return handles.map((hd) => `#${hd.mat.color.getHexString()}`); },
    pickAt(x, y) { const hd = pickAt(x, y); return hd ? { kind: hd.spec.kind, axis: hd.spec.axis, face: hd.spec.face || null } : null; },
    dispose() {
      cancel();
      stopTheme();
      clearHandles();
      for (const g of Object.values(geoms)) g.dispose();
      pickMat.dispose();
      label.remove();
      host.removeEventListener("pointerdown", onDown, true);
      host.removeEventListener("pointermove", onHover, true);
      canvas.removeEventListener("pointermove", onMove);
      canvas.removeEventListener("pointerup", onUp, true);
      canvas.removeEventListener("pointercancel", onCancel);
      window.removeEventListener("keydown", onKey, true);
    },
  };
}
