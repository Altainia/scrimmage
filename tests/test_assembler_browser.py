"""Browser end-to-end tests of `scrimmage edit` (headless Chromium through Playwright).

Marked `browser`; the headless Chromium (the `browser` fixture), and when these tests skip or fail for want of
it, are in browser_harness.py.

The docs' screenshots are made by tools/screenshots.py.
"""
import atexit
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from browser_harness import GL_ARGS, _unavailable, browser, close_context, page_units  # noqa: F401  (the fixture; see there)
from deadline_plugin import at_deadline

pytestmark = pytest.mark.browser

REPO = Path(__file__).resolve().parent.parent


class Server:
    """`scrimmage edit --no-browser` in a child process. Every one started is stopped when pytest exits, in case a
    test that started it never got to its own stop()."""
    running: set = set()

    def __init__(self, cfg: Path | None, *extra: str, cwd: Path | None = None, before: tuple = (),
                 launcher: tuple = ("-m", "scrimmage")):
        """`before`: options that go ahead of the command (--units, --language). `launcher`: what runs scrimmage's
        command line (a script of the test's own that sets something up first, with its arguments)."""
        self.proc = subprocess.Popen(
            [sys.executable, *launcher, *before, "edit", *([str(cfg)] if cfg else []), "--no-browser", *extra],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=cwd or cfg.parent)
        Server.running.add(self)
        lines: queue.Queue = queue.Queue()
        threading.Thread(target=lambda: [lines.put(ln) for ln in self.proc.stdout], daemon=True).start()
        self.url = None
        self.output = ""
        try:
            while self.url is None:
                ln = lines.get(timeout=60)
                self.output += ln
                m = re.search(r"http://127\.0\.0\.1:\d+/#token=\S+", ln)
                if m:
                    self.url = m.group(0)
        except queue.Empty:
            self.stop()
            raise AssertionError(f"edit printed no URL:\n{self.output}")

    def stop(self):
        Server.running.discard(self)
        self.proc.terminate()
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            self.proc.kill()


    @classmethod
    def kill_all(cls):
        """Kill every one still running at once (a browser test's deadline: the run ends right after)."""
        for s in list(cls.running):
            s.proc.kill()


atexit.register(lambda: [s.stop() for s in list(Server.running)])
at_deadline(Server.kill_all)   # the deadline's os._exit skips atexit


@pytest.fixture
def make_page(browser, tmp_path):
    """make_page(config_name_or_None, *extra_args, subdir=None) -> (page, config path); everything is torn down
    afterwards. With `subdir` the config goes in tmp_path/subdir and the server runs in tmp_path."""
    servers, contexts, logs = [], [], []

    def make(src: str | None, *extra: str, viewport=(1400, 900), subdir: str | None = None):
        folder = tmp_path / subdir if subdir else tmp_path
        folder.mkdir(exist_ok=True)
        cfg = folder / (src or "robot.toml")
        if src:
            shutil.copy(REPO / "configs" / src, cfg)
        srv = Server(cfg, *extra, cwd=tmp_path)
        servers.append(srv)
        ctx = browser.new_context(viewport={"width": viewport[0], "height": viewport[1]})
        contexts.append(ctx)
        page = ctx.new_page()
        page.set_default_timeout(20000)
        page.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
        # switching between a robot and a part (Import CAD..., "Back to the robot") makes the old one's polls answer
        # 404 ("no robot is open", "no part is open") just before the page reloads
        page.on("console", lambda m: logs.append(f"console.{m.type}: {m.text} ({m.location.get('url') or '?'})")
                if m.type == "error" and not ("404" in m.text and re.search(
                    r"/api/(part/state|robot/(state|view))", m.location.get("url") or "")) else None)
        page.goto(srv.url)
        page.wait_for_function("window.__scrimmage && __scrimmage.state && __scrimmage.scene && __scrimmage.scene.meshes > 0")
        return page, cfg

    yield make
    for c in contexts:
        close_context(c)
    for s in servers:
        s.stop()
    assert not logs, f"browser errors: {logs}"


def _add_arm(page, attach: str = "drive.top"):
    v0 = page.evaluate("__scrimmage.state.version")
    page.click('button[aria-label="Add arm"]')
    page.wait_for_selector("#add-dialog[open]")
    page.select_option("#add-attach", attach)
    page.click("#add-ok")
    page.wait_for_function(f"__scrimmage.state.version > {v0} && __scrimmage.state.parts.some(p => p.name === 'arm')")
    page.wait_for_function("__scrimmage.scene.instances.includes('arm')")


def _problems(page) -> str:
    return page.inner_text("#problems")


def _undo(page):
    v = page.evaluate("__scrimmage.state.version")
    page.click("#undo")
    page.wait_for_function(f"__scrimmage.state.version > {v}")


def test_add_arm_set_id_invalid_id_undo_and_pick(make_page, tmp_path):
    page, cfg = make_page("kitbot.toml")
    shots = tmp_path / "shots"
    shots.mkdir()
    base_instances = set(page.evaluate("__scrimmage.scene.instances"))
    assert "arm" not in base_instances
    problems0 = _problems(page)

    # add an arm at drive.top through the dialog
    _add_arm(page)
    assert "arm" in page.evaluate("__scrimmage.scene.instances")
    assert 'name = "arm"' in cfg.read_text()
    problems1 = _problems(page)
    assert problems1 != problems0, "an arm without a motor id should change the problem count"

    # its pivot id
    page.fill("#insp-id-pivot", "PWM:3")
    page.keyboard.press("Enter")
    page.wait_for_function("__scrimmage.state.parts.find(p => p.name === 'arm').ids.pivot === 'PWM:3'")
    text = cfg.read_text()
    assert "PWM:3" in text
    assert _problems(page) != problems1, "setting the id should change the warning count"
    assert "arm" in page.evaluate("__scrimmage.scene.instances")
    page.screenshot(path=str(shots / "arm-added.png"))

    # an invalid id: a field error, file byte-identical
    before = cfg.read_bytes()
    page.fill("#insp-id-pivot", "TalonFX")
    page.keyboard.press("Enter")
    err = page.locator('[data-field="arm/ids:pivot"] .error')
    err.wait_for()
    assert err.inner_text().strip()
    assert cfg.read_bytes() == before
    assert page.evaluate("__scrimmage.state.parts.find(p => p.name === 'arm').ids.pivot") == "PWM:3"

    # Ctrl+Z (outside a text field) undoes the id; the file loses it
    page.click(".col-title >> nth=0")
    v = page.evaluate("__scrimmage.state.version")
    page.keyboard.press("Control+z")
    page.wait_for_function(f"__scrimmage.state.version > {v}")
    assert "PWM:3" not in cfg.read_text()
    assert "arm" in page.evaluate("__scrimmage.scene.instances")

    # a second part by clicking a mount triad in the 3D view
    v = page.evaluate("__scrimmage.state.version")
    page.click('button[aria-label="Add elevator"]')
    page.wait_for_selector("#add-dialog[open]")
    page.click("#add-pick")
    page.wait_for_selector("#pick-banner:not([hidden])")
    page.wait_for_timeout(300)
    target = page.evaluate("__scrimmage.screenPos('drive.top')")
    page.mouse.click(target["x"], target["y"])
    page.wait_for_selector("#add-dialog[open]")
    assert page.input_value("#add-attach") == "drive.top"
    page.click("#add-ok")
    page.wait_for_function(f"__scrimmage.state.version > {v} && __scrimmage.scene.instances.length > {len(base_instances) + 1}")
    names = [p["name"] for p in page.evaluate("__scrimmage.state.parts")]
    assert len(names) == len(base_instances) + 2
    page.screenshot(path=str(shots / "two-parts.png"))
    assert (shots / "two-parts.png").stat().st_size > 5000

    # undo removes the elevator again (the view follows the state)
    _undo(page)
    page.wait_for_function(f"__scrimmage.scene.instances.length === {len(base_instances) + 1}")
    assert "elevator" not in page.evaluate("__scrimmage.scene.instances")


def test_new_swerve_page_has_five_instances(make_page):
    page, cfg = make_page(None, "--new", "swerve")
    assert len(page.evaluate("__scrimmage.scene.instances")) == 5
    assert page.evaluate("__scrimmage.scene.meshes") > 0
    assert "swerve" in cfg.read_text()
    assert page.inner_text("#file-path").startswith("robot.toml")


def test_the_robot_view_turns_and_pans_about_the_point_under_the_pointer(make_page):
    page, _ = make_page(None, "--new", "swerve")
    pos = page.evaluate("__scrimmage.screenPos('drive')")
    assert pos, "the chassis is not on screen"
    x, y = pos["x"], pos["y"]
    on_screen = "(p) => { const s = __scrimmage.screenOf(p); return [s.x, s.y]; }"
    page.mouse.move(x, y)
    page.mouse.down()
    pivot = page.evaluate("__scrimmage.pivot()")
    assert pivot is not None
    for k in range(1, 9):
        page.mouse.move(x + 8 * k, y + 3 * k)
    page.mouse.up()
    sx, sy = page.evaluate(on_screen, pivot)
    assert abs(sx - x) < 1.5 and abs(sy - y) < 1.5, (sx, sy, x, y)
    page.mouse.move(x, y)
    page.mouse.down(button="right")
    pivot = page.evaluate("__scrimmage.pivot()")
    page.mouse.move(x - 30, y + 10)
    page.mouse.move(x - 60, y + 20)
    page.mouse.up(button="right")
    sx, sy = page.evaluate(on_screen, pivot)
    assert abs(sx - (x - 60)) < 3 and abs(sy - (y + 20)) < 3, (sx, sy)


# WCAG AA contrast of every piece of visible text under a root: {lum(cssColor), check(root) -> [failures]}. The
# background is the nearest ancestor's opaque one (a translucent one is blended over the one under it). Disabled
# controls are exempt (as WCAG says); large text (24 px, or 18.66 px bold) needs 3:1, the rest 4.5:1. The Test tab's
# blocks are SVG (Blockly): their text is checked by its fill on the box behind it (a field's translucent box over the
# block, the block, or the palette's or the test's background); blocks(root) counts the block texts it checked.
CONTRAST_JS = r"""{
  parse(c) { const m = String(c).match(/[\d.]+/g) || [0, 0, 0, 0]; return [+m[0], +m[1], +m[2], m.length > 3 ? +m[3] : 1]; },
  lum(c) {
    const [r, g, b] = this.parse(c).slice(0, 3).map((x) => x / 255).map((x) => x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4);
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  },
  bgOf(el) {
    const layers = [];
    for (let e = el; e; e = e.parentElement) {
      const c = this.parse(getComputedStyle(e).backgroundColor);
      if (c[3] > 0) { layers.push(c); if (c[3] >= 1) break; }
    }
    let out = [255, 255, 255];
    for (const [r, g, b, a] of layers.reverse()) out = [r * a + out[0] * (1 - a), g * a + out[1] * (1 - a), b * a + out[2] * (1 - a)];
    return `rgb(${out.join(",")})`;
  },
  ratio(a, b) { const x = this.lum(a), y = this.lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); },
  blockBg(el) {
    const layers = [];
    const field = el.parentElement && el.parentElement.closest(".blocklyField");
    const rect = field && [...field.children].find((c) => c.matches("rect.blocklyFieldRect"));
    if (rect && getComputedStyle(rect).display !== "none") layers.push([getComputedStyle(rect).fill, +getComputedStyle(rect).fillOpacity]);
    const block = el.closest(".blocklyBlock");
    const path = block && [...block.children].find((c) => c.matches("path.blocklyPath"));
    const under = path || el.closest("svg").querySelector(".blocklyFlyoutBackground, .blocklyMainBackground");
    const fill = getComputedStyle(under).fill;   // the test's background may be a grid pattern: then the page's
    layers.push([fill.startsWith("rgb") ? fill : this.bgOf(el.closest(".injectionDiv")), 1]);
    let out = [255, 255, 255];
    for (const [c, a] of layers.reverse()) { const [r, g, b] = this.parse(c); out = [r * a + out[0] * (1 - a), g * a + out[1] * (1 - a), b * a + out[2] * (1 - a)]; }
    return `rgb(${out.join(",")})`;
  },
  blocks(root, bad = []) {
    let n = 0;
    for (const el of root.querySelectorAll(".injectionDiv svg text")) {
      const text = [...el.childNodes].filter((c) => c.nodeType === 3).map((c) => c.textContent).join("").trim();
      if (!text || !el.checkVisibility() || el.closest(".blocklyDisabled")) continue;
      n++;
      const fg = getComputedStyle(el).fill, bg = this.blockBg(el), r = this.ratio(fg, bg);
      if (r < 4.5) bad.push(`block text "${text.slice(0, 30)}" ${fg} on ${bg}: ${r.toFixed(2)}`);
    }
    return n;
  },
  check(root) {
    const bad = [];
    this.blocks(root, bad);
    for (const el of [root, ...root.querySelectorAll("*")]) {
      if (!el.checkVisibility || !el.checkVisibility()) continue;
      if (el.closest(".injectionDiv svg")) continue;   // Blockly's SVG: blocks() did it
      if (el.closest(":disabled, [aria-disabled='true']") || el.matches("canvas, svg, option")) continue;
      const text = [...el.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent).join("").trim()
        || (el.matches("input:not([type=checkbox]):not([type=radio]), select") ? (el.value || el.placeholder || "x") : "");
      if (!text) continue;
      const cs = getComputedStyle(el);
      const fg = el.matches("input") && !el.value ? getComputedStyle(el, "::placeholder").color : cs.color;
      const size = parseFloat(cs.fontSize), bold = Number(cs.fontWeight) >= 700;
      const need = size >= 24 || (bold && size >= 18.66) ? 3 : 4.5;
      const r = this.ratio(fg, this.bgOf(el));
      if (r < need) bad.push(`${el.tagName.toLowerCase()}${el.id ? "#" + el.id : ""}.${el.className} "${text.slice(0, 30)}" ${fg} on ${this.bgOf(el)}: ${r.toFixed(2)}`);
    }
    return bad;
  },
}"""


