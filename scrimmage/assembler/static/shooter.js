// The Robot tab's Shooter section (#338), under the selected part's inspector but about the whole robot: the robot
// file's [shooter] for the test range (the state's shooter_settings, assembler/shooter_edits.py). Without one, a
// launcher part to add it on; with one, what the section edits:
//   the hopper's capacity (the balls the whole robot holds; empty: the default),
//   the stages in order from the hopper (name, the stock roller or flywheel that carries the balls, path length),
//     added, removed and moved up and down,
//   the intake zone (its roller, the mount it rides on, its center and size in that mount's frame, its rate and
//     surface speed), added and removed; the 3D view draws it and its Zone handles drag it (zone_handles.js),
//   the beam breaks (where on the path, how far along a stage, which lane, the DIO, active low), added and removed,
// and, shown as the file writes them, the keys it doesn't edit (lanes, wheels, hood, air, setup, fit and the Bench
// idea ends): "set in the file". Lengths are in the Units setting.
//
// Each change is one robot edit (op shooter, one Undo) that the loader checks; its refusal shows beside the field it
// names ("[shooter]/<key path>", the loader's field ids), or at the section's top. A text that isn't a number is
// refused here, before anything is sent. The section is drawn again from each state, keeping what is half typed.

import { $, h, edit, store, fmt, showMeasure, readMeasure, measureError, typedText } from "./app.js";
import { units } from "./units.js";
import { i18n, t } from "./i18n.js";

const F = (where) => `[shooter]/${where}`;
const NUMBER = /^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/;
const local = new Map();      // field id -> {message, version}: a text refused here, until the robot changes
let rebuilding = false;       // a box the redraw removes must not commit

const data = () => store.state && store.state.shooter_settings;
const version = () => store.state && store.state.version;

// -- messages ---------------------------------------------------------------------------------------------------
function placeMessages() {
  const root = $("#shooter");
  if (!root || root.hidden) return;
  for (const el of root.querySelectorAll(".field-msgs")) el.replaceChildren();
  for (const el of root.querySelectorAll(".has-error")) el.classList.remove("has-error");
  const s = store.state;
  const mine = (e) => String(e.field || "").startsWith("[shooter]/");
  const errors = [...(s ? s.errors : []), ...store.lastErrors].filter(mine);
  for (const [fid, r] of local) {
    if (r.version !== version()) local.delete(fid);
    else errors.push({ field: fid, message: r.message });
  }
  const seen = new Set();
  for (const e of errors) {
    if (seen.has(`${e.field}\n${e.message}`)) continue;
    seen.add(`${e.field}\n${e.message}`);
    const f = root.querySelector(`[data-field="${CSS.escape(e.field)}"]`) || root.querySelector(`[data-field="${CSS.escape(F("section"))}"]`);
    const box = f && f.querySelector(":scope > .field-msgs");
    if (!box) continue;
    box.append(h("p", { class: "error", role: "alert", text: e.message }));
    f.classList.add("has-error");
  }
}

function refuse(where, message) {
  local.set(F(where), { message, version: version() });
  placeMessages();
}

async function send(body, where) {
  if (where) local.delete(F(where));
  const r = await edit("shooter", body);
  placeMessages();
  return r;
}

// -- boxes ------------------------------------------------------------------------------------------------------
function textBox(id, key, label) {
  const el = h("input", { id, type: "text", autocomplete: "off", dataset: { key }, "aria-label": label });
  el.addEventListener("input", () => { el.dataset.dirty = "1"; });
  return el;
}

function numberBox(id, key, value, kind, label) {
  const el = textBox(id, key, label);
  el.setAttribute("inputmode", "decimal");
  if (kind) showMeasure(el, value, kind);
  else el.value = fmt(value);
  return el;
}

// A box's number: SI for a `kind`, null when empty, or {error}.
function readNumber(el, kind) {
  if (kind) return readMeasure(el, kind);
  const v = el.value.trim();
  if (v === "") return null;
  return NUMBER.test(v) ? Number(v) : { error: t("Enter a number.") };
}

