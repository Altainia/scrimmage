// The Bench tab's session tools: the New idea, Sweep and Compare dialogs and the Gallery button (bench.js is the tab;
// Put on a robot… and the Fit dialog's Use on a robot… are bench_put.js), Keep this run…, and the strip's Redo… (the Sweep dialog filled from a kept sweep: openSweep) and
// Remove (askRemove, after asking).

import { $, h, api, notice, fmt } from "./app.js";
import { units } from "./units.js";
import { t } from "./i18n.js";
import { color } from "./theme.js";
import { bench, now, changes, shownIdea, parseKey, valueOf, failed, job, refresh, fitHooks, stageHooks, applyState, ideaName } from "./bench.js";
import { siOf, fileOf, unitOf, entries, keysOf, dotted } from "./bench_fields.js";
import { initPut, initFitUse, openFitUse } from "./bench_put.js";
import { keptMark } from "./bench_stage.js";

// -- session tools ----------------------------------------------------------------------------------------
let redoOf = null;   // the kept sweep the Sweep dialog redoes (its new run takes that sweep's place), or null

// Redo…: the Sweep dialog for the idea on stage (the sweep's: bench_strip puts it there first), filled with the
// sweep's number, its first and last values (in the Units setting) and how many; its run replaces that sweep.
export function openSweep(r = null) {
  sweepHooks.open(r);
}

// Remove a kept sweep, comparison or run after asking: its folder is deleted when the page made it (r.own), else it only
// comes off the list. If it was on stage, the stage shows its idea.
export function askRemove(r) {
  const d = $("#bench-remove-dialog");
  $("#bench-remove-title").textContent = r.kind === "compare" ? t("Remove this comparison?")
    : r.kind === "keep" ? t("Remove this kept run?") : t("Remove this sweep?");
  $("#bench-remove-why").textContent = r.own ? t("Its results are deleted.")
    : t("It comes off the list; its results stay in {folder}.", { folder: r.out });
  dialogErrors("#bench-remove-errors", []);
  removing = r;
  d.showModal();
}
let removing = null;

// Keep this run…: a name for it (not needed), then its results are copied. The run asked about is the one on stage
// when the dialog opens: the server refuses if the idea has run again since.
let keeping = null;
function initKeep() {
  $("#bench-keep").addEventListener("click", () => {
    const i = shownIdea();
    if (!i || !i.latest) return;
    keeping = { file: i.file, run: i.latest.run };
    $("#bench-keep-name").value = "";
    dialogErrors("#bench-keep-errors", []);
    $("#bench-keep-dialog").showModal();
    $("#bench-keep-name").focus();
  });
  $("#bench-keep-dialog form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const { status, data } = await api("POST", "/api/bench/keep_run", { ...keeping, name: $("#bench-keep-name").value.trim() });
    if (status === 200 && data.ok) {
      $("#bench-keep-dialog").close();
      await refresh();
      notice(t("Kept. It is in the list on {name}'s card, under the stage.", { name: ideaName(keeping.file) }), "info");
    } else dialogErrors("#bench-keep-errors", failed(data, status));
  });
}
const sweepHooks = { open: () => {} };

// Start from's group for the examples in each subfolder of examples/bench (one not named here: its folder's name)
const exampleFolders = { hood_shapes: () => t("Hood shapes") };

// Start from's example groups: the examples themselves, then one group for each subfolder's
function exampleGroups(examples) {
  const by = new Map([["", []]]);
  for (const x of examples) {
    const cut = x.lastIndexOf("/");
    const folder = cut < 0 ? "" : x.slice(0, cut);
    const name = x.slice(cut + 1).replace(/_/g, " ");
    by.set(folder, [...(by.get(folder) || []), h("option", { value: `example:${x}` }, t("the {name} example", { name }))]);
  }
  const label = (f) => (f === "" ? t("Examples") : exampleFolders[f] ? exampleFolders[f]() : f.replace(/_/g, " "));
  return [...by].map(([folder, options]) => h("optgroup", { label: label(folder) }, ...options));
}