def test_placeholder_contrast_meets_wcag_aa(make_page):
    page, _ = make_page("kitbot.toml")
    page.evaluate("document.querySelector('#view').insertAdjacentHTML('beforeend', '<p class=\"view-placeholder\" id=\"probe\">x</p>')")
    for scheme in ("light", "dark"):
        page.emulate_media(color_scheme=scheme)
        assert page.evaluate(f"({CONTRAST_JS}).check(document.querySelector('#probe'))") == [], scheme


def test_cg_text_and_marker(make_page):
    """The status bar says where the robot's CG is; the 3D view's CG button draws an orange marker there (and the text
    meets WCAG AA in both themes)."""
    page, _ = make_page("kitbot.toml")
    page.wait_for_function("document.querySelector('#cg').textContent.startsWith('CG: ')")
    com = page.evaluate("__scrimmage.state.com")
    # inches (the default, Imperial) to 0.1 in
    assert re.fullmatch(r"CG: \d+\.\d in up, \d+\.\d in (forward|back)", page.inner_text("#cg"))
    assert page.inner_text("#cg").startswith(f"CG: {com['height'] / 0.0254:.1f} in up, ")
    # left/right shows from 0.1 in (1 mm); each side comes from the rounded value (never "0.0 in back")
    cases = "[[0.31, 0.02, 0.03], [0.31, -0.001, -0.001], [0.2, -0.005, -0.012], [0.2, 0.001, 0.006]]"
    texts = page.evaluate(f"""async () => {{ const {{ cgText }} = await import('./app.js');
      return {cases}.map(([height, forward, left]) => cgText({{ height, forward, left }})); }}""")
    assert texts == ["CG: 12.2 in up, 0.8 in forward, 1.2 in left", "CG: 12.2 in up, 0.0 in forward",
                     "CG: 7.9 in up, 0.2 in back, 0.5 in right", "CG: 7.9 in up, 0.0 in forward, 0.2 in left"]
    # Metric: to 1 mm, and the status bar follows the setting at once
    page.evaluate("async () => (await import('./units.js')).set('metric')")
    page.wait_for_function("document.querySelector('#cg').textContent.includes(' mm up')")
    assert page.inner_text("#cg").startswith(f"CG: {com['height'] * 1000:.0f} mm up, ")
    texts = page.evaluate("""async () => { const { cgText } = await import('./app.js');
      return [[0.31, 0.02, 0.03], [0.31, -0.0004, -0.0004]].map(([height, forward, left]) => cgText({ height, forward, left })); }""")
    assert texts == ["CG: 310 mm up, 20 mm forward, 30 mm left", "CG: 310 mm up, 0 mm forward"]
    assert page.evaluate("__scrimmage.scene.cg") is False and page.get_attribute("#view-cg", "aria-pressed") == "false"
    page.click("#view-cg")
    page.wait_for_function("__scrimmage.scene.cg === true")
    assert page.get_attribute("#view-cg", "aria-pressed") == "true"
    for scheme in ("light", "dark"):
        page.emulate_media(color_scheme=scheme)
        assert page.evaluate(f"({CONTRAST_JS}).check(document.querySelector('#statusbar'))") == [], scheme
    page.click("#view-cg")
    page.wait_for_function("__scrimmage.scene.cg === false")


def test_import_cad_from_the_library_places_it_by_cad(make_page, tmp_path, monkeypatch):
    """Import CAD... opens "New part from CAD" for this robot; Back to the robot opens it again, and the new part folder
    added from the library goes on the chassis where the CAD has it (Reset to CAD puts it back after a nudge)."""
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path / "cache"))
    shutil.copy(REPO / "tests" / "data" / "cad" / "climber.step", tmp_path / "climber.step")
    page, cfg = make_page("kitbot.toml")
    page_units(page, "metric")      # the nudge below is 10 mm
    page.click("#lib-import-cad")
    page.wait_for_selector("#start-cad-for")
    page.click("#start-cad-browse-btn")
    page.click('#start-cad-browse [data-entry="climber.step"]')
    page.wait_for_function("window.__scrimmagePart && __scrimmagePart.store.state"
                           " && __scrimmagePart.store.state.build.state === 'idle' && __scrimmagePart.store.state.parts.length")
    assert (tmp_path / "parts" / "climber" / "import-origin.toml").is_file()
    page.click("#back-robot")
    page.wait_for_function("window.__scrimmage && __scrimmage.mode === 'robot' && __scrimmage.state && __scrimmage.scene"
                           " && __scrimmage.scene.meshes > 0")
    page.click('button[aria-label="Add climber (folder)"]')
    page.wait_for_selector("#add-dialog[open]")
    assert page.input_value("#add-attach") == "drive.chassis"
    assert page.is_visible("#add-cad-hint")
    v = page.evaluate("__scrimmage.state.version")
    page.click("#add-ok")
    page.wait_for_function(f"__scrimmage.state.version > {v} && __scrimmage.state.parts.some(p => p.name === 'climber')")
    page.wait_for_selector("#insp-cad")
    assert page.inner_text("#insp-cad") == "Placed where the CAD has it"
    assert page.is_disabled("#insp-cad-reset")
    assert 'attach = "drive.chassis"' in cfg.read_text()
    page.click('#inspector [aria-label="Increase z by 10 mm"]')     # one click, one edit: no typing to lose
    page.wait_for_function("document.querySelector('#insp-cad').textContent === 'Moved from where the CAD has it'")
    page.click("#insp-cad-reset")
    page.wait_for_function("document.querySelector('#insp-cad').textContent === 'Placed where the CAD has it'")
    assert page.evaluate("__scrimmage.state.parts.find(p => p.name === 'climber').pos") == [0, 0, 0]


def _split_climber(folder: Path) -> None:
    """parts/ in `folder`: the climber split as a student would in the Part tab: part `base` (the base plate, arm_B on
    a hinge; its folder stays parts/climber) and part `right_arm` (the hook welded to arm_B, then made its own part)."""
    from scrimmage.cad.build import build_parts, write_parts
    from scrimmage.cad.edits import apply_edit
    from scrimmage.cad.settings import new_import, write_import
    from scrimmage.cad.source import load_source
    step = folder / "climber.step"
    shutil.copy(REPO / "tests" / "data" / "cad" / "climber.step", step)
    src = load_source(step)
    imp = new_import(src, "climber", step, folder / "parts")
    for op, args in (("set_part", {"body": "base_plate", "part": "base"}),
                     ("set_joint", {"body": "arm_B", "parent": "base_plate",
                                    "joint": {"kind": "hinge", "anchor": [0.24, 0.1, 0.01], "axis": [0, 1, 0]}}),
                     ("set_joint", {"body": "hook_assy_2", "parent": "arm_B", "joint": None}),
                     ("set_part", {"body": "hook_assy_2", "part": "right_arm"})):
        imp = apply_edit(imp, op, args)[0]
    path = folder / "parts" / "climber.import.toml"
    write_parts(build_parts(imp, src), imp, path)
    write_import(imp, path)


def test_second_part_from_an_import_hangs_where_the_cad_has_it(make_page, tmp_path):
    """Adding base, then right_arm: the dialog preselects drive.chassis, then base.arm_B (what the CAD hangs the hook
    on), and every body lands at its CAD position. Fixed to the chassis instead, the panel says so plainly."""
    import tomllib
    import mujoco
    import numpy as np
    from scrimmage.parts.assemble import assemble
    _split_climber(tmp_path)
    page, cfg = make_page("kitbot.toml")
    for name, target in (("base", "drive.chassis"), ("right_arm", "base.arm_B")):
        page.click(f'button[aria-label="Add {name} (folder)"]')
        page.wait_for_selector("#add-dialog[open]")
        assert page.input_value("#add-attach") == target
        v = page.evaluate("__scrimmage.state.version")
        page.click("#add-ok")
        page.wait_for_function(f"__scrimmage.state.version > {v} && __scrimmage.state.parts.some(p => p.name === {name!r})")
        page.wait_for_selector("#insp-cad")
        assert page.inner_text("#insp-cad") == "Placed where the CAD has it"
        assert page.locator("#insp-cad-hangs").count() == 0

    # each body, in the world, is at its CAD origin (the robot frame on the chassis)
    w = assemble(tomllib.loads(cfg.read_text()), cfg.parent)
    m, d = w.model, mujoco.MjData(w.model)
    mujoco.mj_kinematics(m, d)
    bid = lambda n: mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, n)
    origin, rot = d.xpos[bid("drive.chassis")], d.xmat[bid("drive.chassis")].reshape(3, 3)
    for inst, folder in (("base", "climber"), ("right_arm", "right_arm")):
        origins = tomllib.loads((tmp_path / "parts" / folder / "import-origin.toml").read_text())["origins"]
        for body, o in origins.items():
            assert np.allclose(d.xpos[bid(f"{inst}.{body}")], origin + rot @ np.array(o), atol=1e-6), (inst, body)
    assert set(origins) == {"hook_assy_2"} and "arm_B" in tomllib.loads(
        (tmp_path / "parts" / "climber" / "import-origin.toml").read_text())["origins"]

    # fixed to the chassis, the hook is in place but won't ride the arm: the panel says where the CAD hangs it
    v = page.evaluate("__scrimmage.state.version")
    page.select_option("#insp-attach", "drive.chassis")
    page.wait_for_function(f"__scrimmage.state.version > {v}")
    page.click("#insp-cad-reset")
    page.wait_for_function("document.querySelector('#insp-cad').textContent === 'Placed where the CAD has it'")
    assert page.inner_text("#insp-cad-hangs") == "In the CAD this hangs on base.arm_B; it's fixed to the chassis here."


def test_pick_mode_cancels_when_config_goes_read_only(make_page):
    page, cfg = make_page("kitbot.toml")
    page.click('button[aria-label="Add arm"]')
    page.wait_for_selector("#add-dialog[open]")
    page.click("#add-pick")
    page.wait_for_selector("#pick-banner:not([hidden])")
    assert page.evaluate("document.body.classList.contains('picking')")
    # break the file behind the page's back (an unparseable file makes the config read-only)
    cfg.write_text("this is = not [valid toml\n")
    page.wait_for_function("__scrimmage.state.read_only", timeout=30000)
    page.wait_for_selector("#pick-banner", state="hidden")
    assert not page.evaluate("document.body.classList.contains('picking')")


def test_an_invalid_robot_is_fixed_on_the_field_its_error_is_about(make_page):
    """A robot file with an error isn't read-only (#183): the error shows beside its box in the inspector, and
    fixing it there writes the file."""
    page, cfg = make_page("kitbot.toml")
    page_units(page, "metric")
    good = cfg.read_text()
    cfg.write_text(good.replace("mass = 47.0 ", "mass = -47.0 "))    # behind the page's back: it reloads
    page.wait_for_function("__scrimmage.state.errors.length > 0", timeout=30000)
    assert not page.evaluate("__scrimmage.state.read_only")
    assert page.locator("#readonly-banner").is_hidden()
    page.evaluate("__scrimmage.select('drive')")
    err = page.locator('[data-field="drive/param:mass"] > .field-msgs .error')
    err.wait_for()
    assert "greater than 0" in err.inner_text()
    assert "Read-only" not in page.inner_text("#saved")
    page.fill("#insp-p-mass", "47")
    page.keyboard.press("Enter")
    page.wait_for_function("__scrimmage.state.errors.length === 0")
    assert err.count() == 0
    assert "mass = 47" in cfg.read_text() and "-47" not in cfg.read_text()
    page.wait_for_function("__scrimmage.scene.meshes > 0")


