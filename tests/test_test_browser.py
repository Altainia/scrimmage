"""Browser tests of the Test tab's block editor (`scrimmage edit t.test.toml`), headless Chromium through Playwright.

The fixtures (Chromium lookup, the Server helper) live in tests/test_assembler_browser.py. The robot is the stand-in
box with the stock arm (motor and joint arm.pivot), as in tests/test_test_server.py.
"""
import json
import re
import shutil
import tomllib
from pathlib import Path

import pytest
from playwright.sync_api import expect

from scrimmage.assembler.templates import new_config
from browser_harness import page_units, close_context
from test_assembler_browser import CONTRAST_JS, Server, browser  # noqa: F401  (fixtures)

pytestmark = pytest.mark.browser

ARM = """
[[part]]
name = "arm"
stock = "arm"
attach = "drive.top"
ids = { pivot = "PWM:2" }
"""
SPIN = """
[[block]]
do = "spin"
motor = "arm.pivot"
volts = 2.0

[[block]]
do = "wait"
seconds = 0.5
"""
# every kind of block and condition, with the settings that have no box of their own
VIEW = """(() => { const m = __scrimmageTest.workspace.getMetricsManager(); const v = m.getViewMetrics(),
  c = m.getContentMetrics(); return {vl: v.left, vt: v.top, vw: v.width, vh: v.height, cl: c.left, ct: c.top,
  cw: c.width, ch: c.height}; })()"""


def _tab(page, name):
    page.evaluate("(n) => import('/app.js').then((app) => app.setTab(n))", name)
    page.wait_for_function("(n) => __scrimmage.tab === n", arg=name)


def test_the_blocks_start_centered_or_top_left_and_keep_their_place_across_tabs_and_reloads(test_page):
    # a test that fits: centered
    page, _ = test_page()
    v = page.evaluate(VIEW)
    assert v["cw"] < v["vw"] and v["ch"] < v["vh"]
    assert abs(v["vl"] + v["vw"] / 2 - (v["cl"] + v["cw"] / 2)) < 2
    assert abs(v["vt"] + v["vh"] / 2 - (v["ct"] + v["ch"] / 2)) < 2

    # a test too big for the view, first shown after another tab (the tab was hidden while the blocks were loaded):
    # its top-left corner is 16 px in
    page, _ = test_page(blocks=EVERYTHING, viewport=(1366, 768))
    page.evaluate("sessionStorage.clear(); location.hash = location.hash.replace(/^#\\w+/, '#robot'); location.reload()")
    page.wait_for_function(READY)
    assert page.evaluate("__scrimmage.tab") == "robot"
    _tab(page, "test")
    v = page.evaluate(VIEW)
    assert v["ch"] > v["vh"] and v["cw"] > v["vw"]
    assert abs(v["vt"] - (v["ct"] - 16)) < 2
    assert abs(v["vl"] - (v["cl"] - 16)) < 2

    # where the person leaves it is where it comes back, after another tab and after a reload
    page.evaluate("__scrimmageTest.workspace.scroll(-120, -200)")
    _tab(page, "robot")
    _tab(page, "test")
    v = page.evaluate(VIEW)
    assert (round(v["vl"]), round(v["vt"])) == (120, 200)
    page.reload()
    page.wait_for_function(READY)
    v = page.evaluate(VIEW)
    assert (round(v["vl"]), round(v["vt"])) == (120, 200)


def test_a_test_a_little_too_wide_for_a_laptop_screen_is_shown_smaller_so_no_block_is_cut_off(test_page, tmp_path):
    # the speaker example's expect block was cut off at its right edge at 1366 x 768: the blocks are shown smaller to
    # fit the width (the palette shrinks with them), and its top-left corner is VIEW_INSET px in
    ex = tmp_path / "speaker"
    shutil.copytree(Path(__file__).resolve().parents[1] / "examples" / "blocks" / "speaker", ex)
    page, _ = test_page(path=ex / "subwoofer.test.toml", viewport=(1366, 768))
    v = page.evaluate(VIEW)
    scale = page.evaluate("__scrimmageTest.workspace.scale")
    assert 0.75 <= scale < 1
    assert v["cl"] - v["vl"] >= 15 and v["vl"] + v["vw"] - (v["cl"] + v["cw"]) >= 15
    # a tall test is not shrunk for its height: it scrolls
    page, _ = test_page(blocks=SPIN * 12, viewport=(1366, 768))
    assert page.evaluate("__scrimmageTest.workspace.scale") == 1
    # it is not shrunk below 0.75: a far too wide test scrolls sideways from its left edge
    page, _ = test_page(blocks=EVERYTHING, viewport=(1366, 768))
    v = page.evaluate(VIEW)
    assert page.evaluate("__scrimmageTest.workspace.scale") == 0.75
    assert v["cw"] > v["vw"] and abs(v["vl"] - (v["cl"] - 16)) < 2


EVERYTHING = """
[[block]]
do = "move"
joint = "arm.pivot"
to = 30.0
unit = "deg"
timeout = 3.0

[[block]]
do = "drive"
distance = 0.3
volts = 5.0
timeout = 4.0

[[block]]
do = "drive"
seconds = 1.5

[[block]]
do = "stop"
motor = "all"

[[block]]
do = "wait_until"
until = { tilt = { below = 10.0 } }
timeout = 2.0

[[block]]
do = "repeat"
times = 2

  [[block.body]]
  do = "spin"
  motor = "arm.pivot"
  volts = -3.0

  [[block.body]]
  do = "repeat"
  until = { joint = { name = "arm.pivot", above = 40.0, unit = "deg" } }
  max = 5

    [[block.body.body]]
    do = "wait"
    seconds = 0.1

[[block]]
do = "expect"
that = { touch = { robot = "arm.pivot_link", field = "floor" } }
throughout = false

[[block]]
do = "expect"
that = { piece_in = { body = "drive.chassis", piece = "any" } }
throughout = true

[[block]]
do = "wait_until"
until = { hanging_from = "next bar" }

[[block]]
do = "wait_until"
until = { level = "high" }

[[block]]
do = "expect"
that = { held = { piece = "any", by = "drive.chassis" } }

[[block]]
do = "wait_until"
until = { rests_on = { piece = "ball.0", on = "branch_l2" } }
timeout = 4.0

[[block]]
do = "expect"
that = { seated = { piece = "any", on = "branch_l3", at_least_in = 2.5 } }

[[block]]
do = "expect"
that = { rests_on = { piece = "any", on = "a piece" } }

[[block]]
do = "drive"
distance = 0.5
direction = "left"
volts = 4.0

[[block]]
do = "drive"
seconds = 1.0
direction = "back"

[[block]]
do = "drive"
distance = 0.2
direction = "forward"

[[block]]
do = "turn"
degrees = 90.0
volts = 3.0
timeout = 2.0

[[block]]
do = "turn"
degrees = -45.0

[[block]]
do = "start_feeding"
station = "feeder"

[[block]]
do = "feed_one"
station = "feeder"
timeout = 4.0

[[block]]
do = "stop_feeding"
station = "feeder"

[[block]]
do = "wait_until"
until = { in_hopper = { at_least = 5 } }
timeout = 20.0

[[block]]
do = "expect"
that = { in_hopper = { at_most = 2 } }

[[block]]
do = "wait_until"
until = { station_empty = "feeder" }

[[block]]
do = "expect"
that = { made_it_in = { at_least = 80.0 } }
"""
MISSING = """
[[block]]
do = "wait"
seconds = 0.2

[[block]]
do = "move"
joint = "arm.crank"
to = 40.0
unit = "deg"
"""
READY = ("window.__scrimmageTest && __scrimmageTest.state && __scrimmageTest.workspace"
         " && __scrimmageTest.workspace.getAllBlocks(false).length > 0")


def _write(folder, blocks):
    (folder / "robot.toml").write_text(new_config("standin") + ARM, encoding="utf-8")
    path = folder / "t.test.toml"
    path.write_text(f'[test]\nrobot = "robot.toml"\n{blocks}', encoding="utf-8")
    return path


@pytest.fixture
def test_page(browser, tmp_path, monkeypatch):
    """open(blocks, scheme="light", viewport=(1500, 950), path=None) -> (page, the test file: `path`, else one with
    `blocks` on the stand-in with the arm); everything is torn down afterwards."""
    monkeypatch.setenv("SCRIMMAGE_SKIP_JAVA", "1")
    monkeypatch.setenv("SCRIMMAGE_RECENT", str(tmp_path / "recent.json"))
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("SCRIMMAGE_FOLDERS", str(tmp_path / "folders.json"))
    servers, contexts, logs = [], [], []

    def open_(blocks=SPIN, scheme="light", viewport=(1500, 950), path=None):
        path = path or _write(tmp_path, blocks)
        srv = Server(path, cwd=tmp_path)
        servers.append(srv)
        ctx = browser.new_context(viewport={"width": viewport[0], "height": viewport[1]}, color_scheme=scheme)
        contexts.append(ctx)
        page = ctx.new_page()
        page.set_default_timeout(30000)
        page.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
        page.on("console", lambda m: logs.append(f"console.{m.type}: {m.text}")
                if m.type in ("error", "warning") and "status of 4" not in m.text else None)
        page.goto(srv.url)
        page.wait_for_function(READY)
        return page, path

    yield open_
    for c in contexts:
        close_context(c)
    for s in servers:
        s.stop()
    assert not logs, f"browser errors: {logs}"


def _types(page):
    return page.evaluate("__scrimmageTest.workspace.getTopBlocks(true)[0].getDescendants(true).map(b => b.type)")


def _file_blocks(path):
    return tomllib.loads(path.read_text(encoding="utf-8")).get("block", [])


def test_the_test_tab_opens_on_the_test_and_shows_its_blocks(test_page):
    page, _ = test_page()
    assert page.evaluate("__scrimmage.tab") == "test"
    assert page.locator("#tab-btn-test").is_visible()
    assert _types(page) == ["spin", "wait"]
    text = page.inner_text("#test-blockly")
    assert "spin" in text and "arm.pivot" in text and "wait" in text
    assert page.evaluate("__scrimmageTest.toJSON()") == page.evaluate("__scrimmageTest.state.test")
    assert page.inner_text("#test-saved") == "✓ All changes saved"
    assert page.is_enabled("#test-run")
    assert page.inner_text("#file-path").startswith("t.test.toml")


def test_every_kind_of_block_round_trips_exactly(test_page):
    page, _ = test_page(EVERYTHING)
    st = page.evaluate("__scrimmageTest.state.test")
    assert len(st["blocks"]) == 26
    assert page.evaluate("__scrimmageTest.toJSON()") == st
    # the condition blocks sit in their sockets
    types = page.evaluate("__scrimmageTest.workspace.getAllBlocks(false).map(b => b.type)")
    for kind in ("cond_tilt", "cond_joint", "cond_touch", "cond_piece_in", "cond_hanging_from", "cond_level",
                 "cond_in_hopper", "cond_station_empty", "cond_made_it_in", "cond_held", "cond_rests_on",
                 "cond_seated"):
        assert kind in types, kind


def test_an_old_tank_drive_block_gains_no_direction_on_a_round_trip(test_page):
    """A drive block written before directions existed has none; loading it into the editor and reading it back
    must not add a forward."""
    page, _ = test_page("""
[[block]]
do = "drive"
distance = 0.5

[[block]]
do = "drive"
seconds = 1.0
""")
    st = page.evaluate("__scrimmageTest.toJSON()")
    assert [b["do"] for b in st["blocks"]] == ["drive", "drive"]
    assert all("direction" not in b for b in st["blocks"])
    assert st == page.evaluate("__scrimmageTest.state.test")


def _flyout_types(page):
    return page.evaluate("__scrimmageTest.workspace.getFlyout().getWorkspace().getTopBlocks(true).map(b => b.type)")


def test_the_station_blocks_show_on_a_station_field_only(test_page):
    page, path = test_page()
    assert "start_feeding" not in _flyout_types(page)
    robot = path.parent / "robot.toml"
    base = robot.read_text(encoding="utf-8")
    robot.write_text(base + '\n[range]\nfile = "station"\nstart = "at_station"\n', encoding="utf-8")
    page.wait_for_function("__scrimmageTest.state?.palette?.stations.includes('feeder')")
    types = _flyout_types(page)
    for t in ("start_feeding", "stop_feeding", "feed_one", "cond_station_empty", "turn", "cond_in_hopper",
              "cond_made_it_in"):
        assert t in types, t
    robot.write_text(base + '\n[range]\nfile = "ladder"\nstart = "below"\n', encoding="utf-8")
    page.wait_for_function("__scrimmageTest.state?.palette?.stations.length === 0")
    types = _flyout_types(page)
    assert "start_feeding" not in types and "cond_station_empty" not in types
    assert "cond_in_hopper" in types and "cond_made_it_in" in types


def test_seated_shows_on_a_field_with_rods_only(test_page):
    page, path = test_page()
    robot = path.parent / "robot.toml"
    base = robot.read_text(encoding="utf-8")
    robot.write_text(base + '\n[range]\nfile = "reef"\nstart = "facing_coral"\n', encoding="utf-8")
    page.wait_for_function("__scrimmageTest.state.palette && __scrimmageTest.state.palette.rods.length > 0")
    types = _flyout_types(page)
    assert "cond_seated" in types and "cond_rests_on" in types and "cond_held" in types
    # a piece reads as its kind and number, never its body's name
    labels = page.evaluate("""(() => {
      const fl = __scrimmageTest.workspace.getFlyout().getWorkspace();
      return fl.getTopBlocks(true).find(b => b.type === 'cond_held').getField('PIECE').getOptions(false).map(o => o[0]);
    })()""")
    assert labels[0] == "any piece" and all(l.startswith("coral ") for l in labels[1:]) and len(labels) > 1, labels
    robot.write_text(base + '\n[range]\nfile = "ladder"\nstart = "below"\n', encoding="utf-8")
    page.wait_for_function("__scrimmageTest.state.palette && __scrimmageTest.state.palette.rods.length === 0")
    assert "cond_seated" not in _flyout_types(page)


def test_the_piece_picker_names_more_than_ten_pieces_as_the_sentences_do(test_page, tmp_path):
    """12 floor pieces: the picker's "ball.10" reads "ball 10" (not its place in the name-sorted list), and on a mixed
    field "coral 10"; the touch picker's pieces read the same."""
    from test_blocks_palette import _many_pieces_field
    page, path = test_page()
    robot = path.parent / "robot.toml"
    base = robot.read_text(encoding="utf-8")
    js = """([type, name]) => {
      const fl = __scrimmageTest.workspace.getFlyout().getWorkspace();
      const f = fl.getTopBlocks(true).find(b => b.type === type).getField(name);
      return Object.fromEntries(f.getOptions(false).map(o => [o[1], o[0]]));
    }"""
    for kinds, want in ((False, "ball"), (True, "coral")):
        field = _many_pieces_field(tmp_path, kinds)
        robot.write_text(base + f'\n[range]\nfile = "{field.name}"\nstart = "here"\n', encoding="utf-8")
        page.wait_for_function(f"__scrimmageTest.state.palette && __scrimmageTest.state.palette.pieces.length === 12"
                               f" && __scrimmageTest.state.palette.piece_labels['ball.10'] === '{want} 10'")
        labels = page.evaluate(js, ["cond_held", "PIECE"])
        assert labels["ball.10"] == f"{want} 10" and labels["ball.2"] == f"{want} 2", labels
        assert labels["ball.11"] == f"{want} 11" and labels["any"] == "any piece", labels
        touch = page.evaluate(js, ["cond_touch", "FIELD"])
        assert touch["ball.10"] == f"{want} 10" and touch["ball.2"] == f"{want} 2", touch


def _drive_choices(page):
    return page.evaluate("""(() => {
      const fl = __scrimmageTest.workspace.getFlyout().getWorkspace();
      const b = fl.getTopBlocks(true).find(b => b.type === 'drive');
      return b.getField('DIR').getOptions(false).map(o => o[1]);
    })()""")


def test_drive_offers_left_and_right_on_a_swerve_robot_only(test_page):
    page, path = test_page()
    assert page.evaluate("__scrimmageTest.state.palette.drive_kind") == "tank"
    assert _drive_choices(page) == ["forward", "back"]
    (path.parent / "robot.toml").write_text(new_config("swerve"), encoding="utf-8")
    page.wait_for_function("__scrimmageTest.state?.palette?.drive_kind === 'swerve'")   # (state is null while it reloads)
    assert _drive_choices(page) == ["forward", "back", "left", "right"]


def test_a_wait_dragged_from_the_palette_is_saved(test_page):
    page, path = test_page()
    flyout = page.evaluate("""(() => {
      const fl = __scrimmageTest.workspace.getFlyout().getWorkspace();
      const b = fl.getTopBlocks(true).find(b => b.type === 'wait');
      const r = b.getSvgRoot().getBoundingClientRect();
      return {x: r.left + 8, y: r.top + 8};
    })()""")
    target = page.evaluate("""(() => {
      const ws = __scrimmageTest.workspace;
      const last = ws.getTopBlocks(true)[0].getDescendants(true).at(-1);
      const r = last.getSvgRoot().getBoundingClientRect();
      return {x: r.left + 8, y: r.bottom + 8};
    })()""")
    page.mouse.move(flyout["x"], flyout["y"])
    page.mouse.down()
    for i in range(1, 21):
        page.mouse.move(flyout["x"] + (target["x"] - flyout["x"]) * i / 20,
                        flyout["y"] + (target["y"] - flyout["y"]) * i / 20)
    page.mouse.up()
    page.wait_for_function("__scrimmageTest.workspace.getTopBlocks(true)[0].getDescendants(true).length === 3")
    assert _types(page) == ["spin", "wait", "wait"]
    # type 2 into the new block's seconds box
    box = page.evaluate("""(() => {
      const b = __scrimmageTest.workspace.getTopBlocks(true)[0].getDescendants(true).at(-1);
      const r = b.getField('SECONDS').getSvgRoot().getBoundingClientRect();
      return {x: r.left + r.width / 2, y: r.top + r.height / 2};
    })()""")
    page.mouse.click(box["x"], box["y"])
    page.wait_for_selector(".blocklyHtmlInput")
    page.keyboard.press("Control+A")
    page.keyboard.type("2")
    page.keyboard.press("Enter")
    page.evaluate("__scrimmageTest.saved")
    page.wait_for_function("__scrimmageTest.state.test.blocks.length === 3")
    assert _file_blocks(path)[-1] == {"do": "wait", "seconds": 2.0}
    page.wait_for_function("document.querySelector('#test-saved').textContent === '✓ All changes saved'")


def test_the_motor_picker_lists_the_palettes_motors(test_page):
    page, _ = test_page()
    motors = page.evaluate("__scrimmageTest.state.palette.motors.map(m => m.name)")
    assert "arm.pivot" in motors
    box = page.evaluate("""(() => {
      const b = __scrimmageTest.workspace.getTopBlocks(true)[0];
      const r = b.getField('MOTOR').getSvgRoot().getBoundingClientRect();
      return {x: r.left + r.width / 2, y: r.top + r.height / 2};
    })()""")
    page.mouse.click(box["x"], box["y"])
    page.wait_for_selector(".blocklyDropDownDiv .blocklyMenuItem")
    items = page.locator(".blocklyDropDownDiv .blocklyMenuItem")
    assert [items.nth(i).inner_text().strip() for i in range(items.count())] == motors
    page.keyboard.press("Escape")


def test_a_missing_joint_warns_on_its_block_and_run_is_off(test_page):
    page, _ = test_page(MISSING)
    page.wait_for_function("__scrimmageTest.state.problems.length > 0")
    msg = page.evaluate("__scrimmageTest.state.problems[0]")
    assert msg["place"] == [1] and "arm.crank" in msg["message"]
    warning = page.evaluate("""(() => {
      const b = __scrimmageTest.workspace.getTopBlocks(true)[0].getDescendants(true)[1];
      const icon = b.getIcon(Blockly.icons.IconType.WARNING);
      return icon ? icon.getText() : null;
    })()""")
    assert warning and "arm.crank" in warning
    assert page.evaluate("__scrimmageTest.workspace.getTopBlocks(true)[0].getIcon(Blockly.icons.IconType.WARNING)") is None
    assert "arm.crank" in page.inner_text("#test-problems")
    assert page.is_disabled("#test-run")
    # the name the robot doesn't have is kept, not swapped for one it has
    assert page.evaluate("__scrimmageTest.toJSON().blocks[1].joint") == "arm.crank"


def test_an_empty_condition_socket_is_not_saved_and_blocks_run(test_page):
    page, path = test_page("""
[[block]]
do = "wait_until"
until = { tilt = { below = 10.0 } }
""")
    before = path.read_text(encoding="utf-8")
    page.evaluate("__scrimmageTest.workspace.getTopBlocks(true)[0].getInputTargetBlock('COND').dispose()")
    page.wait_for_function("document.querySelector('#test-saved').textContent.startsWith('Not saved yet')")
    page.evaluate("__scrimmageTest.saved")
    assert path.read_text(encoding="utf-8") == before
    assert page.is_disabled("#test-run")
    assert "Plug a check" in page.inner_text("#test-problems")


