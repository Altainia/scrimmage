"""The Bench tab's page jobs (`BenchJobs`): the runs, sweeps, compares and galleries the page asks for, queued on one
worker thread per App. Each job holds the App's SimLock (beside a drive session, a scenario run or a test run) and the session folder's run lock and is logged in the
session log like a CLI or agent run, so the open idea session (bench_session.py) picks up its result. server.py
imports BenchJobs from here.
"""

from __future__ import annotations

import contextlib
import dataclasses
import json
import logging
import math
import os
import shutil
import threading
import time
from collections.abc import Callable
from pathlib import Path

from .. import i18n
from ..checks import shown
from ..bench import run as bench_run
from ..bench import session
from ..bench.build import empty_words
from ..bench.fields import key_kind
from ..bench.spec import BenchError, _check_path
from .bench_results import RESULT_SUFFIXES
from .bench_session import _DATED, KEEP_RESULTS, POLL_SECONDS, BenchSession, SessionError, _Idea, _refused
from .simlock import SimBusy, SimLock


KEEP_JOBS = 10
LABEL_LENGTH = 80   # the longest name a kept run takes


def _dated_key(name: str) -> tuple:
    """A dated folder's name in time order: its date and time, then the number a second one in that second has."""
    m = _DATED.fullmatch(name)
    return (m.group(1), int(m.group(2) or 1)) if m else (name, 0)


def _dated_folder(parent: Path) -> Path:
    """A new folder of its own in `parent` for one page sweep or compare, named by the local date and time
    (`20261228-101500`, then `-2`, `-3` for more in the same second), made now so a job queued in the same second
    can't take it too."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    parent.mkdir(parents=True, exist_ok=True)
    for n in range(1, 1000):
        out = parent / (stamp if n == 1 else f"{stamp}-{n}")
        try:
            out.mkdir()
        except FileExistsError:
            continue
        return out
    raise OSError(i18n.t("no free results folder in {folder}", folder=parent))


def _prune(parent: Path, keep: int = KEEP_RESULTS) -> None:
    """Delete the oldest dated folders in `parent` past the newest `keep` (the strip keeps no more cards than that).
    Only the folders _dated_folder names are deleted: a sweep written straight into `parent` (before dated folders)
    and anything else there stay."""
    try:
        dated = sorted((p for p in parent.iterdir() if p.is_dir() and not p.is_symlink() and _DATED.fullmatch(p.name)),
                       key=lambda p: _dated_key(p.name))
    except OSError:
        return
    for old in dated[:-keep] if len(dated) > keep else []:
        shutil.rmtree(old, ignore_errors=True)


class _Stopped(Exception):
    """The editor is closing: a queued job doesn't start."""


def _plain(e: BaseException) -> str:
    return str(e) or type(e).__name__


