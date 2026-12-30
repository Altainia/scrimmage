"""Make every picture the docs use, again: one command, so they can be retaken whenever the app changes.

    PYTHONPATH=$PWD .venv/bin/python tools/screenshots.py                    # all of them, written over the repo's
    PYTHONPATH=$PWD .venv/bin/python tools/screenshots.py --only drive bench-tab --out /tmp/shots
    PYTHONPATH=$PWD .venv/bin/python tools/screenshots.py --list

The pictures (NAME: file, where it is used, what it shows and how it is made):

  scene             docs/img/scene.png (README, top). MuJoCo's own render of the kitbot (configs/kitbot.toml) on its field,
                    a second into its autonomous routine, seen from behind it looking along the path it drove toward
                    the center obstacle: `scrimmage run tools/screenshots/kitbot_scene.toml`, whose one free-camera
                    [[step.screenshot]] is copied.
  auto_run          docs/img/auto_run.png (README, "What it looks like"). tools/plot_run.py on the run.csv of
                    `scrimmage run scenarios/kitbot_auto.toml`: the path (ground truth against the robot's own
                    odometry, in WPILib 2027's field frame), the speed and the battery voltage.
  teleop_ram        docs/img/teleop_ram.png (same section). tools/plot_run.py --obstacle on the run.csv of
                    `scrimmage run tools/screenshots/kitbot_teleop_ram.toml`: the kitbot driven with the left stick
                    at full speed into the center obstacle, stalled against it for two seconds, then turned away.
  assembler         docs/img/assembler.png (README, docs/guide/assembler.md). The Robot tab on a copy of
                    configs/swerve.toml with an arm added on drive.top through the Add button, its pivot motor and
                    encoder typed in (PWM:3, DIO:0) in the inspector, so the status bar says No problems, and the 3D
                    view fitted.
  robot-code        docs/img/robot-code.png (docs/guide/assembler.md, "Robot code"). The Robot tab's Robot code panel on a
                    copy of configs/maxswerve_py.toml and its robot program examples/robotpy_maxswerve (copied as
                    my-robot/), a REV robot so the device table has devices it checks: the project found, the
                    readiness checklist, where it starts, and after Start and check devices the SPARKs matched.
                    1500 x 1500, so the whole panel shows.
  scenario-editor   docs/img/scenario-editor.png (README, docs/guide/scenario-editor.md). The Scenario tab after a failed
                    run: a copy of tools/screenshots/kitbot_teleop_ram.toml (and of the kitbot) whose ram step says the
                    robot must never touch the obstacle (it does), with that step open in the step editor and the
                    report on the right.
  drive             docs/img/drive.png (README, docs/guide/drive.md). The Drive tab on a copy of configs/range_practice.toml
                    (its robot program examples/robotpy_range), so the Practice row shows: started, station blue2 and
                    the Driver station camera, teleop enabled, and the 2 key held (shoot) until half the preload has
                    been fired, so balls are in the air between the robot and the HUB.
  bench-tab         docs/img/bench-tab.png (README, docs/guide/bench-tab.md). The Bench tab on a folder with copies of
                    examples/bench/pinch_car.toml and bounce_bar.toml, after a real run of the bounce bar idea, with
                    three of its numbers talked about (as an agent's bench_focus pins them): the idea, its picture and
                    headlines, the Change it panel and the other ideas. 1920 x 1080, a projector.
  part-tab          docs/img/part-tab.png (README, docs/guide/part-tab.md). The Part tab on a copy of
                    examples/blocks/ladder_climber's import (parts/climber.import.toml and climber.step), the crank
                    body selected: the bodies and the checklist, the 3D view of the crank climber, and the crank's
                    inspector (material, weight, how it moves).
  setup-tab         docs/img/setup-tab.png (docs/guide/test-tab.md, "Setup"). The Setup tab on a copy of
                    examples/blocks/ladder_climber/climb.test.toml with Where it starts set to A hook at a bar (the
                    first hook, rung1): the field, the start boxes and their 3D preview, and the hooks.
  test-tab          docs/img/test-tab.png (README, docs/guide/test-tab.md). The Test tab on a copy of
                    examples/blocks/intake/intake.test.toml after Run: the blocks, the outcome, the replay at its end
                    (framed on the robot again, then turned to show the ball in the bin) and the chart. 1400 x 1000,
                    so the chart shows under the replay.

How: everything runs in a scratch folder (a new temporary one, or --work), on copies of the files named above, so the
repo gains no run folders. The web app is `scrimmage edit` in a child process, driven by headless Chromium through
Playwright (tests/browser_harness.py finds the Chromium, as the browser tests do) at a fixed window size, with its own
settings file in the scratch folder (light theme, American English, the default Units: Imperial) so this computer's
own settings are neither read nor changed, and its own recent list, cache and team folders. Each picture waits for
its content by condition (a 3D view drawn, a run finished, a replay loaded), never by a fixed sleep alone. Paths of
the scratch folder that the page shows are swapped for neutral ones, and a picture that still shows a path of this
computer is refused. Each PNG is written with Pillow's optimizer, and cut to a 256-color palette if it would still be
over MAX_BYTES.

A picture that fails doesn't stop the others: the command says which failed (exit code 1), keeps the scratch folder
and saves each failed page there as FAILED-<name>.png. The robot sessions (robot-code, drive, scenario-editor) need
NetworkTables' port 5810: when another robot program on this computer holds it, run those again later with --only.
"""

