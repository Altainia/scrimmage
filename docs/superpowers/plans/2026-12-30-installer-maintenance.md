# Installer maintenance (upgrade, add or remove parts, repair, uninstall) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Running `ScrimmageSetup` on a computer that has Scrimmage opens a maintenance page (Upgrade / Add or remove parts / Repair / Uninstall / Replace), and Add or remove parts changes only the changed part.

**Architecture:** postinstall.py gains `status` (which parts are really installed) and `modify` (add/remove robot and inventor, the robot removal computed from installed metadata). scrimmage.iss reads its own Apps-list entry, shows a custom radio page, pre-ticks the parts page from `status`, and in modify mode skips `python\`/`app\` (and `wheels\` unless adding Robot code) through `Check:` functions, with the payload reordered so a skipped block isn't decompressed.

**Tech Stack:** Inno Setup 7 (Pascal Script), Python 3.13 standard library (postinstall.py runs before Scrimmage is installed), pytest, GitHub Actions (windows-latest).

**Spec:** `docs/superpowers/specs/2026-12-30-installer-maintenance-design.md` (builds on `docs/superpowers/specs/2026-12-04-windows-installer-design.md`).

## Global Constraints

- postinstall.py stays standard library only; its messages are English (the installer's), and it reconfigures its streams to UTF-8 as today.
- Never run a compiled installer or `unins000.exe` on the development machine. Compiling with `C:\Program Files\Inno Setup 7\ISCC.exe` is allowed; running the result is the workflow's job and the user's.
- Never touch the real `%LOCALAPPDATA%\Programs\Scrimmage`, `Documents\Scrimmage`, `%APPDATA%\Autodesk\ApplicationPlugins`, `%APPDATA%\scrimmage`, `%LOCALAPPDATA%\scrimmage`, or Apps-list keys other than throwaway `ScrimmageInventorTest-*` ones; tests use tmp folders and `--plugins-to`.
- Run Python tests with `SCRIMMAGE_SKIP_INVENTOR=1`, with the venv's Python (`.venv\Scripts\python.exe -m pytest`).
- Silent runs without `/MODIFY` behave exactly as today (a full install).
- postinstall exit codes keep their meanings for every subcommand: 0 done, 1 failed, 2 Inventor add-in install failed (warning), 3 Inventor add-in removal failed (warning).
- The install step stays in an `AfterInstall` on the last `[Files]` entry (an exception there rolls back before Inno writes its record).
- Files are UTF-8 without tabs (an existing test checks the .iss and workflow).
- Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Don't push.

## Review Focus

- A student runs the same installer and changes nothing: Next on the parts page says "Nothing to change" and stays; silent `/MODIFY` with no change exits 0.
- Robot code removed, then Scrimmage started: `scrimmage bench run` and the editor still work (no base dependency uninstalled; `pip check` passes). Task 3 and Task 4 pin this.
- Inventor add-in failed to install last time (Inventor was open): the next run's parts page shows it unticked so it can be added. Task 1 (`status`) and Task 6 (pre-tick) pin this.
- Scrimmage is open during Add or remove parts: the installer asks to close it (python.exe registered). Task 5 pins it in the .iss text; the hand test checks it.
- An install folder whose `python\` was deleted: no Add or remove parts offered; Repair offered. Task 2 (modify refuses) and Task 6 (page rows) pin this.

---

### Task 1: postinstall `status`

**Files:**
- Modify: `tools/installer/postinstall.py` (module docstring, `main`, new `_status`)
- Test: `tests/test_installer_tools.py`

**Interfaces:**
- Produces: `postinstall.py status --root DIR [--plugins-to DIR]` prints one line, the installed parts comma-separated in the order `robot,inventor` (empty line when neither), exit 0; exit 1 with a message on stderr when `root\python\python.exe`, `root\app` or `root\app\INSTALLED_BY_SETUP` is missing (broken). Python function `installed_parts(root: Path, plugins_to: Path) -> list[str]`.
- robot: a `scrimmage_lockstep-*.dist-info` folder in `root\python\Lib\site-packages`. inventor: `plugins_to\Scrimmage.bundle` is a folder and `_ours(root, bundle)`.

- [ ] **Step 1: Write the failing tests** `test_status_reports_parts_from_the_computer` (a `_root(tmp_path)` with `python\python.exe` touched and the marker written: `[]`; add `python\Lib\site-packages\scrimmage_lockstep-0.12.0.dist-info\`: `["robot"]`; add a bundle whose settings.json names `root\python\Scripts\scrimmage.exe`: `["robot", "inventor"]`; a bundle naming another path: no `inventor`; `main(["status", ...])` prints `robot,inventor` and returns 0) and `test_status_says_a_broken_install_is_broken` (no python.exe → exit 1, stderr names the missing path; same for no marker).
- [ ] **Step 2: Run** `.venv\Scripts\python.exe -m pytest tests/test_installer_tools.py -k status -v` — expect FAIL (no `status` subcommand).
- [ ] **Step 3: Implement** `installed_parts` and the `status` subparser; a shared `_broken(root) -> str | None` (the message, or None) for Task 2 to reuse.
- [ ] **Step 4: Run** the same command — expect PASS; then the whole file: `-k "not end_to_end"` — expect PASS.
- [ ] **Step 5: Commit** `postinstall status: which parts the computer really has`.

### Task 2: postinstall `modify` (Inventor, adding Robot code, refusals, log)

**Files:**
- Modify: `tools/installer/postinstall.py`
- Test: `tests/test_installer_tools.py`

**Interfaces:**
- Consumes: `_broken(root)` (Task 1), `_run_pip`, `_run_inventor`, `_uninstall_rule`.
- Produces: `modify --root DIR --add PARTS --remove PARTS --documents DIR [--plugins-to DIR] [--key NAME] [--log FILE]`; PARTS is a comma list of `robot`/`inventor`, possibly empty (`--add ""`). A function `robot_install_args(root: Path, extras: str) -> list[str]` factored out of `_install` (the pip arguments `install` uses with Robot code), so install and modify cannot drift. Task 3 fills in robot removal; until then `--remove robot` returns 1 with "not yet".

- [ ] **Step 1: Write the failing tests**
  - `test_modify_adds_robot_with_installs_pip_arguments`: with `pip_calls`, `_wheels(root)`, marker and python.exe present: `modify --add robot --remove ""` returns 0; `pip_calls[-1]` equals what `install --components scrimmage,robot` produced (run both, compare the lists); `wheels\` is gone afterwards.
  - `test_modify_inventor_add_and_remove`: monkeypatch `_run_inventor` to record `(action)` and return 0: `--add inventor` → `["install"]`; `--remove inventor` with a bundle naming this root → `["install", "uninstall"]`; `_run_inventor` returning 2 on add → exit 2.
  - `test_modify_refuses_a_broken_install`: no python.exe → exit 1, stderr contains "Repair"; no pip call.
  - `test_modify_with_nothing_to_change_does_nothing`: `--add "" --remove ""` → 0, no pip call, no inventor call.
  - `test_modify_appends_to_the_log`: an existing `install.log` with "before\n" keeps it, and gains a line starting `Scrimmage modify`.
  - `test_modify_rejects_unknown_parts`: `--add scrimmage` → 1.
- [ ] **Step 2: Run** `-k modify -v` — expect FAIL.
- [ ] **Step 3: Implement** `robot_install_args`, `_modify`, the subparser; make `_install` use `robot_install_args`. Documents: `_copy_to_documents` is not run by modify (nothing to copy for a parts change; `--documents` is accepted for the .iss's uniform command line).
- [ ] **Step 4: Run** `-k "not end_to_end"` — expect PASS (the existing install tests prove the refactor kept install's arguments).
- [ ] **Step 5: Commit** `postinstall modify: add or remove the Inventor add-in, add Robot code`.

### Task 3: postinstall removes Robot code to match a fresh install without it

**Files:**
- Modify: `tools/installer/postinstall.py`
- Test: `tests/test_installer_tools.py`

**Interfaces:**
- Consumes: `_modify` (Task 2).
- Produces: `ROBOT_WALK_SCRIPT`, a standard-library script run by the installed Python as `python -c ROBOT_WALK_SCRIPT <json args>`, printing a JSON list of distribution names to uninstall; a pure function `robot_only(dists: dict[str, list[str]], provides_extras: dict[str, list[str]], base_roots: list[str], robot_roots: list[str]) -> list[str]` holding the walk (also embedded in, or imported by, the script — the builder picks, but the tested function is the one that runs), where `dists` maps a canonical name to its `Requires-Dist` strings.
- Roots — base: `scrimmage[mcp,cad,bench]`, `matplotlib`, `pip`, `setuptools`, `wheel`. Robot: `scrimmage[robotpy,nt]`'s extra-only requirements, `scrimmage-lockstep`, `robotpy_packages(app)` names, `ROBOT_PACKAGES`. Markers are evaluated with the standard library only (no `packaging` in the private Python before install? — it is installed as a pip vendor only: the builder evaluates markers with a small evaluator for `extra == "x"`, `python_version`, `sys_platform`, `platform_system`, `implementation_name`, or runs pip's vendored `pip._vendor.packaging`, which the installed Python has. Prefer pip's vendored copy; a test fakes the input either way).
- Then `pip uninstall -y <names>` and `pip check`; either failing → exit 1 with the log tail and "choose Repair".

- [ ] **Step 1: Write the failing tests**
  - `test_robot_only_keeps_what_the_base_needs`: dists `{scrimmage: ['numpy', 'pyntcore; extra == "nt"', 'robotpy-cli; extra == "robotpy"'], numpy: [], pyntcore: ['robotpy-wpiutil', 'numpy'], robotpy-wpiutil: [], robotpy-cli: ['tomli'], tomli: [], scrimmage-lockstep: ['numpy']}`, base roots `["scrimmage[mcp]"]`, robot roots `["scrimmage[robotpy,nt]", "scrimmage-lockstep"]` → `["pyntcore", "robotpy-cli", "robotpy-wpiutil", "scrimmage-lockstep", "tomli"]` (sorted; no `numpy`, no `scrimmage`).
  - `test_robot_only_ignores_requirements_not_installed`: a requirement naming an absent distribution is skipped, not an error.
  - `test_modify_removes_robot_then_checks`: monkeypatch the walk runner to return `["pyntcore"]`; `pip_calls` records `["uninstall", "-y", "pyntcore"]` then `["check"]`; a fake `_run_pip` failing `check` → exit 1, stderr contains "Repair".
- [ ] **Step 2: Run** `-k "robot_only or removes_robot" -v` — expect FAIL.
- [ ] **Step 3: Implement** `robot_only`, the walk script and its runner, and the remove branch of `_modify`.
- [ ] **Step 4: Run** `-k "not end_to_end"` — expect PASS.
- [ ] **Step 5: Commit** `postinstall modify: removing Robot code removes what only it needed`.

### Task 4: the opt-in end-to-end test adds and removes Robot code for real

**Files:**
- Modify: `tests/test_installer_tools.py::test_end_to_end_stage_install_update`

**Interfaces:**
- Consumes: `modify` (Tasks 2–3), `status` (Task 1).

- [ ] **Step 1: Extend the test**: after its existing install/update steps, with Robot code not installed: drop a marker file `python\keep.txt`; copy `out\wheels` to `root\wheels`; run `modify --add robot --remove ""` → 0; `status` prints `robot`; `import scrimmage_lockstep` works; `keep.txt` is still there; run `modify --add "" --remove robot` → 0; `import scrimmage_lockstep` fails; `python -m pip check` passes; `scrimmage.exe bench run app\examples\bench\pinch_car.toml` (the test's existing run helper) succeeds; `status` prints an empty line.
- [ ] **Step 2: Run it** (downloads hundreds of MB; background, no short timeout): `SCRIMMAGE_INSTALLER_E2E=1 SCRIMMAGE_SKIP_INVENTOR=1 .venv\Scripts\python.exe -m pytest tests/test_installer_tools.py -k end_to_end -v` — expect PASS. If the remove walk uninstalls something the base needs, this is where it shows: fix in Task 3's roots, not here.
- [ ] **Step 3: Commit** `Installer end-to-end test: add and remove Robot code without replacing python\`.

### Task 5: scrimmage.iss — payload order, close prompt, and the modify-mode `Check:`s

**Files:**
- Modify: `tools/installer/scrimmage.iss`
- Test: `tests/test_installer_script.py` (update `test_iss_calls_postinstall_with_its_arguments` and `test_iss_replaces_python_and_app_on_update`; add `test_iss_payload_order_lets_a_parts_change_skip_python_and_app`, `test_iss_asks_to_close_a_scrimmage_started_from_its_shortcut`, `test_iss_parts_change_leaves_other_shortcuts_alone`)

**Interfaces:**
- Produces (Pascal, for Task 6): `var ModifyMode: Boolean` (False until Task 6 sets it), `function FullInstall: Boolean` (= not ModifyMode), `function NeedWheels: Boolean` (= not ModifyMode or robot being added), `function OtherShortcuts: Boolean` (= not ModifyMode), `function AddingRobot: Boolean`, `var PartsBefore: String` (comma list, from Task 6).
- `[Files]` order, each later group starting its own solid block (`solidbreak`), so a skipped group's block is never decompressed (each solid block is a separate stream Inno seeks to):
  1. `icon\scrimmage.ico`;
  2. `{#Stage}\wheels\*` with `Check: NeedWheels`, `solidbreak`;
  3. `{#Stage}\python\*` with `Check: FullInstall`, `solidbreak`;
  4. `{#Stage}\app\*` with `Check: FullInstall`;
  5. last, `{#Stage}\postinstall.py` with `solidbreak` and `AfterInstall: RunPostinstall` (unchanged otherwise).
  Record the compiled .exe's size against today's in the commit message. If ISCC rejects the layout or the size grows by more than 5%, stop and report rather than switching compression off.
- `[InstallDelete]` python/app/wheels lines: `Check: FullInstall`. The desktop `.lnk` line: `Check: FullInstall`. The Java `.lnk` line unchanged (`Components: not robot`).
- `[Icons]`: every entry except **Build Scrimmage's Java support** gets `Check: OtherShortcuts`.
- `RegisterExtraCloseApplicationsResources`: also `{app}\python\python.exe` and `{app}\python\python3*.dll` (find the DLL name with FindFirst, or the `python.txt` version pin's `3xx`).
- `RunPostinstall` builds `install ...` when FullInstall, `modify --add ... --remove ... --documents ...` otherwise (the add/remove lists from `PartsBefore` vs `WizardSelectedComponents(False)`, `scrimmage` dropped).

- [ ] **Step 1: Write/update the failing tests** (text checks): the order and flags above; `NeedWheels`/`FullInstall` on the entries; python.exe and the DLL in `RegisterExtraCloseApplicationsResources`; every `[Icons]` entry but the Java one has `Check: OtherShortcuts`; `RunPostinstall` contains both `' install --root '` and `' modify --root '` and `' --add '`/`' --remove '`; postinstall.py's argparse names `--add` and `--remove`.
- [ ] **Step 2: Run** `.venv\Scripts\python.exe -m pytest tests/test_installer_script.py -v` — expect the new ones FAIL.
- [ ] **Step 3: Implement** in scrimmage.iss.
- [ ] **Step 4: Run** the file's tests — PASS; then compile: `python tools/installer/build.py tools/installer/out` (if `out\` is stale) and `"C:\Program Files\Inno Setup 7\ISCC.exe" /DAppVersion=0.1.0 tools\installer\scrimmage.iss` — expect "Successful compile". Do NOT run the output. Note the .exe size against `dist\ScrimmageSetup-0.1.0.exe` from before (199,133,636 bytes).
- [ ] **Step 5: Commit** `Installer: payload ordered for parts changes; asks to close a shortcut-started Scrimmage; modify-mode checks`.

### Task 6: scrimmage.iss — what's installed, the maintenance page, the parts page, Uninstall, `/MODIFY`

**Files:**
- Modify: `tools/installer/scrimmage.iss`
- Test: `tests/test_installer_script.py` (add `test_iss_maintenance_page_offers_what_fits`, `test_iss_silent_runs_stay_full_installs_unless_modify`, `test_iss_parts_page_ticks_what_is_installed`, `test_iss_uninstall_hands_over_to_the_uninstaller`)

**Interfaces:**
- Consumes: Task 5's functions and vars; postinstall `status` (Task 1).
- Reads `HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\{C65D7711-E101-4082-94E8-CF513CD2AFF7}_is1`: `DisplayVersion`, `InstallLocation`, `UninstallString` (strip quotes), `Inno Setup: Selected Components`.
- Version compare: numeric part as the preprocessor cuts it (a Pascal function `NumericPart(S)` mirroring `ScanVersionChar`), compared with `StrToVersion` + `ComparePackedVersion` (Inno 6.1+); equal numbers but different strings → "different build" (Upgrade row).
- Page: `CreateInputOptionPage(wpWelcome, ...)` with exclusive radio buttons, built per the spec's table; `ShouldSkipPage` skips it on a first install; choices' captions and one-line descriptions as quoted in the spec (`[CustomMessages]`).
- Parts pre-tick: run `{app}\python\python.exe -E -s {app}\postinstall.py status --root {app}` with `ExecAndCaptureOutput` in `InitializeWizard`; on exit 0 `WizardSelectComponents` from its line (`robot`/`!robot`, `inventor`/`!inventor`); on failure, Inno's record (leave Inno's default). `PartsBefore` = the status line (or the record).
- Nothing to change: in `NextButtonClick(wpSelectComponents)`, when ModifyMode, not `WizardSilent`, and the selection equals `PartsBefore`: `MsgBox(CustomMessage('NothingToChange'))`, return False. `NothingToChange=Nothing to change: tick or untick a part, or Cancel.`
- Tasks page skipped in ModifyMode (`ShouldSkipPage(wpSelectTasks)`).
- Ready memo (`UpdateReadyMemo`) in ModifyMode: "Add: …" / "Remove: …" ("nothing" when empty).
- Uninstall choice: on Next from the page, `Exec(UninstallString, '', '', SW_SHOW, ewNoWait, …)`, then end setup without an error dialog (`WizardForm.Close` after setting a flag so `CancelButtonClick` doesn't ask "Exit Setup?"; Confirm := False).
- Silent: a bare `/MODIFY` switch is found by scanning `ParamStr(1..ParamCount)` case-insensitively (`{param:...}` reads only `/NAME=value`).
  - Silent with `/MODIFY`, same version, not broken: ModifyMode; parts from `/COMPONENTS` (Inno applies it) against `PartsBefore`. With no change, postinstall's `modify --add "" --remove ""` does nothing and setup exits 0.
  - Silent with `/MODIFY` otherwise (different version, broken, nothing installed): `Log` the reason and return False from `InitializeSetup` (Inno's exit code 1, "Setup failed to initialize").
  - Silent without `/MODIFY`: a full install as today; the maintenance page is never shown in silent mode.
- Finish page in ModifyMode: "Robot code was added." / "Robot code was removed." / "The Inventor add-in was added." / "… removed.", plus today's Inventor lines.

- [ ] **Step 1: Write the failing tests** (text checks): the uninstall key path with the AppId; the four rows' captions present in `[CustomMessages]`; `CreateInputOptionPage(wpWelcome`; `status --root` in the code; `WizardSelectComponents(`; `NothingToChange` used only with `not WizardSilent`; `/MODIFY` parsed; `wpSelectTasks` skipped in ModifyMode; `UninstallString` executed with `ewNoWait`.
- [ ] **Step 2: Run** `tests/test_installer_script.py` — expect FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the script tests — PASS; compile with ISCC as in Task 5 — "Successful compile". Do NOT run the output.
- [ ] **Step 5: Commit** `Installer: run again, it offers upgrade, add or remove parts, repair or uninstall`.

### Task 7: the workflow's smoke test changes parts silently

**Files:**
- Modify: `.github/workflows/windows-installer.yml` (the "Smoke test" step)
- Test: `tests/test_installer_script.py::test_workflow_smoke_tests_install_and_uninstall` (extend)

**Interfaces:**
- Consumes: `/MODIFY` (Task 6), `status` (Task 1).

- [ ] **Step 1: Extend the test**: the smoke step's script runs the setup with `/MODIFY` and `/COMPONENTS="scrimmage,robot"`, then with `/MODIFY` and `/COMPONENTS="scrimmage"`, between the existing update and the uninstall; it checks a marker file in `python\` survives, `import scrimmage_lockstep` succeeds then fails, `pip check` passes, and the bench run works after the removal.
- [ ] **Step 2: Run** — FAIL.
- [ ] **Step 3: Implement** in the workflow (PowerShell, as the existing steps; `-Wait -PassThru`, exit codes checked, the setup log printed on failure). Time each `/MODIFY` run and print it (the spec's "about a minute"/"seconds").
- [ ] **Step 4: Run** the script tests — PASS. The workflow itself runs only when the user approves a run (`workflow_dispatch`).
- [ ] **Step 5: Commit** `Installer workflow: smoke-test adding and removing Robot code with /MODIFY`.

### Task 8: the install guide and the original design

**Files:**
- Modify: `docs/getting-started/install.md` (Updating, new "Adding or removing parts", Uninstalling)
- Modify: `docs/superpowers/specs/2026-12-04-windows-installer-design.md` ("Updating" points to the new design)
- Test: run `tests/test_match_docs.py` and any docs link test (`.venv\Scripts\python.exe -m pytest tests -k "docs or links" -q`)

- [ ] **Step 1: Write** the guide's text as the spec's Docs section says (plain words for students; the Releases page has every version; if a parts change fails, run it again and choose **Repair**).
- [ ] **Step 2: Run** the docs tests — PASS.
- [ ] **Step 3: Commit** `Install guide: upgrading, adding or removing parts, uninstalling from the installer`.
