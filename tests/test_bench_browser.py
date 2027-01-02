"""Browser tests of the Bench tab's Stage (`scrimmage edit <idea session folder>`), headless Chromium through Playwright.

The fixtures (Chromium lookup, the Server helper) live in tests/test_assembler_browser.py. The session folder holds
copies of examples/bench/bounce_bar.toml and pinch_car.toml; bounce bar is the newer, so it starts on stage.
"""
import json
import math
import os
import re
import shutil
import time
from pathlib import Path

import pytest

from browser_harness import page_units, close_context
from scrimmage.bench import session
from scrimmage.cad.settings import read_text_held
from test_assembler_browser import REPO, Server, browser  # noqa: F401  (fixtures)
from test_scenario_browser import LATE_ANSWER

pytestmark = pytest.mark.browser

UNC = "UNCALIBRATED: estimates from preset numbers, not measurements; measure."


def _fake_results(folder: Path, stem: str, title: str, heads: list[str], energy: str = "ok", gif: bool = True,
                  numbers: dict | None = None, previous: dict | None = None) -> Path:
    """A results folder as `bench run` writes it: summary.txt, summary.json (with the run's numbers and the last
    run's, when given) and small real pictures."""
    from PIL import Image
    out = folder / f"{stem}-results"
    out.mkdir(exist_ok=True)
    (out / "summary.txt").write_text(f"{title}\nidea: \"x\"\n\n" + "\n".join(heads) + f"\n{UNC}\n\n"
                                     f"Energy check: {energy} (a failure means the simulation is wrong, not the design)\n")
    data = {"headlines": len(heads) + 1, "uncalibrated": True, "energy_failed": energy != "ok"}
    if numbers is not None:
        data["numbers"] = numbers
    if previous is not None:
        data["previous"] = previous
    (out / "summary.json").write_text(json.dumps(data))
    Image.new("RGB", (40, 20), (200, 30, 30)).save(out / "path_side.png")
    if gif:
        Image.new("RGB", (40, 20), (30, 30, 200)).save(out / "pass.gif")
    return out


@pytest.fixture
def make_bench_page(browser, tmp_path):
    """make_bench_page(before=None, ready=..., name="kickoff") -> page on `scrimmage edit tmp_path/<name>`;
    `before(folder)` runs before the server starts; `ready` is the JS the page must make true first (by default, an
    idea is shown)."""
    servers, contexts, logs = [], [], []

    def make(before=None, ready="__scrimmageBench.shown", name="kickoff"):
        folder = tmp_path / name
        folder.mkdir(exist_ok=True)
        now = time.time()
        for i, name in enumerate(["pinch_car.toml", "bounce_bar.toml"]):
            shutil.copy(REPO / "examples" / "bench" / name, folder / name)
            os.utime(folder / name, (now - 100 + 50 * i, now - 100 + 50 * i))
        if before:
            before(folder)
        srv = Server(folder, cwd=tmp_path)
        servers.append(srv)
        ctx = browser.new_context(viewport={"width": 1400, "height": 900})
        contexts.append(ctx)
        page = ctx.new_page()
        page.set_default_timeout(20000)
        page.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
        page.on("console", lambda m: logs.append(f"console.{m.type}: {m.text}") if m.type == "error" and "status of 4" not in m.text else None)
        page.goto(srv.url)
        page.wait_for_function(f"window.__scrimmageBench && __scrimmageBench.state && {ready}")
        return page

    yield make
    for c in contexts:
        close_context(c)
    for s in servers:
        s.stop()
    assert not logs, f"browser errors: {logs}"


def _on_stage(page, name: str, timeout=2000):
    page.wait_for_function("(n) => document.querySelector('#bench-name')?.textContent === n", arg=name, timeout=timeout)


def _first_focus(page) -> str:
    return page.evaluate("document.querySelector('#bench-focus [data-field]')?.dataset.field || ''")


def test_stage_shows_latest_run_with_uncalibrated(make_bench_page):
    def before(folder):
        out = _fake_results(folder, "bounce_bar", "bounce bar (Priya)", ["3 of 3 got out through `goal`", "the bar gives 1 cm"])
        session.log_event(folder, "run", [folder / "bounce_bar.toml"], out, "agent", True)
    page = make_bench_page(before)
    assert page.evaluate("__scrimmage.mode") == "bench"
    _on_stage(page, "bounce bar")
    assert page.text_content("#bench-author") == "Priya"
    assert "springy bar" in page.text_content("#bench-idea")
    page.wait_for_function("document.querySelectorAll('#bench-headlines li').length === 2")
    assert "3 of 3 got out" in page.text_content("#bench-headlines")
    assert page.is_visible("#bench-uncalibrated")
    assert page.text_content("#bench-uncalibrated").startswith("UNCALIBRATED")
    assert "UNCALIBRATED" not in page.text_content("#bench-headlines")   # shown once, on its own line
    assert "`" not in page.text_content("#bench-headlines")   # `goal` is shown bold, without the backticks
    assert page.text_content("#bench-headlines strong") == "goal"
    assert re.search(r"the agent ran this .*ago", page.text_content("#bench-changed"))
    page.wait_for_function("document.querySelector('#bench-picture').src.startsWith('blob:')"
                           " && document.querySelector('#bench-picture').naturalWidth === 40")
    side = page.get_attribute("#bench-picture", "src")
    page.click("#bench-gif")
    page.wait_for_function("(s) => document.querySelector('#bench-picture').src !== s"
                           " && document.querySelector('#bench-picture').src.startsWith('blob:')", arg=side)
    assert page.get_attribute("#bench-gif", "aria-pressed") == "true"
    # the strip holds the other idea; a click puts it on stage (no run yet: no headlines, a plain hint)
    page.click("#bench-strip [data-file='pinch_car.toml']")
    _on_stage(page, "pinch car")
    assert page.is_visible("#bench-strip [data-file='bounce_bar.toml']")
    assert page.get_attribute("#bench-strip [data-file='pinch_car.toml']", "aria-current") == "true"   # you are here
    assert page.get_attribute("#bench-strip [data-file='bounce_bar.toml']", "aria-current") is None
    assert page.query_selector_all("#bench-headlines li") == []
    assert page.is_visible("#bench-edit")


def _nums(out=10, jammed=0, speed=4.877, elevation=52.0, pieces=10):
    return {"pieces": pieces, "out": out, "jammed": jammed, "exit_speed": speed, "elevation_deg": elevation,
            "spin_rps": 8.6, "speed_drop_pct": 6.2}


def test_the_stage_says_what_changed_since_the_last_run(make_bench_page, units):
    """28.8 ft/s then 16.0 ft/s (8.778 and 4.877 m/s): the stage says so under the headlines, in the Units setting;
    an unchanged angle and count aren't mentioned."""
    units("imperial")

    def before(folder):
        out = _fake_results(folder, "bounce_bar", "bounce bar (Priya)", ["10 of 10 left through `shot` at 16.0 ft/s"],
                            numbers=_nums(), previous=_nums(speed=8.778))
        session.log_event(folder, "run", [folder / "bounce_bar.toml"], out, "page", True)
    page = make_bench_page(before)
    _on_stage(page, "bounce bar")
    page.wait_for_selector("#bench-since:not([hidden])")
    text = page.text_content("#bench-since")
    assert "28.8" in text and "16.0" in text and "ft/s" in text, text
    assert "°" not in text and "of 10" not in text, text      # what didn't change isn't listed
    units("metric")
    page.wait_for_function("document.querySelector('#bench-since').textContent.includes('m/s')")
    assert "8.8" in page.text_content("#bench-since") and "4.9" in page.text_content("#bench-since")


def test_the_since_line_counts_pieces_and_says_when_nothing_changed(make_bench_page, units):
    units("imperial")

    def before(folder):
        out = _fake_results(folder, "bounce_bar", "bounce bar (Priya)", ["7 of 10 left through `shot`"],
                            numbers=_nums(out=7, jammed=3, elevation=-58.0), previous=_nums(elevation=-45.0))
        session.log_event(folder, "run", [folder / "bounce_bar.toml"], out, "page", True)
        out = _fake_results(folder, "pinch_car", "pinch car (Maya)", ["3 of 3 left"], numbers=_nums(),
                            previous=_nums())
        session.log_event(folder, "run", [folder / "pinch_car.toml"], out, "page", True)
    page = make_bench_page(before)
    page.click("#bench-strip [data-file='bounce_bar.toml']")
    _on_stage(page, "bounce bar")
    page.wait_for_selector("#bench-since:not([hidden])")
    text = page.text_content("#bench-since")
    assert "10" in text and "7" in text and "jammed" in text, text
    assert "45° down" in text and "58° down" in text and "-" not in text, text   # as the headlines say an angle
    page.click("#bench-strip [data-file='pinch_car.toml']")
    _on_stage(page, "pinch car")
    page.wait_for_function("document.querySelector('#bench-since').textContent.includes('same')")


def test_a_first_run_has_no_since_line(make_bench_page):
    def before(folder):
        out = _fake_results(folder, "bounce_bar", "bounce bar (Priya)", ["3 of 3 out"], numbers=_nums())
        session.log_event(folder, "run", [folder / "bounce_bar.toml"], out, "page", True)
    page = make_bench_page(before)
    _on_stage(page, "bounce bar")
    page.wait_for_function("document.querySelectorAll('#bench-headlines li').length === 1")
    assert not page.is_visible("#bench-since")


def test_the_result_is_above_the_picture_and_on_screen_on_a_projector(make_bench_page):
    """At 1280x720 (a projector) the first headline is on screen without scrolling, above the picture; the
    UNCALIBRATED line takes one line until it is opened, then shows all of it."""
    def before(folder):
        out = _fake_results(folder, "bounce_bar", "bounce bar (Priya)", ["10 of 10 left through `shot` at 16.0 ft/s",
                                                                          "the shaft drops 6%"])
        session.log_event(folder, "run", [folder / "bounce_bar.toml"], out, "agent", True)
    page = make_bench_page(before)
    page.set_viewport_size({"width": 1280, "height": 720})
    _on_stage(page, "bounce bar")
    page.wait_for_function("document.querySelectorAll('#bench-headlines li').length === 2")
    page.wait_for_function("document.querySelector('#bench-picture').naturalWidth === 40")
    # Both measured in one call once both show: a re-render between finding an element and measuring it left
    # bounding_box() with nothing (None) about 1 run in 30.
    page.wait_for_selector("#bench-headlines li", state="visible")
    page.wait_for_selector(".bench-foot", state="visible")
    first, foot = page.evaluate("""() => [document.querySelector('#bench-headlines li'),
                                          document.querySelector('.bench-foot')].map(e => {
                                     const r = e.getBoundingClientRect(); return {y: r.y, height: r.height}; })""")
    assert first["y"] + first["height"] <= foot["y"], (first, foot)       # above the strip of ideas, no scrolling
    pic = page.locator(".bench-picture-box").bounding_box()
    assert first["y"] < pic["y"]
    unc = page.locator("#bench-uncalibrated")
    one = unc.bounding_box()["height"]
    assert one < 40, one
    assert unc.get_attribute("aria-expanded") == "false"
    unc.click()
    assert unc.get_attribute("aria-expanded") == "true"
    assert unc.bounding_box()["height"] >= one
    assert page.text_content("#bench-uncalibrated") == UNC
    page.keyboard.press("Enter")                                           # a keyboard opens and closes it too
    assert unc.get_attribute("aria-expanded") == "false"


def test_an_idea_card_shows_its_last_result(make_bench_page):
    """Each card says how its idea's last run went, so a student picks which to go back to without opening each;
    an idea not run yet says so, and a run from before numbers were kept shows no result line."""
    def before(folder):
        out = _fake_results(folder, "bounce_bar", "bounce bar (Priya)", ["3 of 3 left"], numbers=_nums(out=3, pieces=3))
        session.log_event(folder, "run", [folder / "bounce_bar.toml"], out, "agent", True)
    page = make_bench_page(before)
    _on_stage(page, "bounce bar")
    bar = "#bench-strip [data-file='bounce_bar.toml'] .bench-card-result-line"
    page.wait_for_selector(bar)
    assert page.text_content(bar) == "3 of 3 out, 16.0 ft/s"
    assert page.text_content("#bench-strip [data-file='pinch_car.toml'] .bench-thumb") == "not run"
    assert not page.query_selector("#bench-strip [data-file='pinch_car.toml'] .bench-card-result-line")


def test_an_older_run_without_numbers_has_no_result_line(make_bench_page):
    def before(folder):
        out = _fake_results(folder, "bounce_bar", "bounce bar (Priya)", ["3 of 3 left"])
        session.log_event(folder, "run", [folder / "bounce_bar.toml"], out, "agent", True)
    page = make_bench_page(before)
    page.wait_for_selector("#bench-strip [data-file='bounce_bar.toml'] img.bench-thumb")
    assert not page.query_selector("#bench-strip .bench-card-result-line")


def _compare_folder(folder, columns="idea,out,jammed,exit_speed"):
    cmp = folder / "compare-results"
    cmp.mkdir()
    rows = {"idea,out,jammed,exit_speed": ["bounce bar,3,0,9.5", "pinch car,2,1,6"],
            "idea,out,jammed,exit_speed,elevation_deg,spin_rps,speed_drop_pct,peak_load_n":
            ["bounce bar,3,0,11.19,34.67,8.16,13.87,222.4", "pinch car,4,0,6.824,-57.84,1.699,21.61,180.2"]}[columns]
    (cmp / "compare.csv").write_text(columns + "\n" + "\n".join(rows) + "\n")
    _png(cmp / "compare.png", 80)
    session.log_event(folder, "compare", [folder / "bounce_bar.toml", folder / "pinch_car.toml"], cmp, "agent", True)


def test_compare_starts_with_the_last_comparison_ticked(make_bench_page):
    """After a tweak, comparing again is one click: the dialog opens with the last comparison's ideas ticked."""
    page = make_bench_page(_compare_folder)
    _on_stage(page, "Comparing bounce bar and pinch car", timeout=5000)
    page.click("#bench-compare")
    ticked = page.eval_on_selector_all("#bench-compare-list input:checked", "xs => xs.map(x => x.value)")
    assert sorted(ticked) == ["bounce_bar.toml", "pinch_car.toml"]


def test_compare_starts_with_the_idea_on_stage_before_a_comparison(make_bench_page):
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    page.click("#bench-compare")
    assert page.eval_on_selector_all("#bench-compare-list input:checked", "xs => xs.map(x => x.value)") == ["bounce_bar.toml"]


def test_the_comparison_card_shows_its_chart(make_bench_page):
    page = make_bench_page(_compare_folder)
    _on_stage(page, "Comparing bounce bar and pinch car", timeout=5000)
    page.click("#bench-strip [data-file='bounce_bar.toml']")
    _on_stage(page, "bounce bar")
    page.wait_for_function("document.querySelector(\"#bench-strip [data-result='compares'] img.bench-thumb\")"
                           "?.naturalWidth === 80")


def test_a_full_compare_table_fits_on_a_projector(make_bench_page):
    """Every column of a compare's table is on screen at 1280x720: the headers wrap rather than push the last
    column (peak load) off the side."""
    page = make_bench_page(lambda f: _compare_folder(f, "idea,out,jammed,exit_speed,elevation_deg,spin_rps,"
                                                        "speed_drop_pct,peak_load_n"))
    page.set_viewport_size({"width": 1280, "height": 720})
    _on_stage(page, "Comparing bounce bar and pinch car", timeout=5000)
    page.wait_for_function("document.querySelectorAll('#bench-table tbody tr').length === 2")
    sw, cw = page.evaluate("(() => { const w = document.querySelector('#bench-table-wrap'); return [w.scrollWidth, w.clientWidth]; })()")
    assert sw <= cw, (sw, cw)


def test_change_it_edit_writes_file_and_moves_to_top(make_bench_page, tmp_path, units):
    units("metric")   # in meters and mm; test_a_length_shows_in_the_units_... has both systems
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    page.click("#bench-showall")
    box = "#bench-all input[data-key='bar.kicker.spring']"
    page.wait_for_selector(box)
    assert page.input_value(box) == "3000"
    page.fill(box, "4500")
    page.press(box, "Enter")
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    deadline = time.time() + 5
    while "spring = 4500" not in f.read_text() and time.time() < deadline:
        time.sleep(0.1)
    assert "spring = 4500" in f.read_text()
    assert "# N/m, up and down" in f.read_text()   # the comment stays
    page.wait_for_function("document.querySelector('#bench-focus [data-field]')?.dataset.field === 'bar.kicker.spring'")
    assert page.input_value("#bench-focus input[data-key='bar.kicker.spring']") == "4500"
    assert "edited on this page" in page.text_content("#bench-changed")
    # help and unit come from the fields
    assert "N/m" in page.text_content("#bench-focus [data-field='bar.kicker.spring']")
    # a choice field is a list
    assert page.evaluate("document.querySelector(\"#bench-all select[data-key='wheel.top.tread']\").value") == "40A"
    # Ctrl+Z in bench mode undoes the idea on stage; never while a chooser is open over it
    page.click("#bench-name")
    page.click("#tab-btn-measure")
    page.wait_for_selector("#chooser-dialog[open]")
    page.keyboard.press("Control+z")
    time.sleep(0.6)
    assert "spring = 4500" in f.read_text()
    page.keyboard.press("Escape")
    page.wait_for_selector("#chooser-dialog", state="hidden")
    page.click("#bench-name")
    page.keyboard.press("Control+z")
    deadline = time.time() + 5
    while "spring = 3000" not in f.read_text() and time.time() < deadline:
        time.sleep(0.1)
    assert "spring = 3000" in f.read_text()


def test_agent_edit_appears_live(make_bench_page, tmp_path):
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    f = tmp_path / "kickoff" / "pinch_car.toml"
    text = f.read_text()
    head, tail = text.split("[shaft.top]", 1)
    f.write_text(head + "[shaft.top]" + tail.replace("target_rps = 40", "target_rps = 55", 1))
    _on_stage(page, "pinch car", timeout=2000)
    page.wait_for_function("document.querySelector('#bench-focus [data-field]')?.dataset.field === 'shaft.top.target_rps'",
                           timeout=2000)
    # the focus list (state) can be drawn a moment before the idea's values (its own fetch) arrive
    page.wait_for_function("document.querySelector(\"#bench-focus input[data-key='shaft.top.target_rps']\")?.value === '55'",
                           timeout=2000)
    assert "outside this page" in page.text_content("#bench-changed")


def test_a_bench_state_answer_overtaken_by_a_newer_one_is_not_shown(make_bench_page, tmp_path):
    """A Language change asks for the session's state again; when the long poll brings a newer state (an idea edited
    outside, which moves the stage) before that answer arrives, the late answer is older and is dropped, so the page
    doesn't put the old stage back until the next change (#419, as #415 on the Robot tab)."""
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    page.evaluate(LATE_ANSWER, "/api/bench/state")
    page.evaluate("(tag) => import('./i18n.js').then((m) => m.setLanguage(tag))", "en-GB")
    page.wait_for_function("__late.answered > 0")     # the server answered with the session as it was
    f = tmp_path / "kickoff" / "pinch_car.toml"
    head, tail = f.read_text().split("[shaft.top]", 1)
    f.write_text(head + "[shaft.top]" + tail.replace("target_rps = 40", "target_rps = 55", 1))
    _on_stage(page, "pinch car", timeout=10000)
    v = page.evaluate("__scrimmageBench.state.version")
    page.wait_for_function("__late.delivered > 0", timeout=10000)
    page.wait_for_timeout(500)                        # the late answer read and applied, if it were taken
    assert page.evaluate("[__scrimmageBench.state.version, __scrimmageBench.state.stage]") == [v, "pinch_car.toml"]
    assert page.text_content("#bench-name") == "pinch car"


def test_agent_run_appears_live(make_bench_page, tmp_path):
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    folder = tmp_path / "kickoff"
    out = _fake_results(folder, "pinch_car", "pinch car (Maya)", ["3 of 3 left through `shot` at 6.9 m/s"])
    session.log_event(folder, "run", [folder / "pinch_car.toml"], out, "agent", True)
    _on_stage(page, "pinch car", timeout=2000)
    page.wait_for_function("document.querySelector('#bench-headlines').textContent.includes('6.9 m/s')", timeout=2000)
    assert page.text_content("#bench-uncalibrated").startswith("UNCALIBRATED")
    # the agent holding the run lock is said on the stage
    with session.run_lock(folder, {"source": "agent", "file": "bounce_bar.toml"}):
        page.wait_for_function("document.querySelector('#bench-lock') && !document.querySelector('#bench-lock').hidden"
                               " && document.querySelector('#bench-lock').textContent.includes('the agent is running bounce bar')")
    page.wait_for_function("document.querySelector('#bench-lock').hidden")
    # a run whose energy check failed is a failure in plain words, headlines and UNCALIBRATED still shown
    out = _fake_results(folder, "pinch_car", "pinch car (Maya)", ["the energy check failed: x", "3 of 3 out"], energy="pieces 0 gained energy")
    session.log_event(folder, "run", [folder / "pinch_car.toml"], out, "agent", True)
    page.wait_for_function("document.querySelector('#bench-failure') && !document.querySelector('#bench-failure').hidden"
                           " && document.querySelector('#bench-failure').textContent.includes('simulation')")
    assert "energy check failed" in page.text_content("#bench-headlines")
    assert page.is_visible("#bench-uncalibrated")
    # a run that failed says why
    session.log_event(folder, "run", [folder / "pinch_car.toml"], folder / "nowhere", "cli", False, "the inlet is inside the wheel")
    page.wait_for_function("document.querySelector('#bench-failure').textContent.includes('the inlet is inside the wheel')")
    assert page.is_visible("#bench-uncalibrated")
    # the idea on stage deleted outside: a notice, and the next idea on stage
    (folder / "pinch_car.toml").unlink()
    _on_stage(page, "bounce bar")
    page.wait_for_selector("#notices .notice:has-text('pinch_car.toml was deleted or renamed outside')")


def test_run_button_runs(make_bench_page, tmp_path):
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    page.click("#bench-strip [data-file='pinch_car.toml']")
    _on_stage(page, "pinch car")
    page.click("#bench-run")
    page.wait_for_function("document.querySelector('#bench-headlines').textContent.includes('left through')", timeout=90000)
    assert page.text_content("#bench-uncalibrated").startswith("UNCALIBRATED")
    assert "this page ran this" in page.text_content("#bench-changed")
    page.wait_for_function("document.querySelector('#bench-picture').src.startsWith('blob:')")
    assert (tmp_path / "kickoff" / "pinch_car-results" / "summary.txt").is_file()
    assert not page.is_visible("#bench-running")


def test_new_idea_from_example(make_bench_page, tmp_path):
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    page.click("#bench-new")
    page.fill("#bench-new-name", "Big wheel")
    page.fill("#bench-new-author", "Sam")
    page.fill("#bench-new-idea", "one big wheel flings it")
    page.select_option("#bench-new-from", "example:pinch_car")
    page.click("#bench-new-go")
    _on_stage(page, "Big wheel")
    assert page.text_content("#bench-author") == "Sam"
    f = tmp_path / "kickoff" / "big_wheel.toml"
    assert f.is_file() and 'author = "Sam"' in f.read_text() and "[[wheel]]" in f.read_text()
    assert page.is_visible("#bench-strip [data-file='bounce_bar.toml']")
    assert not page.is_visible("#bench-editor")   # an example stays on the stage


def test_a_blank_new_idea_opens_in_edit_shape(make_bench_page, tmp_path):
    """A Blank idea has nothing for the stage to show: it opens in the shape editor, empty, with Add ready; the first
    shape added shows in the view and clears its problem."""
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    page.click("#bench-new")
    page.fill("#bench-new-name", "From nothing")
    page.select_option("#bench-new-from", "")
    page.click("#bench-new-go")
    page.wait_for_selector("#bench-editor:not([hidden])")
    assert not page.is_visible("#bench-stage")
    page.wait_for_function("document.querySelector('#bench-editor-name').textContent === 'Editing From nothing'")
    page.wait_for_selector("#bench-editor-empty:not([hidden])")
    assert page.text_content("#bench-editor-empty").startswith("Nothing here yet")
    assert "errors" not in page.text_content("#bench-editor-empty")
    assert page.evaluate("__scrimmageBench.editor.instances") == []
    f = tmp_path / "kickoff" / "from_nothing.toml"
    assert "[[wheel]]" not in f.read_text() and "[shaft" not in f.read_text()
    # empty, not broken: no red dot or error anywhere; Run it is off, saying what to add
    assert page.query_selector("#bench-entries .dot-error") is None
    assert not page.is_enabled("#bench-edit-run")
    assert page.get_attribute("#bench-edit-run", "title").startswith("Nothing here yet")
    page.click("#bench-edit-back")
    page.wait_for_selector("#bench-stage:not([hidden])")
    _on_stage(page, "From nothing")
    assert page.query_selector("#bench-strip [data-file='from_nothing.toml'] .dot-error") is None
    assert page.text_content("#bench-nopicture").startswith("Nothing here yet: open Edit shape")
    assert not page.is_visible("#bench-noresult")          # no "Press Run" beside it
    for b in ("#bench-run", "#bench-change-run", "#bench-sweep"):   # nothing to run: off, saying what to add
        assert not page.is_enabled(b), b
        assert page.get_attribute(b, "title").startswith("Nothing here yet"), b
    assert "btn-primary" in page.get_attribute("#bench-edit", "class")   # the way on is Edit shape
    page.click("#bench-run", force=True)                    # a click on the off button sends nothing
    page.wait_for_timeout(300)
    assert page.query_selector("#notices .notice") is None
    assert page.query_selector("#bench-problems .message-error") is None
    page.click("#bench-edit")                               # clickable: nothing sits over it
    page.wait_for_selector("#bench-editor:not([hidden])")
    page.click("#bench-add button[data-add='wheel']")
    page.wait_for_function("__scrimmageBench.editor.instances.length > 0")
    page.wait_for_selector("#bench-editor-empty", state="hidden")
    # the guidance goes on: what is still missing, as a hint (not an error); Run waits for an inlet
    page.wait_for_function("(document.querySelector('#bench-editor-missing')?.textContent || '').includes('an inlet where the pieces come in')")
    assert "an outlet where they should go" in page.text_content("#bench-editor-missing")
    assert not page.is_enabled("#bench-edit-run")
    page.click("#bench-edit-back")
    page.wait_for_selector("#bench-stage:not([hidden])")
    _on_stage(page, "From nothing")
    assert page.is_enabled("#bench-edit")
    assert page.text_content("#bench-nopicture").startswith("Still to add: an inlet where the pieces come in")
    assert not page.is_enabled("#bench-run") and "an inlet" in page.get_attribute("#bench-run", "title")
    assert page.query_selector("#bench-strip [data-file='from_nothing.toml'] .dot-error") is None
    assert page.query_selector("#bench-problems .message-error") is None
    page.click("#bench-edit")
    page.wait_for_selector("#bench-editor:not([hidden])")
    page.click("#bench-add button[data-add='inlet']")
    page.wait_for_function("!(document.querySelector('#bench-editor-missing')?.textContent || '').includes('an inlet')")
    assert "an outlet where they should go" in page.text_content("#bench-editor-missing")
    page.wait_for_function("!document.querySelector('#bench-edit-run').disabled")   # something comes in: it can run
    page.click("#bench-add button[data-add='outlet']")
    page.wait_for_selector("#bench-editor-missing", state="hidden")
    page.click("#bench-edit-back")
    page.wait_for_selector("#bench-stage:not([hidden])")
    assert page.is_enabled("#bench-run") and "btn-primary" not in page.get_attribute("#bench-edit", "class")


def test_a_broken_idea_in_edit_shape_is_told_it_has_errors_not_that_it_is_empty(make_bench_page, tmp_path):
    """Only the server's empty idea is "Nothing here yet": a file whose entries don't read has errors to fix."""
    def before(folder):
        (folder / "broken.toml").write_text('[bench]\nname = "broken"\n[piece]\npreset = "2026-fuel"\n'
                                            '[[plate]]\ncenter = [0.0, 0.0, 0.0]\nsize = [0.1, 0.1, 0.01]\n',
                                            encoding="utf-8")
        os.utime(folder / "broken.toml")
    page = make_bench_page(before)
    page.click("#bench-strip [data-file='broken.toml']")
    _on_stage(page, "broken")
    page.click("#bench-edit")
    page.wait_for_selector("#bench-editor:not([hidden])")
    page.wait_for_selector("#bench-editor-empty:not([hidden])")
    page.wait_for_function("document.querySelector('#bench-editor-empty').textContent.startsWith('No 3D view while the idea has errors')")
    assert not page.is_visible("#bench-editor-missing")


def test_new_idea_starts_as_a_copy_of_the_idea_on_stage(make_bench_page, tmp_path):
    """A variant is the usual next idea: New idea offers a copy of each of the session's ideas, the one on stage
    first and picked, before the examples and Blank."""
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    page.click("#bench-new")
    assert page.input_value("#bench-new-from") == "copy:bounce_bar.toml"
    labels = page.eval_on_selector_all("#bench-new-from option", "xs => xs.map(x => x.textContent)")
    assert labels[:2] == ["a copy of bounce bar", "a copy of pinch car"] and "Blank" in labels
    assert "the pinch car example" in labels
    page.fill("#bench-new-name", "Bounce bar wide")
    page.click("#bench-new-go")
    _on_stage(page, "Bounce bar wide")
    assert not page.is_visible("#bench-editor")   # a copy stays on the stage
    f = tmp_path / "kickoff" / "bounce_bar_wide.toml"
    assert f.is_file() and 'name = "kicker"' in f.read_text()


def test_problem_marks_field(make_bench_page, tmp_path, units):
    units("metric")   # in meters and mm; test_a_length_shows_in_the_units_... has both systems
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    before = f.read_text()
    page.click("#bench-showall")
    box = "#bench-all input[data-key='wheel.top.diameter']"
    page.fill(box, "-0.05")
    page.press(box, "Enter")
    msg = "#bench-all [data-field='wheel.top.diameter'] .field-msg.error"
    page.wait_for_selector(msg)
    assert page.text_content(msg).strip()
    assert page.input_value(box) == "-0.05"   # what was typed stays, marked
    assert f.read_text() == before
    # a problem already in the file shows by its field and in the list under the panel
    f.write_text(before.replace("travel = 0.02", "travel = -0.02"))
    page.wait_for_selector("#bench-all [data-field='bar.kicker.travel'] .field-msg")
    page.wait_for_selector("#bench-problems li")
    assert "travel" in page.text_content("#bench-problems")


def test_typing_over_an_outside_edit_is_refused_not_saved(make_bench_page, tmp_path, units):
    units("metric")   # in meters and mm; test_a_length_shows_in_the_units_... has both systems
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    page.click("#bench-showall")
    box = "#bench-all input[data-key='bar.kicker.spring']"
    page.wait_for_selector(box)
    page.fill(box, "4500")                       # typed, not committed
    v = page.evaluate("__scrimmageBench.state.version")
    f.write_text(f.read_text().replace("spring = 3000.0", "spring = 5000.0"))   # the agent changes it meanwhile
    page.wait_for_function("(v) => __scrimmageBench.state.version > v && __scrimmageBench.idea.merged.bar[0].spring === 5000",
                           arg=v)
    assert page.input_value(box) == "4500"       # the half-typed text stays in its box
    page.press(box, "Enter")
    page.wait_for_selector("#notices .notice:has-text(\"wasn't saved\")")
    assert "spring = 5000.0" in f.read_text()
    page.wait_for_function("(s) => document.querySelector(s).value === '5000'", arg=box)
    # half-typed text when the stage moves to another idea: never written there, and said so
    page.fill(box, "4600")
    pinch = tmp_path / "kickoff" / "pinch_car.toml"
    pinch.write_text(pinch.read_text().replace("duration = 2.0", "duration = 2.5"))
    _on_stage(page, "pinch car")
    page.wait_for_selector("#notices .notice:has-text(\"bounce bar left the stage, so your edit to bar.kicker.spring wasn't saved\")")
    page.keyboard.press("Enter")
    time.sleep(0.5)
    assert "spring = 5000.0" in f.read_text() and "4600" not in pinch.read_text()


