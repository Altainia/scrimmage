# Scrimmage Windows Installer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `ScrimmageSetup-<version>.exe`, a per-user offline installer with a private Python, **Robot code** and
**Inventor add-in** components, Start-menu shortcuts, built and smoke-tested by GitHub on a release tag.

**Architecture:** A thin Inno Setup script (`tools/installer/scrimmage.iss`) lays down `python\`, `app\` and
`wheels\` and runs `tools/installer/postinstall.py` with the private Python; that script does everything that can go
wrong (offline pip install, the examples copy, the Inventor add-in) and is testable here without Inno Setup.
`tools/installer/build.py` stages the payload (Python NuGet package, wheelhouse, app tree). Scrimmage learns it is an
installed copy from a marker file and stops telling students to `pip install` or `git pull`.

**Tech Stack:** Python 3.13 (python.org NuGet package), pip, Inno Setup 7, GitHub Actions (`windows-latest`), pytest.

**Spec:** `docs/superpowers/specs/2026-12-04-windows-installer-design.md`

## Global Constraints

- Never touch the user's real `%LOCALAPPDATA%\Programs\Scrimmage`, real `Documents\Scrimmage`, real
  `%APPDATA%\Autodesk\ApplicationPlugins`, real Apps-list keys, real `%APPDATA%\scrimmage` or
  `%LOCALAPPDATA%\scrimmage`: every script takes its locations as arguments and tests pass temp folders, temp
  `SCRIMMAGE_FOLDERS`/`SCRIMMAGE_CACHE`, and test key names they delete. Never run or restart Inventor.
- Never push, tag, or run GitHub workflows: the controller asks the user for that.
- Inno Setup 7 is installed here: `C:\Program Files\Inno Setup 7\ISCC.exe`. Agents compile the `.iss` with it but
  never run the compiled installer on this machine (it would write the real Start menu, Documents and Apps list); the
  install/uninstall smoke test runs only on GitHub's runner. The workflow installs Inno Setup 7 (the runner image has
  6), so local and CI compiles agree.
- Downloading public packages (python.org NuGet, PyPI wheels) in the opt-in end-to-end test is allowed; nothing is
  committed from them (`wheels/`, `python/`, staging folders are git-ignored).
- Run Python tests with `SCRIMMAGE_SKIP_INVENTOR=1`, only the files a task names (the full suite takes ~1.5 h here).
- User-facing Python text through `i18n.t` with literal American English sources.
- Never commit `.claude/`, student CAD, or `Autodesk.Inventor.Interop.dll`. Commit messages end with
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Names, verbatim: installer `ScrimmageSetup-<version>.exe`; install folder `%LOCALAPPDATA%\Programs\Scrimmage`
  (`{localappdata}\Programs\Scrimmage`, `PrivilegesRequired=lowest`); components **Scrimmage**, **Robot code**,
  **Inventor add-in**; shortcuts **Scrimmage**, **Scrimmage terminal**, **Build Scrimmage's Java support**,
  **Scrimmage guides** (`https://github.com/Altainia/scrimmage/tree/main/docs/getting-started`); marker
  `app\INSTALLED_BY_SETUP`; examples copied to `Documents\Scrimmage\examples`; tag `v<version>` matching
  `pyproject.toml`.
- Console text, verbatim, first lines of every `scrimmage edit`:
  `Scrimmage is running. Keep this window open while you use it; close it to stop Scrimmage.`
- Installed-copy text, verbatim: `run the newest Scrimmage installer` (and, for robot code,
  `run the Scrimmage installer and tick Robot code`).

## Review Focus

1. A Windows user name with a space or non-ASCII letters (`C:\Users\José Ortiz\...`): the offline install, the
   editable install's paths, the shortcuts' working folder. Task 2's end-to-end test installs into such a folder.
