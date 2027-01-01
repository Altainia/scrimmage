// The shape editor's axis display (bench_edit.js): a triad in the view's bottom-left corner that turns with the
// camera, and the marker drawn on a shape while the pointer is over, or focus is in, a field tied to an axis.
//
//   makeTriad(renderer) -> {render(camera), dispose(), drawn, labels}
//       Red x, green y, blue z, drawn after the main view in its own scissored corner viewport (SIZE px) by a small
//       orthographic camera that copies the main camera's rotation. Its labels ("x", "y", "z"; docs/guide/bench-tab.md
//       says which way each points) are page text over the canvas, so they stay legible and translated.
//       Not pickable: it isn't in the view's scene.
//   showMarker(scene, {instance, kind, axis, frame, measures, own}) -> the marker's direction ([x, y, z]: an arrow's
//   or a line's, a ring's axis) or null; clearMarker(); markerColor() ("#rrggbb" or null); markerEnds() (a dimension
//   line's two ends, [[x, y, z], [x, y, z]], or null)
//       One marker at a time, in the axis color, drawn over everything:
//         move     an arrow from the shape's center along the bench's axis (a center, a direction, a velocity), or
//                  with `own` along the shape's own axis (a single-axis field such as a plate's surface_speed);
//         size     a dimension line with end ticks across the shape's extent along its own axis;
//         turn     a ring about the axis; for a rot_deg (frame.rot) the axis changing that component turns about
//                  (ringAxis: z the bench's, y tilted by the z rotation, x by y then z, as the loader composes it);
//         measure  a dimension line across the shape: a width or length along the shape's own axis (frame.along), a
//                  diameter or thickness across it, a radius from the center out; a curve's radius or thickness
//                  where frame.radial puts it ({dir, lo, hi} from the center: the arc's own radius at an angle).
//       frame: {center: Vector3, quaternion: the shape's own frame, points: world points of its extent (its bounding
//       boxes' corners), along: its own axis (a unit Vector3) or null, rot: a rot_deg [x, y, z] or null, radial: a
//       curve's radius or thickness line or null}.
//   axisColor(axis) -> a THREE.Color: app.css's --field-axis-x, -y or -z as the theme shows it now (the triad, the
//       marker and the handles; each follows a theme change: theme.onChange)

import * as THREE from "three";
import { h } from "./app.js";
import { t, live } from "./i18n.js";
import { theme } from "./theme.js";

const AXIS_TOKEN = { x: "--field-axis-x", y: "--field-axis-y", z: "--field-axis-z" };
export const axisColor = (axis) => new THREE.Color(theme.color(AXIS_TOKEN[axis]));
const measureColor = () => new THREE.Color(theme.color("--field-aim"));   // a length, not an axis
const middleColor = () => new THREE.Color(theme.color("--field-line"));
const AXES = ["x", "y", "z"];
const UNIT = { x: new THREE.Vector3(1, 0, 0), y: new THREE.Vector3(0, 1, 0), z: new THREE.Vector3(0, 0, 1) };
const SIZE = 84;    // px: the triad's corner
const REACH = 1.25; // the triad camera's half-width, in arrow lengths (room for the arrowheads; labels go outside)
const LABELS = { x: () => "x", y: () => "y", z: () => "z" };   // the file's own key letters: not translated

// A rod from `a` to `b` (Vector3s), radius r.
function rod(a, b, r, mat, out) {
  const d = b.clone().sub(a);
  const len = d.length();
  if (len < 1e-9) return;
  const geo = new THREE.CylinderGeometry(r, r, len, 10);
  const m = new THREE.Mesh(geo, mat);
  m.position.copy(a).addScaledVector(d, 0.5);
  m.quaternion.setFromUnitVectors(UNIT.y, d.normalize());
  out.add(m);
}
// A cone with its tip at `tip`, pointing along unit `dir`.
function cone(tip, dir, r, len, mat, out) {
  const m = new THREE.Mesh(new THREE.ConeGeometry(r, len, 14), mat);
  m.position.copy(tip).addScaledVector(dir, -len / 2);
  m.quaternion.setFromUnitVectors(UNIT.y, dir);
  out.add(m);
}
// A unit vector square to unit `dir`.
function across(dir) {
  const v = new THREE.Vector3().crossVectors(dir, UNIT.z);
  if (v.lengthSq() < 1e-6) v.crossVectors(dir, UNIT.x);
  return v.normalize();
}
const disposeTree = (obj) => obj.traverse((o) => { if (o.geometry) o.geometry.dispose(); if (o.material) o.material.dispose(); });

