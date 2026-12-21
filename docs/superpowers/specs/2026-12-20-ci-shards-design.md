# CI in shards, and the flakes

## Why

The 2027 game is revealed at kickoff (early January 2027). That day the owner will have Claude, in another session,
build the new field and its elements the way earlier seasons' are built. If an element needs new simulation code (as
the 2020 color wheel would have), each change has to pass CI before it merges. Today that takes about 90 minutes
(the Windows jobs) and more when a sporadic failure forces a rerun. The owner wants that loop as short and as
dependable as possible before kickoff. The 2027 WPILib port comes next and will run CI many times, so it gains too.

Success: a push to a pull request is green or red in about 20 minutes, and a red is a real failure, not a flake.

## What CI is today (measured 2026-12-20)

- `.github/workflows/ci.yml`: `test` (Ubuntu, Python 3.11 and 3.13), `windows` (Python 3.11 and 3.13),
  `intake-grid`, `java`, `windows-java`, `freecad`. Each test job runs the whole suite in one serial `pytest`.
- The weekly scheduled run (2026-12-16): `test` 51-56 min, `windows` 88-91 min, `java` 15 min, `intake-grid` 12 min,
  the rest under 3 min. Setup before the first test: 2 min on Linux, 3 min on Windows.
- 298 test files. The slowest file (`test_test_browser.py`) is 7.5 min on Linux and 10 min on Windows; the top 25
  files are only about a third of the time. No single file dominates: the cure is running files in parallel, not
  fixing a few.