def test_a_state_answer_overtaken_by_a_newer_one_is_not_shown(make_page):
    """A Units change asks for the robot's state again; when the long poll brings a newer state (the file edited
    outside) before that answer arrives, the late answer is older and is dropped, so the page doesn't show the old
    robot until the next change (#415: the inspector lost the robot's error for the long poll's 25 s)."""
    page, cfg = make_page("kitbot.toml")
    # the state asked for without `since` (refreshState) comes back 3 s late
    page.evaluate("""() => {
      const real = window.fetch;
      window.__late = { answered: 0, delivered: 0 };
      window.fetch = async (path, opts) => {
        const res = await real(path, opts);
        if (String(path) === "/api/robot/state") {
          window.__late.answered++;
          await new Promise((r) => setTimeout(r, 3000));
          window.__late.delivered++;
        }
        return res;
      };
    }""")
    page_units(page, "metric")
    page.wait_for_function("__late.answered > 0")     # the server answered with the robot as it was
    cfg.write_text(cfg.read_text().replace("mass = 47.0 ", "mass = -47.0 "))
    page.wait_for_function("__scrimmage.state.errors.length > 0", timeout=30000)
    v = page.evaluate("__scrimmage.state.version")
    page.wait_for_function("__late.delivered > 0", timeout=10000)
    page.wait_for_timeout(500)                        # the late answer read and applied, if it were taken
    assert page.evaluate("[__scrimmage.state.version, __scrimmage.state.errors.length > 0]") == [v, True]
    page.evaluate("__scrimmage.select('drive')")
    assert "greater than 0" in page.locator('[data-field="drive/param:mass"] > .field-msgs .error').inner_text()


def test_context_loss_message(make_page):
    page, _ = make_page("kitbot.toml")
    page.evaluate("document.querySelector('#view canvas').getContext('webgl2').getExtension('WEBGL_lose_context').loseContext()")
    page.wait_for_function("document.querySelector('#view').textContent.includes('The 3D view lost its graphics context: reload the page.')")
    assert "reload the page" in page.inner_text("#view")


def test_bad_text_in_number_boxes_is_an_error_and_not_sent(make_page):
    page, cfg = make_page("elevator_arm.toml")
    page_units(page, "metric")      # the messages below name mm
    page.evaluate("__scrimmage.select('elevator')")
    page.wait_for_selector("#insp-pos-0")
    before = cfg.read_bytes()

    # "0.1-" is no number: the box reports badInput and an empty value (which used to be sent as 0)
    page.fill("#insp-pos-0", "")
    page.type("#insp-pos-0", "0.1-")
    page.keyboard.press("Enter")
    err = page.locator('[data-field="elevator/pos"] .error')
    err.wait_for()
    assert err.inner_text().strip() == '"-" isn\'t a unit for this: type a number in mm'
    page.wait_for_timeout(500)
    assert cfg.read_bytes() == before

    # the +/- buttons don't step from bad text either
    page.fill("#insp-pos-1", "")
    page.type("#insp-pos-1", "1e")
    page.click('button[aria-label="Increase y by 10 mm"]')
    page.wait_for_timeout(500)
    assert cfg.read_bytes() == before
    assert page.locator('[data-field="elevator/pos"] .error').inner_text().strip() == '"e" isn\'t a unit for this: type a number in mm'

    # a float parameter and a pair
    for sel, fid in (("#insp-p-travel", "elevator/param:travel"),):
        page.fill(sel, "")
        page.type(sel, "2-")
        page.keyboard.press("Enter")
        e = page.locator(f'[data-field="{fid}"] .error')
        e.wait_for()
        assert e.inner_text().strip() == '"-" isn\'t a unit for this: type a number in mm'
    page.evaluate("__scrimmage.select('arm')")
    page.wait_for_selector("#insp-p-range-1")
    page.fill("#insp-p-range-1", "")
    page.type("#insp-p-range-1", "1-")
    page.keyboard.press("Enter")
    e = page.locator('[data-field="arm/param:range"] .error')
    e.wait_for()
    assert e.inner_text().strip() == '"-" isn\'t a unit for this: type a number in °'
    page.wait_for_timeout(500)
    assert cfg.read_bytes() == before


def test_header_path_is_relative_to_the_working_directory(make_page, tmp_path):
    page, cfg = make_page("kitbot.toml", subdir="robot")
    text = page.inner_text("#file-path")
    assert text.split() == ["kitbot.toml", "in", "robot" + os.sep], text   # the folder as this computer writes it
    assert str(tmp_path) not in text and str(tmp_path) not in page.inner_text("#other-path")
    assert page.get_attribute("#file-path", "title") == str(cfg)


def test_require_browser_turns_skips_into_failures(monkeypatch):
    monkeypatch.delenv("SCRIMMAGE_REQUIRE_BROWSER", raising=False)
    with pytest.raises(pytest.skip.Exception):
        _unavailable("no browser")
    monkeypatch.setenv("SCRIMMAGE_REQUIRE_BROWSER", "1")
    with pytest.raises(pytest.fail.Exception, match="SCRIMMAGE_REQUIRE_BROWSER=1.*no browser"):
        _unavailable("no browser")


# -- the Scenario tab: field picker, signal picker, run panel -----------------------------------------------------

@pytest.fixture
def scenario_page(browser, tmp_path):
    """scenario_page(name) -> (page, scenario path): a copy of tests/scenarios/<name> (config made absolute) opened
    with `scrimmage edit`, the server running in tmp_path (run folders go to tmp_path/runs)."""
    servers, contexts, logs = [], [], []

    def make(name: str):
        scn = tmp_path / name
        scn.write_text((REPO / "tests" / "scenarios" / name).read_text()
                       .replace('"../fake_robot.toml"', f'"{(REPO / "tests" / "fake_robot.toml").as_posix()}"'))
        srv = Server(scn, cwd=tmp_path)
        servers.append(srv)
        ctx = browser.new_context(viewport={"width": 1400, "height": 900})
        contexts.append(ctx)
        page = ctx.new_page()
        page.set_default_timeout(30000)
        page.on("pageerror", lambda e: logs.append(f"pageerror: {e}"))
        page.on("console", lambda m: logs.append(f"console.{m.type}: {m.text} ({m.location.get('url') or '?'})") if m.type == "error" else None)
        page.goto(srv.url)
        page.wait_for_selector(".step-row")
        page.wait_for_function("__scrimmage.scenario && __scrimmage.scenario.signals && __scrimmage.scenario.runs")
        return page, scn

    make.logs = logs   # a test that makes the page log an error on purpose takes it out
    yield make
    for c in contexts:
        close_context(c)
    for s in servers:
        s.stop()
    assert not logs, f"browser errors: {logs}"


def _run(page, state: str):
    """Click Run and wait for the newest run to end in `state`."""
    n = page.evaluate("__scrimmage.scenario.runs.length")
    page.click("#run-btn")
    page.wait_for_function(f"__scrimmage.scenario.runs.length === {n + 1}")
    page.wait_for_function("__scrimmage.scenario.runs[0].state !== 'running'", timeout=60000)
    assert page.evaluate("__scrimmage.scenario.runs[0].state") == state


def test_the_field_picker_shows_and_takes_the_chosen_units(scenario_page):
    """Units (Settings): the field picker's x, y and tol_xy are feet (the default) or meters; the file keeps meters,
    and a value typed reads back as typed."""
    page, scn = scenario_page("fake_fail.toml")
    page.click("#step-row-1")
    page.click("[data-key='pick-1-1']")
    page.wait_for_selector("#field-dialog[open]")
    assert page.inner_text("label[for='fp-x'] .unit") == "ft" and page.inner_text("label[for='fp-tol-xy'] .unit") == "ft"
    page.fill("#fp-heading", "")
    page.fill("#fp-x", "6.5")
    page.fill("#fp-tol-xy", "1 m")                       # the other system's unit: refused at OK, saying why
    page.click("#fp-ok")
    assert "Units is set to Imperial, so type ft here, not m" in page.inner_text("#field-dialog .error")
    page.fill("#fp-tol-xy", "1 ft")
    v = page.evaluate("__scrimmage.scenario.state.version")
    page.click("#fp-ok")
    page.wait_for_function(f"__scrimmage.scenario.state.version === {v + 1}")
    spec = lambda: page.evaluate("__scrimmage.scenario.state.steps[1].checks[1].spec")  # noqa: E731
    assert spec()["x"] == 1.9812 and spec()["tol_xy"] == 0.3048

    def pick():
        page.click("[data-key='pick-1-1']")
        page.wait_for_selector("#field-dialog[open]")

    def ok():
        v = page.evaluate("__scrimmage.scenario.state.version")
        page.click("#fp-ok")
        page.wait_for_function(f"__scrimmage.scenario.state.version === {v + 1}")
    pick()
    assert page.input_value("#fp-x") == "6.5"
    page.fill("#fp-x", "6.55")                           # reads back as typed, not as the saved meters rounded
    ok()
    assert spec()["x"] == 1.99644
    pick()
    assert page.input_value("#fp-x") == "6.55"
    # Units changes while a box is half typed: the text is converted (6.5 ft is 1.9812 m), as in the inspector (A6)
    page.fill("#fp-x", "6.5")
    page.focus("#fp-x")
    page_units(page, "metric")
    page.wait_for_function("document.querySelector(\"label[for='fp-x'] .unit\").textContent === 'm'")
    assert page.input_value("#fp-x") == "1.9812" and page.input_value("#fp-tol-xy") == "0.3048"
    ok()
    assert spec()["x"] == 1.9812 and spec()["tol_xy"] == 0.3048


_RECORD_LABELS = """() => {
  // every fillText on the field picker's canvas, to read the grid's labels back (a canvas has no DOM text)
  window.__fieldTexts = [];
  const real = CanvasRenderingContext2D.prototype.fillText;
  CanvasRenderingContext2D.prototype.fillText = function (text, ...rest) {
    if (this.canvas.id === "field-canvas") window.__fieldTexts.push(String(text));
    return real.call(this, text, ...rest);
  };
}"""


def test_the_field_drawings_grid_is_in_the_chosen_units(scenario_page):
    """Units (Settings): the field drawing's grid is every 5 ft, labeled in feet, in Imperial (1 m lines labeled in
    feet would read badly), and every 1 m, labeled in meters, in Metric; an open picker redraws on a change."""
    page, _ = scenario_page("fake_fail.toml")
    page.evaluate(_RECORD_LABELS)
    page.click("#step-row-1")
    page.click("[data-key='pick-1-1']")
    page.wait_for_selector("#field-dialog[open]")
    texts = page.evaluate("window.__fieldTexts")
    assert "5" in texts and "10" in texts, texts
    assert any(t.endswith(" ft") for t in texts) and not any(t.endswith(" m") for t in texts), texts
    shown = {int(t.split()[0]) for t in texts if t.split()[0].isdigit()}
    assert shown and all(n % 5 == 0 for n in shown), texts       # every 5 ft, never 1, 2, 3 ...
    # the same drawing, as numbers: lines every 5 ft (1.524 m), and the last label names the unit
    grid = page.evaluate("""async () => {
      const f = await import('./fieldpick.js');
      return [f.fieldGrid('imperial'), f.gridLabels(0, 16.5, 1, f.fieldGrid('imperial'), true),
              f.fieldGrid('metric'), f.gridLabels(0, 8.2, 2, f.fieldGrid('metric'), true)];
    }""")
    assert grid[0] == {"step": 1.524, "size": 5, "unit": "ft"}
    assert [lb["text"] for lb in grid[1]] == ["0", "5", "10", "15", "20", "25", "30", "35", "40", "45", "50 ft"]
    assert abs(grid[1][-1]["at"] - 15.24) < 1e-9
    assert [lb["text"] for lb in grid[3]] == ["0", "2", "4", "6", "8 m"]
    page.evaluate("window.__fieldTexts = []")
    page_units(page, "metric")
    page.wait_for_function("window.__fieldTexts.some((t) => t.endsWith(' m'))")
    texts = page.evaluate("window.__fieldTexts")
    assert not any(t.endswith(" ft") for t in texts), texts
    assert {"1", "2", "3"} <= set(texts) or {"2", "4", "6"} <= set(texts), texts   # 1 m lines (every other when small)


