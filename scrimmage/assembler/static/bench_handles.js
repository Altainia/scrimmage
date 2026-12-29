// The shape editor's handles (bench_edit.js): on the selected shape, arrows to move it, squares on its faces to resize
// it and rings to turn it, each dragged. They show only while they are turned on (setShown: the view's Handles button,
// or H), so a press on the shape is otherwise the camera's. Whether they show or not, Ctrl (⌘ on macOS) + drag on a
// face of the selected shape resizes that face, Shift + drag on one moves the shape along that face's axis, and
// Ctrl+Shift + drag on one turns it about that face's axis (the ring most along it). Anything else
// is the camera's (orbitpivot.js).
//
//   handlesFor(section, values, info) -> [{kind: "move" | "face" | "turn", axis, face?, keys}]
//       Which handles an entry gets (pure, for tests). `values`: a wheel's {axis}, a bar's {a, b} or {axis}; `info`: a
//       wheel's {shared} (other wheels, or a [[cad]] slot, on its shaft), a shaft's {axis, anchored} (its rod's; a
//       [[cad]] slot drives it too), a CAD part's {line} when its slots drive shafts held to a line (a wheel or another
//       part's slot is on them: bench_view.py _anchors): the axis its joints share, or null. The loader holds every wheel and slotted joint of a shaft on one line (build._add_shafts),
//       so only moves along that line are offered there (ruling R13).
//         plate, inlet, outlet  a move arrow per axis, a square on each of six faces (size: that side only), and for
//                               a plate a ring per rot_deg component (ringAxis: the loader's own composition)
//         wheel                 alone on its shaft: three arrows, the rim (diameter), both sides (width) and two rings
//                               square to its axis; sharing its shaft: one arrow along the shaft, the rim and sides,
//                               no ring (spec call 2: wheels on one shaft stay on its axis line)
//         shaft                 (its rod) three arrows and two rings, carrying every wheel and belt on it in one edit;
//                               with a CAD part's slot on it, one arrow along the shaft (the CAD part isn't carried)
//         bar                   three arrows, its ends (length) and its rim (diameter), two rings square to it
//         curve, cad            three arrows and a ring per axis (a curve's axis and zero_dir turned together; a CAD
//                               part's rot_deg); a CAD part whose slots drive held shafts: one arrow along the line
//                               its joints share, or nothing when they share none
//   attachHandles(ctx) -> {update(selection), render(), dispose(), dragging, list, label, handleTo(i, amount),
//   pickAt(x, y)}
//       setShown(on), shown: whether the handles are drawn and picked (the modifier drags work either way).
//       ctx: {camera, renderer, host (the view's element), view() (the /api/bench/view payload), meshesOf(instance)
//       (its drawn objects that show), valueOf, setKeys (bench.js), hidden(instance), tip(text | null, event),
//       onPreview(on), requestRender()}.
//       Handles are drawn after the view in their own scene, over everything, a constant size on screen. A press on
//       one is seen before the camera's listeners (the host's capture phase) and stops there. A drag follows the
//       pointer along the handle's line (move, resize) or about its ring (turn), snaps in SI to the field's step
//       (bench_fields.js stepOf: 0.5 in or 10 mm, 5 degrees) and keeps to the key's limit (a size never below one
//       step, never refused), moves the shapes as a preview, and on release sends one setKeys with every key it
//       changed (one Undo). Esc during a drag cancels it and sends nothing.

import * as THREE from "three";
import { axisColor, ringAxis } from "./bench_axes.js";
import { theme } from "./theme.js";
import { h } from "./app.js";
import { bench, parseKey, entryOf, drawnVersion, shownIdea } from "./bench.js";
import { included, stepOf, within } from "./bench_fields.js";
import { units } from "./units.js";
import { t } from "./i18n.js";

const WHITE = new THREE.Color(1, 1, 1);   // a hovered handle is its axis color lightened toward white

const AXES = ["x", "y", "z"];
const E = { x: new THREE.Vector3(1, 0, 0), y: new THREE.Vector3(0, 1, 0), z: new THREE.Vector3(0, 0, 1) };
const PX = { move: 60, face: 12, turn: 50 };   // on screen: an arrow's length, a square's side, a ring's radius
const DEG = Math.PI / 180;
const IN = 0.0254;
const isNum = (x) => typeof x === "number" && Number.isFinite(x);
const vec3 = (v) => Array.isArray(v) && v.length === 3 && v.every(isNum);

