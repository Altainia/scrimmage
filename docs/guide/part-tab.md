# The Part tab

The Part tab turns a CAD export (a STEP file, or STL/OBJ files) into [part folders](../reference/parts.md) you can put in a robot,
without leaving the browser. You say which pieces move together, what they are made of, and which ones turn or slide.
Scrimmage works out the weights and the center of gravity (CG) and writes the files. It is the same page as the
[assembler](assembler.md), with the same habits: every change is saved at once, there is no Save
button, and Undo steps back.

![The Part tab on a crank climber: its bodies and checklist, the 3D view, and the crank's inspector](../img/part-tab.png)

Contents: [Install](#install), [Starting it](#starting-it), [The three columns](#the-three-columns),
[Where's the robot?](#wheres-the-robot), [Bodies](#bodies), [Materials and weight](#materials-and-weight),
[Joints](#joints), [Motors and sensors](#motors-and-sensors), [Mounts](#mounts), [Touching things](#touching-things),
[The checklist](#the-checklist), [Importing again](#importing-again), [Parts made by a CAD plugin](#parts-made-by-a-cad-plugin),
[Using the parts in a robot](#using-the-parts-in-a-robot), [Testing the part](#testing-the-part), [Troubleshooting](#troubleshooting),
[From the command line](#from-the-command-line).

## Install

The Windows installer includes everything the Part tab needs to read CAD files. From the source code, install the
`cad` extra (it adds `cascadio`, which reads STEP, and `trimesh`, which reads STL and OBJ): in the `scrimmage` folder,
with the venv on, run `pip install -e ".[cad]"`. Without it the tab opens but says
`Reading CAD files needs the cad extra: pip install "scrimmage[cad]"`.

## Starting it

**From Inventor** (2025 or newer), use the add-in instead of a STEP file: open the assembly and press **Send to
Scrimmage** ([inventor.md](inventor.md)). It writes `<assembly>.scrimmage-inventor\` beside the assembly and opens this
tab on it, with Inventor's part names, materials, typed-in masses and Y up already filled in. Its import file goes in
the `parts` folder of this computer's CAD team folder when one is set, else in `parts\` beside the assembly. To open
one again later, press **Open ▾**, then **Browse…**, and press **Open part** beside the `.scrimmage-inventor` folder.

**From other CAD programs,** save a copy of your robot (or one mechanism) as a **STEP** file (`.stp` or `.step`)
from an assembly; each part in the assembly becomes a piece. Then press **Open ▾**, then **New part from CAD…** (or
**A part…** on **Pick where to start**, or the **Part** tab's chooser, then **New part from CAD…**). Pick the file
with **Use a file where it is…**, drop one on the page, or press **Choose a file to copy in…**. For a folder of STL
files, pick the folder with **Use a file where it is…** and
press **Use its STL files** (one piece per file), or drop (or choose) all the STL files at once: they make one part
together, the same as the folder. Drop one STEP file at a time, and don't mix a STEP file with STL files. In the
Robot tab, **Import CAD…** in the parts library does the same for the robot you have open, and its parts go in
`parts/` next to that robot config.

To open a part again later, press **Open ▾**, then **Browse…**: pick its import file (`parts/my_robot.import.toml`),
its CAD file, or press **Open part** beside its part folder.

The first time, Scrimmage reads the file, guesses the bodies, and writes `<name>.import.toml` into the `parts/` folder
next to your robot config (or next to the CAD file). That file holds every choice you make, so the CAD file itself is
never changed. A file you drop on the page or choose with **Choose a file to copy in…** is copied next to it, in
`<name>.source/` (several STL files go in `<name>.source/meshes/`); a file you pick with **Use a file where it is…** is used where it is.

One import can make several parts. A climber with a base and a swinging arm can be two parts, each in its own folder
under `parts/`. See [Bodies](#bodies).

## The three columns

- **Left: Bodies (pieces that move together) and Still needed.** The tree shows each body with its pieces under it.
  Drag a piece onto another body to move it there. Bolts, nuts and other hardware are folded into the body they belong
  to and show as "+N hardware". **New body from selection** and **Leave out** act on the pieces you selected (Shift-click
  adds more). Below the tree is the [checklist](#the-checklist).
- **Middle: the 3D view.** Drag to turn, right-drag (or Shift-drag) to pan, scroll to zoom. All three work about the
  point under the pointer, so put the pointer on what you want to look at. **Fit to view** fits the part in the
  window. **Show left out** draws the pieces you left out, faintly. Click a piece to select it; click it again to
  select its body, and a third time for the piece again. Hovering lights up what a click there would select, and its
  row in the list; hovering a body or a piece in the list lights it up in the view. To reach a piece hidden behind or
  inside others, hide what's in the way: the eye on a row in the list hides that piece or body (hover the row to see
  it), **Hide** hides the selection, and **Show all** brings them all back. Hiding only changes the view: the pieces
  stay in the part, and the page remembers what you hid until you close the tab. Before you have checked
  the robot frame, the [Where's the robot?](#wheres-the-robot) step sits over the view.
- **Right: the Inspector.** It shows what you can change for the selected piece or body: material, weight, joint,
  motor, mounts and so on.

The bottom bar shows whether your changes are saved, **Parts up to date** (or **Updating parts…** while the part
folders are rebuilt in the background), the weight, and **Import again**. You can keep working while it rebuilds.

## Where's the robot?

Every CAD program picks its own idea of "up". Inventor's default is Y up, many others use Z up. Scrimmage needs to know
which way is up and which way is the front, so the robot stands on the floor and drives forward. Until you say it is
right, a **Where's the robot?** box stays over the 3D view. It shows a floor grid and a red arrow for the front.

- **Which way is up.** Press **Y is up** (Inventor saves this way) or **Z is up**. If the robot lies on its side, try the
  other one.
- **Turn front 90°** turns the front a quarter turn, seen from above. Keep pressing it until the red arrow points where
  the front of your robot is.
- **Click the floor** lets you click a flat face the robot stands on, such as the bottom of a wheel. **Click the
  frame's center** lets you click the middle of the robot, seen from above. Both are optional. Without them the floor
  is the bottom of the robot and the center is the middle of its bounding box.

When it looks right, press **Looks right**. If the file is a mechanism and not a whole robot (an arm or a climber on its
own), press **This isn't a whole robot** and the CAD file's own axes are used as they are.

The box stays open until you press one of those two buttons. Changing the frame later (in the Inspector, **Robot
frame**, **Check up and front**) opens it again, because a new frame needs a new look. If it says "This is a guess:
most CAD programs use +z up, but Inventor uses +y up", it is waiting for you.

## Bodies

A **body** is a group of pieces that move together. A wheel and its hub are one body. A frame with its bolts is one
body. Scrimmage starts by guessing: sub-assemblies in the STEP file become bodies, and bolts, nuts and washers fold
into the body they sit in. A hardware piece is never left out by itself; only you can leave a piece out.

- **Move a piece:** drag it from the list onto another body, or select it and pick a body in **In body**.
- **Make a new body:** select pieces and press **New body from selection**.
- **Leave out:** select pieces and press **Leave out** (**Put back** brings them back). Left-out pieces weigh nothing
  and are not drawn, unless you turn on **Show left out**.
- **Its own part:** in the Inspector, a body can be **Its own part**, so it is placed on the robot by itself. Every
  import makes at least one part. The **Part name** is its folder name in `parts/`. The other choice, **It hangs on**,
  makes a body move with another body instead.

## Materials and weight

Click a piece (Shift-click for several) and pick its **Material**: aluminum 6061, steel, polycarbonate, HDPE, plywood,
carbon fiber, nylon, PLA or PETG. For 3D printed ones, set **Infill (percent)**; empty means 40%. **Something else**
lets you type a density, in g/cm³ or lb/in³ as the [Units setting](settings.md) says (aluminum is 2.7 g/cm³ or
0.0975 lb/in³, steel 7.85 g/cm³ or 0.2836 lb/in³).

A piece with no material chosen yet is built as aluminum and listed on the [checklist](#the-checklist) until you pick
one. Picking aluminum on purpose settles it.

Weight comes from the shape of each piece times its density. If you know the real weight, type it: in the Inspector,
**Weight** on a piece or on a body wins over the material. Empty the box to go back to the material. The Inspector
shows the part's weight and center of gravity ("Weight 12.4 kg · center of gravity ..."), and the bottom bar shows the
total.

Open shapes (a sheet-metal export that is a surface, with no inside) have no volume. They show up on the checklist
as "no volume": type a weight for them or leave them out. A body that ends up with no weight at all is built with a
0.001 kg placeholder and a checklist item, so the part still loads.

## Joints

A new body is **No (welded)**: it moves only when the body it hangs on moves. In the Inspector, **How it moves**
(the **Moves** choice) has **Turns** (a hinge, like an arm or a wheel) and **Slides** (like an elevator). Then give
it an axis:

- **Pick the axis** then click, in the 3D view, a hole or a round face (a bearing or a shaft) for something that turns,
  or a flat face that faces the way it slides. A hex bore (like a 1/2" hex shaft hole) works too: click one of its
  flat walls.
- Or, for something that turns, click a pin or a shaft in the list while the axis is being picked. Its center line
  becomes the axis, even when the pin is hidden inside what it holds.
- Or **Snap to** the robot's X, Y or Z. A snapped turn goes through the body's center of gravity at first. If that is
  not where it turns, type the **Pivot point** (x forward, y left, z up, in inches or millimeters as the Units setting says, as the
  Inspector shows points).

**A turns or slides joint is not saved until its axis is picked or snapped.** Until then the Inspector says "Not saved
yet", and Esc cancels. This is so Scrimmage never guesses an axis for you.

**More: range, spring, damping, friction** has the range (in degrees for a turn, inches or millimeters for a slide, measured from
where the CAD shows the part), a spring and its rest position, damping, and friction. Leave the range empty for no
limit. If you type one end of a range, type the other end too.

Once the joint has a range, **Stops** says how hard its ends are:

- **Normal** is MuJoCo's own stop (no setting in the file).
- **Stiff: holds a loaded joint on its stop** is for a light part that carries a heavy load against its stop, such as a
  hook carrying the robot. MuJoCo softens a stop by the inertia it holds, so a normal stop on a light hook lets a
  hanging robot push it tens of degrees past its end. Stiff writes `limit_solref = [0.004, 1.0]`: a 4 ms time
  constant, critically damped, as the stock climber's latch.
- **Soft: gives a little** writes `[0.05, 1.0]`, for a stop with rubber on it.

A file with other numbers shows them as **As set** and keeps them until you pick one of the three. Clearing the range
also clears the stops' setting (a stop needs a range).

**From Inventor,** the joints come already guessed from your constraints and Joints
([Inventor add-in](inventor.md#what-comes-across)). A guessed joint's axis is drawn dashed in the 3D view, and the
Inspector says "Scrimmage guessed this hinge from Inventor." with a **Looks right** button. Check the axis (**Try it**
helps), then press **Looks right**, or change the joint: any change to it counts as checked. Guessed couplings and
loops (below) have a **Looks right** button of their own, and **More** opens by itself while one is waiting.

**Try it** gives you a slider that moves the drawing in the 3D view, so you can check the axis is right. It only moves
the picture. Nothing is saved.

Two more joint kinds are in **More: turns with another joint, pinned to another body**: **Turns with another joint**
(gears or a belt: the two move together) and **Pinned to another body** (for a linkage that closes on itself, like a
four-bar). For a pin, press **Click the pin** and click where the two bodies are pinned together, or click the pin's
row in the list: the middle of its center line is the point.

## Motors and sensors

Once a body has a joint, **Motor and sensors** appears. Pick a **Motor** type, then **How many** motors, the **Gear
ratio** (motor turns per turn of the joint), and, for a rope or belt that winds on a drum, the **Spool diameter**. The
motor is not saved until the spool diameter is typed, and the Inspector says so. An **Encoder** is where the robot code
reads how far the joint has moved, **On the joint** or **On the motor**. A body can also have a gyro (like a navX or
a Pigeon).

A motor or encoder needs a joint, so make the body turn or slide first. Until it does, the **Motor** menu is grayed out
and says so.

## Mounts

A **mount** is a spot where another part, or the robot, bolts on. Press **Add mount**, name it (such as `top`), and
click a flat face in the 3D view where the other part attaches. Other parts then attach to it by that name. Remove a
mount with its remove button.

## Touching things

**Touching things** says how a body bumps into game pieces and the field: **Only shows (doesn't touch anything)**,
**A wheel**, **Touches things, as shaped**, or **Touches things, as a simple box**. Hooks and claws that grab need to
touch things as shaped. A wheel needs a joint that turns. When a body looks like a wheel or a box, Scrimmage offers
the matching choice with a "Yes" button.

### Drive wheels

A body set to touch things as **A wheel** touches as a cylinder about its hinge. When that wheel rests on the floor it
is a **drive wheel**: its cylinder is built as a [tread](../reference/parts.md#geoms) (`tread = true` in part.toml), so it touches
the carpet with the same tread contact as the stock swerve modules' and tank drive's wheels (a spring of 2e5 N/m per
wheel, critically damped: a 40 kg robot on four wheels sinks half a millimeter at rest), and the blocks' drive, the
[terrain signals](terrain.md#the-terrain-signals) and the tipping notes count it as a drive wheel. A robot built on a CAD
drivetrain then rides, lands and grips like the same robot on a stock drivetrain. A wheel that doesn't rest on the floor
(a flywheel, an intake roller) stays a plain wheel with MuJoCo's own contact.

A wheel rests on the floor when its axle lies within 15 degrees of flat and its lowest point, where the CAD has it, is
at most 1/4 in above the floor you set in **Where's the robot?** (or anywhere below it). That takes in a drop-center
wheel a few millimeters below the others and a floor set a little low, and leaves out a ground intake's roller, which
rides higher. **Drive wheel (tread)** under Touching things shows what the floor makes of the wheel
(**Automatic: yes (it rests on the floor)** or **Automatic: no**) and lets you say **Yes** or **No** yourself: a part
you import on its own (a swerve module drawn with its wheel off the floor) or a roller that does touch the carpet. The
import file keeps `tread = true` or `false` on the body only while you have set it; Automatic leaves it out. On a part
made by a CAD plugin the first choice is the plugin's answer instead (**From the CAD plugin: yes (it rests on the
floor)** or **From the CAD plugin: no**; see [Parts made by a CAD plugin](#parts-made-by-a-cad-plugin)).

### Bumpers

Tick **It's a bumper** under Touching things for a body that is your robot's bumpers (in a CAD drawing of the whole
robot, or a bumper part of its own). Its pieces are built as [bumper geoms](../reference/parts.md#geoms) (`bumper = true` in
part.toml): they draw as a mesh of their own, touch things with the bumpers' low friction, and
[inspection](inspection.md) leaves them out of the frame perimeter and the reach, as the rules do. A bumper always
touches things: set to **Only shows**, it touches as a simple box (pick **as shaped** for bumpers with a gap or a
curve). The import file keeps `bumper = true` on the body. A part made by a CAD plugin
can be marked here too ([Parts made by a CAD plugin](#parts-made-by-a-cad-plugin)).

Bumpers with a gap: draw them with the gap, so each piece is where it is. The stock chassis's bumpers can have gaps
too ([`bumper_gaps`](../reference/parts.md#bumper-height-and-gaps)); a CAD robot that sits on the stock chassis still has the
chassis's bumpers, so give the chassis the same gaps, or take its bumpers away with a gap as long as each side
(`width` = the frame's width + 2 × `bumper` on the front and back, its `length` on the sides).

### The frame

Tick **It's the frame** under Touching things for a body that is your robot's frame (its rails, its frame tubes) in a
CAD drawing of the whole robot. Its collision is built as [frame geoms](../reference/parts.md#geoms) (`frame = true` in part.toml),
and [inspection](inspection.md) measures the frame perimeter around them instead of around the largest box on the
robot's body: without a mark, a belly pan, an electronics board or a bracket welded to the root can be that box, or
widen the outline, and the perimeter comes out wrong. Mark every body of the frame (a frame of four rails is four
bodies, or merge them into one): inspection measures the outline of all of them together. Set to **Only shows**, a
frame body touches as a simple box, so there is something to measure; its look doesn't change. The import file keeps
`frame = true` on the body.

A body is a bumper or the frame, not both: while one box is ticked, the other is grayed out and says why. The frame
is measured on the robot's own body, so a frame body must be welded to the part's root (one that moves gets a
message in the checklist), and the part must be the robot itself, not a part on the stock chassis (the chassis's frame
plate is the frame then). A part made by a CAD plugin can be marked here too
([Parts made by a CAD plugin](#parts-made-by-a-cad-plugin)).

## The checklist

**Still needed** lists what is left, and clicking an item selects what it is about. The mark tells you how serious it
is: **To do** is work left, **Check** is worth a look, **Problem** means the part will be wrong. Typical items:

- pieces still guessed as aluminum (no material chosen yet): one item per body, or one item naming them all when
  three or more bodies have some. Click it to select every one of those pieces, then pick a material once;
- pieces with no volume;
- pieces matched by shape after importing again: check them;
- welded bodies that probably move: give them a joint if they do;
- a body with a joint but no motor;
- from Inventor: each joint, coupling and loop Scrimmage guessed, until you press **Looks right** or change it, and
  what Scrimmage couldn't work out from the constraints (such as pieces that move loosely);
- the robot frame, until you press **Looks right** or **This isn't a whole robot**.

When it says "Nothing left to do." you are done. Items about choices you made on purpose (like leaving a piece out)
are never listed.

## Importing again

You changed the CAD? From Inventor, press **Send to Scrimmage** again: the tab reads the new export by itself and
matches pieces by their Inventor names (`Frame:1`, `Shooter:1/Gear1:1`), so there is nothing to press here. From
other CAD programs, export it again, then:

- **If you picked the file with Use a file where it is…** (or opened the CAD file itself), export it over the same
  file and press **Import again**. Scrimmage reads that file again.
- **If you dropped the file or used Choose a file to copy in…,** Scrimmage works from its own copy, so press **Import again** and
  choose the new export in the window that opens (for STL files, choose all of them). You can also drop the new export
  on the page.

Either way, Scrimmage keeps your settings: it matches each piece by its **name** first, then by its **shape**. A piece
matched only by shape goes on the checklist so you can check it. New pieces get guessed bodies. A piece that is gone is
dropped, and a joint or mount that belonged only to it is dropped with a message saying "no longer in the CAD". Nothing
else is lost. From Inventor, a guess you haven't confirmed follows the new send, and a joint you confirmed or changed
stays even if Inventor now suggests a different one; the checklist says so ([Sending again](inventor.md#sending-again)).
Your choices are stored in CAD coordinates, so re-importing does not move your axes.

## Parts made by a CAD plugin

The FreeCAD add-on ([freecad.md](freecad.md)) writes part folders with their own `part.toml`. Open one with **Open
▾**, then **Browse…**, and **Open part** beside its folder (such as `parts/arm`). The tab still shows the bodies, but
there are no pieces to move, the frame is whatever the plugin wrote, and the joints, slots and axes come from the plugin and cannot be changed here. What you can change is
the weight, the joint's range, spring, damping, friction and stops, how it touches things, the grip, whether a wheel is
a [drive wheel](#drive-wheels), whether a body is a [bumper](#bumpers) or [the frame](#the-frame), and mounts. Those
edits go in `scrimmage-edits.toml` inside the part folder, never in `part.toml`. A value you changed here says **Changed here**;
the rest say **From the CAD plugin**. Empty a changed box to go back to what the plugin wrote. The FreeCAD add-on keeps that file when you export
again. If an edit is about a body that has since gone from the CAD, you get a warning and the edit is ignored.

**Drive wheel (tread)** shows on a body with a wheel cylinder (the plugin's, or one set to touch things as a wheel
here). Its first choice is what the plugin wrote: the FreeCAD add-on makes a wheel resting on the floor, z = 0 of the
Assembly, a drive wheel ([Prepare the Assembly](freecad.md#prepare-the-assembly)), so it reads **From the CAD plugin:
yes (it rests on the floor)** or **From the CAD plugin: no**. **Yes** or **No** saves `tread = true` or `false` in the body's table; picking
the plugin's choice again takes it out. A wheel you set to touch things as a wheel here keeps the plugin's answer.
**It's a bumper** and **It's the frame** start from the plugin's marks (the add-on's **bumper** and **frame** contact
marks). The add-on marks piece by piece, so a body can be partly a bumper or partly the frame (a whole robot's root
with its bumpers and frame rails): the box then shows a dash and **Some pieces: from the CAD plugin**, and a
partly-marked box doesn't gray out the other. Ticking a box saves `bumper = true` (or `frame = true`) in the body's
table, which marks the rest of the body's collision: pieces the plugin marked the other way keep their mark (its
bumpers stay out of the frame perimeter), and the box's hint says so. Ticking it again saves `false`, which unmarks
every piece carrying that mark, and once more takes the key out, back to the plugin's pieces. On a box the plugin ticked or left clear, ticking it back to the plugin's choice takes the key
out. A changed **How it touches things** refits only the unmarked pieces, so the plugin's bumper and frame pieces stay.
A wheel can't be a bumper or the frame: both boxes are grayed out on it, and a drive wheel has no **Grip** (its tread
keeps its own friction). Each of these rows says **Changed here** or **From the CAD plugin**, and **Undo** takes a
change back.

Parts made by a plugin get no **Try it** slider and no **Test it** ([#224](https://github.com/Altainia/scrimmage/issues/224)).

**Grip.** On a body that touches things (not a wheel's tread), the Inspector has a **Grip** picker: what the pads are
made of, for holding a game piece (rubber, nitrile, grip tape, polycarbonate, aluminum, HDPE / UHMW, or **My own
number**, a friction you measured). The friction estimates are shown beside the names and are UNCALIBRATED; see [Grip
material](test-tab.md#grip-material) for how to measure yours. It is saved as `grip` in the body's table of
`scrimmage-edits.toml`, and **Undo** takes a change back, for a CAD import and for a plugin-made part both.

## Using the parts in a robot

Open your robot config in the Robot tab (**Open ▾**, then **Browse…**). The parts folders show under **Part folders**
in the library and can be added like any other part. For a part made from a CAD file:

- **Import CAD…** in the library opens the Part tab for a new file. When you are done, press **Back to the robot** at the
  top of the page. (It is only there for the robot you came from.)
- **Placement:** the part is put where the CAD has it. Its **Attach to** is preselected to what the CAD hangs it on:
  the chassis for the base, or a body of another part from the same import for an arm on a base. The Inspector says
  "Placed where the CAD has it". If you move it, it says "Moved from where the CAD has it", and **Reset to CAD** puts
  it back.
- **CG:** the bottom bar shows the robot's whole center of gravity ("CG: 12.2 in up, 0.8 in forward", in the [Units setting](settings.md)), and the **CG**
  button over the 3D view shows it as an orange ball with a line down to the floor.

**A CAD drivetrain as the robot.** A drawing of the whole robot's base (its frame, wheels and bumpers) can be the
robot itself, in place of the stock chassis and drivetrain: press **Looks right** for its frame, give each wheel
**Turns** about its axle and **A wheel** under Touching things, put a motor on a driven wheel (a chained wheel
**Turns with another joint**), tick **It's a bumper** for the bumpers, and leave `attach` out of its `[[part]]`, so it
is the root. Your robot code drives the wheels through their motor slots (`ids = { wheel_left_motor = "PWM:0" }`).
Other CAD parts drawn in the same coordinates attach to its frame body (`attach = "<part>.<body>"`) and sit where the
CAD has them. `tests/test_cad_robot_e2e.py` builds one from two STEP files (a drivetrain with a bumper gap and a frame
notch, and an intake in that notch) and drives it with `examples/robotpy_range`. Its wheels rest on the floor, so they are
[drive wheels](#drive-wheels), and the Test tab's **drive** and **turn** blocks drive and turn it as they do a stock
drivetrain (the same test drives it 0.5 m and turns it 90°).

**A CAD swerve drivetrain.** A swerve drawing is a frame and four modules, each a housing that turns about the
vertical and its wheel inside it. A module drawn as a sub-assembly comes in as one body, its wheel and all: select the
wheel's pieces and press **New body from selection**, so the wheel turns apart from its housing. Then give each housing **Turns** about the
vertical, on its steer shaft (its parent is the frame), and each wheel **Turns** about its axle (its parent is the
housing), and **A wheel** under Touching things. Put a motor on both: the steer motor on the housing's joint, the drive
motor on the wheel's. For the blocks either way along an axis will do (they sign each joint by the way its own axis
points); to your robot code, a joint whose axis points the other way is a motor turning the other way.
Its wheels rest on the floor, so they are drive wheels, and since each hangs from a joint about the vertical with a
motor on it, the Test tab's **drive** and **turn** blocks drive it as a swerve: forward, back, and **left** and
**right** too, and they turn it on the spot. `tests/test_cad_swerve_e2e.py` builds one from a STEP file (a 27 in frame
and four modules with 4 in wheels), drives it 0.5 m ahead and 0.5 m left, turns it 90° each way, and inspects it.

## Testing the part

Once the bottom bar says **Parts up to date**, press **Test it**. Scrimmage makes a stand-in robot (the kitbot's frame
and tank drive) with your part attached where the CAD has it, and a starter test next to your parts, then opens the
[Test tab](test-tab.md). **Test it also gives the part's motors free device IDs**, so a motor can spin without anyone
choosing IDs first. A part with a hook is put in front of a ladder. A part with no body named like a hook or a
hopper starts on the plain field, and the Test tab says so; pick another field in its Setup. A part with no motor
can't move a game piece, and the Test tab says that too: give the body that should move a hinge or a slide and a
motor. Pressing **Test it** again after you add parts adds them to the same stand-in and tells you which, and gives a
motor you added since a free ID.

The part and its test share the tab bar: **Part · Setup · Test**, then **Robot · Drive** under "Stand-in robot" (the
stand-in your part rides on, once the test is made). On the part's page, **Setup** and **Test** are **Test it** (so a
motor you just added can spin), opening the test on that tab; on the test's page, **Part** opens the part again.
Tweak, test, tweak again without leaving the page. It stays off until the parts are built
and while the part is read-only (hold the pointer over it to see why), and it is hidden for parts made by a CAD
plugin.

## Troubleshooting

- **"Reading CAD files needs the cad extra".** This happens only with a source install: run `pip install -e ".[cad]"`
  (see [Install](#install)), then press **Import again**.
- **The robot lies on its side, or the CG height looks wrong.** The up direction is wrong. Open the Inspector's
  **Robot frame**, press **Check up and front**, and press **Y is up** or **Z is up**.
- **The robot faces the wrong way.** Press **Turn front 90°** in the same step.
- **I can't click a piece: others are in front of it or around it.** Hide them with the eye on their rows, or select
  them and press **Hide**. For an axis or a pin, you can also click the pin's row in the list.
- **A piece is missing from the 3D view.** It may be hidden (press **Show all**) or left out (turn on **Show left out**), or the CAD file has an open
  surface instead of a solid. Check the list for "no volume".
- **My arm weighs nothing / the total is too small.** Open shapes have no volume. Type a weight for the body.
- **"That face isn't round" or "That click didn't work".** The click missed the part or hit a flat face when an axis
  needs a round one. Click again on a hole, a round face or a hex bore. If there is none, snap the axis and type the
  **Pivot point**.
- **The 3D view says WebGL isn't available.** The list and the Inspector still work. Reload, or turn on hardware
  acceleration in the browser.
- **"Parts not updated".** The background rebuild failed; the message says why. Fix it and edit again.
- **A plugin-made part opens read-only.** Its `part.toml` has an error: export it again from the plugin.

## From the command line

`scrimmage edit` opens a part at once: `scrimmage edit my_robot.step` (a STEP file), `scrimmage edit
parts/my_robot.import.toml` (an import you made before), `scrimmage edit parts/arm` (a plugin's part folder) or
`scrimmage edit "Flywheel.scrimmage-inventor"` (an Inventor export). `scrimmage edit my_robot.step --robot
my_robot.toml` puts the parts in `parts/` next to that robot config, as **Import CAD…** does.
