"""The editor with nothing open, opening any file or idea folder, New, Browse and the recent list (/api/app/*)."""

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote

import pytest

from scrimmage.assembler import app_files, recent
from scrimmage.assembler.server import App, classify
from test_assembler_server import Client

ROOT = Path(__file__).resolve().parent.parent
BENCH = ROOT / "examples" / "bench"


@pytest.fixture(autouse=True)
def _cache(tmp_path, monkeypatch):
    monkeypatch.delenv("SCRIMMAGE_RECENT", raising=False)
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path / "cache"))   # never the user's own recent list


@pytest.fixture
def start(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    started = []

    def make(path=None):
        app = App(path, open_browser=False)
        started.append(app)
        return Client(app, app.start())
    yield make
    for a in started:
        a.stop()


def _session(tmp_path, *names) -> Path:
    folder = tmp_path / "kickoff"
    folder.mkdir()
    for n in names:
        shutil.copy(BENCH / n, folder / n)
    return folder


def test_start_mode_then_open_session(tmp_path, start):
    folder = _session(tmp_path, "bounce_bar.toml", "pinch_car.toml")
    c = start()
    s, st = c.get("/api/app/state")
    assert s == 200 and st["mode"] == "start" and st["path"] is None
    assert "bounce_bar" in st["examples"] and "pinch_car" in st["examples"]
    s, body = c.get("/api/robot/state")
    assert s == 404 and body["error"] == "no robot is open"
    s, body = c.get("/api/bench/state")
    assert s == 404 and body["error"] == "no idea session is open"
    s, body = c.call("POST", "/api/app/open", {"path": "kickoff"})
    assert s == 200 and body == {"ok": True}
    s, st = c.get("/api/app/state")
    assert st["mode"] == "bench" and st["path"] == str(folder) and st["display_path"] == "kickoff"
    s, b = c.get("/api/bench/state")
    assert s == 200 and sorted(i["file"] for i in b["ideas"]) == ["bounce_bar.toml", "pinch_car.toml"]
    assert c.get("/api/robot/state")[0] == 404
    assert [r["path"] for r in st["recent"]] == [str(folder)] and st["recent"][0]["kind"] == "session"


def test_open_robot_then_bench_file_then_robot(tmp_path, start):
    folder = _session(tmp_path, "bounce_bar.toml")
    cfg = tmp_path / "robot.toml"
    shutil.copy(ROOT / "configs" / "kitbot.toml", cfg)
    c = start(cfg)
    v0 = c.get("/api/robot/state")[1]["version"]
    assert c.get("/api/app/state")[1]["mode"] == "robot"
    assert c.get("/api/bench/state")[0] == 404
    assert c.call("POST", "/api/app/open", {"path": str(folder / "bounce_bar.toml")}) == (200, {"ok": True})
    s, b = c.get("/api/bench/state")
    assert b["stage"] == "bounce_bar.toml" and b["folder"] == str(folder) and b["version"] > v0
    assert c.call("POST", "/api/app/open", {"path": "robot.toml"}) == (200, {"ok": True})
    s, r = c.get("/api/robot/state")
    assert s == 200 and r["path"] == str(cfg) and r["version"] > b["version"] and not r["read_only"]
    assert c.get("/api/app/state")[1]["mode"] == "robot"


def test_open_refuses_what_it_cant_open(tmp_path, start):
    (tmp_path / "notes.txt").write_text("hi")
    c = start()
    for p in ("missing.toml", "notes.txt", ""):
        s, body = c.call("POST", "/api/app/open", {"path": p})
        assert s == 400, (p, body)
    assert c.get("/api/app/state")[1]["mode"] == "start"


def test_open_refused_while_drive_live(tmp_path, start, monkeypatch):
    folder = _session(tmp_path, "bounce_bar.toml")
    cfg = tmp_path / "robot.toml"
    shutil.copy(ROOT / "configs" / "kitbot.toml", cfg)
    c = start(cfg)
    st = c.app.live.status()
    monkeypatch.setattr(c.app.live, "status", lambda: {**st, "state": "running", "config": str(cfg)})
    s, body = c.call("POST", "/api/app/open", {"path": str(folder)})
    assert s == 409 and "drive session" in body["error"]
    assert c.get("/api/app/state")[1]["mode"] == "robot"


def test_edit_without_file_starts(tmp_path):
    env = {k: v for k, v in os.environ.items() if k != "SCRIMMAGE_RECENT"} | {"SCRIMMAGE_CACHE": str(tmp_path / "cache")}
    p = subprocess.Popen([sys.executable, "-m", "scrimmage", "edit", "--no-browser"], cwd=tmp_path, env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        line = p.stdout.readline()
        if line.startswith("Scrimmage is running."):    # the console line comes first, then the address
            line = p.stdout.readline()
        assert line.startswith("http://127.0.0.1:") and "#token=" in line, p.stderr.read() if p.poll() else line
    finally:
        p.terminate()
        p.wait(10)
    r = subprocess.run([sys.executable, "-m", "scrimmage", "edit", "--new", "swerve"], cwd=tmp_path, env=env,
                       capture_output=True, text=True)
    assert r.returncode == 2 and "--new" in r.stderr


def test_classify_bench_and_folder(tmp_path):
    assert classify(BENCH / "bounce_bar.toml") == "bench"
    assert classify(BENCH) == "session"
    assert classify(ROOT / "configs" / "kitbot.toml") == "robot"
    broken = tmp_path / "half.toml"
    broken.write_text('[bench]\nname = "half\n')
    assert classify(broken) == "bench"
    odd = tmp_path / "odd.toml"
    odd.write_text('config = "r.toml"\n[bench]\nname = "x"\n')
    assert classify(odd) == "scenario"


def test_a_bench_fit_file_opens_its_ideas_session_not_a_robot(tmp_path, start):
    # a .fit.toml has no robot table: it was classified "robot" (opened as a config, listed among robots)
    folder = tmp_path / "kickoff"
    folder.mkdir()
    for name in ("hooded_fuel.toml", "hooded_fuel.fit.toml"):
        shutil.copy(BENCH / name, folder / name)
    fit = folder / "hooded_fuel.fit.toml"
    assert classify(fit) == "fit"
    c = start(fit)
    assert c.get("/api/app/state")[1]["mode"] == "bench"
    st = c.get("/api/bench/state")[1]
    assert st["stage"] == "hooded_fuel.toml" and [i["file"] for i in st["ideas"]] == ["hooded_fuel.toml"]


def test_classify_waits_out_a_brief_hold(tmp_path, monkeypatch):
    """An import file a save is replacing (Windows refuses a read for a moment: PermissionError) is still an import
    file, not a robot."""
    from scrimmage.cad import settings
    imp = tmp_path / "arm.import.toml"
    imp.write_text('[import]\nname = "arm"\n', encoding="utf-8")
    real, tries = Path.read_text, []

    def held(self, *a, **kw):
        if self == imp and len(tries) < 2:
            tries.append(1)
            raise PermissionError(13, "Permission denied")
        return real(self, *a, **kw)
    monkeypatch.setattr(settings.time, "sleep", lambda s: None)
    monkeypatch.setattr(Path, "read_text", held)
    assert classify(imp) == "import" and len(tries) == 2


def test_new_session_and_new_robot(tmp_path, start):
    c = start()
    s, body = c.call("POST", "/api/app/new", {"kind": "session", "path": "kickoff 2027"})
    assert s == 200 and body["ok"], body
    assert (tmp_path / "kickoff 2027").is_dir()
    st = c.get("/api/app/state")[1]
    assert st["mode"] == "bench" and c.get("/api/bench/state")[1]["ideas"] == []
    s, body = c.call("POST", "/api/app/new", {"kind": "session", "path": "kickoff 2027"})
    assert s == 400 and "already exists" in body["error"]
    s, body = c.call("POST", "/api/app/new", {"kind": "robot", "path": "bot", "template": "swerve"})
    assert s == 200 and body["ok"], body
    assert (tmp_path / "bot.toml").is_file()
    r = c.get("/api/robot/state")[1]
    assert r["path"] == str(tmp_path / "bot.toml") and len(r["parts"]) == 5
    s, body = c.call("POST", "/api/app/new", {"kind": "scenario", "path": "drive.toml", "robot": "bot.toml"})
    assert s == 200 and body["ok"], body
    assert c.get("/api/scenario/state")[1]["top"]["config"] == "bot.toml"
    s, body = c.call("POST", "/api/app/new", {"kind": "robot", "path": "bot.toml", "template": "swerve"})
    assert s == 400 and "already exists" in body["error"]
    s, body = c.call("POST", "/api/app/new", {"kind": "robot", "path": "x.toml", "template": "hovercraft"})
    assert s == 400


def test_browse_lists_folders_and_kinds(tmp_path, start):
    _session(tmp_path, "bounce_bar.toml")
    shutil.copy(ROOT / "configs" / "kitbot.toml", tmp_path / "robot.toml")
    (tmp_path / "drive.toml").write_text('config = "robot.toml"\n[[step]]\nmode = "teleop"\nduration = 1\n')
    (tmp_path / ".hidden").mkdir()
    (tmp_path / "readme.txt").write_text("x")
    c = start()
    s, b = c.get("/api/app/browse")
    assert s == 200 and b["dir"] == str(tmp_path) and b["parent"] == str(tmp_path.parent)
    # folders first, then the TOML files, each sorted, then the other files (shown greyed); hidden entries left out
    assert [(e["name"], e["kind"]) for e in b["entries"]] == [
        ("kickoff", "folder"), ("drive.toml", "scenario"), ("robot.toml", "robot"), ("readme.txt", "other")]
    assert b["entries"][0]["path"] == str(tmp_path / "kickoff")
    s, b = c.get(f"/api/app/browse?dir={tmp_path / 'kickoff'}")
    assert [(e["name"], e["kind"]) for e in b["entries"]] == [("bounce_bar.toml", "bench")]
    assert c.get(f"/api/app/browse?dir={tmp_path / 'nope'}")[0] == 400


def test_recent_is_remembered_and_drops_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("SCRIMMAGE_CACHE", str(tmp_path / "c"))
    a, b = tmp_path / "a.toml", tmp_path / "b"
    a.write_text("")
    b.mkdir()
    recent.remember(a, "robot")
    time.sleep(0.01)
    recent.remember(b, "session")
    recent.remember(a, "robot")
    assert [(r["path"], r["kind"]) for r in recent.recent()] == [(str(a), "robot"), (str(b), "session")]
    assert (tmp_path / "c" / "recent.json").is_file()
    a.unlink()
    assert [r["path"] for r in recent.recent()] == [str(b)]
    for i in range(20):
        (tmp_path / f"f{i}.toml").write_text("")
        recent.remember(tmp_path / f"f{i}.toml", "robot")
    got = recent.recent()
    assert len(got) == 12 and got[0]["path"] == str(tmp_path / "f19.toml")
    monkeypatch.delenv("SCRIMMAGE_CACHE")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))    # Windows' Path.home()
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "home" / "AppData" / "Local"))   # Windows' cache_dir()
    recent.remember(b, "session")
    where = "AppData/Local/scrimmage" if sys.platform == "win32" else ".cache/scrimmage"
    assert (tmp_path / "home" / where / "recent.json").is_file()