def test_half_typed_value_waits_for_enter_across_redraws(make_bench_page, tmp_path, units):
    units("metric")   # in meters and mm; test_a_length_shows_in_the_units_... has both systems
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    folder = tmp_path / "kickoff"
    f = folder / "bounce_bar.toml"
    before = f.read_text()
    page.click("#bench-showall")
    box = "#bench-all input[data-key='bar.kicker.spring']"
    page.wait_for_selector(box)
    page.click(box)
    page.keyboard.press("Control+a")
    page.keyboard.type("45")                     # half of 4500
    # unrelated version bumps (the run lock taken and given back) redraw the panel; nothing is committed
    v = page.evaluate("__scrimmageBench.state.version")
    with session.run_lock(folder, {"source": "agent", "file": "pinch_car.toml"}):
        page.wait_for_function("(v) => __scrimmageBench.state.version > v && !document.querySelector('#bench-lock').hidden", arg=v)
    page.wait_for_function("document.querySelector('#bench-lock').hidden")
    time.sleep(0.5)
    assert f.read_text() == before
    assert page.evaluate("document.activeElement.dataset.key") == "bar.kicker.spring"
    assert page.input_value(box) == "45"
    page.keyboard.type("00")
    page.keyboard.press("Enter")
    deadline = time.time() + 5
    while "spring = 4500" not in f.read_text() and time.time() < deadline:
        time.sleep(0.1)
    assert "spring = 4500" in f.read_text()


def _diameters(f: Path) -> dict:
    import tomllib
    return {w["name"]: {k: v for k, v in w.items() if k.startswith("diameter")} for w in tomllib.loads(read_text_held(f))["wheel"]}


def test_a_length_shows_in_the_units_and_is_written_as_the_file_writes_it(make_bench_page, tmp_path, units):
    """U3: a length is shown and typed in the Units setting; it is written in the form the file has, `diameter_in` in
    inches (Review Focus 2: typed in Metric) and `diameter` in meters, and a Units change writes nothing."""
    def before(folder):
        f = folder / "bounce_bar.toml"
        text = f.read_text()
        top = text.index('name = "top"')
        f.write_text(text[:top] + text[top:].replace("diameter = 0.1016", "diameter_in = 4.0", 1))
    units("metric")
    page = make_bench_page(before)
    _on_stage(page, "bounce bar")
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    page.click("#bench-showall")
    top, bottom = ("#bench-all input[data-key='wheel.%s.diameter']" % w for w in ("top", "bottom"))
    page.wait_for_selector(top)
    assert page.input_value(top) == "101.6" and page.input_value(bottom) == "101.6"
    assert page.text_content("#bench-all [data-field='wheel.top.diameter'] .unit") == "mm"
    page.fill(top, "127")                       # 127 mm in a key the file writes in inches: 5 in
    page.press(top, "Enter")
    _wait_file(f, lambda t: _diameters(f)["top"] == {"diameter_in": 5.0})
    shows = lambda box, text: page.wait_for_function(   # noqa: E731 - the page has the file's new version
        "([s, t]) => { const b = document.querySelector(s); return b.value === t && b.dataset.version === "
        "String(__scrimmageBench.state.version); }", arg=[box, text])
    shows(top, "127")
    page.fill(bottom, "12 cm")                  # in meters, as the file writes it
    page.press(bottom, "Enter")
    _wait_file(f, lambda t: _diameters(f)["bottom"] == {"diameter": 0.12})
    shows(bottom, "120")
    page.fill(bottom, "5 in")                   # the other system's unit is refused, not converted
    page.press(bottom, "Enter")
    msg = "#bench-all [data-field='wheel.bottom.diameter'] .field-msg.error"
    page.wait_for_selector(msg)
    assert "Units is set to Metric, so type mm here, not in" in page.text_content(msg)
    page.fill(bottom, "110")
    page.press(bottom, "Enter")
    _wait_file(f, lambda t: _diameters(f)["bottom"] == {"diameter": 0.11})
    page.wait_for_function("(s) => !document.querySelector(s)", arg=msg)
    shows(bottom, "110")
    before_switch = f.read_text()
    page_units(page, "imperial")                # shown again in inches; nothing is written
    page.wait_for_function("(s) => document.querySelector(s).value === '5'", arg=top)
    assert page.input_value(bottom) == "4.331"      # 110 mm: the read-out's places, not 4.33071
    assert page.text_content("#bench-all [data-field='wheel.top.diameter'] .unit") == "in"
    page.press(top, "Enter")                    # unchanged: written back exactly
    page.wait_for_timeout(500)
    assert f.read_text() == before_switch
    page.fill(bottom, "4.5")
    page.press(bottom, "Enter")
    _wait_file(f, lambda t: _diameters(f)["bottom"] == {"diameter": 0.1143})
    assert _diameters(f)["top"] == {"diameter_in": 5.0}


def test_a_length_half_typed_when_units_change_is_converted(make_bench_page, tmp_path, units):
    """A6: "110" (mm) half typed when Units changes to Imperial comes back as 4.33071 in, and Enter writes 110 mm."""
    units("metric")
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    page.click("#bench-showall")
    bottom = "#bench-all input[data-key='wheel.bottom.diameter']"
    page.wait_for_selector(bottom)
    page.click(bottom)
    page.keyboard.press("Control+a")
    page.keyboard.type("110")                   # half typed: not committed
    page_units(page, "imperial")
    page.wait_for_function("document.querySelector(\"#bench-all [data-field='wheel.bottom.diameter'] .unit\")"
                           ".textContent === 'in'")
    assert page.input_value(bottom) == "4.33071"
    assert page.evaluate("document.activeElement.dataset.key") == "wheel.bottom.diameter"
    page.keyboard.press("Enter")
    _wait_file(f, lambda t: _diameters(f)["bottom"] == {"diameter": 0.11})


def test_a_value_typed_while_an_edit_is_on_its_way_is_saved(make_bench_page, tmp_path, units):
    """CI (a slow runner): the long poll brought an edit's new version, and redrew, before the edit's answer did. The
    box was stamped with the version the edit was typed at, so the next value typed in it was refused as stale by
    the page's own edit; a refusal made meanwhile was dropped by that answer; and a value typed in another box while
    an edit was on its way was refused as stale too."""
    units("metric")
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    page.evaluate("""() => { const f = window.fetch; window.fetch = async (u, o) => { const r = await f(u, o);
      if (String(u).includes('/api/bench/edit')) await new Promise(z => setTimeout(z, 800)); return r; }; }""")
    page.click("#bench-showall")
    top, bottom = ("#bench-all input[data-key='wheel.%s.diameter']" % w for w in ("top", "bottom"))
    page.wait_for_selector(bottom)
    v = page.evaluate("__scrimmageBench.state.version")
    page.fill(bottom, "12 cm")
    page.press(bottom, "Enter")
    page.wait_for_function("(v) => __scrimmageBench.state.version > v", arg=v)   # the poll's, before the answer
    page.fill(bottom, "5 in")                   # refused while the edit is on its way: its answer keeps the refusal
    page.press(bottom, "Enter")
    msg = "#bench-all [data-field='wheel.bottom.diameter'] .field-msg.error"
    page.wait_for_selector(msg)
    page.wait_for_timeout(1200)
    assert "Units is set to Metric" in page.text_content(msg, timeout=1000)
    assert page.input_value(bottom) == "5 in"
    page.fill(bottom, "110")
    page.press(bottom, "Enter")
    _wait_file(f, lambda t: _diameters(f)["bottom"] == {"diameter": 0.11})
    page.fill(top, "127")
    page.press(top, "Enter")
    page.fill(bottom, "115")                    # typed while the top's edit is on its way
    page.press(bottom, "Enter")
    _wait_file(f, lambda t: _diameters(f)["bottom"] == {"diameter": 0.115})
    assert _diameters(f)["top"] == {"diameter": 0.127}


def test_a_refusal_stays_until_its_own_field_commits(make_bench_page, tmp_path, units):
    """A7: edit A's server refusal stays, with its text, when a later edit B (another field) is saved; it goes when A
    commits again. A run's refusal goes when the idea changes outside the page (the edit that fixed it)."""
    units("metric")
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    page.click("#bench-showall")
    top, bottom = ("#bench-all input[data-key='wheel.%s.diameter']" % w for w in ("top", "bottom"))
    msg = "#bench-all [data-field='wheel.bottom.diameter'] .field-msg.error"
    page.wait_for_selector(bottom)
    page.fill(bottom, "-5")                     # refused by the server: the idea would have an error
    page.press(bottom, "Enter")
    page.wait_for_selector(msg)
    page.fill(top, "127")
    page.press(top, "Enter")
    _wait_file(f, lambda t: _diameters(f)["top"] == {"diameter": 0.127})
    page.wait_for_timeout(500)
    assert page.locator(msg).count() == 1      # B saved: A's refusal and its text stay
    assert page.input_value(bottom) == "-5"
    page.fill(bottom, "110")
    page.press(bottom, "Enter")
    _wait_file(f, lambda t: _diameters(f)["bottom"] == {"diameter": 0.11})
    page.wait_for_function("(s) => !document.querySelector(s)", arg=msg)

    # a run refused (the file has a mistake, made outside), then the mistake fixed outside: the refusal goes
    good = f.read_text()
    f.write_text(good.replace("diameter = 0.11", "diameter = -0.11", 1))
    page.wait_for_function("(s) => document.querySelector(s).value === '-110'", arg=bottom)
    page.click("#bench-run")
    page.wait_for_function("__scrimmageBench.bench.errors.run === true")
    f.write_text(good)
    page.wait_for_function("(s) => document.querySelector(s).value === '110'", arg=bottom)
    page.wait_for_function("!__scrimmageBench.bench.errors.list.length")


# -- the shape editor (Edit shape) ------------------------------------------------------------------------------------
def _wait_file(f: Path, pred, timeout=5.0) -> str:
    # read_text_held: on Windows a read while the server's save renames over the file is refused for a moment
    deadline = time.time() + timeout
    text = read_text_held(f)
    while not pred(text) and time.time() < deadline:
        time.sleep(0.1)
        text = read_text_held(f)
    assert pred(text), text
    return text


def _open_editor(page):
    page.click("#bench-edit")
    page.wait_for_selector("#bench-editor:not([hidden])")
    page.wait_for_function("__scrimmageBench.editor && __scrimmageBench.editor.instances.length > 0")
    assert not page.is_visible("#bench-stage")


def _selected(page) -> str:
    return page.evaluate("__scrimmageBench.editor.selected")


def _entry(raw_text: str, section: str, name: str) -> dict:
    import tomllib
    raw = tomllib.loads(raw_text)
    return next(e for e in raw[section] if e.get("name") == name)


def test_click_shape_selects_and_plus_moves_it(make_bench_page, tmp_path, units):
    units("metric")   # in meters and mm; test_a_length_shows_in_the_units_... has both systems
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    _open_editor(page)
    assert set(page.evaluate("__scrimmageBench.editor.instances")) >= {"bar.kicker", "wheel.top", "plate.feeder"}
    assert page.evaluate("__scrimmageBench.editor.boxes") == ["inlet.feed", "outlet.goal"]   # translucent boxes
    # the first view fits the shapes (not the bounds, which hold the 1 m outlet box): the kicker is big enough to hit
    page.wait_for_timeout(300)
    p = page.evaluate("__scrimmageBench.editor.screenPos('bar.kicker')")
    assert p, "the kicker is on screen"
    page.mouse.move(p["x"], p["y"])
    page.wait_for_function("__scrimmageBench.editor.hovered === 'bar.kicker'")   # hovering highlights it
    page.mouse.click(p["x"], p["y"])
    page.wait_for_function("__scrimmageBench.editor.selected === 'bar.kicker'")
    assert page.evaluate("__scrimmageBench.editor.outlined") == ["bar.kicker"]   # outlined in the accent color
    page.wait_for_selector("#bench-inspector [data-field='bar.kicker.spring']")
    assert page.text_content("#bench-inspector-title") == "kicker — bar"
    page.click("#bench-edit-zoom")   # zoom in on it: it stays under the middle of the view
    page.wait_for_timeout(300)
    assert page.evaluate("__scrimmageBench.editor.screenPos('bar.kicker')")
    # a bar given by its ends moves with its middle: + on the middle's z twice raises both ends 2 cm
    plus = "#bench-inspector [data-field='bar.kicker.center'] button[data-step='+'][data-axis='2']"
    v = page.evaluate("__scrimmageBench.state.version")
    page.click(plus)
    page.wait_for_function("(v) => __scrimmageBench.state.version > v", arg=v)
    page.click(plus)
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    text = _wait_file(f, lambda t: _entry(t, "bar", "kicker")["b"][2] == pytest.approx(-0.038))
    bar = _entry(text, "bar", "kicker")
    assert bar["a"] == pytest.approx([0.25, -0.15, -0.038]) and bar["b"] == pytest.approx([0.25, 0.15, -0.038])
    assert "# N/m, up and down" in text
    # the view follows the edit
    page.wait_for_function("Math.abs(__scrimmageBench.editor.posOf('bar.kicker')[2] + 0.038) < 1e-6")
    # the end boxes show the new numbers, three boxes each
    assert page.input_value("#bench-inspector input[data-key='bar.kicker.a#2']") == "-38"   # mm
    # one edit moved both ends: one undo puts both back
    page.click("#undo")
    text = _wait_file(f, lambda t: _entry(t, "bar", "kicker")["b"][2] == pytest.approx(-0.048))
    assert _entry(text, "bar", "kicker")["a"][2] == pytest.approx(-0.048)
    page.click("#bench-edit-frame")   # Frame fits the bounds
    page.wait_for_timeout(200)
    # Back to the stage
    page.click("#bench-edit-back")
    page.wait_for_selector("#bench-stage:not([hidden])")
    assert not page.is_visible("#bench-editor")


def test_hovering_a_shape_shows_its_entry_in_a_tip(make_bench_page):
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    _open_editor(page)
    page.wait_for_timeout(300)
    p = page.evaluate("__scrimmageBench.editor.screenPos('bar.kicker')")
    page.mouse.move(p["x"], p["y"])
    page.wait_for_function("__scrimmageBench.editor.hovered === 'bar.kicker'")
    page.wait_for_selector("#bench-editor-view .view-tip:not([hidden])")
    assert page.text_content("#bench-editor-view .view-tip") == "bar.kicker"


def test_a_second_plus_counts_when_the_idea_reads_slowly(make_bench_page, tmp_path, units):
    """An edit bumps the session twice (the edit, then the talked-about list it writes): when the second bump's state
    comes while the edit's own refresh is still reading the idea, the next + still steps from the edited value."""
    units("metric")
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    _open_editor(page)
    page.wait_for_timeout(300)
    p = page.evaluate("__scrimmageBench.editor.screenPos('bar.kicker')")
    page.mouse.click(p["x"], p["y"])
    page.wait_for_function("__scrimmageBench.editor.selected === 'bar.kicker'")
    plus = "#bench-inspector [data-field='bar.kicker.center'] button[data-step='+'][data-axis='2']"
    page.wait_for_selector(plus)
    # each idea read answers 0.6 s late (a handler runs only while this test waits in a page call, not in _wait_file)
    page.route("**/api/bench/idea*", lambda r: (time.sleep(0.6), r.continue_()))
    page.click(plus)
    page.click(plus)
    page.wait_for_function("Math.abs(__scrimmageBench.editor.posOf('bar.kicker')[2] + 0.038) < 1e-6")
    page.unroute("**/api/bench/idea*")
    bar = _entry((tmp_path / "kickoff" / "bounce_bar.toml").read_text(), "bar", "kicker")
    assert bar["a"][2] == pytest.approx(-0.038) and bar["b"][2] == pytest.approx(-0.038)


def test_plus_nudges_a_radius(make_bench_page, tmp_path, units):
    """A length in meters (a radius here) has - and + too: 10 mm a click. The title names the shape once."""
    units("metric")   # in meters and mm; test_a_length_shows_in_the_units_... has both systems
    def before(folder):
        shutil.copy(REPO / "examples" / "bench" / "hooded.toml", folder / "hooded.toml")
    page = make_bench_page(before)
    _on_stage(page, "hooded")
    _open_editor(page)
    page.evaluate("__scrimmageBench.select('curve.hood')")
    page.wait_for_selector("#bench-inspector [data-field='curve.hood.radius']")
    assert page.text_content("#bench-inspector-title") == "hood — curve"
    plus = "#bench-inspector [data-field='curve.hood.radius'] button[data-step='+']"
    assert "10 mm" in page.get_attribute(plus, "title")
    page.click(plus)
    f = tmp_path / "kickoff" / "hooded.toml"
    _wait_file(f, lambda t: _entry(t, "curve", "hood")["radius"] == pytest.approx(0.2005))
    page.wait_for_function("document.querySelector(\"#bench-inspector input[data-key='curve.hood.radius#0']\")?.value === '200.5'")
    page.click("#bench-inspector [data-field='curve.hood.radius'] button[data-step='-']")
    _wait_file(f, lambda t: _entry(t, "curve", "hood")["radius"] == pytest.approx(0.1905))
    # a wheel's diameter too
    page.evaluate("__scrimmageBench.select('wheel.wheel')")
    page.wait_for_selector("#bench-inspector [data-field='wheel.wheel.diameter'] button[data-step='+']")


def _feeder(make_bench_page, tmp_path):
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    _open_editor(page)
    page.evaluate("__scrimmageBench.select('plate.feeder')")
    page.wait_for_selector("#bench-inspector [data-field='plate.feeder.rot_deg']")
    return page, tmp_path / "kickoff" / "bounce_bar.toml"


def _step(page, key, axis, sign):
    """Click - or + on `key`'s box `axis` and wait for its answer (an edit saved or refused)."""
    v = page.evaluate("[__scrimmageBench.state.version, JSON.stringify(__scrimmageBench.bench.errors)]")
    page.click(f"#bench-inspector [data-field='{key}'] button[data-step='{sign}'][data-axis='{axis}']")
    page.wait_for_function("(v) => __scrimmageBench.state.version > v[0] || JSON.stringify(__scrimmageBench.bench.errors) !== v[1]",
                           arg=v)
    page.wait_for_timeout(100)


def _msgs(page, key) -> list[str]:
    return page.eval_on_selector_all(f"#bench-inspector [data-field='{key}'] .field-msg.error", "els => els.map(e => e.textContent)")


def test_a_refused_step_shows_on_its_own_field_and_the_next_step_counts_from_the_box(make_bench_page, tmp_path, units):
    """+5 on the feeder's tilt about y tips it into the inlet's room: refused for the inlet's sake. The refusal shows on
    the tilt being changed (not only on the inlet, out of sight), the box keeps 5, and - steps from that 5 back to 0
    (not to -5 from the file's 0): + - + reads 5, 0, 5."""
    units("metric")
    page, f = _feeder(make_bench_page, tmp_path)
    key, box = "plate.feeder.rot_deg", "#bench-inspector input[data-key='plate.feeder.rot_deg#1']"
    _step(page, key, 1, "+")
    assert page.input_value(box) == "5"
    assert any("overlaps shape 'feeder'" in m for m in _msgs(page, key)), _msgs(page, key)
    assert "rot_deg" not in _entry(f.read_text(), "plate", "feeder")
    _step(page, key, 1, "-")
    page.wait_for_function("(b) => document.querySelector(b)?.value === '0'", arg=box)
    assert _entry(f.read_text(), "plate", "feeder").get("rot_deg", [0, 0, 0]) == [0, 0, 0]
    assert _msgs(page, key) == []
    _step(page, key, 1, "+")
    assert page.input_value(box) == "5" and _msgs(page, key)


def test_a_size_of_zero_is_refused_and_plus_clears_it(make_bench_page, tmp_path, units):
    """A plate's thickness typed as 0 is refused with why and what works, its - is off (it can't go lower), and + steps
    from the 0 in the box to 10 mm: saved, the message goes at once."""
    units("metric")
    page, f = _feeder(make_bench_page, tmp_path)
    key, box = "plate.feeder.size", "#bench-inspector input[data-key='plate.feeder.size#2']"
    page.fill(box, "0")
    page.press(box, "Enter")
    page.wait_for_selector(f"#bench-inspector [data-field='{key}'] .field-msg.error")
    assert "more than 0" in _msgs(page, key)[0]
    minus = f"#bench-inspector [data-field='{key}'] button[data-step='-'][data-axis='2']"
    assert page.is_disabled(minus)
    assert not page.is_disabled(f"#bench-inspector [data-field='{key}'] button[data-step='-'][data-axis='0']")
    _step(page, key, 2, "+")
    page.wait_for_function("(b) => document.querySelector(b)?.value === '10'", arg=box)
    assert _msgs(page, key) == []
    assert _entry(f.read_text(), "plate", "feeder")["size"] == pytest.approx([0.26, 0.2, 0.01])
    assert page.is_disabled(minus)   # 10 mm less is 0: still off
    _step(page, key, 2, "+")
    _wait_file(f, lambda t: _entry(t, "plate", "feeder")["size"][2] == pytest.approx(0.02) or bool(_msgs(page, key)))


def test_a_refused_value_goes_when_the_file_changes_under_it(make_bench_page, tmp_path, units):
    """A size z of 0 is refused and stays in its box. Then the agent widens the plate (x = 0.3) outside: the refused
    value and its message go, the box shows the file's 10 mm, and + steps from the file, so the agent's x stays."""
    units("metric")
    page, f = _feeder(make_bench_page, tmp_path)
    key, box = "plate.feeder.size", "#bench-inspector input[data-key='plate.feeder.size#2']"
    page.fill(box, "0")
    page.press(box, "Enter")
    page.wait_for_selector(f"#bench-inspector [data-field='{key}'] .field-msg.error")
    f.write_text(f.read_text().replace("size = [0.26, 0.2, 0.01]", "size = [0.3, 0.2, 0.01]"))
    page.wait_for_function("document.querySelector(\"#bench-inspector input[data-key='plate.feeder.size#0']\")?.value === '300'")
    page.wait_for_function("(b) => document.querySelector(b)?.value === '10'", arg=box)
    assert _msgs(page, key) == []
    assert page.is_disabled(f"#bench-inspector [data-field='{key}'] button[data-step='-'][data-axis='2']")   # 10 mm
    _step(page, key, 0, "+")
    _wait_file(f, lambda t: _entry(t, "plate", "feeder")["size"] == pytest.approx([0.31, 0.2, 0.01]))


def test_plus_from_a_refused_value_below_the_limit_steps_into_it(make_bench_page, tmp_path, units):
    """-10 mm typed in a size is refused; + goes to the first allowed step (10 mm, past 0), saved, the message gone.
    A "0 or more" key (an inlet's spread_position) typed at -20 mm: + saves 0."""
    units("metric")
    page, f = _feeder(make_bench_page, tmp_path)
    key, box = "plate.feeder.size", "#bench-inspector input[data-key='plate.feeder.size#2']"
    page.fill(box, "-10")
    page.press(box, "Enter")
    page.wait_for_selector(f"#bench-inspector [data-field='{key}'] .field-msg.error")
    assert page.is_disabled(f"#bench-inspector [data-field='{key}'] button[data-step='-'][data-axis='2']")
    _step(page, key, 2, "+")
    page.wait_for_function("(b) => document.querySelector(b)?.value === '10'", arg=box)
    assert _msgs(page, key) == []
    assert _entry(f.read_text(), "plate", "feeder")["size"] == pytest.approx([0.26, 0.2, 0.01])
    page.evaluate("__scrimmageBench.select('inlet.feed')")
    key, box = "inlet.feed.spread_position", "#bench-inspector input[data-key='inlet.feed.spread_position#0']"
    page.wait_for_selector(box)
    page.fill(box, "-20")
    page.press(box, "Enter")
    page.wait_for_selector(f"#bench-inspector [data-field='{key}'] .field-msg.error")
    _step(page, key, 0, "+")
    _wait_file(f, lambda t: _entry(t, "inlet", "feed").get("spread_position") == 0)
    page.wait_for_function("(k) => !document.querySelector(`#bench-inspector [data-field='${k}'] .field-msg.error`)", arg=key)


def test_an_inlet_shows_its_spawn_box_inside_its_room(make_bench_page, tmp_path):
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    _open_editor(page)
    spawns = page.evaluate("__scrimmageBench.editor.spawns")
    assert [s["instance"] for s in spawns] == ["inlet.feed"]
    assert all(0.001 <= x < 0.01 for x in spawns[0]["size"])   # 1 mm, drawn at least a few mm so it shows


def test_shape_editor_orbits_about_the_pointer(make_bench_page):
    """A drag that starts over a shape turns the view about the point under the pointer, as the Part tab does."""
    page = make_bench_page()
    page.click("#bench-strip [data-file='pinch_car.toml']")
    _on_stage(page, "pinch car")
    _open_editor(page)
    page.wait_for_timeout(300)
    p = page.evaluate("__scrimmageBench.editor.screenPos('wheel.top')")
    assert p, "the top wheel is on screen"
    page.mouse.move(p["x"], p["y"])
    page.mouse.down()
    page.mouse.move(p["x"] + 40, p["y"] + 10, steps=4)
    page.mouse.up()
    x, y, z = page.evaluate("__scrimmageBench.editor.pivot()")
    # the top wheel: center (0, 0, 0.045), axis along y, 0.06 m across and 0.08 m wide
    assert (x ** 2 + (z - 0.045) ** 2) ** 0.5 <= 0.03 + 0.02 and abs(y) <= 0.04 + 0.02, (x, y, z)
    assert page.evaluate("__scrimmageBench.editor.selected") is None   # a drag isn't a click


def test_a_turn_ring_is_the_axis_its_rot_deg_component_turns_the_shape_about(make_bench_page):
    """bench_axes.js ringAxis: changing only one rot_deg component turns the shape about that component's ring axis,
    by the loader's own rotation (quat_from_rpy: x, then y, then z about the fixed axes), with two or three components
    set."""
    import numpy as np
    from scrimmage.parts.model import quat_from_rpy
    page = make_bench_page()
    cases = [[25.0, -35.0, 0.0], [0.0, 30.0, 50.0], [20.0, -30.0, 40.0]]
    got = page.evaluate("""async (cases) => {
        const m = await import(new URL("bench_axes.js", document.baseURI).href);
        return cases.map((rot) => ["x", "y", "z"].map((a) => m.ringAxis(a, rot).toArray()));
    }""", cases)

    def mul(p, q):
        pw, px, py, pz = p
        qw, qx, qy, qz = q
        return [pw * qw - px * qx - py * qy - pz * qz, pw * qx + px * qw + py * qz - pz * qy,
                pw * qy - px * qz + py * qw + pz * qx, pw * qz + px * qy - py * qx + pz * qw]

    for rot, rings in zip(cases, got):
        q1 = quat_from_rpy(rot)
        inv = [q1[0], -q1[1], -q1[2], -q1[3]]
        for j in range(3):
            bumped = list(rot)
            bumped[j] += 0.01
            d = mul(quat_from_rpy(bumped), inv)   # the turn the change makes, in the bench frame
            axis = np.array(d[1:]) * np.sign(d[0])
            axis /= np.linalg.norm(axis)
            assert np.allclose(rings[j], axis, atol=1e-6), (rot, "xyz"[j], rings[j], axis)


def test_an_own_axis_field_marks_the_shapes_own_axis(make_bench_page, tmp_path):
    """plate.surface_speed runs along the plate's own x (fields.toml axis = "x"): on a plate turned 90 degrees about z
    its arrow points along the bench's y. A center component's arrow stays on the bench's axis."""
    def before(folder):
        f = folder / "bounce_bar.toml"
        f.write_text(f.read_text().replace("size = [0.26, 0.2, 0.01]", "size = [0.26, 0.2, 0.01]\nrot_deg = [0.0, 0.0, 90.0]", 1))
    page = make_bench_page(before)
    _on_stage(page, "bounce bar")
    _open_editor(page)
    page.evaluate("__scrimmageBench.select('plate.feeder')")
    page.wait_for_selector("#bench-inspector [data-key='plate.feeder.surface_speed']")
    page.focus("#bench-inspector [data-key='plate.feeder.surface_speed']")
    assert page.evaluate("__scrimmageBench.editor.marker") == {"instance": "plate.feeder", "kind": "move", "axis": "x"}
    assert page.evaluate("__scrimmageBench.editor.markerDir") == pytest.approx([0, 1, 0], abs=1e-6)
    page.focus("#bench-inspector input[data-key='plate.feeder.center#0']")
    assert page.evaluate("__scrimmageBench.editor.markerDir") == pytest.approx([1, 0, 0], abs=1e-6)


def test_shape_editor_shows_an_axis_triad(make_bench_page):
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    _open_editor(page)
    page.wait_for_function("__scrimmageBench.editor.triad === true")
    assert page.evaluate("__scrimmageBench.editor.triadLabels") == ["x", "y", "z"]


def test_focusing_an_axis_box_marks_that_axis_on_the_shape(make_bench_page, tmp_path):
    page, _ = _feeder(make_bench_page, tmp_path)
    marker = "__scrimmageBench.editor.marker"
    page.focus("#bench-inspector input[data-key='plate.feeder.size#2']")
    assert page.evaluate(marker) == {"instance": "plate.feeder", "kind": "size", "axis": "z"}
    assert page.evaluate("__scrimmageBench.editor.hovered") == "plate.feeder"   # the shape is highlighted too
    page.hover("#bench-inspector input[data-key='plate.feeder.rot_deg#1']")
    assert page.evaluate(marker) == {"instance": "plate.feeder", "kind": "turn", "axis": "y"}
    page.hover("#bench-inspector input[data-key='plate.feeder.center#0']")
    assert page.evaluate(marker) == {"instance": "plate.feeder", "kind": "move", "axis": "x"}
    page.evaluate("document.activeElement.blur()")
    page.mouse.move(2, 2)
    assert page.evaluate(marker) is None
    assert page.evaluate("__scrimmageBench.editor.hovered") is None
    page.evaluate("__scrimmageBench.select('wheel.top')")
    page.wait_for_selector("#bench-inspector input[data-key='wheel.top.diameter#0']")
    page.focus("#bench-inspector input[data-key='wheel.top.diameter#0']")
    assert page.evaluate(marker) == {"instance": "wheel.top", "kind": "measure", "axis": None}
    # a field tied to no axis marks nothing
    page.focus("#bench-inspector select[data-key='wheel.top.tread']")
    assert page.evaluate(marker) is None


def test_a_box_focused_before_the_shapes_are_drawn_gets_its_marker(make_bench_page):
    """A field focused while the view is still loading is marked once its shape is drawn."""
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    held = []
    page.route("**/api/bench/view*", lambda route: held.append(route))
    page.click("#bench-edit")
    page.wait_for_selector("#bench-editor:not([hidden])")
    page.evaluate("__scrimmageBench.select('plate.feeder')")
    box = "#bench-inspector input[data-key='plate.feeder.center#0']"
    page.wait_for_selector(box)
    page.focus(box)
    assert page.evaluate("__scrimmageBench.editor.instances.length") == 0 and held
    for r in held:
        r.continue_()
    page.unroute("**/api/bench/view*")
    page.wait_for_function("__scrimmageBench.editor.instances.length > 0")
    page.wait_for_function("__scrimmageBench.editor.marker !== null")
    assert page.evaluate("__scrimmageBench.editor.marker") == {"instance": "plate.feeder", "kind": "move", "axis": "x"}


