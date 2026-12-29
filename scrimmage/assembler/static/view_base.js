// The plumbing the app's 3D views share: the Robot tab's (view3d.js), the bench shape editor's (bench_edit.js, its
// handles in bench_handles.js), the Part tab's (part3d.js) and the live view's (live3d.js: the Drive tab's, the Test
// tab's replay, Setup's start preview, the Scenario tab's Watch view; several at once, each disposed when done). Each
// view keeps what is its own (what it draws, what a hover lights, what a click selects, its tools, the live view's
// camera modes); this is what was written four times before.
//
// createView(host, opts) makes a three.js renderer, a scene with the page's theme as its background and the usual two
// lights (a sky-and-ground light and a sun), a camera whose up is +z (MuJoCo's: scenes keep its frame, scene3d.js) and
// OrbitControls on the canvas. When the browser gives no WebGL it puts opts.noWebGL in the host (when given) and
// returns null (with throwNoWebGL, throws the renderer's error instead). opts:
//   label()           the canvas's aria-label, in the words of the moment (i18n.js liveAttr)
//   noWebGL           the words shown when there is no WebGL (null: the host is left as it is)
//   lost              the words shown (or a function giving them), as an alert in place of the view, when the
//                     graphics context is lost (LOST's, the same in every view; the bench editor's adds that its
//                     fields still work). The loss is also kept from ending the page's WebGL for good
//   background        the app.css token the scene's background follows ("--watch-bg")
//   fov, near, far    the camera's (40 degrees, 0.01 m, 200 m); position: its start [x, y, z]
//   sun, sunIntensity the sun's position (from the target at the origin) and strength ([3, -2, 6], 1.6)
//   onTheme()         called on a theme change, after the background follows and before the view is drawn again
//   antialias, pixelRatio  the renderer's (true; the screen's devicePixelRatio): the live view turns antialiasing
//                     off and draws at half resolution where WebGL is software (SwiftShader, llvmpipe)
//   minInterval       ms that at least pass between two drawings (0: one each animation frame), the live view's
//                     throttle where WebGL is software, so drawing doesn't starve the page
//   onResize(view)    called on each resize, after the camera's aspect is the host's and before the view is drawn
//   beforeRender(view) called just before each drawing; when it returns true another drawing is asked for after
//                     this one (the live view's follow camera easing in); may be set later on the view
//   afterRender(view) called after each drawing (an overlay scene drawn over the view); may be set later on the view
//   throwNoWebGL      throw the renderer's error when there is no WebGL rather than return null (the live view's
//                     callers show its reason)
//
// The view it returns: {host, renderer, canvas, scene, camera, controls, and}
//   mount(...els)     puts the canvas and then els in the host, and starts following the host's size and the
//                     graphics context; call once, after the view's own elements are made
//   requestRender()   draws on the next animation frame, once however often it is asked for in the meantime
//   resize()          fits the canvas and the camera's aspect to the host (the host's size changes call it)
//   current()         brings the camera's and the scene's matrices up to date: three.js does that only as it draws,
//                     and a busy machine draws late, so a pick or a place on screen in the same moment as a camera or
//                     part move would go by the last frame's (the bench editor's fix in #126). ray() and toScreen()
//                     call it.
//   ray(x, y)         a THREE.Raycaster from the camera through client point (x, y), or null while the canvas has
//                     no size
//   toScreen(v, {inside})  the client {x, y} where world point v (a THREE.Vector3) is drawn, or null when it is
//                     behind the camera or past its far plane; with inside, also null off the canvas's sides
//   frame(center, r, dir, {margin, nearMin, nearShare, farPad})  looks at a sphere (center, radius r) from direction
//                     dir (a THREE.Vector3 from the center toward the eye, of any length), as near as fits it in the
//                     view with margin (1.1) to spare; near = max(nearMin (0.01), distance * nearShare (1/100)),
//                     far = distance * 100 + farPad (50). Returns the distance.
//   onClick(fn)       fn(pointerup event) for a left press that moved at most CLICK_SLOP px before its release (more
//                     is a drag: a turn of the view)
//   dispose()         takes its listeners off and frees the renderer

import * as THREE from "three";
import { OrbitControls } from "./vendor/OrbitControls.js";
import { h } from "./app.js";
import { theme } from "./theme.js";
import { liveAttr, t } from "./i18n.js";

export const CLICK_SLOP = 5;   // px a press may move and still count as a click
// the words every view shows when its graphics context is lost (in the language of that moment)
export const LOST = () => t("The 3D view lost its graphics context: reload the page.");

