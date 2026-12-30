# The Windows installer: the FreeCAD add-on as a part

Builds on [the Windows installer design](2026-12-04-windows-installer-design.md) and
[the maintenance design](2026-12-30-installer-maintenance-design.md); everything there stays unless this document
changes it.

## Why

The user's words: "add the ability to install FreeCAD's plugin if it is installed on the machine in the same way
Inventor's plugin gets installed, removed, or upgraded." Teams that design in FreeCAD today have to open the Scrimmage
terminal and run `scrimmage freecad install`; Inventor teams just tick a box. The add-on already ships inside the
installer (`app\freecad\Scrimmage`), so this is wiring, not new add-on code.

Success: on a computer with FreeCAD 1.1 or newer, the parts page shows **FreeCAD add-on**, ticked. After installing,
FreeCAD shows the **Scrimmage** workbench (after a restart, if it was open). Adding, removing, upgrading, Repair and
Uninstall treat it the way they treat the Inventor add-in.

## Goals

1. A third optional part, **FreeCAD add-on**, offered (and ticked for a first install) only when FreeCAD 1.1 or newer
   is installed; on a later run, ticked when it's installed (postinstall's `status`), as Robot code and the Inventor
   add-in are, and also ticked when the installed Scrimmage never offered it (an Upgrade from 0.1.0, or FreeCAD
   installed since the last run): see "Parts the last run didn't offer".
2. A full install (first install, Upgrade, Repair, Replace) with it ticked installs the add-on into FreeCAD's add-ons
   folder; unticked, it removes the installer's own copy. **Add or remove parts** adds or removes only it, in seconds.
3. Uninstall (from the installer or **Settings › Apps**) removes the installer's own copy, as it removes the Inventor
   add-in.
4. With FreeCAD open, the Ready page and the finish page say to restart FreeCAD, as for Inventor (but never to close it
   first: see Decisions).
5. `scrimmage freecad uninstall` exists for everyone (all platforms), the counterpart of `scrimmage freecad install`.

## Non-goals

- A FreeCAD-only installer (Inventor has one; FreeCAD users without the full Scrimmage keep `scrimmage freecad zip`).
- macOS and Linux installers. FreeCAD found any other way (a portable or conda FreeCAD, a FreeCAD older than 1.1).
- FreeCAD's Addon Manager: it needs the internet; this installer works offline.

## Anti-goals

- Deleting a FreeCAD add-on copy the installer didn't put there, other than by replacing it on install (below).
- The add-on going to a folder FreeCAD doesn't read, or to a different folder than `scrimmage freecad install` uses.

## Approaches

1. **Mirror the Inventor add-in (chosen).** postinstall gains a `freecad` part, run through the installed Scrimmage's
   `freecad_tools` (the code `scrimmage freecad install` uses); the Inno script gains the component, the FreeCAD check,
   the open-FreeCAD lines; the workflow's smoke test gains FreeCAD steps. One rule for where the add-on goes.
2. **Inno copies the files itself** ([Files] with a Check). Rejected: the "newest `v1-x` folder" rule would be written
   twice (Pascal and Python) and could drift, and it bypasses postinstall's `status`, which the parts page relies on.
3. **FreeCAD's Addon Manager.** Rejected: online only.

The user chose 1.

## Decisions (the user's)

- **Take over an existing copy.** A Scrimmage add-on the installer didn't put there (say from
  `scrimmage freecad install` in a git checkout) is replaced by the installer's copy when the add-on is installed, and
  from then on is the installer's: removing the part or uninstalling removes it. (The cost, accepted: a developer's
  checkout copy, even a link to their working folder, gets replaced.) Copies the installer doesn't own are never
  removed.
- **Ticked on an Upgrade from a version that didn't offer it.** The parts page ticks the FreeCAD add-on when FreeCAD is
  found and the installed Scrimmage never offered the part, as a first install does; someone who doesn't want it
  unticks it once, and later runs respect that.

## Decisions (mine, stated to the user)

- **Which FreeCAD version.** The add-on goes where `scrimmage freecad install` puts it on Windows: `Mod` in the newest
  `%APPDATA%\FreeCAD\v<major>-<minor>` folder, else `%APPDATA%\FreeCAD\Mod` (`freecad_tools._default_mod_dir`).
  Removing takes out the installer's copy from every folder in `freecad_tools.mod_dirs()`.
- **FreeCAD open.** FreeCAD's Python files aren't locked while it runs, so installing, replacing and removing work with
  it open. The pages say to restart it, never to close it first.
- **FreeCAD installed but never started.** FreeCAD 1.1 makes its `v1-1` folder on first start and reads add-ons only
  from `FreeCAD.getUserAppDataDir()\Mod` (the versioned folder); today's fallback, the unversioned `Mod`, isn't read,
  and the add-on's icons are found through `getUserAppDataDir()` too. So the rule changes, for the installer and
  `scrimmage freecad install` alike: on Windows the add-on goes into `Mod` in the newest of (the `v<major>-<minor>`
  folders that exist, and the folder for the newest installed FreeCAD 1.1+ that `_windows_install` finds, e.g.
  `FreeCAD 1.1` -> `v1-1`), created if missing; the unversioned `Mod` only when neither gives one (no FreeCAD 1.1+
  found and no versioned folder).
