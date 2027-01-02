"""Browser tests of the Robot tab's side of the page's leave guard (issue 402): every way of leaving the page for
another file (app.js mayLeave, tested path by path for the Scenario tab in test_scenario_leave_browser.py) asks first
when the Robot tab still shows a change it refused: one the server refused (store.lastErrors) or text a box refused
before sending it. Cancel keeps it, Drop it and open opens the other file. Errors that are already in the robot file
are no refused change: the page opens the other file without asking. One question when both tabs hold a change.

The fixtures (Chromium lookup, the server, `make_page`) live in tests/test_assembler_browser.py.
"""
import shutil

import pytest

from scrimmage.assembler import recent

from test_assembler_browser import REPO, Server, browser, make_page, page_units  # noqa: F401  (fixtures)
from browser_harness import close_context
from test_robot_code_browser import OTHER_CLIENT_EDIT   # another tab's edit

pytestmark = pytest.mark.browser


def _other(folder, name="other.toml"):
    path = folder / name
    shutil.copy(REPO / "configs" / "kitbot.toml", path)
    recent.remember(path, "robot")
    return path


def _mark(page):
    """A mark on the window tells a reload."""
    page.evaluate("window.__stayed = true")


MASS_ERROR = '[data-field="drive/param:mass"] > .field-msgs .error'


def _refuse_on_server(page):
    """A mass the server refuses: its error shows beside the box (the box shows the file's mass again), the file
    keeps its mass."""
    page.evaluate("__scrimmage.select('drive')")
    page.fill("#insp-p-mass", "-47")
    page.keyboard.press("Enter")
    page.wait_for_function("__scrimmage.lastErrors.length > 0")
    page.locator(MASS_ERROR).wait_for()
    _mark(page)


def _go_recent(page):
    page.click("#recent-btn")
    page.click("#recent-menu [data-recent$='other.toml']")   # a Windows path's \\ would be CSS escapes


def _wait_reloaded(page, condition):
    """As in test_scenario_leave_browser: the condition counts only once the old page (its mark) is gone."""
    page.wait_for_function(f"window.__stayed === undefined && window.__scrimmage && {condition}")


OPENED_OTHER = "__scrimmage.state && __scrimmage.state.path.endsWith('other.toml')"


def test_a_refused_robot_edit_asks_before_open_menu_recent(make_page, tmp_path):
    page, cfg = make_page("kitbot.toml", subdir="robot")
    page_units(page, "metric")
    _other(tmp_path)
    _refuse_on_server(page)

    _go_recent(page)
    page.wait_for_selector("#leave-dialog[open]")
    assert "robot" in page.inner_text("#leave-title")
    page.click("#leave-cancel")
    page.wait_for_selector("#leave-dialog", state="hidden")
    assert page.evaluate("window.__stayed === true")
    assert page.evaluate("__scrimmage.state.path").endswith("kitbot.toml")
    assert page.evaluate("__scrimmage.lastErrors.length") > 0
    assert page.is_visible(MASS_ERROR)

    _go_recent(page)
    page.wait_for_selector("#leave-dialog[open]")
    page.click("#leave-go")
    _wait_reloaded(page, OPENED_OTHER)
    assert "-47" not in cfg.read_text()


def test_text_a_box_refused_before_sending_asks_too(make_page, tmp_path):
    """"0.1-" is no number: the box says so and sends nothing (no lastErrors), and the text stays in the box."""
    page, _ = make_page("elevator_arm.toml", subdir="robot")
    page_units(page, "metric")
    _other(tmp_path)
    page.evaluate("__scrimmage.select('elevator')")
    page.fill("#insp-pos-0", "")
    page.type("#insp-pos-0", "0.1-")
    page.keyboard.press("Enter")
    page.locator('[data-field="elevator/pos"] .error').wait_for()
    assert page.evaluate("__scrimmage.lastErrors.length") == 0
    _mark(page)

    _go_recent(page)
    page.wait_for_selector("#leave-dialog[open]")
    page.click("#leave-cancel")
    page.wait_for_selector("#leave-dialog", state="hidden")
    assert page.evaluate("window.__stayed === true")
    assert page.input_value("#insp-pos-0") == "0.1-"

    _go_recent(page)
    page.wait_for_selector("#leave-dialog[open]")
    page.click("#leave-go")
    _wait_reloaded(page, OPENED_OTHER)


def test_errors_already_in_the_file_open_without_asking(make_page, tmp_path):
    """Since #385 a robot file with errors is editable and shows them on their boxes: they are in the file, not a
    refused change, so leaving drops nothing and nothing asks."""
    page, cfg = make_page("kitbot.toml", subdir="robot")
    _other(tmp_path)
    cfg.write_text(cfg.read_text().replace("mass = 47.0 ", "mass = -47.0 "))    # behind the page's back: it reloads
    page.wait_for_function("__scrimmage.state.errors.length > 0", timeout=30000)
    page.evaluate("__scrimmage.select('drive')")
    page.locator(MASS_ERROR).wait_for()
    assert page.evaluate("__scrimmage.lastErrors.length") == 0
    _mark(page)

    _go_recent(page)
    _wait_reloaded(page, OPENED_OTHER)
    assert not page.is_visible("#leave-dialog")


