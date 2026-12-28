# Inventor add-in: design

## Context

Scrimmage turns CAD into part folders in two ways today: the FreeCAD add-on (`docs/freecad.md`, spec
`2026-10-12-freecad-exporter-design.md`), which writes a part folder from a FreeCAD Assembly's joints, and the
Part tab (`docs/part-tab.md`, `scrimmage/cad/`), which reads a STEP or STL export in the browser, guesses bodies,
and lets the student say what moves, what it weighs, and where motors, sensors and mounts go. Its choices live in
`<name>.import.toml` (`scrimmage/cad/settings.py`).

Students on the team, and on most FRC teams near it, do their CAD in Autodesk Inventor. Until now nobody working on
Scrimmage had an Inventor license, so Inventor work could only reach Scrimmage as STEP. A STEP file loses what the
Inventor assembly knows: how the parts are connected, the materials and masses Inventor computes, and stable part
identities for re-exporting. The next build season starts in about a month (early January 2027). The add-in has to
be usable by then.

Nobody on the team runs Scrimmage yet, so the workflow this sets up becomes the team's habit: CAD in Inventor, one
button, finish the part in Scrimmage's Part tab.

### What the team's CAD looks like (surveyed 2026-12-03)

Six student mechanism assemblies from last season (`Chassis Flash Drive` on this machine: intake rack and pinion,
launcher, flywheel, "Weenie Rollers", the shooter) were opened through the Inventor API:

- **No Inventor Joints anywhere.** Every part is placed with assembly constraints: Mate (by far the most: 36 to 101
  per assembly), Flush, Angle, Tangent, and in the shooter three Rotate-Rotate motion constraints (gears) and one
  custom constraint.
- One grounded part per assembly.
- Subassemblies are rare and shallow (a Design Accelerator spur-gear set, one level). Vendor models (WCP swerve,
  AndyMark climbers, the kitbot) are nested deeper.
- 20 to 55 parts per mechanism. Reading all constraints and parts through COM took under a second each.
- The full-robot assembly (`Assembly Bottom Mounted Rebuilt.iam`, 21 MB) failed to open through the API with a
  generic error. Not investigated; the add-in runs on whatever document the student already has open.

Machine: Inventor Professional 2027 (Education), .NET SDK 9, FreeCAD 1.1, no Visual Studio.
`Autodesk.Inventor.Interop.dll` is in `C:\Program Files\Autodesk\Inventor 2027\Bin\Public Assemblies`.

### Decisions made with the user

- **Approach B** (below): a thin Inventor add-in that hands the assembly to the Part tab.
- **Suggest, then confirm:** the add-in works out moving groups and axes from the constraints and proposes them;
  the student confirms or corrects each in the Part tab. Nothing guessed is silently trusted.
- Students will install Scrimmage on the computers they do CAD on.
- **Where parts go:** the computer's team CAD folder (`{cad}`, `scrimmage/teamfolders.py`) when one is set, else
  beside the assembly (details under "Into the Part tab").
- **Release order:** the first usable version sends bodies, materials, masses and stable piece keys (already better
  than STEP); joint suggestions come next. If joint suggestions aren't good enough by January, the add-in ships with
  fewer suggestions, not later.

## Goals

1. A student with a mechanism assembly open in Inventor presses **Send to Scrimmage** and the Part tab opens with
   that mechanism already split into bodies, with suggested hinges and slides (anchor, axis), gear/belt/rack
   couplings, and each piece's Inventor material and density filled in.
2. Every suggestion is marked as one until the student confirms it, and the Part tab's checklist lists the
   unconfirmed ones.
3. Sending again after a CAD change keeps every choice the student made in the Part tab (the existing re-import
   rules), with piece identities taken from Inventor rather than guessed from geometry.
