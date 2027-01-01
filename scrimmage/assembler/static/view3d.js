// The 3D view (center column): the robot's start pose from /api/robot/view, drawn with three.js.
//
// MuJoCo's world is z-up and three.js is y-up by default. The scene keeps MuJoCo's frame (positions and
// quaternions are copied as they are) and the camera is told that +z is up instead.
//
// Drag to turn, right-drag (or Shift-drag) to pan, scroll to zoom, all about the point under the pointer
// (orbitpivot.js). Hover a part to highlight it; click it to select it (tree and inspector follow). Mount triads show where
// parts attach; in "pick in 3D" mode (the Add dialog's button) they become clickable targets. The "CG" button shows the
// robot's center of gravity (the view's com) as an orange ball with a line down to the floor. A Bench idea's inlet and
// outlet boxes (the view's `ideas`) are see-through boxes, inlets green (--idea-inlet) and outlets blue
// (--idea-outlet); they can't be clicked, and the Mounts button shows and hides them with the triads. The
// shooter's intake zone (the view's intake_zone, #338) is a see-through box (--intake-zone); the Zone handles button
// (shown with a zone) puts the bench editor's move arrows and face squares on it (zone_handles.js), and a drag writes
// its pos and size.
//
// While the Shooter section's launcher part is open (store.launcherMarks, shooter.js), the view's launcher_marks (#365)
// are drawn on the launcher: a see-through ghost ball on each lane (--lane-ghost), resting on the wheels, and a thin
// disc at each wheel (or one roller) along the shaft (--wheel-mark); the one whose box the pointer is on is lit.
// For tests: window.__scrimmage.scene is {instances, meshes, mounts, cg (the CG marker is shown), background, ideaBoxes
// (the idea boxes drawn), ideaBoxColors ([{instance, kind, name, color: "#rrggbb", visible}]), zone (the intake zone drawn:
// {color, visible, pos, size}, or null), launcherMarks ({lanes: [{pos, visible, highlighted}], wheels: [...], colors:
// {lane, wheel}}, or null)}; window.__scrimmage.zoneHandles is the zone's handles (handles_core.js: shown,
// list, handleTo, label, dragging, settling); window.__scrimmage.screenPos(name) gives the
// client {x, y} of a mount ("<instance>.<mount>") or of an instance's center, or null when off screen;
// window.__scrimmage.gpuMemory() is three's count of live GPU geometries and textures; window.__scrimmage.viewBase is
// the view's shared plumbing (view_base.js: its renderer, camera, controls).
//
// The renderer, scene, lights, theme background, resizing, drawing on demand, picking, places on screen, framing and
// click-or-drag are view_base.js's; what is drawn, hovered and selected is this file's.

import * as THREE from "three";
import { cursorOrbit } from "./orbitpivot.js";
import { createView } from "./view_base.js";
import { $, h, store, select, attachGroups } from "./app.js";
import { meshGeometry, primitive, setPose, geomMaterial, buildFloor } from "./scene3d.js";
import { theme } from "./theme.js";
import { i18n, t, live as L, liveAttr } from "./i18n.js";
import { attachHandles } from "./handles_core.js";
import { ZONE, zoneSource } from "./zone_handles.js";

const HOVER = new THREE.Color(0x5b8fd6);     // emissive tints
const SELECTED = new THREE.Color(0x1d6fd6);
const PICK = new THREE.Color(0xe8590c);       // pickable mount markers
const CG = new THREE.Color(0xff8c1a);         // the center of gravity marker

let view, renderer, scene, camera, controls, robot, floor, tip;   // view: view_base.js's; the rest are its parts
let built = { geoms: [], mounts: [], instances: [], triad: 0.1, cg: null, boxes: [], zone: null, marks: null };   // what the current view drew
let disposables = [];                                    // geometries/materials of the current view
let hovered = null;            // {kind: "instance"|"mount", name}
let picking = false;
let showMounts = true;
let showCg = false;
let framed = false;            // the camera has been fitted to a non-empty robot once
let handles = null;            // the intake zone's (zone_handles.js)
let zoneBtn = null;

