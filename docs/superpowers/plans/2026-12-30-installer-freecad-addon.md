# The FreeCAD add-on as an installer part: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Windows installer installs, updates, removes and uninstalls Scrimmage's FreeCAD add-on as a third
optional part, the way it handles the Inventor add-in.

**Architecture:** `scrimmage/freecad_tools.py` gains an ownership marker, `uninstall`, and a "never started" folder
rule shared by `scrimmage freecad install` and the installer. `tools/installer/postinstall.py` gains the `freecad` part
(run through the installed Python, like `INVENTOR_SCRIPT`) and `ADDON-FAILED` lines naming which add-on failed. The
Inno script gains the component, FreeCAD detection, per-add-on problems, the open-FreeCAD lines, and an
`OfferedParts` record so that a part the last run didn't offer comes up ticked. The workflow's smoke test uses a
stand-in FreeCAD.

**Tech Stack:** Python 3.13, pytest, Inno Setup 7.1.1 (Pascal Script), GitHub Actions (windows-latest, PowerShell).

**Spec:** `docs/superpowers/specs/2026-12-30-installer-freecad-addon-design.md`. Read it. It builds on
`docs/superpowers/specs/2026-12-30-installer-maintenance-design.md` and
`docs/superpowers/specs/2026-12-04-windows-installer-design.md`.

## Global Constraints

