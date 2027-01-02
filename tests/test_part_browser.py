"""Browser tests of the Part tab (`scrimmage edit climber.step`), headless Chromium through Playwright.

The fixtures (Chromium lookup, the Server helper) live in tests/test_assembler_browser.py. Opening the copied
tests/data/cad/climber.step makes parts/climber.import.toml next to it; its five bodies are base_plate (with six
bolts folded in as hardware), arm_A, arm_B, hook_assy and hook_assy_2.
"""
import re
import shutil
import time
import tomllib
from pathlib import Path

import numpy as np

import pytest
from playwright.sync_api import expect

from browser_harness import page_units, close_context
from scrimmage.cad.settings import read_text_held
from test_assembler_browser import Server, browser  # noqa: F401  (fixtures)

pytestmark = pytest.mark.browser

DATA = Path(__file__).resolve().parent / "data" / "cad"
ARM = "Climber/arm_A"
BOLT = "Climber/bolt"
READY = ("window.__scrimmagePart && __scrimmagePart.store.state && __scrimmagePart.scene"
         " && __scrimmagePart.scene.drawn.length > 0")


def _open(browser, tmp_path, monkeypatch, name):
    """(page, the import file, close) on `scrimmage edit tmp_path/<name>`, with its own recent list and cache."""
    monkeypatch.setenv("SCRIMMAGE_RECENT", str(tmp_path / "recent.json"))
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("SCRIMMAGE_FOLDERS", str(tmp_path / "folders.json"))
    shutil.copy(DATA / name, tmp_path / name)
    srv = Server(tmp_path / name, cwd=tmp_path)
    ctx = browser.new_context(viewport={"width": 1500, "height": 950})
    logs = []
    page = ctx.new_page()
    page.set_default_timeout(30000)
    page.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
    page.on("console", lambda m: logs.append(f"console.{m.type}: {m.text}")
            if m.type == "error" and "status of 4" not in m.text else None)

    def close():
        close_context(ctx)
        srv.stop()
        assert not logs, f"browser errors: {logs}"
    try:
        page.goto(srv.url)
        page.wait_for_function(READY)
    except Exception:
        close_context(ctx)
        srv.stop()
        raise
    return page, tmp_path / "parts" / (Path(name).stem + ".import.toml"), close


@pytest.fixture
def part_page(browser, tmp_path, monkeypatch):
    """(page, the import file) on `scrimmage edit tmp_path/climber.step`."""
    page, imp, close = _open(browser, tmp_path, monkeypatch, "climber.step")
    yield page, imp
    close()


@pytest.fixture
def yup_page(browser, tmp_path, monkeypatch):
    """(page, the import file) on climber_yup.step: the same climber drawn with +y up, as Inventor saves it."""
    page, imp, close = _open(browser, tmp_path, monkeypatch, "climber_yup.step")
    yield page, imp
    close()


def _piece(page, key):
    return page.evaluate(f"__scrimmagePart.store.state.pieces.find(p => p.key === {key!r})")


def _click_piece_in_3d(page, key, shift=False):
    pos = page.evaluate(f"__scrimmagePart.screenPos({key!r})")
    assert pos, f"{key} is not on screen"
    if shift:
        page.keyboard.down("Shift")
    page.mouse.click(pos["x"], pos["y"])
    if shift:
        page.keyboard.up("Shift")


def _changed(page, v0):
    page.wait_for_function(f"__scrimmagePart.store.state.version > {v0}")


def test_climber_shows_five_bodies(part_page):
    page, imp = part_page
    rows = page.locator("#part-tree [data-body]")
    assert rows.count() == 5
    assert [rows.nth(i).get_attribute("data-body") for i in range(5)] == \
        ["base_plate", "arm_A", "arm_B", "hook_assy", "hook_assy_2"]
    # the bolts are folded under base_plate as hardware
    assert page.locator(f'#part-tree [data-piece="{BOLT}"]').count() == 0 or \
        not page.locator(f'#part-tree [data-piece="{BOLT}"]').is_visible()
    assert "+6 hardware" in page.inner_text("#part-tree")
    assert page.inner_text("#part-build") in ("Parts up to date", "Updating parts…")
    assert imp.is_file()


def test_click_in_3d_selects_the_tree_row(part_page):
    page, _ = part_page
    _click_piece_in_3d(page, ARM)
    row = page.locator(f'#part-tree [data-piece="{ARM}"]')
    page.wait_for_function(f"document.querySelector('#part-tree [data-piece=\"{ARM}\"]').getAttribute('aria-selected') === 'true'")
    assert row.get_attribute("aria-selected") == "true"
    assert page.evaluate("[...__scrimmagePart.store.sel.keys]") == [ARM]
    # Shift-click adds the other arm to the selection
    _click_piece_in_3d(page, "Climber/arm_B", shift=True)
    page.wait_for_function("__scrimmagePart.store.sel.keys.size === 2")


def _sel(page):
    return page.evaluate("[__scrimmagePart.store.sel.kind, [...__scrimmagePart.store.sel.keys]]")


def test_a_second_click_on_a_piece_selects_its_body_and_a_third_the_piece_again(part_page):
    page, _ = part_page
    _click_piece_in_3d(page, ARM)
    page.wait_for_function("__scrimmagePart.store.sel.kind === 'piece'")
    assert _sel(page) == ["piece", [ARM]]
    _click_piece_in_3d(page, ARM)
    page.wait_for_function("__scrimmagePart.store.sel.kind === 'body'")
    assert _sel(page) == ["body", ["arm_A"]]
    expect(page.locator('#part-tree [data-body="arm_A"]').locator("..")).to_have_attribute("aria-selected", "true")
    _click_piece_in_3d(page, ARM)
    page.wait_for_function("__scrimmagePart.store.sel.kind === 'piece'")
    assert _sel(page) == ["piece", [ARM]]


def _hovered(page):
    return page.evaluate("__scrimmagePart.scene.hovered")


def test_hovering_lights_what_a_click_would_select_and_its_row(part_page):
    page, _ = part_page
    plain = page.evaluate(f"__scrimmagePart.scene.colorOf({ARM!r})")
    pos = page.evaluate(f"__scrimmagePart.screenPos({ARM!r})")
    page.mouse.move(pos["x"], pos["y"])
    page.wait_for_function("__scrimmagePart.scene.hovered !== null")
    assert _hovered(page) == {"kind": "piece", "key": ARM}
    assert page.evaluate(f"__scrimmagePart.scene.colorOf({ARM!r})") != plain
    expect(page.locator(f'#part-tree [data-piece="{ARM}"]')).to_have_class(re.compile(r"\bhovered\b"))
    # once the piece is selected, hovering it lights its body: the next click's choice
    page.mouse.click(pos["x"], pos["y"])
    page.wait_for_function("__scrimmagePart.store.sel.kind === 'piece'")
    page.mouse.move(pos["x"] + 1, pos["y"])
    page.wait_for_function("__scrimmagePart.scene.hovered && __scrimmagePart.scene.hovered.kind === 'body'")
    assert _hovered(page) == {"kind": "body", "key": "arm_A"}
    # off the part: nothing is lit
    box = page.locator("#part-view canvas").bounding_box()
    page.mouse.move(box["x"] + 5, box["y"] + 5)
    page.wait_for_function("__scrimmagePart.scene.hovered === null")
    # a body's row in the list lights its pieces
    page.hover('#part-tree [data-body="base_plate"]')
    page.wait_for_function("__scrimmagePart.scene.hovered !== null")
    assert _hovered(page) == {"kind": "body", "key": "base_plate"}
    page.mouse.move(box["x"] + 5, box["y"] + 5)
    page.wait_for_function("__scrimmagePart.scene.hovered === null")


def test_the_part_view_shows_an_axis_triad_like_the_bench_editors(part_page):
    """The robot's x (forward), y (left) and z (up), as the Part tab's numbers are, in the view's corner."""
    page, _ = part_page
    page.wait_for_function("window.__scrimmagePart.triad && __scrimmagePart.triad.drawn")
    assert page.evaluate("__scrimmagePart.triad.labels") == ["x", "y", "z"]
    assert page.locator("#part-view .bench-triad-label").count() == 3


def test_the_part_view_turns_and_pans_about_the_point_under_the_pointer(part_page):
    page, _ = part_page
    pos = page.evaluate(f"__scrimmagePart.screenPos({ARM!r})")
    x, y = pos["x"], pos["y"]
    page.mouse.move(x, y)
    page.mouse.down()
    pivot = page.evaluate("__scrimmagePart.pivot()")
    assert pivot is not None
    for k in range(1, 9):
        page.mouse.move(x + 8 * k, y + 3 * k)
    page.mouse.up()
    sx, sy = page.evaluate("(p) => { const s = __scrimmagePart.screenOf(p); return [s.x, s.y]; }", pivot)
    assert abs(sx - x) < 1.5 and abs(sy - y) < 1.5, (sx, sy, x, y)
    # a drag is not a click: the selection is untouched
    assert _sel(page)[0] is None
    # a pan carries the point under the pointer with it
    page.mouse.move(x, y)
    page.mouse.down(button="right")
    pivot = page.evaluate("__scrimmagePart.pivot()")
    page.mouse.move(x - 30, y + 10)
    page.mouse.move(x - 60, y + 20)
    page.mouse.up(button="right")
    sx, sy = page.evaluate("(p) => { const s = __scrimmagePart.screenOf(p); return [s.x, s.y]; }", pivot)
    assert abs(sx - (x - 60)) < 3 and abs(sy - (y + 20)) < 3, (sx, sy)


def test_steel_raises_the_mass_and_is_saved(part_page):
    page, imp = part_page
    _click_piece_in_3d(page, ARM)
    page.wait_for_selector("#part-material")
    before = float(page.get_attribute("#part-sel-mass", "data-kg"))
    v0 = page.evaluate("__scrimmagePart.store.state.version")
    page.select_option("#part-material", "steel")
    _changed(page, v0)
    page.wait_for_function(f"__scrimmagePart.store.state.pieces.find(p => p.key === {ARM!r}).material === 'steel'")
    page.wait_for_function(f"+document.querySelector('#part-sel-mass').dataset.kg > {before}")
    after = float(page.get_attribute("#part-sel-mass", "data-kg"))
    assert after == pytest.approx(before * 7850 / 2700, rel=1e-3)
    assert 'material = "steel"' in imp.read_text()


def test_drag_a_bolt_onto_arm_a(part_page):
    page, _ = part_page
    page.click('#part-tree [data-hardware="base_plate"]')
    bolt = page.locator(f'#part-tree [data-piece="{BOLT}"]')
    bolt.wait_for()
    v0 = page.evaluate("__scrimmagePart.store.state.version")
    bolt.drag_to(page.locator('#part-tree [data-body="arm_A"]'))
    _changed(page, v0)
    page.wait_for_function(f"__scrimmagePart.store.state.pieces.find(p => p.key === {BOLT!r}).body === 'arm_A'")