_FIELD_TEXT_BOXES = """async (width) => {
  // the field drawn as the maps draw it (fitField, drawField, drawSides), at `width` CSS pixels, with every text's box
  const f = await import('./fieldpick.js');
  const geo = f.fieldGeometry({});
  const fit = f.fitField(geo.floor.bounds, width);
  const canvas = document.createElement('canvas');
  canvas.width = fit.W; canvas.height = fit.H;
  const ctx = canvas.getContext('2d');
  const boxes = [];
  const real = ctx.fillText.bind(ctx);
  ctx.fillText = (text, x, y) => {
    const m = ctx.measureText(text), w = m.width, h = m.actualBoundingBoxAscent + m.actualBoundingBoxDescent;
    const q = ctx.getTransform().transformPoint(new DOMPoint(x, y)), px = q.x, py = q.y;   // (the legend translates)
    const left = px - (ctx.textAlign === 'right' ? w : ctx.textAlign === 'center' ? w / 2 : 0);
    const top = py - m.actualBoundingBoxAscent;
    boxes.push({ text: String(text), left, right: left + w, top, bottom: top + h });
    return real(text, x, y);
  };
  f.drawField(ctx, geo, fit.wpx);
  f.drawSides(ctx, geo, fit.wpx);
  return { W: fit.W, H: fit.H, boxes };
}"""


@pytest.mark.parametrize("width", [300, 640])
def test_the_field_maps_labels_fit_on_the_canvas_and_red_clears_the_axes_legend(scenario_page, width):
    """The grid's labels have room of their own around the field in pixels (they are text: a border in meters was
    too thin on a small map such as Drive's Poke map, 300 px, and cut "-10" off), and RED, in the floor's top right
    corner like the axes legend, sits left of the legend instead of under it."""
    page, _ = scenario_page("fake_fail.toml")
    got = page.evaluate(_FIELD_TEXT_BOXES, width)
    W, H, boxes = got["W"], got["H"], got["boxes"]
    assert W <= width
    for b in boxes:
        assert b["left"] >= 0 and b["right"] <= W and b["top"] >= 0 and b["bottom"] <= H, (b, W, H)
    for k, a in enumerate(boxes):
        for b in boxes[k + 1:]:
            apart = a["right"] <= b["left"] or b["right"] <= a["left"] or a["bottom"] <= b["top"] or b["bottom"] <= a["top"]
            assert apart, (a, b)
    red = next(b for b in boxes if b["text"] == "RED")
    x_label = next(b for b in boxes if b["text"] == "x")     # the legend's leftmost text, at the end of its x arrow
    assert red["right"] < x_label["left"], (red, x_label)


def test_scenario_run_fail_fix_with_field_picker_then_pass(scenario_page):
    page, scn = scenario_page("fake_fail.toml")
    page_units(page, "metric")      # the numbers below are meters
    page.click("#step-row-1")

    # run: the pose check fails, with the runner's own message, and step 2's timeline dot turns red
    _run(page, "failed")
    fail = page.locator("#run-report .rp-check.rp-fail")
    fail.first.wait_for()
    assert "from target" in fail.first.inner_text()
    assert page.locator("#run-report .rp-check.rp-pass").count() >= 1
    page.wait_for_selector("#step-row-1 .run-dot.run-fail")
    assert page.locator("#run-list li").count() == 1

    # pick the pose on the field: click the robot's start point, drag toward +y for a 90 degree heading
    page.click("[data-key='pick-1-1']")
    page.wait_for_selector("#field-dialog[open]")
    p = page.evaluate("__scrimmage.fieldPick.toScreen(6.27, 0.0)")   # the start, in the field frame
    q = page.evaluate("__scrimmage.fieldPick.toScreen(6.27, 1.0)")
    page.mouse.move(p["x"], p["y"])
    page.mouse.down()
    page.mouse.move(q["x"], q["y"], steps=5)
    page.mouse.up()
    assert abs(float(page.input_value("#fp-heading")) - 90) < 1
    page.fill("#fp-heading", "")          # no heading: the fake robot doesn't turn, so check only x and y
    page.fill("#fp-tol-xy", "0.3")
    page.fill("#fp-x", "6.27")
    page.fill("#fp-y", "0")
    v = page.evaluate("__scrimmage.scenario.state.version")
    page.click("#fp-ok")
    page.wait_for_function(f"__scrimmage.scenario.state.version === {v + 1}")
    spec = page.evaluate("__scrimmage.scenario.state.steps[1].checks[1].spec")
    assert spec == {"x": 6.27, "y": 0, "tol_xy": 0.3}, spec
    assert "x = 6.27" in scn.read_text() and "50.0" not in scn.read_text()

    # pick a signal from the signal picker
    page.select_option("#ck-1-2-signal-pick", "motor.left_drive.current")
    page.wait_for_function("__scrimmage.scenario.state.steps[1].checks[2].spec.signal === 'motor.left_drive.current'")
    page.fill("#ck-1-2-max", "100")
    page.keyboard.press("Enter")
    page.wait_for_function("__scrimmage.scenario.state.steps[1].checks[2].spec.max === 100")
    page.fill("#ck-1-2-min", "")
    page.keyboard.press("Enter")
    page.wait_for_function("__scrimmage.scenario.state.steps[1].checks[2].spec.min === undefined")

    # re-run: everything passes
    _run(page, "passed")
    page.wait_for_selector("#run-report .rp-verdict.rp-passed")
    assert page.locator("#run-report .rp-check.rp-fail").count() == 0
    page.wait_for_selector("#step-row-1 .run-dot.run-pass")
    assert page.locator("#run-list li").count() == 2

    # dots follow the steps' names: after a reorder no step is where the run saw it, so no dots
    v = page.evaluate("__scrimmage.scenario.state.version")
    page.evaluate("__scrimmage.scenario.edit('move_step', {step: 1, to: 0})")
    page.wait_for_function(f"__scrimmage.scenario.state.version > {v}")
    page.wait_for_function("document.querySelectorAll('#timeline .run-dot').length === 0")
    # moving it back restores both dots
    page.evaluate("__scrimmage.scenario.edit('move_step', {step: 1, to: 0})")
    page.wait_for_selector("#step-row-0 .run-dot.run-pass")
    page.wait_for_selector("#step-row-1 .run-dot.run-pass")


def test_scenario_run_can_be_stopped(scenario_page):
    page, _ = scenario_page("fake_pass.toml")
    page.select_option("#run-speed", "0.25")
    page.click("#run-btn")
    page.wait_for_function("__scrimmage.scenario.runs.length === 1 && __scrimmage.scenario.runs[0].t > 0")
    assert page.is_enabled("#run-stop")
    assert page.is_disabled("#run-btn")
    page.click("#run-stop")
    page.wait_for_function("__scrimmage.scenario.runs[0].state !== 'running'", timeout=60000)
    assert page.evaluate("__scrimmage.scenario.runs[0].state") == "stopped"
    page.wait_for_selector("#run-report .rp-verdict.rp-stopped")
    assert page.is_enabled("#run-btn")


def test_scenario_rejected_value_reverts_when_another_error_replaces_it(scenario_page):
    page, _ = scenario_page("fake_fail.toml")
    page.click("#step-row-1")
    page.fill("#ed-duration", "-1")
    page.keyboard.press("Enter")
    page.wait_for_selector("[data-fields~='step1/duration'] .error")
    assert page.input_value("#ed-duration") == "-1"
    page.fill("#ck-1-1-tol_xy", "-3")
    page.keyboard.press("Enter")
    page.wait_for_selector("[data-fields~='step1/check1/pose.tol_xy'] .error")
    # the duration's error is gone, so its box shows the saved value again; tol_xy keeps the rejected text
    page.wait_for_function("document.querySelector('#ed-duration').value === '1'")
    assert page.locator("[data-fields~='step1/duration'] .error").count() == 0
    assert page.input_value("#ck-1-1-tol_xy") == "-3"


def test_scenario_run_is_refused_while_the_file_has_errors(scenario_page):
    page, scn = scenario_page("fake_pass.toml")
    assert page.is_enabled("#run-btn")
    scn.write_text(scn.read_text().replace('signal = "battery"', 'signal = "nope"'))
    page.wait_for_function("__scrimmage.scenario.state.errors.length > 0")
    page.wait_for_selector("#run-btn:disabled")
    assert "Fix the error" in page.inner_text("#run-why")


def test_a_text_parameter_is_a_text_box_that_may_be_left_empty(make_page, tmp_path):
    """A stock part's free-text parameter (the cylinder's push) takes any text, and an empty box is its default."""
    from scrimmage.assembler.templates import new_config
    (tmp_path / "robot.toml").write_text(new_config("standin") + """
[[part]]
name = "arm"
stock = "arm"
attach = "drive.top"

[[part]]
name = "cyl"
stock = "cylinder"
attach = "drive.top"
pos = [0.0, 0.0, -0.1]
""", encoding="utf-8")
    page, cfg = make_page(None)
    page.evaluate("__scrimmage.select('cyl')")
    page.wait_for_selector("#insp-p-push")
    box = page.locator("#insp-p-push")
    assert box.get_attribute("type") == "text" and box.get_attribute("inputmode") is None
    assert box.input_value() == ""
    page.fill("#insp-p-push", "arm.arm")
    page.keyboard.press("Enter")
    page.wait_for_function("__scrimmage.state.parts.find(p => p.name === 'cyl').params.push === 'arm.arm'")
    assert 'push = "arm.arm"' in cfg.read_text()
    assert not page.locator('[data-field="cyl/param:push"] .error').count()
    page.fill("#insp-p-push", "")
    page.keyboard.press("Enter")
    page.wait_for_function("!('push' in __scrimmage.state.parts.find(p => p.name === 'cyl').params)")
    assert "push =" not in cfg.read_text()


def test_a_vec3_parameter_is_three_number_boxes_saved_as_a_list(make_page, tmp_path):
    """A stock part's [x, y, z] parameter (the push cylinder's push_pos) has a box per number; a change saves the three
    as a list, and text that isn't a number is an error that isn't sent."""
    from playwright.sync_api import expect
    from scrimmage.assembler.templates import new_config
    (tmp_path / "robot.toml").write_text(new_config("standin") + """
[[part]]
name = "arm"
stock = "arm"
attach = "drive.top"

[[part]]
name = "cyl"
stock = "cylinder"
attach = "drive.top"
pos = [0.0, 0.0, -0.1]
push = "arm.arm"
push_pos = [0.2, 0.0, 0.0]
""", encoding="utf-8")
    page, cfg = make_page(None)
    page_units(page, "metric")      # the boxes below are millimeters
    page.evaluate("__scrimmage.select('cyl')")
    page.wait_for_selector("#insp-p-push_pos-2")
    assert [page.input_value(f"#insp-p-push_pos{k}") for k in ("", "-1", "-2")] == ["200", "0", "0"]
    page.fill("#insp-p-push_pos", "250")
    page.keyboard.press("Enter")
    page.wait_for_function("JSON.stringify(__scrimmage.state.parts.find(p => p.name === 'cyl').params.push_pos)"
                           " === '[0.25,0,0]'")
    import tomllib
    [cyl] = [x for x in tomllib.loads(cfg.read_text())["part"] if x["name"] == "cyl"]
    assert cyl["push_pos"] == [0.25, 0, 0]
    assert not page.locator('[data-field="cyl/param:push_pos"] .error').count()
    # the save's own refresh of the state re-renders the inspector (which clears an error shown before it lands), and
    # the state can arrive by the poll before the save finishes: wait for "saved" before typing
    expect(page.locator("#saved")).to_have_text("✓ All changes saved")
    before = cfg.read_bytes()
    page.fill("#insp-p-push_pos-1", "")
    page.type("#insp-p-push_pos-1", "1-")
    page.keyboard.press("Enter")
    expect(page.locator('[data-field="cyl/param:push_pos"] .error')).to_have_text(re.compile("isn't a unit for this: type a number in mm"))
    page.wait_for_timeout(500)
    assert cfg.read_bytes() == before