class BenchJobs:
    """The Bench tab's runs, sweeps, compares and galleries: one worker thread per App, jobs in order. Each job holds
    the App's SimLock and the session folder's run lock (`session.recorded`, source "page", so it is logged like a CLI
    or agent run and reaches the ideas' `latest` or the session's `result`); while another process holds the run lock
    the job stays queued."""

    def __init__(self, simlock: SimLock, current: Callable[[], BenchSession | None]):
        self._simlock = simlock
        self._current = current          # the App's open session (its log is re-read when a job finishes)
        self._cond = threading.Condition()
        self.version = 0
        self._jobs: list[dict] = []      # newest first, the last KEEP_JOBS
        self._queue: list[tuple[dict, Path, list[Path], Path, Callable[[], str | None]]] = []
        self._seq = 0
        self._busy = False               # a job is queued or running
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # -- the page's requests -----------------------------------------------------------------------------
    @staticmethod
    def _runnable(s: BenchSession, file) -> tuple[_Idea, list[dict]]:
        """The idea and its errors as a refusal's errors ([] when it can run)."""
        idea = s._need(file)
        if idea.lang != i18n.current_language():
            idea.reword()
        errs = [{"field": p["key"] or "status", "message": p["message"]} for p in idea.problems
                if p["level"] == "error" or p.get("code") == "no_inlet"]   # no inlet: a warning, but nothing to run
        if idea.empty:   # not a listed problem, but nothing to run: say what to add
            errs.append({"field": "status", "message": empty_words()})
        if not errs and idea.doc.read_only_reason is not None:
            errs = [{"field": "status", "message": idea.doc.read_only_reason}]
        return idea, errs

    def submit(self, s: BenchSession, kind: str, body: dict) -> tuple[int, dict]:
        """Queue a page job on session `s`: {ok: true, id}, or 200 {ok: false, errors} when it can't run. The ideas
        are checked as they are on disk now: the session's poll may have last read a file in the middle of a save
        (emptied, not yet written), and a job asked for right after the save would be refused for that."""
        s.sync()
        with s._lock:
            s._check_open()
            folder = s.folder
            if kind == "run":
                idea, errs = self._runnable(s, body.get("file"))
                if errs:
                    return 200, {"ok": False, "errors": errs}
                path = idea.doc.path
                files, out = [path], folder / f"{path.stem}-results"
                work = lambda: _run_job(path, out)   # noqa: E731
            elif kind == "sweep":
                idea, errs = self._runnable(s, body.get("file"))
                key, values = body.get("key"), body.get("values")
                if not isinstance(key, str) or not key:
                    errs.append({"field": "key",
                                 "message": i18n.t("key must be a dotted key, e.g. wheel.top.diameter")})
                else:
                    try:
                        _check_path(s._merged(idea, idea.raw), key)
                    except BenchError as e:
                        errs.append({"field": "key", "message": str(e)})
                if not isinstance(values, list) or not values:
                    errs.append({"field": "values", "message": i18n.t("values must be a non-empty list")})
                old = None
                if "replaces" in body:   # a redo: this sweep takes a kept sweep of the idea's place
                    old = s.kept_result(body.get("replaces"))
                    if old is None or old.get("kind") != "sweep" or not old.get("files") \
                            or Path(old["files"][0]) != idea.doc.path.resolve():
                        errs.append({"field": "replaces",
                                     "message": i18n.t("that sweep of {idea} is no longer kept", idea=idea.file)})
                if errs:
                    return 200, {"ok": False, "errors": errs}
                path = idea.doc.path
                # each sweep its own folder, so the strip's older sweep cards keep their numbers
                files, out = [path], _dated_folder(folder / f"{path.stem}-sweep")
                work = _redo_work(s, path, {key: list(values)}, out, old)
            elif kind == "fit":
                idea, errs = self._runnable(s, body.get("file"))
                args, more = _fit_args(idea, body)
                errs += more
                if errs:
                    return 200, {"ok": False, "errors": errs}
                path = idea.doc.path
                from ..bench.fit import default_out
                files, out = [path], default_out(path)
                work = lambda: _fit_job(path, out, **args)   # noqa: E731
            elif kind == "compare":
                names, ids = body.get("files"), body.get("kept", [])
                if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
                    return _refused("files", i18n.t("compare needs two or more different ideas"))
                if not isinstance(ids, list) or not all(_whole(x) for x in ids):
                    return _refused("kept", i18n.t("kept must be a list of kept runs' ids"))
                ids = list(dict.fromkeys(ids))
                if len(set(names)) + len(ids) < 2:
                    return _refused("files", i18n.t("compare needs two or more different ideas"))
                kept = []
                for rid in ids:   # a kept run's stored numbers, beside the ideas that run: nothing is run for it
                    e = s.kept_result(rid)
                    if e is None or e.get("kind") != "keep":
                        return _refused("kept", i18n.t("that kept run is no longer kept"))
                    kept.append(self._kept_entry(s, e))
                errs, files = [], []
                for name in dict.fromkeys(names):
                    idea, bad = self._runnable(s, name)
                    errs += [{**e, "message": i18n.t("{file}: {why}", file=idea.file, why=e["message"])} for e in bad]
                    files.append(idea.doc.path)
                if errs:
                    return 200, {"ok": False, "errors": errs}
                out = _dated_folder(folder / "compare-results")
                work = lambda: _kept(lambda: _compare_job(files, out, kept), out)   # noqa: E731
            elif kind == "gallery":
                files, out = [folder], folder / "gallery.html"
                work = lambda: _gallery_job(folder, out)   # noqa: E731
            else:
                raise SessionError(404, f"no bench job {kind!r}")
        with self._cond:
            if s._closed:   # an open replaced the session after the checks above (see gate())
                raise SessionError(409, i18n.t("the idea session was closed"))
            if self._stop.is_set():
                raise SessionError(409, i18n.t("the editor is closing"))
            self._seq += 1
            job = {"id": f"{kind}-{self._seq}", "kind": kind, "files": [f.name for f in files] if kind != "gallery"
                   else [], "state": "queued", "error": None, "out": str(out)}
            self._jobs.insert(0, job)
            del self._jobs[KEEP_JOBS:]
            self._queue.append((job, folder, files, out, work))
            self._busy = True
            self._bump()
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._work, daemon=True, name="bench-jobs")
                self._thread.start()
        return 200, {"ok": True, "id": job["id"]}

    @staticmethod
    def _kept_entry(s: BenchSession, e: dict) -> dict:
        """A kept run as a compare takes it (s._lock held): its id, idea file and name (the idea's name now, else the
        file's stem), the name it was kept under, when it ran, and its folder."""
        path = Path(e["files"][0]) if e.get("files") else Path(e["out"]).parent
        file = path.name
        idea = s.ideas.get(file) if path.parent == s.folder else None
        name = (idea.raw.get("bench", {}).get("name") if idea is not None else None) or path.stem.removesuffix("-kept")
        return {"id": e["seq"], "file": file, "name": str(name), "label": e.get("label") or "", "ran": e.get("ran"),
                "out": e["out"]}

    def keep_run(self, s: BenchSession, body: dict) -> tuple[int, dict]:
        """POST /api/bench/keep_run {file, run, name?}: copy the idea's latest run (`run`, the one the page shows) into
        a new dated folder in `<idea>-kept/` and list it (a "keep" event in the session log). A run already kept is
        left as it is ({already: true}). Refused when `run` is no longer the latest or didn't finish; 409 while anyone
        holds the run lock (the results folder may be half written)."""
        name = body.get("name") or ""
        if not isinstance(name, str) or len(name.strip()) > LABEL_LENGTH:
            return _refused("name", i18n.t("a name of at most {most} characters", most=LABEL_LENGTH))

        def busy(_holder):
            raise SessionError(409, i18n.t("a bench run is in progress; wait for it to finish"))
        with s._lock:
            s._need(body.get("file"))
        try:
            with session.run_lock(s.folder, {"source": "page", "file": body["file"]}, busy):
                s.sync()
                with s._lock:
                    idea = s._need(body.get("file"))
                    run = s._latest.get(idea.file)
                    if run is None:
                        return _refused("status", i18n.t("there is no finished run to keep"))
                    if run.get("seq") != body.get("run"):
                        return _refused("status", i18n.t("this idea ran again since: look at the new run, then keep it"))
                    if s.kept_run(run) is not None:
                        return 200, {"ok": True, "already": True}
                    src = s.keepable(run)
                    if src is None:
                        return _refused("status", i18n.t("there is no finished run to keep"))
                    path = idea.doc.path
                    out = _dated_folder(s.folder / f"{path.stem}-kept")
                    try:
                        _copy_results(src, out)
                        session.log_event(s.folder, "keep", [path], out, "page", True, extra={
                            "label": name.strip(), "run": run["seq"], "ran": run.get("t"), "ran_by": run.get("source")})
                    except OSError:
                        shutil.rmtree(out, ignore_errors=True)
                        raise
        except OSError as e:
            return _refused("status", i18n.t("can't keep the run: {why}", why=e))
        s.sync()
        return 200, {"ok": True, "already": False}

    def remove(self, s: BenchSession, body: dict) -> tuple[int, dict]:
        """POST /api/bench/remove_result {id}: take a kept sweep, compare or run off the list (a "remove" event in the
        session log), deleting its folder when the page made it for it alone (own_folder). Only an id of a kept
        result is taken: 404 for anything else, nothing deleted; 409 while a job is queued or running."""
        with self._cond:
            if self._busy:
                raise SessionError(409, i18n.t("a bench run is in progress; wait for it to finish"))
            with s._lock:
                s._check_open()
                e = s.kept_result(body.get("id"))
                if e is None:
                    raise SessionError(404, i18n.t("that result is no longer kept"))
                out, own = e["out"], s.own_folder(e["out"])
                if own:
                    shutil.rmtree(out, ignore_errors=True)
                session.log_event(s.folder, "remove", [Path(f) for f in e.get("files") or []], Path(out), "page", True)
        s.sync()
        return 200, {"ok": True, "deleted": own}

    @contextlib.contextmanager
    def gate(self):
        """Hold off submits while an open replaces the session: 409 when a job is queued or running, else the body
        runs with no job able to queue (a submit then finds its session closed)."""
        with self._cond:
            if self._busy:
                raise SessionError(409, "a bench run is in progress; wait for it to finish")
            yield

    @property
    def active(self) -> bool:
        """A job of this App is queued or running."""
        with self._cond:
            return self._busy

    def jobs(self) -> dict:
        with self._cond:
            return {"version": self.version, "jobs": [dict(j) for j in self._jobs]}

    def wait_jobs(self, since: int | None) -> dict:
        end = time.monotonic() + POLL_SECONDS
        with self._cond:
            while since is not None and self.version == since and not self._stop.is_set() \
                    and time.monotonic() < end:
                self._cond.wait(1.0)
            return self.jobs()

    def clear(self) -> None:
        """Forget the finished jobs (another session was opened); the version keeps counting up."""
        with self._cond:
            self._jobs = [j for j in self._jobs if j["state"] in ("queued", "running")]
            self._bump()

    def stop(self, timeout: float = 30.0) -> None:
        """Stop the worker: queued jobs don't start; a running one is waited for up to `timeout` seconds. Never call
        it holding a lock the worker may need. The worker resets itself when it exits (also after a timed-out
        stop), so the next submit starts a new one."""
        with self._cond:
            thread = self._thread
            if thread is None:
                return
            self._stop.set()
            self._cond.notify_all()
        if thread is not threading.current_thread():
            thread.join(timeout)

    def _exit(self) -> None:
        """The worker is leaving on a stop (self._cond held): drop the queue and let a new worker start."""
        for job, *_ in self._queue:
            job.update(state="failed", error="the editor closed before it ran")
        self._queue.clear()
        if self._thread is threading.current_thread():
            self._thread = None
            self._stop.clear()
        self._busy = False
        self._bump()

    # -- the worker ------------------------------------------------------------------------------------
    def _bump(self) -> None:   # self._cond held
        self.version += 1
        self._cond.notify_all()

    def _set(self, job: dict, finished: bool = False, **kw) -> None:
        with self._cond:
            job.update(kw)
            if finished:   # the final state and "not busy" together: open isn't refused once the page sees it
                self._busy = bool(self._queue)
            self._bump()

    def _wait(self, ready: Callable[[], bool]) -> None:
        while not ready():
            if self._stop.wait(0.1):
                raise _Stopped()

    def _take_simlock(self) -> bool:
        try:
            self._simlock.acquire("bench")
        except SimBusy:   # never: one bench job at a time, and a bench job runs beside anything
            return False
        return True

    def _work(self) -> None:
        while True:
            with self._cond:
                while not self._queue and not self._stop.is_set():
                    self._cond.wait()
                if self._stop.is_set() or not self._queue:
                    self._exit()
                    return
                job, folder, files, out, work = self._queue.pop(0)
            try:
                self._execute(job, folder, files, out, work)
                self._sync(folder)   # latest shows the run before the job shows as done
                self._set(job, finished=True, state="done", error=None)
            except _Stopped:
                self._set(job, finished=True, state="failed", error="the editor closed before it ran")
            except BaseException as e:  # noqa: BLE001 - a job must never stay "queued" or "running"
                self._sync(folder)
                self._set(job, finished=True, state="failed", error=_plain(e))
            finally:
                with self._cond:   # a safety net: the job is settled and busy matches the queue
                    if job["state"] in ("queued", "running"):
                        job.update(state="failed", error="the job stopped unexpectedly")
                    self._busy = bool(self._queue)
                    self._bump()

    def _execute(self, job: dict, folder: Path, files: list[Path], out: Path, work) -> None:
        def free() -> bool:   # another process (the agent, the CLI) holds the folder's run lock: stay queued
            try:
                return session.lock_holder(folder) is None
            except OSError:
                return True   # an unwritable folder: recorded() runs it unshared
        self._wait(self._take_simlock)
        try:
            self._wait(free)
            try:
                with session.recorded(folder, job["kind"], files, out, "page"):
                    self._set(job, state="running")
                    work()
            except BaseException:
                failed = getattr(work, "on_fail", None)   # a redo: nothing of the failed run is kept
                if failed is not None:
                    failed()
                raise
        finally:
            self._simlock.release("bench")

    def _sync(self, folder: Path) -> None:
        """Re-read the open session's log now, so a finished job's `latest` or `result` is in the state as the job
        ends."""
        s = self._current()
        if s is not None and s.folder == folder:
            try:
                s.sync()
            except Exception:
                logging.getLogger("scrimmage.assembler").exception("bench session sync after a job")


