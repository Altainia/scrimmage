"""Browser tests of view_base.js, the plumbing the app's 3D views share (renderer, scene and lights, the theme's
background, resizing, drawing on demand, picking and places on screen, framing, click-or-drag), and of the Robot
tab's view (view3d.js), the bench shape editor's (bench_edit.js, bench_handles.js) and the Part tab's (part3d.js) on it.

Most tests import the module in the Robot tab's page and make a view of their own in a box added to the page, so
they see the shared pieces apart from any one tab.
"""
import math

import pytest

from test_assembler_browser import Server, browser, make_page  # noqa: F401  (fixtures)
from test_theme_browser import _save_theme, WATCH_LIGHT, WATCH_DARK
from test_bench_browser import make_bench_page, _on_stage, _open_editor, _handles_on  # noqa: F401  (fixtures)
from test_part_browser import part_page, ARM  # noqa: F401  (fixtures)

pytestmark = pytest.mark.browser

# A view of its own in a 300 x 200 box at the page's top-left, over everything, with a 0.2 m cube at the origin and
# the camera 2 m out along -y looking at it; window.__vb is the view, window.__vbBox the box, __vbCube the cube.
OWN_VIEW = """async () => {
  const THREE = await import('three');
  const { createView } = await import('./view_base.js');
  const box = document.createElement('div');
  box.style.cssText = 'position:fixed;left:0;top:0;width:300px;height:200px;z-index:10000';
  document.body.append(box);
  window.__vbThemed = 0;
  const v = createView(box, { label: () => 'test view', noWebGL: 'no WebGL', lost: 'lost',
                              onTheme: () => { window.__vbThemed++; } });
  v.mount();
  const cube = new THREE.Mesh(new THREE.BoxGeometry(0.2, 0.2, 0.2), new THREE.MeshBasicMaterial());
  v.scene.add(cube);
  v.camera.position.set(0, -2, 0);
  v.controls.target.set(0, 0, 0);
  v.controls.update();
  window.__vb = v; window.__vbBox = box; window.__vbCube = cube;
  return true;
}"""


def _own_view(page):
    assert page.evaluate(OWN_VIEW)
    # a frame drawn, so the camera's matrices are those of the start
    page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")


def test_a_pick_right_after_a_camera_move_goes_by_the_moved_camera(make_page):
    """three.js brings the camera's matrices up to date only as it draws, and a busy machine draws late: a pick or a
    place on screen in the same moment as a camera move must still go by where the camera is now (the bench editor's
    fix in #126, now every view's)."""
    page, _ = make_page(None, "--new", "swerve")
    _own_view(page)
    r = page.evaluate("""() => {
      const v = __vb;
      const before = v.toScreen(__vbCube.position.clone());
      // the camera swung a quarter turn about the cube and moved to the side, with no frame drawn since
      v.camera.position.set(2, 0, 0);
      v.controls.target.set(0, 0.5, 0);
      v.controls.update();
      const after = v.toScreen(__vbCube.position.clone());
      const ray = v.ray(after.x, after.y);
      const hits = ray.intersectObject(__vbCube, false);
      return { before, after, hit: hits.length > 0 };
    }""")
    assert abs(r["before"]["x"] - 150) < 1 and abs(r["before"]["y"] - 100) < 1, r   # dead center at the start
    assert r["after"]["x"] < 140, r      # looking past it on its right: the cube shows left of center
    assert r["hit"], r


def test_to_screen_is_null_behind_the_camera_and_outside_with_inside(make_page):
    page, _ = make_page(None, "--new", "swerve")
    _own_view(page)
    r = page.evaluate("""async () => {
      const THREE = await import('three');
      const v = __vb;
      return { behind: v.toScreen(new THREE.Vector3(0, -5, 0)),
               wide: v.toScreen(new THREE.Vector3(5, 0, 0)),
               wideInside: v.toScreen(new THREE.Vector3(5, 0, 0), { inside: true }) };
    }""")
    assert r["behind"] is None
    assert r["wide"] is not None and r["wide"]["x"] > 300     # off the canvas's right edge, but in front
    assert r["wideInside"] is None


def test_a_resized_box_resizes_the_canvas_and_the_cameras_aspect(make_page):
    page, _ = make_page(None, "--new", "swerve")
    _own_view(page)
    assert page.evaluate("__vb.camera.aspect") == pytest.approx(1.5)
    page.evaluate("__vbBox.style.width = '500px'; __vbBox.style.height = '250px'")
    page.wait_for_function("__vb.camera.aspect === 2")
    r = page.evaluate("({ w: __vb.canvas.width, h: __vb.canvas.height, dpr: window.devicePixelRatio || 1,"
                      "   cw: __vb.canvas.clientWidth, ch: __vb.canvas.clientHeight })")
    assert (r["w"], r["h"]) == (round(500 * r["dpr"]), round(250 * r["dpr"]))
    assert (r["cw"], r["ch"]) == (500, 250)


