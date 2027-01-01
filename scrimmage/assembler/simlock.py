"""The editor's simulations: a live drive session, a scenario run, a bench job and a block test, each at most one at a
time, and any of them at once (issue 204).

Bench jobs and block tests have no robot program, so they run beside anything. A drive session and a scenario run each
start a robot program, which claims its own NetworkTables address when its session starts (scrimmage.simslots):
there a simulation that must run alone (the FRC Driver Station app, Phoenix 6 devices) is refused while another robot
simulation runs on this computer, with the reason, and the others are refused while it runs."""

from __future__ import annotations

import threading
from typing import Literal

Owner = Literal["run", "live", "bench", "test"]

BUSY = {"run": "a scenario run is in progress", "live": "a drive session is live",
        "bench": "a bench run is in progress", "test": "a test run is in progress"}
# what to tell someone who wants the simulation while `owner` holds it
WAIT = {"run": "Wait for the scenario run to finish first.", "live": "Wait for the drive session to stop first.",
        "bench": "Wait for the bench run to finish first.", "test": "Wait for the test run to finish first."}


class SimBusy(Exception):
    """`owner`'s simulation is already running; the message says which, and `holder` is its owner."""

    def __init__(self, message: str, holder: str | None = None):
        super().__init__(message)
        self.holder = holder

    @property
    def wait(self) -> str:
        """The lock's words as a plain sentence: "Wait for the drive session to stop first." """
        return WAIT.get(self.holder, "Wait for the other simulation to finish first.")


class SimLock:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._holders: list[str] = []      # in the order they started

    def acquire(self, owner: Owner) -> None:
        """Take `owner`'s place; SimBusy when it already holds it (one of each kind at a time)."""
        if owner not in BUSY:
            raise ValueError(f"owner must be one of {', '.join(BUSY)}, not {owner!r}")
        with self._lock:
            if owner in self._holders:
                raise SimBusy(BUSY[owner], owner)
            self._holders.append(owner)

    def release(self, owner: Owner) -> None:
        """Releases `owner`'s place if it holds one; otherwise does nothing."""
        with self._lock:
            if owner in self._holders:
                self._holders.remove(owner)

    @property
    def holders(self) -> list[str]:
        with self._lock:
            return list(self._holders)

    @property
    def holder(self) -> str | None:
        """The first of the holders still running, or None."""
        with self._lock:
            return self._holders[0] if self._holders else None
