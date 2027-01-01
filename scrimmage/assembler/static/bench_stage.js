// The Bench tab's stage (the idea or result shown, its picture, headlines and table); the strip under it is
// bench_strip.js (bench.js is the tab's store).

import { $, h, apiFile } from "./app.js";
import { units } from "./units.js";
import { t, i18n } from "./i18n.js";
import { renderStrip } from "./bench_strip.js";
import { bench, stageHooks, who, DID, JOB, changes, jobFailures, ideaOf, shownIdea, base, ideaName, ago, parseKey,
  applyState, emptyNote, missingNote, cantRun } from "./bench.js";
import { kindOf } from "./bench_fields.js";

// `goal` in a headline: the backticked parts as bold text nodes (never parsed as HTML), without the backticks.
function ticks(text) {
  return String(text).split("`").map((part, k) => (k % 2 ? h("strong", { class: "bench-tick", text: part }) : part)).filter((x) => x !== "");
}

// -- pictures (token-protected files, fetched into blob: URLs) ----------------------------------------
const pics = new Map();   // path -> {stamp, url, waiting}
export function picture(path, stamp) {
  if (!path) return null;
  const have = pics.get(path);
  if (have && have.stamp === stamp) return have.url;
  if (have && have.url) URL.revokeObjectURL(have.url);
  const rec = { stamp, url: null };
  pics.set(path, rec);
  apiFile(`/api/bench/file?path=${encodeURIComponent(path)}`).then(({ blob }) => {
    if (pics.get(path) !== rec) return;
    rec.url = blob ? URL.createObjectURL(blob) : "";
    renderStage();
    renderStrip();
  });
  return null;
}

// The pictures of what the stage shows: {main, gif} paths. The session's result (a sweep or compare) shows its
// chart, as the server names it; an idea's run, or a kept one, its side path and pass GIF.
function stagePictures(lt, result) {
  if (result) return { main: (result.pictures || [])[0] || null, gif: result.gif || null };
  const p = (lt && lt.pictures) || {};
  return { main: p.path_side || null, gif: p.pass_gif || null };
}

// A sweep's or compare's table header in plain words. The CSV is SI: exit speed and peak load are shown in the Units
// setting, to 4 significant figures, as the CSV has them. A swept key keeps its name; a length, weight or speed key's
// values are shown in the Units setting too (as From and To are), the unit in its header: "wheel.top.diameter (in)",
// for `diameter_in` as for `diameter`.
const COLUMN = { idea: () => t("idea"), out: () => t("got out"), jammed: () => t("jammed"),
  exit_speed: () => t("exit speed ({unit})", { unit: units.name("speed") }), elevation_deg: () => t("elevation (°)"),
  spin_rps: () => t("spin (turns/s)"), speed_drop_pct: () => t("speed drop (%)"),
  peak_load_n: () => t("peak load ({unit})", { unit: units.name("force") }) };
const COLUMN_KIND = { exit_speed: "speed", peak_load_n: "force" };
const columnName = (c) => (COLUMN[c] ? COLUMN[c]() : undefined);

// a swept key's column: {kind, inches, key (without `_in`)}, or null for one shown as the file has it
function sweptColumn(c) {
  if (COLUMN[c]) return null;
  const inches = /_in$/.test(c), key = inches ? c.slice(0, -3) : c;
  const { def } = parseKey(key);
  const kind = kindOf(key);
  return kind && (!inches || (def && def.length)) ? { kind, inches, key } : null;
}

// A kept run in a comparison (#354): "kept Jan 1", from when it ran, in the page's language; its name, with the name
// it was kept under; and the words on hover.
const dateOf = (ts, opts) => (typeof ts === "number" ? new Date(ts * 1000).toLocaleString(i18n.lang, opts) : "");
export const keptMark = (ts) => (typeof ts === "number" ? t("kept {date}", { date: dateOf(ts, { month: "short", day: "numeric" }) }) : t("kept"));
export const keptName = (k) => (k.label ? t("{name}: {label}", { name: k.name, label: k.label }) : k.name);
const keptWhy = (k) => (typeof k.ran === "number"
  ? t("Stored numbers from when it ran ({when}), with its own game piece and feed: not run again for this comparison.",
    { when: dateOf(k.ran, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) })
  : t("Stored numbers from when it ran, with its own game piece and feed: not run again for this comparison."));
// what a comparison compared: the ideas that ran, then its kept runs
export const compareNames = (r) => [...r.files.map(ideaName), ...(r.kept || []).map((k) => t("{name} ({kept})", { name: keptName(k), kept: keptMark(k.ran) }))];