// -- which handles ----------------------------------------------------------------------------------------------------
// The bench axis a direction is most along, and the two most square to it (z first: a rim's square goes on top).
function dominant(u) {
  const v = vec3(u) ? u : [0, 1, 0];
  let k = 0;
  for (let j = 1; j < 3; j++) if (Math.abs(v[j]) > Math.abs(v[k]) + 1e-12) k = j;
  return AXES[k];
}
function perps(u) {
  const along = dominant(u);
  const two = AXES.filter((a) => a !== along);
  return two.includes("z") ? ["z", two.find((a) => a !== "z")] : two;
}

export function handlesFor(section, values = {}, info = null) {
  const v = values || {};
  const move = (keys) => AXES.map((axis) => ({ kind: "move", axis, keys }));
  const turn = (list, keys) => list.map((axis) => ({ kind: "turn", axis, keys }));
  switch (section) {
    case "plate": case "inlet": case "outlet": {
      const faces = AXES.flatMap((axis) => ["+", "-"].map((s) => ({ kind: "face", axis, face: `${s}${axis}`, keys: ["size", "center"] })));
      return [...move(["center"]), ...faces, ...(section === "plate" ? turn(AXES, ["rot_deg"]) : [])];
    }
    case "wheel": {
      const along = dominant(v.axis), [p, q] = perps(v.axis);
      const faces = [{ kind: "face", axis: p, face: "rim", keys: ["diameter"] },
        ...["+", "-"].map((s) => ({ kind: "face", axis: along, face: `${s}side`, keys: ["width", "center"] }))];
      if (info && info.shared) return [{ kind: "move", axis: along, along: true, keys: ["center"] }, ...faces];
      return [...move(["center"]), ...faces, ...turn([p, q], ["axis"])];
    }
    case "shaft":
      if (!info || !vec3(info.axis)) return [];
      if (info.anchored) return [{ kind: "move", axis: dominant(info.axis), along: true, keys: ["center"] }];
      return [...move(["center"]), ...turn(perps(info.axis), ["center", "axis"])];
    case "bar": {
      const ends = vec3(v.a) && vec3(v.b);
      const dir = ends ? v.b.map((x, k) => x - v.a[k]) : v.axis;
      const along = dominant(dir), [p, q] = perps(dir);
      return [...move(ends ? ["a", "b"] : ["center"]),
        { kind: "face", axis: along, face: "+end", keys: ends ? ["b"] : ["length", "center"] },
        { kind: "face", axis: along, face: "-end", keys: ends ? ["a"] : ["length", "center"] },
        { kind: "face", axis: p, face: "rim", keys: ["diameter"] },
        ...turn([p, q], ends ? ["a", "b"] : ["axis"])];
    }
    case "curve": return [...move(["center"]), ...turn(AXES, ["axis", "zero_dir"])];
    case "cad":
      if (info && "line" in info) return vec3(info.line) ? [{ kind: "move", axis: dominant(info.line), along: true, keys: ["center"] }] : [];
      return [...move(["center"]), ...turn(AXES, ["rot_deg"])];
    default: return [];
  }
}

// -- an entry as the handles see it (SI) ------------------------------------------------------------------------------
const split = (inst) => { const i = inst.indexOf("."); return i < 0 ? { section: inst, name: null } : { section: inst.slice(0, i), name: inst.slice(i + 1) }; };
const merged = () => (bench.idea && bench.idea.merged) || {};
const listOf = (section) => (Array.isArray(merged()[section]) ? merged()[section] : []);
const quatOf = (rot) => new THREE.Quaternion().setFromEuler(new THREE.Euler(rot[0] * DEG, rot[1] * DEG, rot[2] * DEG, "ZYX"));   // qz·qy·qx

