"""`scrimmage run` with several scenarios runs them at once (issue 204): -j at a time, each in a process of its own,
each robot program on a NetworkTables address of its own (scrimmage.simslots); each one's output whole, the summary
and exit code as one after another."""

import csv
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from scrimmage import simslots

ROOT = Path(__file__).resolve().parents[1]


def cli(*args, timeout=600):
    return subprocess.run([sys.executable, "-m", "scrimmage", *map(str, args)], cwd=ROOT, capture_output=True,
                          text=True, timeout=timeout)


def _short_auto(tmp_path: Path) -> Path:
    """kitbot_auto stopped 1 s into its auto, partway along the first leg: its robot's odometry ends elsewhere."""
    text = (ROOT / "scenarios" / "kitbot_auto.toml").read_text(encoding="utf-8")
    text = text.replace('config = "../configs/kitbot.toml"', f'config = "{(ROOT / "configs" / "kitbot.toml").as_posix()}"')
    text = text.replace("duration = 9.0", "duration = 1.0")
    text = re.sub(r"  \[\[step\.check\]\]\n  pose = .*\n", "", text)
    text = text.replace('  [[step.check]]\n  console = { contains = "step 3: stop" }\n', "")
    p = tmp_path / "short_auto.toml"
    p.write_text(text, encoding="utf-8")
    return p


def _last_odometry(out: Path) -> tuple[float, float]:
    rows = list(csv.DictReader(open(out / "run.csv", encoding="utf-8")))
    return float(rows[-1]["odo_x"]), float(rows[-1]["odo_y"])


def test_several_scenarios_run_at_once_each_reading_its_own_robot(tmp_path):
    pytest.importorskip("wpilib")
    pytest.importorskip("scrimmage_lockstep")
    if simslots.one_address():
        pytest.skip("this computer has one loopback address (macOS): one at a time")
    full, short, out = ROOT / "scenarios" / "kitbot_auto.toml", _short_auto(tmp_path), tmp_path / "out"
    r = cli("run", full, short, "-j", "2", "--out", out)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    # at once: the second took the next address while the first held its own (one after another, both would have
    # had the first)
    hosts = [re.findall(r"scrimmage: NetworkTables serves on (127\.0\.0\.\d+)",
                        (out / name / "robot.log").read_text(encoding="utf-8", errors="replace"))
             for name in ("kitbot_auto", "short_auto")]
    assert all(hosts) and hosts[0][0] != hosts[1][0], hosts
    # each read its own robot's odometry over NetworkTables: 2 m ahead and 1 m left, or not yet turned
    x, y = _last_odometry(out / "kitbot_auto")
    assert x == pytest.approx(4.27, abs=0.3) and y == pytest.approx(-1.0, abs=0.3), (x, y)
    x, y = _last_odometry(out / "short_auto")
    assert abs(y) < 0.2, (x, y)
    # each one's lines whole: its summary, then its report line, then a blank line; the summary in the files' order
    blocks = r.stdout.strip().split("\n\n")
    assert len(blocks) == 3, r.stdout
    for block in blocks[:2]:
        lines = block.splitlines()
        assert lines[0].startswith("PASS ") and lines[-1].startswith("report: ") and \
            sum(line.startswith("report: ") for line in lines) == 1, block
    assert {Path(b.splitlines()[-1].split("report: ")[1]).parent.name for b in blocks[:2]} == {"kitbot_auto",
                                                                                              "short_auto"}
    assert blocks[2].splitlines() == ["2 of 2 scenarios passed", f"  PASS   {full}", f"  PASS   {short}"]
    assert all(json.loads((out / n / "report.json").read_text(encoding="utf-8"))["passed"]
               for n in ("kitbot_auto", "short_auto"))


def test_a_run_in_parallel_is_the_same_as_one_after_another(tmp_path):
    """Each run is as deterministic at once as alone: lockstep, so the other runs' load changes nothing."""
    pytest.importorskip("wpilib")
    pytest.importorskip("scrimmage_lockstep")
    if simslots.one_address():
        pytest.skip("this computer has one loopback address (macOS): one at a time")
    full = ROOT / "scenarios" / "kitbot_auto.toml"
    r = cli("run", full, full, "-j", "2", "--out", tmp_path / "par")
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    r = cli("run", full, "--out", tmp_path / "alone")
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    alone = _physics(tmp_path / "alone" / "run.csv")
    assert len(alone) > 100
    assert _physics(tmp_path / "par" / "kitbot_auto" / "run.csv") == alone
    assert _physics(tmp_path / "par" / "kitbot_auto-2" / "run.csv") == alone


def _physics(path: Path) -> list[list[str]]:
    """run.csv without the odometry the robot sends over NetworkTables, which arrives on NT's wall-clock timer
    (nt_reader), alone or not."""
    rows = list(csv.reader(open(path, encoding="utf-8")))
    keep = [i for i, name in enumerate(rows[0]) if not name.startswith("odo_")]
    return [[row[i] for i in keep] for row in rows]


def test_which_scenarios_run_by_themselves(tmp_path):
    """Phoenix 6 devices (they run in real time, and alone) and a robot without lockstep wait for the others."""
    from scrimmage.__main__ import _runs_alone, default_jobs
    assert default_jobs() >= 1
    assert _runs_alone(ROOT / "scenarios" / "kitbot_auto.toml", None) is False
    assert _runs_alone(ROOT / "scenarios" / "fastmode_auto_phoenix.toml", None) is True
    assert _runs_alone(ROOT / "scenarios" / "fastmode_auto_phoenix.toml", "fast") is False
    no_lockstep = tmp_path / "rt.toml"
    cfg = tmp_path / "kitbot_rt.toml"
    cfg.write_text((ROOT / "configs" / "kitbot.toml").read_text(encoding="utf-8")
                   .replace(', "--scrimmage-lockstep"]', "]")
                   .replace('"../', f'"{(ROOT).as_posix()}/'), encoding="utf-8")
    no_lockstep.write_text(f'config = "{cfg.as_posix()}"\n[[step]]\nmode = "disabled"\nduration = 1.0\n')
    assert _runs_alone(no_lockstep, None) is True


def test_j_must_be_a_whole_number_of_at_least_one(tmp_path):
    r = cli("run", ROOT / "scenarios" / "kitbot_auto.toml", ROOT / "scenarios" / "kitbot_auto.toml", "-j", "0",
            timeout=60)
    assert r.returncode == 2 and "must be at least 1" in r.stderr
