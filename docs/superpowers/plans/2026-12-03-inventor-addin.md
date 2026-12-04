# Inventor Add-in Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A **Send to Scrimmage** button in Inventor that hands the open assembly to the Part tab, with bodies,
materials and masses filled in and hinges, slides, couplings and loops suggested from the assembly's constraints for
the student to confirm.

**Architecture:** A thin C# add-in (plus a console exporter sharing its code) reads the assembly and writes an
export folder (`inventor.json` + meshes). Everything that decides anything is Python in `scrimmage/cad/`: a loader
for the export, a kinematics engine that turns constraints into suggestions, and the Part tab's new `"inventor"`
source kind, which seeds the import file and marks suggestions until confirmed.

**Tech Stack:** C# / .NET 8 (`net8.0-windows`), `Autodesk.Inventor.Interop` (Inventor 2025+); Python 3.11+, numpy,
pytest, pywin32 (tests and fixture scripts only); the existing Part tab (vanilla JS in `scrimmage/assembler/static`).

**Spec:** `docs/superpowers/specs/2026-12-03-inventor-addin-design.md`

## Global Constraints

- Inventor 2025 or later only; the add-in targets `net8.0-windows`.
- The add-in and the exporter only read: never save, modify or close a document the student has open; never change
  `SilentOperation` or any Inventor option. (The exporter closes, unsaved, only documents it opened itself.)
- Inventor's API is cm / kg / rad. Everything in `inventor.json` and the meshes is meters, kilograms, kg m^2, in the
  top assembly's coordinates (meshes: in their part's own coordinates, meters).
- Autodesk's `Autodesk.Inventor.Interop.dll` is never committed; the build references it from the local install
  (`C:\Program Files\Autodesk\Inventor <year>\Bin\Public Assemblies`).
- Every word a student reads goes through `i18n.t` / `i18n.tn` with a literal American English source
  (`scrimmage/i18n.py`); British spellings go in `scrimmage/locales/en-GB.json` when one differs.
- Student CAD (the `Chassis Flash Drive` assemblies) and anything exported from it is never committed.
- Release order: Tasks 2-6 make a usable add-in (bodies, materials, masses, stable keys); Tasks 7-11 add
  suggestions. Tasks 2-6 must be complete and merge-ready before Tasks 7-11 start. Task 1 runs alongside (it waits
  on the user) and blocks only Task 11.
- Default frame for an Inventor source: Y up (`RobotFrame("+y", ...)`).
- Where parts go: `{cad}/parts/` when `teamfolders.folders()["cad"]` is set, else `parts/` beside the assembly.

## Review Focus

1. **A part with no solid body** (a sketch-only part, a surface-only vendor part, a suppressed body): the export skips
   its mesh, lists it in `problems`, and the Part tab still opens. Tested in Task 3 (`test_extract_skips_bodiless`)
   and Task 5 (`test_source_missing_mesh_is_problem`).
2. **Names with characters Windows or TOML dislike** (`Gear:1`, `Flywheel Assembly (old)`, `#`, non-ASCII): piece
   keys round-trip through `inventor.json`, the import file and re-import unchanged. Tested in Task 2
   (`test_keys_round_trip_odd_names`).
3. **Sending while the Part tab is open on the same import file:** the open tab reloads under the version rule, and
   no student choice is lost. Tested in Task 5 (`test_open_reimports_when_export_newer`, with a session already
   open).
4. **A mirrored or scaled occurrence** (Inventor mirrors via a negative-determinant transform): mesh winding and
   volume come out positive; mass is Inventor's, not recomputed with a flipped sign. Tested in Task 5
   (`test_mirrored_piece_positive_volume`).
5. **A mechanism with no constraints at all** (parts just placed): no suggestions, one note, nothing crashes; the
   import is the plain default split. Tested in Task 9 (`test_suggest_unconstrained`).

---

### Task 1: The expected-motion list for the team's mechanisms

Goal 4 needs, for each surveyed mechanism, what *should* move. Drafted by script from Inventor's own degrees of
freedom, confirmed by the user before Task 11.

**Files:**
- Create: `tools/inventor_dof_survey.py` (pywin32; attaches to a running Inventor)
- Create: `tests/inventor/expected.md` (the list: no CAD, no exported data)

**Interfaces:**
- Produces: `tests/inventor/expected.md`, one section per assembly (path relative to the flash-drive folder), each
  listing expected bodies (by the parts in them), joints (parent, child, hinge/slide, axis in words), couplings,
  loops, and "not a joint" hardware.

- [ ] **Step 1:** Write `tools/inventor_dof_survey.py ROOT FILE...`: attach with
  `pythoncom.GetActiveObject("Inventor.Application")` + `gencache.EnsureDispatch(o.QueryInterface(IID_IDispatch))`
  (plain `GetActiveObject` fails once the type cache exists: seen 2026-12-03), open each file with
  `Documents.Open(path, False)`, cast to `AssemblyDocument`, print each occurrence's `GetDegreesOfFreedom` result
  (counts and vectors) and every constraint (type, the two occurrences), then `Close(True)`. Set
  `SilentOperation = True` only inside a `try/finally` that sets it back.
