"""The Robot tab's parts library reloads when the page gets focus back (#218): a part folder added, fixed or exported
again on disk shows without reloading the page, a reload that finds nothing new leaves the library as it was, and a
burst of focus events makes one request."""
import shutil

import pytest

from test_assembler_browser import REPO, browser, make_page  # noqa: F401  (fixtures)

pytestmark = pytest.mark.browser

PART = REPO / "tests" / "parts" / "intake" / "part.toml"

# what the page does when the student comes back to it from another window: the window gets focus, and (from
# another browser tab) the document becomes visible
COME_BACK = """() => { window.dispatchEvent(new Event("focus"));
                       document.dispatchEvent(new Event("visibilitychange")); }"""


def _library_requests(page) -> list:
    seen = []
    page.on("request", lambda r: seen.append(r.url) if "/api/robot/library" in r.url else None)
    return seen


def test_a_part_folder_added_on_disk_shows_when_the_page_gets_focus(make_page, tmp_path):
    page, cfg = make_page("kitbot.toml")
    page.wait_for_function("window.__scrimmage.store.library")
    assert "shelf" not in page.inner_text("#library")
    (tmp_path / "parts" / "shelf").mkdir(parents=True)
    shutil.copy(PART, tmp_path / "parts" / "shelf" / "part.toml")
    page.evaluate(COME_BACK)
    page.wait_for_selector('#library button[aria-label="Add intake (folder)"]')
    # fixed on disk: a part.toml with an error shows its error (and the folder's name), and the fix shows when the
    # page gets focus again
    (tmp_path / "parts" / "shelf" / "part.toml").write_text("[part\n", encoding="utf-8")
    page.evaluate(COME_BACK)
    page.wait_for_selector('#library button[aria-label="Add shelf (folder)"][disabled]')
    shutil.copy(PART, tmp_path / "parts" / "shelf" / "part.toml")
    page.evaluate(COME_BACK)
    page.wait_for_selector('#library button[aria-label="Add intake (folder)"]:not([disabled])')


def test_a_burst_of_focus_events_makes_one_request(make_page):
    page, _ = make_page("kitbot.toml")
    page.wait_for_function("window.__scrimmage.store.library")
    seen = _library_requests(page)
    for _ in range(5):
        page.evaluate(COME_BACK)
    page.wait_for_timeout(1500)
    assert len(seen) == 1, seen


def test_a_reload_that_finds_nothing_new_changes_nothing(make_page, tmp_path):
    (tmp_path / "parts" / "shelf").mkdir(parents=True)
    shutil.copy(PART, tmp_path / "parts" / "shelf" / "part.toml")
    page, _ = make_page("kitbot.toml", viewport=(1400, 500))
    page.wait_for_function("window.__scrimmage.store.library")
    page.wait_for_selector('#library button[aria-label="Add intake (folder)"]')
    page.fill("#folder-path", "../half typed")
    page.focus("#folder-path")
    page.evaluate("""() => { const d = document.querySelector('#library details.lib-more'); d.open = true;
                             const s = document.querySelector('#library'); s.scrollTop = 200;
                             window.__libMark = document.querySelector('#library .lib-item'); }""")
    seen = _library_requests(page)
    page.evaluate(COME_BACK)
    page.wait_for_timeout(1500)
    assert len(seen) == 1, seen
    got = page.evaluate("""() => ({ same: window.__libMark === document.querySelector('#library .lib-item'),
        scroll: document.querySelector('#library').scrollTop,
        open: document.querySelector('#library details.lib-more').open,
        focused: document.activeElement && document.activeElement.id })""")
    assert got == {"same": True, "scroll": 200, "open": True, "focused": "folder-path"}, got
    assert page.input_value("#folder-path") == "../half typed"


def test_a_reload_that_finds_a_new_folder_keeps_what_the_student_was_doing(make_page, tmp_path):
    page, _ = make_page("kitbot.toml", viewport=(1400, 500))
    page.wait_for_function("window.__scrimmage.store.library")
    page.fill("#folder-path", "../half typed")
    page.focus("#folder-path")
    page.keyboard.press("Home")
    page.evaluate("""() => { document.querySelector('#library details.lib-more').open = true;
                             document.querySelector('#library').scrollTop = 150; }""")
    (tmp_path / "parts" / "shelf").mkdir(parents=True)
    shutil.copy(PART, tmp_path / "parts" / "shelf" / "part.toml")
    page.evaluate(COME_BACK)
    page.wait_for_selector('#library button[aria-label="Add intake (folder)"]')
    got = page.evaluate("""() => ({ scroll: document.querySelector('#library').scrollTop,
        open: document.querySelector('#library details.lib-more').open,
        focused: document.activeElement && document.activeElement.id,
        caret: document.activeElement.selectionStart })""")
    assert got == {"scroll": 150, "open": True, "focused": "folder-path", "caret": 0}, got
    assert page.input_value("#folder-path") == "../half typed"