from __future__ import annotations

import argparse
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

REPO = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent / "screenshots"
sys.path.insert(0, str(REPO / "tests"))   # browser_harness: the browser tests' Chromium lookup and close
MAX_BYTES = 400_000
SETTINGS = 'units = "imperial"\nlanguage = "en-US"\ntheme = "light"\n'
VIEWPORT = (1400, 900)   # the existing pictures' size; the Bench tab's is a projector's 1920 x 1080


@dataclass
class Shot:
    name: str
    path: str                       # where it goes, relative to --out
    make: Callable[["Work", Path], None]   # writes the picture to the path it is given


class Work:
    """The scratch folder, the environment every child process gets, and the browser (started on first use)."""

    def __init__(self, root: Path):
        self.root = root
        (root / "config").mkdir(parents=True, exist_ok=True)
        (root / "config" / "settings.toml").write_text(SETTINGS)
        self.env = dict(os.environ)
        for k in ("SCRIMMAGE_CAD", "SCRIMMAGE_CODE"):   # team folders named by the environment
            self.env.pop(k, None)
        self.env.update({
            "PYTHONPATH": os.pathsep.join([str(REPO), *filter(None, [os.environ.get("PYTHONPATH")])]),
            "SCRIMMAGE_CONFIG": str(root / "config"),
            "SCRIMMAGE_RECENT": str(root / "recent.json"),
            "SCRIMMAGE_CACHE": str(root / "cache"),
            "SCRIMMAGE_FOLDERS": str(root / "folders.json"),
        })
        self._pw = None
        self._browser = None
        self.last_page = None   # a failed picture's page is saved as FAILED-<name>.png in the scratch folder
        self.servers: list[EditServer] = []

    def folder(self, name: str) -> Path:
        """A new empty folder in the scratch folder (an old one of that name is cleared)."""
        p = self.root / name
        if p.exists():
            shutil.rmtree(p)
        p.mkdir(parents=True)
        return p

    def run(self, scenario: Path, out: Path) -> Path:
        """`scrimmage run <scenario> --out <out>`; returns the report folder. A failing check is fine (exit 1: the
        pictures are of the run, not its verdict); a scenario that couldn't run (exit 2) is not."""
        if out.exists():
            shutil.rmtree(out)
        p = subprocess.run([sys.executable, "-m", "scrimmage", "run", str(scenario), "--out", str(out)],
                           env=self.env, cwd=self.root, capture_output=True, text=True)
        if p.returncode not in (0, 1) or not (out / "run.csv").is_file():
            raise RuntimeError(f"scrimmage run {scenario.name} failed ({p.returncode}):\n"
                               f"{p.stdout[-4000:]}{p.stderr[-4000:]}")
        print(p.stdout.strip().splitlines()[-1] if p.stdout.strip() else "", flush=True)
        return out

    # -- the web app

    @property
    def browser(self):
        if self._browser is None:
            from playwright.sync_api import sync_playwright
            from browser_harness import GL_ARGS, _find_chromium
            exe = _find_chromium(sync_playwright)
            self._pw = sync_playwright().start()
            self._browser = self._pw.chromium.launch(headless=True, args=GL_ARGS,
                                                     **({"executable_path": exe} if exe else {}))
        return self._browser

    def page(self, target: Path | None, cwd: Path, viewport=VIEWPORT):
        """(page, errors): `scrimmage edit <target>` started in `cwd` and a fresh light-theme page on it. The server
        and the page last until finish()."""
        srv = EditServer(self, target, cwd)
        ctx = self.browser.new_context(viewport={"width": viewport[0], "height": viewport[1]}, color_scheme="light",
                                       locale="en-US")
        srv.contexts.append(ctx)
        page = ctx.new_page()
        page.set_default_timeout(60000)
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        page.goto(srv.url)
        self.last_page = page
        return page, errors

    def finish(self):
        """Close the pages and stop the `scrimmage edit` servers the last picture started."""
        from browser_harness import close_context
        for s in list(self.servers):
            for c in s.contexts:
                close_context(c)
            s.stop()
        self.last_page = None

    def close(self):
        from browser_harness import close_browser
        self.finish()
        if self._browser is not None:
            close_browser(self._browser)
            self._pw.stop()