def _example_copy(tmp_path, name: str) -> Path:
    dst = tmp_path / name
    shutil.copytree(ROOT / "examples" / "blocks" / name, dst, ignore=shutil.ignore_patterns("*-runs", "__pycache__"))
    return dst


def test_a_parts_part_toml_is_a_part_not_a_robot():
    """A part folder's part.toml ([part] and [[body]]) is a part, as its folder is: picked in Browse it opens in the
    Part tab, not as a robot config (a robot config has [[part]] entries, an array)."""
    assert classify(ROOT / "examples/blocks/ladder_climber/parts/climber/part.toml") == "import"
    assert classify(ROOT / "examples/blocks/reef/parts/grabber/part.toml") == "import"
    assert classify(ROOT / "configs" / "kitbot.toml") == "robot"
    assert classify(ROOT / "examples/blocks/ladder_climber/climber-standin.toml") == "robot"


def test_opening_a_cad_made_part_toml_opens_its_import_with_its_joints_and_loops(tmp_path, start):
    """The demo's report: an example's parts/climber/part.toml opened as a robot config, showing none of the part's
    joints and loops. It opens the CAD import that made it (import-origin.toml), every setting there."""
    ex = _example_copy(tmp_path, "ladder_climber")
    c = start()
    s, body = c.call("POST", "/api/app/open", {"path": str(ex / "parts" / "climber" / "part.toml")})
    assert s == 200, body
    st = c.get("/api/app/state")[1]
    assert st["mode"] == "part" and st["path"] == str(ex / "parts" / "climber.import.toml"), st
    part = c.get("/api/part/state")[1]
    assert len(part["loops"]) == 2 and any(b["name"] == "crank" for b in part["bodies"]), part["loops"]