4. Suggestions are right for the team's real mechanisms: on the surveyed flywheel, rollers, launcher, shooter and
   rack and pinion, every joint the student would have to make is suggested, and fixed hardware (spacers, bolts,
   washers, shafts spinning in their own bore) is not suggested as a joint. What "right" is for each mechanism is
   written down first (`tests/inventor/expected.md`, not committed with the CAD): drafted from what Inventor lets
   you drag in each assembly, then confirmed by the user or a student. Goal 4 guides the work but does not block
   release (see Release order).
5. Installing it is one command on a computer that has Scrimmage: `scrimmage inventor install`.

## Non-goals

- A panel inside Inventor for motors, sensors and mounts (the Part tab does that; a native panel can come later and
  reuse the same constraint reader).
- Reading Inventor Joints well. They are read (they are easier than constraints: each says its own motion) but the
  surveyed team doesn't use them; they get the same suggestion treatment and no extra polish.
- Writing anything back into the Inventor document. The add-in reads; it never saves or changes the `.iam`.
- Inventor 2024 and older (they load .NET Framework 4.8 add-ins; 2025 and later load .NET 8). Students get the
  current Education release free.
- Vault, Inventor's iLogic, Design Accelerator parameters (a gear set is read as parts and its motion constraint).
- Full-robot assemblies as one part. As in the Part tab today, one send is one mechanism; the Part tab can still
  split it into several parts.
- macOS (Inventor is Windows only).

## Approaches considered

- **A. Native add-in with its own panel** (the FreeCAD add-on rewritten in C#: read, group, mass, panel, TOML
  writer). Students never leave Inventor and need no Python. Rejected for this season: it rewrites ~2,500 lines of
  tested logic in a second language, keeps two copies in step, and is the most work for a one-month deadline.
- **B. Thin add-in feeding the Part tab** (chosen). The add-in extracts facts; Scrimmage (Python, tested without
  Inventor) turns them into suggestions; the Part tab, which already does bodies, joints, motors, sensors, mounts,
  the checklist, Undo, re-import and Try it, does the rest. Costs: students finish in a browser and need Scrimmage
  installed.
- **C. Python driving Inventor through COM, no add-in.** Works (the survey used it), but there is no button in
  Inventor, and it needs Inventor already running and the right document active. Kept only as the test harness.

## Design

### The split: the add-in extracts, Python decides

The C# add-in only reads facts out of Inventor and writes them to an export folder. All grouping and suggestion
logic is in Python under `scrimmage/cad/`, so it is tested with pytest from recorded exports, with no Inventor.
This is the builder's main lever on quality: when a suggestion is wrong on a real assembly, the fix is in Python
with a recorded export as the regression test.

### The add-in (`inventor/`)

```
inventor/
  ScrimmageInventor.sln
  ScrimmageInventor/            C# class library, net8.0-windows, references Autodesk.Inventor.Interop
    AddInServer.cs              ApplicationAddInServer: ribbon button in the Assembly environment
    Extract.cs                  document -> export model
    Geometry.cs                 constraint entity geometry (planes, axes, points), facets
    Export.cs                   writes the folder; launches Scrimmage
    Scrimmage.Inventor.addin    the add-in manifest
```

- **Button:** one button, **Send to Scrimmage**, on a Scrimmage panel of the Assembly tab (and Tools). Enabled when
  the active document is an assembly. Shows Inventor's progress bar while it reads.
