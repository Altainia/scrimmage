# CAD add-ins: building and testing

Notes for people who change the FreeCAD add-on or the Inventor add-in. How to use them is in
[the FreeCAD exporter](../guide/freecad.md) and [the Inventor add-in](../guide/inventor.md).

- [FreeCAD](#freecad)
- [Inventor](#inventor)

## FreeCAD

The add-on is pure Python, in `freecad/`. `scrimmage freecad install` copies it into FreeCAD's user Mod folder.

### Tests

`pytest -m freecad` runs the exporter tests in headless FreeCAD (about 10 seconds once FreeCAD is found). They are
skipped when `SCRIMMAGE_SKIP_FREECAD=1` or no FreeCAD binary is found (`SCRIMMAGE_FREECAD_CMD`, then `freecad.cmd`,
`FreeCADCmd`, `freecadcmd` on `PATH`). The `freecad_gui` tests open a real FreeCAD window and run only with
`SCRIMMAGE_FREECAD_GUI=1`. Fixture Assemblies are built at test time by `tests/freecad/make_fixtures.py`. In CI the
`freecad` job downloads the pinned FreeCAD AppImage, extracts it (`--appimage-extract`) and points
`SCRIMMAGE_FREECAD_CMD` at the extracted `usr/bin/freecadcmd`.

### Panel checklist

A manual pass over the Scrimmage task panel in the FreeCAD GUI. `tests/freecad/gui_smoke.py` automates the same
steps (run it with `SCRIMMAGE_FREECAD_GUI=1 .venv/bin/python -m pytest tests/test_freecad_panel.py -k gui_smoke`; it
opens a FreeCAD window for a few seconds, and `SCRIMMAGE_GUI_PNG=/path/shot.png` keeps its screenshots). Do the steps by
hand after changing the panel, and whenever FreeCAD is upgraded.

1. **Open the `arm` fixture.** Build it with `tests/freecad/make_fixtures.py` (`build("arm", path)`, for example from
   FreeCAD's Python console) or open any saved Assembly. Switch to the **Scrimmage** workbench and click
   **Scrimmage part**. The Tasks tab shows five sections: Bodies, Joints, Gyro, Mounts, Export.
   - Bodies lists `Base` (0.216 kg) and `Arm` (0.324 kg); selecting a body row selects its parts in the 3D view.
   - Joints lists `Hinge`, Revolute, role `tree`, limits -30° … 120°.
   - Mounts lists `top` from the `mount_top` coordinate system.
2. **Add a motor.** Joints → Add motor; rename the slot `pivot`, choose a motor, set the gear ratio to 50. The list
   shows `pivot — <motor> on Hinge`. The spool radius stays grayed out (it applies only to Slider joints).
3. **Add a mount by picking.** Click the arm's top face in the 3D view, then Mounts → Add from selection. A mount
   `Arm_mount` appears at `(150, 10, 20) mm, z axis (0, 0, 1)` in the arm's frame. Try a straight edge or a vertex:
   the section explains what to pick instead. A circular edge or a cylindrical face gives its center and axis; such an
   axis has no inside or outside, so it points along whichever of the part's own x, y or z it is closest to, positive
   side (rotate the mount in the robot config if you need the other way).
4. **Override a mass.** Bodies → the `Arm` part's Override kg: 2.5. The `Arm` body's mass changes to 2.500; set it
   back to — to use the computed mass again. Mark a part `wheel` and check its Friction box becomes editable. Each
   change is one Edit → Undo step. An undo or redo of a settings change closes the panel (the report view says
   "settings changed outside the panel"); re-open it to see the restored settings. It never overwrites them.
5. **Export.** Export → choose a new or empty folder (or one holding an earlier export) and click Export. The box
   shows the summary: bodies `Base, Arm`, joint `Hinge`, slot `pivot`, mounts `top, Arm_mount`, total mass
   2.716 kg. Export into a folder that holds other files: the box lists the problem and nothing is written.
6. **Re-open.** Close the panel, save the document, close it and open it again. Open the panel: the slot, the mount,
   the override and the export folder are all still there. Close the document while the panel is open: the panel
   closes with it.
7. **Re-export.** Click Export again: the same summary, and the folder is replaced. Close the panel, delete the `Hinge`
   joint, open the panel and export again: the summary warns that slot `pivot` was on a joint that no longer exists
   and drops it (the panel reads the Assembly when it opens, so re-open it after editing the Assembly).

## Inventor

The add-in, the exporter and the add-in's own installer are C# (.NET 8), in `inventor/`. Their builds are committed in
`inventor/dist/`, so a checkout and the Windows installer need no Visual Studio or .NET SDK.

### Building the Inventor add-in

```bash
python tools/build_inventor.py
```

It builds `inventor/ScrimmageInventor.sln` and copies the add-in, the console exporter (`scrimmage inventor export`
runs it) and `ScrimmageInventorSetup.exe` into `inventor/dist/`. It needs the .NET 8 SDK (or later) and Inventor 2025
or newer installed, for Inventor's interop DLL, which is referenced from the install and never copied into `dist/`.
`dist/BUILT_AGAINST.txt` names the Inventor it was built against and the sources' hash; `tests/test_inventor_dist.py`
fails when the C# changed without a rebuild.

The add-in is built against the oldest Inventor installed on the computer that builds it. It has been built and
checked with Inventor 2027 only ([#298](https://github.com/Altainia/scrimmage/issues/298)). On Inventor 2025 and 2026 the add-in asks .NET for its own Inventor's
interop in place of the newer one it was built with. If it doesn't load there, rebuild it on a computer with that
Inventor installed (or pass `-p:InventorInteropDir=<that Inventor's Bin\Public Assemblies>`) and install it again.

### The Inventor installer's switches

`ScrimmageInventorSetup.exe` also runs without its window, for the Windows Apps list and the tests:

- `/install [--to DIR] [--key NAME] [--home DIR] [--cad PATH]`
- `/remove [--to DIR] [--key NAME] [--home DIR]`
- `/status --out FILE [--to DIR]`

It exits 0 when done, 3 when Inventor is running (nothing changed), and 2 on bad use or a failed write.

### Tests and hand checks

The exporter's results on a team's mechanisms, part by part, are in `tests/inventor/expected.md` (still a draft for a
student to check). The buttons themselves can't be tested automatically, as they need an Inventor restart: the
checks to do by hand after a change to the add-in are in [#298](https://github.com/Altainia/scrimmage/issues/298).
