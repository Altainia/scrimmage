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


# -- every view the same: the light, and the words when the graphics context is lost --------------------------------
# A view's sun ([x, y, z, intensity]) and, after its graphics context is lost, the alert's words in its box.
LOOK = """(v) => { const sun = v.scene.children.find((c) => c.isDirectionalLight);
  return [...sun.position.toArray(), sun.intensity]; }"""
LOSE = """async (v) => {
  v.renderer.getContext().getExtension('WEBGL_lose_context').loseContext();
  for (let i = 0; i < 100 && !v.host.querySelector('[role=alert]'); i++) await new Promise((r) => setTimeout(r, 50));
  const a = v.host.querySelector('[role=alert]');
  return a ? a.textContent : null; }"""
LOST_WORDS = "The 3D view lost its graphics context: reload the page."


def _look_and_loss(page, view: str):
    """(the sun, the words shown on a lost context) of the view the page expression `view` names."""
    return page.evaluate(f"({LOOK})({view})"), page.evaluate(f"({LOSE})({view})")


def test_the_robot_and_live_views_have_the_same_light_and_lost_words(make_page):
    page, _ = make_page(None, "--new", "swerve")
    assert page.evaluate(LIVE_VIEWS)
    for view in ("__scrimmage.viewBase", "__lv1.base"):
        sun, words = _look_and_loss(page, view)
        assert sun == pytest.approx([3, -2, 6, 1.6]) and words == LOST_WORDS, (view, sun, words)


def test_the_part_view_has_the_same_light_and_lost_words(part_page):
    page, _ = part_page
    sun, words = _look_and_loss(page, "__scrimmagePart.viewBase")
    assert sun == pytest.approx([3, -2, 6, 1.6]) and words == LOST_WORDS, (sun, words)


def test_the_bench_editor_has_the_same_light_and_lost_words_and_says_the_fields_work(make_bench_page):
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    _open_editor(page)
    sun, words = _look_and_loss(page, "__scrimmageBench.editor.viewBase")
    assert sun == pytest.approx([3, -2, 6, 1.6]) and words == LOST_WORDS + " The fields still work.", (sun, words)


# -- the options the live view (live3d.js) asks for ------------------------------------------------------------------
# A second view in a box of its own (300 x 200, below the first), made with the given options: window.__vb2.
SECOND_VIEW = """async (opts) => {
  const { createView } = await import('./view_base.js');
  const box = document.createElement('div');
  box.style.cssText = 'position:fixed;left:0;top:220px;width:300px;height:200px;z-index:10000';
  document.body.append(box);
  window.__vb2Themed = 0; window.__vb2Resized = []; window.__vb2Before = 0;
  const v = createView(box, { ...opts, onTheme: () => { window.__vb2Themed++; },
                              onResize: (view) => { window.__vb2Resized.push(view.camera.aspect); } });
  v.mount();
  window.__vb2 = v; window.__vb2Box = box;
  return true;
}"""


def test_antialias_and_pixel_ratio_are_options(make_page):
    """The live view draws without antialiasing and at half resolution where WebGL is software: both are options,
    and the defaults are as before (antialiased, at the screen's pixel ratio)."""
    page, _ = make_page(None, "--new", "swerve")
    _own_view(page)
    assert page.evaluate(SECOND_VIEW, {"antialias": False, "pixelRatio": 0.5})
    r = page.evaluate("""() => ({ aa: __vb.renderer.getContext().getContextAttributes().antialias,
                                  ratio: __vb.renderer.getPixelRatio(), dpr: window.devicePixelRatio || 1,
                                  aa2: __vb2.renderer.getContext().getContextAttributes().antialias,
                                  ratio2: __vb2.renderer.getPixelRatio(), w2: __vb2.canvas.width })""")
    assert r["aa"] is True and r["ratio"] == r["dpr"]
    assert r["aa2"] is False and r["ratio2"] == 0.5 and r["w2"] == 150


def test_on_resize_follows_the_new_aspect(make_page):
    """onResize(view) is called on each resize after the camera's aspect is the host's (the live view places its
    camera again there)."""
    page, _ = make_page(None, "--new", "swerve")
    assert page.evaluate(SECOND_VIEW, {})
    first = page.evaluate("__vb2Resized")      # mount's first fit, and the box's size seen first
    assert first and all(a == pytest.approx(1.5) for a in first), first
    page.evaluate("__vb2Box.style.width = '400px'")
    page.wait_for_function("__vb2Resized.at(-1) === 2")


def test_before_render_runs_before_each_drawing_and_asks_for_another(make_page):
    """beforeRender(view) runs just before each drawing; while it returns true another drawing follows (the live
    view's follow camera easing in), and once it returns false the view stops drawing."""
    page, _ = make_page(None, "--new", "swerve")
    assert page.evaluate(SECOND_VIEW, {})
    r = page.evaluate("""() => new Promise((done) => {
      const log = [];
      let left = 3;
      __vb2.beforeRender = () => { log.push('before'); return --left > 0; };
      __vb2.afterRender = () => { log.push('after'); };
      __vb2.requestRender();
      setTimeout(() => done(log), 500);
    })""")
    assert r == ["before", "after"] * 3


def test_min_interval_spaces_the_drawings(make_page):
    """With minInterval (the live view's software-GL throttle), drawings asked for all the time come at most one per
    minInterval ms; with none (the default) one each animation frame."""
    page, _ = make_page(None, "--new", "swerve")
    assert page.evaluate(SECOND_VIEW, {"minInterval": 100})
    times = page.evaluate("""() => new Promise((done) => {
      const at = [];
      __vb2.afterRender = () => { at.push(performance.now()); __vb2.requestRender(); };
      __vb2.requestRender();
      setTimeout(() => { __vb2.afterRender = null; done(at); }, 650);
    })""")
    gaps = [b - a for a, b in zip(times, times[1:])]
    assert 3 <= len(times) <= 8 and min(gaps) >= 95, times


