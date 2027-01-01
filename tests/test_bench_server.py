"""The Bench tab's server side: an idea session (a folder of bench files) behind /api/bench/*."""

import json
import shutil
import threading
import time
from pathlib import Path
from urllib.parse import quote

import pytest
from PIL import Image

from scrimmage.assembler.server import App
from scrimmage.bench import session
from scrimmage.bench.gallery import COMPARE_SIZE, GUTTER
from scrimmage.bench.spec import load_bench
from test_assembler_server import Client
from fs_helpers import try_symlink
from test_shooter_launcher_edits import _fixed_fit


def _summary_data(out, heads, energy_failed=False):
    """summary.json as bench/report.py's write_results writes it beside summary.txt (no words: how many headline
    lines summary.txt has, and the flags), for the Bench tab."""
    (out / "summary.json").write_text(json.dumps({"headlines": len(heads), "uncalibrated": True,
                                                  "energy_failed": energy_failed}))

ROOT = Path(__file__).resolve().parent.parent
BENCH = ROOT / "examples" / "bench"


@pytest.fixture(autouse=True)
def _cache(tmp_path, monkeypatch):
    monkeypatch.delenv("SCRIMMAGE_RECENT", raising=False)
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path / "cache"))


@pytest.fixture
def bench(tmp_path, monkeypatch):
    """A served session folder holding copies of bounce_bar.toml and pinch_car.toml."""
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "kickoff"
    folder.mkdir()
    for n in ("bounce_bar.toml", "pinch_car.toml"):
        shutil.copy(BENCH / n, folder / n)
    started = []

    def make(path=folder):
        app = App(path, open_browser=False)
        started.append(app)
        return Client(app, app.start()), folder
    yield make
    for a in started:
        a.stop()
    assert not [t for t in threading.enumerate() if t.name.startswith("bench-")], "a bench thread outlived stop()"


def _state(c, since=None):
    s, b = c.get("/api/bench/state" + (f"?since={since}" if since is not None else ""))
    assert s == 200, b
    return b


def _idea(st, file):
    return next(i for i in st["ideas"] if i["file"] == file)


def _edit(c, body):
    st = _state(c)
    return c.call("POST", "/api/bench/edit", {"version": st["version"], **body})


def _wait_for(c, pred, timeout=3.0):
    end = time.monotonic() + timeout
    st = _state(c)
    while not pred(st):
        assert time.monotonic() < end, st
        st = _state(c, st["version"])
    return st


def test_state_lists_ideas_with_problems_and_focus(bench):
    c, folder = bench()
    st = _state(c)
    assert st["folder"] == str(folder) and st["display_folder"] == "kickoff" and st["lock"] is None
    i = _idea(st, "bounce_bar.toml")
    assert i["name"] == "bounce bar" and i["author"] == "Priya" and i["read_only_reason"] is None
    assert i["focus"] == [] and i["latest"] is None and not i["can_undo"]
    assert all(p["level"] == "warning" for p in i["problems"])
    s, f = c.get("/api/bench/fields")
    assert s == 200 and "wheel.diameter" in f["fields"]
    s, v = c.get("/api/bench/view?file=bounce_bar.toml")
    assert s == 200 and v["geoms"] and v["boxes"]
    s, d = c.get("/api/bench/idea?file=bounce_bar.toml")
    assert s == 200 and d["own"]["bar"][0]["spring"] == 3000.0 and d["included"] == {}
    assert d["merged"]["bench"]["name"] == "bounce bar"
    assert d["version"] == c.get("/api/bench/state")[1]["version"] and d["changed_at"] <= d["version"]   # the read's own
    assert c.get("/api/bench/idea?file=nope.toml")[0] == 404


def test_new_session_and_new_idea(bench, tmp_path):
    c, _ = bench()
    s, body = c.call("POST", "/api/app/new", {"kind": "session", "path": "fresh"})
    assert s == 200 and body["ok"]
    st = _state(c)
    assert st["ideas"] == [] and st["stage"] is None
    s, body = c.call("POST", "/api/bench/new_idea", {"name": "Ava's flip", "author": "Ava",
                                                       "idea": "flip it over the bar"})
    assert s == 200 and body["ok"], body
    f = body["file"]
    assert (tmp_path / "fresh" / f).is_file() and f.endswith(".toml")
    st = _state(c)
    assert st["stage"] == f and _idea(st, f)["author"] == "Ava" and _idea(st, f)["idea"] == "flip it over the bar"
    # Blank is blank: shown as empty, not as broken (no problem listed)
    assert _idea(st, f)["empty"] is True and _idea(st, f)["problems"] == []
    s, body2 = c.call("POST", "/api/bench/new_idea", {"name": "Ava's flip", "author": "Ava", "idea": "again",
                                                        "example": "bounce_bar"})
    assert s == 200 and body2["file"] != f
    st = _state(c)
    assert st["stage"] == body2["file"] and _idea(st, body2["file"])["idea"] == "again"
    assert "kicker" in (tmp_path / "fresh" / body2["file"]).read_text()
    s, body3 = c.call("POST", "/api/bench/new_idea", {"name": "x", "author": "", "idea": "", "example": "nope"})
    assert s == 200 and not body3["ok"]


def test_a_blank_idea_goes_everywhere_without_crashing(bench):
    """A Blank new idea (a piece, nothing else) opens, edits and lists; what can't run says what to add."""
    c, folder = bench()
    s, made = c.call("POST", "/api/bench/new_idea", {"name": "Empty one"})
    assert s == 200 and made["ok"], made
    f = made["file"]
    st = _state(c)
    i = _idea(st, f)
    assert i["empty"] is True and i["problems"] == []          # a neutral empty state: no error listed
    assert _idea(st, "pinch_car.toml")["empty"] is False
    assert i["fit"]["ok"] is False and "nothing in it yet" in i["fit"]["why"]
    assert i["robot"]["ok"] is False and "nothing in it yet" in i["robot"]["why"]
    assert c.get(f"/api/bench/view?file={f}") == (200, {})
    s, idea = c.get(f"/api/bench/idea?file={f}")
    assert s == 200 and set(idea["own"]) == {"bench", "piece"}
    assert c.get(f"/api/bench/robots?file={f}")[0] == 200
    for kind, body in (("run", {"file": f}), ("sweep", {"file": f, "key": "run.duration", "values": [1.0]}),
                       ("compare", {"files": [f, "pinch_car.toml"]}), ("fit", {"file": f})):
        s, got = c.call("POST", f"/api/bench/{kind}", body)
        assert s == 200 and got["ok"] is False, (kind, got)
        assert any("nothing in it yet" in e["message"] for e in got["errors"]), (kind, got)
    # the first shape (the shape editor's Add) makes it an idea with no errors
    s, body = _edit(c, {"file": f, "op": "add", "section": "wheel"})
    assert s == 200 and body["ok"], body
    st = _wait_for(c, lambda st: not _idea(st, f)["empty"])
    assert not [p for p in _idea(st, f)["problems"] if p["level"] == "error"]
    assert c.get(f"/api/bench/view?file={f}")[1]["geoms"]
    # the guidance goes on: no inlet and no outlet are warnings (by code); Run refuses until something comes in
    probs = _idea(st, f)["problems"]
    assert {(p["level"], p["code"]) for p in probs} >= {("warning", "no_inlet"), ("warning", "no_outlet")}
    for kind, body in (("run", {"file": f}), ("sweep", {"file": f, "key": "run.duration", "values": [1.0]})):
        s, got = c.call("POST", f"/api/bench/{kind}", body)
        assert got["ok"] is False and any("add an inlet" in e["message"] for e in got["errors"]), (kind, got)
    _edit(c, {"file": f, "op": "add", "section": "inlet"})
    st = _wait_for(c, lambda st: not [p for p in _idea(st, f)["problems"] if p["code"] == "no_inlet"])
    assert [p["code"] for p in _idea(st, f)["problems"]] == ["no_outlet"]


def test_a_new_idea_can_start_as_a_copy_of_one_in_the_session(bench):
    """A variant of an idea, its tweaks and comments kept: the student's own idea is the usual place to start. The
    tweak saved just before is picked up before the new idea goes on stage: the poll's next look doesn't put the
    original back on stage (a Windows flake, when that look came between New idea and the state)."""
    c, folder = bench()
    sess = c.app.bench
    sess._stop.set()               # no poll: the test looks at the folder where the poll would, after New idea
    sess._thread.join(10)
    src = folder / "bounce_bar.toml"
    src.write_text(src.read_text().replace("spring = 3000.0", "spring = 4500.0"))
    status, body = c.call("POST", "/api/bench/new_idea", {"name": "Bounce bar, stiffer", "author": "Sam",
                                                            "idea": "the same with a wider nip",
                                                            "copy_of": "bounce_bar.toml"})
    assert status == 200 and body["ok"], body
    sess.sync()                    # the poll's next look
    text = (folder / body["file"]).read_text()
    assert "spring = 4500.0" in text and "# N/m, up and down" in text           # the tweak and the comments kept
    assert 'name = "Bounce bar, stiffer"' in text and 'author = "Sam"' in text and "wider nip" in text
    st = _state(c)
    assert st["stage"] == body["file"] and _idea(st, body["file"])["author"] == "Sam"
    assert "spring = 4500.0" in src.read_text() and 'author = "Priya"' in src.read_text()   # the original untouched
    s, bad = c.call("POST", "/api/bench/new_idea", {"name": "x", "copy_of": "nope.toml"})
    assert s == 200 and not bad["ok"] and bad["errors"][0]["field"] == "copy_of"
    s, both = c.call("POST", "/api/bench/new_idea", {"name": "x", "copy_of": "bounce_bar.toml", "example": "pinch_car"})
    assert s == 200 and not both["ok"]


def test_a_new_idea_can_start_from_an_idea_in_another_recent_session(bench, tmp_path, monkeypatch):
    """A new class of component starts in a new session, often from an idea in an earlier one: other_ideas lists the
    ideas of the recent idea sessions (not this one), and copy_of takes one's path. Any other path is refused."""
    from scrimmage.assembler import recent
    monkeypatch.setenv("SCRIMMAGE_RECENT", str(tmp_path / "recent.json"))
    shooters = tmp_path / "shooters"
    shooters.mkdir()
    shutil.copy(BENCH / "hooded.toml", shooters / "hooded.toml")
    (shooters / "notes.toml").write_text("[robot]\nname = 'not an idea'\n")
    recent.remember(shooters, "session")
    c, folder = bench()
    recent.remember(folder, "session")                       # this session is recent too: it isn't listed
    s, body = c.get("/api/bench/other_ideas")
    assert s == 200, body
    hooded = str((shooters / "hooded.toml").resolve())
    assert [(i["path"], i["session"]) for i in body["ideas"]] == [(hooded, "shooters")]
    assert body["ideas"][0]["name"] == "hooded"
    s, made = c.call("POST", "/api/bench/new_idea", {"name": "Intake from the hood", "copy_of": hooded})
    assert s == 200 and made["ok"], made
    assert (folder / made["file"]).is_file() and "[[curve]]" in (folder / made["file"]).read_text()
    for bad in (str(shooters / "notes.toml"), str(tmp_path / "elsewhere.toml"), "../shooters/hooded.toml"):
        s, no = c.call("POST", "/api/bench/new_idea", {"name": "x", "copy_of": bad})
        assert s == 200 and not no["ok"] and no["errors"][0]["field"] == "copy_of", (bad, no)


def test_edit_set_writes_file_and_bumps_focus(bench):
    c, folder = bench()
    v0 = _state(c)["version"]
    s, body = _edit(c, {"file": "bounce_bar.toml", "op": "set", "key": "bar.kicker.spring", "value": 4000})
    assert s == 200 and body["ok"], body
    text = (folder / "bounce_bar.toml").read_text()
    assert "spring = 4000" in text and "# N/m, up and down" in text
    st = _state(c)
    i = _idea(st, "bounce_bar.toml")
    assert i["focus"][0] == "bar.kicker.spring" and st["version"] == body["version"] > v0
    assert st["stage"] == "bounce_bar.toml" and i["can_undo"]
    s, body = c.call("POST", "/api/bench/undo", {"file": "bounce_bar.toml", "version": st["version"]})
    assert s == 200 and body["ok"]
    assert "spring = 3000.0" in (folder / "bounce_bar.toml").read_text()
    s, body = c.call("POST", "/api/bench/redo", {"file": "bounce_bar.toml", "version": body["version"]})
    assert s == 200 and body["ok"] and "spring = 4000" in (folder / "bounce_bar.toml").read_text()