// Commit a typed box on change, on leaving it while it holds new text, or on Enter.
function onText(el, fn) {
  const go = () => { if (!rebuilding && el.isConnected && el.dataset.dirty) fn(); };
  el.addEventListener("change", go);
  el.addEventListener("blur", go);
  el.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); go(); } });
  return el;
}

const same = (a, b) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);

// Send `value` for `key` (null removes it), unless it is what the file has; the box keeps its text if refused.
function commit(el, where, key, value, have) {
  delete el.dataset.dirty;
  if (same(value, have)) { local.delete(F(where)); placeMessages(); return; }
  send({ action: "set", key, value }, where).then((r) => { if (!r.ok && el.isConnected) el.dataset.dirty = "1"; });
}

function numberField(where, id, label, value, { kind = null, hint = null, placeholder = null, whole = false } = {}) {
  const el = numberBox(id, F(where), value, kind, label);
  if (placeholder) el.placeholder = placeholder;
  onText(el, () => {
    const v = readNumber(el, kind);
    if (measureError(v)) { refuse(where, measureError(v)); return; }
    if (whole && v !== null && !Number.isInteger(v)) { refuse(where, t("Enter a whole number.")); return; }
    commit(el, where, where, v, value);
  });
  return field(where, id, label, el, hint, kind);
}

function field(where, id, label, control, hint = null, kind = null) {
  return h("div", { class: "field", dataset: { field: F(where) } },
    h("label", { class: "field-label", for: id }, label, kind ? h("span", { class: "unit" }, ` ${units.name(kind)}`) : null), control,
    hint ? h("p", { class: "hint", text: hint }) : null, h("div", { class: "field-msgs" }));
}

function select(id, label, options, value, onchange) {
  const el = h("select", { id, "aria-label": label });
  const values = options.map(([v]) => v);
  if (value !== undefined && value !== null && !values.includes(value)) options = [...options, [value, String(value)]];
  el.replaceChildren(...options.map(([v, text]) => h("option", { value: v }, text)));
  el.value = value ?? "";
  el.addEventListener("change", () => { if (!rebuilding) onchange(el.value); });
  return el;
}

// Three boxes for an [x, y, z] in the Units setting: a change in any sends all three.
function vectorField(where, id, label, names, value) {
  const boxes = names.map((n, k) => numberBox(`${id}-${k}`, `${F(where)}.${k}`, Array.isArray(value) ? value[k] : null, "length",
    t("{what} {axis} ({unit})", { what: label, axis: n, unit: units.name("length") })));
  const row = h("div", { class: "vec shooter-vec" }, ...boxes.map((b, k) => h("label", { class: "vec-part" }, h("span", { text: names[k] }), b)));
  for (const b of boxes) {
    onText(b, () => {
      const v = boxes.map((x) => readNumber(x, "length"));
      const bad = v.find((x) => measureError(x));
      if (bad) { refuse(where, measureError(bad)); return; }
      if (v.some((x) => x === null)) { refuse(where, t("Enter a number.")); return; }
      for (const x of boxes) delete x.dataset.dirty;
      commit(b, where, where, v, value);
    });
  }
  return field(where, `${id}-0`, label, row, null, "length");
}

// -- the section ------------------------------------------------------------------------------------------------
function addSection(have) {
  if (!have.launchers.length) {
    return [h("p", { class: "hint", text: t("A shooter runs in a stock launcher, disc_shooter or pinch_shooter part: add one from the library first.") })];
  }
  const pick = select("shooter-add-part", t("Launcher part"), have.launchers.map((l) => [l.name, l.name]), have.launchers[0].name, () => {});
  return [field("part", "shooter-add-part", t("Launcher part"), pick),
    h("div", { class: "field", dataset: { field: F("section") } },
      h("button", { type: "button", class: "btn", id: "shooter-add", onclick: () => send({ action: "add", part: pick.value }, "section") },
        t("Add a shooter")),
      h("p", { class: "hint", text: t("It starts with one stage on a roller and the launcher model's tread and hood friction, which you set in the file.") }),
      h("div", { class: "field-msgs" }))];
}