export function initView() {
  const host = $("#view");
  view = createView(host, {
    label: () => t("3D view of the robot. Drag to turn, right-drag to pan, scroll to zoom, about the point under the pointer; click a part to select it."),
    noWebGL: t("The 3D view needs WebGL, which this browser didn't provide. Everything else still works."),
    position: [3.5, 2.5, 2],
    onTheme: () => { updateBoxColors(); updateMarks(); },
    afterRender: () => { if (handles) handles.render(); },
  });
  if (!view) return false;
  ({ renderer, scene, camera, controls } = view);
  controls.target.set(2, 4, 0);

  robot = new THREE.Group();
  scene.add(robot);
  const orbit = cursorOrbit(controls, robot);

  tip = h("div", { class: "view-tip", hidden: true });
  const mountsBtn = liveAttr(h("button", {
    type: "button", class: "btn btn-small", id: "view-mounts", "aria-pressed": "true",
    onclick: () => { showMounts = !showMounts; mountsBtn.setAttribute("aria-pressed", String(showMounts)); updateMountVisibility(); },
  }, L(() => t("Mounts"))), "title", () => t("Show or hide the mount triads (where parts attach)"));
  const cgBtn = liveAttr(h("button", {
    type: "button", class: "btn btn-small", id: "view-cg", "aria-pressed": "false",
    onclick: () => { showCg = !showCg; cgBtn.setAttribute("aria-pressed", String(showCg)); updateCg(); },
  }, L(() => t("CG"))), "title", () => t("Show or hide the robot's center of gravity"));
  zoneBtn = liveAttr(h("button", {
    type: "button", class: "btn btn-small", id: "view-zone-handles", "aria-pressed": "false", hidden: true,
    onclick: () => setZoneHandles(!handles.shown),
  }, L(() => t("Zone handles"))), "title", () => t("Show or hide the intake zone's handles: drag them to move and size the zone"));
  const tools = h("div", { class: "view-tools" },
    liveAttr(h("button", { type: "button", class: "btn btn-small", id: "view-frame", onclick: () => frameRobot() }, L(() => t("Frame robot"))),
      "title", () => t("Fit the robot in the view")),
    mountsBtn, cgBtn, zoneBtn);
  const empty = h("p", { class: "view-placeholder", id: "view-empty", hidden: true });
  view.mount(tools, tip, empty);

  handles = attachHandles({
    base: view,
    meshesOf: (sel) => (sel === ZONE && built.zone && built.zone.visible ? [built.zone] : []),
    tip: (text, e) => showTip(text, e),
    onPreview: () => {},
    requestRender,
    source: zoneSource(() => built.zone),
  });
  window.__scrimmage.zoneHandles = handles;

  const cv = renderer.domElement;
  cv.addEventListener("pointermove", onMove);
  cv.addEventListener("pointerleave", () => setHover(null));
  view.onClick(onClick);

  window.addEventListener("scrimmage:view", () => build(store.view));
  window.addEventListener("scrimmage:state", () => { updateEmpty(); updateMountVisibility(); });
  i18n.onChange(() => updateEmpty());
  window.addEventListener("scrimmage:selected", () => updateHighlight());
  window.addEventListener("scrimmage:launcher-marks", () => updateMarks());
  window.addEventListener("scrimmage:hover", (e) => {
    if (e.detail && e.detail.source !== "view") setHover(e.detail.name ? { kind: "instance", name: e.detail.name } : null, false);
  });
  window.addEventListener("scrimmage:pick-mount", (e) => {
    picking = !!(e.detail && e.detail.active);
    document.body.classList.toggle("picking", picking);
    setHover(null);
    updateMountVisibility();
  });

  Object.defineProperty(window.__scrimmage, "scene", {
    configurable: true, enumerable: true,
    get: () => ({ instances: [...built.instances], meshes: built.geoms.length, mounts: built.mounts.length,
      cg: !!(built.cg && built.cg.visible), background: `#${scene.background.getHexString()}`,
      ideaBoxes: built.boxes.length,
      ideaBoxColors: built.boxes.map((b) => ({ ...b.userData.box, color: `#${b.material.color.getHexString()}`, visible: b.visible })),
      zone: built.zone ? { color: `#${built.zone.material.color.getHexString()}`, visible: built.zone.visible,
        pos: built.zone.position.toArray(), size: built.zone.userData.size } : null,
      launcherMarks: built.marks ? {
        ...Object.fromEntries(["lanes", "wheels"].map((k) => [k, built.marks[k].map((x) => ({ pos: x.position.toArray(), visible: x.visible,
          highlighted: !!x.userData.highlighted, color: `#${x.material.color.getHexString()}` }))])),
      } : null }),
  });
  window.__scrimmage.screenPos = screenPos;
  window.__scrimmage.pivot = () => { const p = orbit.pivot(); return p ? p.toArray() : null; };
  window.__scrimmage.screenOf = (p) => toScreen(new THREE.Vector3(...p));
  window.__scrimmage.frameRobot = frameRobot;
  window.__scrimmage.gpuMemory = () => ({ ...renderer.info.memory });   // {geometries, textures}: leak checks
  window.__scrimmage.viewBase = view;

  store.view3d = true;
  if (store.view) build(store.view);
  return true;
}

