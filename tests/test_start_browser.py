"""Browser tests of the editor's start page (`scrimmage edit` with no FILE), headless Chromium through Playwright.

The fixtures (Chromium lookup, the Server helper) live in tests/test_assembler_browser.py.
"""
import json
import shutil
from pathlib import Path

import pytest

from scrimmage.assembler import recent

from test_assembler_browser import REPO, Server, browser  # noqa: F401  (fixtures)
from browser_harness import close_context

pytestmark = pytest.mark.browser


@pytest.fixture
def make_start_page(browser, tmp_path):
    """make_start_page(*extra_args) -> page on a server started in tmp_path with no file (or with the given args)."""
    servers, contexts, logs = [], [], []

    def make(*extra: str):
        srv = Server(None, *extra, cwd=tmp_path)
        servers.append(srv)
        ctx = browser.new_context(viewport={"width": 1400, "height": 900})
        contexts.append(ctx)
        page = ctx.new_page()
        page.set_default_timeout(20000)
        page.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
        page.on("console", lambda m: logs.append(f"console.{m.type}: {m.text}") if m.type == "error" and "status of 4" not in m.text else None)  # the refused-name test expects a 400
        page.goto(srv.url)
        page.wait_for_function("window.__scrimmage && __scrimmage.mode")
        return page

    yield make
    for c in contexts:
        close_context(c)
    for s in servers:
        s.stop()
    assert not logs, f"browser errors: {logs}"


def _new(page, key, button="#chooser-new"):
    """With nothing open: a card's button opens its group's chooser, whose New… draws that group's form."""
    page.click(f"#start-page [data-key='{key}']")
    page.click(f"#chooser-dialog {button}")


def test_nothing_open_shows_a_card_per_group_and_a_new_session_opens_the_bench_tab(make_start_page, tmp_path):
    page = make_start_page()
    assert page.evaluate("__scrimmage.mode") == "start"
    assert page.is_visible("#start-page")
    # the tab bar shows every group, each a chooser
    shown = page.evaluate("[...document.querySelectorAll('.tabs .tab')].filter(b => !b.hidden).map(b => b.id)")
    assert shown == ["tab-btn-bench", "tab-btn-part", "tab-btn-test", "tab-btn-robot", "tab-btn-measure"]
    page.wait_for_selector("#start-page .start-card[data-group]")   # drawn once the page has the app's state
    assert page.eval_on_selector_all("#start-page .start-card[data-group]", "cs => cs.map(c => c.dataset.group)") == \
        ["bench", "part", "robot", "measure"]
    _new(page, "bench")
    page.fill("#start-name", "kickoff")
    page.click("#start-create")
    page.wait_for_function("window.__scrimmage && __scrimmage.mode === 'bench'")
    assert (tmp_path / "kickoff").is_dir()
    assert page.is_visible("#tab-bench")
    assert not page.is_visible("#start-page")


def test_open_menu_browses_and_lists_recent_files(make_start_page, tmp_path):
    shutil.copy(REPO / "configs" / "kitbot.toml", tmp_path / "kitbot.toml")
    page = make_start_page()
    page.click("#recent-btn")
    page.click("#open-browse")
    page.click("#chooser-dialog [data-entry='kitbot.toml']")
    page.wait_for_function("window.__scrimmage && __scrimmage.mode === 'robot' && __scrimmage.state && __scrimmage.scene && __scrimmage.scene.meshes > 0")
    assert page.is_visible("#tab-robot")
    # the Bench chooser makes an idea session; Open lists the robot to go back to it
    page.click("#tab-btn-bench")
    page.click("#chooser-new")
    page.fill("#start-name", "ideas")
    page.click("#start-create")
    page.wait_for_function("window.__scrimmage && __scrimmage.mode === 'bench'")
    page.click("#recent-btn")
    page.click("#recent-menu [data-recent$='kitbot.toml']")
    page.wait_for_function("window.__scrimmage && __scrimmage.mode === 'robot' && __scrimmage.state && __scrimmage.scene && __scrimmage.scene.meshes > 0")


def test_new_robot_from_the_robot_chooser(make_start_page, tmp_path):
    page = make_start_page()
    _new(page, "robot")
    page.select_option("#start-template", "swerve")
    page.fill("#start-name", "mybot")
    page.click("#start-create")
    page.wait_for_function("window.__scrimmage && __scrimmage.mode === 'robot' && __scrimmage.state && __scrimmage.state.parts.length === 5")
    assert (tmp_path / "mybot.toml").is_file()