function dialogErrors(sel, errors) {
  const ul = $(sel);
  ul.replaceChildren(...errors.map((e) => h("li", { text: e.message })));
  ul.hidden = !errors.length;
}

export function initDialogs() {
  for (const d of document.querySelectorAll("#bench-new-dialog, #bench-sweep-dialog, #bench-fit-dialog, #bench-compare-dialog, #bench-remove-dialog, #bench-keep-dialog")) {
    for (const b of d.querySelectorAll("[data-close]")) b.addEventListener("click", () => d.close());
  }
  // New idea
  $("#bench-new").addEventListener("click", () => {
    // a copy of one of the session's ideas (the one on stage first, and picked: a variant is the usual next idea),
    // then the ideas of the other recent sessions (one group each, when the server answers), the examples (their
    // subfolders' in groups of their own), Blank
    const sel = $("#bench-new-from");
    const ideas = [...bench.state.ideas].sort((a, b) => (b.file === bench.shown) - (a.file === bench.shown));
    const copy = (value, name) => h("option", { value: `copy:${value}` }, t("a copy of {name}", { name }));
    const examples = [...exampleGroups(bench.examples), h("option", { value: "" }, t("Blank"))];
    const mine = ideas.length ? h("optgroup", { label: t("This session") }, ...ideas.map((i) => copy(i.file, i.name))) : null;
    sel.replaceChildren(...[mine, ...examples].filter(Boolean));
    sel.value = ideas.length ? `copy:${ideas[0].file}` : "";
    api("GET", "/api/bench/other_ideas").then(({ status, data }) => {
      if (status !== 200 || !data.ideas.length || !$("#bench-new-dialog").open) return;
      const picked = sel.value;
      const by = new Map();
      for (const i of data.ideas) by.set(i.session, [...(by.get(i.session) || []), i]);
      const others = [...by].map(([session, list]) => h("optgroup", { label: session }, ...list.map((i) => copy(i.path, i.name))));
      sel.replaceChildren(...[mine, ...others, ...examples].filter(Boolean));
      sel.value = picked;   // what was picked (or the idea on stage) stays picked
    });
    for (const id of ["#bench-new-name", "#bench-new-author", "#bench-new-idea"]) $(id).value = "";
    dialogErrors("#bench-new-errors", []);
    $("#bench-new-dialog").showModal();
    $("#bench-new-name").focus();
  });
  $("#bench-new-dialog form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const body = { name: $("#bench-new-name").value.trim(), author: $("#bench-new-author").value.trim(), idea: $("#bench-new-idea").value.trim() };
    if (!body.name) { dialogErrors("#bench-new-errors", [{ message: t("Give the idea a name first.") }]); $("#bench-new-name").focus(); return; }
    const from = $("#bench-new-from").value;
    if (from.startsWith("example:")) body.example = from.slice("example:".length);
    else if (from.startsWith("copy:")) body.copy_of = from.slice("copy:".length);
    const { status, data } = await api("POST", "/api/bench/new_idea", body);
    if (status === 200 && data.ok) {
      $("#bench-new-dialog").close();
      bench.pick = null;
      changes.set(data.file, { own: true, t: now() });
      await refresh();
      // a Blank idea has nothing for the stage to show: it opens in the shape editor, to add its first shapes
      if (!from && stageHooks.edit && bench.shown === data.file) stageHooks.edit(data.file);
    } else dialogErrors("#bench-new-errors", failed(data, status));
  });

  // Sweep: a talked-about or any number key of the idea, from, to, steps
  const sweepKeys = () => {
    const i = shownIdea();
    const out = [];
    for (const k of i ? i.focus : []) if (typeof valueOf(k).value === "number") out.push(k);
    for (const { section, name } of entries()) {
      for (const k of keysOf(section)) {
        const key = dotted(section, name, k);
        if (typeof valueOf(key).value === "number" && !out.includes(key)) out.push(key);
      }
    }
    return out;
  };
  const fillRange = () => {
    const key = $("#bench-sweep-key").value;
    if (!key) return;
    const vt = valueOf(key);
    const { def } = parseKey(key);
    const now = vt.kind ? units.toDisplay(siOf(vt, vt.value), vt.kind) : vt.value;   // From and To are in the Units setting
    $("#bench-sweep-from").value = fmt(+(now * 0.8).toPrecision(4));
    $("#bench-sweep-to").value = fmt(+(now * 1.2).toPrecision(4));
    $("#bench-sweep-unit").textContent = `${t("Now {value}.", { value: vt.kind ? units.fmt(siOf(vt, vt.value), vt.kind) : `${fmt(vt.value)} ${unitOf(vt, def)}` })} ${def ? def.help : ""}`;
  };
  sweepHooks.open = (r) => {
    redoOf = r && r.swept ? r : null;
    const keys = sweepKeys();
    if (redoOf && !keys.includes(redoOf.swept.key)) keys.unshift(redoOf.swept.key);
    // named as Show all labels a field ("wheel top: diameter"); the value is the dotted key the server takes
    const label = (k) => { const { section, name, k: key } = parseKey(k); return name === null ? `${section}: ${key}` : `${section} ${name}: ${key}`; };
    $("#bench-sweep-key").replaceChildren(...keys.map((k) => h("option", { value: k }, label(k))));
    dialogErrors("#bench-sweep-errors", keys.length ? [] : [{ message: t("This idea has no numbers to sweep.") }]);
    $("#bench-sweep-title").textContent = redoOf ? t("Redo the sweep with new numbers, in its place") : t("Sweep: try a number at several values");
    $("#bench-sweep-go").textContent = redoOf ? t("Redo") : t("Sweep");
    if (redoOf) {
      $("#bench-sweep-key").value = redoOf.swept.key;
      fillRange();
      const vs = redoOf.swept.values, vt = valueOf(redoOf.swept.key);
      const shown = (v) => fmt(+(vt.kind ? units.toDisplay(siOf(vt, v), vt.kind) : v).toPrecision(6));
      $("#bench-sweep-from").value = shown(vs[0]);
      $("#bench-sweep-to").value = shown(vs[vs.length - 1]);
      $("#bench-sweep-steps").value = String(Math.max(2, Math.min(25, vs.length)));
    } else fillRange();
    $("#bench-sweep-dialog").showModal();
  };
  $("#bench-sweep").addEventListener("click", () => sweepHooks.open(null));
  $("#bench-remove-dialog form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const r = removing;
    if (!r) return;
    const { status, data } = await api("POST", "/api/bench/remove_result", { id: r.id });
    if (status !== 200) { dialogErrors("#bench-remove-errors", failed(data, status)); return; }
    removing = null;
    $("#bench-remove-dialog").close();
    // it was on stage: its idea now
    if (bench.result && bench.result.id === r.id) { bench.pick = r.files[0] || null; bench.pickResult = null; }
    await refresh();
    applyState(bench.state, true);
  });
  $("#bench-sweep-key").addEventListener("change", fillRange);
  units.onChange(() => { if ($("#bench-sweep-dialog").open) fillRange(); });   // From and To in the new units
  $("#bench-sweep-dialog form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const key = $("#bench-sweep-key").value;
    const vt = key ? valueOf(key) : {};
    // a number, or with a kind, one in the Units setting ("4", "4 in"): From and To in its shown unit
    const typed = (sel) => {
      const x = $(sel).value.trim();
      if (!vt.kind || x === "") return Number(x);
      const v = units.parse(x, vt.kind);
      return typeof v === "object" ? NaN : units.toDisplay(v, vt.kind);
    };
    const a = typed("#bench-sweep-from"), b = typed("#bench-sweep-to");
    const n = Number($("#bench-sweep-steps").value);
    const errs = [];
    if (!key) errs.push({ message: t("Pick a number to sweep.") });
    if (!Number.isFinite(a) || !Number.isFinite(b) || $("#bench-sweep-from").value.trim() === "" || $("#bench-sweep-to").value.trim() === "") errs.push({ message: t("From and To must be numbers.") });
    if (!Number.isInteger(n) || n < 2 || n > 25) errs.push({ message: t("Steps must be a whole number from 2 to 25.") });
    if (errs.length) { dialogErrors("#bench-sweep-errors", errs); return; }
    const values = Array.from({ length: n }, (_, k) => {
      const v = +(a + ((b - a) * k) / (n - 1)).toPrecision(6);
      return vt.kind ? fileOf(vt, units.fromDisplay(v, vt.kind)) : v;   // written as the file writes the key
    });
    const sendKey = vt.sendKey;
    const file = bench.shown;
    const body = { file, key: sendKey, values };
    if (redoOf) body.replaces = redoOf.id;   // its place, not a new one
    const r = await job("/api/bench/sweep", body, { kind: "sweep", files: [file], key: sendKey });
    if (r === true) $("#bench-sweep-dialog").close();
    else dialogErrors("#bench-sweep-errors", r);
  });

  initFit();
  initPut();
  initFitUse();
  initKeep();

  // Compare: tick ideas and kept runs. It opens with the last comparison's ideas and kept runs ticked, and the idea on
  // stage, so comparing again after a tweak (or with a new idea) is one click. A kept run's stored numbers go in the
  // table as they are: nothing is run for it.
  $("#bench-compare").addEventListener("click", () => {
    const list = $("#bench-compare-list");
    const r = (bench.state.results || []).find((x) => x.kind === "compare");   // the newest kept comparison
    const last = new Set(r ? r.files : []);
    const lastKept = new Set(r ? (r.kept || []).map((k) => k.id) : []);
    const kept = (bench.state.results || []).filter((x) => x.kind === "keep");
    const keptItem = (k) => h("label", { class: "bench-compare-item" },
      h("input", { type: "checkbox", value: String(k.id), dataset: { kept: "1" }, checked: lastKept.has(k.id) }),
      h("strong", { text: k.label ? t("{name}: {label}", { name: ideaName(k.files[0]), label: k.label }) : ideaName(k.files[0]) }),
      h("span", { class: "bench-kept-mark", text: keptMark(k.t) }));
    list.replaceChildren(...bench.state.ideas.map((i) => h("label", { class: "bench-compare-item" },
      h("input", { type: "checkbox", value: i.file, checked: i.file === bench.shown || last.has(i.file) }),
      h("strong", { text: i.name }), h("span", { class: "muted", text: ` ${i.author || ""} · ${i.file}` }))),
      ...(kept.length ? [h("p", { class: "bench-compare-group", text: t("Kept runs: their stored numbers, not run again") }), ...kept.map(keptItem)] : []));
    dialogErrors("#bench-compare-errors", []);
    $("#bench-compare-dialog").showModal();
  });
  $("#bench-compare-dialog form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const ticked = [...document.querySelectorAll("#bench-compare-list input:checked")];
    const files = ticked.filter((x) => !x.dataset.kept).map((x) => x.value);
    const kept = ticked.filter((x) => x.dataset.kept).map((x) => Number(x.value));
    if (files.length + kept.length < 2) { dialogErrors("#bench-compare-errors", [{ message: t("Tick two or more ideas or kept runs.") }]); return; }
    const r = await job("/api/bench/compare", { files, kept }, { kind: "compare", files });
    if (r === true) $("#bench-compare-dialog").close();
    else dialogErrors("#bench-compare-errors", r);
  });

  // Gallery: write it, then open it in a new tab (opened now, while the click still allows a new window)
  $("#bench-gallery").addEventListener("click", async () => {
    const win = window.open("", "_blank");
    if (win) win.document.title = t("Making the gallery…");
    const r = await job("/api/bench/gallery", {}, { kind: "gallery", files: [], win });
    if (r !== true) {
      if (win) win.close();
      notice(t("Can't make the gallery: {why}", { why: r.map((x) => x.message).join("; ") }), "error");
    } else notice(t("Making the gallery: every idea is run once. It opens in a new tab when it is ready."), "info");
  });
}

