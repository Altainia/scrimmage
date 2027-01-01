// The Match settings under the robot code panel's "More settings" (code.js holds the panel and its state): the robot
// config's [match], what a Drive session and a scenario run start with. The controls, limits and words are the
// Scenario tab's Match row's (scenario.js); here an empty one leaves that key to scrimmage's default. Each change is
// one edit of the robot file (op match).

import { edit, fmt, h } from "./app.js";
import { t } from "./i18n.js";
import { badNumber, clean, markDirty, onCommit } from "./inspector.js";
import { code, loadState } from "./code.js";

const FIELDS = [
  { key: "station", label: () => t("Station") },
  { key: "fms", label: () => t("FMS attached"), onOff: true },
  { key: "timer", label: () => t("Match timer"), onOff: true },
  { key: "auto_seconds", label: () => t("Auto length"), seconds: true },
  { key: "teleop_seconds", label: () => t("Teleop length"), seconds: true },
];

const controls = {};
const isDefault = (value) => t("{value} (the default)", { value });

async function save(key, value, el) {
  const box = el.closest(".field").querySelector(":scope > .field-msgs");
  const say = (msg) => box.replaceChildren(...(msg ? [h("p", { class: "error", role: "alert", text: msg })] : []));
  say(null);
  const r = await edit("match", { key, value }, { ownErrors: true });
  if (!r.ok && !r.conflict) say((r.errors || []).map((e) => e.message).join("; ") || t("That wasn't saved."));
  if (r.ok) await loadState();
}

// The fields, appended to `parent`; `L` makes a text node that follows a language change.
export function buildMatch(parent, L) {
  parent.append(h("p", { class: "hint code-match-lead" }, L(() => t("What a Drive session and a scenario run start with ({table} in the robot file). Leave a setting empty for the default.", { table: "[match]" }))));
  for (const f of FIELDS) {
    const id = `code-match-${f.key}`;
    let el;
    if (f.seconds) {
      el = markDirty(h("input", { id, type: "number", min: "0.1", step: "any", inputmode: "decimal", dataset: { key: f.key } }));
      onCommit(el, () => {
        clean(el);
        if (badNumber(el)) {
          el.closest(".field").querySelector(":scope > .field-msgs").replaceChildren(
            h("p", { class: "error", role: "alert", text: t("{label} must be a number", { label: f.label() }) }));
          return;
        }
        save(f.key, el.value.trim() === "" ? null : Number(el.value), el);
      });
    } else {
      el = h("select", { id, dataset: { key: f.key } });
      el.addEventListener("change", () => save(f.key, el.value === "" ? null : f.onOff ? el.value === "true" : el.value, el));
    }
    controls[f.key] = el;
    parent.append(h("div", { class: "field code-field", dataset: { field: `match/${f.key}` } },
      h("label", { class: "field-label sp-label", for: id }, L(f.label)),
      f.seconds ? h("span", { class: "with-unit" }, el, h("span", { class: "unit" }, "s")) : el,
      h("div", { class: "field-msgs" })));
  }
}

export function renderMatchSettings(ro) {
  const m = code.state && code.state.match;
  if (!m) return;
  for (const f of FIELDS) {
    const el = controls[f.key], have = m[f.key], dflt = m.defaults[f.key];
    el.disabled = ro;
    if (f.seconds) {
      el.placeholder = isDefault(fmt(dflt));
      // never overwrite what the student is typing (a redraw comes with every state change)
      if (document.activeElement !== el && !el.dataset.dirty) el.value = have === null ? "" : String(have);
      continue;
    }
    const options = f.onOff ? [["true", t("on")], ["false", t("off")]] : m.stations.map((s) => [s, s]);
    const want = have === null ? "" : String(have);
    if (want !== "" && !options.some(([v]) => v === want)) options.push([want, want]);
    el.replaceChildren(h("option", { value: "" }, isDefault(f.onOff ? (dflt ? t("on") : t("off")) : dflt)),
      ...options.map(([v, text]) => h("option", { value: v }, text)));
    el.value = want;
  }
}
