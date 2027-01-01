# Try a mechanism idea

For students, CAD designers and mentors who want to see whether a mechanism idea works before anyone builds it:
two wheels that squeeze a ball, a hood, a bar that bounces pieces up. No robot code and no programming.

[← All guides](README.md) · Needs: [the install](install.md) (from the source code: the first line of step 3, `pip install -e .`)

Each idea is a short text file (a "bench file"). The Bench tab makes it, changes it and runs it.
Scrimmage feeds game pieces into the idea and draws where every piece went, with a few plain-word results such as
"3 of 3 left through `goal` at 24.3 ft/s, 6° down". (Numbers are in the **Units** setting, Imperial unless you pick
Metric in **Settings**: see [settings](../guide/settings.md).)

> **Every result says `UNCALIBRATED`.** The numbers for the ball and the wheel treads are estimates until someone
> measures the real ones. Use the results to compare ideas with each other ("the round hood shoots higher than the
> flared one"), not as exact predictions.

## Your first five minutes

**1. Make a folder for your ideas.** Open Scrimmage (on Windows, **Scrimmage** in the Start menu; from the source
code, `scrimmage edit` as in [the install](install.md#4-start-scrimmage-and-check-that-it-works)). On the start page,
press **An idea session…** on the **Bench** card, then **New idea session…**. Type `my-ideas` as the **Folder name**
and press **Create**. The Bench tab opens and says "No ideas yet".

Keeping your ideas in their own folder means they never get mixed up with the examples. The form shows the **Folder**
it goes in (at first the folder Scrimmage started in: `Documents\Scrimmage` with the Windows installer, the `scrimmage`
folder from the source code). To keep your ideas somewhere else, press **Change…** and pick it.

**2. Start from an example.** Press **New idea** at the bottom. Type a **Name of the idea** such as `slower hood`,
your name under **Whose idea?** (say `Ava`), choose `the hooded example` under **Start from**, and press **Make it**.
Scrimmage copies the hooded shooter into `my-ideas/slower_hood.toml` with your name on it.

**3. Run it.** Press the blue **Run** button. In a few seconds you'll see the side picture of the shooter with the
path of every ball, and big result lines such as `10 of 10 left through shot at 28.8 ft/s ± 0.0, 53° up`. A yellow
`UNCALIBRATED` line says the numbers are estimates. **Pass GIF** under the picture plays one ball going through.

**4. Change one number.** Press **Show all** in the **Change it** panel on the right, find the group headed
**shaft shooter** and its `target_rps` (the wheel's speed in turns per second; it says `66.7`). Type `33.3`
(2000 rpm) and press Enter. The number is written into `my-ideas/slower_hood.toml`.

**5. Run again.** Press **Run**. The balls now leave at about 16 ft/s instead of 28.8. That is the whole loop: change,
run, look. The numbers you change float to the top of the panel, so the next change is one click away.

**6. Move something.** Press **Edit shape**. You see the shooter in 3D. Click the hood to select it, and use the **-**
and **+** boxes beside a number in the right-hand panel to nudge it, or drag the arrows on the hood in the picture.
The **?** beside a number says what it means. **Back to the stage** returns. Run again to see what it did. (**Undo** at
the top right takes back your last edit.)

**7. Put the ideas side by side.** Press **New idea** again, name it `hooded`, choose `the hooded example` under
**Start from** and press **Make it**: now you have two ideas. Press **Compare**, tick both and press **Compare** in
the box: one picture and table with the ideas side by side. **Gallery** makes one page with every idea, who it's
from, its picture and its numbers, and opens it in a new browser tab; it can be emailed. These are saved in
`my-ideas`.

More about every part of the page is in [the Bench tab guide](../guide/bench-tab.md). Every Bench tab button is also a
command, for scripts and computers with no browser: see [the bench guide](../reference/bench.md).

## Reading the results

| A result line like | Means |
|---|---|
| `3 of 3 left through goal at 24.3 ft/s ± 0.7, 35° up` | Where the pieces went, how fast, and at what angle (0° is straight ahead). The `± 0.7` is how much they varied. |
| `the kicker takes the hardest hits: up to 50 lbf` | The part that gets hit hardest. Worth making strong in CAD. |
| `the top shaft drops 14% and recovers in 0.05 s` | How much each piece slows the wheels. A big drop means the next piece goes out slower: try a flywheel. |
| `2 of 3 jammed` | Pieces stopped inside. The picture shows where. |

Each run also writes a folder next to the idea, such as `my-ideas/slower_hood-results`, with `summary.txt` (every
result line, plus tables) and CSV files that open in a spreadsheet.

## In the room at kickoff: ideas voiced to an agent

This is how the bench is meant to be used the week after kickoff. Every student gets to see their idea run, not just
the ones who can draw it.

**Set up once** (a mentor's laptop on the projector). This needs Claude Code connected: with the Windows installer,
as in [Connecting Claude Code](install.md#connecting-claude-code); with the source-code install, its agent line
(`pip install -e ".[mcp]"`) and [the install's step 5](install.md#5-optional-connect-claude-code).

1. Open Scrimmage: **Scrimmage** from the Start menu with the Windows installer, or `scrimmage edit` in the
   `scrimmage` folder. On the start page, press **An idea session…**, then **New idea session…**, type `kickoff` as
   the **Folder name** and press **Create**. The folder is made in the folder Scrimmage started in
   (`Documents\Scrimmage` with the installer).
2. Put the browser tab on the projector.
3. Start Claude Code in that same folder, in a second terminal beside it: with the installer, open
   **Scrimmage terminal** from the Start menu and type `claude`.

Nobody has to ask the agent to open pictures: whatever the agent writes or runs shows up on the page by itself.

**For each idea:**

1. A student describes the idea out loud. The mentor says it to the agent, with the student's name, for example:
   *"Ava's idea: two 4 inch wheels, one above the other, squeeze the ball and fire it straight out. Make a bench file
   for it in kickoff/ and run it."* (If the agent starts somewhere else, give it the folder's full path.)
2. The agent writes the file, checks it and runs it. The idea appears on the page's stage, then its picture and the
   result lines, large enough to read from the back of the room. The line under the name says who did it.
3. The room reacts: "tighter squeeze", "move the bar up", "what if the hood went further round?". The mentor passes it
   on, and the agent edits and reruns; the page follows. The agent can pin the number being discussed on the page
   ("pin the squeeze on the screen"). A question like "which gap is best?" is a sweep: *"Sweep the squeeze from 0.15
   to 0.3 of the ball's diameter."* Or a student at the keyboard changes a number in the **Change it** panel and
   presses **Run**; the page and the agent take turns.
4. At the end, press **Gallery** on the page, or say *"Make the gallery for kickoff."* It is one page of every
   idea: put it on the projector, or send it to the team.

The idea files are only on the mentor's laptop. Afterwards, copy the `kickoff` folder to the students (a USB stick, a
shared drive, or email the folder zipped). A student opens it in Scrimmage with **Open ▾** › **Browse…**: go to the
folder and press **Open as idea session** beside it. Then they can rerun and tweak any of the ideas.

## Next steps

- **The page in detail:** [the Bench tab guide](../guide/bench-tab.md) covers the stage, the Change it panel, the 3D editor
  and working with an agent.
- **The full bench guide:** [docs/reference/bench.md](../reference/bench.md) has every shape you can use (wheels, plates, bars, rollers,
  curved hoods, your own CAD parts), how to write a bench file from scratch, sweeps, and how accurate it is.
- **More examples:** **New idea**'s **Start from** list has the examples in `examples/bench`: a toy-car pinch, a bounce bar, a curved
  ramp, the hooded shooter, the range robot's FUEL shooter and two soft NOTE ideas (a pinch shooter and a floor
  intake). Three more hood shapes are listed under **Hood shapes**: to compare them, make three ideas with **New idea**, one
  each from `the round example`, `the flared example` and `the long wrap example`, then press **Compare** and tick them.
- **Your CAD:** a part folder exported from FreeCAD, or STL/OBJ meshes, can go straight into a bench file. See
  [CAD in the bench guide](../reference/bench.md#cad).
- **A shooter only:** the launcher model is a more detailed model of a hooded ball shooter, including the flight
  to the goal. See [the launcher model](../command-line/launcher.md).
- **A disc shooter:** the disc model is a wheel-and-fence Frisbee shooter and the disc's flight to a slot goal
  (2013-style). See [the disc launcher](../command-line/disc.md).
- These two models run only from a terminal; the app can't run them
  ([#173](https://github.com/Altainia/scrimmage/issues/173)). The Bench tab doesn't replay a run in 3D either
  ([#189](https://github.com/Altainia/scrimmage/issues/189)): use the picture and **Pass GIF**.

## If something goes wrong

- **The error names a key or a value**: fix a value in the **Change it** panel. A misspelled key
  (`unknown key 'diamter'`, say) comes from editing the file by hand: fix that line in a text editor.
  The message lists the allowed words. The **Problems** list at the foot of the panel shows the first problem in each
  part of the idea (one per entry: a wheel, a bar, the piece), without running it.
- **Changing the wheel speed changes nothing.** The ball is still slipping on the wheels when it leaves (a result
  line says so: "the balls are still slipping on the wheels when they leave"), and in the model a slipping ball gets the
  same push at any speed. More grip changes it: more squeeze, wider or more
  wheels, or a hood that keeps it against the wheel for longer. This is also the least certain part of the model, so
  treat the number with care.
- **A rerun replaced my pictures.** Each run overwrites that idea's results folder. To keep a run, press
  [**Keep this run…**](../guide/bench-tab.md#keeping-a-run) on the stage before the next one: it stays in the list on
  the idea's card.
- **The page says "Not connected", or a button does nothing.** Scrimmage stopped. Open it again (the Start menu's
  **Scrimmage**, or `scrimmage edit` from the source code) and use the new tab. More in
  [the Bench tab guide](../guide/bench-tab.md#troubleshooting).
- **Pieces fall through, fly off or jam where they shouldn't:** see
  [Troubleshooting in the bench guide](../reference/bench.md#troubleshooting).
