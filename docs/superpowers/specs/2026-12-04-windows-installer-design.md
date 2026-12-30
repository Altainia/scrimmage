# Scrimmage for Windows: one installer, a Start-menu shortcut

## Why

Students and mentors who aren't comfortable with a command line should be able to install and start Scrimmage on
Windows. Today that takes Python, Git, a clone, a venv activated in every terminal, and `pip install -e` with the right
extras ([install guide](../../getting-started/install.md)). The user's words: "make the installation as simple as
possible", "a way to run it from a shortcut without initializing a venv manually", and fold in the Inventor add-in's
setup. The repository is public (the install guide still says private: fix it).

Success: someone downloads `ScrimmageSetup-<version>.exe` from the repository's GitHub Releases page, clicks through
one installer (ticking **Robot code** and **Inventor add-in** if they want them), and double-clicks **Scrimmage** on the
desktop or Start menu to get the start page in their browser. No Python, Git, venv, terminal or administrator.
Updating means running a newer installer.

## Goals

1. `ScrimmageSetup-<version>.exe`: per-user, offline, no administrator; components **Scrimmage** (always), **Robot
   code** (RobotPy, the lockstep extension, NetworkTables), **Inventor add-in** (offered when Inventor 2025+ is
   installed).
2. A **Scrimmage** shortcut (Start menu, and desktop if ticked) that opens the start page; no venv, no command line.
3. Examples copied to `Documents\Scrimmage` for students to open and change.
4. A newer installer updates in place, keeping settings, team folders and `Documents\Scrimmage`.
5. Windows' Apps list removes it.
6. GitHub builds the installer when a release is tagged and attaches it to the release.

## Non-goals