def test_opening_a_plugin_made_part_toml_opens_its_part_folder(tmp_path, start):
    ex = _example_copy(tmp_path, "reef")
    c = start()
    s, body = c.call("POST", "/api/app/open", {"path": str(ex / "parts" / "grabber" / "part.toml")})
    assert s == 200, body
    st = c.get("/api/app/state")[1]
    assert st["mode"] == "part" and st["path"] == str(ex / "parts" / "grabber"), st


def test_the_part_chooser_lists_the_part_folders_in_parts(tmp_path, start):
    """A hand-made or copied part folder (no import file) shows in the Part chooser, as an import does."""
    ex = _example_copy(tmp_path, "reef")
    os.chdir(ex)
    c = start()
    files = c.get("/api/app/files?group=part")[1]["files"]
    assert str(ex / "parts" / "grabber") in [f["path"] for f in files], files


@pytest.mark.parametrize("example, test, part", [
    ("ladder_climber", "climb.test.toml", "parts/climber.import.toml"),   # a CAD-made part: its import
    ("reef", "place.test.toml", "parts/grabber"),                         # a plugin's part folder
])
def test_a_tests_part_tab_opens_the_part_its_robot_uses(tmp_path, start, example, test, part):
    """The demo: opening a test and going to Part opened the generic chooser unless the test, its stand-in and the
    import were named alike. The test's robot's first part folder ([[part]] path) is its part too."""
    ex = _example_copy(tmp_path, example)
    c = start()
    assert c.call("POST", "/api/app/open", {"path": str(ex / test)})[0] == 200
    back = c.get("/api/app/state")[1]["back"]
    assert back is not None and back["kind"] == "part" and back["path"] == str(ex / part), back