// A key's value in SI (a length the file writes in inches, in meters), else its default, else null.
function siOf(ctx, key) {
  const { def } = parseKey(key);
  const vt = ctx.valueOf(key);
  const v = vt.value !== undefined ? vt.value : def ? def.default : undefined;
  const f = (x) => (vt.inches ? x * IN : x);
  return Array.isArray(v) ? v.map(f) : isNum(v) ? f(v) : null;
}
// A value in SI as the file writes `key` (inches for a `_in` key), to 1/p of its unit, never -0.
const tidy = (x, p = 1e6) => { const r = (Math.sign(x) * Math.round(Math.abs(x) * p)) / p; return r === 0 ? 0 : r; };
function fileValue(ctx, key, si, p = 1e6) {
  const { inches } = ctx.valueOf(key);
  const f = (x) => tidy(inches ? x / IN : x, p);
  return Array.isArray(si) ? si.map(f) : f(si);
}
const V = (a) => new THREE.Vector3(...a);

// The line shaft `shaft` is held to by what else is on it (build._add_shafts holds every wheel and CAD joint of a shaft
// on one line): a wheel on it that `skip(instance)` doesn't rule out (its center and axis), else another CAD part's
// joint on it (the view's cads: its center plus the joint's offset, along its line); {o, u} or null. A moved entry is
// put back onto it from the others' geometry (onto), so rounding never builds up drag after drag.
function lineOf(ctx, shaft, skip) {
  for (const e of listOf("wheel")) {
    if (!e || e.shaft !== shaft || typeof e.name !== "string" || skip(`wheel.${e.name}`)) continue;
    const c = siOf(ctx, `wheel.${e.name}.center`), ax = siOf(ctx, `wheel.${e.name}.axis`);
    if (vec3(c) && vec3(ax) && Math.hypot(...ax) > 0) return { o: V(c), u: V(ax).normalize() };
  }
  for (const [inst, cad] of Object.entries((ctx.view() || {}).cads || {})) {
    if (skip(inst) || !vec3(cad.line)) continue;
    const j = (cad.joints || []).find((x) => x.shaft === shaft);
    const c = siOf(ctx, `${inst}.center`);
    if (j && vec3(c)) return { o: V(c).add(V(j.offset)), u: V(cad.line).normalize() };
  }
  return null;
}
const onto = (ref, p) => (ref ? ref.o.clone().addScaledVector(ref.u, p.clone().sub(ref.o).dot(ref.u)) : p);