def test_both_tabs_holding_a_refused_change_ask_one_question(browser, tmp_path):  # noqa: F811
    """A scenario whose robot is a parts robot: a refused step duration on the Scenario tab and a refused mass on
    the Robot tab. Leaving asks once, naming both; Cancel keeps both."""
    robot = tmp_path / "kitbot.toml"
    shutil.copy(REPO / "configs" / "kitbot.toml", robot)
    scn = tmp_path / "drive_test.toml"
    scn.write_text((REPO / "tests" / "scenarios" / "fake_pass.toml").read_text()
                   .replace('"../fake_robot.toml"', '"kitbot.toml"'))
    (tmp_path / "other").mkdir()
    _other(tmp_path / "other")
    srv = Server(scn, cwd=tmp_path)
    ctx = browser.new_context(viewport={"width": 1400, "height": 900})
    logs = []
    try:
        page = ctx.new_page()
        page.set_default_timeout(30000)
        page.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
        page.on("console", lambda m: logs.append(f"console.{m.type}: {m.text} ({m.location.get('url') or '?'})") if m.type == "error" else None)
        page.goto(srv.url)
        page.wait_for_selector(".step-row")
        page.wait_for_function("__scrimmage.scenario && __scrimmage.scenario.state && __scrimmage.state")
        page_units(page, "metric")
        page.click("#step-row-1")
        page.fill("#ed-duration", "-1")
        page.keyboard.press("Enter")
        page.wait_for_function("__scrimmage.scenario.lastErrors.length > 0")
        page.click("#tab-btn-robot")
        _refuse_on_server(page)

        _go_recent(page)
        page.wait_for_selector("#leave-dialog[open]")
        title = page.inner_text("#leave-title")
        assert "robot" in title and "scenario" in title, title
        page.click("#leave-cancel")
        page.wait_for_selector("#leave-dialog", state="hidden")
        assert page.evaluate("window.__stayed === true")
        assert page.is_visible(MASS_ERROR)
        assert page.evaluate("__scrimmage.scenario.lastErrors.length") > 0

        # one question: Drop it and open leaves at once, no second dialog for the other tab
        _go_recent(page)
        page.wait_for_selector("#leave-dialog[open]")
        page.click("#leave-go")
        _wait_reloaded(page, OPENED_OTHER)
        assert not page.is_visible("#leave-dialog")
        # leaving the scenario closes it: the old page's requests still going may be answered 404 just before the reload
        logs[:] = [m for m in logs if not ("status of 404" in m and ("/api/scenario/" in m or "/api/robot/" in m))]
        assert not logs, f"browser errors: {logs}"
    finally:
        close_context(ctx)
        srv.stop()


# -- issue 407: the robot code panel's battery boxes; Run all lines to a scenario with another robot ---------------

def test_a_battery_box_that_refused_its_text_keeps_it_and_asks(make_page, tmp_path):
    """"0.1-" in a battery box is no number: the box says so, keeps the text and its dirty mark (so a redraw, here
    another tab's edit, doesn't put the saved value back), and leaving asks like any other inspector box's refusal."""
    page, cfg = make_page("kitbot.toml", subdir="robot")
    _other(tmp_path)
    page.click("#center-code")
    page.wait_for_function("__scrimmage.code && __scrimmage.code.state")
    page.click("#code-more summary")
    box = "#code-battery-voltage"
    page.fill(box, "")
    page.type(box, "0.1-")
    page.keyboard.press("Enter")
    page.locator('[data-field="battery/nominal_voltage"] .error').wait_for()
    bad = f"document.querySelector('{box}').validity.badInput"
    assert page.evaluate(bad)
    assert page.evaluate("__scrimmage.lastErrors.length") == 0
    # a redraw (another tab's edit) leaves the refused text in the box
    page.evaluate(OTHER_CLIENT_EDIT, {"op": "battery", "resistance": 0.03})
    page.wait_for_function("__scrimmage.code.state.battery.resistance === 0.03")
    assert page.evaluate(bad)
    _mark(page)

    _go_recent(page)
    page.wait_for_selector("#leave-dialog[open]")
    assert "robot" in page.inner_text("#leave-title")
    page.click("#leave-cancel")
    page.wait_for_selector("#leave-dialog", state="hidden")
    assert page.evaluate("window.__stayed === true")
    assert page.evaluate(bad)
    assert 'nominal_voltage = 12.5' in cfg.read_text()

    _go_recent(page)
    page.wait_for_selector("#leave-dialog[open]")
    page.click("#leave-go")
    _wait_reloaded(page, OPENED_OTHER)


