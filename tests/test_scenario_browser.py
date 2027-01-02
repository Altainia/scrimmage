"""Browser end-to-end tests of the Scenario tab of `scrimmage edit` (headless Chromium through Playwright).

The fixtures (Chromium lookup, SCRIMMAGE_REQUIRE_BROWSER, the server, `scenario_page`) live in
tests/test_assembler_browser.py, which also holds the field-picker, fail-fix-pass and Stop tests. This file adds the
rest of the spec's list: add a step, set its mode, duration and an axis, add an `at_end` check from the signal
picker, switch to the Robot tab; and the opt-in README screenshot.

The docs' screenshots are made by tools/screenshots.py.
"""
import os
import shutil
import time

import pytest

from test_assembler_browser import REPO, Server, _run, browser, scenario_page  # noqa: F401  (fixtures)
from browser_harness import close_context
from fs_helpers import read_only_dir

pytestmark = pytest.mark.browser


def _version(page) -> int:
    return page.evaluate("__scrimmage.scenario.state.version")


def _wait_edit(page, v: int):
    page.wait_for_function(f"__scrimmage.scenario.state.version > {v}")


def test_add_step_set_mode_duration_axis_and_signal_check(scenario_page):
    page, scn = scenario_page("fake_pass.toml")
    page.click("#step-row-1")

    # add a step after the selected one; it becomes the selected step
    v = _version(page)
    page.click("[data-key='tl-add']")
    page.wait_for_selector("#step-row-2")
    _wait_edit(page, v)
    assert page.locator(".step-row").count() == 3
    page.wait_for_selector("#step-row-2.selected")

    # mode and duration
    v = _version(page)
    page.click("[data-key='mode-utility']")
    _wait_edit(page, v)
    assert page.evaluate("__scrimmage.scenario.state.steps[2].mode") == "utility"
    v = _version(page)
    page.fill("#ed-duration", "2.5")
    page.keyboard.press("Enter")
    _wait_edit(page, v)
    assert page.evaluate("__scrimmage.scenario.state.steps[2].duration") == 2.5

    # an axis: add port 0, add an axis, set it to 0.5
    page.select_option("#ed-add-port", "0")
    page.wait_for_selector("[data-port='0']")
    v = _version(page)
    page.click("[aria-label='Add axis on port 0']")
    _wait_edit(page, v)
    page.wait_for_selector("#ax-0-0")
    v = _version(page)
    page.fill("#ax-0-0", "0.5")
    page.keyboard.press("Enter")
    _wait_edit(page, v)
    assert page.evaluate("__scrimmage.scenario.state.steps[2].axes['0']") == [0.5]

    # an at_end check, its signal chosen in the signal picker
    v = _version(page)
    page.select_option("#ed-add-check", "at_end")
    _wait_edit(page, v)
    page.select_option("#ck-2-0-signal-pick", "motor.left_drive.current")
    page.wait_for_function("__scrimmage.scenario.state.steps[2].checks[0].spec.signal === 'motor.left_drive.current'")
    spec = page.evaluate("__scrimmage.scenario.state.steps[2].checks[0].spec")
    assert spec["signal"] == "motor.left_drive.current"

    text = scn.read_text()
    assert 'mode = "utility"' in text and "duration = 2.5" in text and "0.5" in text
    assert "motor.left_drive.current" in text

    # the edited scenario still runs and passes (the new step has no failing check)
    page.fill("#ck-2-0-max", "1000")
    page.keyboard.press("Enter")
    page.wait_for_function("__scrimmage.scenario.state.steps[2].checks[0].spec.max === 1000")
    page.fill("#ck-2-0-min", "")
    page.keyboard.press("Enter")
    page.wait_for_function("__scrimmage.scenario.state.steps[2].checks[0].spec.min === undefined")
    _run(page, "passed")
    page.wait_for_selector("#step-row-2 .run-dot.run-pass")