class EditServer:
    """`scrimmage edit --no-browser` in a child process (as tests/test_assembler_browser.py's Server)."""

    def __init__(self, work: Work, target: Path | None, cwd: Path):
        self.work = work
        self.contexts: list = []
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "scrimmage", "edit", *([str(target)] if target else []), "--no-browser"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=cwd, env=work.env)
        work.servers.append(self)
        lines: queue.Queue = queue.Queue()
        threading.Thread(target=lambda: [lines.put(ln) for ln in self.proc.stdout], daemon=True).start()
        self.url, self.output = None, ""
        try:
            while self.url is None:
                ln = lines.get(timeout=90)
                self.output += ln
                m = re.search(r"http://127\.0\.0\.1:\d+/#token=\S+", ln)
                if m:
                    self.url = m.group(0)
        except queue.Empty:
            self.stop()
            raise RuntimeError(f"scrimmage edit printed no URL:\n{self.output}")

    def stop(self):
        if self in self.work.servers:
            self.work.servers.remove(self)
        self.proc.terminate()
        try:
            self.proc.wait(15)
        except subprocess.TimeoutExpired:
            self.proc.kill()


def scrub(page, work: Work) -> None:
    """Swap the scratch folder's paths the page shows (in text, input values and tooltips) for neutral ones, then refuse
    a page that still shows a path of this computer."""
    pairs = [(str(work.root), "~/robots"), (str(REPO), "~/scrimmage"), (str(Path.home()), "~")]
    page.evaluate("""(map) => {
        const swap = (t) => map.reduce((a, [from, to]) => a.split(from).join(to), t);
        const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        for (let n = w.nextNode(); n; n = w.nextNode()) if (n.nodeValue.includes('/')) n.nodeValue = swap(n.nodeValue);
        for (const el of document.querySelectorAll('input, textarea, [title]')) {
            if (el.value && el.value.includes('/')) el.value = swap(el.value);
            if (el.title && el.title.includes('/')) el.title = swap(el.title);
        }
    }""", [list(p) for p in pairs])
    shown = page.inner_text("body")
    for bad in (str(work.root), str(REPO), str(Path.home()), "/tmp/"):
        i = shown.find(bad)
        if i >= 0:
            raise RuntimeError(f"the picture would show {bad!r}: ...{shown[max(0, i - 100):i + 100]}...")


def settle(page, frames: int = 10) -> None:
    """Let the page draw a few more frames (3D views, layout after the last change) before a picture."""
    page.evaluate("(n) => new Promise((done) => {"
                  " const f = (k) => k ? requestAnimationFrame(() => f(k - 1)) : done(); f(n); })", frames)


def snap(page, out: Path, errors: list[str]) -> None:
    if errors:
        raise RuntimeError(f"the page reported errors: {errors}")
    settle(page)
    page.screenshot(path=str(out))


