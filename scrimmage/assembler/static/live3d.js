// The live view: draws the robot and the field from /api/live/view and moves them with pose frames from the stream.
//
// setModel(view) builds a static group (the floor and world geoms with mover -1) and one THREE.Group per mover
// holding that mover's geoms at their local poses. applyFrame({poses, n}) sets each mover group's pose (ignored if
// n differs from the mover count). Scene frame is MuJoCo's: z up, quaternions w, x, y, z.
//
// A pneumatic cylinder (view.cylinders, assembler/view.py) is drawn between its two pins instead of by its part's
// geoms: a barrel (the bore's diameter, the retracted length long) from pin a toward pin b, and the rod (its
// diameter) the rest of the way, placed again with every frame. cylinderShapes() gives each one's drawn lengths.
//
// A sensor (view.sensors, assembler/view.py: a beam break, distance or color sensor) is a thin line between its two
// pins, placed again with every frame, drawn faint and lit (bright) while lightSensors() says it is on. A camera is
// drawn as its view cone instead: four lines from its `a` to its `corners` (its view's far corners, max_range out),
// lit while it sees a tag; showCameraTags(name, ids) draws a line from the camera to each listed tag's face
// (view.apriltags). sensorShapes() gives each one's ends in the world and whether it is lit, and a camera's `tags`.
//
// A mover below PARK_Z_HIDE (a parked ball, a parked soft ring, or a soft NOTE's rigid stand-in while its ring is in
// use: all at z = -20) is hidden. outline(i) draws mover i (a piece the Test
// tab's replay points at) with a colored rim, a larger back-faced copy of its geoms; outline(-1) takes it off.
// setScore(range) draws the test range's counts
// ({goals, fired, held}, or null for none) as an overlay in the top-left corner.
//
// Camera modes: follow (behind and above the robot's root mover, yaw-following, smoothed), top (straight down over
// the floor), driver (a driver's eyes behind their station in the alliance wall, setStation(); drag to turn the head,
// double-click to look straight out again: driverview.js), free (OrbitControls, turning, panning and
// zooming about the point under the pointer: orbitpivot.js; with the `orbit` option, as the Test tab's replay, the view
// starts in follow's framing and is then free about the robot). Rendering is
// on demand. The follow camera tracks view.root_mover (-1: it looks at the floor center instead).
// Where WebGL is software (SwiftShader, llvmpipe: no GPU acceleration) the view draws at half resolution without
// antialiasing and at most every SOFTWARE_MS, so drawing doesn't starve the page.
// For tests: window.__scrimmage.live3d = {groups, lastSeq, camera, root, follow, software, tagLabels, background (#rrggbb:
// --watch-bg in the page's theme), hiddenMovers() (how many movers the last frame hid: parked under PARK_Z_HIDE),
// station and look (the driver camera's: setStation's, and its head turn {yaw, pitch}), fov (the camera's, degrees),
// pivot (the free orbit's last picked point, [x, y, z] or null), screenOf([x, y, z]) (that world point's client
// [x, y] on the canvas)} of the
// newest live view not yet
// disposed (the Drive tab's, or the Scenario run panel's Watch view while it is shown). tagLabels is how many AprilTag
// ID labels (sprites, one per view.apriltags entry, 3 cm out from the tag's face) the view draws.

import * as THREE from "three";
import { OrbitControls } from "./vendor/OrbitControls.js";
import { cursorOrbit } from "./orbitpivot.js";
import { driverEye, startLook, turnLook, FOV as DRIVER_FOV } from "./driverview.js";
import { meshGeometry, primitive, setPose, geomMaterial, buildFloor } from "./scene3d.js";
import { theme } from "./theme.js";
import { t, liveAttr } from "./i18n.js";

const FOLLOW_BACK = 2.2, FOLLOW_UP = 1.4, FOLLOW_LOOK_UP = 0.25, FOLLOW_SMOOTH = 0.18;
const VIEW_FOV = 50;   // degrees, vertical: every camera but the driver's (driverview.js)
const MODES = ["follow", "top", "driver", "free"];
const PARK_Z_HIDE = -10;   // movers below this are parked, not drawn
const SOFTWARE_MS = 66;   // about 15 drawings a second
const OUTLINE = 0xd6336c, OUTLINE_SCALE = 1.5;   // outline(i)'s rim: a pink that stands out from a yellow ball and the field
const BARREL_RGBA = [0.55, 0.55, 0.6, 1], ROD_RGBA = [0.8, 0.7, 0.35, 1];   // the stock cylinder's steel and brass
const UP = new THREE.Vector3(0, 1, 0);   // three's cylinders run along y
const SENSOR_RADIUS = 0.003;   // m: a sensor's drawn line
const SENSOR_OFF = 0x9aa4ad, SENSOR_ON = 0xff2d2d, SENSOR_OFF_OPACITY = 0.6;   // a faint gray line; a bright red one
const TAG_LINE = 0x2f9e44;   // a camera's line to a tag it sees: green