- Robot programs bind machine-wide ports (NetworkTables 5810, the DS socket's 1110/1740) and many tests depend on
  real time (Phoenix, pacing). Running tests in parallel on one runner would need port isolation (which the 2027 port
  changes again) and would add CPU contention to the timing-sensitive tests. So: parallel jobs, one test at a time in
  each.
- `main` has no branch protection. Merging is by hand once CI is green.
- The repository is public: Actions minutes are free. The free plan runs at most 20 jobs at once.
- `pytest -v -rs` replaces pytest's default end-of-run summary (`-r fE`), so a failed job's log has no list of
  FAILED tests at the end.

### Failures in CI since 2026-11-01 (48 failed runs of 155)

Most were real breakages that were fixed (MuJoCo 4.1 dropping `solmix`, tomlkit 0.15.3, Windows path bugs, a stale
Windows lockstep DLL). The ones that came and went without a code change:

- **Browser tests timing out** (Playwright `TimeoutError` after 20-30 s): `test_assembler_browser.py`
  (`test_add_arm_set_id_invalid_id_undo_and_pick`, `test_a_vec3_parameter_is_three_number_boxes_saved_as_a_list`),
  `test_i18n_test_tab_browser.py::test_a_runs_outcome_and_the_runs_list_follow_the_language` (5 times),
  `test_part_browser.py` (`test_test_it_puts_the_part_on_a_stand_in_and_opens_the_test_tab`,
  `test_a_snapped_hinge_takes_a_typed_pivot_point`), `test_test_browser.py`, `test_drive_record_browser.py`.
- **Real-time robots** (Phoenix 6 runs at wall-clock speed): `test_fastmode_e2e.py`, `test_java_e2e.py`
  (`test_java_maxswerve_auto_scenario`), `test_bridge.py` pacing tests, `test_runner.py` Phoenix skip-ahead,
  `test_rev_py_e2e.py::test_robot_clock_matches_scrimmage_time`, `test_session.py::test_nt_reads_through_session`.

### A test-order bug found while measuring

`tests/test_installed_copy.py::test_dash_s_reaches_what_scrimmage_starts` replaces `sys.flags` with a
`SimpleNamespace(no_user_site=1)`. When `scrimmage.__main__.main()` then imports a module for the first time,
importlib reads `sys.flags.verbose` and raises; pytest's own error report then fails the same way and the whole run
stops with INTERNALERROR. Run alone it fails every time; in CI it passes only because earlier tests already imported
those modules. Sharding changes the order, so this must be fixed first: build the stand-in from the real flags with
only `no_user_site` changed.

## Goals

1. A pull request's CI is done in about 20 minutes (the slowest shard plus setup), down from about 90.
2. Every test still runs on every push, on Linux (3.11, 3.13) and Windows (3.13); Windows 3.11 runs on `main`
   pushes and the weekly run.
3. One check says whether everything passed, so merging on green means looking at one status.
4. A sporadic failure in a known-flaky kind of test doesn't turn the run red, and is still reported where the owner
   (and Claude) will see it.
5. The recurring flakes above are fixed where the cause can be found, not only rerun.
6. A failed job's log ends with the list of what failed.

## Non-goals

- Running tests in parallel inside one job (pytest-xdist): see above.
- Choosing tests by what a change touched: the areas are too coupled to trust a guess as the merge gate.
- Paid larger runners.
- Speeding up individual slow tests, beyond what the flake fixes do.
- The `java`, `windows-java`, `freecad` and `intake-grid` jobs keep their shape (all under 15 minutes).

## Anti-goals (failure even if it works)

- A test silently run by no shard (a new file, a renamed file, a file missing from the timing data).
- A real failure turned green by a rerun: reruns apply only to the marked kinds below, a fixed small number of
  times, and a test that fails every time still fails.
- Flakes made invisible: every rerun is listed in the run's summary page.
- Developers or students needing anything new to run the tests locally: plain `pytest` keeps working unchanged.

## Approaches considered (owner chose A, 2026-12-20)

- **A. Shards: the suite split across parallel CI jobs** (chosen). Each Linux and Windows test job becomes N jobs,
  each running a share of the test files balanced by recorded duration. No test changes, no port isolation; timing
  tests keep a runner to themselves. Costs only repeated setup (2-3 min a shard), which is free here.
- **B. pytest-xdist inside each job.** Needs per-test NetworkTables and DS ports through every robot launch (redone by
  the 2027 port) and adds CPU contention to the flaky timing tests.
- **C. Run only tests related to the change.** Fast when right; a wrong guess merges a break.

Flake work goes with A: targeted reruns plus fixing the recurring causes.

## Design

### Splitting the suite

- A small pytest plugin in `tests/conftest.py` (or a module it loads): option `--shard K/N` (1-based). Without it,
  nothing changes.
- Splitting is **by file**, so module-scoped fixtures (there are about 90 module- and session-scoped fixtures) are
  set up once per run, as today.
- Files are assigned greedily: longest first, each to the shard with the least time so far (longest-processing-time
  packing). The assignment depends only on the collected file list and the timing data, so every shard computes the
  same partition.
- Timing data: `tests/durations.json`, committed, seconds per test file, separately for `linux` and `windows` (the
  plugin picks by `sys.platform`). A file missing from it counts as the median file time, so it is still run, just
  less well balanced.
- A tool refreshes the timing data from CI: `tools/ci_durations.py` reads the per-file times of the latest green
  `main` run (from the JUnit XML each shard uploads as an artifact, or from the job logs) and rewrites
  `tests/durations.json`. Refreshed by hand when the balance drifts; no automation commits to the repository.
- Coverage check: each shard writes the files it ran into its JUnit XML (or a small list artifact); the summary job
  (below) checks that the shards' files together are exactly the collected files, each once. A unit test of the
  splitter checks the partition on made-up file lists (every file in exactly one shard; deterministic).

### The workflow

- `test`: matrix `python-version` x `shard` 1..4.
- `windows`: matrix `python-version` x `shard` 1..6; on `pull_request`, `python-version` is only 3.13; on `push` to
  `main` and `schedule`, 3.11 and 3.13.
- The `windows` job's extra steps (build the lockstep DLL from source, upload it, check the committed DLL's stamp,
  test the committed DLL) run once, in shard 1 of 3.13 (the upload) and wherever they run today otherwise, not in
  every shard. The builder decides the cleanest split (one small separate job is fine).
- `pytest -v -r fEs --shard K/N` (the failed and errored tests back at the end of the log, skips still listed).
- Each shard has a `timeout-minutes` of about twice its expected time (Linux 35, Windows 45), so a hung test fails
  in minutes instead of the 150 today.
