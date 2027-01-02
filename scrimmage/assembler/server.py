"""The editor's local web server (`scrimmage edit`): static front end plus a token-protected JSON API on 127.0.0.1.

The app holds one thing at a time (`mode`):
  "robot": a robot config (the Robot tab) and, when the opened file is a scenario, that scenario (the Scenario tab);
        the Drive tab drives the robot document. With a scenario open, the robot document is the scenario's
        `config`: changing the scenario's config (an edit, undo/redo or an outside edit) loads that robot config in
        its place. A block test (`<name>.test.toml`, the Test tab; see test_session.py) attaches the same way: the
        robot document is its [test] `robot`.
  "bench": an idea session, a folder of bench files (the Bench tab; see bench_session.py).
  "part": a CAD import or a plugin-made part folder (the Part tab; see part_session.py).
  "measure": a measurement file, `<name>.measure.toml` (the Measure tab; see measure_session.py).
  "start": nothing (`scrimmage edit` with no FILE): the start page opens or creates something.
classify(): "import" for a .step/.stp/.stl/.obj file, a folder holding a part.toml, or a .toml with a top-level
[import] table (an import file); any other folder is a session; a file is a test when it has a top-level [test]
table, a Bench fit when it has a top-level [fit] table (it opens its idea's session), else a scenario when it has a
top-level
`config` key or a `[[step]]` array, else a bench file when it has a top-level [bench] table, else a robot config. A
bench file opens its folder as the session, with that file on stage. Opening a CAD file asks for nothing: it makes
parts/<stem>.import.toml next to it (or opens the one there that names it), builds it and opens it. A part folder
with an import-origin.toml marker opens its import file; one without is plugin mode (its scrimmage-edits.toml is
edited). While the app isn't in robot mode the robot, scenario and live routes answer 404 "no robot is open"; while
no session is open the bench routes answer 404 "no idea session is open"; while no part is open the part routes
(but upload) answer 404 "no part is open".

API contract (all bodies JSON; every /api/* request needs header X-Scrimmage-Token and a Host of
127.0.0.1 or localhost, else 403):

App (`/api/app/*`; in every mode):
  GET  /api/app/state              -> {mode: start|robot|bench|part|measure, path, display_path, test, recent: [{path,
        kind: robot|scenario|test|measure|session|import, t}] (newest first, see recent.py), examples: [stems of examples/bench/*.toml],
        needs_folder: "cad"|"code"|null, back: {path, display_path}|null, measure_kinds: [{kind, tests: [title]}]
        (what "Measure something" offers: file.KIND_TESTS, each test by its form's title), folder, session_folder}.
        folder: where the New forms start (the open file's folder; an open session folder itself), session_folder:
        where a new idea session does (beside an open session, else as folder); null with nothing open. back: in part mode, the robot config (or
        scenario) that was open when an import made for it was opened (its import file in that robot's parts/, as the
        library's Import CAD... makes it): "Back to the robot" opens it again; null otherwise. path is the opened
        file (the scenario in scenario mode, the test with a test open), session folder,
        import file or plugin part folder, absolute; null in start mode. needs_folder: the team folder ({cad}, {code}: teamfolders.py) a value in the
        open robot file (or the scenario's) names that this computer hasn't set; the robot is then read-only, its
        read_only_reason saying which folder to set and how. test: the open block test (absolute), else null; opening
        another file closes it.
  GET  /api/app/folders            -> {cad, code, from_env: {cad: bool, code: bool}}: this computer's team folders
        (absolute, null when not set); from_env is true when SCRIMMAGE_CAD / SCRIMMAGE_CODE sets it (it wins over the
        saved one).
  POST /api/app/folders            -> body {name: cad|code, path|null}: remembers (null: forgets) where that folder
        is on this computer (path relative to the working directory, ~ expanded); {ok: true}, with robot_version
        (the robot document's version after it) when a robot or scenario is open; 400 for another name or a path
        that isn't an existing folder. The open robot (and scenario) are read again with it.
  GET  /api/app/files?group=G      -> {group, here, files: [{path, name, folder, kind, recent}]}: what the tab bar's
        chooser for group G (bench|part|test|robot|measure) offers to open: recent files of its kinds first, then the
        working directory's (parts/ too for part; its folders of bench files for bench); the open file left out; at
        most 40. A robot is a .toml with [[part]], [robot], [model], [range] or [drivetrain] at the top. 400 for
        another group.
  GET  /api/app/browse[?dir=D]     -> {dir, parent, entries: [{name, path, kind: folder|robot|scenario|bench|
        import|cad}]}: D's folders, then its .toml files (classified) and .step/.stp/.stl/.obj files (cad), each sorted
        by name; hidden entries and other files left out.
        D defaults to the working directory (relative to it, ~ expanded); parent is null at the root; 400 when D
        isn't a folder.
  POST /api/app/open               -> body {path} (relative to the working directory, ~ expanded): opens a robot
        config, scenario, bench file, import file, CAD file or folder in place of what is open. {ok: true}; 400 when
        it doesn't exist, is a file other than .toml or CAD, or is an import-made part folder whose import file is
        gone; 409 while a drive session is starting, running or paused, a scenario run is in
        progress, or this editor's bench job (below) is queued or running (never because another process, the
        agent or the CLI, holds the session's run lock). Every version keeps counting up across the switch, so
        open long polls return; the page reloads itself after it. Opening remembers the path in the recent list (a bench file as its folder).
  POST /api/app/mkdir              -> body {dir, name}: Browse's New folder; makes the one folder `name` (no / or \\)
        in `dir`; {ok, path}. 400 when it exists or `dir` isn't a folder.
  POST /api/app/handover           -> body {path, open_browser, inventor}: another `scrimmage edit` on the part open
        here (`path`, its import file or plugin part folder, as running.py's registry has it). The source is read
        again first (import mode, as /api/part/reimport). Read: {ok: true}; then the part state's `sent` {count,
        inventor} goes up (the page says "New export from Inventor."), and when no page polls on within PAGE_WAIT s
        and open_browser, the browser opens on this server (at most once per OPEN_AGAIN s). Not read: 200 {ok:
        false, error} (the reason; the part's state shows its error, `sent` stays). 409 when that part isn't open
        here.
  POST /api/app/new                -> body {kind: robot|scenario|session|measure|import, path, folder?, template?,
        robot?, measure?}: `path` is relative to `folder` (default: the working directory) and may start with folders;
        missing ones are made. writes a robot config from a template (template: swerve|swerve-rev|differential), a scenario for
        the robot config `robot` (its `config` relative to the scenario's folder), a measurement file (kind measure:
        `measure` is ball|friction|launcher|cylinder, the file the starter for its first test, forms.starter_toml;
        .measure.toml is added to a name without it) or makes the session folder, then opens it as /open does. kind import ("New part from CAD"): path is the Browse-picked source (a CAD file, or a folder of STL/OBJ
        files), referenced in place; its import file goes in parts/ next to it, or in the parts/ folder next to the
        robot config `robot` when given (an existing one naming that source is opened); 400 when path isn't a CAD
        file or such a folder.
        A robot or scenario path without .toml gets it. {ok: true, made: [folders made]}; 400 for an existing path, a bad kind or
        template, or a `robot` that isn't a robot config; 409 as for open. The templates write no start_pose
        (the robot code panel asks where the robot starts). A scenario's `config` is written as `{cad}/...` (or
        `{code}/...`) when a team folder holds the robot config but not the scenario.

Settings (`/api/settings`; in every mode). The user's settings (scrimmage/settings.py), shared by every editor and the
CLI on this computer:
  GET  /api/settings[?catalog=V]   -> {units: imperial|metric, table, language, languages, catalog_version, catalog,
        theme, warning, first_run}: the
        Units setting (`scrimmage --units` wins over the file for its run), the unit table every display formats with
        (units.table_json(): {systems, kinds, units: {system: {kind: {name, factor, decimals}}}, aliases, keys,
        lengths}), the Language setting (a tag of languages; `--language` wins likewise), languages {tag: name}
        (i18n.languages(): en-US, then each catalog in scrimmage/locales/), the language's catalog (i18n.catalog_json:
        its entries that differ from the American English source; {} for en-US) and its catalog_version (a hash of
        the language and those entries; the catalog is left out when ?catalog= names the current version, so the
        page's poll doesn't carry it every time), the Theme setting
        (system|light|dark: index.html is served with it on <html data-theme>, so the first paint is in it), and why
        the settings file is being ignored, in whole or for one setting (it can't be read, isn't TOML or has a bad
        value: the defaults apply), else null. The file is read again when it changes on disk; the page polls this every few seconds to
        pick that up. first_run: there is no settings file yet, so the page asks for Units and Language (settings.first_run():
        not under --units, --language or $SCRIMMAGE_FIRST_RUN=0, nor after ask_later).
  POST /api/settings               -> body {units?, language?, theme?, ask_later?}: saves them in the settings file
        (and, under `--units` or `--language`, for this run too); answers as GET does. ask_later: true saves nothing and
        makes first_run false until the editor is started again. 400 for another value, or none of the three and no
        ask_later.

Bench (`/api/bench/*`; 404 unless an idea session is open). `file` is an idea's file name in the session folder:
  GET  /api/bench/state[?since=N]  -> {version, folder, display_folder, stage: file|null, lock: {source, file, pid,
        since}|null, ideas: [{file, name, author, idea, read_only_reason, problems: [{level: error|warning, key,
        message}], focus: [keys], can_undo, can_redo, latest}], result, results}; long-polls like /api/robot/state. The ideas are
        the folder's *.toml files with a top-level [bench] table, the most recently edited or run first; stage is
        the one edited or run last by anyone (page, agent or CLI), or the next most recent when it is deleted. lock
        is who holds the session's run lock. A file that isn't valid TOML is listed with read_only_reason and its
        TOML error as a problem; it recovers when the file is fixed. Keys are dotted (`wheel.top.diameter`), always
        the meters key even when the file writes `diameter_in`; key null when no field is known. focus: the
        talked-about keys (`.scrimmage-bench/focus.json`), newest first; an edit from the page or outside moves the
        keys it changed to the front. latest: the idea's own result, from the newest session log RUN event naming the
        file (a sweep or compare never replaces it), null when none: {kind: "run", ok, error, t, source, out,
        headlines: [the summary's headline lines, the UNCALIBRATED line last; [] without a summary], uncalibrated:
        always the UNCALIBRATED line (in the Language), energy_failed: true when the run's summary.json says the
        energy check failed (the simulation, not the design, is wrong; the same signal whoever ran it; ok stays as
        logged),
        pictures: {path_side, pass_gif} (absolute paths for /api/bench/file, null when absent)}.
        result: the session's result, from the newest sweep or compare event in the log (any source), null when
        none: {kind: sweep|compare, files: [the idea file names it concerns: the swept idea, or the compared ones
        in order], ok, error, t, source, out, uncalibrated: always a line starting "UNCALIBRATED" (the first idea's
        piece), pictures: [absolute paths: a compare's compare.png; a sweep's charts, the line-*.png in out no
        older than its results.csv; [] when it failed or wrote none], table: {columns: [the swept keys (a
        compare: idea), then out, jammed, exit_speed, elevation_deg, spin_rps, speed_drop_pct, peak_load_n as the
        CSV has them], rows: [[text cells]] (the first 40), a compare's marks: [per row, null for an idea that
        ran, {kept: {id, file, name, label, ran}, missing: [columns its stored numbers don't have: empty cells]}
        for a kept run's row, from compare.json]} from results.csv / compare.csv, null when it failed or
        has none, kept: [a compare's kept runs, each marks' kept, in row order; [] otherwise], id: the event's place in the log (its seq), own: true when its folder is a dated one the page made
        for it alone (Remove deletes it), swept: a sweep of one number's {key (meters key), column (the CSV's),
        values: [every row's, as the file writes the key]} (what Redo fills the dialog with), else null, on_stage: true while nothing has moved the stage
        since it (an edit or a run of any idea, by anyone, turns it false; after a restart, true when no idea's
        file or run is newer)}. results: every kept sweep and compare, newest first (result is the first), each as
        result is (on_stage false but for the first): one per results folder (the newest event that wrote it), the
        newest KEEP_RESULTS (10) sweeps of each idea and the newest 10 compares; the strip's result cards. The page
        shows the result on the stage while on_stage is true, a kept one when its card is clicked, and an idea's
        latest when the idea is clicked.
        Outside changes (files, log, focus, lock) show within 0.25 s.
  GET  /api/bench/fields           -> bench.fields.fields_payload(): every field's help, unit, choices and limit;
        `added`: what Add puts in a new entry of each section.
  GET  /api/bench/view?file=F      -> bench_view of the idea (an inlet's box is the room a piece takes there, its
        own box in `spawn`; `shafts`: each shaft with a wheel as a rod {instance, a, b, radius}), or {} while it has
        errors.
  GET  /api/bench/idea?file=F      -> {own: the file's tables as plain values, included: {entry key (bar.kicker,
        shaft.top, piece): the include file it comes from (relative to the folder)}, merged: the bench after
        includes}.
  POST /api/bench/edit             -> body {file, version, op, ...}; ops:
        set      {key, value}                 a dotted key; null removes it; a key ending .name is refused
                                              (rename), except bench.name, the idea's own title
                 {values: {key: value, ...}, field?}   several keys in one edit (one write, one undo step);
                                              field (default the first key) names the edit in a stale refusal,
                                              and errors on its keys are reported under it
        add      {section, name?, fields?}    -> a new entry (named section<N> without a name)
        remove   {section, name}
        rename   {section, name, new_name}    also renames what in the file refers to it
        override {section, name?}             copies an included entry (or [piece]/[run]/[flight]) into the file
        Success {ok: true, version}. Rejected 200 {ok: false, errors: [{field, message}]} (field a dotted key or
        "status"), nothing written. Writing rule: a candidate is written only if it has no more errors than the
        file now has. Stale: when the idea changed after `version` (the session version the page last saw; changes
        to other ideas don't count), 200 {ok: false, version, errors: [{field: "status", message: "the agent
        changed this idea; your edit to <field> wasn't saved"}]} and the file keeps the other edit. 409 when the
        idea is read-only; 404 for an unknown or deleted idea.
  POST /api/bench/undo, /api/bench/redo -> body {file, version}; as edit (nothing to undo: 200 {ok: false}).
  GET  /api/bench/other_ideas      -> {ideas: [{path, name, session}]}: the ideas of the recent idea sessions but
        this one (at most 6 sessions), for New idea's "a copy of".
  POST /api/bench/new_idea         -> body {name, author?, idea?, example? (one of /api/app/state's examples)
        or copy_of? (an idea's file in this session, or the path of one other_ideas lists)}: a new bench file named from `name` (lower case, made unique),
        from the blank bench, the example or a copy of the idea, with [bench] name, author and idea set; it goes on
        stage. {ok: true, file}; 200 {ok: false, errors} for no name, an unknown example or idea, or both given.
  GET  /api/bench/file?path=P      -> a file under the session folder, or a file the bench writes directly in a
        results folder the session log names (.txt, .csv, .png, .gif: summary.txt, the CSVs, the pictures, the
        sweep and compare outputs) or a logged gallery .html file; P absolute, or relative to the folder; symlinks
        are followed before the check; 404 otherwise. A logged `out` that is the home folder, the filesystem root
        or an ancestor of the session folder is never served from, and a restarted log forgets the old ones. Needs
        the token like every route, so the page fetches pictures into blob: URLs.
  POST /api/bench/run              -> body {file}: runs the idea as `bench run` does (results and pictures in
        <folder>/<stem>-results/). {ok: true, id}; 200 {ok: false, errors: [{field, message}]} when the idea has
        errors or is read-only; 404 for an unknown idea.
  POST /api/bench/sweep            -> body {file, key, values}: runs the idea once per value of `key` (a dotted
        key, checked against the idea) in place of its own [sweep] (its [[chart]]s are dropped; the chart is exit
        speed against `key`); results.csv and the chart in a new dated folder, <folder>/<stem>-sweep/<YYYYMMDD-HHMMSS>[-n]/ (the oldest such
        folders past 10 deleted). With replaces: <a kept sweep's id> (a redo), the new sweep takes that sweep's
        place: once it is done the old one is taken off the list (a "remove" log event; its folder deleted when its
        own) before the new one is logged, so it never pushes another sweep past the 10; a failed or stopped redo
        leaves the old one and nothing of its own (refused, field replaces, when it isn't a kept sweep of this
        idea). values a non-empty list. The
        file is never changed. {ok: true, id}; 200 {ok: false, errors} (field key or values) as for run.
  POST /api/bench/fit              -> body {file, speeds?: [rps...], shaft?, hood?: {curve, angles: [deg...]},
        pieces?}: as `bench fit` (the idea at each wheel speed, and hood angle with `hood`); the fit in
        <folder>/<stem>.fit.toml. shaft is needed when several shafts are speed-controlled. {ok: true, id}; 200 {ok:
        false, errors} (field file when the idea can't be fitted: its state's fit.why) as for run.
  GET  /api/bench/fit?file=F       -> the idea's fit: {points: [{rps, hood_deg, exit_speed, ...}] (NaN as null),
        rps_range, hood_range, path, file (relative to the folder), line (the `fit = "..."` for a robot config's
        [shooter]), note}; 404 when it has none. Each idea in the state has fit: {ok, why, shafts: [{name,
        target_rps}], curves: [{name, exit_deg}]}, what the dialog offers.
  GET  /api/bench/fit_robots?file=F -> Use on a robot…'s choices for the idea's fit (#188): {fit: the fit file's
        absolute path, robots: [{path (absolute), display_path, ok, why}]} (the robots /api/bench/robots lists; ok
        when the Robot tab's shooter op source {to: "fit"} takes this fit and the loader then adds no error: a ball
        [shooter]; why, the plain sentence, when not: no [shooter] yet, a disc or piece shooter, a Bench idea as the
        launcher, the other kind of hood, ...). Nothing is written; 404 while the idea has no fit. The page opens the
        robot (/api/app/open) with #robot&token=…&use_fit=<fit path>: the Robot tab sends that source edit (one Undo)
        and takes use_fit out of the hash at once.
  GET  /api/bench/robots?file=F    -> Put on a robot…'s choices for the idea: {idea: its file's absolute path,
        robots: [{path (absolute), display_path}] (the robot configs in the session folder and its parent, in name
        order, known by their content: [[part]] entries or [model] mjcf, whatever the file's name), plates: [{name, why: "moving" | "under_inlet", surface_speed (a
        moving one's, as its file has it: the page writes it back for an answer that isn't a belt, after a belt took
        it)}] (the plates with no role written that have a surface_speed, or that a ray straight down from an inlet's
        center hits first: the page asks what each is on a robot), shafts: [the idea's shaft names, for a belt]}; 404 for an unknown
        idea. Each idea in the state has robot: {ok, why} (not ok while it has errors, or when its piece isn't a
        ball: why says so); the page writes the answers with /api/bench/edit's set {values}, then opens the robot
        (/api/app/open) with #robot&token=…&add_bench=<idea path>, which opens the Robot tab's Add for the idea
        (the page takes add_bench out of the hash at once). An idea's include files are never listed as robots.
  POST /api/bench/compare          -> body {files: [different ideas], kept?: [kept runs' ids]}, two or more in all:
        as `bench compare` (the first idea's piece, each idea's own feed); compare.csv and compare.png in a new dated
        folder in <folder>/compare-results/ (as a sweep's). Each kept run is a row after the ideas' from its stored
        numbers (summary.json's), nothing run for it, marked in compare.json; the picture has every row, a kept run's from
        the path_side.png it kept, marked kept. {ok: true, id}; 200 {ok: false, errors} as for run (field kept: an id that isn't a kept run's).
  POST /api/bench/keep_run         -> body {file, run: the idea's latest.run, name?: at most 80 characters}: copies
        that run's results into a new dated folder, <folder>/<stem>-kept/<YYYYMMDD-HHMMSS>[-n]/, and lists it (a
        "keep" log event) among the state's `results` (kind "keep", with label, headlines, numbers, gif; never the
        `result`). No limit on how many. {ok: true, already} (already: that run was kept before, nothing copied);
        200 {ok: false, errors} when the run isn't the latest any more, or didn't finish; 409 while anyone holds the
        run lock. Each latest has run, keepable and kept.
  POST /api/bench/remove_result    -> body {id: a kept result's id}: takes that sweep, compare or kept run off the list (a
        "remove" event in the session log, so it no longer counts toward the 10) and deletes its folder when it is
        its own (a dated folder the page made); a terminal's or the agent's folder is left. {ok: true, deleted};
        404 for an id that isn't a kept result (only kept results' folders can be deleted); 409 while a job runs.
  POST /api/bench/gallery          -> body {}: as `bench gallery` on the folder; writes <folder>/gallery.html.
        {ok: true, id}.
        Jobs run one at a time, in order, on one worker thread of this editor (beside a drive session, a
        scenario run or a test run), each holding the session folder's run lock (shared with the agent and the CLI): while another
        process holds the run lock the job stays queued (the state's lock says who). A finished job is in the
        session log (source "page"), so it reaches the ideas' latest (a run) or the session's result (a sweep
        or compare) the same way an agent's does, before the job shows as done.
  GET  /api/bench/jobs[?since=N]   -> {version, jobs: [{id, kind: run|sweep|fit|compare|gallery, files: [idea file
        names] ([] for a gallery), state: queued|running|done|failed, error, out}]} newest first, the last 10;
        long-polls like the state. failed is only for a job that raised: error is then a plain message (the
        bench's own error: a BenchRunError, a bad sweep value, ...), null otherwise. A run that finished with a
        failed energy check is done; its latest says energy_failed. out is the results folder (the gallery's HTML file). Opening something else forgets the finished jobs.
  A request that obtained the idea session before an open replaced it answers 409 "the idea session was closed".

Part (`/api/part/*`; 404 unless a part is open, except upload). Pieces are keyed as the CAD file's tree spells them
("Climber/hook_assy/hook", "#2" on repeats); points and axes the student picks are CAD coordinates (meters):
  GET  /api/part/state[?since=N]   -> {version, mode: import|plugin, path (the import file or part folder), name,
        source (as the import file stores it; null in plugin mode), source_copied (the source is a dropped or
        chosen file's copy in parts/<name>.source/: Import again asks for the new export), units, frame ({up, front, floor, center, skip,
        confirmed}; null in plugin mode), pieces: [{key, name, group, body, material (null: not chosen yet, built as
        aluminum), infill, custom_density, mass (kg: the typed weight, else volume x density; null when the source
        can't be read), typed_mass, left_out, volume (m^3), hardware (the hardware guess)}], bodies: [{name, parent,
        joint, motor, encoder, gyro, mounts, collision, part, typed_mass, mass (its pieces left in, or its typed
        weight), com (robot coordinates; null for no mass); in plugin mode also changed (the scrimmage-edits.toml
        keys set here: mass, collision, range, spring, damping, frictionloss, limit_solref)}], parts: [{name, folder, mass, com (from the last
        build; null before one), total_mass}], couplings: [{a, b, ratio}] and loops: [{body1, body2, point (CAD)}]
        (as the import file has them; [] in plugin mode), checklist: [{level: todo|check|error, text, target: {kind:
        piece|body|frame, keys}}], messages (what the last edit, undo or re-import dropped or guessed, plain words),
        build: {state: idle|building|failed, message}, can_undo, can_redo, read_only_reason}; long-polls like
        /api/bench/state. Every edit is saved at once; the part folders then rebuild in the background (one build at
        a time, the newest settings win) and the version goes up when the build is done. Outside edits of the import
        file show within 0.25 s (and go on the undo history); a file that stops reading as an import file, or a
        source that can't be read (the cad extra missing: 'Reading CAD files needs the cad extra: pip install
        "scrimmage[cad]"'), makes the part read-only with that reason; the build is then failed with it. In plugin
        mode pieces are [] and bodies come from the folder's part.toml with its overlay (joint: {kind, axis, range,
        spring, damping, frictionloss, limit_solref}, motor and encoder: slot names, mounts: names), and the checklist is the
        overlay's notes.
  GET  /api/part/view              -> {pieces: [{key, vert, face}]}: each piece's mesh (left-out ones too) in robot
        coordinates (base64 little-endian float32 xyz / int32 triangles, as the robot view's meshes); cached per
        source read and robot frame. Plugin mode: one entry per body with meshes (key: the body), in the part frame.
        {pieces: []} while the source can't be read.
  GET  /api/part/materials         -> {materials: {key: {key, label, density, printed}}, motors: [names], grips:
        [[key, label, friction estimate]] (parts/grip.py's materials, for the Grip picker)}.
  POST /api/part/edit              -> body {version, op, args}: scrimmage.cad.edits.apply_edit(op, args) (set_frame
        leaves the frame unchecked unless args has confirmed = true, which "Looks right" sends; plugin
        mode: set_mass {body, kg}, set_collision {body, mode}, set_joint {body, joint: {range?, spring?, damping?,
        frictionloss?, limit_solref?}} (null removes one), set_total {kg}; piece edits are 400 "per-piece materials need the STEP:
        import it instead"). Both modes: set_grip {body, grip: a parts/grip.py material key, a number (a measured
        friction) or null (the default)} writes the body's grip in its part folder's own edits (scrimmage-edits.toml):
        plugin mode the folder's; import mode the built folder holding that body, not rebuilt (a rebuild keeps it),
        400 on body for a body built into another's or a part not built yet; both on the history.
        Each state body carries `grip` (None: the default friction). 200 with the state (its messages say what the
        edit dropped); 400 {field, message} for an edit refused (nothing written); 409 when the settings changed after
        `version` (another tab, an undo, an outside edit: a build finishing doesn't count) or the part is read-only.
  POST /api/part/undo, /redo       -> body {version}: a 50-step history of the settings (the build's record of the
        folders it wrote is never undone); 200 with the state ({..., ok: false} when there is nothing to undo).
  POST /api/part/axis              -> body {piece, triangle, kind: round|flat}: cad.axis.fit_axis on the clicked
        triangle (an index into the piece's view faces); {point, axis} in CAD coordinates; 400 with the plain reason
        (a flat face picked as round, a click outside the piece, an unknown piece). With no triangle (a piece picked
        from the list) and kind round: cad.axis.piece_axis, the whole piece's largest round face.
  POST /api/part/reimport          -> body {version?}: reads the source again (the same path) and reconciles the
        settings (pieces keep theirs, matched by name then shape); 200 with the state, its messages saying what
        changed; 400 when it can't be read (the part is then read-only with the reason).
  POST /api/part/upload            -> the raw file as the body, header X-Filename (its name, %-encoded; only the
        last path part is used, and it must end .step/.stp/.stl/.obj): saved into parts/<import name>.source/ next
        to the import file, which then points at it, and re-imported (a dropped file replaces the source). With no
        part open it makes parts/<stem>.import.toml (made unique) in the robot config's folder (robot mode) or the
        working directory, its source in parts/<stem>.source/, and opens it (409 as for /api/app/open). Several
        files at once: header X-Files (a %-encoded JSON list of {name, size}, in the order the body holds them) in
        place of X-Filename; they must be STL or OBJ files (400 in one sentence for STEP files among them), and go
        in parts/<name>.source/meshes/ (replacing it), read together as a folder of them. Header X-Import-Again: 1
        is Import again on a copied source (state.source_copied): the new export keeps the settings as an ordinary
        re-import does. 200 with the state; 400 for a bad name or plugin mode, 413 over 512 MB.

Robot (`/api/robot/*`):
  GET  /api/robot/state[?since=N]  -> {version, path, display_path, read_only, read_only_reason, parts, errors,
        warnings, other_sections, can_undo, can_redo, mass_kg, com, bodies, joints, part_bodies, scenario_open,
        range, start, practice, shooter?} (range: [range] file as written or null; start: its named start or null;
        practice: the Drive tab's Practice switch, "off", "intake" or "shooting" (edits.practice_mode), null off the
        2026 field; shooter:
        only when a part is a Bench idea, null without a [shooter], else {intake_part, launcher_part (as written or
        null), intake_zone: it has a [shooter.intake]}). With `since`, returns
        at once if version != N, else long-polls up to 25 s (also noticing outside edits of either file).
        path is absolute; display_path is relative to the server's working directory when the file is under it.
        parts: [{name, stock, path, attach, pos, rot, params, ids, cad_pos, cad}] read from the document, so they are
        listed even when the config is invalid. cad_pos: for a part folder built from a CAD import (it has an
        import-origin.toml), the pos (m, with rot zero) that puts it where the CAD has it on what it attaches to
        (edits.cad_offset), else null. cad: for such a folder {import_id, part, hangs_on}, else null; hangs_on is
        the attach target the CAD hangs it on ("<instance>.<body>" when a part from the same import with that name
        is in the robot, else the marker's "<part>.<body>"), null when the robot itself carries it. A Bench idea's
        part (`bench = "<idea>.toml"`) also has bench (as written) and idea: {file (absolute; null when a team folder
        isn't set), mass (its `mass` key, kg, or null), preload (its `preload`, 0 by default), slots ({motorized
        shaft: "motor"}), inlets, outlets (their names), error (why the idea file doesn't load, else null), targets
        (where Snap can put it: [{part, kind: "inlet"|"outlet", box, label}], every other idea's inlets and outlets
        but those on a part hanging on this one, then {part: null, kind: "outlet", box: "intake"} for the
        [shooter.intake] zone; [] while the robot doesn't load)}, read from the idea file even when the config is
        invalid (targets aside); its params is {}. Other parts have neither key. An
        outside edit of an idea file (or a file it includes) builds the robot again, as a part folder's does. mass_kg, com,
        bodies and joints are null when the config is
        invalid or read-only; com: {height, forward, left} (m), the robot's center of gravity at its start pose
        (subtree_com of the robot body in that body's frame: the stock chassis's origin is on the floor at the frame
        center); joints excludes the free joint, bodies excludes the world body (a count).
        part_bodies: {instance: [body names]} (attach targets "<instance>.<body>"), null when read-only/invalid.
        errors: [{field, message}]: each [[part]]'s first error, each part checked on its own, and one for the rest
        of the file (validate.check, #391); an edit that adds one is refused (AttachMixin._robot_refusal).
        When the scenario names a robot config that can't be read, path is null, parts [] and the robot is
        read-only with the reason. The version keeps counting up when the robot document is replaced.
        scenario_open: true when the opened file is a scenario (the page then shows the Scenario tab). range: the
        config's [range] file as written (null: the plain field).
        inspection: null without an [inspection] section (or while the robot doesn't load), else {season, reason,
        lines: [{key, rule, measured, limit, over, estimate, text}] (SI; text in the Units and Language settings),
        over: [the warnings for what is over], report: [the lines `scrimmage inspect` prints]}.
        inspection_settings: [inspection] as written, {present, season, battery_mass, bumper_mass (kg; null when left
        out), seasons (newest first), field_season (the season with none set), defaults: {battery_mass, bumper_mass}
        (the estimates)}; null while the file doesn't parse.
        shooter_settings: the Shooter section's [shooter] (shooter_edits.settings): {present, editable, launchers
        [{name, kind}], spinners, rollers, mounts, intake_default_speed, ball_diameter, and with a [shooter]: kind,
        part, hopper {capacity, default}, stages [{name, part, path_length}], intake ({part, at, pos, size, rate,
        min_surface_speed} or null), beam_breaks [{at, fraction, lane, dio, active_low}], lanes (a count), read_only
        [{key, text}], intake_part, launcher_part, launcher (the launcher's settings: source inline|setup|fit,
        sources, setup, fit, file_values, file_error, inline, sections, keys, wheel_keys, lane_positions,
        lanes_editable, inlets, presets, preset_values, defaults, key_defaults; see shooter_edits.settings)} (null
        for a key left out); null while the file doesn't parse. A robot whose only errors are on [shooter]/setup or
        [shooter]/fit (that file gone or broken) isn't read-only: the Shooter section repoints it.
  GET  /api/robot/view             -> model_view of the current world (com: the robot's CG in the world, for the 3D
        view's CG marker), or {} when read-only/invalid. A robot with a Bench idea part also has ideas: [{instance,
        boxes: [{kind: "inlet"|"outlet", name, size (half sizes, m), pos, quat (world, start pose), mover, lpos,
        lquat (in the mover's frame, as a geom's)}]}], inlets first; a robot without one has no ideas key.
        A robot with a [shooter.intake] also has intake_zone: {pos, quat, size (full, m), origin, axes (its mount's
        frame)} in the world at the start pose (app_robot._intake_zone); one without has no intake_zone key.
        A ball shooter on a stock launcher part also has launcher_marks: {origin, axis, up, lanes, wheels (null for a
        roller or a Bench fit), roller, width, ball_diameter, wheel_diameter} in the world at the start pose
        (app_robot._launcher_marks); one without has no launcher_marks key.
  GET  /api/robot/library          -> {stock, folders, ideas}; folders lists each part folder (a folder holding part.toml)
        in the config's directory, in its parts/ subfolder, and in any added folders, once each: {name, path,
        slots, mounts, error, cad} (cad: {import_id, part, attach} from its import-origin.toml when it was built
        from a CAD import, else null; attach is the "<part>.<body>" it hangs on in the CAD, or null). Each stock entry
        names its root_body. ideas lists each Bench idea (a bench file) in the config's directory, in each of its
        immediate subfolders (ideas/), and in any added folders, once each: {name ([bench] name, else the file's
        stem), path (as a [[part]] bench names it), file (absolute), slots ({motorized shaft: "motor"}), inlets,
        outlets (names), error (why it doesn't load, else null), why_not (why it can't go on a robot, such as a
        piece that isn't a ball, else null)}; [] when there are none. Read from disk on every request (no folder
        is watched): the page asks again when it gets focus back.
  POST /api/robot/edit             -> body {version, op, ...}; ops and their fields:
        add     {name, stock | path | bench, attach?, pos?, rot?, params?, ids?}   (exactly one source: field error
                <name>/part) bench: a Bench idea's file; without pos, a part folder from a CAD
                import gets its cad_pos (see the state) for that attach: zero on the stock chassis's root body,
                -origins[B] on body B of a part from the same import
        remove  {name}
        rename  {name, new_name}   also rewrites attach targets, [[sensor]] bodies and [shooter] intake_part /
                launcher_part naming it. Its answer adds scenarios: [{path (shown), file (absolute), stamp, changes:
                [{step, step_name, old, new}]}], the scenario files that use this robot and still name the part,
                and tests: the same for the block tests (.test.toml), their changes [{block (1-based place, outermost
                first; null for [test] and [setup]), old, new}] (scenario_rename.py; written by
                /api/robot/scenarios/rename, not by the rename)
        attach  {name, attach, pos, rot}
        params  {name, params}   (a null value resets that parameter to its default; a Bench idea part's are mass and
                preload, a null removing the key)
        ids     {name, ids}
        start   {pose?: [x, y, deg] | null, named?: str | null, keep_pose?: bool,
                range?: a built-in range's name ("2026", "ladder", "station", ...) | null, floor_balls?: bool}
                where the robot starts and on which field (the fields but 2026 are the Test tab Setup's).
                range "2026" writes [range] file = "2026" (another range's named start goes), null removes [range]
                (the plain field); absent keeps the config's (one naming another range keeps it). pose writes
                [robot] start_pose (x, y in m from the field's center, the WPILib 2027 frame, rounded to 1 µm;
                heading in degrees, (-180, 180]) and removes [range] start; named writes [range] start and removes start_pose (the loader refuses
                both); a null pose or named clears the start. keep_pose true (the Test tab's field picker) with
                named keeps a start_pose still on the field instead of writing named. floor_balls false writes
                [range] floor_balls = false, true removes it. Field errors: start/range (another range), start/pose
                (not 3 numbers, off the 16.54 x 8.07 m field), start/named (the plain field has none),
                start/floor_balls, start/keep_pose; an unknown named start is the loader's status error.
        practice {mode: "off" | "intake" | "shooting"}   the Drive tab's Practice switch (edits.set_practice): writes
                that mode's practice source and the sink behind the hub, or removes them (off); zones by other
                names stay. Field error practice (another mode, or a robot not on the 2026 field)
        battery {nominal_voltage?, resistance?}   [battery] (V, ohm); null removes the key (the default);
                field errors battery/nominal_voltage (a number above 0), battery/resistance (0 or more)
        inspection {on} or {key, value}   [inspection]: on adds the (empty) section or removes it with what it holds;
                key season / battery_mass / bumper_mass (kg), null removes it and keeps the section. Field errors
                inspection/on, inspection/<key>
        shooter {action, ...}   [shooter] (shooter_edits.apply): add {part}, remove, set {key, value} or {values:
                {key: value}} (hopper.capacity, stage.<i>.<name|part|path_length>, intake.<key>,
                beam_break.<i>.<key>, lanes, setup, fit (a path, written relative to the robot file), wheels.<key>,
                hood.<key>, air.<key>, layout.<key>, <section>.custom = true (a preset's values written, the preset
                removed); null removes the key), source {to: inline|setup|fit, path} (where the launcher's settings
                come from: fit removes setup, [shooter.wheels] and [shooter.hood]; setup keeps what is written as
                overrides; inline writes a setup file's values under what is written, a fit's Add a shooter
                starters), add_stage, remove_stage {index}, move_stage {index, to}, add_intake, remove_intake,
                add_beam, remove_beam {index}. Field errors [shooter]/<key path> (the loader's too; lanes.<i>),
                [shooter]/section
        match {key, value}   a [match] key of the robot config (station / fms / timer / auto_seconds /
                teleop_seconds), the robot code panel's Match settings; null removes it, and the table with its last
                key. Field errors match and match.<key>; a value the loader refuses is its error, nothing written
        match_devices {matches: {slot: device}}   points each slot's ID (in its part's `ids`) at a device the robot code
                made: slot as the device check names it ("fl.drive", "fl.drive[1]" for one motor of a list), device as
                its rows' suggest_ids give it ("TalonFX:3", "TalonFX:3@CAN_S2" when the robot code uses several CAN
                buses, "ScrimmageMotor:fl_drive"; "TalonFX 3" too), always the slot's own device type (the short form's
                kind is kept: SparkMaxAbs stays an absolute encoder), its bus written as given (a refused bus is a
                devices/<slot> error). All the IDs change in one write and one undo step, validated once, so two slots
                can swap IDs. Field errors devices/<slot> (no such slot, another device type, a slot naming its own
                `device`, a CAN ID outside 0-62) and devices/matches (empty); a clash with another slot's ID is the
                loader's status error. Success also has restarting: true when a live session on this robot was asked to
                restart to use the new IDs (false otherwise; the restart runs on its own thread, and /api/robot/devices'
                restart says how it went), and restart_problem when it couldn't be asked (its recording isn't saved).
        motor   {slot, neutral?: "brake"|"coast"|null, invert?: bool|null}   a motor slot's neutral mode and invert,
                written into its `ids` entry as hand-written configs do (`drive = { ctre = "TalonFX:1", neutral =
                "brake" }`): a short ID becomes that table, and a table left with only its device goes back to the
                short ID. neutral null removes it (the device's default: coast for a TalonFX, else brake); invert
                true flips the motor from the part's own direction, false or null removes it. Field error
                motor/<slot> (a bad value, not a motor, no such slot).
        handoff {name, role: "feeds"|"fed"|null}   where the Bench idea part meets [shooter]'s counted path
                (edits.set_handoff): feeds writes [shooter] intake_part = name and removes [shooter.intake]; fed
                writes launcher_part = name and removes the launcher model's keys (part, fit, setup, wheels, hood);
                null removes this part's key; the part leaves the other end, and another idea at the end it takes
                loses it. Success also has removed: what went, as written (["[shooter.intake]"], ["part", "fit"],
                ['launcher_part = "launch"'] for another idea's end). Field error <name>/handoff (another role, no
                [shooter], not a Bench idea part); a lane count the idea's inlets don't match is the loader's
                status error.
        snap    {name, mine?: {kind, box}, target: {part, kind, box}}   moves the Bench idea part (only its pos;
                attach and rot kept, rounded to 1 µm) so its box `mine` sits on the target's center at the start
                pose (assembler/snap.py): an outlet on an inlet, an inlet on an outlet or the intake zone (target
                {part: null, kind: "outlet", box: "intake"}). Without mine, its first box of the kind that meets
                the target. Field error <name>/snap (not a Bench idea part, a robot that doesn't load, a target on
                this part or one hanging on it, a box that doesn't exist or doesn't meet the target).
        Success: {ok: true, version}. A rejected edit (field errors or validation): 200 with
        {ok: false, errors: [{field, message}]} and nothing is written. An add's part `path` (or `bench`) outside the
        config's folder but in a team folder is written as `{cad}/...` / `{code}/...`.
  POST /api/robot/undo, /api/robot/redo  -> body {version}; {ok: true, version}, or 200 {ok: false, errors} when
        there is nothing to undo/redo or the restored text would no longer validate (nothing is written).
  POST /api/robot/scenarios/rename -> body {old, new, files: [{file, stamp}]} (from a rename's answer): rewrites part
        old's names to new in those scenario and test files (tomlkit: the rest of each file as it was). {ok: true,
        files: [{path, file, changes}], refused: [{path, file, message}]}: a file that isn't one of the robot's
        scenarios or tests naming the part, or that changed on disk since it was listed (its stamp, the bytes' sha256), is refused and
        left as it is. The open scenario's update is its own edit (the Scenario tab's Undo); nothing goes on the
        robot's undo stack. 200 {ok: false, errors} when the robot no longer has part new in place of old (the rename
        was undone); 400 for a malformed body.
  POST /api/robot/folder           -> body {path}; adds a parts folder to the library. A relative path resolves
        against the config's directory (~ is expanded); it must be an existing directory (else 400).
        Returns {ok: true}.
  GET  /api/robot/code             -> {folder, display_folder, cwd, problem, problem_text, info, checks, start,
        battery, match, build_failed}: the
        robot code panel. cwd is [robot_program] cwd as written (null without a [robot_program]); folder the
        absolute folder it names (display_folder relative to the working directory when under it), null when
        there is no program or a team folder isn't set. problem says why the code can't be used (an unset team
        folder, a folder that isn't there, a folder with no robot project: robotcode.detect's summary), else null;
        problem_text: the same as a finished sentence, which the page shows as it is.
        info: robotcode.ProjectInfo {folder, kind: java|robotpy, vendors, tuner_swerve, python, summary} or null;
        checks: robotcode.checklist [{id, ok: true|false|null (information), message, fix: build_agent|
        gradle_build|install_lockstep|null, detail}] ([] without info; they run programs, so this takes a moment).
        gradle_built is ok when the folder has a jar in build/libs or compiled classes under build/classes (a
        build/ folder alone isn't: a failed build leaves one); while this editor's last Build now of the folder
        failed and nothing has built there since, it is that failed result (its message and detail), and
        build_failed is true (the page words its advice by that, not by the message).
        start: {picked, pose: [x, y, deg] (a named start's pose from its range) | null, range: the [range] file |
        null (the plain field), named: [range] start | null, named_starts: [names of the range's starts, in its
        order], floor_balls, fields: ["2026", null] (the picker's choices), range_read_only: true for a range the
        picker doesn't offer (shown by name), sentence: plain words ("Starts on the blue side, facing the red
        wall": the half of the field x is in, the wall within 45 deg of the heading, else "a side wall"; "Not
        picked yet")}. picked: the file has [robot] start_pose or [range] start. battery: {nominal_voltage,
        resistance (as written, null when left out), defaults: {nominal_voltage: 12.0, resistance: 0.02}}.
        match: {station, fms, timer, auto_seconds, teleop_seconds (as written, null when left out), defaults (the same
        keys, driverstation.MatchSettings's), stations}.
  POST /api/robot/code             -> body {folder, version?}: detects the robot project there (relative to the
        working directory, ~ expanded) and writes [robot_program] command and cwd (robotcode.program_table; its
        other keys stay; cwd as `{code}/...` when a team folder holds it but not the robot file, else relative) as
        one undoable edit. {ok: true, version, info}; 400 {ok: false, errors} with the plain summary when nothing
        there can start, or when it isn't a folder (nothing written); 409 when the robot is read-only; otherwise
        as an edit.
  POST /api/robot/code/fix         -> body {fix: build_agent|gradle_build|install_lockstep}: runs robotcode.run_fix
        for the robot's code on the fix worker, one at a time. {ok: true, id}; 400 for another fix or no usable
        robot code; 409 while a fix is running. Closing the editor stops a running fix's program.
  GET  /api/robot/code/fix[?since=N] -> {version, id, fix, running, lines: [its output lines, the last 1000],
        result: the re-checked item (a check as above) | null while running}; long-polls like the state.
  POST /api/robot/check            -> body {speed?, discard_recording?}: Start and check devices. Starts the robot
        document's program as /api/live/start does, refused the same ways (field start/unpicked while no start is
        picked, start/not_built, live/unsaved, 409 while a session is live (field live/already) or another simulation
        holds the lock (busy/run for a scenario run, busy/bench, busy/test)); it runs disabled
        (until someone enables it in Drive), and keeps running: the devices fill in as the code makes them.
  GET  /api/robot/devices[?since=N] -> {version, live, robot_time, settled, rows: [devicecheck.DeviceRow {slot,
        kind, expected, made, status: ok|waiting|missing|extra|other_type|not_checked, suggest: [devices], note,
        made_id, suggest_ids: made and suggest as a config writes them, "TalonFX:3@CAN_S2"}]}:
        the latest drive session's device check (started by /api/robot/check or Drive's Start), updated while it
        runs; the rows stay after it ends ([] before any). live: a session is starting, running or paused.
        robot_time: seconds since the robot connected (a device not made by MISSING_AFTER = 2 s is "missing", not
        "waiting"); settled: robot_time has reached 3 s, when every device made at start-up is in. restart: null,
        or how match_devices' restart went: "restarting" (asked), "restarted" (the new session started; it stays
        until the next start of its own), "failed" (restart_problem says why; else restart_problem is null). The
        version changes with the rows, settled, live or restart (not the clock alone); with `since` it long-polls
        up to 25 s.
Scenario (`/api/scenario/*`; 404 while no scenario is open, except /api/scenario/open and open_check):
  GET  /api/scenario/state[?since=N] -> {version, path, display_path, read_only, read_only_reason, robot_problem,
        top: {config, description, speed, require_lockstep, match}, steps: [{name, mode, duration, game_data,
        start_t, axes, buttons, povs, checks: [{kind, spec}], shots: [{view?, at?, width?, height?, camera?}],
        sheet}], errors, warnings, can_undo, can_redo, stations, match_keys}; each step also has inputs: the track
        CSV's path as written, or null. match: the [match] table as written ({} without one). stations and
        match_keys: driverstation.STATIONS and MATCH_KEYS, the [match] row's choices. Long-polls like /api/robot/state.
        top and steps are read from the document as written (null / {} / [] where a key is absent), so they are
        listed even when the scenario is invalid. start_t is the step's start time (the sum of the earlier
        durations). axes/buttons/povs: {"<port>": [values]}. A check with other than exactly one key has kind null
        and the whole table as spec. sheet: the [step.contact_sheet] table or null.
        robot_problem: why the scenario's robot config can't be loaded (missing or invalid), else null; the
        scenario is then read-only with read_only_reason "fix the robot first: ..." (also when the robot config is
        deleted while open: "the robot config <path> was deleted"; it recovers when the file is back). Unparsable
        TOML is read-only too, and so is the Robot tab then (the scenario's robot config isn't known).
        Writing rule (edit, undo, redo): while the file on disk is valid, a candidate is written only if it is
        valid; while it is invalid (its robot fine), a candidate is written if it has no more errors than the file
        now has (errors counts every step's errors: each step's load errors stop at its first, as the loader's do),
        so fixing one error at a time works even when fixing one reveals the next. Nothing is written
        while the robot has a problem. Run is refused until the file is valid.
        The version also goes up when the robot changing alters the scenario's errors or read-only state.
  GET  /api/scenario/track?step=i  -> {path, duration, t: [...], series: {"p0.axis1": [...], ...}}: step i's input
        track as its CSV has it (one series per column; buttons 0/1); 400 for a bad step, 404 when the step has
        no `inputs` or the file doesn't load.
  POST /api/scenario/edit          -> body {version, op, ...}; steps, checks and screenshots are 0-based indices:
        top             {key, value}               config / description / speed / require_lockstep; null removes
                                                   (changing config loads that robot config as the robot document)
        add_step        {after?, name?, mode, duration}   after null/absent appends; an empty name leaves it out
        duplicate_step  {step}
        delete_step     {step}
        move_step       {step, to}
        set_step        {step, fields: {name?, mode?, duration?}}   a null name removes it
        match           {key, value}               a [match] key (station / fms / timer / auto_seconds /
                                                   teleop_seconds); null removes it, and the table with its last key
        game_data       {step, value}              the step's game_data (after duration); null removes it
        inputs_file     {step, path}               inputs = "<file>.csv" (drops the step's axes/buttons/povs);
                                                   null path removes it
        trim_track      {step, start, end}         cut the step's track to start..end (0 <= start < end <=
                                                   duration) into a NEW <stem>.trim<N>.csv next to it, point
                                                   inputs there, duration = end - start; the old file stays
                                                   (undo brings it back); a rejected edit removes the new file
        inputs          {step, kind: axes|buttons|povs, port: 0-5, values: [...]}   null or [] removes the port
        add_check       {step, kind, spec}         spec: the check's value (a table, or text for *_touch)
        set_check       {step, check, spec: {kind: value}}
        delete_check    {step, check}
        add_shot        {step, spec: {view?, at?, width?, height?, camera?}}
        set_shot        {step, shot, spec}         merges; a null value removes that field
        delete_shot     {step, shot}
        sheet           {step, spec: {frames?, view?, width?, height?} | null}   merges; null spec removes the sheet
        Success {ok: true, version, robot_version}: robot_version is the robot document's version once the edit
        is in (the page knows the robot state it brings is its own); rejected 200 {ok: false, errors} (nothing
        written), as for the robot.
        While a drive session is live, an edit that changes config away from the session's robot config is 409
        "a drive session is live" (an outside edit of the file can't be refused: the robot document follows it).
  POST /api/scenario/undo, /api/scenario/redo -> as the robot's; refused like an edit when restoring would change
        config away from a live session's robot config. Success {ok: true, version, robot_version} as for edit.
  GET  /api/scenario/signals       -> signals(world) for the robot ({fixed, motors, joints, contacts, cameras, sensors,
        sensor_colors}), or {} when the robot config doesn't load.
  GET  /api/scenario/configs       -> {configs: [path, ...]}: robot configs for the header's dropdown, each as the
        scenario's `config` value would name it (relative to the scenario's folder, "/"-separated; absolute when
        no relative path exists): the *.toml files in configs/ under the server's working directory, then those
        next to the scenario that aren't scenarios themselves; sorted within each folder, each file once.
  GET  /api/scenario/open_check?path=<scenario> -> {robot_changes}: whether POST /api/scenario/open of that file
        would make the robot document another robot config (or none): false when its config is the robot open now.
        So the page asks before a change the Robot tab refused is dropped. 400 as for open when it isn't a
        scenario file. Works when the editor was opened on a robot config too.
  GET  /api/scenario/view          -> model_view(world, include_world=True) (robot geoms plus world_geoms for the
        field picker; also for hand-written robots), or {} when the robot config doesn't load.
  POST /api/scenario/run           -> body {version, speed?}: runs a snapshot of the scenario as it is now (speed
        overrides the scenario's: a number or "max"). {ok: true, id}; 200 {ok: false, errors} when the scenario
        has any errors or the speed is bad, with field "start/not_built" as /api/live/start's while the robot's Java
        code isn't built (checked first), or with field "start/unpicked" as /api/live/start's while the robot
        has no start and the scenario's [range] gives none; 409 when a run is already in progress (or a stale
        version).
  POST /api/scenario/run_all       -> Run all in this folder (batch_runs.py): every scenario file (classify) directly
        in the open scenario's folder, as saved, several at once as `scrimmage run <folder>/*.toml` runs them.
        {ok: true, files: N}; 200 {ok: false, errors} when the folder has none or can't be read; 409 while a run or
        another Run all is in progress.
  POST /api/scenario/stop          -> {ok: true}; asks the current run (if any) to stop, also while its robot
        program is starting (the robot program is killed), and stops Run all (the waiting files don't start).
        Closing the editor stops a run and Run all the same way.
  GET  /api/scenario/runs[?since=N] -> {version, runs: [{id, state: running|passed|failed|error|stopped, step,
        step_name, t, total_t, console, report, out_dir}], batch} newest first (this session's last 10). batch:
        null before any Run all, else the latest: {id, folder, display_folder, running, stopped, jobs, passed,
        items: [{path, name, state: waiting|running|passed|failed|error|stopped, why: the reason it couldn't run
        or null, run: a run as in runs (null when none started)}]} in name order. Long-polls like the state routes.
  GET  /api/scenario/run/<id>/<file> -> a file from that run's folder (a single Run's or Run all's: report.md,
        report.json, screenshots, ...);
        404 for anything outside it or an unknown run. Like every /api/* route it needs the X-Scrimmage-Token header
        (never a query parameter), so the page fetches images into blob: URLs and shows text files as text.

  POST /api/scenario/open          -> body {path}: opens that scenario as the scenario document, as if it had been
        given to `scrimmage edit` (path relative to the server's working directory, ~ expanded); the robot
        document follows its config, and /api/robot/state then says scenario_open. {ok: true, robot_version: the
        robot document's version after the open}; 400 when it isn't a
        scenario file; 409 while a run is in progress ("a scenario run is in progress"). While a drive session
        is starting, running or paused, 409 "a drive session is live" unless the scenario's config is the live
        session's robot config (compared as resolved paths, or the same file): a scenario naming another config,
        none, with a TOML error, or naming a file that can't be read is refused (a recording just saved from that
        session opens). Works when the editor was opened on a robot config too.

Test (`/api/test/*`; 404 "no test is open" unless a test is open, except /api/test/new). See test_session.py:
  GET  /api/test/state[?since=N]   -> {version, path, test: the test as JSON (scrimmage/blocks/program.py to_json),
        palette (scrimmage/blocks/palette.py; null when the robot doesn't load), problems: [{place, message}] (a
        robot that doesn't load is one problem at place []), hints: [{place, message}] (palette.hints: what the
        test can run with but should know; never a reason to refuse a run), running: null|{kind: run|sweep|spread,
        progress: 0..1}, runs: list_runs (newest first; a sweep's runs have ids "sweep-NNN/NNN", a spread's
        "spread-NNN/NNN"; cancelled: Stop ended it), sweeps: [{id, target, values, cancelled, problems, rows}]
        (newest first), spreads: list_spreads ([{id, spread, placements, picked, sentence, cancelled, rows}], newest
        first), file_error: why the file as edited outside can't be read (the last good test is kept) or null,
        run_error: why the last run, sweep or spread couldn't run or null, last: {kind, id} of the last run, sweep or spread this editor made, or
        null, fields: test_session.field_choices() (the plain field {file: null, name, starts: []}, then every
        built-in range: {file, name, starts (file order), disc, ball_choice, stations}), station_starter: the starter
        feed blocks for the robot's field (start feeding from its first station, wait until 5 are in the hopper
        within 20 s, stop feeding) as JSON, or null on a field with no station, starter_hopper: the bodies Setup
        ticks as the hopper of a test with none (test_session.starter_hopper; [] without one)}; long-polls like /api/robot/state.
        The robot changing on disk (an edit, Import again, a part folder's files) shows in the next state's palette
        and problems.
  POST /api/test/save              -> body {test, version}: replaces the test and writes the file. {ok, version};
        400 with the block's place for a bad shape; 409 {error, state} when the test changed after `version`.
  POST /api/test/run               -> {ok: true} once the run starts on its thread; 409 {error, problems} while there
        are problems; 409 "Wait for the drive session to stop first." (and so on) while another simulation runs;
        409 while a test run is in progress or the file can't be read. The run is kept when it ends.
  POST /api/test/sweep             -> body {target, values} (scrimmage/blocks/sweep.py); refused as run; 400 for a
        target or values it can't sweep.
  POST /api/test/spread            -> runs the test once per placement of its [setup] floor_spread
        (scrimmage/blocks/spread.py) on thread "test-spread"; refused as run, and 409 "the floor spread needs a ball
        on the floor in front of the robot's start" when the field has none there (palette.floor_piece), 409 when
        the test has no floor spread, or 409 (spread.inside_robot) when a placement puts the ball inside the robot.
        The spread is kept (the newest 3) when it ends.
  POST /api/test/cancel            -> {ok: true}; stops the run, sweep or spread under way (a cancelled run is kept).
  POST /api/test/grip              -> body {body: "<instance>.<body>", grip: a material key | a number | null}: Setup's
        grip picker writes it in that path part's folder (its scrimmage-edits.toml, as the Part tab's set_grip), and
        the robot is built again; {ok, version}. 400 (nothing written) for a grip parts/grip.py refuses, a stock
        part, a body the part doesn't have or that touches nothing, or one the robot config's own [[part]] grip sets;
        409 while a run, sweep or spread goes.
  GET  /api/test/start_view[?hook=&bar=] -> Setup's start preview (test_session.start_view): {view (model_view of the
        robot config's world with the field, poses at its own start), frame (that start's [x, y, heading deg], world
        frame), forward (m the robot slides ahead until hook touches bar; 0 without them or when it can't), problem}.
  GET  /api/test/run/<id>          -> (<id>: "004", "sweep-002/003", "spread-001/002") result.json's fields plus id,
        signals and lines (the goal and air sentences `scrimmage test` prints); /view -> view.json; /motion -> motion.bin (application/octet-stream); 404 for a run that isn't
        kept.
  POST /api/test/new               -> body {robot?, folder?, from_part?} (default: the open robot): writes <robot
        stem>.test.toml in `folder` (default: next to the robot; made when missing) (<stem>-2.test.toml ... when
        taken) and opens it as /api/app/open does, answering {ok, made: [folders made]}. Its
        blocks are the starter blocks
        (test_session.starter_blocks: with a grabber on a field with rods, close its jaws at 4 V, lift with its arm,
        wait up to 10 s for a held piece and expect it held through 2 s; on a field with a station, its station_starter; else drive 0.3 m when the robot
        is a tank drive and the field has bars, then a lone hinge motor moved to 45 deg, or the first motor spun at 6 V
        for 2 s and all stopped; else wait 1 s), its hooks the robot's bodies named like a hook and its hopper those
        named like a hopper ("hopper", "intake", "indexer", or a grabber's "claw", "grabber", "gripper", "jaw"). With
        from_part: true and a part from a CAD import open ("Test it" in the Part tab): makes <import
        name>-standin.toml (the standin template carrying the built parts where the CAD has them, in front of the
        ladder range when a body is named like a hook, else facing the reef's floor coral when one is named like a
        grabber, else at the station range's chute when one is named like a hopper, else on the plain field:
        plain_field true) and <import name>.test.toml next
        to the import's parts/ folder, once each, and opens the test. Pressed again it opens the same test and adds
        the import's built parts the stand-in doesn't have yet, where the CAD has them (it never removes one);
        {ok, added: [their names], plain_field}. 409 while the parts are updating, didn't build or the part is
        read-only, 400 with no part open or in plugin mode.

Measure (`/api/measure/*`; 404 "no measurement file is open" unless one is). See measure_session.py, whose
docstring gives the file's JSON (`file`):
  GET  /api/measure/state[?since=N] -> {version, path, name, kind, tests: [{name, title, gives, need, steps, picture
        (the SVG), setup, trial: [{name, what, optional, type: reading|number|text|bool, units: [{unit, label}],
        unit (the starter's)}], value, formula, note, fit}] (the kind's tests, from forms.TEST), bases (the ball
        presets; [] for another kind), file (null when the file can't be edited), file_error (why not, or a shape
        problem; null), summary: {<test>: {error, fields: [{field, what, mean, low, high, spread, n, good, why,
        warnings, outliers, shown: {mean, low, high}, rows: [{trial, value, shown, outlier}]}]}} (the file as saved)};
        long-polls like /api/robot/state, reading the file again each second.
  POST /api/measure/summary        -> body {file}: {tests: the summary of the trials as typed}; nothing is written.
        400 for a file the JSON can't make (a bad date, a missing name); a reading problem is that test's `error`.
  POST /api/measure/fit            -> body {file, test: shot|stroke}: the fit of the trials as typed, with the
        numbers `scrimmage measure` prints: shot {what, held, value, band, band_text, rms_error, good, why, warnings,
        rows: [{measured, model, off}] (horizontal speeds, m/s; model and off null when the model ball isn't
        launched)}; stroke {conductance, band, band_text, model_time, measured_time, off (the model's time
        against the strokes' average: 0.03 is 3% slow), good, why, warnings}.
        400 with why it can't fit.
  POST /api/measure/save           -> body {file, version}: writes the file with tomlkit, changing only what changed
        (its comments stay). {ok, version}; 400 for a file the JSON can't make; 409 {error, state} when the file
        changed after `version`; 409 when the file can't be edited here (file_error).
  GET  /forms/<test>.html          -> the test's printable blank form (forms.form_html); like the static files it
        needs no token, so a plain link opens it. 404 for a test that isn't one.

Live (`/api/live/*`; a drive session, a scenario run, a bench job and a test run may run at once, each one at a time;
a simulation that runs alone (the FRC Driver Station app, Phoenix 6 devices) waits for no other and none starts
beside it: scrimmage.simslots):
  GET  /api/live/info              -> {port, status, run_active, can_start, start_problem, start_picked,
        real_ds_default, station_default}: port is the stream's
        WebSocket port; status is the session's {state: idle|starting|running|paused|stopped|error, error, config,
        t, mode, chosen_mode, enabled, paused, speed, speed_locked, recording, pokes, can_save, match, stations,
        nt_address} (nt_address: where the robot program serves NetworkTables while live, else null; mode
        is the effective mode, "disabled" while not enabled; chosen_mode is the one Enable runs; match is the
        session's {station, fms, timer, auto_seconds, teleop_seconds, game_data} with game_data the Drive tab's box,
        null before the session runs; stations lists the six); run_active is true while a
        scenario run is in progress; can_start is false when the robot document can't be driven (it doesn't load
        or has no [robot_program]), with start_problem saying why in Start's own words (else null). start_picked
        is false while a [[part]] robot has neither [robot] start_pose nor [range] start (Start then asks).
        real_ds_default is the robot config's [driver_station] real (false when it doesn't load): where the Drive
        tab's Driver Station choice starts; station_default is its [match] station (blue1 when it doesn't load),
        where the Station choice starts. status.real_ds is true while (and after) a session the FRC Driver Station
        app drives; its mode, enabled and match then come from the robot's own reports (real_ds_report), and
        status.driver_station is "connected" or "waiting for the Driver Station", and status.match.silent is true
        while connected but no DS packet has come for over 1 s.
  GET  /api/live/view              -> model_view(world, include_world=True) of the robot document (movers and
        movable included; frames list poses in its movers order), or {} when the robot config doesn't load.
  GET  /api/live/signals           -> signals(world) of the robot document, or {}.
  POST /api/live/start             -> body {speed?, discard_recording?, real_ds?, station?} (speed: a positive
        number, default 1, or "max"; real_ds: true when the FRC Driver Station app drives, null or absent for the
        config's [driver_station] real; station: one of the six, where the session starts instead of the config's
        [match] station, ignored when the real DS drives; 400 for any other value): drives the robot document's config. While the real DS drives, the stream's mode,
        enable, disable, match, pause, resume, step and record_start commands and its inputs are refused with a
        notice saying why. {ok: true}; 200 {ok: false, errors: [{field: "status",
        message}]} when the robot config doesn't load, has no [robot_program] or the speed is bad; 200 {ok: false,
        errors: [{field: "start/unpicked", message: "Pick where the robot starts first"}]} while start_picked is
        false (only the page asks: the CLI, the agent and the loader keep their default start); 200 {ok: false,
        errors: [{field: "start/not_built", message}]} (checked before start/unpicked) when the robot program's
        folder is a Java project that hasn't built on this computer (robotcode.built_at), whose last Build now
        failed (as /api/robot/code's gradle_built), or while Build now is running: the message says so in plain
        words (only the page's starts: the CLI's drive and run don't ask); 200 {ok: false,
        errors: [{field: "live/unsaved", message}]} when the last session left a recording that was never saved
        (the page asks, then starts again with discard_recording: true, which drops it); a recording counts as
        saved after a successful save_recording, until the next record_start. 400 when discard_recording isn't
        true or false; 409 while a session is already live. A session that can't start beside another
        simulation on this computer (one of them runs alone) ends in state error, whose error says why.
  POST /api/live/stop              -> {ok: true}; ends the session (also during the robot program's start-up).
        Closing the editor ends it the same way.
  POST /api/live/save_recording    -> body {path, overwrite?}: writes the recording as a scenario (NAME.toml and
        its NAME/ track folder); path relative to the server's working directory, ~ expanded. {ok: true, path,
        display_path, steps, pokes}; 200 {ok: false, errors} when the path is under neither the working directory
        nor the robot config's folder, nothing was recorded or it can't be written; a file or folder that already
        exists (without overwrite: true) is refused with field "save/exists". Overwrite replaces only an earlier
        recording, a NAME.toml whose first line is the recorder's "# Recorded in the Drive tab" comment: with or without
        overwrite, field "status" refuses a NAME.toml without that line (a hand-written scenario, a robot config), a
        NAME/ folder without such a NAME.toml, and a NAME/ folder holding anything but step<k>.csv files (and
        Trim's step<k>.trim<n>.csv copies). The old recording is moved aside and deleted only once the new one is in
        place; if it can't be put back after a failed save, the error names the folder it is kept in.

Stream (WebSocket on 127.0.0.1:<port from /api/live/info>): the handshake's Host must be 127.0.0.1 or localhost
with that port and its Origin the page's own (http://127.0.0.1:<http port> or http://localhost:<http port>), or it
is refused with HTTP 403 (and with 503 while 16 sockets already wait for their token); then the first message must
be {"token": "<session token>"} within 5 s, or the socket is closed (code 1008) with nothing sent. Then the server
sends:
  binary frames, little-endian packed: u32 seq, u8 source (0 live, 1 run), f64 t, u16 n, then n x 7 float32
        (x, y, z, qw, qx, qy, qz) per mover in the view's movers order; at most one per 33 ms per source.
  {"type": "state", "source": "live", ...status, readouts, signals, console (last 200 lines), console_seq} and,
        during a scenario run, {"type": "state", "source": "run", t, step_name, mode, range (the score counts or null)}; at most every 100 ms, each a
        full snapshot (latest wins: a slow page may miss intermediate ones).
  {"type": "notice", kind, text}: e.g. a refused command (queued; none are dropped while the page keeps up).
The page sends {"type": "input", "ports": {"<port>": {axes, buttons, povs}}} and {"type": "cmd", "cmd": ...}
(mode, enable, disable, pause, resume, step, speed, set_pose, push, move_body, reset, record_start, record_stop,
signals, match: any of station, fms, timer, auto_seconds, teleop_seconds and game_data, the box that reaches the robot
while it is enabled in Teleop); a bad command comes back as an error notice, malformed messages (JSON nested too deeply to parse among
them) are ignored; before the token, a malformed first message is refused like a wrong token. When the last page's
socket closes, every port is zeroed and the robot disabled and paused until a page reconnects.

`version` is required on edit/undo/redo/run (400 if missing); a mismatch is 409 and the page's next
state shows the reloaded document.

Status codes: 200 ok (including rejected edits), 400 malformed request or unknown op/endpoint body,
403 bad token or Host, 404 unknown endpoint or file, 409 read-only document, stale version/changed file or a run in
progress, 413 body over 1 MB, 500 unexpected failure. Every non-200 JSON body is
{ok: false, error: <message>, errors: [{field: "status", message}]}; non-field errors use field "status".
Robot field errors use "<instance>/<key>" (key: name, attach, pos, rot, param:<name>, ids:<slot>, part); scenario
field errors use "scenario/<key>", "step<i>/<key>", "step<i>/check<j>/<key>", "step<i>/shot<j>/<key>" and
"step<i>/sheet/<key>" (0-based).
"""