def test_a_save_after_an_outside_edit_shows_the_saved_version(test_page):
    page, path = test_page()
    outside = path.read_text(encoding="utf-8").replace("volts = 2.0", "volts = 5.0")
    # the file changes outside, then the page changes a block before it has heard of that
    page.evaluate("""(() => {
      __scrimmageTest.workspace.getTopBlocks(true)[0].getNextBlock().setFieldValue(3, 'SECONDS');
    })()""")
    path.write_text(outside, encoding="utf-8")
    page.wait_for_selector("#notices .notice:has-text('The test changed on disk; showing the saved version.')")
    page.wait_for_function("__scrimmageTest.toJSON().blocks[0].volts === 5")
    assert page.evaluate("__scrimmageTest.toJSON().blocks[1].seconds") == 0.5
    assert _file_blocks(path)[0]["volts"] == 5.0


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_test_tab_meets_wcag_aa(test_page, scheme):
    page, _ = test_page(MISSING + SPIN, scheme)
    page.wait_for_function("__scrimmageTest.state.problems.length > 0")
    page.wait_for_timeout(300)
    dark = page.evaluate(f"({CONTRAST_JS}).lum(getComputedStyle(document.body).backgroundColor) < 0.2")
    assert dark == (scheme == "dark")
    assert page.evaluate(f"({CONTRAST_JS}).blocks(document.body)") > 10   # the block text was checked
    assert page.evaluate(f"({CONTRAST_JS}).check(document.body)") == []
    if scheme == "light":   # the blocks follow the page when the computer switches to dark
        page.emulate_media(color_scheme="dark")
        page.wait_for_function("__scrimmageTest.workspace.getTheme().name === 'scrimmage-dark'")
        assert page.evaluate(f"({CONTRAST_JS}).check(document.body)") == []


def _click_field(page, block_js, field):
    box = page.evaluate(f"""(() => {{
      const r = ({block_js}).getField('{field}').getSvgRoot().getBoundingClientRect();
      return {{x: r.left + r.width / 2, y: r.top + r.height / 2}};
    }})()""")
    page.mouse.click(box["x"], box["y"])


def test_a_save_the_server_refuses_shows_on_its_block_and_nothing_runs(test_page, units):
    """-0.5 m is fine, -0.5 s isn't: the server refuses the save, the drive block says why, and Run stays off (the
    file still holds the last good test, which Run must not run)."""
    units("metric")
    page, path = test_page("""
[[block]]
do = "wait"
seconds = 0.2

[[block]]
do = "drive"
distance = 0.3
""")
    drive = "__scrimmageTest.workspace.getTopBlocks(true)[0].getNextBlock()"
    _click_field(page, drive, "AMOUNT")
    page.wait_for_selector(".blocklyHtmlInput")
    page.keyboard.press("Control+A")
    page.keyboard.type("-0.5")
    page.keyboard.press("Enter")
    page.evaluate("__scrimmageTest.saved")
    page.wait_for_function("__scrimmageTest.state.test.blocks[1].distance === -0.5")
    assert page.is_enabled("#test-run")
    _click_field(page, drive, "WHAT")
    page.click(".blocklyDropDownDiv .blocklyMenuItem:has-text('s')")
    page.wait_for_function("document.querySelector('#test-saved').textContent.startsWith('Not saved')")
    warning = page.evaluate(f"(() => {{ const i = ({drive}).getIcon(Blockly.icons.IconType.WARNING); return i ? i.getText() : null; }})()")
    assert warning and "negative" in warning
    assert "negative" in page.inner_text("#test-problems")
    assert page.is_disabled("#test-run")
    page.evaluate("document.querySelector('#test-run').disabled = false; document.querySelector('#test-run').click()")
    page.wait_for_timeout(1500)
    assert page.evaluate("__scrimmageTest.state.runs") == [] and page.evaluate("__scrimmageTest.state.running") is None
    assert _file_blocks(path)[1] == {"do": "drive", "distance": -0.5}


def test_the_touch_picker_offers_the_fields_surfaces_and_marks_missing_names_by_side(test_page):
    page, _ = test_page("""
[[block]]
do = "wait_until"
until = { touch = { robot = "drive.chassis", field = "carpet" } }

[[block]]
do = "wait_until"
until = { touch = { robot = "arm.gone", field = "nowhere" } }
""")
    targets = page.evaluate("__scrimmageTest.state.palette.targets")
    assert "carpet" in targets and "wall_left" in targets
    opts = page.evaluate("""(() => {
      const [a, b] = __scrimmageTest.workspace.getTopBlocks(true)[0].getDescendants(true).filter(x => x.type === 'cond_touch');
      const labels = (blk, f) => blk.getField(f).getOptions(false).map(o => o[0]);
      return {field: labels(a, 'FIELD'), robot: labels(b, 'ROBOT'), missingField: labels(b, 'FIELD')};
    })()""")
    assert "carpet" in opts["field"] and "wall_left" in opts["field"]
    assert not [o for o in opts["field"] if "not on" in o and "nowhere" not in o]
    assert "arm.gone (not on the robot)" in opts["robot"]
    assert "nowhere (not on the field)" in opts["missingField"]
    # nothing is wrong with touching the carpet: only the second block has problems
    page.wait_for_function("__scrimmageTest.state.problems.length > 0")
    assert {tuple(p["place"]) for p in page.evaluate("__scrimmageTest.state.problems")} == {(1,)}


def test_the_status_bar_counts_every_block_of_the_test(test_page):
    page, _ = test_page(EVERYTHING)
    page.wait_for_function("document.querySelector('#test-count').textContent === '29 blocks in the test'")


def test_dragging_a_test_apart_keeps_the_first_block_and_a_reload_says_what_it_left_out(test_page):
    page, path = test_page(SPIN + """
[[block]]
do = "wait"
seconds = 0.7
""")
    # the two blocks under the first, pulled off together: the bigger stack, but not the test
    page.evaluate("""(() => {
      const second = __scrimmageTest.workspace.getTopBlocks(true)[0].getNextBlock();
      second.unplug(false);
      second.moveBy(0, 200);
    })()""")
    page.wait_for_function("__scrimmageTest.state.test.blocks.length === 1")
    assert page.evaluate("__scrimmageTest.toJSON().blocks") == [{"do": "spin", "motor": "arm.pivot", "volts": 2}]
    assert _file_blocks(path) == [{"do": "spin", "motor": "arm.pivot", "volts": 2.0}]
    assert page.is_disabled("#test-run")
    assert "joined to the test" in page.inner_text("#test-problems")
    # an outside edit reloads the test: the loose blocks go, and the page says so
    path.write_text(path.read_text(encoding="utf-8").replace("volts = 2.0", "volts = 4.0"), encoding="utf-8")
    page.wait_for_selector("#notices .notice:has-text('Blocks not joined to your test were left out: wait 0.5 s')")
    page.wait_for_function("__scrimmageTest.workspace.getTopBlocks(false).length === 1")
    assert page.is_enabled("#test-run")


# -- the run panel: replay, chart and compare ------------------------------------------------------------------------

POSES = "__scrimmageTest.replay.view.groups.map(g => [...g.position.toArray(), ...g.quaternion.toArray()])"


def _sentence(s):
    return s[0].upper() + s[1:] + ("" if s[-1] in ".!?" else ".")


def _run(page, run_id):
    page.click("#tab-btn-test")      # Run is on the Test tab (Setup is a tab of its own)
    page.wait_for_function("!document.querySelector('#test-run').disabled")
    page.click("#test-run")
    page.wait_for_function(f"__scrimmageTest.replay.runId === {run_id!r} && __scrimmageTest.state.running === null")
    return page.evaluate("__scrimmageTest.state.runs[0]")


def _moved(a, b):
    return max(abs(x - y) for ga, gb in zip(a, b) for x, y in zip(ga, gb))


def test_a_run_shows_its_outcome_and_a_replay_that_plays_and_scrubs(test_page):
    page, _ = test_page()
    # before the first run, one line says what to do
    page.wait_for_selector("#test-run-empty", state="visible")
    assert page.inner_text("#test-run-empty") == "Press Run to try your test. The replay and chart show up here."
    run = _run(page, "001")
    assert page.is_hidden("#test-run-empty")
    assert run["status"] == "finished"
    assert page.inner_text("#test-result-title") == "Run 1 · finished"
    assert run["outcome"] == "finished" and page.inner_text("#test-outcome") == "Every block played."
    assert page.evaluate("__scrimmageTest.replay.playing") is False
    start = page.evaluate(POSES)
    t0 = page.evaluate("__scrimmageTest.replay.time")
    assert float(page.input_value("#test-scrub")) == pytest.approx(t0)
    page.select_option("#test-speed", "0.25")
    page.click("#test-play")
    page.wait_for_function("__scrimmageTest.replay.playing"
                           f" && Number(document.querySelector('#test-scrub').value) > {t0} + 0.02")
    page.click("#test-play")
    assert page.evaluate("__scrimmageTest.replay.playing") is False
    # drag the scrubber to its end: the arm has swung, so a mover is drawn somewhere else
    box = page.locator("#test-scrub").bounding_box()
    y = box["y"] + box["height"] / 2
    page.mouse.move(box["x"] + 4, y)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] / 2, y, steps=5)
    page.mouse.move(box["x"] + box["width"] + 20, y, steps=5)
    page.mouse.up()
    t_end = page.evaluate("Number(document.querySelector('#test-scrub').max)")
    assert t_end > t0 + 0.4
    assert page.evaluate("__scrimmageTest.replay.time") == pytest.approx(t_end)
    assert page.inner_text("#test-time") == f"{t_end:.1f} s of {t_end:.1f} s"
    assert _moved(start, page.evaluate(POSES)) > 1e-3
    # the runs list has it, with its outcome
    assert page.locator("#test-runs .test-run-item").count() == 1
    assert "Run 1" in page.inner_text("#test-runs") and "Every block played." in page.inner_text("#test-runs")


def test_a_chart_name_the_run_has_no_signal_for_gets_a_note(test_page):
    """B1: a name in the test's chart the run has no signal for isn't dropped without a word: the chart says so, and
    the test's hints say so before a run."""
    page, _ = test_page('chart = ["arm.pivot", "arm.lift"]\n' + SPIN)
    page.wait_for_selector("#test-hints-wrap:not([hidden])")
    assert 'no signal called "arm.lift"' in page.inner_text("#test-hints")
    assert page.is_enabled("#test-run")
    _run(page, "001")
    assert page.evaluate("__scrimmageTest.replay.chart.signals") == ["arm.pivot"]
    page.wait_for_selector("#test-chart-key .test-chart-missing")
    assert page.inner_text("#test-chart-key .test-chart-missing") == "This run has no signal called arm.lift"


def test_a_second_run_is_charted_against_the_first(test_page):
    page, _ = test_page()
    _run(page, "001")
    chart = page.evaluate("__scrimmageTest.replay.chart")
    assert (chart["signals"], chart["runs"]) == (["tilt", "arm.pivot"], ["001", None])
    _run(page, "002")
    page.wait_for_function("__scrimmageTest.replay.chart.runs[1] === '001'")
    chart = page.evaluate("__scrimmageTest.replay.chart")
    assert (chart["signals"], chart["runs"]) == (["tilt", "arm.pivot"], ["002", "001"])
    plots = "[...document.querySelectorAll('#test-chart canvas')].map(c => [c.dataset.signal, c.dataset.series])"
    assert page.evaluate(plots) == [["tilt", "2"], ["arm.pivot", "2"]]
    assert page.inner_text("#test-chart-key").replace("\n", " ").split() == ["Run", "2", "Run", "1", "(faded)"]
    assert page.input_value("#test-compare") == "001"
    # the two runs' outcomes, next to the chart
    assert page.inner_text("#test-chart-outcomes").splitlines() == ["Run 2 · finished: Every block played.",
                                                                    "Run 1 · finished: Every block played."]
    # the signal picker adds the arm's current
    page.click("#test-signals [data-signal='arm.pivot.current']")
    assert page.evaluate("__scrimmageTest.replay.chart.signals") == ["tilt", "arm.pivot", "arm.pivot.current"]
    assert page.locator("#test-chart canvas").count() == 3
    # compare with nothing: one line each
    page.select_option("#test-compare", "")
    page.wait_for_function("__scrimmageTest.replay.chart.runs[1] === null")
    assert page.evaluate("[...document.querySelectorAll('#test-chart canvas')].every(c => c.dataset.series === '1')")
    assert page.is_hidden("#test-chart-outcomes")
    # the newest first; clicking the older run shows it, compared with nothing older
    items = page.locator("#test-runs .test-run-item")
    assert [items.nth(i).get_attribute("data-run") for i in range(items.count())] == ["002", "001"]
    items.nth(1).click()
    page.wait_for_function("__scrimmageTest.replay.runId === '001'")
    assert page.inner_text("#test-result-title") == "Run 1 · finished"
    assert items.nth(1).get_attribute("aria-current") == "true"
    # a click on a plot moves the replay there
    box = page.locator("#test-chart canvas").first.bounding_box()
    page.mouse.click(box["x"] + box["width"] - 9, box["y"] + 20)
    assert page.evaluate("__scrimmageTest.replay.time") == pytest.approx(
        page.evaluate("Number(document.querySelector('#test-scrub').max)"), abs=0.05)


def test_a_timeout_the_tab_cant_edit_is_named_in_full(test_page):
    """A wait's timeout has no box on the block: the outcome sentence names the block in full, and a note says where
    the timeout is set."""
    page, _ = test_page("""
[[block]]
do = "wait_until"
until = { tilt = { above = 45.0 } }
timeout = 0.3
""")
    run = _run(page, "001")
    assert run["status"] == "timed out" and "(block 1)" in run["outcome"], run
    assert page.inner_text("#test-result-title") == "Run 1 · timed out"
    assert page.inner_text("#test-outcome") == _sentence(run["outcome"])
    assert page.is_visible("#test-outcome-note") and "timeout" in page.inner_text("#test-outcome-note")
    assert _sentence(run["outcome"]) in page.inner_text("#test-runs")


def test_stop_ends_the_run_and_the_list_says_it_was_stopped(test_page):
    page, _ = test_page("""
[[block]]
do = "wait"
seconds = 30.0
""")
    page.click("#test-run")
    page.wait_for_selector("#test-stop:not([hidden])")
    page.wait_for_function("(__scrimmageTest.state.running || {}).progress > 0")
    page.click("#test-stop")
    page.wait_for_function("__scrimmageTest.replay.runId === '001'")
    assert page.is_hidden("#test-stop")
    assert page.inner_text("#test-result-title") == "Run 1 · stopped"
    assert page.inner_text("#test-outcome").startswith("You stopped the run at")
    assert "stopped" in page.inner_text("#test-runs .test-run-item")


WEDGE_EXTENTS = """(() => {
  const out = [];
  for (const g of __scrimmageTest.replay.view.groups) g.traverse((o) => {
    if (!o.isMesh || o.geometry.type !== 'BufferGeometry') return;
    o.geometry.computeBoundingBox();
    const b = o.geometry.boundingBox;
    out.push(Math.max(b.max.x - b.min.x, b.max.y - b.min.y, b.max.z - b.min.z));
  });
  return out;
})()"""


def test_an_old_run_replays_its_own_geometry_after_the_part_changes(test_page, tmp_path):
    """Review Focus 5: the part's mesh and its config replaced (Import again) between two runs; the first run still
    draws its own robot, and the second draws the new one."""
    import os

    from test_test_server import write_wedge
    page, _ = test_page()
    robot = tmp_path / "robot.toml"
    write_wedge(tmp_path / "wedge", 0.1)
    robot.write_text(robot.read_text(encoding="utf-8")
                     + '\n[[part]]\nname = "w"\npath = "wedge"\nattach = "drive.top"\n', encoding="utf-8")
    page.wait_for_function("__scrimmageTest.state?.palette?.parts.includes('w')")
    _run(page, "001")
    old = min(page.evaluate(WEDGE_EXTENTS))
    write_wedge(tmp_path / "wedge", 0.2, mass=2.0)
    stl = tmp_path / "wedge" / "wedge.stl"
    st = stl.stat()                  # Import again comes seconds later, not within MuJoCo's one-second mesh cache
    os.utime(stl, (st.st_atime + 5, st.st_mtime + 5))
    _run(page, "002")
    new = min(page.evaluate(WEDGE_EXTENTS))
    assert new == pytest.approx(2 * old, rel=1e-3)
    page.click("#test-runs [data-run='001']")
    page.wait_for_function("__scrimmageTest.replay.runId === '001'")
    assert min(page.evaluate(WEDGE_EXTENTS)) == pytest.approx(old, rel=1e-3)
    assert page.inner_text("#test-result-title") == "Run 1 · finished"


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_run_panel_meets_wcag_aa(test_page, scheme):
    page, _ = test_page(SPIN + """
[[block]]
do = "expect"
that = { tilt = { below = 20.0 } }
""", scheme)
    _run(page, "001")
    _run(page, "002")
    page.wait_for_function("__scrimmageTest.replay.chart.runs[1] === '001'")
    page.click("#test-signals [data-signal='arm.pivot.current']")
    assert page.is_visible("#test-checks li")
    assert page.evaluate(f"({CONTRAST_JS}).check(document.querySelector('#test-run-col'))") == []


def _hex_ratio(a, b):
    def lum(h):
        h = h.strip().lstrip("#")
        c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    x, y = lum(a), lum(b)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_charts_lines_are_3_to_1_on_its_background(test_page, scheme):
    """WCAG 1.4.11 for the plotted lines (canvas pixels the DOM check can't see): the colors the chart draws with,
    the compared run's faded line included, against the plot's background."""
    page, _ = test_page(SPIN, scheme)
    _run(page, "001")
    colors = page.evaluate("__scrimmageTest.replay.chart.colors")
    assert _hex_ratio(colors["compare"], colors["bg"]) >= 3, colors
    assert _hex_ratio(colors["run"], colors["bg"]) >= 3, colors


def test_a_run_that_cant_load_shows_the_error_in_its_place(test_page, tmp_path):
    page, _ = test_page()
    _run(page, "001")
    _run(page, "002")
    motion = tmp_path / "t-runs" / "001" / "motion.bin"
    motion.write_bytes(motion.read_bytes()[:-10])
    page.click("#test-runs [data-run='001']")
    page.wait_for_selector("#test-load-error:not([hidden])")
    assert page.inner_text("#test-load-error") == "Couldn't load Run 1: this run's replay file is damaged; run the test again"
    assert page.is_hidden("#test-results") and page.evaluate("__scrimmageTest.replay.runId") is None
    assert page.get_attribute("#test-runs button[data-run='001']", "aria-current") == "true"
    page.click("#test-runs [data-run='002']")
    page.wait_for_function("__scrimmageTest.replay.runId === '002'")
    assert page.is_hidden("#test-load-error") and page.is_visible("#test-results")
    # the first run the page loads can't load either: the error still shows
    motion = tmp_path / "t-runs" / "002" / "motion.bin"
    motion.write_bytes(b"nope")
    page.reload()
    page.wait_for_selector("#test-load-error:not([hidden])")
    assert "Run 2" in page.inner_text("#test-load-error") and page.is_hidden("#test-results")


def test_a_run_number_used_again_shows_the_new_run(test_page, tmp_path):
    """The runs folder deleted: numbering starts again at 001, and the page shows the new run 001, not the one it
    loaded before under that number."""
    import shutil
    page, path = test_page()
    _run(page, "001")
    assert page.inner_text("#test-result-title") == "Run 1 · finished"
    shutil.rmtree(tmp_path / "t-runs")
    page.wait_for_function("__scrimmageTest.state.runs.length === 0")
    path.write_text('[test]\nrobot = "robot.toml"\n[[block]]\ndo = "wait_until"\n'
                    'until = { tilt = { above = 45.0 } }\ntimeout = 0.3\n', encoding="utf-8")
    page.wait_for_function("__scrimmageTest.state.test.blocks[0].do === 'wait_until'")
    _run(page, "001")
    page.wait_for_function("document.querySelector('#test-result-title').textContent === 'Run 1 · timed out'")
    assert "timed out" in page.inner_text("#test-outcome")


def test_a_run_button_keeps_the_keyboard_focus_while_a_run_goes(test_page):
    page, _ = test_page("""time_limit = 600.0

[[block]]
do = "wait"
seconds = 500.0
""")

    def start():
        page.click("#test-run")
        page.wait_for_selector("#test-stop:not([hidden])")
        page.wait_for_function("(__scrimmageTest.state.running || {}).progress > 0")
    start()
    page.click("#test-stop")
    page.wait_for_function("__scrimmageTest.replay.runId === '001'")
    start()
    page.focus("#test-runs button[data-run='001']")
    v = page.evaluate("__scrimmageTest.state.version")
    page.wait_for_function(f"__scrimmageTest.state.version >= {v} + 3")     # a few progress states
    assert page.evaluate("document.activeElement.dataset.run") == "001"
    page.evaluate("document.querySelector('#test-stop').click()")      # (a click would take the focus)
    page.wait_for_function("__scrimmageTest.replay.runId === '002'")
    assert page.evaluate("document.activeElement.dataset.run") == "001"


