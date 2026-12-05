"""Terminal table, CSV and charts for launcher runs."""

import csv
import math
import re
import textwrap
from pathlib import Path

from .. import i18n, installed
from .. import units
from ..measure import labels
from .inputs import Goal, LauncherConfigError
from .run import METRIC_KEYS, RunResult

def uncalibrated() -> str:
    """The line for setups that use no measurement, in the language now (American English in the CLI)."""
    return labels.line({}, labels.LAUNCHER) + "."

FOOTER_WIDTH = 135   # characters: a longer chart footer wraps, below the chart, so it doesn't widen the PNG; every
#   no-measurement line (the launcher's 122, the disc's 127) fits on one, as before measurements
NO_MATPLOTLIB = "charts need matplotlib: pip install matplotlib"   # a checkout's line; say no_matplotlib()


def no_matplotlib() -> str:
    """The line printed instead of charts without matplotlib: NO_MATPLOTLIB, or in an installed copy (which carries
    matplotlib) its installer step."""
    how = installed.how_to_get("scrimmage")
    return NO_MATPLOTLIB if how is None else f"charts need matplotlib: {how}"

Rows = list[tuple[dict, RunResult]]

# The launcher model's metrics shown in the Units setting (the printed table, the charts), by units kind; results.csv
# stays SI, its columns named as before. The bench passes its own (bench/compare.py SHOWN).
SHOWN = {"exit_speed": "speed", "exit_speed_sd": "speed", "spread_downrange_m": "field", "spread_lateral_m": "field"}


# A metric's SI suffix ("spread_downrange_m", "peak_load_n"): left off where the metric is shown in the Units setting,
# with that unit named after it ("spread_downrange (ft)"), as fields.key_kind leaves off a key's "_in"
SI_SUFFIX = re.compile(r"_(m|n|mps|kg|nm|pa)$")


# A launcher file's swept keys in SI (launcher/inputs.py) that are lengths, weights, forces or speeds, by units kind:
# a sweep chart's x axis shows them in the Units setting (write_charts' swept, key_kind). Angles, rps and the rest
# are charted as the file has them.
KEY_KINDS = {"ball.diameter": "length", "ball.mass": "mass", "ball.stiffness_n": "force", "wheels.diameter": "length",
             "wheels.width": "length", "hood.gap": "length", "launcher.height": "length", "launcher.width": "length",
             "goal.distance": "field", "goal.height": "field", "goal.diameter": "length", "feed.entry_speed": "speed"}


def key_kind(key: str) -> tuple[str, float, str] | None:
    """A launcher key's (units kind, SI per one of its values, its name without an SI suffix), or None: as
    bench/fields.key_kind, for write_charts' `swept`."""
    kind = KEY_KINDS.get(key)
    return (kind, 1.0, SI_SUFFIX.sub("", key)) if kind else None


def shown_name(metric: str, kind: str) -> str:
    """A metric's name with the unit it is shown in, for a printed header or a chart: "spread_downrange (ft)"."""
    return f"{SI_SUFFIX.sub('', metric)} ({units.unit_name(kind)})"


def calibration(setups) -> str:
    """The line for runs of `setups` (each with its `provenance`): which of the ball's stiffness, its bounce and the
    wheel's friction were measured, and from which file, and which are still estimates. A number measured in some
    runs only (a swept one) reads as an estimate."""
    return labels.line(labels.common([s.provenance for s in setups]), labels.LAUNCHER) + "."


def _fmt(v) -> str:
    """4 significant figures for floats (`nan` for NaN), plain text for everything else."""
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, (int, float)):
        return f"{float(v):.4g}"
    if isinstance(v, (list, tuple)):  # list-valued inputs: robot.velocity, feed.lanes, wheels.positions
        return "[" + ", ".join(_fmt(x) for x in v) + "]"
    return str(v)


def _swept_keys(rows: Rows) -> list[str]:
    return list(rows[0][0]) if rows else []


def _cells(rows: Rows, metrics=METRIC_KEYS, shown: dict[str, str] | None = None) -> tuple[list[str], list[list[str]]]:
    """The header and the rows' cells: SI, or with `shown` ({metric: units kind}) those metrics in the Units
    setting, the unit in the header ("exit_speed (ft/s)")."""
    shown = shown or {}
    keys = _swept_keys(rows)
    header = [*keys, *(shown_name(m, shown[m]) if m in shown else m for m in metrics)]

    def cell(m: str, v):
        return _fmt(units.to_display(v, shown[m]) if m in shown and isinstance(v, (int, float)) else v)
    body = [[*(_fmt(c[k]) for k in keys), *(cell(m, r.metrics[m]) for m in metrics)] for c, r in rows]
    return header, body