function renderTable(result) {
  const wrap = $("#bench-table-wrap");
  const vt = result && result.table;
  wrap.hidden = !vt || !vt.rows.length;
  $("#bench-table-note").hidden = true;
  if (wrap.hidden) { $("#bench-table").replaceChildren(); return; }
  const swept = vt.columns.map(sweptColumn);
  const cell = (x, c) => {
    if (x === "nan") return "–";
    const v = Number(x);
    if (x === "" || !Number.isFinite(v)) return x;
    if (swept[c]) return String(+units.toDisplay(swept[c].inches ? units.fromKey(v, "in") : v, swept[c].kind).toPrecision(5));
    const kind = COLUMN_KIND[vt.columns[c]];
    return kind ? String(+units.toDisplay(v, kind).toPrecision(4)) : x;
  };
  const head = (c, k) => columnName(c) || (swept[k] ? t("{key} ({unit})", { key: swept[k].key, unit: units.name(swept[k].kind) }) : c);
  // a comparison's kept run (marks[row].kept): its name and a "kept <date>" mark in place of the CSV's idea cell, a
  // number its stored results don't have left empty with the reason on hover; the rows that ran now are plain
  const marks = vt.marks || [];
  const row = (r, k) => {
    const m = marks[k];
    if (!m || !m.kept) return h("tr", {}, ...r.map((x, c) => h("td", { text: cell(x, c) })));
    const missing = new Set(m.missing || []);
    return h("tr", { class: "bench-row-kept", title: keptWhy(m.kept) }, ...r.map((x, c) => (c === 0
      ? h("td", {}, h("span", { text: keptName(m.kept) }), " ", h("span", { class: "bench-kept-mark", text: keptMark(m.kept.ran) }))
      : missing.has(vt.columns[c]) ? h("td", { class: "bench-cell-missing", title: t("Not in this kept run's stored numbers: a kept run keeps only its headline numbers.") })
        : h("td", { text: cell(x, c) }))));
  };
  $("#bench-table").replaceChildren(
    h("thead", {}, h("tr", {}, ...vt.columns.map((c, k) => h("th", { scope: "col", class: COLUMN[c] ? "" : "mono", text: head(c, k) })))),
    h("tbody", {}, ...vt.rows.map(row)));
  const anyKept = marks.some((m) => m && m.kept);
  const note = $("#bench-table-note");
  note.hidden = !anyKept;
  note.textContent = !anyKept ? ""
    : marks.some((m) => !m) ? t("The rows marked kept are stored numbers from when they ran, not run again; the others ran for this comparison. In the picture, a kept run is the picture it kept, marked kept.")
      : t("Every row is a kept run's stored numbers and picture from when it ran: nothing was run again.");
}

// What changed since the idea's last run, from summary.json's numbers (SI; the server never sends words for them):
// the pieces out of how many, jammed, the exit speed (in the Units setting, to the headlines' one place) and the
// angle; only what changed by more than its rounding. "" without a last run (a first run, an older folder).
const SPEED_STEP = 0.05, ANGLE_STEP = 0.5;   // half the shown rounding: a change smaller than this reads the same
export function sinceLine(now, was) {
  if (!now || !was) return "";
  const parts = [];
  const num = (v) => typeof v === "number" && Number.isFinite(v);
  if (now.out !== was.out || now.pieces !== was.pieces) {
    parts.push(now.pieces === was.pieces
      ? t("{was} → {now} of {n} got out", { was: was.out, now: now.out, n: now.pieces })
      : t("{was} of {wasN} → {now} of {n} got out", { was: was.out, wasN: was.pieces, now: now.out, n: now.pieces }));
  }
  if (num(now.jammed) && num(was.jammed) && now.jammed !== was.jammed) {
    parts.push(t("jammed {was} → {now}", { was: was.jammed, now: now.jammed }));
  }
  if (num(now.exit_speed) && num(was.exit_speed)) {
    const a = units.toDisplay(was.exit_speed, "speed"), b = units.toDisplay(now.exit_speed, "speed");
    if (Math.abs(a - b) >= SPEED_STEP) {
      const one = (x) => Number(units.number(x, 1)).toFixed(1);   // one place, kept: "16.0", as the headlines say it
      parts.push(t("exit speed {was} → {now} {unit}", { was: one(a), now: one(b), unit: units.name("speed") }));
    }
  }
  if (num(now.elevation_deg) && num(was.elevation_deg) && Math.abs(now.elevation_deg - was.elevation_deg) >= ANGLE_STEP) {
    // as the headlines say it: "53° up", "58° down", never a signed angle
    const dir = (d) => (Number(units.number(d, 0)) >= 0 ? t("{n}° up", { n: units.number(d, 0) }) : t("{n}° down", { n: units.number(-d, 0) }));
    parts.push(t("angle {was} → {now}", { was: dir(was.elevation_deg), now: dir(now.elevation_deg) }));
  }
  return parts.length ? t("Since the last run: {changes}", { changes: parts.join("; ") }) : t("The same as the last run.");
}