CHECKED = SPIN + """
[[block]]
do = "expect"
that = { tilt = { below = 20.0 } }
"""


def _sweep_block(page, values=("1", "3", "3")):
    """Right-click the test's first block (spin), pick "Try values…", and try from/to/steps."""
    box = page.evaluate("""(() => {
      const r = __scrimmageTest.workspace.getTopBlocks(true)[0].getSvgRoot().getBoundingClientRect();
      return {x: r.left + 14, y: r.top + 12};
    })()""")
    page.mouse.click(box["x"], box["y"], button="right")
    page.locator(".blocklyMenuItem", has_text="Try values…").click()
    page.wait_for_selector("#test-sweep-dialog[open]")
    assert "spin arm.pivot" in page.inner_text("#test-sweep-for")
    for sel, v in zip(("#test-sweep-from", "#test-sweep-to", "#test-sweep-steps"), values):
        page.fill(sel, v)
    page.click("#test-sweep-go")
    page.wait_for_function("!document.querySelector('#test-sweep-dialog').open")
    page.wait_for_function("__scrimmageTest.sweep && __scrimmageTest.state.running === null"
                           " && __scrimmageTest.sweep.rows === 3")


def test_a_sweep_of_a_blocks_volts_shows_a_row_per_value_and_a_row_replays_its_run(test_page):
    page, path = test_page(CHECKED)
    _sweep_block(page)
    rows = page.locator("#test-sweep-table tbody tr")
    assert rows.count() == 3
    assert [rows.nth(k).locator("td").first.inner_text() for k in range(3)] == ["1", "2", "3"]
    assert "spin arm.pivot (block 1): volts (V)" in page.inner_text("#test-sweep-title")
    assert rows.nth(0).locator("td.test-check-ok").count() == 1           # the expect, passed
    # the chart: a point per value against when its run ended
    sweep = page.evaluate("__scrimmageTest.sweep")
    assert sweep["y"] == "t_end" and [p[0] for p in sweep["points"]] == [1, 2, 3]
    # the newest run is the sweep's last; a click on the second row shows its run
    page.wait_for_function("__scrimmageTest.replay.runId === 'sweep-001/003'")
    page.click("#test-sweep-table [data-run='sweep-001/002']")
    page.wait_for_function("__scrimmageTest.replay.runId === 'sweep-001/002'")
    assert page.inner_text("#test-result-title") == "Sweep 1, run 2 · finished"
    assert rows.nth(1).get_attribute("aria-current") == "true"
    # a signal's value at the end: the arm turned further at more volts
    page.select_option("#test-sweep-y", "arm.pivot")
    page.wait_for_function("__scrimmageTest.sweep.points.length === 3")
    ys = [p[1] for p in page.evaluate("__scrimmageTest.sweep.points")]
    assert ys[0] < ys[1] < ys[2], ys
    # the file never changed, and a plain run hides the sweep again
    assert _file_blocks(path)[0]["volts"] == 2.0
    _run(page, "001")
    assert page.is_hidden("#test-sweep-wrap")


def test_the_sweep_form_refuses_more_than_twelve_values(test_page):
    page, _ = test_page()
    page.evaluate("__scrimmageTest.trySweep(__scrimmageTest.workspace.getTopBlocks(true)[0].id)")
    page.wait_for_selector("#test-sweep-dialog[open]")
    page.fill("#test-sweep-list", "1 2 3 4 5 6 7 8 9 10 11 12 13")
    page.click("#test-sweep-go")
    assert "at most 12 values" in page.inner_text("#test-sweep-errors")
    page.fill("#test-sweep-list", "1, two")
    page.click("#test-sweep-go")
    assert "“two” isn't a number" in page.inner_text("#test-sweep-errors")
    assert page.evaluate("__scrimmageTest.state.sweeps.length") == 0
    page.click("#test-sweep-dialog [data-close]")


def test_a_sweep_is_refused_while_blocks_lie_loose_as_run_is(test_page):
    page, _ = test_page()
    page.evaluate("""(() => {
      const b = __scrimmageTest.workspace.newBlock('wait');
      b.initSvg(); b.render(); b.moveBy(400, 300);
    })()""")
    page.wait_for_function("document.querySelector('#test-run').disabled")
    page.evaluate("__scrimmageTest.trySweep(__scrimmageTest.workspace.getTopBlocks(true)[0].id)")
    page.wait_for_selector("#test-sweep-dialog[open]")
    page.fill("#test-sweep-list", "1, 2")
    page.click("#test-sweep-go")
    page.wait_for_selector("#test-sweep-errors:not([hidden])")
    assert "Fix the problems first" in page.inner_text("#test-sweep-errors")
    assert page.evaluate("__scrimmageTest.state.running") is None
    assert page.evaluate("__scrimmageTest.state.sweeps.length") == 0
    page.click("#test-sweep-dialog [data-close]")


def _robot_part(path, name):
    return next(p for p in tomllib.loads((path.parent / "robot.toml").read_text(encoding="utf-8"))["part"]
                if p["name"] == name)


def _wait_file(pred, path, timeout=15.0):
    import time
    end = time.monotonic() + timeout

    def holds():
        try:
            return pred()
        except PermissionError:   # Windows: read while the server's os.replace swaps the file in; read it again
            return False
    while not holds():
        assert time.monotonic() < end, path.read_text(encoding="utf-8")
        time.sleep(0.05)


def test_setup_changes_the_stand_ins_weight_and_mounts_in_the_robot_file_and_the_hooks_in_the_test(test_page):
    page, path = test_page()
    assert page.evaluate("document.querySelector('#tab-setup').hidden") is True      # the Test tab shows first
    page.wait_for_function("document.querySelector('#test-setup-sum').textContent.includes('robot 99.21 lb')")
    page_units(page, "metric")      # the rest in the robot file's own units, kg and m (mm here)
    page.wait_for_function("document.querySelector('#test-setup-sum').textContent.includes('robot 45 kg')")
    page.click("#tab-btn-setup")
    page.wait_for_selector("#test-mass")
    assert page.input_value("#test-mass") == "45"
    page.fill("#test-mass", "30")
    page.press("#test-mass", "Enter")
    _wait_file(lambda: _robot_part(path, "drive").get("mass") == 30.0, path)
    page.wait_for_function("__scrimmageTest.robot.can_undo")          # the Robot tab's Undo takes it back
    page.fill("#test-com-up", "100")
    page.press("#test-com-up", "Enter")
    _wait_file(lambda: _robot_part(path, "drive").get("com_offset") == [0.0, 0.0, 0.1], path)
    # the arm's mount, but not the drivetrain's (the Robot tab moves that)
    assert page.locator("#test-setup tr[data-part='arm']").count() == 1
    assert page.locator("#test-setup tr[data-part='dt']").count() == 0
    page.fill("#test-mount-arm-x", "50")
    page.press("#test-mount-arm-x", "Enter")
    _wait_file(lambda: _robot_part(path, "arm").get("pos") == [0.05, 0.0, 0.0], path)
    assert _robot_part(path, "arm")["attach"] == "drive.top"
    # a hook: saved in the test
    page.check("#test-setup .test-setup-hooks input[data-body='arm.arm']")
    page.evaluate("__scrimmageTest.saved")
    _wait_file(lambda: tomllib.loads(path.read_text(encoding="utf-8"))["test"].get("hooks") == ["arm.arm"], path)
    page.wait_for_function("__scrimmageTest.state?.palette?.hooks.includes('arm.arm')")
    assert "hooks: arm.arm" in page.inner_text("#test-setup-sum")
    # the hooks offered are the mechanism's: not the drivetrain's or the chassis's
    assert page.locator("#test-setup .test-setup-hooks input[data-body='dt.left_1']").count() == 0
    assert page.locator("#test-setup .test-setup-hooks input[data-body='drive.chassis']").count() == 0
    assert page.locator("#test-setup .test-setup-hooks input[data-body='arm.base']").count() == 1
    # the Robot tab's Undo takes the last Setup edit (the arm's mount) back out of the file
    page.click("#tab-btn-robot")
    page.click("#undo")
    _wait_file(lambda: "pos" not in _robot_part(path, "arm"), path)
    assert _robot_part(path, "drive")["mass"] == 30.0


def test_setup_field_box_says_what_it_changes_and_how_to_undo_it(test_page):
    page, _ = test_page()
    page.click("#tab-btn-setup")
    hint = page.inner_text("#test-setup .test-setup-field .hint")
    assert "Picking a field moves the robot to that field's start (this changes robot.toml)." in hint
    assert "The Robot tab's Undo puts the old field and start back." in hint


# 900 x 700: a small laptop's window. Wider, the mounts used to share a row with the hooks and were cut off there:
# at 1200 px and at the default 1500 px "Try values…" was 116 px and 26 px past the edge.
@pytest.mark.parametrize("viewport", [(900, 700), (1200, 700), (1500, 950)])
def test_setup_mounts_try_values_is_whole_inside_setup(test_page, viewport):
    """The mounts table (a part name, four boxes and a button) is whole inside Setup: no sideways scrolling to
    reach "Try values…"."""
    page, _ = test_page(viewport=viewport)
    page.click("#tab-btn-setup")
    page.wait_for_selector("#test-setup [data-try='mount-arm']")
    rects = page.evaluate("""() => {
      const r = (el) => { const b = el.getBoundingClientRect(); return [b.left, b.right]; };
      const body = document.querySelector('#test-setup-body');
      const table = document.querySelector('#test-setup .test-mounts');
      return { button: r(document.querySelector("#test-setup [data-try='mount-arm']")),
               fieldset: r(document.querySelector('#test-setup .test-setup-mounts')), body: r(body),
               table_overflow: table.scrollWidth - table.clientWidth,
               body_overflow: body.scrollWidth - body.clientWidth };
    }""")
    (bl, br), (fl, fr), (pl, pr) = rects["button"], rects["fieldset"], rects["body"]
    assert fl - 0.5 <= bl and br <= fr + 0.5, rects
    assert pl - 0.5 <= bl and br <= pr + 0.5, rects
    assert rects["table_overflow"] <= 0 and rects["body_overflow"] <= 0, rects


def test_setup_try_values_sweeps_the_robots_weight(test_page):
    page, path = test_page()
    page.click("#tab-btn-setup")
    page.click("#test-setup [data-try='mass']")
    page.wait_for_selector("#test-sweep-dialog[open]")
    assert page.is_hidden("#test-sweep-which-field")
    page.fill("#test-sweep-list", "100, 110")          # in lb (Imperial): sent in kg
    page.click("#test-sweep-go")
    page.wait_for_function("__scrimmageTest.sweep && __scrimmageTest.sweep.rows === 2"
                           " && __scrimmageTest.state.running === null")
    assert "the robot's weight (lb)" in page.inner_text("#test-sweep-title")
    assert page.eval_on_selector_all("#test-sweep-table .test-sweep-value", "bs => bs.map(b => b.textContent)") == ["100", "110"]
    assert [p[0] for p in page.evaluate("__scrimmageTest.sweep.points")] == [100, 110]
    page_units(page, "metric")
    page.wait_for_function("document.querySelector('#test-sweep-title').textContent.includes(\"the robot's weight (kg)\")")
    assert page.eval_on_selector_all("#test-sweep-table .test-sweep-value", "bs => bs.map(b => b.textContent)") == ["45.359", "49.895"]
    assert _robot_part(path, "drive")["mass"] == 45.0       # a sweep changes a copy, never the file


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_setup_and_a_sweep_meet_wcag_aa(test_page, scheme):
    page, _ = test_page(CHECKED, scheme)
    page.click("#tab-btn-setup")
    page.wait_for_selector("#test-mass")
    assert page.evaluate(f"({CONTRAST_JS}).check(document.querySelector('#tab-setup'))") == []
    page.click("#tab-btn-test")
    _sweep_block(page)
    page.wait_for_timeout(200)
    assert page.evaluate(f"({CONTRAST_JS}).check(document.querySelector('#tab-test'))") == []


EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "blocks"


def _example(tmp_path, name, test, edit=None):
    """A copy of examples/blocks/<name> in tmp_path, and its test file (`edit(text)` -> the text to write instead)."""
    folder = tmp_path / name
    shutil.copytree(EXAMPLES / name, folder)
    path = folder / test
    if edit:
        path.write_text(edit(path.read_text(encoding="utf-8")), encoding="utf-8")
    return path


def _toml(path):
    return tomllib.loads(path.read_text(encoding="utf-8"))


def _open_setup(page):
    page.click("#tab-btn-setup")
    page.wait_for_selector("#test-field")


def test_setup_lists_every_field_and_a_start_picker_for_fields_with_more_than_one(test_page, tmp_path):
    page, path = test_page(path=_example(tmp_path, "station", "feed.test.toml"))
    _open_setup(page)
    names = page.eval_on_selector_all("#test-field option", "os => os.map(o => o.textContent)")
    assert len(names) == page.evaluate("__scrimmageTest.state.fields.length") and names[0] == "The plain field"
    assert names[1:4] == ["FRC 2026 REBUILT", "FRC 2026 BUMP", "FRC 2026 TRENCH"]   # newest season first
    assert "A human player station" in names
    assert page.input_value("#test-field") == "station"
    assert page.input_value("#test-start") == "at_station"       # the station field has two starts, in words
    assert page.eval_on_selector_all("#test-start option", "os => os.map(o => o.textContent)") == [
        "At station", "Facing ball"]
    robot = path.parent / "hopper-standin.toml"
    page.select_option("#test-field", "2026")
    _wait_file(lambda: _toml(robot)["range"]["file"] == "2026", robot)
    first = page.evaluate("__scrimmageTest.state.fields.find(f => f.file === '2026').starts")
    assert len(first) > 1 and _toml(robot)["range"]["start"] == first[0]        # put at the field's first start
    page.wait_for_function(f"document.querySelector('#test-start') && document.querySelector('#test-start').value"
                           f" === {first[0]!r}")
    page.select_option("#test-start", first[1])
    _wait_file(lambda: _toml(robot)["range"].get("start") == first[1], robot)
    page.select_option("#test-field", "")
    _wait_file(lambda: "range" not in _toml(robot), robot)
    page.wait_for_function("!document.querySelector('#test-start')")             # the plain field has none


def test_a_field_picked_after_the_robot_file_changed_elsewhere_still_lands(test_page, tmp_path):
    """The robot file saved behind the page's back (another tab, an editor, or a robot state answered late): the
    server turns the stale edit away, and Setup builds it again from the robot as it is now instead of dropping the
    student's pick (CI saw the pick lost after Test it)."""
    path = _example(tmp_path, "station", "feed.test.toml")
    page, _ = test_page(path=path)
    _open_setup(page)
    robot = path.parent / "hopper-standin.toml"
    robot.write_text(robot.read_text(encoding="utf-8") + "\n# saved in another editor\n", encoding="utf-8")
    page.select_option("#test-field", "ladder")
    _wait_file(lambda: _toml(robot).get("range", {}).get("file") == "ladder", robot)
    assert "# saved in another editor" in robot.read_text(encoding="utf-8")       # the other save is kept
    page.wait_for_function("document.querySelector('#test-field').value === 'ladder'")
    assert page.is_hidden("#test-setup-error")


def test_setup_hopper_ball_and_station_settings_are_saved_in_the_test(test_page, tmp_path):
    path = _example(tmp_path, "station", "feed.test.toml", lambda s: s.replace('hopper = ["hopper.bin"]\n', ""))
    page, _ = test_page(path=path)
    _open_setup(page)
    hint = page.inner_text("#test-setup .test-setup-hopper .hint")
    assert hint.startswith("Tick the bodies a piece should end up in or be held by")
    box = "#test-setup .test-setup-hopper input[data-body='hopper.bin']"
    assert page.is_checked(box)                       # preselected (starter_hopper) ...
    assert "hopper" not in _toml(path)["test"]        # ... and not saved until Setup changes
    page.uncheck(box)
    page.check(box)
    _wait_file(lambda: _toml(path)["test"].get("hopper") == ["hopper.bin"], path)
    balls = page.eval_on_selector_all("#test-piece option", "os => os.map(o => [o.value, o.textContent])")
    field_ball = page.evaluate("__scrimmageTest.state.palette.ball")
    assert balls[0] == [field_ball, f"{field_ball} (the field's)"] and len(balls) > 2
    page.select_option("#test-piece", "2017-fuel")
    _wait_file(lambda: _toml(path).get("setup", {}).get("piece") == "2017-fuel", path)
    # the field's interval until changed; a change goes in [setup] beside the example's spreads
    shown = page.input_value("#test-station-feeder-interval")
    assert float(shown) == page.evaluate("__scrimmageTest.state.palette.station_settings.feeder.interval")
    assert page.input_value("#test-station-feeder-spread_yaw_deg") == "5"          # the test's own value
    page.fill("#test-station-feeder-interval", "0.5")
    page.press("#test-station-feeder-interval", "Enter")
    _wait_file(lambda: _toml(path)["setup"]["station"]["feeder"].get("interval") == 0.5, path)
    setup = _toml(path)["setup"]
    assert setup["station"]["feeder"] == {"spread_yaw_deg": 5.0, "spread_pitch_deg": 5.0, "spread_speed": 0.2,
                                          "interval": 0.5}
    assert setup["seed"] == 1 and setup["piece"] == "2017-fuel" and _toml(path)["test"]["hopper"] == ["hopper.bin"]
    # the release box is in inches on screen, meters in the file; its boxes are the station's own axes (review M4)
    assert [page.inner_text(f"label[for='test-station-feeder-spread_position-{i}']") for i in range(3)] == \
        ["along", "across", "up"]
    page.fill("#test-station-feeder-spread_position-1", "2")
    page.press("#test-station-feeder-spread_position-1", "Enter")
    _wait_file(lambda: "spread_position" in _toml(path)["setup"]["station"]["feeder"], path)
    assert _toml(path)["setup"]["station"]["feeder"]["spread_position"][1] == pytest.approx(0.0508)
    # each number has Try values… for the station sweeps
    page.click("#test-setup [data-try='station-feeder-interval']")
    page.wait_for_selector("#test-sweep-dialog[open]")
    assert page.evaluate("__scrimmageTest.sweepFor[0].target") == {"station": "feeder", "key": "interval"}
    page.click("#test-sweep-dialog [data-close]")
    # the release box is tried in inches too (meters in the request)
    page.click("#test-setup [data-try='station-feeder-spread_position']")
    page.wait_for_selector("#test-sweep-dialog[open]")
    assert "(now 2 in)" in page.inner_text("#test-sweep-which")
    sent = []
    page.on("request", lambda r: sent.append(r.post_data_json) if r.url.endswith("/api/test/sweep") else None)
    page.fill("#test-sweep-list", "1, 3")
    page.click("#test-sweep-go")
    page.wait_for_function("__scrimmageTest.state.sweeps.length === 1 && __scrimmageTest.state.running === null",
                           timeout=120000)
    assert sent[0]["target"] == {"station": "feeder", "key": "spread_position"}
    assert sent[0]["values"] == [0.0254, 0.0762]
    page.wait_for_selector("#test-sweep-wrap", state="visible")
    assert page.inner_text("#test-sweep-title") == "Sweep 1: feeder: release box (± in)"
    # the table shows the values in inches, as they were typed
    assert page.eval_on_selector_all("#test-sweep-table .test-sweep-value", "bs => bs.map(b => b.textContent)") == ["1", "3"]


def _just_a_wait(text):
    """The station example's test with its feed blocks swapped for one wait block (its [setup] kept)."""
    return text[:text.index("[[block]]")] + '[[block]]\ndo = "wait"\nseconds = 0.5\n'


def test_settings_for_another_field_can_be_cleared_so_the_test_runs(test_page, tmp_path):
    """Moved to the ladder, the station test's station settings are left over: Setup lists them with Clear, and once
    cleared the test runs. The shuffle is no problem on a field without stations."""
    path = _example(tmp_path, "station", "feed.test.toml", _just_a_wait)
    page, _ = test_page(path=path)
    _open_setup(page)
    assert page.query_selector("#test-setup .test-setup-leftover") is None       # the station field uses them all
    robot = path.parent / "hopper-standin.toml"
    page.select_option("#test-field", "ladder")
    _wait_file(lambda: _toml(robot)["range"]["file"] == "ladder", robot)
    page.wait_for_function("__scrimmageTest.state.problems.length > 0")
    assert 'Setup names a station this field doesn\'t have: "feeder"' in page.inner_text("#test-problems")
    assert page.is_disabled("#test-run")
    page.wait_for_selector("#test-setup .test-setup-leftover")
    assert page.inner_text("#test-setup .test-setup-leftover legend") == "Settings for another field"
    row = "#test-setup .test-setup-leftover [data-leftover='station-feeder']"
    assert 'Station "feeder": this field has no station by that name' in page.inner_text(row)
    page.click(f"{row} button")
    _wait_file(lambda: "station" not in _toml(path).get("setup", {}), path)
    assert _toml(path)["setup"] == {"seed": 1}                                      # the shuffle is left alone
    page.wait_for_function("__scrimmageTest.state.problems.length === 0")
    page.wait_for_function("!document.querySelector('#test-run').disabled")
    assert page.query_selector("#test-setup .test-setup-leftover") is None
    assert _run(page, "001")["status"] == "finished"


