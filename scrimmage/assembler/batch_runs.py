"""The Scenario tab's Run all in this folder (issue 185): every scenario file in a folder, several at once, as
`scrimmage run <folder>/*.toml` runs them (scrimmage.scenario_batch: up to jobs() at once, each in a process of its
own, the ones that must run alone after the others, one at a time), listed one line per file as each finishes.

Each file runs as the Scenario tab's Run runs it (runs.py), in a process of its own (`python -m
scrimmage.assembler.batch_runs <scenario> <run folder> <result file>`, main() below): the file as saved on disk,
snapshotted into its run folder (runs/<scenario>-<timestamp>/ beside the single Run's), report.json in American
English and report.md in the Language setting, and the page's words (to_dict(shown=True)) written to the result file
for the list. The process stops its run when its stdin closes (Stop, closing the editor, or the editor dying): the
report is then the partial one a stopped single Run keeps. A run that hasn't ended STOP_GRACE s after that is killed
with everything it started (issue 393): on POSIX each run process leads a process group of its own, and the kill
takes that group and the groups of the robot programs it started (each in a session of its own, listed in the run's
robot_process.GROUPS_DIR_ENV folder), which on macOS nothing else would end; on Windows taskkill /T takes the tree.
In its own group a run process doesn't get a terminal's Ctrl+C: the editor's own Ctrl+C stops the batch as closing
it does (Stop, then the kill after the grace), and were the editor to die first, its runs' stdin closes with it.

A batch holds the simulation lock's scenario-run place (simlock "run") from start to end: a single Run is refused
while it goes, and it is refused while a single Run goes, each with the lock's plain sentence."""

from __future__ import annotations

import copy
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Callable

from .. import i18n, scenario_batch, settings
from ..robot_process import GROUPS_DIR_ENV
from .runs import RunBusy
from .simlock import SimBusy, SimLock

STOP_GRACE = 30.0     # s a run gets to end after its stdin closes, before its process is killed
LOG_TAIL = 40         # lines of a run process's own output kept when it left no report


