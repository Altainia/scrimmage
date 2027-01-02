"""Browser tests of the live front-end foundation: scene3d/live3d/livestream/gamepad modules (headless Chromium).

The page is served by a real `scrimmage edit` on a copy of tests/fake_robot.toml; no drive session is started, the
modules are imported in the page and exercised directly.
"""
import pytest

from test_assembler_browser import Server, browser  # noqa: F401  (fixtures)
from test_live import config_copy
from browser_harness import close_context

pytestmark = pytest.mark.browser


@pytest.fixture
def live_page(browser, tmp_path):
    srv = Server(config_copy(tmp_path))
    ctx = browser.new_context(viewport={"width": 1000, "height": 700})
    page = ctx.new_page()
    page.set_default_timeout(20000)
    logs = []
    page.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
    page.on("console", lambda m: logs.append(f"console.{m.type}: {m.text} ({m.location.get('url') or '?'})") if m.type == "error" else None)
    page.goto(srv.url)
    page.wait_for_function("window.__scrimmage && __scrimmage.state && __scrimmage.store.view3d")
    yield page
    close_context(ctx)
    srv.stop()
    assert not logs, f"browser errors: {logs}"


def test_decode_frame_follows_the_wire_layout(live_page):
    r = live_page.evaluate("""async () => {
      const { decodeFrame } = await import('./livestream.js');
      const buf = new ArrayBuffer(4 + 1 + 8 + 2 + 2 * 28);
      const dv = new DataView(buf);
      dv.setUint32(0, 7, true); dv.setUint8(4, 1); dv.setFloat64(5, 1.25, true); dv.setUint16(13, 2, true);
      for (let i = 0; i < 14; i++) dv.setFloat32(15 + 4 * i, i + 0.5, true);
      const f = decodeFrame(buf);
      return { seq: f.seq, source: f.source, t: f.t, n: f.n, poses: Array.from(f.poses), isF32: f.poses instanceof Float32Array };
    }""")
    assert (r["seq"], r["source"], r["t"], r["n"]) == (7, 1, 1.25, 2)
    assert r["poses"] == [i + 0.5 for i in range(14)] and r["isF32"]


def test_slow_text_names_the_costliest_part(live_page):
    r = live_page.evaluate("""async () => {
      const { slowText } = await import('./speedline.js');
      return [slowText(null), slowText({what: 'contacts', part: 'intake'}),
              slowText({what: 'physics', part: null}), slowText({what: 'rest', part: null})];
    }""")
    assert r == ["", "slower than real time: intake's ball contacts",
                 "slower than real time: the rest of the physics",
                 "slower than real time: the robot program and the app"]


def test_keyboard_inputs(live_page):
    r = live_page.evaluate("""async () => {
      const { keyboardInputs, KEYBOARD } = await import('./gamepad.js');
      const a = keyboardInputs(new Set(['KeyW', 'KeyD', 'Digit3']));
      const b = keyboardInputs(new Set(['KeyS', 'KeyA', 'KeyI', 'KeyL', 'Digit8']));
      return { KEYBOARD, a, b, none: keyboardInputs(new Set()) };
    }""")
    assert r["KEYBOARD"] == "keyboard"
    # WPILib 2027's XboxController: right stick X / Y are axes 2 / 3; buttons A 0, B 1, X 2, Y 3, View 4, Xbox 5,
    # Menu 6, stick presses 7 and 8, bumpers 9 and 10, D-pad 11-14 (keys 1-8: A, B, X, Y, LB, RB, View, Menu)
    a = r["a"]
    assert len(a["axes"]) == 6 and len(a["buttons"]) == 15 and a["povs"] == [-1]
    assert a["axes"][1] == -1 and a["axes"][0] == 1
    assert [i for i, b in enumerate(a["buttons"]) if b] == [2]
    b = r["b"]
    assert b["axes"][1] == 1 and b["axes"][0] == -1 and b["axes"][3] == -1 and b["axes"][2] == 1
    assert b["axes"][4] == 0 and b["axes"][5] == 0
    assert [i for i, x in enumerate(b["buttons"]) if x] == [6]
    assert r["none"]["axes"] == [0] * 6 and not any(r["none"]["buttons"])