def test_edit_ops_and_refusals(bench):
    c, folder = bench()
    s, body = _edit(c, {"file": "bounce_bar.toml", "op": "set", "key": "bar.kicker.name", "value": "k2"})
    assert s == 200 and not body["ok"] and "rename" in body["errors"][0]["message"]
    s, body = _edit(c, {"file": "bounce_bar.toml", "op": "set", "key": "wheel.top.diameter", "value": -1})
    assert s == 200 and not body["ok"] and body["errors"][0]["field"].startswith("wheel.top")
    assert "diameter = 0.1016" in (folder / "bounce_bar.toml").read_text()
    s, body = _edit(c, {"file": "bounce_bar.toml", "op": "rename", "section": "bar", "name": "kicker",
                        "new_name": "flipper"})
    assert s == 200 and body["ok"], body
    s, body = _edit(c, {"file": "bounce_bar.toml", "op": "add", "section": "plate", "name": "shelf",
                        "fields": {"center": [0.5, 0.0, -0.3]}})
    assert s == 200 and body["ok"], body
    s, body = _edit(c, {"file": "bounce_bar.toml", "op": "remove", "section": "plate", "name": "shelf"})
    assert s == 200 and body["ok"], body
    text = (folder / "bounce_bar.toml").read_text()
    assert 'name = "flipper"' in text and "shelf" not in text
    s, body = _edit(c, {"file": "bounce_bar.toml", "op": "explode"})
    assert s == 400
    s, body = c.call("POST", "/api/bench/edit", {"file": "bounce_bar.toml", "op": "set", "key": "run.duration",
                                                 "value": 2})
    assert s == 400   # no version


def test_include_shows_sources_and_override(bench, tmp_path):
    c, folder = bench()
    text = (folder / "bounce_bar.toml").read_text()
    head, tail = text.split("# 4 in.")
    (folder / "shafts.toml").write_text("[piece]" + head.split("[piece]")[1])   # the piece and the shafts
    own = 'include = ["shafts.toml"]\n\n[bench]\nname = "split"\nauthor = "Kai"\nidea = "shared shafts"\n\n# 4 in.'
    (folder / "split.toml").write_text(own + tail)
    st = _wait_for(c, lambda st: any(i["file"] == "split.toml" for i in st["ideas"]))
    assert "shafts.toml" not in [i["file"] for i in st["ideas"]]
    s, d = c.get("/api/bench/idea?file=split.toml")
    assert d["included"]["shaft.top"] == "shafts.toml" and d["included"]["piece"] == "shafts.toml"
    assert "shaft" not in d["own"] and d["merged"]["shaft"]["top"]["target_rps"] == 30
    s, body = _edit(c, {"file": "split.toml", "op": "set", "key": "shaft.top.target_rps", "value": 50})
    assert s == 200 and not body["ok"] and "override" in body["errors"][0]["message"]
    s, body = _edit(c, {"file": "split.toml", "op": "override", "section": "shaft", "name": "top"})
    assert s == 200 and body["ok"], body
    s, body = _edit(c, {"file": "split.toml", "op": "set", "key": "shaft.top.target_rps", "value": 50})
    assert s == 200 and body["ok"], body
    assert "target_rps = 30" in (folder / "shafts.toml").read_text()


def test_outside_edit_bumps_focus_and_stage(bench):
    c, folder = bench(None)   # start mode, then open a file of the folder
    assert c.call("POST", "/api/app/open", {"path": str(folder / "pinch_car.toml")})[0] == 200
    st = _state(c)
    assert st["stage"] == "pinch_car.toml"
    p = folder / "bounce_bar.toml"
    t0 = time.monotonic()
    p.write_text(p.read_text().replace("target_rps = 30", "target_rps = 35", 1))
    st = _state(c, st["version"])
    assert time.monotonic() - t0 < 1.0
    st = _wait_for(c, lambda st: _idea(st, "bounce_bar.toml")["focus"])
    assert _idea(st, "bounce_bar.toml")["focus"][0] == "shaft.bottom.target_rps"
    assert st["stage"] == "bounce_bar.toml" and st["ideas"][0]["file"] == "bounce_bar.toml"
    assert session.focus(folder, p)[0] == "shaft.bottom.target_rps"   # shared with the agent and the CLI


def test_outside_edit_during_page_edit_is_refused_and_reported(bench):
    c, folder = bench()
    st = _state(c)
    p = folder / "bounce_bar.toml"
    outside = p.read_text().replace("travel = 0.02", "travel = 0.03")
    p.write_text(outside)   # the agent writes while the page still shows the old version
    s, body = c.call("POST", "/api/bench/edit", {"file": "bounce_bar.toml", "version": st["version"], "op": "set",
                                                 "key": "bar.kicker.spring", "value": 4000})
    assert s == 200 and body["ok"] is False
    assert body["errors"][0]["field"] == "status"
    assert "the agent changed this idea" in body["errors"][0]["message"]
    assert "bar.kicker.spring" in body["errors"][0]["message"]
    assert p.read_text() == outside
    st2 = _state(c)
    assert st2["version"] > st["version"] and _idea(st2, "bounce_bar.toml")["focus"][0] == "bar.kicker.travel"
    # an edit to another idea with the old version is fine: only this idea changed
    s, body = c.call("POST", "/api/bench/edit", {"file": "pinch_car.toml", "version": st["version"], "op": "set",
                                                 "key": "run.duration", "value": 2.0})
    assert s == 200 and body["ok"], body