def test_buttons_are_numbered_from_0_as_wpilib_2027_does(scenario_page):
    """WPILib 2027 numbers joystick buttons from 0 (the file's `buttons` list index is the button), and so does the
    step editor."""
    page, scn = scenario_page("fake_pass.toml")
    page.click("#step-row-1")
    page.select_option("#ed-add-port", "0")
    page.wait_for_selector("[data-port='0']")
    assert "0 is the first button" in page.inner_text("[data-port='0']")
    v = _version(page)
    page.click("[aria-label='Add button on port 0']")
    _wait_edit(page, v)
    page.wait_for_selector("[data-key='bt-0-0']")
    assert page.inner_text("[data-key='bt-0-0']") == "0"
    assert page.get_attribute("[data-key='bt-0-0']", "title") == "Button 0"


def test_robot_tab_opens_and_switches_back(scenario_page):
    page, _ = scenario_page("fake_pass.toml")
    page.click("#tab-btn-robot")
    page.wait_for_selector("#tab-robot:not([hidden])")
    assert page.is_hidden("#tab-scenario")
    page.wait_for_function("__scrimmage.state && __scrimmage.state.parts !== undefined")
    page.click("#tab-btn-scenario")
    page.wait_for_selector("#tab-scenario:not([hidden])")
    page.wait_for_selector(".step-row")


def test_first_robot_edit_refreshes_the_signal_picker(browser, tmp_path):
    shutil.copytree(REPO / "configs", tmp_path / "configs")
    shutil.copytree(REPO / "scenarios", tmp_path / "scenarios")
    srv = Server(tmp_path / "scenarios" / "kitbot_auto.toml", cwd=tmp_path)
    ctx = browser.new_context(viewport={"width": 1400, "height": 900})
    logs = []
    try:
        page = ctx.new_page()
        page.set_default_timeout(30000)
        page.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
        page.goto(srv.url)
        page.wait_for_selector(".step-row")
        page.wait_for_function("__scrimmage.scenario && __scrimmage.scenario.signals && __scrimmage.scenario.signals.motors")
        assert "motor.dt.left" in page.evaluate("__scrimmage.scenario.signals.motors")
        # rename the drivetrain on the Robot tab: the first robot edit of the session
        page.click("#tab-btn-robot")
        page.wait_for_selector("#tab-robot:not([hidden])")
        page.click('#tree [role="treeitem"][data-name="dt"] .tree-row')
        page.wait_for_selector("#insp-name")
        v = page.evaluate("__scrimmage.state.version")
        page.fill("#insp-name", "base")
        page.keyboard.press("Enter")
        page.wait_for_function(f"__scrimmage.state.version > {v} && __scrimmage.state.parts.some(p => p.name === 'base')")
        page.click("#tab-btn-scenario")
        page.wait_for_selector("#tab-scenario:not([hidden])")
        page.wait_for_function("__scrimmage.scenario.signals.motors.includes('motor.base.left')", timeout=10000)
        # the signal picker of the battery check lists the new name
        page.click("#step-row-1")
        page.wait_for_selector("#ck-1-1-signal-pick")
        opts = page.eval_on_selector_all("#ck-1-1-signal-pick option", "os => os.map(o => o.value)")
        assert "motor.base.left.current" in opts and not any(o.startswith("motor.dt.") for o in opts), opts
    finally:
        close_context(ctx)
        srv.stop()
    assert not logs, logs


def test_stop_is_enabled_and_works_while_the_robot_program_starts(scenario_page, tmp_path):
    from test_scenario_runs import _marked_pids, slow_robot_scenario
    page, scn = scenario_page("fake_pass.toml")
    slow, _, marker = slow_robot_scenario(tmp_path)   # writes tmp_path/slow_robot.toml (never connects)
    v = page.evaluate("__scrimmage.scenario.state.version")
    scn.write_text(scn.read_text().replace(f'"{(REPO / "tests" / "fake_robot.toml").as_posix()}"', '"slow_robot.toml"'))
    page.wait_for_function(f"__scrimmage.scenario.state.version > {v} && "
                           "__scrimmage.scenario.state.top.config === 'slow_robot.toml' && "
                           "__scrimmage.scenario.state.errors.length === 0")
    page.click("#run-btn")
    page.wait_for_function("__scrimmage.scenario.runs.length === 1 && __scrimmage.scenario.runs[0].state === 'running'")
    page.wait_for_function("document.querySelector('#run-step') && "
                           "document.querySelector('#run-step').textContent.includes('starting the robot program')")
    deadline = time.monotonic() + 30
    while not _marked_pids(marker):
        assert time.monotonic() < deadline, "the robot program didn't start"
        time.sleep(0.05)
    assert page.is_enabled("#run-stop")
    t0 = time.monotonic()
    page.click("#run-stop")
    page.wait_for_function("__scrimmage.scenario.runs[0].state !== 'running'", timeout=10000)
    assert time.monotonic() - t0 < 3
    assert page.evaluate("__scrimmage.scenario.runs[0].state") == "stopped"
    assert _marked_pids(marker) == []