def test_bumper_gaps_are_rows_added_edited_and_removed(make_page, tmp_path):
    """The chassis's bumper_gaps (a list of { side, width, offset, depth? }) shows a row per gap: "Add a gap" adds a 0.3 m one
    at the front's middle, a row's side, width and offset save the whole list, Remove takes the row out, and with none
    left the key is gone from the file (the default: no gaps). A refused width isn't sent. The frame notch's depth
box starts empty (no notch); a depth typed saves it, emptied it is gone."""
    import tomllib
    from playwright.sync_api import expect
    from scrimmage.assembler.templates import new_config
    (tmp_path / "robot.toml").write_text(new_config("standin"), encoding="utf-8")
    page, cfg = make_page(None)
    page_units(page, "metric")      # the boxes below are millimeters

    def gaps():
        [drive] = [x for x in tomllib.loads(cfg.read_text())["part"] if x["name"] == "drive"]
        return drive.get("bumper_gaps")

    def state_gaps(js):
        page.wait_for_function("JSON.stringify(__scrimmage.state.parts.find(p => p.name === 'drive')"
                               f".params.bumper_gaps ?? null) === '{js}'")

    page.evaluate("__scrimmage.select('drive')")
    page.wait_for_selector("#insp-p-bumper_gaps")
    assert not page.locator("#insp-p-bumper_gaps-0-side").count()
    page.click("#insp-p-bumper_gaps")
    state_gaps('[{"side":"front","width":0.3,"offset":0}]')
    assert gaps() == [{"side": "front", "width": 0.3, "offset": 0}]
    assert page.input_value("#insp-p-bumper_gaps-0-width") == "300"
    page.fill("#insp-p-bumper_gaps-0-offset", "50")
    page.keyboard.press("Enter")
    state_gaps('[{"side":"front","width":0.3,"offset":0.05}]')
    page.click("#insp-p-bumper_gaps")       # a second one goes on the first side with none
    state_gaps('[{"side":"front","width":0.3,"offset":0.05},{"side":"back","width":0.3,"offset":0}]')
    page.click("#insp-p-bumper_gaps-1-remove")
    state_gaps('[{"side":"front","width":0.3,"offset":0.05}]')
    page.select_option("#insp-p-bumper_gaps-0-side", "left")
    state_gaps('[{"side":"left","width":0.3,"offset":0.05}]')
    assert gaps() == [{"side": "left", "width": 0.3, "offset": 0.05}]
    expect(page.locator("#saved")).to_have_text("✓ All changes saved")
    before = cfg.read_bytes()
    page.fill("#insp-p-bumper_gaps-0-width", "")
    page.type("#insp-p-bumper_gaps-0-width", "1-")
    page.keyboard.press("Enter")
    expect(page.locator('[data-field="drive/param:bumper_gaps"] .error')).to_have_text(
        re.compile("isn't a unit for this: type a number in mm"))
    page.wait_for_timeout(500)
    assert cfg.read_bytes() == before
    page.fill("#insp-p-bumper_gaps-0-width", "1000")     # past the left side's end: the server's error, by the field
    page.keyboard.press("Enter")
    expect(page.locator('[data-field="drive/param:bumper_gaps"] .error')).to_contain_text(
        "bumper_gaps[0] reaches past the left bumper's end")
    page.fill("#insp-p-bumper_gaps-0-width", "300")
    page.keyboard.press("Enter")
    state_gaps('[{"side":"left","width":0.3,"offset":0.05}]')
    assert page.input_value("#insp-p-bumper_gaps-0-depth") == ""      # no notch
    page.fill("#insp-p-bumper_gaps-0-depth", "200")
    page.keyboard.press("Enter")
    state_gaps('[{"side":"left","width":0.3,"offset":0.05,"depth":0.2}]')
    assert gaps() == [{"side": "left", "width": 0.3, "offset": 0.05, "depth": 0.2}]
    page.fill("#insp-p-bumper_gaps-0-depth", "")
    page.keyboard.press("Enter")
    state_gaps('[{"side":"left","width":0.3,"offset":0.05}]')
    page.click("#insp-p-bumper_gaps-0-remove")
    state_gaps("null")
    assert gaps() is None


def test_collide_is_a_checkbox_saved_as_true(make_page, tmp_path):
    """A stock mechanism's collide is a checkbox, off by default; ticking it saves collide = true."""
    from scrimmage.assembler.templates import new_config
    (tmp_path / "robot.toml").write_text(new_config("standin") + """
[[part]]
name = "lift"
stock = "elevator"
attach = "drive.top"
""", encoding="utf-8")
    page, cfg = make_page(None)
    page.evaluate("__scrimmage.select('lift')")
    page.wait_for_selector("#insp-p-collide")
    box = page.locator("#insp-p-collide")
    assert box.get_attribute("type") == "checkbox" and not box.is_checked()
    box.check()
    page.wait_for_function("__scrimmage.state.parts.find(p => p.name === 'lift').params.collide === true")
    import tomllib
    [lift] = [x for x in tomllib.loads(cfg.read_text())["part"] if x["name"] == "lift"]
    assert lift["collide"] is True
    assert page.locator("#insp-p-collide").is_checked()


def test_rev_short_form_is_kept_as_a_string_in_the_inspector(make_page):
    page, cfg = make_page(None, "--new", "swerve-rev")
    page.evaluate("__scrimmage.select('fr')")   # its encoder is a plain short form (no offset)
    page.wait_for_selector("#insp-id-drive")

    # a REV short form typed into a slot is sent as it is
    page.fill("#insp-id-drive", "SparkFlex:21")
    page.keyboard.press("Enter")
    page.wait_for_function("__scrimmage.state.parts.find(p => p.name === 'fr').ids.drive === 'SparkFlex:21'")
    assert 'drive = "SparkFlex:21"' in cfg.read_text()
    page.fill("#insp-id-encoder", "SparkFlexAbs:22")
    page.keyboard.press("Enter")
    page.wait_for_function("__scrimmage.state.parts.find(p => p.name === 'fr').ids.encoder === 'SparkFlexAbs:22'")
    assert not page.locator('[data-field="fr/ids:encoder"] .error').count()

    # converting to the table form keeps the whole "<Kind>:<id>" string under `rev` (not Number("21"))
    page.click('[aria-label="drive entry form"] button:has-text("Table")')
    inputs = page.locator('[data-field="fr/ids:drive"] .kv-row input')
    inputs.nth(0).wait_for()
    assert inputs.nth(0).input_value() == "rev" and inputs.nth(1).input_value() == "SparkFlex:21"
    inputs.nth(1).fill("SparkMax:23")
    v = page.evaluate("__scrimmage.state.version")
    page.keyboard.press("Enter")
    page.wait_for_function(f"__scrimmage.state.version > {v}")
    assert page.evaluate("__scrimmage.state.parts.find(p => p.name === 'fr').ids.drive") == {"rev": "SparkMax:23"}
    assert 'rev = "SparkMax:23"' in cfg.read_text()


def test_a_bus_beside_each_can_id(make_page):
    """The CAN bus picker beside a CAN ID box: choosing writes the ID's @ suffix ("Any bus" none), typing one moves
    the picker, "Other…" takes a CANivore's name (Phoenix kinds only), and a PWM ID has no picker."""
    page, cfg = make_page(None, "--new", "swerve")
    page.evaluate("__scrimmage.select('fl')")
    page.wait_for_selector("#insp-bus-drive")
    ids = lambda: page.evaluate("__scrimmage.state.parts.find(p => p.name === 'fl').ids")  # noqa: E731
    bus = page.locator("#insp-bus-drive")
    assert bus.input_value() == "" and bus.is_visible()
    opts = page.eval_on_selector("#insp-bus-drive", "s => [...s.options].map(o => [o.value, o.parentElement.tagName])")
    values = [v for v, _ in opts]
    assert values[:6] == ["", "CAN_S0", "CAN_S1", "CAN_S2", "CAN_S3", "CAN_S4"]
    assert [v for v, parent in opts if parent == "OPTGROUP"] == [f"CAN_D{n}" for n in range(20)]
    assert values[-2:] == ["default", "other"]

    v = page.evaluate("__scrimmage.state.version")
    bus.select_option("CAN_S2")
    page.wait_for_function(f"__scrimmage.state.version > {v} && "
                           "__scrimmage.state.parts.find(p => p.name === 'fl').ids.drive === 'TalonFX:1@CAN_S2'")
    assert 'drive = "TalonFX:1@CAN_S2"' in cfg.read_text()
    assert page.input_value("#insp-id-drive") == "TalonFX:1@CAN_S2"
    assert page.input_value("#insp-bus-drive") == "CAN_S2"
    page.select_option("#insp-bus-drive", "")
    page.wait_for_function("__scrimmage.state.parts.find(p => p.name === 'fl').ids.drive === 'TalonFX:1'")
    assert 'drive = "TalonFX:1"' in cfg.read_text()

    # a typed @ moves the picker as it is typed; a brake setting stays with the new ID
    page.select_option("#insp-neutral-drive", "brake")
    page.wait_for_function("(__scrimmage.state.parts.find(p => p.name === 'fl').ids.drive || {}).neutral === 'brake'")
    page.fill("#insp-id-drive", "TalonFX:1@can_d3")
    assert page.input_value("#insp-bus-drive") == "CAN_D3"
    page.keyboard.press("Enter")
    page.wait_for_function("(__scrimmage.state.parts.find(p => p.name === 'fl').ids.drive || {}).ctre === 'TalonFX:1@can_d3'")
    page.select_option("#insp-bus-drive", "CAN_S1")
    page.wait_for_function("(__scrimmage.state.parts.find(p => p.name === 'fl').ids.drive || {}).ctre === 'TalonFX:1@CAN_S1'")
    assert ids()["drive"] == {"ctre": "TalonFX:1@CAN_S1", "neutral": "brake"}

    # Other…: a CANivore's name, written as typed
    page.select_option("#insp-bus-steer", "other")
    other = page.locator("#insp-bus-other-steer")
    other.wait_for()
    other.fill("Drive-CANivore")
    page.keyboard.press("Enter")
    page.wait_for_function("__scrimmage.state.parts.find(p => p.name === 'fl').ids.steer === 'TalonFX:2@Drive-CANivore'")
    assert page.input_value("#insp-bus-steer") == "other"
    assert page.input_value("#insp-bus-other-steer") == "Drive-CANivore"
    # a port-like name that isn't a port is refused beside the field, nothing written
    before = cfg.read_bytes()
    page.fill("#insp-bus-other-steer", "can_s7")
    page.keyboard.press("Enter")
    err = page.locator('[data-field="fl/ids:steer"] .error')
    err.wait_for()
    assert "CAN_S0" in err.inner_text() and "@can_s7" in err.inner_text()
    page.wait_for_timeout(300)
    assert cfg.read_bytes() == before
    # a port typed as Other… is written in capitals
    page.fill("#insp-bus-other-steer", "can_s4")
    page.keyboard.press("Enter")
    page.wait_for_function("__scrimmage.state.parts.find(p => p.name === 'fl').ids.steer === 'TalonFX:2@CAN_S4'")
    assert page.input_value("#insp-bus-steer") == "CAN_S4"
    # the default bus
    page.select_option("#insp-bus-encoder", "default")
    page.wait_for_function("__scrimmage.state.parts.find(p => p.name === 'fl').ids.encoder === 'CANcoder:9@default'")

    # no picker for an ID that isn't on CAN (DIO)
    page.fill("#insp-id-encoder", "DIO:4")
    assert not page.locator("#insp-bus-encoder").is_visible()


def test_a_spark_bus_picker_has_ports_only(make_page):
    page, cfg = make_page(None, "--new", "swerve-rev")
    page.evaluate("__scrimmage.select('fr')")
    page.wait_for_selector("#insp-bus-drive")
    values = page.eval_on_selector("#insp-bus-drive", "s => [...s.options].map(o => o.value)")
    assert values == ["", *[f"CAN_S{n}" for n in range(5)], *[f"CAN_D{n}" for n in range(20)]]
    page.select_option("#insp-bus-drive", "CAN_S3")
    page.wait_for_function("__scrimmage.state.parts.find(p => p.name === 'fr').ids.drive === 'SparkMax:15@CAN_S3'")
    assert 'drive = "SparkMax:15@CAN_S3"' in cfg.read_text()
    # a bus a SPARK can't take: the picker shows it as typed, not "Any bus", and the hint says why
    page.fill("#insp-id-drive", "SparkMax:15@default")
    assert page.input_value("#insp-bus-drive") == "typed"
    assert page.eval_on_selector("#insp-bus-drive", "s => s.selectedOptions[0].textContent") == "@default"
    assert "isn't a CAN port" in page.inner_text('[data-field="fr/ids:drive"] .live')
    # a redraw (the state or the library arriving late) keeps the hint with the half-typed text it is about
    page.evaluate("__scrimmage.render()")
    assert page.input_value("#insp-id-drive") == "SparkMax:15@default"
    assert page.input_value("#insp-bus-drive") == "typed"
    assert "isn't a CAN port" in page.inner_text('[data-field="fr/ids:drive"] .live')
    page.fill("#insp-id-drive", "SparkMax:15")
    assert page.input_value("#insp-bus-drive") == ""
    assert "typed" not in page.eval_on_selector("#insp-bus-drive", "s => [...s.options].map(o => o.value)")