def test_new_scenario_and_errors_as_notices(make_start_page, tmp_path):
    shutil.copy(REPO / "configs" / "kitbot.toml", tmp_path / "kitbot.toml")
    (tmp_path / "taken").mkdir()
    page = make_start_page()
    # an existing folder name is refused in plain words and nothing reloads
    _new(page, "bench")
    page.fill("#start-name", "taken")
    page.click("#start-create")
    page.wait_for_selector("#notices .notice-error")
    assert page.evaluate("__scrimmage.mode") == "start"
    page.keyboard.press("Escape")       # the form's Close is its Cancel; Escape closes the dialog
    page.wait_for_selector("#chooser-dialog", state="hidden")
    _new(page, "robot", "#chooser-new-scenario")
    page.select_option("#start-robot", label="kitbot.toml")
    page.fill("#start-name", "first")
    page.click("#start-create")
    page.wait_for_function("window.__scrimmage && __scrimmage.mode === 'robot' && __scrimmage.state")
    assert (tmp_path / "first.toml").is_file()
    page.wait_for_function("window.__scrimmage && __scrimmage.tab === 'scenario'")


def test_a_new_test_is_of_a_robot_file_or_goes_through_the_part_tab(make_start_page, tmp_path):
    from scrimmage.assembler.templates import new_config
    (tmp_path / "box.toml").write_text(new_config("standin"), encoding="utf-8")
    page = make_start_page()
    _new(page, "test")
    # a CAD file goes through the Part tab, which says where Test it is
    page.click("#start-test-cad")
    assert "Test it" in page.inner_text("#start-cad-test")
    assert page.is_visible("#start-drop")
    page.click("#chooser-dialog .btn:has-text('Cancel')")      # back to the list of tests
    page.click("#chooser-new")
    page.select_option("#start-test-robot", label="box.toml")
    page.click("#start-test-go")
    page.wait_for_function("window.__scrimmageTest && __scrimmageTest.state && __scrimmageTest.workspace"
                           " && __scrimmageTest.workspace.getAllBlocks(false).length > 0")
    assert page.evaluate("__scrimmage.tab") == "test"
    assert (tmp_path / "box.test.toml").is_file()
    # the stand-in on the plain field: nothing but its drive, so the starter test waits
    assert page.evaluate("__scrimmageTest.toJSON().blocks") == [{"do": "wait", "seconds": 1}]


def test_new_says_which_folder_it_is_made_in(make_start_page, tmp_path):
    """"It is made here" left a student guessing where: the form names the folder."""
    page = make_start_page()
    _new(page, "bench")
    page.wait_for_selector("#start-name")
    assert page.text_content("#start-folder") == str(tmp_path)


def _new_item(page, key):
    """Open ▾ > a New… item: that form straight away."""
    page.click("#recent-btn")
    page.click(f"#recent-menu [data-new='{key}']")
    page.wait_for_selector("#chooser-dialog[open] #start-folder")


def test_a_new_file_starts_beside_the_open_one_and_a_typed_folder_is_made(make_start_page, tmp_path):
    """#184: the forms start in the open file's folder, not where Scrimmage started; a name may start with folders,
    which are made and named in a notice on the page that opens."""
    sim = tmp_path / "project" / "sim"
    sim.mkdir(parents=True)
    shutil.copy(REPO / "configs" / "kitbot.toml", sim / "kitbot.toml")
    page = make_start_page(str(sim / "kitbot.toml"))
    page.wait_for_function("__scrimmage.mode === 'robot' && __scrimmage.state")
    for key in ("robot", "session", "measure", "test"):
        _new_item(page, key)
        assert page.text_content("#start-folder") == str(sim), key
        page.keyboard.press("Escape")
        page.wait_for_selector("#chooser-dialog", state="hidden")
    _new_item(page, "scenario")
    assert page.text_content("#start-folder") == str(sim)
    page.select_option("#start-robot", label="kitbot.toml")
    page.fill("#start-name", "scenarios/drive")
    page.click("#start-create")
    page.wait_for_selector("#notices .notice:has-text('Made the folder')")
    assert str(Path("project") / "sim" / "scenarios") in page.inner_text("#notices")
    assert (sim / "scenarios" / "drive.toml").is_file()
    # the next one starts beside the scenario now open
    _new_item(page, "scenario")
    assert page.text_content("#start-folder") == str(sim / "scenarios")