def test_report_shows_ball_table(browser, tmp_path):
    """A run on the test range: the report lists the score and one row per ball (the spare slots aside) with its
    outcome."""
    from range_fixtures import shooter_cfg
    from test_range_checks import write_config
    from scrimmage.testrange.spec import load_range
    cfg = write_config(tmp_path, shooter_cfg(range={"preload": 2, "start": "blue_center"}))   # the page asks for one
    scn = tmp_path / "range.toml"
    scn.write_text(f'config = "{cfg.name}"\n\n[range]\npreload = 3\n\n[[step]]\nmode = "disabled"\nduration = 0.2\n'
                   '  [[step.check]]\n  at_end = { signal = "held", equals = 3 }\n')
    srv = Server(scn, cwd=tmp_path)
    ctx = browser.new_context(viewport={"width": 1400, "height": 900})
    logs = []
    try:
        page = ctx.new_page()
        page.set_default_timeout(30000)
        page.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
        page.goto(srv.url)
        page.wait_for_selector(".step-row")
        page.wait_for_function("__scrimmage.scenario && __scrimmage.scenario.signals && __scrimmage.scenario.runs")
        assert "score.hub_blue" in page.evaluate("__scrimmage.scenario.signals.range")
        _run(page, "passed")
        page.wait_for_selector("#rp-balls")
        rows = page.eval_on_selector_all("#rp-balls tbody tr", "rs => rs.map(r => r.querySelector('.rp-outcome').textContent)")
        assert rows == ["held", "held", "held"], rows
        # positions and speeds in the chosen units (Imperial, the default), and at once in the other
        head = page.inner_text("#rp-balls thead")
        assert "x ft" in head and "vx ft/s" in head and "exit ft/s" in head
        from browser_harness import page_units
        page_units(page, "metric")
        page.wait_for_function("document.querySelector('#rp-balls thead').textContent.includes('x m')")
        assert "vx m/s" in page.inner_text("#rp-balls thead")
        score = page.inner_text("#rp-score")
        assert "hub_blue: 0" in score and "held: 3" in score and "fired: 0" in score
        # the floor balls are off (not in the world), and the robot holds 4: one slot is spare, and the OUTPOSTS'
        # FUEL wait parked
        parked = sum(s.pool() for s in load_range("2026", REPO).stations)
        assert (f"Not listed: {parked + 1} spare balls (unused slots, or floor balls turned off)."
                in page.inner_text("#rp-balls .rp-not-listed"))
    finally:
        close_context(ctx)
        srv.stop()
    assert not logs, logs


def test_match_station_and_a_steps_game_data_write_the_file(scenario_page):
    page, scn = scenario_page("fake_pass.toml")
    v = _version(page)
    page.select_option("#sc-station", "red1")
    _wait_edit(page, v)
    assert page.evaluate("__scrimmage.scenario.state.top.match") == {"station": "red1"}
    assert '[match]\nstation = "red1"\n' in scn.read_text()

    page.click("#step-row-1")
    page.wait_for_selector("#step-row-1.selected")
    v = _version(page)
    page.fill("#ed-game-data", "B")
    page.keyboard.press("Enter")
    _wait_edit(page, v)
    assert page.evaluate("__scrimmage.scenario.state.steps[1].game_data") == "B"
    assert 'duration = 1.0\ngame_data = "B"\n' in scn.read_text()

    # step 1's box says it has none; a bad length is refused beside the Match row
    page.click("#step-row-0")
    page.wait_for_selector("#ed-game-data[placeholder='none']")
    before = scn.read_text()
    page.fill("#sc-auto_seconds", "-1")
    page.keyboard.press("Enter")
    page.wait_for_selector(".sc-match .field-msgs .error")
    assert "auto_seconds must be a positive number" in page.inner_text(".sc-match .field-msgs")
    assert scn.read_text() == before


