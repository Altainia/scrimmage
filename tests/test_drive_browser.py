"""Browser end-to-end tests of the Drive tab (headless Chromium): Driver Station bar, sim controls, live view and
readouts against a real `scrimmage edit` driving tests/fake_robot_main.py (`--drive`: both sides follow port 0's
axis 1, pushed forward = -1, while enabled, PWM 1 negated to match the config's inverted right side, so it drives
straight).
"""
import json
import math
import os
import re
import urllib.request

import pytest

from test_assembler_browser import REPO, Server, browser, scenario_page  # noqa: F401  (fixtures)
from test_live import config_copy
from browser_harness import close_context

pytestmark = pytest.mark.browser

# One standard-mapping gamepad with its left stick pushed fully forward (axis 1 = -1).
VIRTUAL_PAD = """
(() => {
  const pad = { index: 0, id: 'Virtual pad (STANDARD GAMEPAD)', connected: true, mapping: 'standard', timestamp: 1,
                axes: [0, -1, 0, 0], buttons: Array.from({ length: 17 }, () => ({ pressed: false, touched: false, value: 0 })) };
  navigator.getGamepads = () => [pad, null, null, null];
})();
"""


@pytest.fixture
def drive_page(browser, tmp_path, monkeypatch):
    """drive_page(config=None, init_script=None) -> page on the Drive tab; the config defaults to a copy of
    tests/fake_robot.toml."""
    monkeypatch.setenv("SCRIMMAGE_NT_CONNECT_TIMEOUT", "0.5")   # the fake robot serves no NetworkTables
    servers, contexts, logs = [], [], []

    def make(config=None, init_script=None):
        cfg = config_copy(tmp_path) if config is None else config
        srv = Server(cfg, cwd=tmp_path)
        servers.append(srv)
        ctx = browser.new_context(viewport={"width": 1400, "height": 900})
        contexts.append(ctx)
        if init_script:
            ctx.add_init_script(init_script)
        page = ctx.new_page()
        page.set_default_timeout(30000)
        page.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
        page.on("console", lambda m: logs.append(f"console.{m.type}: {m.text} ({m.location.get('url') or '?'})") if m.type == "error" else None)
        page.goto(srv.url)
        page.wait_for_function("window.__scrimmage && __scrimmage.state && __scrimmage.live")
        page.click("#tab-btn-drive")
        page.wait_for_selector("#tab-drive:not([hidden])")
        page.wait_for_function("__scrimmage.live && __scrimmage.live.connected")
        return page

    make.logs = logs   # a test that makes the page log an error on purpose takes it out
    yield make
    for c in contexts:
        close_context(c)
    for s in servers:
        s.stop()
    assert not logs, f"browser errors: {logs}"


def start(page):
    page.click("#drive-start")
    page.wait_for_function("__scrimmage.live.state && __scrimmage.live.state.state === 'running' "
                           "&& __scrimmage.live.state.readouts", timeout=60000)


def x_now(page):
    """How far the robot is toward the red wall: the fake robot faces it, and WPILib 2027's field frame has +x toward
    the blue wall, so this is -x."""
    return -page.evaluate("__scrimmage.live.state.readouts.pose.x")


def stop(page):
    page.click("#drive-stop")
    page.wait_for_function("__scrimmage.live.state.state === 'stopped'", timeout=30000)


def test_a_redraw_that_fails_partway_still_shows_stopped_and_frees_start(drive_page):
    """One part of the Drive tab's redraw failing (here the bar's time line) must not leave the rest stale: after
    Stop the status says Stopped and Start can be pressed again, and the failure is logged where it can be read."""
    page = drive_page()
    start(page)
    page.evaluate("() => { document.querySelector('#drive-hud').replaceChildren = () => { throw new Error('injected hud failure'); }; }")
    stop(page)
    page.wait_for_function("document.querySelector('#drive-state').textContent === 'Stopped'", timeout=10000)
    assert page.is_enabled("#drive-start")
    assert page.is_disabled("#drive-stop")
    errors = page.evaluate("__scrimmage.live.renderErrors")
    assert errors and all("injected hud failure" in e for e in errors)
    logged = [m for m in drive_page.logs if "injected hud failure" in m]
    assert logged
    for m in logged:
        drive_page.logs.remove(m)
    start(page)    # and it starts again
    stop(page)