def test_gamepad_inputs_standard_and_other_mappings(live_page):
    r = live_page.evaluate("""async () => {
      const { gamepadInputs } = await import('./gamepad.js');
      const btn = (n, down = {}) => Array.from({ length: n }, (_, i) => ({ pressed: i in down, value: down[i] || 0 }));
      const std = { mapping: 'standard', axes: [0.1, -0.2, 0.3, 0.4],
                    buttons: btn(17, { 6: 0.5, 7: 0.75, 12: 1, 15: 1, 1: 1, 11: 1 }) };
      const down = { mapping: 'standard', axes: [0, 0, 0, 0], buttons: btn(17, { 13: 1, 14: 1 }) };
      const odd = { mapping: '', axes: [0.5, -0.5], buttons: [{ pressed: true, value: 1 }, { pressed: false, value: 0 }] };
      return { std: gamepadInputs(std), down: gamepadInputs(down), odd: gamepadInputs(odd) };
    }""")
    s = r["std"]
    assert s["axes"] == pytest.approx([0.1, -0.2, 0.3, 0.4, 0.5, 0.75])     # 2027: right stick 2, 3; triggers 4, 5
    assert s["povs"] == [45]
    # standard B (1) is WPILib B (1); right stick press (11) is 8; D-pad up (12) 11 and right (15) 14
    assert len(s["buttons"]) == 15
    assert [i for i, x in enumerate(s["buttons"]) if x] == [1, 8, 11, 14]
    assert r["down"]["povs"] == [225]
    assert r["odd"]["axes"] == [0.5, -0.5] and r["odd"]["buttons"] == [True, False] and r["odd"]["povs"] == [-1]


def test_input_router_keyboard_and_blur(live_page):
    r = live_page.evaluate("""async () => {
      const { InputRouter, KEYBOARD } = await import('./gamepad.js');
      const router = new InputRouter();
      router.assign(0, KEYBOARD);
      window.dispatchEvent(new KeyboardEvent('keydown', { code: 'KeyW' }));
      const down = router.poll();
      window.dispatchEvent(new Event('blur'));
      const after = router.poll();
      router.dispose();
      return { assigned: router.assignments(), w: down['0'].axes[1], blurred: after['0'].axes[1] };
    }""")
    assert r["w"] == -1 and r["blurred"] == 0


def test_live_view_builds_one_group_per_mover(live_page):
    r = live_page.evaluate("""async () => {
      const { LiveView } = await import('./live3d.js');
      const token = new URLSearchParams(location.hash.slice(1)).get('token');
      const view = await (await fetch('/api/live/view', { headers: { 'X-Scrimmage-Token': token } })).json();
      const host = document.createElement('div');
      host.style.cssText = 'width:400px;height:300px';
      document.body.append(host);
      const lv = new LiveView(host);
      lv.setModel(view);
      const groups = __scrimmage.live3d.groups;
      const n = view.movers.length;
      const poses = new Float32Array(n * 7);
      for (let i = 0; i < n; i++) poses.set([1 + i, 2, 3, 1, 0, 0, 0], i * 7);
      lv.applyFrame({ seq: 9, poses, n });
      lv.setCamera('follow');
      const root = __scrimmage.live3d.root, follow = __scrimmage.live3d.follow, rootMover = view.root_mover;
      const applied = __scrimmage.live3d.lastSeq;
      lv.applyFrame({ seq: 10, poses: new Float32Array(7), n: 1 });   // wrong mover count: ignored
      const out = { n, groups, root, follow, rootMover, applied, ignored: __scrimmage.live3d.lastSeq };
      for (const m of ['follow', 'top', 'driver', 'free']) { lv.setCamera(m); out[m] = __scrimmage.live3d.camera; }
      lv.resize();
      lv.dispose();
      return out;
    }""")
    assert r["n"] >= 1 and r["groups"] == r["n"]
    assert r["applied"] == 9 and r["ignored"] == 9
    assert (r["follow"], r["top"], r["driver"], r["free"]) == ("follow", "top", "driver", "free")


def test_live_view_starts_each_mover_at_the_views_poses(live_page):
    """Before the first frame the robot is drawn where it starts (the view's `poses`), not at the world's origin."""
    r = live_page.evaluate("""async () => {
      const { LiveView } = await import('./live3d.js');
      const token = new URLSearchParams(location.hash.slice(1)).get('token');
      const view = await (await fetch('/api/live/view', { headers: { 'X-Scrimmage-Token': token } })).json();
      const host = document.createElement('div');
      host.style.cssText = 'width:400px;height:300px';
      document.body.append(host);
      const lv = new LiveView(host);
      lv.setModel(view);
      const root = lv.rootPose(), o = view.root_mover * 7;
      const out = { at: [root.pos.x, root.pos.y], want: view.poses.slice(o, o + 2) };
      lv.dispose();
      return out;
    }""")
    assert r["want"] != [0, 0]
    assert r["at"] == pytest.approx(r["want"], abs=1e-4)


