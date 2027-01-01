"""The Robot (Assembler and its Robot code panel), Part, Drive and Start pages in another language, in headless
Chromium: index.html's data-i18n text, each tab's t() text and the server's words follow the Language setting live,
and a half-typed box survives the switch.

Some tests use the shipped en-GB catalog (its British spellings); the others swap in a catalog of their own through
the settings answer (catalog()), so they can check words en-GB spells the same. The fixtures live in
tests/test_assembler_browser.py and tests/test_part_browser.py.
"""
import json
from pathlib import Path

import pytest

from test_assembler_browser import Server, browser, make_page  # noqa: F401  (fixtures)
from test_part_browser import _open
from browser_harness import close_context

pytestmark = pytest.mark.browser
REPO = Path(__file__).resolve().parent.parent


def catalog(page, entries):
    """Answer the page's settings requests as en-GB with these entries (and their own catalog_version), and load."""
    def answer(route):
        # a fetch that fails (a dropped connection on a slow runner) lets the request through as it is: an exception
        # here would leave it unanswered, and the page's fetch would wait forever; the page asks again in 2 s
        try:
            res = route.fetch()
            data = res.json()
        except Exception:      # noqa: BLE001 (any failure: the next poll asks again)
            route.continue_()
            return
        data.update(language="en-GB", catalog=entries, catalog_version="test-" + str(len(entries)))
        try:
            route.fulfill(response=res, body=json.dumps(data))
        except Exception:      # noqa: BLE001 - english() unrouted while this fetch was out: the request went on as
            pass               # it was; raised here it would fail the next call ("Route is already handled")
    page.route("**/api/settings*", answer)
    # not awaiting load(): page.evaluate has no timeout, so a request never answered would hang the test (once 26
    # minutes on a Windows runner); the wait below gives up after the page's timeout instead
    page.evaluate("import('./settings.js').then((m) => { m.load(); })")
    page.wait_for_function("document.documentElement.lang === 'en-GB'")


def english(page):
    page.unroute("**/api/settings*")
    page.evaluate("import('./settings.js').then((m) => { m.load(); })")      # not awaited: see catalog()
    page.wait_for_function("document.documentElement.lang === 'en-US'")


def switch(page, tag):
    assert page.evaluate("(tag) => import('./i18n.js').then((m) => m.setLanguage(tag))", tag) is None
    page.wait_for_function("(tag) => document.documentElement.lang === tag", arg=tag)


# -- the Robot tab -------------------------------------------------------------------------------------------------
def test_the_robot_tab_in_en_gb(make_page, language, units):
    language("en-GB")
    units("metric")
    page, _ = make_page("kitbot.toml")
    assert page.get_attribute("html", "lang") == "en-GB"
    # a translated string, and a sentence whose placeholder is filled in the new words
    assert page.get_attribute("#cg", "title") == \
        "The robot's centre of gravity at its start pose, from the floor at the frame's centre"
    assert page.get_attribute("#insp-pos-0", "aria-label") == "Offset x (millimetres)"
    # a stock part's parameter docs are the server's (parts/stock, N_()), in the same language
    assert "distance from each frame edge to a corner mount (module centre)" in page.text_content("#inspector")


OVERLAP = ("{sink_table} '{sink}' overlaps {source_table} '{source}': the balls the source makes there are taken at "
           "once")
NO_ID = "{part}.{slot} has no device ID, so it won't move"
LAUNCHER = """import sys
from pathlib import Path

from scrimmage import i18n

i18n.LOCALES = Path(sys.argv.pop(1))    # the test's own catalogs
from scrimmage.__main__ import main     # noqa: E402

main()
"""