def test_leave_out_hides_the_piece(part_page):
    page, imp = part_page
    hook = "Climber/hook_assy/hook"
    page.click(f'#part-tree [data-piece="{hook}"]')
    assert hook in page.evaluate("__scrimmagePart.scene.drawn")
    v0 = page.evaluate("__scrimmagePart.store.state.version")
    page.click("#part-leave-out")
    _changed(page, v0)
    assert _piece(page, hook)["left_out"] is True
    page.wait_for_function(f"!__scrimmagePart.scene.drawn.includes({hook!r})")
    assert page.evaluate(f"__scrimmagePart.screenPos({hook!r})") is None
    # "Show left out" draws it faintly again
    page.click("#part-show-left-out")
    page.wait_for_function(f"__scrimmagePart.scene.faint.includes({hook!r})")
    assert "left_out = true" in imp.read_text()


def test_checklist_asks_for_materials_until_they_are_set(part_page):
    page, _ = part_page
    items = page.locator("#part-checklist li", has_text="still guessed as aluminum")
    assert items.count() == 1                       # five bodies: one item, and one pick settles them all
    assert "in 5 bodies" in items.first.text_content()
    items.first.locator("button").click()
    page.wait_for_selector("#part-material")
    v0 = page.evaluate("__scrimmagePart.store.state.version")
    page.select_option("#part-material", "aluminum")
    _changed(page, v0)
    page.wait_for_function("!document.querySelector('#part-checklist').textContent.includes('still guessed as aluminum')")
    assert all(p["material"] == "aluminum" for p in page.evaluate("__scrimmagePart.store.state.pieces"))


@pytest.mark.parametrize("how", ["browse", "upload"])
def test_new_part_from_cad_on_the_start_page(browser, tmp_path, monkeypatch, how):
    """"New part from CAD" opens a STEP file picked with Browse (used where it is) or sent from the file chooser (copied
    into parts/climber.source/), and the page comes back on the Part tab."""
    monkeypatch.setenv("SCRIMMAGE_RECENT", str(tmp_path / "recent.json"))
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("SCRIMMAGE_FOLDERS", str(tmp_path / "folders.json"))
    shutil.copy(DATA / "climber.step", tmp_path / "climber.step")
    srv = Server(None, cwd=tmp_path)
    ctx = browser.new_context(viewport={"width": 1400, "height": 900})
    try:
        page = ctx.new_page()
        page.set_default_timeout(30000)
        page.goto(srv.url)
        page.click('#start-page [data-key="part"]')      # the Part card's chooser, then New part from CAD…
        page.click("#chooser-new")
        page.wait_for_selector("#start-drop")
        if how == "browse":
            page.click("#start-cad-browse-btn")
            page.click('#start-cad-browse [data-entry="climber.step"]')
        else:
            page.set_input_files("#start-cad-file", str(tmp_path / "climber.step"))
        page.wait_for_function(READY)
        assert page.locator("#part-tree [data-body]").count() == 5
        assert (tmp_path / "parts" / "climber.import.toml").is_file()
        assert (tmp_path / "parts" / "climber.source" / "climber.step").is_file() == (how == "upload")
    finally:
        close_context(ctx)
        srv.stop()


# ---------------------------------------------------------------- Task 13: frame, joints, slots, mounts, collision

HOOK = "Climber/hook_assy/hook"


def _body(page, name):
    return page.evaluate(f"__scrimmagePart.store.state.bodies.find(b => b.name === {name!r})")


def _pick_body(page, name):
    page.click(f'#part-tree [data-body="{name}"]')
    page.wait_for_function(f"__scrimmagePart.store.sel.kind === 'body' && __scrimmagePart.store.sel.keys.has({name!r})")


def _edit(page, fn):
    """Run fn (a UI action that makes one edit) and wait until the page shows the state the edit returned."""
    with page.expect_response(lambda r: r.url.split("?")[0].endswith("/api/part/edit") and r.request.method == "POST") as resp:
        fn()
    body = resp.value.json()
    assert resp.value.status == 200, body
    page.wait_for_function(f"__scrimmagePart.store.state.version >= {body['version']}")


def _type(page, sel, text):
    """Type into a box as a student does (keys, then Enter): a redraw while typing keeps the text. The keys go in only
    once the box has the focus with all its text selected, as a student would see it: a redraw just after the click
    (the previous edit's build finishing) once left the old "0" in front of the typed "-100" on CI."""
    selected = ("(s) => { const e = document.querySelector(s); return e && document.activeElement === e"
                " && e.selectionStart === 0 && e.selectionEnd === e.value.length; }")
    page.click(sel, click_count=3)
    if not page.evaluate(selected, sel):
        page.click(sel, click_count=3)
        page.wait_for_function(selected, arg=sel, timeout=5000)
    page.keyboard.type(text)
    page.keyboard.press("Enter")


