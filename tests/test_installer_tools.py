"""The Windows installer's payload and install step (tools/installer), without Inno Setup: constraints.txt pins
everything the installer installs, build.py's app list covers every folder the code reaches by path, and
postinstall.py installs offline (pip stubbed here; the opt-in end-to-end test stages and installs for real), copies
the examples to Documents once, takes over the Inventor-only installer's add-in, and removes only its own add-in."""
from __future__ import annotations

import importlib.metadata
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import uuid
from pathlib import Path

import pytest
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

from scrimmage import freecad_tools, installed, inventor_tools, robotcode

ROOT = Path(__file__).resolve().parent.parent
INSTALLER = ROOT / "tools" / "installer"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"scrimmage_installer_{name}", INSTALLER / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def build():
    return _load("build")


@pytest.fixture
def postinstall():
    return _load("postinstall")


@pytest.fixture(autouse=True)
def _no_real_freecad(tmp_path, monkeypatch):
    """postinstall's FreeCAD folder defaults to %APPDATA%\\FreeCAD, and the folder rule looks for an installed FreeCAD
    (this PC has one): neither is the real one here."""
    monkeypatch.setenv("APPDATA", str(tmp_path / "AppData" / "Roaming"))
    monkeypatch.setattr(freecad_tools, "installed_version", lambda: None)


def _pins() -> dict[str, str]:
    pins = {}
    for line in (INSTALLER / "constraints.txt").read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        name, sep, version = line.partition("==")
        assert sep and version.strip(), f"constraints.txt: not a name==version line: {line!r}"
        pins[canonicalize_name(name.strip())] = version.strip()
    return pins