export const listOf = (xs) => (xs.length < 2 ? xs.join("") : t("{list} and {last}", { list: xs.slice(0, -1).join(", "), last: xs[xs.length - 1] }));

// The stage's words for the result on it (a sweep, a comparison or a kept run): {name, author, idea, changed, failed}.
export function resultWords(r) {
  const names = r.files.map(ideaName);
  const authors = [...new Set([...r.files, ...(r.kept || []).map((k) => k.file)].map((f) => (ideaOf(f) || {}).author).filter(Boolean))];
  const by = who(r.source);
  const keys = r.table ? r.table.columns.filter((c) => !COLUMN[c]) : [];
  if (r.kind === "keep") {
    const name = names[0] || t("An idea");
    return { name: r.label ? t("{name}: {label}", { name, label: r.label }) : t("{name}, kept run", { name }),
      author: listOf(authors) || t("someone"), idea: t("A kept run: its numbers and pictures as they were when it ran."),
      changed: r.t ? DID.run({ who: by, ago: ago(r.t) }) : "", failed: (why) => t("The run failed: {why}", { why }) };
  }
  if (r.kind === "compare") {
    const all = compareNames(r), kept = (r.kept || []).length;
    const fed = names.length ? t("Each idea with {name}'s game piece, fed its own way.", { name: names[0] }) : t("Each idea with the same game piece, fed its own way.");
    return { name: all.length ? t("Comparing {names}", { names: listOf(all) }) : t("Comparing ideas"), author: listOf(authors) || t("someone"),
      idea: !kept ? fed : !names.length ? t("Kept runs side by side: their stored numbers, nothing run again.")
        : t("{fed} Kept runs show their stored numbers, not run again.", { fed }),
      changed: r.t ? t("{who} compared these {ago}", { who: by, ago: ago(r.t) }) : "", failed: (why) => t("The comparison failed: {why}", { why }) };
  }
  return { name: names[0] ? t("{name}, swept", { name: names[0] }) : t("An idea, swept"), author: listOf(authors) || t("someone"),
    idea: keys.length ? t("How it does at each value of {keys}.", { keys: listOf(keys) }) : t("How it does at each value swept."),
    changed: r.t ? t("{who} swept this {ago}", { who: by, ago: ago(r.t) }) : "", failed: (why) => t("The sweep failed: {why}", { why }) };
}

export function changedLine(i) {
  const lt = i.latest;
  const ch = changes.get(i.file);
  const ran = lt && lt.t ? { t: lt.t, text: (DID[lt.kind] || DID.run)({ who: who(lt.source), ago: ago(lt.t) }) } : null;
  const ed = ch ? { t: ch.t, text: ch.own ? t("edited on this page {ago}", { ago: ago(ch.t) }) : t("changed outside this page {ago}", { ago: ago(ch.t) }) } : null;
  const last = ran && ed ? (ran.t >= ed.t ? ran : ed) : ran || ed;
  return last ? last.text : "";
}

// A results folder as the session folder sees it (`bounce_bar-sweep/20261228-101500`: a page sweep's dated folder
// names its idea too), else its last name.
function inFolder(path, folder) {
  const p = String(path || ""), f = String(folder || "");
  return f && p.length > f.length + 1 && p.startsWith(f) && "/\\".includes(p[f.length]) ? p.slice(f.length + 1) : base(p);
}

