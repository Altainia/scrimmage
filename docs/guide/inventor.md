# Inventor add-in

The Scrimmage add-in puts three buttons in Autodesk Inventor (2025 or newer): **Send to Scrimmage**, **Export for
Scrimmage** and **Scrimmage settings**. Press **Send to Scrimmage** with a mechanism assembly open and the
[Part tab](part-tab.md) opens on it in your browser, with every part already a piece, each piece's Inventor material
filled in, and the parts named as Inventor names them. You finish the part there: which pieces move together, joints,
motors, sensors, mounts. **Export for Scrimmage** writes the same export without starting Scrimmage, into the team's
CAD folder, for you or a teammate to open later. The add-in only reads the assembly. It never saves, changes or
closes your Inventor files.

Teammates without Scrimmage install the add-in with `ScrimmageInventorSetup.exe`:
[The Inventor add-in without Scrimmage](inventor-addin-only.md).

Contents: [Install](#install), [The buttons](#the-buttons), [What comes across](#what-comes-across),
[Where the files go](#where-the-files-go), [Sharing through the CAD folder](#sharing-through-the-cad-folder),
[Sending again](#sending-again), [Command line](#command-line), [Troubleshooting](#troubleshooting),
[Getting good suggestions](#getting-good-suggestions), [Limits](#limits), [Hand checks](#hand-checks).

## Install

**With the Windows installer.** The Scrimmage installer has an **Inventor add-in** box. It appears, ticked, when
Inventor 2025 or newer is installed. Tick it, finish the installer, and restart Inventor: **Send to Scrimmage** is
there. To add it later, or to remove it, close Inventor and run the Scrimmage installer again with **Inventor add-in**
ticked (or unticked): each run installs or removes the add-in to match. See
[Install Scrimmage](../getting-started/install.md#on-windows-the-installer).

**From the source code.** You need Scrimmage on the computer you do CAD on ([the install](../getting-started/install.md)), installed from the git
checkout with `pip install -e ".[cad]"`: the add-in ships prebuilt in the checkout's `inventor/dist/` folder, so you
don't need Visual Studio or the .NET SDK. Then, with the venv on:

```bash
scrimmage inventor install
```

It copies the add-in into `%APPDATA%\Autodesk\ApplicationPlugins\Scrimmage.bundle`, where every Inventor 2025 or newer
finds it, and writes down which `scrimmage` to start (the one you ran the command with) in a `settings.json` beside
the add-in. It prints where it put things. **Restart Inventor.** The buttons are on the **Assemble** tab, in a panel
called **Scrimmage**. The first time it loads, Inventor asks you to approve the add-in, as it isn't signed: that is
expected; allow it.

- Run the same command again after you pull a newer Scrimmage, or if you move or reinstall Scrimmage (the add-in
  remembers its path). It replaces the old copy. Close Inventor first: Windows won't replace a DLL Inventor has
  loaded, and the command says so.
- `scrimmage inventor uninstall` removes it (restart Inventor afterwards).
- `scrimmage inventor install --to <folder>` installs into another ApplicationPlugins folder.
- The command refuses on a computer without Inventor 2025 or newer (it looks for `Autodesk\Inventor 20xx` under
  Program Files) and on anything but Windows. Inventor 2024 and older load a different kind of add-in; students get
  the current Inventor Education release free.
- `scrimmage inventor uninstall` also removes the installer's entry in Windows' Apps list, if there is one.

### Without Scrimmage: the installer

Teammates who only do CAD don't need Scrimmage. Send them `ScrimmageInventorSetup.exe` (in
`%LOCALAPPDATA%\Programs\Scrimmage\app\inventor\dist\` with the Windows installer, or `inventor\dist\` in a
checkout), with [The Inventor add-in without Scrimmage](inventor-addin-only.md), the page that walks them through it.
The installer needs no administrator, Python or Scrimmage. It runs on the .NET 8 desktop runtime that Inventor 2025
and newer installs.

- Its window shows what's installed (the version, or "not installed") and the **CAD folder** (the same picker as
  **Scrimmage settings**). It has **Install** (**Update** when installed), **Remove** (when installed) and
  **Close**. It writes the CAD folder when you press Install or Update.
- It installs into the same `Scrimmage.bundle` as `scrimmage inventor install`, so either replaces the other. It
  keeps the `settings.json` a full-Scrimmage install wrote, so **Send to Scrimmage** stays. Without that file the
  panel has **Export for Scrimmage** and **Scrimmage settings** only.
- While Inventor is running it changes nothing. It says "Close Inventor first" and offers **Try again**.
- It adds **Scrimmage for Inventor** (publisher Scrimmage) to Windows' **Settings > Apps**, for you only. It copies
  itself to `%LOCALAPPDATA%\Programs\ScrimmageInventor\` so that **Uninstall** there can run it. Removing it
  deletes the add-in and that entry, never the CAD folder setting, which Scrimmage shares.
- `scrimmage inventor install` leaves an existing Apps entry as it is. That entry's version may then lag behind; the
  installer's window always shows the installed bundle's version.
- Its command-line switches (for the Apps list and the tests) are in
  [the CAD add-ins' maintainer notes](../maintainers/cad-add-ins.md#the-inventor-installers-switches).

## The buttons

All three are on the **Assemble** tab, in the **Scrimmage** panel.

**Send to Scrimmage** exports the assembly and opens it in the Part tab:

1. Open the mechanism's assembly (`.iam`) in Inventor. Save it if it is new: Scrimmage names the export after it.
2. Press **Send to Scrimmage**. Inventor shows a progress bar while it reads each part (a few seconds for a 30-part
   mechanism; Inventor is busy until it finishes).
3. A console window opens and prints the Part tab's address, and your browser opens on it. Keep that window open
   while you work; closing it stops Scrimmage (your choices are already saved).

Then continue as in [Bring your CAD in](../getting-started/bring-your-cad-in.md), from step 4 (**Where's the robot?**):
Inventor's Y is up is already chosen for you, so check it and press **Looks right**. The button is only there when
the add-in finds Scrimmage as Inventor starts (the `scrimmage` its install wrote down, else
`scrimmage.exe` on `PATH`); without Scrimmage on the computer the panel has the other two.

**Export for Scrimmage** writes the same export and starts nothing. When it is done it says **Exported to** and the
folder, and asks **Open the folder?** (Yes opens it in Explorer). Open the export in Scrimmage later, on this computer
or a teammate's: **Open ▾ › Browse…**, go to the export folder (`<name>.scrimmage-inventor`) and press **Open part**
beside it.

Both are greyed out unless the active document is an assembly.

**Scrimmage settings** sets this computer's team **CAD folder** (the shared or synced folder your team's CAD is in),
the same folder Scrimmage's **Settings → Team folders** sets: **Browse...** picks it, **Clear**
forgets it, **OK** saves it (Cancel saves nothing). With an assembly open, the window says where its export will go.
If the `SCRIMMAGE_CAD` environment variable is set, it wins: the window shows it and can't change it.

## What comes across

A send brings:

- **Every part as a piece**, inside subassemblies too, named by its place in the assembly
  (`Shooter:1/Spur Gears:1/Gear1:1`). Those names stay the same each time you send, so Scrimmage keeps your choices
  for each part (see [Sending again](#sending-again)). Parts with no solid (a layout sketch) are left out and listed.
- **Materials.** An Inventor material that matches one of the Part tab's (Aluminum 6061, the steels, polycarbonate,
  HDPE, nylon, PLA, PETG...) becomes that material. Any other (ABS, PBT, brass, your team's own library entry) comes
  across as **Something else** with Inventor's density, so the weight is still right. **Generic** and **Default**
  count as no material: the checklist asks you to pick one.
- **Masses.** Scrimmage works the weight out from each part's shape and density, as for a STEP file. A part whose
  mass you typed into its iProperties keeps that mass.
- **The frame:** Y up, Inventor's default.

- **Suggestions from your constraints and joints.** Scrimmage works out from Inventor's constraints, Joints and
  motion constraints which pieces move together (the bodies), and how each body moves on the one it hangs on: a
  **hinge**, a **slide**, gears or a belt that turn together (a coupling), or a linkage that closes on itself (a loop).
  Each joint, coupling and loop it guessed is marked as a suggestion: its axis is drawn dashed in the 3D view, the
  Inspector says "Scrimmage guessed this hinge from Inventor." with a **Looks right** button, and the checklist has a
  **Check** item for it ("Check the hinge Scrimmage guessed from Inventor: Wheel turns about z (up)"). Press **Looks
  right** when it is right, or change it: changing a suggestion confirms it too. An unconfirmed suggestion still
  builds and simulates as it is; the checklist item is only a reminder. What Scrimmage couldn't work out (pieces that
  move loosely, a constraint it couldn't read, a rigid subassembly with motion inside) is a **Check** item in the
  checklist too, in plain words. Nothing constrained at all: Scrimmage guesses the bodies as for a STEP file and
  suggests no joints. A coupling's or loop's checklist item selects both bodies; its **Looks right** is in the
  Inspector there.
- **Inventor Joints**, if your team builds with them: a Rigid joint puts its two parts in one body, a Rotational joint
  is a hinge, a Slider joint a slide, and a Cylindrical joint a hinge (with a **Check** item, since Inventor lets it
  slide too: make it a slide if that's what it does). A joint's limits become the joint's range, measured from where
  the part is when you send, so you can leave a joint anywhere between its limits. A joint you locked in Inventor
  still comes across as a hinge or slide, with a **Check** item; fix the body to its parent if it shouldn't move.
  Ball and planar joints have no Scrimmage joint ([#226](https://github.com/Altainia/scrimmage/issues/226)): the checklist asks you to say how the part moves.

## Where the files go

- The export itself is a `<assembly name>.scrimmage-inventor` folder (an `inventor.json` and a `meshes` folder),
  replaced on each send or export. Don't edit it; you can delete it any time, and the next send writes it again.
  Both buttons put it in the same place:
  - **No CAD folder set** on this computer: beside the assembly, `<assembly folder>\<assembly name>.scrimmage-inventor`.
  - **The assembly is inside the CAD folder** (in any subfolder): beside the assembly too. It is already shared.
  - **The assembly is somewhere else** (your desktop, a USB stick): in the CAD folder's `Inventor` folder,
    `<CAD folder>\Inventor\<assembly name>.scrimmage-inventor`, so the team has it.
  - **The CAD folder is set but isn't there** (the drive is unplugged, the sync app isn't running): the button asks
    "The CAD folder ... isn't there. Is the drive connected? Export beside the assembly instead?" **Yes** writes
    beside the assembly; **No** writes nothing. Connect the drive and press the button again to put it in the CAD
    folder.
  - **The folder already holds the export of a different assembly with the same name** (two `Arm.iam` in different
    folders): the button asks "... holds the export of ... Replace it with ...?" **No** writes nothing: rename one of
    the assemblies. An export of the same assembly is replaced without asking. If the export there can't be read,
    the button asks too ("... holds an export Scrimmage can't read.").

  "Inside the CAD folder" compares full paths, so `D:\Team CAD`, `d:/team cad/` and `D:\Team CAD\` are the same
  folder. A mapped drive and its network path (`T:\` and `\\server\share`) count as different folders: set the CAD
  folder the way you open your assemblies.
- Your choices (the import file, `<assembly name>.import.toml`) and the part folders Scrimmage builds go in the
  `parts` folder of your team's **CAD folder** when this computer has one set (Scrimmage's **Settings → Team
  folders**; see [the install](../getting-started/install.md)), else in a `parts` folder beside the assembly.

## Sharing through the CAD folder

With the CAD folder set on each computer, one student can **Export for Scrimmage** (even with only the add-in and no
Scrimmage), and a teammate opens `<CAD folder>\Inventor\<assembly name>.scrimmage-inventor` on their own computer
(**Open ▾ › Browse…**, then **Open part** beside the export). When the assembly is inside the CAD folder, an export records which assembly it is relative to
the CAD folder, so teammates whose sync folders are in different places agree on which assembly an export is (and
are asked before replacing a different one's). An assembly outside the CAD folder is recorded by its full path.

One person at a time: the CAD folder is an ordinary synced or shared folder, with no locking. If two people export
the same assembly, or change the same part's choices, at the same time, the last one to save wins and the other's
changes are lost when the folder syncs. Agree who is working on a mechanism.

## Sending again

Changed the CAD? Press **Send to Scrimmage** again. The Part tab you have open reads the new export (see below):
pieces are matched by their Inventor names first, so your materials, bodies, joints and motors stay. A part that is
gone from the assembly is dropped, and a joint or mount that belonged only to it is dropped with a message.

Your choices win over the suggestions. A new part that moves with one of your bodies (a bolt added to the arm) joins
that body. Other new parts get the bodies Scrimmage suggests, with suggested joints. A suggestion you haven't
confirmed yet isn't a choice, so it follows the new send: a guessed joint, coupling or loop is replaced by what
Scrimmage now works out (still marked for you to check), or removed if nothing is suggested any more. So the way to
fix a wrong guess is to fix the constraint in Inventor and send again. A joint you confirmed with **Looks right** or
changed yourself is kept; if Inventor now suggests a different one, Scrimmage says so ("Inventor now suggests a
different joint for Arm; the joint set here was kept: check it."), and you change it by hand if Inventor is right.
Confirmed couplings and loops are kept too, and one you removed doesn't come back.

A send reuses the Scrimmage already open for that assembly: no new browser tab. The open Part tab reads the new export
and says **New export from Inventor.**; while you are in Inventor its browser tab's title flashes "● New export" until
you switch to it (a page can't bring itself to the front). The new console window says "Sent to the Scrimmage already
open for <name>." and closes after two seconds. If you closed the browser tab, the send opens it again on the same
Scrimmage. If your browser put the old tab to sleep (Chrome's Memory Saver discards tabs you haven't looked at in a
while), a send may open a new tab; the old one still works when you go back to it. A different assembly gets its own
Scrimmage window, and so does a send after you closed the console window. (The same goes for opening a part that is
already open from the command line: it hands over instead of starting a second one.) If the open Scrimmage can't read the new
export, or doesn't answer, the new console window says so for ten seconds and no second Scrimmage starts (a read
that failed also shows in the Part tab).

## Command line

The buttons are the usual way. For a script, the same export runs from a terminal:

```bash
scrimmage inventor export "Flywheel.iam" "Flywheel.scrimmage-inventor"
scrimmage edit "Flywheel.scrimmage-inventor"
```

`scrimmage inventor export ASSEMBLY.iam OUT_DIR` writes the same export as the button into `OUT_DIR` (it doesn't
use the CAD folder to choose where), through the Inventor that is running (start Inventor first). If the assembly is
already open it is read as it is; if not, it is opened unseen and closed again unsaved. It exits with 2 and one line
saying why when the file isn't an assembly, Inventor isn't running, or `OUT_DIR` holds something that isn't an
export. `scrimmage edit` on the folder opens the Part tab as the button does.

## Troubleshooting

- **No Send to Scrimmage button, only Export and Settings.** The add-in didn't find Scrimmage when Inventor started.
  Close Inventor, run the Scrimmage installer again with **Inventor add-in** ticked (from source:
  `scrimmage inventor install` from the Scrimmage you use), and restart Inventor. Export for Scrimmage works without
  it.
- **No Scrimmage panel after restarting Inventor.** Check **Tools > Add-Ins** for **Scrimmage**: tick **Loaded** and
  **Load Automatically**. If it isn't listed, install it again: run the Scrimmage installer with **Inventor add-in**
  ticked, or `ScrimmageInventorSetup.exe` and press **Update** (from source: `scrimmage inventor install`, then look
  in the folder it prints for `Contents\Scrimmage.Inventor.addin`).
- **"Scrimmage wasn't found".** The add-in starts the `scrimmage` its install wrote down, else `scrimmage` on `PATH`.
  Install the add-in again (as above) from the Scrimmage you use, and restart Inventor. The export folder is already
  written: you can also open it yourself with **Open ▾ › Browse…** and **Open part**.
- **"... holds files but is not a Scrimmage export".** Something else has the `<name>.scrimmage-inventor` folder's
  name. Move it away, then send again; nothing was written.
- **The export went beside the assembly, not into the CAD folder.** Either no CAD folder is set on this computer
  (press **Scrimmage settings**), the assembly is already inside the CAD folder, or you answered **Yes** to "Export
  beside the assembly instead?". **Scrimmage settings** shows where the open assembly's export will go.
- **"Scrimmage stopped as it started".** Scrimmage's console window closed within a minute of opening, and the
  message shows the end of what Scrimmage said before it closed. Fix what it says, then send again. To see the whole
  message, run the command at the end of the message in PowerShell, such as the **Scrimmage terminal** in the Start
  menu (see [Command line](#command-line)).
- **Some parts are missing.** The checklist lists the parts Inventor couldn't read (a missing part file, a part with
  no solid). Fix them in Inventor and send again.
- **A part's weight is wrong.** Check its material in Inventor (or pick one in the Part tab), or type its real weight
  in the Inspector.

## Getting good suggestions

Scrimmage reads the motion from your constraints, not from what the parts look like, so a constraint that is missing
or extra in Inventor shows up as a wrong suggestion. On a team's real mechanisms, these were what made the
difference:

- **Hold every plate and bracket fully.** One forgotten constraint on a side plate let it slide, and every shaft and
  motor on it then came out sliding or "moves loosely" too. Before you send, drag the frame parts in Inventor: if one
  moves, constrain it (or ground it).
- **Hold each shaft along its axis.** A shaft, wheel or hub with only an axis mate can slide along that axis.
  Scrimmage says it "moves loosely", or, for a wheel or hub on a turning shaft, puts it with the shaft and adds a
  note. Add a mate or flush on a face (a spacer face against the bearing, the shaft end flush with the plate).
- **Wheels and flaps on a hex shaft need their own constraint to the shaft.** Mated only to each other, they come out
  as hinges on each other. Flush one of their origin planes with the shaft's (or use a Rigid joint) so they turn with
  it.
- **Ground the part that doesn't move.** With nothing grounded, Scrimmage guesses the base and asks you to check it.
- **Use Rotate-Rotate (gears, belts) and Rotate-Translate (rack and pinion) motion constraints** when parts should turn
  together. Scrimmage turns them into couplings with Inventor's ratio. It can't tell gears or belts from the parts'
  shapes, and it can't read Custom motion constraints ([#299](https://github.com/Altainia/scrimmage/issues/299)).
- **Bolts, nuts and washers** with no constraint of their own go with the part they sit on. They don't need joints.

If your team places parts with Inventor Joints instead of constraints (checked on a mechanism built only with
Joints):

- **Use a Rigid joint for every part that moves with another** (a tire on its roller, a bracket on the frame). A part
  with no joint at all is left out of the motion and joins the nearest body, with a note.
- **Use Rotational for things that turn and Slider for things that slide.** A Cylindrical joint comes across as a
  hinge with a note; change it in Inventor (or in the Part tab) if the part really slides.
- **Unlock joints before you send**, or check the note: a locked joint is still sent as a hinge or slide.
- **Set limits on the joint** (the joint's Limits tab, Start and End) for an arm or a slide that stops: they become
  the range in Scrimmage, wherever the part is when you send. A joint Inventor holds at a set position is held
  still in Inventor but moves in Scrimmage; the checklist says so.
- Gears and belts still need a **Rotate-Rotate motion constraint** between their two Rotational joints.

What you still set by hand, every time: motors, sensors and mounts; which pieces really move together where the
checklist says "moves loosely"; any coupling the CAD has no motion constraint for; and a check of each suggested
joint (press **Looks right**).

## Limits

- Only checked with **Inventor 2027** ([#298](https://github.com/Altainia/scrimmage/issues/298)). On Inventor 2025 and 2026 the add-in is untested. If it doesn't
  load there, it can be rebuilt for that Inventor: see
  [the CAD add-ins' maintainer notes](../maintainers/cad-add-ins.md#building-the-inventor-add-in).
- Windows only (Inventor is Windows only).
- One send is one mechanism. A full-robot assembly may be slow or fail to read; send the mechanisms one at a time.
- Suggestions are worked out from the assembly as it stands when you send it. Inventor joint kinds Scrimmage has no
  joint for (planar, ball) are a checklist note, not a joint ([#226](https://github.com/Altainia/scrimmage/issues/226)). The checklist's notes are worked out again each time
  the Part tab opens the export; they aren't saved in the import file.
- Scrimmage still uses a constraint or joint that Inventor marks as sick (a lost reference, an error, or a conflict
  with another constraint), as it is. The checklist names the sick ones: fix them in Inventor and send again.
- A part is jointed to a part it is constrained to. A shaft held in place only through other shafts (a flush between
  two shaft ends) is "moves loosely", even when Inventor shows it turning: give it its own constraint to the frame or
  set its hinge by hand.
- Inventor's own degrees of freedom (the DOF symbols) can disagree with Scrimmage. When they do, the checklist says
  so; drag the part in Inventor to see which is right.

## Hand checks

The buttons can't be tested automatically, as they need an Inventor restart. The list of checks to do by hand after
a change to the add-in is in [#298](https://github.com/Altainia/scrimmage/issues/298).
