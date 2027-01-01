import os

from scrimmage._gl import set_default

set_default()  # before any mujoco import (scrimmage does the same): GLFW aborts on a Wayland desktop

import pytest

# shard_plugin: --shard K/N and --shard-report (CI runs the suite in shards); deadline_plugin: a hung browser test
# stops the run, naming it
pytest_plugins = ["shard_plugin", "deadline_plugin"]


def pytest_configure(config):
    # every child Python the tests start (`python -m scrimmage edit` and the like, in a temp folder) imports this
    # checkout's scrimmage: without this a pytest started with no PYTHONPATH gave them the venv's editable install,
    # which may be another checkout's (a worktree sharing a venv), so a browser test drove another version's page
    from pathlib import Path
    root = str(Path(__file__).resolve().parent.parent)
    path = os.environ.get("PYTHONPATH", "")
    if root not in path.split(os.pathsep):
        os.environ["PYTHONPATH"] = os.pathsep.join(p for p in (root, path) if p)
    # every editor the tests start (in this process or as `scrimmage edit` subprocesses) keeps its recent list in a
    # scratch file, never the user's own start page
    if "SCRIMMAGE_RECENT" not in os.environ:
        import tempfile
        os.environ["SCRIMMAGE_RECENT"] = os.path.join(tempfile.mkdtemp(prefix="scrimmage-recent-"), "recent.json")
    if "SCRIMMAGE_FOLDERS" not in os.environ:    # likewise the team folders ({cad}, {code}) set on this computer
        import tempfile
        os.environ["SCRIMMAGE_FOLDERS"] = os.path.join(tempfile.mkdtemp(prefix="scrimmage-folders-"), "folders.json")
    if "SCRIMMAGE_RUNNING" not in os.environ:    # likewise the registry of running editors (assembler/running.py)
        import tempfile
        os.environ["SCRIMMAGE_RUNNING"] = tempfile.mkdtemp(prefix="scrimmage-running-")
    # likewise the user settings (Units): never the user's own; each test then gets a fresh folder (_settings below)
    import tempfile
    os.environ["SCRIMMAGE_CONFIG"] = tempfile.mkdtemp(prefix="scrimmage-config-")
    # every test starts with no settings file, which the web app takes for a first run: no test's page is to see that
    # question (tests/test_first_run_browser.py asks for it)
    os.environ["SCRIMMAGE_FIRST_RUN"] = "0"
    config.addinivalue_line("markers", "java: needs the WPILib 2027 JDK (25) and Gradle (skipped when SCRIMMAGE_SKIP_JAVA=1)")
    config.addinivalue_line("markers", "vendor(name): needs a vendor library that has no WPILib 2027 release yet (skipped)")
    config.addinivalue_line("markers", "real_ds: talks to the FRC Driver Station socket (skipped: to be checked by hand with the FRC Driver Station 2027, issue #301)")
    config.addinivalue_line("markers", "network: downloads from the internet (skips itself if the download fails)")
    config.addinivalue_line("markers", "freecad: needs headless FreeCAD (skipped when SCRIMMAGE_SKIP_FREECAD=1 or none is found)")
    config.addinivalue_line("markers", "browser: drives the assembler in headless Chromium via Playwright (skipped when SCRIMMAGE_SKIP_BROWSER=1, or without playwright / a Chromium)")
    config.addinivalue_line("markers", "inventor: drives the running Autodesk Inventor (skipped when SCRIMMAGE_SKIP_INVENTOR=1, no Inventor 2025+ is installed, or none is running)")
    config.addinivalue_line("markers", "realtime: the robot runs at wall-clock speed (Phoenix 6, fast mode) or the test asserts wall-clock pacing; rerun twice on CI (SCRIMMAGE_RERUN_FLAKY=1)")
    config.addinivalue_line("markers", "nt_any_address: its robot program serves NetworkTables on every address, not on $SCRIMMAGE_NT_HOST (the Java probe without the agent; scrimmage moves every RobotPy program): on a shared network tools/test_local.py runs it alone, at the end")
    config.addinivalue_line("markers", "freecad_gui: opens the FreeCAD GUI on this desktop (skipped unless SCRIMMAGE_FREECAD_GUI=1)")