// Is WebGL drawn in software here? Asked once, from a throwaway context, before the real renderer picks antialiasing.
let softwareGL = null;
export function isSoftwareGL() {
  if (softwareGL === null) {
    softwareGL = false;
    try {
      const gl = document.createElement("canvas").getContext("webgl2") || document.createElement("canvas").getContext("webgl");
      if (gl) {
        const ext = gl.getExtension("WEBGL_debug_renderer_info");
        const name = String(gl.getParameter(ext ? ext.UNMASKED_RENDERER_WEBGL : gl.RENDERER) || "");
        softwareGL = /swiftshader|llvmpipe|softpipe|software/i.test(name);
        const lose = gl.getExtension("WEBGL_lose_context");
        if (lose) lose.loseContext();
      }
    } catch { softwareGL = false; }
  }
  return softwareGL;
}

const views = [];   // the live views not yet disposed, oldest first

function hook() {
  if (!window.__scrimmage) return;
  const v = views[views.length - 1];
  if (!v) { delete window.__scrimmage.live3d; return; }
  Object.defineProperty(window.__scrimmage, "live3d", {
    configurable: true, enumerable: true,
    get: () => ({ groups: v.groups.length, lastSeq: v.lastSeq, camera: v.mode, root: v.rootMover, follow: v.followTarget.toArray(), eye: v.camera.position.toArray(),
                  software: v.software, tagLabels: v.tagLabels.length, background: `#${v.scene.background.getHexString()}`,
                  hiddenMovers: () => v.groups.filter((g) => !g.visible).length,
                  station: v.station, look: { ...v.look }, fov: v.camera.fov,
                  pivot: v.orbit.pivot() ? v.orbit.pivot().toArray() : null, screenOf: (p) => v.screenOf(p) }),
  });
}

const TAG_LABEL_OUT = 0.03, TAG_LABEL_SIZE = 0.2;   // m: a tag label's distance from its tag's face, and its side

function paintLabel(canvas, id) {   // the ID in the page's text color on a clear background
  const c = canvas.getContext("2d");
  c.clearRect(0, 0, canvas.width, canvas.height);
  c.fillStyle = theme.color("--text");
  c.font = "bold 40px sans-serif";
  c.textAlign = "center";
  c.textBaseline = "middle";
  c.fillText(String(id), canvas.width / 2, canvas.height / 2);
}

const yawOf = (q) => Math.atan2(2 * (q[0] * q[3] + q[1] * q[2]), 1 - 2 * (q[2] * q[2] + q[3] * q[3]));   // q = w, x, y, z

