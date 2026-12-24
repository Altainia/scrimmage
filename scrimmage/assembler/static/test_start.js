// Setup's "Where it starts" (in test_setup.js's field section): the test's [setup] start (scrimmage/blocks/placement.py).
// "A hook at a bar" slides the robot straight ahead from the field's start until that hook touches that bar (the
// server finds how far: GET /api/test/start_view); Forward, Left and Turn move it on from there (or from the field's
// start), in the robot's own frame. Those three are spin boxes: each change moves the robot in the preview at once
// (the page moves the robot's movers itself, from the scene at the field's start the server sent) and is saved
// SAVE_MS after the last one (at once on Enter or leaving the box).
//
// The section and its preview are made once and kept across Setup's redraws (so the 3D view isn't built again on
// every save). Test hook: window.__scrimmageTest.start() -> {root: the robot's root mover pose [x, y, z, qw, qx, qy,
// qz] as drawn, forward (m, the hook's slide), problem (or null), start (the start as edited)}.

import { h, api } from "./app.js";
import { units } from "./units.js";
import { t } from "./i18n.js";
import { IN, round6 } from "./test_state.js";

const SAVE_MS = 400;
const OFFSETS = ["forward_in", "left_in", "turn_deg"];
const S = {
  node: null, host: null, view: null, viewFailed: null,
  data: null, fetched: null, modelOf: null, seq: 0,
  start: {}, saving: 0, save: null, problemEl: null,
};

const clean = (st) => {
  const out = {};
  if (st.hook && st.bar) { out.hook = st.hook; out.bar = st.bar; }
  for (const k of OFFSETS) if (st[k]) out[k] = round6(st[k]);
  return Object.keys(out).length ? out : null;
};

function saveSoon(now = false) {
  clearTimeout(S.saving);
  S.saving = 0;
  const go = () => { S.saving = 0; S.save(clean(S.start)); };
  if (now) go(); else S.saving = setTimeout(go, SAVE_MS);
}

// The robot's movers placed as the start says: the scene's poses (the robot at the field's start, frame F) turned
// and moved to where placement.py's moved() puts F.
function placedPoses() {
  const d = S.data, v = d.view;
  const poses = [...v.poses];
  const [fx, fy, fh] = d.frame;
  const st = S.start;
  const f = d.forward + (st.forward_in || 0) * IN, l = (st.left_in || 0) * IN;
  const hr = (fh * Math.PI) / 180;
  const tx = fx + Math.cos(hr) * f - Math.sin(hr) * l, ty = fy + Math.sin(hr) * f + Math.cos(hr) * l;
  const turn = ((st.turn_deg || 0) * Math.PI) / 180, c = Math.cos(turn), s = Math.sin(turn);
  const qz = [Math.cos(turn / 2), Math.sin(turn / 2)];       // the turn about z: (w, z)
  const mine = new Set(v.geoms.map((g) => g.mover).filter((m) => m >= 0));
  if (v.root_mover >= 0) mine.add(v.root_mover);
  for (const i of mine) {
    const o = i * 7;
    const dx = poses[o] - fx, dy = poses[o + 1] - fy;
    poses[o] = tx + c * dx - s * dy;
    poses[o + 1] = ty + s * dx + c * dy;
    const [w, x, y, z] = poses.slice(o + 3, o + 7);         // (w, 0, 0, z) times (w, x, y, z)
    poses[o + 3] = qz[0] * w - qz[1] * z;
    poses[o + 4] = qz[0] * x - qz[1] * y;
    poses[o + 5] = qz[0] * y + qz[1] * x;
    poses[o + 6] = qz[0] * z + qz[1] * w;
  }
  return poses;
}

function draw() {
  if (!S.view || !S.data) return;
  const poses = placedPoses();
  if (S.modelOf !== S.data.view) {
    S.view.setModel({ ...S.data.view, poses });
    S.modelOf = S.data.view;
    sideView(poses);
  } else {
    S.view.applyFrame({ seq: -1, poses, n: poses.length / 7 });
  }
}

// The first look: from the robot's left, a little behind and above, at a point ahead of it and up (where a hook meets a
// bar), so the hook and the bar are side by side rather than behind the mechanism.
function sideView(poses) {
  const v = S.data.view, k = v.root_mover;
  if (k < 0) return;
  const h = ((S.data.frame[2] + (S.start.turn_deg || 0)) * Math.PI) / 180;
  const fx = Math.cos(h), fy = Math.sin(h);
  const tx = poses[k * 7] + fx * SIDE_AHEAD, ty = poses[k * 7 + 1] + fy * SIDE_AHEAD, tz = SIDE_UP;
  S.view.controls.target.set(tx, ty, tz);
  S.view.camera.position.set(tx - fy * SIDE_DIST - fx * SIDE_BACK, ty + fx * SIDE_DIST - fy * SIDE_BACK, tz + SIDE_RISE);
  S.view.controls.update();
  S.view.requestRender();
}
const SIDE_AHEAD = 0.3, SIDE_UP = 0.5, SIDE_DIST = 2.0, SIDE_BACK = 0.6, SIDE_RISE = 0.5;   // m

async function ensureView() {
  if (S.view || S.viewFailed || !S.host.isConnected) return;
  try {
    const { LiveView } = await import("./live3d.js");
    if (S.view) return;
    S.view = new LiveView(S.host, { near: 0.6, orbit: true, listed: false });
    S.view.renderer.domElement.setAttribute("aria-label", t("Where the robot starts, in 3D"));
  } catch (e) {
    S.viewFailed = String(e.message || e);
    S.host.replaceChildren(h("p", { class: "view-placeholder", text: t("The preview needs WebGL: {why}", { why: S.viewFailed }) }));
  }
}

