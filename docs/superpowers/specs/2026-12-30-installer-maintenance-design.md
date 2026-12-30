# The Windows installer, run again: upgrade, add or remove parts, uninstall

Builds on [the Windows installer design](2026-12-04-windows-installer-design.md); everything there stays unless this
document changes it.

## Why

The user's words: "The Windows installer should offer to install previously skipped options without having to
reinstall everything, it should offer the ability to uninstall, and upgrade when future versions are released." And,
on how teams hear of a new version: "For the moment, just support having the installer handle upgrading,
adding/removing parts, and uninstalling." No team has missed an update yet; this is about making the installer the one
place a mentor or student goes for all three.

Today: running a newer `ScrimmageSetup` already updates in place and keeps the ticked parts, but it looks exactly like a
first install. Running the same installer again to tick **Robot code** or **Inventor add-in** rebuilds everything:
`python\`, `app\` and `wheels\` deleted and unpacked again, every package installed again (a few minutes). Uninstalling
is only in Windows **Settings › Apps**.

Success: someone runs `ScrimmageSetup-<version>.exe` on a computer that has Scrimmage, and the first page says what is
installed and offers what fits: **Upgrade** (a newer installer), **Add or remove parts**, **Repair** or **Uninstall**
(the same version). Adding Robot code takes about a minute, the Inventor add-in a few seconds, and nothing else is
touched.

## Goals

1. When Scrimmage is installed, the installer's first page is a **maintenance page** naming the
   installed version and this installer's, with choices that fit (below).
2. **Add or remove parts** (same version only): the parts page with today's parts ticked; only what changed is done.
   Python, the app and the shortcuts other than the changed part's are left as they are.
3. **Upgrade** (a newer installer): today's update in place, worded as an upgrade from X to Y, with the parts page so
   parts can change in the same run.
4. **Repair** (same version): today's full reinstall of the same version, for an install that's broken.
5. **Uninstall**: runs the existing uninstaller (its usual "are you sure?" and its usual rules); **Settings › Apps**
   keeps working as today.
6. Silent runs keep today's behaviour unless a new switch asks for a parts-only change, so the CI smoke test and any
   school's deployment script keep working.

## Non-goals

- An update check, or Scrimmage itself saying a new version is out (the user: "for the moment").
- Keeping a copy of the installer or the wheels on the computer (the user chose against both: 190 MB and 176 MB).
- Changing parts inside Scrimmage (Settings) or from **Scrimmage terminal**, beyond what exists
  (`scrimmage inventor install`).
- A Start-menu **Uninstall** shortcut (Windows' guidance is the Apps list; the installer now offers it too).
- Downgrading as a supported path (see "An older installer" for what happens).

## Anti-goals (failure even if it works)

- **Add or remove parts** deleting or replacing `python\` or `app\`, or taking minutes when only the Inventor add-in
  changed.
- Any choice touching `Documents\Scrimmage`, settings (`%APPDATA%\scrimmage`), team folders or caches
  (`%LOCALAPPDATA%\scrimmage`), or part files.
- A half-changed install with no way back: a failed parts change must leave Scrimmage working with the parts it had, or
  say plainly to choose **Repair**.
- Needing the internet or an administrator for any choice.
- A silent same-version run that did a full reinstall yesterday doing something different today without being asked.

## Approaches

Considered: (1) the installer, run again, offers a maintenance page; parts changes touch only the changed part, using
the installer's own copy of the wheels; (2) the same, plus a copy of the installer kept in the install folder so
**Settings › Apps › Modify** and a Start-menu "Change Scrimmage" work without finding the installer file (about
190 MB more on disk); (3) keep `wheels\` after install (about 176 MB) and add or remove parts from Scrimmage's
Settings, with upgrades and uninstall still the installer's. **Chosen by the user: (1).** One place for all three
jobs, offline, nothing extra on disk, and it matches how teams already update. (2)'s disk cost pays off only if teams
often lose the installer file, and no one has had trouble with updates yet; (3) duplicates the installer's logic
inside Scrimmage. The cost of (1): changing parts needs the installer file again (the same version, from the Releases
page if it's gone); the maintenance page and the guide say so.

## Design

### What the installer finds

At start, the installer reads its own Apps-list entry (Inno's uninstall key for the fixed `AppId`, per-user):
`DisplayVersion`, `InstallLocation` and `UninstallString`. *(Agent's call, after the builder check.)*

- No entry, or an entry whose `InstallLocation` folder is gone: a first install, exactly as today (Inno rewrites the
  entry).
- The folder is there but `python\python.exe`, `app\` or `app\INSTALLED_BY_SETUP` is missing: **broken**. The page
  offers the full-install choice for the version case (Repair, Upgrade or Replace) and Uninstall, never Add or remove
  parts.
- **Uninstall** is offered only when the `UninstallString`'s `unins000.exe` exists.

Which parts are installed comes from the computer, not from Inno's record, since the record can say a part is there
when its step failed (an Inventor add-in that couldn't be installed is recorded as ticked today). postinstall gets a
`status --root DIR [--plugins-to DIR]` subcommand that prints the installed parts (`robot` when
`scrimmage_lockstep` is installed in `python\`; `inventor` when the add-in bundle names this Scrimmage, the existing
`_ours` rule), run with the installed Python while the installer starts (a second or so). The parts page is
pre-ticked from it, for every choice. If it can't run (broken), Inno's record is used.

Versions compare by the numeric part (as `VersionInfoVersion` is cut today: `0.2.0rc1` → `0.2.0`), then, when the
numbers are equal, by the whole string: identical strings are **the same version**; equal numbers with different
strings (a pre-release and its release) count as **a different build** and get **Upgrade**'s choices.

### The maintenance page

The first page (the installer has no Welcome page today, and a first install stays that way): radio buttons; its heading names both versions ("Scrimmage 0.1.0 is installed. This installer
is Scrimmage 0.2.0."). The first choice is selected.

| Installed vs this installer | Choices, in order |
|---|---|
| older, or a different build | **Upgrade to <this version>** · **Uninstall** |
| the same version | **Add or remove parts** · **Repair** · **Uninstall** |
| newer | **Uninstall** · **Replace with this older version** |
| any, install broken | the row's full-install choice (Upgrade, Repair or Replace) · **Uninstall** |

Each choice has a line saying what it does, e.g. Add or remove parts: "Tick or untick Robot code and the Inventor
add-in. Nothing else changes." Repair: "Installs this version again with the same parts (a few minutes). Your files
and settings stay." Uninstall: "Removes Scrimmage. Documents\Scrimmage and your settings stay."

- **Upgrade**, **Repair**, **Replace**: today's full install (the parts page with the previous ticks, then
  `python\`/`app\`/`wheels\` replaced and postinstall's `install`). Replace is today's behaviour when an older
  installer runs; it is offered, not refused, so a team can go back from a broken release.
- **Add or remove parts**: the parts page with today's ticks; then the Ready page lists what will be added and removed
  ("Add: Robot code. Remove: nothing."). With no change, Next on the parts page says "Nothing to change: tick or
  untick a part, or Cancel." and stays.
- **Uninstall**: the installer starts the registered uninstaller (`UninstallString`, normal UI) and closes itself. The
  uninstaller asks "are you sure?" as it does from the Apps list.

The desktop-shortcut box (Tasks) is shown for Upgrade, Repair and Replace, not for Add or remove parts. A parts
change leaves the other shortcuts alone: Inno recreates every `[Icons]` entry whose conditions pass, so the entries
other than **Build Scrimmage's Java support** get a `Check:` that's false in this mode (a shortcut a student deleted
doesn't come back), and the desktop shortcut's `[InstallDelete]` line is skipped too.

### Add or remove parts: what happens

- `[InstallDelete]`'s removal of `python\`, `app\`, `wheels\` and the `[Files]` entries for `python\` and `app\` are
  skipped (Inno `Check:` functions). `wheels\` is unpacked only when **Robot code** is being added (it's the only part
  that installs packages). `postinstall.py` and `scrimmage.ico` are written as today.
- **The payload's order.** With `SolidCompression=yes`, Inno decompresses everything stored before a file it extracts,
  even files it skips; today postinstall.py comes last, so any parts change would unpack all ~190 MB. `[Files]` is
  reordered so `scrimmage.ico` comes first, `wheels\` is in its own solid block (`solidbreak`), and `python\` then
  `app\` are in another. `postinstall.py` comes last, in its own solid block, and carries the `AfterInstall` step: the
  install step runs on the last `[Files]` entry, a tiny file stored at the end of its own block, so every file is in
  place when it runs. *(Builder: keep the step in an `AfterInstall`. An exception there rolls the install back before Inno writes its
  record. In `CurStepChanged(ssPostInstall)` the record would already be written. Check the first-install size and
  time against today's.)*
- **A running Scrimmage.** The shortcuts run `python\python.exe`, not `scrimmage.exe`. Today Inno catches a running
  Scrimmage only because every `python\` file is in `[Files]`. So `python\python.exe` and its `python3xx.dll` are
  registered as extra close-applications resources, as `scrimmage.exe` is, so the installer still asks to close
  Scrimmage. pip would fail on files a running Scrimmage holds.
- postinstall gets a new subcommand:

  `modify --root DIR --add robot|inventor[,..] --remove robot|inventor[,..] --documents DIR [--plugins-to DIR]
  [--key NAME] [--log FILE]`

  - **add robot**: pip offline from `wheels\`, the same command `install` runs with Robot code (the editable app with
    `robotpy,nt` added, the lockstep wheel, RobotPy's lock, the vendor libraries); pip skips what's there. Then
    `wheels\` is deleted.
  - **remove robot**: the result matches a fresh install without Robot code. *(Agent's call.)* With the installed
    Python, walk the installed distributions' metadata (`importlib.metadata` requirements, markers evaluated) from two
    sets of roots:
    - **the base:** scrimmage with `mcp,cad,bench`, plus matplotlib and pip;
    - **Robot code:** scrimmage's `robotpy,nt` extras, the lockstep distribution, RobotPy's lock packages and
      `ROBOT_PACKAGES`.

    Then `pip uninstall -y` everything reachable from the Robot code roots but not from the base. Afterwards
    `pip check` must pass; if it doesn't, the step fails (below). The editable `app` install is **not** re-run: that
    would need `wheels\`, for setuptools. Scrimmage's metadata still lists its `robotpy,nt` extras, but nothing reads
    that, and the next Upgrade or Repair replaces `python\` anyway.
  - **add inventor** / **remove inventor**: today's `_run_inventor(install)` / `_uninstall_rule`.
  - Exit codes as `install`'s: 0 done; 1 failed; 2 / 3 the Inventor add-in couldn't be installed / removed (a warning;
    the robot change, if any, stands).
  - It refuses (exit 1, "choose Repair") when `python.exe` or `app\` is missing or `app\INSTALLED_BY_SETUP` isn't
    there.
  - The log is `install.log`, appended to with a heading line, not overwritten.
- **A failed robot change**: Inno's rollback deletes the files it newly wrote (`wheels\`), but it doesn't undo what
  pip did. The failure message says what happened and "Scrimmage may not work until you run this installer again and
  choose Repair." Inno's record isn't written, because the exception comes before it. And since the parts page is
  pre-ticked from `status`, a failed Inventor add-in shows as not installed next time.
- Inno records the new ticks, so the next run's parts page and the Apps list's view match.
- The finish page says what changed ("Robot code was added." / "The Inventor add-in was removed.") and, for the
  Inventor add-in, today's restart-Inventor or how-to-add-it-later lines.

### Silent runs

- Without new switches, a silent run does what it does today: a full install with `/COMPONENTS` or the previous ticks,
  whatever version is installed. The maintenance page never shows in silent mode.
- `/MODIFY` (with `/COMPONENTS=...`): a silent **Add or remove parts**; refused (exit code non-zero, logged) when the
  installed version isn't this one, or the install is broken. With nothing to change, or without `/COMPONENTS`, it
  does nothing and exits 0, logging "nothing to change". The interactive "Nothing to change" check on the parts page
  is off in silent mode.
- Silent uninstall stays `unins000.exe /VERYSILENT`, as today.

### An older installer

Running an older installer over a newer install shows the page's last row: **Uninstall** first, **Replace with this
older version** second (a full install of the older version, as happens today with no warning). Silent runs are
unchanged.

### Docs

- `docs/getting-started/install.md`: **Updating** says the installer shows "Upgrade"; a new **Adding or removing parts**
  (run the same version's installer again — the Releases page has every version — choose **Add or remove parts**);
  **Uninstalling** gains "or run the installer and choose **Uninstall**". If a parts change fails: run it again and
  choose **Repair**.
- The original installer design's "Updating" section points here.

### Tests

- `tests/test_installer_script.py` (the .iss read as text): the maintenance page's choices and their order per case;
  `[Files]`' order (the icon first, `wheels\` after a solidbreak, `python\` and `app\` after another, `postinstall.py`
  last in its own solid block, carrying the step);
  `python.exe` and its DLL registered for closing; the `[Icons]` `Check:`s;
  the `Check:` functions on `python\`/`app\` `[Files]` and `[InstallDelete]`; `wheels\` unpacked only when adding
  Robot code; `/MODIFY` named; the postinstall `modify` command line matches postinstall's arguments.
- `tests/test_installer_tools.py` (postinstall with pip faked, as today): `modify` adds robot with the same pip
  arguments `install` uses; removes robot with the computed uninstall list (no base dependency in it); runs
  `pip check` after a removal and fails when it fails; `status` reports robot and inventor from the computer; Inventor add/remove; refuses a broken or uninstalled root;
  appends to the log; deletes `wheels\` after an add.
- The installer workflow's smoke test gains steps, between the existing update and uninstall: a silent `/MODIFY` that
  adds Robot code back (`import scrimmage_lockstep` succeeds, `python\` was not replaced — e.g. a marker file dropped
  in `python\` before survives), then one that removes it (`import scrimmage_lockstep` fails, `pip check` passes,
  `scrimmage.exe bench run ...pinch_car.toml` still works).
- By hand (the user; the compiled installer never runs on the agent's machine): run the same installer again and see
  the page; add and remove Robot code and the Inventor add-in; Repair; Uninstall from the page; an upgrade from a
  0.1.0 install to a test build with a higher version.

## Left to the builder

The page's exact wording beyond what's quoted; how the Ready page lists changes; the Inno pages' order after the
maintenance page (parts, Tasks, Ready); how the remove walk is tested without RobotPy installed (a faked metadata
set); how postinstall computes the extras' requirement lists;
whether a test build for the upgrade check gets its version from `/DAppVersion` alone.