- **Export folder:** `<assembly folder>\<assembly name>.scrimmage-inventor\`, replaced on each send (written to a
  temporary folder beside it, then renamed in, as the FreeCAD add-on does). It holds `inventor.json` and
  `meshes/*.stl`.
- **Then:** it runs `scrimmage edit "<export folder>"` and returns. If Scrimmage isn't found it says how to install
  it (`docs/inventor.md`) and leaves the export folder in place.
- **Finding Scrimmage:** `scrimmage inventor install` writes the full path of the `scrimmage` executable it was run
  from into `settings.json` next to the installed add-in. Failing that, `scrimmage` on `PATH`.
- **Units:** Inventor's API works in centimeters, kilograms and radians; everything written is meters, kilograms,
  kg m^2.
- **Safety:** reading only. No document is saved, modified or closed; `SilentOperation` is not touched.

### `inventor.json` (the export, format 1)

All coordinates are in the top assembly's space, meters.

- `format`, `inventor_version`, `assembly` (display name, full file path), `units_note`.
- **`pieces`:** one per leaf part occurrence (inside subassemblies too): `key` (the occurrence path of names,
  `"Shooter:1/Spur Gears:1/Gear1:1"`, stable across sends while the student doesn't rename), `name`, `part_file`,
  `group` (enclosing subassembly keys), `transform` (4x4), `mesh` (file under `meshes/`, one per part file, in
  that part's own coordinates, so 40 identical bolts are one mesh), `material` (Inventor material name),
  `density` (kg/m^3), `mass`, `com`, `inertia` (from Inventor's MassProperties, in assembly space),
  `mass_overridden` (the part's iProperties mass was typed in), `grounded`, `suppressed`, `content_center` (a
  Content Center part: bolts, nuts, washers).
- **`constraints`:** every assembly constraint at every level: `name`, `type` (mate, flush, angle, tangent, insert,
  rotate_rotate, rotate_translate, other), the two pieces it connects (piece keys; a constraint to a subassembly's
  work feature names the subassembly), each entity's geometry (`plane` point+normal, `line` point+direction,
  `cylinder` axis point+direction+radius, `circle` center+normal+radius, `point`, `cone`, `sphere`, or `unknown`),
  `offset`/`angle`, `solution` (mate/flush/opposed/aligned where Inventor says), `suppressed`, and for motion
  constraints `ratio` or `distance` and direction.
- **`joints`:** any Inventor Joints, with type, the two pieces, origin and axis, limits (from the joint's zero),
  `position` (where the joint is now, from its zero; null when Inventor doesn't say) and `locked` (Inventor's Lock).
- **`dof`:** per piece, Inventor's own degrees of freedom relative to ground (`GetDegreesOfFreedom`: translation
  and rotation directions, center). Used as a cross-check, not the source of truth.
- **`problems`:** what the add-in couldn't read (a missing reference, a constraint whose geometry it didn't
  recognize), each naming the occurrence or constraint.

### The suggestion engine (`scrimmage/cad/inventor.py`, pure Python + numpy)

From `inventor.json` to a proposed body split, joints, couplings and loops:

0. **Rigid subassemblies stay rigid** (as they do when dragged in Inventor): a subassembly not marked Flexible is one
   unit, and its internal constraints are not used. Its pieces still go to the Part tab
   individually, all in one body. A rigid subassembly with motion constraints or Joints inside gets a note
   suggesting the student make it Flexible in Inventor. `inventor.json` records each subassembly's `flexible` flag.
1. **Rigid groups, from the whole assembly at once.** Using instantaneous (linearized) kinematics at the current
   pose, every unit (piece, or rigid subassembly) has an unknown six-component twist; the grounded unit's is zero.
   Each constraint adds rows on the relative twist of the two units it joins (mate plane-plane removes the normal
   translation and two rotations; axis-axis removes four; insert removes five; point-plane one; angle one rotation;
   tangent as its geometry implies). The null space of all rows together is the assembly's remaining motion. Units
   that never move relative to each other in any of it are rigidly joined. This is solved for the whole assembly,
   not pair by pair, so a ring of constraints (a four-bar, a stack of spacers) that locks pieces no single pair
   locks is read correctly.
2. **Freedom that doesn't matter.** A remaining spin of a piece about its own axis of symmetry (a spacer, bolt,
   washer, round shaft in a bore, a pulley on a hex shaft that the student didn't clock) is dropped, so it joins
   its neighbor. The Part tab's hardware rule (`cad/bodies.py`) and `content_center` also fold hardware in.
   Pieces left floating (no constraints) join the nearest body with a note, as unconnected FreeCAD components do.
3. **Joints.** Grouped bodies, joined to each other with one remaining rotation are a suggested hinge (anchor and
   axis from the constraint geometry); one remaining translation is a suggested slide. Coaxial neighbors that would
   each spin about the same axis (a wheel and its shaft) are one body. Two or more freedoms, or a screw motion, is
   not suggested: the bodies are listed in a note asking the student to pick ("these move together loosely in
   Inventor; say how they move").
4. **Tree and loops.** Breadth-first from the grounded piece's body, as the FreeCAD add-on does (`tree.py`): a hinge
   that closes a ring becomes a `[[loop]]` pin.
5. **Couplings.** Rotate-Rotate between two suggested hinges → a gear (opposite sense) or belt (same sense, as
   Inventor's "reverse" flag says) coupling with Inventor's ratio. Rotate-Translate → rack and pinion. A motion
   constraint between pieces that aren't on suggested joints is a note.
6. **Inventor Joints**, when present, are taken at their word for the pair they connect (rotational → hinge,
   slider → slide, rigid → same body; cylindrical → hinge with a note that it slides too; ball, planar → note).
   A joint's limits become the range less its `position`, since the import file measures a range from where the
   CAD shows the part. A locked joint still gives its hinge or slide, with a note; Inventor's `dof` is compared
   with the motion solved with locked joints held, as Inventor holds them.

Inventor's `dof` is compared with the result: where Inventor says a piece can still move and the engine made it
rigid (or the reverse), a note says so. The builder decides whether disagreement should ever override the engine.

### Into the Part tab

- **A new source kind, `"inventor"`** (`cad/source.py`): `load_source` on a folder containing `inventor.json`
  reads the pieces (meshes transformed into assembly space), keeping Inventor's keys, names and subassembly groups.
  `scrimmage edit <folder>` treats such a folder as a CAD source, not a plugin-made part folder.
- **First import** seeds the import file from the engine instead of `default_bodies`: bodies, joints with anchor
  and axis, couplings, loops. Each piece gets its Inventor `material` mapped to a Part tab material where the names
  match (an Inventor "Aluminum 6061" → aluminum; the builder writes the table), else `custom` with Inventor's
  density. Inventor's "Generic" and "Default" materials, which vendor STEP parts arrive with, count as not chosen
  (the checklist already asks about those). A part whose mass was typed in Inventor's iProperties gets that mass.
- **Default frame:** Y up (Inventor's default), front unchanged; the student fixes it as today.
- **Marking suggestions:** a suggested joint, coupling or loop carries `suggested = true` in the import file
  (`JointSettings`, and the coupling/loop dicts). The checklist gets one item per suggested joint ("Check the hinge
  Scrimmage guessed from Inventor: flywheel turns about …"), the 3D view shows the axis, and the Inspector has
  **Looks right**. Confirming, or changing the joint in any way, clears `suggested`. Building a part with
  unconfirmed suggestions is allowed, with a warning, like other checklist items.
- **Where it is written:** the import file and built part folders go in `{cad}/parts/` when the computer has a CAD
  team folder set, else in `parts/` beside the assembly; then the Part tab shows a one-line tip on setting the CAD
  folder. The add-in passes the folder to `scrimmage edit` (a new option, or `--robot` when one is remembered; the
  builder picks).
- **Sending again:** opening an Inventor source whose `inventor.json` is newer than its import file re-imports
  automatically (today the student would have to press Import again). Pieces are matched by Inventor key first,
  fingerprints second. Student choices win. A new piece that the engine puts rigidly with an existing body's pieces
  joins that body; other new pieces get the engine's grouping, and joints are suggested only for bodies new in this
  send. Anything the engine would now suggest differently for an existing body is a note, never a change. Each send
  opens a new tab as `scrimmage edit` does today; a tab still open on the same import file sees the change and
  reloads under the Part tab's existing version rule.
- **Notes from the engine** (loose pieces, multi-freedom groups, unread constraints, `problems`) go in the
  checklist as information items.

### `scrimmage inventor` commands (`scrimmage/inventor_tools.py`)

- `scrimmage inventor install`: copies the built add-in (shipped prebuilt in the repo or the wheel, so students
  need no .NET SDK) into `%APPDATA%\Autodesk\ApplicationPlugins\Scrimmage.bundle` (or Inventor's per-user Addins
  folder), writes `settings.json` with this Scrimmage's path, and says to restart Inventor. Errors clearly on a
  non-Windows computer or with no Inventor 2025+ installed.
- `scrimmage inventor uninstall`: removes it.
- `scrimmage inventor export ASSEMBLY.iam OUT_DIR`: drives a running (or started) Inventor through COM to write the
  same export without the button. For tests and debugging; it opens the file read-only and closes it unsaved.

### Building and shipping the add-in

`dotnet build` against the interop DLL found in the local Inventor install (the DLL is Autodesk's and is not
committed). The built add-in DLL and `.addin` manifest are committed (or packaged) so `scrimmage inventor install`
works on a student laptop without the SDK. A `tools/` script rebuilds it, and a test checks the committed build is
not older than its sources' last change (the builder picks the mechanism).

## Failure handling

| Situation | Behavior |
|---|---|
| Active document isn't an assembly | Button disabled; tooltip says to open an assembly |
| No grounded part | Export proceeds; the Part tab's checklist says to pick the base body, naming the guess |
| A reference is missing (part file not found) | Export proceeds without it; listed in `problems` and the checklist |
| Constraint geometry not recognized | Constraint skipped; a note names it and the two parts |
| Pieces that move with 2+ freedoms | No joint suggested; a note asks the student to say how they move |
| Scrimmage not found | Message with the install command and doc link; the export folder is kept |
| Export folder exists but isn't an export | Error; nothing written (same rule as the FreeCAD add-on) |
| Inventor too old (pre-2025) | `scrimmage inventor install` refuses, naming the version needed |

## Testing

- **Fixture assemblies built by script** (`tests/inventor/make_fixtures.py`, through COM, like
  `tests/freecad/make_fixtures.py`): an arm on a pivot (mate + insert), a flywheel on a shaft with spacers and
  unclocked pulleys, a two-stage slide, a four-bar, a gear pair and a belt with Rotate-Rotate, a rack and pinion with
  Rotate-Translate, an under-constrained pair, an assembly with Inventor Joints. Their exports are recorded
  (`inventor.json` + meshes) and committed as test data.
- **Python tests without Inventor** run on every CI: the engine on each recorded export (groups, joint kinds,
  anchors, axes, couplings, loops, notes), the source loader, seeding, `suggested` handling, re-import by key.
- **`inventor` pytest marker** (skipped when Inventor 2025+ isn't installed or `SCRIMMAGE_SKIP_INVENTOR=1`):
  rebuild the fixtures, export through `scrimmage inventor export`, and compare with the recorded exports.
- **The team's real assemblies** are the acceptance check (goal 4): run locally, results written up in the plan's
  final task; their exports are not committed (student work).
- The button and the hand-off are checked by hand (a short checklist in `docs/inventor.md`).

## Docs

- `docs/inventor.md`: install, the button, what the suggestions are and how to confirm them, constraints that help
  the suggestions (and what to do when a mechanism moves loosely), sending again, troubleshooting.
- `docs/part-tab.md`: the Inventor source and the suggested-joint checklist items.
- `docs/getting-started/bring-your-cad-in.md`: Inventor students start with the button.
- README: one line under CAD.

## Calls made while writing this (not asked of the user)

- The add-in only extracts; all suggestion logic is Python, tested without Inventor.
- Rigid subassemblies stay rigid, with a note when one has motion inside.
- The kinematics are solved for the whole assembly at once.
- A second send re-imports automatically when the Part tab opens; nothing is changed in existing bodies without the
  student.
- Inventor 2025 and later only.
- Y up as the default frame for an Inventor source.

## Left to the builder

- The exact constraint-to-rows table and the symmetry test for "spin that doesn't matter".
- The Inventor material name → Part tab material table.
- Ribbon placement and icon; the progress display.
- How the committed add-in build is kept in step with its sources.
- Whether `inventor.json` meshes are STL or a denser format.