- **Copies elsewhere.** Take-over is only of the copy in the folder being installed to. Copies the installer doesn't
  own in other Mod folders (an older `v1-0`, the unversioned `Mod`) are left alone: FreeCAD loads add-ons only from
  its own version's folder, so they can't show up as a second workbench.
- **An add-on step never rolls Scrimmage back.** Any failure of the FreeCAD (or Inventor) add-on step, including the
  installed Python failing to start it or to import `scrimmage`, is a warning, as the Inventor add-in's is today
  (`_run_inventor`'s every non-zero is an add-in failure); only Scrimmage's own steps are exit 1.

## The design

### The ownership marker (scrimmage/freecad_tools.py)

- `install(to=None)` also writes `INSTALLED_BY.json` into the copy: `{"scrimmage": "<path>"}`, the path being
  `inventor_tools.scrimmage_executable()` (the running Scrimmage's console script; `null` when there is none). Written
  by every install, so `scrimmage freecad install` from a checkout names the checkout's Scrimmage. FreeCAD ignores the
  file. `make_zip` leaves it out (a zip comes from the source folder, which has none; the source folder must not get
  one either).
- New `uninstall(to=None) -> list[Path]`: removes `<Mod>/Scrimmage` from `to`, or, with no `to`, from every folder in
  `mod_dirs()` that has one; returns the folders removed (empty: nothing was there). Removes the old folder the same
  careful way `install` replaces it (rename aside, then delete), so a failure leaves the copy whole. Errors raise
  `FreeCADError` naming the folder.
- CLI: `scrimmage freecad uninstall [--to <Mod folder>]` prints each folder removed, or that there was none. Translated
  strings go through `i18n.t` like the rest of `__main__`.

### postinstall.py

- The parts are `robot`, `inventor`, `freecad`, in that order everywhere a list is printed or parsed (`--components`,
  `--add`, `--remove`, `status`'s line).
- New option `--freecad-to <dir>` on `install`, `status`, `modify` and `uninstall`: the FreeCAD user folder
  (`%APPDATA%\FreeCAD` by default), so tests and the smoke test can point at a temporary one. The Mod folders are
  derived from it by the same rule as `freecad_tools.mod_dirs()` (the code is shared, not copied: postinstall passes
  the folder to the installed Python, which calls `freecad_tools` with it — see the next point).
- The add-on step runs through the installed Python, like `INVENTOR_SCRIPT`: a `FREECAD_SCRIPT` taking
  `install|uninstall <FreeCAD user folder> <root>`. For **install**: install into the newest Mod folder (the
  `_default_mod_dir` rule applied to the given FreeCAD folder), then replace every other copy the installer owns in
  the other Mod folders with the new one too (no stale copies after an Upgrade). For **uninstall**: remove only copies
  whose marker names `root\python\Scripts\scrimmage.exe` (`_same_file`), in every Mod folder. `freecad_tools` gains
  whatever small parameter it needs for this (e.g. `mod_dirs(base=None)`); the builder picks its shape.
- `status` reports `freecad` when some Mod folder holds a copy whose marker names this Scrimmage.
- Failures. Today exit 2 means the Inventor add-in install failed and 3 its removal failed. Keep those meanings for
  Inventor-only runs and generalise: **2** = an add-on install step failed, **3** = an add-on removal step failed (and
  no install step did). Each failed step prints one line on stdout:
  `ADDON-FAILED <inventor|freecad> <install|remove> <reason>`, the reason on that same line (its own line breaks
  turned into spaces), because Inno captures stdout and stderr separately and loses their order. The Inno script
  reads these lines to know which add-on failed and why. Both add-ons are attempted even if the first fails.
  postinstall's closing hints on stderr name the add-on that failed and its own remedy (Inventor's: close Inventor
  first; FreeCAD's: run the installer again, or `scrimmage freecad install|uninstall` in the Scrimmage terminal).
- `uninstall` (the Apps-list uninstaller's step) removes the installer's FreeCAD copies as well as the Inventor add-in.

### The Inno script (tools/installer/scrimmage.iss)

- `[Components]`: `Name: "freecad"; Description: "FreeCAD add-on"; Types: custom; Flags: disablenouninstallwarning;
  Check: FreeCADInstalled`, after `inventor`.
- `FreeCADInstalled`: a folder `FreeCAD <major>.<minor>` (any suffix after the numbers, as FreeCAD's installer names
  them) with `bin\freecadcmd.exe` inside, in `{commonpf64}` or `{localappdata}\Programs`, whose version is 1.1 or
  newer. This matches `freecad_tools._windows_install`'s places. `OLDEST_FREECAD` = 1.1, a constant beside
  `OLDEST_INVENTOR`.
- Everything that names `inventor` as a part today gets the `freecad` counterpart: `StatusTicks`, `PartNames`
  (`PartFreeCAD=FreeCAD add-on`, `PartFreeCADGone=FreeCAD add-on (FreeCAD wasn't found)`), the parts-page
  "(installed)" marks, the Ready page's Add/Remove lines, the finish page's lines, and the silent `/MODIFY` and
  `/COMPONENTS` handling.
- Open FreeCAD: `FreeCADRunning` looks for `FreeCAD.exe` through WMI, like `InventorRunning`; `FreeCADAction` returns
  add/update/remove/'' with `InventorAction`'s rule. Ready page (only when FreeCAD is open and the add-on changes):
  - add: `FreeCAD is open. After installing, restart FreeCAD to see the Scrimmage workbench.`
  - update: `FreeCAD is open. After installing, restart FreeCAD to use the new copy of the FreeCAD add-on.`
  - remove: `FreeCAD is open. After this, restart FreeCAD to remove the Scrimmage workbench.`
  These come after the Inventor line when both apply.
- Finish page (FreeCAD checked again), when the step worked:
  - add: open → `To see the Scrimmage workbench in FreeCAD, restart FreeCAD.`; closed → `The Scrimmage workbench
    appears in FreeCAD the next time you start it.`
  - update: open → `To use the new copy of the FreeCAD add-on, restart FreeCAD.`; closed → nothing.
  - remove: open → `The Scrimmage workbench goes away when you restart FreeCAD.`
  A parts change says `The FreeCAD add-on was added.` / `The FreeCAD add-on was removed.` first, as for Inventor.
- When the step failed: `FreeCADWarning=Scrimmage is installed, but its FreeCAD add-on isn't:` and
  `FreeCADRemoveWarning=Scrimmage is installed, but its FreeCAD add-on couldn't be removed:` message boxes (with the
  reason), and on the finish page `The FreeCAD add-on isn't installed. To add it later, open Scrimmage terminal from
  the Start menu and run: scrimmage freecad install` or `The FreeCAD add-on is still there. To remove it, run the
  Scrimmage installer again, or open Scrimmage terminal from the Start menu and run: scrimmage freecad uninstall`.
- `InventorProblem` becomes per add-on (Inventor's and FreeCAD's), set from the `ADDON-FAILED` lines.

### Parts the last run didn't offer

- Every run that installs or changes parts (full or parts change, interactive or silent) records which optional parts
  it offered, i.e. whose Check passed (`robot` always; `inventor` when Inventor was found; `freecad` when FreeCAD
  was found), as the value `OfferedParts` (a comma list) in `HKCU\Software\Scrimmage\Installer`, deleted by the
  uninstaller.
- When the parts page is shown, a part that is offered now but missing from that record is **new**, and is ticked
  (whatever `status` says). With no record (an install by 0.1.0), the record is taken as `robot,inventor`, what 0.1.0
  offered, so only the FreeCAD add-on can be new.
- Its "(installed)" mark still follows `status`; the Ready page lists a new ticked part under Add (a parts change) or
  in Inno's component list (a full install), as any added part.
- Silent runs are unchanged: `/COMPONENTS`, or Inno's record, decides.

### The workflow's smoke test (.github/workflows/windows-installer.yml)

Runners have no FreeCAD. The smoke test makes a stand-in: an empty `FreeCAD 1.1\bin\freecadcmd.exe` under
`%LOCALAPPDATA%\Programs`, and no `%APPDATA%\FreeCAD` (a FreeCAD never started). Then:

1. The first install with `/COMPONENTS` including `freecad`: `%APPDATA%\FreeCAD\v1-1\Mod\Scrimmage\package.xml` and
   its `INSTALLED_BY.json` naming the installed `scrimmage.exe` exist (the folder made from the FreeCAD found).
2. A silent `/MODIFY` removing `freecad`: the folder is gone; a `/MODIFY` adding it back: it's there again.
3. Uninstall: the folder is gone.

### Docs

- `docs/getting-started/install.md`: the parts table gains **FreeCAD add-on**; the add-or-remove-parts section and the
  FreeCAD-open note name it.
- `docs/freecad.md` Install: on Windows, the installer's **FreeCAD add-on** part is the easy way; `scrimmage freecad
  uninstall` is documented; the take-over rule is stated (the installer replaces a copy that's there).

## Tests

Mirror the Inventor ones: `tests/test_installer_tools.py` (postinstall: install, status, modify add/remove, uninstall,
take-over, foreign copies left alone, `ADDON-FAILED` lines and exit codes, both add-ons failing), a
`freecad_tools` test file for the marker, `uninstall`, the CLI and the never-started folder rule, `tests/test_installer_script.py` for the Inno
script's new pieces (including `OfferedParts` and new parts ticked), and the existing real-Python end-to-end test (`SCRIMMAGE_INSTALLER_E2E=1`) gaining a FreeCAD add
and remove with a temporary `--freecad-to`. No test touches the real `%APPDATA%\FreeCAD`.

## Left to the builder

- How the never-started rule reads the FreeCAD found (`_windows_install`'s folder name, or the version beside it), as
  long as `scrimmage freecad install` and the installer share it.
- The exact shape of the `freecad_tools` parameters that let postinstall point at a temporary FreeCAD folder.
- How the Inno script holds per-add-on problems (two strings, or a small lookup).
- Wording of log lines and of the `scrimmage freecad uninstall` output.