- Branch `freecad-installer` (based on `installer-maintenance`, PR #328, not merged yet). Never push, never run a
  GitHub workflow, never merge.
- Never run the compiled installer on this machine. Never touch the real `%APPDATA%\FreeCAD`,
  `%LOCALAPPDATA%\Programs\Scrimmage`, `Documents\Scrimmage`, `%APPDATA%\Autodesk\ApplicationPlugins`, Apps-list or
  `HKCU\Software\Scrimmage` keys, `%APPDATA%\scrimmage`, `%LOCALAPPDATA%\scrimmage` or `~/.cache/scrimmage`. Tests use
  `tmp_path` and monkeypatched `APPDATA`/`LOCALAPPDATA`/`ProgramFiles`. This PC has a real `C:\Program Files\FreeCAD 1.1`,
  so any test of the folder rule must monkeypatch FreeCAD detection (`installed_version`) or the program folders.
- Run Python tests as `SCRIMMAGE_SKIP_INVENTOR=1 .venv/Scripts/python -m pytest -q <files>`, only the files you touch.
  Never run the whole suite (it takes about 1.5 h).
- Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Never commit `.claude/`.
- Parts are `robot`, `inventor`, `freecad`, in that order wherever a list is printed or parsed.
- Marker file name `INSTALLED_BY.json`, content `{"scrimmage": "<path or null>"}`.
- `ADDON-FAILED <inventor|freecad> <install|remove> <reason on one line>` on postinstall's stdout, one per failed
  add-on step. Exit 2 = some add-on install failed; 3 = some add-on removal failed and no install did; 1 = Scrimmage's
  own step failed. An add-on failure never rolls Scrimmage back.
- `OFFERED_KEY` = `Software\Scrimmage\Installer` under HKCU, value `OfferedParts`. With no value, the record is
  `robot,inventor`.
- FreeCAD's oldest supported version is 1.1. Its process name is `FreeCAD.exe`; Inventor's is `Inventor.exe`.
- User-facing copy is exactly the spec's (quoted in the tasks below). Files are UTF-8, no tabs, LF line endings.

## Review Focus

1. **The installed (old) postinstall runs `status`.** `RunStatus` runs the *installed* `postinstall.py`, which may be
   0.1.0's and knows nothing of `freecad` or `--freecad-to`. Passing a new option would make it fail and lose
   the parts. Task 4 pins that `RunStatus`'s command line is unchanged.
2. **The developer's copy is a link.** `Mod\Scrimmage` may be a symlink or junction to a git checkout. Replacing or
   removing it must remove the link itself, never what it points to. Task 1 tests it with a junction.
3. **Both add-ons fail in one run.** There should be two `ADDON-FAILED` lines, two message boxes each with its own
   reason, and two finish-page lines. Tasks 2 and 4 test it.
4. **FreeCAD never started** (no `%APPDATA%\FreeCAD` at all). The add-on goes into the `v1-1\Mod` folder made from
   the FreeCAD found. Tasks 1 and 5 test it.
5. **Reasons with line breaks or non-ASCII characters** (a user name in a path). The `ADDON-FAILED` line stays one
   line, and printing it never fails. Task 2 tests it.

---

### Task 1: freecad_tools: marker, never-started rule, uninstall, CLI

**Files:**
- Modify: `scrimmage/freecad_tools.py`
- Modify: `scrimmage/__main__.py` (the `freecad` subparser and `_freecad`)
- Test: `tests/test_freecad_tools.py`

**Interfaces (produces; later tasks use these exact names):**
- `MARKER = "INSTALLED_BY.json"`, `OLDEST = (1, 1)`
- `installed_version() -> tuple[int, int] | None`: the newest FreeCAD 1.1+ that `_windows_install()` finds,
  read from its folder name (`FreeCAD 1.1` -> `(1, 1)`). `None` when none is found, the version is older than
  `OLDEST`, or not on Windows.
- `mod_dirs(base: Path | None = None) -> list[Path]`: with `base` (a FreeCAD user folder such as
  `%APPDATA%\FreeCAD`), or on win32, the Windows rule on `base or _windows_freecad_dir()`. This is today's list, plus
  the `v<maj>-<min>` folder for `installed_version()` if it's newer than every existing one, and stays newest first.
  Other platforms are unchanged.
- `_default_mod_dir(base: Path | None = None) -> Path`: Windows: `mod_dirs(base)[0]` (newest: existing versioned
  folders or the installed FreeCAD's, else `base\Mod`).
- `install(to: Path | None = None, base: Path | None = None) -> Path`: as today, and writes `MARKER` naming
  `str(inventor_tools.scrimmage_executable())` or `null`.
- `owned_by(copy: Path, owner: Path) -> bool`: `copy/MARKER` names `owner` (same file after realpath and normcase).
  `False` for a missing or unreadable marker.
- `uninstall(to: Path | None = None, base: Path | None = None, owner: Path | None = None) -> list[Path]`: for each
  Mod folder (`[to]` if given, else `mod_dirs(base)`) holding `Scrimmage`, and (when `owner` is given) only copies
  `owned_by(copy, owner)`, removes it and returns the removed `Mod/Scrimmage` paths. Raises `FreeCADError` naming the
  folder when one can't be removed.
- `_remove_copy(path: Path) -> None`: a link (symlink, or junction: `os.path.islink` or
  `Path.is_junction()`) is unlinked or rmdir'd, never followed. A real folder is renamed aside to
  `.Scrimmage.old-<hex>` and then deleted. `install`'s replacement of an existing copy uses it too.
- CLI: `scrimmage freecad uninstall [--to DIR]` calls `uninstall(to)` (no owner) and prints each removed path, or
  `No FreeCAD add-on to remove.` (through `i18n.t`). A `FreeCADError` goes through the existing error path.

- [ ] **Step 1: Write the failing tests** in `tests/test_freecad_tools.py`:
  - `test_install_writes_the_marker_naming_this_scrimmage(tmp_path, monkeypatch)`: monkeypatch
    `inventor_tools.scrimmage_executable` to return `tmp_path / "s.exe"`. Then `install(tmp_path)`, and
    `json.loads((tmp_path/"Scrimmage"/"INSTALLED_BY.json").read_text())["scrimmage"] == str(tmp_path / "s.exe")`.
    With it returning `None`, the value is `None`. The add-on's source folder (`addon_dir()`) has no `INSTALLED_BY.json`
    afterwards, and `make_zip`'s names don't include it.
  - `test_never_started_freecad_gets_its_version_folder(monkeypatch, tmp_path)`: win32, `APPDATA=tmp_path`,
    `installed_version` -> `(1, 1)`, no `tmp_path/FreeCAD`. Then `_default_mod_dir() == tmp_path/"FreeCAD"/"v1-1"/"Mod"`
    and `install()` returns `.../v1-1/Mod/Scrimmage`. With `(1, 2)` installed and an existing `v1-1`, it's `v1-2`.
    With `(1, 1)` and an existing `v1-2`, it's `v1-2`. With `None` and nothing there, it's `FreeCAD/Mod`.
  - `test_installed_version_reads_the_folder_name(monkeypatch, tmp_path)`: fake
    `ProgramFiles/FreeCAD 1.1/bin/freecadcmd.exe` (with `ProgramW6432` and `LOCALAPPDATA` pointed into `tmp_path`):
    `(1, 1)`. `FreeCAD 1.0`: `None`. `FreeCAD 1.2` beside `FreeCAD 1.1`: `(1, 2)`.
  - `test_mod_dirs_with_a_base_uses_the_windows_rule_anywhere(monkeypatch, tmp_path)`: `sys.platform` = `linux`,
    `mod_dirs(tmp_path)` with `v1-1` present and `installed_version` -> `None` gives `[tmp_path/"v1-1"/"Mod",
    tmp_path/"Mod"]`.
  - `test_uninstall_removes_only_owned_copies(tmp_path, monkeypatch)`: two Mod folders under a `base`, one
    copy owned by `A`, one by `B`. `uninstall(base=base, owner=A)` returns `[the A copy]`, and the B copy stays.
    `uninstall(base=base)` (no owner) removes the rest. Nothing there gives `[]`.
  - `test_replacing_or_removing_a_junction_leaves_its_target(tmp_path)`, skipped off Windows: make
    `tmp_path/"checkout"/"keep.txt"` and a junction `tmp_path/"Mod"/"Scrimmage"` to it
    (`_winapi.CreateJunction`). Then `install(tmp_path/"Mod")`: the link is replaced by a real copy, and `keep.txt` is
    still there. Make the junction again, then `uninstall(to=tmp_path/"Mod")`: the link is gone, and `keep.txt` is
    still there.
  - `test_uninstall_failure_names_the_folder(tmp_path, monkeypatch)`: make `_remove_copy` raise `OSError("busy")`.
    `pytest.raises(FreeCADError)` with the folder's path in the message.
  - `test_cli_uninstall(tmp_path, capsys)`: install with `--to`, then `main(["freecad","uninstall","--to",...])` prints
    the removed path. Run again, it prints `No FreeCAD add-on to remove.`
  - Update `test_windows_installs_into_the_newest_versioned_mod_folder`: monkeypatch `installed_version` -> `None`,
    since this PC has a real FreeCAD 1.1.
- [ ] **Step 2: Run them:** `SCRIMMAGE_SKIP_INVENTOR=1 .venv/Scripts/python -m pytest -q tests/test_freecad_tools.py`.
  The new ones should fail.
- [ ] **Step 3: Implement** the interfaces above. Import `inventor_tools` lazily inside `install`. Its module
  imports nothing heavy, but keep `freecad_tools` importable alone. Keep `install`'s
  restore-on-failed-swap behaviour (`test_install_failed_swap_restores_old` must still pass).
- [ ] **Step 4: Run** the same command. All should pass. Also run `tests/test_i18n_sweep.py` (new translated strings).
- [ ] **Step 5: Commit** `freecad_tools: ownership marker, never-started folder rule, uninstall`.

### Task 2: postinstall: the freecad part and ADDON-FAILED lines

**Files:**
- Modify: `tools/installer/postinstall.py` (docstring included)
- Test: `tests/test_installer_tools.py`

**Interfaces:**
- Consumes: Task 1's `install(base=...)`, `uninstall(base=..., owner=...)`, `owned_by`, `mod_dirs(base)`.
- Produces:
  - `PARTS = ("robot", "inventor", "freecad")`
  - `_freecad_dir() -> Path`: `%APPDATA%\FreeCAD`.
  - `FREECAD_SCRIPT`, run as `python -c FREECAD_SCRIPT install|uninstall <FreeCAD user folder> <owner scrimmage.exe>`.
    **install**: `dest = install(base=base)`, then `install(to=d)` for every other `d` in `mod_dirs(base)` whose
    `d/"Scrimmage"` is `owned_by(..., owner)`. It prints `Installed the FreeCAD add-on in <dest>.` **uninstall**:
    `uninstall(base=base, owner=owner)`, printing `Removed the FreeCAD add-on from <path>.` per copy. On
    `FreeCADError`/`OSError`, the reason goes to stderr and it exits 2.
  - `_run_freecad(root: Path, action: str, freecad_to: Path, log: Path) -> int`, shaped like `_run_inventor`: logs
    `> freecad <action> <folder>` and the output, and returns the exit code.
  - `_addon_failed(part: str, action: str, reason: str) -> None`: prints
    `ADDON-FAILED <part> <install|remove> <reason with \r\n, \n, \r turned into single spaces, stripped>` on stdout.
    An empty reason becomes `see <log path>`. Callers pass the step's stderr. When the step's runner returned 1
    because python.exe is missing, they pass that message.
  - `installed_parts(root, plugins_to, freecad_to) -> list[str]` adds `freecad` when some `mod_dirs(freecad_to)` copy
    is `owned_by(copy, root\python\Scripts\scrimmage.exe)`. It imports `freecad_tools` lazily. An `ImportError` means
    no `freecad`.
  - Option `--freecad-to DIR` on `install`, `status`, `modify`, `uninstall` (default `_freecad_dir()`).
- Behaviour:
  - `install` with `freecad` in `--components` runs `_run_freecad(..., "install", ...)`. Without it, on an update,
    it runs `uninstall` (owned copies only; nothing owned means nothing to run).
  - `modify --add/--remove` accept `freecad`.
  - `uninstall` removes the owned copies as well as the Inventor add-in.
  - Both add-ons are always attempted. A failed step calls `_addon_failed`, and Inventor's failures now do too.
  - Exit 2 if any add-on install failed, else 3 if any removal failed.
  - The closing stderr hints are one per failed add-on:
    - Inventor's are today's.
    - FreeCAD install failed: `The FreeCAD add-on step didn't finish (above). Run the Scrimmage installer again, or in the Scrimmage terminal run: scrimmage freecad install`
    - FreeCAD removal failed: `Removing the FreeCAD add-on didn't finish (above). Run the Scrimmage installer again, or in the Scrimmage terminal run: scrimmage freecad uninstall`
    - For `install`, prefix both with `Scrimmage is installed, but ` and lowercase the first word, as today's
      Inventor hints do.

- [ ] **Step 1: Write the failing tests** (reuse `_installed_root`, `_modify` and `pip_calls`; extend `_modify` to
  pass `--freecad-to`):
  - `test_modify_freecad_add_and_remove(tmp_path, postinstall, pip_calls, monkeypatch)`: a fake `_run_freecad` records
    actions. Add gives `["install"]` and exit 0. With an owned copy present, remove gives `"uninstall"`. A failing fake
    gives 2 on add and 3 on remove, and stdout has `ADDON-FAILED freecad install ...` and
    `ADDON-FAILED freecad remove ...`.
  - `test_both_addons_fail_each_named_with_its_reason(...)`: `install --components scrimmage,inventor,freecad`, where
    the Inventor fake writes `"Inventor busy\nclose it"` to stderr and the FreeCAD fake writes `"disk full"`.
    Exit 2, and stdout has exactly `ADDON-FAILED inventor install Inventor busy close it` and
    `ADDON-FAILED freecad install disk full`, in that order. Both fakes ran.
  - `test_addon_failed_line_survives_any_reason(capsys, postinstall)`: a reason with `\r\n`, a `ü` and a `'`. One line,
    no `\r`.
  - `test_status_reports_freecad_only_for_an_owned_copy(tmp_path, postinstall, capsys)`: a copy whose marker names
    root's `scrimmage.exe` under `--freecad-to`'s `v1-1\Mod` gives `status` → `freecad`. A copy naming another
    Scrimmage gives an empty line. Robot plus Inventor plus FreeCAD prints `robot,inventor,freecad`.
  - `test_install_without_freecad_removes_only_the_owned_copy(...)` and
    `test_uninstall_removes_owned_freecad_copies(...)`.
  - `test_freecad_script_installs_and_refreshes_owned_copies(tmp_path, monkeypatch)`: run `FREECAD_SCRIPT` in-process
    (`exec` with `sys.argv` set, or a subprocess of `.venv` Python) against a `base` with `v1-1` holding an owned old
    copy and `v1-2` existing. The new copy lands in `v1-2`, and `v1-1`'s copy is replaced (its stale file is gone).
  - Update `test_modify_rejects_unknown_parts` and the `--add/--remove` messages for three parts.
- [ ] **Step 2: Run:** `SCRIMMAGE_SKIP_INVENTOR=1 .venv/Scripts/python -m pytest -q tests/test_installer_tools.py`.
  The new ones should fail.
- [ ] **Step 3: Implement.** Update the module docstring: subcommands, exit codes, `ADDON-FAILED`.
- [ ] **Step 4: Run** the same command. All should pass, apart from the e2e test, which skips.
- [ ] **Step 5: Commit** `postinstall: the FreeCAD add-on part; ADDON-FAILED names the add-on that failed`.

### Task 3: the real-Python end-to-end test gains FreeCAD

**Files:**
- Modify: `tests/test_installer_tools.py` (`test_end_to_end_stage_install_update`)

**Interfaces:** consumes Task 2's `--freecad-to`.

- [ ] **Step 1:** In the e2e test, pass `--freecad-to <tmp>/FreeCAD` (and an `installed_version` stand-in: an empty
  `FreeCAD 1.1\bin\freecadcmd.exe` under a temporary `LOCALAPPDATA\Programs` in the child's environment) to install
  with `freecad`. Assert `v1-1\Mod\Scrimmage\package.xml` and a marker naming the staged `scrimmage.exe`, and that
  `status` prints a line containing `freecad`. Then `modify --remove freecad`: gone. `modify --add freecad`: back.
  `uninstall`: gone.
- [ ] **Step 2: Run** it: `SCRIMMAGE_INSTALLER_E2E=1 SCRIMMAGE_SKIP_INVENTOR=1 .venv/Scripts/python -m pytest -q
  tests/test_installer_tools.py -k end_to_end` (about 4 minutes). It should pass.
- [ ] **Step 3: Commit** `Installer e2e test: add, remove and uninstall the FreeCAD add-on`.

### Task 4: the Inno script

**Files:**
- Modify: `tools/installer/scrimmage.iss`
- Test: `tests/test_installer_script.py`

**Interfaces:** consumes postinstall's `freecad` part and `ADDON-FAILED` lines (Task 2).

Pieces (each gets a test in `tests/test_installer_script.py`, in the file's existing regex-on-source style):

1. **Component:** after `inventor`, add
   `Name: "freecad"; Description: "FreeCAD add-on"; Types: custom; Flags: disablenouninstallwarning; Check: FreeCADInstalled`.
2. **`FreeCADInstalled`:** finds a folder `FreeCAD <maj>.<min>[anything]` that has `bin\freecadcmd.exe`, in
   `{commonpf64}` or `{localappdata}\Programs`, at version 1.1 or newer. Constants `OLDEST_FREECAD_MAJOR = 1`,
   `OLDEST_FREECAD_MINOR = 1`.
3. **Parts everywhere Inventor is:**
   - `StatusTicks`, `PartNames` (`PartFreeCAD=FreeCAD add-on`, `PartFreeCADGone=FreeCAD add-on (FreeCAD wasn't found)`),
     the "(installed)" captions (`'FreeCAD add-on'`), the components passed to postinstall (`install` and `modify`).
   - The silent `/MODIFY`/`/COMPONENTS` handling, the "nothing to change" check, and
     `RecordParts` (Inno's record, minus `scrimmage`).
   - `RunStatus`'s command line is **unchanged**: no `--freecad-to`. Pin it with a test (Review Focus 1).
4. **Per-add-on problems:**
   - Replace `InventorProblem` with `InventorProblem` and `FreeCADProblem`, both filled from stdout's
     `ADDON-FAILED <part> <action> <reason>` lines. The reason is the rest of the line.
   - Exit 2 and 3 no longer pick the message box themselves. Each problem shows its own box:
     - Inventor's boxes: today's `InventorWarning` or `InventorRemoveWarning`.
     - FreeCAD install failed: `FreeCADWarning=Scrimmage is installed, but its FreeCAD add-on isn't:`
     - FreeCAD removal failed: `FreeCADRemoveWarning=Scrimmage is installed, but its FreeCAD add-on couldn't be removed:`
   - Exit 2 or 3 with no `ADDON-FAILED` line (an older postinstall) keeps today's Inventor behaviour.
   - Finish-page lines:
     - FreeCAD install failed: `FinishedFreeCADLater=The FreeCAD add-on isn't installed. To add it later, open Scrimmage terminal from the Start menu and run: scrimmage freecad install`
     - FreeCAD removal failed: `FinishedFreeCADStill=The FreeCAD add-on is still there. To remove it, run the Scrimmage installer again, or open Scrimmage terminal from the Start menu and run: scrimmage freecad uninstall`
5. **Open FreeCAD:**
   - `FreeCADRunning` is `InventorRunning`'s WMI query for `FreeCAD.exe`. `FreeCADAction` follows
     `InventorAction`'s rule.
   - `FreeCADOpenNote` is the Ready page line, placed after the Inventor line when both apply:
     - add: `FreeCADOpenAdd=FreeCAD is open. After installing, restart FreeCAD to see the Scrimmage workbench.`
     - update: `FreeCADOpenUpdate=FreeCAD is open. After installing, restart FreeCAD to use the new copy of the FreeCAD add-on.`
     - remove: `FreeCADOpenRemove=FreeCAD is open. After this, restart FreeCAD to remove the Scrimmage workbench.`
   - `FreeCADRestartLine` is the finish-page line, with FreeCAD checked again:
     - add, open: `FinishedFreeCAD=To see the Scrimmage workbench in FreeCAD, restart FreeCAD.`
     - add, closed: `FinishedFreeCADNext=The Scrimmage workbench appears in FreeCAD the next time you start it.`
     - update, open: `FinishedFreeCADUpdated=To use the new copy of the FreeCAD add-on, restart FreeCAD.`
     - update, closed: nothing.
     - remove, open: `FinishedFreeCADRemoved=The Scrimmage workbench goes away when you restart FreeCAD.`
   - A parts change says `FreeCADAdded=The FreeCAD add-on was added.` or `FreeCADRemoved=The FreeCAD add-on was removed.`
     before the restart line.
6. **Offered parts:**
   - A `[Registry]` entry: `Root: HKCU; Subkey: "Software\Scrimmage\Installer"; ValueType: string; ValueName: "OfferedParts"; ValueData: "{code:OfferedPartsNow}"; Flags: uninsdeletekey`,
     plus `Root: HKCU; Subkey: "Software\Scrimmage"; Flags: uninsdeletekeyifempty`. Both are written on every run that
     installs, including a parts change.
   - `OfferedPartsNow` is `robot`, `inventor` if `InventorInstalled`, and `freecad` if `FreeCADInstalled`.
   - `InitializeSetup` reads the old value (`RegQueryStringValue`). With none, it's `robot,inventor`.
   - `NewParts` = `PartsMinus(OfferedPartsNow, <old value>)`. When the parts page is shown (not silent) and
     `Installed`, the new parts are ticked in addition to `StatusTicks`. They are added to the `WizardSelectComponents`
     argument, not to `PartsBefore`, so the "(installed)" marks still follow `status`. A first install ticks
     everything offered, as today.

- [ ] **Step 1: Write the failing tests**, one per piece:
  - `test_iss_offers_the_freecad_add_on_when_freecad_is_installed`
  - `test_iss_freecad_is_a_part_wherever_inventor_is`
  - `test_iss_run_status_command_line_is_unchanged` (Review Focus 1)
  - `test_iss_addon_failed_lines_set_each_add_ons_problem` (Review Focus 3: both problems can be set in one run; each
    box shows its own reason)
  - `test_iss_ready_and_finish_pages_say_when_to_restart_freecad`, with the exact copy above
  - `test_iss_records_offered_parts_and_ticks_new_ones`
  - Update the existing tests that list parts or messages.
- [ ] **Step 2: Run:** `SCRIMMAGE_SKIP_INVENTOR=1 .venv/Scripts/python -m pytest -q tests/test_installer_script.py`.
  The new ones should fail.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the same command. All should pass. Then compile in PowerShell:
  `& "C:\Program Files\Inno Setup 7\ISCC.exe" /Q "/O$env:TEMP\claude\s\771178624156\scratchpad\iscc-out" "/DAppVersion=0.1.0" tools\installer\scrimmage.iss`.
  It should exit 0, at about 199.14 MB. Never run the result.
- [ ] **Step 5: Commit** `Installer: the FreeCAD add-on part, per-add-on problems, offered parts`.

### Task 5: the workflow's smoke test

**Files:**
- Modify: `.github/workflows/windows-installer.yml`
- Test: `tests/test_installer_script.py` (the workflow tests, e.g. `test_workflow_smoke_tests_install_and_uninstall`)

- [ ] **Step 1: Write the failing test** `test_workflow_smoke_tests_the_freecad_add_on`. Before the first install,
  the smoke step:
  - creates `$env:LOCALAPPDATA\Programs\FreeCAD 1.1\bin\freecadcmd.exe` (empty) and makes sure `$env:APPDATA\FreeCAD`
    doesn't exist;
  - installs with `/COMPONENTS` including `freecad`, then checks `$env:APPDATA\FreeCAD\v1-1\Mod\Scrimmage\package.xml`
    and an `INSTALLED_BY.json` whose `scrimmage` is the installed `python\Scripts\scrimmage.exe`;
  - runs a `/MODIFY` that removes `freecad` (the folder must be gone) and one that adds it back (it must be there);
  - after the uninstall, checks the folder is gone and `HKCU:\Software\Scrimmage` doesn't exist.

  Assert the order of these in the step's text, in the style of the existing workflow tests.
- [ ] **Step 2: Run** `tests/test_installer_script.py`. It should fail.
- [ ] **Step 3: Implement** in the existing smoke-test step, keeping its other `/COMPONENTS` runs working. Each
  `/MODIFY` must name every part it keeps.
- [ ] **Step 4: Run** it again. It should pass.
- [ ] **Step 5: Commit** `Installer workflow: smoke-test the FreeCAD add-on`.

### Task 6: docs

**Files:**
- Modify: `docs/getting-started/install.md`, `docs/freecad.md`
- Test: `tests/test_getting_started_docs.py` (if it pins wording you change)

- [ ] **Step 1:** `install.md`:
  - The parts table gains `| **FreeCAD add-on** | The **Scrimmage** workbench in FreeCAD. Only offered when FreeCAD 1.1 or newer is installed on this computer, and then ticked for you. |`
    after the Inventor add-in.
  - The add-or-remove section names it.
  - The Inventor-open sentence gains: `If FreeCAD is open, restart it afterwards to see the change.`
  - Step 4 (Finish) gains the FreeCAD restart.
- [ ] **Step 2:** `freecad.md` Install, Windows bullet:
  - Lead with `The Scrimmage installer's **FreeCAD add-on** part installs it for you (and updates and removes it).`
  - The installer replaces a Scrimmage add-on that's already in that folder and from then on owns it.
  - Document `scrimmage freecad uninstall [--to]`.
  - State the never-started rule (FreeCAD 1.1 that hasn't been started yet: `v1-1\Mod` is created).
- [ ] **Step 3: Run** `SCRIMMAGE_SKIP_INVENTOR=1 .venv/Scripts/python -m pytest -q tests/test_getting_started_docs.py tests/test_installer_script.py tests/test_freecad_tools.py`.
  All should pass.
- [ ] **Step 4: Commit** `Docs: the installer's FreeCAD add-on part; scrimmage freecad uninstall`.
