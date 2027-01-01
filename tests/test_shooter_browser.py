"""Browser tests of the Robot tab's Shooter section (#338, #365, headless Chromium): adding and removing [shooter], the
hopper's capacity, the stages, the intake zone (its boxes in the Units setting, and its box in the 3D view with the
bench editor's handles), the beam breaks, refusals beside their fields; and the launcher's part (#365): where its
settings come from, the lanes and wheels, the setup file's values and Override, a launcher idea's lanes, and the
lanes' ghost balls in the 3D view.

The fixtures (Chromium lookup, the Server helper) live in tests/test_assembler_browser.py.
"""
import copy
import dataclasses
import tomllib
from pathlib import Path

import pytest
import tomlkit

from test_assembler_browser import Server, browser  # noqa: F401  (fixtures)
from browser_harness import close_context

pytestmark = pytest.mark.browser

ROOT = Path(__file__).resolve().parent.parent
PRACTICE = (ROOT / "configs/range_practice.toml").read_text(encoding="utf-8")
WITHOUT = PRACTICE[:PRACTICE.index("# ---- The shooter")].replace("preload = 8", "preload = 0")
IN = 0.0254


@pytest.fixture
def open_robot(browser, tmp_path, monkeypatch):
    """open_robot(text, system) -> (page on the Robot tab, the config's path)."""
    monkeypatch.setenv("SCRIMMAGE_FOLDERS", str(tmp_path / "folders.json"))
    servers, contexts, logs = [], [], []

    def make(text: str = PRACTICE):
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
        page.wait_for_function("window.__scrimmage && __scrimmage.state && __scrimmage.state.shooter_settings")
        page.wait_for_selector("#shooter-title")
        return page, cfg

    yield make
    for c in contexts:
        close_context(c)
    for s in servers:
        s.stop()
    assert not logs, f"browser errors: {logs}"


def _raw(cfg) -> dict:
    return tomllib.loads(cfg.read_text(encoding="utf-8"))


def _version(page) -> int:
    return page.evaluate("__scrimmage.state.version")


def _saved(page, v0):
    page.wait_for_function(f"__scrimmage.state.version > {v0}")


def _units(page, system):
    page.click("#settings-btn")
    page.click(f"[data-setting='units'][data-value='{system}']")
    page.click("#settings-btn")


def _type(page, sel, text):
    v = _version(page)
    page.fill(sel, text)
    page.press(sel, "Enter")
    return v


def _error(page, where, words) -> str:
    """The error shown beside field `where` once it has `words`."""
    sel = f'#shooter [data-field="[shooter]/{where}"] > .field-msgs .error'
    page.wait_for_function("([sel, w]) => [...document.querySelectorAll(sel)].some((e) => e.textContent.includes(w))",
                           arg=[sel, words])
    return next(t for t in page.eval_on_selector_all(sel, "els => els.map((e) => e.textContent)") if words in t)


def test_add_a_shooter_then_remove_it(open_robot):
    page, cfg = open_robot(WITHOUT)
    assert page.is_visible("#shooter-add") and page.input_value("#shooter-add-part") == "launcher"
    v = _version(page)
    page.click("#shooter-add")
    _saved(page, v)
    sh = _raw(cfg)["shooter"]
    assert sh["part"] == "launcher" and sh["stage"] == [{"name": "feeder", "part": "hopper_floor", "path_length": 0.3}]
    page.wait_for_selector("#shooter-remove")
    # the launcher's starters, in its part
    _open_launcher(page)
    assert page.input_value("#shooter-wheels-preset") == "35A" and page.input_value("#shooter-hood-friction") == "0.3"
    v = _version(page)
    page.click("#shooter-remove")
    _saved(page, v)
    assert "shooter" not in _raw(cfg)
    page.wait_for_selector("#shooter-add")
    page.keyboard.press("Control+z")
    page.wait_for_selector("#shooter-remove")
    assert _raw(cfg)["shooter"]["part"] == "launcher"


