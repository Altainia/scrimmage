"""Simulations at once on one computer (scrimmage.simslots): each robot simulation's own loopback address for
NetworkTables, the kinds that run alone, and the hold across processes. The lock files go in a folder of the test's
own, so other test processes' simulations don't count here."""

import socket
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from scrimmage import simslots
from scrimmage.nt_reader import NT_HOST_ENV

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def own_locks(tmp_path, monkeypatch):
    monkeypatch.setenv(simslots.LOCK_DIR_ENV, str(tmp_path / "locks"))
    monkeypatch.delenv(simslots.GROUP_ENV, raising=False)
    monkeypatch.delenv(NT_HOST_ENV, raising=False)
    yield
    for slot in simslots.held():
        slot.release()


def _many_addresses() -> bool:
    return simslots._bindable("127.0.0.2", 0) is not None


needs_many = pytest.mark.skipif(not _many_addresses(), reason="this computer has one loopback address (macOS)")


@needs_many
def test_simulations_at_once_get_addresses_of_their_own_and_give_them_back():
    a = simslots.claim(None, "the drive session")
    b = simslots.claim(None, "a scenario run")
    assert a.host != b.host and {a.host, b.host} <= {f"127.0.0.{k}" for k in range(1, 255)}
    assert a.host == "127.0.0.1"   # the first is where dashboards look by default
    a.release()
    a.release()    # again: nothing
    c = simslots.claim(None)
    assert c.host == "127.0.0.1"
    b.release()
    c.release()
    assert simslots.held() == []


@needs_many
def test_an_address_whose_port_is_taken_is_skipped():
    with socket.socket() as s:
        if sys.platform != "win32":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", simslots.NT_PORT))
        except OSError:
            pytest.skip("127.0.0.1:5810 is in use already")
        s.listen()
        slot = simslots.claim(None)
        assert slot.host != "127.0.0.1"


@needs_many
def test_the_test_runners_address_comes_first(monkeypatch):
    monkeypatch.setenv(NT_HOST_ENV, "127.0.0.77")
    assert simslots.claim(None).host == "127.0.0.77"
    assert simslots.claim(None).host == "127.0.0.1"


def test_one_that_runs_alone_waits_for_none_and_none_starts_beside_it():
    drive = simslots.claim(None, "the drive session")
    with pytest.raises(simslots.SlotBusy, match="runs alone \\(it has Phoenix 6 devices\\), but the drive session is "
                                                "running: wait for it to finish first"):
        simslots.claim("it has Phoenix 6 devices", "a scenario run")
    drive.release()
    phoenix = simslots.claim("it has Phoenix 6 devices", "the drive session")
    assert phoenix.host == "127.0.0.1"
    with pytest.raises(simslots.SlotBusy, match="the drive session runs alone \\(it has Phoenix 6 devices\\)"):
        simslots.claim(None, "a scenario run")
    with pytest.raises(simslots.SlotBusy, match="runs alone"):
        simslots.claim("the FRC Driver Station app drives it")
    phoenix.release()
    simslots.claim(None).release()


def test_one_address_on_this_computer_means_one_at_a_time(monkeypatch):
    """macOS gives programs 127.0.0.1 only: a second robot simulation is refused, as before."""
    real = simslots._bindable
    monkeypatch.setattr(simslots, "_bindable", lambda host, port: real(host, port) if host == "127.0.0.1" else None)
    first = simslots.claim(None, "the drive session")
    assert first.host == "127.0.0.1"
    with pytest.raises(simslots.SlotBusy, match="one address \\(127.0.0.1\\), so they run one at a time"):
        simslots.claim(None)


HOLD = textwrap.dedent("""
    import sys, time
    sys.path.insert(0, sys.argv[1])
    from scrimmage import simslots
    slot = simslots.claim(sys.argv[2] or None, "the other process")
    print(slot.host, flush=True)
    time.sleep(60)
""")


def _claim_once_it_lets_go(alone: str | None) -> simslots.Slot:
    """claim, tried again for up to 2 s: Windows unlocks a killed process's file locks a moment after it has ended
    ("the time it takes ... depends upon available system resources", LockFileEx), so a claim just after wait() can
    still find the lock held."""
    end = time.monotonic() + 2
    while True:
        try:
            return simslots.claim(alone)
        except simslots.SlotBusy:
            if time.monotonic() > end:
                raise
            time.sleep(0.01)


def _hold(alone: str = "") -> tuple[subprocess.Popen, str]:
    import os
    p = subprocess.Popen([sys.executable, "-c", HOLD, str(ROOT), alone], stdout=subprocess.PIPE, text=True,
                         env=dict(os.environ))
    host = p.stdout.readline().strip()
    assert host.startswith("127.0.0."), host
    return p, host


@needs_many
def test_slots_hold_across_processes_and_a_process_that_dies_lets_go():
    other, host = _hold()
    try:
        mine = simslots.claim(None)
        assert mine.host != host          # not the other process's address
        mine.release()
        with pytest.raises(simslots.SlotBusy, match="another simulation is running on this computer"):
            simslots.claim("the FRC Driver Station app drives it")
    finally:
        other.kill()
        other.wait(10)
    _claim_once_it_lets_go("the FRC Driver Station app drives it").release()   # the dead process let go


def test_a_process_running_alone_holds_off_the_others():
    other, _ = _hold("it has Phoenix 6 devices")
    try:
        with pytest.raises(simslots.SlotBusy, match="another simulation on this computer runs alone"):
            simslots.claim(None)
    finally:
        other.kill()
        other.wait(10)
    _claim_once_it_lets_go(None).release()


def test_a_group_of_its_own_has_a_gate_of_its_own(monkeypatch):
    """tools/test_local.py's shards: one running alone doesn't hold off another shard's (the addresses stay shared)."""
    other, host = _hold("it has Phoenix 6 devices")
    try:
        monkeypatch.setenv(simslots.GROUP_ENV, "shard-2")
        slot = simslots.claim(None)
        assert slot.host != host
    finally:
        other.kill()
        other.wait(10)
