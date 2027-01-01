"""Several scenarios at once: how many run together and which must run by themselves. `scrimmage run` with several
files (__main__._run_parallel) and the Scenario tab's Run all in this folder (assembler/batch_runs.py) both plan by
these rules: up to jobs() at once, each in a process of its own (each robot program serves NetworkTables on its own
address: scrimmage.simslots), and the ones that run alone after the others, one at a time."""

from __future__ import annotations

import os
from pathlib import Path


class CantRun(Exception):
    """A scenario among several that can't be loaded: reported, and the others still run."""


def default_jobs() -> int:
    """How many scenarios `scrimmage run` runs at once by default: half this computer's cores, at least 1."""
    return max(1, (os.cpu_count() or 2) // 2)


def jobs(wanted: int | None = None) -> int:
    """How many run at once: `wanted` (default_jobs() when None), but 1 where robot programs have one NetworkTables
    address (macOS: one simulation at a time)."""
    from . import simslots
    n = wanted if wanted is not None else default_jobs()
    return 1 if n > 1 and simslots.one_address() else n


def runs_alone(path: Path, sim_mode: str | None) -> bool:
    """Should this scenario run by itself, with no other at once? Its robot must run alone (simslots: Phoenix 6
    devices, a robot program serving NetworkTables on every address), or runs in real time, which other simulations
    would slow. CantRun when the file doesn't load."""
    from .bridge import robot_language
    from .config import ConfigError, load_config, set_sim_mode
    from .scenario import ScenarioError, load_scenario
    from .scenario_runner import config_for
    from .session import alone_reason, lockstep_platform
    try:
        scenario = load_scenario(path)
        config = config_for(scenario, load_config(scenario.config_path))
        set_sim_mode(config, sim_mode)
    except (ScenarioError, ConfigError, ValueError) as e:
        raise CantRun(str(e)) from None
    if alone_reason(config, real_ds=False) is not None:
        return True
    rp = config.robot_program
    language = robot_language(rp.command)
    lockstep = lockstep_platform() is not None and (
        (language == "python" and "--scrimmage-lockstep" in rp.command)
        or (language == "java" and any("scrimmage.init.gradle" in c for c in rp.command))
        or (language is None and "--lockstep" in rp.command))    # the test suite's fake robot
    return not lockstep