def test_a_pose_check_shows_and_takes_the_chosen_units(scenario_page):
    """Units (Settings): a pose check's x, y and tol_xy are field lengths, feet (the default) or meters; the file keeps
    meters, a typed x reads back as typed (Review Focus 1), and switching writes nothing."""
    from browser_harness import page_units
    page, scn = scenario_page("fake_pass.toml")
    page.click("#step-row-1")
    v = _version(page)
    page.select_option("#ed-add-check", "pose")
    _wait_edit(page, v)
    j = page.evaluate("__scrimmage.scenario.state.steps[1].checks.length - 1")
    spec = lambda: page.evaluate(f"__scrimmage.scenario.state.steps[1].checks[{j}].spec")  # noqa: E731
    x, y, tol = f"#ck-1-{j}-x", f"#ck-1-{j}-y", f"#ck-1-{j}-tol_xy"
    page.wait_for_selector(x)
    assert page.inner_text(f'[data-fields="step1/check{j}/pose.x"] .unit') == "ft"
    assert page.get_attribute(tol, "placeholder") == "0.33"            # 0.1 m
    v = _version(page)
    page.fill(x, "12.5")
    page.keyboard.press("Enter")
    _wait_edit(page, v)
    assert spec()["x"] == 3.81 and spec()["y"] == 0
    assert "x = 3.81" in scn.read_text()
    assert page.input_value(x) == "12.5"                               # reads back as typed
    v = _version(page)
    page.fill(tol, "15 cm")                                            # the other system's length: refused
    page.keyboard.press("Enter")
    page.wait_for_selector(f'[data-fields="step1/check{j}/pose.tol_xy"] .error')
    assert "Units is set to Imperial" in page.inner_text(f'[data-fields="step1/check{j}/pose.tol_xy"] .error')
    page.fill(tol, "6 in")                                             # any length of the system: 6 in where ft shows
    page.keyboard.press("Enter")
    _wait_edit(page, v)
    assert spec()["tol_xy"] == pytest.approx(0.1524)
    saved = scn.read_text()

    page.fill(y, "2")                                                  # half typed when the setting changes
    page.focus(y)
    page_units(page, "metric")
    page.wait_for_function(f"document.querySelector('{x}').value === '3.81'")
    assert page.inner_text(f'[data-fields="step1/check{j}/pose.x"] .unit') == "m"
    assert page.input_value(y) == "0.6096" and page.evaluate("document.activeElement.id") == f"ck-1-{j}-y"   # 2 ft (A6)
    assert scn.read_text() == saved
    v = _version(page)
    page.keyboard.press("Enter")                                       # the 2 ft typed
    _wait_edit(page, v)
    assert spec()["y"] == 0.6096
    page_units(page, "imperial")
    page.wait_for_function(f"document.querySelector('{x}').value === '12.5'")


def test_a_pose_checks_min_moved_box_writes_meters_and_shows_refusals(scenario_page):
    """min_moved (how far the robot moved in the step: the starter scenario's check, #214) is a field length like
    tol_xy: typed in the Units setting, written in meters; a negative one is refused on its own box."""
    page, scn = scenario_page("fake_pass.toml")
    page.click("#step-row-1")
    v = _version(page)
    page.select_option("#ed-add-check", "pose")
    _wait_edit(page, v)
    j = page.evaluate("__scrimmage.scenario.state.steps[1].checks.length - 1")
    box = f"#ck-1-{j}-min_moved"
    page.wait_for_selector(box)
    assert page.inner_text(f'[data-fields="step1/check{j}/pose.min_moved"] .unit') == "ft"
    v = _version(page)
    page.fill(box, "1")
    page.keyboard.press("Enter")
    _wait_edit(page, v)
    assert page.evaluate(f"__scrimmage.scenario.state.steps[1].checks[{j}].spec.min_moved") == 0.3048
    assert "min_moved = 0.3048" in scn.read_text()
    saved = scn.read_text()
    page.fill(box, "-1")
    page.keyboard.press("Enter")
    page.wait_for_selector(f'[data-fields="step1/check{j}/pose.min_moved"] .error')
    assert "min_moved can't be negative" in page.inner_text(f'[data-fields="step1/check{j}/pose.min_moved"] .error')
    assert scn.read_text() == saved