def pytest_collection_modifyitems(config, items):
    from shard_plugin import apply_reruns
    apply_reruns(items)   # browser and realtime tests: two reruns on CI only
    # The WPILib 2027 port's later pieces: each waiting test says what it waits for (tests/test_vendor_skips.py)
    for item in items:
        vendor = item.get_closest_marker("vendor")
        if vendor is not None:
            item.add_marker(pytest.mark.skip(reason=f"waiting for {vendor.args[0]}'s WPILib 2027 release"))
        elif "real_ds" in item.keywords:
            item.add_marker(pytest.mark.skip(reason="the FRC Driver Station 2027 link is checked by hand (its protocol is in mrclib, which isn't published)"))
        elif "java" in item.keywords and os.environ.get("SCRIMMAGE_SKIP_JAVA") == "1":
            item.add_marker(pytest.mark.skip(reason="SCRIMMAGE_SKIP_JAVA=1"))
    if os.environ.get("SCRIMMAGE_FREECAD_GUI") != "1":
        skip = pytest.mark.skip(reason="opens a FreeCAD window; set SCRIMMAGE_FREECAD_GUI=1 to run it")
        for item in items:
            if "freecad_gui" in item.keywords:
                item.add_marker(skip)
    if os.environ.get("SCRIMMAGE_SKIP_FREECAD") == "1" or _no_freecad():
        skip = pytest.mark.skip(reason="SCRIMMAGE_SKIP_FREECAD=1 or no FreeCAD binary found")
        for item in items:
            if "freecad" in item.keywords:
                item.add_marker(skip)
    if any("inventor" in item.keywords for item in items):
        why = _no_inventor()
        if why:
            skip = pytest.mark.skip(reason=why)
            for item in items:
                if "inventor" in item.keywords:
                    item.add_marker(skip)


def _no_inventor() -> str | None:
    """Why the `inventor` tests can't run here, or None when they can."""
    if os.environ.get("SCRIMMAGE_SKIP_INVENTOR") == "1":
        return "SCRIMMAGE_SKIP_INVENTOR=1"
    import glob
    import re
    roots = {os.environ.get(v) for v in ("ProgramW6432", "ProgramFiles")} - {None}
    years = [int(m.group(1)) for r in roots for d in glob.glob(os.path.join(r, "Autodesk", "Inventor 20*"))
             if (m := re.search(r"Inventor (20\d\d)$", d))]
    if not any(y >= 2025 for y in years):
        return "no Inventor 2025 or later is installed"
    try:
        import pythoncom
        pythoncom.GetActiveObject("Inventor.Application")
    except Exception:  # noqa: BLE001  (ImportError off Windows, pywintypes.com_error when it isn't running)
        return "Inventor isn't running"
    return None


@pytest.fixture(autouse=True)
def _settings(tmp_path_factory, monkeypatch):
    """Every test starts with no settings file (so the product defaults, imperial and en-US, apply) and no
    `--units` or `--language` override. A server or CLI the test starts inherits $SCRIMMAGE_CONFIG."""
    from scrimmage import settings
    monkeypatch.setenv("SCRIMMAGE_CONFIG", str(tmp_path_factory.mktemp("config")))
    settings.set_override(None)
    settings.set_language_override(None)
    yield
    settings.set_override(None)
    settings.set_language_override(None)


@pytest.fixture
def units():
    """units("metric") sets the Units setting for this test (in its own settings file, so servers and CLIs the
    test starts see it too)."""
    from scrimmage import settings
    return lambda system: settings.save(units=system)


@pytest.fixture
def language():
    """language("en-GB") sets the Language setting for this test, as units() sets Units."""
    from scrimmage import settings
    return lambda tag: settings.save(language=tag)


@pytest.fixture
def ds_ports():
    """This computer's Driver Station ports for the test, against the other test processes running at once
    (fake_ds.ds_ports_lock); skip when they are taken all the same (fake_ds.skip_if_ds_ports_taken)."""
    from fake_ds import ds_ports_lock, skip_if_ds_ports_taken
    with ds_ports_lock():
        skip_if_ds_ports_taken()
        yield


def _no_freecad() -> bool:
    from scrimmage import freecad_tools
    try:
        return freecad_tools.find_freecad() is None
    except freecad_tools.FreeCADError:
        return True


from freecad_harness import fixtures_dir  # noqa: E402,F401  (session fixture; imported so every test module sees it)