def _wait_file(path_fn, pred, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        p = path_fn()
        # read_text_held: on Windows a read while the server's save renames over the file is refused for a moment
        if p is not None and p.is_file() and pred(read_text_held(p)):
            return read_text_held(p)
        time.sleep(0.25)
    raise AssertionError("the part folder never got the expected change")


def test_y_is_up_puts_the_floor_under_the_base_plate(yup_page):
    page, imp = yup_page
    banner = page.locator("#part-frame-step")
    banner.wait_for()
    assert banner.is_visible()
    assert "robot" in banner.inner_text().lower()
    # the default guess (z up) has the robot on its side: the arms lie along y
    arm = _body(page, "arm_A")["com"]
    assert arm[2] < 0.2
    _edit(page, lambda: page.click("#part-frame-yup"))
    f = page.evaluate("__scrimmagePart.store.state.frame")
    assert f["up"] == "+y" and f["front"][1] != "y"
    # the floor is the base plate's underside (CAD y = 0), so the floor grid (robot z = 0) is under it
    assert f["floor"] == pytest.approx(0.0, abs=1e-6)
    page.wait_for_function("__scrimmagePart.store.state.bodies.find(b => b.name === 'arm_A').com[2] > 0.3")
    plate = _body(page, "base_plate")["com"]
    assert 0 < plate[2] < 0.03
    assert _body(page, "arm_A")["com"][2] == pytest.approx(0.41, abs=0.03)
    page.wait_for_function("__scrimmagePart.scene.lowest !== null && Math.abs(__scrimmagePart.scene.lowest) < 1e-4")
    assert banner.is_visible(), "the step stays until the student says it looks right"
    assert f["confirmed"] is False
    page.reload()
    page.wait_for_function(READY)
    page.wait_for_selector("#part-frame-step")      # still asking after a reload
    assert "Check which way is up" in page.inner_text("#part-checklist")
    _edit(page, lambda: page.click("#part-frame-ok"))
    assert page.evaluate("__scrimmagePart.store.state.frame.confirmed") is True
    page.wait_for_selector("#part-frame-step", state="hidden")
    assert "up = \"+y\"" in imp.read_text()
    assert "Check which way is up" not in page.inner_text("#part-checklist")


def test_frame_math_in_the_page_matches_frame_py(yup_page):
    from scrimmage.cad.frame import RobotFrame, to_robot
    page, _ = yup_page
    frames = [RobotFrame(), RobotFrame("+y", "+x", 0.1, (0.15, -0.1)), RobotFrame("+y", "-z", -0.2, (1, 2)),
              RobotFrame("-y", "+z", 0.3, None), RobotFrame("-x", "+y", 0.5, (0.2, 0.3)),
              RobotFrame("+z", "-y", 0.0, (0.0, 0.0), skip=True)]
    for fr in frames:
        R, t = to_robot(fr)
        got = page.evaluate("f => __scrimmagePart.toRobot(f)", {"up": fr.up, "front": fr.front, "floor": fr.floor,
                                                                 "center": fr.center, "skip": fr.skip})
        assert np.allclose(got["R"], R) and np.allclose(got["t"], t), (fr, got)


def test_hook_turns_on_arm_a_and_try_it_moves_it(part_page):
    page, imp = part_page
    _pick_body(page, "hook_assy")
    _edit(page, lambda: page.select_option("#part-joint-parent", "arm_A"))
    assert _body(page, "hook_assy")["parent"] == "arm_A"
    # Turns is only a draft until the axis is picked: nothing is saved, and Esc drops it
    page.select_option("#part-joint-kind", "hinge")
    page.wait_for_selector("#part-joint-draft")
    page.wait_for_selector("#part-pick-hint")
    assert _body(page, "hook_assy")["joint"] is None
    page.keyboard.press("Escape")
    page.wait_for_selector("#part-pick-hint", state="hidden")
    page.wait_for_selector("#part-joint-draft", state="hidden")
    assert page.input_value("#part-joint-kind") == ""
    assert "joint" not in imp.read_text().split("[bodies.hook_assy]")[1].split("[bodies.")[0]
    page.select_option("#part-joint-kind", "hinge")
    page.click("#part-pick-axis")
    page.wait_for_selector("#part-pick-hint")
    # click the hook's round side (its triangles whose normal is across the x axis)
    pos = page.evaluate(f"__scrimmagePart.screenPos({HOOK!r}, {{across: [1, 0, 0]}})")
    assert pos, "the hook's side is not on screen"
    _edit(page, lambda: page.mouse.click(pos["x"], pos["y"]))
    j = _body(page, "hook_assy")["joint"]
    assert j["kind"] == "hinge"
    assert "turns on arm_A" in page.inner_text('#part-tree [data-body="hook_assy"]')
    assert np.allclose(np.abs(j["axis"]), [1, 0, 0], atol=1e-3)
    assert np.allclose(j["anchor"][1:], [0.1, 0.818], atol=2e-3)
    page.wait_for_selector("#part-pick-hint", state="hidden")
    assert "hook_assy" in page.evaluate("__scrimmagePart.scene.arrows")
    # Try it: the slider turns the hook in the view only
    sent = []
    page.on("request", lambda r: sent.append(r.url) if r.method == "POST" else None)
    saved = imp.read_text()
    before = page.evaluate(f"__scrimmagePart.screenPoint({HOOK!r})")
    page.fill("#part-try-hook_assy", "90")
    page.wait_for_function(f"(() => {{ const p = __scrimmagePart.screenPoint({HOOK!r}); return Math.hypot(p.x - {before['x']}, p.y - {before['y']}) > 2; }})()")
    page.wait_for_timeout(400)
    assert not sent, f"Try it never edits the part: {sent}"
    assert imp.read_text() == saved


def test_a_welded_body_shows_the_motor_grayed_out_until_it_has_a_joint(part_page):
    page, _ = part_page
    _pick_body(page, "arm_A")
    assert _body(page, "arm_A").get("joint") is None
    motor = page.locator("#part-motor")
    expect(motor).to_be_disabled()
    hint = page.locator('[data-field="motor"] .hint')
    expect(hint).to_have_text("Give it a joint first: pick Turns or Slides under How it moves, above.")
    page.select_option("#part-joint-kind", "slide")
    page.wait_for_selector("#part-pick-hint")
    _edit(page, lambda: page.click("#part-snap-z"))
    expect(motor).to_be_enabled()
    expect(hint).to_have_count(0)


def test_neo_on_a_sliding_arm_writes_its_gearing(part_page):
    page, imp = part_page
    # the hooks ride on arm_A (welded to it), and arm_A slides on the base plate
    _pick_body(page, "hook_assy")
    _edit(page, lambda: page.select_option("#part-joint-parent", "arm_A"))
    _pick_body(page, "arm_A")
    page.select_option("#part-joint-kind", "slide")
    page.wait_for_selector("#part-pick-hint")
    _edit(page, lambda: page.click("#part-snap-z"))     # snapping saves the slide too
    page.wait_for_selector("#part-pick-hint", state="hidden")
    assert np.allclose(_body(page, "arm_A")["joint"]["axis"], [0, 0, 1])
    page.select_option("#part-motor", "NEO")
    _type(page, "#part-motor-ratio", "25")
    page.wait_for_function("document.querySelector('#part-motor-ratio').dataset.orig === '25'")
    _edit(page, lambda: _type(page, "#part-spool", "1"))          # inches: Units is Imperial (the default)
    m = _body(page, "arm_A")["motor"]
    assert m["motor"] == "NEO" and m["ratio"] == 25 and m["spool_diameter"] == pytest.approx(0.0254)
    text = _wait_file(lambda: next(iter(sorted(imp.parent.glob("*/part.toml"))), None), lambda t: "NEO" in t)
    slots = tomllib.loads(text)["motor"]
    assert slots[0]["gearing"] == pytest.approx(1968.5, rel=1e-3)
    # Try it on arm_A slides the hook too (it hangs on arm_A)
    before = page.evaluate(f"__scrimmagePart.screenPoint({HOOK!r})")
    page.focus("#part-try-arm_A")
    page.keyboard.press("End")      # the keyboard moves it too: to the end of its +-0.5 m
    page.wait_for_function(f"(() => {{ const p = __scrimmagePart.screenPoint({HOOK!r}); return Math.hypot(p.x - {before['x']}, p.y - {before['y']}) > 5; }})()")


def test_wheel_collision_writes_a_cylinder(part_page):
    page, imp = part_page
    _pick_body(page, "hook_assy_2")
    # a body named like a hook gets a suggestion, which is never applied by itself
    assert "looks like a hook" in page.inner_text("#part-inspector")
    assert _body(page, "hook_assy_2")["collision"] == "none"
    page.select_option("#part-joint-kind", "hinge")
    _edit(page, lambda: page.click("#part-snap-x"))
    _edit(page, lambda: page.select_option("#part-collision", "wheel"))
    assert _body(page, "hook_assy_2")["collision"] == "wheel"
    text = _wait_file(lambda: next(iter(sorted(imp.parent.glob("*/part.toml"))), None), lambda t: "cylinder" in t)
    body = next(b for b in tomllib.loads(text)["body"] if b["name"] == "hook_assy_2")
    assert any("cylinder" in g for g in body["geom"])


def test_add_a_mount_a_coupling_and_a_pin(part_page):
    page, imp = part_page
    # a mount on the base plate's top face, named by typing
    _pick_body(page, "base_plate")
    page.click("#part-add-mount")
    page.wait_for_selector("#part-pick-hint")
    pos = page.evaluate("__scrimmagePart.screenPos('Climber/base_plate', {along: [0, 0, 1]})")
    assert pos, "the base plate's top is not on screen"
    page.mouse.click(pos["x"], pos["y"])
    page.wait_for_function("document.activeElement && document.activeElement.id === 'part-mount-name'")
    assert page.evaluate("__scrimmagePart.scene.mounts") == 1     # drawn before it is named
    page.keyboard.press("Control+A")
    page.keyboard.type("top")
    _edit(page, lambda: page.keyboard.press("Enter"))
    m = _body(page, "base_plate")["mounts"]
    assert [x["name"] for x in m] == ["top"]
    assert m[0]["point"][2] == pytest.approx(0.01, abs=1e-4) and np.allclose(np.abs(m[0]["normal"]), [0, 0, 1], atol=1e-3)
    _wait_file(lambda: next(iter(sorted(imp.parent.glob("*/part.toml"))), None), lambda t: '"top"' in t)
    # the two hooks turn together, the other way round
    for body in ("hook_assy", "hook_assy_2"):
        _pick_body(page, body)
        page.select_option("#part-joint-kind", "hinge")
        _edit(page, lambda: page.click("#part-snap-x"))
    page.click("#part-links summary")
    page.select_option("#part-couple-with", "hook_assy")
    page.fill("#part-couple-ratio", "-1")
    _edit(page, lambda: page.click("#part-couple-add"))
    assert page.evaluate("__scrimmagePart.store.state.couplings") == [{"a": "hook_assy_2", "b": "hook_assy", "ratio": -1}]
    # and hook_assy_2 is pinned to arm_B where the arm is clicked
    page.select_option("#part-loop-with", "arm_B")
    page.click("#part-loop-pick")
    page.wait_for_selector("#part-pick-hint")
    pos = page.evaluate("__scrimmagePart.screenPos('Climber/arm_B')")
    _edit(page, lambda: page.mouse.click(pos["x"], pos["y"]))
    loops = page.evaluate("__scrimmagePart.store.state.loops")
    assert [(x["body1"], x["body2"]) for x in loops] == [("hook_assy_2", "arm_B")]
    p = loops[0]["point"]
    assert 0.229 < p[0] < 0.251 and 0.089 < p[1] < 0.111 and 0.0 < p[2] < 0.82     # on arm_B, in CAD meters


def test_click_the_floor_and_the_center(part_page):
    page, _ = part_page
    page.wait_for_selector("#part-frame-step")
    page.click("#part-frame-floor")
    page.wait_for_selector("#part-pick-hint")
    pos = page.evaluate("__scrimmagePart.screenPos('Climber/base_plate', {along: [0, 0, 1]})")
    _edit(page, lambda: page.mouse.click(pos["x"], pos["y"]))
    f = page.evaluate("__scrimmagePart.store.state.frame")
    assert f["floor"] == pytest.approx(0.01, abs=1e-4)    # the plate's top face, as clicked
    assert f["confirmed"] is False
    page.wait_for_selector("#part-pick-hint", state="hidden")
    page.click("#part-frame-center")
    page.wait_for_selector("#part-pick-hint")
    page.wait_for_function("__scrimmagePart.scene.lowest !== null && __scrimmagePart.scene.lowest < -0.005")
    pos = page.evaluate("__scrimmagePart.screenPos('Climber/base_plate', {along: [0, 0, 1]})")
    _edit(page, lambda: page.mouse.click(pos["x"], pos["y"]))
    c = page.evaluate("__scrimmagePart.store.state.frame.center")
    assert 0 <= c[0] <= 0.3 and 0 <= c[1] <= 0.2 and c != pytest.approx([0.15, 0.1])
    assert page.evaluate("__scrimmagePart.store.state.frame.floor") == pytest.approx(0.01, abs=1e-4)


def test_a_redraw_while_typing_keeps_the_text_and_commits_it_once(part_page):
    """Half-typed text in a Part tab box survives a redraw (a state arriving) without being committed, and the
    student's Enter then commits the whole value exactly once (a box refilled by the redraw fires no "change")."""
    page, _ = part_page
    page_units(page, "metric")      # the weights below are kilograms
    posts = []
    page.on("request", lambda r: posts.append(r.post_data_json) if r.url.endswith("/api/part/edit") and r.method == "POST" else None)
    _pick_body(page, "arm_A")
    page.wait_for_selector("#part-body-weight")
    page.click("#part-body-weight", click_count=3)
    page.keyboard.type("1.2")
    page.evaluate("__scrimmagePart.render()")
    page.wait_for_timeout(300)
    assert posts == [] and page.input_value("#part-body-weight") == "1.2"
    assert page.evaluate("document.activeElement.id") == "part-body-weight"
    page.keyboard.type("5")
    page.evaluate("__scrimmagePart.render()")      # again between the last key and Enter: the box is refilled by script
    page.keyboard.press("Enter")
    page.wait_for_function("__scrimmagePart.store.state.bodies.find(b => b.name === 'arm_A').typed_mass === 1.25")
    page.wait_for_timeout(300)
    assert [(p["op"], p["args"]) for p in posts] == [("set_mass", {"body": "arm_A", "kg": 1.25})]


def test_a_redraw_after_a_trailing_point_keeps_the_decimal(part_page):
    """"1." then a redraw then "5" saves 1.5, not 15: the boxes are text boxes, so the redraw carries "1." over as it is."""
    page, imp = part_page
    page_units(page, "metric")      # the weights below are kilograms
    posts = []
    page.on("request", lambda r: posts.append(r.post_data_json) if r.url.endswith("/api/part/edit") and r.method == "POST" else None)
    _pick_body(page, "arm_A")
    page.wait_for_selector("#part-body-weight")
    assert page.get_attribute("#part-body-weight", "type") == "text"
    assert page.get_attribute("#part-body-weight", "inputmode") == "decimal"
    page.click("#part-body-weight", click_count=3)
    page.keyboard.type("1.")
    page.evaluate("__scrimmagePart.render()")
    assert page.input_value("#part-body-weight") == "1."
    page.keyboard.type("5")
    page.keyboard.press("Enter")
    page.wait_for_function("__scrimmagePart.store.state.bodies.find(b => b.name === 'arm_A').typed_mass !== undefined"
                           " && __scrimmagePart.store.state.bodies.find(b => b.name === 'arm_A').typed_mass !== null")
    assert _body(page, "arm_A")["typed_mass"] == 1.5
    assert [(p["op"], p["args"]) for p in posts] == [("set_mass", {"body": "arm_A", "kg": 1.5})]
    assert tomllib.loads(imp.read_text())["bodies"]["arm_A"]["mass"] == 1.5


def test_text_that_isnt_a_number_is_refused_and_not_sent(part_page):
    page, imp = part_page
    page_units(page, "metric")      # the weights below are kilograms
    posts = []
    page.on("request", lambda r: posts.append(r.post_data_json) if r.url.endswith("/api/part/edit") and r.method == "POST" else None)
    _pick_body(page, "arm_A")
    page.wait_for_selector("#part-body-weight")
    saved = imp.read_text()
    for bad, why in (("1.5lb", "so type kg here, not lb"), ("0x10", "isn't a unit for this"), ("1-", "isn't a unit for this"),
                     ("kg", "Type a number in kg")):
        _type(page, "#part-body-weight", bad)
        msg = page.locator('#part-inspector [data-field="kg"] .error')
        msg.wait_for()
        assert why in msg.inner_text()
    page.wait_for_timeout(300)
    assert posts == [] and imp.read_text() == saved
    # a comma counts as the decimal point
    _edit(page, lambda: _type(page, "#part-body-weight", "2,5"))
    assert _body(page, "arm_A")["typed_mass"] == 2.5
    # "2,700" could be 2700 or 2.7: refused, not guessed
    _type(page, "#part-body-weight", "2,700")
    msg = page.locator('#part-inspector [data-field="kg"] .error')
    msg.wait_for()
    assert "without the comma" in msg.inner_text()
    assert _body(page, "arm_A")["typed_mass"] == 2.5


def test_a_snapped_hinge_takes_a_typed_pivot_point(part_page):
    """With no round face to click, snap the axis and type where it turns: in the robot frame (here in millimeters),
    saved as CAD meters."""
    from scrimmage.cad.frame import RobotFrame, to_robot
    page, imp = part_page
    page_units(page, "metric")      # the pivot is typed in millimeters
    _pick_body(page, "hook_assy")
    page.select_option("#part-joint-kind", "hinge")
    _edit(page, lambda: page.click("#part-snap-x"))
    page.wait_for_selector("#part-pivot-x")
    for box, text in (("x", "50"), ("y", "-100"), ("z", "830")):
        _edit(page, lambda: _type(page, f"#part-pivot-{box}", text))
    f = page.evaluate("__scrimmagePart.store.state.frame")
    R, t = to_robot(RobotFrame(f["up"], f["front"], f["floor"], f["center"], f["skip"]))
    anchor = np.asarray(_body(page, "hook_assy")["joint"]["anchor"])
    assert np.allclose(R @ anchor + t, [0.05, -0.1, 0.83], atol=1e-9)
    saved = tomllib.loads(imp.read_text())["bodies"]["hook_assy"]["joint"]["anchor"]
    assert np.allclose(saved, anchor)
    # an empty box is refused: all three are needed
    posts = []
    page.on("request", lambda r: posts.append(r) if r.url.endswith("/api/part/edit") and r.method == "POST" else None)
    page.click("#part-pivot-y", click_count=3)
    page.keyboard.press("Backspace")
    page.keyboard.press("Enter")
    page.locator('#part-inspector [data-field="pivot"] .error').wait_for()
    assert "all three" in page.inner_text('#part-inspector [data-field="pivot"] .error')
    page.wait_for_timeout(300)
    assert posts == []


def test_a_redraw_keeps_the_text_selected_to_type_over(part_page):
    """A box's number selected to type over (a triple click) stays selected across a redraw (a poll's answer) that
    comes before the first key: the typing replaces it, not goes in front of it ("830" + "818")."""
    page, _ = part_page
    page_units(page, "metric")
    _pick_body(page, "hook_assy")
    page.select_option("#part-joint-kind", "hinge")
    _edit(page, lambda: page.click("#part-snap-x"))
    page.wait_for_selector("#part-pivot-z")
    assert page.input_value("#part-pivot-z") not in ("", "830")
    page.click("#part-pivot-z", click_count=3)
    page.evaluate("__scrimmagePart.render()")
    page.keyboard.type("830")
    assert page.input_value("#part-pivot-z") == "830"


def test_a_units_change_keeps_the_whole_text_selected(part_page):
    """A box's whole number selected, then Units changes (the redraw shows it converted, longer): all of the new
    number is still selected, so what is typed replaces it and is saved in the new unit. Text half typed across the
    change, now another length, has the caret at its end."""
    from scrimmage.cad.frame import RobotFrame, to_robot
    page, _ = part_page
    page_units(page, "metric")
    _pick_body(page, "hook_assy")
    page.select_option("#part-joint-kind", "hinge")
    _edit(page, lambda: page.click("#part-snap-x"))
    page.wait_for_selector("#part-pivot-z")
    before = page.input_value("#part-pivot-z")
    page.click("#part-pivot-z", click_count=3)
    page_units(page, "imperial")
    page.wait_for_function("(b) => document.querySelector('#part-pivot-z').value !== b", arg=before)
    assert page.evaluate("document.activeElement.id") == "part-pivot-z"
    assert page.evaluate("(e => [e.selectionStart, e.selectionEnd])(document.activeElement)") == [0, len(page.input_value("#part-pivot-z"))]
    _edit(page, lambda: (page.keyboard.type("33"), page.keyboard.press("Enter")))
    f = page.evaluate("__scrimmagePart.store.state.frame")
    R, t = to_robot(RobotFrame(f["up"], f["front"], f["floor"], f["center"], f["skip"]))
    anchor = np.asarray(_body(page, "hook_assy")["joint"]["anchor"])
    assert (R @ anchor + t)[2] == pytest.approx(33 * 0.0254, abs=1e-9)
    # half typed ("20" in inches), then Metric: converted to "508", the caret at its end
    page.click("#part-pivot-z", click_count=3)
    page.keyboard.type("20")
    page_units(page, "metric")
    page.wait_for_function("document.querySelector('#part-pivot-z').value === '508'")
    assert page.evaluate("(e => [e.selectionStart, e.selectionEnd])(document.activeElement)") == [3, 3]


def test_plugin_part_shows_and_clears_what_was_changed_here(browser, tmp_path, monkeypatch):
    """A copy of tests/parts/intake (a plugin-made folder): a typed weight and damping go in scrimmage-edits.toml and
    show as changed here; emptying the weight box removes it again."""
    monkeypatch.setenv("SCRIMMAGE_RECENT", str(tmp_path / "recent.json"))
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("SCRIMMAGE_FOLDERS", str(tmp_path / "folders.json"))
    folder = tmp_path / "intake"
    shutil.copytree(Path(__file__).resolve().parent / "parts" / "intake", folder)
    overlay = folder / "scrimmage-edits.toml"
    srv = Server(folder, cwd=tmp_path)
    ctx = browser.new_context(viewport={"width": 1500, "height": 950})
    logs = []
    try:
        page = ctx.new_page()
        page.set_default_timeout(30000)
        page.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
        page.goto(srv.url)
        page.wait_for_function("window.__scrimmagePart && __scrimmagePart.store.state"
                               " && __scrimmagePart.store.state.mode === 'plugin'")
        page_units(page, "metric")  # the weights below are kilograms
        _pick_body(page, "roller")
        weight = page.locator('#part-inspector [data-field="kg"]')
        weight.wait_for()
        assert page.input_value("#part-body-weight") == ""
        assert page.get_attribute("#part-body-weight", "placeholder") == "0.3"
        assert weight.get_attribute("data-from") == "plugin"

        _edit(page, lambda: _type(page, "#part-body-weight", "0.5"))
        assert _body(page, "roller")["typed_mass"] == 0.5 and _body(page, "roller")["mass"] == pytest.approx(0.5)
        assert tomllib.loads(overlay.read_text()) == {"body": {"roller": {"mass": 0.5}}}
        page.wait_for_function("document.querySelector('#part-inspector [data-field=\"kg\"]').dataset.from === 'here'")
        assert page.input_value("#part-body-weight") == "0.5"
        assert "Changed here" in weight.inner_text()

        page.click("#part-joint-more summary")
        damping = page.locator('#part-inspector [data-field="damping"]')
        assert damping.get_attribute("data-from") == "plugin"
        assert page.locator('#part-inspector [data-field="range"]').get_attribute("data-from") == "plugin"
        _edit(page, lambda: _type(page, "#part-damping", "0.01"))
        assert _body(page, "roller")["changed"] == ["damping", "mass"]
        page.wait_for_function("document.querySelector('#part-inspector [data-field=\"damping\"]').dataset.from === 'here'")
        assert tomllib.loads(overlay.read_text())["body"]["roller"]["joint"] == {"damping": 0.01}

        # emptying the weight box goes back to the plugin's weight
        def empty():
            page.click("#part-body-weight", click_count=3)
            page.keyboard.press("Backspace")
            page.keyboard.press("Enter")
        _edit(page, empty)
        assert _body(page, "roller")["typed_mass"] is None and _body(page, "roller")["mass"] == pytest.approx(0.3)
        assert tomllib.loads(overlay.read_text()) == {"body": {"roller": {"joint": {"damping": 0.01}}}}
        page.wait_for_function("document.querySelector('#part-inspector [data-field=\"kg\"]').dataset.from === 'plugin'")
    finally:
        close_context(ctx)
        srv.stop()
    assert not logs, f"browser errors: {logs}"


def test_plugin_wheel_shows_the_plugins_drive_wheel_answer_and_a_choice_marks_it_changed_here(browser, tmp_path,
                                                                                               monkeypatch):
    """A copy of tests/parts/intake with two plugin wheels: `drive` (the add-on made its cylinder a tread) and `idler`
    (not one). Drive wheel (tread) shows on both, its first choice the plugin's answer, marked From the CAD plugin;
    choosing No writes tread = false in scrimmage-edits.toml and marks it Changed here. The roller (no wheel cylinder)
    has no such row."""
    monkeypatch.setenv("SCRIMMAGE_RECENT", str(tmp_path / "recent.json"))
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("SCRIMMAGE_FOLDERS", str(tmp_path / "folders.json"))
    folder = tmp_path / "intake"
    shutil.copytree(Path(__file__).resolve().parent / "parts" / "intake", folder)
    with open(folder / "part.toml", "a") as f:
        for name, tread in (("drive", "true"), ("idler", "false")):
            f.write(f'\n[[body]]\nname = "{name}"\nparent = "frame"\nmass = 0.2\n'
                    f'geom = [{{ cylinder = [0.05, 0.04], axis = "y", friction = 1.2, condim = 4, tread = {tread} }}]\n'
                    f'joint = {{ name = "{name}", hinge = "y" }}\n')
    overlay = folder / "scrimmage-edits.toml"
    srv = Server(folder, cwd=tmp_path)
    ctx = browser.new_context(viewport={"width": 1500, "height": 950})
    logs = []
    try:
        page = ctx.new_page()
        page.set_default_timeout(30000)
        page.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
        page.goto(srv.url)
        page.wait_for_function("window.__scrimmagePart && __scrimmagePart.store.state"
                               " && __scrimmagePart.store.state.mode === 'plugin'")
        _pick_body(page, "roller")
        page.locator('#part-inspector [data-field="kg"]').wait_for()
        assert page.locator("#part-tread").count() == 0
        _pick_body(page, "idler")
        sel = page.locator("#part-tread")
        expect(sel).to_have_value("auto")
        expect(sel.locator("option[value=auto]")).to_have_text("From the CAD plugin: no")
        expect(page.locator('#part-inspector [data-field="tread"] .hint').first).to_contain_text(
            "The CAD plugin didn't make it a drive wheel")
        _pick_body(page, "drive")
        expect(sel.locator("option[value=auto]")).to_have_text("From the CAD plugin: yes (it rests on the floor)")
        expect(sel).to_have_value("auto")
        row = page.locator('#part-inspector [data-field="tread"]')
        assert row.get_attribute("data-from") == "plugin" and "From the CAD plugin." in row.inner_text()
        expect(row.locator(".hint").first).to_contain_text("rests on the floor")
        _edit(page, lambda: page.select_option("#part-tread", "no"))
        assert tomllib.loads(overlay.read_text()) == {"body": {"drive": {"tread": False}}}
        assert _body(page, "drive")["tread"] is False and _body(page, "drive")["changed"] == ["tread"]
        page.wait_for_function("document.querySelector('#part-inspector [data-field=\"tread\"]').dataset.from === 'here'")
        expect(sel).to_have_value("no")
        assert "Changed here." in row.inner_text()
    finally:
        close_context(ctx)
        srv.stop()
    assert not logs, f"browser errors: {logs}"


def test_plugin_body_is_marked_a_bumper_or_the_frame_here(browser, tmp_path, monkeypatch):
    """A copy of tests/parts/intake: its frame body shows It's a bumper and It's the frame, From the CAD plugin;
    ticking It's the frame writes frame = true in scrimmage-edits.toml, marks it Changed here and grays out It's a
    bumper; Undo takes it back."""
    monkeypatch.setenv("SCRIMMAGE_RECENT", str(tmp_path / "recent.json"))
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("SCRIMMAGE_FOLDERS", str(tmp_path / "folders.json"))
    folder = tmp_path / "intake"
    shutil.copytree(Path(__file__).resolve().parent / "parts" / "intake", folder)
    overlay = folder / "scrimmage-edits.toml"
    srv = Server(folder, cwd=tmp_path)
    ctx = browser.new_context(viewport={"width": 1500, "height": 950})
    logs = []
    try:
        page = ctx.new_page()
        page.set_default_timeout(30000)
        page.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
        page.goto(srv.url)
        page.wait_for_function("window.__scrimmagePart && __scrimmagePart.store.state"
                               " && __scrimmagePart.store.state.mode === 'plugin'")
        _pick_body(page, "frame")
        page.locator("#part-frame").wait_for()
        bumper_row = page.locator('#part-inspector [data-field="bumper"]')
        frame_row = page.locator('#part-inspector [data-field="frame"]')
        assert bumper_row.get_attribute("data-from") == "plugin" and frame_row.get_attribute("data-from") == "plugin"
        assert "From the CAD plugin." in frame_row.inner_text()
        assert not page.is_checked("#part-frame") and not page.is_checked("#part-bumper")
        _edit(page, lambda: page.check("#part-frame"))
        assert tomllib.loads(overlay.read_text()) == {"body": {"frame": {"frame": True}}}
        assert _body(page, "frame")["frame"] is True and _body(page, "frame")["changed"] == ["frame"]
        page.wait_for_function("document.querySelector('#part-inspector [data-field=\"frame\"]').dataset.from === 'here'")
        assert "Changed here." in frame_row.inner_text()
        assert page.is_checked("#part-frame") and page.is_disabled("#part-bumper")
        with page.expect_response(lambda r: r.url.split("?")[0].endswith("/api/part/undo")):
            page.click("#undo")
        page.wait_for_function("__scrimmagePart.store.state.bodies.find(b => b.name === 'frame').frame === false")
        assert not overlay.exists()
    finally:
        close_context(ctx)
        srv.stop()
    assert not logs, f"browser errors: {logs}"


def test_plugin_body_with_mixed_marks_shows_them_and_a_tick_sets_the_whole_body(browser, tmp_path, monkeypatch):
    """A copy of tests/parts/intake whose frame body the plugin marked piece by piece (a bumper box and a frame box)
    and a drive wheel: on the frame body both boxes are indeterminate, "Some pieces: from the CAD plugin", neither
    grayed; ticking It's a bumper sets bumper = true for the whole body (It's the frame then grayed), again false, and
    again back to the plugin's (the key goes). The wheel can't be either, and has no Grip."""
    monkeypatch.setenv("SCRIMMAGE_RECENT", str(tmp_path / "recent.json"))
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("SCRIMMAGE_FOLDERS", str(tmp_path / "folders.json"))
    folder = tmp_path / "intake"
    shutil.copytree(Path(__file__).resolve().parent / "parts" / "intake", folder)
    text = (folder / "part.toml").read_text().replace(
        "geom = [{ box = [0.3, 0.4, 0.05] }]",
        "geom = [{ box = [0.3, 0.4, 0.05], collide = false }, { box = [0.3, 0.05, 0.05], pos = [0, 0.2, 0], "
        "bumper = true }, { box = [0.3, 0.02, 0.02], frame = true }]", 1)
    text += ('\n[[body]]\nname = "drive"\nparent = "frame"\nmass = 0.2\n'
             'geom = [{ cylinder = [0.05, 0.04], axis = "y", friction = 1.2, condim = 4, tread = true }]\n'
             'joint = { name = "drive", hinge = "y" }\n')
    (folder / "part.toml").write_text(text)
    overlay = folder / "scrimmage-edits.toml"
    srv = Server(folder, cwd=tmp_path)
    ctx = browser.new_context(viewport={"width": 1500, "height": 950})
    logs = []
    indeterminate = "document.querySelector('{}').indeterminate"
    try:
        page = ctx.new_page()
        page.set_default_timeout(30000)
        page.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
        page.goto(srv.url)
        page.wait_for_function("window.__scrimmagePart && __scrimmagePart.store.state"
                               " && __scrimmagePart.store.state.mode === 'plugin'")
        _pick_body(page, "frame")
        page.locator("#part-frame").wait_for()
        assert page.evaluate(indeterminate.format("#part-bumper")) and page.evaluate(indeterminate.format("#part-frame"))
        assert not page.is_disabled("#part-bumper") and not page.is_disabled("#part-frame")
        row = page.locator('#part-inspector [data-field="bumper"]')
        assert "Some pieces: from the CAD plugin." in row.inner_text()
        _edit(page, lambda: page.click("#part-bumper"))
        assert tomllib.loads(overlay.read_text()) == {"body": {"frame": {"bumper": True}}}
        page.wait_for_function("document.querySelector('#part-bumper').checked && "
                               "!document.querySelector('#part-bumper').indeterminate")
        assert page.is_disabled("#part-frame") and "Changed here." in row.inner_text()
        _edit(page, lambda: page.click("#part-bumper"))
        assert tomllib.loads(overlay.read_text()) == {"body": {"frame": {"bumper": False}}}
        page.wait_for_function("!document.querySelector('#part-bumper').checked && "
                               "!document.querySelector('#part-bumper').indeterminate")
        _edit(page, lambda: page.click("#part-bumper"))
        assert not overlay.exists()
        page.wait_for_function(indeterminate.format("#part-bumper"))
        # It's the frame for the rest of the body: the plugin's bumper pieces stay bumpers, and the box says so
        _edit(page, lambda: page.click("#part-frame"))
        assert tomllib.loads(overlay.read_text()) == {"body": {"frame": {"frame": True}}}
        page.wait_for_function("document.querySelector('#part-frame').checked")
        assert page.evaluate(indeterminate.format("#part-bumper")) and page.is_disabled("#part-bumper")
        expect(page.locator('#part-inspector [data-field="frame"] .hint').first).to_contain_text(
            "the CAD plugin marked as bumpers stay bumpers")
        _pick_body(page, "drive")
        page.locator("#part-tread").wait_for()
        assert page.is_disabled("#part-bumper") and page.is_disabled("#part-frame")
        expect(page.locator('#part-inspector [data-field="bumper"] .hint').first).to_contain_text("It's a wheel")
        assert page.locator("#part-grip").count() == 0
    finally:
        close_context(ctx)
        srv.stop()
    assert not logs, f"browser errors: {logs}"


def test_stops_picker_stiffens_a_joints_range(browser, tmp_path, monkeypatch):
    """The joint's Stops picker (under More): offered once the joint has a range; Stiff writes limit_solref
    (to scrimmage-edits.toml in plugin mode), Normal takes it out again."""
    monkeypatch.setenv("SCRIMMAGE_RECENT", str(tmp_path / "recent.json"))
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("SCRIMMAGE_FOLDERS", str(tmp_path / "folders.json"))
    folder = tmp_path / "intake"
    shutil.copytree(Path(__file__).resolve().parent / "parts" / "intake", folder)
    overlay = folder / "scrimmage-edits.toml"
    srv = Server(folder, cwd=tmp_path)
    ctx = browser.new_context(viewport={"width": 1500, "height": 950})
    logs = []
    try:
        page = ctx.new_page()
        page.set_default_timeout(30000)
        page.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
        page.goto(srv.url)
        page.wait_for_function("window.__scrimmagePart && __scrimmagePart.store.state"
                               " && __scrimmagePart.store.state.mode === 'plugin'")
        _pick_body(page, "roller")
        page.click("#part-joint-more summary")
        page.locator("#part-range-from").wait_for()
        assert page.locator("#part-stops").count() == 0          # no range, no stops to stiffen
        page.click("#part-range-from", click_count=3)
        page.keyboard.type("-10")
        page.keyboard.press("Tab")
        _edit(page, lambda: _type(page, "#part-range-to", "45"))
        page.locator("#part-stops").wait_for()
        assert page.input_value("#part-stops") == "normal"
        _edit(page, lambda: page.select_option("#part-stops", "stiff"))
        assert tomllib.loads(overlay.read_text())["body"]["roller"]["joint"]["limit_solref"] == [0.004, 1.0]
        assert _body(page, "roller")["joint"]["limit_solref"] == [0.004, 1.0]
        page.wait_for_function("document.querySelector('#part-stops') && "
                               "document.querySelector('#part-stops').value === 'stiff'")
        _edit(page, lambda: page.select_option("#part-stops", "normal"))
        assert "limit_solref" not in tomllib.loads(overlay.read_text())["body"]["roller"]["joint"]
    finally:
        close_context(ctx)
        srv.stop()
    assert not logs, f"browser errors: {logs}"


def _start_page(browser, tmp_path, monkeypatch):
    """(page, close) on the start page of `scrimmage edit` in tmp_path, with climber.step and climber_v2.step there."""
    monkeypatch.setenv("SCRIMMAGE_RECENT", str(tmp_path / "recent.json"))
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("SCRIMMAGE_FOLDERS", str(tmp_path / "folders.json"))
    for n in ("climber.step", "climber_v2.step"):
        shutil.copy(DATA / n, tmp_path / n)
    srv = Server(None, cwd=tmp_path)
    ctx = browser.new_context(viewport={"width": 1400, "height": 900})
    logs = []
    page = ctx.new_page()
    page.set_default_timeout(30000)
    page.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))

    def close():
        close_context(ctx)
        srv.stop()
        assert not logs, f"browser errors: {logs}"
    try:
        page.goto(srv.url)
        page.click('#start-page [data-key="part"]')      # the Part card's chooser, then New part from CAD…
        page.click("#chooser-new")
        page.wait_for_selector("#start-drop")
    except Exception:
        close_context(ctx)
        srv.stop()
        raise
    return page, close