def format_table(rows: Rows, metrics=METRIC_KEYS, label: str | None = None, shown: dict[str, str] | None = None) -> str:
    """`label` (default uncalibrated(), or calibration()'s line), then a header and one line per row: the swept values and
    `metrics` (the rows' `.metrics`): the ball launcher's by default, the disc launcher and the bench pass their own.
    `shown` ({metric: units kind}: SHOWN, or the bench's) prints those metrics in the Units setting, the unit in the
    header; the swept values are as the file has them."""
    label = uncalibrated() if label is None else label
    header, body = _cells(rows, metrics, shown)
    widths = [max(len(h), *(len(r[i]) for r in body)) if body else len(h) for i, h in enumerate(header)]
    line = lambda cells: "  ".join(c.rjust(w) for c, w in zip(cells, widths)).rstrip()
    return "\n".join([label, line(header), *(line(r) for r in body)])


def write_csv(rows: Rows, path: Path, metrics=METRIC_KEYS) -> None:
    header, body = _cells(rows, metrics)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(body)


def default_charts(keys: list[str]) -> list[dict]:
    charts = []
    if keys:
        line = {"kind": "line", "x": keys[0], "y": "exit_speed"}
        if len(keys) > 1:
            line["series"] = keys[1]
        charts.append(line)
    return [*charts, {"kind": "shaft"}, {"kind": "landing"}]


CHART_KINDS = ("line", "landing", "shaft")


def check_charts(charts: list[dict], keys: list[str], metrics=METRIC_KEYS, kinds=CHART_KINDS) -> None:
    """Raise LauncherConfigError for a bad [[chart]] spec: an unknown kind, or a line chart whose x or series is not
    one of the swept `keys` or whose y is not a metric. Called before anything runs, and again by write_charts."""
    for spec in charts:
        kind = spec.get("kind")
        if kind not in kinds:
            raise LauncherConfigError(i18n.t("{chart_table} kind must be one of: {kinds}; got {kind}",
                                             kinds=', '.join(kinds), kind=repr(kind), chart_table="[[chart]]"))
        if kind != "line":
            continue
        x, y, series = spec.get("x"), spec.get("y"), spec.get("series")
        for what, key in (("x", x), ("series", series)):
            if key is not None and key not in keys:
                raise LauncherConfigError(
                    i18n.t("{chart_table} {what} = {key} is not a swept key; swept keys: {keys}", what=what,
                           key=repr(key), keys=', '.join(keys) or i18n.t("none"), chart_table="[[chart]]"))
        if x is None or y not in metrics:
            raise LauncherConfigError(
                i18n.t("{chart_table} line needs x (a swept key) and y (one of: {metrics}); got {y_setting}",
                       metrics=', '.join(metrics), chart_table="[[chart]]", y_setting="y = {}".format(repr(y))))


def label(combo: dict) -> str:
    return ", ".join(f"{k}={_fmt(v)}" for k, v in combo.items()) or "run"


