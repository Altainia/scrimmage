"""Simulations running at once on this computer: each robot program gets a loopback address of its own for
NetworkTables, and the kinds that can't share run alone.

A robot program serves NetworkTables on port 5810, so two on one address would read each other's values. Each
simulation claims a slot (claim): the lowest loopback address 127.0.0.k whose port 5810 is free, where scrimmage
starts the robot's NetworkTables server and reads it (scrimmage.nt_reader, the robot-side helpers). 127.0.0.1 comes
first, so a lone simulation is where dashboards look by default. macOS gives programs 127.0.0.1 only: there a second
robot simulation is refused, one at a time as before.

Some simulations run alone (an `alone` reason): the FRC Driver Station app's (its ports are fixed, and it looks for the
robot at 127.0.0.1), Phoenix 6 devices' (they run in real time) and robot programs that serve NetworkTables on every
address (attached ones, programs scrimmage can't move). One of those holds the whole gate: no other robot simulation
starts while it runs, and it waits for none.

The slots are held across processes (the editor, `scrimmage run`, the MCP server, test processes) by byte-range locks
on two files in the temp folder, which a process that dies lets go of: one byte per address in the addresses file (one
per network: a Linux network namespace has a 127.0.0.1 of its own), and in the gate file one byte per shared slot, all
of them for one running alone. $SCRIMMAGE_SIM_GROUP names a gate of its own (tools/test_local.py's shards, which wait
for each other's fixed ports themselves); $SCRIMMAGE_NT_HOST is the address tried first.
"""

from __future__ import annotations

import os
import socket
import sys
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path

from .i18n import t
from .nt_reader import NT_HOST_ENV

NT_PORT = 5810
HOSTS = 254              # 127.0.0.1 .. 127.0.0.254
GROUP_ENV = "SCRIMMAGE_SIM_GROUP"
LOCK_DIR_ENV = "SCRIMMAGE_SIM_LOCK_DIR"   # tests: where the lock files go (default: the temp folder)


class SlotBusy(Exception):
    """A simulation can't start now: the message says why and what to wait for."""


@dataclass
class Slot:
    host: str                 # the loopback address the robot program serves NetworkTables on
    alone: str | None         # why it runs alone, or None
    who: str                  # what holds it, in words ("the drive session")
    index: int = field(repr=False, default=0)
    _released: bool = field(repr=False, default=False)

    def release(self) -> None:
        """Let go of the slot (again: nothing)."""
        _release(self)


class _ByteLocks:
    """Non-blocking exclusive locks on byte ranges of one file, held by this process. One handle, opened once and
    never closed: closing any handle of a file drops a POSIX process's locks on it."""

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o666)

    def lock(self, start: int, length: int) -> bool:
        try:
            if sys.platform == "win32":
                import msvcrt
                os.lseek(self.fd, start, os.SEEK_SET)
                msvcrt.locking(self.fd, msvcrt.LK_NBLCK, length)
            else:
                import fcntl
                fcntl.lockf(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB, length, start, os.SEEK_SET)
        except OSError:
            return False
        return True

    def unlock(self, start: int, length: int) -> None:
        try:
            if sys.platform == "win32":
                import msvcrt
                os.lseek(self.fd, start, os.SEEK_SET)
                msvcrt.locking(self.fd, msvcrt.LK_UNLCK, length)
            else:
                import fcntl
                fcntl.lockf(self.fd, fcntl.LOCK_UN, length, start, os.SEEK_SET)
        except OSError:
            pass


_mutex = threading.Lock()
_files: dict[Path, _ByteLocks] = {}
_held: dict[int, Slot] = {}      # this process's slots by address index


def _network() -> str:
    """This process's network: the Linux network namespace's inode (each has a 127.0.0.1 of its own), else ""."""
    try:
        return f"-net{os.stat('/proc/self/ns/net').st_ino}"
    except OSError:
        return ""


def _locks(name: str) -> _ByteLocks:
    folder = Path(os.environ.get(LOCK_DIR_ENV) or tempfile.gettempdir())
    path = folder / name
    if path not in _files:
        _files[path] = _ByteLocks(path)
    return _files[path]


def _addresses() -> _ByteLocks:
    return _locks(f"scrimmage-nt-addresses{_network()}.lock")


def _gate() -> _ByteLocks:
    group = "".join(c for c in os.environ.get(GROUP_ENV, "") if c.isalnum() or c in "-_")
    return _locks(f"scrimmage-sims{_network()}{'-' + group if group else ''}.lock")