- [ ] **Step 2:** Ask the user to open Inventor (the script can't start it: hidden start fails on the licence
  prompt), then run it on the six assemblies in the spec's survey. Expected: a printout per assembly.
- [ ] **Step 3:** Draft `tests/inventor/expected.md` from the printout and from dragging in Inventor where the DOF
  is ambiguous. Mark every line you inferred rather than saw as `(inferred)`.
- [ ] **Step 4:** Send the draft to the user to confirm with a student; record their corrections. This blocks
  Task 11, not the tasks between.
- [ ] **Step 5: Commit** `git add tools/inventor_dof_survey.py tests/inventor/expected.md && git commit -m "Inventor: what should move in the team's mechanisms"`

### Task 2: The export format and its loader

**Files:**
- Create: `scrimmage/cad/inventor_export.py`
- Create: `tests/data/inventor/tiny.scrimmage-inventor/inventor.json`, `.../meshes/*.stl` (hand-written: two cubes,
  one in a flexible subassembly, one mate)
- Test: `tests/test_cad_inventor_export.py`

**Interfaces:**
- Produces (all in `scrimmage/cad/inventor_export.py`):
  - `EXPORT_FILE = "inventor.json"`, `FORMAT = 1`, `EXPORT_SUFFIX = ".scrimmage-inventor"`
  - `is_export(folder: Path) -> bool` (a folder holding `inventor.json`)
  - `@dataclass ExportPiece`: `key: str`, `name: str`, `part_file: str`, `group: tuple[str, ...]`,
    `transform: np.ndarray` (4x4), `mesh: str | None` (path under `meshes/`), `material: str | None`,
    `density: float | None`, `mass: float`, `com: tuple[float, float, float]`,
    `inertia: tuple[float, ...]` (xx, yy, zz, xy, xz, yz about the COM, assembly axes), `mass_overridden: bool`,
    `grounded: bool`, `suppressed: bool`, `content_center: bool`
  - `@dataclass ExportGroup`: `key: str`, `name: str`, `flexible: bool`, `grounded: bool`
  - `@dataclass ExportConstraint`: `name: str`, `type: str` (one of `mate flush angle tangent insert rotate_rotate
    rotate_translate other`), `a: str`, `b: str` (piece or group keys), `geom_a: dict`, `geom_b: dict`
    (`{"kind": "plane"|"line"|"cylinder"|"circle"|"point"|"cone"|"sphere"|"unknown", "point": [...],
    "normal"|"direction": [...], "radius": float}` as the kind needs), `offset: float | None`,
    `angle: float | None`, `solution: str | None` (`mate flush opposed aligned`), `suppressed: bool`,
    `ratio: float | None`, `distance: float | None`, `reverse: bool`
  - `@dataclass ExportJoint`: `name: str`, `type: str` (`rigid rotational slider cylindrical planar ball`),
    `a: str`, `b: str`, `origin: tuple`, `axis: tuple`, `limits: tuple[float, float] | None`, `suppressed: bool`
  - `@dataclass ExportDof`: `key: str`, `translations: list[tuple]`, `rotations: list[tuple]`, `center: tuple`
  - `@dataclass InventorExport`: `folder: Path`, `assembly_name: str`, `assembly_file: str`,
    `inventor_version: str`, `pieces: list[ExportPiece]`, `groups: list[ExportGroup]`,
    `constraints: list[ExportConstraint]`, `joints: list[ExportJoint]`, `dof: list[ExportDof]`,
    `problems: list[str]`
  - `load_export(folder: Path) -> InventorExport`; raises `CadError` (translated, naming the file and key) on a
    missing file, bad JSON, `format != 1`, an unknown constraint type, or a constraint end that names no piece or
    group.
  - `read_mesh(exp: InventorExport, piece: ExportPiece) -> tuple[np.ndarray, np.ndarray]` (v in part coordinates,
    meters; f int32); binary STL.

- [ ] **Step 1: Write the failing tests**

```python
def test_load_tiny():
    exp = load_export(DATA / "tiny.scrimmage-inventor")
    assert [p.key for p in exp.pieces] == ["Base:1", "Arm Assy:1/Arm:1"]
    assert exp.groups[0].key == "Arm Assy:1" and exp.groups[0].flexible
    assert exp.constraints[0].type == "mate" and exp.constraints[0].geom_a["kind"] == "plane"
    assert exp.pieces[0].transform.shape == (4, 4)

def test_wrong_format_names_file(tmp_path): ...   # format 2 -> CadError mentioning "inventor.json" and "format"
def test_constraint_end_unknown(tmp_path): ...     # b = "Nope:1" -> CadError naming the constraint
def test_is_export(tmp_path): ...                   # True only with inventor.json present
def test_keys_round_trip_odd_names(tmp_path):       # Review Focus 2
    # keys "Gear:1", "Flywheel Assembly (old):1/Spacer #2:1", "Träger:1" load unchanged
```