export class LiveView {
  // `near`: the follow camera's distance as a share of the Drive tab's (the Test tab's small replay, about a
  // mechanism, sits nearer the robot). `orbit`: the first robot drawn is framed as the follow camera would, and the
  // camera is then the free orbit about it (the Test tab's replay: turned, panned and zoomed like the Part tab's
  // view); later robots keep the view.
  // `listed`: false keeps it out of window.__scrimmage.live3d (Setup's start preview, beside the replay).
  constructor(container, { near = 1, orbit = false, listed = true } = {}) {
    this.container = container;
    this.near = near;
    this.orbitStart = orbit;
    this.framed = false;
    this.software = isSoftwareGL();
    this.renderer = new THREE.WebGLRenderer({ antialias: !this.software });
    this.renderer.setPixelRatio(this.software ? 0.5 : window.devicePixelRatio || 1);
    this.lastDraw = 0;
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.domElement.className = "view-canvas";
    this.renderer.domElement.setAttribute("role", "img");
    liveAttr(this.renderer.domElement, "aria-label", () => t("3D view of the field and robot"));

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(theme.color("--watch-bg"));   // the page's theme (app.css)
    this.offTheme = theme.onChange(() => {
      this.scene.background.set(theme.color("--watch-bg"));
      for (const l of this.tagLabels) paintLabel(l.canvas, l.id);
      for (const l of this.tagLabels) l.texture.needsUpdate = true;
      this.requestRender();
    });
    const hemi = new THREE.HemisphereLight(0xffffff, 0x8a8f96, 2.0);
    hemi.position.set(0, 0, 1);
    const sun = new THREE.DirectionalLight(0xffffff, 1.6);
    sun.position.set(3, -2, 6);
    this.scene.add(hemi, sun, sun.target);

    this.camera = new THREE.PerspectiveCamera(VIEW_FOV, 1, 0.02, 200);
    this.camera.up.set(0, 0, 1);   // before OrbitControls, which reads camera.up once
    this.camera.position.set(-2, -3, 3);
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.addEventListener("change", () => this.requestRender());

    this.model = new THREE.Group();
    this.scene.add(this.model);
    this.orbit = cursorOrbit(this.controls, this.model);   // free orbit turns, pans and zooms about the pointer's point
    this.groups = [];
    this.disposables = [];
    this.outlines = [];       // the outline(i) rim's meshes (their geometries are the mover's own)
    this.outlined = -1;
    this.cylinders = [];      // {spec (the view's), barrel, rod (meshes), lengths: [barrel, rod] as drawn}
    this.sensors = [];        // {spec (the view's), meshes (1 line, or a camera's 4 edges), lit, ends: [a, b] in the
    //                           world as drawn, and a camera's tags (the IDs shown) and tagLines (their meshes)}
    this.tagFaces = new Map();   // an AprilTag's ID -> its face point (view.apriltags), where a camera's line ends
    this.tagLabels = [];      // {id, canvas, texture}: an AprilTag's ID label (a sprite in the model)
    this.floorInfo = { pos: [8, 4, 0], size: [8, 4] };
    this.rootMover = 0;
    this.mode = "follow";
    this.station = null;      // the driver camera's station ("blue1" ... "red3"; null: blue2)
    this.look = startLook();  // the driver camera's head turn ({yaw, pitch}: driverview.js)
    this.lastSeq = -1;
    this.followYaw = null;
    this.followTarget = new THREE.Vector3();
    this.pending = false;
    this.disposed = false;

    this.score = document.createElement("div");
    this.score.className = "view-score";
    this.score.hidden = true;
    container.replaceChildren(this.renderer.domElement, this.score);
    this.offLook = this.lookListeners();
    this.observer = new ResizeObserver(() => this.resize());
    this.observer.observe(container);
    this.onLost = (e) => e.preventDefault();
    this.renderer.domElement.addEventListener("webglcontextlost", this.onLost);

    if (listed) views.push(this);
    hook();
    this.setCamera("follow");
    this.resize();
  }

  clear() {
    this.outline(-1);
    for (const d of this.disposables) d.dispose();
    this.disposables = [];
    this.model.clear();
    this.groups = [];
    this.cylinders = [];
    this.sensors = [];
    this.tagLabels = [];
    this.tagFaces = new Map();
    this.tagMat = null;   // disposed with the rest
  }

  // An AprilTag's ID as a sprite 3 cm out from the tag's face (along its normal, +x of its quaternion w, x, y, z).
  addTagLabel(parent, tag) {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 64;
    paintLabel(canvas, tag.id);
    const texture = new THREE.CanvasTexture(canvas);
    const mat = new THREE.SpriteMaterial({ map: texture, depthTest: false, transparent: true });
    this.disposables.push(texture, mat);
    const sprite = new THREE.Sprite(mat);
    const [w, x, y, z] = tag.quat;
    const normal = new THREE.Vector3(1, 0, 0).applyQuaternion(new THREE.Quaternion(x, y, z, w));
    sprite.position.set(...tag.face).addScaledVector(normal, TAG_LABEL_OUT);
    sprite.scale.set(TAG_LABEL_SIZE, TAG_LABEL_SIZE, 1);
    sprite.renderOrder = 1;
    parent.add(sprite);
    this.tagLabels.push({ id: tag.id, canvas, texture });
  }

