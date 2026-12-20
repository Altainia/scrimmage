"""The `all tests` job's verdict on a CI run (.github/workflows/ci.yml).

    NEEDS_JSON='${{ toJSON(needs) }}' python tools/ci_summary.py REPORTS_DIR --expect linux-3.13=4 [--expect ...]

REPORTS_DIR holds every shard's report (tests/shard_plugin.py's --shard-report), found as *.json at any depth. A
group is "<platform>-<python>", as in linux-3.13; `--expect GROUP=N` says it ran as N shards. NEEDS_JSON is the
workflow's `needs` object: each job's `result`.

Exit 0 only when every job in NEEDS_JSON succeeded, every expected group has its shards 1/N..N/N, each group's
shards collected the same files and ran each exactly once, and no shard has a failed test or a collection error.
A report without a shard (the java jobs' own runs) counts only for its failures and reruns. Reruns (tests marked
browser or realtime, retried on CI) don't fail the run; they are listed so a test that keeps
needing one stands out. The summary goes to $GITHUB_STEP_SUMMARY (the run's page) when set, else to stdout.
Standard library only: the job installs nothing."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


def _group(report: dict) -> str:
    return f"{report['platform']}-{report['python']}"


def _where(report: dict) -> str:
    return f"{_group(report)} {report['shard'] or 'whole job'}"


def summarize(reports: list[dict], expect: dict[str, int], needs: dict) -> tuple[bool, str]:
    """(passed, Markdown summary) for the shard `reports`, the expected shard count per group, and the workflow's
    `needs` (job name -> {"result": ...})."""
    problems: list[str] = []
    lines: list[str] = []

    bad_jobs = sorted(name for name, job in needs.items() if job.get("result") != "success")
    for name in bad_jobs:
        problems.append(f"job `{name}`: {needs[name].get('result')}")

    by_group: dict[str, list[dict]] = {}
    for report in reports:
        if report.get("shard") is None:   # a whole job's run (java, windows-java): its failures and reruns count below
            continue
        by_group.setdefault(_group(report), []).append(report)
    for group, n in sorted(expect.items()):
        got = by_group.get(group, [])
        have = {r["shard"] for r in got}
        for k in range(1, n + 1):
            if f"{k}/{n}" not in have:
                problems.append(f"{group}: no report from shard {k}/{n}")
        extra = sorted(have - {f"{k}/{n}" for k in range(1, n + 1)})
        if extra:
            problems.append(f"{group}: unexpected shards {', '.join(map(str, extra))}")
        if not got:
            continue
        collected = [tuple(r["files_all"]) for r in got]
        everything = set().union(*map(set, collected))
        if len(set(collected)) > 1:
            differ = sorted(everything - set.intersection(*map(set, collected)))
            problems.append(f"{group}: the shards collected different files: {', '.join(differ)}")
        runs: dict[str, int] = {}
        for r in got:
            for f in r["files_mine"]:
                runs[f] = runs.get(f, 0) + 1
        if len(have) == n:   # with a shard missing, its files are reported once, above
            for f in sorted(everything):
                if runs.get(f, 0) == 0:
                    problems.append(f"{group}: {f} was run by no shard")
        for f in sorted(f for f, c in runs.items() if c > 1):
            problems.append(f"{group}: {f} was run by {runs[f]} shards")

    failures = [(r, f) for r in reports for f in r.get("failed", [])]
    errors = [(r, f) for r in reports for f in r.get("collection_errors", [])]
    reruns = [(r, x) for r in reports for x in r.get("reruns", [])]
    ok = not problems and not failures and not errors

    lines.append("## All tests: " + ("all passed" if ok else "FAILED"))
    lines.append("")
    if needs:
        lines.append("Jobs: " + ", ".join(f"`{k}` {v.get('result')}" for k, v in sorted(needs.items())))
        lines.append("")
    if problems:
        lines.append("### Problems")
        lines += [f"- {p}" for p in problems]
        lines.append("")
    if failures or errors:
        lines.append("### Failed tests")
        lines += [f"- `{f['nodeid']}` ({_where(r)}, {f.get('when', '')}): {f.get('message', '')}" for r, f in failures]
        lines += [f"- `{f}` ({_where(r)}): could not be collected" for r, f in errors]
        lines.append("")
    if reruns:
        lines.append(f"### Reruns ({len(reruns)}): passed or failed after a retry; a test here every week is a flake "
                     "to fix")
        lines += [f"- `{x['nodeid']}` ({_where(r)}): {x.get('message', '')}" for r, x in reruns]
        lines.append("")
    for group in sorted(by_group):
        times = sorted((r["shard"], sum(r.get("seconds", {}).values())) for r in by_group[group])
        lines.append(f"{group} test minutes by shard: " + ", ".join(f"{s} {t / 60:.1f}" for s, t in times))
    return ok, "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("reports", type=Path)
    ap.add_argument("--expect", action="append", default=[], metavar="GROUP=N")
    args = ap.parse_args(argv)
    expect = {}
    for item in args.expect:
        group, _, n = item.partition("=")
        expect[group] = int(n)
    reports = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(args.reports.rglob("*.json"))]
    needs = json.loads(os.environ.get("NEEDS_JSON") or "{}")
    ok, text = summarize(reports, expect, needs)
    out = os.environ.get("GITHUB_STEP_SUMMARY")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(text)
    print(text)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
