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
(Gradle downloads). Where namespaces can't be made (another OS, or unprivileged user namespaces turned off) it says
so and runs the shards on the shared network, where tests that start a robot program can fail for the port;
--no-isolate does that on purpose.

Each process writes its output to DIR/<name>.log and its shard report to DIR/<name>.json; at the end the summary is
tools/ci_summary.py's, the same verdict CI's `all tests` job gives (every file run exactly once, no failure, no
collection error). Exit 0 only when that passes. Stopping it (Ctrl+C) stops every process it started.
Standard library only."""

from __future__ import annotations

import argparse
import json
import os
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

APART = "java or freecad"         # beside the shards
LAST = "realtime and not (java or freecad)"   # after everything else, alone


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
    once; the last runs once they have all finished."""
    base = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-r", "fE"]
    shard = isolate_prefix() if isolate else []
    runs = [(f"shard-{k}-of-{n}", shard + base + ["-m", "not (java or realtime or freecad)", "--shard", f"{k}/{n}"])
            for k in range(1, n + 1)]
    runs.append(("apart", base + ["-m", APART]))
    runs.append(("realtime", base + ["-m", LAST]))
    return [(name, cmd + ["--shard-report", str(out / f"{name}.json"), "--basetemp", str(out / "tmp" / name), *extra])
            for name, cmd in runs]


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
        print("warning: no network namespace here (unshare), so the shards share 127.0.0.1: tests that start a robot "
              "program can fail for NetworkTables port 5810", flush=True)
    print(f"{args.n} shards{' (each on its own network)' if isolate else ''} and the java/freecad tests at once, then "
          f"the realtime tests alone; logs and reports in {out}", flush=True)
    started = time.monotonic()
    procs: dict[str, subprocess.Popen] = {}

    def run(batch: list[tuple[str, list[str]]]) -> None:
        for name, cmd in batch:
            with open(out / f"{name}.log", "w", encoding="utf-8") as log:
                procs[name] = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, **GROUP)
        left = {name: procs[name] for name, _ in batch}
        while left:
            for name, p in list(left.items()):
                if p.poll() is not None:
                    print(f"  {name} finished after {(time.monotonic() - started) / 60:.1f} min (exit {p.returncode})",
                          flush=True)
                    del left[name]
            time.sleep(1)

    try:
        *together, last = commands(args.n, out, args.extra, isolate)
        run(together)
        run([last])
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