def _drop(page, target, files):
    """Drop [(name, bytes)] on `target` as one drag from the file manager."""
    page.evaluate("""([sel, files]) => {
      const dt = new DataTransfer();
      for (const [name, bytes] of files) dt.items.add(new File([new Uint8Array(bytes)], name));
      const el = document.querySelector(sel);
      el.dispatchEvent(new DragEvent("dragenter", { bubbles: true, dataTransfer: dt }));
      el.dispatchEvent(new DragEvent("drop", { bubbles: true, cancelable: true, dataTransfer: dt }));
    }""", [target, [[n, list(b)] for n, b in files]])


def test_a_start_page_that_fails_to_open_stops_its_server(browser, tmp_path, monkeypatch):
    """A setup step that fails (here the Part card is missing) stops the `scrimmage edit` it started, instead of
    leaving it running after the test."""
    started = []
    real = Server.__init__
    monkeypatch.setattr(Server, "__init__", lambda self, *a, **k: (real(self, *a, **k), started.append(self))[0])

    def failing_new_context(**kw):
        ctx = browser.new_context(**kw)
        ctx.set_default_timeout(2000)
        orig = ctx.new_page

        def new_page():
            page = orig()
            page.click = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no Part card"))
            return page
        ctx.new_page = new_page
        return ctx

    class Browser:
        new_context = staticmethod(failing_new_context)
    with pytest.raises(RuntimeError, match="no Part card"):
        _start_page(Browser(), tmp_path, monkeypatch)
    assert len(started) == 1
    assert started[0].proc.poll() is not None, "the server is still running"