def test_capacity_and_stages(open_robot):
    page, cfg = open_robot()
    _units(page, "imperial")
    page.wait_for_function("document.querySelector('#shooter-stage-0-length').value === '15.748'")
    assert page.input_value("#shooter-capacity") == "12"
    _saved(page, _type(page, "#shooter-capacity", "16"))
    assert _raw(cfg)["shooter"]["hopper"]["capacity"] == 16
    # not a number: refused here, nothing sent; fewer than the preload: the loader's refusal, on the same field
    v = _type(page, "#shooter-capacity", "lots")
    assert _error(page, "hopper.capacity", "Enter") == "Enter a number." and _version(page) == v
    _type(page, "#shooter-capacity", "4")
    _error(page, "hopper.capacity", "preload")
    assert page.input_value("#shooter-capacity") == "4"      # the refused text stays to fix
    assert _raw(cfg)["shooter"]["hopper"]["capacity"] == 16
    assert page.is_hidden("#messages") or "preload" not in page.text_content("#messages")
    # a stage's length in inches
    assert page.input_value("#shooter-stage-0-length") == "15.748"
    _saved(page, _type(page, "#shooter-stage-0-length", "18"))
    assert abs(_raw(cfg)["shooter"]["stage"][0]["path_length"] - 18 * IN) < 1e-9
    _units(page, "metric")
    page.wait_for_function("document.querySelector('#shooter-stage-0-length').value === '457.2'")
    # rename, pick another part, add, move and remove
    _saved(page, _type(page, "#shooter-stage-1-name", "kicker"))
    v = _version(page)
    page.select_option("#shooter-stage-1-part", "intake")
    _saved(page, v)
    v = _version(page)
    page.click("#shooter-add-stage")
    _saved(page, v)
    assert [s["name"] for s in _raw(cfg)["shooter"]["stage"]] == ["floor", "kicker", "stage3"]
    v = _version(page)
    page.click('#shooter [aria-label="Move stage3 up"]')
    _saved(page, v)
    assert [s["name"] for s in _raw(cfg)["shooter"]["stage"]] == ["floor", "stage3", "kicker"]
    for _ in range(2):
        v = _version(page)
        page.click('#shooter [data-field="[shooter]/stage.0"] .shooter-row-tools >> text=Remove')
        _saved(page, v)
    assert [s["name"] for s in _raw(cfg)["shooter"]["stage"]] == ["kicker"]
    # the last one: the loader's refusal, under the stages
    page.click('#shooter [data-field="[shooter]/stage.0"] .shooter-row-tools >> text=Remove')
    _error(page, "stage", "at least one")
    assert len(_raw(cfg)["shooter"]["stage"]) == 1


