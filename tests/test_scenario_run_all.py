"""The Scenario tab's "Run all in this folder" (issue 185): POST /api/scenario/run_all runs every scenario file in the
open scenario's folder, several at once as `scrimmage run <folder>/*.toml` does, and GET /api/scenario/runs' `batch`
lists them, one line per file, filling in as each finishes; POST /api/scenario/stop stops them."""
import shutil
import time
from pathlib import Path

import pytest

import scrimmage.session as session_mod
from scrimmage.assembler.server import App
from test_assembler_server import Client

ROOT = Path(__file__).resolve().parent.parent
FAKE_ROBOT = ROOT / "tests" / "fake_robot.toml"


@pytest.fixture(autouse=True)
def quick_nt_give_up(monkeypatch):
    monkeypatch.setattr(session_mod, "NT_CONNECT_TIMEOUT", 0.5)


@pytest.fixture
def served(tmp_path):
    started = []

    def make(path):
        app = App(path, open_browser=False, runs_dir=tmp_path / "runs")
        started.append(app)
        return app, Client(app, app.start())
    yield make
    for a in started:
        a.stop()


def _scenario(folder: Path, source: str, name: str | None = None) -> Path:
    text = (ROOT / "tests" / "scenarios" / source).read_text().replace('"../fake_robot.toml"', f'"{FAKE_ROBOT.as_posix()}"')
    p = folder / (name or source)
    p.write_text(text)
    return p


def _wait_batch(c, timeout=120):
    deadline = time.monotonic() + timeout
    since = None
    while time.monotonic() < deadline:
        r = c.get("/api/scenario/runs" + (f"?since={since}" if since is not None else ""))[1]
        since = r["version"]
        if r["batch"] and not r["batch"]["running"]:
            return r["batch"]
    raise AssertionError("the batch didn't finish")


def test_run_all_runs_every_scenario_in_the_folder_and_lists_each(served, tmp_path):
    folder = tmp_path / "scenarios"
    folder.mkdir()
    opened = _scenario(folder, "fake_pass.toml")
    _scenario(folder, "fake_fail.toml")
    (folder / "broken.toml").write_text('config = "no_such_robot.toml"\n[[step]]\nname = "a"\nmode = "auto"\n'
                                        'duration = 1.0\n')
    shutil.copy(FAKE_ROBOT, folder / "a_robot.toml")      # a robot config: not a scenario, skipped
    (folder / "notes.txt").write_text("not toml")
    (folder / "sub").mkdir()
    _scenario(folder / "sub", "fake_pass.toml", "deeper.toml")   # not in this folder
    app, c = served(opened)
    before = c.get("/api/scenario/state")[1]
    assert c.get("/api/scenario/runs")[1]["batch"] is None

    st, r = c.post("/api/scenario/run_all", {})
    assert st == 200 and r["ok"] is True, r
    batch = c.get("/api/scenario/runs")[1]["batch"]
    assert batch["folder"] == str(folder.resolve())
    assert [i["name"] for i in batch["items"]] == ["broken.toml", "fake_fail.toml", "fake_pass.toml"]
    assert batch["jobs"] >= 1
    # a single Run, or a second Run all, while it goes: refused with a plain sentence
    st, r = c.post("/api/scenario/run", {})
    assert st == 409 and "in progress" in r["error"], r
    st, r = c.post("/api/scenario/run_all", {})
    assert st == 409 and "in progress" in r["error"], r

    batch = _wait_batch(c)
    items = {i["name"]: i for i in batch["items"]}
    assert items["fake_pass.toml"]["state"] == "passed" and items["fake_pass.toml"]["run"]["report"]["passed"]
    assert items["fake_fail.toml"]["state"] == "failed"
    assert items["broken.toml"]["state"] == "error" and "no_such_robot" in items["broken.toml"]["why"]
    assert items["broken.toml"]["run"] is None
    assert batch["passed"] == 1 and not batch["stopped"]
    # each report where the single Run keeps them, served like a single Run's
    for name in ("fake_pass.toml", "fake_fail.toml"):
        run = items[name]["run"]
        assert Path(run["out_dir"]).parent == (tmp_path / "runs").resolve(), run["out_dir"]
        assert run["id"].startswith(Path(name).stem + "-")
        st, md = c.get(f"/api/scenario/run/{run['id']}/report.md")
        assert st == 200 and (b"PASS" in md if name == "fake_pass.toml" else b"FAIL" in md)
        st, snap = c.get(f"/api/scenario/run/{run['id']}/scenario.toml")
        assert st == 200
        assert [s["name"] for s in run["report"]["steps"]] == ["idle", "auto"]
    assert c.get(f"/api/scenario/run/{items['fake_pass.toml']['run']['id']}/../x")[0] == 404
    # the open scenario was left as it was, and a single Run works again
    assert c.get("/api/scenario/state")[1]["version"] == before["version"]
    st, r = c.post("/api/scenario/run", {})
    assert st == 200 and r["ok"], r