def test_drive_with_the_keyboard_pause_step_speed(drive_page):
    page = drive_page()
    assert page.evaluate("__scrimmage.tab") == "drive"
    assert page.is_disabled("#undo") and page.is_disabled("#redo")
    assert page.input_value("#drive-port-0") == "keyboard"   # no gamepad: the keyboard drives port 0
    start(page)
    page.wait_for_function("__scrimmage.live.frames > 0 && __scrimmage.live.lastFrame.poses.length > 0")
    page.click("[data-key='mode-teleop']")
    page.click("#drive-enable")
    page.wait_for_function("__scrimmage.live.state.enabled && __scrimmage.live.state.mode === 'teleop'")
    assert "Enabled" in page.text_content("#drive-hud")
    # where a dashboard connects: this session's own NetworkTables address (scrimmage.simslots)
    address = page.evaluate("__scrimmage.live.state.nt_address")
    assert address.startswith("127.0.0.") and page.text_content("#drive-hud .hud-nt") == f"NetworkTables {address}"

    # typing in a text box doesn't drive the robot
    page.click("#drive-signal-0")
    x0 = x_now(page)
    page.keyboard.down("w")
    page.wait_for_timeout(600)
    page.keyboard.up("w")
    page.wait_for_timeout(300)
    assert abs(x_now(page) - x0) < 0.01
    page.fill("#drive-signal-0", "")

    page.click("#drive-hud")   # focus out of the text box
    x0 = x_now(page)
    page.keyboard.down("w")
    page.wait_for_timeout(1000)
    page.keyboard.up("w")
    page.wait_for_timeout(200)
    assert x_now(page) - x0 > 0.05

    page.click("#drive-pause")
    page.wait_for_function("__scrimmage.live.state.paused && __scrimmage.live.state.state === 'paused'")
    t0 = page.evaluate("__scrimmage.live.state.t")
    page.wait_for_timeout(500)
    assert page.evaluate("__scrimmage.live.state.t") == t0
    page.click("#drive-step")
    page.wait_for_function(f"__scrimmage.live.state.t !== {t0}")
    assert page.evaluate("__scrimmage.live.state.t") - t0 == pytest.approx(0.005, abs=1e-9)
    assert page.evaluate("__scrimmage.live.state.paused")
    page.click("#drive-pause")   # Resume
    page.wait_for_function("!__scrimmage.live.state.paused")

    page.select_option("#drive-speed", "2")
    page.wait_for_function("__scrimmage.live.state.speed === 2")
    page.select_option("#drive-speed", "max")
    page.wait_for_function("__scrimmage.live.state.speed === null")
    page.select_option("#drive-speed", "1")   # back to real time: "max" takes every CPU a slow machine has
    page.wait_for_function("__scrimmage.live.state.speed === 1")

    page.keyboard.press("Space")   # focus is on the Resume button: Space still disables
    page.wait_for_function("!__scrimmage.live.state.enabled && __scrimmage.live.state.mode === 'disabled'")
    assert not page.evaluate("__scrimmage.live.state.paused")
    page.click("#drive-enable")
    page.wait_for_function("__scrimmage.live.state.enabled")
    page.keyboard.press("Space")   # right after clicking Enable, focus still on it
    page.wait_for_function("!__scrimmage.live.state.enabled")
    page.click("#drive-hud")
    page.keyboard.press("Enter")
    page.wait_for_function("__scrimmage.live.state.enabled")
    page.keyboard.press("Space")
    page.wait_for_function("!__scrimmage.live.state.enabled")

    # readouts and the console
    assert re.search(r"x\s*-?\d", page.text_content("#drive-readouts"))
    assert page.locator("#drive-readouts .motor-row").count() == 2
    page.wait_for_function("document.querySelector('#drive-console').textContent.length > 0")
    stop(page)


def test_the_bar_says_why_it_is_slow(drive_page):
    """A live state message with `slow` adds the reason to the bar; one without it takes the reason away."""
    page = drive_page()
    start(page)
    page.click("#drive-resume") if page.evaluate("__scrimmage.live.state.paused") else None
    inject = """async (slow) => {
      const { sharedStream } = await import('./livestream.js');
      const stream = await sharedStream();
      const s = { ...__scrimmage.live.state, paused: false, slow };
      stream.dispatchEvent(new CustomEvent('state', { detail: s }));   // render runs synchronously
      const el = document.querySelector('#drive-hud .hud-slow');
      return el ? el.textContent : null;
    }"""
    assert page.evaluate(inject, {"what": "contacts", "part": "intake"}) == "slower than real time: intake's ball contacts"
    assert page.evaluate(inject, None) is None
    stop(page)


def test_a_signal_picker_plots_the_signal(drive_page):
    page = drive_page()
    start(page)
    page.fill("#drive-signal-0", "battery")
    page.press("#drive-signal-0", "Tab")
    page.wait_for_function("__scrimmage.live.state.signals && typeof __scrimmage.live.state.signals.battery === 'number'")
    page.wait_for_function("__scrimmage.live.plots[0] > 2")   # samples in the first plot
    stop(page)


def test_a_virtual_gamepad_on_port_0_drives(drive_page):
    page = drive_page(init_script=VIRTUAL_PAD)
    assert page.input_value("#drive-port-0") == "0"   # the first connected gamepad goes on port 0
    page.select_option("#drive-port-0", "keyboard")
    page.select_option("#drive-port-0", "0")
    start(page)
    page.click("[data-key='mode-teleop']")
    x0 = x_now(page)
    page.click("#drive-hud")
    page.keyboard.press("Enter")
    page.wait_for_function("__scrimmage.live.state.enabled")
    page.wait_for_function(f"-__scrimmage.live.state.readouts.pose.x - ({x0}) > 0.05", timeout=10000)
    page.keyboard.press("Space")
    page.wait_for_function("!__scrimmage.live.state.enabled")
    stop(page)


def test_a_config_without_a_robot_program_shows_why(drive_page, tmp_path):
    text = (REPO / "configs" / "kitbot.toml").read_text()
    head, _, tail = text.partition("[robot_program]")
    cfg = tmp_path / "kitbot.toml"
    cfg.write_text(head + "[telemetry]" + tail.partition("[telemetry]")[2])
    page = drive_page(cfg)
    # Start is disabled with the reason before anyone presses it
    page.wait_for_selector("#drive-banner:not([hidden])")
    words = page.text_content("#drive-banner-text")
    assert "[robot_program]" not in words and "robot code" in words      # plain words, not the file's table name
    assert page.text_content("#drive-banner-robot").strip() == "Go to Robot code"
    assert page.is_disabled("#drive-start")
    # fixed on disk: the banner goes and Start comes back
    cfg.write_text(text)
    page.wait_for_selector("#drive-banner", state="hidden")
    assert not page.is_disabled("#drive-start")
    cfg.write_text(head + "[telemetry]" + tail.partition("[telemetry]")[2])
    page.wait_for_selector("#drive-banner:not([hidden])")
    page.click("#drive-banner-robot")
    page.wait_for_selector("#tab-robot:not([hidden])")
    page.wait_for_selector("#code-panel:not([hidden])")        # where the robot is pointed at its code


