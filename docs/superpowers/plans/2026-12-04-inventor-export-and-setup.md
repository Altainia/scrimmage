# Inventor Export Button, CAD-Folder Exports and Add-in Installer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An **Export for Scrimmage** button and a **Scrimmage settings** button in Inventor, exports written to the
team's CAD folder when set, choices that follow a moved export, and `ScrimmageInventorSetup.exe`, which installs the
add-in without Scrimmage.

**Architecture:** A new Inventor-free C# library (`Scrimmage.Inventor.Common`) holds the team-folder file, the
assembly identity and the export-location rule, shared by the add-in, the installer and the console exporter (whose
hidden subcommands let the Python tests check the rule without Inventor). Python learns the same identity to adopt an
import file whose export moved. The installer is a WinForms single-file exe that embeds the add-in's build output.

**Tech Stack:** C# / .NET 8 (`net8.0-windows`, WinForms), Inventor 2025+ COM API, Python 3.13, pytest.

**Spec:** `docs/superpowers/specs/2026-12-04-inventor-export-and-setup-design.md`

## Global Constraints

- Agents only read the user's Inventor: never save, modify or close the user's documents; never quit or restart
  Inventor. Never install into the real `%APPDATA%\Autodesk\ApplicationPlugins`; tests install into temp folders.
- Tests never touch the real `folders.json` (set `SCRIMMAGE_FOLDERS` / `SCRIMMAGE_CACHE` to temp paths) or the real
  Apps-list key `HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\ScrimmageInventor` (tests pass their own key
  name and delete it afterwards).
- Run Python tests with `SCRIMMAGE_SKIP_INVENTOR=1`. Run targeted test files, not the whole suite (it takes ~1.5 h on
  this machine; `test_aim_upward` and `test_range_e2e` speed tests fail here regardless).
- Never commit student CAD or exports of it, `.claude/`, or `Autodesk.Inventor.Interop.dll`.
- `inventor/dist/` is committed and rebuilt with `python tools/build_inventor.py` after any C# change
  (`tests/test_inventor_dist.py` checks the source hash).
- Python user-facing text goes through `i18n.t` with a literal American English source; C# messages are English.
- Names, verbatim: buttons **Send to Scrimmage**, **Export for Scrimmage**, **Scrimmage settings**; folder
  `<CAD folder>\Inventor\<assembly name>.scrimmage-inventor`; installer `ScrimmageInventorSetup.exe`; Apps-list key
  `ScrimmageInventor`, publisher `Scrimmage`; bundle version `1.1.0`; import-file key `assembly` in `[import]`.
- Dialog texts, verbatim:
  - missing CAD folder: `The CAD folder {path} isn't there. Is the drive connected?\n\nExport beside the assembly instead?`
  - other assembly: `{target} holds the export of {other}.\n\nReplace it with {this}?` (No: `Nothing was written. Rename the assembly to export it.`)
  - export done: `Exported to\n{folder}\n\nOpen the folder?`

## Review Focus

