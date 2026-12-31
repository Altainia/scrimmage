"""The whole test suite on this machine in parallel, as CI runs it: N shards (tests/shard_plugin.py) at once.

    python tools/test_local.py [-n 8] [--out DIR] [-- extra pytest args]

Run it from the checkout (or worktree) whose code you want to test; it runs that checkout's tests with the Python
running this script, with PYTHONPATH set to the checkout (so the edit servers the browser tests start import this
checkout, not another). Every shard gets its own pytest temp folder: pytest keeps only its 3 newest and deletes the
rest, so shards sharing the default would delete each other's.

Tests marked `java` or `freecad` run apart, one at a time, in one more process beside the shards: the Java tests build
examples/java_* in place with Gradle and share one built agent, and FreeCAD (a snap here) won't start in a shard's
namespace. The other `realtime` tests time the wall clock, which a busy machine upsets, so they run last, alone, once
everything else has finished (about half a minute). Everything else is split over the N shards by file, on
tests/durations.json.

On Linux every shard runs in a network namespace of its own (unshare; still as you, not root), so it has its own
127.0.0.1: a robot program serves NetworkTables on port 5810 whatever the robot file says, and two shards starting
robot programs at once would otherwise take each other's port. The namespace also gets a dummy interface with a
private address that goes nowhere: with nothing but loopback, glibc answers lookups made with AI_ADDRCONFIG (as
ntcore's of "localhost") with no address at all. The apart and realtime processes stay on the real network
(Gradle downloads). Where namespaces can't be made (another OS, or unprivileged user namespaces turned off), or with
--no-isolate, the shards share the network, and each shard (and the apart process) gets a loopback address of its own
instead, 127.0.0.k in $SCRIMMAGE_NT_HOST: the robot programs scrimmage starts serve NetworkTables there, still on port
5810 (scrimmage's helpers in the robot program start the server, scrimmage.nt_reader), and scrimmage reads them there.
That address is only the first a shard's sessions try: each simulation takes a free loopback address of its own
(scrimmage.simslots), so a test running two at once gets two. A robot program without those helpers (the Java
probe without the agent) serves on every address, which would take port 5810 on every 127.0.0.k: its tests are
marked nt_any_address and then run last, alone. Every run also gets $SCRIMMAGE_SIM_GROUP, its name: a simulation that
runs alone (the real Driver Station's, Phoenix 6 devices') then waits only for the ones in its own run, not for the
other shards' (their fixed ports have locks of their own).
Windows answers on every 127.x.y.z with no setup; Linux does too (macOS only on 127.0.0.1, unless aliased). The
Driver Station's ports (UDP 1110, TCP 1740) are the protocol's and can't move: the tests that use them take a lock
first (tests/fake_ds.py), so they wait for each other while everything else runs on.

Each process writes its output to DIR/<name>.log and its shard report to DIR/<name>.json; at the end the summary is
tools/ci_summary.py's, the same verdict CI's `all tests` job gives (every file run exactly once, no failure, no
collection error). Exit 0 only when that passes. The shards' pytest temp folders (DIR/tmp: Java builds, test robots,
hundreds of MB a run) are deleted when it passes and kept to look at when it doesn't. Stopping it (Ctrl+C) stops every
process it started.
Standard library only."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tests")]
import ci_summary  # noqa: E402
from shard_plugin import platform_name  # noqa: E402

NT_HOST_ENV = "SCRIMMAGE_NT_HOST"   # scrimmage.nt_reader.NT_HOST_ENV (this script imports nothing of scrimmage's)
GROUP_ENV = "SCRIMMAGE_SIM_GROUP"   # scrimmage.simslots.GROUP_ENV
APART = "java or freecad"         # beside the shards
LAST = "realtime and not (java or freecad)"   # after everything else, alone
# Robot programs that serve NetworkTables on every address (no lockstep extension, no Java agent): on a shared
# network one answers on every 127.0.0.k:5810, so the other runs' sessions find their port taken (issue 161).
ANY_ADDRESS = "nt_any_address"


def isolate_prefix() -> list[str]:
    """The command prefix that runs a command in a new network namespace with its loopback up, as this user (a user
    namespace that maps root, to bring lo up, then one that maps this user back, so file permissions still hold)."""
    uid, gid = os.getuid(), os.getgid()
    inner = ("ip link set lo up && ip link add scrim0 type dummy && ip addr add 10.254.0.1/32 dev scrim0"
             " && ip -6 addr add fd00:5c::1/128 dev scrim0 && ip link set scrim0 up"
             f' && exec unshare --user --map-user={uid} --map-group={gid} "$@"')
    return ["unshare", "--user", "--map-root-user", "--net", "sh", "-c", inner, "sh"]


def can_isolate() -> bool:
    """Whether isolate_prefix works here: a namespace made, its loopback up and a port bound in it."""
    if not sys.platform.startswith("linux"):
        return False
    probe = ("import socket; s = socket.socket(); s.bind(('127.0.0.1', 5810)); s.listen(); "
             "socket.getaddrinfo('localhost', 5810, flags=socket.AI_ADDRCONFIG); print('ok')")
    try:
        r = subprocess.run(isolate_prefix() + [sys.executable, "-c", probe], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0 and r.stdout.strip() == "ok"


def commands(n: int, out: Path, extra: list[str], isolate: bool = False) -> list[tuple[str, list[str]]]:
    """(name, command) for the N shards, the apart process and, last, the realtime one, each with its own report and
    temp folder; with `isolate`, each shard in its own network namespace (isolate_prefix). All but the last run at
    once; the last runs once they have all finished. Without `isolate` the runs share the network, and the tests
    marked nt_any_address run in the last one too: their robot program would take port 5810 on every address."""
    base = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-r", "fE"]
    shard = isolate_prefix() if isolate else []
    together, apart, last = "not (java or realtime or freecad)", APART, LAST
    if not isolate:
        together = f"not (java or realtime or freecad or {ANY_ADDRESS})"
        apart, last = f"({APART}) and not {ANY_ADDRESS}", f"({LAST}) or {ANY_ADDRESS}"
    runs = [(f"shard-{k}-of-{n}", shard + base + ["-m", together, "--shard", f"{k}/{n}"]) for k in range(1, n + 1)]
    runs.append(("apart", base + ["-m", apart]))
    runs.append(("realtime", base + ["-m", last]))
    return [(name, cmd + ["--shard-report", str(out / f"{name}.json"), "--basetemp", str(out / "tmp" / name), *extra])
            for name, cmd in runs]


def nt_hosts(names: list[str], isolate: bool) -> dict[str, str]:
    """The loopback address each run's robot programs serve NetworkTables on ($SCRIMMAGE_NT_HOST), for the runs that
    share the network with others running at once: none with isolation (each shard has its own 127.0.0.1, and the
    apart process is then alone out here), else the shards and the apart process. The realtime run is alone."""
    if isolate:
        return {}
    shared = [n for n in names if n != "realtime"]
    return {name: f"127.0.0.{10 + k}" for k, name in enumerate(shared)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("-n", type=int, default=8, help="how many shards run at once (default 8)")
    ap.add_argument("--out", type=Path, default=None, help="where the logs and reports go (default: a new temp folder)")
    ap.add_argument("--no-isolate", action="store_true", help="run the shards on the shared network")
    ap.add_argument("extra", nargs="*", help="more pytest arguments, after --")
    args = ap.parse_args(argv)
    if args.n < 1:
        ap.error("-n must be at least 1")
    out = (args.out or Path(tempfile.mkdtemp(prefix="scrimmage-tests-"))).resolve()
    (out / "tmp").mkdir(parents=True, exist_ok=True)   # pytest makes a --basetemp, but not the folder it is in
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(ROOT), str(ROOT / "tests")])}
    isolate = not args.no_isolate and can_isolate()
    if not args.no_isolate and not isolate:
        print("no network namespace here (unshare): the shards share the network, each with a loopback address of "
              "its own for NetworkTables (SCRIMMAGE_NT_HOST)", flush=True)
    print(f"{args.n} shards{' (each on its own network)' if isolate else ''} and the java/freecad tests at once, then "
          f"the realtime tests alone; logs and reports in {out}", flush=True)
    started = time.monotonic()
    procs: dict[str, subprocess.Popen] = {}

    def run(batch: list[tuple[str, list[str]]], hosts: dict[str, str]) -> None:
        for name, cmd in batch:
            run_env = {**env, GROUP_ENV: name, **({NT_HOST_ENV: hosts[name]} if name in hosts else {})}
            with open(out / f"{name}.log", "w", encoding="utf-8") as log:
                procs[name] = subprocess.Popen(cmd, cwd=ROOT, env=run_env, stdout=log, stderr=subprocess.STDOUT,
                                               **GROUP)
        left = {name: procs[name] for name, _ in batch}
        while left:
            for name, p in list(left.items()):
                if p.poll() is not None:
                    print(f"  {name} finished after {(time.monotonic() - started) / 60:.1f} min (exit {p.returncode})",
                          flush=True)
                    del left[name]
            time.sleep(1)

    try:
        runs = commands(args.n, out, args.extra, isolate)
        hosts = nt_hosts([name for name, _ in runs], isolate)
        *together, last = runs
        run(together, hosts)
        run([last], hosts)
    except KeyboardInterrupt:
        for p in procs.values():
            _stop(p, hard=False)
        for p in procs.values():
            try:
                p.wait(20)
            except subprocess.TimeoutExpired:
                _stop(p, hard=True)
        print("stopped", flush=True)
        return 130
    # the reports at the top only: a shard's temp folder, below it, can hold JSON of its own
    reports = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(out.glob("*.json"))]
    group = f"{platform_name()}-{sys.version_info.major}.{sys.version_info.minor}"
    ok, text = ci_summary.summarize(reports, {group: args.n}, {})
    print(text)
    if ok:   # nothing in the temp folders is needed once every test has passed
        shutil.rmtree(out / "tmp", ignore_errors=True)
        if (out / "tmp").exists():
            print(f"couldn't delete all of {out / 'tmp'} (a file still in use?)", flush=True)
    else:
        print(f"the tests' temp folders are kept in {out / 'tmp'}", flush=True)
    print(f"{(time.monotonic() - started) / 60:.1f} min in all; logs in {out}")
    return 0 if ok else 1


# Each process in a group of its own, so stopping it stops what it started too (an edit server, a robot program).
GROUP = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True})


def _stop(p: subprocess.Popen, hard: bool) -> None:
    if p.poll() is not None:
        return
    if os.name == "nt":
        p.kill() if hard else p.send_signal(signal.CTRL_BREAK_EVENT)
    else:
        os.killpg(p.pid, signal.SIGKILL if hard else signal.SIGTERM)


if __name__ == "__main__":
    sys.exit(main())
