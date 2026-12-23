// cursorOrbit(controls, root): makes an OrbitControls camera turn, pan and zoom about what is under the pointer,
// not about a fixed point. Far from that point (a robot across the field) turning swung the view about the starting
// point, panning moved the far robot slower than the pointer and zooming crawled.
//
// When a drag starts and when the wheel turns, the point under the pointer is picked: the nearest visible mesh of
// `root` that the pointer's ray hits, else the floor (z = 0), else nothing (the controls are left as they are). Then:
//   - a turn (the left button, or one finger) swings the camera about that point itself: left and right about the
//     world's z, up and down about the camera's own right axis, as fast as OrbitControls turns (2π per view height).
//     It stops short of looking straight up or down. OrbitControls' own turning is switched off.
//   - a pan or a zoom (left with Shift, Ctrl or ⌘, the right button, the wheel, two fingers) is OrbitControls' own,
//     with its target moved first along the line of sight to the picked point's depth: the camera does not move, so
//     nothing jumps, and the point under the pointer then pans with the pointer and is zoomed toward at a pace set
//     by how far away it is. Zooming goes toward the pointer (zoomToCursor).
// The camera's up must be +z (the scene's). Returns {off(): takes the listeners off, pivot(): the last point picked
// (a THREE.Vector3, or null)}.

import * as THREE from "three";

const STEEP = 0.995;     // |forward.z| a turn may not pass: about 6° from straight up or down
const WHEEL_REPICK_MS = 150, WHEEL_REPICK_PX = 4;   // wheel turns this close together reuse the last pick

export function cursorOrbit(controls, root) {
  const camera = controls.object, el = controls.domElement;
  controls.enableRotate = false;
  controls.zoomToCursor = true;
  const ray = new THREE.Raycaster();
  const floor = new THREE.Plane(new THREE.Vector3(0, 0, 1), 0);
  const ndc = new THREE.Vector2();
  const pointers = new Set();
  let turning = null;   // {id, x, y, pivot}
  let lastWheel = { t: -Infinity, x: NaN, y: NaN };
  let picked = null;

  const shown = (o) => { for (; o; o = o.parent) if (!o.visible) return false; return true; };

  // The point under the pointer at client (x, y), or null.
  function pick(x, y) {
    const r = el.getBoundingClientRect();
    if (!r.width || !r.height) return null;
    ndc.set(((x - r.left) / r.width) * 2 - 1, -((y - r.top) / r.height) * 2 + 1);
    camera.updateMatrixWorld();
    ray.setFromCamera(ndc, camera);
    const hit = ray.intersectObject(root, true).find((h) => h.object.isMesh && shown(h.object));
    picked = hit ? hit.point.clone() : ray.ray.intersectPlane(floor, new THREE.Vector3());
    return picked;
  }

  const forward = () => {   // the line of sight now (the camera's matrix waits for the next drawing otherwise)
    camera.updateMatrixWorld();
    return new THREE.Vector3(0, 0, -1).transformDirection(camera.matrixWorld);
  };

  // Moves the target along the line of sight to p's depth (the camera stays put).
  function aimAt(p) {
    if (!p) return;
    const f = forward();
    const depth = p.clone().sub(camera.position).dot(f);
    if (!(depth > camera.near * 2)) return;
    controls.target.copy(camera.position).addScaledVector(f, depth);
    controls.update();
  }

  function turn(dx, dy) {
    const { pivot } = turning;
    const h = el.clientHeight || 1;
    const yaw = (-2 * Math.PI * dx / h) * controls.rotateSpeed;
    const pitch = (-2 * Math.PI * dy / h) * controls.rotateSpeed;
    const f = forward();
    const right = new THREE.Vector3().crossVectors(f, camera.up).normalize();
    const q = new THREE.Quaternion().setFromAxisAngle(camera.up, yaw);
    const qp = new THREE.Quaternion().setFromAxisAngle(right, pitch).premultiply(q);
    if (Math.abs(f.clone().applyQuaternion(qp).z) < STEEP) q.copy(qp);   // else turn left / right only
    const depth = pivot.clone().sub(camera.position).dot(f);
    camera.position.sub(pivot).applyQuaternion(q).add(pivot);
    f.applyQuaternion(q);
    controls.target.copy(camera.position).addScaledVector(f, Math.max(depth, camera.near * 2));
    controls.update();
  }

  function down(e) {
    if (!controls.enabled) return;
    pointers.add(e.pointerId);
    if (pointers.size > 1) { turning = null; aimAt(pick(e.clientX, e.clientY)); return; }   // two fingers: pan and zoom
    const p = pick(e.clientX, e.clientY);
    const turnDrag = e.button === 0 && !(e.ctrlKey || e.metaKey || e.shiftKey);
    if (turnDrag && p) {
      turning = { id: e.pointerId, x: e.clientX, y: e.clientY, pivot: p };
      aimAt(p);
    } else if (!turnDrag) {
      aimAt(p);
    }
  }
  function move(e) {
    if (!turning || e.pointerId !== turning.id || !controls.enabled) return;
    const dx = e.clientX - turning.x, dy = e.clientY - turning.y;
    turning.x = e.clientX; turning.y = e.clientY;
    if (dx || dy) turn(dx, dy);
  }
  function up(e) {
    pointers.delete(e.pointerId);
    if (turning && e.pointerId === turning.id) turning = null;
  }
  function wheel(e) {
    if (!controls.enabled) return;
    const now = performance.now();
    const near = Math.hypot(e.clientX - lastWheel.x, e.clientY - lastWheel.y) < WHEEL_REPICK_PX;
    if (near && now - lastWheel.t < WHEEL_REPICK_MS) { lastWheel.t = now; return; }
    lastWheel = { t: now, x: e.clientX, y: e.clientY };
    aimAt(pick(e.clientX, e.clientY));
  }

  // capture: before OrbitControls' own listeners on the same element, so a pan or zoom starts from the new target
  el.addEventListener("pointerdown", down, true);
  el.addEventListener("pointermove", move);
  el.addEventListener("pointerup", up);
  el.addEventListener("pointercancel", up);
  el.addEventListener("wheel", wheel, { capture: true, passive: true });
  const off = () => {
    el.removeEventListener("pointerdown", down, true);
    el.removeEventListener("pointermove", move);
    el.removeEventListener("pointerup", up);
    el.removeEventListener("pointercancel", up);
    el.removeEventListener("wheel", wheel, { capture: true });
  };
  return { off, pivot: () => picked };
}
