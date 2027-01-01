# Bring your CAD in

For CAD students and mentors who want to turn a robot or mechanism from their CAD program into something Scrimmage can
use: weights, a center of gravity, and joints that turn or slide. No programming.

[← All guides](README.md) · Needs: [the install](install.md)

**Inventor?** Start with the button. The Windows installer adds it when you tick **Inventor add-in** (it is offered
when Inventor 2025 or newer is installed). Restart Inventor, open your assembly and press **Send to Scrimmage** on the
Assemble tab ([the Inventor add-in](../guide/inventor.md)). The Part tab opens with every part and its Inventor
material already in it, so skip steps 2 and 3 below and start at step 4. Sending again after a CAD change is the same
button. (From the source code, the add-in is installed from a terminal with `scrimmage inventor install`.)

## Your first ten minutes

**1. Add the CAD reader.** The Windows installer already has it: skip to step 2. From the source code, add the two
small libraries that read CAD files, in the `scrimmage` folder with the venv on:

```bash
pip install -e ".[cad]"
```

Without them, the page tells you the exact command to run.

**2. Save your CAD as a STEP file.** (Inventor: use the button above instead.) In most CAD programs it is under
Export or **Save Copy As**: choose **STEP**. (A folder of STL files also works.) To try it first without your own
file, use the climber that ships with Scrimmage, `examples/blocks/ladder_climber/climber.step`.

**3. Open it.** Open Scrimmage (on Windows, **Scrimmage** in the Start menu; from the source code, `scrimmage edit` as
in [the install](install.md#4-start-scrimmage-and-check-that-it-works)). Press **Open ▾** at the top right, then
**New part from CAD…**.

- **Your own STEP file:** press **Use a file where it is…**, go to the file and click it. The parts are made in a
  `parts` folder next to it, and **Import again** later reads the file from there.
- **The climber, to try it:** press **Choose a file to copy in…** and pick `examples/blocks/ladder_climber/climber.step`.
  Scrimmage copies it into a `parts` folder in the folder it started in. (The climber's own folder already holds a
  finished part, so **Use a file where it is…** on it would open that one instead of a fresh start.)

The page opens on the **Part** tab. On the left are the **bodies** (pieces that move together) with their pieces,
in the middle the 3D view, on the right the Inspector.

**4. Say which way is up.** A box called **Where's the robot?** sits over the 3D view. If the robot lies on its side,
press **Y is up** (Inventor saves with Y up) or **Z is up**. Press **Turn front 90°** until the red arrow points to the
front of the robot. Then press **Looks right**. (If this file is only a mechanism and not a whole robot, press **This
isn't a whole robot**.)

**5. Pick the materials.** Click a piece in the 3D view (Shift-click to add more) and pick its **Material** in the
Inspector. Under **Still needed** on the left, items marked **To do** are the pieces Scrimmage still counts as
aluminum. The bottom bar shows the total weight; it updates as you go.

**6. Make something turn.** Click a body that should swing, such as the arm. In **How it moves** pick **Turns**, press
**Pick the axis**, and click the hole or round face the arm turns about. A slider named **Try it** appears: drag it
and the arm swings in the picture. If it swings the wrong way, pick the axis again. (A hinge is not saved until its
axis is picked, so you never get a guessed one.)

**7. Check the list.** Work down **Still needed** until it says "Nothing left to do." Every change is saved at once;
there is no Save button.

You should see: **Parts up to date** in the bottom bar. The `parts` folder holds the import (such as
`climber.import.toml`) and one folder for each part it made.

## Put the parts in a robot

Open your robot file (**Open ▾** › **Browse…**), press **Import CAD…** under the parts library, pick your STEP file,
do the steps above, and press **Back to the robot**. The new parts are in the library. Press **Add**: the part
goes where the CAD has it, and the bottom bar shows the robot's center of gravity (**CG**).

## Changed the CAD?

Export it again over the same file. Open the import (**Open ▾** › **Browse…**, then the `.import.toml` file in the
`parts` folder) and press **Import again** in the bottom bar. Your materials, joints and motors stay. (For a file that
was copied in, **Import again** asks you to pick the new export.)

More in [the Part tab](../guide/part-tab.md).