def test_the_robot_tabs_assembly_warnings_follow_a_language_change(browser, tmp_path):  # noqa: F811
    """#388: the assembly's warnings are worded again by the server in the new language, a range's (a checks.Said,
    once shown in American English whatever the setting) and a part's alike. The server reads a catalog of the
    test's own, so the words really change (the shipped en-GB spells these the same)."""
    locales = tmp_path / "locales"
    locales.mkdir()
    (locales / "en-GB.json").write_text(json.dumps({
        "_language": "English (UK)", OVERLAP: "the sink {sink} swallows the balls of {source} (GB)",
        NO_ID: "{part}.{slot} is not plugged in (GB)"}), encoding="utf-8")
    (tmp_path / "with_locales.py").write_text(LAUNCHER, encoding="utf-8")
    cfg = tmp_path / "bot.toml"
    text = (REPO / "configs" / "range_practice.toml").read_text(encoding="utf-8")
    assert 'ids = { spin = "PWM:3" }' in text
    cfg.write_text(text.replace('ids = { spin = "PWM:3" }', "", 1)      # a part's slot with no device ID
                   + '\n[[range.sink]]\nname = "k"\ncenter = [2.27, 2.535]\n', encoding="utf-8")   # over a source
    srv = Server(cfg, cwd=tmp_path, launcher=(str(tmp_path / "with_locales.py"), str(locales)))
    ctx = browser.new_context(viewport={"width": 1400, "height": 900})
    errors = []
    try:
        page = ctx.new_page()
        page.set_default_timeout(30000)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(srv.url)
        page.wait_for_function("window.__scrimmage && __scrimmage.state && __scrimmage.scene")
        us_range = "[[range.sink]] 'k' overlaps [[range.source]] 'intake_practice'"
        warned = "(() => { const s = __scrimmage.state; return s && s.warnings.map((w) => w.message).join('\\n'); })()"
        page.wait_for_function(f"document.querySelector('#messages').textContent.includes({json.dumps(us_range)})")
        assert "hopper_floor.spin has no device ID, so it won't move" in page.evaluate(warned)
        switch(page, "en-GB")
        page.wait_for_function("document.querySelector('#messages').textContent.includes("
                               "'the sink k swallows the balls of intake_practice (GB)')")
        assert us_range not in page.text_content("#messages")
        assert "hopper_floor.spin is not plugged in (GB)" in page.evaluate(warned)
        switch(page, "en-US")
        page.wait_for_function(f"document.querySelector('#messages').textContent.includes({json.dumps(us_range)})")
        assert "(GB)" not in page.evaluate(warned)
    finally:
        close_context(ctx)
        srv.stop()
    assert not errors, errors


def test_a_half_typed_inspector_box_survives_a_language_switch(make_page, units):
    """Review Focus 3: the inspector redraws in the new words, and the box being typed in keeps its text and focus."""
    units("metric")
    page, cfg = make_page("kitbot.toml")
    before = cfg.read_text()
    page.click("#insp-p-length")
    page.fill("#insp-p-length", "700")
    switch(page, "en-GB")
    page.wait_for_function("document.querySelector('#insp-pos-0').getAttribute('aria-label') === 'Offset x (millimetres)'")
    assert page.input_value("#insp-p-length") == "700"
    assert page.evaluate("document.activeElement.id") == "insp-p-length"
    assert cfg.read_text() == before          # nothing was committed by the switch
    switch(page, "en-US")
    assert page.get_attribute("#insp-pos-0", "aria-label") == "Offset x (millimeters)"
    assert page.input_value("#insp-p-length") == "700"


def test_the_pages_markup_follows_the_language(make_page):
    page, _ = make_page("kitbot.toml")
    shown = page.text_content("#file-path")          # a script wrote it: data-i18n leaves it alone
    catalog(page, {"Parts library": "The parts", "Undo (Ctrl+Z)": "Take it back (Ctrl+Z)",
                   "The file this tab edits": "Not this", "verb\u0004Step": "One step", "Settings": "Choices"})
    assert page.text_content("#library-title") == "The parts"
    assert page.get_attribute("#undo", "title") == "Take it back (Ctrl+Z)"
    assert page.text_content("#drive-step") == "One step"          # data-i18n-context="verb"
    assert page.get_attribute("#settings-menu", "aria-label") == "Choices"
    assert page.text_content("#file-path") == shown
    english(page)
    assert page.text_content("#library-title") == "Parts library"
    assert page.get_attribute("#undo", "title") == "Undo (Ctrl+Z)"


def test_the_robot_code_panel_follows_the_language(make_page):
    page, _ = make_page("kitbot.toml")
    page.click("#center-code")
    page.wait_for_function("(document.querySelector('#code-battery-voltage') || {}).placeholder === '12 (the default)'")
    catalog(page, {"{value} (the default)": "default: {value}", "More settings": "Further settings",
                   "Battery voltage": "Battery volts"})
    page.wait_for_function("document.querySelector('#code-battery-voltage').placeholder === 'default: 12'")
    assert page.text_content("#code-more summary") == "Further settings"
    assert page.text_content("label[for='code-battery-voltage']") == "Battery volts"