def test_change_picks_another_folder_and_new_folder_makes_one_there(make_start_page, tmp_path):
    (tmp_path / "team").mkdir()
    (tmp_path / "team" / "taken").mkdir()
    page = make_start_page()
    _new(page, "robot")
    page.click("#start-folder-change")
    page.click("#start-folder-pick [data-entry='team']")
    page.wait_for_selector("#start-folder-pick [data-entry='taken']")
    # New folder: a name that is taken is refused beside the box; Escape puts the box away, not the form
    page.click("#start-folder-pick .browse-new")
    page.fill("#start-folder-pick .browse-new-name", "taken")
    page.keyboard.press("Enter")
    page.wait_for_selector("#start-folder-pick .browse-new-why:has-text('already exists')")
    page.keyboard.press("Escape")
    page.wait_for_selector("#start-folder-pick .browse-new-name", state="hidden")
    assert page.is_visible("#chooser-dialog")
    page.click("#start-folder-pick .browse-new")
    page.fill("#start-folder-pick .browse-new-name", "sim")
    page.click("#start-folder-pick .browse-new-make")
    page.wait_for_selector("#start-folder-pick .browse-crumb[aria-current]:has-text('sim')")   # it went into it
    assert (tmp_path / "team" / "sim").is_dir()
    page.click("#start-folder-pick [data-pick-here]")
    assert page.text_content("#start-folder") == str(tmp_path / "team" / "sim")
    assert not page.query_selector("#start-folder-pick .browse")          # the picker is put away
    page.select_option("#start-template", "swerve")
    page.fill("#start-name", "mybot")
    page.click("#start-create")
    page.wait_for_function("window.__scrimmage && __scrimmage.mode === 'robot' && __scrimmage.state")
    assert (tmp_path / "team" / "sim" / "mybot.toml").is_file()
    assert not page.query_selector("#notices .notice:has-text('Made the folder')")    # nothing was made by Create


def test_a_new_test_goes_in_the_folder_picked_and_browse_has_new_folder(make_start_page, tmp_path):
    from scrimmage.assembler.templates import new_config
    (tmp_path / "box.toml").write_text(new_config("standin"), encoding="utf-8")
    page = make_start_page()
    page.click("#recent-btn")
    page.click("#open-browse")
    page.click("#chooser-dialog .browse-new")
    page.fill("#chooser-dialog .browse-new-name", "tests")
    page.keyboard.press("Enter")
    page.wait_for_selector("#chooser-dialog .browse-crumb[aria-current]:has-text('tests')")
    page.click("#chooser-close")
    _new(page, "test")
    page.click("#start-folder-change")
    page.click("#start-folder-pick [data-pick='tests']")
    page.select_option("#start-test-robot", label="box.toml")
    assert page.text_content("#start-folder") == str(tmp_path / "tests")       # a picked folder stays
    page.click("#start-test-go")
    page.wait_for_function("window.__scrimmage && __scrimmage.mode === 'robot' && __scrimmage.tab === 'test'")
    assert (tmp_path / "tests" / "box.test.toml").is_file()