function stageRows(have) {
  const n = have.stages.length;
  const rows = have.stages.map((st, i) => {
    const w = (k) => `stage.${i}.${k}`;
    const name = textBox(`shooter-stage-${i}-name`, F(w("name")), t("Stage name"));
    name.value = st.name ?? "";
    onText(name, () => commit(name, w("name"), w("name"), name.value.trim(), st.name));
    const part = select(`shooter-stage-${i}-part`, t("Part"), have.spinners.map((p) => [p, p]), st.part,
      (v) => send({ action: "set", key: w("part"), value: v }, w("part")));
    const move = (to) => send({ action: "move_stage", index: i, to }, "stage");
    const label = st.name || t("stage {number}", { number: i + 1 });
    return h("fieldset", { class: "shooter-row", dataset: { field: F(`stage.${i}`) } },
      h("legend", { text: t("Stage {number}", { number: i + 1 }) }),
      field(w("name"), name.id, t("Name"), name),
      field(w("part"), part.id, t("Part"), part, t("A stock roller or flywheel that carries the balls along.")),
      numberField(w("path_length"), `shooter-stage-${i}-length`, t("Path length"), st.path_length, { kind: "length" }),
      h("div", { class: "shooter-row-tools" },
        h("button", { type: "button", class: "btn btn-small", disabled: i === 0, "aria-label": t("Move {name} up", { name: label }), onclick: () => move(i - 1) }, "↑"),
        h("button", { type: "button", class: "btn btn-small", disabled: i === n - 1, "aria-label": t("Move {name} down", { name: label }), onclick: () => move(i + 1) }, "↓"),
        h("button", { type: "button", class: "btn btn-small", onclick: () => send({ action: "remove_stage", index: i }, "stage") }, t("Remove"))),
      h("div", { class: "field-msgs" }));
  });
  return h("div", { class: "field", dataset: { field: F("stage") } },
    h("h4", { class: "shooter-sub", text: t("Stages, from the hopper to the launcher") }),
    ...rows,
    h("button", { type: "button", class: "btn btn-small", id: "shooter-add-stage", disabled: !have.spinners.length,
      onclick: () => send({ action: "add_stage" }, "stage") }, t("Add stage")),
    h("div", { class: "field-msgs" }));
}

function intakeBlock(have) {
  const head = h("h4", { class: "shooter-sub", text: t("Intake zone") });
  if (have.intake_part) {
    return h("div", { class: "field", dataset: { field: F("intake") } }, head,
      h("p", { class: "hint", text: t("The Bench idea {name} picks the balls up (its Hand-off), so there is no intake zone.", { name: have.intake_part }) }),
      h("div", { class: "field-msgs" }));
  }
  const z = have.intake;
  if (!z) {
    return h("div", { class: "field", dataset: { field: F("intake") } }, head,
      h("p", { class: "hint", text: t("Without one the robot only shoots the balls it starts with.") }),
      h("button", { type: "button", class: "btn btn-small", id: "shooter-add-intake", disabled: !have.rollers.length,
        onclick: () => send({ action: "add_intake" }, "intake") }, t("Add intake zone")),
      h("div", { class: "field-msgs" }));
  }
  const part = select("shooter-intake-part", t("Roller"), have.rollers.map((p) => [p, p]), z.part,
    (v) => send({ action: "set", key: "intake.part", value: v }, "intake.part"));
  const at = select("shooter-intake-at", t("Rides on"), have.mounts.map((m) => [m, m]), z.at,
    (v) => send({ action: "set", key: "intake.at", value: v }, "intake.at"));
  const speed = units.fmt(have.intake_default_speed, "speed");
  return h("div", { class: "field", dataset: { field: F("intake") } }, head,
    h("p", { class: "hint", text: t("A box on the robot: a ball in it is picked up while the roller spins inward. Drag it in the 3D view with Zone handles.") }),
    field("intake.part", part.id, t("Roller"), part),
    field("intake.at", at.id, t("Rides on"), at, t("The mount the box moves with; its center and size are in that mount's directions.")),
    vectorField("intake.pos", "shooter-intake-pos", t("Center"), ["x", "y", "z"], z.pos),
    vectorField("intake.size", "shooter-intake-size", t("Size"), [t("depth"), t("width"), t("height")], z.size),
    numberField("intake.rate", "shooter-intake-rate", t("Rate (balls per second)"), z.rate),
    numberField("intake.min_surface_speed", "shooter-intake-speed", t("Least surface speed"), z.min_surface_speed,
      { kind: "speed", placeholder: t("{value} (default)", { value: speed }), hint: t("How fast the roller's surface must turn inward before it picks a ball up.") }),
    h("button", { type: "button", class: "btn btn-small", id: "shooter-remove-intake", onclick: () => send({ action: "remove_intake" }, "intake") }, t("Remove intake zone")),
    h("div", { class: "field-msgs" }));
}