export function createView(host, {
  label = null, noWebGL = null, lost = undefined, background = "--watch-bg",
  fov = 40, near = 0.01, far = 200, position = null, sun = [3, -2, 6], sunIntensity = 1.6,
  onTheme = null, antialias = true, pixelRatio = null, minInterval = 0, onResize = null, beforeRender = null,
  afterRender = null, throwNoWebGL = false,
} = {}) {
  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({ antialias });
  } catch (e) {
    if (throwNoWebGL) throw e;
    if (noWebGL != null) host.replaceChildren(h("p", { class: "view-placeholder" }, noWebGL));
    return null;
  }
  renderer.setPixelRatio(pixelRatio ?? (window.devicePixelRatio || 1));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  const canvas = renderer.domElement;
  canvas.className = "view-canvas";
  if (label) liveAttr(canvas, "aria-label", label);
  canvas.setAttribute("role", "img");

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(theme.color(background));   // the page's theme (app.css)
  const hemi = new THREE.HemisphereLight(0xffffff, 0x8a8f96, 2.0);
  hemi.position.set(0, 0, 1);                  // sky is +z
  const light = new THREE.DirectionalLight(0xffffff, sunIntensity);
  light.position.set(...sun);
  scene.add(hemi, light, light.target);

  const camera = new THREE.PerspectiveCamera(fov, 1, near, far);
  camera.up.set(0, 0, 1);                      // before OrbitControls, which reads camera.up once
  if (position) camera.position.set(...position);
  const controls = new OrbitControls(camera, canvas);

  let pending = false, disposed = false, observer = null, lastDraw = 0;
  const offs = [];
  const raycaster = new THREE.Raycaster();
  const ndc = new THREE.Vector2();

  const view = {
    host, renderer, canvas, scene, camera, controls, beforeRender, afterRender,

    mount(...els) {
      host.replaceChildren(canvas, ...els);
      observer = new ResizeObserver(() => view.resize());
      observer.observe(host);
      view.resize();
      const onLost = (e) => {
        e.preventDefault();
        host.replaceChildren(h("p", { class: "view-placeholder", role: "alert" }, typeof lost === "function" ? lost() : lost ?? LOST()));
      };
      canvas.addEventListener("webglcontextlost", onLost);
      offs.push(() => canvas.removeEventListener("webglcontextlost", onLost));
    },

    requestRender() {
      if (pending || disposed) return;
      pending = true;
      const wait = minInterval > 0 ? Math.max(0, lastDraw + minInterval - performance.now()) : 0;
      const draw = () => requestAnimationFrame(() => {
        pending = false;
        if (disposed) return;
        const again = view.beforeRender ? view.beforeRender(view) : false;
        renderer.render(scene, camera);
        lastDraw = performance.now();
        if (view.afterRender) view.afterRender(view);
        if (again) view.requestRender();
      });
      if (wait > 0) setTimeout(draw, wait); else draw();
    },

    resize() {
      if (disposed) return;
      const w = Math.max(1, host.clientWidth), hgt = Math.max(1, host.clientHeight);
      renderer.setSize(w, hgt, false);
      canvas.style.width = "100%";
      canvas.style.height = "100%";
      camera.aspect = w / hgt;
      camera.updateProjectionMatrix();
      if (onResize) onResize(view);
      view.requestRender();
    },

    current() {
      camera.updateMatrixWorld();
      scene.updateMatrixWorld();
    },

    ray(x, y) {
      const r = canvas.getBoundingClientRect();
      if (!r.width || !r.height) return null;
      view.current();
      ndc.set(((x - r.left) / r.width) * 2 - 1, -((y - r.top) / r.height) * 2 + 1);
      raycaster.setFromCamera(ndc, camera);
      return raycaster;
    },

    toScreen(v, { inside = false } = {}) {
      view.current();
      const p = v.clone().project(camera);
      if (p.z < -1 || p.z > 1) return null;
      if (inside && (Math.abs(p.x) > 1 || Math.abs(p.y) > 1)) return null;
      const r = canvas.getBoundingClientRect();
      return { x: r.left + ((p.x + 1) / 2) * r.width, y: r.top + ((1 - p.y) / 2) * r.height };
    },

    frame(center, r, dir, { margin = 1.1, nearMin = 0.01, nearShare = 1 / 100, farPad = 50 } = {}) {
      const f = THREE.MathUtils.degToRad(camera.fov);
      const fit = Math.min(f, 2 * Math.atan(Math.tan(f / 2) * camera.aspect));   // the narrower of the two
      const dist = (r / Math.sin(fit / 2)) * margin;
      controls.target.copy(center);
      camera.position.copy(center).addScaledVector(dir.clone().normalize(), dist);
      camera.near = Math.max(nearMin, dist * nearShare);
      camera.far = dist * 100 + farPad;
      camera.updateProjectionMatrix();
      controls.update();
      view.requestRender();
      return dist;
    },

    onClick(fn) {
      let down = null;   // the press, to tell a click from a drag
      const press = (e) => { down = { x: e.clientX, y: e.clientY, button: e.button }; };
      const release = (e) => {
        const d = down;
        down = null;
        if (!d || d.button !== 0 || Math.hypot(e.clientX - d.x, e.clientY - d.y) > CLICK_SLOP) return;
        fn(e);
      };
      canvas.addEventListener("pointerdown", press);
      canvas.addEventListener("pointerup", release);
      offs.push(() => { canvas.removeEventListener("pointerdown", press); canvas.removeEventListener("pointerup", release); });
    },

    dispose() {
      disposed = true;
      if (observer) observer.disconnect();
      for (const off of offs.splice(0)) off();
      controls.dispose();
      renderer.dispose();
      canvas.remove();
    },
  };

  controls.addEventListener("change", () => view.requestRender());
  offs.push(theme.onChange(() => {
    scene.background.set(theme.color(background));
    if (onTheme) onTheme();
    view.requestRender();
  }));
  return view;
}