from __future__ import annotations

import logging
import math
import os
import secrets
import threading
import time
import webbrowser
from pathlib import Path

from .. import i18n
from . import part_session, recent, running, scenario_validate, validate
from .app_attach import AttachMixin
from .app_code import CodeMixin
from .app_files import FilesMixin
from .app_live import LiveMixin
from .app_robot import RobotMixin
from .app_scenario import ScenarioMixin
from .app_tests import TestMeasureMixin
from .bench_jobs import BenchJobs
from .bench_session import BenchSession, SessionError
from .doc import ConfigDoc
from .http_handler import _Handler, _Server
from .live import LiveManager
from .batch_runs import BatchRuns
from .runs import RunManager
from .server_common import FRAME_PERIOD, STATE_PERIOD, ApiError, classify, fit_idea
# re-exported: __main__ imports remember_opened from here, examples/blocks/ladder_climber _chassis_root_body
from .server_common import _chassis_root_body, remember_opened  # noqa: F401
from .simlock import SimLock
from .stream import StreamHub
from .measure_session import MeasureSession
from .test_session import TestSession

# The 404s while the open file's kind doesn't match the route (N_(): said with translated() when raised)
NO_ROBOT = i18n.N_("no robot is open")
NO_SESSION = i18n.N_("no idea session is open")
NO_PART = i18n.N_("no part is open")
NO_TEST = i18n.N_("no test is open")
NO_MEASURE = i18n.N_("no measurement file is open")
PAGE_WAIT = 3.0       # s a hand-over waits for an open page to answer before opening the browser
OPEN_AGAIN = 15.0     # s after a hand-over opened the browser, another doesn't open it again (the tab is loading)