def test_a_pick_before_the_first_frame_sees_the_shapes_where_they_are(make_bench_page):
    """A shape is picked (hovered, clicked) where it is, even before a frame has been drawn since the view was built
    (three.js updates a shape's place on screen as it draws, and a busy machine draws late)."""
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    page.evaluate("() => { window.__held = []; window.requestAnimationFrame = (f) => __held.push(f); }")
    _open_editor(page)
    page.wait_for_function("__scrimmageBench.editor.posOf('wheel.top') !== null")
    before = page.evaluate("__scrimmageBench.editor.screenPos('wheel.top')")
    page.evaluate("() => { for (const f of __held.splice(0)) f(performance.now()); }")   # the frames drawn at last
    assert page.evaluate("__scrimmageBench.editor.screenPos('wheel.top')") == before


def test_a_marker_going_leaves_the_pointers_own_hover(make_bench_page, tmp_path):
    """A marker highlights its shape; when it goes, it takes away only that highlight, not a hover the pointer made
    in the view since."""
    page, _ = _feeder(make_bench_page, tmp_path)
    page.focus("#bench-inspector input[data-key='plate.feeder.center#0']")
    page.wait_for_function("__scrimmageBench.editor.hovered === 'plate.feeder'")
    p = page.evaluate("__scrimmageBench.editor.screenPos('wheel.top')")
    page.mouse.move(p["x"], p["y"])
    page.wait_for_function("__scrimmageBench.editor.hovered === 'wheel.top'")
    page.evaluate("document.activeElement.blur()")
    page.wait_for_function("__scrimmageBench.editor.marker === null")
    assert page.evaluate("__scrimmageBench.editor.hovered") == "wheel.top"
    # while a marker's own highlight goes with it
    page.mouse.move(2, 2)
    page.focus("#bench-inspector input[data-key='plate.feeder.center#0']")
    page.wait_for_function("__scrimmageBench.editor.hovered === 'plate.feeder'")
    page.evaluate("document.activeElement.blur()")
    page.wait_for_function("__scrimmageBench.editor.hovered === null")


@pytest.mark.parametrize("key, ends", [
    ("radius_start", [[-1.0, 0.0, 1.0], [-0.8, 0.0, 1.0]]),            # out along zero_dir (+x) at 0 degrees
    ("radius_end", [[-1.0, 0.0, 1.0], [-1.0, 0.0, 1.3]]),              # at 90 degrees: up (+z)
    ("thickness", [[-1.0 + 0.25 * 0.7071068, 0, 1.0 + 0.25 * 0.7071068],
                   [-1.0 + (0.25 + 0.003175) * 0.7071068, 0, 1.0 + (0.25 + 0.003175) * 0.7071068]]),   # halfway round
])
def test_a_curves_radius_and_thickness_markers_are_on_its_arc(make_bench_page, key, ends):
    """A hood's radius marker runs from its center to the arc at that radius's angle (build.py cut_curve's angles),
    and its thickness outside the radius halfway round."""
    def before(folder):
        f = folder / "bounce_bar.toml"
        f.write_text(f.read_text() + CURVE)
    page = make_bench_page(before)
    _on_stage(page, "bounce bar")
    _open_editor(page)
    page.evaluate("__scrimmageBench.select('curve.hood')")
    box = f"#bench-inspector input[data-key='curve.hood.{key}#0']"
    page.wait_for_selector(box)
    page.focus(box)
    page.wait_for_function("__scrimmageBench.editor.marker !== null")
    assert page.evaluate("__scrimmageBench.editor.marker")["kind"] == "measure"
    got = page.evaluate("__scrimmageBench.editor.markerEnds")
    assert got is not None and len(got) == 2
    for a, b in zip(got, ends):
        assert a == pytest.approx(b, abs=1e-6), (key, got)


# The add / delete tests make many round trips one after another (each a write, a long poll and a redraw); under a
# full parallel run each can take seconds, so they wait longer than the page's default and are split three ways.
SLOW_MS, SLOW_S = 60000, 30.0


def test_axis_colors_are_the_themes_and_follow_a_switch(make_bench_page):
    """The triad, an axis marker and the handles are app.css's --field-axis-x, -y, -z as the theme shows them, and
    change with the theme."""
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    _open_editor(page)
    _handles_on(page)
    page.evaluate("__scrimmageBench.select('plate.feeder')")
    page.wait_for_function("__scrimmageBench.editor.handles.length > 0 && __scrimmageBench.editor.triad")
    box = "#bench-inspector input[data-key='plate.feeder.center#0']"
    page.wait_for_selector(box)
    page.focus(box)
    page.wait_for_function("__scrimmageBench.editor.marker !== null")
    tokens = "() => import('./theme.js').then((m) => ['x', 'y', 'z'].map((a) => m.color(`--field-axis-${a}`)))"

    def check():
        want = page.evaluate(tokens)
        page.wait_for_function("(w) => JSON.stringify(__scrimmageBench.editor.triadColors) === JSON.stringify(w)", arg=want)
        assert page.evaluate("__scrimmageBench.editor.markerColor") == want[0]
        assert set(page.evaluate("__scrimmageBench.editor.handleColors")) == set(want)
        return want
    light = check()
    assert page.evaluate("(v) => import('./theme.js').then((m) => m.setTheme(v))", "dark") is None
    page.wait_for_function("(x) => __scrimmageBench.editor.markerColor !== x", arg=light[0])
    assert check() != light


def test_the_axis_and_handle_scripts_have_no_color_numbers():
    """bench_axes.js and the handles (bench_handles.js, handles_core.js, zone_handles.js) draw only theme tokens
    (theme.color), never a hex color of their own."""
    static = REPO / "scrimmage" / "assembler" / "static"
    for name in ("bench_axes.js", "bench_handles.js", "handles_core.js", "zone_handles.js"):
        code = "\n".join(line.split("//")[0] for line in (static / name).read_text(encoding="utf-8").splitlines())
        assert not re.findall(r"0x[0-9a-fA-F]{6}|[\"'`]#[0-9a-fA-F]{3,8}\b", code), name


def _editing_bounce_bar(make_bench_page, tmp_path):
    page = make_bench_page()
    page.set_default_timeout(SLOW_MS)
    _on_stage(page, "bounce bar", timeout=SLOW_MS)
    _open_editor(page)
    return page, tmp_path / "kickoff" / "bounce_bar.toml"


def test_add_wheel_then_delete(make_bench_page, tmp_path):
    page, f = _editing_bounce_bar(make_bench_page, tmp_path)
    page.click("#bench-add [data-add='wheel']")
    page.wait_for_function("__scrimmageBench.editor.selected === 'wheel.wheel1'")
    assert 'name = "wheel1"' in _wait_file(f, lambda t: 'name = "wheel1"' in t, SLOW_S)
    page.wait_for_function("__scrimmageBench.editor.instances.includes('wheel.wheel1')")
    page.wait_for_selector("#bench-inspector [data-field='wheel.wheel1.diameter']")
    page.click("#bench-delete")
    _wait_file(f, lambda t: 'name = "wheel1"' not in t, SLOW_S)
    page.wait_for_function("!__scrimmageBench.editor.instances.includes('wheel.wheel1')")
    assert _selected(page) is None


def test_shaft_with_a_wheel_cant_be_deleted(make_bench_page, tmp_path):
    # a shaft a wheel is on can't be deleted: the server's message, nothing written
    page, f = _editing_bounce_bar(make_bench_page, tmp_path)
    before = f.read_text()
    page.click("#bench-entries [data-entry='shaft.top']")
    page.wait_for_function("__scrimmageBench.editor.selected === 'shaft.top'")
    page.click("#bench-delete")
    page.wait_for_selector("#bench-inspector .field-msg.error:has-text(\"is used by wheel 'top'\")")
    assert f.read_text() == before


def test_other_add_buttons_select_what_they_add(make_bench_page, tmp_path):
    page, f = _editing_bounce_bar(make_bench_page, tmp_path)
    for section in ("plate", "bar", "curve", "inlet", "outlet", "shaft"):
        page.click(f"#bench-add [data-add='{section}']")
        page.wait_for_function("(s) => __scrimmageBench.editor.selected === s", arg=f"{section}.{section}1")
        page.wait_for_selector(f"#bench-entries [data-entry='{section}.{section}1'][aria-pressed='true']")
    text = _wait_file(f, lambda t: '[shaft.shaft1]' in t and 'name = "curve1"' in t, SLOW_S)
    assert '[shaft.shaft1]' in text and 'name = "curve1"' in text


def test_add_cad_part_asks_for_a_file(make_bench_page, tmp_path):
    def before(folder):
        from test_bench_cad import cube, write_stl
        write_stl(folder / "block.stl", *cube(0.0, 20.0))   # a 20 mm cube
    page = make_bench_page(before)
    _on_stage(page, "bounce bar")
    _open_editor(page)
    page.click("#bench-add [data-add='cad']")
    page.wait_for_selector("#bench-cad-dialog[open]")
    page.wait_for_selector("#bench-cad-browse [data-entry]")
    page.fill("#bench-cad-mesh", "block.stl")
    page.select_option("#bench-cad-units", "mm")
    page.click("#bench-cad-go")
    page.wait_for_function("__scrimmageBench.editor.selected === 'cad.cad1'")
    text = _wait_file(tmp_path / "kickoff" / "bounce_bar.toml", lambda t: "[[cad]]" in t)
    assert 'mesh = "block.stl"' in text and 'units = "mm"' in text


def test_included_entry_read_only_then_override(make_bench_page, tmp_path):
    def before(folder):
        text = (folder / "bounce_bar.toml").read_text()
        head, tail = text.split("# 4 in.")
        (folder / "shafts.toml").write_text("[piece]" + head.split("[piece]")[1])
        own = 'include = ["shafts.toml"]\n\n[bench]\nname = "split"\nauthor = "Kai"\nidea = "shared shafts"\n\n# 4 in.'
        (folder / "split.toml").write_text(own + tail)
    page = make_bench_page(before)
    _on_stage(page, "split")
    _open_editor(page)
    page.click("#bench-entries [data-entry='shaft.top']")
    page.wait_for_function("__scrimmageBench.editor.selected === 'shaft.top'")
    assert "from shafts.toml" in page.text_content("#bench-inspector .bench-from")
    assert page.is_disabled("#bench-inspector input[data-key='shaft.top.target_rps']")
    assert not page.query_selector("#bench-delete:not([disabled])")
    page.click("#bench-override")
    f = tmp_path / "kickoff" / "split.toml"
    _wait_file(f, lambda t: "[shaft.top]" in t)
    box = "#bench-inspector input[data-key='shaft.top.target_rps']"
    page.wait_for_selector(box + ":not([disabled])")
    assert not page.query_selector("#bench-inspector .bench-from")
    page.fill(box, "50")
    page.press(box, "Enter")
    _wait_file(f, lambda t: "target_rps = 50" in t)
    assert "target_rps = 30" in (tmp_path / "kickoff" / "shafts.toml").read_text()


def test_undo_redo_in_editor(make_bench_page, tmp_path, units):
    units("metric")   # in meters and mm; test_a_length_shows_in_the_units_... has both systems
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    _open_editor(page)
    page.evaluate("__scrimmageBench.select('plate.feeder')")
    plus = "#bench-inspector [data-field='plate.feeder.center'] button[data-step='+'][data-axis='0']"
    page.click(plus)
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    x = lambda t: _entry(t, "plate", "feeder")["center"][0]   # noqa: E731
    _wait_file(f, lambda t: x(t) == pytest.approx(-0.21))
    assert "center = [-0.21, 0.0, -0.08]" in f.read_text()   # rounded, not -0.21000000000000002
    page.wait_for_selector("#undo:not([disabled])")
    page.click("#undo")
    _wait_file(f, lambda t: x(t) == pytest.approx(-0.22))
    page.wait_for_function("(s) => document.querySelector(s).value === '-220'",   # mm
                           arg="#bench-inspector input[data-key='plate.feeder.center#0']")
    page.click("#redo")
    _wait_file(f, lambda t: x(t) == pytest.approx(-0.21))
    page.wait_for_selector("#undo:not([disabled])")
    page.click("#bench-inspector-title")
    page.keyboard.press("Control+z")
    _wait_file(f, lambda t: x(t) == pytest.approx(-0.22))
    assert _selected(page) == "plate.feeder"
    # an agent edit to another idea doesn't take the editor off the idea being edited
    pinch = tmp_path / "kickoff" / "pinch_car.toml"
    pinch.write_text(pinch.read_text().replace("duration = 2.0", "duration = 2.5"))
    page.wait_for_function("__scrimmageBench.state.stage === 'pinch_car.toml'")
    page.wait_for_timeout(300)
    assert page.evaluate("__scrimmageBench.shown") == "bounce_bar.toml" and _selected(page) == "plate.feeder"


def test_help_text_shown_for_field(make_bench_page, tmp_path, units):
    units("metric")   # in meters and mm; test_a_length_shows_in_the_units_... has both systems
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    _open_editor(page)
    page.evaluate("__scrimmageBench.select('bar.kicker')")
    row = "#bench-inspector [data-field='bar.kicker.spring']"
    page.wait_for_selector(row)
    text = page.text_content(row)
    assert "makes it springy along spring_axis" in text and "N/m" in text
    assert page.evaluate("document.querySelector(\"#bench-inspector select[data-key='bar.kicker.material']\").value") == "aluminum"
    # a problem in the file marks its field in the inspector; a half-typed new name survives that redraw
    page.fill("#bench-rename-name", "flipper")
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    f.write_text(f.read_text().replace("travel = 0.02", "travel = -0.02"))
    page.wait_for_selector("#bench-inspector [data-field='bar.kicker.travel'] .field-msg")
    assert page.input_value("#bench-rename-name") == "flipper"
    # rename through the inspector
    page.click("#bench-rename")
    page.wait_for_function("__scrimmageBench.editor.selected === 'bar.flipper'")
    _wait_file(f, lambda t: 'name = "flipper"' in t)
    page.wait_for_selector("#bench-entries [data-entry='bar.flipper'][aria-pressed='true']")
    assert page.text_content("#bench-inspector-title") == "flipper — bar"


# -- shafts as folders, rods, hide and show, two-way hover (spec 3 and 6) --------------------------------------------
def test_wheels_are_listed_under_their_shaft(make_bench_page):
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    _open_editor(page)
    folder = "#bench-entries li[data-item='shaft.top']"
    page.wait_for_selector(f"{folder} > ul [data-entry='wheel.top']")
    assert page.query_selector("#bench-entries > li > .bench-entry-row [data-entry='wheel.top']") is None   # not top level
    assert page.query_selector("#bench-entries > li > .bench-entry-row [data-entry='plate.feeder']")       # others are
    assert page.get_attribute(f"{folder} .bench-fold", "aria-expanded") == "true"
    page.click(f"{folder} .bench-fold")   # the folder collapses
    page.wait_for_selector(f"{folder} > ul", state="hidden")
    assert page.get_attribute(f"{folder} .bench-fold", "aria-expanded") == "false"
    page.click(f"{folder} .bench-fold")
    page.wait_for_selector(f"{folder} > ul [data-entry='wheel.top']")
    page.click(f"{folder} [data-entry='wheel.top']")   # selecting a nested wheel works as before
    page.wait_for_function("__scrimmageBench.editor.selected === 'wheel.top'")


def test_a_wheel_naming_a_missing_shaft_is_at_top_level(make_bench_page):
    def before(folder):
        f = folder / "bounce_bar.toml"
        f.write_text(f.read_text().replace('shaft = "top"', 'shaft = "nowhere"', 1))
    page = make_bench_page(before)
    _on_stage(page, "bounce bar")
    page.click("#bench-edit")
    page.wait_for_selector("#bench-editor:not([hidden])")
    row = "#bench-entries > li > .bench-entry-row [data-entry='wheel.top']"
    page.wait_for_selector(row)
    assert page.query_selector(f"{row} .dot-error")   # with its usual error
    # the shaft still lists, empty
    assert page.query_selector("#bench-entries li[data-item='shaft.top'] > .bench-entry-row [data-entry='shaft.top']")
    # its inspector keeps the error, and the link to its shaft is off
    page.click(row)
    page.wait_for_selector("#bench-inspector [data-field='wheel.top.shaft'] .bench-goto-shaft")
    assert page.is_disabled("#bench-inspector [data-field='wheel.top.shaft'] .bench-goto-shaft")
    assert page.query_selector("#bench-inspector .field-msg.error")


def test_a_shaft_rod_is_drawn_and_selects_the_shaft(make_bench_page):
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    _open_editor(page)
    page.wait_for_function("__scrimmageBench.editor.rods.length === 2")
    assert sorted(page.evaluate("__scrimmageBench.editor.rods")) == ["shaft.bottom", "shaft.top"]
    page.wait_for_timeout(300)
    p = page.evaluate("__scrimmageBench.editor.screenPos('shaft.top')")
    assert p, "the rod shows past the wheel"
    page.mouse.move(p["x"], p["y"])
    page.wait_for_function("__scrimmageBench.editor.hovered === 'shaft.top'")
    page.mouse.click(p["x"], p["y"])
    page.wait_for_function("__scrimmageBench.editor.selected === 'shaft.top'")
    page.wait_for_selector("#bench-inspector [data-field='shaft.top.motor']")


BACKDROP = '\n[[plate]]\nname = "back"\ncenter = [0.0, 1.5, 0.0]\nsize = [4.0, 0.01, 4.0]\n'   # behind it all


def test_hide_and_show_parts(make_bench_page, tmp_path):
    def before(folder):
        f = folder / "bounce_bar.toml"
        f.write_text(f.read_text() + BACKDROP)
    page = make_bench_page(before)
    _on_stage(page, "bounce bar")
    _open_editor(page)
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    before = f.read_text()
    page.wait_for_timeout(300)
    p = page.evaluate("__scrimmageBench.editor.screenPos('plate.feeder')")
    assert p
    row = "#bench-entries li[data-item='plate.feeder']"
    page.hover(f"{row} [data-entry='plate.feeder']")
    page.click(f"{row} .part-eye")
    page.wait_for_function("__scrimmageBench.editor.hidden.includes('plate.feeder')")
    assert "plate.feeder" not in page.evaluate("__scrimmageBench.editor.visible")   # not drawn
    assert page.evaluate("__scrimmageBench.editor.screenPos('plate.feeder')") is None
    page.mouse.click(p["x"], p["y"])   # a click there reaches what's behind: the backdrop
    page.wait_for_function("__scrimmageBench.editor.selected === 'plate.back'")
    assert "hidden-entry" in page.get_attribute(row, "class")   # dimmed, with a crossed eye
    assert page.get_attribute(f"{row} .part-eye", "aria-pressed") == "true"
    assert "off" in page.get_attribute(f"{row} .part-eye", "class")
    # the shaft's eye hides its rod and its wheels
    shaft = "#bench-entries li[data-item='shaft.top']"
    page.hover(f"{shaft} > .bench-entry-row [data-entry='shaft.top']")
    page.click(f"{shaft} > .bench-entry-row .part-eye")
    page.wait_for_function("__scrimmageBench.editor.hidden.includes('shaft.top')")
    vis = page.evaluate("__scrimmageBench.editor.visible")
    assert "wheel.top" not in vis and "shaft.top" not in vis and "wheel.bottom" in vis and "shaft.bottom" in vis
    assert "hidden-entry" in page.get_attribute(f"{shaft} li[data-item='wheel.top']", "class")
    # a reload keeps the hidden set
    page.reload()
    page.wait_for_function("window.__scrimmageBench && __scrimmageBench.state && __scrimmageBench.shown")
    _on_stage(page, "bounce bar")
    _open_editor(page)
    page.wait_for_function("__scrimmageBench.editor.rods.length === 2")
    vis = page.evaluate("__scrimmageBench.editor.visible")
    assert "plate.feeder" not in vis and "wheel.top" not in vis and "shaft.top" not in vis
    assert "hidden-entry" in page.get_attribute(row, "class")
    # Show all puts everything back
    page.click("#bench-edit-show-all")
    page.wait_for_function("__scrimmageBench.editor.hidden.length === 0")
    vis = page.evaluate("__scrimmageBench.editor.visible")
    assert {"plate.feeder", "wheel.top", "shaft.top"} <= set(vis)
    assert page.is_disabled("#bench-edit-show-all")
    # Hide hides the selected entry
    page.evaluate("__scrimmageBench.select('bar.kicker')")
    page.click("#bench-edit-hide")
    page.wait_for_function("__scrimmageBench.editor.hidden.includes('bar.kicker')")
    page.wait_for_selector("#bench-inspector [data-field='bar.kicker.spring']")   # its inspector still shows
    assert f.read_text() == before   # hiding is the view's only


def test_a_hover_on_a_shape_in_a_folded_shaft_lights_the_folder_row(make_bench_page):
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    _open_editor(page)
    page.click("#bench-entries li[data-item='shaft.top'] .bench-fold")
    page.wait_for_selector("#bench-entries li[data-item='shaft.top'] > ul", state="hidden")
    page.wait_for_timeout(300)
    p = page.evaluate("__scrimmageBench.editor.screenPos('wheel.top')")
    page.mouse.move(p["x"], p["y"])
    page.wait_for_function("__scrimmageBench.editor.hovered === 'wheel.top'")
    assert page.evaluate("__scrimmageBench.editor.rowHovered") == "shaft.top"
    page.click("#bench-entries li[data-item='shaft.top'] .bench-fold")   # unfolded: the wheel's own row
    page.mouse.move(2, 2)
    page.mouse.move(p["x"], p["y"])
    page.wait_for_function("__scrimmageBench.editor.rowHovered === 'wheel.top'")


def test_a_list_hover_ends_when_the_pointer_leaves_a_list_redrawn_under_it(make_bench_page, tmp_path):
    """A row hovered when the list is drawn again (an outside edit) has no mouseleave of its own; leaving the list
    ends the hover."""
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    _open_editor(page)
    page.hover("#bench-entries [data-entry='plate.feeder']")
    page.wait_for_function("__scrimmageBench.editor.listHover === 'plate.feeder'")
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    v = page.evaluate("__scrimmageBench.state.version")
    f.write_text(f.read_text().replace("duration = 2.5", "duration = 3.0"))
    page.wait_for_function("(v) => __scrimmageBench.state.version > v", arg=v)
    page.wait_for_timeout(200)
    page.mouse.move(2, 2)
    page.wait_for_function("__scrimmageBench.editor.hovered === null")


def test_a_hidden_entry_renamed_stays_hidden_under_its_new_name(make_bench_page, tmp_path):
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    _open_editor(page)
    page.wait_for_timeout(300)
    row = "#bench-entries li[data-item='bar.kicker']"
    page.hover(f"{row} [data-entry='bar.kicker']")
    page.click(f"{row} .part-eye")
    page.wait_for_function("__scrimmageBench.editor.hidden.includes('bar.kicker')")
    page.evaluate("__scrimmageBench.select('bar.kicker')")
    page.wait_for_selector("#bench-rename-name")
    page.fill("#bench-rename-name", "flipper")

    def slow_reply(route):   # the redraw under the new name can come before the rename's own reply (as on CI)
        response = route.fetch()
        time.sleep(1.0)
        route.fulfill(response=response)
    page.route("**/api/bench/edit", slow_reply)
    page.click("#bench-rename")
    _wait_file(tmp_path / "kickoff" / "bounce_bar.toml", lambda t: 'name = "flipper"' in t)
    page.wait_for_function("__scrimmageBench.editor.instances.includes('bar.flipper')")
    page.wait_for_function("__scrimmageBench.editor.busy === 0")   # the old name goes once the rename's reply is in
    page.unroute("**/api/bench/edit")
    assert page.evaluate("__scrimmageBench.editor.hidden") == ["bar.flipper"]
    assert "bar.flipper" not in page.evaluate("__scrimmageBench.editor.visible")
    assert "hidden-entry" in page.get_attribute("#bench-entries li[data-item='bar.flipper']", "class")


def test_hover_is_two_way(make_bench_page):
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    _open_editor(page)
    page.hover("#bench-entries [data-entry='wheel.top']")
    page.wait_for_function("__scrimmageBench.editor.listHover === 'wheel.top'")
    assert page.evaluate("__scrimmageBench.editor.hovered") == "wheel.top"
    page.hover("#bench-entries [data-entry='shaft.top']")   # a shaft row lights its rod and its wheels
    page.wait_for_function("__scrimmageBench.editor.listHover === 'shaft.top'")
    assert sorted(page.evaluate("__scrimmageBench.editor.lit")) == ["shaft.top", "wheel.top"]
    page.hover("#bench-entries [data-entry='piece']")   # no shape: nothing lit
    page.wait_for_function("__scrimmageBench.editor.listHover === null")
    assert page.evaluate("__scrimmageBench.editor.lit") == []
    page.mouse.move(2, 2)
    page.wait_for_timeout(300)
    p = page.evaluate("__scrimmageBench.editor.screenPos('wheel.top')")
    page.mouse.move(p["x"], p["y"])
    page.wait_for_function("__scrimmageBench.editor.rowHovered === 'wheel.top'")
    assert "hovered" in page.get_attribute("#bench-entries [data-entry='wheel.top']", "class")


def test_add_wheel_on_a_selected_shaft_lands_on_its_axis(make_bench_page, tmp_path):
    page, f = _editing_bounce_bar(make_bench_page, tmp_path)
    page.click("#bench-entries [data-entry='shaft.top']")
    page.wait_for_function("__scrimmageBench.editor.selected === 'shaft.top'")
    page.click("#bench-add [data-add='wheel']")
    page.wait_for_function("__scrimmageBench.editor.selected === 'wheel.wheel1'")
    text = _wait_file(f, lambda t: 'name = "wheel1"' in t, SLOW_S)
    w = _entry(text, "wheel", "wheel1")
    assert w["shaft"] == "top"
    assert w["axis"] == pytest.approx([0.0, -1.0, 0.0])
    assert w["center"][0] == pytest.approx(0.0, abs=1e-9) and w["center"][2] == pytest.approx(0.1108, abs=1e-9)
    assert abs(w["center"][1]) >= 0.1 - 1e-9   # past the top wheel (0.1 m wide, centered): no overlap
    assert "[shaft.wheel1]" not in text   # no shaft of its own
    page.wait_for_function("__scrimmageBench.editor.instances.includes('wheel.wheel1')")
    page.wait_for_selector("#bench-entries li[data-item='shaft.top'] > ul [data-entry='wheel.wheel1']")
    assert page.query_selector("#bench-entries .dot-error") is None


def test_wheel_inspector_links_to_its_shaft(make_bench_page, tmp_path):
    """A wheel's shaft is a select ("on shaft: top") with a ▸ that selects the shaft, opening its folder. Choosing
    another shaft moves the wheel onto its axis line in the same edit, past its wheel, keeping its own size; onto a
    shaft with no wheel (a spare one) only `shaft` changes."""
    def before(folder):
        f = folder / "bounce_bar.toml"
        f.write_text(f.read_text().replace("[shaft.top]", "[shaft.spare]\nmotor = \"KrakenX60\"\ntarget_rps = 30\n"
                                           "kP = 0.3\nwheel_inertia = 0.001\n\n[shaft.top]", 1))
    page = make_bench_page(before)
    page.set_default_timeout(SLOW_MS)
    _on_stage(page, "bounce bar", timeout=SLOW_MS)
    _open_editor(page)
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    page.click("#bench-entries li[data-item='shaft.top'] .bench-fold")   # folded first
    page.wait_for_selector("#bench-entries li[data-item='shaft.top'] > ul", state="hidden")
    page.evaluate("__scrimmageBench.select('wheel.top')")
    box = "#bench-inspector select[data-key='wheel.top.shaft']"
    page.wait_for_selector(box)
    assert page.input_value(box) == "top"
    assert page.evaluate("(s) => document.querySelector(s).selectedOptions[0].textContent", box) == "on shaft: top"
    page.click("#bench-inspector [data-field='wheel.top.shaft'] .bench-goto-shaft")
    page.wait_for_function("__scrimmageBench.editor.selected === 'shaft.top'")
    page.wait_for_selector("#bench-entries li[data-item='shaft.top'] > ul [data-entry='wheel.top']")   # unfolded
    page.evaluate("__scrimmageBench.select('wheel.top')")
    page.wait_for_selector(box)
    _choose(page, "wheel.top.shaft", "bottom")
    text = _wait_file(f, lambda t: _entry(t, "wheel", "top")["shaft"] == "bottom", SLOW_S)
    w = _entry(text, "wheel", "top")
    # bottom's axis line: through (0, 0, -0.1108) along y (its wheel leaves axis out: the default [0, 1, 0])
    assert w["center"][0] == pytest.approx(0.0, abs=1e-9) and w["center"][2] == pytest.approx(-0.1108, abs=1e-9)
    assert abs(w["center"][1]) >= 0.1 - 1e-9   # past the bottom wheel (0.1 m wide, centered): no overlap
    assert w["axis"] == pytest.approx([0.0, 1.0, 0.0])
    assert w["diameter"] == pytest.approx(0.1016) and w["width"] == pytest.approx(0.1)   # its own size
    page.wait_for_selector("#bench-entries li[data-item='shaft.bottom'] > ul [data-entry='wheel.top']")
    page.wait_for_function("__scrimmageBench.editor.instances.includes('wheel.top')")
    assert page.query_selector("#bench-entries .dot-error") is None
    # onto a shaft with no wheel: the pose stays
    page.wait_for_selector(box)
    _choose(page, "wheel.top.shaft", "spare")
    text = _wait_file(f, lambda t: _entry(t, "wheel", "top")["shaft"] == "spare", SLOW_S)
    assert _entry(text, "wheel", "top")["center"] == w["center"] and _entry(text, "wheel", "top")["axis"] == w["axis"]
    page.wait_for_selector("#bench-entries li[data-item='shaft.spare'] > ul [data-entry='wheel.top']")
    assert page.query_selector("#bench-entries .dot-error") is None


def test_the_shaft_links_name_is_the_shaft_chosen_now(make_bench_page):
    """The ▸'s name follows the list: the shaft chosen, even before a redraw; with none chosen it names none."""
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    _open_editor(page)
    page.evaluate("__scrimmageBench.select('wheel.top')")
    go = "#bench-inspector [data-field='wheel.top.shaft'] .bench-goto-shaft"
    page.wait_for_selector(go)
    assert page.get_attribute(go, "aria-label") == "Select shaft top"
    # chosen for an idea that has left the stage (not sent, nothing redrawn): the ▸ still follows the list
    choose = """(v) => { const s = document.querySelector("#bench-inspector select[data-key='wheel.top.shaft']");
        s.dataset.file = "pinch_car.toml"; s.value = v; s.dispatchEvent(new Event("change")); }"""
    page.evaluate(choose, "bottom")
    assert page.get_attribute(go, "aria-label") == "Select shaft bottom" and not page.is_disabled(go)
    page.evaluate(choose, "")
    assert page.get_attribute(go, "aria-label") == "Select this shaft" and page.is_disabled(go)