def test_a_refused_trim_keeps_the_typed_boxes(scenario_page, tmp_path):
    """A11: a trim the server refuses (here it can't write the trimmed track) keeps what was typed in the Trim boxes,
    also when Trim is pressed after leaving them (from the keyboard: Tab, then Enter)."""
    track = tmp_path / "fake_track"             # scenario_page puts the scenario in tmp_path
    shutil.copytree(REPO / "tests" / "scenarios" / "fake_track", track)
    page, _ = scenario_page("fake_track.toml")
    page.wait_for_selector("#track-canvas")
    with read_only_dir(track) as ok:             # the trimmed copy can't be written beside it
        if not ok:
            pytest.skip("can't make a folder read-only here")
        _refused_trim(page)


def _refused_trim(page):
    page.click("#step-row-0")
    page.wait_for_selector("#trim-start")
    page.fill("#trim-start", "0.05")
    page.fill("#trim-end", "0.08")
    page.evaluate("document.querySelector('#trim-end').blur()")   # left: Trim is pressed with no box focused
    page.wait_for_timeout(50)
    page.evaluate("document.querySelector('#trim-start').dataset.old = '1'")
    page.evaluate("document.querySelector('#trim-go').click()")
    page.wait_for_function("__scrimmage.scenario.lastErrors.length > 0")
    page.wait_for_selector("#trim-start:not([data-old])")   # the refusal drew the step editor again
    assert page.input_value("#trim-start") == "0.05" and page.input_value("#trim-end") == "0.08"
    assert "can't write the trimmed track" in page.inner_text("#step-editor")


def test_sensor_checks_open_as_forms_and_write_the_file(browser, tmp_path):
    """A scenario's sensor checks open as forms with the robot's sensors and the named colors (the file untouched);
    Add check -> Sensor, then name, sees, is, when and t, write the docs' TOML with the defaults left out; a cleared
    t (with when = "by") is refused beside its box."""
    from test_scenario_server import sensor_scenario
    scn = sensor_scenario(tmp_path)
    original = scn.read_text()
    srv = Server(scn, cwd=tmp_path)
    ctx = browser.new_context(viewport={"width": 1400, "height": 900})
    logs = []
    try:
        page = ctx.new_page()
        page.set_default_timeout(30000)
        page.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
        page.goto(srv.url)
        page.wait_for_selector(".step-row")
        page.wait_for_function("__scrimmage.scenario && __scrimmage.scenario.signals && __scrimmage.scenario.signals.sensors")
        page.click("#step-row-0")
        page.wait_for_selector("#ck-0-2-when")
        assert page.locator(".card-sensor").count() == 3 and page.locator("#step-editor pre.raw").count() == 0
        names = page.eval_on_selector_all("#ck-0-0-name option", "os => os.map(o => o.value)")
        assert names == ["bin", "eye"], names
        assert page.input_value("#ck-0-0-name") == "bin" and page.input_value("#ck-0-0-is") == "on"
        assert page.input_value("#ck-0-0-when") == "end"
        assert page.locator("#ck-0-0-sees").count() == 0 and page.locator("#ck-0-0-t").count() == 0   # a beam break
        assert page.input_value("#ck-0-1-name") == "eye" and page.input_value("#ck-0-1-sees") == "red"
        assert page.input_value("#ck-0-1-when") == "by" and page.input_value("#ck-0-1-t") == "2"
        colors = page.eval_on_selector_all("#ck-0-1-sees option", "os => os.map(o => o.value)")
        assert colors[:3] == ["", "red", "blue"] and "gray" in colors
        assert page.input_value("#ck-0-2-is") == "off" and page.input_value("#ck-0-2-when") == "always"
        assert scn.read_text() == original

        def edited(do, tail: str):
            v = _version(page)
            do()
            _wait_edit(page, v)
            assert scn.read_text().endswith(f"  [[step.check]]\n  sensor = {tail}\n"), scn.read_text()

        edited(lambda: page.select_option("#ed-add-check", "sensor"), '{ name = "bin" }')
        page.wait_for_selector("#ck-0-3-name")
        edited(lambda: page.select_option("#ck-0-3-name", "eye"), '{ name = "eye" }')
        edited(lambda: page.select_option("#ck-0-3-sees", "red"), '{ name = "eye", sees = "red" }')
        edited(lambda: page.select_option("#ck-0-3-is", "off"), '{ name = "eye", is = "off", sees = "red" }')
        edited(lambda: page.select_option("#ck-0-3-is", "on"), '{ name = "eye", sees = "red" }')
        edited(lambda: page.select_option("#ck-0-3-when", "by"), '{ name = "eye", sees = "red", when = "by", t = 3 }')
        page.wait_for_selector("#ck-0-3-t")

        def type_t(text):
            page.fill("#ck-0-3-t", text)
            page.keyboard.press("Enter")
        edited(lambda: type_t("1.5"), '{ name = "eye", sees = "red", when = "by", t = 1.5 }')

        # by without t: refused beside the t box, the file kept
        before = scn.read_text()
        type_t("")
        page.wait_for_selector("[data-fields~='step0/check3/sensor.t'].has-error")
        assert "when = \"by\"" in page.inner_text("[data-fields~='step0/check3/sensor.t'] .field-msgs")
        assert scn.read_text() == before

        edited(lambda: page.select_option("#ck-0-3-when", "always"), '{ name = "eye", sees = "red", when = "always" }')
        assert page.locator("#ck-0-3-t").count() == 0
        # a beam break sees no color: choosing one drops sees
        edited(lambda: page.select_option("#ck-0-3-name", "bin"), '{ name = "bin", when = "always" }')
        page.wait_for_function("!document.querySelector('#ck-0-3-sees')")
    finally:
        close_context(ctx)
        srv.stop()
    assert not logs, logs