// -- Fit for a robot ----------------------------------------------------------------------------------------
// The idea at each wheel speed (and hood angle): a table the robot's [shooter] fit = "..." shoots from (bench/fit.py).
// The speeds are the shaft's rps, as the idea's target_rps is written; the chart's exit speeds are in the Units setting.
const LOW_OUT = 0.9;   // a point where fewer balls got out than this is marked (the robot notes a shot there)
const span = (a, b, n) => Array.from({ length: n }, (_, k) => +(n === 1 ? a : a + ((b - a) * k) / (n - 1)).toPrecision(6));
let fitFile = null;    // the idea the dialog is for

function drawFit(canvas, points) {
  const ctx = canvas.getContext("2d");
  const ink = color("--plot-label");
  const w = canvas.width, hgt = canvas.height, L = 52, R = 110, T = 14, B = 34;
  ctx.clearRect(0, 0, w, hgt);
  const good = points.filter((p) => p.exit_speed !== null);
  const xs = points.map((p) => p.rps), ys = good.map((p) => units.toDisplay(p.exit_speed, "speed"));
  if (!xs.length) return;
  const x0 = Math.min(...xs), x1 = Math.max(...xs) === x0 ? x0 + 1 : Math.max(...xs);
  const y1 = ys.length ? Math.max(...ys) * 1.1 : 1;
  const X = (v) => L + ((v - x0) / (x1 - x0)) * (w - L - R), Y = (v) => hgt - B - (v / y1) * (hgt - T - B);
  ctx.strokeStyle = ink; ctx.fillStyle = ink; ctx.lineWidth = 1; ctx.font = "12px sans-serif";
  ctx.beginPath(); ctx.moveTo(L, T); ctx.lineTo(L, hgt - B); ctx.lineTo(w - R, hgt - B); ctx.stroke();
  ctx.textAlign = "center";
  for (const v of [x0, (x0 + x1) / 2, x1]) ctx.fillText(fmt(+v.toPrecision(3)), X(v), hgt - B + 14);
  ctx.fillText(t("wheel speed (rps)"), (L + w - R) / 2, hgt - 4);
  ctx.textAlign = "right";
  for (const v of [0, y1 / 2, y1]) ctx.fillText(fmt(+v.toPrecision(2)), L - 4, Y(v) + 4);
  ctx.save(); ctx.translate(12, (T + hgt - B) / 2); ctx.rotate(-Math.PI / 2); ctx.textAlign = "center";
  ctx.fillText(t("exit speed ({unit})", { unit: units.name("speed") }), 0, 0); ctx.restore();
  const hoods = [...new Set(points.map((p) => p.hood_deg))];
  const colors = [1, 2, 3, 4, 5, 6, 7, 8].map((k) => color(`--series-${k}`));
  hoods.forEach((hood, k) => {
    const line = points.filter((p) => p.hood_deg === hood).sort((a, b) => a.rps - b.rps);
    ctx.strokeStyle = ctx.fillStyle = colors[k % colors.length]; ctx.lineWidth = 2;
    ctx.beginPath();
    let on = false;
    for (const p of line) {
      if (p.exit_speed === null) { on = false; continue; }
      const px = X(p.rps), py = Y(units.toDisplay(p.exit_speed, "speed"));
      if (on) ctx.lineTo(px, py); else ctx.moveTo(px, py);
      on = true;
    }
    ctx.stroke();
    for (const p of line) {
      if (p.exit_speed === null) continue;
      const px = X(p.rps), py = Y(units.toDisplay(p.exit_speed, "speed"));
      ctx.beginPath(); ctx.arc(px, py, p.out_fraction < LOW_OUT ? 5 : 3, 0, 2 * Math.PI);
      if (p.out_fraction < LOW_OUT) { ctx.lineWidth = 2; ctx.stroke(); } else ctx.fill();
    }
    ctx.textAlign = "left";
    ctx.fillText(hood === null ? t("fixed hood") : t("hood {angle}°", { angle: fmt(hood) }), w - R + 8, T + 14 + 16 * k);
  });
  ctx.fillStyle = ink; ctx.textAlign = "left";
  if (points.some((p) => p.out_fraction < LOW_OUT)) ctx.fillText(t("○ few balls out"), w - R + 8, T + 14 + 16 * hoods.length);
  canvas.setAttribute("aria-label", t("Exit speed against wheel speed, one line per hood angle"));
}