def test_intake_zone_boxes_and_handles(open_robot):
    page, cfg = open_robot()
    _units(page, "metric")
    page.wait_for_function("document.querySelector('#shooter-intake-pos-0').value === '450'")
    assert page.input_value("#shooter-intake-size-1") == "550"
    _saved(page, _type(page, "#shooter-intake-pos-0", "500"))
    assert _raw(cfg)["shooter"]["intake"]["pos"] == [0.5, 0.0, 0.08]
    _type(page, "#shooter-intake-size-2", "0")
    _error(page, "intake.size", "size")
    # the 3D view draws it in its token's color, at its center
    page.wait_for_function("__scrimmage.scene && __scrimmage.scene.zone && __scrimmage.scene.zone.visible")
    zone = page.evaluate("__scrimmage.scene.zone")
    assert zone["size"] == [0.15, 0.55, 0.2]
    # the handles: off until the Zone handles button; three arrows and six squares, along the mount's axes
    assert page.evaluate("__scrimmage.zoneHandles.list") == []
    page.click("#view-zone-handles")
    page.wait_for_function("__scrimmage.zoneHandles.list.length === 9")
    page.evaluate("__scrimmage.frameRobot()")
    page.wait_for_timeout(200)
    kinds = sorted((x["kind"], x["axis"], x["face"]) for x in page.evaluate("__scrimmage.zoneHandles.list"))
    assert kinds == sorted([("move", a, None) for a in "xyz"] + [("face", a, f"{s}{a}") for a in "xyz" for s in "+-"])

    def handle(kind, axis, face=None) -> int:
        return page.wait_for_function("""([kind, axis, face]) => {
            const i = __scrimmage.zoneHandles.list.findIndex((h) => h.kind === kind && h.axis === axis
                && h.face === face && h.screen);
            return i >= 0 ? i + 1 : 0;
        }""", arg=[kind, axis, face]).json_value() - 1

    def drag(i, amount):
        x, y = page.evaluate(f"__scrimmage.zoneHandles.list[{i}].screen")
        tx, ty = page.evaluate(f"__scrimmage.zoneHandles.handleTo({i}, {amount})")
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(tx, ty, steps=8)
        label = page.evaluate("__scrimmage.zoneHandles.label")
        page.mouse.up()
        return label

    v = _version(page)
    assert drag(handle("move", "y"), 0.05) == "y 50 mm"
    _saved(page, v)
    page.wait_for_function("!__scrimmage.zoneHandles.settling")
    assert _raw(cfg)["shooter"]["intake"]["pos"] == [0.5, 0.05, 0.08]
    page.wait_for_function("document.querySelector('#shooter-intake-pos-1').value === '50'")
    # a face: that side moves, the other stays; size and pos in one edit, one Undo
    v = _version(page)
    assert drag(handle("face", "x", "+x"), 0.02) == "x 170 mm"
    _saved(page, v)
    page.wait_for_function("!__scrimmage.zoneHandles.settling")
    it = _raw(cfg)["shooter"]["intake"]
    assert it["size"] == [0.17, 0.55, 0.2] and it["pos"] == [0.51, 0.05, 0.08]
    page.keyboard.press("Control+z")
    page.wait_for_function("__scrimmage.state.can_redo")
    it = _raw(cfg)["shooter"]["intake"]
    assert it["size"] == [0.15, 0.55, 0.2] and it["pos"] == [0.5, 0.05, 0.08]
    # removed and added again
    v = _version(page)
    page.click("#shooter-remove-intake")
    _saved(page, v)
    page.wait_for_function("!__scrimmage.scene.zone")
    assert page.is_hidden("#view-zone-handles")
    v = _version(page)
    page.click("#shooter-add-intake")
    _saved(page, v)
    assert _raw(cfg)["shooter"]["intake"]["part"] == "intake"


def test_beam_breaks(open_robot):
    page, cfg = open_robot()
    v = _version(page)
    page.click("#shooter-add-beam")
    _saved(page, v)
    assert _raw(cfg)["shooter"]["beam_break"] == [{"at": "hopper", "dio": 0}]
    assert page.is_hidden("#shooter-beam-0-fraction")
    v = _version(page)
    page.select_option("#shooter-beam-0-at", "stage:feeder")
    _saved(page, v)
    page.wait_for_selector("#shooter-beam-0-fraction")
    assert page.input_value("#shooter-beam-0-fraction") == "0.5"
    _saved(page, _type(page, "#shooter-beam-0-fraction", "0.25"))
    assert _raw(cfg)["shooter"]["beam_break"][0]["fraction"] == 0.25
    # two lanes: pick one
    v = _version(page)
    page.select_option("#shooter-beam-0-lane", "1")
    _saved(page, v)
    v = _version(page)
    page.uncheck("#shooter-beam-0-low")
    _saved(page, v)
    assert _raw(cfg)["shooter"]["beam_break"][0] == {"at": "stage:feeder", "fraction": 0.25, "lane": 1, "dio": 0,
                                                     "active_low": False}
    # a second on the same DIO: the loader's refusal on its DIO box
    v = _version(page)
    page.click("#shooter-add-beam")
    _saved(page, v)
    _type(page, "#shooter-beam-1-dio", "0")
    _error(page, "beam_break.1.dio", "DIO 0")
    # a stage renamed: its beam break follows
    _saved(page, _type(page, "#shooter-stage-1-name", "kicker"))
    assert _raw(cfg)["shooter"]["beam_break"][0]["at"] == "stage:kicker"
    assert page.input_value("#shooter-beam-0-at") == "stage:kicker"