def test_drive_this_robot_from_the_scenario_tab(scenario_page):
    page, _ = scenario_page("fake_pass.toml")
    page.click("#sc-drive")
    page.wait_for_selector("#tab-drive:not([hidden])")
    assert page.evaluate("__scrimmage.tab") == "drive"
    page.click("#tab-btn-scenario")
    page.wait_for_selector("#tab-scenario:not([hidden])")
    assert not page.is_disabled("#tab-btn-drive")


def test_a_reload_shows_the_servers_chosen_mode(drive_page):
    page = drive_page()
    start(page)
    page.click("[data-key='mode-auto']")
    page.wait_for_function("__scrimmage.live.state.chosen_mode === 'auto'")
    page.reload()
    page.wait_for_function("window.__scrimmage && __scrimmage.state && __scrimmage.live")
    page.click("#tab-btn-drive")
    page.wait_for_function("__scrimmage.live.connected && __scrimmage.live.state && __scrimmage.live.state.state === 'paused'")
    page.wait_for_timeout(300)
    assert page.get_attribute("[data-key='mode-auto']", "aria-pressed") == "true"
    assert page.get_attribute("[data-key='mode-teleop']", "aria-pressed") == "false"
    page.click("#drive-enable")
    page.wait_for_function("__scrimmage.live.state.enabled")
    assert page.evaluate("__scrimmage.live.state.mode") == "auto"
    page.click("#drive-disable")
    stop(page)


def test_drive_tab_selects_dont_take_the_driving_keys(drive_page):
    page = drive_page()
    start(page)
    page.click("[data-key='mode-teleop']")
    page.click("#drive-enable")
    page.wait_for_function("__scrimmage.live.state.enabled && __scrimmage.live.state.mode === 'teleop'")
    page.focus("#drive-camera")
    page.select_option("#drive-camera", "top")   # a pick leaves the keys to the robot
    x0 = x_now(page)
    page.keyboard.down("w")
    page.wait_for_timeout(1000)
    page.keyboard.up("w")
    page.wait_for_timeout(200)
    assert x_now(page) - x0 > 0.05
    page.keyboard.press("1")
    page.keyboard.press("2")
    assert page.input_value("#drive-camera") == "top" and page.input_value("#drive-speed") == "1"

    page.focus("#drive-speed")    # focused without a pick: the driving keys still go to the robot
    x0 = x_now(page)
    page.keyboard.down("w")
    page.wait_for_timeout(1000)
    page.keyboard.up("w")
    page.wait_for_timeout(200)
    assert x_now(page) - x0 > 0.05
    page.keyboard.press("2")      # button 2, not 2x
    page.wait_for_timeout(300)
    assert page.evaluate("__scrimmage.live.state.speed") == 1 and page.input_value("#drive-speed") == "1"
    page.keyboard.press("m")      # not a driving key: the list's own type-ahead picks max
    page.wait_for_function("__scrimmage.live.state.speed === null")
    page.keyboard.press("Space")
    page.wait_for_function("!__scrimmage.live.state.enabled")
    stop(page)


def test_the_settings_language_list_keeps_its_keys_on_the_drive_tab(drive_page):
    """The Settings menu's Language drop-down isn't a Drive control: Enter doesn't enable the robot there, and a
    driving letter typed in it doesn't drive (it is the list's own type-ahead)."""
    page = drive_page()
    start(page)
    page.click("[data-key='mode-teleop']")
    page.click("#settings-btn")
    page.focus("#settings-language")
    assert page.evaluate("document.activeElement.id") == "settings-language"
    page.keyboard.press("Enter")
    page.wait_for_timeout(400)
    assert not page.evaluate("__scrimmage.live.state.enabled")
    page.click("#drive-enable")
    page.wait_for_function("__scrimmage.live.state.enabled && __scrimmage.live.state.mode === 'teleop'")
    page.click("#settings-btn")   # Enable's click closed the menu
    page.focus("#settings-language")
    assert page.evaluate("document.activeElement.id") == "settings-language"
    x0 = x_now(page)
    page.keyboard.down("w")
    page.wait_for_timeout(1000)
    page.keyboard.up("w")
    page.wait_for_timeout(200)
    assert abs(x_now(page) - x0) < 0.02
    page.click("#drive-disable")
    stop(page)


# No gamepad at load (browsers expose one only after a button press); __plugPad() connects one.
LATE_PAD = """
(() => {
  const pads = [null, null, null, null];
  navigator.getGamepads = () => pads;
  window.__plugPad = () => {
    pads[0] = { index: 0, id: 'Late pad (STANDARD GAMEPAD)', connected: true, mapping: 'standard', timestamp: 1,
                axes: [0, -1, 0, 0], buttons: Array.from({ length: 17 }, () => ({ pressed: false, touched: false, value: 0 })) };
    const e = new Event('gamepadconnected');
    e.gamepad = pads[0];
    window.dispatchEvent(e);
  };
})();
"""


def test_a_gamepad_connected_after_load_takes_port_0(drive_page):
    page = drive_page(init_script=LATE_PAD)
    assert page.input_value("#drive-port-0") == "keyboard"
    page.evaluate("__plugPad()")
    page.wait_for_function("document.querySelector('#drive-port-0').value === '0'")
    assert page.evaluate("__scrimmage.live.assignments") == {"0": 0}
    assert "port 0" in page.text_content("#notices")

    # a port 0 the student set stays as they set it
    page = drive_page(init_script=LATE_PAD)
    page.select_option("#drive-port-0", "")
    page.select_option("#drive-port-0", "keyboard")
    page.evaluate("__plugPad()")
    page.wait_for_function("[...document.querySelector('#drive-port-0').options].some((o) => o.value === '0')")
    assert page.input_value("#drive-port-0") == "keyboard"
    assert page.evaluate("__scrimmage.live.assignments") == {"0": "keyboard"}