// -- the triad --------------------------------------------------------------------------------------------------------
export function makeTriad(renderer) {
  const scene = new THREE.Scene();
  const cam = new THREE.OrthographicCamera(-REACH, REACH, REACH, -REACH, 0.1, 20);
  const mats = {};
  for (const a of AXES) {
    const mat = mats[a] = new THREE.MeshBasicMaterial({ color: axisColor(a) });
    const tip = UNIT[a].clone();
    rod(new THREE.Vector3(), tip.clone().multiplyScalar(0.72), 0.045, mat, scene);
    cone(tip, UNIT[a], 0.12, 0.3, mat, scene);
  }
  const middle = new THREE.MeshBasicMaterial({ color: middleColor() });
  scene.add(new THREE.Mesh(new THREE.SphereGeometry(0.07, 12, 8), middle));
  const stop = theme.onChange(() => { for (const a of AXES) mats[a].color.copy(axisColor(a)); middle.color.copy(middleColor()); });
  const spans = Object.fromEntries(AXES.map((a) => [a, h("span", { class: `bench-triad-label axis-${a}`, dataset: { axis: a } }, live(LABELS[a]))]));
  const layer = h("div", { class: "bench-triad", "aria-hidden": "true" }, ...Object.values(spans));
  const size = new THREE.Vector2();
  const p = new THREE.Vector3(), o = new THREE.Vector3();
  const triad = {
    drawn: false,
    get labels() { return AXES.map((a) => LABELS[a]()); },
    get colors() { return AXES.map((a) => `#${mats[a].color.getHexString()}`); },
    render(camera) {
      const cv = renderer.domElement;
      if (!layer.isConnected && cv.parentElement) cv.parentElement.append(layer);
      cam.quaternion.copy(camera.quaternion);
      cam.position.set(0, 0, 5).applyQuaternion(camera.quaternion);
      cam.updateMatrixWorld();
      const auto = renderer.autoClear;
      renderer.autoClear = false;
      renderer.clearDepth();
      renderer.setScissorTest(true);
      renderer.setScissor(0, 0, SIZE, SIZE);
      renderer.setViewport(0, 0, SIZE, SIZE);
      renderer.render(scene, cam);
      renderer.setScissorTest(false);
      renderer.getSize(size);
      renderer.setViewport(0, 0, size.x, size.y);
      renderer.autoClear = auto;
      // each label just past its arrow's tip, on the side away from the middle (so it doesn't hide the arrows), in
      // the canvas's own pixels
      const top = cv.clientHeight - SIZE;
      o.set(0, 0, 0).project(cam);
      for (const a of AXES) {
        p.copy(UNIT[a]).project(cam);
        const dx = p.x - o.x, dy = o.y - p.y, len = Math.hypot(dx, dy) || 1;
        const ux = dx / len, uy = dy / len;
        spans[a].style.left = `${((p.x + 1) / 2) * SIZE + ux * 4}px`;
        spans[a].style.top = `${top + ((1 - p.y) / 2) * SIZE + uy * 4}px`;
        spans[a].style.transform = `translate(${-50 + 50 * ux}%, ${-50 + 50 * uy}%)`;
      }
      triad.drawn = true;
    },
    dispose() { stop(); disposeTree(scene); layer.remove(); triad.drawn = false; },
  };
  return triad;
}

// -- the marker -------------------------------------------------------------------------------------------------------
let current = null;   // {group, scene}

export const markerColor = () => (current ? current.color : null);   // the marker's, as "#rrggbb"
export const markerEnds = () => (current ? current.ends : null);

export function clearMarker() {
  if (!current) return;
  current.scene.remove(current.group);
  disposeTree(current.group);
  current = null;
}