def test_import_again_on_a_chosen_file_asks_for_the_new_export(browser, tmp_path, monkeypatch):
    page, close = _start_page(browser, tmp_path, monkeypatch)
    try:
        page.set_input_files("#start-cad-file", str(tmp_path / "climber.step"))
        page.wait_for_function(READY)
        assert page.evaluate("__scrimmagePart.store.state.source_copied") is True
        _click_piece_in_3d(page, ARM)
        page.wait_for_selector("#part-material")
        _edit(page, lambda: page.select_option("#part-material", "steel"))
        posts = []
        page.on("request", lambda r: posts.append(r.url) if r.url.endswith("/api/part/reimport") else None)
        with page.expect_file_chooser() as fc:
            page.click("#part-reimport")
        with page.expect_response(lambda r: r.url.endswith("/api/part/upload")) as resp:
            fc.value.set_files(str(tmp_path / "climber_v2.step"))
        assert resp.value.status == 200 and resp.value.request.headers.get("x-import-again") == "1"
        page.wait_for_function("__scrimmagePart.store.state.pieces.some(p => p.key === 'Climber/hook_assy_right/hook')")
        assert posts == []
        assert (tmp_path / "parts" / "climber.source" / "climber_v2.step").read_bytes() == \
            (tmp_path / "climber_v2.step").read_bytes()
        assert page.evaluate("__scrimmagePart.store.state.source") == "climber.source/climber_v2.step"
        assert _piece(page, ARM)["material"] == "steel"     # kept, as an ordinary re-import keeps it
    finally:
        close()


