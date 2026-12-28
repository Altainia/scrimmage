# The Bench tab

The Bench tab is a page in your browser for trying mechanism ideas. You (or the room) see the newest idea, its
numbers and its picture, change a number and press **Run**. An AI agent can work on the same ideas at the same time,
and anything it does shows up on the page within a second or so. It is the same bench as `scrimmage bench`, and it
reads and writes the same plain-text bench files ([the bench guide](bench.md) has the file format).

![The Bench tab after a run: the idea, its picture and headline, the Change it panel and the other ideas](img/bench-tab.png)

Contents: [Starting it](#starting-it), [With nothing open](#with-nothing-open), [The stage](#the-stage),
[Change it](#change-it), [Edit shape](#edit-shape), [Other ideas and session tools](#other-ideas-and-session-tools),
[With an agent](#with-an-agent), [Where things are saved](#where-things-are-saved), [Troubleshooting](#troubleshooting).

> **Every result says `UNCALIBRATED`.** The ball and tread numbers are estimates until someone measures them. Compare
> ideas with each other; don't read the numbers as exact.

## Starting it

In the `scrimmage` folder, with the venv active:

```bash
scrimmage edit
```

A browser tab opens with nothing open yet (see below). To go straight to an idea, give it a folder of ideas or one bench file (the
folder holding that file becomes the session):

```bash
scrimmage edit examples/bench
scrimmage edit examples/bench/bounce_bar.toml
```

The command prints a link and keeps running; press Ctrl+C in the terminal to stop it. Use `--no-browser` to only print
the link. It needs `pip install -e .`, no extras. (`scrimmage edit` also edits robots and scenarios; see
[the assembler](assembler.md).)

Keep your own ideas in their own folder rather than `examples/bench`, because every run writes its results
folder beside the bench file.

## With nothing open

`scrimmage edit` with no file shows **Pick where to start**: a card for each group of tabs (Bench; Part, Setup and
Test; Robot and Drive; Measure) and the files you opened lately. A card's button opens that group's chooser, the same
one its tab opens: that kind's files (opened lately first, then those in the folder), and **New…**. **New idea
session…** asks for a folder name and makes the folder.

From any page, the **Bench** tab opens the chooser of idea sessions, and **Open ▾** in the top bar lists what you
opened lately, with **Browse…** to click through folders: back to last week's shooter ideas while you work on intakes
in one click. Opening something else replaces what is open; it is refused while a run or a driving session is going,
and says so.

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
- **Run** (run this idea now) and **Edit shape**.

A banner says when someone else is running (the agent, or `scrimmage bench run` in a terminal): "agent is running
bounce bar". A run that fails shows "The run failed" and the reason. If the simulation's own energy check fails, the
page says the simulation went wrong, not your design; tell the person who runs scrimmage.

If an idea has never been run, the stage says so and shows no picture: press **Run**.

**A sweep or a comparison** (from this page, the agent or a terminal) takes the stage when it finishes: a table of its
numbers (one row per value or per idea), its `UNCALIBRATED` line and its chart (a sweep's exit speed against the
number swept, or a comparison's side views side by side). It stays there until the next edit or run of any idea. Each
idea keeps its own last run: click an idea in the strip to see it, and the card named **The comparison** (or **The sweep**,
with a small copy of its chart) in the strip to bring the result back. The table's headings wrap so every column fits.

## Change it

The panel on the right is for the numbers being talked about.

- **The talked-about numbers** (when there are some) are at the top, each with a plain-words help line and its unit.
  Change a number and press Enter, or click away: it is written into the bench file at once (comments and layout
  stay as they were), and that number moves to the top of the panel. Choices (a material, a shaft) are lists.
- **Show all** lists every number of every shape in the idea, grouped by shape. The box above them finds a number: type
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
  An inlet is drawn as the room a piece takes there: its box (often only 1 mm, a spawn point) grown by the piece,
  with its own box solid inside (drawn at least 4 mm a side).
- **Middle: the 3D view.** Drag to turn it, right-drag to move, scroll to zoom. Hover a shape to see what it is;
  click it to select it. **Frame** fits everything; **Zoom to selected** fits the selected shape.
- **Handles** on the selected shape, in the axis colors (x red, y green, z blue): drag an **arrow** to move it, a
  **square** on a face to resize that side only (the far side stays put), a **ring** to turn it. A plate's ring
  changes one of its turns (rot_deg x, y or z); a wheel's rim square sets its diameter and its side squares its width;
  a bar's end squares set its length. **Ctrl+drag** (⌘ on a Mac) a face of the selected shape resizes that face, and
  **Shift+drag** a face moves the shape along that face's axis; anywhere else Ctrl or Shift+drag pans. A label beside
  the pointer shows the new value; drags land on the same steps as **-** and **+** (10 mm or half an inch, 5°) and
  never make a size 0 or less. Letting go saves it as one change (one **Undo**); **Esc** during a drag cancels it.
  A wheel that shares its shaft with another moves only along the shaft, and doesn't turn; select the shaft (its rod)
  to move or turn the whole line of wheels. A shaft a CAD part's motor slot also drives keeps that line: its wheels
  and its rod move only along the shaft (the rod doesn't carry the CAD part), and the CAD part moves only along the
  line, or has no handles when its slots drive shafts on different lines. Hidden shapes and parts from an included
  file have no handles.
- **Right: the inspector** for the selected entry. Every number has its help text and unit, and a **-** and **+**
  box to nudge it (10 mm, 5° or half an inch at a time). Moving a bar given by its two ends moves both ends. A
  number you type is saved on Enter. A change the bench can't take (a size of 0, a plate tipped into an inlet's
  room) is refused under the number you changed, and the box keeps it: **-** and **+** step from what the box shows,
  so a step back undoes a refused step, and **+** from a refused size of 0 or less goes to the first size that
  works. **-** is off where a step down would make a size 0 or less. A refused number goes when the file changes
  it outside (the agent's edit), so a step never writes over that change.
- **Add** buttons: Wheel, Plate, Bar, Hood (curve), Inlet, Outlet, CAD part and Shaft. The new entry is selected, ready
  to change. **CAD part** asks for a part folder exported from FreeCAD, or the path of an STL or OBJ mesh and its
  units.
- **Rename** changes an entry's name everywhere the file mentions it. **Delete** removes it; it refuses while
  something still uses it (a shaft with wheels on it) and says what.
- **Undo** and **Redo** work here as on the stage.

While the editor is open, the idea stays put even if the agent works on another one.

## Other ideas and session tools

Under the stage is a strip with every idea in the folder, newest first: a small picture, its name, how its last run
went ("3 of 3 out, 16.0 ft/s") and who it is from. The idea on stage has a blue border. Click one to look at it (the
page puts the newest idea back on stage when it changes). A red dot means the file has a problem.

The buttons above the strip:

- **New idea**: a name, who it is from, what it is, and what to start from, then **Make it**. It starts as **a copy of**
  the idea on stage unless you pick another: a copy of any idea in the folder (its tweaks and comments kept, the
  original untouched), one of the examples, or **Blank**. It is written into the folder and goes on stage. A
  **Blank** idea has only a game piece in it, so it opens in **Edit shape** instead: add its shapes, an inlet where the
  pieces come in and an outlet where they should go. Until it has something in it, it shows as empty (no red dot):
  the stage says what to add, and Run and Sweep are off. After the first shape, a hint on the stage and under
  **Add** says what is still missing (an inlet, an outlet); Run comes on once something comes in.
- **Sweep**: try one number at several values and see exit speed against it. Pick the number (the talked-about ones
  are listed first), from, to and how many steps. The bench file is not changed. The chart goes on stage and the
  results in `<idea>-sweep/`.
- **Fit for a robot…**: run the idea at several wheel speeds (rps, as the idea's `target_rps` is written) and make
  the table a robot's shooter can shoot from (see [Fit for a robot](bench.md#fit-for-a-robot)). Pick the shaft the
  robot's shooter motor drives (asked only when several have a speed), from, to and how many speeds, and how many
  balls at each (empty: the idea's own). Tick **The hood moves on the robot** to pick the hood's curve and a range of
  exit angles too. **Run the fit** queues it; when it is done the dialog shows exit speed against wheel speed (one
  line per hood angle, hollow circles where few balls got out), the file (`<idea>.fit.toml` in the folder) and the
  line for the robot config's `[shooter]`, with **Copy**. The path in that line is from the session folder: make it
  the path from your robot config. The button is off, saying why, for an idea that doesn't shoot a ball out of an
  outlet.
- **Put on a robot…**: put the idea on a robot. Pick the robot config (the ones in the session folder and the
  folder above it are listed; with none, **Open or make a robot…** opens the Robot tab's chooser). Then say what the plates the robot
  can't guess are on the robot: the one the balls drop onto, and one whose surface moves. **The floor** (left off:
  the carpet replaces it), **A belt** (pick the shaft that runs it and type its pulley diameter, in the Units
  setting) or **Part of the idea**. Each answer is written into the idea's file at once (its plate's `role`, see
  [parts.md](parts.md#bench-ideas-on-a-robot)), so it isn't asked again. **Open in the Robot tab** opens the robot
  with the Add dialog filled in for the idea: pick where it attaches and press OK. The button is off, saying why,
  for an idea with problems or one tried with a piece that isn't a ball.
- **Compare**: tick two or more ideas, press **Compare** and they run side by side with the same game piece (the first ticked idea's), each fed its own way: one picture and a table on the stage (`compare-results/`). The dialog opens with the last comparison's ideas and the idea on stage already ticked, so comparing again after a tweak is one click.
- **Gallery**: writes `gallery.html` for the folder and opens it in a new window: every idea with its author,
  picture and numbers. It also works emailed, with no server.

Jobs run one at a time. While another one is running, the new one waits ("Waiting: the agent is running ...").

## With an agent

Connect Claude Code as in [the install, step 5](getting-started/install.md#5-optional-connect-claude-code), start
`scrimmage edit` on a folder in one terminal window, and tell the agent to use that folder (give it the absolute path:
`pwd` in that folder prints it). Put the browser on the projector and the agent's terminal beside it.

- When the agent writes or changes a bench file, the idea appears or updates on the page, and the line under the
  name says who did it.
- When the agent runs the idea (`bench_run`), a banner shows while it runs, then the picture and headlines appear.
- The agent can pin the numbers the room is talking about (`bench_focus`): they float to the top of **Change it**.
  Say "pin the squeeze on the screen".
- You and the agent can both edit; the page and the agent take turns on runs, one at a time.

Nobody has to ask the agent to open pictures any more. The room sees what the agent sees.

## Where things are saved

- Your ideas are the `.toml` files in the folder, exactly as the page or the agent wrote them. Open them in any text
  editor; the page picks up your changes.
- Results go beside each file: `<idea>-results/` (summary, CSVs, pictures), `<idea>-sweep/`, `compare-results/`, and
  `gallery.html`. A rerun overwrites its folder.
- A hidden `.scrimmage-bench/` folder in the session folder holds what the page, the agent and the command line share: a
  log of runs, the pinned numbers and who is running now. It is safe to delete when nothing is running; you only lose
  the "latest run" history on the page. Don't put it in git (add `.scrimmage-bench/` to `.gitignore`).

## Troubleshooting

- **The page says "Not connected".** The command stopped. Start `scrimmage edit` again and open the new link.
- **"This page needs the link ... (it carries a #token=...)".** Use the link the command printed, which changes every
  time.
- **No picture, "not run".** The idea hasn't been run yet. Press **Run**.
- **The 3D view says WebGL isn't available.** The list and inspector still work. Reload, or turn on hardware
  acceleration in the browser.
- **Run does nothing and says "Waiting".** Someone else (the agent, or `scrimmage bench run`) holds the run. It goes
  when they finish. If nothing is running, check for a stuck `scrimmage bench` command in another terminal.
- **Run is refused.** An idea with errors can't run. **Problems** lists each one with its
  number; or run `scrimmage bench check <file>` to see them all.
- **A change was refused.** The message under the field says why. Nothing was written.
- **Can't open another file: "a run is in progress".** Wait for the job to finish.
- Anything else: copy the message to the mentor who runs scrimmage.