def test_a_climb_script_and_a_range_file_are_their_own_kinds_and_opening_one_says_how_to_use_it(tmp_path, start):
    """A climb script ([[step]] and a goal) isn't a scenario and a range file isn't a robot config: Browse names
    them, and opening one says what runs it instead of showing a broken scenario or robot."""
    climb = ROOT / "examples" / "climb" / "high.toml"
    rng = ROOT / "scrimmage" / "testrange" / "ranges" / "2024.toml"
    assert classify(climb) == "climb" and classify(rng) == "range"
    assert classify(ROOT / "scenarios" / "range_practice_auto.toml") == "scenario"
    c = start()
    s, b = c.call("POST", "/api/app/open", {"path": str(climb)})
    assert s == 400 and "scrimmage climb run" in b["error"], b
    s, b = c.call("POST", "/api/app/open", {"path": str(rng)})
    assert s == 400 and "scrimmage range check" in b["error"], b


def test_browse_gives_a_path_bar_the_other_files_and_places_to_jump_to(tmp_path, start, monkeypatch):
    """Browse as a folder explorer: the folders from the top down to this one (each a click away), every other file
    (shown greyed, so the folder looks as it is), and places: the working folder, home, the team folders set, the
    folders of files opened lately, and on Windows each drive."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.setattr(app_files, "_known_folder", lambda key: None)   # Windows' own answer: its own test below
    (tmp_path / "home" / "Documents").mkdir(parents=True)
    proj = tmp_path / "proj"
    (proj / "src").mkdir(parents=True)
    shutil.copy(ROOT / "configs" / "kitbot.toml", proj / "robot.toml")
    (proj / "notes.txt").write_text("x")
    c = start()
    s, b = c.get(f"/api/app/browse?dir={proj}")
    assert s == 200
    assert b["crumbs"][-1] == {"name": "proj", "path": str(proj)} and b["crumbs"][-2]["path"] == str(tmp_path)
    assert [(e["name"], e["kind"]) for e in b["entries"]] == [("src", "folder"), ("robot.toml", "robot"), ("notes.txt", "other")]
    places = {p["key"]: p["path"] for p in b["places"]}
    assert places["here"] == str(tmp_path) and places["home"] == str(tmp_path / "home")
    assert places["documents"] == str(tmp_path / "home" / "Documents") and "desktop" not in places   # only ones there
    # a typed path to a file shows its folder with that file picked out
    s, b = c.get(f"/api/app/browse?dir={proj / 'robot.toml'}")
    assert s == 200 and b["dir"] == str(proj) and b["select"] == str(proj / "robot.toml")
    # opened lately: its folder is a place
    assert c.call("POST", "/api/app/open", {"path": str(proj / "robot.toml")})[0] == 200
    b = c.get(f"/api/app/browse?dir={tmp_path}")[1]
    assert {"key": "recent", "name": "proj", "path": str(proj)} in b["places"]


def test_browse_places_follow_windows_when_it_has_moved_documents(tmp_path, start, monkeypatch):
    """OneDrive (or a school's policy) can move Documents, Desktop and Downloads out of the home folder: the places are
    where Windows says they are, and the home folder's own one only when Windows doesn't say."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    (tmp_path / "home" / "Documents").mkdir(parents=True)
    (tmp_path / "home" / "Downloads").mkdir(parents=True)
    moved = tmp_path / "home" / "OneDrive" / "Documents"
    moved.mkdir(parents=True)
    monkeypatch.setattr(app_files, "_known_folder", lambda key: moved if key == "documents" else None)
    b = start().get(f"/api/app/browse?dir={tmp_path}")[1]
    places = {p["key"]: p["path"] for p in b["places"]}
    assert places["documents"] == str(moved)
    assert places["downloads"] == str(tmp_path / "home" / "Downloads")   # Windows didn't say: the home folder's


@pytest.mark.skipif(os.name != "nt", reason="Windows' known folders")
def test_known_folders_on_windows_are_folders():
    docs = app_files._known_folder("documents")
    assert docs is not None and docs.is_absolute() and docs.is_dir()


def test_browse_takes_a_path_pasted_with_quotes(tmp_path, start):
    """Explorer's Copy as path puts quotes around the path; spaces around it are dropped too."""
    folder = tmp_path / "team code"
    folder.mkdir()
    c = start()
    for typed in (f'"{folder}"', f'  "{folder}"  ', f"  {folder}  "):
        s, b = c.get(f"/api/app/browse?dir={quote(typed)}")
        assert s == 200 and b["dir"] == str(folder), typed


@pytest.mark.skipif(os.name != "nt", reason="drive letters")
def test_browse_takes_a_bare_drive_as_its_top(tmp_path, start):
    """A bare `C:` means the top of the drive to a student (to Windows it's that drive's current folder)."""
    drive = Path(str(tmp_path)[:2])
    c = start()
    for typed in (str(drive), str(drive).lower()):
        s, b = c.get(f"/api/app/browse?dir={quote(typed)}")
        assert s == 200 and b["dir"] == str(drive) + "\\", typed


def test_browse_lists_at_most_some_other_files_and_says_how_many_more(tmp_path, start, monkeypatch):
    from scrimmage.assembler import app_files
    monkeypatch.setattr(app_files, "OTHER_MAX", 3)
    for k in range(5):
        (tmp_path / f"f{k}.txt").write_text("x")
    c = start()
    b = c.get(f"/api/app/browse?dir={tmp_path}")[1]
    assert [e["name"] for e in b["entries"] if e["kind"] == "other"] == ["f0.txt", "f1.txt", "f2.txt"] and b["more"] == 2


def test_a_new_file_goes_in_the_folder_asked_for_making_the_folders(tmp_path, start):
    """#184: the forms name a folder (and the name may start with folders); missing ones are made and reported."""
    project = tmp_path / "project"
    project.mkdir()
    c = start()
    s, body = c.call("POST", "/api/app/new", {"kind": "robot", "path": "sim/mybot", "folder": str(project), "template": "swerve"})
    assert s == 200 and body["ok"], body
    assert (project / "sim" / "mybot.toml").is_file()
    assert body["made"] == [str(Path("project") / "sim")]     # as the page shows paths: from where it started
    s, body = c.call("POST", "/api/app/new", {"kind": "scenario", "path": "drive", "folder": str(project / "sim" / "scenarios"),
                                              "robot": str(project / "sim" / "mybot.toml")})
    assert s == 200 and body["ok"], body
    assert body["made"] == [str(Path("project") / "sim" / "scenarios")]
    assert c.get("/api/scenario/state")[1]["top"]["config"] == "../mybot.toml"
    s, body = c.call("POST", "/api/app/new", {"kind": "measure", "path": "a/b/fuel", "measure": "ball"})
    assert s == 200 and body["made"] == ["a", str(Path("a") / "b")], body
    s, body = c.call("POST", "/api/app/new", {"kind": "session", "path": "kickoff", "folder": str(tmp_path / "ideas")})
    assert s == 200 and (tmp_path / "ideas" / "kickoff").is_dir() and body["made"] == ["ideas"], body
    s, body = c.call("POST", "/api/app/new", {"kind": "session", "path": "flat"})
    assert s == 200 and body["made"] == [], body


def test_a_new_file_name_that_is_only_a_folder_or_goes_through_a_file_is_refused(tmp_path, start):
    (tmp_path / "notes.txt").write_text("x")
    c = start()
    for name in ("sim/", "..", ".", "sim/.."):
        s, body = c.call("POST", "/api/app/new", {"kind": "robot", "path": name, "template": "swerve"})
        assert s == 400 and "name" in body["error"], (name, body)
    s, body = c.call("POST", "/api/app/new", {"kind": "robot", "path": "notes.txt/bot", "template": "swerve"})
    assert s == 400 and "can't make the folder" in body["error"], body
    s, body = c.call("POST", "/api/app/new", {"kind": "robot", "path": "sim/bot", "template": "hovercraft"})
    assert s == 400 and not (tmp_path / "sim").exists()       # nothing made for a refused request
    s, body = c.call("POST", "/api/app/new", {"kind": "robot", "path": "bot", "folder": 3, "template": "swerve"})
    assert s == 400, body


def test_new_folder_makes_one_folder_in_the_folder_shown(tmp_path, start):
    c = start()
    s, body = c.call("POST", "/api/app/mkdir", {"dir": str(tmp_path), "name": " sim "})
    assert s == 200 and body == {"ok": True, "path": str(tmp_path / "sim")}, body
    assert (tmp_path / "sim").is_dir()
    s, body = c.call("POST", "/api/app/mkdir", {"dir": str(tmp_path), "name": "sim"})
    assert s == 400 and "already exists" in body["error"]
    for name in ("", "  ", "a/b", "a\\b", "..", ".", None, 3):
        s, body = c.call("POST", "/api/app/mkdir", {"dir": str(tmp_path), "name": name})
        assert s == 400, (name, body)
    s, body = c.call("POST", "/api/app/mkdir", {"dir": str(tmp_path / "nope"), "name": "x"})
    assert s == 400 and not (tmp_path / "nope").exists()


def test_the_state_says_where_new_files_go(tmp_path, start):
    """The open file's folder; a new idea session goes beside an open session, not in it; nothing open: none."""
    c = start()
    st = c.get("/api/app/state")[1]
    assert st["folder"] is None and st["session_folder"] is None
    sim = tmp_path / "project" / "sim"
    sim.mkdir(parents=True)
    shutil.copy(ROOT / "configs" / "kitbot.toml", sim / "kitbot.toml")
    assert c.call("POST", "/api/app/open", {"path": str(sim / "kitbot.toml")})[0] == 200
    st = c.get("/api/app/state")[1]
    assert st["folder"] == str(sim) and st["session_folder"] == str(sim)
    session = _session(tmp_path, "bounce_bar.toml")
    assert c.call("POST", "/api/app/open", {"path": str(session)})[0] == 200
    st = c.get("/api/app/state")[1]
    assert st["folder"] == str(session) and st["session_folder"] == str(tmp_path)


def test_a_new_test_can_go_in_another_folder(tmp_path, start):
    shutil.copy(ROOT / "configs" / "kitbot.toml", tmp_path / "kitbot.toml")
    c = start()
    s, body = c.call("POST", "/api/test/new", {"robot": str(tmp_path / "kitbot.toml"), "folder": str(tmp_path / "tests")})
    assert s == 200 and body["ok"] and body["made"] == ["tests"], body
    assert (tmp_path / "tests" / "kitbot.test.toml").is_file()
    assert c.get("/api/test/state")[0] == 200