def test_robot_tab_still_renders(live_page):
    # a hand-written config has no parts: the Robot tab's 3D view is up (read-only notice), nothing else is needed
    assert live_page.evaluate("__scrimmage.store.view3d") is True
    assert live_page.evaluate("document.querySelector('#view canvas') !== null")


def test_follow_camera_tracks_the_root_mover(live_page):
    # every mover is given a distinct x (1 + index): the follow target's x says which mover the camera follows
    r = live_page.evaluate("""async () => {
      const { LiveView } = await import('./live3d.js');
      const token = new URLSearchParams(location.hash.slice(1)).get('token');
      const view = await (await fetch('/api/live/view', { headers: { 'X-Scrimmage-Token': token } })).json();
      const host = document.createElement('div');
      host.style.cssText = 'width:400px;height:300px';
      document.body.append(host);
      const lv = new LiveView(host);
      lv.setModel(view);
      const n = view.movers.length;
      const poses = new Float32Array(n * 7);
      for (let i = 0; i < n; i++) poses.set([10 + i, 2, 0.1, 1, 0, 0, 0], i * 7);
      lv.applyFrame({ seq: 1, poses, n });
      lv.setCamera('follow');
      const out = { root: view.root_mover, name: view.movers[view.root_mover], follow: __scrimmage.live3d.follow };
      lv.dispose();
      return out;
    }""")
    assert r["name"] == {"kind": "body", "name": "chassis"}
    assert r["follow"][0] == pytest.approx(10 + r["root"])


def test_parked_movers_hidden(live_page):
    r = live_page.evaluate("""async () => {
      const { LiveView } = await import('./live3d.js');
      const host = document.createElement('div');
      host.style.cssText = 'width:400px;height:300px';
      document.body.append(host);
      const lv = new LiveView(host);
      lv.setModel({ movers: [{ kind: 'body', name: 'ball.0' }], geoms: [], world_geoms: [
        { name: 'b', type: 'sphere', size: [0.075, 0, 0], pos: [1, 1, 0.075], quat: [1, 0, 0, 0], rgba: [1, 1, 0, 1],
          mover: 0, lpos: [0, 0, 0], lquat: [1, 0, 0, 0] }], root_mover: -1 });
      const g = lv.groups[0], out = {};
      lv.applyFrame({ seq: 1, poses: new Float32Array([1, 1, -20, 1, 0, 0, 0]), n: 1 });
      out.parked = g.visible;
      lv.applyFrame({ seq: 2, poses: new Float32Array([1, 1, 0.075, 1, 0, 0, 0]), n: 1 });
      out.shown = g.visible;
      lv.dispose();
      return out;
    }""")
    assert r == {"parked": False, "shown": True}


def test_score_overlay_ticks(live_page):
    r = live_page.evaluate("""async () => {
      const { LiveView } = await import('./live3d.js');
      const host = document.createElement('div');
      host.style.cssText = 'width:400px;height:300px';
      document.body.append(host);
      const lv = new LiveView(host);
      const el = host.querySelector('.view-score'), out = { start: el.hidden };
      lv.setScore({ goals: { hub_blue: 1 }, fired: 2, held: 3 });
      out.first = el.textContent; out.shown = !el.hidden;
      lv.setScore({ goals: { hub_blue: 2 }, fired: 2, held: 3 });
      out.second = el.textContent;
      lv.setScore(null);
      out.hidden = el.hidden;
      lv.dispose();
      return out;
    }""")
    assert r["start"] is True and r["shown"] is True and r["hidden"] is True
    assert r["first"] == "hub_blue 1\nfired 2 · held 3" and r["second"] == "hub_blue 2\nfired 2 · held 3"