def test_the_match_controls_start_from_the_config_and_set_the_station(drive_page, tmp_path):
    cfg = config_copy(tmp_path)
    cfg.write_text(cfg.read_text() + '\n[match]\nstation = "red3"\ntimer = true\n')
    page = drive_page(cfg)
    start(page)
    page.wait_for_function("document.querySelector('#drive-station').value === 'red3'")
    assert page.is_checked("#drive-timer") and not page.is_checked("#drive-fms")
    assert page.input_value("#drive-game-data") == ""
    page.select_option("#drive-station", "blue2")
    page.wait_for_function("__scrimmage.live.state.readouts.match.station === 'blue2'")
    page.check("#drive-fms")
    page.wait_for_function("__scrimmage.live.state.readouts.match.fms === true")
    page.click("[data-key='mode-teleop']")
    page.fill("#drive-game-data", "R")
    page.press("#drive-game-data", "Tab")
    page.wait_for_function("__scrimmage.live.state.match.game_data === 'R'")
    assert page.evaluate("__scrimmage.live.state.readouts.match.game_data") == ""   # disabled: it waits
    page.click("#drive-enable")
    page.wait_for_function("__scrimmage.live.state.readouts.match.game_data === 'R'")
    page.wait_for_function("/match \\d/.test(document.querySelector('#drive-hud').textContent)")
    page.click("#drive-disable")
    stop(page)


def test_the_auto_and_teleop_lengths_are_set_in_the_match_section(drive_page, tmp_path):
    cfg = config_copy(tmp_path)
    cfg.write_text(cfg.read_text() + '\n[match]\ntimer = true\nauto_seconds = 15\n')
    page = drive_page(cfg)
    assert page.is_disabled("#drive-auto_seconds") and page.is_disabled("#drive-teleop_seconds")
    start(page)
    page.wait_for_function("document.querySelector('#drive-auto_seconds').value === '15'")
    assert page.input_value("#drive-teleop_seconds") == "140"
    page.fill("#drive-teleop_seconds", "90")
    page.press("#drive-teleop_seconds", "Tab")
    page.wait_for_function("__scrimmage.live.state.match.teleop_seconds === 90")
    page.fill("#drive-auto_seconds", "25")
    page.press("#drive-auto_seconds", "Tab")
    page.wait_for_function("__scrimmage.live.state.match.auto_seconds === 25")
    # an emptied box, or a length of 0, gets the session's length back and sends nothing
    for bad in ("", "0"):
        page.fill("#drive-auto_seconds", bad)
        page.press("#drive-auto_seconds", "Tab")
        page.wait_for_function("document.querySelector('#drive-auto_seconds').value === '25'")
    assert page.evaluate("__scrimmage.live.state.match.auto_seconds") == 25
    page.click("[data-key='mode-teleop']")
    page.click("#drive-enable")
    page.wait_for_function("(() => { const m = __scrimmage.live.state.readouts.match; "
                           "return m.match_time > 80 && m.match_time <= 90; })()")
    page.click("#drive-disable")
    stop(page)


# ---- the FRC Driver Station app drives (sub-project 28) -------------------------------------------------------

REAL_DS_OFF = ["[data-key='mode-teleop']", "[data-key='mode-auto']", "[data-key='mode-utility']", "#drive-enable",
               "#drive-disable", "#drive-station", "#drive-fms", "#drive-timer", "#drive-game-data", "#drive-port-0",
                "#drive-auto_seconds", "#drive-teleop_seconds",
               "#drive-pause", "#drive-step", "#drive-record", "#drive-ds-source"]


def assert_real_ds_controls_off(page):
    for sel in REAL_DS_OFF:
        assert page.is_disabled(sel), sel
        assert page.get_attribute(sel, "title"), sel   # the tooltip says why
    assert "FRC Driver Station" in page.get_attribute("#drive-enable", "title")
    assert "real time" in page.get_attribute("#drive-pause", "title")
    assert "Recording" in page.get_attribute("#drive-record", "title")
    assert "stop and start again" in page.get_attribute("#drive-ds-source", "title")


def test_the_frc_driver_station_choice_turns_the_page_controls_off(drive_page):
    """The fake robot has no DS socket, so the bar waits for the Driver Station; the page's DS controls are off, and
    the page sends nothing the server refuses (no error notices, even with Enter and W pressed)."""
    page = drive_page()
    assert page.input_value("#drive-ds-source") == "page" and page.is_hidden("#drive-real-ds")
    page.select_option("#drive-ds-source", "real")
    start(page)
    page.wait_for_function("__scrimmage.live.state.real_ds === true")
    assert_real_ds_controls_off(page)
    bar = page.text_content("#drive-real-ds")
    assert "The FRC Driver Station is driving" in bar and "Waiting for the Driver Station" in bar, bar
    assert "Driver Station app" in page.text_content("#drive-keys-hint")
    # B21: the Match timer box says the app runs the timer, rather than following the match time
    assert page.evaluate("document.querySelector('#drive-timer').indeterminate") and not page.is_checked("#drive-timer")
    assert "runs the match timer" in page.get_attribute("#drive-timer", "title")
    page.click("#drive-hud")
    page.keyboard.press("Enter")
    page.keyboard.down("w")
    page.wait_for_timeout(600)
    page.keyboard.up("w")
    assert not page.evaluate("__scrimmage.live.state.enabled")
    assert not page.query_selector("#notices .notice-error"), page.text_content("#notices")
    stop(page)
    assert page.is_enabled("#drive-ds-source") and page.is_hidden("#drive-real-ds")
    assert page.input_value("#drive-ds-source") == "real"   # the student's pick stays for the next Start