def _wanted(postinstall) -> list[tuple[Requirement, set[str]]]:
    """Every top-level requirement the installer installs, with the extras it asks of each."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    lockstep = tomllib.loads((ROOT / "lockstep" / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    reqs = list(project["dependencies"])
    for extra in ("mcp", "cad", "bench", "robotpy", "nt"):
        reqs += project["optional-dependencies"][extra]
    reqs += ["matplotlib", "setuptools", "wheel"] + list(lockstep["dependencies"]) + list(postinstall.ROBOT_PACKAGES)
    reqs += postinstall.robotpy_packages(ROOT)
    out = []
    for r in reqs:
        req = Requirement(r)
        out.append((req, set(req.extras)))
    return out


def test_every_vendor_is_installed_or_waits_by_name(postinstall):
    """Every vendor robotcode recognizes is installed with Robot code, by its PyPI name (as a vendor package or one
    of RobotPy's own), unless it waits for its WPILib 2027 release; a waiting one is never installed."""
    vendors = {postinstall.PYPI_NAMES.get(p, p) for p in robotcode._PIP_VENDORS}
    robotpy = {r.split("==")[0] for r in postinstall.robotpy_packages(ROOT)}
    installed = set(postinstall.ROBOT_PACKAGES) | robotpy
    waiting = set(postinstall.WAITING_VENDORS)
    assert waiting <= vendors and not waiting & installed
    assert vendors <= installed | waiting
    assert "robotpy-commands-v2" in installed


def test_robotpy_packages_are_the_lock_file_pins(postinstall):
    lock = tomllib.loads((ROOT / "tools" / "robotpy2027.toml").read_text(encoding="utf-8"))
    assert postinstall.robotpy_packages(ROOT) == [f"{n}=={lock['version']}" for n in lock["packages"]]


def test_constraints_pin_everything_the_installer_installs(postinstall):
    pins = _pins()
    env = {"sys_platform": "win32", "platform_system": "Windows", "platform_machine": "AMD64", "os_name": "nt",
           "python_version": "3.13", "python_full_version": "3.13.0", "implementation_name": "cpython",
           "platform_python_implementation": "CPython"}
    seen: set[str] = set()
    todo = _wanted(postinstall)
    while todo:
        req, extras = todo.pop()
        name = canonicalize_name(req.name)
        assert name in pins, f"constraints.txt doesn't pin {req.name} (needed for {req})"
        assert req.specifier.contains(pins[name], prereleases=True), f"{req} isn't met by {name}=={pins[name]}"
        key = f"{name}[{','.join(sorted(extras))}]"
        if key in seen:
            continue
        seen.add(key)
        # follow the dependencies of what the dev venv has at the pinned version (the same wheels)
        try:
            dist = importlib.metadata.distribution(req.name)
        except importlib.metadata.PackageNotFoundError:
            continue
        if dist.version != pins[name]:
            continue
        for r in dist.requires or ():
            sub = Requirement(r)
            if sub.marker is None or any(sub.marker.evaluate({**env, "extra": e}) for e in (extras or {""}) | {""}):
                todo.append((sub, set(sub.extras)))
    assert {"mujoco", "robotpy-hal", "wpilib", "robotpy-commands-v2", "matplotlib", "coacd",
            "setuptools"} <= {k.split("[")[0] for k in seen}
    # the pins are RobotPy 2027's, and no vendor that waits for its 2027 release is pinned
    lock = tomllib.loads((ROOT / "tools" / "robotpy2027.toml").read_text(encoding="utf-8"))
    assert pins["robotpy-hal"] == pins["wpilib"] == lock["version"]
    assert not {canonicalize_name(v) for v in postinstall.WAITING_VENDORS} & set(pins)


_REACH = re.compile(r"Path\(__file__\)\.resolve\(\)((?:\.parent)+|\.parents\[(\d)\])")
_NAMES = re.compile(r'\s*/\s*"([^"]+)"')


def _reaches() -> set[str]:
    """Each `Path(__file__)...parent(s) / "x" / "y"` in scrimmage/ that leaves the package, as "x/y" from the root
    (a reach kept in a variable, `root = Path(__file__)...`, is followed through `root / "x"` in that file)."""
    found = set()
    for py in (ROOT / "scrimmage").rglob("*.py"):
        text = py.read_text(encoding="utf-8")
        for m in _REACH.finditer(text):
            up = int(m.group(2)) + 1 if m.group(2) is not None else m.group(1).count(".parent")
            if py.parents[up - 1] != ROOT:
                continue
            names = []
            rest = text[m.end():]
            while (n := _NAMES.match(rest)):
                names.append(n.group(1))
                rest = rest[n.end():]
            if names:
                found.add("/".join(names))
                continue
            before = text[:m.start()].rsplit("\n", 1)[-1]
            if before.strip() == "return":   # installed._root(): the root itself, for the installer's marker
                continue
            var = re.search(r"(\w+)\s*=\s*$", before)
            assert var, f"{py}: a reach to the root that isn't followed by names or kept in a variable"
            for v in re.finditer(rf"\b{var.group(1)}((?:\s*/\s*\"[^\"]+\")+)", text):
                found.add("/".join(_NAMES.findall(v.group(1))))
    return found


def test_app_files_cover_checkout_reaches(build):
    reaches = _reaches()
    assert {"lockstep", "inventor/dist", "examples/bench", "docs/reference/bench.md", "freecad"} <= reaches, reaches
    for reach in reaches:
        assert any(reach == entry or reach.startswith(entry + "/") for entry in build.APP_FILES), \
            f"scrimmage reaches {reach}, which build.APP_FILES doesn't copy"
    for entry in build.APP_FILES:
        assert (ROOT / entry).exists(), entry
    assert {"scrimmage", "pyproject.toml", "LICENSE", "README.md"} <= set(build.APP_FILES)


def test_python_pin_file_well_formed(build):
    pin = build.python_pin()
    assert set(pin) == {"version", "sha256"}
    assert re.fullmatch(r"3\.13\.\d+", pin["version"]), pin
    assert re.fullmatch(r"[0-9a-f]{64}", pin["sha256"]), pin


def test_wheel_hashes_cover_exactly_the_pins(build):
    """wheels.sha256 holds one SHA-256 per pinned package, for that pin's version and a wheel the installer's
    Python (CPython 3.13, win_amd64) can install; and nothing else."""
    from packaging.tags import compatible_tags, cpython_tags
    from packaging.utils import parse_wheel_filename
    hashes, pins = build.wheel_hashes(), _pins()
    ok = set(cpython_tags((3, 13), platforms=["win_amd64"])) | set(compatible_tags((3, 13), "cp313", ["win_amd64"]))
    seen = {}
    for file, digest in hashes.items():
        assert re.fullmatch(r"[0-9a-f]{64}", digest), file
        name, version, _, tags = parse_wheel_filename(file)
        assert pins.get(name) == str(version), f"{file} isn't the version constraints.txt pins"
        assert tags & ok, f"{file} doesn't install on CPython 3.13 win_amd64"
        assert name not in seen, f"two wheels for {name}: {seen.get(name)}, {file}"
        seen[name] = file
    assert set(seen) == set(pins), f"pinned without a hash: {sorted(set(pins) - set(seen))}"


def test_check_wheels_finds_unpinned_changed_and_missing(build, tmp_path):
    good, changed, extra = (tmp_path / n for n in ("a-1.0-py3-none-any.whl", "b-1.0-py3-none-any.whl",
                                                   "c-1.0-py3-none-any.whl"))
    for w in (good, changed, extra):
        w.write_bytes(w.name.encode())
    (tmp_path / "scrimmage_lockstep-0.5.0-py3-none-any.whl").write_bytes(b"built here")   # never pinned
    pins = {good.name: build._sha256(good), changed.name: "0" * 64, "d-1.0-py3-none-any.whl": "1" * 64}
    problems = build.check_wheels(tmp_path, pins)
    assert len(problems) == 3
    assert any(extra.name in p and "isn't in" in p for p in problems)
    assert any(changed.name in p and "SHA-256" in p for p in problems)
    assert any("d-1.0" in p and "wasn't downloaded" in p for p in problems)
    del pins[changed.name], pins["d-1.0-py3-none-any.whl"]
    changed.unlink(), extra.unlink()
    assert build.check_wheels(tmp_path, pins) == []


def _root(tmp_path: Path) -> Path:
    root = tmp_path / "José Ortiz" / "Programs" / "Scrimmage"
    (root / "app" / "examples" / "bench").mkdir(parents=True)
    (root / "app" / "examples" / "bench" / "pinch_car.toml").write_text("original\n", encoding="utf-8")
    for folder, file in (("scenarios", "kitbot_auto.toml"), ("configs", "kitbot.toml")):
        (root / "app" / folder).mkdir(parents=True)
        (root / "app" / folder / file).write_text(f"{folder} original\n", encoding="utf-8")
    (root / "app" / "tools").mkdir(parents=True)
    shutil.copy2(ROOT / "tools" / "robotpy2027.toml", root / "app" / "tools" / "robotpy2027.toml")
    (root / "python" / "Scripts").mkdir(parents=True)
    _wheels(root)
    return root


def _wheels(root: Path) -> None:
    (root / "wheels").mkdir(exist_ok=True)
    (root / "wheels" / "constraints.txt").write_text("numpy==2.5.5\n", encoding="utf-8")
    (root / "wheels" / "scrimmage_lockstep-0.8.0-py3-none-any.whl").write_bytes(b"")


@pytest.fixture
def pip_calls(postinstall, monkeypatch):
    calls = []

    def fake(root, args, log):
        calls.append(list(args))
        return 0
    monkeypatch.setattr(postinstall, "_run_pip", fake)
    return calls


def test_postinstall_copies_examples_once(tmp_path, postinstall, pip_calls):
    root, documents = _root(tmp_path), tmp_path / "José Ortiz" / "Documents"
    argv = ["install", "--root", str(root), "--components", "scrimmage", "--documents", str(documents),
            "--plugins-to", str(tmp_path / "plugins")]
    assert postinstall.main(argv) == 0
    copied = documents / "Scrimmage" / "examples" / "bench" / "pinch_car.toml"
    assert copied.read_text(encoding="utf-8") == "original\n"
    assert (root / "app" / installed.MARKER).is_file()
    assert not (root / "wheels").exists()
    args = pip_calls[-1]
    assert args[:2] == ["install", "--no-index"]
    assert args[args.index("--find-links") + 1] == str(root / "wheels")
    assert args[args.index("--constraint") + 1] == str(root / "wheels" / "constraints.txt")
    assert args[args.index("-e") + 1] == f"{root / 'app'}[mcp,cad,bench]"
    assert "matplotlib" in args and not any("lockstep" in a or a in postinstall.ROBOT_PACKAGES for a in args)
    assert not any(a.startswith("robotpy-hal") for a in args)

    copied.write_text("changed by a student\n", encoding="utf-8")
    _wheels(root)
    assert postinstall.main(argv[:4] + ["scrimmage,robot"] + argv[5:]) == 0
    assert copied.read_text(encoding="utf-8") == "changed by a student\n"
    args = pip_calls[-1]
    assert args[args.index("-e") + 1] == f"{root / 'app'}[mcp,cad,bench,robotpy,nt]"
    assert str(root / "wheels" / "scrimmage_lockstep-0.8.0-py3-none-any.whl") in args
    assert set(postinstall.ROBOT_PACKAGES) <= set(args)
    assert set(postinstall.robotpy_packages(root / "app")) <= set(args)
    assert "wpilib==2027.1.0b1" in args


def test_postinstall_without_the_robotpy_lock_says_so(tmp_path, postinstall, pip_calls, capsys):
    root = _root(tmp_path)
    (root / "app" / "tools" / "robotpy2027.toml").unlink()
    argv = ["install", "--root", str(root), "--components", "scrimmage,robot", "--documents", str(tmp_path / "docs"),
            "--plugins-to", str(tmp_path / "plugins")]
    assert postinstall.main(argv) == 1
    assert "robotpy2027.toml" in capsys.readouterr().err
    assert pip_calls == [] and (root / "wheels").is_dir()


def test_postinstall_copies_scenarios_and_configs_beside_examples(tmp_path, postinstall, pip_calls):
    """The scenarios name ../configs and the configs ../examples, so all three go to Documents\\Scrimmage. An update
    from a version that copied only examples adds the other two; a folder already there is the student's."""
    root, documents = _root(tmp_path), tmp_path / "Documents"
    mine = documents / "Scrimmage" / "examples" / "mine.toml"
    mine.parent.mkdir(parents=True)
    mine.write_text("a student's\n", encoding="utf-8")       # an install that copied only examples
    argv = ["install", "--root", str(root), "--components", "scrimmage", "--documents", str(documents),
            "--plugins-to", str(tmp_path / "plugins")]
    assert postinstall.main(argv) == 0
    scrimmage = documents / "Scrimmage"
    assert postinstall.DOCUMENTS_FOLDERS == ("examples", "scenarios", "configs")
    assert (scrimmage / "scenarios" / "kitbot_auto.toml").read_text(encoding="utf-8") == "scenarios original\n"
    assert (scrimmage / "configs" / "kitbot.toml").read_text(encoding="utf-8") == "configs original\n"
    assert sorted(p.name for p in (scrimmage / "examples").iterdir()) == ["mine.toml"]    # left alone
    assert {p.name for p in scrimmage.iterdir() if p.name.startswith(".")} == {".mcp.json", ".claude"}   # no .new
    changed = scrimmage / "configs" / "kitbot.toml"
    changed.write_text("tuned by a student\n", encoding="utf-8")
    _wheels(root)
    assert postinstall.main(argv) == 0
    assert changed.read_text(encoding="utf-8") == "tuned by a student\n"


def test_app_holds_what_goes_to_documents(build, postinstall):
    assert set(postinstall.DOCUMENTS_FOLDERS) <= set(build.APP_FILES)


def test_postinstall_pip_failure_keeps_wheels_and_shows_log(tmp_path, postinstall, monkeypatch, capsys):
    root, documents = _root(tmp_path), tmp_path / "Documents"
    log = tmp_path / "install.log"

    def failing(root_, args, log_):
        log_.write_text("".join(f"line {i}\n" for i in range(40)) + "ERROR: No matching distribution\n",
                        encoding="utf-8")
        return 1
    monkeypatch.setattr(postinstall, "_run_pip", failing)
    rc = postinstall.main(["install", "--root", str(root), "--components", "scrimmage", "--documents", str(documents),
                           "--plugins-to", str(tmp_path / "plugins"), "--log", str(log)])
    err = capsys.readouterr().err
    assert rc == 1
    assert "ERROR: No matching distribution" in err and "line 21" in err and "line 20\n" not in err
    assert str(log) in err
    assert (root / "wheels").is_dir() and not (root / "app" / installed.MARKER).exists()
    assert not (documents / "Scrimmage").exists()


@pytest.mark.parametrize("components, failing, code, says, never", [
    # installing the add-in failed: exit 2, install it later
    ("scrimmage,inventor", "install", 2, "scrimmage inventor install", "scrimmage inventor uninstall"),
    # removing it (Inventor add-in unticked on an update) failed: exit 3, the add-in is still there
    ("scrimmage", "uninstall", 3, "scrimmage inventor uninstall", "scrimmage inventor install"),
])
def test_postinstall_inventor_step_failure_says_what_failed(tmp_path, postinstall, pip_calls, monkeypatch, capsys,
                                                            components, failing, code, says, never):
    root, documents, plugins = _root(tmp_path), tmp_path / "Documents", tmp_path / "plugins"
    ran = []
    monkeypatch.setattr(postinstall, "_run_inventor", lambda root_, action, *a: ran.append(action) or 1)
    monkeypatch.setattr(postinstall, "_ours", lambda root_, bundle: True)
    (plugins / postinstall.BUNDLE).mkdir(parents=True)
    rc = postinstall.main(["install", "--root", str(root), "--components", components, "--documents",
                           str(documents), "--plugins-to", str(plugins)])
    out, err = capsys.readouterr()
    assert ran == [failing] and rc == code, (ran, rc, err)
    assert says in err and never not in err, err
    word = "install" if failing == "install" else "remove"
    assert f"ADDON-FAILED inventor {word} see {root / 'install.log'}\n" in out, out
    if failing == "uninstall":
        assert "run the Scrimmage installer again" in err and "isn't installed" not in err
    assert (root / "app" / installed.MARKER).is_file() and not (root / "wheels").exists()   # Scrimmage installed


def test_scrimmage_executable_in_scripts_beside_a_base_python(tmp_path, monkeypatch):
    """The installer's Python is a base install: its console scripts are in python\\Scripts, not beside python.exe."""
    (tmp_path / "python" / "Scripts").mkdir(parents=True)
    exe = tmp_path / "python" / "Scripts" / "scrimmage.exe"
    exe.write_bytes(b"")
    monkeypatch.setattr(sys, "executable", str(tmp_path / "python" / "python.exe"))
    assert inventor_tools.scrimmage_executable() == exe.resolve()


@pytest.mark.skipif(sys.platform != "win32", reason="the Apps list is the Windows registry")
def test_postinstall_inventor_takeover_and_uninstall_rule(tmp_path, postinstall, pip_calls, monkeypatch):
    import winreg
    root, documents, plugins = _root(tmp_path), tmp_path / "Documents", tmp_path / "plugins"
    ours = root / "python" / "Scripts" / "scrimmage.exe"
    bundle = plugins / inventor_tools.BUNDLE
    key = f"ScrimmageInventorTest-{uuid.uuid4().hex[:8]}"
    path = inventor_tools.APPS_LIST + "\\" + key
    # inventor_tools as the installed Python runs it, minus the Inventor check; the Scrimmage it names is ours
    monkeypatch.setattr(inventor_tools, "_check_computer", lambda program_files: None)
    monkeypatch.setattr(inventor_tools, "scrimmage_executable", lambda: ours)
    ran = []

    def run_inventor(root_, action, plugins_to, key_, log):
        ran.append(action)
        monkeypatch.setattr(sys, "argv", ["-c", action, str(plugins_to), key_])
        exec(compile(postinstall.INVENTOR_SCRIPT, "<inventor>", "exec"), {"__name__": "__main__"})
        return 0
    monkeypatch.setattr(postinstall, "_run_inventor", run_inventor)

    def key_exists() -> bool:
        try:
            winreg.OpenKey(winreg.HKEY_CURRENT_USER, path).Close()
            return True
        except FileNotFoundError:
            return False

    def install(components: str) -> int:
        _wheels(root)
        return postinstall.main(["install", "--root", str(root), "--components", components, "--documents",
                                 str(documents), "--plugins-to", str(plugins), "--key", key])

    def settings(names: Path) -> None:
        (bundle / "Contents").mkdir(parents=True, exist_ok=True)
        (bundle / "Contents" / inventor_tools.SETTINGS).write_text(json.dumps({"scrimmage": str(names)}),
                                                                   encoding="utf-8")
    try:
        # the Inventor-only installer's add-in and Apps entry, taken over
        settings(tmp_path / "elsewhere" / "scrimmage.exe")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as k:
            winreg.SetValueEx(k, "InstallLocation", 0, winreg.REG_SZ, str(bundle))
        assert install("scrimmage,inventor") == 0
        assert ran == ["install"] and not key_exists()
        names = json.loads((bundle / "Contents" / inventor_tools.SETTINGS).read_text(encoding="utf-8"))["scrimmage"]
        assert Path(names) == ours
        assert all((bundle / "Contents" / f).is_file() for f in inventor_tools.ADDIN_FILES)

        # unticked on an update: ours is removed
        assert install("scrimmage") == 0
        assert ran == ["install", "uninstall"] and not bundle.exists()

        # someone else's add-in (the Inventor-only installer's, or another Scrimmage's) is left alone
        settings(tmp_path / "elsewhere" / "scrimmage.exe")
        assert install("scrimmage") == 0
        assert postinstall.main(["uninstall", "--root", str(root), "--plugins-to", str(plugins), "--key", key]) == 0
        assert ran == ["install", "uninstall"] and (bundle / "Contents" / inventor_tools.SETTINGS).is_file()

        # the full installer's uninstall removes its own
        settings(ours)
        assert postinstall.main(["uninstall", "--root", str(root), "--plugins-to", str(plugins), "--key", key]) == 0
        assert ran == ["install", "uninstall", "uninstall"] and not bundle.exists()
    finally:
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
        except FileNotFoundError:
            pass


@pytest.fixture
def short_home():
    """A user folder with a space and a non-ASCII letter, as short a path as a real one (C:\\Users\\José Ortiz): the
    deepest example file is ~140 characters below the install folder, and pytest's tmp_path would pass MAX_PATH."""
    top = Path(tempfile.mkdtemp(prefix="si-"))
    yield top / "José Ortiz"
    shutil.rmtree(top, ignore_errors=True)


@pytest.mark.skipif(not os.environ.get("SCRIMMAGE_INSTALLER_E2E"), reason="downloads ~hundreds of MB")
def test_end_to_end_stage_install_update(tmp_path, build, short_home):
    out = build.stage(tmp_path / "out")
    home = short_home
    root, documents = home / "Programs" / "Scrimmage", home / "Documents"
    for d in ("Roaming", "Local", "plugins"):
        (home / d).mkdir(parents=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PIP_", "PYTHON", "VIRTUAL_ENV"))}
    # no network for the install: an unreachable index and proxy (postinstall.py drops PIP_* itself; the proxy stays)
    nowhere = "http://127.0.0.1:9"
    env.update(PIP_INDEX_URL=nowhere + "/simple", HTTP_PROXY=nowhere, HTTPS_PROXY=nowhere, APPDATA=str(home / "Roaming"),
               LOCALAPPDATA=str(home / "Local"), SCRIMMAGE_FOLDERS=str(home / "Local" / "folders.json"),
               SCRIMMAGE_CACHE=str(home / "Local" / "cache"), PYTHONIOENCODING="utf-8")
    python = root / "python" / "python.exe"
    # FreeCAD 1.1 "installed" (an empty freecadcmd.exe) only in a tmp program folder, never the real one on this PC
    freecad_to = home / "Roaming" / "FreeCAD"
    (home / "Local" / "Programs" / "FreeCAD 1.1" / "bin").mkdir(parents=True)
    (home / "Local" / "Programs" / "FreeCAD 1.1" / "bin" / "freecadcmd.exe").write_bytes(b"")
    (home / "Empty").mkdir()
    env.update(ProgramFiles=str(home / "Empty"), ProgramW6432=str(home / "Empty"))

    def lay_out() -> None:
        """What the installer does on every install and update: python\\ and app\\ fresh, the wheels beside them."""
        for d in ("python", "app"):
            shutil.rmtree(root / d, ignore_errors=True)
        for d in ("python", "app", "wheels"):
            shutil.copytree(out / d, root / d)
        shutil.copy2(out / "postinstall.py", root / "postinstall.py")

    def install(components: str) -> None:
        r = subprocess.run([str(python), str(root / "postinstall.py"), "install", "--root", str(root), "--components",
                            components, "--documents", str(documents), "--plugins-to", str(home / "plugins"),
                            "--freecad-to", str(freecad_to),
                            "--key", f"ScrimmageInventorTest-{uuid.uuid4().hex[:8]}"],
                           env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
        assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]

    def lockstep() -> subprocess.CompletedProcess:
        return subprocess.run([str(python), "-c", "import scrimmage_lockstep"], env=env, capture_output=True,
                              text=True, encoding="utf-8", errors="replace")

    lay_out()
    install("scrimmage,robot")
    assert (root / "app" / installed.MARKER).is_file() and not (root / "wheels").exists()
    def bench_run() -> None:
        r = subprocess.run([str(root / "python" / "Scripts" / "scrimmage.exe"), "bench", "run",
                            str(root / "app" / "examples" / "bench" / "pinch_car.toml")], env=env, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", cwd=documents)
        assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]

    def postinstall_run(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run([str(python), str(root / "postinstall.py"), *args], env=env, capture_output=True,
                              text=True, encoding="utf-8", errors="replace")

    def modify(add: str, remove: str) -> None:
        r = postinstall_run("modify", "--root", str(root), "--add", add, "--remove", remove, "--documents",
                            str(documents), "--plugins-to", str(home / "plugins"),
                            "--freecad-to", str(freecad_to), "--key", f"ScrimmageInventorTest-{uuid.uuid4().hex[:8]}")
        assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]

    def status() -> str:
        r = postinstall_run("status", "--root", str(root), "--plugins-to", str(home / "plugins"),
                            "--freecad-to", str(freecad_to))
        assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
        return r.stdout.strip()

    bench_run()
    assert lockstep().returncode == 0, lockstep().stderr
    example = documents / "Scrimmage" / "examples" / "bench" / "pinch_car.toml"
    example.write_text(example.read_text(encoding="utf-8") + "# a student's edit\n", encoding="utf-8")

    lay_out()
    install("scrimmage")
    assert lockstep().returncode != 0
    assert example.read_text(encoding="utf-8").endswith("# a student's edit\n")
    assert (root / "app" / installed.MARKER).is_file()

    # add and remove Robot code in place: python\ is not replaced, and removing leaves what the base needs
    keep = root / "python" / "keep.txt"
    keep.write_text("not replaced\n", encoding="utf-8")
    assert status() == ""

    def distributions() -> set[str]:
        r = subprocess.run([str(python), "-m", "pip", "list", "--format=json"], env=env, capture_output=True,
                           text=True, encoding="utf-8", errors="replace")
        assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
        return {d["name"].lower().replace("_", "-") for d in json.loads(r.stdout)}
    before = distributions()
    shutil.copytree(out / "wheels", root / "wheels")
    modify("robot", "")
    assert not (root / "wheels").exists()
    assert status() == "robot"
    assert lockstep().returncode == 0, lockstep().stderr
    assert keep.is_file()
    added = distributions() - before
    assert before <= distributions() and "scrimmage-lockstep" in added, sorted(added)
    assert any(n.startswith(("wpilib", "robotpy")) for n in added), sorted(added)

    modify("", "robot")
    assert lockstep().returncode != 0
    assert keep.is_file()
    after = distributions()
    print("\nRobot code added:", sorted(added))
    print("Left after removal (should be empty):", sorted(added & after))
    print("Missing after removal (should be empty):", sorted(before - after))
    print("Extra after removal (should be empty):", sorted(after - before))
    assert after == before, (sorted(after - before), sorted(before - after))
    r = subprocess.run([str(python), "-m", "pip", "check"], env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    bench_run()
    assert status() == ""

    # the FreeCAD add-on: added, removed, added again, and removed by uninstall; the marker names this Scrimmage
    package = freecad_to / "v1-1" / "Mod" / "Scrimmage" / "package.xml"
    marker = package.parent / "INSTALLED_BY.json"
    modify("freecad", "")
    assert package.is_file(), list(freecad_to.rglob("*"))[:20]
    assert json.loads(marker.read_text(encoding="utf-8")) == {"scrimmage": str(root / "python" / "Scripts" / "scrimmage.exe")}
    assert "freecad" in status().split(",")
    modify("", "freecad")
    assert not package.parent.exists() and status() == ""
    modify("freecad", "")
    assert package.is_file() and "freecad" in status()
    # Claude Code in Documents\Scrimmage finds this Scrimmage's server (#303), and uninstall takes it out
    mcp = documents / "Scrimmage" / ".mcp.json"
    assert json.loads(mcp.read_text(encoding="utf-8"))["mcpServers"]["scrimmage"]["command"] == str(python)
    assert (documents / "Scrimmage" / ".claude" / "settings.json").is_file()
    r = postinstall_run("uninstall", "--root", str(root), "--plugins-to", str(home / "plugins"), "--freecad-to",
                        str(freecad_to), "--key", f"ScrimmageInventorTest-{uuid.uuid4().hex[:8]}",
                        "--documents", str(documents))
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    assert not package.parent.exists() and not mcp.exists()


_DRIVER = r'''
import importlib.util, sys
spec = importlib.util.spec_from_file_location("postinstall", sys.argv[1])
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)
p._run_pip = lambda root, args, log: 0
def inventor(root, action, plugins_to, key, log):
    print("Installed the Inventor add-in in C:/Users/王伟/AppData/Roaming/Autodesk/ApplicationPlugins")
    print("warning for 王伟", file=sys.stderr)
    return 0
p._run_inventor = inventor
sys.exit(p.main(sys.argv[2:]))
'''


def test_postinstall_output_never_fails_on_a_user_name(tmp_path):
    """The installer may read postinstall's output through a pipe, where Python's default encoding is the ANSI code
    page: a user name outside it (王伟) in a path postinstall prints must not fail the install."""
    root = _root(tmp_path)
    driver = tmp_path / "driver.py"
    driver.write_text(_DRIVER, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
    r = subprocess.run([sys.executable, str(driver), str(INSTALLER / "postinstall.py"), "install", "--root", str(root),
                        "--components", "scrimmage,inventor", "--documents", str(tmp_path / "Documents"),
                        "--plugins-to", str(tmp_path / "plugins"), "--key", "ScrimmageInventorTest-unused"],
                       capture_output=True, env=env)
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")
    assert "王伟" in r.stdout.decode("utf-8") and "王伟" in r.stderr.decode("utf-8")
    assert not (root / "wheels").exists()


def _installed_root(tmp_path: Path) -> Path:
    root = _root(tmp_path)
    (root / "python" / "python.exe").write_bytes(b"")
    (root / "app" / "INSTALLED_BY_SETUP").write_text("x\n", encoding="utf-8")
    return root


def _bundle(plugins: Path, names: Path) -> None:
    (plugins / "Scrimmage.bundle" / "Contents").mkdir(parents=True)
    (plugins / "Scrimmage.bundle" / "Contents" / "settings.json").write_text(
        json.dumps({"scrimmage": str(names)}), encoding="utf-8")


def _freecad_copy(freecad: Path, names: Path | None, version: str = "v1-1") -> Path:
    """An installed copy of the FreeCAD add-on in freecad\\<version>\\Mod whose marker names `names`."""
    copy = (freecad / version / "Mod" if version else freecad / "Mod") / "Scrimmage"
    copy.mkdir(parents=True)
    (copy / "package.xml").write_text("<package/>\n", encoding="utf-8")
    (copy / freecad_tools.MARKER).write_text(json.dumps({"scrimmage": str(names) if names else None}),
                                              encoding="utf-8")
    return copy


def test_status_reports_parts_from_the_computer(tmp_path, postinstall, capsys):
    root, plugins, freecad = _installed_root(tmp_path), tmp_path / "plugins", tmp_path / "FreeCAD"
    plugins.mkdir()
    assert postinstall.installed_parts(root, plugins, freecad) == []
    (root / "python" / "Lib" / "site-packages" / "scrimmage_lockstep-0.12.0.dist-info").mkdir(parents=True)
    assert postinstall.installed_parts(root, plugins, freecad) == ["robot"]
    _bundle(plugins, root / "python" / "Scripts" / "scrimmage.exe")
    assert postinstall.installed_parts(root, plugins, freecad) == ["robot", "inventor"]
    assert postinstall.main(["status", "--root", str(root), "--plugins-to", str(plugins), "--freecad-to",
                             str(freecad)]) == 0
    assert capsys.readouterr().out.strip() == "robot,inventor"
    other = tmp_path / "other"
    other.mkdir()
    _bundle(other, tmp_path / "elsewhere" / "scrimmage.exe")
    assert postinstall.installed_parts(root, other, freecad) == ["robot"]


def test_status_reports_freecad_only_for_an_owned_copy(tmp_path, postinstall, capsys):
    root, plugins, freecad = _installed_root(tmp_path), tmp_path / "plugins", tmp_path / "FreeCAD"
    plugins.mkdir()
    argv = ["status", "--root", str(root), "--plugins-to", str(plugins), "--freecad-to", str(freecad)]
    copy = _freecad_copy(freecad, root / "python" / "Scripts" / "scrimmage.exe")
    assert postinstall.main(argv) == 0
    assert capsys.readouterr().out == "freecad\n"
    shutil.rmtree(copy)
    _freecad_copy(freecad, tmp_path / "elsewhere" / "scrimmage.exe")      # another Scrimmage's
    _freecad_copy(freecad, None, version="")                              # a git checkout's (no scrimmage.exe)
    assert postinstall.main(argv) == 0
    assert capsys.readouterr().out == "\n"
    (root / "python" / "Lib" / "site-packages" / "scrimmage_lockstep-0.12.0.dist-info").mkdir(parents=True)
    _bundle(plugins, root / "python" / "Scripts" / "scrimmage.exe")
    _freecad_copy(freecad, root / "python" / "Scripts" / "scrimmage.exe", version="v1-2")
    assert postinstall.main(argv) == 0
    assert capsys.readouterr().out == "robot,inventor,freecad\n"


def test_status_says_a_broken_install_is_broken(tmp_path, postinstall, capsys):
    root = _installed_root(tmp_path)
    argv = ["status", "--root", str(root), "--plugins-to", str(tmp_path / "plugins")]
    (root / "app" / "INSTALLED_BY_SETUP").unlink()
    assert postinstall.main(argv) == 1
    assert "INSTALLED_BY_SETUP" in capsys.readouterr().err
    (root / "app" / "INSTALLED_BY_SETUP").write_text("x\n", encoding="utf-8")
    (root / "python" / "python.exe").unlink()
    assert postinstall.main(argv) == 1
    assert "python.exe" in capsys.readouterr().err


def _freecad_dir(root: Path) -> Path:
    return root.parent / "FreeCAD"


def _modify(root: Path, plugins: Path, add: str, remove: str, *extra: str) -> list[str]:
    return ["modify", "--root", str(root), "--add", add, "--remove", remove, "--documents", str(root.parent / "Docs"),
            "--plugins-to", str(plugins), "--freecad-to", str(_freecad_dir(root)), *extra]


def test_modify_adds_robot_with_installs_pip_arguments(tmp_path, postinstall, pip_calls):
    root, plugins = _installed_root(tmp_path), tmp_path / "plugins"
    assert postinstall.main(["install", "--root", str(root), "--components", "scrimmage,robot", "--documents",
                             str(tmp_path / "Docs"), "--plugins-to", str(plugins)]) == 0
    from_install = pip_calls[-1]
    _wheels(root)
    assert postinstall.main(_modify(root, plugins, "robot", "")) == 0
    assert pip_calls[-1] == from_install
    assert not (root / "wheels").exists()


def test_modify_add_robot_failure_keeps_wheels_and_says_repair(tmp_path, postinstall, monkeypatch, capsys):
    root, plugins = _installed_root(tmp_path), tmp_path / "plugins"
    log = tmp_path / "install.log"

    def failing(root_, args, log_):
        with open(log_, "a", encoding="utf-8") as f:
            f.write("ERROR: No matching distribution\n")
        return 1
    monkeypatch.setattr(postinstall, "_run_pip", failing)
    assert postinstall.main(_modify(root, plugins, "robot", "", "--log", str(log))) == 1
    err = capsys.readouterr().err
    assert "Adding Robot code failed" in err and "choose Repair" in err
    assert "ERROR: No matching distribution" in err and str(log) in err
    assert (root / "wheels").is_dir()
    # the lockstep wheel missing: also exit 1, and Repair
    for wheel in (root / "wheels").glob("scrimmage_lockstep-*.whl"):
        wheel.unlink()
    assert postinstall.main(_modify(root, plugins, "robot", "", "--log", str(log))) == 1
    err = capsys.readouterr().err
    assert "scrimmage_lockstep" in err and "choose Repair" in err
    assert (root / "wheels").is_dir()


def test_modify_inventor_add_and_remove(tmp_path, postinstall, pip_calls, monkeypatch, capsys):
    root, plugins = _installed_root(tmp_path), tmp_path / "plugins"
    actions, result = [], [0]

    def fake(root, action, plugins_to, key, log):
        actions.append(action)
        return result[0]
    monkeypatch.setattr(postinstall, "_run_inventor", fake)
    assert postinstall.main(_modify(root, plugins, "inventor", "")) == 0
    assert actions == ["install"]
    _bundle(plugins, root / "python" / "Scripts" / "scrimmage.exe")
    assert postinstall.main(_modify(root, plugins, "", "inventor")) == 0
    assert actions == ["install", "uninstall"]
    capsys.readouterr()
    result[0] = 2
    assert postinstall.main(_modify(root, plugins, "inventor", "")) == 2
    assert "ADDON-FAILED inventor install " in capsys.readouterr().out
    result[0] = 1
    assert postinstall.main(_modify(root, plugins, "", "inventor")) == 3
    assert "ADDON-FAILED inventor remove " in capsys.readouterr().out
    assert pip_calls == []


def test_modify_refuses_a_broken_install(tmp_path, postinstall, pip_calls, capsys):
    root = _installed_root(tmp_path)
    (root / "python" / "python.exe").unlink()
    assert postinstall.main(_modify(root, tmp_path / "plugins", "robot", "")) == 1
    assert "Repair" in capsys.readouterr().err
    assert pip_calls == []


def test_modify_with_nothing_to_change_does_nothing(tmp_path, postinstall, pip_calls, monkeypatch):
    root = _installed_root(tmp_path)
    called = []
    monkeypatch.setattr(postinstall, "_run_inventor", lambda *a: called.append(a) or 0)
    assert postinstall.main(_modify(root, tmp_path / "plugins", "", "")) == 0
    assert pip_calls == [] and called == []


def test_modify_appends_to_the_log(tmp_path, postinstall, pip_calls):
    root = _installed_root(tmp_path)
    (root / "install.log").write_text("before\n", encoding="utf-8")
    assert postinstall.main(_modify(root, tmp_path / "plugins", "robot", "")) == 0
    lines = (root / "install.log").read_text(encoding="utf-8").splitlines()
    assert lines[0] == "before" and any(line.startswith("Scrimmage modify") for line in lines)


def test_modify_rejects_unknown_parts(tmp_path, postinstall, pip_calls, capsys):
    root = _installed_root(tmp_path)
    assert postinstall.main(_modify(root, tmp_path / "plugins", "scrimmage", "")) == 1
    assert "robot, inventor and freecad" in capsys.readouterr().err
    assert postinstall.main(_modify(root, tmp_path / "plugins", "", "bogus")) == 1
    assert postinstall.main(_modify(root, tmp_path / "plugins", "freecad", "freecad")) == 1
    assert pip_calls == []


def test_modify_freecad_add_and_remove(tmp_path, postinstall, pip_calls, monkeypatch, capsys):
    root, plugins = _installed_root(tmp_path), tmp_path / "plugins"
    freecad = _freecad_dir(root)
    actions, result = [], [0]

    def fake(root_, action, freecad_to, log):
        actions.append((action, freecad_to))
        if result[0]:
            print("FreeCAD's folder is locked", file=sys.stderr)
        return result[0]
    monkeypatch.setattr(postinstall, "_run_freecad", fake)
    monkeypatch.setattr(postinstall, "_run_inventor", lambda *a: pytest.fail("the Inventor add-in isn't asked for"))
    assert postinstall.main(_modify(root, plugins, "freecad", "")) == 0
    assert actions == [("install", freecad)]
    # nothing of ours to remove: nothing runs
    assert postinstall.main(_modify(root, plugins, "", "freecad")) == 0
    assert actions == [("install", freecad)]
    _freecad_copy(freecad, root / "python" / "Scripts" / "scrimmage.exe")
    assert postinstall.main(_modify(root, plugins, "", "freecad")) == 0
    assert [a for a, _ in actions] == ["install", "uninstall"]
    capsys.readouterr()
    result[0] = 2
    assert postinstall.main(_modify(root, plugins, "freecad", "")) == 2
    out, err = capsys.readouterr()
    assert "ADDON-FAILED freecad install FreeCAD's folder is locked\n" in out
    assert "The FreeCAD add-on step didn't finish (above). Run the Scrimmage installer again, or in the Scrimmage " \
           "terminal run: scrimmage freecad install" in err
    result[0] = 1
    assert postinstall.main(_modify(root, plugins, "", "freecad")) == 3
    out, err = capsys.readouterr()
    assert "ADDON-FAILED freecad remove FreeCAD's folder is locked\n" in out
    assert "Removing the FreeCAD add-on didn't finish (above). Run the Scrimmage installer again, or in the " \
           "Scrimmage terminal run: scrimmage freecad uninstall" in err
    assert "Inventor" not in err
    assert pip_calls == []


def _install_argv(root: Path, components: str, plugins: Path, freecad: Path) -> list[str]:
    return ["install", "--root", str(root), "--components", components, "--documents", str(root.parent / "Docs"),
            "--plugins-to", str(plugins), "--freecad-to", str(freecad)]


def test_both_addons_fail_each_named_with_its_reason(tmp_path, postinstall, pip_calls, monkeypatch, capsys):
    root, plugins, freecad = _root(tmp_path), tmp_path / "plugins", tmp_path / "FreeCAD"
    ran = []

    def inventor(root_, action, plugins_to, key, log):
        ran.append(("inventor", action))
        print("Inventor busy\nclose it", file=sys.stderr)
        return 2

    def freecad_(root_, action, freecad_to, log):
        ran.append(("freecad", action))
        print("disk full", file=sys.stderr)
        return 2
    monkeypatch.setattr(postinstall, "_run_inventor", inventor)
    monkeypatch.setattr(postinstall, "_run_freecad", freecad_)
    assert postinstall.main(_install_argv(root, "scrimmage,inventor,freecad", plugins, freecad)) == 2
    out, err = capsys.readouterr()
    assert ran == [("inventor", "install"), ("freecad", "install")]
    failed = [line for line in out.splitlines() if line.startswith("ADDON-FAILED")]
    assert failed == ["ADDON-FAILED inventor install Inventor busy close it", "ADDON-FAILED freecad install disk full"]
    assert "Scrimmage is installed, but the Inventor add-in step didn't finish (above)." in err
    assert "Scrimmage is installed, but the FreeCAD add-on step didn't finish (above). Run the Scrimmage installer " \
           "again, or in the Scrimmage terminal run: scrimmage freecad install" in err
    assert (root / "app" / installed.MARKER).is_file() and not (root / "wheels").exists()   # Scrimmage installed


def test_an_addon_install_failure_wins_over_a_removal_failure(tmp_path, postinstall, pip_calls, monkeypatch, capsys):
    """Exit 2 when an add-on install failed, even when the other add-on's removal failed too; 3 for removals only."""
    root, plugins, freecad = _root(tmp_path), tmp_path / "plugins", tmp_path / "FreeCAD"
    monkeypatch.setattr(postinstall, "_ours", lambda root_, bundle: True)
    (plugins / postinstall.BUNDLE).mkdir(parents=True)
    monkeypatch.setattr(postinstall, "_run_inventor", lambda *a: 2)
    monkeypatch.setattr(postinstall, "_run_freecad", lambda *a: 2)
    assert postinstall.main(_install_argv(root, "scrimmage,freecad", plugins, freecad)) == 2
    out, err = capsys.readouterr()
    log = root / "install.log"
    assert f"ADDON-FAILED inventor remove see {log}\n" in out and f"ADDON-FAILED freecad install see {log}\n" in out
    assert "Scrimmage is installed, but removing its Inventor add-in didn't finish (above)." in err
    assert "Scrimmage is installed, but the FreeCAD add-on step didn't finish (above)." in err
    _wheels(root)
    _freecad_copy(freecad, root / "python" / "Scripts" / "scrimmage.exe")
    assert postinstall.main(_install_argv(root, "scrimmage", plugins, freecad)) == 3
    out, err = capsys.readouterr()
    assert "ADDON-FAILED inventor remove" in out and "ADDON-FAILED freecad remove" in out
    assert "Scrimmage is installed, but removing the FreeCAD add-on didn't finish (above). Run the Scrimmage " \
           "installer again, or in the Scrimmage terminal run: scrimmage freecad uninstall" in err


def test_addon_failed_line_survives_any_reason(capsys, postinstall):
    postinstall._addon_failed("freecad", "install", "  Couldn't write C:\\Users\\Jürgen's\r\nfolder\rnow\n")
    out = capsys.readouterr().out
    assert out == "ADDON-FAILED freecad install Couldn't write C:\\Users\\Jürgen's folder now\n"
    assert "\r" not in out and out.count("\n") == 1
    postinstall._addon_failed("inventor", "remove", "\n", log=Path("C:/x/install.log"))
    assert capsys.readouterr().out == f"ADDON-FAILED inventor remove see {Path('C:/x/install.log')}\n"


_STUB_FREECAD_TOOLS = '''
ADDON_NAME = "Scrimmage"
def mod_dirs(base):
    return [base / "Mod"]
def owned_by(copy, owner):
    return copy.is_dir()
'''


def test_freecad_copies_are_found_by_a_python_started_before_pip(tmp_path):
    """install's Python started before pip wrote the editable install's .pth (python\\ is fresh on every update), so
    it can't import scrimmage from site-packages: postinstall finds this Scrimmage's in root\\app instead."""
    root, freecad = _installed_root(tmp_path), tmp_path / "FreeCAD"
    (root / "app" / "scrimmage").mkdir()
    (root / "app" / "scrimmage" / "__init__.py").write_text("", encoding="utf-8")
    (root / "app" / "scrimmage" / "freecad_tools.py").write_text(_STUB_FREECAD_TOOLS, encoding="utf-8")
    (freecad / "Mod" / "Scrimmage").mkdir(parents=True)
    r = subprocess.run([sys.executable, "-I", "-S", str(INSTALLER / "postinstall.py"), "status", "--root", str(root),
                        "--plugins-to", str(tmp_path / "plugins"), "--freecad-to", str(freecad)],
                       capture_output=True, text=True, encoding="utf-8")
    assert (r.returncode, r.stdout) == (0, "freecad\n"), r.stderr


def test_install_without_freecad_removes_only_the_owned_copy(tmp_path, postinstall, pip_calls, monkeypatch):
    root, plugins, freecad = _root(tmp_path), tmp_path / "plugins", tmp_path / "FreeCAD"
    ran = []
    monkeypatch.setattr(postinstall, "_run_freecad", lambda root_, action, freecad_to, log: ran.append(
        (action, freecad_to)) or 0)
    assert postinstall.main(_install_argv(root, "scrimmage,freecad", plugins, freecad)) == 0
    assert ran == [("install", freecad)]
    # unticked on an update, someone else's copy only: nothing to run
    _freecad_copy(freecad, tmp_path / "elsewhere" / "scrimmage.exe")
    _wheels(root)
    assert postinstall.main(_install_argv(root, "scrimmage", plugins, freecad)) == 0
    assert ran == [("install", freecad)]
    # ours as well: it is removed
    _freecad_copy(freecad, root / "python" / "Scripts" / "scrimmage.exe", version="v1-2")
    _wheels(root)
    assert postinstall.main(_install_argv(root, "scrimmage", plugins, freecad)) == 0
    assert ran == [("install", freecad), ("uninstall", freecad)]


def test_freecad_copies_that_cant_be_inspected_are_removed_by_the_script(tmp_path, postinstall, pip_calls,
                                                                         monkeypatch, capsys):
    """Looking for this Scrimmage's copies failing (any exception, not only ImportError) never rolls Scrimmage back:
    the removal runs anyway (FREECAD_SCRIPT only removes copies naming this Scrimmage) and status says not installed."""
    root, plugins, freecad = _root(tmp_path), tmp_path / "plugins", tmp_path / "FreeCAD"
    (root / "python").mkdir(parents=True, exist_ok=True)
    (root / "python" / "python.exe").write_bytes(b"")
    ran = []
    monkeypatch.setattr(postinstall, "_run_freecad", lambda root_, action, freecad_to, log: ran.append(
        (action, freecad_to)) or 0)

    def broken(*a, **k):
        raise RuntimeError("the FreeCAD folder couldn't be read")
    monkeypatch.setattr(freecad_tools, "mod_dirs", broken)
    assert postinstall._freecad_owned(root, freecad) is None
    _wheels(root)
    assert postinstall.main(_install_argv(root, "scrimmage", plugins, freecad)) == 0     # unticked on an update
    assert ran == [("uninstall", freecad)]
    assert "ADDON-FAILED" not in capsys.readouterr().out
    assert postinstall.main(["status", "--root", str(root), "--plugins-to", str(plugins), "--freecad-to",
                             str(freecad)]) == 0
    assert capsys.readouterr().out == "\n"


@pytest.mark.parametrize("script", ["INVENTOR_SCRIPT", "FREECAD_SCRIPT"])
def test_addon_scripts_say_when_scrimmage_cant_be_loaded(script, tmp_path, postinstall):
    """The add-on scripts run by the installed Python: Scrimmage failing to import is exit 2 with a short message,
    not a traceback."""
    (tmp_path / "scrimmage").mkdir()
    (tmp_path / "scrimmage" / "__init__.py").write_text("raise RuntimeError('a broken install')\n", encoding="utf-8")
    r = subprocess.run([sys.executable, "-c", getattr(postinstall, script), "install", str(tmp_path / "to"), "x"],
                       capture_output=True, text=True, encoding="utf-8", cwd=tmp_path)     # -c: cwd's scrimmage first
    assert r.returncode == 2
    assert r.stderr.strip() == "Couldn't load Scrimmage: a broken install"


def test_uninstall_removes_owned_freecad_copies(tmp_path, postinstall, monkeypatch, capsys):
    root, plugins, freecad = _installed_root(tmp_path), tmp_path / "plugins", tmp_path / "FreeCAD"
    argv = ["uninstall", "--root", str(root), "--plugins-to", str(plugins), "--freecad-to", str(freecad)]
    ran = []
    result = [0]
    monkeypatch.setattr(postinstall, "_run_freecad", lambda root_, action, freecad_to, log: ran.append(
        (action, freecad_to)) or result[0])
    assert postinstall.main(argv) == 0 and ran == []          # nothing of ours
    _freecad_copy(freecad, root / "python" / "Scripts" / "scrimmage.exe")
    assert postinstall.main(argv) == 0 and ran == [("uninstall", freecad)]
    # the Inventor add-in's removal failing doesn't stop FreeCAD's
    _bundle(plugins, root / "python" / "Scripts" / "scrimmage.exe")
    monkeypatch.setattr(postinstall, "_run_inventor", lambda *a: 2)
    assert postinstall.main(argv) == 1 and ran == [("uninstall", freecad)] * 2
    result[0] = 2
    monkeypatch.setattr(postinstall, "_run_inventor", lambda *a: 0)
    assert postinstall.main(argv) == 1
    assert "ADDON-FAILED freecad remove" in capsys.readouterr().out


def test_freecad_script_installs_and_refreshes_owned_copies(tmp_path, monkeypatch, postinstall, capsys):
    base = tmp_path / "FreeCAD"
    ours = tmp_path / "Scrimmage" / "python" / "Scripts" / "scrimmage.exe"
    monkeypatch.setattr(inventor_tools, "scrimmage_executable", lambda: ours)
    old = _freecad_copy(base, ours, version="v1-1")
    (old / "stale.py").write_text("old\n", encoding="utf-8")
    theirs = _freecad_copy(base, tmp_path / "elsewhere" / "scrimmage.exe", version="")
    (base / "v1-2").mkdir()                       # FreeCAD 1.2, started once: no Mod yet

    def run(action: str) -> int:
        monkeypatch.setattr(sys, "argv", ["-c", action, str(base), str(ours)])
        try:
            exec(compile(postinstall.FREECAD_SCRIPT, "<freecad>", "exec"), {"__name__": "__main__"})
        except SystemExit as e:
            return e.code
        return 0

    assert run("install") == 0
    new = base / "v1-2" / "Mod" / "Scrimmage"
    assert f"Installed the FreeCAD add-on in {new}." in capsys.readouterr().out
    for copy in (new, old):
        assert (copy / "package.xml").is_file() and freecad_tools.owned_by(copy, ours)
    assert not (old / "stale.py").exists()
    assert not freecad_tools.owned_by(theirs, ours) and (theirs / "package.xml").is_file()   # someone else's

    assert run("uninstall") == 0
    out = capsys.readouterr().out
    assert f"Removed the FreeCAD add-on from {new}." in out and f"Removed the FreeCAD add-on from {old}." in out
    assert not new.exists() and not old.exists() and theirs.is_dir()

    def refuse(*a, **k):
        raise freecad_tools.FreeCADError("Couldn't remove it (in use).")
    monkeypatch.setattr(freecad_tools, "install", refuse)
    assert run("install") == 2
    assert "Couldn't remove it (in use)." in capsys.readouterr().err


def test_robot_only_keeps_what_the_base_needs(postinstall):
    dists = {"scrimmage": ["numpy", 'pyntcore; extra == "nt"', 'robotpy-cli; extra == "robotpy"'],
             "numpy": [], "pyntcore": ["robotpy-wpiutil", "numpy"], "robotpy-wpiutil": [],
             "robotpy-cli": ["tomli"], "tomli": [], "scrimmage-lockstep": ["numpy"]}
    extras = {"scrimmage": ["nt", "robotpy", "mcp"]}
    assert postinstall.robot_only(dists, extras, ["scrimmage[mcp]"], ["scrimmage[robotpy,nt]", "scrimmage-lockstep"]) \
        == ["pyntcore", "robotpy-cli", "robotpy-wpiutil", "scrimmage-lockstep", "tomli"]


def test_robot_only_ignores_requirements_not_installed(postinstall):
    dists = {"scrimmage": ['gone; extra == "nt"'], "scrimmage-lockstep": ["absent>=1", "Some_Pkg"],
             "some-pkg": []}
    assert postinstall.robot_only(dists, {"scrimmage": ["nt"]}, ["scrimmage"], ["scrimmage[nt]", "scrimmage-lockstep",
                                                                              "never-installed"]) \
        == ["scrimmage-lockstep", "some-pkg"]


def test_modify_removes_robot_then_checks(tmp_path, postinstall, pip_calls, monkeypatch):
    root = _installed_root(tmp_path)
    monkeypatch.setattr(postinstall, "_robot_walk", lambda root, log: ["pyntcore"])
    assert postinstall.main(_modify(root, tmp_path / "plugins", "", "robot")) == 0
    assert pip_calls == [["uninstall", "-y", "pyntcore"], ["check"]]


def test_modify_remove_robot_with_nothing_to_remove_still_checks(tmp_path, postinstall, pip_calls, monkeypatch):
    root = _installed_root(tmp_path)
    monkeypatch.setattr(postinstall, "_robot_walk", lambda root, log: [])
    assert postinstall.main(_modify(root, tmp_path / "plugins", "", "robot")) == 0
    assert pip_calls == [["check"]]


def test_modify_remove_robot_fails_when_check_fails(tmp_path, postinstall, monkeypatch, capsys):
    root = _installed_root(tmp_path)
    monkeypatch.setattr(postinstall, "_robot_walk", lambda root, log: ["pyntcore"])
    monkeypatch.setattr(postinstall, "_run_pip", lambda r, args, log: 1 if args == ["check"] else 0)
    assert postinstall.main(_modify(root, tmp_path / "plugins", "", "robot")) == 1
    assert "Repair" in capsys.readouterr().err


def test_modify_remove_robot_fails_when_uninstall_fails_or_walk_fails(tmp_path, postinstall, monkeypatch, capsys):
    root = _installed_root(tmp_path)
    calls = []
    monkeypatch.setattr(postinstall, "_robot_walk", lambda root, log: ["pyntcore"])
    monkeypatch.setattr(postinstall, "_run_pip", lambda r, args, log: calls.append(args) or 1)
    assert postinstall.main(_modify(root, tmp_path / "plugins", "", "robot")) == 1
    assert calls == [["uninstall", "-y", "pyntcore"]] and "Repair" in capsys.readouterr().err

    def walk_fails(root, log):
        raise ValueError("the walk broke")
    monkeypatch.setattr(postinstall, "_robot_walk", walk_fails)
    assert postinstall.main(_modify(root, tmp_path / "plugins", "", "robot")) == 1
    err = capsys.readouterr().err
    assert "the walk broke" in err and "Repair" in err
    assert calls == [["uninstall", "-y", "pyntcore"]]


def test_robot_walk_subcommand_prints_json(tmp_path, postinstall, monkeypatch, capsys):
    root = _installed_root(tmp_path)
    monkeypatch.setattr(postinstall, "_installed_dists", lambda: ({"scrimmage": ['x; extra == "nt"'], "x": []},
                                                                   {"scrimmage": ["nt"]}))
    assert postinstall.main(["robot-walk", "--root", str(root)]) == 0
    assert json.loads(capsys.readouterr().out) == ["x"]


# Claude Code with the installed copy (#303): Documents\Scrimmage\.mcp.json and .claude\settings.json

def _claude_files(documents: Path) -> tuple[Path, Path]:
    folder = documents / "Scrimmage"
    return folder / ".mcp.json", folder / ".claude" / "settings.json"


def _ours_server(root: Path) -> dict:
    return {"command": str(root / "python" / "python.exe"), "args": ["-s", "-P", "-m", "scrimmage.mcp_server"]}


def test_claude_code_files_written_fresh(tmp_path, postinstall):
    root, documents, log = tmp_path / "Scrimmage", tmp_path / "José Ortiz" / "Documents", tmp_path / "install.log"
    postinstall.claude_code_files(root, documents, log)
    mcp, settings = _claude_files(documents)
    assert json.loads(mcp.read_text(encoding="utf-8")) == {"mcpServers": {"scrimmage": _ours_server(root)}}
    assert json.loads(settings.read_text(encoding="utf-8")) == {
        "enabledMcpjsonServers": ["scrimmage"], "permissions": {"allow": ["mcp__scrimmage__bench_*", "Edit(/**)"]}}
    for f in (mcp, settings):
        raw = f.read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf") and raw.endswith(b"\n")


def test_claude_code_files_merge_keeps_the_mentors(tmp_path, postinstall):
    root, documents, log = tmp_path / "Scrimmage", tmp_path / "Documents", tmp_path / "install.log"
    mcp, settings = _claude_files(documents)
    settings.parent.mkdir(parents=True)
    mcp.write_text(json.dumps({"mcpServers": {"other": {"command": "other.exe"},
                                              "scrimmage": {"command": r"D:\old\python\python.exe"}},
                               "note": 1}), encoding="utf-8")
    settings.write_text(json.dumps({"enabledMcpjsonServers": ["mine"], "model": "x",
                                    "permissions": {"allow": ["Bash(ls)"], "deny": ["Edit(/secret/**)"]}}),
                        encoding="utf-8")
    postinstall.claude_code_files(root, documents, log)
    postinstall.claude_code_files(root, documents, log)        # a second install adds nothing twice
    assert json.loads(mcp.read_text(encoding="utf-8")) == {
        "mcpServers": {"other": {"command": "other.exe"}, "scrimmage": _ours_server(root)}, "note": 1}
    assert json.loads(settings.read_text(encoding="utf-8")) == {
        "enabledMcpjsonServers": ["mine", "scrimmage"], "model": "x",
        "permissions": {"allow": ["Bash(ls)", "mcp__scrimmage__bench_*", "Edit(/**)"], "deny": ["Edit(/secret/**)"]}}


@pytest.mark.parametrize("mcp_text, settings_text", [
    ("{not json", "{not json"), ("[1, 2]", "[1, 2]"),
    ('{"mcpServers": [1]}', '{"permissions": {"allow": "x"}}'),
    ('{"mcpServers": {}}', '{"enabledMcpjsonServers": "scrimmage"}')])
def test_claude_code_files_leave_a_file_they_cant_merge(tmp_path, postinstall, mcp_text, settings_text):
    root, documents, log = tmp_path / "Scrimmage", tmp_path / "Documents", tmp_path / "install.log"
    mcp, settings = _claude_files(documents)
    settings.parent.mkdir(parents=True)
    mcp.write_text(mcp_text, encoding="utf-8")
    settings.write_text(settings_text, encoding="utf-8")
    postinstall.claude_code_files(root, documents, log)          # raises nothing
    assert settings.read_text(encoding="utf-8") == settings_text
    assert str(settings) in log.read_text(encoding="utf-8")
    if mcp_text == '{"mcpServers": {}}':                           # a good .mcp.json is still written
        assert json.loads(mcp.read_text(encoding="utf-8"))["mcpServers"] == {"scrimmage": _ours_server(root)}
    else:
        assert mcp.read_text(encoding="utf-8") == mcp_text and str(mcp) in log.read_text(encoding="utf-8")


def test_remove_claude_code_server(tmp_path, postinstall):
    root, documents, log = tmp_path / "Scrimmage", tmp_path / "Documents", tmp_path / "install.log"
    mcp, settings = _claude_files(documents)
    postinstall.remove_claude_code_server(root, documents, log)     # nothing there: nothing to do
    postinstall.claude_code_files(root, documents, log)
    postinstall.remove_claude_code_server(root, documents, log)
    assert not mcp.exists() and settings.is_file()                  # nothing else in it: the file goes
    postinstall.claude_code_files(root, documents, log)
    data = json.loads(mcp.read_text(encoding="utf-8"))
    data["mcpServers"]["other"] = {"command": "other.exe"}
    mcp.write_text(json.dumps(data), encoding="utf-8")
    postinstall.remove_claude_code_server(root, documents, log)
    assert json.loads(mcp.read_text(encoding="utf-8")) == {"mcpServers": {"other": {"command": "other.exe"}}}
    elsewhere = {"mcpServers": {"scrimmage": {"command": r"D:\other\python\python.exe"}}}
    mcp.write_text(json.dumps(elsewhere), encoding="utf-8")
    postinstall.remove_claude_code_server(root, documents, log)     # another Scrimmage's entry: left
    assert json.loads(mcp.read_text(encoding="utf-8")) == elsewhere


def test_install_modify_and_uninstall_keep_the_claude_code_files(tmp_path, postinstall, pip_calls):
    root, plugins = _installed_root(tmp_path), tmp_path / "plugins"
    documents = root.parent / "Docs"                                  # where _modify says Documents is
    mcp, settings = _claude_files(documents)
    assert postinstall.main(["install", "--root", str(root), "--components", "scrimmage", "--documents",
                             str(documents), "--plugins-to", str(plugins)]) == 0
    assert json.loads(mcp.read_text(encoding="utf-8"))["mcpServers"]["scrimmage"] == _ours_server(root)
    mcp.unlink()
    assert postinstall.main(_modify(root, plugins, "", "")) == 0
    assert mcp.is_file() and settings.is_file()
    assert postinstall.main(["uninstall", "--root", str(root), "--plugins-to", str(plugins), "--freecad-to",
                             str(_freecad_dir(root)), "--documents", str(documents)]) == 0
    assert not mcp.exists() and settings.is_file()


@pytest.mark.parametrize("path", [INSTALLER / "postinstall.py", Path(__file__)])
def test_compiles_without_warnings(path):
    """The installed Python runs postinstall.py from source each time: a warning (an invalid escape) would land on
    stderr, which the installer shows as the failure's message."""
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        compile(path.read_text(encoding="utf-8"), str(path), "exec")


def test_claude_code_files_merge_a_file_saved_with_a_bom(tmp_path, postinstall):
    """PowerShell 5's Set-Content -Encoding utf8 (and older Notepad) starts the file with a BOM: still merged, and
    written back without one."""
    root, documents, log = tmp_path / "Scrimmage", tmp_path / "Documents", tmp_path / "install.log"
    mcp, settings = _claude_files(documents)
    settings.parent.mkdir(parents=True)
    mcp.write_bytes(b"\xef\xbb\xbf" + json.dumps({"mcpServers": {"other": {"command": "other.exe"}}}).encode())
    settings.write_bytes(b"\xef\xbb\xbf" + json.dumps({"model": "x"}).encode())
    postinstall.claude_code_files(root, documents, log)
    assert json.loads(mcp.read_text(encoding="utf-8"))["mcpServers"] == {"other": {"command": "other.exe"},
                                                                          "scrimmage": _ours_server(root)}
    assert json.loads(settings.read_text(encoding="utf-8"))["model"] == "x"
    assert not mcp.read_bytes().startswith(b"\xef\xbb\xbf") and not settings.read_bytes().startswith(b"\xef\xbb\xbf")
    mcp.write_bytes(b"\xef\xbb\xbf" + mcp.read_bytes())
    postinstall.remove_claude_code_server(root, documents, log)
    assert json.loads(mcp.read_text(encoding="utf-8")) == {"mcpServers": {"other": {"command": "other.exe"}}}


def test_a_failed_save_leaves_no_new_file(tmp_path, postinstall, monkeypatch):
    """A .mcp.json held or read-only: the save is refused, the file stays as it was, and no .new is left beside it."""
    root, documents, log = tmp_path / "Scrimmage", tmp_path / "Documents", tmp_path / "install.log"
    mcp, settings = _claude_files(documents)
    mcp.parent.mkdir(parents=True)
    mcp.write_text('{"mcpServers": {}}', encoding="utf-8")

    def refuse(src, dst):
        raise PermissionError(13, "Access is denied", str(dst))
    monkeypatch.setattr(postinstall.os, "replace", refuse)
    postinstall.claude_code_files(root, documents, log)
    assert mcp.read_text(encoding="utf-8") == '{"mcpServers": {}}'
    assert sorted(p.name for p in mcp.parent.rglob("*.new")) == []
    assert str(mcp) in log.read_text(encoding="utf-8")


@pytest.mark.parametrize("text", ["{}", '{"mcpServers": {}}'])
def test_uninstall_leaves_a_mentors_file_without_our_server(tmp_path, postinstall, text):
    root, documents, log = tmp_path / "Scrimmage", tmp_path / "Documents", tmp_path / "install.log"
    mcp, _ = _claude_files(documents)
    mcp.parent.mkdir(parents=True)
    mcp.write_text(text, encoding="utf-8")
    postinstall.remove_claude_code_server(root, documents, log)
    assert mcp.read_text(encoding="utf-8") == text


def test_uninstall_survives_a_folder_it_cant_look_in(tmp_path, postinstall, monkeypatch):
    """Documents\\Scrimmage that can't even be checked (PermissionError): a line in the log, no traceback."""
    root, documents, log = tmp_path / "Scrimmage", tmp_path / "Documents", tmp_path / "install.log"
    mcp, _ = _claude_files(documents)
    real = Path.exists

    def exists(self, *a, **k):
        if self == mcp:
            raise PermissionError(13, "Access is denied", str(self))
        return real(self, *a, **k)
    monkeypatch.setattr(Path, "exists", exists)
    postinstall.remove_claude_code_server(root, documents, log)
    assert str(mcp) in log.read_text(encoding="utf-8")