// -- building ---------------------------------------------------------------------------------
function clear() {
  for (const d of disposables) d.dispose();
  disposables = [];
  robot.clear();
  if (floor) { scene.remove(floor); floor = null; }
  built = { geoms: [], mounts: [], instances: [], triad: 0.1, cg: null, boxes: [], zone: null, marks: null };
}

function build(view) {
  if (!renderer) return;
  const hadRobot = built.geoms.length > 0;
  const keep = hovered;
  clear();
  view = view || {};
  if (view.floor) {
    const f = buildFloor(view.floor);
    floor = f.group;
    disposables.push(...f.disposables);
    scene.add(floor);
  }

  const meshGeoms = (view.meshes || []).map(() => null);   // built on first use, shared between geoms
  const names = new Set();
  for (const gd of view.geoms || []) {
    if (gd.rgba && gd.rgba[3] <= 0) continue;
    let geo;
    if (gd.type === "mesh") {
      const m = view.meshes && view.meshes[gd.mesh];
      if (!m) continue;
      if (!meshGeoms[gd.mesh]) { meshGeoms[gd.mesh] = meshGeometry(m); disposables.push(meshGeoms[gd.mesh]); }
      geo = meshGeoms[gd.mesh];
    } else {
      geo = primitive(gd.type, gd.size);
      if (!geo) continue;
      disposables.push(geo);
    }
    const mat = geomMaterial(gd.rgba, gd.type === "mesh");
    disposables.push(mat);
    const mesh = new THREE.Mesh(geo, mat);
    setPose(mesh, gd.pos, gd.quat);
    mesh.userData.instance = gd.instance;
    robot.add(mesh);
    built.geoms.push(mesh);
    names.add(gd.instance);
  }
  built.instances = (view.instances || []).filter((n) => names.has(n));

  const size = built.triad = triadSize(view);
  const marker = new THREE.SphereGeometry(1, 16, 12);
  disposables.push(marker);
  for (const md of view.mounts || []) {
    const g = new THREE.Group();
    setPose(g, md.pos, md.quat);
    const axes = new THREE.AxesHelper(size);
    axes.renderOrder = 2;
    axes.material.depthTest = false;      // triads sit inside parts (a module mount is in the frame rail)
    axes.material.transparent = true;
    axes.material.opacity = 0.9;
    disposables.push(axes.geometry, axes.material);
    const matDot = new THREE.MeshBasicMaterial({ color: PICK, depthTest: false, transparent: true, opacity: 0.85 });
    disposables.push(matDot);
    const dot = new THREE.Mesh(marker, matDot);
    dot.scale.setScalar(size * 0.28);
    dot.renderOrder = 3;
    g.add(axes, dot);
    g.userData = { mount: md.name, axes, dot };
    robot.add(g);
    built.mounts.push(g);
  }

  if (view.com) built.cg = cgMarker(view.com, size);
  for (const idea of view.ideas || []) {
    for (const bd of idea.boxes) built.boxes.push(ideaBox(idea.instance, bd));
  }
  if (view.intake_zone) built.zone = zoneBox(view.intake_zone);
  if (view.launcher_marks) built.marks = launcherMarks(view.launcher_marks);
  updateBoxColors();
  updateMarks();

  hovered = keep && (keep.kind === "instance" ? names.has(keep.name) : built.mounts.some((m) => m.userData.mount === keep.name)) ? keep : null;
  updateMountVisibility();
  updateHighlight();
  updateEmpty();
  updateZoneHandles();
  if (!framed || !hadRobot) { if (built.geoms.length) { frameRobot(); framed = true; } }
  requestRender();
}

// The shooter's intake zone: see-through with its edges, like an idea's box, in its own color.
function zoneBox(z) {
  const geo = new THREE.BoxGeometry(z.size[0], z.size[1], z.size[2]);
  const mat = new THREE.MeshBasicMaterial({ transparent: true, opacity: 0.22, depthWrite: false });
  const edgeGeo = new THREE.EdgesGeometry(geo);
  const edgeMat = new THREE.LineBasicMaterial({ transparent: true, opacity: 0.9 });
  disposables.push(geo, mat, edgeGeo, edgeMat);
  const box = new THREE.Mesh(geo, mat);
  box.add(new THREE.LineSegments(edgeGeo, edgeMat));
  setPose(box, z.pos, z.quat);
  box.renderOrder = 1;
  box.userData.size = [...z.size];
  robot.add(box);
  return box;
}