def save_png(src: Path, out: Path) -> None:
    """Write src to out optimized; cut to a 256-color palette when that is still over MAX_BYTES."""
    from PIL import Image
    out.parent.mkdir(parents=True, exist_ok=True)
    img = Image.open(src)
    img.load()
    img = img.convert("RGB")
    img.save(out, optimize=True)
    if out.stat().st_size > MAX_BYTES:
        img.quantize(256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(out, optimize=True)
    print(f"  {out} ({img.width} x {img.height}, {out.stat().st_size // 1000} KB)", flush=True)


# -- the pictures ------------------------------------------------------------------------------------------------------

def shot_scene(work: Work, out: Path) -> None:
    rep = work.run(HERE / "kitbot_scene.toml", work.root / "runs" / "scene")
    pics = sorted(rep.glob("*-free.png"))
    if len(pics) != 1:
        raise RuntimeError(f"kitbot_scene.toml should take one free-camera screenshot, found {pics}")
    shutil.copy(pics[0], out)


def _plot(csv: Path, out: Path, title: str, *extra: str) -> None:
    subprocess.run([sys.executable, str(REPO / "tools" / "plot_run.py"), str(csv), "-o", str(out), "--title", title,
                    *extra], check=True, stdout=subprocess.DEVNULL)


def shot_auto_run(work: Work, out: Path) -> None:
    rep = work.run(REPO / "scenarios" / "kitbot_auto.toml", work.root / "runs" / "auto")
    _plot(rep / "run.csv", out, "Autonomous: drive 2 m, turn 90°, drive 1 m")


def shot_teleop_ram(work: Work, out: Path) -> None:
    rep = work.run(HERE / "kitbot_teleop_ram.toml", work.root / "runs" / "teleop_ram")
    _plot(rep / "run.csv", out, "Teleop: full speed into the obstacle, then turn away", "--obstacle")


def shot_assembler(work: Work, out: Path) -> None:
    # the config in <work>/assembler/robot with the server in <work>/assembler: the header says "swerve.toml in robot/"
    top = work.folder("assembler")
    (top / "robot").mkdir()
    cfg = top / "robot" / "swerve.toml"
    shutil.copy(REPO / "configs" / "swerve.toml", cfg)
    page, errors = work.page(cfg, top)
    page.wait_for_function("window.__scrimmage && __scrimmage.state && __scrimmage.scene && __scrimmage.scene.meshes > 0")
    v0 = page.evaluate("__scrimmage.state.version")
    page.click('button[aria-label="Add arm"]')
    page.wait_for_selector("#add-dialog[open]")
    page.select_option("#add-attach", "drive.top")
    page.click("#add-ok")
    page.wait_for_function(f"__scrimmage.state.version > {v0} && __scrimmage.state.parts.some(p => p.name === 'arm')")
    page.wait_for_function("__scrimmage.scene.instances.includes('arm')")
    page.fill("#insp-id-pivot", "PWM:3")
    page.keyboard.press("Enter")
    page.wait_for_function("__scrimmage.state.parts.find(p => p.name === 'arm').ids.pivot === 'PWM:3'")
    page.fill("#insp-id-encoder", "DIO:0")   # with both IDs the status bar says No problems
    page.keyboard.press("Enter")
    page.wait_for_function("__scrimmage.state.parts.find(p => p.name === 'arm').ids.encoder === 'DIO:0' "
                           "&& !__scrimmage.state.warnings.length && !__scrimmage.state.errors.length")
    page.click("#view-frame")
    page.evaluate("document.querySelector('#inspector').scrollTop = 0")
    scrub(page, work)
    snap(page, out, errors)


def _stop_live(page) -> None:
    """Stop the page's running robot (the Drive tab's session) and wait until it has stopped."""
    page.evaluate("""async () => {
      const t = new URLSearchParams(location.hash.slice(1)).get('token');
      await fetch('/api/live/stop', {method: 'POST', body: '{}',
                                     headers: {'X-Scrimmage-Token': t, 'Content-Type': 'application/json'}});
    }""")


def shot_robot_code(work: Work, out: Path) -> None:
    top = work.folder("robot-code")
    # a REV robot: the device table checks SPARKs (PWM and DIO devices it lists as not checked)
    shutil.copytree(REPO / "examples" / "robotpy_maxswerve", top / "my-robot",
                    ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "logs", "*.hoot", "tests"))
    cfg = top / "maxswerve.toml"
    cfg.write_text((REPO / "configs" / "maxswerve_py.toml").read_text()
                   .replace('cwd = "../examples/robotpy_maxswerve"', 'cwd = "my-robot"'))
    page, errors = work.page(cfg, top, viewport=(1500, 1500))
    page.wait_for_function("window.__scrimmage && __scrimmage.state && __scrimmage.code")
    page.click("#center-code")
    page.wait_for_function("__scrimmage.code && __scrimmage.code.state && __scrimmage.code.state.checks")
    page.click("#code-check-devices")
    page.wait_for_selector("#code-run-status:not([hidden])")
    page.wait_for_function("__scrimmage.code.devices && __scrimmage.code.devices.settled", timeout=120000)
    page.wait_for_selector("#code-devices tr[data-status='ok']")
    page.evaluate("document.querySelector('#code-panel').scrollTop = 0")
    scrub(page, work)
    try:
        snap(page, out, errors)
    finally:
        _stop_live(page)


