"""Browser tests of the Bench tab's "Fit for a robot…" (d63ee2d:docs/superpowers/specs/2026-12-21-bench-fit-design.md,
section 2): the dialog runs `bench fit` as a page job, then shows the table's chart and the line for a robot config."""
import os
import shutil
import time

import pytest

from test_assembler_browser import REPO, browser  # noqa: F401  (fixtures)
from test_bench_browser import _on_stage, make_bench_page  # noqa: F401  (fixture)

pytestmark = pytest.mark.browser


def _with_hooded(folder):
    shutil.copy(REPO / "examples" / "bench" / "hooded.toml", folder / "hooded.toml")
    now = time.time()
    os.utime(folder / "hooded.toml", (now, now))     # the newest: on stage


def test_fit_for_a_robot_runs_and_shows_the_line_to_copy(make_bench_page, tmp_path):
    page = make_bench_page(before=_with_hooded)
    _on_stage(page, "hooded")
    assert page.is_enabled("#bench-fit")
    page.click("#bench-fit")
    page.wait_for_selector("#bench-fit-dialog[open]")
    assert not page.is_visible("#bench-fit-shaft-field")          # one speed-controlled shaft: nothing to ask
    assert not page.is_visible("#bench-fit-hood-field")
    page.check("#bench-fit-hood")
    assert page.is_visible("#bench-fit-hood-field")
    assert page.input_value("#bench-fit-curve") == "hood"           # the curve named so
    page.uncheck("#bench-fit-hood")
    page.fill("#bench-fit-from", "50")
    page.fill("#bench-fit-to", "66.7")
    page.fill("#bench-fit-steps", "2")
    page.fill("#bench-fit-pieces", "1")
    page.click("#bench-fit-go")
    page.wait_for_function("document.querySelector('#bench-fit-line')?.textContent.includes('hooded.fit.toml')",
                           timeout=120000)
    assert page.text_content("#bench-fit-line") == 'fit = "hooded.fit.toml"'
    assert page.is_visible("#bench-fit-chart") and page.is_visible("#bench-fit-copy")
    assert (tmp_path / "kickoff" / "hooded.fit.toml").is_file()
    # opened again, the dialog shows the idea's fit as it is
    page.click("#bench-fit-dialog [data-close]")
    page.click("#bench-fit")
    page.wait_for_function("document.querySelector('#bench-fit-line')?.textContent.includes('hooded.fit.toml')")


def test_fit_is_off_for_an_idea_with_no_ball(make_bench_page):
    page = make_bench_page()
    _on_stage(page, "bounce bar")
    page.click("#bench-strip [data-file='pinch_car.toml']")
    _on_stage(page, "pinch car")
    assert page.is_disabled("#bench-fit")
    assert "ball" in page.get_attribute("#bench-fit", "title")


def test_the_fit_dialog_marks_a_fit_made_before_the_idea_changed(make_bench_page):
    def before(folder):
        ex = REPO / "examples" / "bench"
        shutil.copy(ex / "hooded_fuel.fit.toml", folder / "hooded_fuel.fit.toml")
        (folder / "hooded_fuel.toml").write_text((ex / "hooded_fuel.toml").read_text() + "\n# a change\n")
        now = time.time()
        os.utime(folder / "hooded_fuel.toml", (now, now))     # the newest: on stage

    page = make_bench_page(before=before)
    _on_stage(page, "hooded_fuel")
    page.click("#bench-fit")
    page.wait_for_function("document.querySelector('#bench-fit-line')?.textContent.includes('hooded_fuel.fit.toml')")
    assert page.is_visible("#bench-fit-stale")
    assert "fit it again" in page.text_content("#bench-fit-stale")


# -- Use on a robot… (#188) --------------------------------------------------------------------------------------
def test_use_on_a_robot_sets_the_robots_shooter_to_the_fit(make_bench_page, tmp_path):
    """After a fit, Use on a robot… lists the robots beside the session as Put on a robot… does: a disc shooter and a
    robot with no [shooter] are shown but can't be picked, each saying why. Open in the Robot tab opens the ball
    shooter robot with its [shooter] shooting from the fit, the path from the robot's folder, the Launcher part open
    on it; one Undo takes it back."""
    import tomllib
    from test_shooter_browser import _fixed_fit

    practice = (REPO / "configs" / "range_practice.toml").read_text(encoding="utf-8")
    robot = tmp_path / "robot.toml"

    def before(folder):
        shutil.copy(REPO / "examples" / "bench" / "hooded_fuel.toml", folder / "hooded_fuel.toml")
        _fixed_fit(folder / "hooded_fuel.fit.toml")     # the practice robot's hood is fixed
        now = time.time()
        os.utime(folder / "hooded_fuel.toml", (now, now))     # the newest: on stage
        robot.write_text(practice, encoding="utf-8")
        (tmp_path / "disc.toml").write_text((REPO / "configs" / "disc_robot.toml").read_text(encoding="utf-8"),
                                            encoding="utf-8")
        (tmp_path / "bare.toml").write_text(practice[:practice.index("# ---- The shooter")], encoding="utf-8")

    page = make_bench_page(before=before)
    start = robot.read_text(encoding="utf-8")
    _on_stage(page, "hooded_fuel")
    page.click("#bench-fit")
    page.wait_for_function("document.querySelector('#bench-fit-line')?.textContent.includes('hooded_fuel.fit.toml')")
    assert page.is_visible("#bench-fit-use")
    page.click("#bench-fit-use")
    page.wait_for_selector("#bench-fit-use-dialog[open] #bench-fit-use-robots input")
    assert not page.evaluate("document.querySelector('#bench-fit-dialog').open")
    rows = page.eval_on_selector_all(
        "#bench-fit-use-robots .bench-fit-use-robot",
        "xs => xs.map(x => [x.querySelector('span').textContent, x.querySelector('input').disabled, "
        "x.querySelector('input').checked, x.querySelector('.bench-fit-use-why')?.textContent || ''])")
    by = {r[0]: r[1:] for r in rows}
    assert set(by) == {"robot.toml", "disc.toml", "bare.toml"}, rows
    assert by["robot.toml"] == [False, True, ""], by
    assert by["disc.toml"][0] is True and "ball shooter" in by["disc.toml"][2], by
    assert by["bare.toml"][0] is True and "add one first" in by["bare.toml"][2], by
    with page.expect_navigation():
        page.click("#bench-fit-use-go")
    page.wait_for_function("window.__scrimmage && __scrimmage.mode === 'robot' && __scrimmage.state")
    page.wait_for_function("__scrimmage.state.shooter_settings?.launcher?.source === 'fit'")
    assert "use_fit" not in page.evaluate("location.hash")   # read once: a reload doesn't set it again
    sh = tomllib.loads(robot.read_text(encoding="utf-8"))["shooter"]
    assert sh["fit"] == "kickoff/hooded_fuel.fit.toml" and "wheels" not in sh and "hood" not in sh, sh
    page.wait_for_function("document.querySelector('#shooter-launcher')?.open")
    assert page.text_content("#shooter-fit-path") == "kickoff/hooded_fuel.fit.toml"
    assert page.is_checked("#shooter-source-fit")
    page.keyboard.press("Control+z")
    page.wait_for_function("__scrimmage.state.can_redo")
    assert robot.read_text(encoding="utf-8") == start