function stateOf(ctx, inst) {
  const { section, name } = split(inst);
  const g = (k) => siOf(ctx, `${inst}.${k}`);
  const st = { inst, section, name, affected: [inst], values: {}, info: null };
  if (["plate", "inlet", "outlet", "cad"].includes(section)) {
    const c = g("center");
    if (!vec3(c)) return null;
    st.c = st.mid = V(c);
    if (section !== "cad") { st.size = g("size"); if (!vec3(st.size) || !st.size.every((x) => x > 0)) return null; }
    const rot = g("rot_deg");
    st.rot = section === "plate" || section === "cad" ? (vec3(rot) ? rot : [0, 0, 0]) : null;
    st.q = st.rot ? quatOf(st.rot) : new THREE.Quaternion();
    const tied = section === "cad" ? ((ctx.view() || {}).cads || {})[inst] : null;   // its slots on shafts held to a line
    if (tied) {
      st.info = { line: vec3(tied.line) ? tied.line : null };
      if (st.info.line) st.u = V(st.info.line).normalize();
      st.joints = (tied.joints || []).filter((j) => vec3(j.offset));
    }
    return st;
  }
  if (section === "wheel") {
    const c = g("center"), ax = g("axis"), D = g("diameter"), W = g("width");
    if (!vec3(c) || !vec3(ax) || !(Math.hypot(...ax) > 0) || !(D > 0) || !(W > 0)) return null;
    Object.assign(st, { c: V(c), axisRaw: ax, u: V(ax).normalize(), D, W });
    st.mid = st.c;
    const shaft = (entryOf(merged(), "wheel", name) || {}).shaft;
    const rod = typeof shaft === "string" && ((ctx.view() || {}).shafts || []).find((r) => r.instance === `shaft.${shaft}`);
    st.shared = typeof shaft === "string" && (listOf("wheel").some((e) => e && e.shaft === shaft && e.name !== name)
      || !!(rod && rod.anchored) || listOf("cad").some((c) => c && c.slots && typeof c.slots === "object" && Object.values(c.slots).includes(shaft)));
    st.shaft = typeof shaft === "string" ? shaft : null;
    if (rod && !st.shared) st.carries = [rod.instance];   // alone on its shaft: its rod moves and turns with it
    st.values = { axis: ax };
    st.info = { shared: st.shared };
    return st;
  }
  if (section === "bar") {
    const a = g("a"), b = g("b"), D = g("diameter");
    if (!(D > 0)) return null;
    if (vec3(a) && vec3(b)) Object.assign(st, { ends: true, a: V(a), b: V(b) });
    else {
      const c = g("center"), ax = g("axis"), L = g("length");
      if (!vec3(c) || !vec3(ax) || !(Math.hypot(...ax) > 0) || !(L > 0)) return null;
      const u = V(ax).normalize();
      Object.assign(st, { ends: false, axisRaw: ax, a: V(c).addScaledVector(u, -L / 2), b: V(c).addScaledVector(u, L / 2) });
    }
    st.L = st.a.distanceTo(st.b);
    if (!(st.L > 0)) return null;
    st.u = st.b.clone().sub(st.a).normalize();
    st.c = st.mid = st.a.clone().add(st.b).multiplyScalar(0.5);
    st.D = D;
    st.values = st.ends ? { a, b } : { axis: st.axisRaw };
    return st;
  }
  if (section === "curve") {
    const c = g("center"), ax = g("axis");
    if (!vec3(c)) return null;
    st.c = st.mid = V(c);
    st.axisV = V(vec3(ax) && Math.hypot(...ax) > 0 ? ax : [0, 1, 0]).normalize();
    // as the loader reads it: a left-out zero_dir is forward (up for an axis along x), its part along the axis dropped
    let zd = g("zero_dir");
    if (!vec3(zd)) zd = Math.abs(st.axisV.x) < 0.9 ? [1, 0, 0] : [0, 0, 1];
    const z = V(zd).addScaledVector(st.axisV, -V(zd).dot(st.axisV));
    if (z.lengthSq() < 1e-12) return null;
    st.zd = z.normalize();
    return st;
  }
  if (section === "shaft") {
    const rod = ((ctx.view() || {}).shafts || []).find((r) => r.instance === inst);
    if (!rod || !vec3(rod.a) || !vec3(rod.b)) return null;
    const a = V(rod.a), b = V(rod.b);
    if (!(a.distanceTo(b) > 0)) return null;
    st.u = b.clone().sub(a).normalize();
    st.c = st.mid = a.clone().add(b).multiplyScalar(0.5);
    st.wheels = [];
    st.belts = [];
    for (const e of listOf("wheel")) {
      if (!e || e.shaft !== name || typeof e.name !== "string") continue;
      const wi = `wheel.${e.name}`, c = siOf(ctx, `${wi}.center`), ax = siOf(ctx, `${wi}.axis`);
      if (!vec3(c) || !vec3(ax)) return null;
      st.wheels.push({ inst: wi, c: V(c), axis: ax });
    }
    for (const e of listOf("plate")) {
      if (!e || e.shaft !== name || typeof e.name !== "string") continue;
      const pi = `plate.${e.name}`, c = siOf(ctx, `${pi}.center`), rot = siOf(ctx, `${pi}.rot_deg`);
      if (!vec3(c)) return null;
      st.belts.push({ inst: pi, c: V(c), rot: vec3(rot) ? rot : [0, 0, 0] });
    }
    st.affected = [inst, ...st.wheels.map((w) => w.inst), ...st.belts.map((p) => p.inst)];
    st.info = { axis: st.u.toArray(), anchored: !!rod.anchored };
    return st;
  }
  return null;
}

// -- where a handle is, and what dragging it by s (meters, or degrees for a ring) makes ---------------------------
function perpDir(u, axis) {
  const d = E[axis].clone().addScaledVector(u, -E[axis].dot(u));
  if (d.lengthSq() > 1e-12) return d.normalize();
  return new THREE.Vector3().crossVectors(u, Math.abs(u.z) < 0.9 ? E.z : E.x).normalize();
}