def _redo_work(s: BenchSession, path: Path, sweep: dict, out: Path, old: dict | None) -> Callable[[], None]:
    """A page sweep's work. With `old` (a redo), once the new run is done the old sweep is taken off the list (its
    own folder deleted) before the new one is logged, so the count never passes the ten; `on_fail` (run by
    BenchJobs._execute after a failed or stopped run is logged) takes the failed run off and deletes its folder, and
    the old one stays."""
    def work():
        def job():
            _sweep_job(path, sweep, out)
            if old is not None:
                if s.own_folder(old["out"]):
                    shutil.rmtree(old["out"], ignore_errors=True)
                session.log_event(s.folder, "remove", [path], Path(old["out"]), "page", True)
        _kept(job, out)
    if old is not None:
        def on_fail():
            shutil.rmtree(out, ignore_errors=True)
            session.log_event(s.folder, "remove", [path], out, "page", True)
        work.on_fail = on_fail
    return work


def _kept(job: Callable[[], None], out: Path) -> None:
    """Run a sweep or compare into its dated folder `out`, then (whether it worked or not) drop the oldest of its
    neighbors past KEEP_RESULTS."""
    try:
        job()
    finally:
        _prune(out.parent)


def _copy_results(src: Path, out: Path) -> None:
    """A results folder's own files (not its subfolders or links) into `out`."""
    for p in src.iterdir():
        if p.suffix.lower() in (*RESULT_SUFFIXES, ".json") and p.is_file() and not p.is_symlink():
            shutil.copy2(p, out / p.name)