@pytest.mark.usefixtures("ds_ports")
def test_the_tab_shows_that_the_robot_is_not_listening_for_the_ds(drive_page, tmp_path):
    """The fake robot has no DS socket: once the start timeout passes, the tab says so, under "Warnings"."""
    page = drive_page(config_copy(tmp_path, start_timeout=5))
    assert page.is_hidden("#drive-warnings")
    page.select_option("#drive-ds-source", "real")
    start(page)
    page.wait_for_selector("#drive-warnings", timeout=30000)
    text = page.text_content("#drive-warnings")
    assert "Warnings" in text and "isn't listening for the Driver Station (UDP 1110)" in text, text
    stop(page)


def test_many_warnings_show_the_newest_and_fold_the_earlier_ones(drive_page):
    """The page shows the last three warnings; the earlier ones open from a line saying how many, which stays open
    while state messages keep coming."""
    # five warnings put into each state message as the page reads it
    page = drive_page(init_script="""(() => { const parse = JSON.parse; JSON.parse = (...args) => {
      const m = parse(...args);
      if (m && m.type === 'state') m.warnings = [1, 2, 3, 4, 5].map((i) => `warning number ${i}`);
      return m;
    }; })();""")
    start(page)
    page.wait_for_selector("#drive-warnings")
    shown = page.locator("#drive-warnings > ul > li")
    assert shown.all_text_contents() == ["warning number 3", "warning number 4", "warning number 5"]
    assert page.is_hidden("#drive-warnings details li >> nth=0")
    assert page.text_content("#drive-warnings summary") == "2 earlier warnings"
    page.click("#drive-warnings summary")
    assert page.locator("#drive-warnings details li").all_text_contents() == ["warning number 1", "warning number 2"]
    t = page.evaluate("__scrimmage.live.state.t")
    page.wait_for_function(f"__scrimmage.live.state.t > {t} + 0.3")   # more state messages, the same warnings
    assert page.is_visible("#drive-warnings details li >> nth=0")
    stop(page)


@pytest.mark.real_ds
@pytest.mark.usefixtures("ds_ports")
def test_the_bar_follows_the_frc_driver_station(drive_page, tmp_path):
    """A real RobotPy program with the DS socket and tests/fake_ds.py as the FRC Driver Station app: the choice starts
    from the config's [driver_station] real, and the read-only bar goes from waiting to teleop enabled at red2."""
    for mod in ("wpilib", "halsim_ws", "halsim_ds_socket", "scrimmage_lockstep"):
        pytest.importorskip(mod)
    from fake_ds import FakeDS
    from test_real_ds_robot_e2e import CONFIG
    cfg = tmp_path / "real_ds_probe.toml"
    cfg.write_text(CONFIG + "\n[driver_station]\nreal = true\n")
    page = drive_page(cfg)
    assert page.input_value("#drive-ds-source") == "real"
    start(page)
    page.wait_for_function("__scrimmage.live.state.real_ds === true")
    assert_real_ds_controls_off(page)
    assert "Waiting for the Driver Station" in page.text_content("#drive-real-ds")
    ds = FakeDS()
    try:
        ds.set(True, "teleop", "red2", fms=True)
        ds.start()
        page.wait_for_function("document.querySelector('#drive-real-ds-state').textContent === 'Teleop enabled'")
        bar = page.text_content("#drive-real-ds")
        assert "Station red2" in bar and "FMS attached" in bar, bar
        assert page.evaluate("__scrimmage.live.state.enabled") and "Enabled" in page.text_content("#drive-hud")
        assert page.input_value("#drive-station") == "red2" and page.is_checked("#drive-fms")
        assert_real_ds_controls_off(page)
        ds.set(False, "teleop", "red2", fms=True)
        page.wait_for_function("document.querySelector('#drive-real-ds-state').textContent === 'Disabled'")
        assert not page.query_selector("#notices .notice-error"), page.text_content("#notices")
        # B21: the app stops; over 1 s with no DS packet, the bar says the Driver Station went silent
        ds.stop()
        page.wait_for_function("document.querySelector('#drive-real-ds-state').textContent === "
                               "'Connected (Driver Station silent)'", timeout=10000)
        assert page.evaluate("__scrimmage.live.state.match.silent") is True
    finally:
        ds.stop()
    stop(page)


