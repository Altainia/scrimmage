// The Robot tab's Shooter section (#338), under the selected part's inspector but about the whole robot: the robot
// file's [shooter] for the test range (the state's shooter_settings, assembler/shooter_edits.py). Without one, a
// launcher part to add it on; with one, what the section edits:
//   the hopper's capacity (the balls the whole robot holds; empty: the default),
//   the stages in order from the hopper (name, the stock roller or flywheel that carries the balls, path length),
//     added, removed and moved up and down,
//   the intake zone (its roller, the mount it rides on, its center and size in that mount's frame, its rate and
//     surface speed), added and removed; the 3D view draws it and its Zone handles drag it (zone_handles.js),
//   the beam breaks (where on the path, how far along a stage, which lane, the DIO, active low), added and removed,
//   the launcher (#365), a part that opens and closes: where its settings come from (In this file, a Setup file, a
//     Bench fit; the two files picked with the Browse explorer), the lanes (a ball's position across the wheels
//     each), the wheels (a preset or Custom tread, width, roller, where the wheels are: under each lane or a list
//     of their own), the hood, the air (a preset or Custom), a disc shooter's layout (the fence); in Setup file mode
//     each key shows the file's value with Override, an overridden one × to go back to it; a Bench fit sets the
//     wheels and hood itself. While it is open the 3D view draws a ghost ball on each lane and a disc at each wheel
//     (view3d.js, from store.launcherMarks), the one whose box the pointer is on (or that has the focus) lit;
//   the Bench idea ends (a launcher or intake idea: its Hand-off, which Go to Hand-off selects),
// and, shown as the file writes them, the keys it doesn't edit: "set in the file". Lengths are in the Units setting.
//
// Each change is one robot edit (op shooter, one Undo) that the loader checks; its refusal shows beside the field it
// names ("[shooter]/<key path>", the loader's field ids), or at the section's top. A text that isn't a number is
// refused here, before anything is sent. The section is drawn again from each state, keeping what is half typed.

import { $, h, edit, store, fmt, showMeasure, readMeasure, measureError, typedText, select as selectPart } from "./app.js";
import { units } from "./units.js";
import { i18n, t } from "./i18n.js";
import { browseList } from "./start.js";

const F = (where) => `[shooter]/${where}`;
const NUMBER = /^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/;
const local = new Map();      // field id -> {message, version}: a text refused here, until the robot changes
let rebuilding = false;       // a box the redraw removes must not commit
const OPEN_KEY = "scrimmage-shooter-launcher-open";
let launcherOpen = (() => { try { return sessionStorage.getItem(OPEN_KEY) === "1"; } catch { return false; } })();
let followOff = false;        // "a wheel under each lane" unticked by the student while the lists are still equal
let lit = null;               // {kind: "lane" | "wheel", index}: the box the pointer is on or the focus is in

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
    const f = fieldFor(root, e.field);
    const box = f && f.querySelector(":scope > .field-msgs");
    if (!box) continue;
    box.append(h("p", { class: "error", role: "alert", text: e.message }));
    f.classList.add("has-error");
    const fold = f.closest("details");
    if (fold && !fold.open) fold.open = true;     // a refusal inside the launcher's part: shown, not folded away
  }
}

