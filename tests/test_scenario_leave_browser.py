"""Browser tests of the Scenario tab's unsaved-change guard (issue 392): every way of leaving the open scenario for
another file asks first when a change the scenario refused is still in its box (scenario.js holdsRefused; its opens
in place go through canOpen): Cancel keeps it, Drop it and open opens the other file. The Run all list's lines are
tested in test_scenario_run_all_browser.py.

The fixtures (Chromium lookup, the server, `scenario_page`) live in tests/test_assembler_browser.py.
"""
import pytest

from scrimmage.assembler import recent

from test_assembler_browser import REPO, browser, scenario_page  # noqa: F401  (fixtures)
from test_drive_browser import start, stop

pytestmark = pytest.mark.browser

FAKE_ROBOT = (REPO / "tests" / "fake_robot.toml").as_posix()


def _other(folder, name="other.toml"):
    path = folder / name
    path.write_text((REPO / "tests" / "scenarios" / "fake_pass.toml").read_text()
                    .replace('"../fake_robot.toml"', f'"{FAKE_ROBOT}"'))
    return path


def _refuse(page):
    """A change the scenario refuses: the box keeps it, the file doesn't. A mark on the window tells a reload."""
    page.click("#step-row-1")
    page.fill("#ed-duration", "-1")
    page.keyboard.press("Enter")
    page.wait_for_function("__scrimmage.scenario.lastErrors.length > 0")
    page.evaluate("window.__stayed = true")


def _asks_then_cancel(page, go):
    """`go()` asks; Cancel leaves the page as it was, the refused text still in its box."""
    go()
    page.wait_for_selector("#leave-dialog[open]")
    page.click("#leave-cancel")
    page.wait_for_selector("#leave-dialog", state="hidden")
    assert page.evaluate("window.__stayed === true")
    assert page.evaluate("__scrimmage.scenario.state.path").endswith("fake_pass.toml")
    assert page.input_value("#ed-duration") == "-1"


def _asks_then_drop(page, go):
    go()
    page.wait_for_selector("#leave-dialog[open]")
    page.click("#leave-go")


def _wait_reloaded(page, condition):
    """Wait for the reloaded page to meet `condition`. The old page goes on running until the reload replaces it (its
    poll can even show the other scenario first), so the condition counts only once _refuse's mark is gone; a test
    that ended while the reload was still under way could leave its context's close hanging."""
    page.wait_for_function(f"window.__stayed === undefined && window.__scrimmage && {condition}")


def _forget_closed_scenario(logs):
    """Opening another kind of file closes the scenario and its robot: the old page's requests still going (its long
    polls, the robot's signals and view) may be answered 404 before the page reloads, which the browser logs."""
    logs[:] = [m for m in logs if not ("status of 404" in m and ("/api/scenario/" in m or "/api/robot/" in m))]


def test_open_menu_recent_asks(scenario_page, tmp_path):
    page, scn = scenario_page("fake_pass.toml")
    other = _other(tmp_path)
    recent.remember(other, "scenario")
    _refuse(page)

    def go():
        page.click("#recent-btn")
        page.click("#recent-menu [data-recent$='other.toml']")   # a Windows path's \\ would be CSS escapes
    _asks_then_cancel(page, go)
    _asks_then_drop(page, go)
    _wait_reloaded(page, "__scrimmage.scenario && __scrimmage.scenario.state "
                         "&& __scrimmage.scenario.state.path.endsWith('other.toml')")
    assert "-1" not in scn.read_text()


def test_open_menu_browse_asks(scenario_page, tmp_path):
    page, _ = scenario_page("fake_pass.toml")
    _other(tmp_path)
    _refuse(page)

    def go():
        page.click("#recent-btn")
        page.click("#open-browse")
        page.click("#chooser-dialog [data-entry='other.toml']")
    _asks_then_cancel(page, go)
    # the chooser stays open behind the question: Cancel left it there
    page.keyboard.press("Escape")
    page.wait_for_selector("#chooser-dialog", state="hidden")
    _asks_then_drop(page, go)
    _wait_reloaded(page, "__scrimmage.scenario && __scrimmage.scenario.state "
                         "&& __scrimmage.scenario.state.path.endsWith('other.toml')")


def test_a_chooser_tab_asks(scenario_page, tmp_path):
    """The Bench tab on a scenario's page is a chooser: picking an idea session there leaves the scenario too."""
    page, _ = scenario_page("fake_pass.toml")
    (tmp_path / "ideas").mkdir()
    (tmp_path / "ideas" / "roller.toml").write_text((REPO / "examples" / "bench" / "pinch_car.toml").read_text())
    _refuse(page)

    def go():
        page.click("#tab-btn-bench")
        page.click("#chooser-dialog [data-path$='ideas']")
    _asks_then_cancel(page, go)
    page.keyboard.press("Escape")
    page.wait_for_selector("#chooser-dialog", state="hidden")
    _asks_then_drop(page, go)
    _wait_reloaded(page, "__scrimmage.mode === 'bench'")
    _forget_closed_scenario(scenario_page.logs)


def test_open_menu_new_asks_before_making_the_file(scenario_page, tmp_path):
    page, _ = scenario_page("fake_pass.toml")
    _refuse(page)

    def go():
        page.click("#recent-btn")
        page.click("#recent-menu [data-new='session']")
        page.wait_for_selector("#chooser-dialog[open] #start-name")
        page.fill("#start-name", "kickoff")
        page.click("#start-create")
    _asks_then_cancel(page, go)
    assert not (tmp_path / "kickoff").exists()      # asked before anything was made
    page.keyboard.press("Escape")
    page.wait_for_selector("#chooser-dialog", state="hidden")
    _asks_then_drop(page, go)
    _wait_reloaded(page, "__scrimmage.mode === 'bench'")
    _forget_closed_scenario(scenario_page.logs)
    assert (tmp_path / "kickoff").is_dir()


def test_drive_save_as_scenario_asks_before_opening_it(scenario_page, tmp_path, monkeypatch):
    monkeypatch.setenv("SCRIMMAGE_NT_CONNECT_TIMEOUT", "0.5")   # the fake robot serves no NetworkTables
    page, scn = scenario_page("fake_pass.toml")
    _refuse(page)
    page.click("#tab-btn-drive")
    page.wait_for_function("__scrimmage.live && __scrimmage.live.connected")
    start(page)
    page.click("#drive-record")
    page.wait_for_function("__scrimmage.live.state.recording")
    page.wait_for_timeout(300)
    page.click("#drive-record")
    page.wait_for_function("!__scrimmage.live.state.recording")
    stop(page)
    page.wait_for_function("__scrimmage.live.state.can_save")

    def go(name):
        def save():
            page.click("#drive-save")
            page.wait_for_selector("#save-dialog[open]")
            page.fill("#save-path", name)
            page.click("#save-go")
        return save
    # the recording is saved either way; Cancel stays on this scenario, with its refused text
    _asks_then_cancel(page, go("rec.toml"))
    assert (tmp_path / "rec.toml").is_file()
    assert page.evaluate("__scrimmage.tab") == "drive"
    _asks_then_drop(page, go("rec2.toml"))
    page.wait_for_function("__scrimmage.tab === 'scenario' && __scrimmage.scenario.state.path.endsWith('rec2.toml')")
    assert "-1" not in scn.read_text()