def test_a_navx3_in_the_gyro_slot_takes_a_can_port_or_usb(make_page):
    """NavX3 is a gyro short form: on CAN it gets the ports-only bus picker (StudicaLib takes a CANPort, like REVLib),
    on USB or a serial device it has none, and a mistake is said as it is typed."""
    page, cfg = make_page(None, "--new", "swerve")
    page.evaluate("__scrimmage.select('drive')")
    page.wait_for_selector("#insp-id-gyro")
    page.fill("#insp-id-gyro", "NavX3:3")
    page.keyboard.press("Enter")
    page.wait_for_function("__scrimmage.state.parts.find(p => p.name === 'drive').ids.gyro === 'NavX3:3'")
    assert 'gyro = "NavX3:3"' in cfg.read_text()
    values = page.eval_on_selector("#insp-bus-gyro", "s => [...s.options].map(o => o.value)")
    assert values == ["", *[f"CAN_S{n}" for n in range(5)], *[f"CAN_D{n}" for n in range(20)]]
    page.select_option("#insp-bus-gyro", "CAN_S1")
    page.wait_for_function("__scrimmage.state.parts.find(p => p.name === 'drive').ids.gyro === 'NavX3:3@CAN_S1'")
    page.fill("#insp-id-gyro", "NavX3:3@canivore")
    assert "isn't a CAN port" in page.inner_text('[data-field="drive/ids:gyro"] .live')
    page.fill("#insp-id-gyro", "NavX3:USB1")
    assert page.inner_text('[data-field="drive/ids:gyro"] .live') == ""
    assert not page.locator("#insp-bus-gyro").is_visible()
    page.keyboard.press("Enter")
    page.wait_for_function("__scrimmage.state.parts.find(p => p.name === 'drive').ids.gyro === 'NavX3:USB1'")
    assert not page.locator('[data-field="drive/ids:gyro"] .error').count()
    page.fill("#insp-id-gyro", "NavX3:USB7")
    assert "USB0" in page.inner_text('[data-field="drive/ids:gyro"] .live')
    page.fill("#insp-id-gyro", "NavX3:/dev/ttyACM0")
    assert page.inner_text('[data-field="drive/ids:gyro"] .live') == ""
    page.evaluate("__scrimmage.select('fl')")
    page.wait_for_selector("#insp-id-drive")
    page.fill("#insp-id-drive", "NavX3:3")
    assert "a gyro" in page.inner_text('[data-field="fl/ids:drive"] .live')


# -- every screen, in the light and the dark theme ------------------------------------------------------------------
def _screen_start(page, tmp_path):
    page.wait_for_selector("#start-page:not([hidden])")


def _screen_robot(page, tmp_path):
    page.wait_for_function("__scrimmage.state && __scrimmage.scene && __scrimmage.scene.meshes > 0 && __scrimmage.store.library")
    page.evaluate("__scrimmage.select(__scrimmage.state.parts[1].name)")


def _screen_scenario(page, tmp_path):
    page.wait_for_function("__scrimmage.tab === 'scenario' && __scrimmage.scenario && __scrimmage.scenario.runs")
    page.click("#run-btn")
    page.wait_for_function("__scrimmage.scenario.runs.length === 1 && __scrimmage.scenario.runs[0].state !== 'running'", timeout=90000)
    page.wait_for_selector(".rp-verdict")


def _screen_drive(page, tmp_path):
    page.wait_for_function("__scrimmage.state && __scrimmage.code")
    page.evaluate("""async () => {
      const t = new URLSearchParams(location.hash.slice(1)).get('token');
      await fetch('/api/robot/check', {method: 'POST', headers: {'X-Scrimmage-Token': t, 'Content-Type': 'application/json'}, body: '{}'});
    }""")
    page.wait_for_function("__scrimmage.code.devices && __scrimmage.code.devices.settled", timeout=60000)
    page.evaluate("__scrimmage.setTab('drive')")
    page.wait_for_selector("#drive-devices:not([hidden])")
    page.wait_for_function("__scrimmage.live && __scrimmage.live.state && __scrimmage.live.state.state === 'running' && __scrimmage.live.frames > 5")


def _screen_bench_stage(page, tmp_path):
    page.wait_for_function("window.__scrimmageBench && __scrimmageBench.state && __scrimmageBench.shown")
    page.wait_for_function("document.querySelectorAll('#bench-headlines li').length === 2")


def _screen_bench_editor(page, tmp_path):
    _screen_bench_stage(page, tmp_path)
    page.click("#bench-edit")
    page.wait_for_function("__scrimmageBench.editor && __scrimmageBench.editor.instances.length > 0")


def _screen_part(page, tmp_path):
    page.wait_for_function("window.__scrimmagePart && __scrimmagePart.store.state && __scrimmagePart.scene"
                           " && __scrimmagePart.scene.drawn.length > 0")
    page.click('#part-tree [data-hardware="base_plate"]')
    page.click('#part-tree [data-piece="Climber/arm_A"]')
    page.wait_for_selector("#part-material")
    # a hinge on hook_assy: the frame step, the pick hint, the joint and slot controls and the collision suggestion
    page.wait_for_selector("#part-frame-step")
    page.click('#part-tree [data-body="hook_assy"]')
    page.select_option("#part-joint-kind", "hinge")
    page.wait_for_selector("#part-pick-hint")
    page.wait_for_selector("#part-joint-draft")
    page.click("#part-snap-x")
    page.wait_for_selector("#part-try-hook_assy")
    page.click("#part-pick-axis")
    page.wait_for_selector("#part-pick-hint")
    page.click("#part-joint-more summary")
    page.wait_for_selector("#part-collision-suggest")


def _screen_test(page, tmp_path):
    page.wait_for_function("window.__scrimmageTest && __scrimmageTest.workspace && __scrimmage.tab === 'test'"
                           " && __scrimmageTest.state.problems.length > 0")
    assert page.evaluate(f"({CONTRAST_JS}).blocks(document.body)") > 10


def _robot_with_program(folder: Path, mismatch: bool = False) -> Path:
    import json as _json
    from scrimmage.assembler import templates
    cmd = _json.dumps(["{python}", "fake_robot_main.py", "--lockstep", "--phoenix"])
    text = (templates.new_config("swerve").replace("[robot]\n", "[robot]\nstart_pose = [2.0, 2.0, 0.0]\n", 1)
            + f"\n[robot_program]\ncommand = {cmd}\ncwd = {_json.dumps(str(REPO / 'tests'))}\n")
    if mismatch:
        text = text.replace('drive = "TalonFX:1", steer = "TalonFX:2"', 'drive = "TalonFX:21", steer = "TalonFX:2"')
    p = folder / "bot.toml"
    p.write_text(text)
    return p


def _open_for(screen: str, tmp_path: Path) -> Path | None:
    if screen == "start":
        return None
    if screen == "robot":
        shutil.copy(REPO / "configs" / "kitbot.toml", tmp_path / "kitbot.toml")
        return tmp_path / "kitbot.toml"
    if screen == "scenario":
        _robot_with_program(tmp_path)
        scn = tmp_path / "sit.toml"
        scn.write_text('config = "bot.toml"\n\n[[step]]\nname = "sit"\nmode = "disabled"\nduration = 0.3\n'
                       '  [[step.check]]\n  at_end = { signal = "battery", min = 20 }\n'
                       '\n[[step]]\nname = "still sit"\nmode = "disabled"\nduration = 0.2\n'
                       '\n[[step]]\nname = "drive"\nmode = "teleop"\nduration = 0.2\n'
                       '\n[[step]]\nname = "auto"\nmode = "auto"\nduration = 0.2\n'
                       '  [[step.check]]\n  at_end = { signal = "battery", min = 5 }\n')
        return scn
    if screen == "drive":
        return _robot_with_program(tmp_path, mismatch=True)
    if screen == "test":   # a test of the stand-in box with an arm, one block naming a joint it doesn't have
        from scrimmage.assembler import templates
        (tmp_path / "robot.toml").write_text(templates.new_config("standin") + '\n[[part]]\nname = "arm"\nstock = "arm"\n'
                                             'attach = "drive.top"\nids = { pivot = "PWM:2" }\n')
        t = tmp_path / "t.test.toml"
        t.write_text('[test]\nrobot = "robot.toml"\n\n[[block]]\ndo = "spin"\nmotor = "arm.pivot"\nvolts = 6.0\n'
                     '\n[[block]]\ndo = "repeat"\ntimes = 2\n  [[block.body]]\n  do = "move"\n  joint = "arm.crank"\n'
                     '  to = 40.0\n  unit = "deg"\n\n[[block]]\ndo = "expect"\nthat = { tilt = { below = 20.0 } }\n')
        return t
    if screen == "part":
        shutil.copy(REPO / "tests" / "data" / "cad" / "climber.step", tmp_path / "climber.step")
        return tmp_path / "climber.step"
    # the bench: a session folder whose idea has a run on the stage
    import time as _time
    from scrimmage.bench import session
    from test_bench_browser import _fake_results
    folder = tmp_path / "kickoff"
    folder.mkdir()
    now = _time.time()
    for i, name in enumerate(["pinch_car.toml", "bounce_bar.toml"]):
        shutil.copy(REPO / "examples" / "bench" / name, folder / name)
        os.utime(folder / name, (now - 100 + 50 * i, now - 100 + 50 * i))
    out = _fake_results(folder, "bounce_bar", "bounce bar (Priya)", ["3 of 3 got out through `goal`", "the bar gives 1 cm"])
    session.log_event(folder, "run", [folder / "bounce_bar.toml"], out, "agent", True)
    return folder


SCREENS = {"start": _screen_start, "robot": _screen_robot, "scenario": _screen_scenario, "drive": _screen_drive,
           "bench_stage": _screen_bench_stage, "bench_editor": _screen_bench_editor, "part": _screen_part,
           "test": _screen_test}


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("screen", list(SCREENS))
def test_every_screen_meets_wcag_aa(browser, tmp_path, monkeypatch, screen, scheme):
    """Every piece of text on each screen (the start page, the Robot tab's 3D view, the Scenario tab with a run's
    report, the Drive tab running with its device line, the Bench stage with a result, the Bench editor, the Part tab
    with a piece selected and the Test tab's blocks with a problem) has WCAG AA
    contrast, in the light and the dark theme."""
    monkeypatch.setenv("SCRIMMAGE_FOLDERS", str(tmp_path / "folders.json"))
    monkeypatch.setenv("SCRIMMAGE_NT_CONNECT_TIMEOUT", "0.5")
    target = _open_for(screen, tmp_path)
    srv = Server(target, cwd=tmp_path)
    ctx = browser.new_context(viewport={"width": 1600, "height": 1000}, color_scheme=scheme)
    try:
        page = ctx.new_page()
        page.set_default_timeout(30000)
        page.goto(srv.url)
        SCREENS[screen](page, tmp_path)
        page.wait_for_timeout(300)
        dark = page.evaluate(f"({CONTRAST_JS}).lum(getComputedStyle(document.body).backgroundColor) < 0.2")
        assert dark == (scheme == "dark")
        bad = page.evaluate(f"({CONTRAST_JS}).check(document.body)")
        assert not bad, bad
        if screen == "drive":
            page.evaluate("fetch('/api/live/stop', {method: 'POST', headers: {'X-Scrimmage-Token': new URLSearchParams(location.hash.slice(1)).get('token'), 'Content-Type': 'application/json'}, body: '{}'})")
    finally:
        close_context(ctx)
        srv.stop()