class BatchRuns:
    def __init__(self, on_change: Callable[[], None], runs_dir: Path, simlock: SimLock,
                 sim_mode: str | None = None):
        self._on_change = on_change
        self._runs_dir = Path(runs_dir)
        self._simlock = simlock
        self._sim_mode = sim_mode
        self._lock = threading.Lock()
        self._version = 0
        self._seq = 0
        self._batch: dict | None = None
        self._dirs: dict[str, Path] = {}     # every batch run of this session: id -> its folder
        self._thread: threading.Thread | None = None
        self._stopping = threading.Event()
        self._procs: dict[subprocess.Popen, Path] = {}    # each run process going: its robot groups folder

    # -- public ---------------------------------------------------------------------------------------------

    def start(self, folder: Path, files: list[Path], display_folder: str) -> None:
        """Run `files` (the folder's scenario files, in the list's order); RunBusy while a batch or a single Run
        is going."""
        with self._lock:
            if self._batch is not None and self._batch["running"]:
                raise RunBusy(i18n.t("a scenario run is in progress; stop it first"))
            try:
                self._simlock.acquire("run")
            except SimBusy:
                raise RunBusy(i18n.t("a scenario run is in progress; stop it first")) from None
            self._seq += 1
            self._stopping = threading.Event()
            self._batch = {"id": self._seq, "folder": str(folder), "display_folder": display_folder,
                           "running": True, "stopped": False, "jobs": scenario_batch.jobs(), "passed": 0,
                           "items": [{"path": str(p), "name": p.name, "state": "waiting", "why": None, "run": None}
                                     for p in files]}
            self._bump()
            self._thread = threading.Thread(target=self._work, name=f"batch-{self._seq}", daemon=True,
                                            args=([Path(p) for p in files], self._stopping))
            try:
                self._thread.start()
            except BaseException:
                self._batch["running"] = False
                self._simlock.release("run")
                raise
        self._on_change()

    @property
    def running(self) -> bool:
        with self._lock:
            return self._batch is not None and self._batch["running"]

    @property
    def version(self) -> int:
        with self._lock:
            return self._version

    def state(self) -> dict | None:
        with self._lock:
            return copy.deepcopy(self._batch)

    def stop(self) -> None:
        """Stop the batch: the runs going end as a stopped Run does, the ones waiting never start."""
        self._stopping.set()
        with self._lock:
            procs = list(self._procs)
        for p in procs:
            _close_stdin(p)

    def join(self, timeout: float | None = None) -> bool:
        with self._lock:
            thread = self._thread
        if thread is not None:
            thread.join(timeout)
            return not thread.is_alive()
        return True

    def kill(self) -> None:
        """Kill the run processes still going (after Stop didn't end them)."""
        with self._lock:
            procs = list(self._procs.items())
        for p, groups in procs:
            _kill(p, groups)

    def file(self, run_id: str, name: str) -> Path | None:
        with self._lock:
            out_dir = self._dirs.get(run_id)
        if out_dir is None or not name or "\x00" in name:
            return None
        p = (out_dir / name).resolve()
        if out_dir not in p.parents or not p.is_file():
            return None
        return p

    # -- worker ---------------------------------------------------------------------------------------------

    def _bump(self) -> None:  # lock held
        self._version += 1

    def _set(self, i: int, **changes) -> None:
        with self._lock:
            self._batch["items"][i].update(changes)
            self._bump()
        self._on_change()

    def _work(self, files: list[Path], stopping: threading.Event) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="scrimmage-batch-"))
        try:
            self._work_in(files, stopping, tmp)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
            with self._lock:
                b = self._batch
                for item in b["items"]:
                    if item["state"] in ("waiting", "running"):
                        item["state"] = "stopped" if stopping.is_set() else "error"
                b["running"] = False
                b["stopped"] = stopping.is_set()
                b["passed"] = sum(item["state"] == "passed" for item in b["items"])
                self._simlock.release("run")
                self._bump()
            self._on_change()

    def _work_in(self, files: list[Path], stopping: threading.Event, tmp: Path) -> None:
        # the run folders: runs/<stem>-<timestamp>, the batch's one timestamp, -2, -3, ... for one already there
        when = f"{datetime.now():%Y%m%d-%H%M%S}"
        together, alone = [], []
        for i, path in enumerate(files):
            try:
                (alone if scenario_batch.runs_alone(path, self._sim_mode) else together).append(i)
            except scenario_batch.CantRun as e:
                self._set(i, state="error", why=str(e))

        def one(i: int) -> None:
            if stopping.is_set():
                self._set(i, state="stopped")
                return
            path = files[i]
            with self._lock:
                run_id, n = f"{path.stem}-{when}", 2
                while run_id in self._dirs or (self._runs_dir / run_id).exists():
                    run_id, n = f"{path.stem}-{when}-{n}", n + 1
                out_dir = (self._runs_dir / run_id).resolve()
                self._dirs[run_id] = out_dir
            result, log = tmp / f"{run_id}.json", tmp / f"{run_id}.log"
            groups = tmp / f"{run_id}.groups"
            self._set(i, state="running")
            try:
                groups.mkdir()
                with open(log, "wb") as out:
                    p = subprocess.Popen(_command(path, out_dir, result, self._sim_mode), stdin=subprocess.PIPE,
                                         stdout=out, stderr=subprocess.STDOUT,
                                         env={**os.environ, GROUPS_DIR_ENV: str(groups)},
                                         **({} if sys.platform == "win32" else {"process_group": 0}))
            except OSError as e:
                self._set(i, state="error", why=str(e))
                return
            with self._lock:
                self._procs[p] = groups
            if stopping.is_set():      # Stop came while it started
                _close_stdin(p)
            try:
                _wait(p, stopping, groups)
            finally:
                with self._lock:
                    self._procs.pop(p, None)
            self._settle(i, run_id, out_dir, result, log)

        with ThreadPoolExecutor(max_workers=min(scenario_batch.jobs(), max(1, len(together)))) as pool:
            for _ in pool.map(one, together):
                pass
        for i in alone:
            one(i)

    def _settle(self, i: int, run_id: str, out_dir: Path, result: Path, log: Path) -> None:
        try:
            got = json.loads(result.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            got = None
        tail = _tail(log)
        if got is None:     # the process died before it wrote its result
            why = next((line for line in reversed(tail) if line.strip()), None) or i18n.t("the run ended unexpectedly")
            run = _status(run_id, out_dir, "error", None, tail, 0.0) if out_dir.is_dir() else None
            self._set(i, state="stopped" if self._stopping.is_set() else "error", why=why, run=run)
            return
        state, report = got.get("state") or "error", got.get("report")
        why = got.get("why") or (report or {}).get("error") if state == "error" else None
        run = None
        if out_dir.is_dir():
            run = _status(run_id, out_dir, state, report, got.get("console") or ([] if report else tail),
                          float(got.get("total_t") or 0.0))
        self._set(i, state=state, why=why, run=run)


def _status(run_id: str, out_dir: Path, state: str, report: dict | None, console: list, total_t: float) -> dict:
    """A run status shaped as runs.RunManager's, so the run panel shows it as a single Run's."""
    return {"id": run_id, "state": state, "step": None, "step_name": None, "t": total_t, "total_t": total_t,
            "console": console, "report": report, "out_dir": str(out_dir)}


def _command(path: Path, out_dir: Path, result: Path, sim_mode: str | None) -> list[str]:
    cmd = [sys.executable, *(["-s"] if sys.flags.no_user_site else []), "-m", "scrimmage.assembler.batch_runs",
           str(path), str(out_dir), str(result)]
    # this editor's --units / --language, if it was given them; otherwise the run reads the settings file as it does
    if settings.overridden():
        cmd += ["--units", settings.current_units()]
    if settings.language_overridden():
        cmd += ["--language", settings.current_language()]
    if sim_mode:
        cmd += ["--sim-mode", sim_mode]
    return cmd


def _wait(p: subprocess.Popen, stopping: threading.Event, groups: Path) -> None:
    """Wait for the run process; once Stop is pressed it has STOP_GRACE s to end its run, then it is killed with
    what it started (_kill)."""
    while True:
        try:
            p.wait(timeout=0.2)
            return
        except subprocess.TimeoutExpired:
            pass
        if stopping.is_set():
            _close_stdin(p)
            try:
                p.wait(timeout=STOP_GRACE)
                return
            except subprocess.TimeoutExpired:
                _kill(p, groups)
                p.wait()
                return


def _close_stdin(p: subprocess.Popen) -> None:
    try:
        if p.stdin is not None and not p.stdin.closed:
            p.stdin.close()
    except OSError:
        pass


def _kill(p: subprocess.Popen, groups: Path) -> None:
    """Kill a run process and what it started. Windows: taskkill /T takes the tree. POSIX: SIGKILL its process group
    (it leads one: process_group=0), then the groups of the robot programs it listed in `groups` as still going
    (robot_process.GROUPS_DIR_ENV: each robot program leads a session of its own, out of the run's group; on Linux it
    would die with the run anyway, PR_SET_PDEATHSIG, but on macOS nothing else ends it)."""
    if sys.platform == "win32":
        if p.poll() is None:
            from ..robot_process import kill_tree
            kill_tree(p.pid)
        return
    if p.poll() is None:    # not yet reaped, so its pid, and so its group's number, is still its own
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except OSError:
            pass
    try:
        listed = [int(f.name) for f in groups.iterdir() if f.name.isdigit()]
    except OSError:
        listed = []
    for pgid in listed:
        try:
            os.killpg(pgid, signal.SIGKILL)
        except OSError:
            pass


def _tail(log: Path) -> list[str]:
    try:
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    return lines[-LOG_TAIL:]


# -- the run process ----------------------------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    """One scenario of a batch: load it from disk, check it as `scrimmage run` does, snapshot it into its run folder,
    run it as the Scenario tab's Run does, and write {state, report, console, total_t, why} to the result file.
    Exit 0 passed, 1 failed, 2 couldn't run or stopped."""
    import argparse
    import asyncio
    import logging

    from ..config import SIM_MODES, ConfigError, build_world, load_config
    from ..scenario import ScenarioError, validate
    from ..scenario_runner import run_scenario
    from .runs import finish_status, make_run_folder, snapshot

    ap = argparse.ArgumentParser(prog="python -m scrimmage.assembler.batch_runs")
    ap.add_argument("scenario", type=Path)
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("result", type=Path)
    ap.add_argument("--units")
    ap.add_argument("--language")
    ap.add_argument("--sim-mode", choices=SIM_MODES)
    args = ap.parse_args(argv)
    if args.units:
        settings.set_override(args.units)
    if args.language:
        settings.set_language_override(args.language)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        datefmt="%H:%M:%S")
    cancel = threading.Event()

    def watch_stdin() -> None:      # closed: Stop, the editor closing, or the editor gone
        try:
            sys.stdin.buffer.read()
        except (OSError, ValueError):
            pass
        cancel.set()
    threading.Thread(target=watch_stdin, name="stdin", daemon=True).start()

    def write(res: dict) -> None:
        tmp = args.result.with_suffix(".tmp")
        tmp.write_text(json.dumps(res, default=str), encoding="utf-8")
        tmp.replace(args.result)

    path = args.scenario.resolve()
    try:     # the loader's and validator's words in the Language setting, as the Scenario tab shows them
        text = path.read_text(encoding="utf-8")
        snapshot_text, scenario = snapshot(path, text)
        config = load_config(scenario.config_path)
        validate(scenario, build_world(config))
        make_run_folder(args.out_dir.parent, args.out_dir, snapshot_text)
    except OSError as e:
        write({"state": "error", "why": i18n.t("can't read {path}: {why}", path=path.name, why=e.strerror or e),
               "report": None, "console": []})
        return 2
    except (ScenarioError, ConfigError, ValueError) as e:
        write({"state": "error", "why": str(e), "report": None, "console": []})
        return 2
    with i18n.machine():     # as runs.RunManager._work: report.json American English, report.md in the Language
        total_t = sum(s.duration for s in scenario.steps)
        status = {"state": "running", "report": None, "console": [], "total_t": total_t, "why": None}
        report, error = None, None
        try:
            report = asyncio.run(run_scenario(scenario, args.out_dir, cancel=cancel))
        except BaseException as e:  # noqa: BLE001 - the result must always be written
            error = str(e) or type(e).__name__
        finish_status(status, report, error)
        if status["state"] == "error" and status["report"] is None:
            status["why"] = error
    write(status)
    return {"passed": 0, "failed": 1}.get(status["state"], 2)


if __name__ == "__main__":
    sys.exit(main())