def test_a_ball_left_over_on_a_climb_field_says_it_has_no_ball_to_pick(test_page, tmp_path):
    """B9: the ladder names a ball only because a range must, so a ball left over from another field reads "has no
    ball to pick" in Setup, as the problem does, not "keeps its own ball"."""
    (tmp_path / "robot.toml").write_text(new_config("standin") + ARM + '\n[range]\nfile = "ladder"\nstart = "below"\n',
                                         encoding="utf-8")
    path = tmp_path / "t.test.toml"
    path.write_text('[test]\nrobot = "robot.toml"\n\n[setup]\nball = "2014-ball"\n' + SPIN, encoding="utf-8")
    page, _ = test_page(path=path)
    page.wait_for_function("__scrimmageTest.state.problems.length > 0")
    assert "this field has no ball to pick; clear the ball in Setup" in page.inner_text("#test-problems")
    _open_setup(page)
    row = "#test-setup .test-setup-leftover [data-leftover='ball']"
    page.wait_for_selector(row)
    assert page.inner_text(f"{row} span") == 'Ball "2014-ball": this field has no ball to pick'


def test_a_run_on_a_station_field_that_fed_nothing_has_no_fed_pieces_line(test_page, tmp_path):
    page, path = test_page(path=_example(tmp_path, "station", "feed.test.toml", _just_a_wait))
    run = _run(page, "001")
    assert run["status"] == "finished"
    result = json.loads((path.parent / "feed-runs" / "001" / "result.json").read_text(encoding="utf-8"))
    assert result["counts"] == {"fed": 0, "in": 0, "stuck": 0, "missed": 0}      # counted, but nothing to say
    assert page.is_hidden("#test-feeds-summary")


def test_a_cleared_hopper_stays_cleared_after_a_reload(test_page, tmp_path):
    path = _example(tmp_path, "station", "feed.test.toml")
    page, _ = test_page(path=path)
    _open_setup(page)
    page.uncheck("#test-setup .test-setup-hopper input[data-body='hopper.bin']")
    _wait_file(lambda: _toml(path)["test"].get("hopper") == [], path)
    page.reload()
    page.wait_for_function(READY)
    _open_setup(page)
    assert not page.is_checked("#test-setup .test-setup-hopper input[data-body='hopper.bin']")
    page.click("#test-new-shuffle")                     # the next Setup change doesn't bring the preselection back
    _wait_file(lambda: _toml(path)["setup"]["seed"] != 1, path)
    assert _toml(path)["test"]["hopper"] == []


def test_a_hook_change_saves_the_preselected_hopper_too(test_page, tmp_path):
    path = _example(tmp_path, "station", "feed.test.toml", lambda s: s.replace('hopper = ["hopper.bin"]\n', ""))
    page, _ = test_page(path=path)
    _open_setup(page)
    page.check("#test-setup .test-setup-hooks input[data-body='hopper.bin']")
    _wait_file(lambda: _toml(path)["test"].get("hooks") == ["hopper.bin"], path)
    assert _toml(path)["test"]["hopper"] == ["hopper.bin"]


def test_new_shuffle_changes_the_seed_in_the_file(test_page, tmp_path):
    path = _example(tmp_path, "station", "feed.test.toml")
    page, _ = test_page(path=path)
    _open_setup(page)
    assert page.inner_text("#test-seed") == "Shuffle 1"
    page.click("#test-new-shuffle")
    _wait_file(lambda: _toml(path)["setup"]["seed"] != 1, path)
    seed = _toml(path)["setup"]["seed"]
    assert 1 <= seed <= 999999
    page.wait_for_function(f"document.querySelector('#test-seed').textContent === 'Shuffle {seed}'")
    page.click("#test-setup [data-try='seed']")
    page.wait_for_selector("#test-sweep-dialog[open]")
    assert page.evaluate("__scrimmageTest.sweepFor[0].target") == {"setup": "seed"}
    assert page.input_value("#test-sweep-from") == str(seed)        # whole seeds, from this one on
    page.click("#test-sweep-dialog [data-close]")


def test_setup_drawn_again_keeps_a_focused_boxs_selection(test_page, tmp_path):
    """A box with focus and its text selected (nothing typed yet) keeps the selection when Setup is drawn again, as a
    run's states or a file write redraw it: typing then replaces the text rather than adding to it (a redraw between
    a select-all and the typing made 30 and 20 into 3020)."""
    path = _example(tmp_path, "intake", "spread.test.toml")
    page, _ = test_page(path=path)
    _open_setup(page)
    page.wait_for_selector("#test-spread-count")
    box = "#test-spread-offset_in-to"
    page.focus(box)
    page.evaluate("""(s) => { const el = document.querySelector(s); el.select(); window.__oldBox = el;
      document.getElementById('test-partner').click(); }""", box)   # a partner robot: Setup drawn again, focus kept
    page.wait_for_function("!window.__oldBox.isConnected")
    got = page.evaluate("""() => { const el = document.activeElement;
      return [el.id, el.selectionStart, el.selectionEnd, el.value.length]; }""")
    assert got[0] == box[1:] and got[1] == 0 and got[2] == got[3] > 0, got


def test_the_floor_spread_counts_runs_and_refuses_more_than_25(test_page, tmp_path):
    path = _example(tmp_path, "intake", "spread.test.toml")
    page, _ = test_page(path=path)
    _open_setup(page)
    page.wait_for_selector("#test-spread-count")
    assert page.inner_text("#test-spread-count") == "3 runs"
    # a ticked distance starts around the field's ball (59 in ahead), never inside the robot
    ball = page.evaluate("__scrimmageTest.state.palette.floor_ball")
    assert page.input_value("#test-spread-distance_in-from") == "47" and page.input_value("#test-spread-distance_in-to") == "71"
    assert ball["nearest_in"] <= 47
    page.fill("#test-spread-distance_in-from", "12")
    page.check("#test-spread-distance_in-on")
    page.wait_for_function("document.querySelector('#test-spread-count').textContent.includes('inside the robot')")
    assert page.inner_text("#test-spread-count") == (f"Distance ahead (in): {ball['nearest_in']} in or more"
                                                     " (nearer, the ball starts inside the robot)")
    page.uncheck("#test-spread-distance_in-on")
    page.wait_for_function("document.querySelector('#test-spread-count').textContent === '3 runs'")
    assert "distance_in" not in _toml(path)["setup"]["floor_spread"]
    assert page.is_checked("#test-spread-offset_in-on") and not page.is_checked("#test-spread-distance_in-on")
    page.check("#test-spread-angle_deg-on")
    page.fill("#test-spread-angle_deg-from", "-20")
    page.fill("#test-spread-angle_deg-to", "20")
    page.fill("#test-spread-angle_deg-steps", "3")
    page.press("#test-spread-angle_deg-steps", "Enter")
    page.wait_for_function("document.querySelector('#test-spread-count').textContent === '9 runs'")
    _wait_file(lambda: _toml(path)["setup"]["floor_spread"].get("angle_deg") == [-20.0, 0.0, 20.0], path)
    assert _toml(path)["setup"]["floor_spread"]["offset_in"] == [-6.0, 0.0, 6.0]
    assert page.is_enabled("#test-spread-run")
    page.fill("#test-spread-angle_deg-steps", "9")
    page.press("#test-spread-angle_deg-steps", "Enter")
    page.wait_for_function("document.querySelector('#test-spread-count').textContent.includes('at most 25 runs')")
    assert page.inner_text("#test-spread-count") == "27 runs: at most 25 runs; use fewer steps"
    assert page.is_disabled("#test-spread-run")
    page.evaluate("__scrimmageTest.saved")
    assert _toml(path)["setup"]["floor_spread"]["angle_deg"] == [-20.0, 0.0, 20.0]     # not written
    page.uncheck("#test-spread-angle_deg-on")
    page.wait_for_function("document.querySelector('#test-spread-count').textContent === '3 runs'")
    _wait_file(lambda: "angle_deg" not in _toml(path)["setup"]["floor_spread"], path)


def test_add_the_station_blocks_appends_them(test_page, tmp_path):
    path = _example(tmp_path, "station", "feed.test.toml",
                    lambda s: s.split("[[block]]")[0] + '[[block]]\ndo = "wait"\nseconds = 0.5\n')
    page, _ = test_page(path=path)
    _open_setup(page)
    assert page.inner_text("#test-setup .test-setup-starter .hint") == (
        "Start feeding, wait until 5 pieces are in what holds a piece, stop feeding: added at the end of the test.")
    page.click("#test-add-station-blocks")
    _wait_file(lambda: len(_file_blocks(path)) == 4, path)
    assert [b["do"] for b in _file_blocks(path)] == ["wait", "start_feeding", "wait_until", "stop_feeding"]
    assert _types(page)[0] == "wait"
    page.wait_for_function("!document.querySelector('#test-add-station-blocks')")     # a feed block is there now


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_station_setup_meets_wcag_aa(test_page, tmp_path, scheme):
    page, _ = test_page(path=_example(tmp_path, "station", "feed.test.toml"), scheme=scheme)
    _open_setup(page)
    page.wait_for_selector("#test-station-feeder-interval")
    page.wait_for_timeout(200)
    assert page.locator("#test-setup input").count() > 15
    assert page.evaluate(f"({CONTRAST_JS}).check(document.querySelector('#test-setup'))") == []


# A station field of our own that feeds 3 pieces a second apart onto the stand-in's bin with a shelf on its back wall
# (tests/test_blocks_feeds.py): the first lodges on the shelf (stuck), the second rolls off to the floor (missed), the
# third lands in the bin (in).
FEED_3 = '\n[[block]]\ndo = "start_feeding"\nstation = "feeder"\n\n[[block]]\ndo = "wait"\nseconds = 3.0\n'


def _fed_test(tmp_path, extra="stock = 3\ninterval = 1.0\n", blocks=FEED_3):
    from test_blocks_feeds import HOPPER, SHELF, station_file, write as write_fed
    folder = tmp_path / "fed"
    folder.mkdir()
    field = station_file(folder, (1.523, 4.0, 1.0), extra=extra)
    return write_fed(folder, blocks, field, HOPPER + SHELF)


def _result(page, run_id):
    return page.evaluate(f"""import('/app.js').then(app => app.api('GET', '/api/test/run/{run_id}'))
                         .then(r => r.data)""")


def test_a_fed_run_marks_every_piece_and_jumps_to_a_stuck_one(test_page, tmp_path):
    page, _ = test_page(path=_fed_test(tmp_path))
    _run(page, "001")
    res = _result(page, "001")
    feeds, counts = res["feeds"], res["counts"]
    assert counts == {"fed": 3, "in": 1, "stuck": 1, "missed": 1}, res["outcome"]
    assert page.evaluate("__scrimmageTest.replay.feeds") == feeds
    marks = page.locator("#test-feed-marks .test-feed-mark")
    assert marks.count() == counts["fed"]
    assert [marks.nth(k).get_attribute("data-outcome") for k in range(3)] == [f["outcome"] for f in feeds]
    missed = next(k for k, f in enumerate(feeds) if f["outcome"] == "missed")
    f = feeds[missed]
    assert marks.nth(missed).get_attribute("title") == (f"piece {missed + 1} from feeder at {f['t']:.1f} s: missed"
                                                         f" ({f['why']})")
    assert page.inner_text("#test-feeds-summary").startswith("Fed pieces: 1 in · 1 stuck · 1 missed")
    # the stuck piece's button jumps the replay to when it was stuck and outlines that ball
    stuck = next(f for f in feeds if f["outcome"] == "stuck")
    button = page.locator("#test-feeds-summary button")
    assert button.count() == 1 and button.inner_text() == f"Show the stuck piece (at {stuck['t_outcome']:.1f} s)"
    button.click()
    assert page.evaluate("__scrimmageTest.replay.time") == pytest.approx(stuck["t_outcome"], abs=1 / 30)
    assert page.evaluate("__scrimmageTest.replay.outlined") == stuck["ball"]
    # a click on a mark jumps to that piece's outcome
    marks.nth(missed).click()
    assert page.evaluate("__scrimmageTest.replay.time") == pytest.approx(f["t_outcome"], abs=1 / 30)
    assert page.evaluate("__scrimmageTest.replay.outlined") == f["ball"]


def test_a_stuck_pieces_mark_says_what_it_rests_on(test_page, tmp_path):
    page, _ = test_page(path=_fed_test(tmp_path))
    _run(page, "001")
    stuck = next(f for f in _result(page, "001")["feeds"] if f["outcome"] == "stuck")
    title = page.get_attribute(f"#test-feed-marks [data-ball='{stuck['ball']}']", "title")
    assert title.endswith(f"stuck in the robot (resting on {stuck['body']})"), title


def test_many_fed_pieces_shrink_their_marks_to_stay_on_the_scrubber_and_clickable(test_page, tmp_path):
    page, _ = test_page(path=_fed_test(tmp_path, "stock = 60\ninterval = 0.15\n", FEED_3.replace("3.0", "8.0")))
    _run(page, "001")
    n = page.locator("#test-feed-marks .test-feed-mark").count()
    assert n >= 30, n
    boxes = page.evaluate("""(() => {
      const wrap = document.querySelector('.test-scrub-wrap').getBoundingClientRect();
      const marks = [...document.querySelectorAll('#test-feed-marks .test-feed-mark')];
      return {wrap: [wrap.left, wrap.right], marks: marks.map((m) => {
        const r = m.getBoundingClientRect();
        const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
        return {left: r.left, right: r.right, width: m.offsetWidth, hit: hit === m};
      })};
    })()""")
    # at least 6 px (a stuck mark, a diamond, is 1 px less)
    assert all(b["width"] >= 5 for b in boxes["marks"]) and all(b["width"] < 11 for b in boxes["marks"])
    assert all(boxes["wrap"][0] - 1 <= b["left"] and b["right"] <= boxes["wrap"][1] + 1 for b in boxes["marks"])
    assert all(b["hit"] for b in boxes["marks"]), [(round(b["left"]), b["width"], b["hit"]) for b in boxes["marks"]]


def test_a_seed_sweeps_title_says_the_shuffle(test_page, tmp_path):
    page, _ = test_page(path=_example(tmp_path, "station", "feed.test.toml", _just_a_wait))
    _open_setup(page)
    page.click("#test-setup [data-try='seed']")
    page.wait_for_selector("#test-sweep-dialog[open]")
    for sel, v in zip(("#test-sweep-from", "#test-sweep-to", "#test-sweep-steps"), ("1", "2", "2")):
        page.fill(sel, v)
    page.click("#test-sweep-go")
    page.wait_for_function("!document.querySelector('#test-sweep-dialog').open")
    page.wait_for_function("__scrimmageTest.sweep && __scrimmageTest.state.running === null"
                           " && __scrimmageTest.sweep.rows === 2", timeout=120000)
    assert page.inner_text("#test-sweep-title") == "Sweep 1: the shuffle"


def test_a_spread_shows_its_sentence_and_a_row_replays_its_run(test_page, tmp_path):
    page, _ = test_page(path=_example(tmp_path, "intake", "spread.test.toml"))
    _open_setup(page)
    page.wait_for_selector("#test-spread-run:not([disabled])")
    page.click("#test-spread-run")
    page.wait_for_function("__scrimmageTest.state.spreads.length === 1 && __scrimmageTest.state.running === null"
                           " && __scrimmageTest.replay.runId === 'spread-001/003'", timeout=120000)
    spread = page.evaluate("__scrimmageTest.state.spreads[0]")
    page.wait_for_selector("#test-spread-wrap", state="visible")
    assert page.inner_text("#test-spread-title") == "Spread 1"
    assert page.inner_text("#test-spread-sentence") == _sentence(spread["sentence"])
    rows = page.locator("#test-spread-table tbody tr")
    assert rows.count() == 3
    assert [rows.nth(k).locator("td").first.inner_text() for k in range(3)] == [r["placement"] for r in spread["rows"]]
    assert [rows.nth(k).locator("td").nth(1).inner_text() for k in range(3)] == [r["picked up"] for r in spread["rows"]]
    status = [r["status"] for r in spread["rows"]]
    assert page.inner_text("#test-result-title") == f"Spread 1, placement 3 · {status[2]}"
    page.click("#test-spread-table [data-run='spread-001/001']")
    page.wait_for_function("__scrimmageTest.replay.runId === 'spread-001/001'")
    assert page.inner_text("#test-result-title") == f"Spread 1, placement 1 · {status[0]}"
    assert rows.nth(0).get_attribute("aria-current") == "true"
    assert "Spread 1, placement 1" in page.inner_text("#test-runs")
    # a floor run marks its one piece, from the floor
    assert page.locator("#test-feed-marks .test-feed-mark").count() == 1
    assert " from the floor at " in page.get_attribute("#test-feed-marks .test-feed-mark", "title")
    _run(page, "001")
    assert page.is_hidden("#test-spread-wrap")


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_feed_marks_are_3_to_1_on_their_background(test_page, tmp_path, scheme):
    """WCAG 1.4.11 for the feed marks (shapes with no text): each outcome's color against the panel behind them; and
    the run column with them shown meets AA."""
    page, _ = test_page(path=_fed_test(tmp_path), scheme=scheme)
    _run(page, "001")
    colors = page.evaluate("__scrimmageTest.replay.feedColors")
    assert set(colors) == {"in", "placed", "stuck", "missed", "bg"}
    for k in ("in", "placed", "stuck", "missed"):
        assert _hex_ratio(colors[k], colors["bg"]) >= 3, (k, colors)
    assert page.evaluate(f"({CONTRAST_JS}).check(document.querySelector('#test-run-col'))") == []


# ---- pieces beyond balls: the piece picker, where a piece ends up, grip ---------------------------------------------

def _reef(tmp_path, blocks='[[block]]\ndo = "wait"\nseconds = 0.2\n'):
    """A copy of examples/blocks/reef (the grabber on the stand-in, on the reef field) and a test of it."""
    folder = tmp_path / "reef"
    shutil.copytree(EXAMPLES / "reef", folder)
    path = folder / "g.test.toml"
    path.write_text(f'[test]\nrobot = "grabber-standin.toml"\n{blocks}', encoding="utf-8")
    return path


def _options(page, sel):
    return page.eval_on_selector_all(f"{sel} option", "os => os.map(o => [o.value, o.textContent])")


def test_a_grip_pickers_default_says_the_friction_part_toml_gives(test_page, tmp_path):
    """B10: a pad whose part.toml sets a friction: its picker's Default says that friction, not MuJoCo's 1.0; the
    other pad keeps MuJoCo's default."""
    path = _reef(tmp_path)
    part = path.parent / "parts" / "grabber" / "part.toml"
    part.write_text(part.read_text(encoding="utf-8").replace('name = "pad_left", color = [0.2, 0.2, 0.2, 1.0] }',
                                                             'name = "pad_left", color = [0.2, 0.2, 0.2, 1.0], '
                                                             'friction = 0.6 }'), encoding="utf-8")
    page, _ = test_page(path=path)
    _open_setup(page)
    left, right = "#test-setup [data-grip='grabber.jaw_left']", "#test-setup [data-grip='grabber.jaw_right']"
    page.wait_for_selector(left)
    assert _options(page, left)[0] == ["", "Default — 0.6 (part.toml's; the larger of pad and piece applies)"]
    assert _options(page, right)[0] == ["", "Default — 1.0 (MuJoCo's default; the larger of pad and piece applies)"]


def test_setup_picks_a_piece_and_saves_it_as_piece(test_page, tmp_path):
    """The station field: the Piece picker lists the field's own first, then the balls and the other pieces; a pick
    goes in [setup] piece and drops the test's [setup] ball; picking the field's own clears both."""
    path = _example(tmp_path, "station", "feed.test.toml", lambda s: s.replace("seed = 1\n", 'seed = 1\nball = "2017-fuel"\n'))
    page, _ = test_page(path=path)
    _open_setup(page)
    page.wait_for_selector("#test-piece")
    assert page.inner_text("#test-setup .test-setup-piece legend") == "Piece"
    assert page.inner_text("#test-setup .test-setup-piece .hint") == "Pick the piece this test uses."
    assert page.query_selector("#test-ball") is None
    field = page.evaluate("__scrimmageTest.state.palette.piece")
    opts = _options(page, "#test-piece")
    assert opts[0] == [field, f"{field} (the field's)"]
    assert page.eval_on_selector_all("#test-piece optgroup", "gs => gs.map(g => g.label)") == ["Balls", "Other pieces"]
    pieces = page.eval_on_selector_all("#test-piece optgroup:nth-of-type(2) option", "os => os.map(o => o.value)")
    assert "2025-coral" in pieces and "2024-note" in pieces
    assert pieces.index("2025-coral") < pieces.index("2024-note") < pieces.index("2015-tote")   # newest season first
    assert page.input_value("#test-piece") == "2017-fuel"         # the test's ball, as it was
    page.select_option("#test-piece", "2025-coral")
    _wait_file(lambda: _toml(path)["setup"].get("piece") == "2025-coral", path)
    assert "ball" not in _toml(path)["setup"]
    page.wait_for_function("__scrimmageTest.state.problems.length === 0")
    page.select_option("#test-piece", field)
    _wait_file(lambda: "piece" not in _toml(path)["setup"], path)
    assert "ball" not in _toml(path)["setup"]
    # the old Hopper box: what holds a piece
    assert page.inner_text("#test-setup .test-setup-hopper legend") == "What holds a piece: a hopper, an intake, a claw"
    assert page.inner_text("#test-setup .test-setup-hopper .hint") == (
        "Tick the bodies a piece should end up in or be held by. The test counts a piece as in when its center "
        "is inside one, or one holds it, when the run ends.")