def test_import_again_on_an_opened_path_reads_it_again(part_page, tmp_path):
    page, _ = part_page
    assert page.evaluate("__scrimmagePart.store.state.source_copied") is False
    shutil.copy(DATA / "climber_v2.step", tmp_path / "climber.step")
    choosers = []
    page.on("filechooser", lambda f: choosers.append(f))
    with page.expect_response(lambda r: r.url.endswith("/api/part/reimport")) as resp:
        page.click("#part-reimport")
    assert resp.value.status == 200
    page.wait_for_function("__scrimmagePart.store.state.pieces.some(p => p.key === 'Climber/hook_assy_right/hook')")
    assert choosers == []


def test_several_stls_chosen_on_the_start_page_are_one_part(browser, tmp_path, monkeypatch):
    page, close = _start_page(browser, tmp_path, monkeypatch)
    try:
        page.set_input_files("#start-cad-file", [str(DATA / "stl" / f"{n}.stl") for n in ("base_plate", "arm_A", "hook")])
        page.wait_for_function("window.__scrimmagePart && __scrimmagePart.store.state"
                               " && __scrimmagePart.store.state.pieces.length === 3")
        assert sorted(p["key"] for p in page.evaluate("__scrimmagePart.store.state.pieces")) == ["arm_A", "base_plate", "hook"]
        assert (tmp_path / "parts" / "stl_parts.source" / "meshes" / "hook.stl").is_file()
        # several dropped on the Part tab replace the set; a STEP among them is refused in one sentence
        stl = lambda n: (f"{n}.stl", (DATA / "stl" / f"{n}.stl").read_bytes())  # noqa: E731
        _drop(page, "#tab-part", [stl("arm_A"), ("climber.step", (DATA / "climber.step").read_bytes())])
        page.wait_for_selector("text=Use a STEP file on its own, or only STL and OBJ files, not both at once.")
        with page.expect_response(lambda r: r.url.endswith("/api/part/upload")) as resp:
            _drop(page, "#tab-part", [stl("arm_A"), stl("hook")])
        assert resp.value.status == 200
        page.wait_for_function("__scrimmagePart.store.state.pieces.length === 2")
        assert sorted(p.name for p in (tmp_path / "parts" / "stl_parts.source" / "meshes").iterdir()) == ["arm_A.stl", "hook.stl"]
    finally:
        close()


def test_two_step_files_dropped_on_the_start_page_are_refused(browser, tmp_path, monkeypatch):
    page, close = _start_page(browser, tmp_path, monkeypatch)
    try:
        sent = []
        page.on("request", lambda r: sent.append(r.url) if r.url.endswith("/api/part/upload") else None)
        step = (DATA / "climber.step").read_bytes()
        _drop(page, "#start-drop", [("a.step", step), ("b.step", step)])
        page.wait_for_selector("text=Use one STEP file at a time: a STEP file already holds the whole assembly.")
        page.wait_for_timeout(300)
        assert sent == [] and not (tmp_path / "parts").exists()
    finally:
        close()


def test_test_it_puts_the_part_on_a_stand_in_and_opens_the_test_tab(part_page):
    page, imp = part_page
    page.wait_for_function("__scrimmagePart.store.state.build.state === 'idle'"
                           " && !document.querySelector('#part-test-it').disabled")
    assert page.is_visible("#part-test-it")
    page.click("#part-test-it")
    page.wait_for_function("window.__scrimmageTest && __scrimmageTest.state && __scrimmageTest.workspace"
                           " && __scrimmageTest.workspace.getAllBlocks(false).length > 0")
    assert page.evaluate("__scrimmage.tab") == "test"
    assert page.evaluate("__scrimmageTest.state.test.robot") == "climber-standin.toml"
    assert page.evaluate("__scrimmageTest.state.problems") == []
    # B3: no body is like a hook or a hopper, so it starts on the plain field, and the tab says so
    page.wait_for_selector("#notices .notice:has-text('starts on the plain field')")
    folder = imp.parent.parent
    raw = tomllib.loads(read_text_held(folder / "climber-standin.toml"))
    assert {"name": "climber", "path": "parts/climber", "attach": "drive.chassis"} in raw["part"]
    assert (folder / "climber.test.toml").is_file()
    # Setup puts the stand-in in front of the ladder: the config says so and the blocks can name its rungs. (The
    # config is read with read_text_held: on Windows a read while Setup's save renames over it is refused a moment.)
    assert "range" not in raw
    page.click("#tab-btn-setup")
    page.wait_for_selector("#test-field")
    page.select_option("#test-field", "ladder")
    end = time.monotonic() + 20
    while tomllib.loads(read_text_held(folder / "climber-standin.toml")).get("range") \
            != {"file": "ladder", "start": "below"}:
        assert time.monotonic() < end, (page.evaluate("document.getElementById('test-setup-error')?.textContent"),
                                        read_text_held(folder / "climber-standin.toml"))
        time.sleep(0.05)
    page.wait_for_function("__scrimmageTest.state?.palette?.bars.includes('rung1')")
    page.wait_for_function("document.querySelector('#test-setup-sum').textContent.includes('field: ladder')")
    assert page.input_value("#test-field") == "ladder"


def test_the_part_tab_grip_row_sets_the_overlay(part_page):
    """A body that touches things gets a Grip row: the materials with their friction estimates and my own number,
    written to the built folder's scrimmage-edits.toml; Undo takes it back. A body that only shows has none."""
    page, imp = part_page
    page.wait_for_function("__scrimmagePart.store.state.build.state === 'idle'")
    _pick_body(page, "base_plate")
    assert page.query_selector("#part-grip") is None                      # it doesn't touch anything yet
    _edit(page, lambda: page.select_option("#part-collision", "simple"))
    page.wait_for_function("__scrimmagePart.store.state.build.state === 'idle'", timeout=60000)
    page.wait_for_selector("#part-grip:not([disabled])")
    texts = page.eval_on_selector_all("#part-grip option", "os => os.map(o => o.textContent)")
    assert "Nitrile — 0.8, estimate" in texts and "Grip tape — 1.1, estimate" in texts and texts[-1] == "My own number…"
    assert texts[0] == "Default — 1.0 (MuJoCo's default; the larger of pad and piece applies)"   # ruling P37
    assert page.input_value("#part-grip") == ""
    overlay = imp.parent / "climber" / "scrimmage-edits.toml"
    _edit(page, lambda: page.select_option("#part-grip", "nitrile"))
    assert _body(page, "base_plate")["grip"] == "nitrile"
    assert tomllib.loads(overlay.read_text())["body"]["base_plate"]["grip"] == "nitrile"
    page.select_option("#part-grip", "own")
    page.wait_for_selector("#part-grip-own")
    _edit(page, lambda: _type(page, "#part-grip-own", "0.95"))
    assert tomllib.loads(overlay.read_text())["body"]["base_plate"]["grip"] == 0.95
    assert page.input_value("#part-grip") == "own" and page.input_value("#part-grip-own") == "0.95"
    with page.expect_response(lambda r: r.url.split("?")[0].endswith("/api/part/undo")):
        page.click("#undo")
    page.wait_for_function("__scrimmagePart.store.state.bodies.find(b => b.name === 'base_plate').grip === 'nitrile'")
    assert page.input_value("#part-grip") == "nitrile"


def test_a_half_typed_weight_switched_back_and_forth_doesnt_drift(part_page):
    """Review (A6): 0.5 kg half typed, Units to Imperial (1.1023 lb) and back: 0.5 again, not 0.49999, and 0.5 is
    saved."""
    page, imp = part_page
    page_units(page, "metric")
    _pick_body(page, "arm_A")
    page.wait_for_selector("#part-body-weight")
    page.click("#part-body-weight", click_count=3)
    page.keyboard.type("0.5")                                          # half typed: not committed
    page_units(page, "imperial")
    page.wait_for_function("document.querySelector('#part-body-weight').value === '1.1023'")
    page_units(page, "metric")
    page.wait_for_function("document.querySelector('#part-body-weight').value === '0.5'")
    _edit(page, lambda: page.keyboard.press("Enter"))
    assert tomllib.loads(imp.read_text())["bodies"]["arm_A"]["mass"] == 0.5


def test_the_part_tab_shows_and_takes_the_chosen_units(part_page):
    """Units (Settings): weights show and take pounds (the default) or kilograms; the file keeps kilograms; a typed
    weight reads back as typed (Review Focus 1); switching while the tab is open redraws it at once and keeps the box
    being typed in (Review Focus 4)."""
    from test_assembler_browser import _shown
    page, imp = part_page
    mass = lambda: tomllib.loads(imp.read_text())["bodies"]["arm_A"]["mass"]  # noqa: E731
    _pick_body(page, "arm_A")
    page.wait_for_selector("#part-body-weight")
    assert page.inner_text('#part-inspector [data-field="kg"] .unit') == "lb"
    assert page.inner_text("#part-body-mass").endswith(" lb")
    assert page.inner_text("#part-inspector .mono").endswith(" in")    # the center of gravity
    _edit(page, lambda: _type(page, "#part-body-weight", "2.5"))
    assert mass() == pytest.approx(2.5 * 0.45359237)
    assert page.input_value("#part-body-weight") == "2.5"              # reads back as typed
    assert page.inner_text("#part-body-mass") == "2.5 lb"

    page.click("#part-body-weight", click_count=3)
    page.keyboard.type("1.2")                                          # half typed: not committed
    page_units(page, "metric")
    page.wait_for_function("document.querySelector('#part-inspector [data-field=\"kg\"] .unit').textContent === 'kg'")
    assert page.input_value("#part-body-weight") == "0.54431"                # converted: 1.2 lb (A6)
    assert page.evaluate("document.activeElement.id") == "part-body-weight"
    assert page.inner_text("#part-body-mass").endswith(" kg")
    assert page.inner_text("#part-inspector .mono").endswith(" mm")
    assert mass() == pytest.approx(2.5 * 0.45359237)                   # switching wrote nothing
    _edit(page, lambda: page.keyboard.press("Enter"))                  # the 1.2 lb typed, in kilograms
    assert mass() == 0.54431
    saved = imp.read_text()
    page_units(page, "imperial")
    page.wait_for_function(f"document.querySelector('#part-body-weight').value === {_shown(0.54431, 'mass', 'imperial')!r}")
    page.wait_for_timeout(300)
    assert imp.read_text() == saved
    # a typed unit is fine; the other system's is refused, saying why
    page_units(page, "metric")
    _edit(page, lambda: _type(page, "#part-body-weight", "1.25 kg"))
    assert _body(page, "arm_A")["typed_mass"] == 1.25
    _type(page, "#part-body-weight", "3 lb")
    msg = page.locator('#part-inspector [data-field="kg"] .error')
    msg.wait_for()
    assert "Units is set to Metric, so type kg here, not lb" in msg.inner_text()