def write_charts(rows: Rows, charts: list[dict], out_dir: Path, goals: list[Goal] | None = None,
                 metrics=METRIC_KEYS, kinds=CHART_KINDS, *, footer: str,
                 shown: dict[str, str] | None = None, swept=None) -> list[Path] | None:
    """Write one PNG per chart, `footer` (the result's own UNCALIBRATED line: calibration()'s for a ball launcher,
    the disc's or the bench's) under it, wrapped at FOOTER_WIDTH; None when matplotlib is missing. `goals` (aligned with rows) sizes the landing circle. The disc launcher passes its own `metrics` and
    `kinds` (line and shaft: its shots have no ball landing); the bench passes its own metrics and line charts only.
    `shown` ({metric: units kind}: SHOWN, or the bench's) charts those metrics in the Units setting, the unit on the
    axis ("exit_speed (ft/s)"); the landing chart is in the setting's field length; the CSV beside them stays SI.
    `swept(key)` (the bench's fields.key_kind) gives a swept key's (kind, SI per one, key without `_in`), so a line
    chart's x axis is in the Units setting too ("wheel.top.diameter (in)"), or None for one charted as the file has
    it."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        from matplotlib import pyplot as plt
        from matplotlib.patches import Circle
    except ImportError:
        return None
    keys = _swept_keys(rows)
    charts = charts or default_charts(keys)
    check_charts(charts, keys, metrics, kinds)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    def save(fig, name: str) -> None:
        lines = textwrap.wrap(footer, FOOTER_WIDTH)
        if len(lines) == 1:
            fig.text(0.5, 0.005, footer, ha="center", va="bottom", fontsize=7, color="#a33")
        else:   # under the figure, where the tight bounding box makes room for it
            fig.text(0.5, 0.0, "\n".join(lines), ha="center", va="top", fontsize=7, color="#a33")
        path = out_dir / name
        n = 2
        while path in written:
            path = out_dir / f"{Path(name).stem}-{n}.png"
            n += 1
        fig.savefig(path, dpi=100, bbox_inches="tight")
        plt.close(fig)
        written.append(path)

    for spec in charts:
        kind = spec.get("kind")
        if kind == "line":
            x, y, series = spec.get("x"), spec.get("y"), spec.get("series")
            y_kind = (shown or {}).get(y)
            x_kind = swept(x) if swept is not None else None
            numeric = all(isinstance(c[x], (int, float)) and not isinstance(c[x], bool) for c, _ in rows)

            def at(v):          # an x value as the chart shows it (a list-valued key's are placed by repr)
                return units.to_display(v * x_kind[1], x_kind[0]) if x_kind is not None and numeric else v
            fig, ax = plt.subplots(figsize=(7, 4.5))
            # Swept values may be lists (robot.velocity, feed.lanes), which can't be hashed or ordered: group and
            # place them by repr, in first-seen order.
            groups: dict[str, tuple[object, list]] = {}
            for c, r in rows:
                s_val = c[series] if series else None
                v = r.metrics[y]
                groups.setdefault(repr(s_val), (s_val, []))[1].append((at(c[x]),
                                                                       units.to_display(v, y_kind) if y_kind else v))
            order = list(dict.fromkeys(repr(c[x]) for c, _ in rows)) if not numeric else []
            ticks = {repr(c[x]): c[x] for c, _ in rows}
            for s_val, pts in groups.values():
                xs = [p[0] if numeric else order.index(repr(p[0])) for p in pts]
                ax.plot(xs, [p[1] for p in pts], marker="o", label=f"{series}={_fmt(s_val)}" if series else None)
            if not numeric:
                ax.set_xticks(range(len(order)), [_fmt(ticks[o]) for o in order])
            ax.set_xlabel(f"{x_kind[2]} ({units.unit_name(x_kind[0])})" if x_kind and numeric else x)
            ax.set_ylabel(shown_name(y, y_kind) if y_kind else y)
            if series:
                ax.legend()
            ax.grid(alpha=0.3)
            fig.subplots_adjust(bottom=0.15)
            save(fig, f"line-{y}-vs-{x}.png")
        elif kind == "shaft":
            fig, ax = plt.subplots(figsize=(7, 4.5))
            for c, r in rows:
                if r.trace:
                    ax.plot([t for t, _ in r.trace], [v for _, v in r.trace], label=label(c), linewidth=1)
            ax.set_xlabel("time (s)")
            ax.set_ylabel("shaft speed (rps)")
            ax.grid(alpha=0.3)
            if keys:
                ax.legend(fontsize=6)
            fig.subplots_adjust(bottom=0.15)
            save(fig, "shaft.png")
        elif kind == "landing":
            n = len(rows)
            cols = min(n, 3)
            nrows = math.ceil(n / cols)
            fig, axes = plt.subplots(nrows, cols, figsize=(4 * cols, 4 * nrows), squeeze=False)
            def field(v: float) -> float:          # a landing's meters in the setting's field length
                return units.to_display(float(v), "field")
            for i, (c, r) in enumerate(rows):
                ax = axes[i // cols][i % cols]
                if goals:
                    g = goals[i]
                    ax.add_patch(Circle((field(g.distance), 0.0), field(g.diameter) / 2.0, fill=False, color="k"))
                    ax.plot([field(g.distance)], [0.0], "k+")
                hits = [(field(p[0]), field(p[1])) for p in (l.at_goal for _, l in r.shots
                                                             if l is not None and l.at_goal is not None)]
                misses = [(field(p[0]), field(p[1])) for p in (l.floor for _, l in r.shots
                                                               if l is not None and l.at_goal is None)]
                if hits:
                    ax.scatter([p[0] for p in hits], [p[1] for p in hits], marker="o", label="at goal height")
                if misses:
                    ax.scatter([p[0] for p in misses], [p[1] for p in misses], marker="x", color="tab:red",
                               label="floor (never reached goal)")
                ax.set_title(label(c), fontsize=7)
                ax.set_aspect("equal", adjustable="datalim")
                ax.autoscale_view()
                ax.set_xlabel(f"downrange ({units.unit_name('field')})")
                ax.set_ylabel(f"lateral ({units.unit_name('field')})")
                ax.grid(alpha=0.3)
                if hits or misses:
                    ax.legend(fontsize=6)
            for j in range(n, nrows * cols):
                axes[j // cols][j % cols].axis("off")
            fig.tight_layout(rect=(0, 0.03, 1, 1))
            save(fig, "landing.png")
    return written
