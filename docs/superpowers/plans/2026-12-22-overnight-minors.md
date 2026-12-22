# Overnight minors Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans.

**Goal:** Fix the deferred minors from PRs #82 (put on a robot), #83 (infinite zones) and #84 (speedup) that a person using scrimmage would meet.

**Architecture:** Small independent fixes, each with its own failing test first. No new behavior beyond what each item states.

**Tech Stack:** Python 3.11–3.13, mujoco, numpy; the assembler's static JS where named.

**Spec:** none: the items come from the final reviews' deferred-minor lists (~/code/scrimmage-notes/overnight-2026-12-22-*.md). Each item below states the intended behavior; rulings are provisional and marked "my call".

## Global Constraints

- American spellings; user-facing words through `t()` with keys kept outside the translated text; en-GB catalog entries only where spelling differs.
- Tests: `PYTHONPATH=$PWD:$PWD/tests /home/altainia/code/scrimmage/.venv/bin/python -m pytest -q -p no:cacheprovider <files>` from the worktree root. Never `uv run`. No `-n`.
- No new dependency. Every existing test passes unchanged unless an item says its behavior changes (say so in the report).

## Review Focus

1. A zone table with a finite center is still accepted exactly as before (no new refusals of valid configs).
2. An open session given a scenario whose zones differ in a real value (not a default) is still refused.
3. Snap on a part whose `rot` was written as ints or absent leaves the file's `rot` text byte-for-byte unchanged.
4. A made ball the robot did touch (picked up, scored, pushed out) still appears in the scenario report.
5. A robot config file not named robot-ish still appears in the Put dialog's robot list.

---

### Task 1: Zones minors (scrimmage/testrange/recycle.py, scrimmage/scenario_runner.py, scrimmage/testrange/build.py or wherever zone tables are parsed)

1. **Non-finite numbers.** A `[[source]]`/`[[sink]]` (and `[[range.*]]`) `center`, `size`, `height`, `keep` or `interval` that is NaN or ±inf is refused with the same kind of error a wrong type gets (name the table and key). Test: `interval = inf` and `center = [nan, 0]` (TOML `nan`, `inf`) each refused.
2. **Overlap warning names the table as written.** A zone from `[[range.source]]` is named `[[range.source]]` in `overlap_warnings` (today it always says `[[source]]`). Test both forms.
3. **Config zone errors name the config file.** A zone error from a robot config is prefixed the way the config's other errors are (the file name / config error convention used by build.py), not the literal `[range]`. Test.
4. **Open-session check compares parsed zones.** `_check_session_range` compares the scenario's and the session's zones after parsing with defaults (the same parser the world uses), so a scenario that writes a default (e.g. `keep = 6`, `interval = 0.5`) next to an otherwise identical session is accepted; a real difference is still refused. Test both.
5. **Untouched made balls.** A ball a source made that never interacted (by the same `took_part` rule field balls use in testrange/balls.py: preload, fed, touched by robot, scored, left play) is not listed as taking part in the scenario report; it is counted under the table like untouched floor balls. My call: "made" alone is not taking part. Test: a run where a source makes balls the robot never touches lists none of them; one the robot scores is listed.

### Task 2: Put-on-a-robot minors (scrimmage/assembler/)

1. **Snap writes only `pos`.** Snap must not rewrite `rot` (today `[0,0,30]` becomes `[0.0,0.0,30.0]`; app_robot.py around :438). Test: snap a part with an int `rot`, file's rot text unchanged; and one without rot gains none.
2. **Wording.** A robot that fails because of its Bench idea's errors points to the Bench tab, not "fix them in a text editor" (app_attach.py ~:149-153); other config errors keep the text-editor wording. Keys outside the text; add en-GB only if spelling differs. Test the message for both cases.
3. **Robot list by content.** GET /api/bench/robots lists TOML files that are robot configs by their content (the same check the app uses to open a config as a robot; e.g. a top-level robot table), not by name, so `ruff.toml` / `pyproject.toml` aren't listed and a robot config with any name is. Test with a ruff.toml and an oddly named robot config.
4. **Doc link.** docs/assembler.md:68's cross-reference links `parts.md#bench-ideas-on-a-robot` (check the anchor exists). A docs-link test if one exists already covers it; else no test needed.