export function renderStage() {
  const s = bench.state;
  if (!s) return;
  const i = shownIdea();
  const lockEl = $("#bench-lock");
  lockEl.hidden = !s.lock;
  if (s.lock) lockEl.textContent = t("{who} is running {what}", { who: who(s.lock.source), what: s.lock.file ? ideaName(s.lock.file) : t("a bench") });
  const ro = $("#bench-readonly");
  ro.hidden = !(i && i.read_only_reason);
  ro.textContent = i && i.read_only_reason ? t("This idea can't be changed here until its file is fixed: {why}", { why: i.read_only_reason }) : "";
  const blocked = cantRun(i);   // nothing in it, or nothing comes in: Edit shape is the way on, not Run
  for (const b of ["#bench-run", "#bench-change-run", "#bench-sweep"]) {
    $(b).disabled = !i || !!i.read_only_reason || !!blocked;
    $(b).title = blocked;
  }
  $("#bench-edit").classList.toggle("btn-primary", !!blocked);
  const fit = i && i.fit;   // Fit for a robot: an idea with a ball and an outlet
  $("#bench-fit").disabled = !fit || !fit.ok || !!i.read_only_reason;
  $("#bench-fit").title = fit && !fit.ok ? t("Can't fit this idea for a robot: {why}", { why: fit.why })
    : t("Run the idea at several wheel speeds for a table a robot's shooter can shoot from");
  const onRobot = i && i.robot;   // Put on a robot…: an idea with a ball and no errors
  $("#bench-put").disabled = !onRobot || !onRobot.ok || !!i.read_only_reason;
  $("#bench-put").title = onRobot && !onRobot.ok ? t("Can't put this idea on a robot: {why}", { why: onRobot.why })
    : t("Pick a robot, then add the idea to it in the Robot tab");
  $("#bench-compare").disabled = s.ideas.length < 2;
  $("#bench-edit").disabled = !i || !stageHooks.edit;
  $("#bench-edit").title = stageHooks.edit ? t("Edit the shape in 3D") : t("Edit the shape in 3D (coming next)");
  // a result is on stage: Run, Edit shape and Change it act on one of its ideas, so they say which, on the buttons
  // (set before the no-ideas return, so they never keep a deleted idea's name)
  const named = bench.result && i ? i.name : null;
  $("#bench-run").textContent = named ? t("Run {name}", { name: named }) : t("Run");
  $("#bench-change-run").textContent = named ? t("Run {name}", { name: named }) : t("Run");
  $("#bench-edit").textContent = named ? t("Edit {name}'s shape", { name: named }) : t("Edit shape");
  $("#bench-change-title").textContent = named ? t("Change it: {name}", { name: named }) : t("Change it");
  if (!i) {
    $("#bench-name").textContent = t("No ideas yet");
    $("#bench-author").textContent = "";
    $("#bench-idea").textContent = t("Press New idea to start one.");
    $("#bench-changed").textContent = "";
    $("#bench-headlines").replaceChildren();
    renderTable(null);
    for (const id of ["#bench-keep", "#bench-uncalibrated", "#bench-failure", "#bench-running", "#bench-picture", "#bench-since"]) $(id).hidden = true;
    $("#bench-noresult").hidden = true;
    $("#bench-nopicture").hidden = false;
    $("#bench-nopicture").textContent = t("Nothing to show yet.");
    $("#tab-bench .bench-by").hidden = true;
    $("#bench-gif").disabled = true;
    $("#bench-gallery").disabled = true;
    return;
  }
  $("#tab-bench .bench-by").hidden = false;
  $("#bench-gallery").disabled = false;
  const r = bench.result;   // a sweep, compare or kept run, in place of the idea's run
  const kept = r && r.kind === "keep" ? r : null;   // shown as a run is: headlines and pictures, no table
  const words = r ? resultWords(r) : null;
  $("#bench-name").textContent = words ? words.name : i.name;
  $("#bench-author").textContent = words ? words.author : i.author || t("someone");
  $("#bench-idea").textContent = words ? words.idea : i.idea || "";
  $("#bench-changed").textContent = words ? words.changed : changedLine(i);
  $("#bench-run").title = blocked || (r ? t("Run {name} on its own", { name: i.name }) : "");
  if (r && stageHooks.edit) $("#bench-edit").title = t("Edit the shape of {name} in 3D", { name: i.name });

  // running: this page's jobs for the idea, queued or running (the server always settles them)
  const mine = bench.jobs.find((j) => (j.state === "queued" || j.state === "running")
    && (j.files.includes(i.file) || j.kind === "gallery" || (r && j.files.some((f) => r.files.includes(f)))));
  const runEl = $("#bench-running");
  runEl.hidden = !mine;
  if (mine) for (const b of ["#bench-run", "#bench-change-run"]) $(b).disabled = true;   // already on its way
  if (mine) {
    const what = mine.kind === "run" ? i.name : JOB[mine.kind] ? JOB[mine.kind]() : mine.kind;
    runEl.textContent = mine.state === "running" ? t("Running {what}…", { what })
      : s.lock && s.lock.source !== "page" ? t("Waiting: {who} is running {what}", { who: who(s.lock.source), what: s.lock.file ? ideaName(s.lock.file) : t("a bench") })
        : t("Waiting to run {what}…", { what });
  }

  const lt = r ? null : i.latest;
  const run = lt || kept;   // the run whose headlines are shown
  // Keep this run…: the idea's own latest run, when it finished and nothing is writing over its results
  const keep = $("#bench-keep");
  keep.hidden = !lt || !lt.keepable;
  keep.disabled = !lt || lt.kept || !!mine || !!s.lock;
  keep.textContent = lt && lt.kept ? t("Kept") : t("Keep this run…");
  keep.title = lt && lt.kept ? t("This run is kept: it is in the list on the idea's card")
    : t("Copy this run's numbers and pictures, so the next run doesn't write over them");
  const shownResult = r || lt;   // what the stage shows: never without its UNCALIBRATED line
  const fail = $("#bench-failure");
  const jf = r ? null : jobFailures.get(i.file);
  let why = null;
  if (r && r.ok === false) why = words.failed(r.error || t("no reason given"));
  else if (jf && (!lt || !lt.t || jf.t > lt.t)) why = t("The run failed: {why}", { why: jf.error });
  else if (lt && lt.ok === false) why = t("The run failed: {why}", { why: lt.error || t("no reason given") });
  else if (run && run.energy_failed) {
    why = t("This run went wrong inside the simulation (its energy check failed), so its numbers can't be trusted. It is not a verdict on the design: run it again, or ask the agent to look.");
  }
  fail.hidden = !why;
  fail.textContent = why || "";

  // the UNCALIBRATED line (the headlines' last) is shown once, on its own line (L3: the server's field, not its words)
  const heads = run ? run.headlines.filter((x) => x !== run.uncalibrated) : [];
  $("#bench-headlines").replaceChildren(...heads.map((x) => h("li", {}, ...ticks(x))));
  if (r && !kept && r.ok !== false && !(r.table && r.table.rows.length)) {
    $("#bench-headlines").append(h("li", { class: "bench-head-note", text: t("Its numbers are in {file}.", { file: inFolder(r.out, s.folder) }) }));
  }
  const since = $("#bench-since");
  const sinceText = lt && lt.ok !== false && !why ? sinceLine(lt.numbers, lt.previous) : "";
  since.hidden = !sinceText;
  since.textContent = sinceText;
  renderTable(r);
  $("#bench-noresult").hidden = !!shownResult || !!mine || !!blocked;   // no "Press Run" when it can't
  const unc = $("#bench-uncalibrated");
  unc.hidden = !shownResult;   // never a result without it
  unc.textContent = shownResult ? shownResult.uncalibrated : "";
  unc.title = shownResult ? t("Click to read all of it") : "";

  const p = stagePictures(lt, r);
  const stamp = shownResult ? `${shownResult.t}` : "";
  const gifBtn = $("#bench-gif");
  gifBtn.hidden = !!r && !kept;   // a chart has no moving picture
  gifBtn.disabled = !p.gif;
  if (!p.gif) bench.gif = false;
  gifBtn.setAttribute("aria-pressed", String(bench.gif));
  const path = bench.gif ? p.gif : p.main;
  const url = picture(path, stamp);
  const img = $("#bench-picture");
  if (url) {
    if (img.getAttribute("src") !== url) img.src = url;
    img.alt = r && !kept ? t("{name}: the chart", { name: words.name }) : bench.gif ? t("{name}: a piece going through, moving", { name: i.name })
      : t("{name}: the paths of the pieces, from the side", { name: i.name });
    img.hidden = false;
    $("#bench-nopicture").hidden = true;
  } else if (url === null && path && !img.hidden) {
    // fetching the next picture: keep the last one until it arrives
  } else {
    img.hidden = true;
    img.removeAttribute("src");
    $("#bench-nopicture").hidden = false;
    $("#bench-nopicture").textContent = path && url === "" ? t("The picture couldn't be loaded.") : shownResult ? t("This result has no picture.")
      : i.empty ? emptyNote() : missingNote(i) || t("No picture yet. Press Run to see it work.");
  }
}

// A card's one line on how its idea's last run went, from summary.json's numbers: "3 of 3 out, 16.0 ft/s"; "" for
// a run from before the numbers were kept.
export function cardResult(n) {
  if (!n || typeof n.out !== "number" || typeof n.pieces !== "number") return "";
  const out = t("{out} of {n} out", { out: n.out, n: n.pieces });
  if (typeof n.exit_speed !== "number" || !Number.isFinite(n.exit_speed)) return out;
  const speed = Number(units.number(units.toDisplay(n.exit_speed, "speed"), 1)).toFixed(1);
  return t("{out}, {speed} {unit}", { out, speed, unit: units.name("speed") });
}

// What a sweep swept: the CSV's columns that aren't its numbers (the swept keys), [] for a compare or without a table.
export const sweptKeys = (r) => (r.kind === "sweep" && r.table ? r.table.columns.filter((c) => !COLUMN[c]) : []);
