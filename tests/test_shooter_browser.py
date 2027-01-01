"""Browser tests of the Robot tab's Shooter section (#338, headless Chromium): adding and removing [shooter], the
hopper's capacity, the stages, the intake zone (its boxes in the Units setting, and its box in the 3D view with the
bench editor's handles), the beam breaks, refusals beside their fields, and the keys shown as set in the file.

The fixtures (Chromium lookup, the Server helper) live in tests/test_assembler_browser.py.
"""
import tomllib
from pathlib import Path

import pytest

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
    # what it doesn't edit is shown as the file writes it
    assert page.text_content('.shooter-ro-text[data-key="wheels"]') == '[shooter.wheels]\npreset = "35A"\nwidth = 0.05'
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
    keys = page.eval_on_selector_all(".shooter-ro-text", "els => els.map((e) => e.dataset.key)")
    assert keys == ["lanes", "wheels", "hood", "air"]
    assert page.text_content('.shooter-ro-text[data-key="lanes"]') == "lanes = [-0.08, 0.08]"
    assert "Set in the file" in page.text_content("#shooter")
    page.wait_for_function("__scrimmage.scene && __scrimmage.scene.zone")
    light = page.evaluate("__scrimmage.scene.zone.color")
    page.click("#settings-btn")
    page.click("[data-setting='theme'][data-value='dark']")
    page.click("#settings-btn")
    page.wait_for_function("(c) => __scrimmage.scene.zone.color !== c", arg=light)
    assert page.evaluate("__scrimmage.scene.zone.color") == "#f0883e"
    assert light == "#d4660a"