def test_a_wheel_written_in_inches_moves_onto_another_shaft_in_inches(make_bench_page, tmp_path):
    """Choosing a wheel's shaft writes its new center as the file writes it: center_in, in inches."""
    def before(folder):
        f = folder / "bounce_bar.toml"
        f.write_text(f.read_text().replace("center = [0.0, 0.0, 0.1108]", "center_in = [0.0, 0.0, 4.362205]", 1))
    page = make_bench_page(before)
    page.set_default_timeout(SLOW_MS)
    _on_stage(page, "bounce bar", timeout=SLOW_MS)
    _open_editor(page)
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    page.evaluate("__scrimmageBench.select('wheel.top')")
    page.wait_for_selector("#bench-inspector select[data-key='wheel.top.shaft']")
    _choose(page, "wheel.top.shaft", "bottom")
    text = _wait_file(f, lambda t: _entry(t, "wheel", "top")["shaft"] == "bottom", SLOW_S)
    w = _entry(text, "wheel", "top")
    assert "center" not in w, w
    assert w["center_in"][0] == pytest.approx(0.0, abs=1e-6) and w["center_in"][2] == pytest.approx(-0.1108 / 0.0254, abs=1e-6)
    assert abs(w["center_in"][1]) >= 0.1 / 0.0254 - 1e-6
    assert page.evaluate("__scrimmageBench.bench.errors.list") == []


def _shaft_top(page, select="shaft.top"):
    _on_stage(page, "bounce bar")
    page.click("#bench-edit")
    page.wait_for_selector("#bench-editor:not([hidden])")
    page.evaluate("(k) => __scrimmageBench.select(k)", select)
    page.wait_for_function("(k) => __scrimmageBench.editor.selected === k", arg=select)
    page.wait_for_selector("#bench-inspector .bench-field")


def _field(page, key):
    return page.query_selector(f"#bench-inspector [data-field='{key}']")


def _choose(page, key, value):
    """Choose `value` in `key`'s list and wait for the edit's answer (saved or refused) and its redraw. It waits first
    for the idea read of the latest version to be drawn, so the list chosen in isn't replaced by a late redraw."""
    drawn = "__scrimmageBench.idea && __scrimmageBench.idea.version === __scrimmageBench.state.version"
    page.wait_for_function(drawn)
    v = page.evaluate("[__scrimmageBench.state.version, JSON.stringify(__scrimmageBench.bench.errors)]")
    page.select_option(f"#bench-inspector select[data-key='{key}']", value)
    page.wait_for_function("(v) => __scrimmageBench.state.version > v[0] || JSON.stringify(__scrimmageBench.bench.errors) !== v[1]",
                           arg=v)
    page.wait_for_function(drawn)
    page.wait_for_timeout(100)


def _set_top(folder, **keys):
    """bounce_bar.toml's [shaft.top] with `keys` added or replaced (None removes one)."""
    f = folder / "bounce_bar.toml"
    head, rest = f.read_text().split("[shaft.top]\n", 1)
    body, tail = rest.split("\n\n", 1)
    lines = dict(line.split(" = ", 1) for line in body.splitlines())
    for k, v in keys.items():
        if v is None:
            lines.pop(k, None)
        else:
            lines[k] = json.dumps(v)
    f.write_text(head + "[shaft.top]\n" + "\n".join(f"{k} = {v}" for k, v in lines.items()) + "\n\n" + tail)


def test_help_is_behind_a_question_mark(make_bench_page):
    """No help text shows until asked for: each field's help is behind a "?" after its label, shown as a popover
    on focus (and hover), and it is the field's description for screen readers."""
    page = make_bench_page()
    _shaft_top(page)
    help_text = "the speed to hold, in turns per second"
    visible = "els => els.filter(e => e.offsetParent !== null).map(e => e.textContent)"
    assert not [x for x in page.eval_on_selector_all("#bench-inspector p, #bench-inspector [role='tooltip']", visible)
                if help_text in x]
    q = "#bench-inspector [data-field='shaft.top.target_rps'] button.help-q"
    assert page.text_content(q).strip() == "?"
    pop = page.get_attribute(q, "aria-describedby")
    assert pop and not page.is_visible(f"#{pop}")
    page.focus(q)
    page.wait_for_selector(f"#{pop}", state="visible")
    assert page.text_content(f"#{pop}") == help_text
    box = page.get_attribute("#bench-inspector input[data-key='shaft.top.target_rps']", "aria-describedby")
    assert pop in (box or "").split()
    page.evaluate("document.activeElement.blur()")
    page.wait_for_selector(f"#{pop}", state="hidden")


def test_a_second_click_on_the_question_mark_closes_its_help(make_bench_page):
    """A click pins the help open and a second click closes it, though the click left focus on the "?"."""
    page = make_bench_page()
    _shaft_top(page)
    q = "#bench-inspector [data-field='shaft.top.target_rps'] button.help-q"
    pop = "#" + page.get_attribute(q, "aria-describedby")
    page.click(q)
    page.wait_for_selector(pop, state="visible")
    page.click(q)
    page.wait_for_selector(pop, state="hidden")
    assert page.evaluate("(q) => document.activeElement === document.querySelector(q)", q)
    assert page.get_attribute(q, "aria-expanded") == "false"
    page.click(q)
    page.wait_for_selector(pop, state="visible")


def test_help_closed_by_a_click_comes_and_goes_with_hover_again(make_bench_page):
    """After a second click closes the help, the "?" keeps focus, but that focus came from a click: hovering shows the
    help again and moving off hides it, as before the first click."""
    page = make_bench_page()
    _shaft_top(page)
    q = "#bench-inspector [data-field='shaft.top.target_rps'] button.help-q"
    pop = "#" + page.get_attribute(q, "aria-describedby")
    page.click(q)
    page.click(q)
    page.wait_for_selector(pop, state="hidden")
    page.mouse.move(5, 5)
    page.hover(q)
    page.wait_for_selector(pop, state="visible")
    page.mouse.move(5, 5)
    page.wait_for_selector(pop, state="hidden")


def test_help_shows_beside_the_panel_not_over_its_field(make_bench_page):
    """The help pops up to the left of the inspector, level with its "?", as wide as its words need (up to a limit),
    so it covers none of the field it is about."""
    page = make_bench_page()
    _shaft_top(page)
    field = "#bench-inspector [data-field='shaft.top.target_rps']"
    q = f"{field} button.help-q"
    pop = "#" + page.get_attribute(q, "aria-describedby")
    page.hover(q)
    page.wait_for_selector(pop, state="visible")
    p, b = page.locator(pop).bounding_box(), page.locator(q).bounding_box()
    panel = page.locator("#bench-inspector").bounding_box()
    assert p["x"] + p["width"] <= panel["x"] + 1, (p, panel)        # beside the panel
    assert abs((p["y"] + 14) - (b["y"] + b["height"] / 2)) <= 14, (p, b)   # level with its "?"
    assert p["width"] <= 340, p
    words = page.evaluate("(s) => { const e = document.querySelector(s), r = document.createRange();"
                          " r.selectNodeContents(e); return r.getBoundingClientRect().width; }", pop)
    assert p["width"] - words <= 24, (p, words)                    # no wide empty box around short words

def test_fields_are_grouped(make_bench_page):
    page = make_bench_page()
    _shaft_top(page)
    heads = page.eval_on_selector_all("#bench-inspector .bench-fgroup-head", "els => els.map(e => e.textContent)")
    assert heads == ["Motor", "Control", "Inertia", "Coupling"], heads
    # a thin line between one group and the next
    lines = page.eval_on_selector_all("#bench-inspector .bench-fgroup",
                                      "els => els.map(e => parseFloat(getComputedStyle(e).borderTopWidth))")
    assert lines[0] == 0 and all(x > 0 for x in lines[1:]), lines
    groups = page.eval_on_selector_all("#bench-inspector .bench-fgroup",
                                       "els => els.map(e => [...e.querySelectorAll('[data-field]')].map(f => f.dataset.field.split('.').pop()))")
    assert groups[0] == ["motor", "count", "gearing"] and "target_rps" in groups[1] and groups[3] == ["coupled_to"], groups


# -- velocity as components or speed and angles ------------------------------------------------------------------

def _inlet(page):
    _on_stage(page, "bounce bar")
    _open_editor(page)
    page.evaluate("__scrimmageBench.select('inlet.feed')")
    page.wait_for_selector("#bench-inspector [data-field='inlet.feed.velocity']")


VEL = "#bench-inspector [data-field='inlet.feed.velocity']"


def _vboxes(page) -> list[str]:
    return page.eval_on_selector_all(f"{VEL} input.bench-vnum", "els => els.map(e => e.value)")


def _readout(page) -> str:
    return page.text_content(f"{VEL} .vec-readout").strip()


def _vmode(page, which):
    page.click(f"{VEL} .vmode button[data-vmode='{which}']")
    page.wait_for_selector(f"{VEL} .vmode button[data-vmode='{which}'][aria-pressed='true']")


def _vtype(page, part, text):
    """Type `text` in the velocity box `part` (0, 1, 2) and wait for the edit's answer and its redraw."""
    v = page.evaluate("[__scrimmageBench.state.version, JSON.stringify(__scrimmageBench.bench.errors)]")
    box = f"#bench-inspector input[id$='-velocity-{part}']"
    page.fill(box, text)
    page.press(box, "Enter")
    page.wait_for_function("(v) => __scrimmageBench.state.version > v[0] || JSON.stringify(__scrimmageBench.bench.errors) !== v[1]",
                           arg=v)
    page.wait_for_function("__scrimmageBench.idea && __scrimmageBench.idea.version === __scrimmageBench.state.version")
    page.wait_for_timeout(100)


def _velocity(f: Path):
    return _entry(f.read_text(), "inlet", "feed").get("velocity")


def test_velocity_xyz_shows_the_speed(make_bench_page, units):
    """X, Y, Z is the default: the three component boxes, with the speed read out under them; the switch sits at the
    right end of the field's label row."""
    units("metric")
    page = make_bench_page()
    _inlet(page)
    assert page.get_attribute(f"{VEL} .vmode button[data-vmode='xyz']", "aria-pressed") == "true"
    assert [float(x) for x in _vboxes(page)] == [2, 0, 0]
    assert _readout(page) == "speed 2.00 m/s"
    assert page.evaluate(f"""(() => {{ const row = document.querySelector("{VEL} .bench-label-row");
        return row.lastElementChild.classList.contains('vmode'); }})()""")
    units("imperial")
    page.reload()
    page.wait_for_function("window.__scrimmageBench && __scrimmageBench.state && __scrimmageBench.shown")
    _inlet(page)
    assert _readout(page) == "speed 6.56 ft/s"


def test_velocity_speed_and_angles_round_trip(make_bench_page, tmp_path, units):
    units("metric")
    page = make_bench_page()
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    _inlet(page)
    _vmode(page, "angles")
    assert [float(x) for x in _vboxes(page)] == [2, 0, 0]   # speed, up, left
    assert page.evaluate("sessionStorage.getItem('bench-vmode:inlet.velocity')") == "angles"
    _vtype(page, 1, "20")   # up 20 degrees keeps the speed
    text = _wait_file(f, lambda t: _entry(t, "inlet", "feed")["velocity"][2] != 0)
    assert _entry(text, "inlet", "feed")["velocity"] == pytest.approx([1.879, 0.0, 0.684], abs=0.001)
    assert _readout(page) == "x 1.88, y 0.00, z 0.68 m/s"
    assert float(_vboxes(page)[1]) == pytest.approx(20, abs=0.1)
    _vtype(page, 0, "3")    # speed 3 keeps the direction
    text = _wait_file(f, lambda t: _entry(t, "inlet", "feed")["velocity"][0] > 2)
    assert _entry(text, "inlet", "feed")["velocity"] == pytest.approx([2.819, 0.0, 1.026], abs=0.001)
    assert _readout(page) == "x 2.82, y 0.00, z 1.03 m/s"
    # a step on left turns it 5 degrees, keeping speed and up
    v = page.evaluate("__scrimmageBench.state.version")
    page.click(f"{VEL} button[data-step='+'][data-axis='2']")
    page.wait_for_function("(v) => __scrimmageBench.state.version > v", arg=v)
    text = _wait_file(f, lambda t: _entry(t, "inlet", "feed")["velocity"][1] != 0)
    x, y, z = _entry(text, "inlet", "feed")["velocity"]
    assert math.degrees(math.atan2(y, x)) == pytest.approx(5, abs=0.1) and math.hypot(x, y, z) == pytest.approx(3, abs=0.002)
    # the page has read the stepped idea (the boxes are drawn from it), as _vtype waits
    page.wait_for_function("__scrimmageBench.idea && __scrimmageBench.idea.version === __scrimmageBench.state.version")
    # back to the components
    _vmode(page, "xyz")
    assert [float(b) for b in _vboxes(page)] == pytest.approx([x, y, z])
    assert _readout(page) == "speed 3.00 m/s"
    assert "angles" not in f.read_text() and "speed =" not in f.read_text()


def test_zero_velocity_has_no_nan(make_bench_page, tmp_path, units):
    units("metric")

    def before(folder):
        p = folder / "bounce_bar.toml"
        p.write_text(p.read_text().replace("velocity = [2.0, 0.0, 0.0]", "velocity = [0.0, 0.0, 0.0]"))
    page = make_bench_page(before)
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    _inlet(page)
    _vmode(page, "angles")
    assert [float(x) for x in _vboxes(page)] == [0, 0, 0]
    _vtype(page, 0, "1")
    _wait_file(f, lambda t: _entry(t, "inlet", "feed")["velocity"][0] != 0)
    assert _velocity(f) == pytest.approx([1, 0, 0])
    nan = "els => els.filter(e => /NaN/.test(e.value || e.textContent)).length"
    assert page.eval_on_selector_all("#tab-bench input, #tab-bench .vec-readout", nan) == 0
    # at speed 0 the angles kept are the last ones shown
    _vtype(page, 1, "30")
    _vtype(page, 0, "0")
    _wait_file(f, lambda t: _entry(t, "inlet", "feed")["velocity"] == [0, 0, 0])
    assert [float(x) for x in _vboxes(page)] == pytest.approx([0, 30, 0], abs=0.1)
    assert page.eval_on_selector_all("#tab-bench input, #tab-bench .vec-readout", nan) == 0


def test_speed_zero_keeps_the_direction_last_drawn_in_xyz(make_bench_page, tmp_path, units):
    """The direction a speed of 0 keeps is the last non-zero vector drawn, in whichever mode: [0, 2, 0] then
    [0, 0, 0] in X, Y, Z, then Speed + angles shows up 0 and left 90."""
    units("metric")
    page = make_bench_page()
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    _inlet(page)
    _vtype(page, 1, "2")
    _vtype(page, 0, "0")
    _wait_file(f, lambda t: _entry(t, "inlet", "feed")["velocity"] == [0, 2, 0])
    _vtype(page, 1, "0")
    _wait_file(f, lambda t: _entry(t, "inlet", "feed")["velocity"] == [0, 0, 0])
    _vmode(page, "angles")
    assert [float(x) for x in _vboxes(page)] == pytest.approx([0, 0, 90])


def test_a_step_from_refused_angles_counts_from_the_boxes(make_bench_page, tmp_path, units):
    """Speed 3 and up 100 typed together are refused (up goes from -90 to 90) and stay in the boxes. - on up steps
    from the 100 shown toward the range, to its end, 90, and keeps the speed 3 typed: [0, 0, 3], no error."""
    units("metric")
    page = make_bench_page()
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    _inlet(page)
    _vmode(page, "angles")
    page.evaluate("document.querySelector(\"#bench-inspector input[id$='-velocity-0']\").value = '3'")
    _vtype(page, 1, "100")
    assert any("from -90 to 90" in m for m in _msgs(page, "inlet.feed.velocity")), _msgs(page, "inlet.feed.velocity")
    assert _vboxes(page) == ["3", "100", "0"] and _velocity(f) == [2, 0, 0]
    assert page.is_disabled(f"{VEL} button[data-step='+'][data-axis='1']")   # away from the range: off
    _step(page, "inlet.feed.velocity", 1, "-")
    _wait_file(f, lambda t: _entry(t, "inlet", "feed")["velocity"] != [2, 0, 0])
    assert _velocity(f) == pytest.approx([0, 0, 3])
    page.wait_for_function("(s) => !document.querySelector(s + ' .field-msg.error')", arg=VEL)
    assert [float(x) for x in _vboxes(page)] == pytest.approx([3, 90, 0])


@pytest.mark.parametrize("bad, step, want", [
    # up 100 refused, + on speed: speed 2.1 along the file's direction; the 100 (or its end, 80 or 90) isn't written
    (("up", "100"), ("speed", "+"), [2.1, 0, 0]),
    # speed -1 refused, + on up: up 5 at the file's speed 2
    (("speed", "-1"), ("up", "+"), [1.992, 0, 0.174]),
])
def test_a_step_never_carries_another_boxs_refused_value(make_bench_page, tmp_path, units, bad, step, want):
    """A refused value in one box (out of its range) isn't carried into the file by a step on another: that step uses
    the file's value for it. The step goes through and the boxes are drawn again from the file (the refusal goes)."""
    units("metric")
    page = make_bench_page()
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    _inlet(page)
    _vmode(page, "angles")
    parts = ["speed", "up", "left"]
    _vtype(page, parts.index(bad[0]), bad[1])
    assert _msgs(page, "inlet.feed.velocity") and _velocity(f) == [2, 0, 0]
    _step(page, "inlet.feed.velocity", parts.index(step[0]), step[1])
    _wait_file(f, lambda t: _entry(t, "inlet", "feed")["velocity"] != [2, 0, 0])
    assert _velocity(f) == pytest.approx(want, abs=0.001)
    page.wait_for_function("(s) => !document.querySelector(s + ' .field-msg.error')", arg=VEL)
    x, y, z = want
    assert [float(b) for b in _vboxes(page)] == pytest.approx(
        [math.hypot(x, y, z), math.degrees(math.atan2(z, math.hypot(x, y))), 0], abs=0.05)


def test_a_fixed_xyz_refusal_keeps_the_other_components_exact(make_bench_page, tmp_path, units):
    """After a refused y (text), fixing it writes x and z as the file had them, not as their rounded boxes read
    (2 m/s shows as 6.56 ft/s, which would read back as 1.9995 m/s)."""
    units("imperial")
    page = make_bench_page()
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    _inlet(page)
    _vtype(page, 1, "abc")
    assert _msgs(page, "inlet.feed.velocity") and _velocity(f) == [2, 0, 0]
    _vtype(page, 1, "1")
    _wait_file(f, lambda t: _entry(t, "inlet", "feed")["velocity"][1] != 0)
    x, y, z = _velocity(f)
    assert x == 2.0 and z == 0.0 and y == pytest.approx(0.3048), (x, y, z)


def test_an_emptied_speed_or_angle_box_is_refused(make_bench_page, tmp_path, units):
    units("metric")
    page = make_bench_page()
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    _inlet(page)
    _vmode(page, "angles")
    _vtype(page, 1, "")
    assert any("type a number" in m for m in _msgs(page, "inlet.feed.velocity")), _msgs(page, "inlet.feed.velocity")
    assert _vboxes(page) == ["2", "", "0"] and _velocity(f) == [2, 0, 0]


def test_bad_text_in_an_angle_box_is_refused_and_kept(make_bench_page, tmp_path, units):
    units("metric")
    page = make_bench_page()
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    _inlet(page)
    _vmode(page, "angles")
    _vtype(page, 2, "abc")
    assert any("type a number" in m for m in _msgs(page, "inlet.feed.velocity"))
    assert _vboxes(page) == ["2", "0", "abc"] and _velocity(f) == [2, 0, 0]
    _vtype(page, 2, "90")   # fixed: the speed and up as the file has them
    _wait_file(f, lambda t: _entry(t, "inlet", "feed")["velocity"] != [2, 0, 0])
    assert _velocity(f) == pytest.approx([0, 2, 0])


def test_a_switch_of_view_clears_a_refusal_from_the_other_boxes(make_bench_page, tmp_path, units):
    """Up 100 refused in Speed + angles, then X, Y, Z: the boxes show the file's components and no angle message."""
    units("metric")
    page = make_bench_page()
    _inlet(page)
    _vmode(page, "angles")
    _vtype(page, 1, "100")
    assert _msgs(page, "inlet.feed.velocity")
    _vmode(page, "xyz")
    assert _msgs(page, "inlet.feed.velocity") == []
    assert [float(x) for x in _vboxes(page)] == [2, 0, 0]
    _vmode(page, "angles")
    assert [float(x) for x in _vboxes(page)] == [2, 0, 0]


def test_an_angle_step_at_speed_zero_writes_nothing(make_bench_page, tmp_path, units):
    """At speed 0 an angle's + turns the direction shown (kept for a later speed) but the file's [0, 0, 0] is
    unchanged, so no edit (and no Undo step) is made."""
    units("metric")

    def before(folder):
        p = folder / "bounce_bar.toml"
        p.write_text(p.read_text().replace("velocity = [2.0, 0.0, 0.0]", "velocity = [0.0, 0.0, 0.0]"))
    page = make_bench_page(before)
    _inlet(page)
    _vmode(page, "angles")
    page.wait_for_function("__scrimmageBench.idea && __scrimmageBench.idea.version === __scrimmageBench.state.version")
    v = page.evaluate("__scrimmageBench.state.version")
    page.click(f"{VEL} button[data-step='+'][data-axis='1']")
    page.wait_for_function("(s) => document.querySelectorAll(s + ' input.bench-vnum')[1].value === '5'", arg=VEL)
    page.wait_for_timeout(300)
    assert page.evaluate("__scrimmageBench.state.version") == v
    _vtype(page, 0, "1")   # a speed now goes the way shown
    assert _velocity(tmp_path / "kickoff" / "bounce_bar.toml") == pytest.approx([0.996, 0, 0.087], abs=0.001)


def test_velocity_xyz_steps(make_bench_page, tmp_path, units):
    units("metric")
    page = make_bench_page()
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    _inlet(page)
    _step(page, "inlet.feed.velocity", 0, "+")
    _wait_file(f, lambda t: _entry(t, "inlet", "feed")["velocity"] != [2, 0, 0])
    assert _velocity(f) == pytest.approx([2.1, 0, 0])
    page.wait_for_function("__scrimmageBench.idea && __scrimmageBench.idea.version === __scrimmageBench.state.version")
    _step(page, "inlet.feed.velocity", 2, "-")
    _wait_file(f, lambda t: _entry(t, "inlet", "feed")["velocity"][2] != 0)
    assert _velocity(f) == pytest.approx([2.1, 0, -0.1])


def test_an_included_velocity_is_read_only_in_both_views(make_bench_page, tmp_path):
    def before(folder):
        text = (folder / "bounce_bar.toml").read_text()
        head, inlet = text.split("[[inlet]]")
        inlet, tail = inlet.split("[[outlet]]")
        (folder / "feeds.toml").write_text("[[inlet]]" + inlet)
        (folder / "bounce_bar.toml").write_text('include = ["feeds.toml"]\n\n' + head + "[[outlet]]" + tail)
    page = make_bench_page(before)
    _inlet(page)
    for mode in ("xyz", "angles"):
        _vmode(page, mode)
        assert all(page.eval_on_selector_all(f"{VEL} input.bench-vnum", "els => els.map(e => e.disabled)"))
        assert all(page.eval_on_selector_all(f"{VEL} button.nudge", "els => els.map(e => e.disabled)"))
        assert "comes from feeds.toml" in page.text_content(VEL)


def test_velocity_angles_from_and_to_components(make_bench_page):
    page = make_bench_page()
    got = page.evaluate("""async () => {
        const m = await import(new URL("bench_fields.js", document.baseURI).href);
        return [m.toAngles([0, 0, 0]), m.toAngles([0, 2, 0]), m.toAngles([0, 0, -1]), m.fromAngles({speed: 2, up: 20, left: 0}),
                m.fromAngles({speed: 1, up: 0, left: 90}), m.toAngles([-2, 0, 0])];
    }""")
    assert got[0] == {"speed": 0, "up": 0, "left": 0}
    assert got[1] == pytest.approx({"speed": 2, "up": 0, "left": 90})
    assert got[2] == pytest.approx({"speed": 1, "up": -90, "left": 0})
    assert got[3] == pytest.approx([1.879, 0, 0.684])
    assert got[4] == [0, 1, 0]   # no -0 or float noise
    assert got[5] == pytest.approx({"speed": 2, "up": 0, "left": 180})


# -- a direction (an axis, spring_axis, zero_dir) as components or two angles ------------------------------------

def _dir_field(page, key):
    """Open the editor on bounce bar and select the entry of `key` (wheel.top.axis, bar.kicker.spring_axis)."""
    _on_stage(page, "bounce bar")
    _open_editor(page)
    inst = key.rsplit(".", 1)[0]
    page.evaluate("(k) => __scrimmageBench.select(k)", inst)
    page.wait_for_selector(f"#bench-inspector [data-field='{key}']")


def _dboxes(page, key) -> list[str]:
    return page.eval_on_selector_all(f"#bench-inspector [data-field='{key}'] input.bench-vnum", "els => els.map(e => e.value)")


def _dmode(page, key, which):
    sel = f"#bench-inspector [data-field='{key}'] .vmode button[data-vmode='{which}']"
    page.click(sel)
    page.wait_for_selector(f"{sel}[aria-pressed='true']")


def _dtype(page, key, part, text):
    """Type `text` in the direction box `part` (0 up, 1 left; 0-2 in X, Y, Z) and wait for the answer and its redraw."""
    v = page.evaluate("[__scrimmageBench.state.version, JSON.stringify(__scrimmageBench.bench.errors)]")
    box = f"#bench-inspector [data-field='{key}'] input.bench-vnum >> nth={part}"
    page.fill(box, text)
    page.press(box, "Enter")
    page.wait_for_function("(v) => __scrimmageBench.state.version > v[0] || JSON.stringify(__scrimmageBench.bench.errors) !== v[1]",
                           arg=v)
    page.wait_for_function("__scrimmageBench.idea && __scrimmageBench.idea.version === __scrimmageBench.state.version")
    page.wait_for_timeout(100)


def _dreadout(page, key) -> str:
    return page.text_content(f"#bench-inspector [data-field='{key}'] .vec-readout").strip()


def test_a_wheels_axis_typed_as_angles_writes_a_unit_vector(make_bench_page, tmp_path):
    """A wheel's axis (its shaft's line) has the velocity's switch: X, Y, Z, or Angles, two boxes (up, left) and no
    speed, in velocity's convention. The top wheel's [0, -1, 0] reads up 0, left -90; up 30 typed writes the unit
    vector, to 1e-6 as the turn rings write a direction; X, Y, Z again shows the components written."""
    page = make_bench_page()
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    key = "wheel.top.axis"
    _dir_field(page, key)
    assert page.get_attribute(f"#bench-inspector [data-field='{key}'] .vmode button[data-vmode='xyz']", "aria-pressed") == "true"
    assert _dreadout(page, key) == "up 0°, left -90°"
    _dmode(page, key, "angles")
    assert page.evaluate("sessionStorage.getItem('bench-vmode:wheel.axis')") == "angles"
    assert [float(x) for x in _dboxes(page, key)] == [0, -90]   # up, left: no speed box
    assert "(°)" in page.text_content(f"#bench-inspector [data-field='{key}'] .bench-label")
    _dtype(page, key, 0, "30")
    text = _wait_file(f, lambda t: _entry(t, "wheel", "top")["axis"][2] != 0)
    axis = _entry(text, "wheel", "top")["axis"]
    assert axis == [0, -0.866025, 0.5], axis
    assert [float(x) for x in _dboxes(page, key)] == pytest.approx([30, -90], abs=0.05)
    assert _dreadout(page, key) == "x 0, y -0.866, z 0.5"
    _dtype(page, key, 1, "180")   # left 180 keeps up 30
    text = _wait_file(f, lambda t: _entry(t, "wheel", "top")["axis"][0] != 0)
    assert _entry(text, "wheel", "top")["axis"] == [-0.866025, 0, 0.5]
    # switching back keeps the value: the components as written
    _dmode(page, key, "xyz")
    assert [float(x) for x in _dboxes(page, key)] == [-0.866025, 0, 0.5]
    assert _entry(f.read_text(), "wheel", "top")["axis"] == [-0.866025, 0, 0.5]
    assert page.evaluate("__scrimmageBench.bench.errors.list") == []


def test_a_direction_not_of_unit_length_shows_its_angles(make_bench_page, tmp_path):
    """A file's [2, 2, 0] (any length points the same way) shows as up 0, left 45; switching modes alone writes nothing."""
    def before(folder):
        p = folder / "bounce_bar.toml"
        p.write_text(p.read_text().replace("spring_axis = [0.0, 0.0, 1.0]", "spring_axis = [2.0, 2.0, 0.0]"))
    page = make_bench_page(before)
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    key = "bar.kicker.spring_axis"
    _dir_field(page, key)
    v = page.evaluate("__scrimmageBench.state.version")
    _dmode(page, key, "angles")
    assert [float(x) for x in _dboxes(page, key)] == [0, 45]
    _dmode(page, key, "xyz")
    assert [float(x) for x in _dboxes(page, key)] == [2, 2, 0]
    page.wait_for_timeout(200)
    assert page.evaluate("__scrimmageBench.state.version") == v and _entry(f.read_text(), "bar", "kicker")["spring_axis"] == [2, 2, 0]


def test_a_bars_spring_axis_steps_by_five_degrees(make_bench_page, tmp_path):
    """spring_axis offers the angles too: straight up is up 90, left 0, and - on up tips it 5 degrees toward +x."""
    page = make_bench_page()
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    key = "bar.kicker.spring_axis"
    _dir_field(page, key)
    _dmode(page, key, "angles")
    assert [float(x) for x in _dboxes(page, key)] == [90, 0]
    assert page.is_disabled(f"#bench-inspector [data-field='{key}'] button[data-step='+'][data-axis='0']")   # up is at its end
    _step(page, key, 0, "-")
    text = _wait_file(f, lambda t: _entry(t, "bar", "kicker")["spring_axis"][0] != 0)
    assert _entry(text, "bar", "kicker")["spring_axis"] == [0.087156, 0, 0.996195]
    page.wait_for_function("__scrimmageBench.idea && __scrimmageBench.idea.version === __scrimmageBench.state.version")
    assert [float(x) for x in _dboxes(page, key)] == pytest.approx([85, 0], abs=0.05)
    # an up out of its range is refused and stays in its box
    _dtype(page, key, 0, "95")
    assert any("from -90 to 90" in m for m in _msgs(page, key)), _msgs(page, key)
    assert _dboxes(page, key)[0] == "95"


def test_a_zero_direction_shows_its_components(make_bench_page, tmp_path):
    """[0, 0, 0] points no way (the loader refuses it) and has no angles: while it is refused in the x y z boxes, the
    Angles button is off, and there is no read-out (no NaN anywhere)."""
    page = make_bench_page()
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    key = "bar.kicker.spring_axis"
    _dir_field(page, key)
    _dtype(page, key, 2, "0")
    assert _msgs(page, key), "a zero spring_axis is refused"
    assert [float(x) for x in _dboxes(page, key)] == [0, 0, 0]
    assert _entry(f.read_text(), "bar", "kicker")["spring_axis"] == [0, 0, 1]
    assert page.is_disabled(f"#bench-inspector [data-field='{key}'] .vmode button[data-vmode='angles']")
    assert not page.query_selector(f"#bench-inspector [data-field='{key}'] .vec-readout")
    nan = "els => els.filter(e => /NaN/.test(e.value || e.textContent)).length"
    assert page.eval_on_selector_all(f"#bench-inspector [data-field='{key}'] *", nan) == 0
    # fixed in the boxes: the angles come back
    _dtype(page, key, 0, "1")
    _wait_file(f, lambda t: _entry(t, "bar", "kicker")["spring_axis"] == [1, 0, 0])
    _dmode(page, key, "angles")
    assert [float(x) for x in _dboxes(page, key)] == [0, 0]