async function showFit(file) {
  const { status, data } = await api("GET", `/api/bench/fit?file=${encodeURIComponent(file)}`);
  if (fitFile !== file || !$("#bench-fit-dialog").open) return;
  $("#bench-fit-result").hidden = status !== 200;
  if (status !== 200) {   // none yet (404) says nothing; a fit that can't be read says why
    if (status !== 404) {
      $("#bench-fit-status").hidden = true;
      dialogErrors("#bench-fit-errors", failed(data, status));
    }
    return;
  }
  $("#bench-fit-status").hidden = true;
  $("#bench-fit-stale").hidden = !data.stale;
  $("#bench-fit-stale").textContent = data.stale || "";
  drawFit($("#bench-fit-chart"), data.points);
  $("#bench-fit-file").textContent = t("The table is in {file}. By hand, in the robot config's {shooter_table}:", { file: data.path, shooter_table: "[shooter]" });
  $("#bench-fit-line").textContent = data.line;
  $("#bench-fit-note").textContent = data.note;
}

function initFit() {
  const fitOf = () => { const i = shownIdea(); return i && i.fit && i.fit.ok ? i.fit : null; };
  const fillSpeeds = () => {
    const f = fitOf();
    if (!f) return;
    const s = f.shafts.find((x) => x.name === $("#bench-fit-shaft").value) || f.shafts[0];
    $("#bench-fit-from").value = fmt(+(s.target_rps * 0.4).toPrecision(3));
    $("#bench-fit-to").value = fmt(+(s.target_rps * 1.2).toPrecision(3));
  };
  const fillAngles = () => {
    const f = fitOf();
    const c = f && f.curves.find((x) => x.name === $("#bench-fit-curve").value);
    if (!c) return;
    $("#bench-fit-angle-from").value = fmt(+(c.exit_deg - 10).toPrecision(4));
    $("#bench-fit-angle-to").value = fmt(+(c.exit_deg + 10).toPrecision(4));
  };
  $("#bench-fit").addEventListener("click", () => {
    const i = shownIdea();
    const f = fitOf();
    if (!f) return;
    fitFile = i.file;
    $("#bench-fit-shaft").replaceChildren(...f.shafts.map((s) => h("option", { value: s.name }, t("{name} (now {rps} rps)", { name: s.name, rps: fmt(s.target_rps) }))));
    $("#bench-fit-shaft-field").hidden = f.shafts.length < 2;
    fillSpeeds();
    $("#bench-fit-pieces").value = "";
    $("#bench-fit-pieces").placeholder = t("the idea's");
    // the hood: a curve named so, else the one the ball leaves last (the lowest exit angle)
    const hood = f.curves.find((c) => /hood/i.test(c.name)) || [...f.curves].sort((a, b) => a.exit_deg - b.exit_deg)[0];
    $("#bench-fit-curve").replaceChildren(...f.curves.map((c) => h("option", { value: c.name }, t("{name} (its end: exit angle {angle}°)", { name: c.name, angle: fmt(c.exit_deg) }))));
    if (hood) $("#bench-fit-curve").value = hood.name;
    fillAngles();
    $("#bench-fit-hood").checked = false;
    $("#bench-fit-hood").disabled = !f.curves.length;
    $("#bench-fit-hood-field").hidden = true;
    dialogErrors("#bench-fit-errors", []);
    $("#bench-fit-status").hidden = true;
    $("#bench-fit-result").hidden = true;
    $("#bench-fit-dialog").showModal();
    showFit(i.file);   // the idea's fit as it is, when it has one
  });
  $("#bench-fit-shaft").addEventListener("change", fillSpeeds);
  $("#bench-fit-curve").addEventListener("change", fillAngles);
  $("#bench-fit-hood").addEventListener("change", () => { $("#bench-fit-hood-field").hidden = !$("#bench-fit-hood").checked; });
  $("#bench-fit-use").addEventListener("click", () => { if (fitFile) openFitUse(fitFile); });
  $("#bench-fit-copy").addEventListener("click", async () => {
    const text = $("#bench-fit-line").textContent;
    try {
      await navigator.clipboard.writeText(text);
      notice(t("Copied: {text}", { text }), "info");
    } catch {
      getSelection().selectAllChildren($("#bench-fit-line"));   // no clipboard here: selected, to copy by hand
    }
  });
  fitHooks.done = (j) => {
    if (!$("#bench-fit-dialog").open || !j.files.includes(fitFile)) return;
    if (j.state === "failed") {
      $("#bench-fit-status").hidden = true;
      dialogErrors("#bench-fit-errors", [{ message: t("The fit failed: {why}", { why: j.error || t("no reason given") }) }]);
    } else showFit(fitFile);
  };
  $("#bench-fit-dialog form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = fitOf();
    if (!f) return;
    const num = (sel) => { const x = $(sel).value.trim(); return x === "" ? NaN : Number(x); };
    const a = num("#bench-fit-from"), b = num("#bench-fit-to"), n = num("#bench-fit-steps");
    const pieces = $("#bench-fit-pieces").value.trim();
    const errs = [];
    if (!(a > 0) || !(b > 0)) errs.push({ message: t("From and To must be wheel speeds above 0 rps.") });
    if (!Number.isInteger(n) || n < 2 || n > 25) errs.push({ message: t("Steps must be a whole number from 2 to 25.") });
    if (pieces !== "" && !(Number.isInteger(Number(pieces)) && Number(pieces) >= 1)) errs.push({ message: t("Balls at each must be a whole number, 1 or more, or left empty.") });
    const body = { file: fitFile, speeds: span(a, b, n) };
    if (f.shafts.length > 1) body.shaft = $("#bench-fit-shaft").value;
    if (pieces !== "") body.pieces = Number(pieces);
    if ($("#bench-fit-hood").checked) {
      const lo = num("#bench-fit-angle-from"), hi = num("#bench-fit-angle-to"), m = num("#bench-fit-angle-steps");
      if (!Number.isFinite(lo) || !Number.isFinite(hi)) errs.push({ message: t("The exit angles must be numbers (deg).") });
      if (!Number.isInteger(m) || m < 1 || m > 25) errs.push({ message: t("The hood's steps must be a whole number from 1 to 25.") });
      body.hood = { curve: $("#bench-fit-curve").value, angles: span(lo, hi, m) };
    }
    if (errs.length) { dialogErrors("#bench-fit-errors", errs); return; }
    dialogErrors("#bench-fit-errors", []);
    const r = await job("/api/bench/fit", body, { kind: "fit", files: [fitFile] });
    if (r === true) {
      $("#bench-fit-result").hidden = true;
      const runs = body.speeds.length * (body.hood ? body.hood.angles.length : 1);
      $("#bench-fit-status").textContent = t("Running the fit: {n} runs of the idea. The table shows here when it is done.", { n: runs });
      $("#bench-fit-status").hidden = false;
    } else dialogErrors("#bench-fit-errors", r);
  });
}
