# Install Scrimmage

You do this once per computer. On Windows it takes about five minutes, most of it downloading.

[← All guides](README.md)

## What you need

- **A computer running Linux or Windows.** Scrimmage is developed on Linux, and its whole test suite also passes on
  Windows 10 x64. macOS is untested ([#312](https://github.com/Altainia/scrimmage/issues/312)), and robot code runs
  there only in real time (see [What works where](#what-works-where)).
- **On Windows (10 or 11, 64-bit): nothing else.** The installer brings its own Python and needs no administrator.
- **On Linux, or to work on Scrimmage itself:** Python 3.12 or newer (type `python3 --version` in a terminal to
  check) and **git**. Go to [From the source code](#from-the-source-code).

## On Windows: the installer

**1. Download it.** Open the [Releases page](https://github.com/Altainia/scrimmage/releases). Under the newest
release, under **Assets**, click `ScrimmageSetup-<version>.exe` (the version is a number such as `0.1.0`).

**2. Run it.** Open the file from your Downloads folder. Windows says "Windows protected your PC", because the
installer isn't signed. Click **More info**, then **Run anyway**. You only see this the first time you run a new
installer. You don't need an administrator password: it installs for you only.

**3. Pick what to install.** The installer asks which parts you want:

| Part | What it is |
|---|---|
| **Scrimmage** | Everything for the Bench tab, the Part tab, CAD and the reports. Always installed. |
| **Robot code** | What you need to run your team's robot code on a simulated robot, Python or Java, as in [Run your robot code](run-your-robot-code.md). It is ticked for you. Untick it if you won't run robot code: the install is then quicker and takes less disk space (the download is the same size). It brings RobotPy 2027 (the beta) and the WPILib 2027 betas of REV's library, CTRE Phoenix 6 and Studica's NavX3. Scrimmage doesn't support PhotonLib ([#202](https://github.com/Altainia/scrimmage/issues/202)), PathPlanner ([#290](https://github.com/Altainia/scrimmage/issues/290)) or Grapple's LaserCAN ([#291](https://github.com/Altainia/scrimmage/issues/291)) on WPILib 2027. |
| **Inventor add-in** | The **Send to Scrimmage** button in Inventor. Only offered when Inventor 2025 or newer is installed on this computer, and then ticked for you. |
| **FreeCAD add-on** | The **Scrimmage** workbench in FreeCAD. Only offered when FreeCAD 1.1 or newer is installed on this computer, and then ticked for you. |

It also asks whether to **Create a desktop shortcut**. Then press **Install** and wait. It installs everything from
the file you downloaded and doesn't need the internet while it works. A few minutes is normal.

**4. Finish.** The last page tells you where your examples are: `Documents\Scrimmage`. If you installed the Inventor
add-in while Inventor was open, restart Inventor to see **Send to Scrimmage**. If you installed the FreeCAD add-on
while FreeCAD was open, restart FreeCAD to see the **Scrimmage** workbench.

### What you get

Open the Start menu and look under **Scrimmage**:

- **Scrimmage** starts Scrimmage. A window opens and says "Scrimmage is running", and a page opens in your browser.
  **Keep that window open while you use Scrimmage. Close it to stop Scrimmage.** On the page, press **Open ▾**,
  then **Browse…** to open a file: it starts in `Documents\Scrimmage`, where the installer put the `examples`, `scenarios` and `configs` folders.
- **Scrimmage terminal** opens a window where Scrimmage's commands work. You need it only where a guide says "type
  in a terminal". You don't need to turn anything on first.
- **Build Scrimmage's Java support** (only with **Robot code**) is for Java teams. Install WPILib 2027 first (the
  normal WPILib installer). This needs the internet once. Press a key in its window when it's done. If it can't download,
  connect to the internet and run it again. (The **Robot code** panel's **Build it** button does the same: see
  [Run your robot code](run-your-robot-code.md).)
- **Scrimmage guides** opens these guides in your browser.

### Check that it works

1. Open **Scrimmage** from the Start menu. A browser tab opens on the start page, **Pick where to start**.
2. Press **Open ▾** at the top right, then **Browse…**. Go into `examples`, then `bench`, and open `pinch_car.toml`.
   You should see the Bench tab with "pinch car" at the top, a **Run** button and a **Change it** panel.
3. Press **Run**. In a few seconds the result lines appear, starting with
   `3 of 3 left through shot at 20.0 ft/s ± 0.0, 5° down`, and a side picture with the path of each ball.

If you got this far, the install works. The page is explained in [Try a mechanism idea](try-a-mechanism.md) and
[the Bench tab guide](../guide/bench-tab.md). Next: pick the guide for what you want to do in
[Getting started](README.md).

### Connecting Claude Code

If a mentor will drive Scrimmage through an AI agent (the kickoff brainstorm in
[Try a mechanism idea](try-a-mechanism.md) works this way), the installer has already connected Claude Code to it.
You need Claude Code installed and signed in first, which needs a paid Claude account: see
[the Claude Code setup page](https://docs.claude.com/en/docs/claude-code/setup).

1. Open **Scrimmage terminal** from the Start menu. It opens in `Documents\Scrimmage`.
2. Type `claude`. The first time, Claude Code asks whether you trust this folder: say yes. Type `/mcp` in Claude Code
   to see Scrimmage listed as connected.

The installer writes two files in `Documents\Scrimmage` for this. `.mcp.json` says where Scrimmage's MCP server is.
`.claude\settings.json` lets the agent use Scrimmage's bench tools and edit files in this folder without asking
each time, so the questions don't interrupt the room. Every install and update keeps them up to date and keeps what
you added to them. It also adds Scrimmage's rules back if you deleted them: to turn one off for good, put it in the
file's `deny` list instead (for example `"deny": ["Edit(/**)"]` under `permissions`, so Claude Code asks before each
edit). Uninstalling Scrimmage takes its server out of `.mcp.json` but keeps `.claude\settings.json`, whose
`Edit(/**)` rule still lets Claude Code edit files in this folder without asking: delete the file if you don't want
that.

### Updating

Download the newest `ScrimmageSetup-<version>.exe` from the [Releases page](https://github.com/Altainia/scrimmage/releases)
and run it. When Scrimmage is already installed, the installer first shows a page of choices. Pick
**Upgrade to** and the new version number, and click **Next**. It updates Scrimmage in place and keeps which parts
you ticked; the next page lets you change them. Your settings, your team folders and
everything in `Documents\Scrimmage` stay as they are. If Scrimmage is open, the installer asks to close it first:
say yes. Java teams: run **Build Scrimmage's Java support** again after an update.

If an install or update fails partway, Scrimmage may not work until you run the installer again. The installer says
so. Run it again, and if it fails twice, send the message it shows to the mentor who runs Scrimmage.

### Adding or removing parts

You can add or remove **Robot code**, the **Inventor add-in** or the **FreeCAD add-on** later, without updating.

1. Find the installer for the version you have now. The [Releases page](https://github.com/Altainia/scrimmage/releases)
   keeps every version. (A newer installer offers **Upgrade to** its version instead, and an older one **Replace
   with this older version**.)
2. Run it and choose **Add or remove parts**, then click **Next**.
3. Tick the parts you want and untick the ones you don't, then follow the pages to the end.

Only the part you changed changes. Adding **Robot code** takes about a minute, and an add-in a few seconds.
If Inventor is open, the Ready page says so: close it before you remove the add-in or update Scrimmage with the
add-in, and restart it after you add the add-in. If FreeCAD is open, restart it afterwards to see the change. If you
tick or untick nothing, the installer says "Nothing to change". Your settings and `Documents\Scrimmage` stay as they
are.

If a change fails, run the installer again and choose **Repair**. It installs that version again with the same parts.

### Uninstalling

Open Windows **Settings > Apps**, find **Scrimmage** and click **Uninstall**. Or run any Scrimmage installer and choose
**Uninstall**. It removes Scrimmage and its shortcuts and keeps `Documents\Scrimmage`, so your files stay. Delete that
folder yourself if you don't want it.

If you run an older installer than the one you have, the choices are **Uninstall** and **Replace with this older
version**.

## From the source code

For Linux, and for anyone who works on Scrimmage itself or wants to follow its newest changes. You need Python 3.12
or newer and **git**. This install is done in a terminal. The commands are for Linux. On Windows they work in Git
Bash (it comes with Git for Windows) with the changes noted where they differ, and with `python` for `python3`. On
macOS, ask your mentor first. If you used the installer instead, skip to [What works where](#what-works-where).

### 1. Get the code

Open a terminal. It starts in your home folder, which is a fine place for it. Then:

```bash
git clone https://github.com/Altainia/scrimmage.git
cd scrimmage
```

`cd scrimmage` moves the terminal into the new folder. Every command in these guides is typed in this `scrimmage`
folder unless a guide says otherwise.

### 2. Make a Python environment

A Python environment (a "venv") keeps Scrimmage's libraries apart from everything else on the computer.

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Your prompt now starts with `(.venv)`. **Every new terminal needs this again.** A new terminal starts in your home
folder, so type both lines:

```bash
cd scrimmage
source .venv/bin/activate
```

If a command later says `scrimmage: command not found`, this is why.

On Windows the activate line is `source .venv/Scripts/activate` in Git Bash, or `.venv\Scripts\Activate.ps1` in
PowerShell. Python from python.org is fine: tick "Add python.exe to PATH" in its installer. Git for Windows (which
brings Git Bash) checks the repository out with the line ends Scrimmage needs, whatever its line-ending setting.

### 3. Install the parts you need

Pick the line for what you are going to do. Each line includes the ones above it, so you can always add more later.

| You want to | Type | Takes about |
|---|---|---|
| Try mechanism ideas (the component bench) | `pip install -e .` | 1 minute |
| ...with an AI agent (Claude Code) | `pip install -e ".[mcp]"` | 1 minute more |
| Run robot code (RobotPy) | `pip install -e ".[robotpy,nt,mcp]"`, then `python tools/robotpy_wheels.py install` | 3 minutes more |

`tools/robotpy_wheels.py install` brings RobotPy 2027's beta (WPILib 2027) from PyPI, every package pinned to the version
in `tools/robotpy2027.toml`, and then the lockstep extension. Java teams need the lockstep extension too: the same
command installs it.

The `-e` matters: it makes scrimmage run from this folder, so `git pull` updates it without reinstalling. When an
update needs the lockstep extension installed again, the **Robot code** panel's checklist says so and has an
**Install it** button.

**Java teams** also need WPILib 2027 installed (the normal WPILib installer, which brings its own Java 25). Scrimmage's
Java helper is built from the **Robot code** panel the first time you open a Java robot: press **Build it** in its
checklist ([Run your robot code](run-your-robot-code.md)). When an update makes it out of date, the checklist says so.

### 4. Start Scrimmage and check that it works

From a source-code install, Scrimmage starts from a terminal: there is no menu entry for it
([#181](https://github.com/Altainia/scrimmage/issues/181)). In the `scrimmage` folder, with the venv active:

```bash
scrimmage edit
```

A browser tab opens on the start page, **Pick where to start**. (If no tab opens, copy the link the command printed
into a browser.) Scrimmage runs until you press Ctrl+C in that terminal. The guides call this "open Scrimmage".

1. Press **Open ▾** at the top right, then **Browse…**. Go into `examples`, then `bench`, and open `pinch_car.toml`.
   You should see the Bench tab with "pinch car" at the top, a **Run** button and a **Change it** panel.
2. Press **Run**. In a few seconds the result lines appear, starting with
   `3 of 3 left through shot at 20.0 ft/s ± 0.0, 5° down`, and a side picture with the path of each ball.

If you got this far, the install works. The page is explained in [Try a mechanism idea](try-a-mechanism.md) and
[the Bench tab guide](../guide/bench-tab.md).

### 5. Optional: connect Claude Code

This step is for the source-code install. With the Windows installer, see
[Connecting Claude Code](#connecting-claude-code) instead. Agents are set up from a terminal.

If a mentor will drive Scrimmage through an AI agent (the kickoff brainstorm in
[Try a mechanism idea](try-a-mechanism.md) works this way), Claude Code connects to Scrimmage by itself. The agent then
works beside the page: what it writes and runs appears there. You need Claude Code installed and signed in first,
which needs a paid Claude account: see [the Claude Code setup page](https://docs.claude.com/en/docs/claude-code/setup).

Start Claude Code by typing `claude` **in the `scrimmage` folder**. The first time, it asks whether to use the
`scrimmage` server this folder offers (its `.mcp.json` file): say yes. Type `/mcp` in Claude Code to see Scrimmage
listed as connected.

On Windows, `.mcp.json` points at the Linux path `.venv/bin/scrimmage-mcp`, so `/mcp` shows Scrimmage as failed.
Add it once for this folder, from the `scrimmage` folder in PowerShell. Your entry replaces the folder's own:

```powershell
claude mcp add --scope local scrimmage -- "$PWD\.venv\Scripts\scrimmage-mcp.exe"
```

To use Scrimmage from Claude Code started in another folder too, add it for your whole account once, from the
`scrimmage` folder with the venv active:

```bash
claude mcp add --scope user scrimmage -- "$(pwd)/.venv/bin/scrimmage-mcp"
```

On Windows, use the PowerShell line above with `--scope user`.

The `scrimmage` folder's `.claude/settings.json` already lets the agent use Scrimmage's bench tools without asking.
The first time the agent writes a file, or uses another Scrimmage tool, Claude Code asks your permission. Choose the
option that doesn't ask again for this folder, so the questions don't interrupt the room later.

## Team folders (optional)

If your team shares robot files, each computer says where the team's folders are, once. Open Scrimmage, open
**Settings** at the top right, and press **Where the CAD and code folders are…**. **Browse…** sets the **CAD folder**
(robot files and parts) and the **code folder** (the programmers' projects). A robot file then says "the code folder"
instead of one laptop's path, so the same file works on every computer. If you open a file that needs a folder this
computer hasn't set, the page asks for it. (The `SCRIMMAGE_CAD` and
`SCRIMMAGE_CODE` environment variables set them from a terminal instead, and win over the page.)

## What works where

| | Linux | Windows | macOS |
|---|---|---|---|
| Component bench, launcher model | tested | tested (Windows 10 x64) | should work; untested |
| Robot code, by hand or headless | tested, repeatable, faster than real time | x64: tested, repeatable and faster than real time; ARM: real time only | real time only; untested |
| Agents, the browser editor and Bench tab | tested | tested (Windows 10 x64) | untested |
| The FreeCAD add-on | tested | tested with FreeCAD 1.1 | untested |

Scrimmage is untested on macOS ([#312](https://github.com/Altainia/scrimmage/issues/312)). The lockstep
extension, which makes runs repeatable and faster than real time, isn't built for macOS or Windows on ARM
([#206](https://github.com/Altainia/scrimmage/issues/206)).

## If something goes wrong

- **From the source code: `scrimmage: command not found`**: the venv isn't active in this terminal. Run `source .venv/bin/activate`
  in the `scrimmage` folder.
- **From the source code: `ensurepip is not available`** at step 2: run `sudo apt install python3-venv`, delete the `.venv` folder, and
  try step 2 again.
- **From the source code: `ERROR: Package 'scrimmage' requires a different Python`**: your Python is older than 3.12 (Ubuntu 22.04 has
  3.10). Ask your mentor to help install a newer one, then delete the `.venv` folder and start again at step 2.
- **From the source code: pictures fail with a GL or "could not create context" error** (usually a computer with no graphics card, or a
  remote server): install Mesa's software renderer (`sudo apt-get install libosmesa6`), then
  `export MUJOCO_GL=osmesa` before running.
- **A file "isn't a usable path" or "isn't valid TOML" with a Windows path in it** (`C:\Users\...`): in double
  quotes TOML reads a backslash as the start of an escape. Write the path with forward slashes (`"C:/team/robot.toml"`)
  or in single quotes (`'C:\team\robot.toml'`). The **Browse…** buttons write paths that work.
- **Building Scrimmage's Java support can't find Java** (**Build it** in the Robot code panel, or the Start-menu
  shortcut): install WPILib 2027, or set `JAVA_HOME` to a Java 25. The Java 17 that came with WPILib 2026 is too old:
  the message names it when that is the one it found.
- **Windows installer: "Scrimmage won't work until this finishes"**: the install stopped partway. Run the installer
  again. A second failure comes with a message and a log file: send them to the mentor who runs Scrimmage.
- **Windows installer: `scrimmage` isn't found**: open **Scrimmage terminal** from the Start menu and type it there.
- **The installer says "Windows protected your PC"**: click **More info**, then **Run anyway**.
- Anything else: copy the whole error message to the mentor who runs Scrimmage (or paste it into Claude Code).