  setModel(view) {
    this.clear();
    view = view || {};
    const stat = new THREE.Group();
    this.model.add(stat);
    if (view.floor) {
      const f = buildFloor(view.floor);
      stat.add(f.group);
      this.disposables.push(...f.disposables);
      this.floorInfo = view.floor;
    }
    this.groups = (view.movers || []).map(() => {
      const g = new THREE.Group();
      this.model.add(g);
      return g;
    });
    const meshGeoms = (view.meshes || []).map(() => null);   // built on first use, shared between geoms
    const cylinderParts = new Set((view.cylinders || []).map((c) => c.name));
    const add = (gd) => {
      if (gd.rgba && gd.rgba[3] <= 0) return;
      if (gd.instance && cylinderParts.has(gd.instance)) return;   // drawn between its pins instead (below)
      let geo;
      if (gd.type === "mesh") {
        const m = view.meshes && view.meshes[gd.mesh];
        if (!m) return;
        if (!meshGeoms[gd.mesh]) { meshGeoms[gd.mesh] = meshGeometry(m); this.disposables.push(meshGeoms[gd.mesh]); }
        geo = meshGeoms[gd.mesh];
      } else {
        const mover = gd.mover >= 0 && view.movers ? view.movers[gd.mover] : null;
        geo = primitive(gd.type, gd.size, !!(mover && String(mover.name).startsWith("ball.")));   // a range ball
        if (!geo) return;
        this.disposables.push(geo);
      }
      const mat = geomMaterial(gd.rgba, gd.type === "mesh");
      this.disposables.push(mat);
      const mesh = new THREE.Mesh(geo, mat);
      const parent = gd.mover >= 0 ? this.groups[gd.mover] : stat;
      if (!parent) return;
      if (gd.mover >= 0) setPose(mesh, gd.lpos, gd.lquat);
      else setPose(mesh, gd.pos, gd.quat);   // static geoms sit at their world pose
      parent.add(mesh);
    };
    for (const gd of view.geoms || []) add(gd);
    for (const gd of view.world_geoms || []) add(gd);
    for (const tag of view.apriltags || []) this.addTagLabel(stat, tag);
    for (const tag of view.apriltags || []) this.tagFaces.set(tag.id, tag.face);
    const tube = (radius, rgba) => {
      const geo = new THREE.CylinderGeometry(radius, radius, 1, 24), mat = geomMaterial(rgba);
      this.disposables.push(geo, mat);
      const mesh = new THREE.Mesh(geo, mat);
      stat.add(mesh);
      return mesh;
    };
    this.cylinders = (view.cylinders || []).map((c) => ({ spec: c, barrel: tube(c.bore / 2, BARREL_RGBA),
      rod: tube(c.rod / 2, ROD_RGBA), lengths: [0, 0] }));
    this.lineGeo = new THREE.CylinderGeometry(SENSOR_RADIUS, SENSOR_RADIUS, 1, 8);   // shared by every line
    this.disposables.push(this.lineGeo);
    this.stat = stat;
    this.sensors = (view.sensors || []).map((sp) => {
      const mat = new THREE.MeshBasicMaterial({ color: SENSOR_OFF, transparent: true, opacity: SENSOR_OFF_OPACITY });
      this.disposables.push(mat);
      const meshes = (sp.kind === "camera" ? sp.corners : [sp.b]).map(() => {
        const mesh = new THREE.Mesh(this.lineGeo, mat);
        stat.add(mesh);
        return mesh;
      });
      return { spec: sp, meshes, lit: false, ends: [[0, 0, 0], [0, 0, 0]], tags: [], tagLines: [] };
    });
    // where each mover starts (the view's poses, as a frame's): drawn there until the first frame, not at the
    // world's origin, the field's corner
    const n = this.groups.length;
    if (Array.isArray(view.poses) && view.poses.length === n * 7) this.applyFrame({ seq: -1, poses: view.poses, n });
    else this.placeCylinders();
    this.rootMover = Number.isInteger(view.root_mover) ? view.root_mover : -1;   // -1: follow falls back to the floor
    this.lastSeq = -1;
    this.followYaw = null;
    if (!this.orbitStart) this.setCamera(this.mode);
    else if (!this.framed) this.orbitFromFollow();
  }

  // Frame the robot as the follow camera would, then make that the free orbit about it.
  orbitFromFollow() {
    this.setCamera("follow");
    const r = this.rootPose();
    if (!r) return;               // nothing to orbit yet: framed when a robot is drawn
    const target = this.followTarget.clone();
    target.z += FOLLOW_LOOK_UP;
    this.mode = "free";
    this.controls.enabled = true;
    this.controls.target.copy(target);
    this.controls.update();
    this.framed = true;
    this.requestRender();
  }