// The axis a rot_deg component turns about, as the loader composes it (parts/model.py quat_from_rpy: about the fixed
// x, then y, then z, q = qz·qy·qx): changing z turns about the bench's z; y about y turned by the z rotation; x about
// x turned by the y rotation, then the z. Task 6's turn rings use it too.
export function ringAxis(axis, rot) {
  const v = UNIT[axis].clone();
  if (!rot) return v;
  const [, ry, rz] = rot.map((d) => THREE.MathUtils.degToRad(Number(d) || 0));
  if (axis === "x") v.applyAxisAngle(UNIT.y, ry);
  if (axis !== "z") v.applyAxisAngle(UNIT.z, rz);
  return v;
}

// The extent of frame.points along unit `dir` from the center: [lo, hi].
function extent(frame, dir) {
  let lo = 0, hi = 0;
  for (const q of frame.points) {
    const s = q.clone().sub(frame.center).dot(dir);
    lo = Math.min(lo, s); hi = Math.max(hi, s);
  }
  return [lo, hi];
}

export function showMarker(scene, { kind, axis, frame, measures = null, own = false }) {
  clearMarker();
  if (!frame || !frame.points.length) return null;
  let shown = null;
  const { center } = frame;
  const scale = Math.max(0.02, ...frame.points.map((q) => q.distanceTo(center)));
  const r = Math.max(0.0015, scale * 0.016);
  const mat = new THREE.MeshBasicMaterial({ color: axis ? axisColor(axis) : measureColor(), depthTest: false, transparent: true, opacity: 0.95 });
  const group = new THREE.Group();
  group.renderOrder = 10;
  // a dimension line from center + dir * lo to center + dir * hi, with ticks across it at both ends
  let ends = null;
  const dimension = (dir, lo, hi) => {
    const a = center.clone().addScaledVector(dir, lo), b = center.clone().addScaledVector(dir, hi);
    ends = [a.toArray(), b.toArray()];
    rod(a, b, r, mat, group);
    const tick = across(dir).multiplyScalar(Math.max(r * 6, (hi - lo) * 0.08));
    for (const e of [a, b]) rod(e.clone().sub(tick), e.clone().add(tick), r, mat, group);
  };
  if (kind === "move") {
    const dir = own ? UNIT[axis].clone().applyQuaternion(frame.quaternion) : UNIT[axis];
    const len = extent(frame, dir)[1] + Math.max(scale * 0.4, 0.03);
    const head = Math.min(len * 0.3, Math.max(r * 8, 0.01));
    shown = dir;
    const tip = center.clone().addScaledVector(dir, len);
    rod(center, tip.clone().addScaledVector(dir, -head), r, mat, group);
    cone(tip, dir, head * 0.4, head, mat, group);
  } else if (kind === "size") {
    const dir = UNIT[axis].clone().applyQuaternion(frame.quaternion);
    shown = dir;
    dimension(dir, ...extent(frame, dir));
  } else if (kind === "turn") {
    const n = ringAxis(axis, frame.rot);
    shown = n;
    let radius = 0;
    for (const q of frame.points) { const d = q.clone().sub(center); radius = Math.max(radius, d.addScaledVector(n, -d.dot(n)).length()); }
    radius = Math.max(radius * 1.1, 0.02);
    const ring = new THREE.Mesh(new THREE.TorusGeometry(radius, r, 8, 64), mat);
    ring.position.copy(center);
    ring.quaternion.setFromUnitVectors(UNIT.z, n);
    group.add(ring);
    // an arrowhead on the ring: the way a positive angle turns (right-handed)
    const u = across(n), at = center.clone().addScaledVector(u, radius);
    cone(at, new THREE.Vector3().crossVectors(n, u).normalize(), r * 4, r * 10, mat, group);
  } else if (kind === "measure" && frame.radial && (measures === "radius" || measures === "thickness")) {
    shown = frame.radial.dir.clone();
    dimension(shown, frame.radial.lo, frame.radial.hi);
  } else if (kind === "measure") {
    const along = frame.along || UNIT.z.clone().applyQuaternion(frame.quaternion);
    if (measures === "width" || measures === "length") { shown = along; dimension(along, ...extent(frame, along)); }
    else {
      const dir = across(along);
      shown = dir;
      const [lo, hi] = extent(frame, dir);
      dimension(dir, measures === "radius" ? 0 : lo, hi);
    }
  }
  group.traverse((o) => { o.renderOrder = 10; });
  scene.add(group);
  current = { group, scene, color: `#${mat.color.getHexString()}`, ends };
  return shown ? shown.toArray() : null;
}