def test_score_overlay_counts_balls_made_and_sunk(live_page):
    """A range with sources or sinks adds one line of totals; a range with a source and no goals still shows it."""
    r = live_page.evaluate("""async () => {
      const { LiveView } = await import('./live3d.js');
      const host = document.createElement('div');
      host.style.cssText = 'width:400px;height:300px';
      document.body.append(host);
      const lv = new LiveView(host);
      const el = host.querySelector('.view-score'), out = {};
      lv.setScore({ goals: { hub_blue: 1 }, fired: 2, held: 3, made: { a: 6, b: 2 }, sunk: { k: 1 } });
      out.goals = el.textContent;
      lv.setScore({ fired: 0, held: 0, made: { a: 6 }, sunk: {} });
      out.no_goals = el.textContent; out.shown = !el.hidden;
      lv.setScore({ goals: {}, fired: 0, held: 0, made: { a: 6 }, sunk: {} });
      out.empty_goals = el.textContent;
      lv.setScore({ fired: 0, held: 0 });
      out.nothing = el.hidden;
      lv.dispose();
      return out;
    }""")
    assert r["goals"] == "hub_blue 1\nfired 2 · held 3\nmade 8 · sunk 1"
    assert r["no_goals"] == "made 6 · sunk 0" and r["shown"] is True
    assert r["empty_goals"] == "fired 0 · held 0\nmade 6 · sunk 0"
    assert r["nothing"] is True   # no goals and no zones: hidden, as before


def test_range_balls_are_coarse_spheres(live_page):
    """Hundreds of range balls get few segments; a robot's sphere keeps the full count."""
    r = live_page.evaluate("""async () => {
      const { LiveView } = await import('./live3d.js');
      const host = document.createElement('div');
      host.style.cssText = 'width:400px;height:300px';
      document.body.append(host);
      const lv = new LiveView(host);
      const sphere = (name, mover) => ({ name, type: 'sphere', size: [0.075, 0, 0], pos: [1, 1, 0.075],
        quat: [1, 0, 0, 0], rgba: [1, 1, 0, 1], mover, lpos: [0, 0, 0], lquat: [1, 0, 0, 0] });
      lv.setModel({ movers: [{ kind: 'body', name: 'ball.0' }, { kind: 'body', name: 'arm.wrist' }], geoms: [],
                    world_geoms: [sphere('b', 0), sphere('w', 1)], root_mover: 1 });
      const segs = (g) => g.children[0].geometry.parameters.widthSegments;
      const out = { ball: segs(lv.groups[0]), robot: segs(lv.groups[1]) };
      lv.dispose();
      return out;
    }""")
    assert r == {"ball": 12, "robot": 24}


def test_ball_result_compares_a_misses_apex_with_the_rim(live_page):
    """The run panel's ball table reads like report.md's: a ball fired that missed shows its apex against the rim."""
    r = live_page.evaluate("""async () => {
      const { ballResult } = await import('./report.js');
      const b = { outcome: 'on_field', fired_t: 1.5, last_pos: [6.1, 4.2, 0.08], at_rest: true,
        first_hit: 'hub_blue.funnel_0', apex_z: 1.7, rim_height: 1.829, nearest_goal: 'hub_blue' };
      return [ballResult(b), ballResult({ ...b, fired_t: null, apex_z: null, nearest_goal: null, first_hit: null }),
              ballResult({ ...b, outcome: 'scored', goal: 'hub_blue', scored_t: 2 }),
              ballResult({ ...b, outcome: 'sunk', fired_t: null, apex_z: null, nearest_goal: null, first_hit: null }),
              ballResult({ ...b, outcome: 'stuck', launcher_status: 'launched', fired_t: null, first_hit: null })];
    }""")
    # in the chosen units: feet (the default, Imperial) here
    assert r[0] == "rest at (20.01, 13.78) ft; first hit hub_blue.funnel_0; apex 5.58 ft vs rim 6.00 ft (hub_blue)"
    assert r[1] == "rest at (20.01, 13.78) ft"
    assert "apex" not in r[2]
    assert r[3] == "sunk at (20.01, 13.78, 0.26) ft"     # a sink took it there
    assert r[4] == "launched, but never got out of the robot"


def test_the_live_view_labels_each_apriltag(live_page):
    # No expect(): the labels are sprites in a WebGL scene, not DOM, and setModel is synchronous, so the hook's
    # count is final when evaluate returns.
    try:
        live_page.evaluate("""async () => {
          const { LiveView } = await import('./live3d.js');
          const host = document.createElement('div');
          host.id = 'tag-host';
          host.style.cssText = 'width:400px;height:300px';
          document.body.append(host);
          const lv = new LiveView(host);
          window.__tagView = lv;
          lv.setModel({ movers: [], geoms: [], apriltags: [
            { id: 7, face: [0.001, 5.5, 1.45], quat: [1, 0, 0, 0], size: 0.1651 },
            { id: 8, face: [0.001, 4.9, 1.45], quat: [1, 0, 0, 0], size: 0.1651 }] });
        }""")
        assert live_page.evaluate("__scrimmage.live3d.tagLabels") == 2
        live_page.evaluate("__tagView.setModel({ movers: [], geoms: [] })")
        assert live_page.evaluate("__scrimmage.live3d.tagLabels") == 0
    finally:
        live_page.evaluate("() => { if (window.__tagView) __tagView.dispose(); document.getElementById('tag-host')?.remove(); }")