  applyFrame(frame) {
    if (frame.n !== this.groups.length) return;
    const p = frame.poses;
    for (let i = 0; i < frame.n; i++) {
      const o = i * 7;
      setPose(this.groups[i], [p[o], p[o + 1], p[o + 2]], [p[o + 3], p[o + 4], p[o + 5], p[o + 6]]);
      this.groups[i].visible = p[o + 2] >= PARK_Z_HIDE;
    }
    this.placeCylinders();
    this.lastSeq = frame.seq;
    this.requestRender();
  }

  // A pin ([mover, pos], assembler/view.py) where its mover group is now.
  pin([mover, pos]) {
    const v = new THREE.Vector3(pos[0], pos[1], pos[2]);
    const g = mover >= 0 ? this.groups[mover] : null;   // -1: a body that never moves, pos in the world
    return g ? v.applyQuaternion(g.quaternion).add(g.position) : v;
  }

  // Each cylinder between its pins where the mover groups are now: the barrel from pin a, the rod on to pin b; and
  // each sensor's line between its two pins.
  placeCylinders() {
    const pin = (p) => this.pin(p);
    const place = (mesh, from, along, start, length) => {
      mesh.visible = length > 1e-6;
      mesh.position.copy(from).addScaledVector(along, start + length / 2);
      mesh.quaternion.setFromUnitVectors(UP, along);
      mesh.scale.set(1, Math.max(length, 1e-6), 1);
    };
    for (const c of this.cylinders) {
      const a = pin(c.spec.a), along = pin(c.spec.b).sub(a);
      const apart = along.length();
      if (apart < 1e-9) along.set(1, 0, 0); else along.divideScalar(apart);
      const barrel = Math.min(c.spec.retracted, apart), rod = apart - barrel;
      place(c.barrel, a, along, 0, barrel);
      place(c.rod, a, along, barrel, rod);
      c.lengths = [barrel, rod];
    }
    const line = (mesh, a, b) => {
      const along = b.clone().sub(a), length = along.length();
      if (length < 1e-9) along.set(1, 0, 0); else along.divideScalar(length);
      place(mesh, a, along, 0, length);
    };
    for (const sn of this.sensors) {
      const a = pin(sn.spec.a), b = pin(sn.spec.b);
      const far = sn.spec.kind === "camera" ? sn.spec.corners : [sn.spec.b];
      sn.meshes.forEach((mesh, i) => line(mesh, a, pin(far[i])));
      sn.tagLines.forEach((mesh, i) => line(mesh, a, new THREE.Vector3(...this.tagFaces.get(sn.tags[i]))));
      sn.ends = [a.toArray(), b.toArray()];
    }
  }

  // Light each sensor whose `on(spec)` is true (the replay's sensor.<name> signal at the frame shown); dim the rest.
  lightSensors(on) {
    for (const sn of this.sensors) {
      const lit = !!on(sn.spec);
      if (lit === sn.lit) continue;
      sn.lit = lit;
      const mat = sn.meshes[0].material;   // a sensor's lines share one material
      mat.color.setHex(lit ? SENSOR_ON : SENSOR_OFF);
      mat.opacity = lit ? 1 : SENSOR_OFF_OPACITY;
      this.requestRender();
    }
  }

  // Camera `name`'s lines to the tags `ids` (the ones it sees at the frame shown); a tag the view doesn't draw is
  // left out.
  showCameraTags(name, ids) {
    const sn = this.sensors.find((x) => x.spec.name === name && x.spec.kind === "camera");
    if (!sn) return;
    const tags = (ids || []).filter((id) => this.tagFaces.has(id));
    if (tags.length === sn.tags.length && tags.every((id, i) => id === sn.tags[i])) return;
    sn.tags = tags;
    while (sn.tagLines.length < tags.length) {
      if (!this.tagMat) {
        this.tagMat = new THREE.MeshBasicMaterial({ color: TAG_LINE });
        this.disposables.push(this.tagMat);
      }
      const mesh = new THREE.Mesh(this.lineGeo, this.tagMat);
      this.stat.add(mesh);
      sn.tagLines.push(mesh);
    }
    while (sn.tagLines.length > tags.length) sn.tagLines.pop().removeFromParent();
    this.placeCylinders();
    this.requestRender();
  }