def test_read_only_keys_and_theme(open_robot):
    page, cfg = open_robot()
    # every key of this [shooter] is edited in the section (#365): nothing is left "set in the file"
    assert page.eval_on_selector_all(".shooter-ro-text", "els => els.length") == 0
    assert "Set in the file" not in page.text_content("#shooter")
    page.wait_for_function("__scrimmage.scene && __scrimmage.scene.zone")
    light = page.evaluate("__scrimmage.scene.zone.color")
    page.click("#settings-btn")
    page.click("[data-setting='theme'][data-value='dark']")
    page.click("#settings-btn")
    page.wait_for_function("(c) => __scrimmage.scene.zone.color !== c", arg=light)
    assert page.evaluate("__scrimmage.scene.zone.color") == "#f0883e"
    assert light == "#d4660a"


# -- the launcher (#365) ------------------------------------------------------------------------------------------
def _open_launcher(page):
    if not page.evaluate("document.querySelector('#shooter-launcher').open"):
        page.click("#shooter-launcher > summary")
    page.wait_for_function("__scrimmage.state && document.querySelector('#shooter-launcher').open")


def _fixed_fit(path: Path) -> None:
    from scrimmage.bench.fitfile import load_fit, write_fit
    fit = load_fit(ROOT / "examples" / "bench" / "hooded_fuel.fit.toml")
    pts = tuple(dataclasses.replace(p, hood_deg=None) for p in fit.points if p.hood_deg == fit.points[0].hood_deg)
    write_fit(dataclasses.replace(fit, hood="fixed", hood_curve=None, points=pts), path)


def test_lanes_typed_in_inches_round_trip(open_robot):
    page, cfg = open_robot()
    _units(page, "imperial")
    _open_launcher(page)
    page.wait_for_function("document.querySelector('#shooter-lane-1').value === '3.15'")
    assert page.is_checked("#shooter-wheels-follow")
    _saved(page, _type(page, "#shooter-lane-1", "3.25"))
    sh = _raw(cfg)["shooter"]
    assert abs(sh["lanes"][1] - 3.25 * IN) < 1e-6 and sh["wheels"]["positions"] == sh["lanes"]
    page.reload()
    page.wait_for_selector("#shooter-title")
    _open_launcher(page)      # kept open across the reload
    assert page.input_value("#shooter-lane-1") == "3.25"
    _saved(page, _type(page, "#shooter-lane-1", "3.15"))
    assert abs(_raw(cfg)["shooter"]["lanes"][1] - 0.08001) < 1e-6
    page.reload()
    page.wait_for_selector("#shooter-title")
    _open_launcher(page)
    assert page.input_value("#shooter-lane-1") == "3.15"


def test_wheel_under_each_lane_follows_lanes(open_robot):
    page, cfg = open_robot()
    _units(page, "metric")
    _open_launcher(page)
    page.wait_for_function("document.querySelector('#shooter-lane-0').value === '-80'")
    assert page.is_hidden("#shooter-wheel-0")      # the wheels follow the lanes: no list of their own
    _saved(page, _type(page, "#shooter-lane-0", "-90"))
    sh = _raw(cfg)["shooter"]
    assert sh["lanes"] == [-0.09, 0.08] and sh["wheels"]["positions"] == [-0.09, 0.08]
    page.click("#undo")
    page.wait_for_function("__scrimmage.state.can_redo")
    sh = _raw(cfg)["shooter"]
    assert sh["lanes"] == [-0.08, 0.08] and sh["wheels"]["positions"] == [-0.08, 0.08]
    # unticked: the wheels' own list, the lanes alone
    page.wait_for_selector("#shooter-wheels-follow")
    page.uncheck("#shooter-wheels-follow")
    page.wait_for_selector("#shooter-wheel-1")
    _saved(page, _type(page, "#shooter-lane-0", "-100"))
    sh = _raw(cfg)["shooter"]
    assert sh["lanes"] == [-0.1, 0.08] and sh["wheels"]["positions"] == [-0.08, 0.08]
    _saved(page, _type(page, "#shooter-wheel-1", "60"))
    assert _raw(cfg)["shooter"]["wheels"]["positions"] == [-0.08, 0.06]
    # a lane removed and added again, a ball's diameter past the last
    v = _version(page)
    page.click("#shooter-lane-1-remove")
    _saved(page, v)
    assert _raw(cfg)["shooter"]["lanes"] == [-0.1]
    v = _version(page)
    page.click("#shooter-lane-add")
    _saved(page, v)
    assert _raw(cfg)["shooter"]["lanes"] == [-0.1, 0.0501]
    # the tread: Custom starts from the preset's numbers
    v = _version(page)
    page.select_option("#shooter-wheels-preset", "custom")
    _saved(page, v)
    page.wait_for_selector("#shooter-wheels-durometer")
    assert page.input_value("#shooter-wheels-durometer") == "35" and page.input_value("#shooter-wheels-friction") == "0.95"
    w = _raw(cfg)["shooter"]["wheels"]
    assert "preset" not in w and w["durometer"] == 35.0