- Code signing (SmartScreen's "More info > Run anyway" is documented, as for the add-in installer).
- Automatic updates or an update check.
- WPILib itself: Java teams install it with WPILib's installer; ours offers the Java build afterwards.
- Linux and macOS installers; the git-checkout install stays for developers and Linux.
- Claude Code / MCP set-up for installed copies (the checkout's `.mcp.json` stays for developers).
- A tray icon or hidden server (user chose a visible window).

## Anti-goals (failure even if it works)

- Needing an administrator, internet during install, or a Python/Git already on the computer.
- Touching a Python the user already has, or putting anything on the system `PATH`.
- An update or uninstall deleting `Documents\Scrimmage`, the team folders (`folders.json`), settings, or part files.
- A student facing a terminal to start Scrimmage or to install a component.
- An installed Scrimmage telling students to run `pip install ...` or `git pull`: messages that name checkout-only steps
  say what to do in an installed copy instead ("run the newest Scrimmage installer").

## Approaches

Considered: (1) a full offline installer (Inno Setup) carrying a private Python and every library; (2) a small
bootstrap installer that downloads Python and Scrimmage with `uv` at install time; (3) growing the C# add-in installer
into the whole installer. **Chosen by the user: (1).** Offline works on school networks and at competitions; Inno Setup
handles large payloads, components, shortcuts, upgrade-in-place and the Apps list, and GitHub's Windows runners have it.
(2) is small and updates easily but every install needs the internet and fails in ways a student can't fix; (3) would
pack hundreds of MB into one .NET exe. Freezing Scrimmage (PyInstaller) was ruled out: Scrimmage runs a team's robot
code and its MCP server with its own Python, which must stay a normal Python.

The user also chose: a visible console window (made friendly) over a tray icon.

## Design

### What gets installed, and where

Per-user, into `%LOCALAPPDATA%\Programs\Scrimmage\` (Inno Setup `PrivilegesRequired=lowest`, no admin):

- `python\`: a private, full CPython 3.13 (the python.org NuGet package's folder: a complete Python that needs no
  installer and touches no registry or `PATH`).
- `app\`: the release's checkout-shaped source tree: `scrimmage\`, `examples\`, `configs\`, `scenarios\`, `docs\`,
  `lockstep\`, `freecad\`, `inventor\dist\`, `pyproject.toml`, `LICENSE`, `README.md` (whatever the code reaches by
  path from the package; the builder lists them from `Path(__file__)...parent` uses).
- `wheels\`: every wheel needed (see "What goes in the box"), for win_amd64 and that Python, versions pinned by
  `tools/installer/constraints.txt` (checked into the repo and updated deliberately).
- At install time, a post-install step runs the private Python's pip **offline** (`--no-index --find-links wheels`):
  `pip install -e app[mcp,cad]`, and with **Robot code** also `[robotpy,nt]` and `app\lockstep`. Editable from `app\`
  so every checkout-relative path in the code keeps working unchanged, and pip writes `scrimmage.exe` with this
  computer's paths. A failure shows the pip log's last lines and the log's path; nothing half-registered stays.
- `wheels\` is deleted after a successful install (it's only needed to install).

### What goes in the box *(builder-check calls)*

- **Scrimmage** installs `app[mcp,cad,bench]` plus `matplotlib` (the reports' charts): everything a student could
  otherwise be told to `pip install` for the Part tab, the bench and the reports.
- **Robot code** installs `app[robotpy,nt]`, `app\lockstep`, and every vendor library `robotcode.py` recognises
  (`_PIP_VENDORS`: CTRE Phoenix 6, REV, LaserCAN/Grapple, navX, PhotonVision), so a Python team's robot runs without
  `pip install`. One box, no sub-options: simpler beats a smaller download.
- `constraints.txt` pins all of it; a test checks every package those extras and `_PIP_VENDORS` need is pinned.

### Updating and components *(builder-check calls)*

- `python\` and `app\` are deleted and installed fresh on every update (nothing a student could add to them
  survives, and nothing stale lingers). Settings live outside them: `%APPDATA%\scrimmage` (settings.toml) and
  `%LOCALAPPDATA%\scrimmage` (team folders, recent list, Java build): untouched.
- Unticking a component on an update removes it (Robot code: not installed into the fresh Python; Inventor add-in:
  `scrimmage inventor uninstall`).
- In-app buttons that run pip (e.g. installing lockstep into Scrimmage's own Python) are replaced in installed copies by
  the installed-copy message ("run the Scrimmage installer and tick Robot code"). Installing lockstep into a robot
  project's own `.venv` stays as today (it needs the internet; its failure message says so).
- The lockstep wheel is built from whatever `lockstep\` holds at the release; its own version is bumped by hand when
  it changes, as today (`docs/releasing.md` says so).

### The Inventor-only installer alongside *(builder-check call)*

When the full installer installs the add-in, it takes over: if a `ScrimmageInventor` Apps entry exists, it is removed
(the bundle is replaced by `scrimmage inventor install`, which names this Scrimmage). The full installer's uninstall
removes the bundle only if its `settings.json` names this installed Scrimmage; otherwise it leaves the add-in alone.

### The shortcuts

- **Scrimmage** (Start menu; desktop when **Create a desktop shortcut** is ticked): runs
  `python\python.exe -s -P -m scrimmage edit` with the working folder `Documents\Scrimmage` (the private Python
  itself, not through cmd, which can't start in a Documents folder a school keeps on a network share; `-s` keeps a
  student's own Python packages out, `-P` keeps files in `Documents\Scrimmage` from standing in for Scrimmage's).
  The console window is titled "Scrimmage" and its first lines say: "Scrimmage is running. Keep this window open while you use it; close it to
  stop Scrimmage." then the page's address (as today), for every `scrimmage edit`, not only the shortcut. The start
  page's **Browse…** starts in `Documents\Scrimmage` when the working folder is that.
- **Scrimmage terminal** (Start menu): PowerShell with `python\Scripts` first on `PATH` for that window only, in
  `Documents\Scrimmage`, printing one line ("Scrimmage commands work here, e.g. scrimmage bench run ..."). For guides
  that use commands.
- **Build Scrimmage's Java support** (Start menu, with **Robot code**): runs `scrimmage java build` in a window that
  stays open until a key is pressed; it says to install WPILib first if it isn't there. It needs the internet once
  (it downloads ASM and Gradle): its first line says so, and a failure to download says to connect and run it again.
  *(User's call: online once is fine; teams are both Java and Python.)*
- **Scrimmage guides** (Start menu): opens the guides on GitHub
  (`https://github.com/Altainia/scrimmage/tree/main/docs/getting-started`); local Markdown files aren't readable for
  students.

### Documents\Scrimmage

`app\examples`, `app\scenarios` and `app\configs` are each copied to `Documents\Scrimmage` when that folder isn't
there yet (side by side, since scenarios name `../configs` and configs `../examples`; the user's call, 2026-12-20, so
the guides' commands work as written from **Scrimmage terminal**). A folder already there is never touched; uninstall
never touches `Documents\Scrimmage`. The installer's finish page says it's there.

### The Inventor add-in component

Offered when Inventor 2025 or later is installed (the same check as `scrimmage inventor install`), ticked by default
then. Installing runs `scrimmage inventor install` with the private Python (so the add-in's `settings.json` names this
Scrimmage and **Send to Scrimmage** appears); the finish page says to restart Inventor. Uninstall runs
`scrimmage inventor uninstall`. Updating re-runs install (the bundle is replaced as a whole). A failure (Inventor
running) shows the message and continues the rest of the install; the finish page says how to add it later
(Start menu **Scrimmage terminal**: `scrimmage inventor install`).

### Updating

Inno Setup's fixed `AppId` makes a newer installer upgrade in place: `python\`, `app\` replaced; components keep their
ticks; Python packages reinstalled from the new `wheels\`. Settings (`%APPDATA%\scrimmage`), team folders and caches
(`%LOCALAPPDATA%\scrimmage`),
`Documents\Scrimmage` and part files are untouched. If Scrimmage is running (its console window open), the installer
asks to close it first (Inno's restart-manager / close-applications support on `python\` files).

Running the installer again (upgrade, add or remove parts, repair, uninstall) is specified in
`2026-12-30-installer-maintenance-design.md`.

### Installed-copy messages

`scrimmage` knows it is an installed copy when `app\` has a marker file the installer writes
(`app\INSTALLED_BY_SETUP`). Messages that tell a checkout user to `pip install ./lockstep`, `pip install -e`, or
`git pull` (e.g. `bridge.py`, `robotcode.py`, `session.py`, `freecad_tools.py`, `inventor_tools.py`) say instead
"run the newest Scrimmage installer" (or the component to tick), through `i18n.t`. The version shown on the start page
and `scrimmage --version` is the release version.

### Versions and releases

- The release version is `pyproject.toml`'s `version`; a tag `v<version>` must match it (the workflow fails
  otherwise).
- `.github/workflows/windows-installer.yml`: on a `v*` tag (and by hand, `workflow_dispatch`, uploading the installer
  as a build artifact only), on `windows-latest`: fetch the Python NuGet package (pinned version and SHA-256), build
  the wheelhouse with pip for that Python from `constraints.txt` (plus the lockstep wheel built from `lockstep\`),
  assemble `app\`, compile `tools/installer/scrimmage.iss` with Inno Setup, smoke-test it, and attach
  `ScrimmageSetup-<version>.exe` to the release.
- Smoke test in the workflow: silent per-user install into a temp folder with both components that apply on the runner
  (Robot code; Inventor isn't on runners), then the installed `scrimmage.exe bench run app\examples\bench\pinch_car.toml`
  succeeds, `import scrimmage_lockstep` succeeds, `Documents\Scrimmage\examples` exists, then silent uninstall leaves
  `Documents\Scrimmage` and removes the program folder.

### Docs

- `docs/getting-started/install.md`: Windows first: download the installer from Releases, SmartScreen, the components,
  the shortcut; then "From the source code" (today's steps) for Linux and developers. Remove "private" and the
  sign-in instructions.
- Guides that say "type in a terminal" get a line for installed copies: use **Scrimmage terminal**.
- `docs/inventor-addin-only.md` stays (for Inventor-only students); `docs/inventor.md` says the full installer has an
  Inventor add-in box.
- A short `docs/releasing.md` for the maintainer: bump the version, tag, push the tag, check the release.

### Tests

- Automatic, in this repo's tests (Windows-only where needed): the installed-copy marker switches the messages; the
  version matches `pyproject.toml`; `constraints.txt` covers every dependency of the extras the installer installs
  (a resolver dry-run against it); the `.iss` file names the components, shortcuts and AppId above.
- The workflow's smoke test (above) is the end-to-end check.
- By hand (the user): download from a real release, SmartScreen, install without admin, the shortcut, the Inventor box,
  update with a newer build, uninstall from the Apps list.

## Left to the builder

The exact `app\` file list; the Inno Setup wizard pages' wording beyond what's named; icons (reuse the add-in's send
icon style); how the post-install pip step shows progress; how pip's log is kept; the Python NuGet version (3.13.x
latest) and how its hash is pinned.