def test_a_ring_drag_shows_in_the_angle_boxes(make_bench_page, units):
    """The top wheel's z ring turns its axis (its shaft's line) 15 degrees: the Angles boxes are drawn from the turned
    axis at once, left -90 + 15."""
    units("metric")
    page = make_bench_page()
    key = "wheel.top.axis"
    _dir_field(page, key)
    _dmode(page, key, "angles")
    _handles_on(page)
    page.click("#bench-edit-zoom")
    page.wait_for_timeout(200)
    v = page.evaluate("__scrimmageBench.state.version")
    _drag(page, _handle(page, "turn", "z"), 15)
    _edited(page, v)
    page.wait_for_function("__scrimmageBench.idea && __scrimmageBench.idea.version === __scrimmageBench.state.version")
    up, left = (float(x) for x in _dboxes(page, key))
    assert up == pytest.approx(0, abs=0.05) and abs(left + 90) == pytest.approx(15, abs=0.05), (up, left)


def test_direction_angles_from_angles_to_a_unit_vector(make_bench_page):
    page = make_bench_page()
    got = page.evaluate("""async () => {
        const m = await import(new URL("bench_fields.js", document.baseURI).href);
        return [m.unitFromAngles({up: 0, left: 90}), m.unitFromAngles({up: -90, left: 0}), m.unitFromAngles({up: 30, left: -90})];
    }""")
    assert got == [[0, 1, 0], [0, 0, -1], [0, -0.866025, 0.5]]   # 1e-6, no -0 or float noise


def test_only_settings_that_apply_show(make_bench_page, tmp_path):
    page = make_bench_page(lambda folder: _set_top(folder, target_rps=40, kP=0.5))
    _shaft_top(page)
    assert _field(page, "shaft.top.target_rps") and _field(page, "shaft.top.kP")
    assert not _field(page, "shaft.top.voltage") and not _field(page, "shaft.top.ratio")
    _choose(page, "shaft.top.control", "voltage")
    page.wait_for_selector("#bench-inspector [data-field='shaft.top.voltage']")
    assert not _field(page, "shaft.top.target_rps") and not _field(page, "shaft.top.kP")
    _choose(page, "shaft.top.coupled_to", "bottom")
    page.wait_for_selector("#bench-inspector [data-field='shaft.top.ratio']")
    for k in ("motor", "count", "gearing", "control", "voltage"):
        assert not _field(page, f"shaft.top.{k}"), k
    import tomllib
    top = tomllib.loads((tmp_path / "kickoff" / "bounce_bar.toml").read_text())["shaft"]["top"]
    assert top["coupled_to"] == "bottom" and top["ratio"] == 1.0 and "motor" not in top and "control" not in top
    # not coupled again: what coupling removed comes back (remembered), and ratio goes
    _choose(page, "shaft.top.coupled_to", "")
    page.wait_for_selector("#bench-inspector [data-field='shaft.top.voltage']")
    top = tomllib.loads((tmp_path / "kickoff" / "bounce_bar.toml").read_text())["shaft"]["top"]
    assert top["motor"] == "KrakenX60" and top["control"] == "voltage" and top["voltage"] == 6.0, top
    assert "ratio" not in top and "coupled_to" not in top
    # a plate with role part (left out) has no belt fields
    page.evaluate("__scrimmageBench.select('plate.feeder')")
    page.wait_for_selector("#bench-inspector [data-field='plate.feeder.role']")
    assert not _field(page, "plate.feeder.pulley_diameter") and not _field(page, "plate.feeder.shaft")
    assert _field(page, "plate.feeder.surface_speed")


def test_switching_control_is_one_edit_and_one_undo(make_bench_page, tmp_path):
    import tomllib
    page = make_bench_page(lambda folder: _set_top(folder, target_rps=40, kP=0.5))
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    _shaft_top(page)
    before = f.read_text()
    v = page.evaluate("__scrimmageBench.state.version")
    _choose(page, "shaft.top.control", "voltage")
    top = tomllib.loads(_wait_file(f, lambda t: "voltage = 6" in t))["shaft"]["top"]
    assert top["control"] == "voltage" and top["voltage"] == 6.0 and "target_rps" not in top and "kP" not in top
    assert page.evaluate("__scrimmageBench.state.version") == v + 1   # one edit
    page.click("#undo")
    _wait_file(f, lambda t: t == before)
    page.wait_for_selector("#bench-inspector [data-field='shaft.top.target_rps']")
    page.click("#redo")
    _wait_file(f, lambda t: "voltage = 6" in t)
    page.wait_for_selector("#bench-inspector [data-field='shaft.top.voltage']")
    _choose(page, "shaft.top.control", "speed")
    top = tomllib.loads(_wait_file(f, lambda t: "target_rps" in t))["shaft"]["top"]
    assert top["control"] == "speed" and top["target_rps"] == 40 and top["kP"] == 0.5 and "voltage" not in top, top


@pytest.mark.parametrize("steps, want", [
    ([("control", "voltage"), ("control", "speed")], {"control": "speed", "target_rps": 40, "kP": 0.5}),
    # back as it was: control left out (speed, from target_rps), the motor and speed keys coupling removed
    ([("coupled_to", "bottom"), ("coupled_to", "")], {"control": None, "target_rps": 40, "kP": 0.5, "motor": "KrakenX60"}),
], ids=["voltage-then-speed", "coupled-then-not"])
def test_two_switches_at_once_both_land(make_bench_page, tmp_path, steps, want):
    """Two choices made about 0 ms apart: the second is worked out when its turn comes, from the file the first one
    wrote, so both are saved and the file ends at the second choice with the keys it needs."""
    import tomllib
    page = make_bench_page(lambda folder: _set_top(folder, target_rps=40, kP=0.5))
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    _shaft_top(page)
    page.wait_for_function("__scrimmageBench.idea && __scrimmageBench.idea.version === __scrimmageBench.state.version")
    v = page.evaluate("__scrimmageBench.state.version")
    page.evaluate("""(steps) => { for (const [k, value] of steps) {
        const s = document.querySelector(`#bench-inspector select[data-key='shaft.top.${k}']`);
        s.value = value; s.dispatchEvent(new Event("change", { bubbles: true })); } }""", steps)
    page.wait_for_function("(v) => __scrimmageBench.state.version >= v + 2", arg=v)   # both saved
    page.wait_for_function("__scrimmageBench.idea && __scrimmageBench.idea.version === __scrimmageBench.state.version")
    top = tomllib.loads(f.read_text())["shaft"]["top"]
    assert {k: top.get(k) for k in want} == want, top
    assert "voltage" not in top and "coupled_to" not in top and "ratio" not in top, top
    assert page.evaluate("__scrimmageBench.bench.errors.list") == []
    assert page.input_value("#bench-inspector select[data-key='shaft.top.control']") == (want["control"] or "")


def test_a_motor_on_a_free_shaft_holds_a_speed_in_the_same_edit(make_bench_page, tmp_path):
    """Picking a motor on a shaft nothing drives isn't refused: the same edit seeds a speed to hold (target_rps, kP)."""
    import tomllib
    page = make_bench_page(lambda folder: _set_top(folder, motor=None, target_rps=None, kP=None))
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    _shaft_top(page)
    v = page.evaluate("__scrimmageBench.state.version")
    _choose(page, "shaft.top.motor", "NEO")
    top = tomllib.loads(_wait_file(f, lambda t: "NEO" in t))["shaft"]["top"]
    assert top == {"motor": "NEO", "target_rps": 40.0, "kP": 0.5, "wheel_inertia": 0.001}, top
    assert page.evaluate("__scrimmageBench.state.version") == v + 1   # one edit
    assert page.evaluate("__scrimmageBench.bench.errors.list") == []
    page.wait_for_selector("#bench-inspector [data-field='shaft.top.target_rps']")


def test_control_not_set_works_it_out_from_the_keys_below(make_bench_page, tmp_path):
    """Control's "(not set: from the keys below...)" on a shaft with its target_rps removes only control: the motor
    and speed keys stay, and control is worked out as speed."""
    import tomllib
    page = make_bench_page(lambda folder: _set_top(folder, control="speed", kS=0.1))
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    _shaft_top(page)
    _choose(page, "shaft.top.control", "")
    top = tomllib.loads(_wait_file(f, lambda t: "control" not in t.split("[shaft.top]")[1].split("[[")[0]))["shaft"]["top"]
    assert top == {"motor": "KrakenX60", "target_rps": 30, "kP": 0.3, "wheel_inertia": 0.001, "kS": 0.1}, top
    assert page.evaluate("__scrimmageBench.bench.errors.list") == []
    page.wait_for_selector("#bench-inspector [data-field='shaft.top.target_rps']")


def test_control_not_set_with_nothing_to_drive_it_makes_a_free_roller(make_bench_page, tmp_path):
    """With a motor and no target_rps or voltage, control left out would be refused, so "(not set)" makes the shaft a
    free roller in the same edit (the motor goes); picking the motor again brings back what it had."""
    import tomllib
    page = make_bench_page(lambda folder: _set_top(folder, control="free", target_rps=None, kP=None, gearing=3.0))
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    _shaft_top(page)
    _choose(page, "shaft.top.control", "")
    top = tomllib.loads(_wait_file(f, lambda t: "gearing" not in t))["shaft"]["top"]
    assert top == {"wheel_inertia": 0.001}, top
    assert page.evaluate("__scrimmageBench.bench.errors.list") == []
    _choose(page, "shaft.top.motor", "KrakenX60")
    top = tomllib.loads(_wait_file(f, lambda t: "KrakenX60" in t.split("[shaft.top]")[1]))["shaft"]["top"]
    assert top["gearing"] == 3.0 and top.get("control") in (None, "free"), top
    assert page.evaluate("__scrimmageBench.bench.errors.list") == []


def test_unset_says_what_it_means(make_bench_page):
    page = make_bench_page()
    _shaft_top(page)
    first = "(s) => document.querySelector(s).options[0].textContent"
    assert page.evaluate(first, "#bench-inspector select[data-key='shaft.top.control']") == "(not set: same as speed)"
    assert page.evaluate(first, "#bench-inspector select[data-key='shaft.top.coupled_to']") == "(not coupled)"


def test_a_hidden_conflicting_value_shows_its_error_on_the_field_that_rules_it_out(make_bench_page, tmp_path):
    """control = "free" hides target_rps, but a target_rps left in the file makes the idea invalid: its error shows
    under control, naming target_rps, so it is never silently broken. Choosing speed clears it."""
    page = make_bench_page(lambda folder: _set_top(folder, control="free", target_rps=40))
    _shaft_top(page)
    assert not _field(page, "shaft.top.target_rps")
    msgs = _msgs(page, "shaft.top.control")
    assert msgs and all("target_rps" in m for m in msgs), msgs
    _choose(page, "shaft.top.control", "speed")
    page.wait_for_selector("#bench-inspector [data-field='shaft.top.target_rps']")
    page.wait_for_function("!document.querySelector(\"#bench-inspector [data-field='shaft.top.control'] .field-msg\")")
    assert 'control = "speed"' in (tmp_path / "kickoff" / "bounce_bar.toml").read_text()


def test_change_it_lists_only_settings_that_apply(make_bench_page, tmp_path):
    """Change it's pinned numbers and Show all list only keys that apply: a speed shaft's voltage, pinned by the
    agent, isn't shown."""
    def before(folder):
        _set_top(folder, target_rps=40, kP=0.5)
        session.bump(folder, folder / "bounce_bar.toml", ["shaft.top.voltage", "shaft.top.target_rps"])
    page = make_bench_page(before)
    _on_stage(page, "bounce bar")
    assert "shaft.top.voltage" in session.focus(tmp_path / "kickoff", tmp_path / "kickoff" / "bounce_bar.toml")
    page.wait_for_selector("#bench-focus [data-field='shaft.top.target_rps']")
    assert not page.query_selector("#bench-focus [data-field='shaft.top.voltage']")
    page.click("#bench-showall")
    page.wait_for_selector("#bench-all [data-field='shaft.top.target_rps']")
    assert not page.query_selector("#bench-all [data-field='shaft.top.voltage']")
    assert not page.query_selector("#bench-all [data-field='shaft.top.ratio']")


def test_a_coupled_shafts_leftover_value_shows_its_error_under_coupled_to(make_bench_page):
    page = make_bench_page(lambda folder: _set_top(folder, coupled_to="bottom", motor=None, kP=None))
    _shaft_top(page)
    assert not _field(page, "shaft.top.target_rps") and not _field(page, "shaft.top.control")
    msgs = _msgs(page, "shaft.top.coupled_to")
    assert msgs and all("target_rps" in m for m in msgs), msgs


def test_a_bars_middle_is_labeled_as_moving_both_ends(make_bench_page):
    page = make_bench_page()
    _shaft_top(page, "bar.kicker")
    row = "#bench-inspector [data-field='bar.kicker.center']"
    label = page.text_content(f"{row} .bench-label")
    assert "middle (moves both ends)" in label and "center" not in label, label
    # its help is the middle's (not the center form's "used with axis and length"), and no note repeats the label
    assert page.text_content(f"{row} [role='tooltip']") == "halfway between the bar's two ends, [x, y, z]; moving it moves both"
    assert not page.query_selector_all(f"{row} p.hint")


def _bar_ends(text):
    import numpy as np
    bar = _entry(text, "bar", "kicker")
    if "a" in bar:
        return np.array(bar["a"]), np.array(bar["b"])
    c, ax, n = np.array(bar["center"]), np.array(bar["axis"]), bar["length"]
    ax = ax / np.linalg.norm(ax)
    return c - ax * n / 2, c + ax * n / 2


def test_a_bar_switches_between_its_ends_and_a_center_axis_and_length(make_bench_page, tmp_path):
    """Given by is the page's own choice, never written: switching writes the other form from the bar as it is and
    removes the old form, in one edit, and the bar doesn't move."""
    import numpy as np
    page = make_bench_page()
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    _shaft_top(page, "bar.kicker")
    sw = "#bench-inspector select[data-switch='bar.kicker.placement']"
    assert page.input_value(sw) == "ends"
    assert _field(page, "bar.kicker.a") and not _field(page, "bar.kicker.length")
    before = f.read_text()
    a0, b0 = _bar_ends(before)
    v = page.evaluate("__scrimmageBench.state.version")
    page.select_option(sw, "center")
    text = _wait_file(f, lambda t: "length" in t)
    bar = _entry(text, "bar", "kicker")
    assert "a" not in bar and "b" not in bar and "given" not in text.lower()
    a1, b1 = _bar_ends(text)
    assert np.allclose(a1, a0, atol=1e-9) and np.allclose(b1, b0, atol=1e-9)
    page.wait_for_selector("#bench-inspector [data-field='bar.kicker.length']")
    assert page.input_value(sw) == "center" and not _field(page, "bar.kicker.a")
    assert page.evaluate("__scrimmageBench.state.version") == v + 1
    page.click("#undo")
    _wait_file(f, lambda t: t == before)
    page.click("#redo")
    _wait_file(f, lambda t: "length" in t)
    page.wait_for_function("(s) => document.querySelector(s)?.value === 'center'", arg=sw)
    page.select_option(sw, "ends")
    text = _wait_file(f, lambda t: "length" not in t)
    a2, b2 = _bar_ends(text)
    assert np.allclose(a2, a0, atol=1e-9) and np.allclose(b2, b0, atol=1e-9)


CURVE = ('\n[[curve]]\nname = "hood"\ncenter = [-1.0, 0.0, 1.0]\nradius_start = 0.2\nradius_end = 0.3\n'
         'start_deg = 0.0\nend_deg = 90.0\nwidth = 0.1\n')


def test_a_curve_with_unequal_ends_given_by_one_radius_says_the_shape_changed(make_bench_page, tmp_path):
    def before(folder):
        f = folder / "bounce_bar.toml"
        f.write_text(f.read_text() + CURVE)
    page = make_bench_page(before)
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    _shaft_top(page, "curve.hood")
    sw = "#bench-inspector select[data-switch='curve.hood.radius']"
    assert page.input_value(sw) == "ends"
    assert not page.query_selector("#bench-inspector .bench-given-note")
    page.select_option(sw, "one")
    text = _wait_file(f, lambda t: "radius = " in t)
    hood = _entry(text, "curve", "hood")
    assert hood["radius"] == pytest.approx(0.25) and "radius_start" not in hood and "radius_end" not in hood
    page.wait_for_selector("#bench-inspector .bench-given-note")
    assert "shape changed" in page.text_content("#bench-inspector .bench-given-note")
    # back to two ends: exact, both the one radius
    page.select_option(sw, "ends")
    hood = _entry(_wait_file(f, lambda t: "radius_start" in t), "curve", "hood")
    assert hood["radius_start"] == hood["radius_end"] == pytest.approx(0.25) and "radius" not in hood


def test_a_bar_given_both_ways_shows_every_key_and_no_switch(make_bench_page):
    def before(folder):
        f = folder / "bounce_bar.toml"
        f.write_text(f.read_text().replace('b = [0.25, 0.15, -0.058]',
                                           'b = [0.25, 0.15, -0.058]\ncenter = [0.25, 0.0, -0.058]\naxis = [0.0, 1.0, 0.0]\nlength = 0.3'))
    page = make_bench_page(before)
    _shaft_top(page, "bar.kicker")
    for k in ("a", "b", "center", "axis", "length"):
        assert _field(page, f"bar.kicker.{k}"), k
    assert not page.query_selector("#bench-inspector select[data-switch='bar.kicker.placement']")


def test_given_by_chosen_twice_at_once_is_one_edit(make_bench_page, tmp_path):
    """Two change events of the Given-by list about 0 ms apart (Chromium can fire one on a redraw) send one edit, not
    a second one refused as stale."""
    page = make_bench_page()
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    _shaft_top(page, "bar.kicker")
    page.wait_for_function("__scrimmageBench.idea && __scrimmageBench.idea.version === __scrimmageBench.state.version")
    v = page.evaluate("__scrimmageBench.state.version")
    page.evaluate("""() => { const s = document.querySelector("#bench-inspector select[data-switch='bar.kicker.placement']");
        s.value = "center"; s.dispatchEvent(new Event("change")); s.dispatchEvent(new Event("change")); }""")
    _wait_file(f, lambda t: "length" in t)
    page.wait_for_function("__scrimmageBench.idea && __scrimmageBench.idea.version === __scrimmageBench.state.version")
    page.wait_for_timeout(300)
    assert page.evaluate("__scrimmageBench.state.version") == v + 1
    assert page.evaluate("__scrimmageBench.bench.errors.list") == []
    assert not page.query_selector(".notice.warn, .notice-warn")


@pytest.mark.parametrize("key, value, select", [("wheel.top.tread", "60A", "wheel.top"),
                                                ("shaft.top.control", "voltage", "shaft.top"),
                                                ("bar.kicker.placement", "center", "bar.kicker")])
def test_a_choice_not_sent_can_be_chosen_again(make_bench_page, key, value, select):
    """A choice whose edit wasn't sent (made for an idea that has left the stage: nothing redraws) doesn't block the
    same choice made again."""
    page = make_bench_page()
    _shaft_top(page, select)
    page.wait_for_function("__scrimmageBench.idea && __scrimmageBench.idea.version === __scrimmageBench.state.version")
    v = page.evaluate("__scrimmageBench.state.version")
    sel = f"#bench-inspector select[data-key='{key}'], #bench-inspector select[data-switch='{key}']"
    choose = """([sel, value, file]) => { const s = document.querySelector(sel); const real = s.dataset.file;
        if (file) s.dataset.file = file; s.value = value; s.dispatchEvent(new Event("change"));
        return real; }"""
    real = page.evaluate(choose, [sel, value, "pinch_car.toml"])
    page.wait_for_timeout(300)
    assert page.evaluate("__scrimmageBench.state.version") == v
    page.evaluate("([sel, real]) => { const s = document.querySelector(sel); s.dataset.file = real; s.value = ''; }", [sel, real])
    page.evaluate(choose, [sel, value, None])
    page.wait_for_function("(v) => __scrimmageBench.state.version === v + 1", arg=v)


def test_a_send_that_throws_doesnt_block_the_same_value(make_bench_page):
    """sendOnce: a send that throws lets go of its guard, so the same value can be sent again."""
    page = make_bench_page()
    got = page.evaluate("""async () => {
        const m = await import(new URL("bench_fields.js", document.baseURI).href);
        const el = document.createElement("select");
        let threw = false;
        try { await m.sendOnce(el, "voltage", async () => { throw new Error("boom"); }); } catch { threw = true; }
        let sent = false;
        await m.sendOnce(el, "voltage", async () => { sent = true; return true; });
        return [threw, sent];
    }""")
    assert got == [True, True]


@pytest.mark.parametrize("group", [None, "Nowhere"])
def test_a_given_by_row_outside_the_listed_groups_is_still_drawn(make_bench_page, group):
    """A Given-by switch whose first key has no group, or one the section doesn't list, is drawn with the keys that
    have none (before the groups), not dropped."""
    page = make_bench_page()
    _shaft_top(page, "bar.kicker")
    page.evaluate("""(g) => { const f = __scrimmageBench.bench.fields.fields; f['bar.a'].group = g; f['bar.b'].group = g;
        __scrimmageBench.select('bar.kicker'); }""", group)
    sw = "#bench-inspector select[data-switch='bar.kicker.placement']"
    page.wait_for_selector(sw)
    assert page.evaluate("(s) => !document.querySelector(s).closest('.bench-fgroup')", sw)
    assert _field(page, "bar.kicker.a") and _field(page, "bar.kicker.b")


def test_a_range_preset_offers_only_its_own_kind_and_shape(make_bench_page):
    def before(folder):
        f = folder / "bounce_bar.toml"
        f.write_text(f.read_text().replace('preset = "2026-fuel"', 'preset = "2024-note"'))
    page = make_bench_page(before)
    _shaft_top(page, "piece")
    opts = "(s) => [...document.querySelector(s).options].map(o => o.value)"
    assert page.evaluate(opts, "#bench-inspector select[data-key='piece.kind']") == ["", "rigid"]
    assert page.evaluate(opts, "#bench-inspector select[data-key='piece.shape']") == ["", "ring"]


def test_typing_in_the_inspector_over_an_outside_edit_is_refused(make_bench_page, tmp_path, units):
    units("metric")   # in meters and mm; test_a_length_shows_in_the_units_... has both systems
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    _open_editor(page)
    page.evaluate("__scrimmageBench.select('plate.feeder')")
    box = "#bench-inspector input[data-key='plate.feeder.center#0']"
    page.wait_for_selector(box)
    page.click(box)
    page.keyboard.press("Control+a")
    page.keyboard.type("-0.3")                   # typed, not committed
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    v = page.evaluate("__scrimmageBench.state.version")
    f.write_text(f.read_text().replace("spring = 3000.0", "spring = 5000.0"))   # the agent changes the idea meanwhile
    page.wait_for_function("(v) => __scrimmageBench.state.version > v && __scrimmageBench.idea.merged.bar[0].spring === 5000",
                           arg=v)
    page.wait_for_timeout(300)
    assert page.input_value(box) == "-0.3"       # the half-typed text survives the redraw
    assert page.evaluate("document.activeElement.dataset.key") == "plate.feeder.center#0"
    page.keyboard.press("Enter")
    page.wait_for_selector("#notices .notice:has-text(\"your edit to plate.feeder.center wasn't saved\")")
    page.wait_for_function("(s) => document.querySelector(s).value === '-220'", arg=box)   # mm
    text = f.read_text()
    assert "spring = 5000.0" in text and "center = [-0.22, 0.0, -0.08]" in text


def _png(path: Path, w: int, color=(30, 160, 60)) -> None:
    from PIL import Image
    Image.new("RGB", (w, 20), color).save(path)


def test_agent_sweep_and_compare_show_on_stage(make_bench_page, tmp_path):
    """A sweep or compare made by the agent (or the CLI) shows on the stage with its chart, its table and its
    UNCALIBRATED line; each idea keeps its own run, shown when it is clicked; a reload keeps it all."""
    def before(folder):
        out = _fake_results(folder, "bounce_bar", "bounce bar (Priya)", ["3 of 3 got out through `goal`"])
        session.log_event(folder, "run", [folder / "bounce_bar.toml"], out, "agent", True)
    page = make_bench_page(before)
    folder = tmp_path / "kickoff"
    _on_stage(page, "bounce bar")
    page.wait_for_function("document.querySelector('#bench-picture').naturalWidth === 40")
    # the agent sweeps into the run's own results folder (bench_sweep's default)
    out = folder / "bounce_bar-results"
    (out / "results.csv").write_text("bar.kicker.spring,out,out_other,jammed,exit_speed,peak_load_n\n"
                                     "2000,3,0,0,7.5,40\n4000,2,0,1,6.25,52\n")
    _png(out / "line-exit_speed-vs-bar.kicker.spring.png", 60)
    session.log_event(folder, "sweep", [folder / "bounce_bar.toml"], out, "agent", True)
    _on_stage(page, "bounce bar, swept", timeout=5000)
    page.wait_for_function("document.querySelector('#bench-picture').naturalWidth === 60")   # the chart, not the run
    assert page.query_selector_all("#bench-headlines li") == []   # never the run's headlines
    assert page.is_visible("#bench-table")
    # the swept key's values follow the Units setting too, as From and To do (cleanup A4): 2000 N/m is 11.42 lbf/in
    assert page.text_content("#bench-table th") == "bar.kicker.spring (lbf/in)"
    assert len(page.query_selector_all("#bench-table tbody tr")) == 2
    # the CSV is SI; the table is in the Units setting (Imperial): 7.5 m/s is 24.61 ft/s, 40 N is 8.992 lbf
    assert "exit speed (ft/s)" in page.text_content("#bench-table thead")
    assert "peak load (lbf)" in page.text_content("#bench-table thead")
    first = page.eval_on_selector_all("#bench-table tbody tr:first-child td", "ts => ts.map(t => t.textContent)")
    assert first == ["11.42", "3", "0", "24.61", "8.992"]
    page_units(page, "metric")
    page.wait_for_function("document.querySelector('#bench-table thead').textContent.includes('exit speed (m/s)')")
    first = page.eval_on_selector_all("#bench-table tbody tr:first-child td", "ts => ts.map(t => t.textContent)")
    assert first == ["2000", "3", "0", "7.5", "40"]
    assert page.text_content("#bench-table th") == "bar.kicker.spring (N/m)"
    assert page.text_content("#bench-uncalibrated").startswith("UNCALIBRATED")
    page.wait_for_timeout(1200)   # the "... ago" line is kept current: it still names the sweep
    assert re.search(r"the agent swept this .*ago", page.text_content("#bench-changed"))
    assert not page.is_visible("#bench-gif")
    # the agent compares two ideas: one picture and a table, side by side
    cmp = folder / "compare-results"
    cmp.mkdir()
    (cmp / "compare.csv").write_text("idea,out,jammed,exit_speed\nbounce bar,3,0,9.5\npinch car,2,1,6\n")
    _png(cmp / "compare.png", 80)
    session.log_event(folder, "compare", [folder / "bounce_bar.toml", folder / "pinch_car.toml"], cmp, "agent", True)
    _on_stage(page, "Comparing bounce bar and pinch car", timeout=5000)
    page.wait_for_function("document.querySelector('#bench-picture').naturalWidth === 80")
    rows = page.eval_on_selector_all("#bench-table tbody tr", "rs => rs.map(r => r.cells[0].textContent)")
    assert rows == ["bounce bar", "pinch car"]
    assert page.is_visible("#bench-uncalibrated")
    assert page.text_content("#bench-author") == "Priya and Maya"
    # Run, Edit shape and Change it act on one idea: while a compare is on stage they say which, on the buttons
    assert page.text_content("#bench-run").strip() == "Run bounce bar"
    assert page.text_content("#bench-change-run").strip() == "Run bounce bar"
    assert page.text_content("#bench-change-title").strip() == "Change it: bounce bar"
    # every idea is in the strip; bounce bar has a sweep, so its card opens its list, whose first row is the idea's
    # own run, its headlines kept through the compare
    page.click("#bench-strip [data-file='bounce_bar.toml']")
    page.click("#bench-strip-list .bench-list-row >> nth=0")
    _on_stage(page, "bounce bar")
    assert page.text_content("#bench-run").strip() == "Run"
    assert page.text_content("#bench-change-title").strip() == "Change it"
    page.wait_for_function("document.querySelector('#bench-headlines').textContent.includes('3 of 3 got out')")
    page.wait_for_function("document.querySelector('#bench-picture').naturalWidth === 40")
    assert not page.is_visible("#bench-table")
    assert page.is_visible("#bench-uncalibrated")
    # the Compares card's list puts it back
    page.click("#bench-strip [data-result='compares']")
    page.click("#bench-strip-list .bench-list-row >> nth=0")
    _on_stage(page, "Comparing bounce bar and pinch car")
    # a reload shows it too (the server says it is on stage)
    page.reload()
    page.wait_for_function("window.__scrimmageBench && __scrimmageBench.state && __scrimmageBench.shown")
    _on_stage(page, "Comparing bounce bar and pinch car", timeout=5000)
    page.wait_for_function("document.querySelector('#bench-picture').naturalWidth === 80")
    # an edit moves the stage to that idea's own result
    f = folder / "pinch_car.toml"
    f.write_text(f.read_text().replace('idea = "', 'idea = "Now ', 1))
    _on_stage(page, "pinch car", timeout=5000)
    assert not page.is_visible("#bench-table")


def _fake_sweep_folder(out: Path, rows: str, width: int) -> Path:
    """A sweep's results folder: results.csv (the given rows of bar.kicker.spring, out, jammed, exit_speed) and its
    chart, `width` pixels wide so the test can tell which one the stage shows."""
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.csv").write_text("bar.kicker.spring,out,jammed,exit_speed\n" + rows)
    _png(out / "line-exit_speed-vs-bar.kicker.spring.png", width)
    return out


def _cards(page) -> list[list]:
    """The strip's cards in order: [data-result (the Compares card) or data-file, aria-current]."""
    return page.eval_on_selector_all("#bench-strip .bench-card", "cs => cs.map(c => [c.dataset.result || c.dataset.file,"
                                     " c.getAttribute('aria-current')])")


def _rows(page) -> list[list]:
    """The open list's rows in order: [data-file (the idea's own row) or data-id, aria-current]."""
    return page.eval_on_selector_all("#bench-strip-list .bench-list-row", "rs => rs.map(r => [r.dataset.file || r.dataset.id,"
                                     " r.getAttribute('aria-current')])")


def _list_open(page, is_open=True):
    page.wait_for_function("(o) => !!document.querySelector('#bench-strip-list:not([hidden])') === o", arg=is_open)


def _two_sweeps(folder):
    old = _fake_sweep_folder(folder / "bounce_bar-sweep" / "20261228-100000", "2000,3,0,7.5\n", 60)
    session.log_event(folder, "sweep", [folder / "bounce_bar.toml"], old, "page", True)
    new = _fake_sweep_folder(folder / "bounce_bar-sweep" / "20261228-110000", "4000,2,1,6.25\n", 70)
    session.log_event(folder, "sweep", [folder / "bounce_bar.toml"], new, "agent", True)