def test_setup_grip_writes_the_parts_overlay_and_offers_try_values(test_page, tmp_path):
    """The reef grabber: a grip picker per jaw, each material with its friction estimate; a pick (or my own number)
    goes in the grabber folder's scrimmage-edits.toml at once. Try materials… sweeps the whole grabber by default
    (ruling P28), one jaw on its own too, over ticked materials."""
    path = _reef(tmp_path)
    page, _ = test_page(path=path)
    _open_setup(page)
    left = "#test-setup [data-grip='grabber.jaw_left']"
    page.wait_for_selector(left)
    assert page.query_selector("#test-setup [data-grip='grabber.jaw_right']")
    assert page.inner_text("#test-setup .test-setup-grip legend") == "Grip"
    assert page.inner_text("#test-setup .test-setup-grip > .hint") == (
        "What the pads are made of. Friction values are estimates (UNCALIBRATED); docs/guide/test-tab.md says how to "
        "measure yours.")
    texts = [t for _, t in _options(page, left)]
    assert "Rubber — 0.8, estimate" in texts and "Nitrile — 0.8, estimate" in texts       # ruling P27: they read the same
    assert "HDPE / UHMW — 0.2, estimate" in texts and texts[-1] == "My own number…"
    assert page.input_value(left) == ""                                                   # the default friction
    assert texts[0] == "Default — 1.0 (MuJoCo's default; the larger of pad and piece applies)"   # ruling P37
    overlay = path.parent / "parts" / "grabber" / "scrimmage-edits.toml"
    page.select_option(left, "nitrile")
    _wait_file(lambda: overlay.is_file() and _toml(overlay)["body"]["jaw_left"]["grip"] == "nitrile", overlay)
    page.wait_for_function("__scrimmageTest.state?.palette?.grips['grabber.jaw_left'] === 'nitrile'")
    page.wait_for_function(f"document.querySelector(\"{left}\").value === 'nitrile'")
    # my own number: a box for a measured friction
    page.select_option(left, "own")
    own = "#test-setup [data-grip-own='grabber.jaw_left']"
    page.wait_for_selector(own)
    page.fill(own, "1.05")
    page.press(own, "Enter")
    _wait_file(lambda: _toml(overlay)["body"]["jaw_left"]["grip"] == 1.05, overlay)
    page.wait_for_function("__scrimmageTest.state?.palette?.grips['grabber.jaw_left'] === 1.05")
    page.wait_for_function(f"document.querySelector(\"{own}\") && document.querySelector(\"{own}\").value === '1.05'")
    # Try materials…: one per part (ruling P32); every pad first, then each pad alone; materials are ticked, not from
    # and to
    assert page.locator("#test-setup [data-try^='grip-']").count() == 1
    page.click("#test-setup [data-try='grip-grabber']")
    page.wait_for_selector("#test-sweep-dialog[open]")
    assert [c["target"] for c in page.evaluate("__scrimmageTest.sweepFor")] == [
        {"grip": "grabber"}, {"grip": "grabber.jaw_left"}, {"grip": "grabber.jaw_right"}]
    assert page.is_hidden("#test-sweep-range") and page.is_hidden("#test-sweep-list")
    assert page.inner_text("#test-sweep-limit") == "The test runs once for each material you tick; your files don't change."
    boxes = page.eval_on_selector_all("#test-sweep-materials input[type=checkbox]", "bs => bs.map(b => b.value)")
    assert boxes == page.evaluate("__scrimmageTest.state.palette.grip_materials.map(m => m[0])")
    for b in boxes:
        if b not in ("nitrile", "grip-tape"):
            page.uncheck(f"#test-sweep-materials input[value='{b}']")
    sent = []
    page.on("request", lambda r: sent.append(r.post_data_json) if r.url.endswith("/api/test/sweep") else None)
    page.click("#test-sweep-go")
    page.wait_for_function("__scrimmageTest.state.sweeps.length === 1 && __scrimmageTest.state.running === null",
                           timeout=180000)
    assert sent[0] == {"target": {"grip": "grabber"}, "values": ["nitrile", "grip-tape"]}
    # the floor spread offers the coral's tip, and says what tip and facing mean for it (ruling P30)
    assert page.query_selector("#test-spread-tip_deg-on")
    floor = page.inner_text("#test-setup .test-setup-floor")
    assert "Tipped up (degrees: 0 lying, 90 standing)" in floor and "Facing (degrees)" in floor
    assert "standing on end" in page.inner_text("#test-setup .test-setup-floor .hint")
    # ruling P31: with a grabber, the station blocks wait until it holds a piece
    assert page.inner_text("#test-setup .test-setup-starter .hint") == (
        "Start feeding, wait until the grabber holds a piece, stop feeding: added at the end of the test.")


MIXED_FIELD = """[range]
name = "a mixed field"
ball = "2025-algae"

[piece.coral]
preset = "2025-coral"

[[floor_balls]]
at = [[3.0, 6.5]]

[[floor_balls]]
at = [[3.0, 7.0]]
kind = "coral"

[[station]]
name = "feeder"
release = [1.523, 4.0, 1.0]
heading_deg = 0.0
speed = 0.0
kind = "coral"

[start.at_station]
pose = [1.183, 4.0, 180.0]
"""


def test_a_mixed_field_shows_each_stations_kind(test_page, tmp_path):
    """A field with two kinds: the station's legend says the kind it feeds, a line counts the floor pieces by kind,
    and a station feeding a coral has tip and turn boxes."""
    (tmp_path / "mixed.toml").write_text(MIXED_FIELD, encoding="utf-8")
    (tmp_path / "robot.toml").write_text(new_config("standin") + ARM + '\n[range]\nfile = "mixed.toml"\nstart = "at_station"\n',
                                         encoding="utf-8")
    path = tmp_path / "t.test.toml"
    path.write_text('[test]\nrobot = "robot.toml"\n\n[[block]]\ndo = "wait"\nseconds = 0.2\n', encoding="utf-8")
    page, _ = test_page(path=path)
    _open_setup(page)
    page.wait_for_selector("#test-setup [data-station='feeder']")
    assert page.inner_text("#test-setup [data-station='feeder'] legend") == "Station: feeder (coral)"
    assert page.inner_text("#test-floor-kinds") == "On the floor: 1 algae, 1 coral"
    assert page.query_selector("#test-piece") is None                     # this field keeps its own pieces
    for key in ("tip_deg", "turn_deg", "spread_tip_deg", "spread_turn_deg"):
        assert page.query_selector(f"#test-station-feeder-{key}"), key
    # ruling P30: tip and facing, each with how much it varies, then the extra tumble last
    labels = page.eval_on_selector_all("#test-setup [data-station='feeder'] .test-setup-grid > :is(label, .test-setup-label)",
                                       "ls => ls.map(l => l.textContent)")
    assert labels[-5:] == ["Tipped up (degrees: 0 lying, 90 standing)", "Tipped up varies by (± degrees)",
                           "Facing (degrees from the feed direction)", "Facing varies by (± degrees)",
                           "Extra tumble (± degrees)"]
    page.fill("#test-station-feeder-tip_deg", "90")
    page.press("#test-station-feeder-tip_deg", "Enter")
    _wait_file(lambda: _toml(path).get("setup", {}).get("station", {}).get("feeder", {}).get("tip_deg") == 90, path)
    page.click("#test-setup [data-try='station-feeder-spread_turn_deg']")
    page.wait_for_selector("#test-sweep-dialog[open]")
    assert page.evaluate("__scrimmageTest.sweepFor[0].target") == {"station": "feeder", "key": "spread_turn_deg"}
    page.click("#test-sweep-dialog [data-close]")


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_pieces_setup_meets_wcag_aa(test_page, tmp_path, scheme):
    page, _ = test_page(path=_reef(tmp_path), scheme=scheme)
    _open_setup(page)
    page.wait_for_selector("#test-setup [data-grip='grabber.jaw_left']")
    page.wait_for_selector("#test-spread-tip_deg-on")
    page.wait_for_timeout(200)
    assert page.evaluate(f"({CONTRAST_JS}).check(document.querySelector('#test-setup'))") == []
    page.click("#test-setup [data-try='grip-grabber']")
    page.wait_for_selector("#test-sweep-dialog[open]")
    page.wait_for_timeout(200)
    assert page.evaluate(f"({CONTRAST_JS}).check(document.querySelector('#test-sweep-dialog'))") == []


# ---- pieces beyond balls: the run panel (a slip's mark, the seated depth, the grip notes) ---------------------------

def _slip_test(tmp_path):
    """The hand-written grabber (tests/pieces_helpers.py) squeezing the coral too lightly (0.2 V): it slips out while
    the arm swings up, and the held check fails."""
    from pieces_helpers import blocks as grab_blocks, grab_test
    return grab_test(tmp_path / "slip", grab_blocks(0.2))


def _peg_test(tmp_path):
    """A coral dropped standing on end over a 4 in peg (tests/test_blocks_placed.py): no piece on the peg until it
    lands, then seated 4.0 in of 4.0 in."""
    from pieces_helpers import grab_test, wait
    from test_blocks_placed import FEED, PEG_RANGE, expect
    folder = tmp_path / "peg"
    path = grab_test(folder, wait(0.5) + FEED + wait(2.0) + expect('seated = { on = "peg", at_least_in = 3 }'))
    (folder / "grab.toml").write_text(PEG_RANGE, encoding="utf-8")
    path.write_text(path.read_text(encoding="utf-8").replace('chart = ["grabber.arm"]', 'chart = ["seated.peg"]'),
                    encoding="utf-8")
    return path


def test_a_slip_is_marked_and_jumps_the_replay(test_page, tmp_path):
    page, _ = test_page(path=_slip_test(tmp_path))
    _run(page, "001")
    res = _result(page, "001")
    assert res["status"] == "check failed", res["outcome"]
    (mark,) = res["marks"]
    assert mark["kind"] == "slip"
    assert page.evaluate("__scrimmageTest.replay.marks") == res["marks"]
    marks = page.locator("#test-slip-marks .test-slip-mark")
    assert marks.count() == 1
    assert marks.first.get_attribute("title") == mark["text"]
    assert marks.first.get_attribute("aria-label") == mark["text"]
    assert page.evaluate("__scrimmageTest.replay.time") < mark["t"] - 1     # the replay shows the start
    marks.first.click()
    assert page.evaluate("__scrimmageTest.replay.time") == pytest.approx(mark["t"], abs=1 / 30)
    assert page.evaluate("__scrimmageTest.replay.outlined") == mark["ball"]
    assert "test-slip-mark-on" in marks.first.get_attribute("class")


def test_a_grip_note_says_uncalibrated(test_page, tmp_path):
    page, _ = test_page(path=_slip_test(tmp_path))
    _run(page, "001")
    notes = _result(page, "001")["notes"]
    assert notes and "UNCALIBRATED" in notes[0]
    page.wait_for_selector("#test-run-notes", state="visible")
    assert page.eval_on_selector_all("#test-run-notes li", "ls => ls.map(l => l.textContent)") == notes
    # a run with nothing gripped has no notes
    page2, _ = test_page()
    _run(page2, "001")
    assert page2.is_hidden("#test-run-notes")


# how many pixels of a plot's column at time t have the run line's color: [plot selector, the chart's start, t]
COLUMN_HITS = """([sel, t0, t]) => {
  const c = document.querySelector(sel), dpr = window.devicePixelRatio || 1;
  const copy = Object.assign(document.createElement('canvas'), {width: c.width, height: c.height});
  const ctx = copy.getContext('2d', {willReadFrequently: true});    // (a fresh copy: no readback warning)
  ctx.drawImage(c, 0, 0);
  const tEnd = Number(c.dataset.tend), w = c.width / dpr;
  const x = Math.round((44 + (t - t0) / (tEnd - t0) * (w - 44 - 8)) * dpr);
  const run = __scrimmageTest.replay.chart.colors.run.replace('#', '');
  const want = [0, 2, 4].map((i) => parseInt(run.slice(i, i + 2), 16));
  const px = ctx.getImageData(x, 0, 1, c.height).data;
  let hits = 0;
  for (let y = 0; y < c.height; y++) if ([0, 1, 2].every((i) => Math.abs(px[4 * y + i] - want[i]) < 40)) hits++;
  return hits;
}"""