def test_broken_toml_idea_is_read_only_and_recovers(bench):
    c, folder = bench()
    p = folder / "bounce_bar.toml"
    good = p.read_text()
    p.write_text(good[: len(good) // 2] + '\nname = "half')   # half-written by the agent
    st = _wait_for(c, lambda st: _idea(st, "bounce_bar.toml")["read_only_reason"])
    i = _idea(st, "bounce_bar.toml")
    assert "not valid TOML" in i["read_only_reason"] and i["problems"][0]["level"] == "error"
    assert i["focus"] == []   # a half-written file doesn't flood the talked-about list
    assert _idea(st, "pinch_car.toml")["read_only_reason"] is None
    assert c.get("/api/bench/view?file=bounce_bar.toml") == (200, {})
    s, body = _edit(c, {"file": "bounce_bar.toml", "op": "set", "key": "run.duration", "value": 2})
    assert s == 409
    s, body = _edit(c, {"file": "pinch_car.toml", "op": "set", "key": "run.duration", "value": 2.0})
    assert s == 200 and body["ok"]
    p.write_text(good.replace("travel = 0.02", "travel = 0.025"))
    st = _wait_for(c, lambda st: _idea(st, "bounce_bar.toml")["read_only_reason"] is None)
    assert _idea(st, "bounce_bar.toml")["focus"] == ["bar.kicker.travel"]
    assert c.get("/api/bench/view?file=bounce_bar.toml")[1]["geoms"]


def test_idea_deleted_outside_leaves_stage(bench):
    c, folder = bench()
    _edit(c, {"file": "pinch_car.toml", "op": "set", "key": "run.duration", "value": 2.0})
    _edit(c, {"file": "bounce_bar.toml", "op": "set", "key": "run.duration", "value": 2.0})
    assert _state(c)["stage"] == "bounce_bar.toml"
    (folder / "bounce_bar.toml").unlink()
    st = _wait_for(c, lambda st: all(i["file"] != "bounce_bar.toml" for i in st["ideas"]))
    assert st["stage"] == "pinch_car.toml"
    (folder / "pinch_car.toml").rename(folder / "pinch_car2.toml")   # renamed outside
    st = _wait_for(c, lambda st: [i["file"] for i in st["ideas"]] == ["pinch_car2.toml"])
    assert st["stage"] == "pinch_car2.toml"
    (folder / "pinch_car2.toml").unlink()
    st = _wait_for(c, lambda st: st["ideas"] == [])
    assert st["stage"] is None
    assert c.call("POST", "/api/bench/edit", {"file": "pinch_car2.toml", "version": st["version"], "op": "set",
                                              "key": "run.duration", "value": 1})[0] == 404


def test_latest_from_log_and_file_route(bench, tmp_path):
    c, folder = bench()
    out = tmp_path / "elsewhere" / "pinch_car-results"
    out.mkdir(parents=True)
    (out / "summary.txt").write_text('pinch car (Sam)\nidea: "x"\n\n3 of 3 got out through `goal`\n'
                                     "UNCALIBRATED: estimates from preset numbers, not measurements; measure.\n"
                                     "warning: w\n\nPieces\n")
    _summary_data(out, ["3 of 3 got out through `goal`",
                        "UNCALIBRATED: estimates from preset numbers, not measurements; measure."])
    (out / "path_side.png").write_bytes(b"\x89PNG fake")
    session.log_event(folder, "run", [folder / "pinch_car.toml"], out, "agent", True)
    st = _wait_for(c, lambda st: _idea(st, "pinch_car.toml")["latest"])
    lt = _idea(st, "pinch_car.toml")["latest"]
    assert st["stage"] == "pinch_car.toml"
    assert lt["ok"] and lt["source"] == "agent" and lt["kind"] == "run" and lt["out"] == str(out)
    assert lt["headlines"][0] == "3 of 3 got out through `goal`"
    assert lt["uncalibrated"].startswith("UNCALIBRATED")
    assert lt["pictures"] == {"path_side": str(out / "path_side.png"), "pass_gif": None}
    s, raw = c.get(f"/api/bench/file?path={out / 'path_side.png'}")
    assert s == 200 and raw == b"\x89PNG fake"
    session.log_event(folder, "run", [folder / "bounce_bar.toml"], tmp_path / "gone", "cli", False, "boom")
    st = _wait_for(c, lambda st: _idea(st, "bounce_bar.toml")["latest"])
    lt = _idea(st, "bounce_bar.toml")["latest"]
    assert not lt["ok"] and lt["error"] == "boom" and lt["uncalibrated"].startswith("UNCALIBRATED")
    assert lt["headlines"] == []


def test_file_route_refuses_outside_paths(bench, tmp_path):
    c, folder = bench()
    (tmp_path / "secret.txt").write_text("no")
    s, raw = c.get("/api/bench/file?path=bounce_bar.toml")
    assert s == 200 and b"bounce bar" in raw
    for bad in (str(tmp_path / "secret.txt"), "../secret.txt", str(folder / "missing.png"), "/etc/passwd"):
        s, body = c.get(f"/api/bench/file?path={bad}")
        assert s == 404, bad


def test_lock_holder_shows_in_state(bench):
    c, folder = bench()
    st = _state(c)
    with session.run_lock(folder, {"source": "agent", "file": "pinch_car.toml"}):
        st = _wait_for(c, lambda st: st["lock"])
        assert st["lock"]["source"] == "agent" and st["lock"]["file"] == "pinch_car.toml"
    st = _wait_for(c, lambda st: st["lock"] is None)


# ----------------------------------------------------------------------------------------------------- jobs (Task 7)

def _wait_job(c, job_id, timeout=60.0, states=("done", "failed")):
    end = time.monotonic() + timeout
    since = None
    while True:
        s, body = c.get("/api/bench/jobs" + (f"?since={since}" if since is not None else ""))
        assert s == 200, body
        job = next((j for j in body["jobs"] if j["id"] == job_id), None)
        if job is not None and job["state"] in states:
            return job
        assert time.monotonic() < end, body
        since = body["version"]


def test_run_from_page_updates_latest(bench):
    c, folder = bench()
    s, body = c.call("POST", "/api/bench/run", {"file": "pinch_car.toml"})
    assert s == 200 and body["ok"], body
    job = _wait_job(c, body["id"])
    assert job["state"] == "done" and job["error"] is None, job
    assert job["kind"] == "run" and job["files"] == ["pinch_car.toml"]
    assert job["out"] == str(folder / "pinch_car-results")
    st = _state(c)
    lt = _idea(st, "pinch_car.toml")["latest"]
    assert lt["ok"] and lt["source"] == "page" and lt["kind"] == "run" and lt["headlines"]
    assert lt["uncalibrated"].startswith("UNCALIBRATED")
    assert lt["pictures"]["path_side"] and Path(lt["pictures"]["path_side"]).is_file()
    assert st["stage"] == "pinch_car.toml"
    s, raw = c.get(f"/api/bench/file?path={lt['pictures']['path_side']}")
    assert s == 200 and raw[:4] == b"\x89PNG"
    events = session.read_events(folder)
    assert events[-1]["source"] == "page" and events[-1]["ok"]


def test_failed_run_shows_on_stage(bench, monkeypatch):
    from scrimmage.bench import run as bench_run

    def boom(*a, **k):
        raise bench_run.BenchRunError("the run blew up at t = 0.1000 s: test")
    monkeypatch.setattr(bench_run, "run_bench", boom)
    c, folder = bench()
    s, body = c.call("POST", "/api/bench/run", {"file": "pinch_car.toml"})
    assert s == 200 and body["ok"], body
    job = _wait_job(c, body["id"])
    assert job["state"] == "failed" and "blew up" in job["error"]
    lt = _idea(_state(c), "pinch_car.toml")["latest"]
    assert lt["ok"] is False and "blew up" in lt["error"]
    # the worker carries on with the next job
    monkeypatch.setattr(bench_run, "run_bench", lambda *a, **k: (_ for _ in ()).throw(ValueError("odd")))
    s, body = c.call("POST", "/api/bench/run", {"file": "bounce_bar.toml"})
    job = _wait_job(c, body["id"])
    assert job["state"] == "failed" and "odd" in job["error"]


def test_run_refused_for_bad_requests(bench):
    c, folder = bench()
    p = folder / "pinch_car.toml"
    p.write_text(p.read_text().replace("diameter = 0.06", "diameter = -1", 1))
    _wait_for(c, lambda st: any(q["level"] == "error" for q in _idea(st, "pinch_car.toml")["problems"]))
    s, body = c.call("POST", "/api/bench/run", {"file": "pinch_car.toml"})
    assert s == 200 and body["ok"] is False and body["errors"][0]["field"].startswith("wheel.")
    assert c.call("POST", "/api/bench/run", {"file": "nope.toml"})[0] == 404
    s, body = c.call("POST", "/api/bench/sweep", {"file": "bounce_bar.toml", "key": "run.duration", "values": []})
    assert s == 200 and body["ok"] is False and body["errors"][0]["field"] == "values"
    s, body = c.call("POST", "/api/bench/sweep", {"file": "bounce_bar.toml", "key": "wheel.nope.diameter",
                                                  "values": [0.1]})
    assert s == 200 and body["ok"] is False and body["errors"][0]["field"] == "key"
    s, body = c.call("POST", "/api/bench/compare", {"files": ["bounce_bar.toml"]})
    assert s == 200 and body["ok"] is False
    assert c.get("/api/bench/jobs")[1]["jobs"] == []


def test_page_run_waits_for_agent_lock(bench, tmp_path):
    import subprocess
    import sys
    c, folder = bench()
    code = ("import sys; from pathlib import Path; from scrimmage.bench import session\n"
            "with session.run_lock(Path(sys.argv[1]), {'source': 'agent', 'file': 'bounce_bar.toml'}):\n"
            "    print('held', flush=True); sys.stdin.read()\n")
    p = subprocess.Popen([sys.executable, "-c", code, str(folder)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         text=True, cwd=ROOT)
    try:
        assert p.stdout.readline().strip() == "held"
        st = _wait_for(c, lambda st: st["lock"])
        assert st["lock"]["source"] == "agent"
        s, body = c.call("POST", "/api/bench/run", {"file": "pinch_car.toml"})
        assert s == 200 and body["ok"]
        time.sleep(0.8)
        jobs = c.get("/api/bench/jobs")[1]["jobs"]
        assert jobs[0]["id"] == body["id"] and jobs[0]["state"] == "queued"
        assert c.call("POST", "/api/app/open", {"path": str(folder)})[0] == 409   # this App's own job is queued
    finally:
        p.stdin.close()
        p.wait(10)
    job = _wait_job(c, body["id"])
    assert job["state"] == "done", job


def test_open_refused_while_bench_run(bench, monkeypatch, tmp_path):
    from scrimmage.bench import run as bench_run
    real, go = bench_run.run_bench, threading.Event()

    def slow(*a, **k):
        assert go.wait(30)
        return real(*a, **k)
    monkeypatch.setattr(bench_run, "run_bench", slow)
    c, folder = bench()
    s, body = c.call("POST", "/api/bench/run", {"file": "pinch_car.toml"})
    _wait_job(c, body["id"], states=("running",))
    s, err = c.call("POST", "/api/app/open", {"path": str(folder)})
    assert s == 409 and "bench run" in err["error"]
    s, err = c.call("POST", "/api/app/new", {"kind": "session", "path": "other"})
    assert s == 409
    go.set()
    assert _wait_job(c, body["id"])["state"] == "done"
    # the agent (another holder of the session lock) never blocks opening
    with session.run_lock(folder, {"source": "agent", "file": "x.toml"}):
        assert c.call("POST", "/api/app/open", {"path": str(folder)})[0] == 200
    assert not [t for t in threading.enumerate() if t.name == "bench-jobs" and t.is_alive()]


def test_sweep_and_compare_and_gallery(bench):
    c, folder = bench()
    two = folder / "pinch_car2.toml"
    two.write_text((folder / "pinch_car.toml").read_text().replace('name = "pinch car"', 'name = "pinch two"')
                   .replace("target_rps = 40", "target_rps = 30"))
    _wait_for(c, lambda st: any(i["file"] == "pinch_car2.toml" for i in st["ideas"]))
    s, sw = c.call("POST", "/api/bench/sweep", {"file": "pinch_car.toml", "key": "shaft.top.target_rps",
                                                "values": [30, 40]})
    assert s == 200 and sw["ok"], sw
    s, cm = c.call("POST", "/api/bench/compare", {"files": ["pinch_car.toml", "pinch_car2.toml"]})
    assert s == 200 and cm["ok"], cm
    s, ga = c.call("POST", "/api/bench/gallery", {})
    assert s == 200 and ga["ok"], ga
    job = _wait_job(c, sw["id"])
    assert job["state"] == "done", job
    out = Path(job["out"])   # its own dated folder in <idea>-sweep/
    assert out.parent == folder / "pinch_car-sweep" and (out / "results.csv").is_file()
    assert len((out / "results.csv").read_text().splitlines()) == 3
    job = _wait_job(c, cm["id"])
    assert job["state"] == "done" and job["files"] == ["pinch_car.toml", "pinch_car2.toml"], job
    cmp = Path(job["out"])
    assert cmp.parent == folder / "compare-results"
    assert (cmp / "compare.csv").is_file() and (cmp / "compare.png").is_file()
    job = _wait_job(c, ga["id"])
    assert job["state"] == "done" and job["out"] == str(folder / "gallery.html"), job
    assert (folder / "gallery.html").is_file()
    s, raw = c.get(f"/api/bench/file?path={cmp / 'compare.png'}")
    assert s == 200
    jobs = c.get("/api/bench/jobs")[1]["jobs"]
    assert [j["kind"] for j in jobs] == ["gallery", "compare", "sweep"]   # newest first
    st = _state(c)
    assert _idea(st, "pinch_car2.toml")["latest"] is None   # a compare is the session's result, not an idea's run
    r = st["result"]
    assert r["kind"] == "compare" and r["files"] == ["pinch_car.toml", "pinch_car2.toml"] and r["on_stage"]
    assert r["pictures"] == [str(cmp / "compare.png")]
    assert [row[0] for row in r["table"]["rows"]] == ["pinch car", "pinch two"]
    assert [x["kind"] for x in st["results"]] == ["compare", "sweep"]   # both kept for the strip
    kinds = [e["kind"] for e in session.read_events(folder)]
    assert kinds == ["sweep", "compare", "gallery"]
    assert (folder / "pinch_car.toml").read_text().count("[sweep]") == 0   # the file is never touched


# ----------------------------------------------------------------------------------------------------- hardening

def test_file_route_serves_only_bench_outputs(bench, tmp_path):
    c, folder = bench()
    (tmp_path / "secret.txt").write_text("no")
    out = tmp_path / "res"
    (out / "deep").mkdir(parents=True)
    (out / "summary.txt").write_text("ok")
    (out / "notes.toml").write_text("x = 1")
    (out / "deep" / "pieces.csv").write_text("a")
    session.log_event(folder, "run", [folder / "pinch_car.toml"], out, "agent", True)
    for broad in (tmp_path, Path.home(), Path("/")):   # a broad out never opens a tree
        session.log_event(folder, "run", [folder / "pinch_car.toml"], broad, "agent", True)
    _wait_for(c, lambda st: _idea(st, "pinch_car.toml")["latest"])
    time.sleep(0.4)
    assert c.get(f"/api/bench/file?path={out / 'summary.txt'}")[0] == 200
    for bad in (out / "notes.toml", out / "deep" / "pieces.csv", tmp_path / "secret.txt"):
        assert c.get(f"/api/bench/file?path={bad}")[0] == 404, bad
    if try_symlink(folder / "link.txt", tmp_path / "secret.txt"):
        assert c.get("/api/bench/file?path=link.txt")[0] == 404
    # a new log (deleted, started over) forgets the old results folders
    (folder / session.STATE_DIR / "log.jsonl").unlink()
    time.sleep(0.6)
    session.log_event(folder, "run", [folder / "bounce_bar.toml"], tmp_path / "other", "agent", True)
    _wait_for(c, lambda st: _idea(st, "bounce_bar.toml")["latest"])
    assert c.get(f"/api/bench/file?path={out / 'summary.txt'}")[0] == 404


def test_request_after_close_is_refused(bench, tmp_path):
    from scrimmage.assembler.bench_session import SessionError
    c, folder = bench()
    old = c.app.bench
    other = tmp_path / "other"
    other.mkdir()
    assert c.call("POST", "/api/app/open", {"path": str(other)})[0] == 200
    text = (folder / "bounce_bar.toml").read_text()
    for call in (lambda: old.edit({"file": "bounce_bar.toml", "version": old.version, "op": "set",
                                   "key": "run.duration", "value": 2.0}),
                 lambda: old.history("undo", {"file": "bounce_bar.toml", "version": old.version}),
                 lambda: old.new_idea({"name": "late"}),
                 lambda: old.view("bounce_bar.toml"),
                 lambda: old.file("bounce_bar.toml")):
        with pytest.raises(SessionError) as e:
            call()
        assert e.value.status == 409 and e.value.message == "the idea session was closed"
    assert (folder / "bounce_bar.toml").read_text() == text and not (folder / "late.toml").exists()


def test_meters_strips_only_length_fields():
    from scrimmage.assembler.bench_session import _meters
    assert _meters("wheel.top.diameter_in") == "wheel.top.diameter"
    assert _meters("inlet.feed_in") == "inlet.feed_in"
    assert _meters("inlet.feed_in.center_in") == "inlet.feed_in.center"
    assert _meters("shaft.spin_in") == "shaft.spin_in"
    assert _meters("run.jam_distance_in") == "run.jam_distance"
    assert _meters("run.duration_in") == "run.duration_in"
    assert _meters("sweep.wheel.top.diameter_in") == "sweep.wheel.top.diameter"
    assert _meters(None) is None


def test_set_bench_name_is_allowed(bench):
    c, folder = bench()
    s, body = _edit(c, {"file": "bounce_bar.toml", "op": "set", "key": "bench.name", "value": "bouncy"})
    assert s == 200 and body["ok"], body
    assert _idea(_state(c), "bounce_bar.toml")["name"] == "bouncy"


def test_unreadable_idea_is_read_only(bench, caplog):
    import logging
    import os
    c, folder = bench()
    p = folder / "bounce_bar.toml"
    p.write_text(p.read_text().replace("travel = 0.02", "travel = 0.021"))
    os.chmod(p, 0)
    try:
        if os.access(p, os.R_OK):
            pytest.skip("running as a user that reads anything")
        with caplog.at_level(logging.ERROR, logger="scrimmage.assembler"):
            st = _wait_for(c, lambda st: _idea(st, "bounce_bar.toml")["read_only_reason"])
            assert "can't read" in _idea(st, "bounce_bar.toml")["read_only_reason"]
            s, body = _edit(c, {"file": "bounce_bar.toml", "op": "set", "key": "run.duration", "value": 2.0})
            assert s == 409
            time.sleep(0.6)
        assert not [r for r in caplog.records if "bench session poll" in r.getMessage()]
    finally:
        os.chmod(p, 0o644)
    st = _wait_for(c, lambda st: _idea(st, "bounce_bar.toml")["read_only_reason"] is None)
    s, body = _edit(c, {"file": "bounce_bar.toml", "op": "set", "key": "run.duration", "value": 2.0})
    assert s == 200 and body["ok"], body
    assert "travel = 0.021" in p.read_text()


def test_energy_failure_shows_in_latest_for_every_source(bench, monkeypatch, tmp_path):
    import dataclasses

    from scrimmage.bench import run as bench_run
    real = bench_run.run_bench

    def bad_energy(*a, **k):
        r = real(*a, **k)
        return dataclasses.replace(r, energy=[dataclasses.replace(e, ok=False) for e in r.energy])
    monkeypatch.setattr(bench_run, "run_bench", bad_energy)
    c, folder = bench()
    s, body = c.call("POST", "/api/bench/run", {"file": "pinch_car.toml"})
    job = _wait_job(c, body["id"])
    assert job["state"] == "done" and job["error"] is None, job   # it ran: failed is only for a run that raised
    lt = _idea(_state(c), "pinch_car.toml")["latest"]
    assert lt["ok"] is True and lt["energy_failed"] is True
    assert lt["headlines"][0].startswith("the energy check failed")
    # an agent's run reads the same way, from its results
    out = tmp_path / "agent-results"
    out.mkdir()
    (out / "summary.txt").write_text("b (A)\n\n3 of 3 out\nUNCALIBRATED: x\n\nEnergy check: pieces 0 gained energy "
                                     "from nowhere (a failure means the simulation is wrong, not the design)\n")
    _summary_data(out, ["3 of 3 out", "UNCALIBRATED: x"], energy_failed=True)
    session.log_event(folder, "run", [folder / "bounce_bar.toml"], out, "agent", True)
    st = _wait_for(c, lambda st: _idea(st, "bounce_bar.toml")["latest"])
    assert _idea(st, "bounce_bar.toml")["latest"]["energy_failed"] is True
    (out / "summary.txt").write_text("b (A)\n\n3 of 3 out\nUNCALIBRATED: x\n\nEnergy check: ok (a failure ...)\n")
    _summary_data(out, ["3 of 3 out", "UNCALIBRATED: x"])
    assert _idea(_state(c), "bounce_bar.toml")["latest"]["energy_failed"] is False


def test_stop_that_times_out_then_submit_works(bench, monkeypatch):
    from scrimmage.bench import run as bench_run
    real, go = bench_run.run_bench, threading.Event()

    def slow(*a, **k):
        assert go.wait(30)
        return real(*a, **k)
    monkeypatch.setattr(bench_run, "run_bench", slow)
    c, folder = bench()
    s, body = c.call("POST", "/api/bench/run", {"file": "pinch_car.toml"})
    _wait_job(c, body["id"], states=("running",))
    c.app.bench_jobs.stop(timeout=0.2)   # the job outlasts the stop
    # Seen once on Windows CI (2026-12-22): not active here, so the job had ended within the stop; the cause is
    # unknown, so a failure shows the job's state and error.
    assert c.app.bench_jobs.active, c.app.bench_jobs.jobs()
    go.set()
    assert _wait_job(c, body["id"])["state"] == "done"
    end = time.monotonic() + 5
    while [t for t in threading.enumerate() if t.name == "bench-jobs"]:
        assert time.monotonic() < end
        time.sleep(0.05)
    assert not c.app.bench_jobs.active
    s, body = c.call("POST", "/api/bench/run", {"file": "bounce_bar.toml"})
    assert s == 200 and body["ok"], body
    assert _wait_job(c, body["id"])["state"] == "done"


def test_finished_job_state_and_latest_agree(bench):
    """When the page sees a job finish, the idea's latest already shows it and open is no longer refused."""
    c, folder = bench()
    for _ in range(3):
        s, body = c.call("POST", "/api/bench/run", {"file": "pinch_car.toml"})
        job = _wait_job(c, body["id"])
        lt = _idea(c.app.bench.state(), "pinch_car.toml")["latest"]   # no poll in between
        assert job["state"] == "done" and lt["source"] == "page" and lt["t"] >= 0
        assert not c.app.bench_jobs.active
    assert c.call("POST", "/api/app/open", {"path": str(folder)})[0] == 200


def test_set_several_keys_is_one_edit(bench):
    """`set` with `values` writes every key in one edit (one write, one undo step); `field` names the row the page
    showed them under, in a refusal."""
    c, folder = bench()
    f = folder / "bounce_bar.toml"
    s, body = _edit(c, {"file": "bounce_bar.toml", "op": "set", "field": "bar.kicker.center",
                        "values": {"bar.kicker.a": [0.25, -0.15, -0.048], "bar.kicker.b": [0.25, 0.15, -0.048]}})
    assert s == 200 and body["ok"], body
    text = f.read_text()
    assert "a = [0.25, -0.15, -0.048]" in text and "b = [0.25, 0.15, -0.048]" in text
    assert "# N/m, up and down" in text
    s, body = c.call("POST", "/api/bench/undo", {"file": "bounce_bar.toml", "version": _state(c)["version"]})
    assert s == 200 and body["ok"], body
    text = f.read_text()
    assert "a = [0.25, -0.15, -0.058]" in text and "b = [0.25, 0.15, -0.058]" in text   # both ends back in one undo
    # a refusal (here a bad key) is named by `field`, and nothing is written
    s, body = _edit(c, {"file": "bounce_bar.toml", "op": "set", "field": "bar.kicker.center",
                        "values": {"bar.kicker.a": [0.25, -0.15, 0.0], "bar.kicker.bogus": 1}})
    assert s == 200 and not body["ok"] and body["errors"][0]["field"] == "bar.kicker.center", body
    assert f.read_text() == text
    # a name is still changed only by rename, bench.name excepted
    s, body = _edit(c, {"file": "bounce_bar.toml", "op": "set", "values": {"bar.kicker.name": "x"}})
    assert not body["ok"] and "rename" in body["errors"][0]["message"]
    s, body = _edit(c, {"file": "bounce_bar.toml", "op": "set", "values": {"bench.name": "bouncy", "run.duration": 3}})
    assert body["ok"], body
    assert 'name = "bouncy"' in f.read_text() and "duration = 3.0" in f.read_text()
    # a stale group edit says which row wasn't saved
    v = _state(c)["version"]
    f.write_text(f.read_text().replace("spring = 3000.0", "spring = 5000.0"))
    _wait_for(c, lambda st: st["version"] > v)
    s, body = c.call("POST", "/api/bench/edit", {"file": "bounce_bar.toml", "version": v, "op": "set", "field": "bar.kicker.center",
                                                 "values": {"bar.kicker.a": [0, 0, 0], "bar.kicker.b": [0, 0.1, 0]}})
    assert not body["ok"] and "bar.kicker.center wasn't saved" in body["errors"][0]["message"]


def test_set_with_none_removes_keys_atomically(bench):
    """A mode switch is one `set` edit that writes a key and removes others (None): one write, one undo step, and the
    undo puts the file back byte for byte."""
    c, folder = bench()
    f = folder / "bounce_bar.toml"
    before = f.read_text()
    s, body = _edit(c, {"file": "bounce_bar.toml", "op": "set", "field": "shaft.top.control",
                        "values": {"shaft.top.voltage": 6.0, "shaft.top.target_rps": None}})
    assert s == 200 and body["ok"], body
    import tomllib
    top = tomllib.loads(f.read_text())["shaft"]["top"]
    assert top["voltage"] == 6.0 and "target_rps" not in top
    s, body = c.call("POST", "/api/bench/undo", {"file": "bounce_bar.toml", "version": _state(c)["version"]})
    assert s == 200 and body["ok"], body
    assert f.read_text() == before
    s, body = c.call("POST", "/api/bench/undo", {"file": "bounce_bar.toml", "version": _state(c)["version"]})
    assert not body["ok"]   # nothing else to undo: it was one step


def _fake_run(out, headline):
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.txt").write_text(f"pinch car (Sam)\n\n{headline}\nUNCALIBRATED: estimates; measure.\n\nPieces\n")
    _summary_data(out, [headline, "UNCALIBRATED: estimates; measure."])
    (out / "path_side.png").write_bytes(b"\x89PNG run")


def test_cli_sweep_and_compare_are_the_session_result(bench, tmp_path):
    """A sweep or compare logged by the CLI or the agent (even into the run's own results folder) never borrows the
    run's headlines: it is the session's `result`, with its chart and table, and each idea keeps its own run."""
    import os
    c, folder = bench()
    out = folder / "pinch_car-results"
    _fake_run(out, "3 of 3 got out through `goal`")
    session.log_event(folder, "run", [folder / "pinch_car.toml"], out, "cli", True)
    st = _wait_for(c, lambda st: _idea(st, "pinch_car.toml")["latest"])
    assert st["result"] is None
    # a CLI sweep into the same folder: an old sweep's chart is left there too
    stale = out / "line-exit_speed-vs-wheel.top.diameter.png"
    stale.write_bytes(b"\x89PNG old")
    os.utime(stale, (time.time() - 100, time.time() - 100))
    (out / "results.csv").write_text("shaft.top.target_rps,out,out_other,jammed,exit_speed,peak_load_n\n"
                                     "30,3,0,0,7.5,40\n40,3,0,0,9.25,52\n")
    chart = out / "line-exit_speed-vs-shaft.top.target_rps.png"
    chart.write_bytes(b"\x89PNG chart")
    session.log_event(folder, "sweep", [folder / "pinch_car.toml"], out, "cli", True)
    st = _wait_for(c, lambda st: st["result"])
    r = st["result"]
    assert r["kind"] == "sweep" and r["files"] == ["pinch_car.toml"] and r["source"] == "cli" and r["ok"]
    assert r["pictures"] == [str(chart)] and r["on_stage"] and st["stage"] == "pinch_car.toml"
    assert r["uncalibrated"].startswith("UNCALIBRATED")
    assert r["table"] == {"columns": ["shaft.top.target_rps", "out", "jammed", "exit_speed", "peak_load_n"],
                          "rows": [["30", "3", "0", "7.5", "40"], ["40", "3", "0", "9.25", "52"]]}
    lt = _idea(st, "pinch_car.toml")["latest"]   # the idea's own run, untouched
    assert lt["kind"] == "run" and lt["headlines"][0] == "3 of 3 got out through `goal`"
    assert c.get(f"/api/bench/file?path={chart}")[0] == 200
    # an agent compare: the result moves to it; both ideas keep their own runs
    cmp = folder / "compare-results"
    cmp.mkdir()
    (cmp / "compare.csv").write_text("idea,out,jammed,exit_speed,escaped\npinch car,3,0,9,0\nbounce bar,2,1,6,0\n")
    (cmp / "compare.png").write_bytes(b"\x89PNG cmp")
    session.log_event(folder, "compare", [folder / "pinch_car.toml", folder / "bounce_bar.toml"], cmp, "agent", True)
    st = _wait_for(c, lambda st: st["result"]["kind"] == "compare")
    r = st["result"]
    assert r["files"] == ["pinch_car.toml", "bounce_bar.toml"] and r["on_stage"] and r["source"] == "agent"
    assert r["pictures"] == [str(cmp / "compare.png")]
    assert r["table"]["columns"] == ["idea", "out", "jammed", "exit_speed"]
    assert r["table"]["rows"][1] == ["bounce bar", "2", "1", "6"]
    assert _idea(st, "pinch_car.toml")["latest"]["headlines"][0] == "3 of 3 got out through `goal`"
    assert _idea(st, "bounce_bar.toml")["latest"] is None
    # a restart keeps all of it, the compare still on stage
    c.app.stop()
    c2, _ = bench()
    st = _state(c2)
    assert st["result"]["kind"] == "compare" and st["result"]["on_stage"]
    assert st["result"]["table"]["rows"][0][0] == "pinch car"
    assert _idea(st, "pinch_car.toml")["latest"]["headlines"][0] == "3 of 3 got out through `goal`"
    # an edit moves the stage to that idea's own run; the result is kept for later
    time.sleep(0.05)
    p = folder / "bounce_bar.toml"
    p.write_text(p.read_text().replace('author = "Priya"', 'author = "Priya K"'))
    st = _wait_for(c2, lambda st: not st["result"]["on_stage"])
    assert st["stage"] == "bounce_bar.toml" and st["result"]["kind"] == "compare"
    c2.app.stop()
    c3, _ = bench()   # and after a restart it stays off the stage (the edit came after it)
    assert not _state(c3)["result"]["on_stage"]


def test_failed_sweep_shows_no_old_chart(bench):
    c, folder = bench()
    out = folder / "pinch_car-results"
    out.mkdir()
    (out / "results.csv").write_text("x,out\n1,3\n")
    (out / "line-exit_speed-vs-x.png").write_bytes(b"\x89PNG old")
    session.log_event(folder, "sweep", [folder / "pinch_car.toml"], out, "cli", False, "boom")
    r = _wait_for(c, lambda st: st["result"])["result"]
    assert not r["ok"] and r["error"] == "boom" and r["pictures"] == [] and r["table"] is None
    assert r["uncalibrated"].startswith("UNCALIBRATED")


def test_sweep_result_puts_the_exit_speed_chart_first(tmp_path):
    import os
    import time
    from scrimmage.assembler.bench_session import _result_files
    (tmp_path / "results.csv").write_text("x,exit_speed\n")
    later = time.time() + 5
    for name in ("line-elevation_deg-vs-x.png", "line-exit_speed-vs-x.png", "line-spin_rps-vs-x.png"):
        (tmp_path / name).write_bytes(b"png")
        os.utime(tmp_path / name, (later, later))
    pics, table = _result_files("sweep", tmp_path)
    assert Path(pics[0]).name == "line-exit_speed-vs-x.png" and len(pics) == 3 and table is not None


def test_an_ideas_latest_run_carries_its_numbers_and_the_last_runs(bench):
    """Two page runs of one idea: the second's latest has its numbers and the first's as `previous` (SI, from
    summary.json), for the stage's "since the last run" line; the first has no previous."""
    c, folder = bench()
    s, body = c.call("POST", "/api/bench/run", {"file": "pinch_car.toml"})
    assert _wait_job(c, body["id"])["state"] == "done"
    lt = _idea(_state(c), "pinch_car.toml")["latest"]
    first = lt["numbers"]
    assert first["pieces"] == 3 and first["out"] == 3 and first["exit_speed"] > 5 and lt["previous"] is None
    text = (folder / "pinch_car.toml").read_text(encoding="utf-8")
    (folder / "pinch_car.toml").write_text(text.replace("target_rps = 40", "target_rps = 20"), encoding="utf-8")
    s, body = c.call("POST", "/api/bench/run", {"file": "pinch_car.toml"})
    assert _wait_job(c, body["id"])["state"] == "done"
    lt = _idea(_state(c), "pinch_car.toml")["latest"]
    assert lt["previous"] == first and lt["numbers"]["exit_speed"] < first["exit_speed"]


def test_a_run_reads_the_idea_as_it_is_now_not_as_the_poll_last_saw_it(bench, monkeypatch):
    """A run takes the idea file as it is on disk when the page asks, not the session's last poll of it. An editor's
    save empties the file before it writes it (write_text truncates); a poll that reads it in that moment saw an
    empty idea, and a run asked for before the next poll was refused for it ("nothing to run", no job id): the
    intermittent failure of test_an_ideas_latest_run_carries_its_numbers_and_the_last_runs. The poll is slowed
    here so only the run's own read can pick the file up."""
    from scrimmage.assembler import bench_session
    monkeypatch.setattr(bench_session, "POLL_PERIOD", 3600.0)
    c, folder = bench()
    text = (folder / "pinch_car.toml").read_text(encoding="utf-8")
    (folder / "pinch_car.toml").write_text("", encoding="utf-8")   # the poll catches the save half done
    c.app.bench.sync()
    (folder / "pinch_car.toml").write_text(text.replace("target_rps = 40", "target_rps = 20"), encoding="utf-8")
    s, body = c.call("POST", "/api/bench/run", {"file": "pinch_car.toml"})
    assert s == 200 and body.get("ok") is True, body
    assert _wait_job(c, body["id"])["state"] == "done"


def test_a_page_edit_is_one_change_not_two(tmp_path):
    """The edit writes the talked-about keys (focus.json) itself: the next look at the folder doesn't count that
    write as someone else's and change the version again (the page would redraw for nothing; on a slow runner the
    test above saw version 2 for one edit)."""
    import shutil
    from scrimmage.assembler.bench_session import BenchSession
    folder = tmp_path / "kickoff"
    folder.mkdir()
    shutil.copy(BENCH / "bounce_bar.toml", folder / "bounce_bar.toml")
    s = BenchSession(folder, lambda: None)
    try:
        code, body = s.edit({"file": "bounce_bar.toml", "op": "set", "key": "bar.kicker.spring", "value": 4000,
                             "version": s.state()["version"]})
        assert code == 200 and body["ok"], body
        s.sync()
        assert s.state()["version"] == body["version"]
    finally:
        s.close()


def test_a_fit_job_writes_the_fit_and_serves_it(bench):
    c, folder = bench()
    shutil.copy(BENCH / "hooded.toml", folder / "hooded.toml")
    st = _wait_for(c, lambda st: any(i["file"] == "hooded.toml" for i in st["ideas"]))
    fit = _idea(st, "hooded.toml")["fit"]
    assert fit["ok"] and [s["name"] for s in fit["shafts"]] == ["shooter"]
    assert {"name": "hood", "exit_deg": 50.0} in fit["curves"]
    assert c.get("/api/bench/fit?file=hooded.toml")[0] == 404          # none yet
    s, body = c.call("POST", "/api/bench/fit", {"file": "hooded.toml", "speeds": "fast"})
    assert s == 200 and body["ok"] is False and [e["field"] for e in body["errors"]] == ["speeds"]
    s, body = c.call("POST", "/api/bench/fit", {"file": "hooded.toml", "speeds": [50.0, 66.7], "pieces": 1})
    assert s == 200 and body["ok"], body
    job = _wait_job(c, body["id"], timeout=180.0)
    assert job["state"] == "done", job
    assert job["out"] == str(folder / "hooded.fit.toml") and (folder / "hooded.fit.toml").is_file()
    s, got = c.get("/api/bench/fit?file=hooded.toml")
    assert s == 200 and len(got["points"]) == 2 and got["rps_range"] == [50.0, 66.7]
    assert got["line"].startswith('fit = "') and "hooded.fit.toml" in got["line"]
    assert all(isinstance(p["exit_speed"], float) for p in got["points"])


def test_a_fit_is_refused_for_an_idea_with_no_ball(bench):
    c, folder = bench()
    st = _state(c)
    fit = _idea(st, "pinch_car.toml")["fit"]
    assert not fit["ok"] and fit["why"]
    s, body = c.call("POST", "/api/bench/fit", {"file": "pinch_car.toml", "speeds": [10.0, 20.0]})
    assert s == 200 and body["ok"] is False and body["errors"][0]["message"] == fit["why"]


def test_a_fit_with_the_same_speed_twice_is_refused(bench):
    c, folder = bench()
    shutil.copy(BENCH / "hooded.toml", folder / "hooded.toml")
    _wait_for(c, lambda st: any(i["file"] == "hooded.toml" for i in st["ideas"]))
    s, body = c.call("POST", "/api/bench/fit", {"file": "hooded.toml", "speeds": [40.0, 40.0]})
    assert s == 200 and body["ok"] is False and [e["field"] for e in body["errors"]] == ["speeds"]


def test_the_fit_dialog_says_when_the_idea_changed_since_its_fit(bench):
    c, folder = bench()
    for name in ("hooded_fuel.toml", "hooded_fuel.fit.toml"):
        shutil.copy(BENCH / name, folder / name)
    _wait_for(c, lambda st: any(i["file"] == "hooded_fuel.toml" for i in st["ideas"]))
    s, got = c.get("/api/bench/fit?file=hooded_fuel.toml")
    assert s == 200 and got["stale"] is None
    (folder / "hooded_fuel.toml").write_text((BENCH / "hooded_fuel.toml").read_text() + "\n# a change\n")
    s, got = c.get("/api/bench/fit?file=hooded_fuel.toml")
    assert s == 200 and "changed since it was fitted" in got["stale"] and "fit it again" in got["stale"]


def test_a_fit_with_too_many_speeds_or_hood_angles_is_refused(bench):
    # the page's request had no cap: each point is a whole Bench run
    c, folder = bench()
    shutil.copy(BENCH / "hooded.toml", folder / "hooded.toml")
    _wait_for(c, lambda st: any(i["file"] == "hooded.toml" for i in st["ideas"]))
    s, body = c.call("POST", "/api/bench/fit", {"file": "hooded.toml", "speeds": [10.0 + k for k in range(13)]})
    assert s == 200 and body["ok"] is False and [e["field"] for e in body["errors"]] == ["speeds"]
    assert "12" in body["errors"][0]["message"]


def test_use_on_a_robot_lists_the_robots_a_fit_can_go_on(bench):
    """Use on a robot… (#188): GET /api/bench/fit_robots?file=F lists the robot configs Put on a robot… would, each
    with whether the shooter op's source action takes the fit (a ball [shooter]) or the plain sentence why not; 404
    while the idea has no fit."""
    c, folder = bench()
    root = folder.parent
    shutil.copy(BENCH / "hooded_fuel.toml", folder / "hooded_fuel.toml")
    _wait_for(c, lambda st: any(i["file"] == "hooded_fuel.toml" for i in st["ideas"]))
    assert c.get("/api/bench/fit_robots?file=hooded_fuel.toml")[0] == 404        # no fit yet
    shutil.copy(BENCH / "hooded_fuel.fit.toml", folder / "hooded_fuel.fit.toml")
    practice = (ROOT / "configs" / "range_practice.toml").read_text(encoding="utf-8")
    (root / "ball.toml").write_text(practice, encoding="utf-8")
    (root / "disc.toml").write_text((ROOT / "configs" / "disc_robot.toml").read_text(encoding="utf-8"),
                                    encoding="utf-8")
    (root / "bare.toml").write_text(practice[:practice.index("# ---- The shooter")], encoding="utf-8")
    before = {p.name: p.read_text(encoding="utf-8") for p in (root / "ball.toml", root / "disc.toml")}
    s, got = c.get("/api/bench/fit_robots?file=hooded_fuel.toml")
    assert s == 200, got
    assert got["fit"] == str((folder / "hooded_fuel.fit.toml").resolve())
    by = {Path(r["path"]).name: r for r in got["robots"]}
    assert list(by) == ["ball.toml", "bare.toml", "disc.toml"]
    # hooded_fuel's hood moves; the practice robot's is fixed: the loader's words, as its Robot tab would refuse it
    assert by["ball.toml"]["ok"] is False and "hood" in by["ball.toml"]["why"], by["ball.toml"]
    _fixed_fit(folder / "hooded_fuel.fit.toml")
    by = {Path(r["path"]).name: r for r in c.get("/api/bench/fit_robots?file=hooded_fuel.toml")[1]["robots"]}
    assert by["ball.toml"]["ok"] is True and by["ball.toml"]["why"] is None, by["ball.toml"]
    assert by["ball.toml"]["display_path"] == "ball.toml"
    assert by["disc.toml"]["ok"] is False and "ball" in by["disc.toml"]["why"], by["disc.toml"]
    assert by["bare.toml"]["ok"] is False and "add one first" in by["bare.toml"]["why"], by["bare.toml"]
    # only asked: no robot file is written
    assert {n: (root / n).read_text(encoding="utf-8") for n in before} == before
    assert c.get("/api/bench/fit_robots?file=nope.toml")[0] == 404

# -- Put on a robot… ----------------------------------------------------------------------------------------
BELT0 = """
[[plate]]
name = "belt0"
center = [0, 0.4, 0]
size = [0.3, 0.1, 0.01]
material = "polycarbonate"
surface_speed = 1
"""


def test_robots_and_plate_questions(tmp_path):
    """Put on a robot…'s options (decisions 12, 14): the robot configs in the session folder and its parent; the
    plates it asks about (one under an inlet, one with a surface speed), until a role is written for them."""
    from assembler_idea_fixtures import write_idea_robot
    from scrimmage.assembler.bench_session import BenchSession
    write_idea_robot(tmp_path)
    tray = tmp_path / "ideas" / "tray.toml"
    tray.write_text(tray.read_text() + BELT0)
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "robot"\n')   # not a robot config
    s = BenchSession(tmp_path / "ideas", lambda: None)
    try:
        out = s.put_options("tray.toml")
        assert [Path(r["path"]).name for r in out["robots"]] == ["robot.toml"]
        assert out["robots"][0]["path"] == str((tmp_path / "robot.toml").resolve())
        assert {(p["name"], p["why"]) for p in out["plates"]} == {("floor", "under_inlet"), ("belt0", "moving")}
        by = {p["name"]: p for p in out["plates"]}
        assert by["belt0"]["surface_speed"] == 1 and "surface_speed" not in by["floor"], by   # sent back if not a belt
        assert out["shafts"] == ["roller"]
        assert out["idea"] == str(tray.resolve())
        code, body = s.edit({"file": "tray.toml", "op": "set", "version": s.state()["version"],
                             "values": {"plate.floor.role": "part", "plate.belt0.role": "part"}})
        assert code == 200 and body["ok"], body
        assert s.put_options("tray.toml")["plates"] == []
        assert s.put_options("launch.toml")["plates"] == [{"name": "floor", "why": "under_inlet"}]
        with pytest.raises(Exception):
            s.put_options("nope.toml")
    finally:
        s.close()


def test_a_rigid_idea_cant_be_put_on_a_robot(tmp_path):
    from assembler_idea_fixtures import write_idea_robot
    from scrimmage.assembler.bench_session import BenchSession
    write_idea_robot(tmp_path, rigid=True)
    (tmp_path / "ideas" / "broken.toml").write_text('[bench]\nname = "broken"\n[[plate]]\nname = 3\n')
    s = BenchSession(tmp_path / "ideas", lambda: None)
    try:
        ideas = {i["file"]: i for i in s.state()["ideas"]}
        assert ideas["tray.toml"]["robot"] == {"ok": True, "why": None}
        brick = ideas["brick.toml"]["robot"]
        assert brick["ok"] is False and brick["why"].endswith("only balls run on a robot for now"), brick
        assert "2025-coral" in brick["why"]
        assert ideas["broken.toml"]["robot"] == {"ok": False, "why": "fix the idea's problems first"}
    finally:
        s.close()


def test_the_robots_route(tmp_path, monkeypatch):
    """GET /api/bench/robots?file=F answers put_options; an unknown idea is 404."""
    from assembler_idea_fixtures import write_idea_robot
    write_idea_robot(tmp_path)
    monkeypatch.chdir(tmp_path)
    app = App(tmp_path / "ideas", open_browser=False)
    try:
        c = Client(app, app.start())
        s, body = c.get("/api/bench/robots?file=tray.toml")
        assert s == 200, body
        assert [r["display_path"] for r in body["robots"]] == ["robot.toml"]
        assert body["plates"] == [{"name": "floor", "why": "under_inlet"}] and body["shafts"] == ["roller"]
        assert c.get("/api/bench/robots?file=nope.toml")[0] == 404
    finally:
        app.stop()


def test_put_on_a_robots_words_name_keys_as_placeholders():
    """A config key in Put on a robot…'s words is a placeholder ({key}), never part of the translated text."""
    import re
    js = (ROOT / "scrimmage" / "assembler" / "static" / "bench_put.js").read_text()
    words = re.findall(r'\bt\("((?:[^"\\]|\\.)*)"', js)
    assert words
    keyed = [w for w in words if re.search(r"\b[a-z]+_[a-z_]+\b", re.sub(r"\{[^}]*\}", "", w))]
    assert not keyed, keyed


def test_an_include_file_is_not_offered_as_a_robot(tmp_path):
    """A session's include file classifies as a robot config (no [bench] table); Put on a robot… doesn't list it."""
    from assembler_idea_fixtures import write_idea_robot
    from scrimmage.assembler.bench_session import BenchSession
    write_idea_robot(tmp_path)
    ideas = tmp_path / "ideas"
    _floor_in_include(ideas / "tray.toml")
    s = BenchSession(ideas, lambda: None)
    try:
        out = s.put_options("tray.toml")
        assert [Path(r["path"]).name for r in out["robots"]] == ["robot.toml"]
        assert out["plates"] == [{"name": "floor", "why": "under_inlet"}]
    finally:
        s.close()


def _floor_in_include(idea: Path) -> None:
    """Move the idea's floor plate into floor.toml beside it, which the idea includes."""
    from test_bench_part_physics import PLATE
    floor = "[[plate]]" + PLATE.split("[[plate]]", 1)[1]
    text = idea.read_text()
    assert floor in text
    idea.write_text('include = ["floor.toml"]\n' + text.replace(floor, "", 1))
    (idea.parent / "floor.toml").write_text(floor)


def test_robots_are_listed_by_their_content_not_their_name(tmp_path):
    """Put on a robot… lists a TOML file as a robot config by what it holds ([[part]] entries or [model] mjcf, what
    a World needs), so a tool's config (ruff.toml, pyproject.toml) isn't offered and a robot config with any name
    is."""
    import shutil
    from assembler_idea_fixtures import write_idea_robot
    from scrimmage.assembler.bench_session import BenchSession
    write_idea_robot(tmp_path)
    (tmp_path / "ruff.toml").write_text('line-length = 120\n[lint]\nselect = ["E", "F"]\n')
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "robot"\n')
    (tmp_path / "notes.toml").write_text("")
    shutil.copy(tmp_path / "robot.toml", tmp_path / "Zz Second try (old).toml")
    (tmp_path / "ideas" / "mjcf bot.toml").write_text('[model]\nmjcf = "bot.xml"\n')
    s = BenchSession(tmp_path / "ideas", lambda: None)
    try:
        names = [Path(r["path"]).name for r in s.put_options("tray.toml")["robots"]]
        assert names == ["mjcf bot.toml", "Zz Second try (old).toml", "robot.toml"], names
    finally:
        s.close()


# ----------------------------------------------------------------------------------------------------- kept results

def _fake_sweep(out, value):
    """A sweep's results folder as `bench sweep` writes it: results.csv (one row, exit speed `value`) and a chart."""
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.csv").write_text(f"shaft.top.target_rps,out,jammed,exit_speed\n30,3,0,{value}\n")
    (out / "line-exit_speed-vs-shaft.top.target_rps.png").write_bytes(b"\x89PNG chart")


def test_every_kept_sweep_and_compare_is_listed_newest_first(bench):
    """`results` lists each sweep and compare the log names, newest first, each with its own folder's table and an
    id; `result` is the newest of them, and only it can be on stage."""
    c, folder = bench()
    a, b = folder / "a-sweep", folder / "b-sweep"
    _fake_sweep(a, 7.5)
    session.log_event(folder, "sweep", [folder / "pinch_car.toml"], a, "cli", True)
    _fake_sweep(b, 9.25)
    session.log_event(folder, "sweep", [folder / "pinch_car.toml"], b, "agent", True)
    st = _wait_for(c, lambda st: len(st["results"]) == 2)
    new, old = st["results"]
    assert new["out"] == str(b) and old["out"] == str(a)
    assert new["table"]["rows"][0][-1] == "9.25" and old["table"]["rows"][0][-1] == "7.5"
    assert new["id"] != old["id"] and st["result"]["id"] == new["id"]
    assert new["on_stage"] and not old["on_stage"]
    assert old["files"] == ["pinch_car.toml"] and old["source"] == "cli"


def test_a_folder_written_again_is_one_card(bench):
    """Two sweeps into the same folder (a terminal's fixed --out): only the newest is listed, as the older one's
    numbers are gone."""
    c, folder = bench()
    out = folder / "pinch_car-results"
    for v in (7.5, 9.25):
        _fake_sweep(out, v)
        session.log_event(folder, "sweep", [folder / "pinch_car.toml"], out, "cli", True)
    st = _wait_for(c, lambda st: st["result"] and st["result"]["table"]["rows"][0][-1] == "9.25")
    time.sleep(0.4)
    st = _state(c)
    assert len(st["results"]) == 1 and st["results"][0]["id"] == st["result"]["id"]


def test_ten_sweeps_are_kept_per_idea_and_ten_compares_per_session(bench):
    from scrimmage.assembler.bench_session import KEEP_RESULTS
    assert KEEP_RESULTS == 10
    c, folder = bench()
    for n in range(12):
        session.log_event(folder, "sweep", [folder / "pinch_car.toml"], folder / f"p{n}", "cli", True)
        session.log_event(folder, "sweep", [folder / "bounce_bar.toml"], folder / f"b{n}", "cli", True)
        session.log_event(folder, "compare", [folder / "pinch_car.toml", folder / "bounce_bar.toml"],
                          folder / f"c{n}", "cli", True)
    st = _wait_for(c, lambda st: st["result"] and st["result"]["out"] == str(folder / "c11"))
    outs = [Path(r["out"]).name for r in st["results"]]
    assert [o for o in outs if o[0] == "p"] == [f"p{n}" for n in range(11, 1, -1)]
    assert [o for o in outs if o[0] == "b"] == [f"b{n}" for n in range(11, 1, -1)]
    assert [o for o in outs if o[0] == "c"] == [f"c{n}" for n in range(11, 1, -1)]
    assert outs[:3] == ["c11", "b11", "p11"]   # newest first, kinds mixed
    c.app.stop()
    c2, _ = bench()   # a restart reads the same list back from the log
    assert [Path(r["out"]).name for r in _state(c2)["results"]] == outs


def test_page_sweeps_and_compares_each_get_a_dated_folder_and_the_oldest_go(bench, monkeypatch):
    """The page's sweep writes `<idea>-sweep/<date-time>/` (a compare `compare-results/<date-time>/`), so each kept
    result keeps its own numbers; past KEEP_RESULTS the oldest dated folders are deleted, and anything else in
    `<idea>-sweep/` (an older sweep written straight into it) is left as it was."""
    from scrimmage.assembler import bench_jobs
    c, folder = bench()
    parent = folder / "pinch_car-sweep"
    parent.mkdir()
    (parent / "results.csv").write_text("x,out\n1,3\n")   # the old layout: one sweep straight in the folder
    for n in range(10):
        (parent / f"20200101-0000{n:02d}").mkdir()        # ten older page sweeps
    (parent / "notes").mkdir()                            # not a dated folder: never touched
    monkeypatch.setattr(bench_jobs, "_sweep_job", lambda path, sweep, out: _fake_sweep(out, 8.0))
    s, sw = c.call("POST", "/api/bench/sweep", {"file": "pinch_car.toml", "key": "shaft.top.target_rps",
                                                "values": [30, 40]})
    assert s == 200 and sw["ok"], sw
    job = _wait_job(c, sw["id"])
    assert job["state"] == "done", job
    out = Path(job["out"])
    assert out.parent == parent and bench_jobs._DATED.fullmatch(out.name), out
    kept = sorted(p.name for p in parent.iterdir() if p.is_dir() and bench_jobs._DATED.fullmatch(p.name))
    assert len(kept) == 10 and "20200101-000000" not in kept and out.name in kept
    assert (parent / "results.csv").is_file() and (parent / "notes").is_dir()
    # a second sweep in the same second still gets its own folder
    s, sw2 = c.call("POST", "/api/bench/sweep", {"file": "pinch_car.toml", "key": "shaft.top.target_rps",
                                                 "values": [30, 40]})
    out2 = Path(_wait_job(c, sw2["id"])["out"])
    assert out2 != out and out2.parent == parent and (out / "results.csv").is_file()
    st = _state(c)
    assert [r["out"] for r in st["results"]][:2] == [str(out2), str(out)]
    # a compare: its own dated folder in compare-results/
    monkeypatch.setattr(bench_jobs, "_compare_job", lambda files, out: _fake_sweep(out, 1.0))
    s, cm = c.call("POST", "/api/bench/compare", {"files": ["pinch_car.toml", "bounce_bar.toml"]})
    out3 = Path(_wait_job(c, cm["id"])["out"])
    assert out3.parent == folder / "compare-results" and bench_jobs._DATED.fullmatch(out3.name)


def test_dated_folders_sort_by_their_number_after_the_same_second():
    from scrimmage.assembler.bench_jobs import _dated_key
    names = ["20261228-101500-10", "20261228-101500", "20261228-101500-2", "20261228-101459"]
    assert sorted(names, key=_dated_key) == ["20261228-101459", "20261228-101500", "20261228-101500-2",
                                             "20261228-101500-10"]


def _fake_sweep_job(path, sweep, out):
    """bench_jobs._sweep_job's stand-in: results.csv with the swept key's values (exit speed = the value / 10)."""
    (key, values), = sweep.items()
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.csv").write_text(f"{key},out,jammed,exit_speed\n" + "".join(f"{v},3,0,{v / 10}\n" for v in values))
    (out / f"line-exit_speed-vs-{key}.png").write_bytes(b"\x89PNG chart")


def _page_sweep(c, values, replaces=None):
    body = {"file": "pinch_car.toml", "key": "shaft.top.target_rps", "values": values}
    if replaces is not None:
        body["replaces"] = replaces
    s, sw = c.call("POST", "/api/bench/sweep", body)
    assert s == 200, sw
    return sw if not sw["ok"] else _wait_job(c, sw["id"])


def test_a_kept_result_says_what_it_swept_and_whether_its_folder_is_its_own(bench, monkeypatch):
    from scrimmage.assembler import bench_jobs
    monkeypatch.setattr(bench_jobs, "_sweep_job", _fake_sweep_job)
    c, folder = bench()
    _page_sweep(c, [30, 35, 40])
    _fake_sweep(folder / "pinch_car-results", 7.5)   # a terminal's sweep into the run's folder
    session.log_event(folder, "sweep", [folder / "pinch_car.toml"], folder / "pinch_car-results", "cli", True)
    st = _wait_for(c, lambda st: len(st["results"]) == 2)
    cli, page = st["results"]
    assert page["own"] and not cli["own"]
    assert page["swept"] == {"key": "shaft.top.target_rps", "column": "shaft.top.target_rps", "values": [30, 35, 40]}


def test_remove_deletes_a_page_results_folder_and_takes_it_off_the_list(bench, monkeypatch):
    """Remove: the page's own (dated) folder is deleted and its entry goes, so it no longer counts toward the ten; a
    terminal's folder is only taken off the list; anything that isn't a kept result is refused, nothing deleted."""
    from scrimmage.assembler import bench_jobs
    monkeypatch.setattr(bench_jobs, "_sweep_job", _fake_sweep_job)
    c, folder = bench()
    first = Path(_page_sweep(c, [30, 40])["out"])
    second = Path(_page_sweep(c, [20, 50])["out"])
    cli = folder / "pinch_car-results"
    _fake_sweep(cli, 7.5)
    session.log_event(folder, "sweep", [folder / "pinch_car.toml"], cli, "cli", True)
    st = _wait_for(c, lambda st: len(st["results"]) == 3)
    ids = {r["out"]: r["id"] for r in st["results"]}
    # refused: an id that isn't a kept result (a run's, one never logged, not a number, a path)
    run = folder / "elsewhere"
    run.mkdir()
    session.log_event(folder, "run", [folder / "pinch_car.toml"], run, "cli", True)
    run_id = session.read_events(folder)[-1]["seq"]
    for bad in (run_id, 999, "0", str(first), None):
        s, err = c.call("POST", "/api/bench/remove_result", {"id": bad})
        assert s == 404, (bad, s, err)
    s, err = c.call("POST", "/api/bench/remove_result", {"out": str(run)})
    assert s == 404
    assert run.is_dir() and first.is_dir() and second.is_dir() and cli.is_dir()
    # the page's own sweep: deleted from disk and the list
    s, body = c.call("POST", "/api/bench/remove_result", {"id": ids[str(first)]})
    assert s == 200 and body == {"ok": True, "deleted": True}, body
    assert not first.exists() and second.is_dir()
    st = _wait_for(c, lambda st: len(st["results"]) == 2)
    assert str(first) not in [r["out"] for r in st["results"]]
    # the terminal's: off the list, its folder (shared with the idea's runs) left as it is
    s, body = c.call("POST", "/api/bench/remove_result", {"id": ids[str(cli)]})
    assert s == 200 and body == {"ok": True, "deleted": False}
    assert (cli / "results.csv").is_file()
    st = _wait_for(c, lambda st: len(st["results"]) == 1)
    assert st["result"]["out"] == str(second) and not st["result"]["on_stage"]   # the newest went: off the stage
    c.app.stop()
    c2, _ = bench()   # a restart reads the removals back from the log
    assert [r["out"] for r in _state(c2)["results"]] == [str(second)]


def test_a_removal_lets_an_older_result_back_within_the_ten(bench):
    from scrimmage.assembler.bench_session import KEEP_RESULTS
    c, folder = bench()
    for n in range(KEEP_RESULTS + 1):
        session.log_event(folder, "sweep", [folder / "pinch_car.toml"], folder / f"p{n}", "cli", True)
    st = _wait_for(c, lambda st: st["result"] and st["result"]["out"] == str(folder / f"p{KEEP_RESULTS}"))
    assert len(st["results"]) == KEEP_RESULTS and str(folder / "p0") not in [r["out"] for r in st["results"]]
    assert c.call("POST", "/api/bench/remove_result", {"id": st["results"][0]["id"]})[0] == 200
    st = _wait_for(c, lambda st: str(folder / "p0") in [r["out"] for r in st["results"]])
    assert len(st["results"]) == KEEP_RESULTS


def test_a_redo_replaces_its_sweep_and_a_failed_one_keeps_it(bench, monkeypatch):
    """A sweep run again with new numbers (`replaces`) takes the old one's place: the old folder is deleted once the
    new run is done, the count stays, and it never pushes another sweep out. A redo that fails leaves the old one as
    it was, and leaves nothing of its own behind."""
    from scrimmage.assembler import bench_jobs
    monkeypatch.setattr(bench_jobs, "_sweep_job", _fake_sweep_job)
    c, folder = bench()
    old = Path(_page_sweep(c, [30, 40])["out"])
    keep = Path(_page_sweep(c, [10, 20])["out"])
    st = _state(c)
    old_id = next(r["id"] for r in st["results"] if r["out"] == str(old))
    job = _page_sweep(c, [25, 30, 35, 40, 45], replaces=old_id)
    assert job["state"] == "done", job
    new = Path(job["out"])
    assert new != old and new.parent == old.parent and not old.exists() and keep.is_dir()
    st = _wait_for(c, lambda st: str(new) in [r["out"] for r in st["results"]])
    assert [r["out"] for r in st["results"]] == [str(new), str(keep)]
    assert st["results"][0]["swept"]["values"] == [25, 30, 35, 40, 45] and st["results"][0]["on_stage"]
    # a failed redo: the one it would replace stays, its id too; the failed run leaves no card and no folder
    def boom(path, sweep, out):
        out.mkdir(parents=True, exist_ok=True)
        (out / "results.csv").write_text("half")
        raise RuntimeError("boom")
    monkeypatch.setattr(bench_jobs, "_sweep_job", boom)
    new_id = st["results"][0]["id"]
    before = sorted(p.name for p in old.parent.iterdir())
    job = _page_sweep(c, [1, 2], replaces=new_id)
    assert job["state"] == "failed" and "boom" in job["error"]
    st = _wait_for(c, lambda st: [r["out"] for r in st["results"]] == [str(new), str(keep)])
    assert st["results"][0]["id"] == new_id and (new / "results.csv").is_file()
    assert sorted(p.name for p in old.parent.iterdir()) == before
    # refused: replacing what isn't a kept sweep of this idea
    session.log_event(folder, "sweep", [folder / "bounce_bar.toml"], folder / "bb", "cli", True)
    st = _wait_for(c, lambda st: len(st["results"]) == 3)
    other = next(r["id"] for r in st["results"] if r["files"] == ["bounce_bar.toml"])
    for bad in (other, 999, "x"):
        r = _page_sweep(c, [1, 2], replaces=bad)
        assert r["ok"] is False and r["errors"][0]["field"] == "replaces", r


def test_a_new_idea_can_start_from_any_listed_example_subfolders_too(bench):
    """Start from lists the examples in subfolders (the hood shapes, #335), and each one's copy checks in the
    session's own folder: nothing it names is left behind."""
    c, folder = bench()
    _, state = c.call("GET", "/api/app/state")
    listed = state["examples"]
    assert {"hood_shapes/flared", "hood_shapes/long_wrap", "hood_shapes/round", "hooded"} <= set(listed)
    for i, example in enumerate(listed):
        s, made = c.call("POST", "/api/bench/new_idea", {"name": f"copy {i}", "example": example})
        assert s == 200 and made["ok"], (example, made)
        assert load_bench(folder / made["file"]).name == f"copy {i}", example
    s, no = c.call("POST", "/api/bench/new_idea", {"name": "x", "example": "hood_shapes/../hooded"})
    assert s == 200 and not no["ok"]


# ----------------------------------------------------------------------------------------------------- kept runs

def _fake_bench_run(folder, speed, stem="pinch_car", source="page", ok=True):
    """A run as `bench run` leaves it: the results folder written over, then the log event."""
    out = folder / f"{stem}-results"
    out.mkdir(exist_ok=True)
    (out / "summary.txt").write_text(f"{stem}\n\nout at {speed} ft/s\nUNCALIBRATED: estimates.\n")
    (out / "summary.json").write_text(json.dumps({"title_lines": 1, "headlines": 2, "energy_failed": False,
                                                  "numbers": {"out": 3, "pieces": 3, "exit_speed": speed}}))
    (out / "path_side.png").write_bytes(b"\x89PNG side %d" % speed)
    (out / "pass.gif").write_bytes(b"GIF89a %d" % speed)
    session.log_event(folder, "run", [folder / f"{stem}.toml"], out, source, ok, None if ok else "boom")
    return out


def _latest(c, file="pinch_car.toml"):
    return next(i for i in _state(c)["ideas"] if i["file"] == file)["latest"]


def _ran(c, folder):
    """The state's latest run of pinch car once it shows the newest logged run."""
    seq = [e["seq"] for e in session.read_events(folder) if e["kind"] == "run"][-1]
    _wait_for(c, lambda st: any(i["latest"] and i["latest"]["run"] == seq for i in st["ideas"]))
    return _latest(c)


def _keep(c, run, name=None, file="pinch_car.toml"):
    body = {"file": file, "run": run}
    if name is not None:
        body["name"] = name
    return c.call("POST", "/api/bench/keep_run", body)


def test_keeping_a_run_copies_it_to_a_dated_folder_and_lists_it(bench):
    from scrimmage.assembler import bench_jobs
    c, folder = bench()
    out = _fake_bench_run(folder, 7, source="agent")
    lt = _ran(c, folder)
    assert lt["keepable"] and not lt["kept"]
    s, body = _keep(c, lt["run"], "  tight gap  ")
    assert s == 200 and body["ok"], body
    st = _state(c)
    (r,) = st["results"]
    kept = Path(r["out"])
    assert kept.parent == folder / "pinch_car-kept" and bench_jobs._DATED.fullmatch(kept.name), kept
    assert sorted(p.name for p in kept.iterdir()) == ["pass.gif", "path_side.png", "summary.json", "summary.txt"]
    assert (out / "summary.txt").is_file()   # copied: the latest results stay
    assert r["kind"] == "keep" and r["label"] == "tight gap" and r["own"] and r["files"] == ["pinch_car.toml"]
    assert r["source"] == "agent" and r["t"] == lt["t"] and not r["on_stage"]
    assert r["headlines"][0] == "out at 7 ft/s" and r["uncalibrated"].startswith("UNCALIBRATED")
    assert r["numbers"]["exit_speed"] == 7 and not r["energy_failed"]
    assert r["pictures"] == [str(kept / "path_side.png")] and r["gif"] == str(kept / "pass.gif")
    assert st["result"] is None   # a kept run never takes the stage the way a sweep does
    assert _latest(c)["kept"]
    assert c.get(f"/api/bench/file?path={quote(r['gif'])}")[0] == 200
    # the next run writes over the results folder, not the kept one
    _fake_bench_run(folder, 9)
    lt2 = _ran(c, folder)
    assert not lt2["kept"] and lt2["run"] != lt["run"]
    assert (kept / "path_side.png").read_bytes().endswith(b"7")
    c.app.stop()
    c2, _ = bench()   # a restart reads it back from the log
    assert [(x["kind"], x["label"], x["out"]) for x in _state(c2)["results"]] == [("keep", "tight gap", str(kept))]


def test_keeping_the_same_run_twice_keeps_one(bench):
    c, folder = bench()
    _fake_bench_run(folder, 7)
    run = _ran(c, folder)["run"]
    assert _keep(c, run)[1]["ok"]
    s, again = _keep(c, run, "another name")
    assert s == 200 and again["ok"] and again["already"], again
    assert len(_state(c)["results"]) == 1
    assert len(list((folder / "pinch_car-kept").iterdir())) == 1


def test_only_the_finished_run_that_was_shown_is_kept(bench):
    c, folder = bench()
    s, body = _keep(c, 0)
    assert s == 200 and not body["ok"], body          # never run
    _fake_bench_run(folder, 7)
    old = _ran(c, folder)["run"]
    _fake_bench_run(folder, 9)                               # the agent ran it again since
    _ran(c, folder)
    s, body = _keep(c, old)
    assert s == 200 and not body["ok"] and "again" in body["errors"][0]["message"], body
    _fake_bench_run(folder, 11, ok=False)                    # a failed run: the folder holds an older run's files
    lt = _ran(c, folder)
    assert lt["ok"] is False and not lt["keepable"]
    s, body = _keep(c, lt["run"])
    assert s == 200 and not body["ok"], body
    assert _keep(c, lt["run"], file="nope.toml")[0] == 404
    assert not (folder / "pinch_car-kept").exists()


def test_a_run_is_not_kept_while_a_bench_is_writing(bench):
    c, folder = bench()
    _fake_bench_run(folder, 7)
    run = _ran(c, folder)["run"]
    with session.run_lock(folder, {"source": "agent", "file": "pinch_car.toml"}):
        s, body = _keep(c, run)
        assert s == 409, (s, body)
    assert not (folder / "pinch_car-kept").exists()
    assert _keep(c, run)[1]["ok"]


def test_kept_runs_have_no_limit_and_remove_deletes_one(bench):
    from scrimmage.assembler.bench_session import KEEP_RESULTS
    c, folder = bench()
    for n in range(KEEP_RESULTS + 2):
        _fake_bench_run(folder, n + 20)
        assert _keep(c, _ran(c, folder)["run"])[1]["ok"]
    st = _state(c)
    assert len(st["results"]) == KEEP_RESULTS + 2
    assert len(list((folder / "pinch_car-kept").iterdir())) == KEEP_RESULTS + 2
    gone = st["results"][-1]
    s, body = c.call("POST", "/api/bench/remove_result", {"id": gone["id"]})
    assert s == 200 and body == {"ok": True, "deleted": True}, body
    assert not Path(gone["out"]).exists()
    st = _wait_for(c, lambda st: len(st["results"]) == KEEP_RESULTS + 1)
    assert st["result"] is None


def test_removing_the_newest_sweep_never_makes_a_kept_run_the_result(bench):
    c, folder = bench()
    _fake_bench_run(folder, 7)
    assert _keep(c, _ran(c, folder)["run"])[1]["ok"]
    _fake_sweep(folder / "a-sweep", 7.5)
    session.log_event(folder, "sweep", [folder / "pinch_car.toml"], folder / "a-sweep", "cli", True)
    st = _wait_for(c, lambda st: st["result"] is not None)
    assert c.call("POST", "/api/bench/remove_result", {"id": st["result"]["id"]})[0] == 200
    st = _wait_for(c, lambda st: len(st["results"]) == 1)
    assert st["result"] is None and st["results"][0]["kind"] == "keep"


# ----------------------------------------------------------------------------------------------------- kept runs in Compare

KEPT_RED = (201, 30, 40)   # a kept run's stored side picture, one color, to find in compare.png


def _kept_id(c, folder, speed, name=None):
    """Run (faked) and keep pinch car's run at `speed`: the kept run's id."""
    _fake_bench_run(folder, speed)
    assert _keep(c, _ran(c, folder)["run"], name)[1]["ok"]
    return next(r["id"] for r in _state(c)["results"] if r["kind"] == "keep")   # the newest


def test_a_kept_run_in_compare_shows_its_stored_numbers_beside_a_fresh_idea(bench):
    """#354: a kept run is ticked in Compare; its stored numbers are a row, marked kept, nothing is run for it. A number
    its stored results don't have is an empty cell named in `missing`; a stored null (nothing to measure) stays nan."""
    c, folder = bench()
    kid = _kept_id(c, folder, 7, "tight gap")
    kept = next(r for r in _state(c)["results"] if r["id"] == kid)
    data = json.loads((Path(kept["out"]) / "summary.json").read_text())
    data["numbers"]["spin_rps"] = None   # nothing to measure when it ran
    (Path(kept["out"]) / "summary.json").write_text(json.dumps(data))
    s, cm = c.call("POST", "/api/bench/compare", {"files": ["bounce_bar.toml"], "kept": [kid]})
    assert s == 200 and cm["ok"], cm
    job = _wait_job(c, cm["id"])
    assert job["state"] == "done", job
    assert job["files"] == ["bounce_bar.toml"]            # the ideas that ran
    out = Path(job["out"])
    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(kept["t"]))
    # compare.png draws both rows (#390): the fresh idea's side path picture, then the kept run's stored one (this
    # kept run's path_side.png isn't a picture, so its panel says so), in the table's order
    with Image.open(out / "compare.png") as pic:
        assert pic.size == (2 * COMPARE_SIZE[0] + GUTTER, COMPARE_SIZE[1]), pic.size
    lines = (out / "compare.csv").read_text().splitlines()
    assert len(lines) == 3 and lines[0].startswith("idea,out,")
    header = lines[0].split(",")
    row = dict(zip(header, lines[2].split(",")))
    assert row["idea"] == f"pinch car: tight gap (kept {when})", row
    assert row["out"] == "3" and float(row["exit_speed"]) == 7 and row["spin_rps"] == "nan"
    assert row["peak_load_n"] == "" and row["jammed"] == "" and row["time_inside_s"] == ""
    st = _state(c)
    r = st["result"]
    assert r["kind"] == "compare" and r["files"] == ["bounce_bar.toml"] and r["on_stage"]
    assert r["kept"] == [{"id": kid, "file": "pinch_car.toml", "name": "pinch car", "label": "tight gap",
                          "ran": kept["t"]}]
    t = r["table"]
    assert [x[0] for x in t["rows"]] == ["bounce bar", f"pinch car: tight gap (kept {when})"]
    fresh, mark = t["marks"]
    assert fresh is None
    assert mark["kept"]["id"] == kid and mark["kept"]["ran"] == kept["t"]
    shown = [col for col in t["columns"] if col != "idea"]
    assert set(mark["missing"]) == {"jammed", "elevation_deg", "speed_drop_pct", "peak_load_n"} & set(shown)
    assert "spin_rps" not in mark["missing"] and "exit_speed" not in mark["missing"]
    # removing the kept run leaves the comparison's numbers as they were
    assert c.call("POST", "/api/bench/remove_result", {"id": kid})[0] == 200
    st = _wait_for(c, lambda st: not any(x["kind"] == "keep" for x in st["results"]))
    assert st["results"][0]["table"]["rows"][1][0] == f"pinch car: tight gap (kept {when})"


def test_kept_runs_alone_are_compared_without_running_anything(bench):
    c, folder = bench()
    a = _kept_id(c, folder, 7)
    kept_a = next(r for r in _state(c)["results"] if r["id"] == a)
    Image.new("RGB", (1280, 720), KEPT_RED).save(Path(kept_a["out"]) / "path_side.png")   # a's stored picture
    b = _kept_id(c, folder, 9, "loose")
    s, cm = c.call("POST", "/api/bench/compare", {"files": [], "kept": [a, b]})
    assert s == 200 and cm["ok"], cm
    job = _wait_job(c, cm["id"])
    assert job["state"] == "done" and job["files"] == [], job
    out = Path(job["out"])
    # compare.png from the kept runs' stored side path pictures (#390), nothing run: a's is drawn as it was kept,
    # shrunk to its panel and marked kept
    with Image.open(out / "compare.png") as pic:
        assert pic.size == (2 * COMPARE_SIZE[0] + GUTTER, COMPARE_SIZE[1]), pic.size
        sheet = pic.convert("RGB")
    assert sheet.getpixel((COMPARE_SIZE[0] // 2, COMPARE_SIZE[1] // 2)) == KEPT_RED
    assert sheet.getpixel((COMPARE_SIZE[0] + GUTTER + COMPARE_SIZE[0] // 2, COMPARE_SIZE[1] // 2)) != KEPT_RED
    assert [e["kind"] for e in session.read_events(folder)][-1] == "compare"
    r = _state(c)["result"]
    assert r["kind"] == "compare" and r["files"] == [] and r["pictures"] == [str(out / "compare.png")]
    assert [k["id"] for k in r["kept"]] == [a, b]
    assert [row[0].split(" (kept ")[0] for row in r["table"]["rows"]] == ["pinch car", "pinch car: loose"]
    assert all(m["kept"] for m in r["table"]["marks"])


def test_compare_refuses_too_few_entries_and_a_kept_id_that_is_not_a_kept_run(bench):
    c, folder = bench()
    kid = _kept_id(c, folder, 7)
    for body in ({"files": ["pinch_car.toml"]}, {"files": [], "kept": [kid]}, {"files": [], "kept": [kid, kid]},
                 {"files": ["pinch_car.toml"], "kept": "x"}):
        s, r = c.call("POST", "/api/bench/compare", body)
        assert s == 200 and not r["ok"], (body, r)
    _fake_sweep(folder / "a-sweep", 7.5)
    session.log_event(folder, "sweep", [folder / "pinch_car.toml"], folder / "a-sweep", "cli", True)
    sweep = _wait_for(c, lambda st: st["result"] is not None)["result"]["id"]
    for bad in (sweep, 999, True, "1"):
        s, r = c.call("POST", "/api/bench/compare", {"files": ["pinch_car.toml"], "kept": [bad]})
        assert s == 200 and not r["ok"] and r["errors"][0]["field"] == "kept", (bad, r)
    assert [e["kind"] for e in session.read_events(folder)].count("compare") == 0
