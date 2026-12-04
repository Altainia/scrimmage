# Inventor: Export for Scrimmage, exports in the CAD folder, and an add-in-only installer

Follows the Inventor add-in (`2026-12-03-inventor-addin-design.md`, merged 2026-12-04).

## Why

Students on the team live in Inventor. Some want to export a mechanism for Scrimmage without opening Scrimmage:
to keep working on something else, or to leave the export in a shared place for a teammate who does the Scrimmage
side. Some of those students won't install Scrimmage at all. Today the add-in has one button, **Send to Scrimmage**,
which always starts Scrimmage; it writes the export beside the assembly (often a student's own drive); the add-in can
only be installed by `scrimmage inventor install`, from a full Scrimmage; and the team's CAD folder can only be set on
Scrimmage's start page.

Success: a student with only Inventor runs one installer, picks the team's CAD folder once, presses **Export for
Scrimmage**, and a teammate on another computer opens that export with `scrimmage edit` and the Part tab keeps their
choices across later exports.

## Goals

1. **Export for Scrimmage** button: writes the export, starts nothing.
2. Both buttons write the export into the team's CAD folder when this computer has one set, else beside the assembly.
3. **Scrimmage settings** button in Inventor: set or clear the CAD folder, without Scrimmage.
4. **ScrimmageInventorSetup.exe**: installs, updates and removes the add-in without Scrimmage or Python, and sets the
   CAD folder in the same window.

## Non-goals

- Signing the add-in or the installer (the user accepted the one-time "unblock" and SmartScreen prompts).
- The Autodesk App Store.
- Changing `scrimmage inventor export ASSEMBLY OUT_DIR` (it keeps its explicit OUT_DIR).
- Locking across computers: two people editing the same part at once over a synced folder can still overwrite each
  other (documented, not solved).
- Translating the C# messages (the add-in's messages are English today).

## Anti-goals (failure even if it works)

- A student's choices silently lost: an existing import file orphaned and a new `<name>_2.import.toml` started because
  the export moved.
- An export silently written somewhere private when the student set a shared CAD folder (the drive was unplugged, the
  sync app wasn't running).
- One student's export silently replacing a different assembly's export that has the same name.
- The installer needing an administrator, Python, or Scrimmage.
- The installer breaking a full-Scrimmage install (dropping the `settings.json` that says where Scrimmage is).

## Approaches (installer)

Considered: (1) a small C# installer like the add-in, per-user, one window; (2) an .msi built with WiX; (3) Inno
Setup. **Chosen by the user: (1).** No new build tools (the add-in already builds with .NET), no administrator, and
the CAD-folder picker fits in its one window. WiX needs a new toolset and usually a per-machine, admin install; Inno
needs its compiler on every build machine and its own script language. All three are unsigned and get SmartScreen's
warning.

The user also chose: an installer program over a zip with a script or a by-hand copy; the export rule (CAD folder if
set, else beside the assembly) for both buttons.

## Design

### Where an export goes (both buttons)

One rule, in `Scrimmage.Inventor.Core` so the add-in, the installer's preview and tests share it:

- The CAD folder is read as Scrimmage reads it (`scrimmage/teamfolders.py`, `settings.cache_dir()`):
  `SCRIMMAGE_CAD` if set, else `"cad"` in `folders.json` in the cache folder (`SCRIMMAGE_FOLDERS` overrides the file
  path); the cache folder is `SCRIMMAGE_CACHE`, else `~/.cache/scrimmage` when it exists and
  `%LOCALAPPDATA%\scrimmage` doesn't, else `%LOCALAPPDATA%\scrimmage`. `~` expanded.
- **No CAD folder set:** `<assembly folder>\<assembly name>.scrimmage-inventor`, as today.
- **CAD folder set and the assembly is inside it** (any depth, compared case-insensitively on full paths): beside the
  assembly, as today. It's already shared.
- **CAD folder set, assembly outside it:** `<CAD folder>\Inventor\<assembly name>.scrimmage-inventor`.
- **CAD folder set but missing** (unplugged drive, sync not running): ask "The CAD folder <path> isn't there. Is the
  drive connected? Export beside the assembly instead?" Yes writes beside; No writes nothing.
- **The target already holds an export of a different assembly** (its `inventor.json` `assembly.file` has a different
  identity, see below): ask "<target> holds the export of <other file>. Replace it with <this file>?" Yes
  replaces; No writes nothing and suggests renaming the assembly. An export of the same file replaces without asking,
  as today. A folder that isn't an export is still refused (`CheckTarget`).

### Export for Scrimmage

A second button on the Scrimmage panel (Assemble tab), greyed out unless an assembly is active, like Send. It runs the
same export with Inventor's progress bar, then shows "Exported to <folder>. Open the folder?" (Yes opens Explorer
there). It never starts Scrimmage. Its own icon.

### Send to Scrimmage

Same as today, with the new location rule. It is added to the ribbon only when Scrimmage is found at Inventor start
(`Launch.Find`), so an add-in-only install shows Export and Settings, not a button that can only fail. Its tooltip and
the docs stop saying "beside it".

### Scrimmage settings

A third, small button on the panel, enabled whatever document is active. A dialog:

- **CAD folder:** the current one (or "not set"), **Browse...**, **Clear**.
- One line saying where exports will go for the active assembly, if any (the rule above).
- When `SCRIMMAGE_CAD` is set: shown, read-only, with a line saying the environment variable wins.
- **OK** writes `folders.json` as `teamfolders.set_folder` does: keep the other keys, replace the file in one step
  (temp file in the same folder, then rename). Cancel writes nothing.

### Which assembly an export is (both sides)

An assembly's **identity** is its path relative to the CAD folder (`{cad}/sub/Arm.iam`, `/` separators,
case-insensitive) when it is inside the CAD folder, else its full path (case-insensitive). So two teammates exporting
the same synced assembly from their own sync paths have the same identity. C# uses it for the "different assembly"
question above; Python uses it to adopt import files (below). *(Builder-check call.)*