def test_refusal_beside_lanes(open_robot):
    page, cfg = open_robot()
    _units(page, "metric")
    _open_launcher(page)
    page.wait_for_function("document.querySelector('#shooter-lane-0').value === '-80'")
    _type(page, "#shooter-lane-1", "-70")
    msg = _error(page, "lanes.1", "closer than the ball")
    assert "apart" in msg
    assert page.input_value("#shooter-lane-1") == "-70"      # the refused text stays to fix
    assert _raw(cfg)["shooter"]["lanes"] == [-0.08, 0.08]


def test_source_fit_hides_wheels_and_hood_and_undo(open_robot, tmp_path):
    _fixed_fit(tmp_path / "shooter.fit.toml")
    page, cfg = open_robot()
    _open_launcher(page)
    start = cfg.read_text(encoding="utf-8")
    # picking a file: Cancel keeps where the settings come from
    page.check("#shooter-source-setup")
    page.wait_for_selector("#shooter-pick-dialog[open] #shooter-pick-list .start-item")
    page.click("#shooter-pick-cancel")
    page.wait_for_function("document.querySelector('#shooter-source-inline').checked")
    assert cfg.read_text(encoding="utf-8") == start
    page.check("#shooter-source-fit")
    page.wait_for_selector('#shooter-pick-dialog[open] [data-entry="shooter.fit.toml"]')
    v = _version(page)
    page.click('#shooter-pick-dialog [data-entry="shooter.fit.toml"]')
    _saved(page, v)
    sh = _raw(cfg)["shooter"]
    assert sh["fit"] == "shooter.fit.toml" and "wheels" not in sh and "hood" not in sh
    page.wait_for_selector("#shooter-fit-sets")
    assert page.is_hidden("#shooter-wheels-preset") and page.is_visible("#shooter-air-preset")
    assert page.text_content("#shooter-fit-path") == "shooter.fit.toml"
    page.keyboard.press("Control+z")
    page.wait_for_function("__scrimmage.state.can_redo")
    assert cfg.read_text(encoding="utf-8") == start
    page.wait_for_selector("#shooter-wheels-preset")
    assert page.is_checked("#shooter-source-inline")


def test_setup_override_and_back(open_robot, tmp_path):
    (tmp_path / "launcher.toml").write_text('[hood]\nfriction = 0.4\nflare_deg = 25.0\n[goal]\ndistance = 3.0\n'
                                            'height = 2.0\ndiameter = 1.0\n', encoding="utf-8")
    text = PRACTICE.replace('part = "launcher"\nlanes', 'part = "launcher"\nsetup = "launcher.toml"\nlanes', 1)
    page, cfg = open_robot(text.replace('[shooter.hood]\nfriction = 0.3\n', ""))
    _open_launcher(page)
    assert page.is_checked("#shooter-source-setup")
    assert page.text_content("#shooter-setup-path") == "launcher.toml"
    assert page.text_content("#shooter-hood-friction-file") == "0.4 (from launcher.toml)"
    v = _version(page)
    page.click("#shooter-override-hood-friction")
    _saved(page, v)
    assert _raw(cfg)["shooter"]["hood"] == {"friction": 0.4}
    page.wait_for_selector("#shooter-hood-friction")
    _saved(page, _type(page, "#shooter-hood-friction", "0.5"))
    assert _raw(cfg)["shooter"]["hood"] == {"friction": 0.5}
    v = _version(page)
    page.click("#shooter-unset-hood-friction")
    _saved(page, v)
    assert "hood" not in _raw(cfg)["shooter"]
    page.wait_for_selector("#shooter-override-hood-friction")
    # In this file: the file's values written here
    v = _version(page)
    page.check("#shooter-source-inline")
    _saved(page, v)
    sh = _raw(cfg)["shooter"]
    assert "setup" not in sh and sh["hood"] == {"friction": 0.4, "flare_deg": 25.0}


