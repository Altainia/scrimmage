"""`scrimmage bench check|run|view`."""

import contextlib
import shutil
from pathlib import Path

import numpy as np
import pytest

from scrimmage.__main__ import main

ROOT = Path(__file__).resolve().parent.parent
PINCH = ROOT / "examples" / "bench" / "pinch_car.toml"


def test_check_prints_ok_and_counts(capsys):
    main(["bench", "check", str(PINCH)])
    out = capsys.readouterr().out
    assert out.startswith("ok: pinch car")
    assert "2 wheels" in out and "1 plate" in out and "1 inlet (3 pieces)" in out and "1 outlet" in out


def test_cli_run_writes_files_and_exit_codes(tmp_path, capsys):
    out = tmp_path / "o"
    main(["bench", "run", str(PINCH), "--out", str(out)])  # returns: exit 0
    printed = capsys.readouterr().out
    assert "3 of 3 left through `shot`" in printed and "UNCALIBRATED" in printed
    names = {p.name for p in out.iterdir()}
    assert {"summary.txt", "pieces.csv", "shafts.csv", "loads.csv", "path_side.png", "pass.png",
            "pass.gif"} <= names
    assert "path_top.png" not in names  # nothing moves across y
    assert "landings.csv" not in names  # no [flight]

    bad = tmp_path / "bad.toml"
    bad.write_text(PINCH.read_text().replace("[[outlet]]", "[[outlet]]\ncolor = 'red'"))
    with pytest.raises(SystemExit) as e:
        main(["bench", "run", str(bad), "--out", str(tmp_path / "b")])
    assert e.value.code == 2
    err = capsys.readouterr().err
    assert err.startswith("scrimmage: ") and "color" in err
    with pytest.raises(SystemExit) as e:
        main(["bench", "check", str(tmp_path / "missing.toml")])
    assert e.value.code == 2 and capsys.readouterr().err.startswith("scrimmage: ")


def test_default_results_folder(tmp_path, capsys):
    f = tmp_path / "car.toml"
    shutil.copy(PINCH, f)
    main(["bench", "run", str(f)])
    assert (tmp_path / "car-results" / "summary.txt").is_file()


class FakeViewer:
    def __init__(self, syncs):
        self.left, self.synced = syncs, []
        self.cam = type("Cam", (), {"lookat": np.zeros(3)})()

    def is_running(self):
        return self.left > 0

    def sync(self):
        self.left -= 1
        self.synced.append(True)

    def lock(self):
        return contextlib.nullcontext()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_view_replays_the_run(monkeypatch, capsys):
    from scrimmage.bench import view

    fake = FakeViewer(syncs=5)
    sleeps = []
    monkeypatch.setattr(view, "_launch", lambda model, data: fake)
    monkeypatch.setattr(view.time, "sleep", sleeps.append)
    main(["bench", "view", str(PINCH), "--slow", "0.5"])
    assert len(fake.synced) == 5
    assert sleeps and all(s >= 0 for s in sleeps)
    with pytest.raises(SystemExit) as e:
        main(["bench", "view", str(PINCH), "--slow", "0"])
    assert e.value.code == 2


def test_warnings_are_house_style(tmp_path, capsys):
    """A custom ball borrowing a preset's numbers: `scrimmage: warning: ...`, not a Python UserWarning."""
    import warnings
    hooded = ROOT / "examples" / "bench" / "hooded.toml"
    text = hooded.read_text().replace('preset = "2020-power-cell"',
                                      'kind = "squishy"\nshape = "sphere"\nsize = [0.1778]\nmass = 0.14')
    f = tmp_path / "ball.toml"
    f.write_text(text)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        main(["bench", "check", str(f)])
    err = capsys.readouterr().err
    assert err.startswith("scrimmage: warning: [piece] stiffness_n and restitution not given") and err.count("\n") == 1


