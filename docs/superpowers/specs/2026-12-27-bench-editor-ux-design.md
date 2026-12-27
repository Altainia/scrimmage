# Bench shape editor: view, handles and a cleaner inspector

## Why

The Bench tab's shape editor ("Edit shape", `scrimmage/assembler/static/bench_edit.js`) is where a student builds a
mechanism idea from wheels, plates, bars, hoods, inlets and outlets. The owner, a team mentor, built an idea in it
and found it hard to read and slow to change:
- the view doesn't orbit the way the other tabs do;
- nothing shows which way X, Y and Z point;
- every change is typed into boxes;
- the inspector is a long, flat list with help text under every field and fields that don't apply;
- the shaft/wheel relationship is invisible;
- several fields behave oddly.

Success: a student can open a blank idea, place and size shapes by dragging in 3D, always know which axis a number
means, and read the inspector at a glance.

## Goals

1. **View**
   - Orbit, pan and zoom about the point under the cursor, as the Part and Robot tabs already do.
   - An X/Y/Z axis display.
   - Hovering or focusing an axis-tied field marks that axis on that shape in 3D.
2. **Handles** on the selected shape: face squares to resize, arrows to move, rings to turn, with a live value
   label. Ctrl+drag a face resizes it; Shift+drag a face moves the shape along that axis.
3. **Shafts as folders**
   - The Parts list nests each shaft's wheels and belts under it.
   - A shaft is drawn in 3D as a rod along its axis and can be picked.
4. **Velocity mode switch**
   - Either X, Y, Z components with the total speed shown, or speed + angle up + angle left.
   - The switch sits on the right of the field's label row.
5. **A cleaner inspector**
   - Help behind a circled "?".
   - Fields grouped with separators.
   - Fields shown only when they apply (by shaft control).
   - Every "(not set)" says what it means.
   - A pass over every entry kind's fields.