def test_a_second_run_all_replaces_the_list(served, tmp_path):
    opened = _scenario(tmp_path, "fake_pass.toml")
    app, c = served(opened)
    assert c.post("/api/scenario/run_all", {})[1]["ok"]
    first = _wait_batch(c)
    assert [i["state"] for i in first["items"]] == ["passed"]
    assert c.post("/api/scenario/run_all", {})[1]["ok"]
    second = _wait_batch(c)
    assert second["id"] != first["id"] and second["items"][0]["run"]["id"] != first["items"][0]["run"]["id"]
    # the first list's reports are still served
    assert c.get(f"/api/scenario/run/{first['items'][0]['run']['id']}/report.md")[0] == 200


def test_run_all_is_refused_while_a_single_run_goes(served, tmp_path):
    from test_scenario_runs import _marked_pids, _wait_started, slow_robot_scenario
    path, _, marker = slow_robot_scenario(tmp_path)
    app, c = served(path)
    assert c.post("/api/scenario/run", {})[1]["ok"]
    st, r = c.post("/api/scenario/run_all", {})
    assert st == 409 and "in progress" in r["error"], r
    assert c.get("/api/scenario/runs")[1]["batch"] is None
    _wait_started(marker)
    assert c.post("/api/scenario/stop")[1] == {"ok": True}
    assert app.runs.join(10)
    assert _marked_pids(marker) == []


def test_stop_ends_every_run_and_leaves_no_robot(served, tmp_path):
    from test_scenario_runs import _marked_pids, _wait_started, slow_robot_scenario
    path, text, marker = slow_robot_scenario(tmp_path)    # tmp_path/slow.toml, tmp_path/slow_robot.toml
    (tmp_path / "slow2.toml").write_text(text)
    app, c = served(path)
    assert c.post("/api/scenario/run_all", {})[1]["ok"]
    _wait_started(marker)
    t0 = time.monotonic()
    assert c.post("/api/scenario/stop")[1] == {"ok": True}
    batch = _wait_batch(c, 60)
    assert time.monotonic() - t0 < 30
    assert batch["stopped"] and [i["state"] for i in batch["items"]] == ["stopped", "stopped"], batch
    assert _marked_pids(marker) == []


def test_closing_the_editor_stops_the_batch(tmp_path):
    from test_scenario_runs import _marked_pids, _wait_started, slow_robot_scenario
    path, _, marker = slow_robot_scenario(tmp_path)
    app = App(path, open_browser=False, runs_dir=tmp_path / "runs")
    c = Client(app, app.start())
    try:
        assert c.post("/api/scenario/run_all", {})[1]["ok"]
        _wait_started(marker)
    finally:
        t0 = time.monotonic()
        app.stop()
    assert time.monotonic() - t0 < 40
    assert _marked_pids(marker) == []