function geom(spec, st) {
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

const clean = (x) => Math.round(x * 1e9) / 1e9;
const snap = (x, step) => clean(Math.round(x / step) * step);
// x0 moved by dx, on the step; x0 itself while the move hasn't reached another step (a value off the step isn't
// pulled onto it by a press that doesn't move)
const snapFrom = (x0, dx, step) => { const y = snap(x0 + dx, step); return y === snap(x0, step) ? x0 : y; };
const lengthStep = () => stepOf({ kind: "length" }) || 0.01;
const degreeStep = () => stepOf({}, { unit: "degrees" }) || 5;
// A length kept to `key`'s limit (fields.toml): "positive" at least one step (or what it was, when less), "nonneg" 0.
function keep(key, x, x0, step) {
  const lim = (parseKey(key).def || {}).limit;
  if (lim === "positive") return Math.max(x, x0 > 0 ? Math.min(step, x0) : step);
  if (lim === "nonneg") return Math.max(x, 0);
  return x;
}
const wrap = (d) => { const y = ((((d + 180) % 360) + 360) % 360) - 180; return y === -180 && d > 0 ? 180 : clean(y); };
const fmtLen = (si) => units.fmt(si, "length");
const fmtDeg = (d) => `${units.number(d, 1)}°`;

function around(m, p) {
  return new THREE.Matrix4().makeTranslation(p.x, p.y, p.z).multiply(m).multiply(new THREE.Matrix4().makeTranslation(-p.x, -p.y, -p.z));
}
function scaleAlong(d, f, about) {   // stretch by f along unit d, about a point
  const k = f - 1, { x, y, z } = d;
  return around(new THREE.Matrix4().set(1 + k * x * x, k * x * y, k * x * z, 0, k * y * x, 1 + k * y * y, k * y * z, 0,
    k * z * x, k * z * y, 1 + k * z * z, 0, 0, 0, 0, 1), about);
}
function scaleAcross(u, f, about) {   // stretch by f square to unit u, about a point
  const k = 1 - f, { x, y, z } = u;
  return around(new THREE.Matrix4().set(f + k * x * x, k * x * y, k * x * z, 0, k * y * x, f + k * y * y, k * y * z, 0,
    k * z * x, k * z * y, f + k * z * z, 0, 0, 0, 0, 1), about);
}
const turnAbout = (q, about) => around(new THREE.Matrix4().makeRotationFromQuaternion(q), about);

// The keys a move by T writes (a bar's ends, a shaft's wheels and belts).
// Wheels and CAD parts on a held shaft are rounded to 1e-7 (as bench_edit's placeOn), well inside the loader's 1e-6 m
// on-the-shaft's-line check, after being put back on the line the rest of the shaft holds them to (lineOf).
function movedPairs(ctx, st, T) {
  const w = (inst, k, v, p) => [`${inst}.${k}`, fileValue(ctx, `${inst}.${k}`, v.clone().add(T).toArray(), p)];
  const put = (inst, v, p = 1e7) => [`${inst}.center`, fileValue(ctx, `${inst}.center`, v.toArray(), p)];
  if (st.section === "bar") return st.ends ? [w(st.inst, "a", st.a), w(st.inst, "b", st.b)] : [w(st.inst, "center", st.mid)];
  if (st.section === "shaft") {
    if (!st.wheels.length) return st.belts.map((m) => w(m.inst, "center", m.c));
    // the first wheel onto a CAD joint's line (a rod moves only along it then), the others onto the first's line
    const mine = new Set(st.wheels.map((m) => m.inst));
    const [first, ...rest] = st.wheels;
    const p0 = put(first.inst, onto(lineOf(ctx, st.name, (i) => mine.has(i)), first.c.clone().add(T)));
    const o = V(ctx.valueOf(`${first.inst}.center`).inches ? p0[1].map((x) => x * IN) : p0[1]);
    const ref = { o, u: V(first.axis).normalize() };
    return [p0, ...rest.map((m) => put(m.inst, onto(ref, m.c.clone().add(T)))), ...st.belts.map((m) => w(m.inst, "center", m.c))];
  }
  if (st.section === "wheel") return [put(st.inst, onWheelLine(ctx, st, st.c.clone().add(T)))];
  if (st.section === "cad") {
    const c1 = st.c.clone().add(T);
    const j = st.info && st.info.line && (st.joints || [])[0];
    const ref = j && lineOf(ctx, j.shaft, (i) => i === st.inst);
    if (ref) { const at = c1.clone().add(V(j.offset)); c1.add(onto(ref, at).sub(at)); }
    return [put(st.inst, c1)];
  }
  return [w(st.inst, "center", st.c)];
}
// A wheel's new center, put back on its shaft's line when it shares the shaft.
const onWheelLine = (ctx, st, c) => (st.shared && st.shaft ? onto(lineOf(ctx, st.shaft, (i) => i === st.inst), c) : c);

// The keys a turn R about point p writes.
function turnedPairs(ctx, st, R, p) {
  const at = (v) => v.clone().sub(p).applyQuaternion(R).add(p);
  const dir = (a) => V(a).applyQuaternion(R).toArray().map((x) => tidy(x));
  const key = (k, inst = st.inst) => `${inst}.${k}`;
  if (st.section === "wheel") return [[key("axis"), dir(st.axisRaw)]];
  if (st.section === "bar") {
    return st.ends ? [[key("a"), fileValue(ctx, key("a"), at(st.a).toArray())], [key("b"), fileValue(ctx, key("b"), at(st.b).toArray())]]
      : [[key("axis"), dir(st.axisRaw)]];
  }
  if (st.section === "curve") return [[key("axis"), dir(st.axisV.toArray())], [key("zero_dir"), dir(st.zd.toArray())]];
  if (st.section !== "shaft") return [];
  const pairs = [];
  if (st.wheels.length) {
    // one line: the first wheel's center (as written) and turned axis, the others' centers put exactly on it
    const [first, ...rest] = st.wheels;
    const k0 = key("center", first.inst);
    const o = fileValue(ctx, k0, at(first.c).toArray(), 1e7);
    const oSI = V(ctx.valueOf(k0).inches ? o.map((x) => x * IN) : o);
    const ax0 = dir(first.axis), u = V(ax0).normalize();
    pairs.push([k0, o], [key("axis", first.inst), ax0]);
    for (const m of rest) {
      const s = at(m.c).sub(oSI).dot(u);
      pairs.push([key("center", m.inst), fileValue(ctx, key("center", m.inst), oSI.clone().addScaledVector(u, s).toArray(), 1e7)],
        [key("axis", m.inst), dir(m.axis)]);
    }
  }
  for (const b of st.belts) {
    const e = new THREE.Euler().setFromQuaternion(R.clone().multiply(quatOf(b.rot)), "ZYX");
    pairs.push([key("center", b.inst), fileValue(ctx, key("center", b.inst), at(b.c).toArray())],
      [key("rot_deg", b.inst), [e.x, e.y, e.z].map((r) => tidy(r / DEG))]);
  }
  return pairs;
}

// What dragging handle `spec` of entry state `st` by s makes: {pairs (for setKeys, empty when nothing changes), label,
// M (the preview: a world transform of the entry's shapes)}.
function compute(ctx, spec, st, s) {
  const g = geom(spec, st);
  const out = { pairs: [], label: "", M: new THREE.Matrix4() };
  const key = (k) => `${st.inst}.${k}`;
  if (spec.kind === "move") {
    const step = lengthStep();
    const k = [0, 1, 2].find((j) => Math.abs(g.dir.getComponent(j)) > 1 - 1e-9);
    let T;
    if (k !== undefined) {   // along a bench axis: the center lands on the step
      const c0 = st.mid.getComponent(k), c1 = snapFrom(c0, s * g.dir.getComponent(k), step);
      T = E[AXES[k]].clone().multiplyScalar(c1 - c0);
      out.label = t("{axis} {value}", { axis: AXES[k], value: fmtLen(c1) });
    } else {
      const d = snap(s, step);
      T = g.dir.clone().multiplyScalar(d);
      out.label = t("move {value}", { value: fmtLen(d) });
    }
    out.M.makeTranslation(T.x, T.y, T.z);
    if (T.lengthSq() > 1e-18) out.pairs = movedPairs(ctx, st, T);
    return out;
  }
  if (spec.kind === "face") {
    const step = lengthStep();
    if (spec.face === "rim") {
      const D1 = keep(key("diameter"), snapFrom(st.D, 2 * s, step), st.D, step);
      out.label = t("diameter {value}", { value: fmtLen(D1) });
      out.M = scaleAcross(st.u, D1 / st.D, st.mid);
      if (D1 !== st.D) out.pairs = [[key("diameter"), fileValue(ctx, key("diameter"), D1)]];
      return out;
    }
    if (spec.face.endsWith("side")) {
      const W1 = keep(key("width"), snapFrom(st.W, s, step), st.W, step);
      const fixed = st.c.clone().addScaledVector(g.dir, -st.W / 2);
      out.label = t("width {value}", { value: fmtLen(W1) });
      out.M = scaleAlong(g.dir, W1 / st.W, fixed);
      if (W1 !== st.W) {
        out.pairs = [[key("width"), fileValue(ctx, key("width"), W1)],
          [key("center"), fileValue(ctx, key("center"), onWheelLine(ctx, st, fixed.addScaledVector(g.dir, W1 / 2)).toArray(), 1e7)]];
      }
      return out;
    }
    if (spec.face.endsWith("end")) {
      const L1 = keep(key("length"), snapFrom(st.L, s, step), st.L, step);
      const fixed = (spec.face[0] === "-" ? st.b : st.a).clone();
      out.label = t("length {value}", { value: fmtLen(L1) });
      out.M = scaleAlong(g.dir, L1 / st.L, fixed);
      if (L1 !== st.L) {
        const end = fixed.clone().addScaledVector(g.dir, L1);
        const k = spec.face[0] === "-" ? "a" : "b";
        out.pairs = st.ends ? [[key(k), fileValue(ctx, key(k), end.toArray())]]
          : [[key("length"), fileValue(ctx, key("length"), L1)], [key("center"), fileValue(ctx, key("center"), fixed.addScaledVector(g.dir, L1 / 2).toArray())]];
      }
      return out;
    }
    const s0 = st.size[g.k], s1 = keep(key("size"), snapFrom(s0, s, step), s0, step);
    const fixed = st.c.clone().addScaledVector(g.dir, -s0 / 2);
    out.label = t("{axis} {value}", { axis: spec.axis, value: fmtLen(s1) });
    out.M = scaleAlong(g.dir, s1 / s0, fixed);
    if (s1 !== s0) {
      const size = [...st.size];
      size[g.k] = s1;
      out.pairs = [[key("size"), fileValue(ctx, key("size"), size)],
        [key("center"), fileValue(ctx, key("center"), fixed.addScaledVector(g.dir, s1 / 2).toArray())]];
    }
    return out;
  }
  const step = degreeStep();
  if (spec.keys.includes("rot_deg")) {   // one component of rot_deg (spec call 4)
    const k = AXES.indexOf(spec.axis);
    const r1 = [...st.rot];
    r1[k] = wrap(snapFrom(st.rot[k], s, step));
    out.label = t("rot {axis} {value}", { axis: spec.axis, value: fmtDeg(r1[k]) });
    out.M = turnAbout(quatOf(r1).multiply(st.q.clone().invert()), st.c);
    if (r1[k] !== st.rot[k]) out.pairs = [[key("rot_deg"), r1.map((x) => tidy(x))]];
    return out;
  }
  const d = snap(s, step);
  const R = new THREE.Quaternion().setFromAxisAngle(g.normal, d * DEG);
  out.label = t("turn {axis} {value}", { axis: spec.axis, value: fmtDeg(d) });
  out.M = turnAbout(R, g.origin);
  if (d !== 0) out.pairs = turnedPairs(ctx, st, R, g.origin);
  return out;
}

// Whether every number of a pair is inside its key's limit (a drag never sends what the loader refuses for it).
function allowed(pair) {
  const { def } = parseKey(pair[0]);
  const v = pair[1];
  return (Array.isArray(v) ? v : [v]).every((x) => within(def, null, x));
}

// -- the handles in the view -------------------------------------------------------------------------------------------
const isMac = () => /Mac|iPhone|iPad/.test(navigator.platform || "");
function tipOf(spec) {
  const mod = isMac() ? "⌘" : t("Ctrl");
  if (spec.kind === "move") return spec.along ? t("Drag to slide it along its shaft") : t("Drag to move along {axis} (Shift+drag a face)", { axis: spec.axis });
  if (spec.kind === "face") return t("Drag to resize ({key}+drag a face)", { key: mod });
  return t("Drag to turn about {axis}", { axis: spec.axis });
}

export function attachHandles(ctx) {
  const { camera, renderer } = ctx;
  const canvas = renderer.domElement;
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
  ctx.host.append(label);
  let handles = [];        // {spec, origin, dir | normal, obj, pick, mat}
  let hot = null;          // the handle under the pointer
  let drag = null;         // the drag going on
  let held = null;         // a released drag's preview, kept until its edit lands (or is refused)
  let last = {};           // what the handles were made for
  let shown = false;       // drawn and picked (setShown); worked out either way, for the modifier drags
  const ray = new THREE.Raycaster();
  const ndc = new THREE.Vector2();

  function rayAt(x, y) {
    const r = canvas.getBoundingClientRect();
    ndc.set(((x - r.left) / r.width) * 2 - 1, -((y - r.top) / r.height) * 2 + 1);
    camera.updateMatrixWorld();
    ray.setFromCamera(ndc, camera);
    return ray.ray;
  }
  function toScreen(v) {
    camera.updateMatrixWorld();
    const p = v.clone().project(camera);
    if (p.z < -1 || p.z > 1) return null;
    const r = canvas.getBoundingClientRect();
    return { x: r.left + ((p.x + 1) / 2) * r.width, y: r.top + ((1 - p.y) / 2) * r.height };
  }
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

  // May the selection be dragged: shown, of this file (not included, not a read-only idea), drawn.
  function editable(sel) {
    if (!sel || ctx.hidden(sel)) return false;
    const { section, name } = split(sel);
    if (included(section, name)) return false;
    const i = shownIdea();
    if (i && i.read_only_reason) return false;
    if (section === "shaft") {
      for (const s of ["wheel", "plate"]) for (const e of listOf(s)) if (e && e.shaft === name && included(s, e.name)) return false;
    }
    return ctx.meshesOf(sel).length > 0;
  }

  function rebuild(sel) {
    clearHandles();
    if (!editable(sel)) return;
    const st = stateOf(ctx, sel);
    if (!st) return;
    for (const spec of handlesFor(st.section, st.values, st.info)) {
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
    rayAt(x, y);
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
    const st = stateOf(ctx, last.sel);
    if (!st) return false;
    const g = geom(spec, st);
    const r = rayAt(e.clientX, e.clientY);
    const dr = { spec, st, version: drawnVersion(), id: e.pointerId, s: 0, cur: null, x0: e.clientX, y0: e.clientY };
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
    dr.cur = compute(ctx, dr.spec, dr.st, dr.s);
    // (a lone wheel's rod with a move or turn; resized, the rod isn't stretched with it)
    preview(dr.spec.kind === "face" ? dr.st.affected : [...dr.st.affected, ...(dr.st.carries || [])], dr.cur.M);
    const box = ctx.host.getBoundingClientRect();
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
      const st = stateOf(ctx, inst);
      const r = st && compute(ctx, spec, st, s);
      return r && r.pairs.length && r.pairs.every(allowed) ? r.pairs : null;
    };
    const mine = held;
    Promise.resolve(ctx.setKeys(pairs, dr.version, bench.shown, dr.cur.pairs[0][0])).then((ok) => {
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
    rayAt(e.clientX, e.clientY);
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
      const st = rim && stateOf(ctx, last.sel);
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
    else if (e.ctrlKey || e.metaKey || e.shiftKey) { const f = faceDrag(e); if (f) ok = begin(e, f.spec, f.grab); }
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
    const now = { sel, view: ctx.view(), merged: bench.idea && bench.idea.merged, ok: editable(sel), units: units.system };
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

  ctx.host.addEventListener("pointerdown", onDown, true);
  ctx.host.addEventListener("pointermove", onHover, true);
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
      ctx.host.removeEventListener("pointerdown", onDown, true);
      ctx.host.removeEventListener("pointermove", onHover, true);
      canvas.removeEventListener("pointermove", onMove);
      canvas.removeEventListener("pointerup", onUp, true);
      canvas.removeEventListener("pointercancel", onCancel);
      window.removeEventListener("keydown", onKey, true);
    },
  };
}