def test_without_webgl_a_view_is_null_or_throws_when_asked_to(make_page):
    """No WebGL: the view is null and the host shows noWebGL's words; with throwNoWebGL (the live view, whose
    callers show the reason) the renderer's own error is thrown instead."""
    page, _ = make_page(None, "--new", "swerve")
    r = page.evaluate("""async () => {
      const { createView } = await import('./view_base.js');
      const get = HTMLCanvasElement.prototype.getContext, error = console.error;
      console.error = () => {};   // three.js logs that it made no context: expected here
      HTMLCanvasElement.prototype.getContext = function (kind, ...rest) {
        return /webgl/.test(kind) ? null : get.call(this, kind, ...rest); };
      try {
        const box = document.createElement('div');
        document.body.append(box);
        const v = createView(box, { noWebGL: 'no WebGL here' });
        let thrown = null;
        try { createView(document.createElement('div'), { throwNoWebGL: true }); } catch (e) { thrown = String(e.message || e); }
        return { v, text: box.textContent, thrown };
      } finally { HTMLCanvasElement.prototype.getContext = get; console.error = error; }
    }""")
    assert r["v"] is None and r["text"] == "no WebGL here"
    assert r["thrown"], r


def test_dispose_stops_the_view_and_leaves_the_others_working(make_page):
    """dispose() takes the view's canvas out and its listeners off: a theme change, a resize of its host and a
    drawing asked for do nothing to it; another view goes on following the theme and drawing."""
    page, _ = make_page(None, "--new", "swerve")
    _own_view(page)
    assert page.evaluate(SECOND_VIEW, {})
    page.evaluate("""() => {
      window.__vb2Drawn = 0; window.__vbDrawn = 0;
      __vb2.afterRender = () => { __vb2Drawn++; };
      __vb.afterRender = () => { __vbDrawn++; };
      __vb2.dispose();
      window.__vb2Aspect = __vb2.camera.aspect;
      __vb2.requestRender();
      __vb2Box.style.width = '600px';
    }""")
    assert page.evaluate("__vb2Box.querySelector('canvas')") is None
    themed = page.evaluate("__vb2Themed")
    bg = "'#' + __vb.scene.background.getHexString()"
    _save_theme(page, "dark")
    page.wait_for_function(f"{bg} === {WATCH_DARK!r} && __vbDrawn > 0")
    page.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
    r = page.evaluate(f"""() => ({{ themed: __vb2Themed, bg2: '#' + __vb2.scene.background.getHexString(),
                                   drawn: __vb2Drawn, aspect: __vb2.camera.aspect, was: __vb2Aspect }})""")
    _save_theme(page, "light")
    assert r["themed"] == themed and r["bg2"] == WATCH_LIGHT and r["drawn"] == 0, r
    assert r["aspect"] == r["was"], r


# -- the live view (Drive tab, Test tab's replay), on the base -------------------------------------------------------
LIVE_VIEWS = """async () => {
  const { LiveView } = await import('./live3d.js');
  const mk = (top) => {
    const host = document.createElement('div');
    host.style.cssText = `position:fixed;left:0;top:${top}px;width:400px;height:300px;z-index:10000`;
    document.body.append(host);
    return new LiveView(host);
  };
  window.__lv1 = mk(0); window.__lv2 = mk(320);
  return true;
}"""


def test_the_live_view_is_drawn_by_the_base_with_its_software_gl_settings(make_page):
    """The live view's canvas is the base's view's, drawn without antialiasing and at half resolution where WebGL is
    software, antialiased at the screen's ratio where it isn't; the hook's camera is the base's."""
    page, _ = make_page(None, "--new", "swerve")
    assert page.evaluate(LIVE_VIEWS)
    r = page.evaluate("""() => { const v = __lv2, b = v.base;
      return { same: !!b && b.canvas === v.renderer.domElement && b.camera === v.camera && b.scene === v.scene,
               hooked: __scrimmage.live3d.base === b, software: v.software,
               aa: v.renderer.getContext().getContextAttributes().antialias, ratio: v.renderer.getPixelRatio(),
               dpr: window.devicePixelRatio || 1, near: v.camera.near, fov: v.camera.fov }; }""")
    assert r["same"] and r["hooked"], r
    assert r["aa"] is (not r["software"]), r
    assert r["ratio"] == (0.5 if r["software"] else r["dpr"]), r
    assert r["near"] == pytest.approx(0.02) and r["fov"] == 50


def test_disposing_one_live_view_leaves_the_other_drawing(make_page):
    """Two live views at once (the Test tab's replay and Setup's start preview): disposing one takes its canvas out
    and the hook goes back to the other, which goes on drawing and following the theme."""
    page, _ = make_page(None, "--new", "swerve")
    assert page.evaluate(LIVE_VIEWS)
    page.evaluate("""() => { window.__lvDrawn = 0; __lv1.base.afterRender = () => { __lvDrawn++; };
                             __lv2.dispose(); }""")
    assert page.evaluate("__lv2.container.querySelector('canvas') === null && __scrimmage.live3d.base === __lv1.base")
    _save_theme(page, "dark")
    page.wait_for_function(f"__scrimmage.live3d.background === {WATCH_DARK!r} && __lvDrawn > 0")
    assert page.evaluate("'#' + __lv2.scene.background.getHexString()") == WATCH_LIGHT
    _save_theme(page, "light")