def _kitbot_copy(top: Path) -> Path:
    """configs/kitbot.toml as <top>/kitbot.toml with its robot program copied to <top>/my-robot: the paths a page shows
    are then short and neutral."""
    shutil.copytree(REPO / "examples" / "robotpy_kitbot", top / "my-robot",
                    ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "logs", "*.hoot", "tests"))
    cfg = top / "kitbot.toml"
    cfg.write_text((REPO / "configs" / "kitbot.toml").read_text()
                   .replace('cwd = "../examples/robotpy_kitbot"', 'cwd = "my-robot"'))
    return cfg


def shot_scenario_editor(work: Work, out: Path) -> None:
    top = work.folder("scenario")
    _kitbot_copy(top)
    scn = top / "ram_test.toml"
    text = (HERE / "kitbot_teleop_ram.toml").read_text().replace('"../../configs/kitbot.toml"', '"kitbot.toml"')
    if 'must_touch = "obstacle"' not in text:
        raise RuntimeError("kitbot_teleop_ram.toml no longer has the must_touch check this picture turns around")
    text = re.sub(r'(?m)^description = ".*"$', 'description = "Full speed in teleop without touching the obstacle"', text)
    scn.write_text(text.replace('must_touch = "obstacle"', 'never_touch = "obstacle"'))
    page, errors = work.page(scn, top)
    page.wait_for_selector(".step-row")
    page.wait_for_function("__scrimmage.scenario && __scrimmage.scenario.signals && __scrimmage.scenario.runs")
    page.click("#step-row-1")   # the ram step, in the step editor
    n = page.evaluate("__scrimmage.scenario.runs.length")
    page.click("#run-btn")
    page.wait_for_function(f"__scrimmage.scenario.runs.length === {n + 1}")
    page.wait_for_function("__scrimmage.scenario.runs[0].state !== 'running'", timeout=180000)
    state = page.evaluate("__scrimmage.scenario.runs[0].state")
    if state != "failed":
        raise RuntimeError(f"the run should fail its never_touch check, but it {state}")
    page.wait_for_selector("#run-report .rp-check.rp-fail")
    scrub(page, work)
    snap(page, out, errors)


def shot_drive(work: Work, out: Path) -> None:
    top = work.folder("drive")
    shutil.copytree(REPO / "examples" / "robotpy_range", top / "my-robot",
                    ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "logs", "*.hoot"))
    cfg = top / "range_practice.toml"
    cfg.write_text((REPO / "configs" / "range_practice.toml").read_text()
                   .replace('cwd = "../examples/robotpy_range"', 'cwd = "my-robot"'))
    page, errors = work.page(cfg, top)
    page.wait_for_function("window.__scrimmage && __scrimmage.state && __scrimmage.live")
    page.click("#tab-btn-drive")
    page.wait_for_selector("#tab-drive:not([hidden])")
    page.wait_for_function("__scrimmage.live && __scrimmage.live.connected")
    page.click("#drive-start")
    try:
        page.wait_for_function("__scrimmage.live.state && __scrimmage.live.state.state === 'running' "
                               "&& __scrimmage.live.state.readouts", timeout=120000)
        # blue2, the middle station: its Driver station camera looks over the robot at the HUB it faces
        page.select_option("#drive-station", "blue2")
        page.wait_for_function("__scrimmage.live.state.match.station === 'blue2'")
        page.select_option("#drive-camera", "driver")
        page.click("[data-key='mode-teleop']")
        page.click("#drive-enable")
        page.wait_for_function("__scrimmage.live.state.enabled && __scrimmage.live.state.mode === 'teleop'")
        page.click("#drive-hud")   # out of any box, so the keys go to the robot
        page.keyboard.down("2")    # hold 2: shoot (the launcher spins up, then the feeder feeds)
        # half the preload fired: balls in the air between the robot and the HUB
        page.wait_for_function("__scrimmage.live.state.readouts.range.fired >= 4", timeout=60000)
        scrub(page, work)
        snap(page, out, errors)
        page.keyboard.up("2")
    finally:
        _stop_live(page)