### 6. Hide, show and hover in the Parts list
- **Hide and show:** as the Part tab does (PR #99).
  - Hovering a row in the Parts list shows an eye button. Clicking it hides that entry's shape in 3D; clicking a
    shaft's eye hides the shaft and everything on it.
  - Hidden rows are dimmed and keep a crossed-out eye.
  - The view has **Hide** (the selected entry) and **Show all** buttons.
  - Hidden shapes aren't drawn and can't be clicked, so a click reaches what's behind them.
  - Hiding changes only the view, never the file. It's kept per idea in sessionStorage until the tab closes.
  - A hidden entry selected from the list still shows its inspector, and its handles are off while it's hidden.
- **Hover hint:** hovering a row in the Parts list highlights that entry's shape in 3D, with the same hover tint as
  hovering it in the view (the Part tab's behavior, PR #98). A shaft row highlights its rod and its wheels. An entry
  with no shape (piece, run) highlights nothing. Hovering a shape in 3D highlights its row in the list, so the link
  goes both ways.

## Non-goals

- No change to the bench file format: every edit writes the same keys as today.
- No change to physics.
- No multi-select, snapping to other shapes or alignment tools.
- No gizmo for entries without a shape (piece, run, flight), apart from shafts, which get a rod.
- Bench only: the Part tab's own editor is not touched.

## Anti-goals

- Handles that fight the camera, so that a drag meant to orbit moves a shape, or the reverse.
- An inspector that shows settings with no effect. The inspector is an honest view of what the idea means, not a
  one-to-one view of the file: a setting that doesn't apply is hidden even when the file holds a value for it.
- Any way the 3D drag and the inspector boxes can disagree about a value.

## Constraints

- Builds on the bench editor bug-fix branch (`bench-editor-fixes`: stale error after correcting a value, symmetric
  +/- steps, wider min/max, a proportional default inlet). That merges first. Its per-field step/min/max become the
  handles' snap steps and limits.
- Field metadata lives in `scrimmage/bench/fields.toml` (help, unit, choices, default), loaded by
  `scrimmage/bench/fields.py`. New metadata (group, when it shows, what "not set" means, axis) goes there too. Don't
  hard-code it in JS.
- three.js with the vendored OrbitControls. `orbitpivot.js` `cursorOrbit(controls, root)` gives the Part and Robot
  tabs' about-the-pointer orbit. In it, left-drag with Shift or Ctrl pans, and the right button pans.
- Every edit goes through the existing `setKey`/`editOp` path, so Undo/Redo and the file stay the single source of
  truth. A drag sends one edit when it ends; values while dragging are a local preview.
- i18n for every new word (`t()`), in American spelling. Lengths show in the Units setting (in. or mm), angles in
  degrees.
- Works with mouse and trackpad. Every handle action can also be done with the inspector's boxes, for keyboard users.

## Approaches considered

**Shaft and wheels.**
- A, chosen by the owner: shafts as folders in the Parts list, with the shaft drawn as a rod.
- B, rejected: the shaft's settings inside each wheel. Wheels often share a shaft, so editing one wheel would
  silently change the other.
- C, rejected: one shaft per wheel. It changes the file format and every idea that shares a shaft.

**Direct editing.**
- A, chosen by the owner: visible handles (face squares, axis arrows, rings) plus Ctrl/Shift face-drag shortcuts.
- B, rejected: modifier drags only. Students can't discover them, right-drag is already pan, and Alt+drag is taken by
  some Linux desktops.

**Velocity mode.**
- A, chosen by the owner: speed + angle up + angle left.
- B, rejected: speed + a share per axis. The shares are harder to picture than an angle.

## Design

### 1. View
- **Orbit about the pointer:** use `cursorOrbit` on the editor's OrbitControls, as the Part tab does. Scroll zooms
  toward the cursor.
- **Axis display (my call):**
  - A small triad in the bottom-left corner of the 3D view: red X, green Y, blue Z, each labeled. It turns with the
    camera and isn't pickable.
  - The labels say "X forward", "Y left" and "Z up" if that's how the bench frame reads in docs/bench.md. Check the
    doc's frame and use its words.
- **Axis marker on hover or focus:**
  - When the pointer is over, or focus is in, a field tied to an axis, the view draws a marker on that entry's shape
    in the axis color.
  - Fields tied to an axis: a vector component box (center x/y/z, size x/y/z, rot_deg x/y/z, velocity x/y/z, axis)
    or a length that runs along an axis (diameter, width, length).
  - The markers:
    - for a center component, an arrow along that axis from the shape's center;
    - for a size component, a dimension line across the shape along that axis;
    - for a rotation component, a ring about that axis;
    - for a diameter or width, a dimension line across the wheel or bar.
  - The entry's shape is also highlighted, as hovering it in the Parts list does today.
  - Each field row declares its axis in fields.toml metadata (for example `axis = "x"` per component, or
    `measures = "diameter"`), so JS stays generic.

### 2. Handles
- **What shows on the selected shape** (plate, bar, hood, wheel, inlet, outlet, CAD part):
  - Move arrows: three, one per axis, from the center, in the axis colors.
  - Turn rings: one per axis the shape's rotation keys can set. A wheel turns via `axis`, a bar via its two ends,
    and so on. Map each kind to the keys a turn changes; where a kind can't turn about an axis, no ring.
  - Face squares: one per face whose size a key controls (a plate's six faces, a box inlet's or outlet's six faces).
    For a wheel, the rim resizes the diameter and a side face the width. For a bar, an end resizes the length.
    Shapes whose size isn't a plain box key get only what maps cleanly.
- **Resize:** dragging a face moves that face only; the opposite face stays put. So both the size key and the center
  key change in one edit, and Undo takes both back.
- **Live label** beside the pointer while dragging, for example "width 4.25 in", "x 12.50 in" or "rot y 30°", in the
  Units setting.
- **Snapping:** Shift snaps to the field's step from the bug-fix branch (for example 0.25 in or 5 mm, 5°). The
  field's min and max clamp the drag. A value the loader would refuse is never sent.
- **Gesture precedence** (fixes "fights the camera"):
  1. A press on a handle edits.
  2. Ctrl or Shift + press on a face of the selected shape edits: Ctrl resizes that face, Shift moves the shape along
     that face's axis.
  3. Everything else goes to the camera, as today: left orbits, Shift/Ctrl-left and right pan, the wheel zooms.

  So Ctrl/Shift-drag on empty space or another shape still pans.
- **Handle size:** constant on screen (about 12 px squares, 60 px arrows), whatever the zoom.
- **Hover:** hovering a handle highlights it and shows a tooltip such as "Drag to resize (Ctrl+drag a face)".
- **One edit per drag:** the drag previews locally and sends one `setKey`/`editOp` edit on release. Esc during a drag
  cancels it.
- **Included entries** (read-only, from another file) show no handles.

### 3. Shafts as folders
- **The Parts list:**
  - Each `[shaft.<name>]` is a row with a disclosure triangle, and under it, indented, the wheels and belt plates whose
    `shaft` names it.
  - A wheel or belt naming a shaft that doesn't exist sits at top level with its usual error.
  - Shafts with nothing on them still list.
  - Other entries stay at top level, in today's order.
  - Selecting a nested wheel works as today.
- **3D:** a shaft is drawn as a thin rod along its wheels' common axis, spanning its wheels plus a small margin. It
  takes the shaft color when selected or hovered, and clicking it selects the shaft. A shaft with no wheels has no
  axis to draw, so no rod.
- **Add:** "Add wheel" while a shaft is selected puts the wheel on that shaft.
- **A wheel's inspector** shows its shaft as a link-like select ("on shaft: bottom ▸"); the arrow selects the shaft.

### 4. Velocity mode switch
- **Which fields:** every `velocity`-like vector (inlet `velocity`, and any other velocity key in fields.toml; mark
  them with metadata, for example `vector = "velocity"`).
- **The switch** sits on the right end of the label row: a two-part toggle "X, Y, Z | Speed + angles".
- **X, Y, Z mode:** the three component boxes, with a read-out under them, "speed 3.00 m/s".
- **Speed + angles mode:**
  - Boxes for speed (m/s), up (degrees above level, −90..90) and left (degrees left of +X, −180..180).
  - A read-out under them: "x 2.82, y 0.00, z 1.03 m/s".
  - Changing speed keeps the direction, and changing an angle keeps the speed.
  - At speed 0 the angles keep their last values, and the direction can't be derived from a zero vector. The angles
    then come from the last non-zero vector, else 0/0.
- **What's saved:** both modes write `velocity = [x, y, z]`. Components round to 0.001 m/s, so a round trip may move
  an angle by under 0.1°. That's acceptable; don't store the angles.
- **Remembered mode:** per field, in sessionStorage. The default is X, Y, Z.

### 5. Inspector cleanup
- **Help behind a "?":**
  - Each field's help text moves behind a small circled "?" button after the label.
  - Hover or focus shows it as a popover; click toggles it for touch.
  - The popover is the field's description (`aria-describedby`), so screen readers still read it.
  - Error and warning text stays visible under the field, as today.
- **Groups:**
  - Fields carry `group` in fields.toml, and the inspector draws each group with a thin separator and a small
    heading.
  - The groups per kind are my call, made by reading every key. For example:
    - shaft: Motor (motor, count, gearing) · Control (control, target_rps, voltage, kP, kS, kV, limits) · Inertia
      (wheel_inertia, added_inertia) · Coupling (coupled_to, ratio);
    - a hood (curve): Arc (start_deg, end_deg, radius…) · Placement · Surface;
    - plate: Placement (center, rot_deg) · Size · Surface (material) · Role (role, shaft, pulley_diameter,
      surface_speed).
  - Write the full table in the plan.
- **Shown when it applies:**
  - Fields carry `shown_when` in fields.toml, for example `shown_when = { control = ["speed"] }` for target_rps, kP,
    kS, kV and the limits.
  - shaft.control drives these:
    - `speed` shows target_rps, kP, kS, kV and the current limits;
    - `voltage` shows voltage;
    - `free` shows neither;
    - coupled_to hides motor, control and the motor's group; a coupled shaft has no motor of its own.
  - Belt-only plate fields show only when role = belt. Any other such dependency found in the pass works the same
    way.
  - A field that doesn't apply is hidden even if the file holds a value for it (owner's ruling: the inspector shows
    what the idea means, not every line of the file). If a hidden value makes the idea invalid (for example
    target_rps left in a hand-written file with control = free), its error shows on the visible field that rules it
    out ("control: free can't have target_rps; switching control removes it"), so it is never silently broken.
- **What "not set" means:**
  - Every choice field's empty option says what happens. For example, shaft.control's empty option reads "(not set:
    from the keys below: speed if target_rps, voltage if voltage, else free)", from fields.toml metadata `unset =
    "..."`.
  - Where "not set" behaves exactly like one of the choices, say so ("(not set: same as free)").
  - coupled_to's empty option is "(not coupled)". ratio shows only when coupled_to is set.
- **The pass:**
  - Go through every key in fields.toml, for piece, shaft, wheel, plate, bar, curve, inlet, outlet, cad, run, flight,
    sweep and bench.
  - Give each a group, an axis where one applies, `shown_when` where it depends on another key, and an `unset`
    wording for every optional choice.
  - Tighten help text that restates the label.
  - The plan lists every change.

## Calls made after review (mine, settled for the builder)

1. **Switching a mode adds and removes its keys in one edit.** The session refuses edits that leave the idea invalid,
   and some keys are valid only together:
   - control = voltage needs `voltage`;
   - role = belt needs `shaft` and `pulley_diameter`;
   - coupled_to forbids `motor` and `control`.

   So choosing a control, a plate role or a coupling sends one edit that sets the choice, seeds the keys it needs, and
   removes the keys it forbids. One Undo takes it all back.
   - Seeds come from `fields.toml` metadata (for example voltage 6 V, target_rps 40, kP 0.5, pulley_diameter from the
     shaft's first wheel or 2 in.).
   - Removed values are remembered for the editor session, so switching back restores what the student typed instead
     of the seed. So nothing typed is lost in a round trip.
   - The server gains an edit op that sets and deletes several keys of one entry atomically, if `editOp` can't already
     do that.
2. **Wheels on a shared shaft stay on its axis line** (the loader requires it):
   - A wheel's own handles move it only along the shaft's axis and resize its diameter and width. It has no turn
     rings, and no move arrows off the axis.
   - To move or turn the whole shaft line, select the shaft (its rod) and use its handles. Move arrows and turn rings
     on the rod carry every wheel and belt on it together, in one edit. That's explicit, because the student picked the
     shaft.
   - A wheel alone on its shaft gets the full set of handles.
   - "Add wheel" with a shaft selected places the new wheel on that shaft's axis line, just past its last wheel.
3. **Snapping is on by default**, to the field's step (from the bug-fix branch), so drags land on round numbers. For a
   value finer than the step, type it in the box. Shift and Ctrl have one meaning each:
   - Shift+drag a face moves the shape along that face's axis;
   - Ctrl+drag a face resizes it (⌘ on macOS, where Ctrl+click is a right-click).

   Dragging a handle needs no modifier.
4. **A ring edits one `rot_deg` component.** Rotations apply about x, then y, then z, so each ring is drawn about its
   axis in the frame that order implies. The y ring is tilted by the x rotation, and the z ring by x then y. The live
   label shows that component ("rot y 30°"), and the hover ring for a rotation field uses the same frames.
5. **Step, min and max come from whatever the bug-fix branch merges.** If it lands as a `limit` kind rather than
   per-field numbers, the handles step adds per-field `step`, `min` and `max` to fields.toml first.

## Left to the builder

- How handles are built in three.js (a TransformControls-like helper of our own, not a new dependency, unless the
  vendored three.js already ships one that fits; check `static/vendor/`).
- The exact pixel sizes, the colors (reuse the theme's axis colors if they exist) and the popover styling, matched to
  the app's CSS and both themes.
- How the axis marker is drawn (arrow, line, ring meshes) and where its labels sit.
- The exact group headings and help wording, within the rules above.
- Test structure. Every behavior above needs a browser test: orbit pivot, triad present, marker on focus, each handle
  kind's edit and Undo, gesture precedence, shaft folders, the velocity switch round trip, the "?" popover, grouping,
  shown_when hiding (with the hidden-value error on the controlling field), unset wording, hide/show and the
  two-way hover hint.

## Order of work

1. The bug-fix branch merges (separate PR).
2. View: orbit about the pointer, the triad, the axis markers.
3. Inspector cleanup, plus the fields.toml metadata the other steps read.
4. Shafts as folders, hide/show and the hover hint.
5. The velocity switch.
6. Handles.

One PR, or one per step if a step grows large.