class App(FilesMixin, AttachMixin, RobotMixin, CodeMixin, ScenarioMixin, TestMeasureMixin, LiveMixin):
    def __init__(self, path: Path | None, open_browser: bool = True, port: int = 0,
                 runs_dir: Path | str | None = None, parts_dir: Path | None = None):
        self.cwd = Path.cwd().resolve()
        self.open_browser = open_browser
        self.port = port
        self.token = secrets.token_urlsafe(24)
        self.url: str | None = None               # the page's address, once started
        self.ask_later = False                    # the first-run question was closed: not again in this run
        self._opened_at = -math.inf               # when a hand-over last opened the browser
        self.extra_folders: list[Path] = []
        self.robot: ConfigDoc | None = None
        self.robot_missing: str | None = None     # why there is no robot document (scenario mode only)
        self._missing_words = None                # ... a function wording it again (a Language change), or None
        self._missing_lang: str | None = None     # ... and the language robot_missing is in
        self._robot_target: Path | None = None    # the robot config the scenario names
        self._robot_ver = 0                       # the robot version while there is no robot document
        self.result: validate.Result | None = None
        self._robot_lang: tuple | None = None       # the language result and the robot's read-only reason are in
        self.scenario: ConfigDoc | None = None
        self.scenario_result: scenario_validate.Result | None = None
        self.scenario_read_only_reason: str | None = None
        self.scenario_robot_problem: str | None = None
        self.scenario_errors: list[dict] = []
        self._scenario_lang: str | None = None    # the language scenario_errors and the read-only reason are in
        self.test: TestSession | None = None      # the block test (robot mode; its robot is the robot document)
        self.bench: BenchSession | None = None    # the idea session (bench mode)
        self.part = None                          # the PartSession or PluginSession (part mode)
        self.measure: MeasureSession | None = None   # the measurement file (measure mode)
        self.back: Path | None = None             # part mode: the robot config (scenario, test) the part was opened from
        self._back_parts: Path | None = None      # ... and that robot's parts/ folder, where its imports go
        self._com: tuple | None = None            # (world, its CG) for the robot state
        self._view: dict | None = None
        self._scenario_view: dict | None = None
        self._signals: dict | None = None
        self._parts_seen = None                   # _parts_look() when the robot was last validated
        self._part_meshes: dict = {}              # (part.toml, its stat) -> the mesh files it names
        self._idea_includes: dict = {}            # (a Bench idea file, its stat) -> the files it includes
        self._ideas: dict = {}                    # (its files' stats, words) -> RobotMixin._idea_summary
        self._lock = threading.RLock()
        self._changed = threading.Condition(self._lock)
        # run progress has its own condition: the run's worker never waits for the app lock (edit validation)
        self._runs_cond = threading.Condition()
        self._httpd: _Server | None = None
        self._thread: threading.Thread | None = None
        # a drive session and a scenario run may run at once; both stream to the page through the hub
        self.simlock = SimLock()
        self.hub = StreamHub(self.token, lambda: self.port, self._live_message, self._live_client_gone)
        self.live = LiveManager(self.simlock, self.hub.publish, frame_period=FRAME_PERIOD, state_period=STATE_PERIOD)
        self._watch_frame = self._watch_state = -math.inf
        self._watch_seq = 0
        # runs go where `scrimmage run` puts them: runs/ in the working directory
        runs_dir = Path(runs_dir) if runs_dir else self.cwd / "runs"
        self.runs = RunManager(self._runs_changed, runs_dir=runs_dir,
                               simlock=self.simlock, watch=self._watch_run)
        # Run all in this folder: the open scenario's folder, several at once, reports beside the single Run's
        self.batch = BatchRuns(self._runs_changed, runs_dir, self.simlock)
        # the Bench tab's runs, sweeps, compares and galleries: one worker thread, jobs in order
        self.bench_jobs = BenchJobs(self.simlock, lambda: self.bench)
        # the robot code panel's fixes (a Gradle build, ...): one at a time on one worker thread, never under _lock
        self._fix_cond = threading.Condition()
        self._fix = {"version": 0, "id": 0, "fix": None, "running": False, "lines": [], "result": None}
        self._fix_again = None    # a failed fix's result worded again in the Language now (robotcode._failed), or None
        self._fix_thread: threading.Thread | None = None
        self._fix_cancel = threading.Event()
        # code folder -> (when, the failed gradle_built check, a function wording it again: robotcode._failed)
        self._build_failed: dict[str, tuple] = {}
        self._ranges: dict = {}   # (range file, its mtime) -> its named starts
        with self._lock:
            self._load(Path(path) if path is not None else None, initial=True, parts_dir=parts_dir)

    # -- what is open -----------------------------------------------------------------------
    @property
    def mode(self) -> str:
        """"bench" (an idea session), "part" (a CAD import or plugin part folder), "measure" (a measurement file),
        "robot" (a robot config, a scenario or a test) or "start" (nothing)."""
        if self.bench is not None:
            return "bench"
        if self.part is not None:
            return "part"
        if self.measure is not None:
            return "measure"
        return "robot" if self.robot is not None or self.scenario is not None or self.test is not None else "start"

    def _version_floor(self) -> int:
        """A version past every document's the app holds: a document that takes another's place starts there, so an
        open page's long poll returns and its newest-version-wins guards (app.js, scenario.js applyState) take it."""
        return 1 + max(self.robot_version, self.scenario.version if self.scenario else 0,
                       self.bench.version if self.bench else 0,
                       self.part.version if self.part else 0,
                       self.test.version if self.test else 0,
                       self.measure.version if self.measure else 0)

    def _load(self, path: Path | None, initial: bool = False, kind: str | None = None,
              parts_dir: Path | None = None, source: Path | None = None) -> None:
        """Make `path` (a robot config, scenario, bench file, folder, import file, CAD file or part folder; None:
        nothing) what the app holds, replacing what it held. kind "import" opens `path` as a part even when classify
        wouldn't (a folder of STL files), its import file made in `parts_dir` (default parts/ next to it); with
        `source`, `path` is the import file to make from that CAD file. Every
        version keeps counting up, so open pages' long polls return. Called with self._lock held; OSError when the
        file can't be read, CadError when an import-made folder's import file is gone (nothing is replaced then)."""
        kind = kind or (classify(path) if path is not None else None)
        floor = 0 if initial else self._version_floor()
        doc = ConfigDoc(path) if kind in ("robot", "scenario") else None
        test = TestSession(path, self.simlock, floor) if kind == "test" else None   # TestFileError: nothing replaced
        measure = MeasureSession(path, floor) if kind == "measure" else None
        # "Back to the robot": an import made for the open robot (its parts go in that robot's parts/, as Import CAD...
        # does) leads back to it; another import opened from the part leads back too while it is made for that robot
        back = robot_parts = None
        if kind == "import" and self.mode == "robot" and (self.scenario or self.robot) is not None:
            # from a test (Test it's, say): back to that test, the robot it runs on loaded with it
            back = (self.test or self.scenario or self.robot).path
            robot_parts = (self.robot or self.scenario).path.parent / "parts"
        elif kind == "import" and self.mode == "part" and self.back is not None:
            back, robot_parts = self.back, self._back_parts
        bench = part = None
        if kind in ("bench", "session", "fit"):
            # a Bench fit opens its idea's session, the idea on stage
            folder, stage = ((path, None) if kind == "session" else (path.parent, fit_idea(path)) if kind == "fit"
                             else (path.parent, path.name))
            bench = BenchSession(folder, lambda: None, stage=stage, version=floor, cwd=self.cwd)
        elif kind == "import":
            part = part_session.open_part(path, floor, parts_dir, source)
        old, self.bench = self.bench, bench
        old_part, self.part = self.part, part
        if robot_parts is not None and (part is None or Path(part.path).parent.resolve() != robot_parts.resolve()):
            back = robot_parts = None
        self.back, self._back_parts = back, robot_parts
        self.robot, self.robot_missing, self._robot_target, self._robot_ver = None, NO_ROBOT, None, floor
        self._missing_words = None
        self.scenario, self.extra_folders = None, []
        old_test, self.test = self.test, test
        old_measure, self.measure = self.measure, measure
        if kind == "robot":
            doc.version = floor
            self.robot, self.robot_missing = doc, None
        elif kind == "scenario":
            doc.version = floor
            self.scenario = doc
            self._point_robot(initial=initial)
        elif kind == "test":
            self._point_test_robot(initial=initial)
        self._revalidate()
        self._revalidate_scenario()
        if self._httpd is not None:
            self._register()
        if old is not None:
            old.close()
        if old_part is not None:
            old_part.close()
        if old_test is not None:
            old_test.close()
        if old_measure is not None:
            old_measure.close()

    def need_robot(self) -> None:
        """404 unless a robot config or scenario is open (the Robot, Scenario and Drive tabs' routes)."""
        with self._lock:
            if self.mode != "robot":
                raise ApiError(404, i18n.translated(NO_ROBOT))

    def need_test(self) -> TestSession:
        with self._lock:
            if self.test is None:
                raise ApiError(404, i18n.translated(NO_TEST))
            return self.test

    def need_measure(self) -> MeasureSession:
        with self._lock:
            if self.measure is None:
                raise ApiError(404, i18n.translated(NO_MEASURE))
            return self.measure

    def need_bench(self) -> BenchSession:
        with self._lock:
            if self.bench is None:
                raise ApiError(404, i18n.translated(NO_SESSION))
            return self.bench

    def need_part(self):
        with self._lock:
            if self.part is None:
                raise ApiError(404, i18n.translated(NO_PART))
            return self.part

    def remember_part(self) -> None:
        """The open part in the recent list: its import file, or the plugin part folder."""
        with self._lock:
            p = self.part.path if self.part is not None else None
        if p is not None:
            recent.remember(p, "import")

    def _user_path(self, path, what: str) -> Path:
        if not isinstance(path, str) or not path.strip():
            raise ApiError(400, i18n.t("path must be {what}", what=what))
        path = path.strip()
        if len(path) >= 2 and path[0] == path[-1] == '"':   # Explorer's Copy as path quotes it
            path = path[1:-1].strip()
        p = Path(path).expanduser()
        if p.drive and not p.root and not str(p)[len(p.drive):]:
            p = Path(p.drive + os.sep)   # a bare "C:" is the top of the drive, not its current folder
        return (p if p.is_absolute() else self.cwd / p).resolve()

    def _check_can_open(self) -> None:
        """409 while a drive session or a scenario run is live: they keep the robot document they started with."""
        if self.live.status()["state"] in ("starting", "running", "paused"):
            raise ApiError(409, i18n.t("a drive session is live; stop it first"))
        if self.runs.running:
            raise ApiError(409, i18n.t("a scenario run is in progress; stop it first"))
        if self.bench_jobs.active:   # this App's own job; another process holding the session lock never refuses
            raise ApiError(409, i18n.t("a bench run is in progress; wait for it to finish"))
        if self.test is not None and self.test.busy:
            raise ApiError(409, i18n.t("a test run is in progress; stop it first"))

    # -- a second `scrimmage edit` on the open part (running.py) ------------------------------
    def _register(self) -> None:
        """The open part in the registry of running Scrimmages (none while no part is open)."""
        running.register(self.part.path if self.part is not None else None, self.port, self.token)

    def handover(self, body: dict) -> dict:
        """POST /api/app/handover: another `scrimmage edit` on the part open here. The source is read again before
        the answer (import mode; under the session's version rule and file lock, as Import again does). Read: {ok:
        true}, then the state says a new export arrived (`sent`), and when no page answers within PAGE_WAIT s and
        body.open_browser, the browser opens on this server. Not read: {ok: false, error: why}, and nothing more
        (the part's state shows its own error). 409 when that part isn't open here (any more)."""
        path = body.get("path")
        if not isinstance(path, str) or not path:
            raise ApiError(400, i18n.t("path must be {what}", what="the part's path"))
        with self._lock:
            part = self.part
            if part is None or running._key(part.path) != running._key(path):
                raise ApiError(409, i18n.t("that part isn't open here any more"))
        if part.mode == "import":
            try:
                part.reimport({})       # not under the App's lock: a big source takes a while
            except SessionError as e:   # read-only, the file changed meanwhile, the source unreadable
                return {"ok": False, "error": e.message}
        threading.Thread(target=self._tell_page, args=(part, bool(body.get("open_browser")),
                                                       bool(body.get("inventor"))),
                         daemon=True, name="handover").start()
        return {"ok": True}

    def _tell_page(self, part, open_browser: bool, inventor: bool) -> None:
        """After a hand-over read the new export: the state says so; no page polling on -> the browser opens."""
        try:
            seen = part.page_saw(part.export_sent(inventor), PAGE_WAIT)
        except Exception:
            logging.getLogger("scrimmage.assembler").exception("hand-over")
            return
        if seen or not open_browser:
            return
        with self._lock:
            if self.part is not part or time.monotonic() - self._opened_at < OPEN_AGAIN:
                return
            self._opened_at = time.monotonic()
        try:
            webbrowser.open(self.url)
        except Exception:
            pass

    # -- lifecycle --------------------------------------------------------------------------
    def start(self) -> str:
        app = self

        class Handler(_Handler):
            pass
        Handler.app = app
        self._httpd = _Server(("127.0.0.1", self.port), Handler)
        self.port = self._httpd.server_address[1]
        self.hub.start()
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True, name="assembler-http")
        self._thread.start()
        url = self.url = f"http://127.0.0.1:{self.port}/#token={self.token}"
        with self._lock:
            self._register()
        if self.open_browser:
            try:
                webbrowser.open(url)
            except Exception:
                pass
        return url

    def stop(self) -> None:
        if self._httpd is not None:
            running.unregister(self.port)    # first: a window closing may not give us long
        self._fix_cancel.set()      # a running fix's program is stopped; its worker then finishes
        if self._fix_thread is not None:
            self._fix_thread.join(timeout=10)
        self.bench_jobs.stop()
        if self.bench is not None:
            self.bench.close()
        if self.part is not None:
            self.part.close()
        if self.test is not None:
            self.test.close()
        self.runs.stop()
        self.batch.stop()
        self.live.shutdown()
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None
        # no robot program from a run may outlive the editor: the run stops at once (Stop also interrupts a robot
        # start-up); a worker still busy after that gets its robot programs killed by their run tokens
        if not self.runs.join(30):
            self.runs.kill_robots()
            self.runs.join(5)
        if not self.batch.join(35):     # each run process has 30 s to end its run, then it is killed
            self.batch.kill()
            self.batch.join(5)
        if not self.live.join(30):
            self.live.kill_robots()
            self.live.join(5)
        self.hub.close()