2. Installing over an existing install (an update): `python\` and `app\` fresh, `Documents\Scrimmage` and settings
   untouched, an unticked component removed. Task 2's end-to-end test installs twice.
3. No network during install: pip must never reach an index. Task 2's end-to-end test sets an unreachable
   `PIP_INDEX_URL` and `--no-index`.
4. Scrimmage running while an update replaces `python\`: Inno's CloseApplications asks first. Task 3 sets it; a hand
   check covers it.
5. An installed copy saying `pip install` or `git pull` anywhere a student can see. Task 1's test checks every message
   it changes with the marker present.

---

### Task 1: Scrimmage knows it's an installed copy

**Files:**
- Create: `scrimmage/installed.py`
- Modify: every message that sends a student to pip or git: `scrimmage/bridge.py:65`, `:285`;
  `scrimmage/robotcode.py:268`, `:390-394` (installing lockstep into Scrimmage's own Python);
  `scrimmage/session.py:84-94`; `scrimmage/sensors/runtime.py:107`; `scrimmage/bench/cad.py:232`;
  `scrimmage/cad/build.py:444`; `scrimmage/launcher/report.py:21` (and `disc/report.py` if it has the same);
  `scrimmage/nt_reader.py:23`; `scrimmage/assembler/server.py:197`; `scrimmage/freecad_tools.py:22`;
  `scrimmage/inventor_tools.py:74`, `:183`
- Modify: `scrimmage/__main__.py` (`scrimmage edit` prints the console line first; `--version` prints
  `scrimmage <version>` if not already there; Windows console title "Scrimmage" via `os.system("title Scrimmage")` or
  `SetConsoleTitleW` when stdout is a console)
- Test: `tests/test_installed_copy.py`

**Interfaces:**
- Produces: `installed.is_installed() -> bool` (the marker `INSTALLED_BY_SETUP` exists in the folder holding the
  `scrimmage` package, i.e. `Path(scrimmage.__file__).parent.parent`); `installed.how_to_get(what: str) -> str` returning
  the installed-copy text for `what` in `{"robot code", "scrimmage"}` when installed, else `None` so callers keep
  today's checkout text. Robot projects' own `.venv` lockstep installs (`robotcode.py` with a project python) keep
  today's behaviour; only installing into `sys.executable` changes.

- [ ] **Step 1: Write the failing tests** (marker created in a temp copy is awkward; tests monkeypatch
  `installed._root()` to a tmp folder with or without the marker)

```python
def test_not_installed_without_marker()
def test_installed_with_marker()
def test_installed_messages_never_say_pip_or_git(installed_copy)   # each changed message: no "pip install", no "git pull"; has the verbatim installed text
def test_checkout_messages_unchanged()                              # without the marker, today's text (spot-check 3)
def test_lockstep_into_scrimmages_own_python_refused_when_installed(installed_copy)
def test_edit_prints_keep_window_open_line_first(capsys)            # run the edit entry with --no-browser on port 0, read first line, stop
def test_version_matches_pyproject()                                # scrimmage.__version__ == pyproject version; `scrimmage --version`
```

- [ ] **Step 2:** Run `pytest tests/test_installed_copy.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run `pytest tests/test_installed_copy.py tests/test_i18n_calls.py tests/test_i18n_sweep.py
  tests/test_i18n_codes.py tests/test_inventor_tools.py tests/test_running.py -q`. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Scrimmage knows when it's an installed copy: no pip or git steps for students"`

### Task 2: The payload and the install step, testable without Inno Setup