// The box a field id names, else the nearest one it is inside ("[shooter]/lanes.3" -> "[shooter]/lanes"), else the
// section's top.
function fieldFor(root, field) {
  let id = String(field);
  for (;;) {
    const f = root.querySelector(`[data-field="${CSS.escape(id)}"]`);
    if (f) return f;
    const cut = id.lastIndexOf(".");
    if (cut <= id.indexOf("/")) break;
    id = id.slice(0, cut);
  }
  return root.querySelector(`[data-field="${CSS.escape(F("section"))}"]`);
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

// A box's text sent as an edit: kept across a redraw while the robot is still at the version it was sent from (a
// state that arrives meanwhile), and typed again (dirty) when refused, in the box the redraw put there.
function sending(els) {
  for (const x of els) { delete x.dataset.dirty; x.dataset.sent = String(version()); }
}
function sent(els, r) {
  const root = $("#shooter");
  for (const x of els) {
    const cur = x.isConnected ? x : root && root.querySelector(`input[data-key="${CSS.escape(x.dataset.key)}"]`);
    if (!cur) continue;
    delete cur.dataset.sent;
    if (r && !r.ok) cur.dataset.dirty = "1";
  }
}

// Send `value` for `key` (null removes it), unless it is what the file has; the box keeps its text if refused.
function commit(el, where, key, value, have) {
  delete el.dataset.dirty;
  if (same(value, have)) { local.delete(F(where)); placeMessages(); return; }
  sending([el]);
  send({ action: "set", key, value }, where).then((r) => sent([el], r));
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
      if (same(v, value)) { local.delete(F(where)); placeMessages(); return; }
      sending(boxes);
      send({ action: "set", key: where, value: v }, where).then((r) => sent(boxes, r));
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
      goToHandoff(have.intake_part), h("div", { class: "field-msgs" }));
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

// -- the launcher (#365) ------------------------------------------------------------------------------------------
const SECTION_TITLE = { wheels: () => t("Wheels"), hood: () => t("Hood"), air: () => t("Air"), layout: () => t("Layout") };
const PRESET_KEY = { wheels: "preset", air: "preset", layout: "fence" };
const CUSTOM_KEYS = { wheels: ["durometer", "friction"], air: ["density", "drag_coefficient", "lift_slope", "lift_max"], layout: ["fence_friction"] };
const KEY_LABEL = {
  "wheels.durometer": () => t("Durometer (Shore A)"), "wheels.friction": () => t("Friction"), "wheels.width": () => t("Width"),
  "hood.friction": () => t("Friction"), "hood.flare_deg": () => t("Entry flare (degrees)"), "hood.exit_flare_deg": () => t("Exit flare (degrees)"),
  "air.density": () => t("Density"), "air.drag_coefficient": () => t("Drag coefficient"), "air.lift_slope": () => t("Lift slope"),
  "air.lift_max": () => t("Largest lift coefficient"), "layout.fence_friction": () => t("Fence friction"),
  "layout.rail_friction": () => t("Rail friction"), "layout.wheel_stiffness": () => t("Tread stiffness"),
};
const KEY_KIND = { "wheels.width": "length", "air.density": "density", "layout.wheel_stiffness": "spring" };   // units.js kinds
const same2 = (a, b) => Array.isArray(a) && Array.isArray(b) && a.length === b.length && a.every((x, k) => Math.abs(x - b[k]) < 1e-9);
const fileName = (p) => String(p || "").split(/[\\/]/).pop();

// Tell the 3D view what to draw: the lanes and wheels while the launcher part is open, the box under the pointer lit.
function announce() {
  const root = $("#shooter");
  const have = data();
  const open = !!(have && have.present && launcherOpen && root && !root.hidden);
  const next = { open, lit: open ? lit : null };
  if (same(next, store.launcherMarks)) return;
  store.launcherMarks = next;
  window.dispatchEvent(new CustomEvent("scrimmage:launcher-marks", { detail: next }));
}

function lightOn(el, kind, index) {
  const on = () => { lit = { kind, index }; announce(); };
  const off = () => { if (lit && lit.kind === kind && lit.index === index) { lit = null; announce(); } };
  el.addEventListener("pointerenter", on);
  el.addEventListener("focusin", on);
  el.addEventListener("pointerleave", () => { if (!el.contains(document.activeElement)) off(); });
  el.addEventListener("focusout", off);
  return el;
}

// The Browse explorer in a dialog, listing `kinds` from the robot's folder: resolves to the picked file's path, or
// null on Cancel.
function pickFile(title, kinds) {
  return new Promise((resolve) => {
    let dlg = document.getElementById("shooter-pick-dialog");
    if (!dlg) {
      dlg = h("dialog", { id: "shooter-pick-dialog", class: "chooser-dialog", "aria-labelledby": "shooter-pick-title" });
      document.body.append(dlg);
    }
    let done = false;
    const finish = (path) => { if (done) return; done = true; if (dlg.open) dlg.close(); resolve(path); };
    const box = h("div", { id: "shooter-pick-list" });
    dlg.replaceChildren(h("h2", { id: "shooter-pick-title", text: title }), box,
      h("div", { class: "dialog-actions" }, h("button", { type: "button", class: "btn", id: "shooter-pick-cancel", onclick: () => finish(null) }, t("Cancel"))));
    dlg.onclose = () => finish(null);
    dlg.showModal();
    const path = store.state && store.state.path;
    const dir = path ? path.replace(/[\\/][^\\/]*$/, "") : null;
    browseList(box, dir, { onFile: (e) => finish(e.path), kinds, noticeId: "shooter-pick" });
  });
}

async function pickSource(to, have) {
  const path = await pickFile(to === "fit" ? t("Pick a Bench fit") : t("Pick a launcher setup file"), to === "fit" ? ["fit"] : ["robot"]);
  if (path) await send({ action: "source", to, path }, to);
  render();
}

function sourceBlock(la) {
  const names = { inline: () => t("In this file"), setup: () => t("Setup file"), fit: () => t("Bench fit") };
  const hints = { inline: () => t("The wheels, hood and air are written in the robot file."),
    setup: () => t("A launcher setup file gives them; what you set here overrides it."),
    fit: () => t("A Bench fit's table shoots the balls: the idea's wheels and hood, not these.") };
  const radios = la.sources.map((to) => {
    const r = h("input", { type: "radio", name: "shooter-source", id: `shooter-source-${to}`, value: to });
    r.checked = la.source === to;
    r.addEventListener("change", () => {
      if (rebuilding || !r.checked) return;
      if (to === "inline") send({ action: "source", to }, "section");
      else pickSource(to);
    });
    return h("label", { class: "insp-rules-check" }, r, names[to]());
  });
  const path = la.source === "setup" ? la.setup : la.source === "fit" ? la.fit : null;
  const row = path !== null ? h("div", { class: "field shooter-path", dataset: { field: F(la.source) } },
    h("code", { id: `shooter-${la.source}-path`, text: path }),
    h("button", { type: "button", class: "btn btn-small", id: `shooter-${la.source}-change`, onclick: () => pickSource(la.source) }, t("Change…")),
    la.file_error ? h("p", { class: "error", role: "alert", text: la.file_error }) : null,
    h("div", { class: "field-msgs" })) : null;
  return h("div", { class: "field", dataset: { field: F("source") } },
    h("div", { class: "shooter-source", role: "radiogroup", "aria-label": t("Where the launcher's settings come from") }, ...radios),
    h("p", { class: "hint", text: hints[la.source]() }), row, h("div", { class: "field-msgs" }));
}

// A list of lengths (the lanes, the wheels' positions): a box each, × on each but the last one left, + to add one;
// `onSend(list)` sends a changed list. `fixed`: no adding or removing.
function lengthList(where, idPrefix, label, values, onSend, { fixed = false, light = null, step = 0.15, hint = null } = {}) {
  const boxes = values.map((v, i) => numberBox(`${idPrefix}-${i}`, `${F(where)}.${i}`, v, "length",
    t("{what} {number} ({unit})", { what: label, number: i + 1, unit: units.name("length") })));
  const read = () => {
    const out = boxes.map((b) => readNumber(b, "length"));
    const bad = out.find((x) => measureError(x));
    if (bad) { refuse(where, measureError(bad)); return null; }
    if (out.some((x) => x === null)) { refuse(where, t("Enter a number.")); return null; }
    return out;
  };
  const rows = boxes.map((b, i) => {
    onText(b, () => {
      const v = read();
      if (!v) return;
      for (const x of boxes) delete x.dataset.dirty;
      if (same2(v, values)) { local.delete(F(where)); placeMessages(); return; }
      sending(boxes);
      Promise.resolve(onSend(v)).then((r) => sent(boxes, r));
    });
    const row = h("div", { class: "field shooter-list-row", dataset: { field: F(`${where}.${i}`) } },
      h("span", { class: "shooter-list-n", text: String(i + 1) }), b,
      !fixed && values.length > 1 ? h("button", { type: "button", class: "btn btn-small", id: `${idPrefix}-${i}-remove`,
        "aria-label": t("Remove {what} {number}", { what: label, number: i + 1 }),
        onclick: () => onSend(values.filter((_, k) => k !== i)) }, "×") : null,
      h("div", { class: "field-msgs" }));
    return light ? lightOn(row, light, i) : row;
  });
  return h("div", { class: "field", dataset: { field: F(where) } },
    h("label", { class: "field-label", for: boxes.length ? boxes[0].id : null }, label, h("span", { class: "unit" }, ` ${units.name("length")}`)),
    ...rows,
    fixed ? null : h("button", { type: "button", class: "btn btn-small", id: `${idPrefix}-add`,
      onclick: () => onSend([...values, (values.length ? Math.max(...values) : 0) + step]) }, t("+ Add")),
    hint ? h("p", { class: "hint", text: hint }) : null,
    h("div", { class: "field-msgs" }));
}

// A key's value as the loader takes it: written here, else the setup file's.
function effective(la, section, key) {
  const mine = la.inline[section];
  if (mine && mine[key] !== undefined) return { value: mine[key], from: "inline" };
  const file = la.file_values && la.file_values[section];
  if (file && file[key] !== undefined) return { value: file[key], from: "file" };
  return { value: undefined, from: null };
}

// One key's row. Setup file mode: the file's value with Override, or the box with × when overridden.
function keyRow(la, section, key, control) {
  const where = `${section}.${key}`;
  const e = effective(la, section, key);
  const label = (KEY_LABEL[where] || (() => key))();
  if (la.source === "setup" && e.from === "file") {
    const shown = KEY_KIND[where] ? units.fmt(e.value, KEY_KIND[where]) : where === "wheels.positions" ? e.value.map((x) => units.fmt(x, "length")).join(", ") : String(e.value);
    return h("div", { class: "field shooter-from-file", dataset: { field: F(where) } },
      h("span", { class: "field-label", text: label }),
      h("span", { class: "shooter-file-value", id: `shooter-${section}-${key}-file`, text: t("{value} (from {file})", { value: shown, file: fileName(la.setup) }) }),
      h("button", { type: "button", class: "btn btn-small", id: `shooter-override-${section}-${key}`,
        onclick: () => send({ action: "set", key: where, value: e.value }, where) }, t("Override")),
      h("div", { class: "field-msgs" }));
  }
  const out = control(label, e.value);
  if (la.source === "setup" && e.from === "inline" && la.file_values && la.file_values[section] && la.file_values[section][key] !== undefined) {
    out.insertBefore(h("button", { type: "button", class: "btn btn-small shooter-unset", id: `shooter-unset-${section}-${key}`,
      "aria-label": t("Back to the setup file's {key}", { key: label }), title: t("Back to the setup file's value"),
      onclick: () => send({ action: "set", key: where, value: null }, where) }, "×"), out.querySelector(":scope > .field-msgs"));
  }
  return out;
}

// The value a key left out takes: the current preset's, else the model's default.
function fallback(la, section, key) {
  const pkey = PRESET_KEY[section];
  if (pkey && CUSTOM_KEYS[section].includes(key)) {
    const name = effective(la, section, pkey).value ?? la.defaults[section];
    const table = la.preset_values[section === "layout" ? "fence" : section] || {};
    if (name && table[name] && table[name][key] !== undefined) return table[name][key];
  }
  return la.key_defaults ? la.key_defaults[`${section}.${key}`] : undefined;
}

function numberKey(la, section, key, opts = {}) {
  const where = `${section}.${key}`;
  const kind = KEY_KIND[where] || null;
  const d = fallback(la, section, key);
  const placeholder = d === undefined ? null : t("{value} (default)", { value: kind ? units.fmt(d, kind) : fmt(d) });
  return keyRow(la, section, key, (label, value) =>
    numberField(where, `shooter-${section}-${key}`, label, value ?? null, { kind, placeholder, ...opts }));
}

function presetKey(la, section) {
  const pkey = PRESET_KEY[section];
  const where = `${section}.${pkey}`;
  const names = (la.presets[section === "layout" ? "fence" : section]) || [];
  const p = effective(la, section, pkey);
  const anyCustom = CUSTOM_KEYS[section].some((k) => effective(la, section, k).value !== undefined);
  const current = p.value !== undefined ? p.value : anyCustom ? "custom" : (la.defaults[section] ?? "custom");
  return keyRow(la, section, pkey, (label) => {
    const el = select(`shooter-${section}-${pkey}`, label, [...names.map((n) => [n, n]), ["custom", t("Custom")]], current,
      (v) => send(v === "custom" ? { action: "set", key: `${section}.custom`, value: true } : { action: "set", key: where, value: v }, where));
    return field(where, el.id, label, el);
  });
}

function presetLabel(section) {
  return section === "layout" ? t("Fence") : section === "air" ? t("Air") : t("Tread");
}

function sectionBlock(la, section, have) {
  const keys = la.keys[section] || [];
  const rows = [];
  const pkey = PRESET_KEY[section];
  let custom = false;
  if (keys.includes(pkey)) {
    const row = presetKey(la, section);
    const lab = row.querySelector(".field-label");
    if (lab) lab.textContent = presetLabel(section);
    rows.push(row);
    const sel = row.querySelector("select");
    custom = sel ? sel.value === "custom" : effective(la, section, pkey).value === undefined;
  }
  for (const key of keys) {
    if (key === pkey || key === "positions" || key === "roller") continue;
    if (CUSTOM_KEYS[section] && CUSTOM_KEYS[section].includes(key) && !custom && effective(la, section, key).from !== "inline") continue;
    if (section === "hood" && key === "exit_flare_deg") { rows.push(exitFlare(la)); continue; }
    rows.push(numberKey(la, section, key));
  }
  if (section === "wheels" && keys.includes("positions")) rows.push(...wheelPlaces(la, have));
  return h("div", { class: "field shooter-launcher-part", dataset: { field: F(section) } },
    h("h5", { class: "shooter-sub2", text: SECTION_TITLE[section]() }), ...rows, h("div", { class: "field-msgs" }));
}

function exitFlare(la) {
  return keyRow(la, "hood", "exit_flare_deg", (label, value) => {
    const none = h("input", { type: "checkbox", id: "shooter-hood-exit-none" });
    none.checked = value === undefined || value === null;
    none.addEventListener("change", () => send({ action: "set", key: "hood.exit_flare_deg", value: none.checked ? null : 30 }, "hood.exit_flare_deg")
      .then((r) => { if (!r.ok) none.checked = !none.checked; }));
    const out = none.checked
      ? h("div", { class: "field", dataset: { field: F("hood.exit_flare_deg") } }, h("span", { class: "field-label", text: label }), h("div", { class: "field-msgs" }))
      : numberField("hood.exit_flare_deg", "shooter-hood-exit_flare_deg", label, value);
    out.insertBefore(h("label", { class: "insp-rules-check" }, none, t("None: the hood ends at the arc")), out.querySelector(":scope > .field-msgs"));
    return out;
  });
}

// The lanes' and wheels' lists: a wheel under each lane (ticked while they are the same), else each wheel's place.
function follows(la) {
  const pos = effective(la, "wheels", "positions").value;
  if (followOff) return false;
  return pos === undefined ? same2(la.lane_positions, [0]) : same2(pos, la.lane_positions);
}

function lanesBlock(la, have) {
  const wheelsShown = la.sections.includes("wheels") && la.source !== "fit" && !effective(la, "wheels", "roller").value;
  const follow = wheelsShown && la.keys.wheels.includes("positions") && follows(la);
  const onSend = (v) => send({ action: "set", values: follow ? { lanes: v, "wheels.positions": v } : { lanes: v } }, "lanes");
  if (la.inlets !== null && la.inlets !== undefined) {
    return lengthList("lanes", "shooter-lane", t("Lanes, one per inlet ({count})", { count: la.inlets }), la.lane_positions, onSend,
      { fixed: true, light: "lane", hint: t("Each lane is where a ball is across the path; the idea's inlets take them in order.") });
  }
  return lengthList("lanes", "shooter-lane", t("Lanes"), la.lane_positions, onSend,
    { light: "lane", step: have.ball_diameter || 0.15, hint: t("Where each ball goes through, across the wheels from their middle: at least a ball apart, inside the launcher's width.") });
}

function wheelPlaces(la) {
  const roller = effective(la, "wheels", "roller").value === true;
  const rollerBox = h("input", { type: "checkbox", id: "shooter-wheels-roller" });
  rollerBox.checked = roller;
  rollerBox.addEventListener("change", () => send({ action: "set", values: rollerBox.checked ? { "wheels.roller": true, "wheels.positions": null } : { "wheels.roller": null } }, "wheels.roller")
    .then((r) => { if (!r.ok) rollerBox.checked = !rollerBox.checked; }));
  const out = [h("div", { class: "field", dataset: { field: F("wheels.roller") } },
    h("label", { class: "insp-rules-check" }, rollerBox, t("One roller the wheels' width (no separate wheels)")), h("div", { class: "field-msgs" }))];
  if (roller) return out;
  const follow = follows(la);
  const box = h("input", { type: "checkbox", id: "shooter-wheels-follow" });
  box.checked = follow;
  box.addEventListener("change", () => {
    if (box.checked) { followOff = false; send({ action: "set", key: "wheels.positions", value: la.lane_positions }, "wheels.positions"); }
    else { followOff = true; render(); }
  });
  out.push(h("div", { class: "field", dataset: { field: F("wheels.follow") } },
    h("label", { class: "insp-rules-check" }, box, t("A wheel under each lane")), h("div", { class: "field-msgs" })));
  if (!follow) {
    const pos = effective(la, "wheels", "positions");
    const list = pos.value !== undefined ? pos.value : [0];
    if (la.source === "setup" && pos.from === "file") out.push(keyRow(la, "wheels", "positions", () => null));
    else out.push(lengthList("wheels.positions", "shooter-wheel", t("Wheels"), list,
      (v) => send({ action: "set", key: "wheels.positions", value: v }, "wheels.positions"), { light: "wheel", step: 0.05 }));
  }
  return out;
}

function goToHandoff(name) {
  return h("button", { type: "button", class: "btn btn-small shooter-handoff", dataset: { part: name },
    onclick: () => { selectPart(name); const el = document.getElementById("insp-handoff"); if (el) el.scrollIntoView({ block: "nearest" }); } }, t("Go to Hand-off"));
}

function launcherBlock(have) {
  const la = have.launcher;
  if (!la) return null;
  const det = h("details", { class: "shooter-launcher-box", id: "shooter-launcher" });
  det.open = launcherOpen;
  det.addEventListener("toggle", () => {
    if (rebuilding) return;
    launcherOpen = det.open;
    try { sessionStorage.setItem(OPEN_KEY, launcherOpen ? "1" : "0"); } catch { /* kept for this page only */ }
    announce();
  });
  const body = [];
  if (la.sources.length > 1) body.push(sourceBlock(la));
  if (la.lanes_editable || la.inlets !== null) body.push(lanesBlock(la, have));
  let fitSaid = false;
  for (const section of la.sections) {
    if (la.source === "fit" && (section === "wheels" || section === "hood")) {
      if (!fitSaid) body.push(h("p", { class: "hint", id: "shooter-fit-sets", text: t("The fit sets the wheels and the hood: they are the Bench idea's.") }));
      fitSaid = true;
      continue;
    }
    body.push(sectionBlock(la, section, have));
  }
  det.append(h("summary", { class: "shooter-sub" }, t("Launcher")), ...body);
  return h("div", { class: "field", dataset: { field: F("launcher") } }, det, h("div", { class: "field-msgs" }));
}

function readOnly(have) {
  const keys = have.read_only.filter((x) => x.key !== "intake_part" && x.key !== "launcher_part");   // their own rows
  if (!keys.length) return null;
  return h("div", { class: "shooter-ro" },
    h("h4", { class: "shooter-sub", text: t("Set in the file") }),
    h("p", { class: "hint", text: t("The Robot tab doesn't edit these yet: change them in the robot file.") }),
    ...keys.map((x) => h("pre", { class: "shooter-ro-text", dataset: { key: x.key }, text: x.text })));
}

function build(have) {
  const s = store.state;
  const out = [h("h3", { id: "shooter-title", text: t("Shooter") }),
    h("p", { class: "hint insp-rules-lead", text: t("How balls go through the robot on the test range: how many it holds, the stages that carry them to the launcher, where it picks them up, and the beam breaks your code reads.") })];
  if (!have.present) return [...out, ...addSection(have)];
  const top = h("div", { class: "field", dataset: { field: F("section") } },
    h("p", { class: "shooter-launcher" }, have.launcher_part
      ? t("The Bench idea {name} is the launcher.", { name: have.launcher_part })
      : t("Launcher part: {name}", { name: have.part ?? "?" }), have.launcher_part ? " " : null,
      have.launcher_part ? goToHandoff(have.launcher_part) : null),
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
  out.push(stageRows(have), intakeBlock(have), beamRows(have), launcherBlock(have), readOnly(have));
  const fs = h("fieldset", { class: "insp", disabled: !!s.read_only }, ...out.filter(Boolean));
  return [fs];
}

// Draw the section again from the state, keeping what is half typed (and the focus) in the boxes still there.
function render() {
  const root = $("#shooter"), have = data();
  root.hidden = !have;
  if (!have) { announce(); return; }
  const act = document.activeElement;
  const focus = act && root.contains(act) && act.dataset.key
    ? { key: act.dataset.key, start: act.selectionStart, end: act.selectionEnd } : act && root.contains(act) && act.id ? { id: act.id } : null;
  const typed = new Map();
  for (const el of root.querySelectorAll("input[data-key]")) {
    const inFlight = el.dataset.sent !== undefined && el.dataset.sent === String(version());
    if (el.dataset.dirty || inFlight) typed.set(el.dataset.key, { text: typedText(el), dirty: !!el.dataset.dirty, sent: inFlight ? el.dataset.sent : null });
  }
  rebuilding = true;
  try { root.replaceChildren(...build(have)); } finally { rebuilding = false; }
  for (const [key, was] of typed) {
    const el = root.querySelector(`input[data-key="${CSS.escape(key)}"]`);
    if (!el) continue;
    el.value = was.text;
    if (was.dirty) el.dataset.dirty = "1";
    if (was.sent !== null) el.dataset.sent = was.sent;
  }
  if (focus) {
    const el = focus.key ? root.querySelector(`[data-key="${CSS.escape(focus.key)}"]`) : document.getElementById(focus.id);
    if (el && root.contains(el)) {
      el.focus();
      if (focus.key && typeof focus.start === "number") { try { el.setSelectionRange(focus.start, focus.end); } catch { /* not a text box */ } }
    }
  }
  placeMessages();
  if (lit && !root.querySelector(`#shooter-${lit.kind}-${lit.index}`)) lit = null;
  announce();
}

// Open the Launcher part and bring it into view (the Fit dialog's Use on a robot… set where its settings come from).
export function showLauncher() {
  launcherOpen = true;
  try { sessionStorage.setItem(OPEN_KEY, "1"); } catch { /* kept for this page only */ }
  render();
  const el = document.getElementById("shooter-launcher");
  if (el) el.scrollIntoView({ block: "nearest" });
}

export function initShooter() {
  window.addEventListener("scrimmage:state", render);
  window.addEventListener("scrimmage:errors", placeMessages);
  units.onChange(render);
  i18n.onChange(render);
  render();
}
