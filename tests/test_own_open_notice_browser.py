"""Browser tests of the Robot tab's "changed outside this page" notice (issue 410): when this page itself makes the
Robot tab another robot, or edits it, without a reload (a Run all line to a scenario with another robot, the
Scenario tab's Robot config list, Setup's robot boxes, Settings' team folders reading a {cad} robot again), the robot
it gets is its own doing and comes quietly. A real outside change of the robot file while the page is open still says
so.

The fixtures (Chromium lookup, the server) live in tests/test_assembler_browser.py; the Run all folder is
test_robot_leave_browser.py's.
"""
import time
from pathlib import Path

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


def _cad_climber(cad):
    """The climber STEP imported as a student does (Part tab, no edits) into the team's CAD folder `cad`, which this
    computer has set: the import file names its source as {cad}/climber.step."""
    import shutil

    from scrimmage.assembler.part_files import source_text
    from scrimmage.cad.build import build_parts, write_parts
    from scrimmage.cad.settings import new_import, write_import
    from scrimmage.cad.source import load_source
    from test_assembler_browser import REPO
    step = cad / "climber.step"
    shutil.copy(REPO / "tests" / "data" / "cad" / "climber.step", step)
    imp_path = cad / "climber.import.toml"
    src = load_source(step)
    imp = new_import(src, "climber", Path(source_text(step, imp_path)), cad)
    write_parts(build_parts(imp, src), imp, imp_path)
    write_import(imp, imp_path)
    assert 'source = "{cad}/climber.step"' in imp_path.read_text(encoding="utf-8")


@pytest.fixture
def cad_page(browser, tmp_path, monkeypatch):  # noqa: F811
    """A page on the kit bot with the CAD climber from the team's CAD folder (tmp_path/cad, set on this computer;
    tmp_path/cad-new has its own import of it). Yields (page, the robot file)."""
    pytest.importorskip("cascadio")
    pytest.importorskip("trimesh")
    from scrimmage import teamfolders
    from test_assembler_browser import REPO
    for k, v in (("SCRIMMAGE_RECENT", str(tmp_path / "recent.json")), ("SCRIMMAGE_CACHE", str(tmp_path / "cache")),
                 ("SCRIMMAGE_FOLDERS", str(tmp_path / "folders.json"))):
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("SCRIMMAGE_CAD", raising=False)
    # the CAD folder moved, say to the shared drive, where the climber was imported again (another import id): the
    # robot read with it has other CAD info in its parts, so the Robot tab's robot does change
    for name in ("cad-new", "cad"):
        (tmp_path / name).mkdir()
        teamfolders.set_folder("cad", tmp_path / name)
        _cad_climber(tmp_path / name)
    cfg = tmp_path / "robot.toml"
    cfg.write_text((REPO / "configs" / "kitbot.toml").read_text(encoding="utf-8")
                   + '\n[[part]]\nname = "climber"\npath = "{cad}/climber"\nattach = "drive.chassis"\n', encoding="utf-8")
    srv = Server(cfg, cwd=tmp_path)
    ctx = browser.new_context(viewport={"width": 1400, "height": 900})
    logs = []
    try:
        page = ctx.new_page()
        page.set_default_timeout(30000)
        page.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
        page.on("console", lambda m: logs.append(f"console.{m.type}: {m.text} ({m.location.get('url') or '?'})") if m.type == "error" else None)
        page.goto(srv.url)
        page.wait_for_function("window.__scrimmage && __scrimmage.state && __scrimmage.scene && __scrimmage.scene.meshes > 0"
                               " && __scrimmage.state.parts.some(p => p.name === 'climber') && !__scrimmage.state.read_only")
        yield page, cfg
        assert not logs, f"browser errors: {logs}"
    finally:
        close_context(ctx)
        srv.stop()


def test_setting_the_cad_folder_in_settings_reads_the_robot_again_quietly(cad_page):
    """Settings' team folders: the CAD folder changed to where it is now reads the robot (its {cad} climber) again,
    which is this page's doing: no notice. An edit of the robot file elsewhere after it still says so."""
    import json
    page, cfg = cad_page
    v = page.evaluate("__scrimmage.state.version")
    climber = "__scrimmage.state.parts.find(p => p.name === 'climber').cad.import_id"
    before = page.evaluate(climber)
    page.click("#settings-btn")
    page.click("#settings-team-folders")
    page.click("#start-folders [data-team-browse='cad']")
    page.click("#start-folders [data-team='cad'] [data-entry='..']")       # from cad/ up to the folder holding both
    page.click("#start-folders [data-team='cad'] [data-team-use='cad-new']")
    page.wait_for_function(f"__scrimmage.state.version > {v}")
    assert json.loads((cfg.parent / "folders.json").read_text())["cad"] == str(cfg.parent / "cad-new")
    assert "cad-new" in page.text_content("#start-folders [data-team='cad']")
    assert page.evaluate(climber) != before and not page.evaluate("__scrimmage.state.read_only")
    _settle(page)
    assert not _said(page), page.evaluate(NOTICES)
    page.keyboard.press("Escape")
    _outside_edit(page, cfg)
