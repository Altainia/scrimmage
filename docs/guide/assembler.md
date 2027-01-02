# The assembler

The **Robot** tab edits a robot config (the `[[part]]` entries) with a parts library, a 3D view and live validation.
It reads and writes the same TOML file you would edit by hand. Open a scenario file and the page gains a Scenario tab:
see [the scenario editor](scenario-editor.md). Open a bench file or a folder of them and the page is the Bench tab for
mechanism ideas: see [the Bench tab](bench-tab.md).

![The assembler editing a swerve robot with an arm added](../img/assembler.png)

Contents: [Starting it](#starting-it), [The three columns](#the-three-columns), [Adding parts](#adding-parts),
[Attaching and moving](#attaching-and-moving-parts), [Parameters and device IDs](#parameters-and-device-ids), [The robot code panel](#the-robot-code-panel),
[Errors and warnings](#errors-and-warnings), [Undo](#undo), [Read-only cases](#read-only-cases),
[What it never touches](#what-it-never-touches), [Units](#units), [Keyboard shortcuts](#keyboard-shortcuts),
[Troubleshooting](#troubleshooting), [From the command line](#from-the-command-line).

## Starting it

On Windows, open **Scrimmage** from the Start menu (or its desktop shortcut). A window opens and says "Scrimmage is
running", and the page opens in your browser. Keep that window open while you work; close it to stop Scrimmage. On
Linux and macOS, type `scrimmage edit` in a terminal and press Ctrl+C there to stop it
([#181](https://github.com/Altainia/scrimmage/issues/181)).

The first time, while there is no settings file yet, the page asks for your units and language, starting from your
browser's locale ([The first time](settings.md#the-first-time)).

With nothing open, the page shows **Pick where to start**: a card per group of tabs, each opening that group's
chooser (see [The tab bar](#the-tab-bar)), and your recent files and folders. From any page:

- **Open a robot:** press **Open ▾**, then **Browse…**, and pick a robot config (for example `configs/swerve.toml`).
  The same menu lists the files and folders you opened lately.
- **Make a new robot:** press **Open ▾**, then **New robot…**. In **Start from**, pick **Swerve drive (four
  modules)**, **Swerve drive with REV motors** (see [rev.md](rev.md)) or **Tank drive (two sides)**, type a **File
  name** and press **Create** (see [Where a new file goes](#where-a-new-file-goes)).
- **Bring in a robot from CAD:** open a robot and press **Import CAD…** under the parts library (see
  [part-tab.md](part-tab.md)).

### Where a new file goes

The **New robot…**, **New scenario…**, **New measurement…**, **New idea session…** and **New test…** forms show the
**Folder** the new file goes in:

- It starts as the folder of the file that is open, so a new scenario lands beside the robot that is open. A new idea
  session goes beside the open session, not inside it.
- With nothing open, it is the folder Scrimmage started in (`Documents\Scrimmage` with the Windows installer). A new
  scenario or test goes beside the robot picked in the form.
- **Change…** picks another folder in the same explorer as **Browse…**. **New folder** there makes one.
- The name can start with folders: `sim/mybot` in the **File name** box means `mybot.toml` in a folder `sim` inside the
  folder shown.

Folders that don't exist yet are made, and a note on the page that opens says which. An existing file is never
overwritten.

### Opening files

**Browse…** opens a robot config, scenario, bench file, folder of bench files, part, test or measurement. A part is
its import file, its CAD file, or its part folder: **Open part** beside the folder, or its `part.toml` (a part made
from CAD opens its import, with every setting the CAD import has). It lists climb scripts and range files too, which
the app can't open: opening one says which command runs it ([#171](https://github.com/Altainia/scrimmage/issues/171), [#172](https://github.com/Altainia/scrimmage/issues/172)).

**Browse…** is a folder explorer: places down the side (where Scrimmage started, your home folder and its Desktop,
Documents and Downloads, the examples, the team folders, the folders of files opened lately, and each drive on
Windows), the folder's path as buttons along the top, and a box to type or paste a path into (a file's path shows its
folder with the file picked out). Files it can't open are listed grayed, so a folder looks as it does on disk. Its
**New folder** button makes a folder in the one shown. The same explorer picks a new file's folder, the robot code
folder, the team folders, a CAD file for a new part, and a folder for the Robot tab's **Add folder…** (its
**Browse…**).

Opening something else replaces what is open (it is refused while a drive session or a run is going). A file opened
any way is remembered as opened lately.

Every change the Robot tab accepts is already in the file, so opening another file loses nothing, unless the tab's
last change was refused: the status bar says "Last change not saved (see the error)", or a box still holds text it
couldn't take (such as "Enter a number."). Then every way of opening another file (**Open ▾**, a tab that opens a
chooser, a New… form, the way back to another file) asks first: **Cancel** keeps the change and its error so you can
fix it; **Drop it and open** opens the other file. Errors that are already in the file (see
[Errors and warnings](#errors-and-warnings)) aren't a refused change, so they don't ask. A line of the Scenario
tab's Run all, or Drive's **Save as scenario…**, opens a scenario in the page and asks about the Robot tab only when
that scenario uses another robot: with the same robot the Robot tab keeps the change and its error. The Scenario tab
does the same for its refused changes, in one question with the Robot tab's
([Opening another file](scenario-editor.md#opening-another-file)).

## The tab bar

The tabs are in groups, in the order the work goes: **Bench** (an idea tried with game pieces), **Part · Setup ·
Test** (a mechanism from CAD, where its test starts, and its test), **Robot · Scenario · Drive** (the robot, labeled
"Stand-in robot" when it is the stand-in a part's test rides on), and **Measure**. Every group shows on every page.
A tab of another file, such as the part's **Setup** and **Test** on the part's page, or **Part** on its test's page,
opens that file in the same page. A test's **Part** is the part **Test it** made it for, else the first part folder its
robot uses (a `[[part]]` with a `path`; a part made from CAD opens its import). A group with nothing open yet, such as **Bench** or **Measure** on a robot's page,
opens a chooser: that kind's files (the ones opened lately first, then those in the folder Scrimmage started
in; for **Part**, also the part folders in its `parts/` folder), **New…** to make one, and **Browse…** to click
through folders for one that is in neither list (a part copied in from elsewhere, say), listing only that kind's
files. The file picked opens on the tab you pressed.

## The three columns

- **Left: Parts library.** The stock parts (chassis, drivetrains, swerve modules, mechanisms), each with a one-line
  description and **Details** for its parameters, mounts and device-ID slots; and **Part folders**: every folder
  holding a `part.toml` next to your config or in a `parts/` folder next to it (`parts/<name>/part.toml`, where the
  FreeCAD exporter puts them). Use the form at the bottom to add another folder (a path relative to the
  config, or absolute). A folder whose `part.toml` has an error is listed with the error and can't be added.
  The library reads the folders again whenever you come back to the page (from the FreeCAD exporter, the Part tab
  or the Bench tab in another window, say), so a part folder added, fixed or exported again shows without reloading.
- **Middle: 3D view.** The robot as it will be assembled. Drag to turn, right-drag (or Shift-drag) to pan, scroll
  to zoom, all about the point under the pointer; **Frame
  robot** fits it in the view. Click a part to select it; hovering a part highlights its row in the tree and the
  other way round. The colored triads are mounts (where parts attach); **Mounts** hides them.
- **Right: Robot and Inspector.** The tree shows each part, what it attaches to, and a dot when it has problems.
  The inspector edits the selected part; under it, **Inspection** checks the whole robot against a season's size and
  weight rules ([Robot inspection](inspection.md)).

The bottom bar shows whether the file is saved, the robot's mass, body and joint counts, and the number of
errors and warnings. **Other sections (read-only)** shows the rest of the file (`[robot]`, `[field]` and so on).

## Adding parts

Press **Add** on a library entry. The dialog asks for an instance name (letters, digits and underscores; joints and
bodies get it as a prefix) and what to attach to, from a list of mounts and bodies. **Pick in 3D** closes the dialog
so you can click a highlighted mount triad in the view instead; Esc or **Cancel** goes back. The new part is
written to the file and selected.

### Bench ideas

When Bench ideas (the Bench tab's idea files) sit next to the robot file, in one of the folders beside it (such as
`ideas/`) or in a folder added with **Add folder…**, the library lists them under **Bench ideas** with their motor
slots, inlets and outlets. **Add** puts one on the robot as a `[[part]]` with `bench = "<file>"` (see
[parts.md](../reference/parts.md#bench-ideas-on-a-robot)); the tree shows it as "Bench idea <file>". An idea that can't go on a robot
(only ideas tried with a ball can: [#240](https://github.com/Altainia/scrimmage/issues/240)) or that has an error is listed with its Add button off and the
reason under it. A Bench idea has no base of its own, so it goes on another part. A robot file with no parts yet
opens read-only ([#182](https://github.com/Altainia/scrimmage/issues/182)); make the robot with **New robot…** instead, and put the idea on once the robot has
its base. When two ideas have the same name, their Add buttons name the file.

## Attaching and moving parts

Select a part and use **Placement** in the inspector: **Attach to** moves it to another mount or body, and
**Offset** (in the Units setting) and **Rotation** (roll, pitch, yaw in degrees) place it relative to that mount, with
+/- buttons that step 1/4 in (10 mm in Metric) and 5 degrees. A part made from a CAD file starts where the CAD has
it, and **Reset to CAD** puts it back (see [part-tab.md](part-tab.md#using-the-parts-in-a-robot)). A number box with text that isn't a number shows "Enter a number." and nothing is
sent. An attach the config can't build (an unknown mount, a loop) is rejected with an error and the file is left as it was. Parts attached to a part move with it. Renaming a part also rewrites every `attach` that points at it.
**Delete part** is refused while other parts are attached to it.

A Bench idea part's inlet and outlet boxes are drawn in the 3D view as see-through boxes: inlets green, outlets
blue. They can't be clicked, and the **Mounts** button shows and hides them with the mount triads. Its
**Placement** has **Snap to**: choose another idea's inlet or outlet, or the shooter's intake zone (on a robot with
a `[shooter.intake]`), and press **Snap**. The idea moves so its box sits on the one chosen, center on center at the
start pose: its outlet goes on an inlet, its inlet on an outlet or on the intake zone. When the idea has more than one
box of that kind, a second list picks which. Only `pos` changes (its **Attach to** and **Rotation** stay), and it is
one undo step. A box on the idea itself, or on a part that hangs on it (it would move with it), isn't offered. Snap to
the intake zone before choosing **Feeds the shooter's path** under Hand-off: that choice removes the zone.

## Renaming a part that scenarios use

Scenario files name a part's things by the part's name: `joint.<part>.<joint>` and `motor.<part>.<motor>` in a
check's signal, `climb.hook.<part>.<hook>.load`, a `must_touch` or `never_touch` geom or body, and a screenshot's
`camera:<part>.<camera>` view. Block tests (`.test.toml`, the Test tab's) do too: their hooks, the bodies that hold a
piece, the chart's signals, Setup's start hook, and the motors, joints, bodies, turrets and cylinders their blocks
name (a touch or held by can also name the part itself). After a rename, a notice lists the scenario files and the
test files that use this robot and still name the old part, with the names each one uses, and an **Update them**
button. The rename itself doesn't touch them.

- **Update them** rewrites those names in all the listed files at once, then the notice lists what changed in each
  file (`joint.arm.pivot.position → joint.wrist.pivot.position`). Only names that are the part's change: a
  description, a console check's text or an `nt:` topic that happens to hold the old name stays as it was, and so
  does the rest of each file, comments and layout included.
- A file that changed on disk after the notice listed it is refused and left as it is; the notice says so in red.
  Update that file yourself.
- **Undo** takes back only the robot's rename, not the scenario and test files, and the notice says so. If the
  scenario that's open in the Scenario tab was updated, its own **Undo** takes that back (once the robot has the old
  name again). A test that's open in the Test tab shows the new names at once.
- The files are looked for much as the Scenario tab looks for robots: next to the robot config, in the folder
  `scrimmage edit` started in, its `configs/` and `scenarios/` folders, and the open scenario's and the open test's
  folders. A scenario or test elsewhere keeps the old names: update it yourself.

## Parameters and device IDs

The inspector lists the part's parameters with their units, defaults and limits. A value equal to the default is
removed from the file (the file stays short); **Reset** next to a changed value puts the default back. **Device IDs** has one row
per slot (a motor, an encoder, a gyro): type `PWM:3`, `DIO:4`, `TalonFX:3`, `SparkMax:5`, `CANcoder:9`, `Pigeon2:13` or `NavX3:3`
(`NavX3:USB1` for one on USB; see [parts.md](../reference/parts.md#navx3)), or use
**Table** for a full table and **Per motor** when a slot drives several motors. Leave a slot empty to leave it
unbound. A field is saved when you press Enter or leave it.

**CAN bus.** Beside a CAN ID's box is a bus picker: **Any bus** (writes no `@`), `CAN_S0` to `CAN_S4`, the `CAN_D`
ports under **More ports**, and for Phoenix devices **Default bus** (`@default`) and **Other…** (type a CANivore's
name). The box shows the result, such as `TalonFX:1@CAN_S2`, and typing `@` there moves the picker. **Per motor** and
**Table** have no picker: type the `@` yourself. The same ID on two buses is two devices (see [Several CAN
buses](../reference/robot-config.md#several-can-buses)).

A Bench idea part's source row says **Bench idea** and its file. In place of parameters it has a **Bench idea**
section: **Mass** (the frame's weight, in the Units setting; an empty box removes `mass`, and the frame then counts
as 1 kg with a warning) and **Preload (balls)** (a whole number; 0 removes `preload`). Its **Device IDs** rows are the
idea's motorized shafts. When the idea file doesn't load, the section says why.

On a robot with a `[shooter]`, a Bench idea part also has **Hand-off**: which end of the counted ball path it is (see
[test-range.md](../reference/range-file.md#bench-ideas-at-the-ends-of-the-path)).

- **Feeds the shooter's path** writes `[shooter] intake_part = "<part>"` and removes the `[shooter.intake]` zone.
- **Fed by the shooter's path** writes `launcher_part = "<part>"` and removes the launcher model's `part`, `fit`,
  `setup`, `wheels` and `hood`.
- **Neither** removes this part's `intake_part` or `launcher_part`.

A part moved to one end leaves the other, and an idea that held the end it takes loses it. Each choice is one edit (one undo step), and a notice names what it removed;
a robot the new end can't run (a launcher idea with fewer inlets than `lanes` has entries) is refused with the
loader's error and nothing is written.

## The robot code panel

![The Robot code panel: the project found, the checklist, where it starts and the device table](../img/robot-code.png)

Above the 3D view, **3D view | Robot code** switches the middle column to a panel that points the robot file at your
team's real robot code. It has three numbered parts.

1. **Your robot code.** **Browse…** (**Change…** once a folder is set) to the project (the folder with `build.gradle`, or `robot.py`) and **Use this
   folder**. It says what it found, such as `Java (GradleRIO) · Phoenix 6`, and writes the `[robot_program]`
   section (and nothing else). A folder that isn't a robot project is refused with a reason and nothing is written.
2. **Ready to start?** A checklist of ready, missing and good-to-know items. A missing item has a fix button: **Build
   it** (Scrimmage's Java helper), **Build now** (the project, which can take minutes the first time) or **Install
   it** (the lockstep add-on). The output shows while it works, and a failure stays in that row with **Try again**. A
   CTRE (Phoenix 6) robot gets a note that it runs in real time. A Java project for WPILib 2026 (GradleRIO's old
   plugin, `edu.wpi.first.GradleRIO`) is marked missing with no fix button: Scrimmage runs WPILib 2027 robot code, so
   the project has to be updated first.
3. **Where it starts.** There is no default start. **Pick on the field** opens a picker: choose the **2026 field**
   (REBUILT) or the **Plain field** (red and blue), then click to place the robot, hold the button down and drag to
   turn it (arrow keys move it, `[` and `]` turn it). The 2026 field has named starts (one click) and a **No balls on
   the floor** switch, because 360 balls make it slower. **Exact position** holds the numbers. **OK** writes the
   start; **Cancel** (or Esc) takes back what you changed in the picker, without undoing someone else's edit.

**Start and check devices** starts the robot disabled and keeps it running; **Drive** starts a Drive session. Both
ask for a start first, and so does a scenario's **Run**. Java code that hasn't built on this computer yet (or whose
last **Build now** failed) doesn't start: the panel says so, with **Build now** beside it, and the Drive tab's banner
and the Scenario tab's **Run** link to it. While the robot runs, **Stop the robot** stops it.

**The device table** (under the buttons, once a check or a drive has run) puts the model beside your code, one row per
motor, encoder or gyro: **Model part**, **Model expects**, **Your code made** and a status (matches, waiting, nothing
with this ID, not in the model, another type, or "not checked yet" for devices Scrimmage can't see, such as PWM and
DIO: [#209](https://github.com/Altainia/scrimmage/issues/209)). A row with nothing under its ID offers **Use …** for each device of the same type that your code made (with its
CAN bus, when your code uses more than one or when the row's bus is wrong); **Apply the matches and restart** (**Apply
the matches** while nothing is running) writes all your choices in one edit and restarts the robot (it says
"restarting", then whether the robot started again; one **Undo** takes the edit back). A device the model doesn't have
has **Add as…**, which selects the part to put it on. The rows stay after the robot stops, and the Drive tab shows a
line while any don't match. The same notes go into a scenario's `report.md`, `report.json` and printed summary.

**Brake or coast, and invert.** Scrimmage can't read these from your code, so each motor slot in the inspector has
**When stopped** (Default, Brake or Coast) and **Invert (turn the other way)**. Each change is one edit.

**More settings** at the foot of the panel holds the battery's voltage and resistance (`[battery]`) and, under
**Match**, the station, FMS attached, match timer, Auto length and Teleop length that sessions start with (`[match]`,
see [match data](match.md#in-the-robot-tab)).

**Team folders.** A path in a robot file can say `{cad}` or `{code}`; **Settings → Team folders** sets where those are
on this computer (or `SCRIMMAGE_CAD` and `SCRIMMAGE_CODE`, which win). If the open
file needs one that isn't set, the page asks for it and the file stays read-only until you do.

## Errors and warnings

An edit that would make the config invalid is rejected: nothing is written, and the message appears next to the
field it is about (for example "unknown device type" under a bad ID). Problems that have no field on screen, and
all warnings, are listed above the status bar, with the part's name as a link. The status
bar counts them. A part with problems has a dot in the tree.

**A robot file with errors still opens for editing** (say you typed a negative mass in a text editor), with each
error next to the field it is about, and it follows the Scenario tab's rule: **an invalid file still accepts edits
that don't add errors**. While the file is valid, an edit is written only if the result is valid. While it has
errors, an edit is written when every error it leaves is one the file has now, so you can change other things
meanwhile. Each part is checked on its own, so every part that has an error shows it, and so does the rest of the
file (one error for the sections that aren't parts). A part's error is the same error wherever the part is in the
file: its message starts with the part's place (`parts[2] 'dt'`), and adding or removing a part before it changes
that place, not the error. A part with no name is told apart only by its place. An edit that brings a new error on
any part, or on the rest of the file, is refused. Each part, and the rest of the file, shows only its first error, so
fixing one may reveal the next: an edit on the part (or section, such as the Shooter's) that an error is about is written when that error
goes away, whatever shows next. While a part has an error, some checks wait until the parts have none: the mount
another part attaches to on it, a device two parts both bind, and the sections that use the parts (the Shooter,
sensors, air, inspection). **Undo** and **Redo** follow the
same rule. The 3D view and the robot's mass stay empty until the file loads again.

A Bench idea whose shapes sit inside another part at the start pose (the chassis, a stock part, or another idea) warns
on the idea's row: "tray's floor is inside drive's chassis: a ball can be caught there". Up to 2 mm in is a mounting
face and doesn't warn. Each pair of parts warns once, naming the first pair of pieces found; of two ideas, the one
first in the file has the warning. Robots without a Bench idea are not checked.

## Undo

**Undo** and **Redo** (top right) step through this session's edits; the file is rewritten each time. The server
keeps the history in memory, so it survives reloading the page; it starts again when the file is changed by
something else or when you restart Scrimmage. An undo that would restore text that no longer validates
is refused (while the file has errors: text with an error the file doesn't have now).

## Read-only cases

The page then shows a banner, disables editing and keeps showing the file. It happens when:

- the file is not valid TOML (fix it in a text editor);
- the robot is hand-written MJCF (`[model] mjcf = ...`), or the file has no `[[part]]` yet: the assembler edits
  `[[part]]` robots only;
- a Bench idea the robot carries has errors of its own: the banner gives the command that opens the idea on the
  Bench tab, where they are fixed;
- the file names a team folder (`{cad}`, `{code}`) that isn't set on this computer.

A robot file with other errors is not read-only: see [Errors and warnings](#errors-and-warnings).

If you edit the file in a text editor while the page is open, the page reloads it within a moment (and starts the
undo history again). If you save a fix, editing comes back by itself.

## What it never touches

Only the `[[part]]` entries change. Comments, blank lines, the order of everything, and all other sections
(`[robot]`, `[field]`, scenarios, bindings) stay byte for byte as written; a new part is appended after the last
one, after a blank line (in a file with no parts yet, the first `[[part]]` goes at the end of the file). A new key in
an existing part goes after its last key, above the comments that introduce the next part; `pos` and `rot` go right
after `attach` (or after `stock`/`path` on the root part). Deleting a part also deletes the comment lines directly
above its `[[part]]` (a comment separated from it by a blank line, such as a section heading, stays), and the
comments above the next part stay with that part. Writes are atomic (a temporary file, then a rename), and the assembler refuses to write over a file that
changed since it last read it. It never reads or writes anything outside the config and the part folders in the
library, except the scenario and test files a rename's **Update them** rewrites (see
[Renaming a part that scenarios use](#renaming-a-part-that-scenarios-use)).

## Units

**Settings** in the top bar has **Units: Imperial | Metric** (Imperial is the default). Every tab shows and takes
lengths, speeds, masses, forces and pressures in the chosen units, and a box takes a unit typed after the number
(`4 in`, `100 mm`). Your files keep their own units whatever you pick. See [Settings](settings.md) for the table,
typing, files and what stays fixed.

## Keyboard shortcuts

| Keys | Action |
| --- | --- |
| Ctrl+Z (Cmd+Z) | Undo, when focus is not in a text box |
| Ctrl+Shift+Z or Ctrl+Y | Redo, when focus is not in a text box |
| Enter | Save the field you are typing in |
| Esc | Leave "Pick in 3D" and return to the Add dialog |

Inside a text box Ctrl+Z undoes your typing in that box, as usual.

## Troubleshooting

- **"Not connected".** Scrimmage stopped (its window was closed, say); start it again.
- **The 3D view says WebGL isn't available, or that it lost its graphics context.** Everything else keeps working.
  Reload the page, or enable hardware acceleration in the browser.
- **A part folder I added, changed or fixed on disk doesn't show up.** The library reads the part folders again
  when the page gets focus back, not while you are on it: click in another window and back, or switch browser tabs
  and back. (The config file itself, and the parts the robot already uses, are watched all the time.) A folder
  outside the config's folder and its `parts/` folder shows only once you add it with **Add folder…**.
- **"The robot changed outside this page".** The file was edited elsewhere (or in another tab), so it was
  reloaded; look at it and redo what you wanted. The page's own changes never say this: opening a scenario with
  another robot (a **Run all** line, **Save as scenario…**), the Scenario tab's **Robot config**, Setup's robot
  boxes and a team folder set in Settings switch or edit the robot quietly.

## From the command line

`scrimmage edit` takes the file or folder to open, the same as **Browse…**: a robot config, a scenario, a bench file or
folder, a `.fit.toml`, a CAD file (the Part tab), a `.test.toml` (the Test tab) or a `.measure.toml` (the Measure
tab). `scrimmage edit my_robot.toml --new swerve` (or `swerve-rev`, `differential`) writes a new robot first, as
**New robot…** does; it refuses to overwrite an existing file.

It prints a link like `http://127.0.0.1:41873/#token=...` and opens it in your default browser. The server listens
on 127.0.0.1 only, and every request needs the token in that link, so other programs and web pages on the machine
can't edit your file.

For a computer you reach over SSH:

- `--port 8765` picks a fixed port (default: any free one). **"port N is in use"** means another program has it:
  choose another, or leave `--port` out.
- `--no-browser` only prints the link. Copy it, including the `#token=...` part, into a browser on the same
  machine. Over SSH, forward the port first (`ssh -L 8765:127.0.0.1:8765 host`, started with `--port 8765`).
- **"This page needs the link ... (it carries a #token=...)".** The URL lost its token. Use the one the command
  printed; it changes on every start.