def test_with_nothing_open_a_scenario_goes_beside_its_robot(make_start_page, tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    shutil.copy(REPO / "configs" / "kitbot.toml", project / "kitbot.toml")
    shutil.copy(REPO / "configs" / "kitbot.toml", tmp_path / "here.toml")
    monkeypatch.setenv("SCRIMMAGE_RECENT", str(tmp_path / "recent.json"))
    recent.remember(project / "kitbot.toml", "robot")
    page = make_start_page()
    _new(page, "robot", "#chooser-new-scenario")
    assert page.text_content("#start-folder") == str(tmp_path)
    page.select_option("#start-robot", value=str(project / "kitbot.toml"))
    assert page.text_content("#start-folder") == str(project)


def test_every_group_shows_and_a_chooser_opens_a_file_on_the_tab_pressed(make_start_page, tmp_path):
    shutil.copy(REPO / "configs" / "kitbot.toml", tmp_path / "kitbot.toml")
    (tmp_path / "fuel.measure.toml").write_text('[measure]\nkind = "ball"\n', encoding="utf-8")
    page = make_start_page(str(tmp_path / "kitbot.toml"))
    page.wait_for_function("__scrimmage.mode === 'robot'")
    shown = page.evaluate("[...document.querySelectorAll('.tabs .tab')].filter(b => !b.hidden).map(b => b.id)")
    assert shown == ["tab-btn-bench", "tab-btn-part", "tab-btn-test", "tab-btn-robot", "tab-btn-drive", "tab-btn-measure"]
    # Measure on a robot's page lists the measurement files; picking one opens it on the Measure tab
    page.click("#tab-btn-measure")
    page.wait_for_selector("#chooser-dialog[open] [data-path$='fuel.measure.toml']")
    assert "in this folder" in page.inner_text("#chooser-dialog [data-path$='fuel.measure.toml']")
    page.click("#chooser-dialog [data-path$='fuel.measure.toml']")
    page.wait_for_function("window.__scrimmage && __scrimmage.mode === 'measure' && __scrimmage.tab === 'measure'")
    # from there, Drive lists the robots (opened lately first) and opens one on its Drive tab
    page.click("#tab-btn-robot")
    page.wait_for_selector("#chooser-dialog[open] [data-path$='kitbot.toml']")
    assert "opened lately" in page.inner_text("#chooser-dialog [data-path$='kitbot.toml']")
    page.click("#chooser-close")
    # New… draws that group's form in the dialog; its Cancel goes back to the list
    page.click("#tab-btn-bench")
    page.click("#chooser-new")
    page.wait_for_selector("#chooser-dialog #start-name")
    assert page.inner_text("#chooser-title") == "New idea session"
    page.fill("#start-name", "kickoff")
    page.click("#start-create")
    page.wait_for_function("window.__scrimmage && __scrimmage.mode === 'bench'")
    assert (tmp_path / "kickoff").is_dir()


def test_a_choosers_browse_finds_a_part_not_in_recent_files_and_opens_it(make_start_page, tmp_path):
    """The demo: a part made elsewhere (copied in, or an example) can be picked though it isn't in the recent list.
    The Part chooser's Browse… lists only parts and CAD files; a part folder opens with its Open part button, and its
    part.toml opens it too."""
    other = tmp_path / "elsewhere"
    shutil.copytree(REPO / "examples" / "blocks" / "reef", other / "reef", ignore=shutil.ignore_patterns("*-runs", "__pycache__"))
    page = make_start_page()
    page.click("#start-page [data-key='part']")
    page.click("#chooser-dialog #chooser-browse")
    page.click("#chooser-dialog [data-entry='elsewhere']")
    page.click("#chooser-dialog [data-entry='reef']")
    # the reef folder's robot and test files aren't parts: not listed here
    page.wait_for_selector("#chooser-dialog [data-entry='parts']")
    assert not page.query_selector("#chooser-dialog [data-entry$='.test.toml']")
    page.click("#chooser-dialog [data-entry='parts']")
    page.click("#chooser-dialog [data-open-part='grabber']")
    page.wait_for_function("window.__scrimmage && __scrimmage.mode === 'part'")
    assert page.evaluate("__scrimmage.tab") == "part"


def test_browse_is_a_folder_explorer_with_a_path_bar_a_typed_path_and_places(make_start_page, tmp_path):
    """Open ▾ > Browse… as a folder explorer (the demo: it needed one): the path from the top as buttons, a box to
    type or paste a path (a file's path shows its folder with it picked out), places to jump to, and the folder's
    other files shown greyed, not openable."""
    deep = tmp_path / "team" / "2026" / "robot"
    deep.mkdir(parents=True)
    shutil.copy(REPO / "configs" / "kitbot.toml", deep / "kitbot.toml")
    (deep / "notes.txt").write_text("x")
    page = make_start_page()
    page.click("#recent-btn")
    page.click("#open-browse")
    box = "#chooser-dialog .browse"
    page.wait_for_selector(f"{box} .browse-path")
    # a pasted path to a file: its folder, the file picked out (and focused), the other file greyed
    page.fill(f"{box} .browse-path", str(deep / "kitbot.toml"))
    page.press(f"{box} .browse-path", "Enter")
    page.wait_for_selector(f"{box} [data-entry='kitbot.toml'].is-selected")
    assert page.evaluate("document.activeElement.dataset.entry") == "kitbot.toml"
    other = page.locator(f"{box} [data-other='notes.txt']")
    assert other.count() == 1 and other.evaluate("e => e.tagName") != "BUTTON"
    # the path bar: a click on a folder above goes there
    # the path as a CSS string: JSON's escaped backslashes are CSS's too (C:\\Users, not an escape \\U)
    page.click(f"{box} .browse-crumbs [data-crumb={json.dumps(str(tmp_path / 'team'))}]")
    page.wait_for_selector(f"{box} [data-entry='2026']")
    assert page.input_value(f"{box} .browse-path") == str(tmp_path / "team")
    # a place: the folder Scrimmage started in
    page.click(f"{box} .browse-places [data-place='here']")
    page.wait_for_selector(f"{box} [data-entry='team']")
    # a typed folder that isn't there says so, and stays where it was
    page.fill(f"{box} .browse-path", str(tmp_path / "nope"))
    page.press(f"{box} .browse-path", "Enter")
    page.wait_for_selector(".notice.error, [role=alert]")
    assert page.locator(f"{box} [data-entry='team']").count() == 1