def _run_job(path: Path, out: Path) -> None:
    """`bench run`: the results and pictures in `out`. A failed energy check is in the results (summary.txt and the
    first headline), so `latest.energy_failed` reads it the same for every source; the job is done."""
    from ..bench.pictures import PICTURE_TRACE_HZ, write_pictures
    from ..bench.report import write_results
    from ..bench.spec import load_bench
    from ..render import RenderUnavailable
    result = bench_run.run_bench(load_bench(path), trace_hz=PICTURE_TRACE_HZ)
    out = write_results(result, out)
    try:
        write_pictures(result, out)
    except RenderUnavailable as e:
        logging.getLogger("scrimmage.assembler").warning("no pictures: %s", e)


def _sweep_job(path: Path, sweep: dict, out: Path) -> None:
    """`bench sweep` with the page's one key and values in place of the file's [sweep]: results.csv and a chart."""
    from ..bench import compare
    from ..launcher import report
    from ..bench.report import bench_estimates
    bench, benches = compare.sweep_benches(path, sweep)
    rows = compare.rows([(c, bench_run.run_bench(b)) for c, b in benches])
    out.mkdir(parents=True, exist_ok=True)
    report.write_csv(rows, out / "results.csv", compare.BENCH_METRICS)
    report.write_charts(rows, compare.default_charts(list(sweep)), out, None, compare.BENCH_METRICS,
                        compare.CHART_KINDS, footer=bench_estimates(bench), shown=compare.SHOWN, swept=key_kind)


