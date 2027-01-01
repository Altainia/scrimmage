"""Browser tests of the Robot tab's Inspection section (headless Chromium): the checkbox that adds and removes
[inspection], the season, the two weights in the Units setting, what the robot is over, and the full report.

The fixtures (Chromium lookup, the Server helper) live in tests/test_assembler_browser.py.
"""
import json
import tomllib

import pytest

from scrimmage.config import build_world, load_config
from scrimmage.inspection.report import inspect_world, render
from test_assembler_browser import CONTRAST_JS, Server, browser  # noqa: F401  (fixtures)
from browser_harness import close_context

pytestmark = pytest.mark.browser

# The stock chassis is over the 2026 frame perimeter limit
CHASSIS = '[[part]]\nname = "drive"\nstock = "chassis"\nids = { gyro = "Pigeon2:1" }\n'
LB = 0.45359237


@pytest.fixture
def open_robot(browser, tmp_path, monkeypatch):
    """open_robot(text) -> (page on the Robot tab, the config's path)."""
    monkeypatch.setenv("SCRIMMAGE_FOLDERS", str(tmp_path / "folders.json"))
    servers, contexts, logs = [], [], []

    def make(text: str = CHASSIS):
        cfg = tmp_path / "robot.toml"
        cfg.write_text(text, encoding="utf-8")
        srv = Server(cfg, cwd=tmp_path)
        servers.append(srv)
        ctx = browser.new_context(viewport={"width": 1400, "height": 900})
        contexts.append(ctx)
        page = ctx.new_page()
        page.set_default_timeout(30000)
        page.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
        page.on("console", lambda m: logs.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)
        page.goto(srv.url)
        page.wait_for_function("window.__scrimmage && __scrimmage.state")
        page.wait_for_selector("#insp-rules-on")
        return page, cfg

    yield make
    for c in contexts:
        close_context(c)
    for s in servers:
        s.stop()
    assert not logs, f"browser errors: {logs}"


def _raw(cfg) -> dict:
    return tomllib.loads(cfg.read_text(encoding="utf-8"))


def _saved(page, v0):
    page.wait_for_function(f"__scrimmage.state.version > {v0}")


def _version(page) -> int:
    return page.evaluate("__scrimmage.state.version")


def _units(page, system):
    page.click("#settings-btn")
    page.click(f"[data-setting='units'][data-value='{system}']")
    page.click("#settings-btn")


def test_checkbox_season_and_weights(open_robot):
    page, cfg = open_robot()
    assert not page.is_checked("#insp-rules-on")
    assert page.is_hidden("#insp-season") and page.is_hidden("#insp-report")

    v = _version(page)
    page.check("#insp-rules-on")
    _saved(page, v)
    assert _raw(cfg)["inspection"] == {}
    page.wait_for_selector("#insp-season", state="visible")
    assert page.locator("#insp-season option").first.inner_text() == "From the field (2026)"
    assert page.input_value("#insp-season") == ""
    # unset weights: empty boxes showing the estimate in pounds
    assert page.input_value("#insp-battery-mass") == "" and page.input_value("#insp-bumper-mass") == ""
    assert page.get_attribute("#insp-battery-mass", "placeholder") == "12.89 lb (estimate)"
    assert page.get_attribute("#insp-bumper-mass", "placeholder") == "15 lb (estimate)"
    assert "Weigh your battery" in page.inner_text("#inspection")
    over = page.locator("#insp-over li").all_inner_texts()
    assert any(x.startswith("2026 R104: frame perimeter") for x in over), over

    v = _version(page)
    page.fill("#insp-battery-mass", "13")
    page.press("#insp-battery-mass", "Enter")
    _saved(page, v)
    assert _raw(cfg)["inspection"]["battery_mass"] == pytest.approx(13 * LB)
    page.wait_for_function("document.querySelector('#insp-battery-mass').value === '13'")

    _units(page, "metric")
    page.wait_for_function("document.querySelector('#insp-battery-mass').value === '5.897'")
    assert page.get_attribute("#insp-bumper-mass", "placeholder") == "6.804 kg (estimate)"
    page.wait_for_function("document.querySelector('#insp-over').textContent.includes(' mm')")
    v = _version(page)
    page.fill("#insp-bumper-mass", "6.5")
    page.press("#insp-bumper-mass", "Tab")
    _saved(page, v)
    assert _raw(cfg)["inspection"]["bumper_mass"] == 6.5

    v = _version(page)
    page.select_option("#insp-season", "2013")
    _saved(page, v)
    assert _raw(cfg)["inspection"]["season"] == 2013
    page.wait_for_function("!document.querySelector('#insp-over')?.textContent.includes('2026 R104')")

    # a refused value says why beside its box, and the file keeps what it had
    page.fill("#insp-bumper-mass", "-1")
    page.press("#insp-bumper-mass", "Enter")
    page.wait_for_selector("#inspection [data-field='inspection/bumper_mass'] .error")
    assert _raw(cfg)["inspection"]["bumper_mass"] == 6.5
    page.fill("#insp-bumper-mass", "heavy")
    page.press("#insp-bumper-mass", "Enter")
    assert "kg" in page.inner_text("#inspection [data-field='inspection/bumper_mass'] .error")

    # an emptied box goes back to the estimate
    v = _version(page)
    page.fill("#insp-bumper-mass", "")
    page.press("#insp-bumper-mass", "Enter")
    _saved(page, v)
    assert "bumper_mass" not in _raw(cfg)["inspection"]

    v = _version(page)
    page.uncheck("#insp-rules-on")
    _saved(page, v)
    assert "inspection" not in _raw(cfg)
    page.wait_for_selector("#insp-season", state="hidden")
    v = _version(page)
    page.click("#undo")
    _saved(page, v)
    assert _raw(cfg)["inspection"]["season"] == 2013
    page.wait_for_function("document.querySelector('#insp-rules-on').checked")


def test_full_report_is_what_inspect_prints(open_robot):
    page, cfg = open_robot(CHASSIS + "[inspection]\n")
    config = load_config(cfg)
    expected = "\n".join(render(inspect_world(build_world(config), config.raw)))
    page.click("#insp-report")
    page.wait_for_selector("#insp-report-dialog[open]")
    assert page.text_content("#insp-report-text") == expected
    for scheme in ("light", "dark"):
        page.emulate_media(color_scheme=scheme)
        page.wait_for_timeout(100)
        for sel in ("#insp-report-dialog", "#inspection"):
            bad = page.evaluate(f"({CONTRAST_JS}).check(document.querySelector({json.dumps(sel)}))")
            assert not bad, (scheme, sel, bad)
    page.click("#insp-report-dialog button")
    page.wait_for_selector("#insp-report-dialog", state="hidden")


def test_section_is_robot_wide_and_survives_selection(open_robot):
    page, cfg = open_robot(CHASSIS + "[inspection]\nbattery_mass = 5.8\n")
    assert page.is_checked("#insp-rules-on")
    page.fill("#insp-bumper-mass", "1")      # half typed: a redraw of the inspector must not take it
    page.evaluate("__scrimmage.select(null)")
    assert page.input_value("#insp-bumper-mass") == "1"
