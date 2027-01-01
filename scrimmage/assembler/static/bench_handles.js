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
//       ctx: {base (the editor's view, view_base.js createView's: its camera, renderer, host, pick and places on
//       screen), view() (the /api/bench/view payload), meshesOf(instance) (its drawn objects that show), valueOf,
//       setKeys (bench.js), hidden(instance), tip(text | null, event), onPreview(on), requestRender()}.
//       Handles are drawn after the view in their own scene, over everything, a constant size on screen. A press on
//       one is seen before the camera's listeners (the host's capture phase) and stops there. A drag follows the
//       pointer along the handle's line (move, resize) or about its ring (turn), snaps in SI to the field's step
//       (bench_fields.js stepOf: 0.5 in or 10 mm, 5 degrees) and keeps to the key's limit (a size never below one
//       step, never refused), moves the shapes as a preview, and on release sends one setKeys with every key it
//       changed (one Undo). Esc during a drag cancels it and sends nothing. The drawing, picking and dragging are
//       handles_core.js's (the Robot tab's intake zone has them too); this file says what each entry gets and writes.

import * as THREE from "three";
import { AXES, E, DEG, isNum, vec3, V, dominant, geom, clean, snap, snapFrom, scaleAlong, scaleAcross, turnAbout,
  attachHandles as attachCore } from "./handles_core.js";
import { bench, parseKey, entryOf, drawnVersion, shownIdea } from "./bench.js";
import { included, stepOf, within } from "./bench_fields.js";
import { units } from "./units.js";
import { t } from "./i18n.js";

const IN = 0.0254;

// -- which handles ----------------------------------------------------------------------------------------------------
// The two bench axes most square to a direction (z first: a rim's square goes on top).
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

// May the selection be dragged: shown, of this file (not included, not a read-only idea), drawn.
function editable(ctx, sel) {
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

// The shape editor's handles (handles_core.js's) on the bench's entries.
export function attachHandles(ctx) {
  return attachCore({
    ...ctx,
    source: {
      editable: (sel) => editable(ctx, sel),
      stateOf: (sel) => stateOf(ctx, sel),
      specs: (st) => handlesFor(st.section, st.values, st.info),
      compute: (spec, st, s) => compute(ctx, spec, st, s),
      allowed: (pairs) => pairs.every(allowed),
      version: drawnVersion,
      drawn: () => ctx.view(),
      stamp: () => bench.idea && bench.idea.merged,
      units: () => units.system,
      send: (pairs, version, key) => ctx.setKeys(pairs, version, bench.shown, key),
    },
  });
}