function beamRows(have) {
  const where = [["hopper", t("The hopper")], ...have.stages.map((s) => [`stage:${s.name}`, t("Stage {name}", { name: s.name })]),
    ...(have.launcher_part ? [] : [["launcher", t("The launcher")]])];
  const rows = have.beam_breaks.map((bb, i) => {
    const w = (k) => `beam_break.${i}.${k}`;
    const at = select(`shooter-beam-${i}-at`, t("Where"), where, bb.at, (v) => send({ action: "set", key: w("at"), value: v }, w("at")));
    const onStage = typeof bb.at === "string" && bb.at.startsWith("stage:");
    const lanes = [["", t("Any lane")], ...Array.from({ length: have.lanes }, (_, k) => [String(k), t("Lane {number}", { number: k + 1 })])];
    const lane = select(`shooter-beam-${i}-lane`, t("Lane"), lanes, bb.lane == null ? "" : String(bb.lane),
      (v) => send({ action: "set", key: w("lane"), value: v === "" ? null : Number(v) }, w("lane")));
    const low = h("input", { type: "checkbox", id: `shooter-beam-${i}-low` });
    low.checked = bb.active_low !== false;
    low.addEventListener("change", () => send({ action: "set", key: w("active_low"), value: low.checked ? null : false }, w("active_low"))
      .then((r) => { if (!r.ok) low.checked = !low.checked; }));
    return h("fieldset", { class: "shooter-row", dataset: { field: F(`beam_break.${i}`) } },
      h("legend", { text: t("Beam break {number}", { number: i + 1 }) }),
      field(w("at"), at.id, t("Where"), at),
      onStage ? numberField(w("fraction"), `shooter-beam-${i}-fraction`, t("How far along the stage (0 to 1)"), bb.fraction) : null,
      have.lanes > 1 || bb.lane != null ? field(w("lane"), lane.id, t("Lane"), lane) : null,
      numberField(w("dio"), `shooter-beam-${i}-dio`, t("DIO channel"), bb.dio, { whole: true }),
      h("div", { class: "field", dataset: { field: F(w("active_low")) } },
        h("label", { class: "insp-rules-check" }, low, t("Active low (reads false while a ball blocks it)")), h("div", { class: "field-msgs" })),
      h("div", { class: "shooter-row-tools" },
        h("button", { type: "button", class: "btn btn-small", onclick: () => send({ action: "remove_beam", index: i }, "beam_break") }, t("Remove"))),
      h("div", { class: "field-msgs" }));
  });
  return h("div", { class: "field", dataset: { field: F("beam_break") } },
    h("h4", { class: "shooter-sub", text: t("Beam breaks") }),
    have.beam_breaks.length ? null : h("p", { class: "hint", text: t("A beam break on the ball path reads like a limit switch on a DIO channel.") }),
    ...rows,
    h("button", { type: "button", class: "btn btn-small", id: "shooter-add-beam", onclick: () => send({ action: "add_beam" }, "beam_break") }, t("Add beam break")),
    h("div", { class: "field-msgs" }));
}

