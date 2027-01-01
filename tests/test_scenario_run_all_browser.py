"""Browser end-to-end tests of the Scenario tab's Run all in this folder (issue 185): the pass/fail list fills in
one line per file, each finished line opens that scenario's report, through the normal open path with its
unsaved-change guard.

The fixtures (Chromium lookup, the server, `scenario_page`) live in tests/test_assembler_browser.py.
"""
import pytest

from test_assembler_browser import REPO, Server, _run, browser, scenario_page  # noqa: F401  (fixtures)

pytestmark = pytest.mark.browser

FAKE_ROBOT = (REPO / "tests" / "fake_robot.toml").as_posix()


def _copy(folder, source, name):
    (folder / name).write_text((REPO / "tests" / "scenarios" / source).read_text()
                               .replace('"../fake_robot.toml"', f'"{FAKE_ROBOT}"'))


def _run_all(page):
    page.click("#run-all-btn")
    page.wait_for_function("__scrimmage.scenario.batch && __scrimmage.scenario.batch.running")
    page.wait_for_function("!__scrimmage.scenario.batch.running", timeout=120000)


def _line(page, name):
    return page.locator(f"#run-all-list li[data-name='{name}'] button")


def test_run_all_lists_each_file_and_opens_each_report(scenario_page, tmp_path):
    page, scn = scenario_page("fake_pass.toml")
    _copy(tmp_path, "fake_fail.toml", "fake_fail.toml")
    (tmp_path / "broken.toml").write_text('config = "no_such_robot.toml"\n[[step]]\nname = "a"\nmode = "auto"\n'
                                          'duration = 1.0\n')
    assert page.is_enabled("#run-all-btn")
    page.click("#run-all-btn")
    page.wait_for_selector("#run-all-list li[data-name='fake_fail.toml']")
    # while it goes: Run is off, Stop is on, and the list names every file (the robot config isn't one)
    page.wait_for_function("__scrimmage.scenario.batch && __scrimmage.scenario.batch.running")
    assert page.is_disabled("#run-btn") and page.is_disabled("#run-all-btn")
    names = page.eval_on_selector_all("#run-all-list li", "els => els.map((e) => e.dataset.name)")
    assert names == ["broken.toml", "fake_fail.toml", "fake_pass.toml"]
    page.wait_for_function("!__scrimmage.scenario.batch.running", timeout=120000)
    assert page.is_enabled("#run-btn") and page.is_enabled("#run-all-btn")
    assert "1 of 3" in page.text_content("#run-all-summary")
    states = page.eval_on_selector_all("#run-all-list li", "els => els.map((e) => e.dataset.state)")
    assert states == ["error", "failed", "passed"]
    assert "Couldn't run" in page.text_content("#run-all-list li[data-name='broken.toml']")
    assert "no_such_robot" in page.text_content("#run-all-list li[data-name='broken.toml']")

    # the open scenario's line: its report, as a single Run's shows
    pass_id = page.evaluate("__scrimmage.scenario.batch.items[2].run.id")
    _line(page, "fake_pass.toml").click()
    page.wait_for_function(f"document.querySelector('#run-report .rp-id') && "
                           f"document.querySelector('#run-report .rp-id').textContent === '{pass_id}'")
    assert "Passed" in page.text_content("#run-report .rp-verdict")
    assert page.evaluate("__scrimmage.scenario.state.path").endswith("fake_pass.toml")

    # another scenario's line: that scenario opens in the tab, with its report
    fail_id = page.evaluate("__scrimmage.scenario.batch.items[1].run.id")
    _line(page, "fake_fail.toml").click()
    page.wait_for_function("__scrimmage.scenario.state.path.endsWith('fake_fail.toml')")
    page.wait_for_function(f"document.querySelector('#run-report .rp-id') && "
                           f"document.querySelector('#run-report .rp-id').textContent === '{fail_id}'")
    assert "Failed" in page.text_content("#run-report .rp-verdict")
    # the list stays, and a single Run still runs the scenario now open
    assert page.locator("#run-all-list li").count() == 3
    _run(page, "failed")
    assert (tmp_path / "fake_pass.toml").read_text() == scn.read_text()


def test_opening_another_scenario_from_the_list_asks_about_an_unsaved_change(scenario_page, tmp_path):
    page, scn = scenario_page("fake_pass.toml")
    _copy(tmp_path, "fake_pass.toml", "other.toml")
    _run_all(page)
    # a change the scenario refused: the box keeps it, the file doesn't
    page.click("#step-row-1")
    page.fill("#ed-duration", "-1")
    page.keyboard.press("Enter")
    page.wait_for_function("__scrimmage.scenario.lastErrors.length > 0")
    _line(page, "other.toml").click()
    page.wait_for_selector("#sc-leave-dialog[open]")
    page.click("#sc-leave-cancel")
    page.wait_for_selector("#sc-leave-dialog", state="hidden")
    assert page.evaluate("__scrimmage.scenario.state.path").endswith("fake_pass.toml")
    assert page.input_value("#ed-duration") == "-1"
    # again, and open it
    _line(page, "other.toml").click()
    page.wait_for_selector("#sc-leave-dialog[open]")
    page.click("#sc-leave-go")
    page.wait_for_function("__scrimmage.scenario.state.path.endsWith('other.toml')")
    other_id = page.evaluate("__scrimmage.scenario.batch.items.find((i) => i.name === 'other.toml').run.id")
    page.wait_for_function(f"document.querySelector('#run-report .rp-id') && "
                           f"document.querySelector('#run-report .rp-id').textContent === '{other_id}'")
    # with nothing unsaved, a line opens its scenario without asking
    _line(page, "fake_pass.toml").click()
    page.wait_for_function("__scrimmage.scenario.state.path.endsWith('fake_pass.toml')")
    assert not page.is_visible("#sc-leave-dialog")


def test_stop_stops_run_all(scenario_page, tmp_path):
    from test_scenario_runs import _marked_pids, _wait_started, slow_robot_scenario
    page, scn = scenario_page("fake_pass.toml")
    _, _, marker = slow_robot_scenario(tmp_path)    # tmp_path/slow.toml, whose robot program never connects
    page.click("#run-all-btn")
    page.wait_for_function("__scrimmage.scenario.batch && __scrimmage.scenario.batch.running")
    _wait_started(marker)
    page.wait_for_selector("#run-all-list li[data-name='slow.toml'][data-state='running']")
    assert page.is_enabled("#run-stop")
    page.click("#run-stop")
    page.wait_for_function("!__scrimmage.scenario.batch.running", timeout=60000)
    states = page.eval_on_selector_all("#run-all-list li", "els => els.map((e) => [e.dataset.name, e.dataset.state])")
    assert states == [["fake_pass.toml", "passed"], ["slow.toml", "stopped"]]
    assert "Stopped" in page.text_content("#run-all-summary")
    assert _marked_pids(marker) == []