// The launcher's lanes (ghost balls) and wheels (discs), hidden until the Shooter section's launcher is open.
function launcherMarks(m) {
  const axis = new THREE.Vector3(...m.axis), up = new THREE.Vector3(...m.up), origin = new THREE.Vector3(...m.origin);
  const turn = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), axis.clone().normalize());
  const lift = (m.wheel_diameter + m.ball_diameter) / 2;
  const ballGeo = new THREE.SphereGeometry(m.ball_diameter / 2, 24, 16);
  disposables.push(ballGeo);
  const out = { lanes: [], wheels: [] };
  const mesh = (geo, pos, kind) => {
    const mat = new THREE.MeshBasicMaterial({ transparent: true, opacity: 0.3, depthWrite: false });
    disposables.push(mat);
    const x = new THREE.Mesh(geo, mat);
    x.position.copy(pos);
    x.renderOrder = 1;
    x.visible = false;
    x.userData.kind = kind;
    robot.add(x);
    return x;
  };
  m.lanes.forEach((lane) => out.lanes.push(mesh(ballGeo, origin.clone().addScaledVector(axis, lane).addScaledVector(up, lift), "lane")));
  const discs = m.roller ? [0] : m.wheels || [];
  if (discs.length) {
    const wheelGeo = new THREE.CylinderGeometry(m.wheel_diameter / 2 * 1.02, m.wheel_diameter / 2 * 1.02, m.roller ? m.width : Math.max(m.width, 0.004), 32, 1, true);
    disposables.push(wheelGeo);
    const rimGeo = new THREE.EdgesGeometry(wheelGeo, 30);    // the discs' two rims, drawn over the part's own wheel
    disposables.push(rimGeo);
    for (const at of discs) {
      const w = mesh(wheelGeo, origin.clone().addScaledVector(axis, at), "wheel");
      w.quaternion.copy(turn);
      w.material.side = THREE.DoubleSide;
      const rimMat = new THREE.LineBasicMaterial({ transparent: true, opacity: 0.95, depthTest: false });
      disposables.push(rimMat);
      const rim = new THREE.LineSegments(rimGeo, rimMat);
      rim.renderOrder = 2;
      w.add(rim);
      out.wheels.push(w);
    }
  }
  return out;
}

// Show or hide the launcher's marks and light the one whose box has the pointer or the focus (store.launcherMarks).
function updateMarks() {
  if (!built.marks) return;
  const st = store.launcherMarks || { open: false, lit: null };
  const col = { lane: theme.color("--lane-ghost"), wheel: theme.color("--wheel-mark") };
  for (const kind of ["lane", "wheel"]) {
    built.marks[`${kind}s`].forEach((x, i) => {
      x.visible = !!st.open;
      const on = !!(st.lit && st.lit.kind === kind && st.lit.index === i);
      x.userData.highlighted = on;
      x.material.color.set(col[kind]);
      x.material.opacity = on ? 0.75 : 0.3;
      for (const c of x.children) c.material.color.set(col[kind]);
    });
  }
  requestRender();
}

function setZoneHandles(on) {
  if (!handles) return;
  handles.setShown(on);
  zoneBtn.setAttribute("aria-pressed", String(handles.shown));
  updateZoneHandles();
}

function updateZoneHandles() {
  if (!handles) return;
  if (zoneBtn) zoneBtn.hidden = !built.zone;
  handles.update(built.zone && built.zone.visible ? ZONE : null);
}

// An orange ball at the CG and a line from it straight down to the floor (how high it is), drawn on top of the parts.
function cgMarker(com, size) {
  const g = new THREE.Group();
  const ballGeo = new THREE.SphereGeometry(size * 0.3, 20, 14);
  const ballMat = new THREE.MeshBasicMaterial({ color: CG, depthTest: false, transparent: true, opacity: 0.95 });
  const lineGeo = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(0, 0, 0), new THREE.Vector3(0, 0, -com[2])]);
  const lineMat = new THREE.LineBasicMaterial({ color: CG, depthTest: false, transparent: true });
  disposables.push(ballGeo, ballMat, lineGeo, lineMat);
  const ball = new THREE.Mesh(ballGeo, ballMat);
  const line = new THREE.Line(lineGeo, lineMat);
  ball.renderOrder = line.renderOrder = 4;
  g.add(ball, line);
  g.position.set(com[0], com[1], com[2]);
  g.visible = showCg;
  robot.add(g);
  return g;
}

