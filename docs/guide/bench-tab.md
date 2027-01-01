# The Bench tab

The Bench tab is a page in your browser for trying mechanism ideas. You (or the room) see the newest idea, its
numbers and its picture, change a number and press **Run**. An AI agent can work on the same ideas at the same time,
and anything it does shows up on the page within a second or so. It is the same bench as the `scrimmage bench` command,
and it reads and writes the same plain-text bench files ([the bench guide](../reference/bench.md) has the file format).

![The Bench tab after a run: the idea, its picture and headline, the Change it panel and the other ideas](../img/bench-tab.png)

Contents: [Starting it](#starting-it), [The stage](#the-stage),
[Keeping a run](#keeping-a-run), [Change it](#change-it), [Edit shape](#edit-shape), [Other ideas and session tools](#other-ideas-and-session-tools),
[With an agent](#with-an-agent), [Where things are saved](#where-things-are-saved), [Troubleshooting](#troubleshooting),
[From the command line](#from-the-command-line).

> **Every result says `UNCALIBRATED`.** The ball and tread numbers are estimates until someone measures them. Compare
> ideas with each other; don't read the numbers as exact.

## Starting it

On Windows, open **Scrimmage** from the Start menu (or its desktop shortcut). A window opens and says "Scrimmage is
running", and the page opens in your browser on **Pick where to start**. Keep that window open while you work; close
it to stop Scrimmage. On Linux and macOS, type `scrimmage edit` in a terminal, and press Ctrl+C there to stop it
([#181](https://github.com/Altainia/scrimmage/issues/181)).

**Pick where to start** has a card for each group of tabs (Bench; Part, Setup and Test; Robot and Drive; Measure) and
the files you opened lately. On the **Bench** card:

- **An idea session…** lists idea sessions (folders of ideas). Pick one to open it.
- In that list, **New idea session…** asks for a folder name and makes the folder, in the **Folder** shown (see
  [Where a new file goes](assembler.md#where-a-new-file-goes)).

To open one bench file, press **Open ▾**, then **Browse…**, and pick it (for example `examples/bench/bounce_bar.toml`):
the folder holding it becomes the session. **Browse…** also has **Open as idea session** beside every folder.

From any page, the **Bench** tab opens the chooser of idea sessions, and **Open ▾** lists what you opened lately: back
to last week's shooter ideas while you work on intakes, in one click. Opening something else replaces what is open; it
is refused while a run or a driving session is going, and says so.

Keep your own ideas in their own folder rather than `examples/bench`, because every run writes its results
folder beside the bench file.

## The stage

The stage is the newest idea: the one that was edited or run last, by anyone. It shows:

- the idea's name, who it is from, and what it is, in big type;
- a line saying who last touched it ("the agent ran this 5 s ago", "this page ran this ...", "changed outside this
  page ...");
- the headline results in large type, first, so they are on screen even on a projector: for example "3 of 3 left
  through `goal` at 11.2 ft/s ± 0.7, 35° up" (in the [Units setting](settings.md));
- after a second run of the same idea, what changed since the last one, for example "Since the last run: exit speed
  28.8 → 16.0 ft/s" (only what changed: how many got out, how many jammed, the exit speed and the angle), or "The
  same as the last run." It compares runs of this idea from anywhere: the page, the agent or a terminal;
- always a separate `UNCALIBRATED` line, one line long: click it (or press Enter on it) to read all of it;
- the side picture, full width: the wheels, bars and hoods, the path of every ball, and where it left. **Pass GIF**
  switches to the animation of one ball going through, and back;
- **Run** (run this idea now), **Keep this run…** (once it has run, see [Keeping a run](#keeping-a-run)) and
  **Edit shape**.

A banner says when someone else is running (the agent, or a `scrimmage bench run` command): "agent is running
bounce bar". A run that fails shows "The run failed" and the reason. If the simulation's own energy check fails, the
page says the simulation went wrong, not your design: run it again, or ask the agent (or the person who runs
scrimmage) to look.

If an idea has never been run, the stage says so and shows no picture: press **Run**.

**A sweep or a comparison** (from this page, the agent or a terminal) takes the stage when it finishes: a table of its
numbers (one row per value or per idea), its `UNCALIBRATED` line and its chart (a sweep's exit speed against the
number swept, or a comparison's side views side by side). It stays there until the next edit or run of any idea. Each
idea keeps its own last run: click an idea in the strip to see it. Every sweep and comparison is kept (see
[below](#other-ideas-and-session-tools)): an idea's card lists its sweeps, the **Compares** card the comparisons; pick
one to bring that result back, an older sweep's numbers included. The table's headings wrap so every column fits.

## Keeping a run

The next run of an idea writes over its results. To hold on to one (the tight gap, before you try a loose one), press
**Keep this run…** on the stage, give it a name if you like (`tight gap`), and press **Keep**. The run's numbers and
pictures are copied to a folder of their own, `<idea>-kept/<date>-<time>/` (for example
`bounce_bar-kept/20261228-101500/`); the latest results stay where they were. The button then says **Kept**: the same
run is kept once.

A kept run is listed on its idea's card in the [strip](#other-ideas-and-session-tools) ("1 kept run"). Pick it to put
it on the stage again, with its headlines, side picture and **Pass GIF**, as they were when it ran; **×** removes it
and its folder. Kept runs are never deleted on their own, however many there are.

It keeps the results, not the bench file: to keep the numbers that made them too, start the next try as **a copy of**
the idea (**New idea**).

A kept run can be ticked in **Compare** (its own list under the ideas). It isn't run again: its stored numbers go in
the table beside the ideas that ran, in a row marked **kept** and the day it ran (hover over the row for the time).
They are the numbers of its own run, with its own game piece and feed, not the first idea's. A number a kept run
doesn't store (peak load, for one) is an empty cell; hover over it to see why. The picture shows every row too, in
the table's order: a kept run by the side picture it kept, framed in purple and marked "kept" with when it ran (and
the name it was kept under), so comparing two kept runs alone still gives a picture. A kept run with no picture (the
run couldn't draw one) gets a panel that says so.

## Change it

The panel on the right is for the numbers being talked about.

- **The talked-about numbers** (when there are some) are at the top, each with its unit and a circled **?** for
  help in plain words.
  Change a number and press Enter, or click away: it is written into the bench file at once (comments and layout
  stay as they were), and that number moves to the top of the panel. Choices (a material, a shaft) are lists.
- **Show all** lists the numbers of every shape in the idea, grouped by shape (only the ones that
  [apply](#the-inspector)). The box above them finds a number: type
  part of its name or what it does (`diameter`, `spring`) and only those stay.
- **Run** runs the idea with the new number. Editing doesn't run by itself: change as many numbers as you like, then
  run.
- **Problems** lists what is wrong with the idea, the first problem in each part (one per entry: a wheel, a bar, the
  piece), with the number it is about. A change that would make the
  idea worse (a negative diameter, say) is refused: the page shows why and the file is left as it was.
- **Undo** and **Redo** (top bar, or Ctrl+Z and Ctrl+Shift+Z when you aren't typing in a box) step through the
  edits to the idea on the stage.

If the agent changes the idea while you are typing, your edit is refused and the page says "the agent changed this
idea; your edit to ... wasn't saved". Look at what it set, then type yours again.

A shape from an included file (a bench file can include shared shafts, say) is shown read-only, marked "from
`<file>`". Edit it in its own file, or use **Edit here instead** in Edit shape.

## Edit shape

**Edit shape** opens the 3D editor for the idea on the stage. **← Back to the stage** (or Esc) returns. **Run it**
goes back to the stage and runs the idea, so you see at once what the change did.

- **Left: the parts list**, every shape, shaft and setting in the idea (the bench, the piece, the wheels, bars,
  hoods, the green inlets where pieces start and the orange outlets they must reach). A red dot means a problem.
- **Middle: the 3D view.**
- **Right: the inspector** for the selected part.

### The view

- Drag to turn, right-drag (or Shift or Ctrl+drag on empty space) to move, scroll to zoom. Turning and zooming go
  about the point under the pointer.
- The three arrows in the bottom-left corner show the directions: red **x** points forward (the way pieces usually
  go), green **y** across, blue **z** up.
- Point at or click into a box that goes with a direction (the y of a center, a width, a diameter) and the view marks
  that direction or distance on the shape.
- Hover a shape to see what it is; click it to select it. **Frame** fits everything; **Zoom to selected** fits the
  selected shape.
- **Hide** (over the view) hides the selected part, to see or click what is behind it. **Show all** brings everything
  back.
- An inlet is drawn as the room a piece takes there: its box (often only 1 mm, a spawn point) grown by the piece,
  with its own box solid inside (drawn at least 4 mm a side).

### Handles

Press **Handles** in the view (or **H**) to show handles on the selected shape; press it again to hide them, so a drag
on the shape turns the view again. It stays on or off as you pick other shapes. With the handles showing, drag one:

- an **arrow** to move the shape;
- a **square** on a face to resize that side only (the far side stays put). A wheel's rim square sets its diameter
  and its side squares its width; a bar's end squares set its length and its rim square its diameter;
- a **ring** to turn the shape, in steps of 5°. On a plate or CAD part a ring changes one of the turns (rot_deg x, y
  or z).

Not every shape has all three: an inlet or outlet has no rings, and a hood or CAD part has no squares.

Three shortcuts work on the selected shape whether the handles show or not, each going by the face you press:
**Ctrl+drag** (⌘ on a Mac) a face resizes it (anywhere on a wheel's or bar's round side, its diameter),
**Shift+drag** a face moves the shape along that face's axis, and **Ctrl+Shift+drag** a face turns the shape about
that face's axis (as dragging that ring would): press the top to turn it like a turntable. A plain drag that doesn't start on a handle turns
the view.

A label beside the pointer shows the new value. Drags land on the same steps as **-** and **+** (10 mm or half an
inch, 5°) and stop where a number can't go further (a size stops at one step). Letting go saves it as one change (one
**Undo**). **Esc** during a drag cancels it.

A wheel that shares its shaft (with another wheel or a CAD part's motor slot) moves only along the shaft, and doesn't
turn (you can still resize it). Select the shaft (its rod) to move or turn all its wheels and belts together. A shaft
that a CAD part's motor slot also drives keeps its line: its wheels and its rod move only along the shaft (the rod
doesn't carry the CAD part), and the CAD part moves only along that line, or has no handles when its slots drive shafts
on different lines. Two CAD parts whose motor slots drive the same shaft, with no wheel on it, also move only along
that shaft's line. Hidden shapes and parts from an included file have no handles, and neither does a shaft that carries
a wheel or belt from an included file.

### The parts list

- **Shafts are folders.** Each shaft's wheels and belts are listed under it; the triangle folds the folder. In the
  view, a shaft with wheels is a thin rod you can click.
- A wheel's inspector says **on shaft: name ▸**. **▸** selects the shaft. Picking another shaft there moves the wheel
  onto that shaft's axis.
- **Hide and show.** Point at a row and press its eye button to hide that part in the view, to see or click what is
  behind it. A shaft's eye button hides the shaft and everything on it. Hiding never changes the file; it is
  remembered until you close the browser tab.
- Pointing at a row lights up the part in the view, and pointing at a shape lights up its row.
- **Add** buttons: Wheel, Plate, Bar, Hood (curve), Inlet, Outlet, CAD part and Shaft. The new part is selected, ready
  to change. With a shaft selected, **Wheel** puts the new wheel on that shaft. **CAD part** asks for a part folder
  exported from FreeCAD, or the path of an STL or OBJ mesh and its units.

### The inspector

- Numbers are in groups with headings. Each has a circled **?**: point at it or click it for help.
- Only settings that apply are shown. A shaft on `voltage` has no `target_rps` box, even if the file has one. If a
  setting that isn't shown causes an error, the error shows under the choice that rules it out.
- Choosing a mode (a shaft's control or what it is coupled to, or a plate's role) changes all the settings that go
  with it in one change. What you had typed comes back if you switch back before reloading the page. Picking a motor
  for a shaft that nothing drives also gives it a speed to hold (`target_rps` and `kP`, to change). Setting control
  to **(not set)** leaves it to be worked out from the settings below it (`target_rps` or `voltage`); a shaft with a
  motor and neither of those becomes a free roller, so its motor and control settings go.
- **Given by** switches how a shape is written: a bar by its two ends, or by its center, axis and length; a hood by
  one radius, or one at each end. It does not remember what you typed: it works the new numbers out from the current
  ones. A hood with two different radii gets their average as its one radius, which changes its shape (the page says
  so). **Undo** brings the two radii back; switching back does not.
- **Velocity** (an inlet's) has a switch on the right of its name: **X, Y, Z**, or **Speed + angles** (speed; up, in
  degrees above level; left, in degrees left of forward). The line underneath shows the total speed with **X, Y, Z**,
  and x, y and z with **Speed + angles**. The file always stores x, y and z.
- A **direction** with no unit (a wheel's axis, which is its shaft's line; a bar's axis or `spring_axis`; a hood's
  axis or `zero_dir`) has the same switch: **X, Y, Z**, or **Angles** (up and left, as a velocity's, with no speed).
  Angles you type are saved as a direction of length 1, each part to 6 decimals, so `[0, 2, 0]` becomes `[0, 1, 0]`
  once you change an angle; **-** and **+** turn it 5°. The line underneath shows the angles with **X, Y, Z**, and x, y
  and z with **Angles**. Turning the shape with its ring updates the angles too. `[0, 0, 0]` points no way, so it
  always shows x, y and z.
- A **-** and **+** box beside a number nudges it (10 mm, 5° or half an inch at a time; a velocity's speed by 0.1 m/s or
  0.5 ft/s). Moving a bar given by its two ends moves both ends. A number you type is saved on Enter. A change the bench
  can't take (a size of 0, a plate tipped into an inlet's room) is refused under the number you changed, and the box
  keeps it: **-** and **+** step from what the box shows, so a step back undoes a refused step, and **+** from a refused
  size of 0 or less goes to the first size that works. **-** is off where a step down would make a size 0 or less. A
  refused number goes when the file changes it outside (the agent's edit), so a step never writes over that change.
- **Rename** changes a part's name everywhere the file mentions it. **Delete** removes it; it refuses while something
  still uses it (a shaft with wheels on it) and says what.
- **Undo** and **Redo** work here as on the stage.

While the editor is open, the idea stays put even if the agent works on another one.

## Other ideas and session tools

Under the stage is a strip with a card for every idea in the folder, newest first: a small picture, its name, how its
last run went ("3 of 3 out, 16.0 ft/s"), who it is from and, when it has kept sweeps or runs, how many ("3 sweeps",
"1 kept run"). A red dot means the file has a problem. Click an idea with neither to put it on stage (the page puts the newest idea back on
stage when one changes).

Click an idea that has sweeps or kept runs and a list opens just above its card: first the idea itself (its last run),
then its sweeps and [kept runs](#keeping-a-run), newest first: a sweep with a small copy of its chart, the number swept
and when it was made; a kept run with its picture, its name, how it went and when it ran. Pick a row to put it
on stage; the list closes. Escape, a click elsewhere or its card again closes it too. From the keyboard: Enter on a
card opens the list, the arrow keys (and Home, End) move between rows, Tab reaches each row's buttons, Enter picks.

Comparisons span several ideas, so they have one card of their own at the front, **Compares · 2** (how many are kept),
which opens the same kind of list of them.

Whatever is on stage keeps its card marked with a blue border: the idea, the idea of the sweep or kept run on stage,
or the Compares card while a comparison is; in an open list, its row is marked too.

The last 10 sweeps of each idea and the last 10 comparisons are kept, wherever they were made (this page, the agent or
a terminal), so you can look back at an earlier sweep of the same idea. In the list:

- **Redo…** on a sweep opens the Sweep dialog filled with its number, its first and last values and its number of
  steps. Change them and press **Redo**: the new sweep takes that sweep's place (the old one's results are deleted once
  the new run is done), so it never pushes another sweep off the list. If the new run fails, the old sweep stays.
- **×** removes a sweep, a comparison or a kept run, after asking: its results folder is deleted and it no longer counts toward the
  10. One the agent or a terminal wrote (its folder may hold the idea's run too) only comes off the list; its files
  stay. If it was on stage, its idea takes the stage. The idea's own row has no ×.

When there are more cards than fit, the strip scrolls sideways: drag its scrollbar, or turn the mouse wheel over it.
A card that becomes current (a new sweep on stage, say) is scrolled into view.

The buttons above the strip:

- **New idea**: a name, who it is from, what it is, and what to start from, then **Make it**. It starts as **a copy of**
  the idea on stage unless you pick another: a copy of any idea in the folder (its tweaks and comments kept, the
  original untouched), one of the examples (three hood shapes for one launcher are grouped under **Hood shapes**), or
  **Blank**. It is written into the folder and goes on stage. A
  **Blank** idea has only a game piece in it, so it opens in **Edit shape** instead: add its shapes, an inlet where the
  pieces come in and an outlet where they should go. Until it has something in it, it shows as empty (no red dot):
  the stage says what to add, and Run and Sweep are off. After the first shape, a hint on the stage and under
  **Add** says what is still missing (an inlet, an outlet); Run comes on once something comes in.
- **Sweep**: try one number at several values and see exit speed against it. Pick the number (the talked-about ones
  are listed first), from, to and how many steps. The bench file is not changed. The chart goes on stage and the
  results in a folder of their own, `<idea>-sweep/<date>-<time>/` (for example `bounce_bar-sweep/20261228-101500/`).
- **Fit for a robot…**: run the idea at several wheel speeds (rps, as the idea's `target_rps` is written) and make
  the table a robot's shooter can shoot from (see [Fit for a robot](../reference/bench.md#fit-for-a-robot)). Pick the shaft the
  robot's shooter motor drives (asked only when several have a speed), from, to and how many speeds, and how many
  balls at each (empty: the idea's own). Tick **The hood moves on the robot** to pick the hood's curve and a range of
  exit angles too. **Run the fit** queues it; when it is done the dialog shows exit speed against wheel speed (one
  line per hood angle, hollow circles where few balls got out) and the file (`<idea>.fit.toml` in the folder).
  **Use on a robot…** then puts the fit on a robot: pick the robot config (the ones in the session folder and the
  folder above it are listed, as for **Put on a robot…**; with none, **Open or make a robot…** opens the Robot tab's
  chooser). Only a robot whose `[shooter]` is a ball shooter that can shoot from the fit can be picked: a disc or
  piece shooter, a robot with no `[shooter]` yet (add one in its Robot tab first: a launcher part, then the Shooter
  section's Add) or one the fit doesn't suit (the other kind of hood, another ball) is listed grayed out with the
  reason under it. **Open in the Robot tab** opens the robot with its Shooter section's Launcher set to **Bench fit**
  on this fit, the path written from the robot config's folder; **Undo** there takes it back. The dialog also shows
  the line for a robot config's `[shooter]`, with **Copy**, for writing it by hand (its path is from the session
  folder: change it to the path from the robot config). The button is off, saying why, for an idea that doesn't
  shoot a ball out of an outlet.
- **Put on a robot…**: put the idea on a robot. Pick the robot config (the ones in the session folder and the
  folder above it are listed; with none, **Open or make a robot…** opens the Robot tab's chooser). Then say what the plates the robot
  can't guess are on the robot: the one the balls drop onto, and one whose surface moves. **The floor** (left off:
  the carpet replaces it), **A belt** (pick the shaft that runs it and type its pulley diameter, in the Units
  setting) or **Part of the idea**. Each answer is written into the idea's file at once (its plate's `role`, see
  [parts.md](../reference/parts.md#bench-ideas-on-a-robot)), so it isn't asked again. **Open in the Robot tab** opens the robot
  with the Add dialog filled in for the idea: pick where it attaches and press OK. The button is off, saying why,
  for an idea with problems or one tried with a piece that isn't a ball ([#240](https://github.com/Altainia/scrimmage/issues/240)).
- **Compare**: tick two or more ideas, press **Compare** and they run side by side with the same game piece (the first ticked idea's), each fed its own way: one picture and a table on the stage (`compare-results/<date>-<time>/`). [Kept runs](#keeping-a-run) can be ticked too: their stored numbers join the table and their kept pictures join the picture, marked **kept**, and aren't run again. The dialog opens with the last comparison's ideas and kept runs and the idea on stage already ticked, so comparing again after a tweak is one click.
- **Gallery**: writes `gallery.html` for the folder and opens it in a new window: every idea with its author,
  picture and numbers. It also works emailed, with no server.

Jobs run one at a time. While another one is running, the new one waits ("Waiting: the agent is running ...").

## With an agent

Connect Claude Code as in [the install, step 5](../getting-started/install.md#5-optional-connect-claude-code), open
the idea session on the page, and tell the agent to use that folder (give it the absolute path: `pwd` in that folder
prints it). Put the browser on the projector and the agent's terminal beside it.

- When the agent writes or changes a bench file, the idea appears or updates on the page, and the line under the
  name says who did it.
- When the agent runs the idea (`bench_run`), a banner shows while it runs, then the picture and headlines appear.
- The agent can pin the numbers the room is talking about (`bench_focus`): they float to the top of **Change it**.
  Say "pin the squeeze on the screen".
- You and the agent can both edit; the page and the agent take turns on runs, one at a time.

The room sees what the agent sees.

## Where things are saved

- Your ideas are the `.toml` files in the folder, exactly as the page or the agent wrote them. Open them in any text
  editor; the page picks up your changes.
- Results go beside each file: `<idea>-results/` (summary, CSVs, pictures), `<idea>-sweep/`, `compare-results/`, and
  `gallery.html`. A rerun overwrites its folder, except the page's sweeps and comparisons: each gets a dated folder of
  its own inside `<idea>-sweep/` or `compare-results/`, and only the newest 10 there are kept (older dated folders
  are deleted; anything else in the folder is left alone). Remove and Redo delete a dated folder too. A sweep or comparison the agent or a terminal writes again
  into the same folder replaces its card, since its old numbers are gone. [Kept runs](#keeping-a-run) are in
  `<idea>-kept/`, a dated folder each, with no limit.
- A hidden `.scrimmage-bench/` folder in the session folder holds what the page, the agent and the command line share: a
  log of runs, the pinned numbers and who is running now. It is safe to delete when nothing is running; you only lose
  the "latest run" history on the page. Don't put it in git (add `.scrimmage-bench/` to `.gitignore`).

## Troubleshooting

- **The page says "Not connected".** Scrimmage stopped (its window was closed, say). Start it again.
- **No picture, "not run".** The idea hasn't been run yet. Press **Run**.
- **The 3D view says WebGL isn't available.** The list and inspector still work. Reload, or turn on hardware
  acceleration in the browser.
- **Run does nothing and says "Waiting".** Someone else (the agent, or a `scrimmage bench` command) holds the run. It
  goes when they finish. If nothing is running, check for a stuck `scrimmage bench` command in a terminal.
- **Run is refused.** An idea with errors can't run. **Problems** lists the first problem in each part with its
  number. Fix them and run again.
- **A change was refused.** The message under the field says why. Nothing was written.
- **Can't open another file: "a run is in progress".** Wait for the job to finish.
- Anything else: copy the message to the mentor who runs scrimmage.

## From the command line

`scrimmage edit examples/bench` opens a folder of ideas as the session, and `scrimmage edit
examples/bench/bounce_bar.toml` opens one bench file (its folder becomes the session). `--no-browser` only prints the
link, for a computer you reach over SSH (see [the assembler](assembler.md#from-the-command-line)). The link carries a
token and changes every time; a page that says "This page needs the link ... (it carries a #token=...)" lost it.
`scrimmage bench check <file>` lists every problem in a file at once.