def test_a_theme_switch_sets_the_background_and_tells_the_view(make_page):
    page, _ = make_page(None, "--new", "swerve")
    _own_view(page)
    bg = "'#' + __vb.scene.background.getHexString()"
    assert page.evaluate(bg) == WATCH_LIGHT
    _save_theme(page, "dark")
    page.wait_for_function(f"{bg} === {WATCH_DARK!r}")
    assert page.evaluate("__vbThemed") >= 1
    _save_theme(page, "light")
    page.wait_for_function(f"{bg} === {WATCH_LIGHT!r}")


def test_draws_on_demand_once_a_frame(make_page):
    """requestRender() called many times in a moment draws once, and afterRender follows each drawing."""
    page, _ = make_page(None, "--new", "swerve")
    _own_view(page)
    n = page.evaluate("""() => new Promise((done) => {
      let drawn = 0;
      __vb.afterRender = () => { drawn++; };
      for (let i = 0; i < 10; i++) __vb.requestRender();
      requestAnimationFrame(() => requestAnimationFrame(() => done(drawn)));
    })""")
    assert n == 1


def test_a_press_that_moves_less_than_the_slop_is_a_click_and_more_is_a_drag(make_page):
    page, _ = make_page(None, "--new", "swerve")
    _own_view(page)
    page.evaluate("window.__clicks = []; __vb.onClick((e) => __clicks.push([e.clientX, e.clientY]))")
    assert page.evaluate("(async () => (await import('./view_base.js')).CLICK_SLOP)()") == 5

    def press(dx, dy, button="left"):
        page.mouse.move(100, 100)
        page.mouse.down(button=button)
        page.mouse.move(100 + dx, 100 + dy)
        page.mouse.up(button=button)

    press(3, 4)                  # 5 px: still a click
    press(6, 0)                  # 6 px: a drag (a turn of the view)
    press(0, 0, "right")         # a right press is a pan's, never a click
    assert page.evaluate("__clicks") == [[103, 104]]


def test_frame_fits_a_sphere_from_the_given_direction(make_page):
    page, _ = make_page(None, "--new", "swerve")
    _own_view(page)
    r = page.evaluate("""async () => {
      const THREE = await import('three');
      const v = __vb;
      const dist = v.frame(new THREE.Vector3(1, 2, 3), 0.5, new THREE.Vector3(0, 0, 2), { margin: 1.1 });
      return { dist, target: v.controls.target.toArray(), eye: v.camera.position.toArray(), near: v.camera.near,
               far: v.camera.far, aspect: v.camera.aspect, fov: v.camera.fov };
    }""")
    fov = math.radians(r["fov"])
    fit = min(fov, 2 * math.atan(math.tan(fov / 2) * r["aspect"]))
    dist = 0.5 / math.sin(fit / 2) * 1.1
    assert r["dist"] == pytest.approx(dist)
    assert r["target"] == pytest.approx([1, 2, 3])
    assert r["eye"] == pytest.approx([1, 2, 3 + dist])
    assert r["near"] == pytest.approx(max(0.01, dist / 100)) and r["far"] == pytest.approx(dist * 100 + 50)


def test_a_lost_graphics_context_shows_the_views_words(make_page):
    page, _ = make_page(None, "--new", "swerve")
    _own_view(page)
    page.evaluate("__vb.renderer.getContext().getExtension('WEBGL_lose_context').loseContext()")
    page.wait_for_function("__vbBox.textContent === 'lost'")
    assert page.evaluate("__vbBox.querySelector('[role=alert]') !== null")


# -- the Robot tab's view, on the base -------------------------------------------------------------------------------
def test_the_robot_views_places_on_screen_follow_a_camera_move_before_a_frame(make_page):
    """Turning the camera to another side and asking at once where a part shows (no frame drawn in between) gives
    where it shows from the new side, not from the old one."""
    page, _ = make_page(None, "--new", "swerve")
    r = page.evaluate("""() => {
      const v = __scrimmage.viewBase;
      v.camera.position.copy(v.controls.target).add({ x: -1.5, y: 1.2, z: 0.9 });   // from behind on the left
      v.controls.update();
      return { part: __scrimmage.screenPos('drive'), origin: __scrimmage.screenOf([0, 0, 0]) };
    }""")
    page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
    assert page.evaluate("__scrimmage.screenOf([0, 0, 0])") == pytest.approx(r["origin"], abs=0.5)
    assert page.evaluate("__scrimmage.screenPos('drive')") == pytest.approx(r["part"], abs=0.5)