  sensorShapes() {
    return this.sensors.map((sn) => ({ name: sn.spec.name, lit: sn.lit, a: sn.ends[0], b: sn.ends[1],
      ...(sn.spec.kind === "camera" ? { tags: [...sn.tags] } : {}) }));
  }

  cylinderShapes() {
    return this.cylinders.map((c) => ({ name: c.spec.name, barrel: c.lengths[0], rod: c.lengths[1] }));
  }

  outline(i) {
    for (const m of this.outlines) { m.removeFromParent(); m.material.dispose(); }
    this.outlines = [];
    const g = i >= 0 ? this.groups[i] : null;
    this.outlined = g ? i : -1;
    for (const mesh of g ? g.children.filter((c) => c.isMesh) : []) {
      const rim = new THREE.Mesh(mesh.geometry, new THREE.MeshBasicMaterial({ color: OUTLINE, side: THREE.BackSide }));
      rim.position.copy(mesh.position);
      rim.quaternion.copy(mesh.quaternion);
      rim.scale.copy(mesh.scale).multiplyScalar(OUTLINE_SCALE);
      g.add(rim);
      this.outlines.push(rim);
    }
    this.requestRender();
  }

  setScore(range) {
    // made/sunk only come with a range's sources or sinks; such a range shows its line even without goals
    if (!range || (!range.goals && !range.made)) { this.score.hidden = true; this.score.textContent = ""; return; }
    const lines = Object.entries(range.goals || {}).map(([name, n]) => `${name} ${n}`);
    if (range.goals) lines.push(t("fired {fired} · held {held}", { fired: range.fired, held: range.held }));
    if (range.made) {
      const total = (counts) => Object.values(counts || {}).reduce((a, n) => a + n, 0);
      lines.push(t("made {made} · sunk {sunk}", { made: total(range.made), sunk: total(range.sunk) }));
    }
    this.score.textContent = lines.join("\n");
    this.score.hidden = false;
  }

  screenOf([x, y, z]) {   // a world point's client coordinates on the canvas (for tests)
    const r = this.renderer.domElement.getBoundingClientRect();
    this.camera.updateMatrixWorld();
    const p = new THREE.Vector3(x, y, z).project(this.camera);
    return [r.left + (p.x + 1) / 2 * r.width, r.top + (1 - p.y) / 2 * r.height];
  }

  // The driver camera's station; a new one starts the look straight out again.
  setStation(station) {
    if ((station || null) === this.station) return;
    this.station = station || null;
    this.look = startLook();
    if (this.mode === "driver") { this.placeCamera(true); this.requestRender(); }
  }

  // The driver camera's head turn: drag to look around (the scene follows the pointer), double-click to look straight
  // out again. Returns a function that takes the listeners off.
  lookListeners() {
    const el = this.renderer.domElement;
    let drag = null;
    const down = (e) => {
      if (this.mode !== "driver" || e.button !== 0 || drag) return;
      drag = { id: e.pointerId, x: e.clientX, y: e.clientY };
      el.setPointerCapture?.(e.pointerId);
    };
    const move = (e) => {
      if (!drag || e.pointerId !== drag.id) return;
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      drag.x = e.clientX; drag.y = e.clientY;
      if (this.mode !== "driver" || (!dx && !dy)) return;
      this.look = turnLook(this.look, dx, dy, el.clientHeight);
      this.placeCamera(true);
      this.requestRender();
    };
    const up = (e) => { if (drag && e.pointerId === drag.id) drag = null; };
    const reset = () => {
      if (this.mode !== "driver") return;
      this.look = startLook();
      this.placeCamera(true);
      this.requestRender();
    };
    el.addEventListener("pointerdown", down);
    el.addEventListener("pointermove", move);
    el.addEventListener("pointerup", up);
    el.addEventListener("pointercancel", up);
    el.addEventListener("dblclick", reset);
    return () => {
      el.removeEventListener("pointerdown", down);
      el.removeEventListener("pointermove", move);
      el.removeEventListener("pointerup", up);
      el.removeEventListener("pointercancel", up);
      el.removeEventListener("dblclick", reset);
    };
  }