def test_a_step_in_test_mode_shows_as_utility(scenario_page):
    """mode = "test" is 2027's utility under its old name (normalize_mode): the editor selects Utility for it."""
    page, _ = scenario_page("fake_old_test_mode.toml")
    page.click("#step-row-0")
    page.wait_for_selector("[data-key='mode-utility'][aria-pressed='true']")
    assert page.locator("[data-fields='step0/mode'] [aria-pressed='true']").count() == 1
    assert page.locator("text=The file says").count() == 0


# Wraps the page's fetch so the state asked for without `since` at `path` (a forced refresh) reaches the page 3 s
# after the server answered it (as PR #418's Robot tab test does).
LATE_ANSWER = """(path) => {
  const real = window.fetch;
  window.__late = { answered: 0, delivered: 0 };
  window.fetch = async (p, opts) => {
    const res = await real(p, opts);
    if (String(p) === path) {
      window.__late.answered++;
      await new Promise((r) => setTimeout(r, 3000));
      window.__late.delivered++;
    }
    return res;
  };
}"""


def test_a_scenario_state_answer_overtaken_by_a_newer_one_is_not_shown(scenario_page):
    """A Language change asks for the scenario's state again; when the long poll brings a newer state (the file edited
    outside) before that answer arrives, the late answer is older and is dropped, so the page doesn't show the old
    scenario until the poll's timeout (#419, as #415 on the Robot tab)."""
    page, scn = scenario_page("fake_pass.toml")
    page.evaluate(LATE_ANSWER, "/api/scenario/state")
    page.evaluate("(tag) => import('./i18n.js').then((m) => m.setLanguage(tag))", "en-GB")
    page.wait_for_function("__late.answered > 0")     # the server answered with the scenario as it was
    scn.write_text(scn.read_text().replace("duration = 0.5", "duration = 0.75"))
    page.wait_for_function("__scrimmage.scenario.state.steps[0].duration === 0.75", timeout=30000)
    v = _version(page)
    page.wait_for_function("__late.delivered > 0", timeout=10000)
    page.wait_for_timeout(500)                        # the late answer read and applied, if it were taken
    assert page.evaluate("[__scrimmage.scenario.state.version, __scrimmage.scenario.state.steps[0].duration]") == [v, 0.75]