# -- the Drive tab -------------------------------------------------------------------------------------------------
def test_the_drive_tab_follows_the_language(make_page):
    page, _ = make_page("kitbot.toml")
    page.click("#tab-btn-drive")
    page.wait_for_function("document.querySelector('#drive-state').textContent === 'Not started'")
    catalog(page, {"Not started": "Not begun", "Port {n}": "Joystick port {n}", "Joysticks": "Sticks"})
    page.wait_for_function("document.querySelector('#drive-state').textContent === 'Not begun'")
    assert page.text_content("[data-port='0'] .port-label") == "Joystick port 0"
    assert "Sticks" in page.evaluate("[...document.querySelectorAll('#drive-ds h3')].map((e) => e.textContent)")


# -- the Part tab --------------------------------------------------------------------------------------------------
def test_the_part_tab_in_en_gb(browser, tmp_path, monkeypatch, language):
    language("en-GB")
    page, _, close = _open(browser, tmp_path, monkeypatch, "climber.step")
    try:
        line = page.text_content("#part-inspector .part-line")
        assert line.startswith("Weight ") and " · centre of gravity x " in line
        assert "centre of gravity" in page.text_content(".part-legend")
        page.click('#part-tree [data-body="arm_A"]')
        page.wait_for_selector("#part-body-mass")
        assert "Centre of gravity" in page.text_content("#part-inspector")
    finally:
        close()


# -- the Start page ------------------------------------------------------------------------------------------------
def test_the_start_page_follows_the_language_and_keeps_a_typed_name(browser, tmp_path, monkeypatch):
    monkeypatch.setenv("SCRIMMAGE_RECENT", str(tmp_path / "recent.json"))
    monkeypatch.setenv("SCRIMMAGE_FOLDERS", str(tmp_path / "folders.json"))
    srv = Server(None, cwd=tmp_path)
    ctx = browser.new_context(viewport={"width": 1400, "height": 900})
    try:
        page = ctx.new_page()
        page.goto(srv.url)
        page.wait_for_selector("#start-page h1")
        page.click("#start-page [data-key='robot']")      # the Robot card's chooser, then its New robot…
        page.click("#chooser-new")
        page.fill("#start-name", "mybot")
        catalog(page, {"Recent": "Lately", "Make something new": "Make a new thing", "Create": "Make it",
                       "Folder:": "Directory:", "Change…": "Pick another…",
                       "A file name such as mybot (.toml is added). It can start with folders, such as sim/mybot; folders that aren't there are made.": "A name such as mybot (.toml goes on the end)."})
        page.wait_for_function("[...document.querySelectorAll('#start-page h2')].some((e) => e.textContent === 'Lately')")
        assert page.text_content("#start-create") == "Make it"
        assert "A name such as mybot (.toml goes on the end)." in page.text_content("#start-new")
        assert "Directory:" in page.text_content("#start-new")
        assert page.text_content("#start-folder-change") == "Pick another…"
        assert page.input_value("#start-name") == "mybot"           # the form wasn't rebuilt
    finally:
        close_context(ctx)
        srv.stop()


def test_every_recent_kind_has_a_word_and_both_cad_pickers_say_what_they_do(browser, tmp_path, monkeypatch):
    """Recent tags are words, never a file kind's key ("test"); the CAD form's two pickers differ: one sends a copy of
    the file, the other uses it where it is (and opens a part made already)."""
    from scrimmage.assembler import recent
    monkeypatch.setenv("SCRIMMAGE_RECENT", str(tmp_path / "recent.json"))
    monkeypatch.setenv("SCRIMMAGE_FOLDERS", str(tmp_path / "folders.json"))
    (tmp_path / "intake.test.toml").write_text("")
    (tmp_path / "ideas").mkdir()
    recent.remember(tmp_path / "intake.test.toml", "test")
    recent.remember(tmp_path / "ideas", "session")
    srv = Server(None, cwd=tmp_path)
    ctx = browser.new_context(viewport={"width": 1400, "height": 900})
    try:
        page = ctx.new_page()
        page.goto(srv.url)
        page.wait_for_selector("#start-recent .start-kind")
        assert page.eval_on_selector_all("#start-recent .start-kind", "xs => xs.map(x => x.textContent)") == \
            ["Idea session", "Test"]
        page.click("#start-page [data-key='part']")
        page.click("#chooser-new")
        assert page.text_content("#start-cad-browse-btn").strip() == "Use a file where it is…"
        assert page.text_content("#start-drop button").strip() == "Choose a file to copy in…"
    finally:
        close_context(ctx)
        srv.stop()
