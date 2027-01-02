"""Browser tests of the Robot tab's "changed outside this page" notice (issue 410): when this page itself makes the
Robot tab another robot, or edits it, without a reload (a Run all line to a scenario with another robot, the
Scenario tab's Robot config list, Setup's robot boxes), the robot it gets is its own doing and comes quietly. A real
outside change of the robot file while the page is open still says so.

The fixtures (Chromium lookup, the server) live in tests/test_assembler_browser.py; the Run all folder is
test_robot_leave_browser.py's.
"""
import time

import pytest

from test_assembler_browser import Server, browser  # noqa: F401  (fixtures)
from browser_harness import close_context, page_units
from test_robot_leave_browser import _run_all_folder, _line
from test_test_browser import READY, _write, _wait_file, _robot_part

pytestmark = pytest.mark.browser

OUTSIDE = "changed outside this page"
NOTICES = "document.querySelector('#notices').textContent"


def _said(page):
    return OUTSIDE in page.evaluate(NOTICES)


def _settle(page):
    """Long enough for a state the long poll is bringing, and its notice, to arrive."""
    page.wait_for_timeout(1500)


@pytest.fixture
def scenario_page(browser, tmp_path, monkeypatch):  # noqa: F811
    """A page on first.toml (robot a.toml; another.toml uses b.toml). Yields (page, folder)."""
    monkeypatch.setenv("SCRIMMAGE_RECENT", str(tmp_path / "recent.json"))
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
        page.wait_for_function("__scrimmage.scenario && __scrimmage.scenario.state && __scrimmage.state"
                               " && __scrimmage.scenario.configs")
        yield page, tmp_path
        assert not logs, f"browser errors: {logs}"
    finally:
        close_context(ctx)
        srv.stop()


def _outside_edit(page, path):
    """An edit of the robot file in a text editor (a comment on top, which the Robot tab's state shows): the page
    reloads it and says so."""
    path.write_text("# edited elsewhere\n" + path.read_text(encoding="utf-8"), encoding="utf-8")
    end = time.monotonic() + 20
    while not _said(page):
        assert time.monotonic() < end, page.evaluate(NOTICES)
        page.wait_for_timeout(100)


def test_a_run_all_line_to_another_robots_scenario_switches_the_robot_quietly(scenario_page):
    page, folder = scenario_page
    page.click("#run-all-btn")
    page.wait_for_function("__scrimmage.scenario.batch && __scrimmage.scenario.batch.running")
    page.wait_for_function("!__scrimmage.scenario.batch.running", timeout=120000)
    _line(page, "another.toml").click()
    page.wait_for_function("__scrimmage.scenario.state.path.endsWith('another.toml')"
                           " && __scrimmage.state.path.endsWith('b.toml')")
    _settle(page)
    assert not _said(page), page.evaluate(NOTICES)
    # the robot file edited elsewhere now: that is an outside change
    _outside_edit(page, folder / "b.toml")


def test_the_scenario_tabs_robot_config_list_switches_the_robot_quietly(scenario_page):
    page, folder = scenario_page
    page.select_option("#sc-config", "b.toml")
    page.wait_for_function("__scrimmage.state.path.endsWith('b.toml')")
    _settle(page)
    assert not _said(page), page.evaluate(NOTICES)
    _outside_edit(page, folder / "b.toml")


def test_a_run_all_line_to_the_same_robots_scenario_says_nothing_either(scenario_page):
    page, folder = scenario_page
    page.click("#run-all-btn")
    page.wait_for_function("__scrimmage.scenario.batch && __scrimmage.scenario.batch.running")
    page.wait_for_function("!__scrimmage.scenario.batch.running", timeout=120000)
    _line(page, "same.toml").click()
    page.wait_for_function("__scrimmage.scenario.state.path.endsWith('same.toml')")
    _settle(page)
    assert not _said(page), page.evaluate(NOTICES)
    _outside_edit(page, folder / "a.toml")


@pytest.fixture
def setup_page(browser, tmp_path, monkeypatch):  # noqa: F811
    """A page on a test of the stand-in with the arm (test_test_browser.py's). Yields (page, the test file)."""
    for k, v in (("SCRIMMAGE_SKIP_JAVA", "1"), ("SCRIMMAGE_RECENT", str(tmp_path / "recent.json")),
                 ("SCRIMMAGE_CACHE", str(tmp_path / "cache")), ("SCRIMMAGE_FOLDERS", str(tmp_path / "folders.json"))):
        monkeypatch.setenv(k, v)
    path = _write(tmp_path, '[[block]]\ndo = "wait"\nseconds = 0.5\n')
    srv = Server(path, cwd=tmp_path)
    ctx = browser.new_context(viewport={"width": 1500, "height": 950})
    logs = []
    try:
        page = ctx.new_page()
        page.set_default_timeout(30000)
        page.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
        page.goto(srv.url)
        page.wait_for_function(READY)
        yield page, path
        assert not logs, f"browser errors: {logs}"
    finally:
        close_context(ctx)
        srv.stop()


def test_setups_robot_boxes_edit_the_robot_quietly(setup_page):
    page, path = setup_page
    page.wait_for_function("__scrimmageTest.robot")
    page_units(page, "metric")      # the box in kg, as the file has it
    page.click("#tab-btn-setup")
    page.wait_for_selector("#test-mass")
    page.fill("#test-mass", "30")
    page.press("#test-mass", "Enter")
    _wait_file(lambda: _robot_part(path, "drive").get("mass") == 30.0, path)
    page.wait_for_function("__scrimmage.state.version === __scrimmageTest.robot.version")
    _settle(page)
    assert not _said(page), page.evaluate(NOTICES)
    _outside_edit(page, path.parent / "robot.toml")