**Files:**
- Create: `tools/installer/constraints.txt` (every package, `==` pinned, for cp313 win_amd64: the main dependencies,
  extras `mcp,cad,bench`, `matplotlib`, extras `robotpy,nt`, `scrimmage-lockstep`'s dependencies, and every
  `_PIP_VENDORS` package; generated once with pip on this machine's Python 3.13 and committed)
- Create: `tools/installer/build.py` — `stage(out: Path, python_nuget: Path | None = None) -> Path`: fetches the
  python.org NuGet package `python` at the version and SHA-256 pinned in `tools/installer/python.txt`
  (`version`, `sha256` lines) unless given, unpacks its `tools\` folder as `out\python`; `pip download` (with that
  Python, `--only-binary :all:`) the wheelhouse into `out\wheels` from `constraints.txt` plus setuptools/wheel for the
  editable install; builds the lockstep wheel into `out\wheels`; copies the app tree into `out\app` (the list
  `APP_FILES`: `scrimmage\`, `examples\`, `configs\`, `scenarios\`, `docs\`, `lockstep\`, `freecad\`, `inventor\dist\`,
  `pyproject.toml`, `LICENSE`, `README.md`, and anything else a `Path(__file__)` reach needs — a test checks).
- Create: `tools/installer/postinstall.py` (stdlib only; run by the installed Python) —
  `main(argv)`: `install --root DIR --components scrimmage[,robot][,inventor] --documents DIR [--plugins-to DIR]
  [--key NAME] [--log FILE]` and `uninstall --root DIR [--plugins-to DIR] [--key NAME]`. Install: pip offline
  (`--no-index --find-links root\wheels --constraint ...`) `-e root\app[mcp,cad,bench]` + `matplotlib`, with robot:
  `[robotpy,nt]`, `root\app\lockstep` and the `_PIP_VENDORS` packages; writes `root\app\INSTALLED_BY_SETUP`; copies
  `root\app\examples` to `documents\Scrimmage\examples` only if absent; with inventor: `scrimmage inventor install`
  (to `--plugins-to`), then removes a `--key` (default `ScrimmageInventor`) Apps entry for that bundle (takeover);
  without inventor: runs the uninstall rule below; deletes `root\wheels` on success; exit 0, else 1 with the pip
  log's last 20 lines on stderr and the log path. Uninstall: the bundle is removed only when its
  `Contents\settings.json` names `root\python\Scripts\scrimmage.exe`.
- Modify: `.gitignore` (staging output under `tools/installer/out/`)
- Test: `tests/test_installer_tools.py`

**Interfaces:**
- Consumes: Task 1's marker name; `scrimmage.inventor_tools.install(to=)`, `uninstall(to=, key=)`, `_PIP_VENDORS`.
- Produces: the staged layout `out\{python,wheels,app}` Task 3's `.iss` packs, and the `postinstall.py` command line
  the `.iss` calls (above, verbatim).

- [ ] **Step 1: Write the failing tests**

```python
def test_constraints_pin_everything_the_installer_installs()   # every requirement of the extras, matplotlib, lockstep deps and _PIP_VENDORS has an == line
def test_app_files_cover_checkout_reaches()                     # each Path(__file__)...parent(s) / "x" target in scrimmage/ is under an APP_FILES entry
def test_python_pin_file_well_formed()
def test_postinstall_copies_examples_once(tmp_path)              # with pip stubbed: second run doesn't overwrite a changed example
def test_postinstall_inventor_takeover_and_uninstall_rule(tmp_path)  # stubs inventor_tools; test key; foreign settings.json bundle left alone
@pytest.mark.skipif(not os.environ.get("SCRIMMAGE_INSTALLER_E2E"), reason="downloads ~hundreds of MB")
def test_end_to_end_stage_install_update(tmp_path)               # stage; install into tmp "José Ortiz/Programs/Scrimmage" with robot, PIP_INDEX_URL unreachable; installed scrimmage.exe bench run pinch_car; import scrimmage_lockstep; marker present; reinstall without robot: lockstep gone, documents example edit kept
```

- [ ] **Step 2:** Run `pytest tests/test_installer_tools.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement; generate `constraints.txt` and `python.txt`.
- [ ] **Step 4:** `pytest tests/test_installer_tools.py -q` (PASS, e2e skipped), then once:
  `SCRIMMAGE_INSTALLER_E2E=1 pytest tests/test_installer_tools.py -k end_to_end -q`. Expected: PASS. Record its
  duration and the staged size in the report.
- [ ] **Step 5: Commit** `git commit -m "Installer: stage a private Python, wheels and app; install offline with postinstall.py"`

### Task 3: The Inno Setup script and the GitHub workflow

**Files:**
- Create: `tools/installer/scrimmage.iss` — fixed `AppId` (a new GUID), `AppName=Scrimmage`, version from the define
  `/DAppVersion=`, `PrivilegesRequired=lowest`, `DefaultDirName={localappdata}\Programs\Scrimmage`,
  `DisableDirPage=yes`, `CloseApplications=yes`; `[Components]` scrimmage (fixed), robot, inventor (`Check:` Inventor
  2025+ installed — a folder `{commonpf64}\Autodesk\Inventor 20xx` for xx ≥ 25); `[InstallDelete]` `python\` and
  `app\` before files (fresh on update); `[Files]` from the staged `out\`; `[Run]` the private Python with
  `postinstall.py install ...` (`--components` from `WizardSelectedComponents`, `--documents` `{userdocs}`), its
  failure shown and the install marked failed; `[UninstallRun]` `postinstall.py uninstall`; `[Icons]` the four
  shortcuts (Scrimmage: `python\Scripts\scrimmage.exe edit`, working folder `{userdocs}\Scrimmage`; terminal:
  `powershell -NoExit -Command` setting `$env:PATH` for that window and printing the line; Java build: `cmd /k` running
  `scrimmage java build` after a line saying it needs the internet once and WPILib; guides: the URL);
  desktop icon task; finish page text naming `Documents\Scrimmage` and, with inventor, "restart Inventor".
- Create: `.github/workflows/windows-installer.yml` — on `push: tags: ["v*"]` and `workflow_dispatch`;
  `windows-latest`; checkout; Python 3.13 for staging; install Inno Setup 7 (pinned, e.g. `choco install innosetup --version 7.x`); fail unless the tag equals `v` + `pyproject.toml` version;
  `python tools/installer/build.py tools/installer/out`; `iscc /DAppVersion=<version> tools\installer\scrimmage.iss`;
  smoke test: `ScrimmageSetup-<version>.exe /VERYSILENT /CURRENTUSER /COMPONENTS="scrimmage,robot"` then the installed
  `scrimmage.exe bench run` on the installed examples, `python -c "import scrimmage_lockstep"`, check
  `Documents\Scrimmage\examples`, uninstall silently (`unins000.exe /VERYSILENT`), check the program folder is gone
  and `Documents\Scrimmage` stays; upload the exe as an artifact; on a tag, attach it to the release
  (`softprops/action-gh-release` or `gh release upload`).
- Test: `tests/test_installer_script.py` (parses the `.iss` and the workflow: the names and settings above; the
  `postinstall.py` arguments match Task 2's command line; the tag/version check present)

- [ ] **Step 1: Write the failing tests** (`test_iss_names_components_shortcuts_and_lowest_privileges`,
  `test_iss_calls_postinstall_with_its_arguments`, `test_iss_replaces_python_and_app_on_update`,
  `test_workflow_checks_tag_against_pyproject`, `test_workflow_smoke_tests_install_and_uninstall`).
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** `pytest tests/test_installer_script.py tests/test_installer_tools.py -q`. Expected: PASS. Then compile
  locally from a staged `out\` (Task 2's `build.py`): `"C:\Program Files\Inno Setup 7\ISCC.exe" /DAppVersion=<version>
  tools\installer\scrimmage.iss` succeeds with no warnings; do not run the result. (The silent install/uninstall smoke
  test runs on GitHub; the controller asks the user to push the branch and run the workflow.)
- [ ] **Step 5: Commit** `git commit -m "Installer: Inno Setup script and the GitHub workflow that builds and smoke-tests it"`

### Task 4: Docs

**Files:**
- Modify: `docs/getting-started/install.md` (Windows: the installer first — Releases, SmartScreen **More info > Run
  anyway**, the components, the shortcuts, updating, uninstalling; then "From the source code" for Linux and
  developers; drop "private" and the sign-in paragraph)
- Modify: guides under `docs/getting-started/` that say to type in a terminal: one line for installed copies (use
  **Scrimmage terminal**); `docs/inventor.md` and `docs/inventor-addin-only.md` (the full installer's Inventor box)
- Create: `docs/releasing.md` (bump `pyproject.toml` and `scrimmage/__init__.py` versions, lockstep's when it
  changed, update `constraints.txt` deliberately, tag `v<version>`, push the tag, check the release's exe; the
  hand checks below)
- Test: extend `tests/test_installed_copy.py` or a docs test if the repo has one for links (check `tests/` for an
  existing docs-link test and keep it passing)

- [ ] **Step 1:** Write the docs.
- [ ] **Step 2:** Run any docs/link tests that exist. Expected: PASS.
- [ ] **Step 3: Commit** `git commit -m "Docs: install Scrimmage on Windows with the installer; releasing"`

Hand checks (in `docs/releasing.md`, for the user after the first real release): download from Releases,
SmartScreen, install without admin, the **Scrimmage** shortcut and its window text, the Inventor box with Inventor
installed (Send works, restart Inventor), update with a newer build while Scrimmage is open (asked to close), uninstall
from the Apps list (`Documents\Scrimmage` kept).