function readOnly(have) {
  if (!have.read_only.length) return null;
  return h("div", { class: "shooter-ro" },
    h("h4", { class: "shooter-sub", text: t("Set in the file") }),
    h("p", { class: "hint", text: t("The Robot tab doesn't edit these yet: change them in the robot file.") }),
    ...have.read_only.map((x) => h("pre", { class: "shooter-ro-text", dataset: { key: x.key }, text: x.text })));
}

function build(have) {
  const s = store.state;
  const out = [h("h3", { id: "shooter-title", text: t("Shooter") }),
    h("p", { class: "hint insp-rules-lead", text: t("How balls go through the robot on the test range: how many it holds, the stages that carry them to the launcher, where it picks them up, and the beam breaks your code reads.") })];
  if (!have.present) return [...out, ...addSection(have)];
  const top = h("div", { class: "field", dataset: { field: F("section") } },
    h("p", { class: "shooter-launcher" }, have.launcher_part
      ? t("The Bench idea {name} is the launcher.", { name: have.launcher_part })
      : t("Launcher part: {name}", { name: have.part ?? "?" })),
    h("button", { type: "button", class: "btn btn-small", id: "shooter-remove", disabled: !have.editable,
      onclick: () => send({ action: "remove" }, "section") }, t("Remove shooter")),
    h("div", { class: "field-msgs" }));
  out.push(top);
  if (!have.editable) {
    out.push(h("p", { class: "hint", text: t("This {shooter_table} is written in a way the Robot tab doesn't edit (inline tables): edit the file by hand.", { shooter_table: "[shooter]" }) }));
    out.push(readOnly(have));
    return out;
  }
  const cap = have.hopper;
  out.push(numberField("hopper.capacity", "shooter-capacity", t("Balls the robot holds"), cap.capacity,
    { whole: true, placeholder: t("{value} (default)", { value: cap.default }),
      hint: t("The whole robot: the hopper, the stages and the launcher together.") }));
  out.push(stageRows(have), intakeBlock(have), beamRows(have), readOnly(have));
  const fs = h("fieldset", { class: "insp", disabled: !!s.read_only }, ...out.filter(Boolean));
  return [fs];
}

// Draw the section again from the state, keeping what is half typed (and the focus) in the boxes still there.
function render() {
  const root = $("#shooter"), have = data();
  root.hidden = !have;
  if (!have) return;
  const act = document.activeElement;
  const focus = act && root.contains(act) && act.dataset.key
    ? { key: act.dataset.key, start: act.selectionStart, end: act.selectionEnd } : act && root.contains(act) && act.id ? { id: act.id } : null;
  const typed = new Map();
  for (const el of root.querySelectorAll("input[data-key]")) if (el.dataset.dirty) typed.set(el.dataset.key, typedText(el));
  rebuilding = true;
  try { root.replaceChildren(...build(have)); } finally { rebuilding = false; }
  for (const [key, text] of typed) {
    const el = root.querySelector(`input[data-key="${CSS.escape(key)}"]`);
    if (el) { el.value = text; el.dataset.dirty = "1"; }
  }
  if (focus) {
    const el = focus.key ? root.querySelector(`[data-key="${CSS.escape(focus.key)}"]`) : document.getElementById(focus.id);
    if (el && root.contains(el)) {
      el.focus();
      if (focus.key && typeof focus.start === "number") { try { el.setSelectionRange(focus.start, focus.end); } catch { /* not a text box */ } }
    }
  }
  placeMessages();
}

export function initShooter() {
  window.addEventListener("scrimmage:state", render);
  window.addEventListener("scrimmage:errors", placeMessages);
  units.onChange(render);
  i18n.onChange(render);
  render();
}