def _whole(x) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


def _number(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


MAX_FIT_VALUES = 12   # speeds, and hood angles, in a fit the page asks for (each point is a whole Bench run)


def _fit_args(idea, body: dict) -> tuple[dict, list[dict]]:
    """The page's fit request as make_fit's arguments, and its errors as a refusal's ([] when it can run): the idea
    must be one that can be fitted (fit_options), the speeds a list of rps above 0, the hood one of its curves."""
    errs: list[dict] = []
    opts = BenchSession._fit_of(idea)
    if not opts["ok"]:
        return {}, [{"field": "file", "message": opts["why"]}]
    speeds, shaft, hood, pieces = body.get("speeds"), body.get("shaft"), body.get("hood"), body.get("pieces")
    if speeds is not None and not (isinstance(speeds, list) and speeds and all(_number(x) and x > 0 for x in speeds)):
        errs.append({"field": "speeds", "message": i18n.t("speeds must be a list of wheel speeds above 0 rps")})
    elif speeds is not None and len(set(speeds)) < len(speeds):
        errs.append({"field": "speeds", "message": i18n.t("each wheel speed once: a fit is run once at each")})
    elif speeds is not None and len(speeds) > MAX_FIT_VALUES:
        errs.append({"field": "speeds", "message": i18n.t("at most {most} wheel speeds: each is a whole Bench run",
                                                          most=MAX_FIT_VALUES)})
    names = [sh["name"] for sh in opts["shafts"]]
    if shaft is not None and shaft not in names:
        errs.append({"field": "shaft", "message": i18n.t("the shaft must be one of {names}", names=", ".join(names))})
    elif shaft is None and len(names) > 1:
        errs.append({"field": "shaft", "message": i18n.t("pick the shaft the robot's shooter motor drives: {names}",
                                                         names=", ".join(names))})
    if hood is not None:
        curves = [c["name"] for c in opts["curves"]]
        angles = hood.get("angles") if isinstance(hood, dict) else None
        if not isinstance(hood, dict) or hood.get("curve") not in curves:
            errs.append({"field": "hood", "message": i18n.t("the hood must be one of the idea's curves: {curves}",
                                                            curves=", ".join(curves) or "-")})
        elif not (isinstance(angles, list) and angles and all(_number(a) for a in angles)):
            errs.append({"field": "hood", "message": i18n.t("the hood's angles must be a list of degrees")})
        elif len(set(angles)) < len(angles):
            errs.append({"field": "hood", "message": i18n.t("each hood angle once: a fit is run once at each")})
        elif len(angles) > MAX_FIT_VALUES:
            errs.append({"field": "hood", "message": i18n.t("at most {most} hood angles: each is a whole Bench run "
                                                            "at every speed", most=MAX_FIT_VALUES)})
        else:
            hood = (hood["curve"], [float(a) for a in angles])
    if pieces is not None and not (isinstance(pieces, int) and not isinstance(pieces, bool) and pieces >= 1):
        errs.append({"field": "pieces", "message": i18n.t("pieces must be a whole number, 1 or more")})
    return {"shaft": shaft, "speeds": [float(x) for x in speeds] if isinstance(speeds, list) else None,
            "hood": hood if isinstance(hood, tuple) else None, "pieces": pieces}, errs


def _fit_job(path: Path, out: Path, **args) -> None:
    """`bench fit`: the idea at each point, the fit file written to `out`."""
    from ..bench.fit import make_fit
    from ..bench.fitfile import write_fit
    write_fit(make_fit(path, out=out, **args), out)


def fit_view(s: BenchSession, file) -> dict:
    """GET /api/bench/fit: the idea's fit (its default file, <stem>.fit.toml), for the dialog's chart and the line
    to copy into a robot config, and what the idea file says of it (stale: changed or gone since, else None); 404
    when there is none. NaN values are null."""
    from ..bench.fit import default_out
    from ..bench.fitfile import FitError, load_fit
    from ..testrange.fitted import idea_warnings
    with s._lock:
        idea = s._need(file)
        path = default_out(idea.doc.path)
        folder = s.folder
    if not path.is_file():
        raise SessionError(404, i18n.t("{idea} has no fit yet", idea=idea.file))
    try:
        fit = load_fit(path)
    except FitError as e:
        raise SessionError(409, str(e)) from None
    clean = lambda v: None if isinstance(v, float) and not math.isfinite(v) else v   # noqa: E731
    rel = Path(os.path.relpath(path, folder)).as_posix()
    hood = fit.hood_range
    return {"points": [{k: clean(v) for k, v in dataclasses.asdict(p).items()} for p in fit.points],
            "rps_range": list(fit.rps_range), "hood_range": list(hood) if hood is not None else None,
            "path": str(path), "file": rel, "line": f'fit = "{rel}"',
            "stale": shown(next(iter(idea_warnings(fit, path.name)), None)),   # the idea changed (or is gone) since
            "note": i18n.t("The path is from the idea session's folder: in a robot config's {shooter_table}, make it "
                           "the path from the robot config to {file}.", file=rel, shooter_table="[shooter]")}


def fit_robots(s: BenchSession, file) -> dict:
    """GET /api/bench/fit_robots: Use on a robot…'s choices for the idea's fit (#188): {fit: the fit's absolute path,
    robots: [{path, display_path, ok, why}]}, the robots Put on a robot… offers (BenchSession.robot_files), each with
    whether the Robot tab's Launcher source Bench fit would take this fit (shooter_edits.fit_refusal: a ball [shooter]
    the fit can shoot from; why, the plain sentence, when not). 404 when the idea has no fit. Nothing is written."""
    from ..bench.fit import default_out
    from .shooter_edits import fit_refusal
    with s._lock:
        path = default_out(s._need(file).doc.path).resolve()
    if not path.is_file():
        raise SessionError(404, i18n.t("{idea} has no fit yet", idea=file))
    robots = []
    for r in s.robot_files():
        why = fit_refusal(Path(r["path"]), path)
        robots.append({**r, "ok": why is None, "why": why})
    return {"fit": str(path), "robots": robots}


def _compare_job(files: list[Path], out: Path, kept: list[dict] | None = None) -> None:
    """`bench compare`: compare.csv and compare.png, the first idea's piece, each idea's own feed. Each of `kept`
    (BenchJobs._kept_entry) is a row after the ideas' from its stored numbers, nothing run for it (an empty cell for
    a number it doesn't store); compare.json marks those rows (COMPARE_MARKS). The picture draws every row, in the
    table's order: a kept run's from the side path picture it stored (#390)."""
    from PIL import Image

    from ..bench import compare, gallery
    from ..bench.pictures import PICTURE_TRACE_HZ
    from ..launcher import report
    from .bench_results import COMPARE_MARKS, _numbers
    kept = kept or []
    results = [bench_run.run_bench(b, trace_hz=PICTURE_TRACE_HZ) for b in compare.compare_set(files, least=1)] \
        if files else []
    rows = compare.rows([({"idea": n}, r) for n, r in zip(compare.idea_labels(results), results)])
    marks: list[dict | None] = [None] * len(rows)
    pictures: list[gallery.KeptPicture] = []
    for k in kept:
        row, missing = compare.stored_metrics(_numbers(Path(k["out"]))[0])
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(k["ran"])) if _number(k["ran"]) else "?"
        name = i18n.t("{name}: {label}", name=k["name"], label=k["label"]) if k["label"] else k["name"]
        rows.append(({"idea": i18n.t("{name} (kept {when})", name=name, when=when)}, compare.Row(row)))
        pictures.append(gallery.KeptPicture(k["name"], k["label"], when, Path(k["out"]) / "path_side.png"))
        marks.append({"kept": {x: k[x] for x in ("id", "file", "name", "label", "ran")}, "missing": missing})
    out.mkdir(parents=True, exist_ok=True)
    report.write_csv(rows, out / "compare.csv", compare.BENCH_METRICS)
    (out / COMPARE_MARKS).write_text(json.dumps({"rows": marks}, indent=1) + "\n", encoding="utf-8")
    Image.fromarray(gallery.compare_picture(results, kept=pictures)).save(out / "compare.png")


def _gallery_job(folder: Path, out: Path) -> None:
    """`bench gallery`: every bench file in the folder run once, one HTML page (a file that didn't run is listed with
    its problem)."""
    from ..bench import gallery
    gallery.write_gallery(folder, out, gallery.run_folder(folder))