def host_of(index: int) -> str:
    return f"127.0.0.{index}"


def _index_of(host: str | None) -> int | None:
    parts = (host or "").split(".")
    if len(parts) == 4 and parts[:3] == ["127", "0", "0"] and parts[3].isdigit() and 1 <= int(parts[3]) <= HOSTS:
        return int(parts[3])
    return None


def _bindable(host: str, port: int) -> bool | None:
    """True when nothing listens on host:port, False when something does, None when this computer doesn't have the
    address (macOS: only 127.0.0.1). TCP binds as ntcore's libuv does (SO_REUSEADDR off Windows), so a closed
    connection's leftovers don't count."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        if sys.platform != "win32":   # on Windows it lets a bind succeed over a listener
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
        except OSError as e:
            import errno
            return None if e.errno == errno.EADDRNOTAVAIL else False
    return True


def one_address() -> bool:
    """Does this computer give programs one loopback address (macOS), so robot simulations run one at a time?"""
    return _bindable(host_of(2), 0) is None


def _candidates() -> list[int]:
    first = _index_of(os.environ.get(NT_HOST_ENV))
    order = list(range(1, HOSTS + 1))
    if first is not None:
        order.remove(first)
        order.insert(0, first)
    return order


def _busy_with(holder: Slot) -> str:
    if holder.alone:
        return t("{who} runs alone ({why}): wait for it to finish first", who=holder.who, why=holder.alone)
    return t("{who} is running: wait for it to finish first", who=holder.who)


def claim(alone: str | None = None, who: str | None = None, port: int = NT_PORT) -> Slot:
    """A slot for one robot simulation: its NetworkTables address, held until Slot.release(). `alone`: why it must
    run with no other robot simulation (see the module's doc), or None. SlotBusy says why it can't start now."""
    who = who or t("another simulation")
    with _mutex:
        if _held:
            holder = next(iter(_held.values()))
            if alone:
                raise SlotBusy(t("this simulation runs alone ({why}), but {busy}", why=alone, busy=_busy_with(holder)))
            if (lone := next((s for s in _held.values() if s.alone), None)) is not None:
                raise SlotBusy(_busy_with(lone))
        gate, addresses = _gate(), _addresses()
        if alone and not gate.lock(0, HOSTS + 1):
            raise SlotBusy(t("this simulation runs alone ({why}), but another simulation is running on this "
                            "computer: wait for it to finish first", why=alone))
        try:
            index = _free_address(addresses, port)
            if index is None:
                if one_address():
                    raise SlotBusy(t("another simulation is running on this computer, and this computer gives robot "
                                    "programs one address (127.0.0.1), so they run one at a time: wait for it to "
                                    "finish first"))
                raise SlotBusy(t("NetworkTables port {port} is in use on every loopback address (127.0.0.1 to "
                                "127.0.0.{last}): stop another robot program first", port=port, last=HOSTS))
            if not alone and not gate.lock(index, 1):
                addresses.unlock(index, 1)
                raise SlotBusy(t("another simulation on this computer runs alone (the FRC Driver Station app, Phoenix 6 "
                                "devices or a robot program serving NetworkTables on every address): wait for it to "
                                "finish first"))
        except BaseException:
            if alone:
                gate.unlock(0, HOSTS + 1)
            raise
        slot = Slot(host_of(index), alone, who, index)
        _held[index] = slot
        return slot


def _free_address(addresses: _ByteLocks, port: int) -> int | None:
    """The first candidate address not held by a slot here or elsewhere whose port is free, locked; None if none."""
    for index in _candidates():
        if index in _held or not addresses.lock(index, 1):
            continue
        free = _bindable(host_of(index), port)
        if free:
            return index
        addresses.unlock(index, 1)
        if free is None and index > 1:   # past the addresses this computer has
            break
    return None


def _release(slot: Slot) -> None:
    with _mutex:
        if slot._released:
            return
        slot._released = True
        if _held.get(slot.index) is slot:
            del _held[slot.index]
        gate = _gate()
        if slot.alone:
            gate.unlock(0, HOSTS + 1)
        else:
            gate.unlock(slot.index, 1)
        _addresses().unlock(slot.index, 1)


def held() -> list[Slot]:
    """This process's slots, oldest first."""
    with _mutex:
        return list(_held.values())