def test_cli_run_logs_in_the_session_and_waits_for_the_lock(tmp_path, capsys):
    import threading
    import time

    from scrimmage.bench import session
    f = tmp_path / "car.toml"
    f.write_text(PINCH.read_text().replace("count = 3", "count = 1"))
    with session.run_lock(tmp_path, {"source": "agent", "file": "other.toml"}):
        t = threading.Thread(target=lambda: main(["bench", "run", str(f)]))
        t.start()
        time.sleep(0.5)
        assert session.read_events(tmp_path) == []
    t.join()
    assert "waiting: agent is running other.toml" in capsys.readouterr().err
    (e,) = session.read_events(tmp_path)
    assert (e["kind"], e["source"], e["ok"]) == ("run", "cli", True) and (tmp_path / "car-results" / "summary.txt").exists()


def test_a_blank_idea_is_refused_with_what_to_add(tmp_path, capsys):
    """A Blank new idea (a piece and nothing else) can't check or run: the words say what to add, no traceback."""
    from scrimmage.assembler.bench_edits import new_bench_text
    f = tmp_path / "blank.toml"
    f.write_text(new_bench_text("empty", "", "", None), encoding="utf-8")
    for cmd in (["check", str(f)], ["run", str(f), "--out", str(tmp_path / "o")], ["sweep", str(f)],
                ["compare", str(PINCH), str(f)], ["compare", str(f), str(PINCH)]):
        with pytest.raises(SystemExit) as e:
            main(["bench", *cmd])
        err = capsys.readouterr().err
        assert e.value.code == 2 and err.startswith("scrimmage: ") and "nothing in it yet" in err, (cmd, err)
        assert "Traceback" not in err and "can't take the piece" not in err


def test_an_idea_with_no_inlet_checks_with_a_warning_and_refuses_to_run(tmp_path, capsys):
    """bench check still counts it (plus the warning); bench run says what to add instead of a zero-piece result."""
    import tomlkit
    from scrimmage.assembler.bench_edits import add_entry, new_bench_text
    doc = tomlkit.parse(new_bench_text("one wheel", "", "", None))
    add_entry(doc, "wheel")
    f = tmp_path / "w.toml"
    f.write_text(tomlkit.dumps(doc), encoding="utf-8")
    main(["bench", "check", str(f)])
    got = capsys.readouterr()
    assert got.out.startswith("ok: one wheel: 1 wheel, 0 inlets (0 pieces), 0 outlets")
    assert "warning: nothing comes in yet: add an inlet where the pieces come in" in got.err
    for cmd in (["run", str(f), "--out", str(tmp_path / "o")], ["view", str(f)]):
        with pytest.raises(SystemExit) as e:
            main(["bench", *cmd])
        err = capsys.readouterr().err
        assert e.value.code == 2 and "add an inlet where the pieces come in" in err, (cmd, err)


def test_every_example_still_runs_its_checks(capsys):
    """No example lacks an inlet or an outlet, so none is warned or refused by the new guidance."""
    from scrimmage.bench.problems import collect_problems
    for f in sorted((ROOT / "examples" / "bench").rglob("*.toml")):
        if f.name.endswith(".fit.toml"):
            continue
        bench, probs = collect_problems(f)
        assert bench is not None and not [p for p in probs if p.code in ("no_inlet", "no_outlet")], f


def test_a_swept_idea_with_no_inlet_checks_with_a_warning(tmp_path, capsys):
    """A [sweep] doesn't turn check's no-inlet warning into a refusal: counts, the warning, exit 0; sweep refuses."""
    import tomlkit
    from scrimmage.assembler.bench_edits import add_entry, new_bench_text
    doc = tomlkit.parse(new_bench_text("swept wheel", "", "", None))
    add_entry(doc, "wheel")
    f = tmp_path / "w.toml"
    f.write_text(tomlkit.dumps(doc) + '\n[sweep]\n"wheel.wheel1.diameter" = [0.08, 0.1]\n', encoding="utf-8")
    main(["bench", "check", str(f)])
    got = capsys.readouterr()
    assert got.out.startswith("ok: swept wheel: 1 wheel, 0 inlets (0 pieces), 0 outlets, a [sweep] of 2 combinations")
    assert "warning: nothing comes in yet: add an inlet where the pieces come in" in got.err
    with pytest.raises(SystemExit) as e:
        main(["bench", "sweep", str(f)])
    assert e.value.code == 2 and "add an inlet where the pieces come in" in capsys.readouterr().err
