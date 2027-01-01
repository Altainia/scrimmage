"""Browser end-to-end test of a part's rename followed into the scenario files (issue #219): the notice that lists
the scenarios (and the block tests, issue #389) still naming the old name, its "Update them" button, what it says it
changed, and the robot's Undo leaving the files as updated."""
import pytest

from test_assembler_browser import browser, make_page  # noqa: F401  (fixtures)

pytestmark = pytest.mark.browser

A = """\
config = "elevator_arm.toml"

[[step]]
mode = "auto"
duration = 1.0
  [[step.check]]
  at_end = { signal = "joint.arm.pivot.position", min = 0.5 }   # the arm is up
"""
B = """\
config = "../elevator_arm.toml"

[[step]]
mode = "teleop"
duration = 1.0
  [[step.check]]
  always = { signal = "motor.arm.pivot.current", max = 40 }
"""

NOTICE = "#notices [data-id='rename-scenarios']"


def test_rename_notice_lists_the_scenarios_and_update_them_rewrites_them(make_page, tmp_path):
    (tmp_path / "scenarios").mkdir()
    a, b = tmp_path / "a.toml", tmp_path / "scenarios" / "b.toml"
    a.write_text(A, encoding="utf-8")
    b.write_text(B, encoding="utf-8")
    page, cfg = make_page("elevator_arm.toml")

    page.click('#tree [role="treeitem"][data-name="arm"] .tree-row')
    page.wait_for_selector("#insp-name")
    v = page.evaluate("__scrimmage.state.version")
    page.fill("#insp-name", "wrist")
    page.keyboard.press("Enter")
    page.wait_for_function(f"__scrimmage.state.version > {v}")
    notice = page.locator(NOTICE)
    notice.wait_for()
    text = notice.inner_text()
    assert "These 2 scenario files use the robot and still name arm" in text, text
    assert "a.toml: joint.arm.pivot.position" in text and "scenarios/b.toml: motor.arm.pivot.current" in text, text
    assert "Undo takes back only the robot's rename, not the scenario files." in text
    assert a.read_text() == A and b.read_text() == B       # nothing written until the button

    b_changed = B.replace("max = 40", "max = 45")
    b.write_text(b_changed, encoding="utf-8")               # changed since it was listed: refused
    page.click("#rename-scenarios-update")
    page.wait_for_function(f"document.querySelector(\"{NOTICE}\").innerText.includes('Updated 1 file')")
    text = notice.inner_text()
    assert "a.toml: joint.arm.pivot.position → joint.wrist.pivot.position" in text, text
    assert notice.locator("li.refused").inner_text().startswith("scenarios/b.toml: it changed on disk"), text
    assert a.read_text() == A.replace("joint.arm.", "joint.wrist.")
    assert b.read_text() == b_changed

    # the robot's Undo takes back the rename only
    page.click(".col-title >> nth=0")
    v = page.evaluate("__scrimmage.state.version")
    page.keyboard.press("Control+z")
    page.wait_for_function(f"__scrimmage.state.version > {v}")
    assert 'name = "arm"' in cfg.read_text()
    assert a.read_text() == A.replace("joint.arm.", "joint.wrist.")


T = """\
[test]
robot = "elevator_arm.toml"
chart = ["arm.pivot"]   # the arm's angle

[[block]]
do = "move"
joint = "arm.pivot"
to = 45
unit = "deg"
"""


def test_rename_notice_lists_the_block_tests_beside_the_scenarios_and_updates_both(make_page, tmp_path):
    a, t = tmp_path / "a.toml", tmp_path / "lift.test.toml"
    a.write_text(A, encoding="utf-8")
    t.write_text(T, encoding="utf-8")
    page, cfg = make_page("elevator_arm.toml")

    page.click('#tree [role="treeitem"][data-name="arm"] .tree-row')
    page.wait_for_selector("#insp-name")
    v = page.evaluate("__scrimmage.state.version")
    page.fill("#insp-name", "wrist")
    page.keyboard.press("Enter")
    page.wait_for_function(f"__scrimmage.state.version > {v}")
    notice = page.locator(NOTICE)
    notice.wait_for()
    text = notice.inner_text()
    assert "This scenario file uses the robot and still names arm" in text, text
    assert "This test file uses the robot and still names arm" in text, text
    assert "a.toml: joint.arm.pivot.position" in text and "lift.test.toml: arm.pivot" in text, text
    assert "Undo takes back only the robot's rename, not the scenario and test files." in text, text
    assert t.read_text() == T                               # nothing written until the button

    page.click("#rename-scenarios-update")
    page.wait_for_function(f"document.querySelector(\"{NOTICE}\").innerText.includes('Updated 2 files')")
    text = notice.inner_text()
    assert "lift.test.toml: arm.pivot → wrist.pivot, arm.pivot → wrist.pivot" in text, text
    assert t.read_text() == T.replace('"arm.pivot"', '"wrist.pivot"')
    assert a.read_text() == A.replace("joint.arm.", "joint.wrist.")

    page.click(".col-title >> nth=0")
    v = page.evaluate("__scrimmage.state.version")
    page.keyboard.press("Control+z")
    page.wait_for_function(f"__scrimmage.state.version > {v}")
    assert 'name = "arm"' in cfg.read_text()
    assert t.read_text() == T.replace('"arm.pivot"', '"wrist.pivot"')
