// The Bench tab's stage (the idea or result shown, its picture, headlines and table) and the strip of the other ideas
// (bench.js is the tab's store).

import { $, h, apiFile } from "./app.js";
import { units } from "./units.js";
import { t, i18n } from "./i18n.js";
import { bench, stageHooks, who, DID, JOB, changes, jobFailures, ideaOf, shownIdea, base, ideaName, ago, parseKey,
  applyState, emptyNote, missingNote, cantRun } from "./bench.js";
import { kindOf } from "./bench_fields.js";

// `goal` in a headline: the backticked parts as bold text nodes (never parsed as HTML), without the backticks.
function ticks(text) {
  return String(text).split("`").map((part, k) => (k % 2 ? h("strong", { class: "bench-tick", text: part }) : part)).filter((x) => x !== "");
}

// -- pictures (token-protected files, fetched into blob: URLs) ----------------------------------------
const pics = new Map();   // path -> {stamp, url, waiting}
function picture(path, stamp) {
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
// chart, as the server names it; an idea's run its side path and pass GIF.
function stagePictures(lt, result) {
  if (result) return { main: (result.pictures || [])[0] || null, gif: null };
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

function renderTable(result) {
  const wrap = $("#bench-table-wrap");
  const vt = result && result.table;
  wrap.hidden = !vt || !vt.rows.length;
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
  $("#bench-table").replaceChildren(
    h("thead", {}, h("tr", {}, ...vt.columns.map((c, k) => h("th", { scope: "col", class: COLUMN[c] ? "" : "mono", text: head(c, k) })))),
    h("tbody", {}, ...vt.rows.map((r) => h("tr", {}, ...r.map((x, c) => h("td", { text: cell(x, c) }))))));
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

const listOf = (xs) => (xs.length < 2 ? xs.join("") : t("{list} and {last}", { list: xs.slice(0, -1).join(", "), last: xs[xs.length - 1] }));

// The stage's words for the session's result: {name, author, idea, changed, failed}.
export function resultWords(r) {
  const names = r.files.map(ideaName);
  const authors = [...new Set(r.files.map((f) => (ideaOf(f) || {}).author).filter(Boolean))];
  const by = who(r.source);
  const keys = r.table ? r.table.columns.filter((c) => !COLUMN[c]) : [];
  if (r.kind === "compare") {
    return { name: names.length ? t("Comparing {names}", { names: listOf(names) }) : t("Comparing ideas"), author: listOf(authors) || t("someone"),
      idea: names.length ? t("Each idea with {name}'s game piece, fed its own way.", { name: names[0] }) : t("Each idea with the same game piece, fed its own way."),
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
    for (const id of ["#bench-uncalibrated", "#bench-failure", "#bench-running", "#bench-picture", "#bench-since"]) $(id).hidden = true;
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
  const r = bench.result;   // a sweep or compare, in place of the idea's run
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
  const shownResult = r || lt;   // what the stage shows: never without its UNCALIBRATED line
  const fail = $("#bench-failure");
  const jf = r ? null : jobFailures.get(i.file);
  let why = null;
  if (r && r.ok === false) why = words.failed(r.error || t("no reason given"));
  else if (jf && (!lt || !lt.t || jf.t > lt.t)) why = t("The run failed: {why}", { why: jf.error });
  else if (lt && lt.ok === false) why = t("The run failed: {why}", { why: lt.error || t("no reason given") });
  else if (lt && lt.energy_failed) {
    why = t("This run went wrong inside the simulation (its energy check failed), so its numbers can't be trusted. It is not a verdict on the design: run it again, or ask the agent to look.");
  }
  fail.hidden = !why;
  fail.textContent = why || "";

  // the UNCALIBRATED line (the headlines' last) is shown once, on its own line (L3: the server's field, not its words)
  const heads = lt ? lt.headlines.filter((x) => x !== lt.uncalibrated) : [];
  $("#bench-headlines").replaceChildren(...heads.map((x) => h("li", {}, ...ticks(x))));
  if (r && r.ok !== false && !(r.table && r.table.rows.length)) {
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
  gifBtn.hidden = !!r;   // a chart has no moving picture
  gifBtn.disabled = !p.gif;
  if (!p.gif) bench.gif = false;
  gifBtn.setAttribute("aria-pressed", String(bench.gif));
  const path = bench.gif ? p.gif : p.main;
  const url = picture(path, stamp);
  const img = $("#bench-picture");
  if (url) {
    if (img.getAttribute("src") !== url) img.src = url;
    img.alt = r ? t("{name}: the chart", { name: words.name }) : bench.gif ? t("{name}: a piece going through, moving", { name: i.name })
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

// When a result was made, for its card: "Dec 28, 10:15 AM" in the page's language.
function when(r) {
  if (typeof r.t !== "number") return "";
  return new Date(r.t * 1000).toLocaleString(i18n.lang, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

// A card for each kept sweep and compare (state.results, newest first): its chart, its idea (or ideas), what it swept
// and when. The one on stage stays, marked as the current one (aria-current), like an idea's.
function resultCard(r) {
  const url = picture((r.pictures || [])[0] || null, `${r.t}`);
  const names = r.files.map(ideaName);
  const keys = r.kind === "sweep" && r.table ? r.table.columns.filter((c) => !COLUMN[c]) : [];
  const here = !!bench.result && bench.result.id === r.id;
  return h("button", { type: "button", class: "bench-card bench-card-result", dataset: { result: r.kind, id: `${r.id}` },
    title: r.kind === "compare" ? t("Show this comparison on the stage") : t("Show this sweep on the stage"),
    "aria-current": here ? "true" : null,
    onclick: () => { bench.pick = null; bench.pickResult = r.id; applyState(bench.state, true); } },
  url ? h("img", { class: "bench-thumb", src: url, alt: "" })
    : h("span", { class: "bench-thumb bench-thumb-empty", text: r.kind === "compare" ? t("comparison") : t("sweep") }),
  h("strong", { class: "bench-card-name", text: r.kind === "compare" ? (names.length ? t("Comparing {names}", { names: listOf(names) }) : t("The comparison"))
    : names[0] ? t("{name}, swept", { name: names[0] }) : t("The sweep") }),
  keys.length ? h("span", { class: "bench-card-result-line", text: listOf(keys) }) : null,
  h("span", { class: "bench-card-author", text: when(r) }),
  r.ok === false ? h("span", { class: "dot dot-error", title: r.kind === "compare" ? t("the comparison failed") : t("the sweep failed") }) : null);
}

let currentKey = null;   // the strip's current card when it was last drawn: a new one is scrolled into view

export function renderStrip() {
  const s = bench.state;
  if (!s) return;
  const strip = $("#bench-strip");
  const cards = (s.results || []).map(resultCard);
  // every idea, the one on stage too (marked: you are here), so the strip is the same list wherever you are
  strip.replaceChildren(...cards, ...(s.ideas.length ? s.ideas.map((i) => {
    const lt = i.latest;
    const url = picture(lt && lt.pictures ? lt.pictures.path_side : null, lt ? `${lt.t}` : "");
    const here = !bench.resultShown && i.file === bench.shown;
    const line = lt && lt.ok !== false ? cardResult(lt.numbers) : "";
    return h("button", { type: "button", class: "bench-card", dataset: { file: i.file }, title: i.idea || i.name,
      "aria-current": here ? "true" : null,
      onclick: () => { bench.pick = i.file; bench.pickResult = null; applyState(bench.state, true); } },
      url ? h("img", { class: "bench-thumb", src: url, alt: "" }) : h("span", { class: "bench-thumb bench-thumb-empty", text: lt ? "" : t("not run") }),
      h("strong", { class: "bench-card-name", text: i.name }),
      line ? h("span", { class: "bench-card-result-line", text: line }) : null,
      h("span", { class: "bench-card-author", text: i.author || "" }),
      i.problems.some((p) => p.level === "error") ? h("span", { class: "dot dot-error", title: t("has problems") }) : null);
  }) : [h("p", { class: "hint", text: t("Other ideas in this folder show here.") })]));
  // a new current card (a new sweep on stage, an idea moved to the front) is scrolled into view; the same one
  // redrawn (a picture arriving) leaves the strip where it was scrolled to
  const here = strip.querySelector('.bench-card[aria-current="true"]');
  const key = here ? here.dataset.id || here.dataset.file : null;
  if (here && key !== currentKey) {
    // only the strip scrolls, never the page (scrollIntoView would bring the strip into view too)
    const sr = strip.getBoundingClientRect(), cr = here.getBoundingClientRect();
    if (cr.left < sr.left) strip.scrollLeft -= sr.left - cr.left + 8;
    else if (cr.right > sr.right) strip.scrollLeft += cr.right - sr.right + 8;
  }
  currentKey = key;
}

// The strip scrolls sideways with an up-and-down mouse wheel too (a sideways wheel or trackpad already does; Ctrl +
// wheel zooms). At either end, and when everything fits, the wheel scrolls the page as usual.
export function initStrip() {
  const strip = $("#bench-strip");
  strip.addEventListener("wheel", (e) => {
    if (e.ctrlKey || Math.abs(e.deltaX) >= Math.abs(e.deltaY)) return;
    const max = strip.scrollWidth - strip.clientWidth;
    if (max <= 0 || (e.deltaY < 0 && strip.scrollLeft <= 0) || (e.deltaY > 0 && strip.scrollLeft >= max - 1)) return;
    e.preventDefault();
    const step = e.deltaMode === 1 ? 40 : e.deltaMode === 2 ? strip.clientWidth : 1;   // lines, pages, pixels
    strip.scrollLeft += e.deltaY * step;
  }, { passive: false });
}