### Choices follow a moved export (Python)

`import_for_source` finds the import file whose `source` is this export. When the export moves (the first send after
this change, a CAD folder set later, an assembly moved into the CAD folder), no existing import file names the new
place, so a `_2` would start. New rules *(builder-check calls)*:

- The import file records the assembly's identity: a new `assembly` key in `[import]` (written from the export on
  every open; absent in older files; `_no_unknown` accepts it).
- When no import file names this export, an import file in the parts folder with the **same identity** is adopted
  (an older file without the key: the same identity read from the export at its recorded source, if that still
  exists). Adopted whether or not the old export still exists: two exports of one assembly only arise from a move,
  and the newest place wins. The old export is left alone (nothing of the student's is deleted).
- On adoption the session rewrites `source` to the new place (as `source_text` stores it: `{cad}/...` under the CAD
  folder).
- **CAD folder set later:** the student's choices are in `parts\` beside the assembly, but the lookup now searches
  `<CAD folder>\parts`. When nothing there matches, `parts\` beside the assembly (the old default) is searched too;
  a match is **copied** into `<CAD folder>\parts` (the import file and its `.source` folder, not built part folders,
  which the next Build makes again) and adopted there. The old copy is left alone.
- The lookup is one pure function used by both `part_path` (which finds the running Scrimmage for a hand-over) and
  `open_part`; only `open_part` copies and rewrites. So both resolve to the same import file.

### The installer

- New project `inventor/Scrimmage.Inventor.Setup` (WinForms, `net8.0-windows`, framework-dependent single file,
  ~1-2 MB). Built by `tools/build_inventor.py` into `inventor/dist/ScrimmageInventorSetup.exe`, committed like the other
  dist files, included in the source hash (a setup-only change needs a dist rebuild; the build machine has Inventor).
  It embeds the add-in's files from the add-in project's own build output in the same `dotnet build` (a build-order
  dependency in the .sln), not from `dist/`, so it never embeds itself. *(Builder-check call.)*
- The bundle's files (`PackageContents.xml`, `Contents\` files: the two DLLs, `.addin`, deps.json) are embedded.
- **Installs** to `%APPDATA%\Autodesk\ApplicationPlugins\Scrimmage.bundle` (where `scrimmage inventor install` puts
  it, so either replaces the other), built beside and renamed in, as `install()` does. An existing
  `Contents\settings.json` is kept (a full-Scrimmage user running the installer keeps Send).
- **Window:** what's installed (version, or "not installed"); the CAD folder picker (as in the Settings dialog, shared
  code); **Install** / **Update**; **Remove** (when installed); **Close**. If Inventor is running: "Close Inventor
  first" and Install/Remove wait (a **Try again** button).
- **Apps list:** registers under `HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\ScrimmageInventor` (name,
  version, publisher "Scrimmage", per-user). The setup copies itself to `%LOCALAPPDATA%\Programs\ScrimmageInventor\`
  (Windows' per-user programs place; never under `%LOCALAPPDATA%\scrimmage`, whose existence makes Scrimmage stop
  reading an earlier Scrimmage's `~/.cache/scrimmage` team folders — Ruling R7) and the uninstall entry runs it with
  `/remove`. `scrimmage inventor uninstall` removes that entry too.
  `scrimmage inventor install` leaves an existing entry as it is (it still removes the add-in correctly; its version
  may lag); the installer's window always shows the version read from the installed bundle. *(Builder-check call.)*
- **Remove** deletes the bundle and the Apps entry, not `folders.json` (Scrimmage shares it).
- Needs no administrator, Python or Scrimmage. Inventor 2025+ ships the .NET 8 desktop runtime it runs on.
- The version (`AppVersion` in `PackageContents.xml`, shown in the window and the Apps list) is bumped with this
  change to 1.1.0.

### Docs

- `docs/inventor.md`: the three buttons, where exports go, the installer, sharing through the CAD folder and the
  one-person-at-a-time caveat; the hand-check list updated.
- A short page for add-in-only students: download the installer, SmartScreen (**More info > Run anyway**), pick the CAD
  folder, restart Inventor, approve the add-in once, **Export for Scrimmage**.

### Tests

- Automatic, without Inventor: the location rule (each case above, including inside-the-CAD-folder, missing folder,
  other assembly's export) and the `folders.json` read and write (other keys kept, env vars win, the cache-folder
  rule) through a small test entry point the Python tests can run (e.g. a hidden subcommand of the console exporter or
  the setup exe); the installer's install, update keeping `settings.json`, and remove, into a temp folder and a test
  registry key; the import-file adoption in Python.
- The C# and Python reads of `folders.json` agree (a test writes it with one and reads with the other).
- By hand (needs an Inventor restart): the three buttons, Send absent without Scrimmage, the dialog, SmartScreen.

## Left to the builder

Icons for the two new buttons; the dialog's layout; the test entry point's form; how the installer detects a running
Inventor (process name `Inventor`); the exact Apps-list fields beyond those named.