async function fetchView(robotKey) {
  const st = S.start;
  const key = JSON.stringify([robotKey, st.hook || null, st.bar || null]);
  if (key === S.fetched) return;
  S.fetched = key;
  const seq = ++S.seq;
  const q = st.hook && st.bar ? `?hook=${encodeURIComponent(st.hook)}&bar=${encodeURIComponent(st.bar)}` : "";
  const { status, data } = await api("GET", `/api/test/start_view${q}`);
  if (seq !== S.seq) return;
  if (status !== 200) { S.fetched = null; showProblem(data.error || null); return; }
  S.data = data;
  showProblem(data.problem);
  await ensureView();
  draw();
}

function showProblem(text) {
  S.problemEl.hidden = !text;
  S.problemEl.textContent = text || "";
}

function spin(id, key, label, kind) {
  const el = h("input", { id, type: "number", class: "test-spin", "aria-label": label,
    step: kind === "deg" ? "1" : units.system === "metric" ? "5" : "0.25" });
  const show = () => {
    const v = S.start[key] || 0;
    el.value = String(kind === "deg" ? v : +units.toDisplay(v * IN, "length").toFixed(4));
  };
  el.addEventListener("input", () => {
    const n = el.valueAsNumber;
    if (!isFinite(n)) return;
    S.start = { ...S.start, [key]: kind === "deg" ? n : units.fromDisplay(n, "length") / IN };
    draw();
    saveSoon();
  });
  el.addEventListener("change", () => { if (S.saving) saveSoon(true); });
  el.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); if (S.saving) saveSoon(true); } });
  el.show = show;
  return el;
}

// The section for Setup: `hooks` the hook bodies to offer, `bars` the field's bars, `start` the test's [setup] start
// (or undefined), `save(start | null)` writes it, `robotKey` changes when the robot does.
export function startSection({ hooks, bars, start, save, robotKey, ro }) {
  S.save = save;
  if (!S.saving && !(S.node && S.node.contains(document.activeElement) && document.activeElement.type === "number")) {
    S.start = { ...(start || {}) };
  }
  if (!S.node) {
    S.host = h("div", { id: "test-start-view", class: "test-start-view" });
    S.problemEl = h("p", { id: "test-start-problem", class: "error", role: "alert", hidden: true });
    S.node = h("div", { class: "test-start-place" });
    if (window.__scrimmageTest) {
      window.__scrimmageTest.start = () => ({
        root: S.view && S.data && S.data.view.root_mover >= 0 ? (() => {
          const g = S.view.groups[S.data.view.root_mover];
          return [g.position.x, g.position.y, g.position.z, g.quaternion.w, g.quaternion.x, g.quaternion.y, g.quaternion.z];
        })() : null,
        forward: S.data ? S.data.forward : null, problem: S.data ? S.data.problem : null, start: { ...S.start },
      });
    }
  }
  const st = S.start;
  const atBar = !!(st.hook && st.bar);
  const at = h("select", { id: "test-start-at", disabled: ro, onchange: (e) => {
    S.start = e.target.value === "bar" ? { ...S.start, hook: hooks[0], bar: bars[0] } : { ...S.start, hook: undefined, bar: undefined };
    saveSoon(true);
    startSection({ hooks, bars, start: S.start, save, robotKey, ro });
    fetchView(robotKey);
  } }, h("option", { value: "", text: t("The field's start") }),
  ...(hooks.length && bars.length ? [h("option", { value: "bar", text: t("A hook at a bar") })] : []));
  at.value = atBar ? "bar" : "";
  const pick = (id, key, list, label) => {
    const sel = h("select", { id, disabled: ro, "aria-label": label, onchange: (e) => {
      S.start = { ...S.start, [key]: e.target.value };
      saveSoon(true);
      fetchView(robotKey);
    } }, ...[...new Set([...(st[key] ? [st[key]] : []), ...list])].map((x) => h("option", { value: x, text: x })));
    sel.value = st[key] || "";
    return sel;
  };
  const L_ = units.name("length");
  const boxes = [spin("test-start-forward", "forward_in", t("Forward ({unit})", { unit: L_ }), "length"),
    spin("test-start-left", "left_in", t("Left ({unit})", { unit: L_ }), "length"),
    spin("test-start-turn", "turn_deg", t("Turn (°)"), "deg")];
  for (const b of boxes) { b.show(); b.disabled = ro; }
  const focused = S.node.contains(document.activeElement) ? document.activeElement.id : null;
  S.node.replaceChildren(
    h("div", { class: "test-setup-grid" },
      h("label", { for: "test-start-at", text: t("Place it") }), at,
      ...(atBar ? [h("label", { for: "test-start-hook", text: t("Hook") }), pick("test-start-hook", "hook", hooks, t("The hook")),
        h("label", { for: "test-start-bar", text: t("Bar") }), pick("test-start-bar", "bar", bars, t("The bar"))] : []),
      h("label", { for: "test-start-forward", text: t("Then forward") }), h("div", { class: "row" }, boxes[0], h("span", { text: L_ })),
      h("label", { for: "test-start-left", text: t("Left") }), h("div", { class: "row" }, boxes[1], h("span", { text: L_ })),
      h("label", { for: "test-start-turn", text: t("Turn") }), h("div", { class: "row" }, boxes[2], h("span", { text: "°" }))),
    h("p", { class: "hint", text: atBar
      ? t("The robot slides straight ahead from the field's start until the hook touches the bar; the boxes move it on from there, in its own frame (left and turn: to its left).")
      : t("The boxes move the robot from the field's start, in its own frame (left and turn: to its left).") }),
    S.problemEl, S.host);
  const el = focused && document.getElementById(focused);
  if (el) el.focus();
  fetchView(robotKey);
  return S.node;
}