def test_a_drag_on_a_part_turns_the_view_and_selects_nothing(make_page):
    page, _ = make_page(None, "--new", "swerve")
    was = page.evaluate("__scrimmage.store.selected")
    other = page.evaluate("(was) => __scrimmage.scene.instances.find((n) => n !== was && __scrimmage.screenPos(n))", was)
    pos = page.evaluate("(n) => __scrimmage.screenPos(n)", other)
    page.mouse.move(pos["x"], pos["y"])
    page.mouse.down()
    page.mouse.move(pos["x"] + 20, pos["y"])
    page.mouse.up()
    assert page.evaluate("__scrimmage.store.selected") == was
    pos = page.evaluate("(n) => __scrimmage.screenPos(n)", other)
    page.mouse.move(pos["x"], pos["y"])
    page.mouse.down()
    page.mouse.move(pos["x"] + 3, pos["y"] + 3)
    page.mouse.up()
    page.wait_for_function("(n) => __scrimmage.store.selected === n", arg=other)


# -- the bench shape editor's view, on the base ----------------------------------------------------------------------
def test_the_bench_editors_picks_and_handles_follow_a_camera_move_before_a_frame(make_bench_page):
    """The shape editor's view is the base's, and so are its handles' picks and places on screen: turning the camera
    to another side and asking at once where a shape and each handle show (no frame drawn in between) gives where
    they show from the new side, and each handle's grab point picks that handle."""
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    _open_editor(page)
    _handles_on(page, True)
    page.evaluate("__scrimmageBench.select('plate.feeder')")
    page.wait_for_function("__scrimmageBench.editor.handles.some((h) => h.screen)")
    r = page.evaluate("""() => {
      const ed = __scrimmageBench.editor, v = ed.viewBase;
      const canvas = document.querySelector('#bench-editor-view canvas');
      ed.lookFrom([0.8, 0.5, 0.6]);   // from ahead on the left, above
      const handles = ed.handles.filter((h) => h.screen);
      return { same: !!v && v.canvas === canvas, wheel: ed.screenPos('wheel.top'), origin: ed.toScreen([0, 0, 0]),
               handles: handles.map((h) => h.screen),
               picked: handles.every((h) => { const p = ed.pickHandle(...h.screen);
                                              return p && p.kind === h.kind && p.axis === h.axis && p.face === h.face; }) };
    }""")
    assert r["same"] and r["picked"] and r["wheel"] and r["handles"], r
    page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
    assert page.evaluate("__scrimmageBench.editor.toScreen([0, 0, 0])") == pytest.approx(r["origin"], abs=0.5)
    assert page.evaluate("__scrimmageBench.editor.screenPos('wheel.top')") == pytest.approx(r["wheel"], abs=0.5)
    after = page.evaluate("__scrimmageBench.editor.handles.filter((h) => h.screen).map((h) => h.screen)")
    assert [c for p in after for c in p] == pytest.approx([c for p in r["handles"] for c in p], abs=0.5)


# -- the Part tab's view, on the base --------------------------------------------------------------------------------
def test_the_part_views_places_on_screen_follow_a_camera_move_before_a_frame(part_page):
    """A drag turns the Part tab's camera at once; asking right then where a point and a piece show (no frame drawn
    in between: the page's animation frames are held) gives where they show from the turned camera, not from the
    last frame's."""
    page, _ = part_page
    center = page.evaluate("async () => { const b = (await import('./part.js')).view3d.solidBox();"
                           "  return b.min.map((v, i) => (v + b.max[i]) / 2); }")   # the box's center
    pos = page.evaluate(f"__scrimmagePart.screenPos({ARM!r})")
    before = page.evaluate("(p) => __scrimmagePart.screenOf(p)", center)
    # hold the animation frames (three.js brings the camera's matrices up to date as it draws), to run them later
    page.evaluate("() => { window.__heldRaf = window.requestAnimationFrame; window.__held = [];"
                  "        window.requestAnimationFrame = (f) => window.__held.push(f); }")
    page.mouse.move(pos["x"], pos["y"])
    page.mouse.down()
    page.mouse.move(pos["x"] + 90, pos["y"] + 20)    # one move: one turn of the camera
    page.mouse.up()
    r = page.evaluate("""([center, arm]) => {
      const P = __scrimmagePart;
      return { after: P.screenOf(center), point: P.screenPoint(arm), at: P.screenPos(arm) };
    }""", [center, ARM])
    page.evaluate("() => { window.requestAnimationFrame = window.__heldRaf;"
                  "        for (const f of window.__held.splice(0)) requestAnimationFrame(f); }")
    page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
    assert before and r["after"] and r["at"], r
    assert abs(r["after"]["x"] - before["x"]) + abs(r["after"]["y"] - before["y"]) > 5, (before, r)   # it turned
    assert page.evaluate("(p) => __scrimmagePart.screenOf(p)", center) == pytest.approx(r["after"], abs=0.5)
    assert page.evaluate("(k) => __scrimmagePart.screenPoint(k)", ARM) == pytest.approx(r["point"], abs=0.5)
    assert page.evaluate("(k) => __scrimmagePart.screenPos(k)", ARM) == pytest.approx(r["at"], abs=0.5)