1. A CAD folder spelled differently from the assembly path (trailing `\`, other letter case, `/` separators, a mapped
   drive letter vs the same folder) — "inside the CAD folder" must still be detected for the first three; a mapped
   drive vs UNC path is treated as outside (documented). Task 1 tests the first three.
2. `folders.json` missing, not JSON, not an object, or holding other keys (`code`) — read as "not set"; writing keeps
   other keys and replaces the file in one step. Task 1 tests it.
3. Inventor running while the installer installs or removes — nothing half-replaced; the bundle is built beside and
   renamed in. Task 4 tests it with a stand-in process check.
4. An existing full-Scrimmage install (`Contents\settings.json`) updated by the installer keeps `settings.json`.
   Task 4 tests it.
5. An assembly name with spaces, `&` or non-ASCII letters (`R&D Träger.iam`) — export folder and identity round-trip
   between C# and Python. Tasks 1 and 3 test it.

---

### Task 1: The shared rule: team folders, assembly identity, export place

**Files:**
- Create: `inventor/Scrimmage.Inventor.Common/Scrimmage.Inventor.Common.csproj` (no `UsesInventor`;
  `UseWindowsForms` true for Task 2/4's shared CAD-folder panel), `TeamFolders.cs`, `AssemblyIdentity.cs`,
  `ExportPlace.cs`
- Modify: `inventor/ScrimmageInventor.sln` (add the project); `Scrimmage.Inventor.Core.csproj`,
  `Scrimmage.Inventor.Export.csproj` (reference Common)
- Modify: `inventor/Scrimmage.Inventor.Export/Program.cs` (hidden subcommands, before the 2-argument export path)
- Modify: `scrimmage/inventor_tools.py` (`_dist_files`: bundle Contents also gets `Scrimmage.Inventor.Common.dll`)
- Modify: `tools/build_inventor.py` (copy Common.dll into dist)
- Test: `tests/test_inventor_common.py` (Windows only; runs `inventor/dist/ScrimmageInventorExport.exe`)

**Interfaces:**
- Produces (C#, namespace `Scrimmage.Inventor.Common`):
  - `TeamFolders.CacheDir() -> string` — `SCRIMMAGE_CACHE`, else `~/.cache/scrimmage` when it is a folder and
    `%LOCALAPPDATA%\scrimmage` doesn't exist, else `%LOCALAPPDATA%\scrimmage` (as `scrimmage/settings.py:cache_dir`).
  - `TeamFolders.Store() -> string` — `SCRIMMAGE_FOLDERS`, else `CacheDir()\folders.json`.
  - `TeamFolders.Cad() -> string?` — `SCRIMMAGE_CAD`, else `"cad"` from the store; `~` expanded; null if unset/empty or
    the file is missing/bad. `TeamFolders.CadFromEnvironment -> bool`.
  - `TeamFolders.SetCad(string? path)` — keeps other string keys, removes `"cad"` for null, writes a temp file in the
    store's folder then renames over (as `teamfolders.set_folder`).
  - `AssemblyIdentity.Of(string assemblyFile, string? cad) -> string` — inside `cad` (full paths, case-insensitive,
    separators normalised, trailing separators ignored): `"{cad}/" + relative path with "/"`, lower-cased; else the
    full path lower-cased with `\`.
  - `ExportPlace.For(string assemblyFile, string? cad) -> (string Folder, PlaceKind Kind)` with
    `enum PlaceKind { Beside, Cad, CadMissing }` — `Beside` (no cad, or assembly inside it),
    `Cad` (`<cad>\Inventor\<name>.scrimmage-inventor`), `CadMissing` (cad set, folder doesn't exist; Folder is the
    beside folder).
  - `ExportPlace.Occupant(string folder, string assemblyFile, string? cad) -> (OccupantKind Kind, string? Other)` with
    `enum OccupantKind { Free, Same, Other }` — reads `inventor.json` `assembly.file` there; `Other` when its identity
    differs (Other = that file). A non-export folder is left to `ExportWriter.CheckTarget`.
- Produces (exporter subcommands, stdout one JSON object, exit 0; exit 2 with one stderr line on bad use):
  `--cad` → `{"cad": str|null, "env": bool}`; `--set-cad PATH` (empty string clears) → `{"cad": ...}`;
  `--identity FILE` → `{"identity": str}`; `--place FILE` → `{"folder": str, "kind": "beside"|"cad"|"cad-missing",
  "identity": str}`; `--occupant FOLDER FILE` → `{"kind": "free"|"same"|"other", "other": str|null}`.
  None of them touches Inventor or loads its interop.

- [ ] **Step 1: Write the failing tests** (`tests/test_inventor_common.py`; a helper runs the exe with `env` holding
  `SCRIMMAGE_FOLDERS=tmp/folders.json`, `SCRIMMAGE_CACHE=tmp/cache`, no `SCRIMMAGE_CAD`)

```python
def test_cad_unset_when_no_file()                     # {"cad": None, "env": False}
def test_cad_bad_file_is_unset()                      # "not json", "[1]" -> None
def test_set_cad_keeps_other_keys()                   # {"code": "C:/c"} kept; "cad" written; then "" removes it
def test_cad_env_wins()                               # SCRIMMAGE_CAD set -> that, env True
def test_python_reads_what_csharp_wrote()             # --set-cad X, then teamfolders.folders()["cad"] == Path(X)
def test_csharp_reads_what_python_wrote()             # teamfolders.set_folder("cad", X), then --cad == X
def test_place_beside_without_cad()
def test_place_beside_when_inside_cad()               # cad given as "C:/T/CAD/", assembly "c:\\t\\cad\\Sub\\Arm.iam"
def test_place_in_cad_inventor_folder()               # -> <cad>\Inventor\Arm.scrimmage-inventor, kind "cad"
def test_place_cad_missing()                          # kind "cad-missing", folder = beside
def test_identity_relative_inside_cad()               # "{cad}/sub/r&d träger.iam"
def test_identity_full_path_outside_cad()
def test_occupant_free_same_other(tmp_path)           # writes inventor.json files with assembly.file
```

- [ ] **Step 2:** Run `pytest tests/test_inventor_common.py -q`. Expected: FAIL (unknown option).
- [ ] **Step 3:** Implement the Common project and the subcommands; reference Common from Core and Export.
- [ ] **Step 4:** `python tools/build_inventor.py`; then `pytest tests/test_inventor_common.py tests/test_inventor_dist.py
  tests/test_inventor_tools.py -q`. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Inventor: the team folder, assembly identity and export place, shared in C#"`

### Task 2: The buttons: Export for Scrimmage, Scrimmage settings, Send to the CAD folder

**Files:**
- Modify: `inventor/Scrimmage.Inventor.AddIn/AddInServer.cs` (three buttons; shared export routine), `Launch.cs`
- Create: `inventor/Scrimmage.Inventor.Common/CadFolderPanel.cs` (WinForms control: current folder or "not set",
  **Browse...**, **Clear**, the env-var line; used by the Settings dialog here and the installer in Task 4),
  `inventor/Scrimmage.Inventor.AddIn/SettingsDialog.cs`
- Create: icons `Resources/export16.png`, `export32.png`, `settings16.png`, `settings32.png`
- Modify: `inventor/Scrimmage.Inventor.AddIn/PackageContents.xml` (`AppVersion="1.1.0"`, description naming the
  buttons)
- Modify: `docs/inventor.md` (the three buttons, Where the files go, sharing through the CAD folder and the
  one-person-at-a-time caveat, the hand-check list)
- Test: `tests/test_inventor_tools.py` (extend: manifest version 1.1.0; the bundle has Common.dll; the add-in DLL embeds
  the four new icons — read the DLL's manifest resource names with `System.Reflection.Metadata`-free check: search the
  DLL bytes for the logical names)

**Interfaces:**
- Consumes: Task 1 `TeamFolders`, `ExportPlace`, `AssemblyIdentity`.
- Produces: button internal names `Scrimmage.SendToScrimmage` (unchanged), `Scrimmage.ExportForScrimmage`,
  `Scrimmage.Settings`.

Behaviour (spec, "Design"): one routine `Export(app, out string? folder)` used by both buttons — active assembly,
saved (else "Save the assembly first: Scrimmage names the export after it."), `ExportPlace.For`, on `CadMissing` the
missing-folder question (No: return), `ExportPlace.Occupant` → on `Other` the replace question (No: the "Nothing was
written" message), then `CheckTarget`, progress bar titled by the button's name, `Write`. Export button: the
export-done question, Yes runs `explorer.exe` with the folder. Send: then `Launch.Edit` as now. Send is added to the
panel only when `Launch.Find` finds Scrimmage at `Activate` (an existing Send control from an earlier load is deleted
otherwise). Settings: enabled always; the dialog's OK calls `TeamFolders.SetCad`; it shows the place line for the
active assembly when there is one. Tooltips stop saying "beside it".

- [ ] **Step 1: Write the failing tests** (extend `tests/test_inventor_tools.py`)

```python
def test_bundle_version_is_1_1_0()          # PackageContents.xml AppVersion == "1.1.0"
def test_install_ships_common_dll(tmp_path) # Contents has Scrimmage.Inventor.Common.dll
def test_addin_embeds_the_new_icons()       # b"export16.png", b"export32.png", b"settings16.png", b"settings32.png" in the DLL
```

- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement; rebuild dist.
- [ ] **Step 4:** `pytest tests/test_inventor_tools.py tests/test_inventor_dist.py tests/test_inventor_common.py -q`.
  Expected: PASS. The buttons themselves are hand checks (an Inventor restart): list them in `docs/inventor.md`'s
  hand-check section, unticked.
- [ ] **Step 5: Commit** `git commit -m "Inventor: Export for Scrimmage and Scrimmage settings buttons; exports go to the CAD folder"`

### Task 3: Choices follow a moved export (Python)

**Files:**
- Modify: `scrimmage/cad/inventor_export.py` (the loaded export exposes `assembly_file` if it doesn't already)
- Modify: `scrimmage/assembler/part_files.py` (`assembly_identity`, the lookup, `parts_dir_for` unchanged)
- Modify: `scrimmage/cad/settings.py` (`ImportFile.assembly: str | None = None`; `[import]` accepts `assembly`;
  written only when set)
- Modify: `scrimmage/assembler/part_session.py` (`_open_export`: adopt — copy if needed, rewrite `source`, set
  `assembly`)
- Test: `tests/test_part_adopt.py`

**Interfaces:**
- Produces:
  - `assembly_identity(assembly_file: str, cad: Path | None) -> str` — exactly `AssemblyIdentity.Of` (Task 1).
  - `find_import_for_export(folder: Path, parts_dir: Path) -> tuple[Path, Path | None]` — pure: the import file for
    this export and, when it must be adopted from elsewhere, the file to adopt (None when it already names this
    export or is new). Order: an import file in `parts_dir` naming this export (today's rule); else one in `parts_dir`
    with the same identity (its `assembly` key; for a file without it, the identity of the export at its recorded
    source when that still exists); else, when a CAD folder is set, the same search in `parts\` beside the assembly
    (the export's `assembly_file`'s folder) — a match there is adopted by copying into `parts_dir`; else today's
    first-free name.
  - `import_for_source` and `part_path` use it (no side effects); `_open_export` adopts: copies the import file and
    its `.source` folder (not built part folders) when it came from elsewhere, rewrites `source` with `source_text`,
    sets `assembly`, saves with the existing conditional write.

- [ ] **Step 1: Write the failing tests** (`tests/test_part_adopt.py`, recorded exports from `tests/data/inventor/` copied
  into tmp, `SCRIMMAGE_FOLDERS` in tmp)

```python
def test_identity_matches_csharp()                # Windows: same strings as `--identity` for 3 paths incl. "R&D Träger.iam"
def test_export_moved_into_cad_keeps_choices()    # choices made on beside export; CAD set; export at cad/Inventor -> same import file, material kept, source "{cad}/Inventor/..."
def test_old_export_still_there_still_adopted()   # the beside export not deleted; adoption still happens; old export untouched
def test_cad_set_later_copies_choices()           # import file in <asm folder>/parts; new lookup copies to <cad>/parts; old file untouched; .source copied
def test_other_assembly_same_name_not_adopted()   # different identity -> Arm_2.import.toml
def test_part_path_and_open_agree()               # part_path(export) == open_part(export).import_path, before and after adoption
def test_assembly_key_round_trip()                # written when set; absent reads None; older file without it loads
```

- [ ] **Step 2:** Run `pytest tests/test_part_adopt.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** `pytest tests/test_part_adopt.py tests/test_part_server.py tests/test_cad_inventor_seed.py
  tests/test_cad_inventor_source.py tests/test_running.py tests/test_i18n_calls.py tests/test_i18n_sweep.py -q`.
  Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Part tab: choices follow an Inventor export that moved"`

### Task 4: ScrimmageInventorSetup.exe

**Files:**
- Create: `inventor/Scrimmage.Inventor.Setup/Scrimmage.Inventor.Setup.csproj` (WinForms exe, no `UsesInventor`,
  `PublishSingleFile`, framework-dependent, `win-x64`; embeds the add-in's build output files and
  `PackageContents.xml` as resources; a `ProjectReference` to the add-in with `ReferenceOutputAssembly=false` for
  build order), `Program.cs`, `SetupForm.cs`, `Installer.cs`
- Modify: `inventor/ScrimmageInventor.sln`; `tools/build_inventor.py` (`dotnet publish` the setup; copy
  `ScrimmageInventorSetup.exe` into dist; setup sources counted by `source_hash` already by suffix)
- Modify: `scrimmage/inventor_tools.py` (`uninstall` also deletes the `ScrimmageInventor` Apps key when present;
  `key` parameter for tests)
- Create: `docs/inventor-addin-only.md` (for students without Scrimmage: get the installer, SmartScreen **More info >
  Run anyway**, pick the CAD folder, restart Inventor, approve the add-in once, **Export for Scrimmage**); link it from
  `docs/inventor.md`
- Test: `tests/test_inventor_setup.py` (Windows only; runs `inventor/dist/ScrimmageInventorSetup.exe`)

**Interfaces:**
- Consumes: Task 1 `TeamFolders`; Task 2 `CadFolderPanel`, the 1.1.0 bundle.
- Produces: command line (for the Apps list and tests; no arguments opens the window):
  `/install [--to DIR] [--key NAME] [--home DIR] [--cad PATH]`, `/remove [--to DIR] [--key NAME] [--home DIR]`,
  `/status --out FILE [--to DIR]` (writes `{"installed": bool, "version": str|null}`). Defaults: `--to`
  `%APPDATA%\Autodesk\ApplicationPlugins`, `--key ScrimmageInventor`, `--home %LOCALAPPDATA%\scrimmage\setup`.
  Exit 0 done, 3 Inventor running (nothing changed), 2 bad use or a failed write. `SCRIMMAGE_SETUP_FAKE_RUNNING=1`
  makes the running-Inventor check true (tests only).
  - Install: bundle built in `.Scrimmage.bundle.new-*` beside, renamed in (old moved aside, restored on failure);
    an existing `Contents\settings.json` copied into the new bundle; the exe copies itself to `--home`; the Apps key
    gets `DisplayName` "Scrimmage for Inventor", `DisplayVersion` (from the bundle's `AppVersion`), `Publisher`
    "Scrimmage", `UninstallString` `"<home>\ScrimmageInventorSetup.exe" /remove`, `NoModify`/`NoRepair` 1,
    `InstallLocation` the bundle; `--cad` sets the CAD folder via `TeamFolders.SetCad`.
  - Remove: deletes the bundle and the Apps key; never `folders.json`.
  - Window: status line, `CadFolderPanel`, **Install**/**Update**, **Remove** (when installed), **Close**; Inventor
    running → "Close Inventor first" and a **Try again** button.

- [ ] **Step 1: Write the failing tests** (`tests/test_inventor_setup.py`; every test uses tmp `--to`, `--home`, a key
  `ScrimmageInventorTest-<uuid>` deleted in a fixture finaliser, and tmp `SCRIMMAGE_FOLDERS`)

```python
def test_install_writes_the_bundle()          # Scrimmage.bundle/PackageContents.xml + Contents/{AddIn,Core,Common}.dll, .addin; no settings.json
def test_install_registers_apps_entry()       # key values as listed; DisplayVersion "1.1.0"; home has the exe
def test_update_keeps_settings_json()         # bundle with Contents/settings.json {"scrimmage": "C:/s.exe"} -> still there, same text
def test_install_sets_cad()                   # --cad X -> teamfolders.folders()["cad"] == Path(X)
def test_status_reports_version()             # /status before (installed False) and after install ("1.1.0")
def test_remove_deletes_bundle_and_key_not_folders()
def test_inventor_running_changes_nothing()   # SCRIMMAGE_SETUP_FAKE_RUNNING=1 -> exit 3; bundle and key as before
def test_scrimmage_uninstall_removes_key()    # inventor_tools.uninstall(to=tmp, key=test key)
```

- [ ] **Step 2:** Run `pytest tests/test_inventor_setup.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement; rebuild dist.
- [ ] **Step 4:** `pytest tests/test_inventor_setup.py tests/test_inventor_tools.py tests/test_inventor_dist.py
  tests/test_inventor_common.py -q`. Expected: PASS. Hand checks (added to `docs/inventor.md`): run the exe from
  Explorer (SmartScreen), install, restart Inventor, the buttons; remove from Windows' Apps list.
- [ ] **Step 5: Commit** `git commit -m "Inventor: ScrimmageInventorSetup.exe installs the add-in without Scrimmage"`