def _run_all_folder(folder):
    """Two parts robots (a.toml, b.toml: the kitbot with the fake robot program) and three scenarios: first.toml and
    same.toml on a.toml, another.toml on b.toml."""
    tests = (REPO / "tests").as_posix()
    robot = (REPO / "configs" / "kitbot.toml").read_text()
    robot = robot[:robot.index("[robot_program]")] + (
        f'[robot_program]\ncommand = ["{{python}}", "fake_robot_main.py", "--lockstep", "--drive"]\ncwd = "{tests}"\n'
        + robot[robot.index("[telemetry]"):])
    for name in ("a.toml", "b.toml"):
        (folder / name).write_text(robot)
    scn = (REPO / "tests" / "scenarios" / "fake_pass.toml").read_text()
    for name, cfg in (("first.toml", "a.toml"), ("same.toml", "a.toml"), ("another.toml", "b.toml")):
        (folder / name).write_text(scn.replace('"../fake_robot.toml"', f'"{cfg}"'))
    return folder / "first.toml"


@pytest.fixture
def run_all_page(browser, tmp_path):  # noqa: F811
    """A page on first.toml (robot a.toml) after Run all, with a mass the Robot tab refused; back on the Scenario
    tab. Yields (page, logs)."""
    srv = Server(_run_all_folder(tmp_path), cwd=tmp_path)
    ctx = browser.new_context(viewport={"width": 1400, "height": 900})
    logs = []
    try:
        page = ctx.new_page()
        page.set_default_timeout(30000)
        page.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
        page.on("console", lambda m: logs.append(f"console.{m.type}: {m.text} ({m.location.get('url') or '?'})") if m.type == "error" else None)
        page.goto(srv.url)
        page.wait_for_selector(".step-row")
        page.wait_for_function("__scrimmage.scenario && __scrimmage.scenario.state && __scrimmage.state")
        page_units(page, "metric")
        page.click("#run-all-btn")
        page.wait_for_function("__scrimmage.scenario.batch && __scrimmage.scenario.batch.running")
        page.wait_for_function("!__scrimmage.scenario.batch.running", timeout=120000)
        page.click("#tab-btn-robot")
        _refuse_on_server(page)
        page.click("#tab-btn-scenario")
        yield page, logs
        assert not logs, f"browser errors: {logs}"
    finally:
        close_context(ctx)
        srv.stop()


def _line(page, name):
    return page.locator(f"#run-all-list li[data-name='{name}'] button")


def _mass_error_shown(page):
    page.click("#tab-btn-robot")
    page.evaluate("__scrimmage.select('drive')")
    return page.is_visible(MASS_ERROR)


def test_a_run_all_line_to_a_scenario_with_another_robot_asks_about_the_robot_tab(run_all_page):
    """Opening another.toml makes the Robot tab b.toml, which would drop a.toml's refused mass: it asks (robot
    wording), Cancel keeps both the scenario and the refusal, Drop it and open opens it."""
    page, _ = run_all_page
    _line(page, "another.toml").click()
    page.wait_for_selector("#leave-dialog[open]")
    title = page.inner_text("#leave-title")
    assert "robot" in title and "scenario" not in title, title
    page.click("#leave-cancel")
    page.wait_for_selector("#leave-dialog", state="hidden")
    assert page.evaluate("__scrimmage.scenario.state.path").endswith("first.toml")
    assert page.evaluate("__scrimmage.state.path").endswith("a.toml")
    assert page.evaluate("__scrimmage.lastErrors.length") > 0
    assert _mass_error_shown(page)

    page.click("#tab-btn-scenario")
    _line(page, "another.toml").click()
    page.wait_for_selector("#leave-dialog[open]")
    page.click("#leave-go")
    page.wait_for_function("__scrimmage.scenario.state.path.endsWith('another.toml')")
    page.wait_for_function("__scrimmage.state.path.endsWith('b.toml')")
    assert page.evaluate("__scrimmage.lastErrors.length") == 0


def test_a_run_all_line_to_a_scenario_with_the_same_robot_keeps_the_refusal_without_asking(run_all_page):
    """same.toml uses a.toml too: the Robot tab stays on it, so its refused mass stays shown and nothing asks."""
    page, _ = run_all_page
    _line(page, "same.toml").click()
    page.wait_for_function("__scrimmage.scenario.state.path.endsWith('same.toml')")
    assert not page.is_visible("#leave-dialog")
    assert page.evaluate("__scrimmage.state.path").endswith("a.toml")
    assert page.evaluate("__scrimmage.lastErrors.length") > 0
    assert _mass_error_shown(page)