def test_an_ideas_card_counts_its_sweeps_and_opens_a_list_of_them(make_bench_page):
    """One card per idea, none per sweep: an idea with kept sweeps says how many, and is marked current while one of
    them is on stage. Its card opens a list above it: the idea itself, then its sweeps, newest first, the one on stage
    marked; choosing an older sweep shows its own numbers and closes the list, the card still marked."""
    page = make_bench_page(_two_sweeps)
    _on_stage(page, "bounce bar, swept", timeout=5000)
    page_units(page, "metric")
    page.wait_for_function("document.querySelector('#bench-table tbody td')?.textContent === '4000'")
    cards = _cards(page)
    assert sorted(c[0] for c in cards) == ["bounce_bar.toml", "pinch_car.toml"], cards   # no per-sweep cards
    assert dict(cards)["bounce_bar.toml"] == "true" and dict(cards)["pinch_car.toml"] is None
    card = "#bench-strip [data-file='bounce_bar.toml']"
    assert "2 sweeps" in page.text_content(card)
    assert "sweep" not in page.text_content("#bench-strip [data-file='pinch_car.toml']")
    assert page.get_attribute(card, "aria-expanded") == "false"
    page.click(card)
    _list_open(page)
    assert page.get_attribute(card, "aria-expanded") == "true"
    rows = _rows(page)
    assert rows[0] == ["bounce_bar.toml", None] and [r[1] for r in rows[1:]] == ["true", None], rows
    assert int(rows[1][0]) > int(rows[2][0])   # newest first
    texts = page.eval_on_selector_all("#bench-strip-list .bench-list-row", "rs => rs.map(r => r.textContent)")
    assert "bounce bar" in texts[0] and all("bar.kicker.spring" in x for x in texts[1:]), texts
    # above the card, on screen
    # both read in one go: a thumbnail arriving redraws the cards, and a handle to the old card has no box
    lb, cb = page.evaluate("(c) => ['#bench-strip-list', c].map(s => document.querySelector(s).getBoundingClientRect().toJSON())",
                           card)
    assert lb["y"] + lb["height"] <= cb["y"] + 1 and lb["y"] >= 0 and lb["x"] >= 0 and lb["x"] + lb["width"] <= 1400, (lb, cb)
    # the older sweep: its own chart and numbers; the list closes, focus back on the card, the card still current
    page.click("#bench-strip-list .bench-list-row >> nth=2")
    page.wait_for_function("document.querySelector('#bench-table tbody td')?.textContent === '2000'")
    page.wait_for_function("document.querySelector('#bench-picture').naturalWidth === 60")
    _list_open(page, False)
    assert page.evaluate("document.activeElement.dataset.file") == "bounce_bar.toml"
    assert dict(_cards(page))["bounce_bar.toml"] == "true"
    page.click(card)
    _list_open(page)
    assert [r[1] for r in _rows(page)] == [None, None, "true"]
    # the idea's own row: its latest run on stage, as the card did before
    page.click("#bench-strip-list .bench-list-row >> nth=0")
    _on_stage(page, "bounce bar")
    _list_open(page, False)
    assert dict(_cards(page))["bounce_bar.toml"] == "true"
    page.click(card)
    _list_open(page)
    assert [r[1] for r in _rows(page)] == ["true", None, None]


def test_an_idea_without_sweeps_goes_on_stage_in_one_click(make_bench_page):
    page = make_bench_page(_two_sweeps)
    _on_stage(page, "bounce bar, swept", timeout=5000)
    card = "#bench-strip [data-file='pinch_car.toml']"
    assert page.get_attribute(card, "aria-expanded") is None
    page.click(card)
    _on_stage(page, "pinch car")
    assert not page.is_visible("#bench-strip-list")
    assert dict(_cards(page)) == {"bounce_bar.toml": None, "pinch_car.toml": "true"}


def test_the_list_closes_on_escape_outside_or_its_card_and_works_from_the_keyboard(make_bench_page):
    page = make_bench_page(_two_sweeps)
    _on_stage(page, "bounce bar, swept", timeout=5000)
    page_units(page, "metric")
    card = "#bench-strip [data-file='bounce_bar.toml']"
    focused = "document.activeElement.dataset.file || document.activeElement.dataset.id || ''"
    page.click(card)
    _list_open(page)
    assert page.evaluate("document.activeElement.closest('#bench-strip-list') !== null")   # focus moves into the list
    page.keyboard.press("Escape")
    _list_open(page, False)
    assert page.evaluate(focused) == "bounce_bar.toml"
    page.click(card)
    _list_open(page)
    page.click("#bench-author")   # outside
    _list_open(page, False)
    page.click(card)
    _list_open(page)
    page.click(card)            # the card again
    _list_open(page, False)
    # the keyboard: Enter opens it on the row on stage, the arrows move, Enter chooses
    page.focus(card)
    page.keyboard.press("Enter")
    _list_open(page)
    on = _rows(page)[1][0]
    assert page.evaluate(focused) == on
    page.keyboard.press("ArrowDown")
    older = _rows(page)[2][0]
    assert page.evaluate(focused) == older
    page.keyboard.press("ArrowUp")
    page.keyboard.press("ArrowUp")
    assert page.evaluate(focused) == "bounce_bar.toml"
    page.keyboard.press("End")
    assert page.evaluate(focused) == older
    page.keyboard.press("Enter")
    page.wait_for_function("document.querySelector('#bench-table tbody td')?.textContent === '2000'")
    _list_open(page, False)
    assert page.evaluate(focused) == "bounce_bar.toml"


def test_the_compares_card_lists_the_kept_compares(make_bench_page):
    """Compares, which span several ideas, have one card of their own at the front: "Compares · N", marked current
    while one is on stage, opening the list of them, newest first."""
    def before(folder):
        for n, (rows, w) in enumerate([("bounce bar,3,0,9.5\npinch car,2,1,6\n", 80),
                                       ("bounce bar,1,0,4\npinch car,3,0,8\n", 90)]):
            out = folder / "compare-results" / f"20261228-1{n}0000"
            out.mkdir(parents=True)
            (out / "compare.csv").write_text("idea,out,jammed,exit_speed\n" + rows)
            _png(out / "compare.png", w)
            session.log_event(folder, "compare", [folder / "bounce_bar.toml", folder / "pinch_car.toml"], out, "agent", True)
    page = make_bench_page(before)
    _on_stage(page, "Comparing bounce bar and pinch car", timeout=5000)
    page.wait_for_function("document.querySelector('#bench-picture').naturalWidth === 90")
    cards = _cards(page)
    assert cards[0] == ["compares", "true"] and len(cards) == 3, cards
    assert "Compares · 2" in page.text_content("#bench-strip [data-result='compares']")
    page.click("#bench-strip [data-result='compares']")
    _list_open(page)
    rows = _rows(page)
    assert [r[1] for r in rows] == ["true", None] and int(rows[0][0]) > int(rows[1][0]), rows
    assert all("bounce bar" in x and "pinch car" in x
               for x in page.eval_on_selector_all("#bench-strip-list .bench-list-row", "rs => rs.map(r => r.textContent)"))
    page.click("#bench-strip-list .bench-list-row >> nth=1")
    page.wait_for_function("document.querySelector('#bench-picture').naturalWidth === 80")
    _list_open(page, False)
    assert _cards(page)[0] == ["compares", "true"]
    page.click("#bench-strip [data-file='pinch_car.toml']")   # an idea: the Compares card is no longer current
    _on_stage(page, "pinch car")
    assert _cards(page)[0] == ["compares", None]


def test_remove_asks_then_deletes_a_sweep_and_its_folder(make_bench_page, tmp_path):
    """The × on a sweep's row asks first; then its folder is deleted and it leaves the list and the count. The idea's
    own row has none. Removing the sweep on stage puts the idea itself there."""
    page = make_bench_page(_two_sweeps)
    folder = tmp_path / "kickoff"
    _on_stage(page, "bounce bar, swept", timeout=5000)
    card = "#bench-strip [data-file='bounce_bar.toml']"
    page.click(card)
    _list_open(page)
    items = page.eval_on_selector_all("#bench-strip-list .bench-list-item",
                                      "is => is.map(i => !!i.querySelector('.bench-list-remove'))")
    assert items == [False, True, True]
    assert page.get_attribute("#bench-strip-list .bench-list-remove >> nth=0", "aria-label") == "Remove this sweep"
    # the older one: asked, cancelled, nothing gone
    page.click("#bench-strip-list .bench-list-remove >> nth=1")
    page.wait_for_selector("#bench-remove-dialog[open]")
    text = page.text_content("#bench-remove-dialog")
    assert "Remove this sweep?" in text and "Its results are deleted." in text
    page.click("#bench-remove-dialog [data-close]")
    assert (folder / "bounce_bar-sweep" / "20261228-100000").is_dir()
    page.click(card)
    page.click("#bench-strip-list .bench-list-remove >> nth=1")
    page.click("#bench-remove-go")
    page.wait_for_function("(c) => document.querySelector(c).textContent.includes('1 sweep')", arg=card)
    assert not (folder / "bounce_bar-sweep" / "20261228-100000").exists()
    assert (folder / "bounce_bar-sweep" / "20261228-110000").is_dir()
    assert "1 sweeps" not in page.text_content(card)
    # the one on stage: the idea itself takes the stage, and the card no longer counts sweeps
    page.click(card)
    _list_open(page)
    assert len(_rows(page)) == 2
    page.click("#bench-strip-list .bench-list-remove >> nth=0")
    page.click("#bench-remove-go")
    _on_stage(page, "bounce bar", timeout=5000)
    page.wait_for_function("(c) => !document.querySelector(c).textContent.includes('sweep')", arg=card)
    assert not (folder / "bounce_bar-sweep" / "20261228-110000").exists()
    assert dict(_cards(page))["bounce_bar.toml"] == "true"


def test_redo_fills_the_sweep_dialog_and_the_new_run_takes_its_place(make_bench_page, tmp_path):
    """Redo… opens the Sweep dialog with the sweep's number, first and last values and steps; with new numbers its run
    replaces that sweep: the count stays, the old folder goes, its row shows the new numbers."""
    def before(folder):
        old = _fake_sweep_folder(folder / "bounce_bar-sweep" / "20261228-100000", "2000,3,0,7.5\n3000,3,0,7\n4000,2,1,6.25\n", 60)
        session.log_event(folder, "sweep", [folder / "bounce_bar.toml"], old, "page", True)
        other = _fake_sweep_folder(folder / "bounce_bar-sweep" / "20261228-110000", "1,3,0,7.5\n", 70)
        session.log_event(folder, "sweep", [folder / "bounce_bar.toml"], other, "page", True)
    page = make_bench_page(before)
    folder = tmp_path / "kickoff"
    page_units(page, "metric")
    _on_stage(page, "bounce bar, swept", timeout=5000)
    card = "#bench-strip [data-file='bounce_bar.toml']"
    page.click(card)
    _list_open(page)
    page.click("#bench-strip-list .bench-list-redo >> nth=1")   # the older sweep (spring 2000 to 4000, 3 steps)
    page.wait_for_selector("#bench-sweep-dialog[open]")
    assert page.input_value("#bench-sweep-key") == "bar.kicker.spring"
    assert [page.input_value(f"#bench-sweep-{x}") for x in ("from", "to", "steps")] == ["2000", "4000", "3"]
    assert page.text_content("#bench-sweep-go").strip() == "Redo"
    page.fill("#bench-sweep-from", "1000")
    page.fill("#bench-sweep-to", "3000")
    page.click("#bench-sweep-go")
    page.wait_for_function("document.querySelector('#bench-table tbody td')?.textContent === '1000'", timeout=90000)
    assert len(page.query_selector_all("#bench-table tbody tr")) == 3
    page.wait_for_function("() => !document.querySelector('#bench-sweep-dialog').open")
    assert "2 sweeps" in page.text_content(card)
    assert not (folder / "bounce_bar-sweep" / "20261228-100000").exists()
    assert (folder / "bounce_bar-sweep" / "20261228-110000").is_dir()
    page.click(card)
    _list_open(page)
    rows = _rows(page)
    assert len(rows) == 3 and rows[1][1] == "true"   # the redone sweep, newest now, on stage
    # the plain Sweep button is a new sweep again, not a redo
    page.keyboard.press("Escape")
    page.click("#bench-sweep")
    page.wait_for_selector("#bench-sweep-dialog[open]")
    assert page.text_content("#bench-sweep-go").strip() == "Sweep"

def test_a_result_without_table_rows_names_its_folder_from_the_session(make_bench_page):
    """A sweep with no rows to show says where its numbers are, as the session folder sees the folder: a page
    sweep's dated folder alone wouldn't say which idea it is."""
    def before(folder):
        out = _fake_sweep_folder(folder / "bounce_bar-sweep" / "20261228-100000", "", 60)
        session.log_event(folder, "sweep", [folder / "bounce_bar.toml"], out, "page", True)
    page = make_bench_page(before)
    _on_stage(page, "bounce bar, swept", timeout=5000)
    page.wait_for_function("document.querySelector('#bench-headlines').textContent.includes('Its numbers are in')")
    note = page.text_content("#bench-headlines")
    assert re.search(r"Its numbers are in bounce_bar-sweep[/\\]20261228-100000\.", note), note

def test_the_strip_scrolls_sideways_with_a_visible_scrollbar_and_the_wheel(make_bench_page, tmp_path):
    """More cards than fit: the strip has a scrollbar with room under the cards, the mouse wheel over it scrolls it
    sideways, and a new result going on stage scrolls its card back into view."""
    def before(folder):
        for n in range(14):
            text = (folder / "pinch_car.toml").read_text().replace('name = "pinch car"', f'name = "pinch {n}"')
            (folder / f"pinch_{n:02d}.toml").write_text(text)
    page = make_bench_page(before)
    folder = tmp_path / "kickoff"
    page.wait_for_function("document.querySelectorAll('#bench-strip .bench-card').length === 16")
    strip = page.query_selector("#bench-strip")
    css = page.evaluate("(() => { const s = getComputedStyle(document.querySelector('#bench-strip'));"
                        " return [s.overflowX, s.scrollbarWidth, parseFloat(s.paddingBottom)]; })()")
    assert css[0] in ("auto", "scroll") and css[1] != "none" and css[2] >= 6, css
    assert page.evaluate("(() => { const s = document.querySelector('#bench-strip'); return s.scrollWidth > s.clientWidth; })()")
    box = strip.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.wheel(0, 400)   # an up-and-down wheel: sideways here
    page.wait_for_function("document.querySelector('#bench-strip').scrollLeft > 100")
    page.mouse.wheel(0, 5000)
    page.wait_for_function("(() => { const s = document.querySelector('#bench-strip');"
                           " return s.scrollLeft + s.clientWidth >= s.scrollWidth - 1; })()")
    # a sweep goes on stage: its idea's card, now current, is scrolled into view
    out = _fake_sweep_folder(folder / "pinch_00-sweep" / "20261228-110000", "4000,2,1,6.25\n", 70)
    session.log_event(folder, "sweep", [folder / "pinch_00.toml"], out, "agent", True)
    _on_stage(page, "pinch 0, swept", timeout=5000)
    assert dict(_cards(page))["pinch_00.toml"] == "true"
    page.wait_for_function("(() => { const s = document.querySelector('#bench-strip').getBoundingClientRect();"
                           " const c = document.querySelector(\"#bench-strip [data-file='pinch_00.toml']\").getBoundingClientRect();"
                           " return c.left >= s.left && c.right <= s.right; })()")

def _two_reads(page, folder, then):
    """Two idea reads on their way at once, held: the poll's (the talked-about list changed, which bumps the state
    without changing the idea; the poll waits on its read) and, after `then()` (an edit, whose refresh reads again),
    the edit's. Returns (the poll's route, its answer as the idea was before `then`, the edit's route)."""
    import json
    held = []
    page.route("**/api/bench/idea*", lambda r: held.append(r))
    v = page.evaluate("__scrimmageBench.state.version")
    (folder / ".scrimmage-bench").mkdir(exist_ok=True)
    (folder / ".scrimmage-bench" / "focus.json").write_text(json.dumps({"bounce_bar.toml": ["bar.kicker.spring"]}))
    page.wait_for_function("(v) => __scrimmageBench.state.version > v", arg=v)
    for _ in range(40):   # in page calls, so the handler runs
        if held:
            break
        page.wait_for_timeout(100)
    assert len(held) == 1
    older = held.pop()
    old_answer = older.fetch()
    then()
    for _ in range(40):
        if held:
            break
        page.wait_for_timeout(100)
    assert len(held) == 1
    return older, old_answer, held.pop()


def test_an_older_read_drawn_stamps_its_own_version(make_bench_page, tmp_path, units):
    """A read answered while a newer one is still on its way is drawn, and its boxes carry the version it is of, not
    the newer state's: a value typed in them over an outside change they don't show is refused as stale."""
    units("metric")
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    folder = tmp_path / "kickoff"
    f = folder / "bounce_bar.toml"
    page.click("#bench-showall")
    box = "#bench-all input[data-key='bar.kicker.spring']"
    page.wait_for_selector(box)

    def outside_then_edit():
        f.write_text(f.read_text().replace("spring = 3000.0", "spring = 5000.0"))   # the page's poll waits on its read
        page.wait_for_timeout(600)   # the session's folder poll has it
        page.fill("#bench-all input[data-key='bar.kicker.diameter']", "30")   # refused (stale): its refresh reads
        page.press("#bench-all input[data-key='bar.kicker.diameter']", "Enter")
    older, old_answer, newer = _two_reads(page, folder, outside_then_edit)
    drawn = old_answer.json()["version"]
    older.fulfill(response=old_answer)
    page.wait_for_function("(v) => __scrimmageBench.idea && __scrimmageBench.idea.version === v", arg=drawn)
    assert drawn < page.evaluate("__scrimmageBench.state.version")
    assert page.evaluate("__scrimmageBench.idea.merged.bar[0].spring") == 3000
    # the redraw stamps the boxes it draws from that read with its version
    page.wait_for_function("([s, v]) => document.querySelector(s).dataset.version === String(v)", arg=[box, drawn])
    posts = []
    page.on("response", lambda r: posts.append(r.json()) if r.url.endswith("/api/bench/edit") else None)
    page.fill(box, "4500")
    page.press(box, "Enter")
    page.wait_for_timeout(200)
    newer.continue_()
    page.wait_for_function("__scrimmageBench.idea.merged.bar[0].spring === 5000")
    page.wait_for_timeout(300)
    assert posts and not any(p.get("ok") for p in posts), posts   # the 4500 was refused as stale
    assert "spring = 5000.0" in f.read_text()
    page.unroute("**/api/bench/idea*")


def test_an_older_read_answered_after_a_newer_one_is_dropped(make_bench_page, tmp_path, units):
    """Reads answered out of order: the newer is drawn, the older that comes after it is not."""
    units("metric")
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    folder = tmp_path / "kickoff"
    box = "#bench-all input[data-key='bar.kicker.spring']"
    page.click("#bench-showall")
    page.wait_for_selector(box)

    def edit():
        page.fill(box, "4000")
        page.press(box, "Enter")
    older, old_answer, newer = _two_reads(page, folder, edit)
    newer.continue_()
    page.wait_for_function("__scrimmageBench.idea.merged.bar[0].spring === 4000")
    drawn = page.evaluate("__scrimmageBench.idea.version")
    older.fulfill(response=old_answer)   # the idea before the edit
    page.wait_for_timeout(500)
    assert page.evaluate("__scrimmageBench.idea.merged.bar[0].spring") == 4000
    assert page.evaluate("__scrimmageBench.idea.version") == drawn
    assert page.input_value(box) == "4000"
    page.unroute("**/api/bench/idea*")


def test_a_units_change_keeps_a_bench_box_whole_text_selected(make_bench_page, tmp_path, units):
    """A Bench box's whole number selected, then Units changes (the redraw shows it converted, longer: 1 in is
    25.4 mm): all of the new number is still selected, so what is typed replaces it and is saved in the new unit."""
    units("imperial")
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    f = tmp_path / "kickoff" / "bounce_bar.toml"
    box = "#bench-all input[data-key='bar.kicker.diameter']"
    page.click("#bench-showall")
    page.wait_for_selector(box)
    assert page.input_value(box) == "1"
    page.click(box, click_count=3)
    page_units(page, "metric")
    page.wait_for_function("(s) => document.querySelector(s).value === '25.4'", arg=box)
    assert page.evaluate("document.activeElement.dataset.key") == "bar.kicker.diameter"
    assert page.evaluate("(e => [e.selectionStart, e.selectionEnd])(document.activeElement)") == [0, 4]
    page.keyboard.type("30")
    page.keyboard.press("Enter")
    text = _wait_file(f, lambda t: _entry(t, "bar", "kicker")["diameter"] == pytest.approx(0.03))
    assert _entry(text, "bar", "kicker")["diameter"] == pytest.approx(0.03)


HOODED_ON_PAGE = ("window.__scrimmageBench && __scrimmageBench.state"
                  " && __scrimmageBench.state.ideas.some((i) => i.file === 'hooded.toml')")


def _shooters_in_recent(tmp_path, monkeypatch) -> Path:
    """An idea session of shooters (hooded.toml) opened before, so Recent lists it."""
    from scrimmage.assembler import recent
    monkeypatch.setenv("SCRIMMAGE_RECENT", str(tmp_path / "recent.json"))
    shooters = tmp_path / "shooters"
    shooters.mkdir()
    shutil.copy(REPO / "examples" / "bench" / "hooded.toml", shooters / "hooded.toml")
    recent.remember(shooters, "session")
    return shooters


def _open_from_recent(page, folder: Path, ready: str) -> None:
    """Click `folder` in the open Recent menu, then wait for `ready` on the page the switch reloads into. The old
    page is marked first: its own poll can show the new session before it reloads, and a test that ended then had
    its teardown close the browser in the middle of the reload (test_a_switch_from_recent_ends_on_the_reloaded_page)."""
    page.evaluate("window.__beforeSwitch = true")
    page.click(f"#recent-menu [data-recent={json.dumps(str(folder.resolve()))}]")   # a Windows path's \\ quoted
    page.wait_for_function(f"!window.__beforeSwitch && document.readyState === 'complete' && ({ready})")


def test_recent_switches_to_another_session_from_the_bench(make_bench_page, tmp_path, monkeypatch):
    """Back to a previous set of ideas (the shooters after the intakes) without the start page: Recent in the top
    bar lists what was opened lately, each with its kind, but the one that is open; a click opens it."""
    shooters = _shooters_in_recent(tmp_path, monkeypatch)
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    page.click("#recent-btn")
    page.wait_for_selector("#recent-menu [data-recent]")
    items = page.eval_on_selector_all("#recent-menu [data-recent]", "xs => xs.map(x => x.textContent)")
    assert any("shooters" in x and "Idea session" in x for x in items), items
    assert not any(x.endswith("kickoff") or "kickoff in" in x for x in items), items   # not the one that is open
    _open_from_recent(page, shooters, HOODED_ON_PAGE)


def test_a_switch_from_recent_ends_on_the_reloaded_page(make_bench_page, tmp_path, monkeypatch):
    """The switch's wait ends on the page it reloads into, never on the old one. The old page's own poll can show
    the new session before the open's answer makes it reload (here the answer is held back 1 s, as a slow Windows
    runner can be): a test ending there had its teardown close the browser in the middle of that reload, and on
    Windows CI that hung the shard until the job's 45-minute timeout."""
    shooters = _shooters_in_recent(tmp_path, monkeypatch)
    page = make_bench_page()
    _on_stage(page, "bounce bar")

    def answer_late(route):
        response = route.fetch()
        time.sleep(1.0)
        route.fulfill(response=response)
    page.route("**/api/app/open", answer_late)
    page.evaluate("window.__oldPage = true")
    page.click("#recent-btn")
    page.wait_for_selector("#recent-menu [data-recent]")
    _open_from_recent(page, shooters, HOODED_ON_PAGE)
    assert page.evaluate("window.__oldPage === undefined"), "the wait ended on the page from before the switch"


def test_run_it_in_the_shape_editor_goes_back_to_the_stage_and_runs(make_bench_page):
    """Edit the shape, then see what it does in one click: Run it closes the editor and runs the idea on the stage."""
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    page.wait_for_selector("#bench-edit:not([disabled])")
    page.click("#bench-edit")
    page.wait_for_selector("#bench-editor:not([hidden])")
    page.click("#bench-edit-run")
    page.wait_for_selector("#bench-stage:not([hidden])")
    assert not page.is_visible("#bench-editor")
    page.wait_for_selector("#bench-running:not([hidden])")


def test_show_all_has_a_filter_for_its_many_numbers(make_bench_page):
    """Show all lists every key of every entry (dozens): typing part of a name or its help keeps only those, and
    an entry with none left is hidden."""
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    page.click("#bench-showall")
    page.wait_for_selector("#bench-all input[data-key='bar.kicker.spring']")
    every = page.eval_on_selector_all("#bench-all [data-field]", "xs => xs.length")
    assert page.is_visible("#bench-all-filter")
    assert "inlet.feed" in page.eval_on_selector_all("#bench-all fieldset", "xs => xs.map(x => x.dataset.entry)")
    page.fill("#bench-all-filter", "diameter")
    page.wait_for_function("(n) => document.querySelectorAll('#bench-all [data-field]').length < n", arg=every)
    fields = page.eval_on_selector_all("#bench-all [data-field]", "xs => xs.map(x => x.dataset.field)")
    assert {"wheel.top.diameter", "wheel.bottom.diameter", "bar.kicker.diameter"} <= set(fields), fields
    assert "piece.size" in fields          # its help says diameter: help counts as much as the name
    assert not any(f.endswith(".spring") or f.endswith(".center") for f in fields), fields
    groups = page.eval_on_selector_all("#bench-all fieldset", "xs => xs.map(x => x.dataset.entry)")
    assert "bar.kicker" in groups and "inlet.feed" not in groups, groups       # an inlet has no diameter
    page.fill("#bench-all-filter", "zzz")
    page.wait_for_selector("#bench-all .bench-empty")
    page.fill("#bench-all-filter", "")
    page.wait_for_function("(n) => document.querySelectorAll('#bench-all [data-field]').length === n", arg=every)
    page.click("#bench-showall")                       # Hide all hides the filter too
    assert not page.is_visible("#bench-all-filter")


def test_new_idea_offers_ideas_from_other_recent_sessions(make_bench_page, tmp_path, monkeypatch):
    """Starting intakes after shooters: New idea also offers a copy of an idea in another recent session."""
    from scrimmage.assembler import recent
    monkeypatch.setenv("SCRIMMAGE_RECENT", str(tmp_path / "recent.json"))
    shooters = tmp_path / "shooters"
    shooters.mkdir()
    shutil.copy(REPO / "examples" / "bench" / "hooded.toml", shooters / "hooded.toml")
    recent.remember(shooters, "session")
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    page.click("#bench-new")
    value = f"copy:{(shooters / 'hooded.toml').resolve()}"
    page.wait_for_selector(f"#bench-new-from option[value={json.dumps(value)}]", state="attached")   # \\ quoted
    assert page.text_content(f"#bench-new-from option[value={json.dumps(value)}]") == "a copy of hooded"
    groups = page.eval_on_selector_all("#bench-new-from optgroup", "xs => xs.map(x => x.label)")
    assert groups == ["This session", "shooters", "Examples", "Hood shapes"], groups
    assert page.input_value("#bench-new-from") == "copy:bounce_bar.toml"     # the idea on stage stays picked
    page.select_option("#bench-new-from", value)
    page.fill("#bench-new-name", "Hood intake")
    page.click("#bench-new-go")
    _on_stage(page, "Hood intake")
    assert "[[curve]]" in (tmp_path / "kickoff" / "hood_intake.toml").read_text()


def test_sweep_names_its_numbers_as_show_all_does(make_bench_page):
    """The Sweep dialog's list says "wheel top: diameter", as Show all labels the field, not the file's dotted key;
    the help of the picked number shows under it."""
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    page.click("#bench-sweep")
    page.wait_for_selector("#bench-sweep-dialog[open]")
    opts = page.eval_on_selector_all("#bench-sweep-key option", "xs => xs.map(x => [x.value, x.textContent])")
    assert ["wheel.top.diameter", "wheel top: diameter"] in opts, opts
    assert ["shaft.top.target_rps", "shaft top: target_rps"] in opts, opts
    assert not any("." in text for _, text in opts if not text[0].isdigit()), opts
    page.select_option("#bench-sweep-key", "bar.kicker.spring")
    assert "N/m" in page.text_content("#bench-sweep-unit") or "spring" in page.text_content("#bench-sweep-unit")


def test_an_empty_session_offers_only_what_it_can_do(make_bench_page):
    """No ideas yet: no "by" line with no one after it, no Press Run while Run is greyed out, no picture buttons
    with nothing to show."""
    def empty(folder):
        for f in folder.glob("*.toml"):
            f.unlink()
    page = make_bench_page(before=empty, ready="__scrimmageBench.state.ideas.length === 0")
    page.wait_for_function("document.querySelector('#bench-name').textContent === 'No ideas yet'")
    assert page.is_disabled("#bench-run")
    assert not page.is_visible("#tab-bench .bench-by")
    assert "Run" not in page.text_content("#bench-nopicture")
    assert page.is_disabled("#bench-gif") and page.is_disabled("#bench-gallery")


def test_a_running_idea_does_not_also_say_not_run_yet(make_bench_page):
    """While the idea on stage runs, the stage says so and nothing else: no "Not run yet. Press Run", and Run is
    greyed out until it is done."""
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    page.click("#bench-run")
    page.wait_for_selector("#bench-running:not([hidden])")
    assert not page.is_visible("#bench-noresult")
    assert page.is_disabled("#bench-run") and page.is_disabled("#bench-change-run")


def test_the_header_names_the_editor(make_bench_page):
    """The header says what the page is: the scrimmage editor (the window's title, and `scrimmage edit`), not an old
    internal name."""
    page = make_bench_page()
    assert page.text_content("header .brand").split() == ["scrimmage", "editor"]


# -- Put on a robot… ------------------------------------------------------------------------------------------
def _tray_session(robot: str | None):
    """`before` for make_bench_page: the tray idea (on stage: the newest) in the session folder, and the kitbot's
    robot.toml in the folder's parent (`robot` "parent"), in the folder itself ("here"), or nowhere (None)."""
    def before(folder):
        import tomlkit
        from handoff_fixtures import TRAY_OUT
        from assembler_idea_fixtures import TRAY_EXTRA
        from range_fixtures import range_cfg
        (folder / "tray.toml").write_text(TRAY_OUT + TRAY_EXTRA, encoding="utf-8")
        if robot is not None:
            (folder if robot == "here" else folder.parent).joinpath("robot.toml").write_text(
                tomlkit.dumps(range_cfg()), encoding="utf-8")
    return before