def test_launcher_part_shows_one_per_inlet(open_robot, tmp_path):
    from handoff_fixtures import LAUNCH, handoff_cfg
    idea = tmp_path / "idea"
    idea.mkdir()
    text = tomlkit.dumps(copy.deepcopy(handoff_cfg(idea, launcher=LAUNCH)))
    (tmp_path / "shooter.toml").write_text(LAUNCH, encoding="utf-8")
    page, cfg = open_robot(text)
    _open_launcher(page)
    assert "one per inlet (1)" in page.text_content('#shooter [data-field="[shooter]/lanes"]')
    assert page.is_hidden("#shooter-lane-add") and page.is_hidden("#shooter-source-inline")
    assert page.is_hidden("#shooter-wheels-preset") and page.is_visible("#shooter-air-preset")
    page.click('#shooter .shooter-handoff[data-part="shooter"]')
    page.wait_for_function("__scrimmage.selected === 'shooter'")
    page.wait_for_selector("#insp-handoff")


def test_lane_ghosts_drawn_while_section_open(open_robot):
    page, cfg = open_robot()
    page.wait_for_function("__scrimmage.scene && __scrimmage.scene.launcherMarks")
    marks = page.evaluate("__scrimmage.scene.launcherMarks")
    assert len(marks["lanes"]) == 2 and len(marks["wheels"]) == 2
    assert not any(x["visible"] for x in marks["lanes"] + marks["wheels"])
    _open_launcher(page)
    page.wait_for_function("__scrimmage.scene.launcherMarks.lanes.every((x) => x.visible)")
    m = page.evaluate("__scrimmage.view.launcher_marks")
    lift = (m["wheel_diameter"] + m["ball_diameter"]) / 2
    for lane, ghost in zip(m["lanes"], page.evaluate("__scrimmage.scene.launcherMarks.lanes")):
        want = [o + a * lane + u * lift for o, a, u in zip(m["origin"], m["axis"], m["up"])]
        assert all(abs(x - y) < 1e-6 for x, y in zip(ghost["pos"], want)), (ghost, want)
    page.click("#shooter-launcher > summary")
    page.wait_for_function("__scrimmage.scene.launcherMarks.lanes.every((x) => !x.visible)")


def test_hover_lane_box_highlights_ghost(open_robot):
    page, cfg = open_robot()
    _open_launcher(page)
    page.wait_for_function("__scrimmage.scene && __scrimmage.scene.launcherMarks && "
                           "__scrimmage.scene.launcherMarks.lanes.every((x) => x.visible)")
    page.hover("#shooter-lane-1")
    page.wait_for_function("__scrimmage.scene.launcherMarks.lanes[1].highlighted")
    assert not page.evaluate("__scrimmage.scene.launcherMarks.lanes[0].highlighted")
    light = page.evaluate("__scrimmage.scene.launcherMarks.lanes[1].color")
    page.hover("#shooter-title")
    page.wait_for_function("!__scrimmage.scene.launcherMarks.lanes[1].highlighted")
    # the theme's color
    page.click("#settings-btn")
    page.click("[data-setting='theme'][data-value='dark']")
    page.click("#settings-btn")
    page.wait_for_function("(c) => __scrimmage.scene.launcherMarks.lanes[0].color !== c", arg=light)
    assert page.evaluate("__scrimmage.scene.launcherMarks.lanes[0].color") == "#ff7eb6"
