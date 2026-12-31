// The Robot tab's Inspection section, under the selected part's inspector but about the whole robot: the robot file's
// [inspection]. "Check against the rules" adds and removes the section (op inspection); under it the season, the
// battery and bumper weights in the Units setting (empty: scrimmage's estimate), what the robot is over at its start
// pose, and the full report `scrimmage inspect` prints (the state's inspection.report, worded by the server).
// Built once and filled from each state, so a redraw never takes a half-typed weight.

import { $, h, edit, store, showMeasure, readMeasure, measureError, convertTyped } from "./app.js";
import { units } from "./units.js";
import { i18n, t } from "./i18n.js";
import { clean, markDirty, onCommit } from "./inspector.js";

const WEIGHTS = [
  { key: "battery_mass", id: "insp-battery-mass", label: () => t("Battery weight"),
    help: () => t("Weigh your battery and type its weight. Type 0 if your model leaves the battery out.") },
  { key: "bumper_mass", id: "insp-bumper-mass", label: () => t("Bumper weight (one set)"),
    help: () => t("The estimate has no source, so weigh yours. Type 0 if your model leaves the bumpers out.") },
];

let els = null;

const data = () => store.state && store.state.inspection_settings;

function say(box, message) {
  box.replaceChildren(...(message ? [h("p", { class: "error", role: "alert", text: message })] : []));
}

async function send(body, box) {
  say(box, null);
  const r = await edit("inspection", body, { ownErrors: true });
  if (!r.ok && !r.conflict) say(box, (r.errors || []).map((e) => e.message).join("; ") || t("That wasn't saved."));
  return r;
}

const messages = (el) => el.closest("[data-field]").querySelector(":scope > .field-msgs");

function saveWeight(f, el) {
  const box = messages(el), value = readMeasure(el, "mass");
  if (measureError(value)) { say(box, measureError(value)); return; }
  clean(el);
  say(box, null);
  if (value === (data()?.[f.key] ?? null)) { fill(f, el); return; }
  send({ key: f.key, value }, box);
}

function fill(f, el) {
  const have = data();
  showMeasure(el, have[f.key], "mass");
  el.placeholder = t("{value} (estimate)", { value: units.fmt(have.defaults[f.key], "mass") });
}

function showReport() {
  const lines = store.state.inspection && store.state.inspection.report;
  if (!lines) return;
  const d = els.dialog;
  d.replaceChildren(h("div", { class: "run-viewer-inner" },
    h("div", { class: "run-viewer-head" }, h("h2", { id: "insp-report-title", text: t("Inspection report") }),
      h("button", { type: "button", class: "btn btn-small", onclick: () => d.close() }, t("Close"))),
    h("pre", { id: "insp-report-text", class: "run-viewer-text", text: lines.join("\n") })));
  d.showModal();
}

function build() {
  const on = h("input", { id: "insp-rules-on", type: "checkbox" });
  on.addEventListener("change", async () => {
    const r = await send({ on: on.checked }, els.onMessages);
    if (!r.ok) render();
  });
  const season = h("select", { id: "insp-season" });
  season.addEventListener("change", () => send({ key: "season", value: season.value === "" ? null : Number(season.value) },
    messages(season)).then((r) => { if (!r.ok) season.value = String(data()?.season ?? ""); }));
  els = {
    on, season,
    title: h("h3", { id: "inspection-title" }),
    lead: h("p", { class: "hint insp-rules-lead" }),
    onLabel: h("span"),
    onMessages: h("div", { class: "field-msgs" }),
    seasonLabel: h("label", { class: "field-label", for: "insp-season" }),
    weights: {},
    overTitle: h("h4", { class: "insp-rules-over-title" }),
    over: h("div", { id: "insp-over" }),
    report: h("button", { type: "button", id: "insp-report", class: "btn", onclick: showReport }),
    dialog: h("dialog", { id: "insp-report-dialog", class: "run-viewer", "aria-labelledby": "insp-report-title" }),
  };
  const fields = WEIGHTS.map((f) => {
    const input = markDirty(h("input", { id: f.id, type: "text", inputmode: "decimal", autocomplete: "off", dataset: { key: f.key } }));
    onCommit(input, () => saveWeight(f, input));
    const label = h("label", { class: "field-label", for: f.id }), help = h("p", { class: "hint" });
    els.weights[f.key] = { input, label, help };
    return h("div", { class: "field", dataset: { field: `inspection/${f.key}` } }, label, input, help,
      h("div", { class: "field-msgs" }));
  });
  els.body = h("div", { class: "insp-rules-body" },
    h("div", { class: "field", dataset: { field: "inspection/season" } }, els.seasonLabel, season,
      h("div", { class: "field-msgs" })),
    ...fields, els.overTitle, els.over, els.report);
  $("#inspection").replaceChildren(els.title, els.lead,
    h("div", { class: "field", dataset: { field: "inspection/on" } },
      h("label", { class: "insp-rules-check" }, on, els.onLabel), els.onMessages),
    els.body);
  document.body.append(els.dialog);
}

function render() {
  const s = store.state, have = data();
  $("#inspection").hidden = !have;
  if (!have) return;
  const ro = !!s.read_only;
  els.title.textContent = t("Inspection");
  els.lead.textContent = t("The whole robot against a season's size and weight rules, at its start pose. It is not a certification.");
  els.onLabel.textContent = t("Check against the rules");
  els.on.checked = have.present;
  els.on.disabled = ro;
  els.body.hidden = !have.present;
  if (!have.present) {
    for (const box of $("#inspection").querySelectorAll(".field-msgs")) say(box, null);
    for (const { input } of Object.values(els.weights)) clean(input);
    return;
  }
  els.seasonLabel.textContent = t("Season");
  const options = [h("option", { value: "" }, t("From the field ({year})", { year: have.field_season })),
    ...have.seasons.map((y) => h("option", { value: String(y) }, String(y)))];
  const written = String(have.season ?? "");
  if (written && !have.seasons.includes(have.season)) options.push(h("option", { value: written }, written));
  els.season.replaceChildren(...options);
  els.season.value = written;
  els.season.disabled = ro;
  for (const f of WEIGHTS) {
    const w = els.weights[f.key];
    w.label.textContent = f.label();
    w.help.textContent = f.help();
    w.input.disabled = ro;
    if (w.input.dataset.dirty) convertTyped(w.input);
    else fill(f, w.input);
  }
  const result = s.inspection;
  els.overTitle.textContent = t("Over a limit");
  if (!result) {
    els.over.replaceChildren(h("p", { class: "hint", text: t("The report needs a robot that loads: fix its errors first.") }));
  } else if (result.over.length) {
    els.over.replaceChildren(h("ul", { class: "insp-rules-over" }, ...result.over.map((text) => h("li", { text }))));
  } else {
    els.over.replaceChildren(h("p", { class: "hint", text: t("Nothing is over a limit at the start pose. The full report says what rests on estimates and what isn't checked.") }));
  }
  els.report.textContent = t("Show full report");
  els.report.disabled = !result;
}

export function initInspection() {
  build();
  window.addEventListener("scrimmage:state", render);
  units.onChange(render);
  i18n.onChange(render);
  render();
}
