"""Loads the scrimmage_lockstep HALSim extension: `python -m robotpy sim --ws-client --scrimmage-lockstep`.

Lockstep runs on Linux (the extension is built by `pip install`) and on Windows x64 (a prebuilt one ships in
lib/win_amd64). Elsewhere the package has no extension, and loading it installs only the REV and LaserCAN helpers
(the robot runs in real time).

Loading it also starts the robot's NetworkTables server on $SCRIMMAGE_NT_HOST when that is set (serve_networktables).
"""

from __future__ import annotations

import logging
import os
import platform
import sys
from pathlib import Path

logger = logging.getLogger("scrimmage_lockstep")

# The loopback address (127.0.0.k) to serve NetworkTables on, in place of every address: set by scrimmage's test runner
# (tools/test_local.py), so that test processes running at once can each run a robot program on port 5810. The same
# name as scrimmage.nt_reader.NT_HOST_ENV, which reads it there.
NT_HOST_ENV = "SCRIMMAGE_NT_HOST"

WINDOWS_X64 = ("AMD64", "x86_64")   # platform.machine() on Windows x64 (x86_64 under some Python builds)


def windows_x64() -> bool:
    """Whether this is Windows on x64, the one Windows the prebuilt extension is for."""
    return sys.platform == "win32" and platform.machine() in WINDOWS_X64


def library_path() -> Path:
    """The extension for this computer: the built .so on Linux, the prebuilt DLL on Windows x64. Anywhere else, a
    path that doesn't exist (nothing is built there; the robot runs in real time)."""
    lib = Path(__file__).resolve().parent / "lib"
    if sys.platform == "win32":
        folder = "win_amd64" if windows_x64() else f"win_{platform.machine().lower() or 'unknown'}"
        return lib / folder / "halsim_scrimmage_lockstep.dll"
    if sys.platform == "darwin":
        return lib / "libhalsim_scrimmage_lockstep.dylib"
    return lib / "libhalsim_scrimmage_lockstep.so"


def _hal_version() -> str:
    try:
        from importlib.metadata import version
        return version("robotpy-hal")
    except Exception:
        return "unknown"


def _load_windows(hal, path: Path) -> None:
    """Load the prebuilt DLL. Whatever goes wrong is one log line, never an exception: the robot then runs in real
    time (scrimmage sees no lockstep device), and the REV and LaserCAN helpers are installed all the same."""
    if not path.exists():
        logger.warning("lockstep couldn't load: %s is missing (reinstall scrimmage-lockstep), so the robot runs in "
                       "real time", path)
        return
    try:
        retval = hal.load_one_extension(str(path))
    except Exception as e:
        retval = f"{type(e).__name__}: {e}"
    if retval != 0:
        # The usual cause: a RobotPy whose HAL the DLL can't bind to (it was built against another RobotPy release's).
        logger.warning("lockstep couldn't load %s (error %s; robotpy-hal %s), so the robot runs in real time: "
                       "updating scrimmage and reinstalling scrimmage-lockstep may help", path, retval, _hal_version())


def serve_networktables() -> None:
    """With $SCRIMMAGE_NT_HOST set, start the robot's NetworkTables server on that address (port 5810), before the
    robot program starts it: its own start then does nothing, as the server is already running. Never stops the
    robot program: should this fail, the robot serves on every address as usual."""
    host = os.environ.get(NT_HOST_ENV)
    if not host:
        return
    try:
        import ntcore

        ntcore.NetworkTableInstance.get_default().start_server("networktables.json", host)
        logger.info("NetworkTables serves on %s (%s)", host, NT_HOST_ENV)
    except Exception:
        logger.exception("couldn't start NetworkTables on %s (%s); the robot program serves on every address", host,
                         NT_HOST_ENV)


def load_extension() -> None:
    import hal

    serve_networktables()

    path = library_path()
    if windows_x64():
        _load_windows(hal, path)
    elif path.exists():
        retval = hal.load_one_extension(str(path))
        if retval != 0:
            logger.warning("loading %s may have failed (error=%d)", path, retval)
    elif sys.platform.startswith("linux"):
        raise ImportError(f"{path} is missing; reinstall scrimmage-lockstep")
    else:  # nothing built here (see CMakeLists.txt): scrimmage notices no lockstep device and runs in real time
        logger.info("lockstep runs on Linux and Windows x64 only: on this computer the robot runs in real time")
    try:  # drive REV SPARKs' simulation (a no-op without robotpy-rev); never stops the robot program
        from . import rev as rev_helper

        rev_helper.install()
    except Exception:
        logger.exception("the scrimmage REV helper couldn't be installed")
    try:  # feed Grapple LaserCANs (a no-op without libgrapplefrc-py); never stops the robot program
        from . import grapple as grapple_helper

        grapple_helper.install()
    except Exception:
        logger.exception("the scrimmage grapple helper couldn't be installed")