def test_a_redraw_while_typing_neither_commits_early_nor_loses_the_text(make_page):
    """Half-typed text in an inspector box survives a redraw (a state arriving) without being committed, and the
    student's Enter then commits the whole value exactly once."""
    page, _ = make_page("kitbot.toml")
    page_units(page, "metric")      # the boxes below are millimeters
    posts = []
    page.on("request", lambda r: posts.append(r.post_data_json) if r.url.endswith("/api/robot/edit") and r.method == "POST" else None)
    page.evaluate("__scrimmage.select('dt')")
    page.wait_for_selector("#insp-pos-0")
    page.click("#insp-pos-0", click_count=3)
    page.keyboard.type("0.1")
    page.evaluate("__scrimmage.render()")
    page.wait_for_timeout(300)
    assert posts == [] and page.input_value("#insp-pos-0") == "0.1"
    assert page.evaluate("document.activeElement.id") == "insp-pos-0"
    page.keyboard.type("5")
    page.evaluate("__scrimmage.render()")          # again between the last key and Enter
    page.keyboard.press("Enter")
    page.wait_for_function("__scrimmage.state.parts.find(p => p.name === 'dt').pos[0] === 0.00015")
    page.wait_for_timeout(300)
    assert [(p["op"], p["pos"][0]) for p in posts] == [("attach", 0.00015)]


def test_a_redraw_after_a_trailing_point_keeps_the_decimal(make_page):
    """"1." then a redraw then "5" commits 1.5, not 15: the boxes are text boxes, so the redraw keeps "1." as typed."""
    page, _ = make_page("kitbot.toml")
    page_units(page, "metric")      # the boxes below are millimeters
    posts = []
    page.on("request", lambda r: posts.append(r.post_data_json) if r.url.endswith("/api/robot/edit") and r.method == "POST" else None)
    page.evaluate("__scrimmage.select('dt')")
    page.wait_for_selector("#insp-pos-0")
    page.click("#insp-pos-0", click_count=3)
    page.keyboard.type("1.")
    page.evaluate("__scrimmage.render()")
    assert page.input_value("#insp-pos-0") == "1."
    page.keyboard.type("5")
    page.keyboard.press("Enter")
    page.wait_for_function("__scrimmage.state.parts.find(p => p.name === 'dt').pos[0] === 0.0015")
    page.wait_for_timeout(300)
    assert [(p["op"], p["pos"][0]) for p in posts] == [("attach", 0.0015)]


def _shown(si: float, kind: str, system: str) -> str:
    """What a units.js number box shows for `si` (units.shown: up to two places more than fmt when that's exact, else
    fmt's places)."""
    from scrimmage.units import TABLE, number, to_display
    v, d = to_display(si, kind, system), TABLE[system][kind].decimals
    return next((number(v, p) for p in range(d, d + 3) if abs(float(number(v, p)) - v) <= 1e-9 * max(1.0, abs(v))),
                number(v, d))


def test_a_number_box_shows_a_converted_value_to_the_readouts_places_and_a_typed_one_as_typed(make_page):
    """A box shows up to two places more than the read-out only when the value is exact at that many (a typed 4.7244
    in reads back as typed); a value from the other system (190 mm is 7.4803149... in) shows the read-out's places
    instead of five digits of conversion. Text converted when Units changes mid-typing keeps all of them (A6)."""
    page, _ = make_page("elevator_arm.toml")
    got = page.evaluate("""async () => {
      const u = await import('./units.js');
      return [u.shown(0.19, 'length'), u.shown(4.7244 * 0.0254, 'length'), u.shown(0.1, 'length'),
              u.shown(0.12, 'length'), u.shown(46, 'mass'), u.shown(1.2 * 0.45359237, 'mass'), u.shown(0.0254, 'length'),
              u.shown(-0.19, 'length'), u.shown(0, 'length'), u.convert('110', 'length', 'metric')];
    }""")
    assert got == ["7.48", "4.7244", "3.937", "4.724", "101.41", "1.2", "1", "-7.48", "0", "4.33071"]


def test_the_inspector_shows_and_takes_the_chosen_units(make_page):
    """Units (Settings): offsets and stock parameters show and take inches (the default) or millimeters, the status
    bar's mass follows, the file keeps meters, and a box not changed writes back exactly what the file had."""
    import tomllib
    page, cfg = make_page("elevator_arm.toml")
    elevator = lambda: next(p for p in tomllib.loads(cfg.read_text())["part"] if p["name"] == "elevator")  # noqa: E731
    page.evaluate("__scrimmage.select('elevator')")
    page.wait_for_selector("#insp-pos-0")
    assert page.input_value("#insp-pos-0") == "3.937"            # 0.1 m: the read-out's places, not 3.93701
    assert page.input_value("#insp-pos-2") == _shown(0.12, "length", "imperial")
    assert page.inner_text('[data-field="elevator/pos"] .field-label .unit').strip() == "in"
    assert page.get_attribute('#inspector [aria-label^="Increase z by"]', "aria-label") == "Increase z by 0.25 in"
    assert page.get_attribute("#insp-pos-0", "aria-label") == "Offset x (inches)"
    assert page.inner_text("#mass").endswith(" lb")
    # a typed offset in inches is saved in meters; the boxes not changed keep the file's exact values
    v = page.evaluate("__scrimmage.state.version")
    page.fill("#insp-pos-0", "4")
    page.keyboard.press("Enter")
    page.wait_for_function(f"__scrimmage.state.version > {v}")
    assert elevator()["pos"] == [0.1016, 0.0, 0.12]
    # a stock parameter in meters is a length: "4 in" may say its unit
    page.fill("#insp-p-travel", "40 in")
    v = page.evaluate("__scrimmage.state.version")
    page.keyboard.press("Enter")
    page.wait_for_function(f"__scrimmage.state.version > {v}")
    assert elevator()["travel"] == pytest.approx(1.016)
    assert "in" in page.inner_text('[data-field="elevator/param:travel"] .unit')

    # Review Focus 4: switching while typing keeps the box, and its text converted (A6: 12 in is 304.8 mm); the rest
    # follows at once
    page.fill("#insp-pos-1", "12")
    page.focus("#insp-pos-1")
    page_units(page, "metric")
    page.wait_for_function("document.querySelector('#insp-pos-0').value === '101.6'")
    assert page.input_value("#insp-pos-1") == "304.8"
    assert page.evaluate("document.activeElement.id") == "insp-pos-1"
    assert page.inner_text('[data-field="elevator/pos"] .field-label .unit').strip() == "mm"
    assert page.inner_text("#mass").endswith(" kg")
    assert page.get_attribute('#inspector [aria-label^="Increase z by"]', "aria-label") == "Increase z by 10 mm"
    assert page.get_attribute("#insp-pos-0", "aria-label") == "Offset x (millimeters)"
    v = page.evaluate("__scrimmage.state.version")
    page.keyboard.press("Enter")                                 # the 12 in typed, not 12 mm
    page.wait_for_function(f"__scrimmage.state.version > {v}")
    assert elevator()["pos"] == [0.1016, 0.3048, 0.12]
    # the other system's unit is refused, saying why
    page.fill("#insp-p-travel", "40 in")
    page.keyboard.press("Enter")
    err = page.locator('[data-field="elevator/param:travel"] .error')
    err.wait_for()
    assert "Units is set to Metric, so type mm here, not in" in err.inner_text()
    page.fill("#insp-p-travel", "900")
    v = page.evaluate("__scrimmage.state.version")
    page.keyboard.press("Enter")
    page.wait_for_function(f"__scrimmage.state.version > {v}")
    assert elevator()["travel"] == pytest.approx(0.9)


def test_a_refusal_stays_through_a_redraw(make_page):
    """A refused box (the other system's unit) keeps its text and message when the inspector is redrawn just after
    (the 3D view or a state arriving: CI saw the view's redraw drop both); a units change drops them."""
    page, cfg = make_page("elevator_arm.toml")
    page.evaluate("__scrimmage.select('elevator')")
    page.wait_for_selector("#insp-p-travel")
    page_units(page, "metric")
    page.wait_for_function("document.querySelector('#insp-p-travel').value === '1000'")
    page.fill("#insp-p-travel", "40 in")
    page.keyboard.press("Enter")
    err = page.locator('[data-field="elevator/param:travel"] .error')
    err.wait_for()
    page.evaluate("__scrimmage.render()")
    assert "Units is set to Metric, so type mm here, not in" in err.inner_text()
    assert page.input_value("#insp-p-travel") == "40 in"
    page_units(page, "imperial")
    page.wait_for_function(f"document.querySelector('#insp-p-travel').value === '{_shown(1.0, 'length', 'imperial')}'")
    assert err.count() == 0


def test_a_whole_number_refusal_keeps_its_text_through_a_redraw(make_page):
    """An int box given "2.5" is refused; a redraw keeps the text with the message, and a no-op commit (Enter again
    on the same text) keeps the message."""
    page, cfg = make_page("elevator_arm.toml")
    page.evaluate("__scrimmage.select('elevator')")
    page.wait_for_selector("#insp-p-stages")
    page.fill("#insp-p-stages", "2.5")
    page.keyboard.press("Enter")
    err = page.locator('[data-field="elevator/param:stages"] .error')
    err.wait_for()
    page.evaluate("__scrimmage.render()")
    assert "Enter a whole number." in err.inner_text()
    assert page.input_value("#insp-p-stages") == "2.5"
    page.focus("#insp-p-stages")
    page.keyboard.press("Enter")
    assert "Enter a whole number." in err.inner_text()


def test_switching_units_never_changes_the_robot_file(make_page):
    """Review Focus 1: the setting is display only. Switching (and the redraws it makes) writes nothing."""
    page, cfg = make_page("elevator_arm.toml")
    page.evaluate("__scrimmage.select('elevator')")
    page.wait_for_selector("#insp-pos-0")
    before = cfg.read_bytes()
    for system in ("metric", "imperial", "metric"):
        page_units(page, system)
        page.focus("#insp-pos-0")
        page.keyboard.press("Enter")                             # Enter on a box not changed sends nothing new
    page.wait_for_timeout(500)
    assert cfg.read_bytes() == before


def test_add_a_bench_idea_from_the_library(make_page, tmp_path):
    from assembler_idea_fixtures import write_idea_robot
    write_idea_robot(tmp_path / "r", rigid=True)
    page, cfg = make_page(None, subdir="r")
    page.wait_for_function("window.__scrimmage.state && !__scrimmage.state.read_only")
    page.wait_for_selector('button[aria-label="Add tray (Bench idea)"]')
    assert page.is_disabled('button[aria-label="Add brick (Bench idea)"]')
    assert "only balls run on a robot" in page.inner_text("#library")
    page.click('button[aria-label="Add tray (Bench idea)"]')
    page.wait_for_selector("#add-dialog[open]")
    assert page.inner_text("#add-source") == "Bench idea: ideas/tray.toml"
    page.select_option("#add-attach", "drive.top")
    v = page.evaluate("__scrimmage.state.version")
    page.click("#add-ok")
    page.wait_for_function(f"__scrimmage.state.version > {v}"
                           " && __scrimmage.state.parts.some(p => p.name === 'tray' && p.bench === 'ideas/tray.toml')"
                           " && __scrimmage.scene.instances.includes('tray')")
    assert page.inner_text('#tree [data-name="tray"] .tree-src') == "Bench idea ideas/tray.toml"
    assert 'bench = "ideas/tray.toml"' in cfg.read_text()
    assert page.is_disabled('button[aria-label="Add brick (Bench idea)"]')


def test_a_bench_idea_cant_be_the_first_part(make_page, tmp_path):
    """A robot with no parts can't be edited (it is read-only until it has one), so the dialog is opened on a page
    whose state is made to have none: the Add dialog says a Bench idea goes on another part, and OK is disabled."""
    from assembler_idea_fixtures import write_idea_robot
    write_idea_robot(tmp_path / "r")
    shutil.copy(tmp_path / "r" / "ideas" / "tray.toml", tmp_path / "r" / "ideas" / "tray2.toml")
    page, cfg = make_page(None, subdir="r")
    page.wait_for_function("window.__scrimmage.state && !__scrimmage.state.read_only && __scrimmage.state.parts.length")
    # two ideas of one name: their buttons say which file
    page.wait_for_selector('button[aria-label="Add tray (Bench idea ideas/tray2.toml)"]')
    assert page.locator('button[aria-label="Add tray (Bench idea ideas/tray.toml)"]').count() == 1
    page.evaluate("""async () => {
      const { store, ideaMeta } = await import('./app.js');
      const { openAddIdea } = await import('./library.js');
      store.state = { ...store.state, parts: [] };
      openAddIdea(ideaMeta('ideas/tray.toml'));
    }""")
    page.wait_for_selector("#add-dialog[open]")
    assert "A Bench idea goes on another part: add the robot's base first." in page.inner_text("#add-dialog")
    assert page.is_disabled("#add-ok")
    page.click("#add-cancel")