  setCamera(mode) {
    if (!MODES.includes(mode)) return;
    if (mode === "driver" && this.mode !== "driver") this.look = startLook();
    this.mode = mode;
    const fov = mode === "driver" ? DRIVER_FOV : VIEW_FOV;
    if (this.camera.fov !== fov) { this.camera.fov = fov; this.camera.updateProjectionMatrix(); }
    this.controls.enabled = mode === "free";
    if (mode === "top") this.camera.up.set(0, 1, 0); else this.camera.up.set(0, 0, 1);   // top: +y up the screen
    if (mode === "free") {
      // start the orbit from a view over the field
      const [cx, cy] = this.floorInfo.pos;
      this.controls.target.set(cx, cy, 0);
      this.camera.position.set(cx - 3, cy - 8, 6);
      this.controls.update();
    } else if (mode === "follow") {
      this.followYaw = null;
    }
    this.placeCamera(true);
    this.requestRender();
  }

  rootPose() {
    const g = this.groups[this.rootMover];
    if (!g) return null;
    const q = g.quaternion;   // x, y, z, w
    return { pos: g.position, yaw: yawOf([q.w, q.x, q.y, q.z]) };
  }

  // Positions the camera for the current mode; returns true while a smoothed follow camera is still moving.
  placeCamera(snap) {
    const cam = this.camera;
    const [cx, cy] = this.floorInfo.pos, [hx, hy] = this.floorInfo.size;
    if (this.mode === "top") {
      const fov = THREE.MathUtils.degToRad(cam.fov);
      const need = Math.max(hy / Math.tan(fov / 2), hx / (Math.tan(fov / 2) * cam.aspect));
      cam.position.set(cx, cy, need * 1.05);
      cam.lookAt(cx, cy, 0);
    } else if (this.mode === "driver") {
      const { pos, dir } = driverEye(this.floorInfo, this.station, this.look);
      cam.position.set(...pos);
      cam.lookAt(pos[0] + dir[0], pos[1] + dir[1], pos[2] + dir[2]);
    } else if (this.mode === "follow") {
      const r = this.rootPose();
      if (!r) { cam.position.set(cx - 3, cy - 3, 3); cam.lookAt(cx, cy, 0); return false; }
      let moving = false;
      if (this.followYaw === null || snap) {
        this.followYaw = r.yaw;
        this.followTarget.copy(r.pos);
      } else {
        let d = r.yaw - this.followYaw;
        d = Math.atan2(Math.sin(d), Math.cos(d));   // shortest way round
        this.followYaw += d * FOLLOW_SMOOTH;
        this.followTarget.lerp(r.pos, FOLLOW_SMOOTH);
        moving = Math.abs(d) > 1e-3 || this.followTarget.distanceTo(r.pos) > 1e-3;
      }
      const t = this.followTarget, y = this.followYaw;
      const back = FOLLOW_BACK * this.near, up = FOLLOW_UP * this.near;
      cam.position.set(t.x - Math.cos(y) * back, t.y - Math.sin(y) * back, t.z + up);
      cam.lookAt(t.x, t.y, t.z + FOLLOW_LOOK_UP);
      return moving;
    }
    return false;
  }

  resize() {
    if (this.disposed) return;
    const w = Math.max(1, this.container.clientWidth), hgt = Math.max(1, this.container.clientHeight);
    this.renderer.setSize(w, hgt, false);
    this.renderer.domElement.style.width = "100%";
    this.renderer.domElement.style.height = "100%";
    this.camera.aspect = w / hgt;
    this.camera.updateProjectionMatrix();
    this.placeCamera(true);
    this.requestRender();
  }

  requestRender() {
    if (this.pending || this.disposed) return;
    this.pending = true;
    const wait = this.software ? Math.max(0, this.lastDraw + SOFTWARE_MS - performance.now()) : 0;
    const go = () => requestAnimationFrame(() => {
      this.pending = false;
      if (this.disposed) return;
      const moving = this.placeCamera(false);
      this.renderer.render(this.scene, this.camera);
      this.lastDraw = performance.now();
      if (moving) this.requestRender();
    });
    if (wait > 0) setTimeout(go, wait); else go();
  }

  dispose() {
    this.disposed = true;
    this.offTheme();
    this.observer.disconnect();
    this.renderer.domElement.removeEventListener("webglcontextlost", this.onLost);
    this.orbit.off();
    this.offLook();
    this.controls.dispose();
    this.clear();
    this.renderer.dispose();
    this.renderer.domElement.remove();
    const k = views.indexOf(this);
    if (k >= 0) views.splice(k, 1);
    hook();
  }
}