- [ ] **Step 2:** Run `pytest tests/test_cad_inventor_export.py -v`. Expected: FAIL (module missing).
- [ ] **Step 3:** Implement the module. JSON keys are the dataclass field names; `transform` is 16 numbers row-major.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Inventor: the export format and its loader"`

### Task 3: The C# extractor and console exporter (pieces, masses, materials, meshes)

**Files:**
- Create: `inventor/ScrimmageInventor.sln`
- Create: `inventor/Scrimmage.Inventor.Core/` (class library, `net8.0-windows`): `Extract.cs`, `Model.cs`
  (export model mirroring Task 2's dataclasses), `Mesh.cs` (facets -> binary STL), `ExportWriter.cs`
  (temp folder + rename; refuses to replace a folder without `inventor.json`)
- Create: `inventor/Scrimmage.Inventor.Export/` (console exe): `Program.cs`
- Create: `inventor/Directory.Build.props` (finds the newest `Inventor 202x` install for the interop reference;
  `InventorInteropDir` overrides)
- Create: `tools/build_inventor.py` (`dotnet build -c Release`, copies outputs to `inventor/dist/`)
- Create: `inventor/dist/` (committed build output; Global Constraints: no Autodesk DLL in it)
- Test: `tests/test_inventor_export_live.py` (marker `inventor`)
- Create: `tests/inventor_helpers.py`: `run_exporter(iam: Path, out: Path) -> Path` (runs
  `inventor/dist/ScrimmageInventorExport.exe`, asserts exit 0, returns `out`), `make_two_cubes(app, folder: Path) -> Path` (builds the test's two-cube `.iam`, returns
  its path), and the session fixture `inventor_app` (the running Inventor through pywin32, attached as in Task 1)
- Modify: `tests/conftest.py` (register `inventor` marker: skipped when `SCRIMMAGE_SKIP_INVENTOR=1`, or no Inventor
  2025+ is installed, or no Inventor is running)

**Interfaces:**
- Consumes: Task 2's format (JSON field names).
- Produces:
  - `Scrimmage.Inventor.Core.Extract.Run(Inventor.AssemblyDocument doc, Action<string, int> progress) -> ExportModel`
  - `ExportWriter.Write(ExportModel model, string outDir)`
  - `ScrimmageInventorExport.exe <assembly.iam> <out_dir>`: attaches to a running Inventor (P/Invoke
    `oleaut32!GetActiveObject`; .NET 8 has no `Marshal.GetActiveObject`), opens the file if it isn't already open
    (`Documents.Open(path, false)`), extracts, writes, closes only what it opened (`Close(true)`). Exit 0; exit 2 with
    one line on stderr when Inventor isn't running, the file isn't an assembly, or the folder can't be written.
  - Piece keys: occurrence names joined by `/` from the top (`OccurrencePath`), exactly as Inventor shows them.
  - Meshes: one per part file, from `SurfaceBody.CalculateFacets(0.05 cm tolerance)` over all solid bodies of the
    part, in part coordinates, cm -> m. Mass properties from `ComponentOccurrence.MassProperties` (assembly space).
    `mass_overridden` from the part's `MassProperties` override flag. `content_center` from
    `PartComponentDefinition.IsContentMember`. Groups carry `Flexible`. Constraints, joints, dof: empty lists
    (Task 7).

- [ ] **Step 1: Write the failing tests** (they need Inventor running; Task 4's fixtures are not there yet, so build
  a two-part assembly in a temp folder through pywin32 inside the test: a 100 mm aluminum cube grounded, a 50 mm
  ABS cube mated to it)

```python
@pytest.mark.inventor
def test_export_two_cubes(tmp_path, inventor_app):
    exp = load_export(run_exporter(make_two_cubes(inventor_app, tmp_path), tmp_path / "out"))
    a, b = exp.pieces
    assert a.mass == pytest.approx(2.7, rel=0.01)            # 0.1^3 m^3 x 2700
    assert a.grounded and not b.grounded
    v, f = read_mesh(exp, a)
    assert np.ptp(v, axis=0) == pytest.approx([0.1, 0.1, 0.1], abs=1e-4)

@pytest.mark.inventor
def test_export_leaves_open_documents_alone(...)   # a document open before export is still open and not dirty
@pytest.mark.inventor
def test_extract_skips_bodiless(...)               # Review Focus 1: a sketch-only part -> mesh None, in problems
@pytest.mark.inventor
def test_refuses_foreign_folder(...)               # out_dir holding other files -> exit 2, files untouched
```

- [ ] **Step 2:** Run `pytest -m inventor tests/test_inventor_export_live.py -v` with Inventor open. Expected: FAIL.
- [ ] **Step 3:** Implement the C# projects and `tools/build_inventor.py`; run it. Expected: `inventor/dist/`
  holds `Scrimmage.Inventor.Core.dll`, `ScrimmageInventorExport.exe` and its runtime files, no
  `Autodesk.Inventor.Interop.dll`.
- [ ] **Step 4:** Run the tests. Expected: PASS. Then run the exporter by hand on
  `Chassis 2026\Flywheel Goodness\Flywheel Assembly Plastic.iam` into the scratchpad (not the repo); expected:
  29 pieces, masses non-zero, takes under 30 s.
- [ ] **Step 5: Commit** (sources, `inventor/dist/`, build script, test, conftest)
  `git commit -m "Inventor: extract pieces, masses, materials and meshes"`

### Task 4: Fixture assemblies and recorded exports

**Files:**
- Create: `tests/inventor/make_fixtures.py` (pywin32: builds `.iam`/`.ipt` into a given folder through the API)
- Create: `tests/data/inventor/<name>.scrimmage-inventor/` for each fixture (recorded exports, committed; the
  `.iam`/`.ipt` are not)
- Create: `tools/record_inventor_fixtures.py` (make fixtures in a temp folder, export each, copy exports into
  `tests/data/inventor/`, rewriting `assembly_file` to the bare file name)
- Test: `tests/test_inventor_fixtures_live.py` (marker `inventor`)

**Interfaces:**
- Produces fixtures (names fixed; later tasks assert on them): `arm` (base grounded, arm on an insert constraint),
  `flywheel` (plate, shaft in two bores, wheel and two spacers on the shaft, an unclocked pulley), `slide2`
  (two-stage slide, mates on flat faces), `fourbar`, `gears` (two gears, Rotate-Rotate 2:1), `belt` (two pulleys,
  Rotate-Rotate, reverse flag), `rackpinion` (Rotate-Translate), `loose` (a part with one axis mate only: two
  freedoms), `jointed` (Inventor Rotational and Slider joints), `rigidsub` (a non-flexible subassembly with a
  Rotate-Rotate inside), `unconstrained` (three parts, no constraints), `mirrored` (a mirrored bracket).
- Produces in `tests/inventor_helpers.py`: `RECORDED = tests/data/inventor`; `recorded(name) -> InventorExport`
  (loads a recorded export; used by every non-live test from Task 5 on) and the live session fixture
  `fixture_exports` (builds and exports every fixture once per session: name -> `InventorExport`).

- [ ] **Step 1:** Write `make_fixtures.py` and a live test that exports each and asserts piece counts.
- [ ] **Step 2:** Run it with Inventor open. Expected: FAIL until the script works, then PASS.
- [ ] **Step 3:** Run `tools/record_inventor_fixtures.py`. Expected: 12 folders under `tests/data/inventor/`, each
  under 2 MB.
- [ ] **Step 4: Commit** `git commit -m "Inventor: fixture assemblies and recorded exports"`

(Task 7 re-runs the recorder once constraints are exported.)

### Task 5: The Inventor source in the Part tab

**Files:**
- Modify: `scrimmage/cad/source.py` (`Source.kind` gains `"inventor"`; new field `inventor: InventorExport | None =
  None`; `load_source` on a folder where `is_export` is true returns `_load_inventor(folder)`)
- Modify: `scrimmage/cad/settings.py:253` (`new_import`: for an inventor source, pieces get material and mass from
  the export, frame defaults to Y up, part name from `assembly_name`)
- Create: `scrimmage/cad/inventor_materials.py`
- Modify: `scrimmage/assembler/part_files.py` (`import_for_source`: an export folder is named by its
  `assembly_name`)
- Modify: `scrimmage/assembler/part_session.py:108` (`open_part`: an export folder is a CAD source; when its
  `inventor.json` is newer than the import file, re-import on open)
- Modify: `scrimmage/__main__.py:999` (`_edit`: an export folder counts as `cad`; its parts dir follows the rule in
  Global Constraints unless `--robot` is given)
- Test: `tests/test_cad_inventor_source.py`

**Interfaces:**
- Consumes: Task 2 (`is_export`, `load_export`, `read_mesh`); Task 4 recorded exports.
- Produces:
  - `inventor_materials.part_tab_material(name: str | None) -> str | None`: a `cad.mass.MATERIALS` key, `None` for
    `Generic`, `Default`, missing, or unknown names. Table covers at least: `Aluminum 6061`, `Aluminum 6061-T6`,
    `Aluminum-6061` -> aluminum; `Steel`, `Steel, Mild`, `Stainless Steel` -> steel keys; `ABS Plastic`, `PLA`,
    `Polycarbonate`, `HDPE`, `Nylon` -> the matching keys where `MATERIALS` has them.
  - Piece seeding: a known material -> `PieceSettings.material` = that key; an unknown non-generic material with a
    density -> `material="custom"`, `custom_density=density`; generic -> `None` (the checklist's "still guessed as
    aluminum" item asks); `mass_overridden` -> `PieceSettings.mass = mass`.
  - `parts_dir_for(export_folder: Path) -> Path` in `part_files.py`: `{cad}/parts` (expanded) when set, else
    `export_folder.parent / "parts"`.

- [ ] **Step 1: Write the failing tests**

```python
def test_load_inventor_source():
    src = load_source(DATA / "flywheel.scrimmage-inventor")
    assert src.kind == "inventor" and src.inventor is not None
    assert {p.key for p in src.pieces} == {p.key for p in src.inventor.pieces if p.mesh}

def test_new_import_materials_and_frame(): ...       # aluminum piece -> "aluminum"; Generic -> None; frame.up == "+y"
def test_mass_override_kept(): ...                    # mass_overridden piece -> PieceSettings.mass == export mass
def test_source_missing_mesh_is_problem(): ...        # Review Focus 1: mesh None -> not a piece, problem surfaced
def test_mirrored_piece_positive_volume(): ...        # Review Focus 4: mirrored fixture volume > 0
def test_parts_dir_cad_folder(monkeypatch, tmp_path): # SCRIMMAGE_CAD set -> {cad}/parts; unset -> beside
def test_open_reimports_when_export_newer(tmp_path):  # Review Focus 3
    # open a session on a copy of arm; touch the student's choice (set_mass on a body); rewrite inventor.json with a
    # new piece and a newer mtime; open_part again -> the new piece is in, the typed mass is unchanged, and the first
    # session's version has advanced (its next edit with the old version gets 409)
def test_reimport_matches_by_key(): ...               # a moved piece (same key, new transform) keeps its settings
```

- [ ] **Step 2:** Run `pytest tests/test_cad_inventor_source.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement. `_load_inventor` applies each piece's transform to its part mesh; a negative-determinant
  transform reverses face winding. `match` already pairs exact keys first, so keys need nothing new.
- [ ] **Step 4:** Run the new tests and `pytest tests/test_cad_*.py tests/test_part_*.py -q`. Expected: all PASS.
- [ ] **Step 5: Commit** `git commit -m "Part tab: Inventor exports as a CAD source"`

### Task 6: The button, install, and the first docs (first usable release)

**Files:**
- Create: `inventor/Scrimmage.Inventor.AddIn/` (class library, `net8.0-windows`, COM-visible
  `ApplicationAddInServer`): `AddInServer.cs`, `Launch.cs`, `Scrimmage.Inventor.addin`, `Resources/` icons
- Create: `scrimmage/inventor_tools.py`
- Modify: `scrimmage/__main__.py` (`inventor` subcommand: `install`, `uninstall`, `export FILE OUT_DIR`)
- Create: `docs/inventor.md`; Modify: `README.md` (one line under CAD),
  `docs/getting-started/bring-your-cad-in.md` (Inventor students start with the button), `docs/part-tab.md`
  (the Inventor source)
- Test: `tests/test_inventor_tools.py`

**Interfaces:**
- Consumes: Task 3 (`Extract.Run`, `ExportWriter.Write`, `inventor/dist/`).
- Produces:
  - Button **Send to Scrimmage** on a **Scrimmage** panel of the Assembly tab; disabled unless the active document is
    an assembly. Writes `<assembly folder>\<assembly name>.scrimmage-inventor\`, then starts
    `"<scrimmage>" edit "<folder>"` detached. Scrimmage is the `scrimmage` path in `settings.json` beside the add-in
    DLL, else `scrimmage` on `PATH`; neither -> a message naming `scrimmage inventor install` and `docs/inventor.md`,
    export folder kept.
  - `inventor_tools.install(to: Path | None = None) -> Path`: copies `inventor/dist/` add-in files to
    `%APPDATA%\Autodesk\ApplicationPlugins\Scrimmage.bundle\Contents\` with a `PackageContents.xml` (SeriesMin
    `Inv2025`) and writes `settings.json` `{"scrimmage": sys.argv[0]-resolved scrimmage executable}`; replaces an
    older copy atomically as `freecad_tools.install` does. `InventorError` (translated) when not on Windows or when
    no `Inventor 2025`+ folder exists under Program Files.
  - `inventor_tools.uninstall() -> bool`
  - `inventor_tools.export(file: Path, out_dir: Path) -> Path`: runs `inventor/dist/ScrimmageInventorExport.exe`;
    `InventorError` with its stderr line on exit 2.
  - `find_inventor() -> Path | None` (newest `C:\Program Files\Autodesk\Inventor 20xx` with year >= 2025).

- [ ] **Step 1: Write the failing tests** (no Inventor needed: install into `tmp_path`, fake Program Files via a
  parameter or env var)

```python
def test_install_writes_bundle_and_settings(tmp_path): ...  # PackageContents.xml, the DLLs, settings.json path
def test_install_replaces_older_copy(tmp_path): ...
def test_install_refuses_old_inventor(tmp_path): ...       # only "Inventor 2024" -> InventorError naming 2025
def test_cli_export_exit_2_message(monkeypatch): ...      # exporter exit 2 -> scrimmage exits 2 with its line
```

- [ ] **Step 2:** Run `pytest tests/test_inventor_tools.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement the add-in and `inventor_tools`; rebuild with `tools/build_inventor.py`.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5: Manual check (with the user's Inventor):** `scrimmage inventor install`, restart Inventor, open
  `Flywheel Assembly Plastic.iam`, press the button. Expected: the Part tab opens with 29 pieces, aluminum and
  plastic parts carrying their materials, Y up. Press it again after moving a part in Inventor: the tab reloads,
  choices kept. Record the result in `docs/inventor.md`'s hand-check list.
- [ ] **Step 6: Commit** `git commit -m "Inventor: Send to Scrimmage button, install, docs"`

### Task 7: Export constraints, joints and degrees of freedom

**Files:**
- Modify: `inventor/Scrimmage.Inventor.Core/Extract.cs`, create `Geometry.cs`
- Modify: `tests/test_inventor_export_live.py`; re-record with `tools/record_inventor_fixtures.py`

**Interfaces:**
- Consumes/Produces: Task 2's `ExportConstraint`, `ExportJoint`, `ExportDof` fields, filled for real.
  - Every level is read; a constraint's ends are the two occurrences' keys (a proxy's `ContainingOccurrence` path),
    or the subassembly key for a subassembly work feature. Geometry is in top-assembly space via proxies:
    `Face.Geometry` `Plane` / `Cylinder` / `Cone` / `Sphere`, `Edge.Geometry` `Line` / `Circle` / `LineSegment`,
    `WorkPlane.Plane`, `WorkAxis.Line`, `WorkPoint.Point`, `Vertex.Point`; anything else `{"kind": "unknown"}`.
  - `MateConstraint.Solution` / `FlushConstraint` / `InsertConstraint.AxesOpposed` -> `solution`; offsets cm -> m.
  - `RotateRotateConstraint.Ratio` and `ForwardDirection` -> `ratio`, `reverse`;
    `RotateTranslateConstraint.Distance` (cm per rev -> m per rev) and direction.
  - Custom and any unlisted constraint type -> `type="other"` with names, no geometry.
  - `dof`: `ComponentOccurrence.GetDegreesOfFreedom` per leaf occurrence.

- [ ] **Step 1: Write the failing tests** (live, on the fixtures)

```python
@pytest.mark.inventor
def test_export_arm_insert(fixture_exports):
    c = one(fixture_exports["arm"].constraints, type="insert")
    assert c.geom_a["kind"] == "circle" and abs(np.dot(c.geom_a["normal"], (0, 0, 1))) == pytest.approx(1)
@pytest.mark.inventor
def test_export_gears_ratio(...)         # rotate_rotate ratio 2.0
@pytest.mark.inventor
def test_export_rackpinion_distance(...) # distance in meters per rev matches the pinion pitch circumference
@pytest.mark.inventor
def test_export_jointed(...)             # two joints: rotational, slider; axes unit length
@pytest.mark.inventor
def test_export_dof_loose(...)           # the loose part: 1 translation + 1 rotation
```

- [ ] **Step 2:** Run with Inventor open. Expected: FAIL.
- [ ] **Step 3:** Implement; rebuild; re-record fixtures (Task 4's recorder).
- [ ] **Step 4:** Run the live tests and `pytest tests/test_cad_inventor_*.py -q`. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Inventor: export constraints, joints and degrees of freedom"`

### Task 8: Kinematics: rigid units and motion from the whole assembly

**Files:**
- Create: `scrimmage/cad/inventor_kinematics.py` (numpy only)
- Test: `tests/test_cad_inventor_kinematics.py` (recorded fixtures; no Inventor)

**Interfaces:**
- Consumes: Task 2 `InventorExport`.
- Produces:
  - `units(exp: InventorExport) -> dict[str, list[str]]`: unit key -> piece keys. A non-flexible subassembly is one
    unit (key = its group key); a flexible one contributes its children; a piece outside any rigid subassembly is
    its own unit. Suppressed pieces are left out.
  - `constraint_rows(c: ExportConstraint, unit_a: str, unit_b: str) -> np.ndarray` (k x 12: rows on
    `[twist_a; twist_b]`, twist = (v at the assembly origin, w)). Removed freedoms per type: mate/flush plane-plane
    3 (normal translation, two rotations); line-line or cylinder-cylinder axis mate 4 (two translations
    perpendicular to the axis, two rotations perpendicular to it); insert 5 (all but rotation about the axis);
    point-plane 1; point-point 3; plane-line 3 (if the line lies in the plane's family: one translation, two
    rotations); angle 1 (relative rotation about the common normal); tangent: plane-cylinder 1, cylinder-cylinder 1;
    `unknown` geometry or `other` type: no rows, and the constraint is returned in `skipped`.
  - `@dataclass Motion`: `rigid: list[set[str]]` (sets of units that never move relative to each other),
    `modes: np.ndarray` (null-space basis, 6N x m), `skipped: list[str]` (constraint names)
  - `solve(exp: InventorExport, units: dict[str, list[str]]) -> Motion`: stack all rows, fix the grounded unit
    (rows forcing its twist to zero; no grounded unit -> the unit with the most constraint ends, and say so in
    Task 9's notes), null space by SVD with tolerance `1e-9 * largest singular value`. Two units are rigid together
    when their twist difference is zero in every mode (norm < 1e-7 per mode).
  - `drop_self_spin(exp, units, motion) -> Motion`: a mode component that is only a unit spinning about an axis
    through its own mesh's axis of symmetry is removed. Symmetry test: the unit's principal inertia has two moments
    within 2% and the free rotation axis is within 2 degrees of the odd principal axis and passes within 0.5 mm of
    its COM. Units then re-tested for rigidity.
  - Relative motion between two rigid sets: `relative(motion, set_a, set_b) -> list[tuple[str, np.ndarray,
    np.ndarray]]` = `("rotation", axis, point)` / `("translation", direction, None)` / `("screw", ...)` per independent
    freedom.

- [ ] **Step 1: Write the failing tests**

```python
def test_rigidsub_is_one_unit():   # "rigidsub" group is one unit key
def test_arm_one_rotation():       # arm vs base: exactly one ("rotation", axis ~ ±z, point on the pin axis)
def test_flywheel_spacers_drop():  # after drop_self_spin: spacers and pulley rigid with the shaft; shaft+wheel one set
def test_fourbar_one_freedom():    # whole fourbar: modes.shape[1] == 1 (pairwise would give 3)
def test_slide2_two_translations(): # stage1 vs base and stage2 vs stage1: one translation each, parallel
def test_loose_two_freedoms():     # loose part vs base: two entries
def test_skipped_unknown():        # a constraint with unknown geometry is in skipped
```

- [ ] **Step 2:** Run `pytest tests/test_cad_inventor_kinematics.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Inventor: rigid groups and motion from constraints"`

### Task 9: Suggestions: bodies, joints, tree, loops, couplings, notes

**Files:**
- Create: `scrimmage/cad/inventor_suggest.py`
- Test: `tests/test_cad_inventor_suggest.py`

**Interfaces:**
- Consumes: Task 8 (`units`, `solve`, `drop_self_spin`, `relative`), `cad.bodies.is_hardware`,
  `cad.bodies.assembly_diagonal`, `cad.names.sanitize/unique`.
- Produces:
  - `@dataclass SuggestedJoint`: `body: str`, `parent: str`, `kind: str` (`hinge`/`slide`), `anchor: list[float]`,
    `axis: list[float]` (CAD meters), `range: tuple[float, float] | None`, `because: list[str]` (constraint or joint
    names)
  - `@dataclass Note`: `text: str` (translated), `keys: list[str]` (piece keys)
  - `@dataclass Suggestion`: `bodies: dict[str, list[str]]` (body name -> piece keys, root first), `root: str`,
    `joints: list[SuggestedJoint]`, `couplings: list[dict]` (`{"a": body, "b": body, "ratio": float}` as
    `edits._add_coupling` stores), `loops: list[dict]` (`{"body1", "body2", "point"}` as `edits._add_loop`),
    `notes: list[Note]`
  - `suggest(exp: InventorExport, src: Source) -> Suggestion`
  - Rules (spec "The suggestion engine"): body names from the largest piece's name, sanitized and unique; hardware
    (`is_hardware`, `content_center`) and unconstrained pieces join the nearest body with a note; a rigid set with
    exactly one rotation to its tree parent -> hinge, one translation -> slide, else a note "These move loosely in
    Inventor; say how they move" naming the pieces; tree breadth-first from the root; a hinge closing a ring ->
    loop at its anchor; a slide closing a ring -> note; Rotate-Rotate between two hinge bodies -> ratio
    `-ratio` (gears), `+ratio` when `reverse` says same sense (belt); Rotate-Translate -> `distance / (2π)` m/rad;
    a motion constraint not on suggested joints -> note; Inventor Joints taken at their word for their pair
    (rotational -> hinge, slider -> slide, rigid -> same body; others -> note); a rigid subassembly with a motion
    constraint or joint inside -> note "make it Flexible"; each `exp.problems` entry and each `skipped` constraint
    -> note; disagreement with `exp.dof` (Inventor says free, engine says rigid, or the reverse) -> note.

- [ ] **Step 1: Write the failing tests**

```python
def test_suggest_arm():        # 2 bodies; one hinge, parent = base body, axis ±z, anchor on the pin
def test_suggest_flywheel():   # bodies: frame, wheel (shaft+wheel+spacers+pulley); one hinge; no joint on spacers
def test_suggest_fourbar():    # 3 hinges + 1 loop
def test_suggest_gears():      # coupling ratio -2.0 (or -0.5 by order a/b; assert the sign and |ratio| for a->b)
def test_suggest_belt():       # coupling ratio positive
def test_suggest_rackpinion(): # coupling = pitch radius in m/rad
def test_suggest_loose():      # no joint; a note naming the loose piece
def test_suggest_jointed():    # hinge + slide from Inventor joints
def test_suggest_rigidsub_note():  # note mentions "Flexible"
def test_suggest_unconstrained():  # Review Focus 5: no joints, one note, bodies == plain default split
```

- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run, plus `pytest tests/test_i18n_calls.py tests/test_i18n_sweep.py -q`. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Inventor: suggested bodies, joints, couplings and loops"`

### Task 10: Suggestions in the Part tab, confirmed by the student

**Files:**
- Modify: `scrimmage/cad/settings.py` (`JointSettings.suggested: bool = False`; coupling and loop dicts may carry
  `"suggested": true`; `new_import` for an inventor source seeds from `suggest`)
- Modify: `scrimmage/cad/settings.py:424` (`reimport`: inventor rules below)
- Modify: `scrimmage/cad/edits.py` (new op `confirm` `{"body": name}` / `{"coupling": [a, b]}` / `{"loop": [b1, b2]}`
  clears `suggested`; `set_joint`, `add_coupling`, `remove_coupling`, `add_loop`, `remove_loop` on a suggested item
  clear it too)
- Modify: `scrimmage/cad/checklist.py` (one `"check"` item per suggested joint, coupling and loop; one `"check"` item
  per engine note)
- Modify: `scrimmage/assembler/static/part_inspector.js`, `part3d.js` (a **Looks right** button on a suggested
  joint, coupling or loop sending `confirm`; the 3D view draws a suggested axis dashed)
- Modify: `docs/inventor.md`, `docs/part-tab.md` (suggestions and confirming)
- Test: `tests/test_cad_inventor_seed.py`; extend `tests/test_cad_checklist.py`, `tests/test_cad_edits.py`

**Interfaces:**
- Consumes: Task 9 `suggest`, `Suggestion`; Task 5 source.
- Produces:
  - First import of an inventor source: bodies, parents, joints (`suggested=True`), couplings and loops
    (`"suggested": True`) from `suggest`; notes kept on the session for the checklist (not in the file).
  - Re-import of an inventor source: student choices win; a new piece the engine puts rigidly with an existing
    body's pieces joins that body; other new pieces get the engine's grouping; joints are suggested only for bodies
    new in this send; a differing suggestion for an existing body is a note.
  - Checklist texts (exact sources): `"Check the hinge Scrimmage guessed from Inventor: {body} turns about {axis}"`,
    `"Check the slide Scrimmage guessed from Inventor: {body} slides along {axis}"`,
    `"Check the coupling Scrimmage guessed from Inventor between {a} and {b}"`,
    `"Check the loop Scrimmage guessed from Inventor between {a} and {b}"`.
  - Building with unconfirmed suggestions works and adds the checklist items; it is not an error.

- [ ] **Step 1: Write the failing tests**

```python
def test_seed_flywheel_suggested():      # import has one joint with suggested=True; checklist has its check item
def test_confirm_clears():               # apply_edit("confirm", body=...) -> suggested False; item gone; Undo restores
def test_set_joint_clears():             # editing the joint clears suggested
def test_reimport_keeps_choices():       # confirmed joint changed in a new export -> unchanged, note added
def test_reimport_new_body_suggested():  # export gains a new hinged body -> it arrives suggested
def test_import_file_round_trip():       # suggested survives write_import/read_import; absent means False
```

- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement Python, then the page. Check the page by hand: open `flywheel` (recorded export) with
  `scrimmage edit tests/data/inventor/flywheel.scrimmage-inventor --no-browser` in a temp copy, press
  **Looks right**, see the checklist item go.
- [ ] **Step 4:** Run `pytest tests/test_cad_*.py tests/test_part_*.py tests/test_i18n*.py -q`. Expected: PASS
  (browser-marked tests where Playwright is installed).
- [ ] **Step 5: Commit** `git commit -m "Part tab: suggestions from Inventor, confirmed by the student"`

### Task 11: Acceptance on the team's mechanisms

**Files:**
- Modify: `tests/inventor/expected.md` (results column), `docs/inventor.md` (what helps suggestions; limits found)

**Interfaces:**
- Consumes: everything; Task 1's confirmed list.

- [ ] **Step 1:** With the user's Inventor open, export each surveyed assembly into the scratchpad with
  `scrimmage inventor export`, run `suggest` on it (a throwaway script in the scratchpad), and compare with
  `expected.md`: joints found / missed / extra, hardware wrongly jointed.
- [ ] **Step 2:** For each miss that is an engine bug, add a minimal fixture reproducing it (Task 4's script), record
  it, write the failing test in `test_cad_inventor_suggest.py`, fix, and commit each fix on its own.
- [ ] **Step 3:** Record results in `expected.md` and limits in `docs/inventor.md`. Report to the user what's
  suggested well and what students must still set by hand.
- [ ] **Step 4:** Run the full suite `pytest -q` (and `-m inventor` with Inventor open). Expected: PASS.
- [ ] **Step 5: Commit** `git commit -m "Inventor: acceptance on the team's mechanisms"`