def shot_bench_tab(work: Work, out: Path) -> None:
    top = work.folder("bench")
    folder = top / "kickoff"
    folder.mkdir()
    now = time.time()
    for i, name in enumerate(["pinch_car.toml", "bounce_bar.toml"]):   # the bounce bar newest: it is shown first
        shutil.copy(REPO / "examples" / "bench" / name, folder / name)
        os.utime(folder / name, (now - 100 + 50 * i, now - 100 + 50 * i))
    # the numbers an agent talked about (its bench_focus tool does this): the Change it panel shows them
    from scrimmage.bench import session
    session.bump(folder, folder / "bounce_bar.toml",
                 ["shaft.top.target_rps", "shaft.bottom.target_rps", "bar.kicker.spring"])
    page, errors = work.page(folder, top, viewport=(1920, 1080))
    page.wait_for_function("window.__scrimmageBench && __scrimmageBench.state && __scrimmageBench.shown")
    page.wait_for_function("document.querySelector('#bench-name')?.textContent === 'bounce bar'")
    page.wait_for_selector("#bench-focus input[data-key='bar.kicker.spring']")
    page.click("#bench-run")
    page.wait_for_function("document.querySelector('#bench-headlines').textContent.includes('left through')",
                           timeout=180000)
    page.wait_for_function("document.querySelector('#bench-picture').complete "
                           "&& document.querySelector('#bench-picture').naturalWidth > 100")
    scrub(page, work)
    snap(page, out, errors)


def _blocks_example(work: Work, name: str, example: str) -> Path:
    """A copy of examples/blocks/<example> (its parts, stand-in robot and tests) in a new scratch folder."""
    top = work.folder(name)
    shutil.copytree(REPO / "examples" / "blocks" / example, top / example,
                    ignore=shutil.ignore_patterns("__pycache__", "*-runs", "*.sweep"))
    return top / example


def shot_part_tab(work: Work, out: Path) -> None:
    folder = _blocks_example(work, "part", "ladder_climber")
    page, errors = work.page(folder / "parts" / "climber.import.toml", folder)
    page.wait_for_function("window.__scrimmagePart && __scrimmagePart.store.state && __scrimmagePart.scene"
                           " && __scrimmagePart.scene.drawn.length > 0")
    page.click('#part-tree [data-body="crank"]')   # the crank: its joint, its motor and how it turns, in the inspector
    page.wait_for_function("__scrimmagePart.store.sel.kind === 'body'")
    scrub(page, work)
    snap(page, out, errors)


TEST_READY = ("window.__scrimmageTest && __scrimmageTest.state && __scrimmageTest.workspace"
              " && __scrimmageTest.workspace.getAllBlocks(false).length > 0")


def shot_setup_tab(work: Work, out: Path) -> None:
    folder = _blocks_example(work, "setup", "ladder_climber")
    page, errors = work.page(folder / "climb.test.toml", folder)
    page.wait_for_function(TEST_READY)
    page.click("#tab-btn-setup")
    page.wait_for_selector("#tab-setup:not([hidden]) #test-start-view")
    # Where it starts: A hook at a bar (the first hook, the first rung), so the preview shows the hook on rung1
    page.select_option("#test-start-at", "bar")
    page.wait_for_function("__scrimmageTest.start().forward > 0 && __scrimmageTest.start().root !== null")
    scrub(page, work)
    snap(page, out, errors)