def _post(page, path, body=None):
    """POST to the assembler from the test (not the page), with the page's token."""
    from urllib.parse import parse_qs, urlsplit
    u = urlsplit(page.url)
    token = parse_qs(u.fragment)["token"][0]   # the hash is "#drive&token=…"
    base = f"{u.scheme}://{u.netloc}"
    req = urllib.request.Request(base + path, data=json.dumps(body or {}).encode(), method="POST",
                                 headers={"X-Scrimmage-Token": token, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def test_a_real_ds_start_that_ends_before_its_answer_leaves_the_page_idle(drive_page):
    """The session starts and stops while the Start request's answer is held back: once the answer comes, the idle
    page doesn't keep the FRC Driver Station look (the stream may never send a state after it)."""
    page = drive_page()
    page.select_option("#drive-ds-source", "real")

    def hold_the_answer(route):
        resp = route.fetch()           # the server takes the Start
        _post(page, "/api/live/stop")
        route.fulfill(response=resp)   # the answer comes after the session has stopped

    page.route("**/api/live/start", hold_the_answer)
    page.click("#drive-start")
    page.wait_for_function("__scrimmage.live.state && __scrimmage.live.state.state === 'stopped'", timeout=30000)
    page.wait_for_selector("#drive-real-ds", state="hidden", timeout=10000)
    assert page.is_enabled("#drive-ds-source") and page.is_enabled("#drive-start")
    assert "Driver Station app" not in page.text_content("#drive-keys-hint")


def test_the_readouts_and_the_push_force_follow_the_units(drive_page):
    """Units (Settings): the pose (feet or meters), the speed and the push force (lbf or N, sent in newtons) follow
    the setting, at once while driving."""
    from browser_harness import page_units
    page = drive_page()
    assert page.input_value("#push-force") == "20"                     # a round default in lbf (Imperial)
    assert page.inner_text("#push-force-unit") == "lbf"
    page.evaluate("""() => { const send = WebSocket.prototype.send; window.sent = [];
      WebSocket.prototype.send = function (d) { window.sent.push(d); return send.call(this, d); }; }""")
    pushes = lambda: page.evaluate(  # noqa: E731
        "window.sent.map((d) => { try { return JSON.parse(d); } catch { return null; } }).filter((m) => m && m.cmd === 'push')")
    start(page)
    page.wait_for_function("document.querySelector('#drive-readouts').textContent.includes(' ft ·')")
    assert "ft/s" in page.text_content("#drive-readouts")
    page.fill("#push-force", "50")
    page.click("#push-go")
    page.wait_for_function("window.sent.some((d) => d.includes('\"push\"'))")
    assert pushes()[-1]["force_n"] == pytest.approx(50 * 4.4482216152605)

    page_units(page, "metric")
    page.wait_for_function("document.querySelector('#drive-readouts').textContent.includes(' m ·')")
    assert "m/s" in page.text_content("#drive-readouts")
    assert page.inner_text("#push-force-unit") == "N"
    assert page.input_value("#push-force") == "222.4"                  # the force just pushed, now in newtons
    page.fill("#push-force", "100 N")
    page.click("#push-go")
    page.wait_for_function("window.sent.filter((d) => d.includes('\"push\"')).length === 2")
    assert pushes()[-1]["force_n"] == 100
    stop(page)


def test_the_opmode_picker_lists_the_modes_opmodes_and_runs_the_one_chosen(drive_page, tmp_path):
    """A WPILib 2027 OpModeRobot (tests/opmode_probe_py): the Opmode picker shows the robot's opmodes for the chosen
    mode, and the one chosen runs when enabled. A TimedRobot (the other tests' robot) shows no picker."""
    pytest.importorskip("wpilib")
    from test_opmodes_e2e import CONFIG
    cfg = tmp_path / "opmode_probe.toml"
    cfg.write_text(CONFIG)
    page = drive_page(cfg)
    assert page.is_hidden("#drive-opmode")
    start(page)
    page.wait_for_function("__scrimmage.live.state.opmodes.length === 3")
    page.click("[data-key='mode-teleop']")
    page.wait_for_function("!document.querySelector('#drive-opmode').hidden")
    assert [o for o in page.eval_on_selector_all("#drive-opmode option", "os => os.map(o => o.textContent)")] == ["Drive"]
    page.click("[data-key='mode-auto']")
    page.wait_for_function("document.querySelectorAll('#drive-opmode option').length === 3")
    names = page.eval_on_selector_all("#drive-opmode option", "os => os.map(o => o.value)")
    assert names == ["", "Left side", "Right side"]
    page.select_option("#drive-opmode", "Right side")
    page.wait_for_function("__scrimmage.live.state.chosen_opmode === 'Right side'")
    page.click("#drive-enable")
    page.wait_for_function("__scrimmage.live.state.enabled && __scrimmage.live.state.opmode === 'Right side'")
    assert page.input_value("#drive-opmode") == "Right side"
    page.click("#drive-disable")
    stop(page)


def test_the_opmode_picker_shows_what_enable_will_run(drive_page, tmp_path):
    """Disabled after running one auto opmode, choosing the other shows the one chosen, and a round trip through
    Teleop comes back to the kept one, which Enable runs."""
    pytest.importorskip("wpilib")
    from test_opmodes_e2e import CONFIG
    cfg = tmp_path / "opmode_probe.toml"
    cfg.write_text(CONFIG)
    page = drive_page(cfg)
    start(page)
    page.wait_for_function("__scrimmage.live.state.opmodes.length === 3")
    page.click("[data-key='mode-auto']")
    page.wait_for_function("document.querySelectorAll('#drive-opmode option').length === 3")
    page.select_option("#drive-opmode", "Right side")
    page.click("#drive-enable")
    page.wait_for_function("__scrimmage.live.state.enabled && __scrimmage.live.state.opmode === 'Right side'")
    page.click("#drive-disable")
    page.wait_for_function("!__scrimmage.live.state.enabled")
    page.select_option("#drive-opmode", "Left side")
    page.wait_for_function("__scrimmage.live.state.chosen_opmode === 'Left side'")
    page.wait_for_timeout(500)                 # a few state updates: the picker must not snap back
    assert page.input_value("#drive-opmode") == "Left side"
    page.click("[data-key='mode-teleop']")
    page.click("[data-key='mode-auto']")
    page.wait_for_timeout(500)
    page.click("#drive-enable")
    page.wait_for_function("__scrimmage.live.state.enabled && __scrimmage.live.state.opmode !== null")
    assert page.evaluate("__scrimmage.live.state.opmode") == page.input_value("#drive-opmode")
    page.click("#drive-disable")
    stop(page)


def test_switching_while_enabled_to_a_mode_with_several_opmodes_waits_for_the_choice(drive_page, tmp_path):
    """Enabled in Teleop, Auto (two opmodes) shows the picker and keeps the robot in Teleop until one is chosen."""
    pytest.importorskip("wpilib")
    from test_opmodes_e2e import CONFIG
    cfg = tmp_path / "opmode_probe.toml"
    cfg.write_text(CONFIG)
    page = drive_page(cfg)
    start(page)
    page.wait_for_function("__scrimmage.live.state.opmodes.length === 3")
    page.click("[data-key='mode-teleop']")
    page.click("#drive-enable")
    page.wait_for_function("__scrimmage.live.state.enabled && __scrimmage.live.state.opmode === 'Drive'")
    page.click("[data-key='mode-auto']")
    page.wait_for_timeout(1500)                # longer than the page's mode settle time
    assert page.get_attribute("[data-key='mode-auto']", "aria-pressed") == "true"
    assert page.input_value("#drive-opmode") == ""
    assert page.evaluate("__scrimmage.live.state.mode") == "teleop"
    assert not page.query_selector("#notices .notice-error"), page.text_content("#notices")
    page.select_option("#drive-opmode", "Left side")
    page.wait_for_function("__scrimmage.live.state.mode === 'auto' && __scrimmage.live.state.opmode === 'Left side'")
    page.click("#drive-disable")
    stop(page)


def test_the_push_force_default_is_round_in_either_units(drive_page):
    """Before any push, the box shows a round force in the chosen units (100 N, 20 lbf), not one converted from the
    other system (22.4809 lbf)."""
    from browser_harness import page_units
    page = drive_page()
    assert page.input_value("#push-force") == "20"
    page_units(page, "metric")
    page.wait_for_function("document.querySelector('#push-force-unit').textContent === 'N'")
    assert page.input_value("#push-force") == "100"


def test_the_overlay_counts_balls_a_source_makes_and_a_sink_takes(drive_page, tmp_path):
    """A floor source on the 2026 field: after Start the overlay's last line says the six balls it made and none
    sunk. The robot set down on the area scatters its balls and the source makes more once it is moved off; Reset
    robot (paused, so the source makes none meanwhile) moves only the robot, so the count it reached stays (a reset
    fill would say 6 again); Reset all moves the robot back too and puts the field back, so it says 6. The overlay's
    text with and without zones is test_live_frontend's."""
    from range_fixtures import shooter_cfg
    from test_drive_record_browser import drag_on_field, wait_pose_near
    from test_range_checks import write_config
    (tmp_path / "robot").mkdir()
    zones = {"start": "blue_center", "source": [{"name": "practice", "center": [2.27, 2.535]}]}
    cfg = write_config(tmp_path / "robot", shooter_cfg(range=zones))
    page = drive_page(cfg)
    start(page)
    score = "document.querySelector('#drive-canvas .view-score')"
    page.wait_for_function(f"!{score}.hidden && {score}.textContent.endsWith('made 6 · sunk 0')", timeout=30000)
    home = page.evaluate("__scrimmage.live.state.readouts.pose")
    page.wait_for_function("__scrimmage.miniField && __scrimmage.miniField.enabled")
    area = (2.27, 2.535)     # the source's center (WPILib 2027 field frame, as the config has it)
    drag_on_field(page, area, (area[0], area[1] + 1))
    # Set down on the source's balls, the robot is knocked about (up to 0.4 m seen) before it settles, and on a busy
    # machine the first pose the page shows is already 0.1 m off: within 0.5 m of the area (home is 3.4 m away) says
    # the move took
    wait_pose_near(page, *area, tol=0.5)
    drag_on_field(page, (area[0] - 2, area[1]), (area[0] - 2, area[1] + 1))     # off the area: it fills again
    wait_pose_near(page, area[0] - 2, area[1])
    made = f"Number({score}.textContent.match(/made (\\d+)/)[1])"
    page.wait_for_function(f"{made} >= 7", timeout=30000)
    page.click("#drive-pause")
    page.wait_for_function("__scrimmage.live.state.paused")
    reached = page.evaluate(made)
    page.click("#drive-reset")
    wait_pose_near(page, home["x"], home["y"])
    text = page.text_content("#drive-canvas .view-score")
    assert text.startswith("hub_blue 0\n") and text.endswith(f"made {reached} · sunk 0"), text
    # Reset all puts the field back too: the source's first fill again, so the count says 6
    drag_on_field(page, (area[0] - 2, area[1] + 1), (area[0] - 2, area[1] + 2))
    wait_pose_near(page, area[0] - 2, area[1] + 1)
    page.click("#drive-reset-all")
    wait_pose_near(page, home["x"], home["y"])
    page.wait_for_function(f"{score}.textContent.endsWith('made 6 · sunk 0')", timeout=10000)
    assert page.evaluate("__scrimmage.live.state.state") == "paused"


def test_the_practice_switch_writes_the_zones_and_they_come_at_the_next_start(drive_page, tmp_path):
    """The Driver Station column's Practice switch: hidden off the 2026 field; on it, Intake writes the practice
    source and the sink into the robot config, and the next Start makes the source's six balls. While the robot runs
    a hint says a change waits for the next Start."""
    import tomllib
    from range_fixtures import shooter_cfg
    from test_range_checks import write_config
    plain = drive_page()
    assert plain.is_hidden("#drive-practice-row")
    (tmp_path / "robot").mkdir()
    cfg = write_config(tmp_path / "robot", shooter_cfg(range={"start": "blue_center"}))
    page = drive_page(cfg)
    page.wait_for_selector("#drive-practice-row:not([hidden])")
    assert page.input_value("#drive-practice") == "off"
    page.select_option("#drive-practice", "intake")
    page.wait_for_function("__scrimmage.state.practice === 'intake'")
    rng = tomllib.loads(cfg.read_text())["range"]
    assert [s["name"] for s in rng["source"]] == ["intake_practice"] and [k["name"] for k in rng["sink"]] == ["behind_the_hub"]
    assert page.is_hidden("#drive-practice-hint")
    start(page)
    score = "document.querySelector('#drive-canvas .view-score')"
    page.wait_for_function(f"!{score}.hidden && {score}.textContent.endsWith('made 6 · sunk 0')", timeout=30000)
    assert page.is_visible("#drive-practice-hint")
    page.select_option("#drive-practice", "off")
    page.wait_for_function("__scrimmage.state.practice === 'off'")
    assert "source" not in tomllib.loads(cfg.read_text())["range"]
    stop(page)
    assert page.is_hidden("#drive-practice-hint")


def _free_orbit(page):
    page.select_option("#drive-camera", "free")
    page.wait_for_function("__scrimmage.live3d && __scrimmage.live3d.camera === 'free' && __scrimmage.live3d.groups > 0")
    box = page.locator("#tab-drive canvas.view-canvas").bounding_box()
    return box


def _on_screen(page, p):
    return page.evaluate("(p) => __scrimmage.live3d.screenOf(p)", p)


def test_free_orbit_turns_pans_and_zooms_about_the_point_under_the_pointer(drive_page):
    """Free orbit takes its reference point from under the pointer: a turn swings the view about that point (it stays
    put on the screen), a pan carries it with the pointer, and a zoom closes in on it (it stays under the pointer)."""
    page = drive_page()
    box = _free_orbit(page)
    # a point toward the far side of the field, away from the view's center (the old fixed turning point)
    x, y = box["x"] + box["width"] * 0.75, box["y"] + box["height"] * 0.4
    page.mouse.move(x, y)
    page.mouse.down()
    pivot = page.evaluate("__scrimmage.live3d.pivot")
    assert pivot is not None
    sx, sy = _on_screen(page, pivot)
    assert abs(sx - x) < 1.5 and abs(sy - y) < 1.5   # the picked point is the one under the pointer
    eye0 = page.evaluate("__scrimmage.live3d.eye")
    for k in range(1, 9):
        page.mouse.move(x + 10 * k, y + 4 * k)
    page.mouse.up()
    assert page.evaluate("__scrimmage.live3d.eye") != eye0   # the view turned
    sx, sy = _on_screen(page, pivot)
    assert abs(sx - x) < 1.5 and abs(sy - y) < 1.5, (sx, sy, x, y)   # about the picked point

    # a pan (the right button) carries the point under the pointer along with it
    page.mouse.move(x, y)
    page.mouse.down(button="right")
    pivot = page.evaluate("__scrimmage.live3d.pivot")
    page.mouse.move(x - 30, y + 10)
    page.mouse.move(x - 60, y + 20)
    page.mouse.up(button="right")
    sx, sy = _on_screen(page, pivot)
    assert abs(sx - (x - 60)) < 3 and abs(sy - (y + 20)) < 3, (sx, sy, x - 60, y + 20)

    # a zoom closes in on the point under the pointer and leaves it there
    x, y = x - 60, y + 20
    page.mouse.move(x, y)
    for _ in range(3):
        page.mouse.wheel(0, -200)
        page.wait_for_timeout(50)
    pivot = page.evaluate("__scrimmage.live3d.pivot")
    eye = page.evaluate("__scrimmage.live3d.eye")
    sx, sy = _on_screen(page, pivot)
    assert abs(sx - x) < 3 and abs(sy - y) < 3, (sx, sy, x, y)
    d0 = sum((a - b) ** 2 for a, b in zip(eye0, pivot)) ** 0.5
    assert sum((a - b) ** 2 for a, b in zip(eye, pivot)) ** 0.5 < d0


def test_the_station_is_picked_while_stopped_and_the_driver_camera_stands_there(drive_page):
    """Station works while stopped: it picks where the next Start begins, and the Driver station camera stands
    behind that station in its alliance wall (1 is the leftmost as seen from the station; red looks the other way)
    with a wider view. Dragging turns the driver's head; a double-click looks straight out again."""
    page = drive_page()
    page.select_option("#drive-camera", "driver")
    page.wait_for_function("__scrimmage.live3d && __scrimmage.live3d.camera === 'driver' && __scrimmage.live3d.groups > 0")
    assert page.is_enabled("#drive-station") and page.input_value("#drive-station") == "blue1"
    v = page.evaluate("__scrimmage.live3d")
    assert v["station"] == "blue1" and v["fov"] == 65 and abs(v["eye"][2] - 1.7) < 1e-9
    blue1 = v["eye"]
    page.select_option("#drive-station", "red1")
    page.wait_for_function("__scrimmage.live3d.station === 'red1'")
    red1 = page.evaluate("__scrimmage.live3d.eye")
    assert red1[0] - blue1[0] > 16   # across the field, both behind their walls
    assert abs((blue1[1] - red1[1]) - 2 * 1.83) < 1e-6   # blue1 is blue's left (+y), red1 is red's (-y)
    page.select_option("#drive-station", "red3")
    page.wait_for_function("__scrimmage.live3d.station === 'red3'")
    assert abs(page.evaluate("__scrimmage.live3d.eye")[1] - (red1[1] + 2 * 1.83)) < 1e-6

    box = page.locator("#tab-drive canvas.view-canvas").bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    eye = page.evaluate("__scrimmage.live3d.eye")
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 60, y + 30)
    page.mouse.up()
    look = page.evaluate("__scrimmage.live3d.look")
    assert look["yaw"] > 0.02 and look["pitch"] > -12 * math.pi / 180 + 0.01   # left and up: the scene follows the pointer
    assert page.evaluate("__scrimmage.live3d.eye") == eye   # the head turns; the driver stays put
    page.mouse.dblclick(x, y)
    assert page.evaluate("__scrimmage.live3d.look")["yaw"] == 0

    start(page)
    assert page.evaluate("__scrimmage.live.state.match.station") == "red3"
    stop(page)
    assert page.is_enabled("#drive-station") and page.input_value("#drive-station") == "red3"
    page.select_option("#drive-camera", "top")
    assert page.evaluate("__scrimmage.live3d.fov") == 50