def test_the_inspector_of_a_bench_idea(make_page, tmp_path):
    """A Bench idea part: its source row, a Bench idea section with its weight and preload (no Parameters list),
    Device IDs from the idea's motorized shafts, and the Hand-off on a robot with a [shooter]."""
    import tomllib
    from assembler_idea_fixtures import with_tray, write_idea_robot
    cfg = write_idea_robot(tmp_path / "r", shooter=True)
    cfg.write_text(with_tray(cfg))
    page, cfg = make_page(None, subdir="r")
    page_units(page, "metric")
    page.wait_for_function("window.__scrimmage.state && !__scrimmage.state.read_only")
    page.evaluate("__scrimmage.select('tray')")
    page.wait_for_selector("#insp-handoff-feeds")
    src = page.inner_text("#inspector .source-row")
    assert "Bench idea" in src and "ideas/tray.toml" in src and "Part folder" not in src
    assert page.inner_text("label[for=insp-idea-mass]") == "Mass (kg)"
    assert page.input_value("#insp-idea-mass") == "2"
    assert page.inner_text("label[for=insp-idea-preload]") == "Preload (balls)"
    assert page.input_value("#insp-idea-preload") == "0"
    headings = page.locator("#inspector h3").all_inner_texts()
    assert "Parameters" not in headings and "Bench idea" in headings and "Device IDs" in headings, headings
    assert page.locator("#inspector .slot").count() == 1
    assert page.inner_text("#inspector .slot .field-label").startswith("roller")
    assert page.is_checked("#insp-handoff-none")
    # CI (a slow runner): the long poll brought the hand-off's new state before the edit's answer, and the notice
    # that follows the answer wasn't there yet. The hand-off's answer is held back here so that order happens each run
    page.evaluate("""() => { const f = window.fetch; window.fetch = async (u, o) => { const r = await f(u, o);
      if (String(u).includes('/api/robot/edit') && String(o && o.body).includes('"handoff"'))
        await new Promise(z => setTimeout(z, 800));
      return r; }; }""")
    v = page.evaluate("__scrimmage.state.version")
    page.check("#insp-handoff-feeds")
    page.wait_for_function(f"__scrimmage.state.version > {v}")
    page.wait_for_function("__scrimmage.state.shooter && __scrimmage.state.shooter.intake_part === 'tray'")
    page.wait_for_function("document.querySelector('#notices').textContent.includes('[shooter.intake]')")
    assert page.is_checked("#insp-handoff-feeds")
    # the weight: a new value is written, an empty box removes the key
    v = page.evaluate("__scrimmage.state.version")
    page.fill("#insp-idea-mass", "3.5")
    page.keyboard.press("Enter")
    page.wait_for_function(f"__scrimmage.state.version > {v}")
    assert "mass = 3.5" in cfg.read_text()
    v = page.evaluate("__scrimmage.state.version")
    page.fill("#insp-idea-preload", "2")
    page.keyboard.press("Enter")
    page.wait_for_function(f"__scrimmage.state.version > {v}")
    assert "preload = 2" in cfg.read_text()
    v = page.evaluate("__scrimmage.state.version")
    page.fill("#insp-idea-mass", "")
    page.keyboard.press("Enter")
    page.wait_for_function(f"__scrimmage.state.version > {v}")
    assert "mass" not in tomllib.loads(cfg.read_text())["part"][-1]


def test_a_bench_idea_without_a_shooter_has_no_hand_off(make_page, tmp_path):
    from assembler_idea_fixtures import with_tray, write_idea_robot
    cfg = write_idea_robot(tmp_path / "r")
    cfg.write_text(with_tray(cfg))
    page, cfg = make_page(None, subdir="r")
    page.wait_for_function("window.__scrimmage.state && !__scrimmage.state.read_only")
    page.evaluate("__scrimmage.select('tray')")
    page.wait_for_selector("#insp-idea-mass")
    assert page.locator("#insp-handoff-feeds").count() == 0
    assert "Hand-off" not in page.inner_text("#inspector")


def test_a_bench_idea_whose_file_is_missing_says_why(make_page, tmp_path):
    from assembler_idea_fixtures import with_tray, write_idea_robot
    cfg = write_idea_robot(tmp_path / "r")
    cfg.write_text(with_tray(cfg))
    page, cfg = make_page(None, subdir="r")
    page.wait_for_function("window.__scrimmage.state && !__scrimmage.state.read_only")
    page.evaluate("__scrimmage.select('tray')")
    page.wait_for_selector("#insp-idea-mass")
    (tmp_path / "r" / "ideas" / "tray.toml").unlink()       # the idea file is watched: the robot reloads
    page.wait_for_selector("#insp-idea-error")
    assert "tray.toml" in page.inner_text("#insp-idea-error")
    assert page.input_value("#insp-idea-mass") != ""


def test_a_refused_hand_off_puts_the_choice_back(make_page, tmp_path):
    """Fed by on the two-lane stock shooter: the loader refuses it (the idea has one inlet), nothing is written and
    the radios show what the file says again."""
    from assembler_idea_fixtures import with_tray, write_idea_robot
    cfg = write_idea_robot(tmp_path / "r", shooter=True)
    cfg.write_text(with_tray(cfg))
    page, cfg = make_page(None, subdir="r")
    page.wait_for_function("window.__scrimmage.state && !__scrimmage.state.read_only")
    page.evaluate("__scrimmage.select('tray')")
    page.wait_for_selector("#insp-handoff-fed")
    before = cfg.read_text()
    page.check("#insp-handoff-fed")
    page.wait_for_function("__scrimmage.store.lastErrors.some(e => e.message.includes('lane count 2'))")
    page.wait_for_function("document.querySelector('#insp-handoff-none').checked"
                           " && !document.querySelector('#insp-handoff-fed').checked")
    assert cfg.read_text() == before


def test_an_ideas_weight_and_preload_errors_show_beside_their_boxes(make_page, tmp_path):
    """The loader's mass and preload errors are fields <part>/mass and <part>/preload; a weight of 0 or less is
    refused on the page."""
    import tomlkit
    from assembler_idea_fixtures import with_tray, write_idea_robot
    cfg = write_idea_robot(tmp_path / "r")
    doc = tomlkit.parse(with_tray(cfg))
    del doc["range"]                                   # the plain field: no balls for a preload
    cfg.write_text(tomlkit.dumps(doc))
    page, cfg = make_page(None, subdir="r")
    page.wait_for_function("window.__scrimmage.state && !__scrimmage.state.read_only")
    page.evaluate("__scrimmage.select('tray')")
    page.wait_for_selector("#insp-idea-preload")
    before = cfg.read_text()
    page.fill("#insp-idea-preload", "2")
    page.keyboard.press("Enter")
    page.wait_for_selector('[data-field="tray/preload"] > .field-msgs .error')
    assert "preload needs balls" in page.inner_text('[data-field="tray/preload"] > .field-msgs')
    assert page.input_value("#insp-idea-preload") == "2"
    page.fill("#insp-idea-mass", "0")
    page.keyboard.press("Enter")
    page.wait_for_selector('[data-field="tray/mass"] > .field-msgs .error')
    assert "more than 0" in page.inner_text('[data-field="tray/mass"] > .field-msgs')
    assert cfg.read_text() == before


def test_idea_boxes_in_3d_and_snap(make_page, tmp_path):
    """Two ideas on the robot: their inlet (green) and outlet (blue) boxes are drawn; Snap moves tray's outlet onto
    launch's inlet, launch stays, and Undo puts tray back."""
    import tomllib
    from assembler_idea_fixtures import with_two_ideas, write_idea_robot
    cfg = write_idea_robot(tmp_path / "r", shooter=True)
    cfg.write_text(with_two_ideas(cfg))
    page, cfg = make_page(None, subdir="r")
    page.wait_for_function("window.__scrimmage.state && !__scrimmage.state.read_only")
    page.wait_for_function("__scrimmage.scene.ideaBoxes === 4")
    colors = page.evaluate("__scrimmage.scene.ideaBoxColors")
    assert sorted((c["instance"], c["kind"], c["name"]) for c in colors) == [
        ("launch", "inlet", "feed"), ("launch", "outlet", "out"), ("tray", "inlet", "feed"), ("tray", "outlet", "out")]
    for c in colors:
        r, g, b = (int(c["color"][i:i + 2], 16) for i in (1, 3, 5))
        if c["kind"] == "inlet":
            assert g > r and g > b, c
        else:
            assert b > r and b > g, c
        assert c["visible"], c
    page.click("#view-mounts")       # the Mounts button hides them with the triads
    assert not any(c["visible"] for c in page.evaluate("__scrimmage.scene.ideaBoxColors"))
    page.click("#view-mounts")
    page.evaluate("__scrimmage.select('tray')")
    page.wait_for_selector("#insp-snap-target")
    options = page.locator("#insp-snap-target option").all_inner_texts()
    assert options == ["launch: inlet feed", "launch: outlet out", "the shooter's intake zone"], options
    assert page.is_hidden("#insp-snap-mine")      # one outlet: nothing to choose
    before = {p["name"]: p for p in tomllib.loads(cfg.read_text())["part"]}
    page.select_option("#insp-snap-target", label="launch: inlet feed")
    v = page.evaluate("__scrimmage.state.version")
    page.click("#insp-snap")
    page.wait_for_function(f"__scrimmage.state.version > {v}")
    after = {p["name"]: p for p in tomllib.loads(cfg.read_text())["part"]}
    assert after["tray"]["pos"] != before["tray"]["pos"] and after["launch"] == before["launch"]
    tray = page.evaluate("__scrimmage.state.parts.find(p => p.name === 'tray').pos")
    assert tray == pytest.approx(after["tray"]["pos"])
    _undo(page)
    assert tomllib.loads(cfg.read_text())["part"] == list(before.values())


def test_an_idea_sunk_into_the_chassis_warns_on_its_tree_row(make_page, tmp_path):
    """tray's floor plate 5 mm into the chassis's top: its tree row has a warning dot and the status line counts the
    warning; raised clear (an edit), the dot goes."""
    import tomlkit
    from assembler_idea_fixtures import with_tray, write_idea_robot
    cfg = write_idea_robot(tmp_path / "r")
    doc = tomlkit.parse(with_tray(cfg))
    tray = next(p for p in doc["part"] if p["name"] == "tray")
    tray["pos"] = [0.0, 0.0, 0.0]
    tray["ids"] = {"roller": "PWM:4"}           # so its only warning is the overlap
    cfg.write_text(tomlkit.dumps(doc))
    page, cfg = make_page(None, subdir="r")
    page.wait_for_function("window.__scrimmage.state && !__scrimmage.state.read_only")
    page.wait_for_selector('.tree-item[data-name="tray"] > .tree-row .dot-warning')
    fields = page.evaluate("__scrimmage.state.warnings.map(w => w.field)")
    assert [f for f in fields if f.startswith("tray/")] == ["tray/overlap"], fields
    assert f"{len(fields)} warning" in _problems(page)
    assert "tray's floor is inside drive's chassis" in page.inner_text("body")
    page.evaluate("__scrimmage.select('tray')")
    page.wait_for_selector("#insp-pos-2")
    page.fill("#insp-pos-2", "12")             # inches (the default Units): 0.3 m up, clear of the chassis
    page.keyboard.press("Enter")
    page.wait_for_function("!__scrimmage.state.warnings.some(w => w.field === 'tray/overlap')")
    assert page.locator('.tree-item[data-name="tray"] > .tree-row .dot').count() == 0


def test_add_folder_has_a_browse_that_fills_in_the_path(make_page, tmp_path):
    parts = tmp_path / "myparts"
    (parts / "thing").mkdir(parents=True)
    shutil.copy(REPO / "tests" / "parts" / "intake" / "part.toml", parts / "thing" / "part.toml")
    page, _ = make_page("kitbot.toml")
    page.wait_for_function("window.__scrimmage.state && !__scrimmage.state.read_only")
    page.click("#folder-browse")
    page.wait_for_selector(".folder-browse .browse .browse-path")
    page.click('.folder-browse [data-use-folder="myparts"]')
    assert page.input_value("#folder-path") == str(parts)
    assert page.is_hidden(".folder-browse")
    # the folder shown, from inside it
    page.click("#folder-browse")
    page.fill(".folder-browse .browse-path", str(parts))
    page.press(".folder-browse .browse-path", "Enter")
    page.wait_for_selector('.folder-browse [data-entry="thing"]')
    page.click(".folder-browse [data-use-folder-here]")
    assert page.input_value("#folder-path") == str(parts)
    page.click(".folder-form button[type=submit]")
    page.wait_for_function("document.querySelector('#library').innerText.includes('thing')")