def shot_test_tab(work: Work, out: Path) -> None:
    folder = _blocks_example(work, "test", "intake")
    page, errors = work.page(folder / "intake.test.toml", folder, viewport=(1400, 1000))
    page.wait_for_function(TEST_READY)
    page.click("#tab-btn-test")
    page.wait_for_function("!document.querySelector('#test-run').disabled")
    page.click("#test-run")
    page.wait_for_function("__scrimmageTest.replay.runId === '001' && __scrimmageTest.state.running === null",
                           timeout=300000)
    # the replay at its end: the ball in the bin (drag the scrub bar past its end)
    box = page.locator("#test-scrub").bounding_box()
    y = box["y"] + box["height"] / 2
    page.mouse.move(box["x"] + 4, y)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] / 2, y, steps=5)
    page.mouse.move(box["x"] + box["width"] + 20, y, steps=5)
    page.mouse.up()
    page.wait_for_function("Math.abs(__scrimmageTest.replay.time"
                           " - Number(document.querySelector('#test-scrub').max)) < 0.05")
    # the replay's orbit is framed on the robot where it started; frame it again where the robot is now, as the
    # replay does when it first shows a run
    page.evaluate("() => { const v = __scrimmageTest.replay.view; v.orbitFromFollow(); v.requestRender(); }")
    # then turned (a drag across it, about the robot under the pointer) to look at the intake's front and the bin
    rb = page.locator("#test-replay").bounding_box()
    x, y = rb["x"] + rb["width"] / 2, rb["y"] + rb["height"] * 0.55
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 320, y + 30, steps=16)
    page.mouse.up()
    # the run column scrolled so the outcome is at its top: the outcome, the replay and the chart all show
    page.evaluate("""() => {
        const title = document.querySelector('#test-result-title');
        let col = title.parentElement;
        const scrolls = (e) => e.scrollHeight > e.clientHeight && getComputedStyle(e).overflowY !== 'visible';
        while (col && !scrolls(col)) col = col.parentElement;
        if (col) col.scrollTop += title.getBoundingClientRect().top - col.getBoundingClientRect().top - 8;
    }""")
    scrub(page, work)
    snap(page, out, errors)


SHOTS = [
    Shot("scene", "docs/img/scene.png", shot_scene),
    Shot("auto_run", "docs/img/auto_run.png", shot_auto_run),
    Shot("teleop_ram", "docs/img/teleop_ram.png", shot_teleop_ram),
    Shot("assembler", "docs/img/assembler.png", shot_assembler),
    Shot("robot-code", "docs/img/robot-code.png", shot_robot_code),
    Shot("scenario-editor", "docs/img/scenario-editor.png", shot_scenario_editor),
    Shot("drive", "docs/img/drive.png", shot_drive),
    Shot("bench-tab", "docs/img/bench-tab.png", shot_bench_tab),
    Shot("part-tab", "docs/img/part-tab.png", shot_part_tab),
    Shot("setup-tab", "docs/img/setup-tab.png", shot_setup_tab),
    Shot("test-tab", "docs/img/test-tab.png", shot_test_tab),
]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--only", nargs="+", metavar="NAME", help="just these pictures (see --list)")
    ap.add_argument("--out", type=Path, default=REPO, help="where the docs folder goes (default: the repo, in place)")
    ap.add_argument("--work", type=Path,
                    help="the scratch folder (default: a new temporary one, removed after unless a picture failed)")
    ap.add_argument("--list", action="store_true", help="list the pictures' names and files")
    args = ap.parse_args()
    if args.list:
        for s in SHOTS:
            print(f"{s.name:16} {s.path}")
        return 0
    names = {s.name for s in SHOTS}
    unknown = sorted(set(args.only or ()) - names)
    if unknown:
        ap.error(f"unknown picture {', '.join(unknown)}; the pictures: {', '.join(s.name for s in SHOTS)}")
    chosen = [s for s in SHOTS if not args.only or s.name in args.only]
    root = (args.work or Path(tempfile.mkdtemp(prefix="scrimmage-shots-"))).resolve()
    work = Work(root)
    failed = []
    try:
        for s in chosen:
            print(f"{s.name}:", flush=True)
            work.last_page = None
            t0 = time.monotonic()
            raw = root / "raw" / Path(s.path).name
            raw.parent.mkdir(parents=True, exist_ok=True)
            try:
                s.make(work, raw)
                save_png(raw, args.out / s.path)
            except Exception as e:   # one picture failing doesn't stop the others; the exit code says
                failed.append(s.name)
                print(f"  FAILED: {e}", flush=True)
                if work.last_page is not None:
                    try:
                        work.last_page.screenshot(path=str(root / f"FAILED-{s.name}.png"))
                        print(f"  the page as it was: {root / f'FAILED-{s.name}.png'}", flush=True)
                    except Exception:
                        pass
            finally:
                work.finish()
            print(f"  {time.monotonic() - t0:.0f} s", flush=True)
    finally:
        work.close()
        if not args.work and not failed:
            shutil.rmtree(root, ignore_errors=True)
    if failed:   # the scratch folder is kept, with the failed pages and the runs' reports, to see why
        print(f"failed: {', '.join(failed)} (the scratch folder, kept: {root})")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