def test_looks_right_confirms_an_inventor_suggestion(browser, tmp_path, monkeypatch):
    """The recorded flywheel export: Wheel's hinge arrives guessed (dashed axis, a checklist item); Looks right
    confirms it."""
    from inventor_helpers import RECORDED
    folder = tmp_path / "cad" / "flywheel.scrimmage-inventor"
    shutil.copytree(RECORDED / folder.name, folder)
    monkeypatch.setenv("SCRIMMAGE_RECENT", str(tmp_path / "recent.json"))
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("SCRIMMAGE_FOLDERS", str(tmp_path / "folders.json"))
    srv = Server(folder, cwd=tmp_path)
    ctx = browser.new_context(viewport={"width": 1500, "height": 950})
    try:
        page = ctx.new_page()
        page.set_default_timeout(30000)
        page.goto(srv.url)
        page.wait_for_function(READY)
        guess = page.locator("#part-checklist li", has_text="Check the hinge Scrimmage guessed from Inventor: Wheel")
        assert guess.count() == 1
        assert page.evaluate("__scrimmagePart.scene.dashed") == ["Wheel"]
        guess.locator("button").click()                 # the item selects Wheel
        page.wait_for_selector("#part-confirm-joint")
        _edit(page, lambda: page.click("#part-confirm-joint"))
        page.wait_for_function("!document.querySelector('#part-checklist').textContent.includes('guessed from Inventor')")
        assert _body(page, "Wheel")["joint"]["suggested"] is False
        assert page.locator("#part-confirm-joint").count() == 0
        page.wait_for_function("__scrimmagePart.scene.dashed.length === 0")
        imp = next((tmp_path / "cad" / "parts").glob("*.import.toml"))
        assert "suggested" not in imp.read_text(encoding="utf-8")
    finally:
        close_context(ctx)
        srv.stop()


def _open_export(browser, tmp_path, monkeypatch, name):
    """(page, close) on `scrimmage edit` of a copy of the recorded Inventor export `name`, no team folders set."""
    from inventor_helpers import RECORDED
    folder = tmp_path / "cad" / f"{name}.scrimmage-inventor"
    shutil.copytree(RECORDED / folder.name, folder)
    monkeypatch.setenv("SCRIMMAGE_RECENT", str(tmp_path / "recent.json"))
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("SCRIMMAGE_FOLDERS", str(tmp_path / "folders.json"))
    monkeypatch.delenv("SCRIMMAGE_CAD", raising=False)
    srv = Server(folder, cwd=tmp_path)
    ctx = browser.new_context(viewport={"width": 1500, "height": 950})

    def close():
        close_context(ctx)
        srv.stop()
    try:
        page = ctx.new_page()
        page.set_default_timeout(30000)
        page.goto(srv.url)
        page.wait_for_function(READY)
    except Exception:
        close()
        raise
    return page, close


def test_looks_right_on_a_coupling_from_its_checklist_item(browser, tmp_path, monkeypatch):
    """The recorded gears export: the coupling's checklist item selects both gears, and the two-body inspector has
    the coupling's Looks right, which confirms it."""
    page, close = _open_export(browser, tmp_path, monkeypatch, "gears")
    try:
        item = page.locator("#part-checklist li", has_text="Check the coupling Scrimmage guessed from Inventor")
        assert item.count() == 1
        item.locator("button").click()
        page.wait_for_selector("#part-inspector >> text=2 bodies")
        confirm = page.locator("#part-inspector [id^=part-confirm-coupling-]")
        assert confirm.count() == 1
        assert "Scrimmage guessed this coupling from Inventor:" in page.inner_text("#part-inspector")
        _edit(page, lambda: confirm.click())
        page.wait_for_function("!document.querySelector('#part-checklist').textContent.includes('coupling Scrimmage guessed')")
        assert all(not c.get("suggested") for c in page.evaluate("__scrimmagePart.store.state.couplings"))
    finally:
        close()


def test_an_inventor_part_tips_setting_the_cad_folder(browser, tmp_path, monkeypatch):
    """With no CAD team folder set, the Part tab says in one line how to have Inventor parts made there."""
    page, close = _open_export(browser, tmp_path, monkeypatch, "arm")
    try:
        tip = page.locator("#part-cad-tip")
        tip.wait_for()
        assert "CAD folder" in tip.inner_text() and "\n" not in tip.inner_text().strip()
    finally:
        close()


def test_a_coupling_reads_which_joint_moves_how_far(browser, tmp_path, monkeypatch):
    """A coupling is b = ratio × a: the belt's BigPulley -> SmallPulley at 1.5 reads "SmallPulley moves 1.5 ×
    BigPulley", and the add form names the other joint as the one that moves that many times this one."""
    page, close = _open_export(browser, tmp_path, monkeypatch, "belt")
    try:
        assert page.evaluate("__scrimmagePart.store.state.couplings") == [
            {"a": "BigPulley", "b": "SmallPulley", "ratio": 1.5, "suggested": True}]
        _pick_body(page, "BigPulley")
        item = page.locator("#part-inspector .part-body-list li", has_text="moves")
        assert item.inner_text().startswith("SmallPulley moves 1.5 × BigPulley")
        assert page.locator('label[for="part-couple-with"]').inner_text() == "Other joint"
        assert page.locator('label[for="part-couple-ratio"]').inner_text() == "Times this joint"
        ratio = page.locator('#part-inspector .field:has(#part-couple-ratio)')
        assert "1 means the other joint moves as much as this one" in ratio.inner_text()
    finally:
        close()


def test_a_second_send_shows_in_the_open_page(browser, tmp_path, monkeypatch):
    """Send to Scrimmage pressed again (a second `scrimmage edit` on the export folder): it hands over to the
    Scrimmage already open, whose page reads the new export, says so, and flashes its title while it is hidden."""
    import subprocess
    import sys
    from inventor_helpers import RECORDED
    from test_cad_inventor_source import _send_arm2
    monkeypatch.setenv("SCRIMMAGE_RECENT", str(tmp_path / "recent.json"))
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("SCRIMMAGE_FOLDERS", str(tmp_path / "folders.json"))
    monkeypatch.setenv("SCRIMMAGE_RUNNING", str(tmp_path / "running"))
    monkeypatch.delenv("SCRIMMAGE_CAD", raising=False)
    folder = tmp_path / "cad" / "arm.scrimmage-inventor"
    shutil.copytree(RECORDED / "arm.scrimmage-inventor", folder)
    srv = Server(folder, cwd=tmp_path)
    ctx = browser.new_context(viewport={"width": 1500, "height": 950})
    try:
        page = ctx.new_page()
        page.set_default_timeout(30000)
        page.goto(srv.url)
        page.wait_for_function(READY)
        title = page.title()
        # the student is in Inventor: the tab is in the background
        page.evaluate("Object.defineProperty(document, 'hidden', {configurable: true, get: () => true})")
        _send_arm2(folder)
        r = subprocess.run([sys.executable, "-m", "scrimmage", "edit", str(folder), "--no-browser"],
                           capture_output=True, text=True, timeout=60, cwd=tmp_path)
        assert r.returncode == 0, r.stdout + r.stderr
        assert "Sent to the Scrimmage already open for arm." in r.stdout
        page.wait_for_function("__scrimmagePart.store.state.pieces.some(p => p.key === 'Arm:2')")
        page.locator("#notices", has_text="New export from Inventor.").wait_for()
        page.wait_for_function("document.title.startsWith('●')")
        assert title in page.title()
        # back on the tab: the title is itself again
        page.evaluate("Object.defineProperty(document, 'hidden', {configurable: true, get: () => false});"
                      "document.dispatchEvent(new Event('visibilitychange'))")
        page.wait_for_function(f"document.title === {title!r}")
        assert len(ctx.pages) == 1          # no second tab
    finally:
        close_context(ctx)
        srv.stop()


def test_test_it_and_the_part_lead_back_to_each_other_in_the_page(part_page):
    """Part -> Test it -> the Part tab -> tweak -> the Test tab: one click each way, no start page, no back button."""
    page, imp = part_page
    tabs = lambda: page.evaluate("[...document.querySelectorAll('.tabs .tab')].filter(b => !b.hidden).map(b => b.id)")
    # before the test is made: the part's Setup and Test, not yet the stand-in's Robot and Drive
    page.wait_for_function("__scrimmage.mode === 'part'")
    # (the robot group is a chooser of robot files until the stand-in exists)
    assert tabs() == ["tab-btn-bench", "tab-btn-part", "tab-btn-setup", "tab-btn-test", "tab-btn-robot", "tab-btn-measure"]
    assert page.get_attribute("#tab-btn-robot", "aria-haspopup") == "dialog"
    page.wait_for_function("__scrimmagePart.store.state.build.state === 'idle'"
                           " && !document.querySelector('#part-test-it').disabled")
    page.click("#part-test-it")
    page.wait_for_function("window.__scrimmageTest && __scrimmageTest.state && __scrimmage.tab === 'test'")
    page.wait_for_selector("#notices .notice:has-text('Nothing on your part moves yet: it has no motor.')")
    assert tabs() == ["tab-btn-bench", "tab-btn-part", "tab-btn-setup", "tab-btn-test", "tab-btn-robot", "tab-btn-drive",
                      "tab-btn-measure"]
    assert page.is_visible("#tab-standin") and page.is_hidden("#back-robot")
    page.click("#tab-btn-part")
    page.wait_for_function("window.__scrimmagePart && __scrimmagePart.store.state && __scrimmage.mode === 'part'")
    assert page.is_hidden("#back-robot")
    assert tabs() == ["tab-btn-bench", "tab-btn-part", "tab-btn-setup", "tab-btn-test", "tab-btn-robot", "tab-btn-drive",
                      "tab-btn-measure"]
    # the part's Setup tab opens the test on its Setup tab
    page.click("#tab-btn-setup")
    page.wait_for_function("window.__scrimmageTest && __scrimmageTest.state && __scrimmage.tab === 'setup'")
    page.click("#tab-btn-part")
    page.wait_for_function("window.__scrimmagePart && __scrimmagePart.store.state && __scrimmage.mode === 'part'")
    page.click("#tab-btn-test")
    page.wait_for_function("window.__scrimmageTest && __scrimmageTest.state && __scrimmage.tab === 'test'")


# -- hiding pieces, and picking a piece from the list ------------------------------------------------------------

def _drawn(page):
    return set(page.evaluate("__scrimmagePart.scene.drawn"))