// A Bench idea's inlet or outlet box: see-through, with its edges, drawn after the parts so it shows inside them.
function ideaBox(instance, bd) {
  const geo = new THREE.BoxGeometry(2 * bd.size[0], 2 * bd.size[1], 2 * bd.size[2]);
  const mat = new THREE.MeshBasicMaterial({ transparent: true, opacity: 0.25, depthWrite: false });
  const edgeGeo = new THREE.EdgesGeometry(geo);
  const edgeMat = new THREE.LineBasicMaterial({ transparent: true, opacity: 0.9 });
  disposables.push(geo, mat, edgeGeo, edgeMat);
  const box = new THREE.Mesh(geo, mat);
  box.add(new THREE.LineSegments(edgeGeo, edgeMat));
  setPose(box, bd.pos, bd.quat);
  box.renderOrder = 1;
  box.userData.box = { instance, kind: bd.kind, name: bd.name };
  robot.add(box);
  return box;
}

function updateBoxColors() {
  const c = { inlet: theme.color("--idea-inlet"), outlet: theme.color("--idea-outlet") };
  for (const b of built.boxes) {
    const col = c[b.userData.box.kind];
    b.material.color.set(col);
    b.children[0].material.color.set(col);
  }
  if (built.zone) {
    const col = theme.color("--intake-zone");
    built.zone.material.color.set(col);
    built.zone.children[0].material.color.set(col);
  }
}

function updateCg() {
  if (built.cg) built.cg.visible = showCg;
  requestRender();
}

function robotBox() {
  const box = new THREE.Box3();
  for (const m of built.geoms) box.expandByObject(m);
  return box;
}

function triadSize(view) {
  const box = new THREE.Box3();
  for (const gd of view.geoms || []) box.expandByPoint(new THREE.Vector3(...gd.pos));
  const d = box.isEmpty() ? 0.5 : box.getSize(new THREE.Vector3()).length();
  return Math.min(0.15, Math.max(0.04, d * 0.08));
}

// -- camera -----------------------------------------------------------------------------------
export function frameRobot() {
  if (!renderer) return;
  const box = robotBox();
  if (box.isEmpty()) return;
  const sphere = box.getBoundingSphere(new THREE.Sphere());
  // keep the current viewing direction, but never look from below the floor
  const dir = camera.position.clone().sub(controls.target);
  if (!framed || dir.lengthSq() < 1e-9 || dir.z <= 0) dir.set(1.3, -1.0, 0.9);   // front-right, above (+x is forward)
  view.frame(sphere.center, Math.max(sphere.radius, 0.1), dir);
}

function requestRender() {
  if (view) view.requestRender();
}

// -- mounts -----------------------------------------------------------------------------------
function pickable() {
  return new Set(attachGroups().flatMap((g) => g.mounts));
}

function updateMountVisibility() {
  const ok = picking ? pickable() : null;
  for (const g of built.mounts) {
    const { axes, dot, mount } = g.userData;
    const target = picking && ok.has(mount);
    g.visible = picking ? target : showMounts;
    axes.visible = true;
    dot.visible = target;
    const hot = target && hovered && hovered.kind === "mount" && hovered.name === mount;
    dot.material.color.copy(hot ? SELECTED : PICK);
    dot.scale.setScalar(built.triad * (hot ? 0.4 : 0.28));
  }
  for (const b of built.boxes) b.visible = showMounts && !picking;
  if (built.zone && built.zone.visible === picking) {   // hidden while a mount is picked (it would be in the way)
    built.zone.visible = !picking;
    updateZoneHandles();
  }
  requestRender();
}

// -- highlight --------------------------------------------------------------------------------
function updateHighlight() {
  const hov = hovered && hovered.kind === "instance" && !picking ? hovered.name : null;
  for (const m of built.geoms) {
    const inst = m.userData.instance;
    const mat = m.material;
    if (inst === store.selected) { mat.emissive.copy(SELECTED); mat.emissiveIntensity = inst === hov ? 0.26 : 0.15; }
    else if (inst === hov) { mat.emissive.copy(HOVER); mat.emissiveIntensity = 0.2; }
    else { mat.emissive.setRGB(0, 0, 0); mat.emissiveIntensity = 1; }
  }
  for (const li of document.querySelectorAll("#tree .tree-item.hovered")) li.classList.remove("hovered");
  if (hov) document.querySelector(`#tree [data-name="${CSS.escape(hov)}"]`)?.classList.add("hovered");
  requestRender();
}