def test_the_seated_line_has_a_gap_while_off_the_rod(test_page, tmp_path):
    page, _ = test_page(path=_peg_test(tmp_path))
    _run(page, "001")
    sig = _result(page, "001")["signals"]
    s, ts = sig["seated.peg"], sig["t"]
    assert s[0] is None and s[-1] == pytest.approx(4.0, abs=0.05)
    first = next(k for k, v in enumerate(s) if v is not None)
    plot = "#test-chart canvas[data-signal='seated.peg']"
    page.wait_for_selector(plot)
    # the run's line starts where the coral first went on the peg, not at 0 s
    segments = json.loads(page.get_attribute(plot, "data-segments"))
    assert segments and segments[0][0] == pytest.approx(ts[first])
    # no line drawn to 0 before then: the column halfway through the empty samples has none of the line's color
    assert page.evaluate(COLUMN_HITS, [plot, ts[0], ts[first // 2]]) == 0
    assert page.evaluate(COLUMN_HITS, [plot, ts[0], ts[-1] - 0.3]) > 0     # (the check sees the line where it is)
    # the latest depth in words beside the outcome; the plot in inches
    assert page.inner_text("#test-seated") == "seated 4 in of 4 in on peg"
    assert page.inner_text("#test-chart .test-plot-title") == "seated.peg (in)"
    # in Metric the chart's axis is in mm (the signal stays inches on the wire), at once
    page_units(page, "metric")
    page.wait_for_function("document.querySelector('#test-chart .test-plot-title').textContent === 'seated.peg (mm)'")
    assert _result(page, "001")["signals"]["seated.peg"][-1] == pytest.approx(4.0, abs=0.05)
    # the fed coral is placed on the peg (controller ruling P33), not missed: the sentence, the summary and its mark
    assert page.inner_text("#test-outcome") == "1 of 1 placed on peg."
    # no hopper named: no "0 in" (as the sentence)
    assert page.inner_text("#test-feeds-summary") == "Fed pieces: 1 placed · 0 stuck · 0 missed"
    mark = page.locator("#test-feed-marks .test-feed-mark")
    assert mark.count() == 1 and mark.get_attribute("data-outcome") == "placed"
    assert mark.get_attribute("title").endswith(": placed on peg")


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_slip_mark_is_3_to_1_on_its_background(test_page, tmp_path, scheme):
    """WCAG 1.4.11 for the slip mark (a cross with no text): its color against the panel behind it; and the run column
    with it, the seated words and the notes shown meets AA."""
    page, _ = test_page(path=_slip_test(tmp_path), scheme=scheme)
    _run(page, "001")
    colors = page.evaluate("__scrimmageTest.replay.markColors")
    assert set(colors) == {"slip", "bg"}
    assert _hex_ratio(colors["slip"], colors["bg"]) >= 3, colors
    assert page.is_visible("#test-slip-marks .test-slip-mark") and page.is_visible("#test-run-notes")
    assert page.evaluate(f"({CONTRAST_JS}).check(document.querySelector('#test-run-col'))") == []


# ---- turrets, cylinders, goals and air (sub-project 23) --------------------------------------------------------------
TURRET_CYLINDER = """
[[part]]
name = "turret"
stock = "turret"
attach = "drive.top"
ids = { turn = "PWM:3" }

[[part]]
name = "cyl"
stock = "cylinder"
attach = "drive.top"
pos = [0.15, 0.1, 0.0]
"""
ON_THE_2026_FIELD = '\n[range]\nfile = "2026"\nstart = "blue_center"\n'
AIR_BLOCKS = """
[[block]]
do = "aim"
turret = "turret"
at = "hub_red"

[[block]]
do = "set_cylinder"
cylinder = "cyl"
to = "off"

[[block]]
do = "wait_until"
until = { scored = { goal = "hub_blue", at_least = 3 } }
timeout = 5.0

[[block]]
do = "expect"
that = { aimed = { turret = "turret", at = "hub_red", within_deg = 4.5 } }

[[block]]
do = "expect"
that = { cylinder = { cylinder = "cyl", is = "retracted" } }
throughout = true

[[block]]
do = "expect"
that = { pressure = { side = "working", below = 55.0 } }

[[block]]
do = "expect"
that = { pressure = { above = 70.0 } }
"""
NEW_KINDS = ("aim", "set_cylinder", "cond_scored", "cond_aimed", "cond_cylinder", "cond_pressure")


def _turret_test(tmp_path, blocks, field=ON_THE_2026_FIELD):
    (tmp_path / "robot.toml").write_text(new_config("standin") + ARM + TURRET_CYLINDER + field, encoding="utf-8")
    path = tmp_path / "t.test.toml"
    path.write_text(f'[test]\nrobot = "robot.toml"\n{blocks}', encoding="utf-8")
    return path


def test_the_aim_cylinder_scored_and_air_blocks_show_only_on_a_robot_and_field_that_have_them(test_page, tmp_path):
    page, path = test_page()
    types = _flyout_types(page)
    assert not set(NEW_KINDS) & set(types), types
    robot = path.parent / "robot.toml"
    base = robot.read_text(encoding="utf-8")
    # a turret and a cylinder, no field: the cylinder's blocks, but nothing to aim at or score in
    robot.write_text(base + TURRET_CYLINDER, encoding="utf-8")
    page.wait_for_function("__scrimmageTest.state?.palette?.cylinders.length === 1")
    types = _flyout_types(page)
    assert {"set_cylinder", "cond_cylinder", "cond_pressure"} <= set(types), types
    assert not {"aim", "cond_aimed", "cond_scored"} & set(types), types
    robot.write_text(base + TURRET_CYLINDER + ON_THE_2026_FIELD, encoding="utf-8")
    page.wait_for_function("__scrimmageTest.state?.palette?.goals.length === 2")
    types = _flyout_types(page)
    assert set(NEW_KINDS) <= set(types), types
    goals = page.evaluate("""(() => {
      const fl = __scrimmageTest.workspace.getFlyout().getWorkspace();
      return fl.getTopBlocks(true).find(b => b.type === 'cond_scored').getField('GOAL').getOptions(false);
    })()""")
    assert goals == [["any goal", "any"], ["hub_blue", "hub_blue"], ["hub_red", "hub_red"]]


def test_the_aim_cylinder_scored_and_air_blocks_round_trip_exactly(test_page, tmp_path):
    page, _ = test_page(path=_turret_test(tmp_path, AIR_BLOCKS))
    st = page.evaluate("__scrimmageTest.state.test")
    assert [b["do"] for b in st["blocks"]] == ["aim", "set_cylinder", "wait_until", "expect", "expect", "expect", "expect"]
    assert page.evaluate("__scrimmageTest.toJSON()") == st
    types = page.evaluate("__scrimmageTest.workspace.getAllBlocks(false).map(b => b.type)")
    assert set(NEW_KINDS) <= set(types), types
    texts = page.evaluate("__scrimmageTest.workspace.getAllBlocks(false).filter(b => b.type === 'cond_pressure')"
                          ".map(b => b.toString())")
    assert texts == ["working air pressure below 55 psi", "stored air pressure above 70 psi"], texts
    # within_deg must be more than 0 (program.py): the box goes no lower than 0.1
    assert page.evaluate("__scrimmageTest.workspace.getAllBlocks(false).find(b => b.type === 'cond_aimed')"
                         ".getField('WITHIN').getMin()") == 0.1


# Join a copy of each flyout block below the test's last block; an expect gets the named check in place of its own.
BUILD_FROM_FLYOUT = """(items) => {
  const B = window.Blockly, ws = __scrimmageTest.workspace;
  const fl = ws.getFlyout().getWorkspace();
  const copy = (type) => B.serialization.blocks.append(
    B.serialization.blocks.save(fl.getTopBlocks(true).find(b => b.type === type)), ws);
  for (const [type, check] of items) {
    const b = copy(type);
    if (check) {
      b.getInputTargetBlock('COND').dispose();
      b.getInput('COND').connection.connect(copy(check).outputConnection);
    }
    const top = ws.getTopBlocks(true).find(t => t !== b && !t.outputConnection);
    const last = top.getDescendants(false).filter(x => !x.outputConnection && !x.getNextBlock()).at(-1);
    last.nextConnection.connect(b.previousConnection);
  }
}"""


def test_aim_set_cylinder_and_the_new_checks_from_the_palette_save_as_the_test_file_reads_them(test_page, tmp_path):
    from scrimmage.blocks.program import load
    page, path = test_page(path=_turret_test(tmp_path, '[[block]]\ndo = "wait"\nseconds = 0.2\n'))
    page.evaluate(BUILD_FROM_FLYOUT, [["aim", None], ["set_cylinder", None], ["expect", "cond_scored"],
                                      ["expect", "cond_aimed"], ["expect", "cond_cylinder"], ["expect", "cond_pressure"]])
    page.wait_for_function("__scrimmageTest.state.test.blocks.length === 7")
    page.wait_for_function("document.querySelector('#test-saved').textContent === '✓ All changes saved'")
    blocks = load(path).blocks
    assert [(b.do, b.args) for b in blocks[1:3]] == [("aim", {"turret": "turret", "at": "hub_blue"}),
                                                     ("set_cylinder", {"cylinder": "cyl", "to": "extend"})]
    checks = [(b.args["that"].kind, b.args["that"].args) for b in blocks[3:]]
    assert checks == [("scored", {"goal": "any", "at_least": 1}),
                      ("aimed", {"turret": "turret", "at": "hub_blue", "within_deg": 2.0}),
                      ("cylinder", {"cylinder": "cyl", "is": "extended"}),
                      ("pressure", {"side": "stored", "above": 60.0})]
    # the file's blocks are the editor's
    assert page.evaluate("__scrimmageTest.toJSON()") == page.evaluate("__scrimmageTest.state.test")


EXTEND_CYLINDER = """
[[block]]
do = "set_cylinder"
cylinder = "cyl"
to = "extend"

[[block]]
do = "wait"
seconds = 0.5
"""


def test_a_cylinder_run_says_how_the_air_went_and_the_replay_draws_the_cylinder_moving(test_page, tmp_path):
    page, _ = test_page(path=_turret_test(tmp_path, EXTEND_CYLINDER, field=""))
    _run(page, "001")
    res = _result(page, "001")
    assert res["lines"] and res["lines"][0].startswith("air: 120 psi at the start")
    assert page.inner_text("#test-totals") == "\n".join(_sentence(s) for s in res["lines"])
    start = page.evaluate("__scrimmageTest.replay.cylinders")
    assert [c["name"] for c in start] == ["cyl"]
    box = page.locator("#test-scrub").bounding_box()
    y = box["y"] + box["height"] / 2
    page.mouse.move(box["x"] + 4, y)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] + 20, y, steps=5)
    page.mouse.up()
    end = page.evaluate("__scrimmageTest.replay.cylinders")
    stroke = 0.1524
    assert start[0]["barrel"] == pytest.approx(0.3 * stroke + 0.05, abs=1e-3)      # retracted (its stop is soft)
    assert end[0]["barrel"] == pytest.approx(0.3 * stroke + 0.05, abs=1e-6)
    assert start[0]["rod"] == pytest.approx(0, abs=2e-3)
    assert end[0]["rod"] == pytest.approx(stroke, abs=5e-3)     # out to its stop


# ---- moving elements, clearance and the partner (sub-project 24) ----------------------------------------------------
ON_THE_DEFENSES = '\n[range]\nfile = "2016-defenses"\nstart = "portcullis"\n'
ELEMENT_BLOCKS = """
[setup]
partner = { ahead_in = 80, heading_deg = 180.0, brake = false }

[[block]]
do = "wait_until"
until = { element = { element = "portcullis", above = 6.5 } }
timeout = 3.0

[[block]]
do = "expect"
that = { element = { element = "drawbridge", below = 12.0 } }

[[block]]
do = "expect"
that = { clears = { element = "trench", at_least_in = 2.5 } }
throughout = true

[[block]]
do = "expect"
that = { partner_lifted = { at_least_in = 3.0, level_within_deg = 4.0 } }

[[block]]
do = "expect"
that = { partner_lifted = { at_least_in = 1.5 } }

[[block]]
do = "expect"
that = { partner_moved = { at_least_in = 10.0 } }
"""
MOVING_KINDS = ("cond_element", "cond_clears", "cond_partner_lifted", "cond_partner_moved")


def _defenses_test(tmp_path, blocks, field=ON_THE_DEFENSES):
    (tmp_path / "robot.toml").write_text(new_config("standin") + ARM + field, encoding="utf-8")
    path = tmp_path / "t.test.toml"
    path.write_text(f'[test]\nrobot = "robot.toml"\n{blocks}', encoding="utf-8")
    return path


def _units(page):
    """Each element check's element and the unit it shows."""
    return page.evaluate("__scrimmageTest.workspace.getAllBlocks(false).filter(b => b.type === 'cond_element')"
                         ".map(b => [b.getFieldValue('ELEMENT'), b.getField('UNIT').getText()])")


def test_the_element_clears_and_partner_checks_show_only_where_they_apply(test_page, tmp_path):
    page, path = test_page()
    types = _flyout_types(page)
    assert not set(MOVING_KINDS) & set(types), types       # the plain field: no moving element, no partner
    robot = path.parent / "robot.toml"
    robot.write_text(robot.read_text(encoding="utf-8") + ON_THE_DEFENSES, encoding="utf-8")
    page.wait_for_function("__scrimmageTest.state?.palette?.moving_elements.length > 0")
    types = _flyout_types(page)
    assert {"cond_element", "cond_clears"} <= set(types), types
    assert not {"cond_partner_lifted", "cond_partner_moved"} & set(types), types
    options = page.evaluate("""(() => {
      const fl = __scrimmageTest.workspace.getFlyout().getWorkspace();
      const opts = (t) => fl.getTopBlocks(true).find(b => b.type === t).getField('ELEMENT').getOptions(false).map(o => o[1]);
      return [opts('cond_element'), opts('cond_clears')];
    })()""")
    moving = [e["name"] for e in page.evaluate("__scrimmageTest.state.palette.moving_elements")]
    assert options[0] == moving and "portcullis" in moving and "portcullis_post_left" not in moving
    assert options[1] == page.evaluate("__scrimmageTest.state.palette.elements")


def test_the_element_clears_and_partner_checks_round_trip_exactly(test_page, tmp_path):
    page, _ = test_page(path=_defenses_test(tmp_path, ELEMENT_BLOCKS))
    st = page.evaluate("__scrimmageTest.state.test")
    assert st["setup"]["partner"] == {"ahead_in": 80, "heading_deg": 180.0, "brake": False}
    assert page.evaluate("__scrimmageTest.toJSON()") == st
    types = page.evaluate("__scrimmageTest.workspace.getAllBlocks(false).map(b => b.type)")
    assert set(MOVING_KINDS) <= set(types), types
    # the unit follows the element: the portcullis slides (in), the drawbridge swings (°)
    assert _units(page) == [["portcullis", "in"], ["drawbridge", "°"]]
    # trench isn't on this field: kept, and marked
    clears = page.evaluate("__scrimmageTest.workspace.getAllBlocks(false).find(b => b.type === 'cond_clears')"
                           ".getField('ELEMENT').getText()")
    assert clears == "trench (not on the field)"
    # level within's degrees show only while it is ticked
    lifted = """__scrimmageTest.workspace.getAllBlocks(false).filter(b => b.type === 'cond_partner_lifted')
      .map(b => [b.getFieldValue('LIFT'), b.getFieldValue('LEVEL'), b.getField('WITHIN').isVisible(),
                 b.getField('DEG').isVisible()])"""
    assert page.evaluate(lifted) == [[3, "TRUE", True, True], [1.5, "FALSE", False, False]]
    page.evaluate("__scrimmageTest.workspace.getAllBlocks(false).filter(b => b.type === 'cond_partner_lifted')[1]"
                  ".setFieldValue('TRUE', 'LEVEL')")
    assert page.evaluate(lifted)[1] == [1.5, "TRUE", True, True]
    # picking a hinged element turns the unit to degrees
    page.evaluate("__scrimmageTest.workspace.getAllBlocks(false).find(b => b.type === 'cond_element')"
                  ".setFieldValue('sally_port', 'ELEMENT')")
    assert _units(page)[0] == ["sally_port", "°"]


def test_a_clears_check_at_its_exact_limit_round_trips_in_metric(test_page, tmp_path):
    """A15: clears' limit (19.6 in) shown in metric is 497.84 mm exactly: the limit typed there writes 19.6 in (not
    refused as over it), and more is held at the limit by the block."""
    from browser_harness import page_units
    blocks = '[[block]]\ndo = "expect"\nthat = { clears = { element = "trench", at_least_in = 2.5 } }\nthroughout = true\n'
    page, path = test_page(path=_defenses_test(tmp_path, blocks))
    clears = "__scrimmageTest.workspace.getAllBlocks(false).find(b => b.type === 'cond_clears')"
    page_units(page, "metric")
    page.wait_for_function(f"({clears}).getFieldValue('CLEAR') === 63.5")
    assert page.evaluate(f"({clears}).getField('CLEAR').getMax()") == 497.84
    page.evaluate(f"({clears}).setFieldValue(497.84, 'CLEAR')")
    _wait_file(lambda: _file_blocks(path)[0]["that"]["clears"]["at_least_in"] == 19.6, path)
    page.evaluate(f"({clears}).setFieldValue(600, 'CLEAR')")
    assert page.evaluate(f"({clears}).getFieldValue('CLEAR')") == 497.84
    page_units(page, "imperial")
    page.wait_for_function(f"({clears}).getFieldValue('CLEAR') === 19.6")
    assert page.evaluate(f"({clears}).getField('CLEAR').getMax()") == 19.6


def test_the_new_checks_from_the_palette_save_as_the_test_file_reads_them(test_page, tmp_path):
    from scrimmage.blocks.program import load
    page, path = test_page(path=_defenses_test(tmp_path, '[setup]\npartner = { ahead_in = 80 }\n\n'
                                                         '[[block]]\ndo = "wait"\nseconds = 0.2\n'))
    page.wait_for_function("__scrimmageTest.state?.palette?.partner === true")
    page.evaluate(BUILD_FROM_FLYOUT, [["expect", "cond_element"], ["expect", "cond_clears"],
                                      ["expect", "cond_partner_lifted"], ["expect", "cond_partner_moved"]])
    page.wait_for_function("__scrimmageTest.state.test.blocks.length === 5")
    page.wait_for_function("document.querySelector('#test-saved').textContent === '✓ All changes saved'")
    first = page.evaluate("__scrimmageTest.state.palette.moving_elements[0].name")
    field = page.evaluate("__scrimmageTest.state.palette.elements[0]")
    checks = [(b.args["that"].kind, b.args["that"].args) for b in load(path).blocks[1:]]
    assert checks == [("element", {"element": first, "above": 10.0}),
                      ("clears", {"element": field, "at_least_in": 2.0}),
                      ("partner_lifted", {"at_least_in": 2.0, "level_within_deg": None}),
                      ("partner_moved", {"at_least_in": 6.0})]
    assert page.evaluate("__scrimmageTest.toJSON()") == page.evaluate("__scrimmageTest.state.test")


def test_a_clearance_hint_shows_and_run_stays_on(test_page, tmp_path):
    """Fix 1: the stock arm has collide off, so a clears check on it shows a hint, not a problem: Run stays on."""
    clears = '[[block]]\ndo = "expect"\nthat = { clears = { element = "portcullis", at_least_in = 1.0 } }\n'
    page, _ = test_page(path=_defenses_test(tmp_path, clears))
    page.wait_for_selector("#test-hints-wrap:not([hidden])")
    assert "arm has collide off, so it isn't measured" in page.inner_text("#test-hints")
    assert page.is_hidden("#test-problems-wrap")
    assert page.is_enabled("#test-run")


def _partner_setup(path):
    return _toml(path).get("setup", {}).get("partner")


def test_setups_partner_robot_writes_and_clears_setup_partner(test_page, tmp_path):
    page, path = test_page()
    _open_setup(page)
    assert not page.is_checked("#test-partner") and not page.is_visible("#test-partner-ahead")
    assert "cond_partner_moved" not in _flyout_types(page)
    page.check("#test-partner")
    _wait_file(lambda: _partner_setup(path) == {"ahead_in": 60.0, "heading_deg": 0.0, "brake": True}, path)
    page.wait_for_function("__scrimmageTest.state?.palette?.partner === true")
    assert {"cond_partner_lifted", "cond_partner_moved"} <= set(_flyout_types(page))
    page.fill("#test-partner-ahead", "72")
    page.press("#test-partner-ahead", "Enter")
    _wait_file(lambda: (_partner_setup(path) or {}).get("ahead_in") == 72, path)
    assert page.eval_on_selector_all("#test-partner-facing option", "os => os.map(o => o.textContent)") == [
        "the same way", "toward me", "sideways"]
    page.select_option("#test-partner-facing", "180")
    _wait_file(lambda: (_partner_setup(path) or {}).get("heading_deg") == 180, path)
    page.uncheck("#test-partner-brake")
    _wait_file(lambda: (_partner_setup(path) or {}).get("brake") is False, path)
    assert _partner_setup(path) == {"ahead_in": 72.0, "heading_deg": 180.0, "brake": False}
    page.uncheck("#test-partner")
    _wait_file(lambda: "partner" not in _toml(path).get("setup", {}), path)
    page.wait_for_function("__scrimmageTest.state?.palette?.partner === false")
    assert "cond_partner_moved" not in _flyout_types(page)


def test_setups_partner_robot_off_writes_false_over_the_configs_own(test_page, tmp_path):
    page, path = test_page(path=_defenses_test(tmp_path, SPIN, field="\n[partner]\nstart = [5, 4, 0]\n"))
    _open_setup(page)
    assert page.is_checked("#test-partner")              # the robot config's own partner
    page.uncheck("#test-partner")
    _wait_file(lambda: _partner_setup(path) is False, path)
    page.wait_for_function("__scrimmageTest.state?.palette?.partner === false")
    page.check("#test-partner")
    _wait_file(lambda: "partner" not in _toml(path).get("setup", {}), path)       # the config's own again


def test_setup_hangs_the_partner_on_a_chain(test_page, tmp_path):
    """K5 D6: on a field with a chain, the partner box's Hangs on lists "no" and the chains; picking one and typing
    along writes `[setup] partner = { hang, along_in }`, and hides the boxes a hanging partner has no use for."""
    chain = Path(__file__).resolve().parent / "data" / "chain"
    for f in chain.iterdir():
        shutil.copy(f, tmp_path)
    path = tmp_path / "t.test.toml"
    path.write_text('[test]\nrobot = "robot.toml"\n' + SPIN, encoding="utf-8")
    page, path = test_page(path=path)
    _open_setup(page)
    page.check("#test-partner")
    _wait_file(lambda: _partner_setup(path) == {"ahead_in": 60.0, "heading_deg": 0.0, "brake": True}, path)
    hang = page.locator("#test-partner-hang")
    expect(hang).to_be_visible()
    assert hang.locator("option").all_text_contents() == ["no", "chain_blue_center"]
    page.select_option("#test-partner-hang", "chain_blue_center")
    expect(page.locator("#test-partner-along")).to_be_visible()
    expect(page.locator("#test-partner-ahead")).to_be_hidden()
    expect(page.locator("#test-partner-facing")).to_be_hidden()
    expect(page.locator("#test-partner-brake")).to_be_hidden()
    expect(page.locator("#test-partner-along")).to_have_value("18")      # the default, inside the STAGE legs
    expect(page.locator("#test-partner-across")).to_have_value("-2")     # clear of the STAGE core, on the chain's left
    page.fill("#test-partner-along", "17.7")
    page.press("#test-partner-along", "Enter")
    _wait_file(lambda: _partner_setup(path) == {"hang": "chain_blue_center", "along_in": 17.7, "across_in": -2}, path)
    page.select_option("#test-partner-hang", "")
    expect(page.locator("#test-partner-ahead")).to_be_visible()
    expect(page.locator("#test-partner-along")).to_be_hidden()
    _wait_file(lambda: _partner_setup(path) == {"ahead_in": 60.0, "heading_deg": 0.0, "brake": True}, path)


def test_setup_shows_the_robot_files_hanging_partner(test_page, tmp_path):
    """I2: the robot file's own `[partner] hang` shows in Setup as it is (the chain, along and across), and a first
    edit writes Setup's own hanging partner from it."""
    chain = Path(__file__).resolve().parent / "data" / "chain"
    for f in chain.iterdir():
        shutil.copy(f, tmp_path)
    rng = tmp_path / "range.toml"
    rng.write_text(re.sub(r'\[\[obstacle\]\]\nname = "stage_blue_leg2".*?\n\n', "", rng.read_text(encoding="utf-8"),
                          flags=re.S), encoding="utf-8")       # the leg passes through a partner 0.9 m along
    robot = tmp_path / "robot.toml"
    hang = '\n[partner]\nhang = { hold = "chain_blue_center", along = 0.9, across = -0.05 }\n'
    robot.write_text(robot.read_text(encoding="utf-8") + hang, encoding="utf-8")
    path = tmp_path / "t.test.toml"
    path.write_text('[test]\nrobot = "robot.toml"\n' + SPIN, encoding="utf-8")
    page, path = test_page(path=path)
    _open_setup(page)
    expect(page.locator("#test-partner")).to_be_checked()
    expect(page.locator("#test-partner-hang")).to_have_value("chain_blue_center")
    expect(page.locator("#test-partner-along")).to_have_value(re.compile(r"^35\.433"))       # 0.9 m
    expect(page.locator("#test-partner-across")).to_have_value("-1.969")                    # -0.05 m (-1.9685 in)
    expect(page.locator("#test-partner-ahead")).to_be_hidden()
    page.fill("#test-partner-along", "30")
    page.press("#test-partner-along", "Enter")
    _wait_file(lambda: _partner_setup(path) == {"hang": "chain_blue_center", "along_in": 30, "across_in": -1.968504},
               path)


def test_setup_has_no_hangs_on_without_a_chain(test_page, tmp_path):
    page, _ = test_page()
    _open_setup(page)
    page.check("#test-partner")
    expect(page.locator("#test-partner-ahead")).to_be_visible()
    expect(page.locator("#test-partner-hang")).to_have_count(0)

CLEARS_PORTCULLIS = """
[[block]]
do = "wait"
seconds = 0.2

[[block]]
do = "expect"
that = { clears = { element = "portcullis", at_least_in = 1.0 } }
"""


def test_a_clears_run_shows_its_clearance_line_and_the_chart_offers_the_others(test_page, tmp_path):
    page, path = test_page(path=_defenses_test(tmp_path, CLEARS_PORTCULLIS))
    _run(page, "001")
    res = _result(page, "001")
    assert "portcullis: never within 20 in" in res["lines"], res["lines"]
    assert "Portcullis: never within 20 in." in page.inner_text("#test-totals").split("\n")
    measured = page.eval_on_selector_all("#test-signals [data-signal^='clearance.']", "bs => bs.map(b => b.dataset.signal)")
    elements = page.evaluate("__scrimmageTest.state.palette.elements")
    assert sorted(measured) == sorted(f"clearance.{e}" for e in elements)
    # one the run didn't measure: picking it puts it in the test's chart, with the default signals, for the next run
    sel = "#test-signals [data-signal='clearance.drawbridge']"
    assert page.get_attribute(sel, "aria-pressed") == "false"
    shown = page.evaluate("__scrimmageTest.replay.chart.signals")
    page.click(sel)
    _wait_file(lambda: "clearance.drawbridge" in _toml(path)["test"].get("chart", []), path)
    assert _toml(path)["test"]["chart"] == [*shown, "clearance.drawbridge"]
    page.wait_for_function(f"document.querySelector({sel!r}).getAttribute('aria-pressed') === 'true'")
    page.click(sel)                                                  # and out again
    _wait_file(lambda: _toml(path)["test"]["chart"] == shown, path)
    page.click(sel)
    _wait_file(lambda: "clearance.drawbridge" in _toml(path)["test"].get("chart", []), path)
    page.wait_for_function("document.querySelector('#test-saved').textContent === '✓ All changes saved'")
    _run(page, "002")
    assert "clearance.drawbridge" in _result(page, "002")["signals"]
    assert "clearance.drawbridge" in page.evaluate("__scrimmageTest.replay.chart.signals")
    assert page.get_attribute(sel, "aria-pressed") == "true"


# ---- sensors (sub-project 26) ---------------------------------------------------------------------------------------
SENSOR_CHECKS = """
[[block]]
do = "wait_until"
until = { sensor = { sensor = "mouth", is = "on" } }
timeout = 3.0

[[block]]
do = "expect"
that = { sensor = { sensor = "eye", is = "off", sees = "red" } }

[[block]]
do = "expect"
that = { sensor = { sensor = "eye", is = "on" } }
throughout = true
"""


def _sensor_test(tmp_path, blocks, sensors=None):
    from test_blocks_sensors import EYE, MOUTH, _robot
    _robot(tmp_path, MOUTH + EYE if sensors is None else sensors)
    path = tmp_path / "t.test.toml"
    path.write_text(f'[test]\nrobot = "robot.toml"\n{blocks}', encoding="utf-8")
    return path


def _sees_shown(page):
    """Each sensor check's sensor, and whether its color picker shows."""
    return page.evaluate("__scrimmageTest.workspace.getAllBlocks(false).filter(b => b.type === 'cond_sensor')"
                         ".map(b => [b.getFieldValue('SENSOR'), b.getField('SEES').isVisible()])")


def test_the_sensor_check_shows_only_on_a_robot_with_sensors(test_page, tmp_path):
    page, _ = test_page()
    assert "cond_sensor" not in _flyout_types(page)
    page, _ = test_page(path=_sensor_test(tmp_path, SPIN.replace("arm.pivot", "intake.roller")))
    assert "cond_sensor" in _flyout_types(page)
    options = page.evaluate("__scrimmageTest.workspace.getFlyout().getWorkspace().getTopBlocks(true)"
                            ".find(b => b.type === 'cond_sensor').getField('SENSOR').getOptions(false).map(o => o[1])")
    assert options == ["eye", "mouth"]


def test_the_sensor_check_round_trips_exactly_and_shows_its_color_for_a_color_sensor(test_page, tmp_path):
    page, _ = test_page(path=_sensor_test(tmp_path, SENSOR_CHECKS))
    st = page.evaluate("__scrimmageTest.state.test")
    assert [b.get("until", b.get("that")) for b in st["blocks"]] == [
        {"sensor": {"sensor": "mouth", "is": "on"}}, {"sensor": {"sensor": "eye", "is": "off", "sees": "red"}},
        {"sensor": {"sensor": "eye", "is": "on"}}]
    assert page.evaluate("__scrimmageTest.toJSON()") == st
    assert _sees_shown(page) == [["mouth", False], ["eye", True], ["eye", True]]
    # what the blocks read: their shown fields (toString counts hidden ones too)
    texts = page.evaluate("__scrimmageTest.workspace.getAllBlocks(false).filter(b => b.type === 'cond_sensor')"
                          ".map(b => b.inputList.flatMap(i => i.fieldRow).filter(f => f.isVisible())"
                          ".map(f => f.getText()).join(' '))")
    assert texts == ["sensor mouth is on", "sensor eye isn't seeing red", "sensor eye is seeing a piece"], texts
    # picking the beam break hides the color; a color sensor shows it again
    page.evaluate("__scrimmageTest.workspace.getAllBlocks(false).filter(b => b.type === 'cond_sensor')[2]"
                  ".setFieldValue('mouth', 'SENSOR')")
    assert _sees_shown(page)[2] == ["mouth", False]


def test_a_sensor_check_from_the_palette_saves_as_the_test_file_reads_it(test_page, tmp_path):
    from scrimmage.blocks.program import load
    page, path = test_page(path=_sensor_test(tmp_path, '[[block]]\ndo = "wait"\nseconds = 0.2\n'))
    page.evaluate(BUILD_FROM_FLYOUT, [["expect", "cond_sensor"]])
    page.wait_for_function("__scrimmageTest.state.test.blocks.length === 2")
    page.wait_for_function("document.querySelector('#test-saved').textContent === '✓ All changes saved'")
    that = load(path).blocks[1].args["that"]
    assert (that.kind, that.args) == ("sensor", {"sensor": "eye", "is": "on", "sees": None})
    assert page.evaluate("__scrimmageTest.toJSON()") == page.evaluate("__scrimmageTest.state.test")


def test_the_replay_draws_the_beam_lit_once_it_broke(test_page, tmp_path):
    from test_blocks_sensors import EYE, MOUTH, STOP_AT_THE_BEAM
    page, _ = test_page(path=_sensor_test(tmp_path, STOP_AT_THE_BEAM, MOUTH + EYE))
    run = _run(page, "001")
    assert run["status"] == "finished", run
    start = {s["name"]: s for s in page.evaluate("__scrimmageTest.replay.sensors")}
    assert sorted(start) == ["eye", "mouth"] and not start["mouth"]["lit"] and not start["eye"]["lit"]
    a, b = start["mouth"]["a"], start["mouth"]["b"]
    assert sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5 == pytest.approx(0.34, abs=1e-6)   # from to to
    box = page.locator("#test-scrub").bounding_box()
    y = box["y"] + box["height"] / 2
    page.mouse.move(box["x"] + 4, y)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] + 20, y, steps=5)
    page.mouse.up()
    end = {s["name"]: s for s in page.evaluate("__scrimmageTest.replay.sensors")}
    assert end["mouth"]["lit"] and end["eye"]["lit"]      # the beam broken; the eye seeing the ball under it
    assert end["mouth"]["a"][0] > a[0] + 0.3              # it rides on the intake, which drove forward
    # charted by default, each saying what its numbers mean
    titles = page.evaluate("[...document.querySelectorAll('.test-plot-title')].map(t => t.textContent)")
    colors = ", ".join(f"{i} {c}" for i, c in enumerate(page.evaluate("__scrimmageTest.state.palette.sensor_colors")))
    assert "sensor.mouth (1 = broken)" in titles and f"sensor.eye ({colors})" in titles, titles
    assert colors.startswith("0 red, 1 blue, 2 yellow")
    # the color sensor saw nothing at first (an empty sample, a gap in its line), then the yellow ball
    eye = _result(page, "001")["signals"]["sensor.eye"]
    assert eye[0] is None and eye[-1] == 2