def test_the_eye_hides_a_piece_or_a_body_and_show_all_brings_them_back(part_page):
    page, imp = part_page
    saved = imp.read_text()
    expect(page.locator("#part-show-all")).to_be_disabled()
    before = page.evaluate(f"__scrimmagePart.screenPos({HOOK!r})")
    assert before
    page.click(f'#part-tree [data-piece="{HOOK}"] .part-eye')
    page.wait_for_function(f"!__scrimmagePart.scene.drawn.includes({HOOK!r})")
    expect(page.locator(f'#part-tree [data-piece="{HOOK}"]')).to_have_class(re.compile(r"\bhidden-piece\b"))
    # the eye doesn't select the piece, and a click where the hook was no longer finds it
    assert _sel(page) == [None, []]
    hit = page.evaluate(f"__scrimmagePart.pickAt({before['x']}, {before['y']})")
    assert not hit or hit["key"] != HOOK
    # a body's eye hides all of its pieces
    page.click('#part-tree [data-body="arm_A"] .part-eye')
    page.wait_for_function(f"!__scrimmagePart.scene.drawn.includes({ARM!r})")
    # Hide hides the selection: here a body
    _pick_body(page, "hook_assy_2")
    page.click("#part-hide")
    page.wait_for_function("!__scrimmagePart.scene.drawn.includes('Climber/hook_assy#2/hook')")
    assert {HOOK, ARM, "Climber/hook_assy#2/hook"}.isdisjoint(_drawn(page))
    assert "Climber/base_plate" in _drawn(page)
    # kept across a reload of the page, but never written to the part
    page.reload()
    page.wait_for_function(READY)
    assert {HOOK, ARM, "Climber/hook_assy#2/hook"}.isdisjoint(_drawn(page))
    page.click("#part-show-all")
    page.wait_for_function(f"__scrimmagePart.scene.drawn.includes({HOOK!r}) && __scrimmagePart.scene.drawn.includes({ARM!r})")
    expect(page.locator("#part-show-all")).to_be_disabled()
    assert not page.locator("#part-tree .hidden-piece").count()
    assert imp.read_text() == saved


def test_a_hinge_axis_can_be_picked_from_the_list(part_page):
    """A pin hidden inside what it holds: a click on its row, while the axis is being picked, picks its center line."""
    page, imp = part_page
    _pick_body(page, "hook_assy")
    _edit(page, lambda: page.select_option("#part-joint-parent", "arm_A"))
    page.select_option("#part-joint-kind", "hinge")
    page.wait_for_selector("#part-pick-hint")
    expect(page.locator("#part-pick-list")).to_be_visible()
    _edit(page, lambda: page.click(f'#part-tree [data-piece="{HOOK}"]'))
    j = _body(page, "hook_assy")["joint"]
    assert j["kind"] == "hinge"
    assert np.allclose(np.abs(j["axis"]), [1, 0, 0], atol=1e-3)
    assert np.allclose(j["anchor"][1:], [0.1, 0.818], atol=2e-3)
    page.wait_for_selector("#part-pick-hint", state="hidden")
    assert _sel(page) == ["body", ["hook_assy"]]      # the row picked; it didn't select the piece


def test_a_piece_with_no_round_face_picked_from_the_list_says_so(part_page):
    page, _ = part_page
    _pick_body(page, "hook_assy")
    page.select_option("#part-joint-kind", "hinge")
    page.wait_for_selector("#part-pick-hint")
    page.click('#part-tree [data-piece="Climber/base_plate"]')
    expect(page.locator("#part-pick-text")).to_contain_text("no round face")
    assert _body(page, "hook_assy")["joint"] is None
    expect(page.locator("#part-pick-hint")).to_be_visible()


def test_a_pin_point_can_be_picked_from_the_list(part_page):
    page, _ = part_page
    _pick_body(page, "hook_assy_2")
    page.click("#part-links summary")
    page.select_option("#part-loop-with", "arm_B")
    page.click("#part-loop-pick")
    page.wait_for_selector("#part-pick-hint")
    expect(page.locator("#part-pick-list")).to_be_visible()
    _edit(page, lambda: page.click('#part-tree [data-piece="Climber/hook_assy#2/hook"]'))
    loops = page.evaluate("__scrimmagePart.store.state.loops")
    assert [(x["body1"], x["body2"]) for x in loops] == [("hook_assy_2", "arm_B")]
    assert np.allclose(loops[0]["point"], [0.24, 0.1, 0.818], atol=2e-3)     # the hook's center line, in CAD meters


def test_a_flat_pick_takes_no_piece_from_the_list(part_page):
    page, _ = part_page
    _pick_body(page, "base_plate")
    page.click("#part-add-mount")
    page.wait_for_selector("#part-pick-hint")
    expect(page.locator("#part-pick-list")).to_be_hidden()


def test_a_click_on_the_pick_hint_words_reaches_the_view(part_page):
    page, _ = part_page
    _pick_body(page, "hook_assy")
    page.select_option("#part-joint-kind", "hinge")
    page.wait_for_selector("#part-pick-hint")
    box = page.locator("#part-pick-text").bounding_box()
    hit = page.evaluate(f"document.elementFromPoint({box['x'] + 5}, {box['y'] + box['height'] / 2}).tagName")
    assert hit == "CANVAS"
    expect(page.locator("#part-pick-cancel")).to_be_enabled()
    page.click("#part-pick-cancel")
    page.wait_for_selector("#part-pick-hint", state="hidden")


def test_the_part_tab_marks_a_body_as_a_bumper(part_page):
    """'It's a bumper' (Touching things) writes bumper = true to the body in the import file, and the build makes its
    pieces bumper geoms in part.toml: a visual mesh of their own and, with no collision set, a simple box. Unticked,
    the key is gone again."""
    page, imp = part_page
    page.wait_for_function("__scrimmagePart.store.state.build.state === 'idle'")
    _pick_body(page, "arm_A")
    box = page.locator("#part-bumper")
    assert box.get_attribute("type") == "checkbox" and not box.is_checked()
    _edit(page, lambda: box.check())
    assert _body(page, "arm_A")["bumper"] is True
    assert tomllib.loads(imp.read_text())["bodies"]["arm_A"]["bumper"] is True
    page.wait_for_function("__scrimmagePart.store.state.build.state === 'idle'", timeout=60000)
    geoms = tomllib.loads((imp.parent / "climber" / "part.toml").read_text())["body"][0]["geom"]
    assert {"mesh": "meshes/arm_A_bumper.obj", "collide": False, "bumper": True} in geoms
    assert [g for g in geoms if g.get("bumper") and "box" in g]
    expect(page.locator('[data-field="bumper"] .hint')).to_contain_text("touches things as a simple box")
    _edit(page, lambda: page.locator("#part-bumper").uncheck())
    assert "bumper" not in tomllib.loads(imp.read_text())["bodies"]["arm_A"]


def test_the_part_tab_marks_a_body_as_the_frame(part_page):
    """'It's the frame' (Touching things) writes frame = true to the body in the import file, and the build makes its
    collision frame geoms in part.toml (with no collision set, a simple box), which inspection measures the frame
    perimeter by. A bumper can't be the frame: while one box is ticked the other is grayed out and says why. Undo takes
    the mark back."""
    page, imp = part_page
    page.wait_for_function("__scrimmagePart.store.state.build.state === 'idle'")
    _pick_body(page, "arm_A")
    box = page.locator("#part-frame")
    assert box.get_attribute("type") == "checkbox" and not box.is_checked()
    _edit(page, lambda: box.check())
    assert _body(page, "arm_A")["frame"] is True
    assert tomllib.loads(imp.read_text())["bodies"]["arm_A"]["frame"] is True
    page.wait_for_function("__scrimmagePart.store.state.build.state === 'idle'", timeout=60000)
    geoms = tomllib.loads((imp.parent / "climber" / "part.toml").read_text())["body"][0]["geom"]
    assert [g for g in geoms if g.get("frame") and "box" in g]
    expect(page.locator('[data-field="frame"] .hint')).to_contain_text("touches things as a simple box")
    # the frame isn't a bumper: It's a bumper is grayed out and says why
    expect(page.locator("#part-bumper")).to_be_disabled()
    expect(page.locator('[data-field="bumper"] .hint')).to_contain_text("isn't part of the frame")
    with page.expect_response(lambda r: r.url.split("?")[0].endswith("/api/part/undo")):
        page.click("#undo")
    page.wait_for_function("!__scrimmagePart.store.state.bodies.find(b => b.name === 'arm_A').frame")
    assert "frame" not in tomllib.loads(imp.read_text())["bodies"]["arm_A"]
    expect(page.locator("#part-frame")).not_to_be_checked()
    expect(page.locator("#part-bumper")).to_be_enabled()
    # and a bumper can't be the frame
    _edit(page, lambda: page.locator("#part-bumper").check())
    expect(page.locator("#part-frame")).to_be_disabled()
    expect(page.locator('[data-field="frame"] .hint')).to_contain_text("isn't part of the frame")


def test_the_part_tab_sets_a_wheel_as_a_drive_wheel_or_not(part_page):
    """A body set to touch things as a wheel gets Drive wheel (tread) under Touching things: Automatic first, saying
    what the floor makes of it (the hook, up at the top of the climber, doesn't touch the floor: not a drive wheel).
    Yes writes tread = true to the body in the import file, and the build makes its cylinder a tread in part.toml; Undo
    takes it back to Automatic. A body that isn't a wheel has no such choice."""
    page, imp = part_page
    page.wait_for_function("__scrimmagePart.store.state.build.state === 'idle'")
    _pick_body(page, "hook_assy_2")
    assert page.locator("#part-tread").count() == 0
    page.select_option("#part-joint-kind", "hinge")
    _edit(page, lambda: page.click("#part-snap-x"))
    _edit(page, lambda: page.select_option("#part-collision", "wheel"))
    page.wait_for_function("__scrimmagePart.store.state.bodies.find(b => b.name === 'hook_assy_2').tread_auto === false",
                           timeout=60000)
    sel = page.locator("#part-tread")
    expect(sel).to_have_value("auto")
    expect(sel.locator("option[value=auto]")).to_contain_text("Automatic: no")
    expect(page.locator('[data-field="tread"] .hint')).to_contain_text("doesn't rest on the floor")
    _edit(page, lambda: page.select_option("#part-tread", "yes"))
    assert _body(page, "hook_assy_2")["tread"] is True
    assert tomllib.loads(imp.read_text())["bodies"]["hook_assy_2"]["tread"] is True
    page.wait_for_function("__scrimmagePart.store.state.build.state === 'idle'", timeout=60000)
    text = _wait_file(lambda: next(iter(sorted(imp.parent.glob("*/part.toml"))), None), lambda t: "tread = true" in t)
    body = next(b for b in tomllib.loads(text)["body"] if b["name"] == "hook_assy_2")
    assert [g.get("tread") for g in body["geom"] if "cylinder" in g] == [True]
    expect(page.locator('[data-field="tread"] .hint')).to_contain_text("tread contact")
    with page.expect_response(lambda r: r.url.split("?")[0].endswith("/api/part/undo")):
        page.click("#undo")
    page.wait_for_function("__scrimmagePart.store.state.bodies.find(b => b.name === 'hook_assy_2').tread == null")
    assert "tread" not in tomllib.loads(imp.read_text())["bodies"]["hook_assy_2"]
    expect(page.locator("#part-tread")).to_have_value("auto")
    _edit(page, lambda: page.select_option("#part-tread", "no"))
    assert tomllib.loads(imp.read_text())["bodies"]["hook_assy_2"]["tread"] is False