function setHover(next, announce = true) {
  const same = (a, b) => (a === b) || (a && b && a.kind === b.kind && a.name === b.name);
  if (same(hovered, next)) return;
  hovered = next;
  const cv = renderer && renderer.domElement;
  if (cv) cv.style.cursor = next ? "pointer" : "";
  if (!next) tip.hidden = true;
  if (announce) {
    window.dispatchEvent(new CustomEvent("scrimmage:hover", {
      detail: { name: next && next.kind === "instance" ? next.name : null, source: "view" },
    }));
  }
  updateHighlight();
  if (picking) updateMountVisibility();
}

// -- picking ----------------------------------------------------------------------------------
// What is under client point (e.clientX, e.clientY): {kind: "instance" | "mount", name}, or null.
function hit(e, partsOnly = false) {
  const raycaster = view.ray(e.clientX, e.clientY);
  if (!raycaster) return null;
  if (picking && !partsOnly) {
    // mount markers draw on top of everything, so they are hit regardless of what is in front
    const dots = built.mounts.filter((g) => g.visible && g.userData.dot.visible).map((g) => g.userData.dot);
    const hits = raycaster.intersectObjects(dots, false);
    if (hits.length) return { kind: "mount", name: hits[0].object.parent.userData.mount };
    // forgiving: the nearest marker within a few pixels of the pointer
    let best = null;
    for (const g of built.mounts) {
      if (!g.visible || !g.userData.dot.visible) continue;
      const p = toScreen(g.getWorldPosition(new THREE.Vector3()));
      if (!p) continue;
      const d = Math.hypot(p.x - e.clientX, p.y - e.clientY);
      if (d < 14 && (!best || d < best.d)) best = { d, name: g.userData.mount };
    }
    return best ? { kind: "mount", name: best.name } : null;
  }
  const hits = raycaster.intersectObjects(built.geoms, false);
  return hits.length ? { kind: "instance", name: hits[0].object.userData.instance } : null;
}

function onMove(e) {
  if (e.buttons) return;   // orbiting
  const target = hit(e);
  setHover(target);
  if (target) showTip(target.kind === "mount" ? t("Attach to {mount}", { mount: target.name }) : target.name, e);
}

function showTip(text, e) {
  if (!text) { tip.hidden = true; return; }
  const r = $("#view").getBoundingClientRect();
  tip.textContent = text;
  tip.style.left = `${e.clientX - r.left + 12}px`;
  tip.style.top = `${e.clientY - r.top + 12}px`;
  tip.hidden = false;
}

function onClick(e) {
  const target = hit(e);
  if (picking) {
    if (target && target.kind === "mount") {
      setHover(null);
      window.dispatchEvent(new CustomEvent("scrimmage:mount-picked", { detail: { name: target.name } }));
    }
    return;
  }
  if (target && target.kind === "instance") select(target.name);
}

// -- empty / read-only ------------------------------------------------------------------------
function updateEmpty() {
  const el = $("#view-empty");
  if (!el) return;
  const s = store.state;
  let msg = "";
  if (s && s.read_only) msg = t("No 3D view: this config is read-only.");
  else if (s && !s.parts.length) msg = t("No parts yet. Add one from the library.");
  else if (s && store.view && !built.geoms.length && s.errors.length) msg = t("No 3D view while the robot has errors.");
  el.textContent = msg;
  el.hidden = !msg;
}

// -- test helpers -----------------------------------------------------------------------------
const toScreen = (v) => view.toScreen(v);

function screenPos(name) {
  if (!renderer) return null;
  const m = built.mounts.find((g) => g.userData.mount === name);
  if (m) return toScreen(m.getWorldPosition(new THREE.Vector3()));
  // the first of the instance's geoms whose center is not hidden behind another part
  const mine = built.geoms.filter((g) => g.userData.instance === name);
  for (const g of mine) {
    const p = toScreen(g.getWorldPosition(new THREE.Vector3()));
    if (p && hit({ clientX: p.x, clientY: p.y }, true)?.name === name) return p;
  }
  const box = new THREE.Box3();
  for (const g of mine) box.expandByObject(g);
  return box.isEmpty() ? null : toScreen(box.getCenter(new THREE.Vector3()));
}