- An **`all tests`** job `needs:` every job in the workflow and runs `if: always()`: it fails unless every job it
  needs succeeded, runs the coverage check, and writes the step summary (failed tests by shard, every rerun). This
  is the one status to check before merging.
- Concurrency: on a pull request, 8 Linux + 6 Windows + `intake-grid`, `java`, `windows-java`, `freecad` = 18 jobs,
  under the plan's 20. On `main` (+6 Windows 3.11) some jobs queue; that is fine.
- `concurrency:` group per ref with `cancel-in-progress: true` for pull requests, so a new push stops the old run
  (not for `main`, so each merge is tested).
- Caches where setup measurably repeats: Playwright's Chromium (keyed by the pinned `playwright` version) and, on
  Windows, the Mesa download (keyed by `MESA_VERSION`). Optional: setup is only 2-3 minutes; skip a cache that
  doesn't save at least ~30 s.

### Reruns for the known-flaky kinds

- `pytest-rerunfailures` in the `dev` extra.
- Two marked kinds get reruns: `browser` (already a marker) and a new `realtime` marker for tests whose robot runs
  at wall-clock speed or that assert wall-clock pacing (Phoenix 6 and fast-mode e2e, the bridge pacing tests,
  `test_runner`'s Phoenix tests, the REV/NT clock tests above). The builder marks them; the list above is the start.
- Reruns happen only when `SCRIMMAGE_RERUN_FLAKY=1` (set in CI), at most 2 per test, with a short delay. Locally,
  a failure is a failure.
- Every rerun shows in the summary job's page (test name, shard, the first failure's message), so a test that needs
  a rerun every week stands out.

### Fixing the recurring flakes

For each test listed under "Failures in CI", find the cause from the saved CI logs (the builder can fetch them with
`gh api repos/Altainia/scrimmage/actions/jobs/<id>/logs`) and fix it where it can be found: typically a wait on a
fixed time or on the wrong condition in a browser test, or a tolerance below what a slow runner reaches. A fix that
can't be found in reasonable time is left to the reruns and recorded in the design's calls list. The fixes never
loosen a physics check to hide a real difference.

### Local use and docs

- Plain `pytest` unchanged. `pytest --shard 2/4` works locally too (for reproducing a CI shard).
- A short "Running the tests" note (where the testing notes live today, or `docs/` if none) on shards, the
  `realtime` marker, refreshing `tests/durations.json`, and the `all tests` status.

## Calls made by Claude

- Four Linux shards and six Windows shards, from the measured times (about 12 and 15 minutes of tests each, plus
  setup). Revisit after the first runs.
- Windows 3.11 only on `main` and weekly, to stay under 20 jobs at once on a pull request.
- Split by file, not by test, to keep module fixtures whole.
- A custom ~50-line splitter instead of `pytest-split`, which splits by test and would break module fixtures apart.
- Reruns only on CI, only for `browser` and `realtime`, at most 2. `SCRIMMAGE_RERUN_FLAKY=1` is set in the `java`
  and `windows-java` jobs too (`test_java_maxswerve_auto_scenario` flaked there).
- The Windows shards test the **committed** prebuilt lockstep DLL, not one built in the same job. A separate small
  Windows job builds the DLL from source, uploads it as the `lockstep-win-dll` artifact and runs the committed DLL's
  stamp check, which fails the run after a C++ change until the new DLL is committed. So a green run means the
  committed DLL matches the source, and the shards tested the DLL that ships. The shards don't wait on a build.
- The coverage check accounts for files a job leaves out on purpose (the Windows shards' `--ignore` of
  `tests/test_lockstep_windows_dll.py`, which the DLL job runs).
- The first `tests/durations.json` comes from the per-test timestamps in the 2026-12-16 weekly run's job logs (CI
  writes no JUnit XML yet); later refreshes may use the shards' JUnit XML.
- A rerun doesn't rebuild module-scoped fixtures. A `realtime` test whose robot is a module fixture may not be helped
  by a rerun; such a test needs its flake fixed (or a function-scoped robot) rather than the marker alone.

## Left to the builder

- Where the splitter lives, the JUnit/artifact plumbing, and how the summary job gathers shard results.
- Which caches are worth it.
- The exact `realtime` list, after reading each test.