# ---- a camera (K4, spec D6) -----------------------------------------------------------------------------------------
CAMERA_CHECKS = """
[[block]]
do = "expect"
that = { sees_tag = { camera = "front_cam", tag = 7 } }

[[block]]
do = "expect"
that = { sees_tag = { camera = "front_cam" } }
"""


def _camera_test(tmp_path, blocks, tags=True):
    from test_blocks_camera import tagged_robot
    tagged_robot(tmp_path, tags=tags)
    path = tmp_path / "t.test.toml"
    path.write_text(f'[test]\nrobot = "robot.toml"\n{blocks}', encoding="utf-8")
    return path


def test_the_camera_check_shows_only_for_a_camera_on_a_tagged_field_and_round_trips(test_page, tmp_path):
    (tmp_path / "beam").mkdir()
    page, _ = test_page(path=_sensor_test(tmp_path / "beam", SPIN.replace("arm.pivot", "intake.roller")))
    assert "cond_sensor" in _flyout_types(page) and "cond_sees_tag" not in _flyout_types(page)    # no camera
    (tmp_path / "untagged").mkdir()
    page, _ = test_page(path=_camera_test(tmp_path / "untagged", '[[block]]\ndo = "wait"\nseconds = 0.1\n',
                                          tags=False))
    assert "cond_sees_tag" not in _flyout_types(page)                                              # no tags
    (tmp_path / "tagged").mkdir()
    page, _ = test_page(path=_camera_test(tmp_path / "tagged", CAMERA_CHECKS))
    assert "cond_sees_tag" in _flyout_types(page)
    options = page.evaluate("__scrimmageTest.workspace.getFlyout().getWorkspace().getTopBlocks(true)"
                            ".find(b => b.type === 'cond_sees_tag').getField('TAG').getOptions(false)")
    assert options == [["any tag", "any"], ["tag 7", "7"], ["tag 8", "8"]]
    st = page.evaluate("__scrimmageTest.state.test")
    assert [b["that"] for b in st["blocks"]] == [{"sees_tag": {"camera": "front_cam", "tag": 7}},
                                                 {"sees_tag": {"camera": "front_cam"}}]
    assert page.evaluate("__scrimmageTest.toJSON()") == st
    texts = page.evaluate("__scrimmageTest.workspace.getAllBlocks(false).filter(b => b.type === 'cond_sees_tag')"
                          ".map(b => b.toString())")
    assert texts == ["camera front_cam sees tag 7", "camera front_cam sees any tag"], texts


def test_the_replay_draws_the_cameras_lines_to_the_tags_it_saw(test_page, tmp_path):
    page, _ = test_page(path=_camera_test(tmp_path, '[[block]]\ndo = "turn"\ndegrees = 90.0\n'))
    run = _run(page, "001")
    assert run["status"] == "finished", run
    kept = _result(page, "001")["cameras"]["front_cam"]
    assert kept[0][1] == [7] and kept[-1][1] == [8], kept
    page.wait_for_function("__scrimmageTest.replay.sensors.find(s => s.name === 'front_cam').tags.join() === '7'")
    cam = next(s for s in page.evaluate("__scrimmageTest.replay.sensors") if s["name"] == "front_cam")
    assert cam["lit"]
    box = page.locator("#test-scrub").bounding_box()
    y = box["y"] + box["height"] / 2
    page.mouse.move(box["x"] + 4, y)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] + 20, y, steps=5)
    page.mouse.up()
    page.wait_for_function("__scrimmageTest.replay.sensors.find(s => s.name === 'front_cam').tags.join() === '8'")


# ---- display units (sub-project 20a): the blocks, Setup and the chart in the Units setting ---------------------------
UNIT_BLOCKS = """
[[block]]
do = "move"
joint = "arm.pivot"
to = 0.1016
unit = "m"

[[block]]
do = "drive"
distance = 0.3

[[block]]
do = "expect"
that = { pressure = { side = "stored", above = 60.0 } }
""" + ELEMENT_BLOCKS.replace("[setup]\npartner = { ahead_in = 80, heading_deg = 180.0, brake = false }\n", "")

SHOWN = """(() => {
  const ws = __scrimmageTest.workspace, b = (type, i = 0) => ws.getAllBlocks(false).filter((x) => x.type === type)[i];
  return {
    move: [b('move').getFieldValue('TO'), b('move').getField('UNIT').getText()],
    drive: [b('drive').getFieldValue('AMOUNT'), b('drive').getField('WHAT').getText()],
    pressure: [b('cond_pressure').getFieldValue('PSI'), b('cond_pressure').getField('PSI_UNIT').getText()],
    element: [b('cond_element').getFieldValue('VALUE'), b('cond_element').getField('UNIT').getText()],
    clears: b('cond_clears').toString(),
    moved: b('cond_partner_moved').toString(),
  };
})()"""


def test_the_blocks_show_the_chosen_units_and_write_the_files_own(test_page, tmp_path):
    """U4: the file keeps "m", "in" and psi; the blocks show in or mm, ft or m, psi or kPa. A test nobody edits is
    written as it was, whatever the setting; a number typed is written in the file's unit (Review Focus 2)."""
    page, path = test_page(path=_defenses_test(tmp_path, UNIT_BLOCKS))
    before = path.read_bytes()
    saved = page.evaluate("__scrimmageTest.state.test")
    assert page.evaluate(SHOWN) == {
        "move": [4, "in"], "drive": [0.98, "ft"], "pressure": [60, "psi"], "element": [6.5, "in"],
        "clears": "robot clears trench (not on the field) by at least 2.5 in", "moved": "partner moved at least 10 in"}
    assert page.evaluate("__scrimmageTest.toJSON()") == saved
    page_units(page, "metric")
    page.wait_for_function("__scrimmageTest.workspace.getAllBlocks(false).find((b) => b.type === 'move').getFieldValue('TO') === 101.6")
    assert page.evaluate(SHOWN) == {
        "move": [101.6, "mm"], "drive": [0.3, "m"], "pressure": [413.7, "kPa"], "element": [165.1, "mm"],
        "clears": "robot clears trench (not on the field) by at least 63.5 mm", "moved": "partner moved at least 254 mm"}
    assert page.evaluate("__scrimmageTest.toJSON()") == saved      # switching writes nothing
    page.wait_for_timeout(1000)
    assert path.read_bytes() == before
    # typed in Metric: an `_in` key in inches, a move's "m" kept, a pressure in psi
    page.evaluate("""(() => {
      const ws = __scrimmageTest.workspace, b = (type) => ws.getAllBlocks(false).find((x) => x.type === type);
      b('cond_partner_moved').setFieldValue(101.6, 'MOVED');
      b('move').setFieldValue(50, 'TO');
      b('cond_pressure').setFieldValue(275.8, 'PSI');
    })()""")
    _wait_file(lambda: _file_blocks(path)[-1]["that"] == {"partner_moved": {"at_least_in": 4.0}}, path)
    blocks = _file_blocks(path)
    assert blocks[0] == {"do": "move", "joint": "arm.pivot", "to": 0.05, "unit": "m"}
    assert blocks[1] == {"do": "drive", "distance": 0.3}                   # untouched: as it was
    assert blocks[2]["that"] == {"pressure": {"side": "stored", "above": 40.001408}}
    assert blocks[-1]["that"] == {"partner_moved": {"at_least_in": 4.0}}
    # and read back in Imperial as typed
    page_units(page, "imperial")
    page.wait_for_function("__scrimmageTest.workspace.getAllBlocks(false).find((b) => b.type === 'cond_partner_moved').getFieldValue('MOVED') === 4")
    assert page.evaluate(SHOWN)["move"] == [1.969, "in"]


def test_a_new_move_in_metric_writes_meters(test_page, units):
    units("metric")
    page, path = test_page('[[block]]\ndo = "move"\njoint = "arm.pivot"\nto = 30.0\nunit = "deg"\n')
    page.evaluate("""(() => {
      const b = __scrimmageTest.workspace.getAllBlocks(false).find((x) => x.type === 'move');
      b.setFieldValue('len', 'UNIT');
      b.setFieldValue(25, 'TO');
    })()""")
    _wait_file(lambda: _file_blocks(path)[0] == {"do": "move", "joint": "arm.pivot", "to": 0.025, "unit": "m"}, path)
    assert page.evaluate("__scrimmageTest.workspace.getAllBlocks(false).find((x) => x.type === 'move').getField('UNIT').getText()") == "mm"


def test_setups_partner_distance_typed_in_metric_writes_inches(test_page, tmp_path, units):
    """Review Focus 2 for a Test file key: ahead_in typed as 101.6 mm writes ahead_in = 4.0, and reads back."""
    units("metric")
    page, path = test_page(path=_defenses_test(tmp_path, '[setup]\npartner = { ahead_in = 80 }\n\n' + SPIN.lstrip()))
    _open_setup(page)
    assert page.input_value("#test-partner-ahead") == "2032"
    assert page.get_attribute("#test-partner-ahead", "aria-label") == "Partner robot: ahead of my robot by (mm)"
    page.fill("#test-partner-ahead", "101.6")
    page.press("#test-partner-ahead", "Enter")
    _wait_file(lambda: (_partner_setup(path) or {}).get("ahead_in") == 4.0, path)
    page.wait_for_function("document.querySelector('#test-partner-ahead').value === '101.6'")
    page_units(page, "imperial")
    page.wait_for_function("document.querySelector('#test-partner-ahead').value === '4'")
    page.fill("#test-partner-ahead", "2 ft")
    page.press("#test-partner-ahead", "Enter")
    _wait_file(lambda: (_partner_setup(path) or {}).get("ahead_in") == 24.0, path)


def test_the_floor_spread_keeps_its_values_across_a_units_change(test_page, tmp_path):
    """Steps half typed when Units changes: the untouched from and to (inches in the file) are shown again in mm, and
    Enter writes what was meant, not 6 in read as 6 mm."""
    path = _example(tmp_path, "intake", "spread.test.toml")
    page, _ = test_page(path=path)
    _open_setup(page)
    page.wait_for_selector("#test-spread-count")
    assert _toml(path)["setup"]["floor_spread"]["offset_in"] == [-6.0, 0.0, 6.0]
    assert [page.input_value(f"#test-spread-offset_in-{k}") for k in ("from", "to")] == ["-6", "6"]
    page.fill("#test-spread-offset_in-steps", "5")                  # half typed: kept as Setup is drawn again
    page_units(page, "metric")
    page.wait_for_function("document.querySelector('#test-spread-offset_in-to').value === '152.4'")
    assert page.input_value("#test-spread-offset_in-from") == "-152.4"
    assert page.input_value("#test-spread-offset_in-steps") == "5"
    assert page.evaluate("document.activeElement.id") == "test-spread-offset_in-steps"
    assert "Offset across (mm)" in page.inner_text(".test-setup-floor")   # review: the labels follow too
    assert page.get_attribute("#test-spread-offset_in-on", "id")      # (still there)
    page.press("#test-spread-offset_in-steps", "Enter")
    _wait_file(lambda: _toml(path)["setup"]["floor_spread"]["offset_in"] == [-6.0, -3.0, 0.0, 3.0, 6.0], path)
    page.wait_for_function("document.querySelector('#test-spread-count').textContent === '5 runs'")


def test_a_floor_spread_length_half_typed_when_units_change_is_converted(test_page, tmp_path):
    """A6: "-3" (inches) half typed in the from box when Units changes comes back as -76.2 mm; Enter writes -3 in."""
    path = _example(tmp_path, "intake", "spread.test.toml")
    page, _ = test_page(path=path)
    _open_setup(page)
    page.wait_for_selector("#test-spread-count")
    page.fill("#test-spread-offset_in-from", "-3")                  # half typed: not committed
    page.focus("#test-spread-offset_in-from")
    page_units(page, "metric")
    page.wait_for_function("document.querySelector('#test-spread-offset_in-to').value === '152.4'")
    assert page.input_value("#test-spread-offset_in-from") == "-76.2"
    page.press("#test-spread-offset_in-from", "Enter")
    _wait_file(lambda: _toml(path)["setup"]["floor_spread"]["offset_in"] == [-3.0, 1.5, 6.0], path)


def test_a_number_being_typed_in_a_block_when_units_change_is_read_as_typed(test_page, tmp_path):
    """The block's editor is open with "2" (inches) when Units changes to Metric: it is committed as 2 in, then shown
    as 50.8 mm; never read as 2 mm."""
    page, path = test_page(path=_defenses_test(tmp_path, UNIT_BLOCKS))
    move = "__scrimmageTest.workspace.getAllBlocks(false).find((b) => b.type === 'move')"
    _click_field(page, move, "TO")
    page.wait_for_selector(".blocklyHtmlInput")
    page.keyboard.press("Control+A")
    page.keyboard.type("2")
    page_units(page, "metric")
    page.wait_for_function(f"({move}).getFieldValue('TO') === 50.8")
    _wait_file(lambda: _file_blocks(path)[0] == {"do": "move", "joint": "arm.pivot", "to": 0.0508, "unit": "m"}, path)
    assert page.locator(".blocklyHtmlInput").count() == 0 or not page.is_visible(".blocklyHtmlInput")


def test_a_partner_distance_typed_in_inches_is_written_as_typed(test_page, tmp_path):
    page, path = test_page(path=_defenses_test(tmp_path, '[setup]\npartner = { ahead_in = 80 }\n\n' + SPIN.lstrip()))
    _open_setup(page)
    page.fill("#test-partner-ahead", "3.33333")
    page.press("#test-partner-ahead", "Enter")
    _wait_file(lambda: (_partner_setup(path) or {}).get("ahead_in") == 3.33333, path)


SETTLED = """
[[block]]
do = "spin"
motor = "arm.pivot"
volts = 2.0

[[block]]
do = "move"
joint = "arm.pivot"
to = 40.0
unit = "deg"
timeout = 3.0
"""


def test_block_settings_set_a_moves_timeout_on_the_block(test_page):
    """Block settings… (a block's context menu) edits the keys a block has no box for: the move's timeout shows as
    typed, a new one is saved in the file, an empty box goes back to the default (the key left out), and a number out
    of range is refused with a sentence. A spin has none, so its menu doesn't offer it."""
    page, path = test_page(SETTLED)
    item = "Blockly.ContextMenuRegistry.registry.getItem('scrimmage-block-settings')"
    blocks = "__scrimmageTest.workspace.getTopBlocks(true)[0].getDescendants(true)"
    assert page.evaluate(f"{item}.preconditionFn({{block: {blocks}[0]}})") == "hidden"
    assert page.evaluate(f"{item}.preconditionFn({{block: {blocks}[1]}})") == "enabled"
    page.evaluate(f"__scrimmageTest.openSettings({blocks}[1].id)")
    page.wait_for_selector("#test-settings-dialog[open]")
    assert page.input_value("#test-settings-0") == "3"
    assert page.get_attribute("#test-settings-0", "placeholder") == "5"
    assert "Give up after" in page.inner_text("#test-settings-fields")
    page.fill("#test-settings-0", "-1")
    page.click("#test-settings-go")
    assert "Give up after: type a number of 0 or more" in page.inner_text("#test-settings-errors")
    assert page.evaluate("document.querySelector('#test-settings-dialog').open")
    page.fill("#test-settings-0", "2.5")
    page.click("#test-settings-go")
    page.wait_for_function("!document.querySelector('#test-settings-dialog').open")
    _wait_file(lambda: _file_blocks(path)[1].get("timeout") == 2.5, path)
    page.evaluate(f"__scrimmageTest.openSettings({blocks}[1].id)")
    page.wait_for_selector("#test-settings-dialog[open]")
    assert page.input_value("#test-settings-0") == "2.5"
    page.fill("#test-settings-0", "")
    page.click("#test-settings-go")
    _wait_file(lambda: "timeout" not in _file_blocks(path)[1], path)
    assert _file_blocks(path)[1] == {"do": "move", "joint": "arm.pivot", "to": 40.0, "unit": "deg"}