def _put_and_add(page, folder: Path, robot: Path) -> dict:
    """Put on a robot… for the tray: the floor plate's question answered "The floor", then the Robot tab's Add,
    filled in for the idea, OKed. Returns the robot file's new idea part."""
    import tomllib
    _on_stage(page, "tray")
    assert page.is_enabled("#bench-put")
    page.click("#bench-put")
    page.wait_for_selector("#bench-put-dialog[open] #bench-put-robots input")
    names = page.eval_on_selector_all("#bench-put-robots label", "xs => xs.map(x => x.textContent)")
    assert len(names) == 1 and names[0].endswith("robot.toml"), names
    q = page.text_content("#bench-put-plates [data-plate='floor']")
    assert "floor" in q and "Is this the floor, a belt, or part of the idea?" in q, q
    v0 = page.evaluate("__scrimmageBench.state.version")
    page.check("#bench-put-plates [data-plate='floor'] input[value='floor']")
    page.wait_for_function(f"__scrimmageBench.state.version > {v0}")
    assert 'role = "floor"' in (folder / "tray.toml").read_text()
    with page.expect_navigation():
        page.click("#bench-put-go")
    page.wait_for_function("window.__scrimmage && __scrimmage.mode === 'robot' && __scrimmage.state")
    page.wait_for_selector("#add-dialog[open]")
    bench_path = page.inner_text("#add-source").removeprefix("Bench idea: ")
    assert "add_bench" not in page.evaluate("location.hash")   # read once: a reload doesn't add it again
    assert "token=" in page.evaluate("location.hash")
    page.click("#add-ok")
    page.wait_for_function("__scrimmage.state.parts.some(p => p.name === 'tray')")
    part = next(p for p in tomllib.loads(robot.read_text())["part"] if p.get("name") == "tray")
    assert part["bench"] == bench_path
    assert (robot.parent / part["bench"]).resolve() == (folder / "tray.toml").resolve()
    return part


def test_put_on_a_robot_asks_about_the_floor_then_adds_the_idea(make_bench_page, tmp_path):
    """Put on a robot…: the robot beside the session folder is listed, the plate the balls drop onto is asked
    about, and the answer is written; Open in the Robot tab lands in Add, filled in for the idea, whose bench path
    is relative to the robot."""
    page = make_bench_page(before=_tray_session("parent"), name="ideas")
    part = _put_and_add(page, tmp_path / "ideas", tmp_path / "robot.toml")
    assert part["bench"] == "ideas/tray.toml"


def test_put_on_a_robot_in_the_session_folder(make_bench_page, tmp_path):
    page = make_bench_page(before=_tray_session("here"), name="ideas")
    part = _put_and_add(page, tmp_path / "ideas", tmp_path / "ideas" / "robot.toml")
    assert part["bench"] == "tray.toml"


def test_put_on_a_robot_with_no_robot_offers_the_robot_chooser(make_bench_page):
    page = make_bench_page(before=_tray_session(None), name="ideas")
    _on_stage(page, "tray")
    page.click("#bench-put")
    page.wait_for_selector("#bench-put-dialog[open] #bench-put-none:not([hidden])")
    assert "No robot config" in page.text_content("#bench-put-none")
    assert page.is_hidden("#bench-put-go")
    page.click("#bench-put-start")
    page.wait_for_selector("#chooser-dialog[open] #chooser-new")
    assert page.inner_text("#chooser-title") == "Open a robot"
    assert not page.evaluate("document.querySelector('#bench-put-dialog').open")


def test_put_on_a_robot_a_belt_asks_for_its_shaft_and_pulley(make_bench_page, tmp_path):
    """A moving plate answered "A belt" takes the idea's shaft and a pulley diameter in the Units setting, and
    loses its surface_speed, in one edit; a diameter that isn't a length is refused in the dialog, nothing written."""
    import tomllib
    from test_bench_server import BELT0

    def before(folder):
        _tray_session("parent")(folder)
        (folder / "tray.toml").write_text((folder / "tray.toml").read_text() + BELT0)
    page = make_bench_page(before=before, name="ideas")
    _on_stage(page, "tray")
    page.click("#bench-put")
    page.wait_for_selector("#bench-put-dialog[open] [data-plate='belt0']")
    assert "surface moves" in page.text_content("#bench-put-plates [data-plate='belt0']")
    page.check("#bench-put-plates [data-plate='belt0'] input[value='belt']")
    assert page.is_visible("#bench-put-pulley-belt0")
    assert page.eval_on_selector_all("#bench-put-shaft-belt0 option", "xs => xs.map(x => x.value)") == ["roller"]
    page_units(page, "metric")
    assert "(mm)" in page.text_content("label[for='bench-put-pulley-belt0']")
    page.fill("#bench-put-pulley-belt0", "abc")
    page.dispatch_event("#bench-put-pulley-belt0", "change")
    page.wait_for_selector("#bench-put-errors:not([hidden])")
    assert "surface_speed = 1" in (tmp_path / "ideas" / "tray.toml").read_text()
    v0 = page.evaluate("__scrimmageBench.state.version")
    page.fill("#bench-put-pulley-belt0", "50")
    page.dispatch_event("#bench-put-pulley-belt0", "change")
    page.wait_for_function(f"__scrimmageBench.state.version > {v0}")
    plate = next(p for p in tomllib.loads((tmp_path / "ideas" / "tray.toml").read_text())["plate"]
                 if p["name"] == "belt0")
    assert plate["role"] == "belt" and plate["shaft"] == "roller" and "surface_speed" not in plate
    assert plate["pulley_diameter"] == pytest.approx(0.05)
    page.wait_for_selector("#bench-put-errors", state="hidden")   # the refusal goes once the edit is in


def test_put_on_a_robot_a_belt_then_the_floor_keeps_its_surface_speed(make_bench_page, tmp_path):
    """A moving plate answered "A belt" and then "The floor" gets its surface_speed back (and no belt keys): the
    Bench still runs it as it did."""
    import tomllib
    from test_bench_server import BELT0

    def before(folder):
        _tray_session("parent")(folder)
        (folder / "tray.toml").write_text((folder / "tray.toml").read_text() + BELT0)
    page = make_bench_page(before=before, name="ideas")
    _on_stage(page, "tray")
    page.click("#bench-put")
    page.wait_for_selector("#bench-put-dialog[open] [data-plate='belt0']")
    page.check("#bench-put-plates [data-plate='belt0'] input[value='belt']")
    page_units(page, "metric")
    v0 = page.evaluate("__scrimmageBench.state.version")
    page.fill("#bench-put-pulley-belt0", "50")
    page.dispatch_event("#bench-put-pulley-belt0", "change")
    page.wait_for_function(f"__scrimmageBench.state.version > {v0}")
    plate = lambda: next(p for p in tomllib.loads((tmp_path / "ideas" / "tray.toml").read_text())["plate"]  # noqa: E731
                         if p["name"] == "belt0")
    assert plate()["role"] == "belt" and "surface_speed" not in plate()
    page.check("#bench-put-plates [data-plate='belt0'] input[value='floor']")
    page.wait_for_function("(__scrimmageBench.idea.merged.plate || []).some(p => p.name === 'belt0' && p.role === 'floor')")
    got = plate()
    assert got["role"] == "floor" and got["surface_speed"] == 1, got
    assert "shaft" not in got and "pulley_diameter" not in got, got


def test_put_on_a_robot_reloaded_doesnt_add_again(make_bench_page, tmp_path):
    """After landing in Add, a reload of the Robot tab doesn't open Add for the idea again (a second OK would add a
    second copy)."""
    page = make_bench_page(before=_tray_session("parent"), name="ideas")
    _put_and_add(page, tmp_path / "ideas", tmp_path / "robot.toml")
    page.reload()
    page.wait_for_function("window.__scrimmage && __scrimmage.mode === 'robot' && __scrimmage.state && __scrimmage.store.library")
    page.wait_for_timeout(500)
    assert not page.evaluate("document.querySelector('#add-dialog').open")
    assert [p["name"] for p in page.evaluate("__scrimmage.state.parts") if p["name"].startswith("tray")] == ["tray"]


def test_put_on_a_robot_opens_after_a_refused_answer(make_bench_page, tmp_path):
    """A plate answer the file can't take (its plate comes from an include) is refused in the dialog, and the
    question goes back to unanswered; Open in the Robot tab still opens the robot."""
    from test_bench_server import _floor_in_include

    def before(folder):
        _tray_session("parent")(folder)
        _floor_in_include(folder / "tray.toml")
    page = make_bench_page(before=before, name="ideas")
    _on_stage(page, "tray")
    page.click("#bench-put")
    page.wait_for_selector("#bench-put-dialog[open] [data-plate='floor']")
    page.check("#bench-put-plates [data-plate='floor'] input[value='floor']")
    page.wait_for_selector("#bench-put-errors:not([hidden])")
    assert "override it first" in page.text_content("#bench-put-errors")
    page.wait_for_function("!document.querySelector(\"#bench-put-plates [data-plate='floor'] input:checked\")")
    with page.expect_navigation():
        page.click("#bench-put-go")
    page.wait_for_function("window.__scrimmage && __scrimmage.mode === 'robot' && __scrimmage.state")
    page.wait_for_selector("#add-dialog[open]")


def test_effective_of_matches_python(make_bench_page):
    """bench_fields.js's effectiveOf and appliesOf give what fields.py's effective and applies do, from the payload's
    rules (derived, lookups, shown_when, forms)."""
    from scrimmage.bench.fields import FIELDS, applies, effective
    page = make_bench_page()
    cases = [("shaft", {}), ("shaft", {"target_rps": 40}), ("shaft", {"voltage": 6}),
             ("shaft", {"target_rps": 40, "voltage": 6}), ("shaft", {"control": "free", "target_rps": 40}),
             ("shaft", {"control": None, "voltage": 3}), ("shaft", {"coupled_to": "a", "motor": "KrakenX60"}),
             ("plate", {}), ("plate", {"role": "belt"}), ("plate", {"pulley_diameter_in": 2}),
             ("wheel", {"diameter": 0.1}),
             ("piece", {}), ("piece", {"preset": "2026-fuel"}), ("piece", {"preset": "2024-note"}),
             ("piece", {"preset": "2024-note", "flex": True}), ("piece", {"preset": "2026-fuel", "kind": "rigid"}),
             ("piece", {"kind": "rigid", "shape": "ring", "flex": True}), ("piece", {"shape": "mesh"}),
             ("piece", {"preset": "no-such-preset"}),
             ("bar", {}), ("bar", {"a": [0, 0, 0]}), ("bar", {"center": [0, 0, 0]}), ("bar", {"a": [0, 0, 0], "length": 1}),
             ("bar", {"spring": 100}), ("curve", {}), ("curve", {"radius": 0.3}), ("curve", {"radius_start_in": 3}),
             ("cad", {}), ("cad", {"mesh": "x.stl"}), ("cad", {"part": "p", "mesh": "x.stl"}),
             ("flight", {}), ("flight", {"goal": {"range": "r", "name": "g"}})]
    keys = {s: [f.key for f in FIELDS.values() if f.section == s] for s, _ in cases}
    got = page.evaluate("""async ([cases, keys]) => {
        const m = await import(new URL("bench_fields.js", document.baseURI).href);
        return cases.map(([s, v]) => [m.effectiveOf(s, v), keys[s].filter((k) => m.appliesOf(s, k, v))]);
    }""", [cases, keys])
    assert got == [[effective(s, v), [k for k in keys[s] if applies(s, k, v)]] for s, v in cases]


# -- handles: drag to move, resize and turn the selected shape (bench_handles.js) ----------------------------------
def _kinds(handles) -> list[tuple]:
    return sorted((h["kind"], h["axis"], h.get("face")) for h in handles)


def test_handles_for_kinds(make_bench_page):
    """handlesFor: the handles each kind of entry gets. A wheel on a shared shaft moves only along the shaft (one
    arrow) and resizes, but doesn't turn; the shaft's rod moves and turns all on it."""
    page = make_bench_page()
    cases = [["plate", {}, None], ["inlet", {}, None], ["outlet", {}, None],
             ["wheel", {"axis": [0, 1, 0]}, {"shared": False}], ["wheel", {"axis": [0, -1, 0]}, {"shared": True}],
             ["shaft", {}, {"axis": [0, 1, 0]}], ["bar", {"a": [0, -1, 0], "b": [0, 1, 0]}, None],
             ["bar", {"axis": [1, 0, 0]}, None], ["curve", {}, None], ["cad", {}, None], ["piece", {}, None],
             # ruling R13: a [[cad]] slot on the shaft ties it to the line (build._add_shafts)
             ["shaft", {}, {"axis": [0, 1, 0], "anchored": True}], ["cad", {}, {"line": [0, -1, 0]}],
             ["cad", {}, {"line": None}]]
    got = page.evaluate("""async (cases) => {
        const m = await import(new URL("bench_handles.js", document.baseURI).href);
        return cases.map(([s, v, i]) => m.handlesFor(s, v, i));
    }""", cases)
    plate, inlet, outlet, wheel, shared, shaft, bar_ends, bar_center, curve, cad, piece, anchored, cad_line, cad_lines = got
    moves = [("move", a, None) for a in "xyz"]
    faces = [("face", a, f"{s}{a}") for a in "xyz" for s in "+-"]
    assert _kinds(plate) == sorted(moves + faces + [("turn", a, None) for a in "xyz"])
    assert all(h["keys"] == ["rot_deg"] for h in plate if h["kind"] == "turn")
    assert _kinds(inlet) == _kinds(outlet) == sorted(moves + faces)
    assert _kinds(wheel) == sorted(moves + [("face", "z", "rim"), ("face", "y", "+side"), ("face", "y", "-side"),
                                            ("turn", "z", None), ("turn", "x", None)])
    assert _kinds(shared) == sorted([("move", "y", None), ("face", "z", "rim"), ("face", "y", "+side"),
                                     ("face", "y", "-side")])
    assert not [h for h in shared if h["kind"] == "turn"]
    assert _kinds(shaft) == sorted(moves + [("turn", "z", None), ("turn", "x", None)])
    assert _kinds(bar_ends) == sorted(moves + [("face", "y", "+end"), ("face", "y", "-end"), ("face", "z", "rim"),
                                               ("turn", "z", None), ("turn", "x", None)])
    assert {h["face"]: h["keys"] for h in bar_ends if h["kind"] == "face"} == {"+end": ["b"], "-end": ["a"], "rim": ["diameter"]}
    assert _kinds(bar_center) == sorted(moves + [("face", "x", "+end"), ("face", "x", "-end"), ("face", "z", "rim"),
                                                 ("turn", "z", None), ("turn", "y", None)])
    assert {h["face"]: h["keys"] for h in bar_center if h["kind"] == "face"} == {
        "+end": ["length", "center"], "-end": ["length", "center"], "rim": ["diameter"]}
    assert _kinds(curve) == _kinds(cad) == sorted(moves + [("turn", a, None) for a in "xyz"])
    assert piece == []
    # a shaft a CAD slot drives: its rod moves along the shaft only (the CAD part's joint stays on the line), no ring;
    # a CAD part whose slots drive wheeled shafts moves along their line only, or not at all when they share none
    assert _kinds(anchored) == [("move", "y", None)] and anchored[0]["along"]
    assert _kinds(cad_line) == [("move", "y", None)] and cad_line[0]["along"]
    assert cad_lines == []


def _handles_on(page, on=True):
    """Handles on (or off) with the view's Handles button, as a student would."""
    btn = "#bench-edit-handles"
    page.wait_for_selector(btn)
    if (page.get_attribute(btn, "aria-pressed") == "true") != on:
        page.click(btn)
    page.wait_for_function("([b, on]) => document.querySelector(b).getAttribute('aria-pressed') === String(on)", arg=[btn, on])


def _editing_feeder(make_bench_page, units, before=None, system="metric", handles=True):
    units(system)
    page = make_bench_page(before)
    _on_stage(page, "bounce bar")
    _open_editor(page)
    _handles_on(page, handles)
    page.evaluate("__scrimmageBench.select('plate.feeder')")
    page.wait_for_function("__scrimmageBench.editor.selected === 'plate.feeder'")
    if handles:
        page.wait_for_function("__scrimmageBench.editor.handles.length > 0")
    page.click("#bench-edit-zoom")   # the plate big enough on screen that its handles don't crowd
    page.wait_for_timeout(200)
    return page, page.evaluate("__scrimmageBench.editor.handles"), Path(page.evaluate("__scrimmageBench.state.folder")) / "bounce_bar.toml"


def _handle(page, kind, axis=None, face=None) -> int:
    """The index of the selected shape's handle of that kind, once it shows on screen."""
    return page.wait_for_function("""([kind, axis, face]) => {
        const i = __scrimmageBench.editor.handles.findIndex((h) => h.kind === kind && (axis === null || h.axis === axis)
            && (face === null || h.face === face) && h.screen);
        return i >= 0 ? i + 1 : 0;
    }""", arg=[kind, axis, face]).json_value() - 1


def _drag(page, i, amount, mods=(), during=None, steps=8):
    """Drag handle i by `amount` (meters along it, or degrees about it); returns what `during` returned while the
    button was still down."""
    x, y = page.evaluate(f"__scrimmageBench.editor.handles[{i}].screen")
    tx, ty = page.evaluate(f"__scrimmageBench.editor.handleTo({i}, {amount})")
    return _drag_at(page, (x, y), (tx, ty), mods, during, steps)


def _drag_at(page, start, end, mods=(), during=None, steps=8):
    for m in mods:
        page.keyboard.down(m)
    page.mouse.move(*start)
    page.mouse.down()
    page.mouse.move(*end, steps=steps)
    seen = during() if during else None
    page.mouse.up()
    for m in mods:
        page.keyboard.up(m)
    return seen


def _edited(page, v):
    """Wait for the edit after version v, drawn (the handles made again from it)."""
    page.wait_for_function("(v) => __scrimmageBench.state.version > v && !__scrimmageBench.editor.settling", arg=v)


def test_drag_a_face_resizes_that_side_only(make_bench_page, units):
    """Dragging the feeder's +x face 2 cm out widens it 2 cm and moves its middle 1 cm: the -x face stays put. One
    edit: one Undo takes both back. The live label reads the new size."""
    page, _, f = _editing_feeder(make_bench_page, units)
    i = _handle(page, "face", "x", "+x")
    v = page.evaluate("__scrimmageBench.state.version")
    label = _drag(page, i, 0.02, during=lambda: page.evaluate("__scrimmageBench.editor.dragLabel"))
    assert label == "x 280 mm"
    text = _wait_file(f, lambda t: _entry(t, "plate", "feeder")["size"][0] == pytest.approx(0.28))
    plate = _entry(text, "plate", "feeder")
    assert plate["size"] == pytest.approx([0.28, 0.2, 0.01]) and plate["center"] == pytest.approx([-0.21, 0.0, -0.08])
    _edited(page, v)
    page.wait_for_timeout(200)
    assert page.evaluate("__scrimmageBench.state.version") == v + 1   # one edit
    page.wait_for_selector("#undo:not([disabled])")
    page.click("#undo")
    text = _wait_file(f, lambda t: _entry(t, "plate", "feeder")["size"][0] == pytest.approx(0.26))
    assert _entry(text, "plate", "feeder")["center"] == pytest.approx([-0.22, 0.0, -0.08])


def test_undo_after_a_drag_restores_the_file_byte_for_byte(make_bench_page, units):
    def before(folder):
        f = folder / "bounce_bar.toml"
        f.write_text("# Kai's own note: don't lose me\n" + f.read_text())
    page, _, f = _editing_feeder(make_bench_page, units, before)
    original = f.read_bytes()
    v = page.evaluate("__scrimmageBench.state.version")
    _drag(page, _handle(page, "face", "x", "+x"), 0.02)
    _edited(page, v)
    assert f.read_bytes() != original
    v = page.evaluate("__scrimmageBench.state.version")
    page.wait_for_selector("#undo:not([disabled])")
    page.click("#undo")
    page.wait_for_function("(v) => __scrimmageBench.state.version > v", arg=v)
    assert f.read_bytes() == original


def test_drag_an_arrow_moves(make_bench_page, units):
    page, _, f = _editing_feeder(make_bench_page, units)
    i = _handle(page, "move", "z")
    label = _drag(page, i, -0.03, during=lambda: page.evaluate("__scrimmageBench.editor.dragLabel"))
    assert label == "z -110 mm"
    text = _wait_file(f, lambda t: _entry(t, "plate", "feeder")["center"][2] == pytest.approx(-0.11))
    plate = _entry(text, "plate", "feeder")
    assert plate["center"] == pytest.approx([-0.22, 0.0, -0.11]) and plate["size"] == pytest.approx([0.26, 0.2, 0.01])
    page.wait_for_function("Math.abs(__scrimmageBench.editor.posOf('plate.feeder')[2] + 0.11) < 1e-6")


def test_drag_a_ring_turns_one_component(make_bench_page, units):
    """The y ring of a plate already turned 10 degrees about x changes rot_deg[1] only, in 5 degree steps (17 -> 15)."""
    def before(folder):
        f = folder / "bounce_bar.toml"
        text = f.read_text().replace("size = [0.26, 0.2, 0.01]", "size = [0.26, 0.2, 0.01]\nrot_deg = [10.0, 0.0, 0.0]", 1)
        f.write_text(text.replace("center = [-0.25, 0.0, 0.001]", "center = [-0.25, 0.0, 0.25]"))   # the inlet clear
    page, _, f = _editing_feeder(make_bench_page, units, before)
    i = _handle(page, "turn", "y")
    label = _drag(page, i, 17, during=lambda: page.evaluate("__scrimmageBench.editor.dragLabel"))
    assert label == "rot y 15°"
    text = _wait_file(f, lambda t: _entry(t, "plate", "feeder")["rot_deg"][1] != 0)
    assert _entry(text, "plate", "feeder")["rot_deg"] == pytest.approx([10.0, 15.0, 0.0])
    assert _entry(text, "plate", "feeder")["center"] == pytest.approx([-0.22, 0.0, -0.08])


def test_drags_snap_and_clamp(make_bench_page, units):
    """A 13.3 mm drag with a 10 mm step writes 10 mm more (on the step); a face dragged in past zero stops at one step
    (the size's limit is "more than 0"): nothing is refused."""
    page, _, f = _editing_feeder(make_bench_page, units)
    v = page.evaluate("__scrimmageBench.state.version")
    _drag(page, _handle(page, "move", "x"), 0.0133)
    text = _wait_file(f, lambda t: _entry(t, "plate", "feeder")["center"][0] != -0.22)
    assert _entry(text, "plate", "feeder")["center"][0] == -0.21   # exactly, as written
    _edited(page, v)
    label = _drag(page, _handle(page, "face", "x", "+x"), -0.5, during=lambda: page.evaluate("__scrimmageBench.editor.dragLabel"))
    assert label == "x 10 mm"
    text = _wait_file(f, lambda t: _entry(t, "plate", "feeder")["size"][0] != 0.26)
    plate = _entry(text, "plate", "feeder")
    assert plate["size"][0] == 0.01 and plate["center"][0] == pytest.approx(-0.335)   # the -x face stayed at -0.34
    page.wait_for_timeout(200)
    assert page.evaluate("__scrimmageBench.bench.errors.list") == []


def test_metric_units_drag(make_bench_page, units):
    """The label follows the Units setting, and the written value is exact to the step: a 4 in. (101.6 mm) wheel's
    rim dragged 1 cm out is 120 mm across (Metric); dragged 16 mm more in Imperial it is 6 in (12 half-inch steps)."""
    page, _, f = _editing_feeder(make_bench_page, units)
    page.evaluate("__scrimmageBench.select('wheel.top')")
    page.wait_for_function("__scrimmageBench.editor.handles.some((h) => h.face === 'rim' && h.screen)")
    v = page.evaluate("__scrimmageBench.state.version")
    label = _drag(page, _handle(page, "face", face="rim"), 0.01, during=lambda: page.evaluate("__scrimmageBench.editor.dragLabel"))
    assert label == "diameter 120 mm"
    text = _wait_file(f, lambda t: _entry(t, "wheel", "top")["diameter"] != 0.1016)
    assert _entry(text, "wheel", "top")["diameter"] == 0.12
    _edited(page, v)
    page_units(page, "imperial")
    page.wait_for_function("__scrimmageBench.editor.handles.some((h) => h.face === 'rim' && h.screen)")
    label = _drag(page, _handle(page, "face", face="rim"), 0.016, during=lambda: page.evaluate("__scrimmageBench.editor.dragLabel"))
    assert label == "diameter 6 in"
    text = _wait_file(f, lambda t: _entry(t, "wheel", "top")["diameter"] != 0.12)
    assert _entry(text, "wheel", "top")["diameter"] == pytest.approx(0.1524, abs=1e-9)


def _on_feeder_top(page, dx, dy):
    """A screen point on the feeder's top face (dx, dy m from its middle) that isn't a handle."""
    x, y = page.evaluate(f"__scrimmageBench.editor.toScreen([-0.22 + {dx}, {dy}, -0.075])")
    assert page.evaluate(f"__scrimmageBench.editor.pickHandle({x}, {y})") is None
    return x, y


def test_ctrl_and_shift_face_drags(make_bench_page, units):
    """With the handles off, Ctrl+drag on the feeder's top face thickens it upward; Shift+drag on it moves the plate
    up. Ctrl or Shift+drag away from the selected shape pans the camera and leaves the file as it is."""
    def before(folder):
        f = folder / "bounce_bar.toml"
        f.write_text(f.read_text().replace("center = [-0.25, 0.0, 0.001]", "center = [-0.25, 0.0, 0.25]"))   # the inlet clear
    page, _, f = _editing_feeder(make_bench_page, units, before, handles=False)
    p = _on_feeder_top(page, -0.08, 0.06)
    end = page.evaluate(f"__scrimmageBench.editor.toScreen([-0.30, 0.06, -0.075 + 0.02])")
    v = page.evaluate("__scrimmageBench.state.version")
    _drag_at(page, p, end, mods=("Control",))
    text = _wait_file(f, lambda t: _entry(t, "plate", "feeder")["size"][2] != 0.01)
    plate = _entry(text, "plate", "feeder")
    assert plate["size"] == pytest.approx([0.26, 0.2, 0.03]) and plate["center"] == pytest.approx([-0.22, 0.0, -0.07])
    _edited(page, v)
    page.wait_for_function("Math.abs(__scrimmageBench.editor.posOf('plate.feeder')[2] + 0.07) < 1e-6")
    v = page.evaluate("__scrimmageBench.state.version")
    p = page.evaluate("__scrimmageBench.editor.toScreen([-0.30, 0.06, -0.055])")
    assert page.evaluate(f"__scrimmageBench.editor.pickHandle({p[0]}, {p[1]})") is None
    end = page.evaluate("__scrimmageBench.editor.toScreen([-0.30, 0.06, -0.055 + 0.02])")
    _drag_at(page, p, end, mods=("Shift",))
    text = _wait_file(f, lambda t: _entry(t, "plate", "feeder")["center"][2] != pytest.approx(-0.07))
    plate = _entry(text, "plate", "feeder")
    assert plate["center"] == pytest.approx([-0.22, 0.0, -0.05]) and plate["size"] == pytest.approx([0.26, 0.2, 0.03])
    _edited(page, v)
    before = f.read_text()
    box = page.evaluate("(() => { const r = document.querySelector('#bench-editor-view canvas').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })()")
    corner = (box[0] + box[2] * 0.85, box[1] + box[3] * 0.6)
    assert page.evaluate(f"__scrimmageBench.editor.pickHandle({corner[0]}, {corner[1]})") is None
    for mod in ("Control", "Shift"):
        target = page.evaluate("__scrimmageBench.editor.target")
        _drag_at(page, corner, (corner[0] - 60, corner[1] + 40), mods=(mod,))
        page.wait_for_timeout(150)
        assert page.evaluate("__scrimmageBench.editor.target") != pytest.approx(target), mod
    assert f.read_text() == before


SHARED = ('[[wheel]]\nname = "top2"\nshaft = "top"\ncenter = [0.0, 0.15, 0.1108]\naxis = [0.0, -1.0, 0.0]\n'
          'diameter = 0.1016\nwidth = 0.1\ntread = "40A"\n\n[[plate]]')


def test_drags_of_a_cad_part_on_a_skew_shaft_all_save(make_bench_page, units):
    """A CAD part on a shaft along no bench axis moves along it drag after drag: its center is rounded as finely as a
    wheel's, so the rounding never takes its joint off the loader's 1e-6 m line."""
    from test_bench_view import ROLLER_CAD, write_roller
    # the part turned 30 deg about x then 40 about z: its joint's axis (and the wheel's) is skew
    rx, rz = math.radians(30), math.radians(40)
    u = (-math.sin(rz) * math.cos(rx), math.cos(rz) * math.cos(rx), math.sin(rx))
    up = (math.sin(rz) * math.sin(rx), -math.cos(rz) * math.sin(rx), math.cos(rx))   # the part's z, turned
    wheel = (0.0, 0.0, 0.1108)
    center = [wheel[i] + 0.3 * u[i] - 0.05 * up[i] for i in range(3)]   # the joint is 0.05 up from the center

    def before(folder):
        write_roller(folder)
        f = folder / "bounce_bar.toml"
        axis = ", ".join(f"{-x:.12f}" for x in u)
        text = f.read_text().replace("axis = [0.0, -1.0, 0.0]", f"axis = [{axis}]", 1)
        cad = ROLLER_CAD.replace("center = [0.0, 0.3, 0.0608]",
                                 "center = [%s]\nrot_deg = [30.0, 0.0, 40.0]" % ", ".join(f"{x:.9f}" for x in center))
        f.write_text(text + cad)
    units("metric")
    page = make_bench_page(before)
    _on_stage(page, "bounce bar")
    _open_editor(page)
    _handles_on(page)
    f = Path(page.evaluate("__scrimmageBench.state.folder")) / "bounce_bar.toml"
    page.evaluate("__scrimmageBench.select('cad.box')")
    page.wait_for_function("__scrimmageBench.editor.handles.length === 1")
    page.click("#bench-edit-zoom")
    page.wait_for_timeout(200)
    for n in range(8):
        was = _entry(f.read_text(), "cad", "box")["center"]
        v = page.evaluate("__scrimmageBench.state.version")
        _drag(page, _handle(page, "move"), 0.03)
        _edited(page, v)
        assert page.evaluate("__scrimmageBench.bench.errors.list") == [], n
        assert _entry(f.read_text(), "cad", "box")["center"] != was, n


def test_shared_shaft_wheel_stays_on_axis(make_bench_page, units):
    """A wheel sharing its shaft moves only along the shaft and resizes, so it stays on the shaft's line; the shaft's
    rod moves (and turns) every wheel on it in one edit."""
    def before(folder):
        f = folder / "bounce_bar.toml"
        f.write_text(f.read_text().replace("[[plate]]", SHARED, 1))
    units("metric")
    page = make_bench_page(before)
    _on_stage(page, "bounce bar")
    _open_editor(page)
    _handles_on(page)
    f = Path(page.evaluate("__scrimmageBench.state.folder")) / "bounce_bar.toml"
    page.evaluate("__scrimmageBench.select('wheel.top')")
    page.wait_for_function("__scrimmageBench.editor.handles.length === 4")
    page.click("#bench-edit-zoom")
    page.wait_for_timeout(200)
    hs = page.evaluate("__scrimmageBench.editor.handles")
    assert _kinds(hs) == sorted([("move", "y", None), ("face", "z", "rim"), ("face", "y", "+side"), ("face", "y", "-side")])

    def wheel(text):
        return _entry(text, "wheel", "top")

    for kind, face, amount in [("move", None, 0.02), ("face", "rim", 0.01), ("face", "+side", 0.01), ("face", "-side", 0.02)]:
        was = wheel(f.read_text())
        v = page.evaluate("__scrimmageBench.state.version")
        _drag(page, _handle(page, kind, face=face), amount)
        _edited(page, v)
        now = wheel(f.read_text())
        assert now != was, (kind, face)
        assert now["center"][0] == pytest.approx(0.0) and now["center"][2] == pytest.approx(0.1108), (kind, face, now)
        assert now["axis"] == [0.0, -1.0, 0.0]
        assert page.evaluate("__scrimmageBench.bench.errors.list") == []
    # the rod's z arrow raises both wheels, in one edit (one Undo)
    page.evaluate("__scrimmageBench.select('shaft.top')")
    page.wait_for_function("__scrimmageBench.editor.handles.length === 5")
    v = page.evaluate("__scrimmageBench.state.version")
    zs = [_entry(f.read_text(), "wheel", n)["center"][2] for n in ("top", "top2")]
    _drag(page, _handle(page, "move", "z"), 0.02)
    _edited(page, v)
    text = f.read_text()
    # the line's height lands on the 10 mm step, as a center moved by its arrow does: 0.1108 + 0.02 -> 0.13
    assert [_entry(text, "wheel", n)["center"][2] for n in ("top", "top2")] == [0.13, 0.13]
    page.click("#undo")
    text = _wait_file(f, lambda t: _entry(t, "wheel", "top")["center"][2] == pytest.approx(zs[0]))
    assert _entry(text, "wheel", "top2")["center"][2] == pytest.approx(zs[1])
    # (the undo drawn first: a view drawn again under a drag ends the drag, sending nothing)
    page.wait_for_function("(z) => Math.abs(__scrimmageBench.editor.posOf('wheel.top')[2] - z) < 1e-6", arg=zs[0])
    # its z ring turns the shaft's line: both wheels stay on one line (the loader takes it)
    page.wait_for_function("__scrimmageBench.editor.handles.length === 5")
    v = page.evaluate("__scrimmageBench.state.version")
    _drag(page, _handle(page, "turn", "z"), 15)
    _edited(page, v)
    text = f.read_text()
    a, b = _entry(text, "wheel", "top"), _entry(text, "wheel", "top2")
    assert a["axis"] == b["axis"] and abs(a["axis"][0]) == pytest.approx(math.sin(math.radians(15)), abs=1e-6)
    assert page.evaluate("__scrimmageBench.bench.errors.list") == []