def test_a_soft_note_is_drawn_as_one(live_page, tmp_path):
    """R11, F8: the live view of the 2024 world just after its NOTE turned soft hides the parked movers: every parked
    ball slot, the NOTE's rigid stand-in (drawn parked while its ring is in use) and the free ring's 16 segments,
    counted here from the ledger and the pool, not from the poses."""
    import numpy as np
    from playwright.sync_api import expect

    from scrimmage.assembler.view import model_view
    from scrimmage.movers import mover_poses, movers
    from scrimmage.protocol import HalState
    from scrimmage.testrange import soft
    from test_range_soft import drive, wing_world

    w = wing_world(tmp_path)
    rt, hal = w.test_range, HalState()
    drive(hal, 2.0)
    while not rt.soft.in_use():
        w.step(hal)
    w.step(hal)
    view = model_view(w, include_world=True)
    poses = mover_poses(w, movers(w))
    in_use = rt.soft.in_use()
    parked_slots = int(np.count_nonzero(~rt.balls.field))
    free_rings = len(rt.layout.soft) - len(in_use)
    expected = parked_slots + len(in_use) + free_rings * soft.RING_SEGMENTS
    assert expected == (len(rt.balls.field) - 1) + 1 + 16
    live_page.evaluate("""([view, poses]) => import('./live3d.js').then(({ LiveView }) => {
      const host = document.createElement('div');
      host.id = 'soft-host';
      host.style.cssText = 'width:400px;height:300px';
      document.body.append(host);
      const lv = new LiveView(host);
      window.__softView = lv;
      lv.setModel(view);
      lv.applyFrame({ seq: 1, poses: new Float32Array(poses), n: view.movers.length });
      const out = document.createElement('div');
      out.id = 'soft-hidden';
      out.textContent = String(__scrimmage.live3d.hiddenMovers());
      document.body.append(out);
    })""", [view, poses.ravel().tolist()])
    try:
        expect(live_page.locator("#soft-hidden")).to_have_text(str(expected))
    finally:
        live_page.evaluate("() => { if (window.__softView) __softView.dispose(); document.getElementById('soft-host')?.remove(); }")


def test_live_view_merges_the_apriltags_boxes_by_color(live_page):
    """A tag's black square, white border and white pattern cells (static `apriltag.*` boxes) are one mesh a color,
    placed where each box is; other static geoms stay one mesh each."""
    r = live_page.evaluate("""async () => {
      const { LiveView } = await import('./live3d.js');
      const host = document.createElement('div');
      host.style.cssText = 'width:400px;height:300px';
      document.body.append(host);
      const lv = new LiveView(host);
      const box = (name, pos, size, rgba) => ({ name, type: 'box', size, pos, quat: [1, 0, 0, 0], rgba, mover: -1,
                                                lpos: [0, 0, 0], lquat: [1, 0, 0, 0] });
      const black = [0.02, 0.02, 0.02, 1], white = [0.95, 0.95, 0.95, 1];
      lv.setModel({ movers: [], geoms: [], world_geoms: [
        box('apriltag.1', [8, 4, 1], [0.001, 0.08, 0.08], black),
        box('apriltag.1.border', [7.999, 4, 1], [0.001, 0.1, 0.1], white),
        box('apriltag.1.cell.0', [8.001, 4.05, 1.02], [0.001, 0.02, 0.01], white),
        box('wall', [0, 0, 0.5], [0.1, 1, 0.5], [0.5, 0.5, 0.5, 1])] });
      const meshes = lv.stat.children.filter((o) => o.isMesh);
      const out = meshes.map((o) => { o.geometry.computeBoundingBox(); const b = o.geometry.boundingBox;
        return { n: o.geometry.attributes.position.count, min: b.min.toArray(), max: b.max.toArray() }; });
      lv.dispose();
      return out;
    }""")
    by_count = sorted(r, key=lambda m: m["n"])
    assert [m["n"] for m in by_count] == [24, 24, 48]     # the wall, the black square, the border and cell (2 boxes)
    merged = by_count[2]
    assert merged["min"] == pytest.approx([7.998, 3.9, 0.9], abs=1e-6)
    assert merged["max"] == pytest.approx([8.002, 4.1, 1.1], abs=1e-6)
