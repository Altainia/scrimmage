"""The first-run question (static/firstrun.js): Units and Language, preselected from the browser's locale, asked once
when there is no settings file yet. In headless Chromium, each context with its own locale.

The fixtures (Chromium lookup, the Server helper) live in tests/test_assembler_browser.py.
"""
import pytest

from scrimmage import settings
from test_assembler_browser import Server, browser  # noqa: F401  (fixtures)
from browser_harness import close_context

pytestmark = pytest.mark.browser

DIALOG = "#first-run-dialog"


@pytest.fixture
def open_page(browser, tmp_path, monkeypatch):
    """open(locale="en-US", before=(), server=None) -> page with .server; conftest's "no first run" is taken off,
    so a server started here asks while there is no settings file."""
    monkeypatch.delenv("SCRIMMAGE_FIRST_RUN")
    servers, contexts, logs = [], [], []

    def open_(locale="en-US", before=(), server=None):
        srv = server
        if srv is None:
            srv = Server(None, cwd=tmp_path, before=before)
            servers.append(srv)
        ctx = browser.new_context(viewport={"width": 1400, "height": 900}, locale=locale)
        contexts.append(ctx)
        p = ctx.new_page()
        p.set_default_timeout(20000)
        p.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
        p.on("console", lambda m: logs.append(f"console.{m.type}: {m.text}") if m.type == "error" and "status of 500" not in m.text else None)    # the refused save
        p.goto(srv.url)
        p.wait_for_function("window.__scrimmage && __scrimmage.mode")
        p.server = srv
        return p

    yield open_
    for c in contexts:
        close_context(c)
    for s in servers:
        s.stop()
    assert not logs, f"browser errors: {logs}"


def _file():
    return settings.settings_dir() / "settings.toml"


def _asked(page):
    """Whether the page asks, once it has its settings (app.js awaits them before it sets the mode)."""
    return page.is_visible(DIALOG)


def _chosen(page):
    page.wait_for_selector(DIALOG, state="visible")
    return page.input_value("#first-run-units"), page.input_value("#first-run-language")


def _reload(page):
    page.reload()
    page.wait_for_function("window.__scrimmage && __scrimmage.mode")


@pytest.mark.parametrize("locale, units, language", [
    ("en-US", "imperial", "en-US"),
    ("de-DE", "metric", "en-US"),       # no German catalog yet: American English
    ("en-GB", "metric", "en-GB"),
])
def test_the_question_starts_from_the_browsers_locale(open_page, locale, units, language):
    page = open_page(locale)
    assert _chosen(page) == (units, language)
    assert not _file().exists()     # asking writes nothing


def test_the_guess_for_other_locales(open_page):
    page = open_page()
    guess = """async (lists) => {
      const { guess } = await import('./firstrun.js');
      return lists.map((l) => { const g = guess(l, ['en-US', 'en-GB']); return [g.units, g.language]; });
    }"""
    cases = {
        ("es-US",): ["imperial", "en-US"],            # US customary goes by the region, not the language
        ("en-LR",): ["imperial", "en-US"],
        ("my-MM",): ["imperial", "en-US"],
        ("es-PR",): ["imperial", "en-US"],
        ("en",): ["imperial", "en-US"],               # no region said: the language's likeliest one
        ("fr",): ["metric", "en-US"],
        ("en-AU",): ["metric", "en-US"],              # the base language's first catalog
        ("EN-gb",): ["metric", "en-GB"],
        ("de", "en-GB"): ["metric", "en-GB"],         # the first region said, the first language supported
        ("fr-CA", "en-US"): ["metric", "en-US"],
        (): ["imperial", "en-US"],
        ("not a tag",): ["imperial", "en-US"],
    }
    assert page.evaluate(guess, [list(c) for c in cases]) == list(cases.values())


def test_saving_writes_the_choice_and_never_asks_again(open_page):
    page = open_page("de-DE")
    assert _chosen(page) == ("metric", "en-US")
    page.select_option("#first-run-language", "en-GB")
    page.click("#first-run-save")
    page.wait_for_selector(DIALOG, state="hidden")
    page.wait_for_function("document.documentElement.lang === 'en-GB'")
    assert settings.load() == settings.Settings(units="metric", language="en-GB")
    assert page.get_attribute("#settings-units-label ~ .seg [data-value=metric]", "aria-pressed") == "true"
    _reload(page)
    assert not _asked(page)
    assert not _asked(open_page("de-DE"))      # nor does the next editor


@pytest.mark.parametrize("close", [lambda page: page.click("#first-run-later"),
                                   lambda page: page.keyboard.press("Escape")], ids=["later", "escape"])
def test_closing_without_choosing_asks_again_next_run_only(open_page, close):
    page = open_page("de-DE")
    page.wait_for_selector(DIALOG, state="visible")
    with page.expect_response(lambda r: "/api/settings" in r.url and r.request.method == "POST"):
        close(page)
    page.wait_for_selector(DIALOG, state="hidden")
    assert not _file().exists()
    assert page.get_attribute("#settings-units-label ~ .seg [data-value=imperial]", "aria-pressed") == "true"
    _reload(page)
    assert not _asked(page)
    assert not _asked(open_page("de-DE", server=page.server))     # another tab of this run
    assert _chosen(open_page("de-DE")) == ("metric", "en-US")     # the next run


def test_a_choice_made_in_another_tab_closes_the_question(open_page):
    page = open_page()
    other = open_page(server=page.server)
    other.wait_for_selector(DIALOG, state="visible")
    page.click("#first-run-save")
    other.wait_for_selector(DIALOG, state="hidden")     # by the poll


def test_a_refused_save_is_said_in_the_dialog_which_stays(open_page):
    page = open_page()
    page.wait_for_selector(DIALOG, state="visible")
    _file().parent.mkdir(parents=True, exist_ok=True)

    def refuse(route):
        if route.request.method == "POST":
            route.fulfill(status=500, content_type="application/json", body='{"error": "no room on the disk"}')
        else:
            route.continue_()
    page.route("**/api/settings*", refuse)
    page.click("#first-run-save")
    page.wait_for_selector("#first-run-error", state="visible")
    assert "no room on the disk" in page.inner_text("#first-run-error") and _asked(page)


@pytest.mark.parametrize("args", [("--units", "metric"), ("--language", "en-GB")])
def test_units_or_language_on_the_command_line_never_asks(open_page, args):
    assert not _asked(open_page(before=args))