def test_undo_takes_a_blocks_settings_back_and_redo_puts_them_in_again(test_page):
    """A change made in Block settings… is one undo step like any other change to the blocks: Undo (the button and
    Ctrl+Z) puts the block's old setting back and Redo the new one, saved to the file each way; a key that was left
    out is left out again; OK with nothing changed adds no step."""
    page, path = test_page(SETTLED)
    move = "__scrimmageTest.workspace.getTopBlocks(true)[0].getDescendants(true)[1]"

    def settings(text):
        page.evaluate(f"__scrimmageTest.openSettings({move}.id)")
        page.wait_for_selector("#test-settings-dialog[open]")
        page.fill("#test-settings-0", text)
        page.click("#test-settings-go")
        page.wait_for_function("!document.querySelector('#test-settings-dialog').open")

    def timeout_is(value):
        _wait_file(lambda: _file_blocks(path)[1].get("timeout") == value, path)

    assert page.is_disabled("#undo")
    settings("3")                                     # as it was: nothing to take back
    page.evaluate("__scrimmageTest.saved")
    assert page.is_disabled("#undo")
    settings("2.5")
    timeout_is(2.5)
    page.wait_for_function("!document.querySelector('#undo').disabled")
    page.click("#undo")
    timeout_is(3.0)
    page.wait_for_function("!document.querySelector('#redo').disabled")
    assert page.is_disabled("#undo")                  # one step, and taking it back recorded no other
    page.click("#redo")
    timeout_is(2.5)
    settings("")                                      # the default: the key left out
    timeout_is(None)
    page.wait_for_function("!document.querySelector('#undo').disabled")
    page.keyboard.press("Control+z")
    timeout_is(2.5)
    page.keyboard.press("Control+Shift+z")
    timeout_is(None)
    page.click("#undo")
    page.click("#undo")
    timeout_is(3.0)
    page.evaluate(f"__scrimmageTest.openSettings({move}.id)")
    assert page.input_value("#test-settings-0") == "3"


def test_block_settings_offer_each_blocks_own_keys(test_page):
    """A drive has its volts and (for a distance) its timeout; for seconds, the volts only. A repeat until has its
    max, a whole number of rounds."""
    page, _ = test_page()
    keys = page.evaluate("""(() => {
      const ws = __scrimmageTest.workspace, out = {};
      for (const [type, what] of [['drive', 'distance'], ['drive', 'seconds'], ['repeat_until', null]]) {
        const b = ws.newBlock(type);
        if (what) b.setFieldValue(what, 'WHAT');
        __scrimmageTest.openSettings(b.id);
        out[type + (what ? '/' + what : '')] = [...document.querySelectorAll('#test-settings-fields input')]
          .map((i) => [i.dataset.key, i.placeholder]);
        document.querySelector('#test-settings-dialog').close();
        b.dispose();
      }
      return out;
    })()""")
    assert keys == {"drive/distance": [["volts", "4"], ["timeout", "10"]], "drive/seconds": [["volts", "4"]],
                    "repeat_until": [["max", "20"]]}


def test_block_settings_defaults_come_from_the_runs_constants(test_page):
    """Block settings…'s placeholders and limits are program.py's, sent in the state (they can't drift from a run);
    a turn's volts are a size, 0 up."""
    from scrimmage.blocks import program as pg
    page, _ = test_page()
    assert page.evaluate("__scrimmageTest.state.block_defaults") == pg.block_defaults()
    out = page.evaluate("""(() => {
      const b = __scrimmageTest.workspace.newBlock('turn');
      __scrimmageTest.openSettings(b.id);
      const v = document.querySelector('#test-settings-0');
      v.value = '-3';
      document.querySelector('#test-settings-go').click();
      const r = [v.placeholder, document.querySelector('#test-settings-1').placeholder,
                 document.querySelector('#test-settings-errors').innerText];
      document.querySelector('#test-settings-dialog').close();
      b.dispose();
      return r;
    })()""")
    assert out[:2] == [f"{pg.DRIVE_VOLTS:g}", f"{pg.DRIVE_TIMEOUT:g}"]
    assert "Turn at up to: type a number from 0 to 12" in out[2]


# -- a match: its blocks, its checkbox, its points and phase marks (K3, Task 5) ----------------------------------------
MATCH_BLOCKS = """
[[block]]
do = "wait_until"
until = { match = { phase = "teleop" } }

[[block]]
do = "expect"
that = { match = { phase = "teleop" } }

[[block]]
do = "expect"
that = { points = { phase = "auto", at_least = 0.0 } }

[[block]]
do = "wait_until"
until = { points = { phase = "total", at_least = 3.0 } }
timeout = 1.0
"""
MATCH_KINDS = ("cond_match", "cond_points")


def _match_test(tmp_path, blocks, head="match = true\n", game=(2.0, 1.0, 2.0), ranged=True):
    from test_blocks_match import make
    make(tmp_path, blocks, head, game=game, ranged=ranged)
    path = tmp_path / "m.test.toml"
    path.write_text('[test]\nrobot = "shooter.toml"\n' + head + blocks, encoding="utf-8")
    return path


def test_the_match_and_points_blocks_show_on_a_field_with_a_game_only(test_page, tmp_path):
    page, _ = test_page()
    assert not set(MATCH_KINDS) & set(_flyout_types(page))
    page2, _ = test_page(path=_match_test(tmp_path, SPIN, head="", ranged=True))
    page2.wait_for_function("__scrimmageTest.state?.palette?.game === true")
    assert set(MATCH_KINDS) <= set(_flyout_types(page2)), _flyout_types(page2)


def test_the_match_and_points_blocks_round_trip_exactly(test_page, tmp_path):
    page, path = test_page(path=_match_test(tmp_path, MATCH_BLOCKS))
    st = page.evaluate("__scrimmageTest.state.test")
    assert [b["do"] for b in st["blocks"]] == ["wait_until", "expect", "expect", "wait_until"]
    assert st["match"] is True
    assert page.evaluate("__scrimmageTest.toJSON()") == st
    types = page.evaluate("__scrimmageTest.workspace.getAllBlocks(false).map(b => b.type)")
    assert types.count("cond_match") == 2 and types.count("cond_points") == 2
    assert page.evaluate("__scrimmageTest.state.test.blocks[3].until") == {
        "points": {"phase": "total", "at_least": 3.0}}
    page.locator("#test-blockly").click(position={"x": 5, "y": 5})     # a save with nothing changed keeps the file
    assert 'phase = "teleop"' in path.read_text(encoding="utf-8")


def test_the_match_checkbox_writes_match_and_drops_the_time_limit(test_page, tmp_path):
    path = _match_test(tmp_path, SPIN, head="time_limit = 30.0\n")
    page, _ = test_page(path=path)
    _open_setup(page)
    box = page.locator("#test-match")
    expect(box).not_to_be_checked()
    box.check()
    _wait_file(lambda: "match = true" in path.read_text(encoding="utf-8"), path)
    assert "time_limit" not in path.read_text(encoding="utf-8")
    box.uncheck()
    _wait_file(lambda: "match" not in path.read_text(encoding="utf-8"), path)


def test_the_game_data_choice_writes_setup_game_data_and_is_off_outside_a_match(test_page, tmp_path):
    from test_blocks_match import make
    windows = 'first_alliance = { R = "red", B = "blue" }\n[[game.window]]\nleft_seconds = [4, 2]\noff = "first"\n'
    make(tmp_path, SPIN, "", extra=windows)
    path = tmp_path / "m.test.toml"
    path.write_text('[test]\nrobot = "shooter.toml"\n' + SPIN, encoding="utf-8")
    page, _ = test_page(path=path)
    _open_setup(page)
    choice = page.locator("#test-game-data")
    expect(choice).to_be_disabled()
    expect(choice).to_have_value("")
    assert page.locator("#test-game-data option").all_inner_texts() == [
        "None: every goal stays on", "R: red's goals turn off first", "B: blue's goals turn off first"]
    page.locator("#test-match").check()
    expect(choice).to_be_enabled()
    choice.select_option("B")
    _wait_file(lambda: 'game_data = "B"' in path.read_text(encoding="utf-8"), path)
    choice.select_option("")
    _wait_file(lambda: "game_data" not in path.read_text(encoding="utf-8"), path)


def test_a_field_whose_game_has_no_windows_has_no_game_data_choice(test_page, tmp_path):
    page, _ = test_page(path=_match_test(tmp_path, SPIN))
    _open_setup(page)
    expect(page.locator("#test-match")).to_be_visible()
    expect(page.locator("#test-game-data")).to_have_count(0)


def test_the_time_limit_box_writes_the_time_limit_and_empty_is_the_default(test_page, tmp_path):
    page, path = test_page()
    _open_setup(page)
    box = page.locator("#test-time-limit")
    expect(box).to_be_enabled()
    expect(box).to_have_value("")
    expect(box).to_have_attribute("placeholder", "60")
    box.fill("150")
    box.press("Enter")
    _wait_file(lambda: "time_limit = 150.0" in path.read_text(encoding="utf-8"), path)
    expect(box).to_have_value("150")
    box.fill("")
    box.press("Enter")
    _wait_file(lambda: "time_limit" not in path.read_text(encoding="utf-8"), path)
    expect(box).to_have_value("")


def test_the_time_limit_box_refuses_what_the_test_file_would(test_page, tmp_path):
    page, path = test_page()
    _open_setup(page)
    box = page.locator("#test-time-limit")
    box.fill("90")
    box.press("Enter")
    _wait_file(lambda: "time_limit = 90.0" in path.read_text(encoding="utf-8"), path)
    error = page.locator("#test-setup-error")
    for text, why in (("0.3", "longer than 0.3 s"), ("-5", "longer than 0.3 s"), ("soon", "type a number")):
        box.fill(text)
        box.press("Enter")
        expect(error).to_contain_text(f"Time limit (s): {'must be ' if why.startswith('longer') else ''}{why}")
        expect(box).to_have_value("90")
    assert "time_limit = 90.0" in path.read_text(encoding="utf-8")
    box.fill("100")
    box.press("Enter")
    _wait_file(lambda: "time_limit = 100.0" in path.read_text(encoding="utf-8"), path)
    expect(error).to_be_hidden()


def test_the_time_limit_box_is_off_for_a_match_and_says_why(test_page, tmp_path):
    path = _match_test(tmp_path, SPIN, head="time_limit = 30.0\n")
    page, _ = test_page(path=path)
    _open_setup(page)
    box = page.locator("#test-time-limit")
    reason = page.locator("#test-time-limit-why")
    expect(box).to_have_value("30")
    expect(reason).to_be_hidden()
    page.locator("#test-match").check()
    expect(box).to_be_disabled()
    expect(box).to_have_value("")
    expect(reason).to_contain_text("match")
    page.locator("#test-match").uncheck()
    expect(box).to_be_enabled()
    expect(box).to_have_value("")


def test_a_match_run_shows_its_points_lines_and_phase_marks(test_page, tmp_path):
    blocks = MATCH_BLOCKS[:MATCH_BLOCKS.index('[[block]]\ndo = "wait_until"\nuntil = { points')]
    page, _ = test_page(path=_match_test(tmp_path, blocks))
    run = _run(page, "001")
    assert run["status"] == "finished", run
    expect(page.locator("#test-totals")).to_be_visible()
    expect(page.locator("#test-totals")).to_contain_text("points")
    assert page.get_attribute("#test-totals", "aria-label") == "Points, goals and air"
    marks = page.locator("#test-slip-marks .test-phase-mark")
    expect(marks).to_have_count(3)
    expect(marks.nth(0)).to_have_attribute("aria-label", re.compile(r"auto", re.I))
    expect(marks.nth(2)).to_have_attribute("aria-label", re.compile(r"teleop", re.I))
    before = page.evaluate("__scrimmageTest.replay.time")
    marks.nth(2).click()
    page.wait_for_function(f"__scrimmageTest.replay.time > {before} + 1")


def test_the_chart_draws_the_phase_bands_and_names_them_in_the_viewers_words(test_page, tmp_path):
    from test_i18n_pages_browser import catalog
    blocks = MATCH_BLOCKS[:MATCH_BLOCKS.index('[[block]]\ndo = "wait_until"\nuntil = { points')]
    page, _ = test_page(path=_match_test(tmp_path, blocks))
    _run(page, "001")
    page.wait_for_selector("#test-chart canvas")
    page.evaluate("""() => {
      window.__texts = []; window.__bands = 0;
      const P = CanvasRenderingContext2D.prototype, text = P.fillText, rect = P.fillRect;
      P.fillText = function (s, ...a) { window.__texts.push(String(s)); return text.call(this, s, ...a); };
      P.fillRect = function (...a) { if (this.globalAlpha === 0.5) window.__bands++; return rect.call(this, ...a); };
    }""")
    # the run's words in another setting: the chart's labels follow them (marks are the auto, pause and teleop changes)
    page.evaluate("""() => Promise.all([import('./test_run_state.js'), import('./units.js')]).then(([m, u]) => {
      m.rp.run.result.words = { ['en-GB|' + u.units.system]: { marks: ['Auto GB', 'Pause GB', 'Teleop GB'] } };
    })""")
    catalog(page, {"x": "x"})
    page.wait_for_function("window.__texts.includes('Pause GB') && window.__texts.includes('Teleop GB')")
    assert page.evaluate("window.__bands") >= 1                      # the pause is shaded
    expect(page.locator("#test-slip-marks .test-phase-mark").nth(1)).to_have_attribute("aria-label", "Pause GB")


def test_a_roller_is_charted_by_its_speed(test_page, tmp_path):
    """A roller's angle only counts up (34564°); its speed in rpm says whether it is up to speed. By default the chart
    draws a freely turning joint's speed, and an arm's angle as before."""
    roller = '\n[[part]]\nname = "intake"\nstock = "roller"\nattach = "drive.top"\nids = { spin = "PWM:3" }\n'
    path = _write(tmp_path, '[[block]]\ndo = "spin"\nmotor = "intake.spin"\nvolts = 6.0\n\n'
                            '[[block]]\ndo = "wait"\nseconds = 0.5\n')
    robot = tmp_path / "robot.toml"
    robot.write_text(robot.read_text(encoding="utf-8") + roller, encoding="utf-8")
    page, _ = test_page(path=path)
    _run(page, "001")
    assert page.evaluate("__scrimmageTest.replay.chart.signals") == ["tilt", "arm.pivot", "intake.spin.speed"]
    titles = page.eval_on_selector_all("#test-chart .test-plot-title", "xs => xs.map(x => x.textContent)")
    assert "intake.spin.speed (rpm)" in titles, titles
    # the angle and the arm's speed stay in the picker
    assert page.is_visible("#test-signals [data-signal='intake.spin']")
    assert page.is_visible("#test-signals [data-signal='arm.pivot.speed']")


def _dist(a, b):
    return sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5


def test_the_replay_camera_is_close_enough_to_see_the_mechanism(test_page):
    """The replay box is small and a test is about a mechanism: it starts where a follow camera nearer the robot than
    the Drive tab's (2.2 m back, 1.4 m up) would be, as a free orbit about the robot."""
    page, _ = test_page()
    _run(page, "001")
    page.wait_for_function("window.__scrimmage.live3d && __scrimmage.live3d.root >= 0")
    v = page.evaluate("__scrimmage.live3d")
    assert v["camera"] == "free"
    assert _dist(v["eye"], v["follow"]) < 1.8, v


def test_the_replay_turns_pans_and_zooms_and_keeps_its_view_for_the_next_run(test_page):
    page, _ = test_page()
    _run(page, "001")
    page.wait_for_function("window.__scrimmage.live3d && __scrimmage.live3d.root >= 0")
    box = page.locator("#test-replay canvas").bounding_box()
    cx, cy = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    eye0 = page.evaluate("__scrimmage.live3d.eye")
    page.mouse.move(cx, cy)
    page.mouse.down()
    page.mouse.move(cx + 80, cy + 20, steps=8)
    page.mouse.up()
    eye1 = page.evaluate("__scrimmage.live3d.eye")
    assert _dist(eye0, eye1) > 0.05, "a drag turns the view"
    page.mouse.move(cx, cy)
    page.mouse.wheel(0, -400)
    page.wait_for_timeout(200)
    eye2 = page.evaluate("__scrimmage.live3d.eye")
    assert _dist(eye1, eye2) > 0.02, "the wheel zooms"
    # another run of the same test keeps the view
    _run(page, "002")
    page.wait_for_timeout(300)
    assert _dist(page.evaluate("__scrimmage.live3d.eye"), eye2) < 1e-6


# -- Setup: where it starts ----------------------------------------------------------------------------------------

def _ladder_test(tmp_path):
    ex = Path(__file__).resolve().parent.parent / "examples" / "blocks" / "ladder_climber"
    shutil.copy(ex / "climber-standin.toml", tmp_path / "climber-standin.toml")
    shutil.copytree(ex / "parts", tmp_path / "parts")
    path = tmp_path / "climb.test.toml"
    path.write_text('[test]\nrobot = "climber-standin.toml"\nhooks = ["climber.hook_A", "climber.hook_B"]\n\n'
                    '[[block]]\ndo = "wait"\nseconds = 0.2\n', encoding="utf-8")
    return path


def _wait_text(pred, path):
    _wait_file(lambda: pred(path.read_text(encoding="utf-8")), path)


def _root(page):
    return page.evaluate("__scrimmageTest.start().root")


def test_setup_lists_the_hooks_first_on_a_ladder_and_no_piece_list(test_page, tmp_path):
    page, _ = test_page(path=_ladder_test(tmp_path))
    page.click("#tab-btn-setup")
    page.wait_for_selector("#test-setup legend:text-is('Hooks: what grabs a bar')")
    legends = page.eval_on_selector_all("#test-setup legend", "xs => xs.map(x => x.textContent)")
    assert not [x for x in legends if "holds a piece" in x], legends
    assert legends.index("Where it starts") < legends.index("Hooks: what grabs a bar")


def test_a_hook_at_a_bar_places_the_robot_and_the_spin_boxes_move_it_at_once(test_page, tmp_path):
    page, path = test_page(path=_ladder_test(tmp_path))
    page.click("#tab-btn-setup")
    page.select_option("#test-start-at", "bar")
    page.wait_for_function("__scrimmageTest.start().forward > 0.4 && __scrimmageTest.start().root")
    assert page.input_value("#test-start-hook") == "climber.hook_A" and page.input_value("#test-start-bar") == "rung1"
    _wait_text(lambda t: 'hook = "climber.hook_A"' in t and 'bar = "rung1"' in t, path)
    page.wait_for_function("__scrimmageTest.start().root")
    r0 = _root(page)
    # four clicks down on Forward (0.25 in each): the robot backs 1 in off the bar at once, before anything is saved
    page.focus("#test-start-forward")
    for _ in range(4):
        page.keyboard.press("ArrowDown")
    r1 = _root(page)
    assert abs(((r1[0] - r0[0]) ** 2 + (r1[1] - r0[1]) ** 2) ** 0.5 - 0.0254) < 1e-4, (r0, r1)
    _wait_text(lambda t: "forward_in = -1" in t, path)
    # Turn: the robot turns about its start-pose point
    page.fill("#test-start-turn", "90")
    page.wait_for_function(f"Math.abs(__scrimmageTest.start().root[6] - {r1[6]}) > 0.3")
    _wait_text(lambda t: "turn_deg = 90" in t, path)
    page.fill("#test-start-turn", "0")
    _wait_text(lambda t: "turn_deg" not in t, path)
    # a run starts where the preview shows it (the robot settles onto its wheels: within 2 mm)
    shown = _root(page)
    _run(page, "001")
    view = json.loads(next(tmp_path.rglob("001/view.json")).read_text(encoding="utf-8"))
    k = view["root_mover"] * 7
    assert abs(view["poses"][k] - shown[0]) < 2e-3 and abs(view["poses"][k + 1] - shown[1]) < 2e-3, (view["poses"][k:k + 3], shown)


def test_a_bar_the_hook_cant_reach_says_so_in_setup(test_page, tmp_path):
    page, _ = test_page(path=_ladder_test(tmp_path))
    page.click("#tab-btn-setup")
    page.select_option("#test-start-at", "bar")
    page.wait_for_function("__scrimmageTest.start().forward > 0.4")
    page.select_option("#test-start-bar", "rung4")
    expect(page.locator("#test-start-problem")).to_contain_text("never touches rung4")


def test_setup_is_a_tab_of_its_own_with_undo_off(test_page, tmp_path):
    page, _ = test_page(path=_ladder_test(tmp_path))
    page.wait_for_function("document.querySelector('#test-setup-sum').textContent.includes('field: ladder')")
    assert not page.is_visible("#test-setup-body")
    page.click("#test-setup-open")      # the button on the Test tab's Setup line
    page.wait_for_selector("#tab-setup:not([hidden]) #test-start-view")
    assert page.get_attribute("#tab-btn-setup", "aria-selected") == "true"
    assert page.is_disabled("#undo") and page.is_disabled("#redo")
    # the preview fits in the tab, under its section's top
    box = page.eval_on_selector("#test-start-view", "e => { const r = e.getBoundingClientRect(); return [r.top, r.bottom] }")
    assert box[1] - box[0] >= 300 and box[1] <= page.viewport_size["height"], box
    page.click("#tab-btn-test")
    page.wait_for_selector("#test-blockly", state="visible")
