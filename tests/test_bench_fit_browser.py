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