def test_esc_cancels_a_drag(make_bench_page, units):
    """Esc during a drag puts the shape back and sends nothing (and doesn't close the editor). Hovering a handle first
    says what dragging it does."""
    page, _, f = _editing_feeder(make_bench_page, units)
    before = f.read_text()
    v = page.evaluate("__scrimmageBench.state.version")
    i = _handle(page, "face", "x", "+x")
    page.mouse.move(*page.evaluate(f"__scrimmageBench.editor.handles[{i}].screen"))
    page.wait_for_function("document.querySelector('#bench-editor-view .view-tip:not([hidden])')?.textContent === 'Drag to resize (Ctrl+drag a face)'")

    def esc():
        assert page.evaluate("__scrimmageBench.editor.dragLabel") == "x 300 mm"
        page.keyboard.press("Escape")
        return page.evaluate("__scrimmageBench.editor.dragLabel")

    assert _drag(page, _handle(page, "face", "x", "+x"), 0.04, during=esc) is None
    page.wait_for_timeout(400)
    assert f.read_text() == before and page.evaluate("__scrimmageBench.state.version") == v
    assert page.evaluate("__scrimmageBench.editor.open")   # Esc ended the drag, not the editor


def test_no_handles_on_hidden_or_included_entries(make_bench_page, tmp_path, units):
    page, hs, _ = _editing_feeder(make_bench_page, units)
    assert hs
    page.click("#bench-edit-hide")
    page.wait_for_function("__scrimmageBench.editor.handles.length === 0")
    page.click("#bench-edit-show-all")
    page.wait_for_function("__scrimmageBench.editor.handles.length > 0")

    def before(folder):
        text = (folder / "bounce_bar.toml").read_text()
        head, tail = text.split("# 4 in.")
        (folder / "shafts.toml").write_text("[piece]" + head.split("[piece]")[1])
        own = 'include = ["shafts.toml"]\n\n[bench]\nname = "split"\nauthor = "Kai"\nidea = "shared shafts"\n\n# 4 in.'
        (folder / "split.toml").write_text(own + tail)
    page = make_bench_page(before, name="split")
    _on_stage(page, "split")
    _open_editor(page)
    _handles_on(page)
    page.evaluate("__scrimmageBench.select('wheel.top')")
    page.wait_for_function("__scrimmageBench.editor.handles.length > 0")
    page.evaluate("__scrimmageBench.select('shaft.top')")   # from shafts.toml: read-only here
    page.wait_for_function("__scrimmageBench.editor.selected === 'shaft.top'")
    page.wait_for_timeout(200)
    assert page.evaluate("__scrimmageBench.editor.handles") == []


def test_plain_drag_still_orbits(make_bench_page, units):
    page, _, f = _editing_feeder(make_bench_page, units)
    before = f.read_text()
    p = page.evaluate("__scrimmageBench.editor.screenPos('wheel.top')")
    assert page.evaluate(f"__scrimmageBench.editor.pickHandle({p['x']}, {p['y']})") is None
    cam = page.evaluate("__scrimmageBench.editor.cameraPos")
    _drag_at(page, (p["x"], p["y"]), (p["x"] + 60, p["y"] + 20))
    page.wait_for_timeout(200)
    assert page.evaluate("__scrimmageBench.editor.cameraPos") != pytest.approx(cam)
    assert f.read_text() == before and _selected(page) == "plate.feeder"


def test_a_wheel_and_a_cad_slot_on_one_shaft_stay_on_its_line(make_bench_page, units):
    """Ruling R13: a [[cad]] roller slotted to the top shaft (on its line) makes the top wheel move along the shaft
    only, and its rod too; both drags save, nothing refused, and the wheel stays on the line."""
    from test_bench_view import ROLLER_CAD, write_roller

    def before(folder):
        write_roller(folder)
        f = folder / "bounce_bar.toml"
        f.write_text(f.read_text() + ROLLER_CAD)
    units("metric")
    page = make_bench_page(before)
    _on_stage(page, "bounce bar")
    _open_editor(page)
    _handles_on(page)
    f = Path(page.evaluate("__scrimmageBench.state.folder")) / "bounce_bar.toml"
    for inst in ("wheel.top", "shaft.top", "cad.box"):
        page.evaluate(f"__scrimmageBench.select('{inst}')")
        page.wait_for_function("(i) => __scrimmageBench.editor.selected === i && __scrimmageBench.editor.handles.length", arg=inst)
        if inst == "wheel.top":
            assert _kinds(page.evaluate("__scrimmageBench.editor.handles")) == sorted(
                [("move", "y", None), ("face", "z", "rim"), ("face", "y", "+side"), ("face", "y", "-side")])
        else:
            assert _kinds(page.evaluate("__scrimmageBench.editor.handles")) == [("move", "y", None)], inst
    for inst, amount in (("wheel.top", 0.02), ("shaft.top", 0.03)):
        page.evaluate(f"__scrimmageBench.select('{inst}')")
        page.wait_for_function("(i) => __scrimmageBench.editor.selected === i && __scrimmageBench.editor.handles.length", arg=inst)
        page.click("#bench-edit-zoom")
        page.wait_for_timeout(200)
        was = _entry(f.read_text(), "wheel", "top")
        v = page.evaluate("__scrimmageBench.state.version")
        _drag(page, _handle(page, "move", "y"), amount)
        _edited(page, v)
        now = _entry(f.read_text(), "wheel", "top")
        assert now["center"][1] != was["center"][1], inst
        assert now["center"][0] == pytest.approx(0.0) and now["center"][2] == pytest.approx(0.1108), (inst, now)
        assert now["axis"] == [0.0, -1.0, 0.0]
        assert _entry(f.read_text(), "cad", "box")["center"] == [0.0, 0.3, 0.0608]   # the rod doesn't carry it
        assert page.evaluate("__scrimmageBench.bench.errors.list") == []


def test_a_shared_wheel_drifted_off_its_shaft_line_is_put_back_by_a_drag(make_bench_page, units):
    """A wheel 0.6 µm off its shaft's line (as rounding drag after drag would leave it; the loader allows 1 µm) is put
    back onto the line its shaft's other wheel holds by its next drag, so the error never builds up."""
    def before(folder):
        f = folder / "bounce_bar.toml"
        f.write_text(f.read_text().replace("[[plate]]", SHARED.replace("0.15, 0.1108]", "0.15, 0.1108006]"), 1))
    units("metric")
    page = make_bench_page(before)
    _on_stage(page, "bounce bar")
    _open_editor(page)
    _handles_on(page)
    f = Path(page.evaluate("__scrimmageBench.state.folder")) / "bounce_bar.toml"
    page.evaluate("__scrimmageBench.select('wheel.top2')")
    page.wait_for_function("__scrimmageBench.editor.handles.length === 4")
    page.click("#bench-edit-zoom")
    page.wait_for_timeout(200)
    v = page.evaluate("__scrimmageBench.state.version")
    _drag(page, _handle(page, "move"), 0.02)
    _edited(page, v)
    c = _entry(f.read_text(), "wheel", "top2")["center"]
    assert c[1] != 0.15 and c[0] == 0.0 and c[2] == 0.1108, c
    assert page.evaluate("__scrimmageBench.bench.errors.list") == []


def test_a_cad_part_drifted_off_its_shaft_line_is_put_back_by_a_drag(make_bench_page, units):
    """The same for a CAD part whose joint is 0.6 µm off the wheel's line: its drag puts the joint back on it."""
    from test_bench_view import ROLLER_CAD, write_roller

    def before(folder):
        write_roller(folder)
        f = folder / "bounce_bar.toml"
        f.write_text(f.read_text() + ROLLER_CAD.replace("0.3, 0.0608]", "0.3, 0.0608006]"))
    units("metric")
    page = make_bench_page(before)
    _on_stage(page, "bounce bar")
    _open_editor(page)
    _handles_on(page)
    f = Path(page.evaluate("__scrimmageBench.state.folder")) / "bounce_bar.toml"
    page.evaluate("__scrimmageBench.select('cad.box')")
    page.wait_for_function("__scrimmageBench.editor.handles.length === 1")
    page.click("#bench-edit-zoom")
    page.wait_for_timeout(200)
    v = page.evaluate("__scrimmageBench.state.version")
    _drag(page, _handle(page, "move"), 0.03)
    _edited(page, v)
    c = _entry(f.read_text(), "cad", "box")["center"]
    assert c[1] != 0.3 and c[0] == 0.0 and c[2] == 0.0608, c
    assert page.evaluate("__scrimmageBench.bench.errors.list") == []


def test_a_lone_wheels_rod_is_previewed_with_it(make_bench_page, units):
    """Dragging a wheel alone on its shaft moves its rod in the preview too (the view draws the rod from the wheel)."""
    units("metric")
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    _open_editor(page)
    _handles_on(page)
    page.evaluate("__scrimmageBench.select('wheel.top')")
    page.wait_for_function("__scrimmageBench.editor.handles.length > 4")
    page.click("#bench-edit-zoom")
    page.wait_for_timeout(200)
    rod0 = page.evaluate("__scrimmageBench.editor.drawnAt('shaft.top')")
    wheel0 = page.evaluate("__scrimmageBench.editor.drawnAt('wheel.top')")

    def during():
        return page.evaluate("[__scrimmageBench.editor.drawnAt('shaft.top'), __scrimmageBench.editor.drawnAt('wheel.top')]")
    rod1, wheel1 = _drag(page, _handle(page, "move", "z"), 0.03, during=during)
    dz = wheel1[2] - wheel0[2]
    assert dz > 0.01, (wheel0, wheel1)
    assert rod1[2] - rod0[2] == pytest.approx(dz, abs=1e-9)


BELT = ('[[plate]]\nname = "belt"\nrole = "belt"\nshaft = "top"\npulley_diameter = 0.0508\ncenter = [0.0, 0.0, 0.2]\n'
        'size = [0.1, 0.05, 0.005]\n\n[[plate]]')


def test_a_shafts_ring_turns_its_belt_plates_with_it(make_bench_page, units):
    """The rod's z ring turns a belt plate on the shaft about the rod's middle, and adds the turn to its rot_deg."""
    def before(folder):
        f = folder / "bounce_bar.toml"
        f.write_text(f.read_text().replace("[[plate]]", BELT, 1))
    units("metric")
    page = make_bench_page(before)
    _on_stage(page, "bounce bar")
    _open_editor(page)
    _handles_on(page)
    f = Path(page.evaluate("__scrimmageBench.state.folder")) / "bounce_bar.toml"
    page.evaluate("__scrimmageBench.select('shaft.top')")
    page.wait_for_function("__scrimmageBench.editor.handles.length === 5")
    page.click("#bench-edit-zoom")
    page.wait_for_timeout(200)
    v = page.evaluate("__scrimmageBench.state.version")
    _drag(page, _handle(page, "turn", "z"), 15)
    _edited(page, v)
    text = f.read_text()
    belt = _entry(text, "plate", "belt")
    turned = _entry(text, "wheel", "top")["axis"]
    assert belt["rot_deg"] == pytest.approx([0.0, 0.0, 15.0], abs=1e-6), belt
    # the rod's middle is on the wheel's line through (0, 0, 0.1108): the belt 0.0892 above it stays above it
    assert belt["center"] == pytest.approx([0.0, 0.0, 0.2], abs=1e-6)
    assert abs(turned[0]) == pytest.approx(math.sin(math.radians(15)), abs=1e-6)
    assert page.evaluate("__scrimmageBench.bench.errors.list") == []


def test_a_ring_seen_edge_on_turns_along_its_tangent_on_screen(make_bench_page, units):
    """A plate's z ring seen edge on (the camera level with it) can't be read as an angle on its plane: the drag
    follows the ring's tangent on screen instead, and still turns the plate in 5 degree steps."""
    def before(folder):
        f = folder / "bounce_bar.toml"
        f.write_text(f.read_text().replace("center = [-0.25, 0.0, 0.001]", "center = [-0.25, 0.0, 0.25]"))   # the inlet clear
    page, _, f = _editing_feeder(make_bench_page, units, before)
    page.evaluate("__scrimmageBench.editor.lookFrom([0.3, -1.0, 0.0])")
    page.wait_for_timeout(200)
    cam = page.evaluate("[__scrimmageBench.editor.cameraPos, __scrimmageBench.editor.target]")
    assert cam[0][2] == pytest.approx(cam[1][2], abs=1e-6)   # level: the z ring is edge on
    v = page.evaluate("__scrimmageBench.state.version")
    i = _handle(page, "turn", "z")
    x, y = page.evaluate(f"__scrimmageBench.editor.handles[{i}].screen")
    # the ring is a level line on screen; along it, 50 px (its radius) a radian: 20 degrees is 17.5 px
    label = _drag_at(page, (x, y), (x + 50 * math.radians(20), y), during=lambda: page.evaluate("__scrimmageBench.editor.dragLabel"))
    assert label in ("rot z 20°", "rot z -20°"), label
    _edited(page, v)
    rot = _entry(f.read_text(), "plate", "feeder")["rot_deg"]
    assert rot[:2] == [0.0, 0.0] and abs(rot[2]) == pytest.approx(20.0), rot


def test_a_refused_shaft_goes_when_the_role_that_needed_it_goes(make_bench_page, tmp_path):
    """A belt's shaft set to none is refused (a belt needs one). Choosing floor then takes the shaft key out with the
    role, so that refusal is about nothing the file has: it goes, instead of staying on a hidden field."""
    import tomllib
    page = make_bench_page()
    _shaft_top(page, "plate.feeder")
    _choose(page, "plate.feeder.role", "belt")
    _choose(page, "plate.feeder.shaft", "")
    assert [e["field"] for e in page.evaluate("__scrimmageBench.bench.errors.list")] == ["plate.feeder.shaft"]
    _choose(page, "plate.feeder.role", "floor")
    plate = next(p for p in tomllib.loads((tmp_path / "kickoff" / "bounce_bar.toml").read_text())["plate"]
                 if p["name"] == "feeder")
    assert plate["role"] == "floor" and "shaft" not in plate
    assert page.evaluate("__scrimmageBench.bench.errors.list") == []
    assert "no shaft" not in page.text_content("#bench-inspector")


def test_a_worked_out_choice_left_out_says_what_it_works_out_to(make_bench_page):
    """A choice the loader works out when it is left out (a shaft's control) says, in its empty option, what it is
    for this shaft ("(not set: same as speed)"); how it is worked out is in its help."""
    page = make_bench_page()   # bounce bar's top shaft: target_rps and kP, no control
    _shaft_top(page)
    empty = "#bench-inspector select[data-key='shaft.top.control'] option[value='']"
    assert page.text_content(empty) == "(not set: same as speed)"
    q = "#bench-inspector [data-field='shaft.top.control'] button.help-q"
    pop = "#" + page.get_attribute(q, "aria-describedby")
    assert "Left out: whichever of those is set, else free" in page.text_content(pop)
    page.evaluate("__scrimmageBench.select('shaft.bottom')")
    page.wait_for_function("__scrimmageBench.editor.selected === 'shaft.bottom'")
    ctl = page.evaluate("__scrimmageBench.idea.merged.shaft.bottom")
    want = "speed" if ctl.get("target_rps") is not None else "voltage" if ctl.get("voltage") is not None else "free"
    if ctl.get("control") is None:
        assert page.text_content(empty.replace("shaft.top", "shaft.bottom")) == f"(not set: same as {want})"


def test_handles_show_only_while_turned_on(make_bench_page, units):
    """The arrows, squares and rings show only while Handles is on (its button in the view, or H): off, a press on the
    shape is the camera's. It stays as set from one shape to the next, and H typed in a box is only a letter."""
    units("metric")
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    _open_editor(page)
    btn = "#bench-edit-handles"
    page.evaluate("__scrimmageBench.select('plate.feeder')")
    page.wait_for_function("__scrimmageBench.editor.selected === 'plate.feeder'")
    assert page.get_attribute(btn, "aria-pressed") == "false"
    page.wait_for_timeout(200)
    assert page.evaluate("__scrimmageBench.editor.handles") == []
    page.click(btn)
    assert page.get_attribute(btn, "aria-pressed") == "true"
    page.wait_for_function("__scrimmageBench.editor.handles.some((h) => h.screen)")
    page.evaluate("__scrimmageBench.select('wheel.top')")
    page.wait_for_function("__scrimmageBench.editor.selected === 'wheel.top' && __scrimmageBench.editor.handles.some((h) => h.screen)")
    page.evaluate("document.activeElement && document.activeElement.blur()")
    page.keyboard.press("h")
    page.wait_for_function("__scrimmageBench.editor.handles.length === 0")
    assert page.get_attribute(btn, "aria-pressed") == "false"
    page.evaluate("document.querySelector('#bench-inspector input').dispatchEvent("
                  "new KeyboardEvent('keydown', {key: 'h', bubbles: true}))")
    page.wait_for_timeout(150)
    assert page.get_attribute(btn, "aria-pressed") == "false"


def test_ctrl_shift_drag_turns_the_shape_about_the_pressed_faces_axis(make_bench_page, units):
    """With the handles off, Ctrl+Shift+drag on the selected shape's top face turns it about z only, as dragging that
    ring would."""
    def before(folder):
        f = folder / "bounce_bar.toml"
        f.write_text(f.read_text().replace("center = [-0.25, 0.0, 0.001]", "center = [-0.25, 0.0, 0.25]"))   # the inlet clear
    page, _, f = _editing_feeder(make_bench_page, units, before, handles=False)
    page.evaluate("__scrimmageBench.editor.lookFrom([0.08, -0.05, 1])")
    page.wait_for_timeout(150)
    start = page.evaluate("__scrimmageBench.editor.toScreen([-0.22 + 0.1, 0.0, -0.075])")
    end = page.evaluate("__scrimmageBench.editor.toScreen([-0.22, 0.1, -0.075])")
    v = page.evaluate("__scrimmageBench.state.version")
    _drag_at(page, start, end, mods=("Control", "Shift"), steps=12)
    text = _wait_file(f, lambda t: "rot_deg" in t.split("name = \"feeder\"")[1].split("[[")[0])
    rot = _entry(text, "plate", "feeder")["rot_deg"]
    assert rot[0] == pytest.approx(0) and rot[1] == pytest.approx(0) and rot[2] == pytest.approx(90, abs=5), rot
    _edited(page, v)


def test_ctrl_shift_drag_goes_by_the_face_pressed_not_the_view(make_bench_page, units):
    """Seen from low on the +x side, a Ctrl+Shift+drag on the top face still turns the plate about z (the face's
    axis), not about x (the axis nearest the line of sight)."""
    def before(folder):
        f = folder / "bounce_bar.toml"
        f.write_text(f.read_text().replace("center = [-0.25, 0.0, 0.001]", "center = [-0.25, 0.0, 0.25]"))   # the inlet clear
    page, _, f = _editing_feeder(make_bench_page, units, before, handles=False)
    page.evaluate("__scrimmageBench.editor.lookFrom([1, -0.25, 0.45])")
    page.wait_for_timeout(150)
    start = _on_feeder_top(page, 0.08, 0.0)
    end = page.evaluate("__scrimmageBench.editor.toScreen([-0.22, 0.08, -0.075])")
    v = page.evaluate("__scrimmageBench.state.version")
    _drag_at(page, start, end, mods=("Control", "Shift"), steps=12)
    text = _wait_file(f, lambda t: "rot_deg" in t.split("name = \"feeder\"")[1].split("[[")[0])
    rot = _entry(text, "plate", "feeder")["rot_deg"]
    assert rot[0] == pytest.approx(0) and rot[1] == pytest.approx(0) and rot[2] == pytest.approx(90, abs=5), rot
    _edited(page, v)


def test_ctrl_drag_anywhere_on_a_wheels_rim_resizes_its_diameter(make_bench_page, units):
    """A wheel's one diameter square is on top of its rim; a Ctrl+drag on the rim's +x side, away from it, still
    makes the wheel bigger, out the way that side faces."""
    page, _, f = _editing_feeder(make_bench_page, units, handles=False)
    page.evaluate("__scrimmageBench.select('wheel.top')")
    page.wait_for_function("__scrimmageBench.editor.selected === 'wheel.top'")
    page.evaluate("__scrimmageBench.editor.lookFrom([0.6, -0.8, 0.3])")
    page.wait_for_timeout(150)
    start = page.evaluate("__scrimmageBench.editor.toScreen([0.0508, 0.0, 0.1108])")
    end = page.evaluate("__scrimmageBench.editor.toScreen([0.0608, 0.0, 0.1108])")
    v = page.evaluate("__scrimmageBench.state.version")
    _drag_at(page, start, end, mods=("Control",))
    text = _wait_file(f, lambda t: _entry(t, "wheel", "top")["diameter"] != 0.1016)
    assert _entry(text, "wheel", "top")["diameter"] == 0.12   # 1 cm out on each side, to the 1 cm step
    _edited(page, v)


def test_new_idea_offers_a_subfolders_examples_under_its_own_group(make_bench_page, tmp_path):
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    page.click("#bench-new")
    groups = page.eval_on_selector_all("#bench-new-from optgroup", "xs => xs.map(x => x.label)")
    assert groups[-2:] == ["Examples", "Hood shapes"]
    hoods = page.eval_on_selector_all("#bench-new-from optgroup[label='Hood shapes'] option",
                                      "xs => xs.map(x => x.textContent)")
    assert hoods == ["the flared example", "the long wrap example", "the round example"]
    last = page.eval_on_selector("#bench-new-from", "s => s.options[s.options.length - 1].textContent")
    assert last == "Blank"
    page.fill("#bench-new-name", "Flatter hood")
    page.select_option("#bench-new-from", "example:hood_shapes/long_wrap")
    page.click("#bench-new-go")
    _on_stage(page, "Flatter hood")
    assert "end_deg = 120.0" in (tmp_path / "kickoff" / "flatter_hood.toml").read_text()
    page.wait_for_function("!document.querySelector('#bench-run').disabled")


# -- Keep this run -----------------------------------------------------------------------------------------

def _a_run(folder, speed=16.0, width=40):
    """bounce bar run again: the results folder written over, then logged."""
    from PIL import Image
    out = _fake_results(folder, "bounce_bar", "bounce bar (Priya)", [f"3 of 3 left at {speed} ft/s"],
                        numbers=_nums(pieces=3, out=3))
    Image.new("RGB", (width, 20), (200, 30, 30)).save(out / "path_side.png")
    session.log_event(folder, "run", [folder / "bounce_bar.toml"], out, "page", True)


def test_keep_this_run_then_look_at_it_after_a_rerun_and_remove_it(make_bench_page, tmp_path):
    """Keep this run… asks for a name (not needed) and copies the run's results; the button then says Kept. After a
    rerun, the idea's card lists the kept run: picking it shows its own headlines and pictures, and × removes it."""
    page = make_bench_page(_a_run)
    folder = tmp_path / "kickoff"
    _on_stage(page, "bounce bar")
    page.wait_for_selector("#bench-keep:not([hidden]):not([disabled])")
    assert page.text_content("#bench-keep") == "Keep this run…"
    page.click("#bench-keep")
    page.wait_for_selector("#bench-keep-dialog[open]")
    page.fill("#bench-keep-name", "tight gap")
    page.press("#bench-keep-name", "Enter")
    page.wait_for_function("document.querySelector('#bench-keep').textContent === 'Kept'")
    assert page.is_disabled("#bench-keep") and not page.is_visible("#bench-keep-dialog")
    (kept,) = (folder / "bounce_bar-kept").iterdir()
    assert (kept / "path_side.png").is_file()
    card = "#bench-strip [data-file='bounce_bar.toml']"
    page.wait_for_function("(c) => document.querySelector(c).textContent.includes('1 kept run')", arg=card)
    _on_stage(page, "bounce bar")   # keeping doesn't move the stage
    _a_run(folder, speed=9.0, width=50)
    page.wait_for_function("document.querySelector('#bench-headlines').textContent.includes('9.0 ft/s')")
    page.wait_for_function("document.querySelector('#bench-keep').textContent === 'Keep this run…'")
    page.click(card)
    _list_open(page)
    assert "tight gap" in page.text_content("#bench-strip-list")
    page.click("#bench-strip-list .bench-list-row >> nth=1")
    _on_stage(page, "bounce bar: tight gap")
    page.wait_for_function("document.querySelector('#bench-headlines').textContent.includes('16.0 ft/s')")
    page.wait_for_function("document.querySelector('#bench-picture').naturalWidth === 40")
    assert page.text_content("#bench-uncalibrated").startswith("UNCALIBRATED")
    assert not page.is_visible("#bench-keep") and not page.is_visible("#bench-since")
    assert not page.is_visible("#bench-table-wrap")
    assert page.text_content("#bench-run") == "Run bounce bar"
    side = page.get_attribute("#bench-picture", "src")
    page.click("#bench-gif")   # its moving picture too
    page.wait_for_function("(s) => document.querySelector('#bench-picture').src !== s"
                           " && document.querySelector('#bench-picture').src.startsWith('blob:')", arg=side)
    page.click(card)
    _list_open(page)
    assert page.get_attribute("#bench-strip-list .bench-list-remove", "aria-label") == "Remove this kept run"
    page.click("#bench-strip-list .bench-list-remove")
    page.wait_for_selector("#bench-remove-dialog[open]")
    text = page.text_content("#bench-remove-dialog")
    assert "Remove this kept run?" in text and "Its results are deleted." in text
    page.click("#bench-remove-go")
    _on_stage(page, "bounce bar")
    page.wait_for_function("(c) => !document.querySelector(c).textContent.includes('kept')", arg=card)
    assert not kept.exists()


def test_keep_is_only_offered_for_a_finished_run_and_says_why_it_was_refused(make_bench_page, tmp_path):
    page = make_bench_page(_a_run)
    folder = tmp_path / "kickoff"
    _on_stage(page, "bounce bar")
    page.click("#bench-strip [data-file='pinch_car.toml']")   # never run: nothing to keep
    _on_stage(page, "pinch car")
    assert not page.is_visible("#bench-keep")
    page.click("#bench-strip [data-file='bounce_bar.toml']")
    _on_stage(page, "bounce bar")
    page.click("#bench-keep")
    page.wait_for_selector("#bench-keep-dialog[open]")
    _a_run(folder, speed=9.0)   # run again while the dialog is open: not the run that was asked about
    page.wait_for_function("document.querySelector('#bench-headlines').textContent.includes('9.0 ft/s')")
    page.click("#bench-keep-go")
    page.wait_for_selector("#bench-keep-errors:not([hidden])")
    assert "ran again" in page.text_content("#bench-keep-errors")
    page.click("#bench-keep-dialog [data-close]")
    assert not (folder / "bounce_bar-kept").exists()


def test_a_kept_run_is_ticked_in_compare_and_its_stored_numbers_are_marked_kept(make_bench_page, tmp_path):
    """#354: keep a run, tick it in Compare beside an idea: the idea runs, the kept run's stored numbers are a row
    marked "kept <date>" (peak load, which it doesn't store, empty with the reason on hover), and comparing again
    starts with it ticked."""
    page = make_bench_page(_a_run)
    _on_stage(page, "bounce bar")
    page.wait_for_selector("#bench-keep:not([hidden]):not([disabled])")
    page.click("#bench-keep")
    page.wait_for_selector("#bench-keep-dialog[open]")
    page.fill("#bench-keep-name", "tight gap")
    page.press("#bench-keep-name", "Enter")
    page.wait_for_function("document.querySelector('#bench-keep').textContent === 'Kept'")
    page.click("#bench-compare")
    page.wait_for_selector("#bench-compare-dialog[open]")
    kept = "#bench-compare-list input[data-kept]"
    assert page.eval_on_selector_all(kept, "xs => xs.map(x => x.checked)") == [False]
    assert "bounce bar: tight gap" in page.text_content("#bench-compare-list")
    page.uncheck("#bench-compare-list input[value='bounce_bar.toml']")
    page.check("#bench-compare-list input[value='pinch_car.toml']")
    page.check(kept)
    day = page.evaluate("new Date(__scrimmageBench.state.results.find((r) => r.kind === 'keep').t * 1000)"
                        ".toLocaleString('en-US', { month: 'short', day: 'numeric' })")
    page.click("#bench-compare-go")
    _on_stage(page, f"Comparing pinch car and bounce bar: tight gap (kept {day})", timeout=60000)
    page.wait_for_function("document.querySelectorAll('#bench-table tbody tr').length === 2")
    rows = page.eval_on_selector_all("#bench-table tbody tr", "xs => xs.map(x => x.className)")
    assert rows == ["", "bench-row-kept"], rows
    first = page.text_content("#bench-table tbody tr.bench-row-kept td:first-child")
    assert first.startswith("bounce bar: tight gap") and page.text_content(
        "#bench-table tr.bench-row-kept .bench-kept-mark").startswith("kept "), first
    assert "not run again" in page.get_attribute("#bench-table tr.bench-row-kept", "title")
    columns = page.eval_on_selector_all("#bench-table thead th", "xs => xs.map(x => x.textContent)")
    cells = page.eval_on_selector_all("#bench-table tr.bench-row-kept td", "xs => xs.map(x => [x.textContent, x.title])")
    by = dict(zip(columns, cells))
    assert by["got out"][0] == "3" and by["jammed"][0] == "0", by
    peak = next(v for k, v in by.items() if k.startswith("peak load"))
    assert peak[0] == "" and "stored numbers" in peak[1], peak
    assert page.is_visible("#bench-table-note") and "kept" in page.text_content("#bench-table-note")
    # comparing again starts with the same ideas and kept run ticked
    page.click("#bench-compare")
    page.wait_for_selector("#bench-compare-dialog[open]")
    assert page.eval_on_selector_all(kept, "xs => xs.map(x => x.checked)") == [True]
    assert page.is_checked("#bench-compare-list input[value='pinch_car.toml']")
    page.click("#bench-compare-dialog [data-close]")
