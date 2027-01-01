// The inspector (right column, below the tree): the selected part's name, placement, parameters and device IDs.
// A Bench idea part has its weight and preload in place of parameters, the idea's motorized shafts as its slots and,
// on a robot with a [shooter], its Hand-off: which end of the counted path it is (the op `handoff`). Its Placement has
// a Snap row (the op `snap`): one of its boxes onto another idea's box or the intake zone (the state's idea.targets).
// A motor slot also has its brake / coast and invert controls (the op `motor`): scrimmage can't read those from the
// robot code. A slot whose table holds only its device and those two settings is still shown in the short form.
// A CAN ID's short form has its CAN bus picker beside it: the bus is the ID's "@<bus>" (TalonFX:1@CAN_S2), so
// choosing one rewrites the box's text and typing one moves the picker.
// Each change posts one edit. Every field's container carries data-field="<instance>/<key>" (the server's
// field ids), so errors and warnings render beside it; placeErrors returns the ones that have no field here.

import { $, h, edit, store, stockMeta, folderMeta, attachGroups, fillAttachSelect, fmt, UNIT, mountsOf, notice,
  showMeasure, readMeasure, measureError, lengthWords, typedText } from "./app.js";
import { units } from "./units.js";
import { renameNotice } from "./rename_notice.js";
import { t, tn } from "./i18n.js";

const NUDGE = { pos: { imperial: 0.00635, metric: 0.01 }, rot: 5 };   // 1/4 in or 10 mm; 5 degrees
const nudgeStep = (key) => (key === "pos" ? NUDGE.pos[units.system] ?? 0.01 : NUDGE.rot);
// A stock parameter's unit (parts/stock) as a units.js kind: shown and typed in the chosen units. The others
// (kg*m^2, N*m/rad, m^3/(s*Pa)) are shown as the part declares them.
const PARAM_KIND = { m: "length", kg: "mass", N: "force", "N*m": "torque", "N/m": "spring", deg: "angle" };
const SHORT = { TalonFX: ["motor", "ctre"], CANcoder: ["encoder", "ctre"], Pigeon2: ["gyro", "ctre"], PWM: ["motor", "pwm"], DIO: ["encoder", "channel_a"],
  SparkMax: ["motor", "rev"], SparkFlex: ["motor", "rev"], SparkMaxAbs: ["encoder", "rev"], SparkFlexAbs: ["encoder", "rev"],
  NavX3: ["gyro", "studica"] };
// A NavX3 not on CAN (scrimmage/bindings.py's _studica_device): "NavX3:USB1" (SystemCore's USB ports 0 to 3), "NavX3:USB"
// (any port), "NavX3:/dev/ttyACM0" (a serial device)
const NAVX_OTHER_RE = /^NavX3:(?:USB(\d+)?|(\/\S*))$/;
const ID_KEYS = ["ctre", "rev", "studica"];     // the binding keys whose value is the whole "<Kind>:<id>" text
// A short form with its CAN bus: "TalonFX:1", "TalonFX:1@CAN_S2" (scrimmage/canbus.py's split_spec)
const SHORT_RE = /^([A-Za-z0-9]+):(\d+)(?:@(.*))?$/;
const PORTS_S = [0, 1, 2, 3, 4].map((n) => `CAN_S${n}`);                 // canbus.PORTS: WPILib 2027's CANPorts
const PORTS_D = Array.from({ length: 20 }, (_, n) => `CAN_D${n}`);
const isPort = (bus) => PORTS_S.includes(bus.toUpperCase()) || PORTS_D.includes(bus.toUpperCase());
const BUS_NAME = /^[A-Za-z0-9_-]+$/, PORT_LIKE = /^can_[sd]\d+$/i;
const LAUNCHER_ONLY = ["part", "fit", "setup", "wheels", "hood"];   // scrimmage/testrange/shooter.py's: a launcher idea has none
const snapChoices = new Map();                // "<inst>" -> the Snap target last chosen ("<part>|<kind>|<box>")
const slotModes = new Map();                  // "<inst>/<slot>" -> "short" | "table" | "list" chosen locally
const busOther = new Set();                   // "<inst>/<slot>" whose bus picker is on "Other…", its name not sent yet
const busSyncs = new WeakMap();               // an ID box -> its bus picker's sync, for text a re-render puts back
const liveHints = new WeakMap();              // an ID box -> its live hint's update, likewise
let rerendering = false;                      // removing a focused input must not commit it
let lastRendered = null;                      // the part the inspector shows

const stripPrefix = (msg) => String(msg).replace(/^parts\[\d+\] '[^']*': /, "");

// -- errors -------------------------------------------------------------------------------------
export function placeErrors(st, errors, warnings) {
  const root = $("#inspector");
  for (const el of root.querySelectorAll(".field-msgs")) el.replaceChildren();
  for (const el of root.querySelectorAll(".has-error")) el.classList.remove("has-error");
  const left = { errors: [], warnings: [] };
  const put = (e, kind) => {
    const box = e.field && e.field !== "status"
      ? root.querySelector(`[data-field="${CSS.escape(e.field)}"] > .field-msgs`) : null;
    if (!box) { left[kind === "error" ? "errors" : "warnings"].push(e); return; }
    box.append(h("p", { class: kind === "error" ? "error" : "warning", role: kind === "error" ? "alert" : null, text: stripPrefix(e.message) }));
    if (kind === "error") box.parentElement.classList.add("has-error");
  };
  for (const [fid, r] of liveRefusals(st)) {
    const fieldEl = root.querySelector(`[data-field="${CSS.escape(fid)}"]`);
    if (fieldEl) showRefusal(fieldEl, r.message);
  }
  errors.forEach((e) => put(e, "error"));
  warnings.forEach((w) => put(w, "warning"));
  return left;
}

// -- small builders -----------------------------------------------------------------------------
function field(fieldId, labelFor, label, control, { hint, doc, extraClass } = {}) {
  return h("div", { class: `field${extraClass ? " " + extraClass : ""}`, dataset: { field: fieldId } },
    h("label", { for: labelFor, class: "field-label" }, label),
    doc ? h("p", { class: "doc", text: doc }) : null,
    control,
    hint ? h("p", { class: "hint", text: hint }) : null,
    h("div", { class: "field-msgs" }));
}

export function markDirty(el) { el.addEventListener("input", () => { el.dataset.dirty = "1"; }); return el; }
export function clean(...els) { for (const el of els) delete el.dataset.dirty; }

// A text box for a number, not type=number: a number box reads "1." as "1", so the re-render (which carries the
// half-typed text into the new box) would turn "1." then "5" into 15.
// With a `kind` it shows and reads the value in the chosen units (showMeasure / readMeasure).
function numberInput(id, key, value, { label, kind } = {}) {
  const el = markDirty(h("input", { id, type: "text", inputmode: "decimal", autocomplete: "off", value: fmt(value), dataset: { key }, "aria-label": label }));
  return kind ? showMeasure(el, value, kind) : el;
}

// A box's value: a number (SI for a `kind`), null when empty, or {error}.
function readNumber(el, kind) {
  if (kind) return readMeasure(el, kind);
  if (badNumber(el)) return { error: t("Enter a number.") };
  return el.value.trim() === "" ? null : Number(el.value);
}

// Text that isn't a number ("0.1-", "1e"): check it before using .value. A type=number box (code.js) reports it
// with validity.badInput and an empty value, which would otherwise be taken as an empty box.
const NUMBER_TEXT = /^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/;
export const badNumber = (...inputs) => inputs.some((i) => (i.validity && i.validity.badInput)
  || (i.type === "text" && i.value.trim() !== "" && !NUMBER_TEXT.test(i.value.trim())));

// Commit on change; also on blur while still dirty, because a value restored across a re-render
// (see renderInspector) doesn't fire "change". Every commit function cleans its inputs. A box the re-render removes
// fires "change" in Chromium; it is ignored like its blur (the half-typed text goes on in the new box).
export function onCommit(el, fn) {
  // A refusal stands until the commit does something: sends a value, or the box no longer holds the refused text.
  // A no-op commit (the same text again, an empty box) keeps the message beside the text it is about.
  const commit = () => {
    const f = el.closest("[data-field]"), before = f && refusals.get(f.dataset.field);
    fn();
    const now = f && refusals.get(f.dataset.field);
    if (now && now === before && el.dataset.key in now.texts && el.value === now.texts[el.dataset.key]) return;
    if (now === before) forgetRefusal(el);
  };
  el.addEventListener("change", () => { if (!rerendering && el.isConnected) commit(); });
  el.addEventListener("blur", () => { if (el.dataset.dirty && !rerendering && el.isConnected) commit(); });
  el.addEventListener("keydown", (e) => { if (e.key === "Enter" && el.tagName === "INPUT" && el.type !== "checkbox") { e.preventDefault(); el.blur(); } });
  return el;
}

// Several inputs that make one value (a table, a motor list): commit when focus leaves the group, or on Enter.
function onGroupCommit(group, commit) {
  group.addEventListener("focusout", (e) => {
    if (rerendering || !group.isConnected) return;
    if (e.relatedTarget && group.contains(e.relatedTarget)) return;
    if ([...group.querySelectorAll("input")].some((i) => i.dataset.dirty)) { forgetRefusal(group); commit(); }
  });
  group.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && e.target.tagName === "INPUT") { e.preventDefault(); forgetRefusal(group); commit(); }
  });
}

// A refusal made here (a box's text that can't be sent: "Enter a number.", the other system's unit) is not in the
// state, so a redraw (a state, the 3D view or a units change arriving just after it) would drop it and the refused
// text. Each is kept with that text and put back by the redraws of the same robot version, part and units; a new
// version (an edit sent, from this box or another), another part or a units change (the message names the old
// system) drops it, and the box's next commit replaces it.
const refusals = new Map();   // field id -> { message, texts: {data-key: text}, part, version, system }

function showRefusal(fieldEl, message) {
  const box = fieldEl.querySelector(":scope > .field-msgs");
  box.replaceChildren(h("p", { class: "error", role: "alert", text: message }));
  fieldEl.classList.add("has-error");
}

function localError(fieldEl, message) {
  showRefusal(fieldEl, message);
  const texts = {};
  for (const i of fieldEl.querySelectorAll("input[data-key]")) if (i.dataset.dirty) texts[i.dataset.key] = i.value;
  refusals.set(fieldEl.dataset.field, { message, texts, part: store.selected,
    version: store.state && store.state.version, system: units.system });
}

const forgetRefusal = (el) => { const f = el.closest("[data-field]"); if (f) refusals.delete(f.dataset.field); };

// The refusals still standing for what `st` shows: a redraw puts back their text (restoreRefusedText) and
// placeErrors their message.
function liveRefusals(st) {
  const version = st.state && st.state.version;
  for (const [fid, r] of refusals) {
    if (r.part !== st.selected || r.version !== version || r.system !== units.system) refusals.delete(fid);
  }
  return refusals;
}

function restoreRefusedText(root, st) {
  for (const [fid, r] of liveRefusals(st)) {
    const fieldEl = root.querySelector(`[data-field="${CSS.escape(fid)}"]`);
    if (!fieldEl) { refusals.delete(fid); continue; }
    for (const [key, text] of Object.entries(r.texts)) {
      const el = fieldEl.querySelector(`input[data-key="${CSS.escape(key)}"]`);
      if (el) { el.value = text; el.dataset.dirty = "1"; }
    }
  }
}

const unit = (u) => UNIT[u] || u;

// -- render -------------------------------------------------------------------------------------
export function renderInspector(st) {
  const root = $("#inspector");
  // remember focus (and what the student is half-way through typing) across the re-render
  const act = document.activeElement;
  const keep = act && root.contains(act) && act.dataset.key && lastRendered === st.selected
    ? { key: act.dataset.key, dirty: act.dataset.dirty ? typedText(act) : null, sel: safeSel(act) } : null;   // converted after a Units change

  const s = st.state;
  const part = s.parts.find((p) => p.name === st.selected);
  if (!part) {
    lastRendered = null;
    rerendering = true;
    try { root.replaceChildren(h("p", { class: "empty" }, s.parts.length
      ? t("Select a part in the robot tree to see its settings.")
      : t("Add a part from the library on the left."))); } finally { rerendering = false; }
    return;
  }
  const switched = lastRendered !== part.name;
  lastRendered = part.name;
  const meta = part.stock ? stockMeta(part.stock) : part.bench ? ideaMetaOf(part) : folderMeta(part.path);
  const fs = h("fieldset", { class: "insp", disabled: s.read_only });
  fs.append(headSection(part), placementSection(part), part.bench ? ideaSection(part) : paramsSection(part, meta),
    idsSection(part, meta));
  if (part.bench && s.shooter) fs.append(handoffSection(part, s.shooter));
  rerendering = true;
  try { root.replaceChildren(fs); } finally { rerendering = false; }
  if (switched) root.parentElement.scrollTop = 0;   // the Inspection section scrolls with it
  restoreRefusedText(root, st);

  if (keep) {
    const el = root.querySelector(`[data-key="${CSS.escape(keep.key)}"]`);
    if (el) {
      if (keep.dirty !== null) {
        el.value = keep.dirty; el.dataset.dirty = "1";
        // the hint about the half-typed text comes back with it, unless a refusal of that text made on this page
        // (localError) stands there
        const f = el.closest("[data-field]");
        if (refusals.get(f?.dataset.field)?.texts[keep.key] !== el.value) liveHints.get(el)?.();
      }
      el.focus();
      if (keep.sel && typeof el.setSelectionRange === "function") { try { el.setSelectionRange(...keep.sel); } catch { /* no text selection */ } }
    }
  }
  for (const el of root.querySelectorAll("input[data-key]")) busSyncs.get(el)?.();   // the text put back above
}

function safeSel(el) {
  try { return el.selectionStart === null ? null : [el.selectionStart, el.selectionEnd]; } catch { return null; }
}

function headSection(part) {
  const n = part.name;
  const name = markDirty(h("input", { id: "insp-name", value: n, autocomplete: "off", spellcheck: "false", dataset: { key: "name" } }));
  onCommit(name, async () => {
    const v = name.value.trim();
    if (v === n) { clean(name); return; }
    if (!v) { name.value = n; clean(name); return; }
    store.pendingSelect = v;
    clean(name);
    const r = await edit("rename", { name: n, new_name: v });
    if (r.ok) renameNotice(n, v, r.data.scenarios, r.data.tests);   // the files that still name the old name
  });
  const del = h("button", {
    type: "button", class: "btn btn-danger", onclick: async () => {
      const r = await edit("remove", { name: n });
      if (r.ok) {
        notice(t("Deleted {name}. Press Ctrl+Z (or Undo) to bring it back.", { name: n }), "info");
      }
    },
  }, t("Delete part"));
  return h("section", { class: "insp-section insp-head" },
    field(`${n}/name`, "insp-name", t("Name"), name, { hint: t("Letters, digits and underscores. Renaming also updates parts attached to it, and offers to update the scenario files that name it.") }),
    h("div", { class: "source-row" },
      h("span", { class: "muted" }, part.stock ? t("Stock part") : part.bench ? t("Bench idea") : t("Part folder")),
      h("code", { text: part.stock || part.bench || part.path })),
    h("div", { class: "field field-part", dataset: { field: `${n}/part` } },
      h("div", { class: "field-msgs" }),
      del));
}

function placementSection(part) {
  const n = part.name;
  const groups = attachGroups(n);
  const isRoot = !part.attach;
  const sel = h("select", { id: "insp-attach", dataset: { key: "attach" } });
  fillAttachSelect(sel, groups, part.attach, { allowRoot: isRoot });
  const vecs = { pos: vecInputs(n, "pos", part.pos), rot: vecInputs(n, "rot", part.rot) };

  const commit = async () => {
    const attach = sel.value === "" ? null : sel.value;
    const vals = {};
    for (const k of ["pos", "rot"]) {
      const read = vecs[k].inputs.map((i) => readNumber(i, k === "pos" ? "length" : null));
      const bad = read.map(measureError).find(Boolean);
      if (bad) { localError(vecs[k].fieldEl, bad); return; }
      vals[k] = read.map((v) => (v === null ? 0 : v));
      if (vals[k].some((v) => !isFinite(v))) { localError(vecs[k].fieldEl, t("Enter numbers (leave a box empty for 0).")); return; }
    }
    clean(...vecs.pos.inputs, ...vecs.rot.inputs);
    await edit("attach", { name: n, attach, pos: vals.pos, rot: vals.rot });
  };
  sel.addEventListener("change", commit);
  for (const k of ["pos", "rot"]) vecs[k].wire(commit);

  const mountsHere = mountsOf(part);
  return h("section", { class: "insp-section" },
    h("h3", {}, t("Placement")),
    field(`${n}/attach`, "insp-attach", t("Attach to"), sel,
      { hint: isRoot ? t("This is the robot's root part: start_pose places it.") : t("A mount of another part, or one of its bodies (at the body's origin).") }),
    vecs.pos.fieldEl, vecs.rot.fieldEl,
    cadLine(part),
    part.bench ? snapRow(part) : null,
    mountsHere.length ? h("p", { class: "hint" }, t("Mounts on {name}: {mounts}", { name: n, mounts: mountsHere.join(", ") })) : null);
}

// Snap: put one of this idea's boxes on a target (an outlet on an inlet, an inlet on an outlet or the intake zone).
// Only its pos changes. Our box is chosen only when the idea has more than one of the kind that meets the target.
const targetKey = (tg) => `${tg.part ?? ""}|${tg.kind}|${tg.box}`;
function targetLabel(tg) {
  if (tg.part === null) return t("the shooter's intake zone");
  return tg.kind === "inlet" ? t("{part}: inlet {name}", { part: tg.part, name: tg.box })
    : t("{part}: outlet {name}", { part: tg.part, name: tg.box });
}

function snapRow(part) {
  const n = part.name, idea = part.idea || {};
  const targets = idea.targets || [];
  if (!targets.length) return null;
  const sel = h("select", { id: "insp-snap-target" },
    ...targets.map((tg) => h("option", { value: targetKey(tg) }, targetLabel(tg))));
  if (targets.some((tg) => targetKey(tg) === snapChoices.get(n))) sel.value = snapChoices.get(n);
  const mine = h("select", { id: "insp-snap-mine", "aria-label": t("Our box") });
  const current = () => targets.find((tg) => targetKey(tg) === sel.value) || targets[0];
  const fillMine = () => {
    const kind = current().kind === "inlet" ? "outlet" : "inlet";
    const names = (kind === "inlet" ? idea.inlets : idea.outlets) || [];
    mine.replaceChildren(...names.map((nm) => h("option", { value: nm },
      kind === "inlet" ? t("our inlet {name}", { name: nm }) : t("our outlet {name}", { name: nm }))));
    mine.dataset.kind = kind;
    mine.hidden = names.length < 2;
    btn.disabled = !names.length || (store.state && store.state.read_only);
  };
  const btn = h("button", { type: "button", class: "btn btn-small", id: "insp-snap",
    title: t("Move this idea so the box sits on the chosen one (only its position changes)"),
    onclick: async () => {
      const tg = current();
      await edit("snap", { name: n, mine: { kind: mine.dataset.kind, box: mine.value || null },
        target: { part: tg.part, kind: tg.kind, box: tg.box } });
    } }, t("Snap"));
  sel.addEventListener("change", () => { snapChoices.set(n, sel.value); fillMine(); });
  fillMine();
  return field(`${n}/snap`, "insp-snap-target", t("Snap to"), h("div", { class: "insp-snap" }, sel, mine, btn),
    { hint: t("An outlet goes on an inlet, an inlet on an outlet or the intake zone. Snap before Hand-off: Feeds the shooter's path removes the zone.") });
}

// A part made from a CAD file: whether it sits where the CAD has it (the state's cad_pos, for what it attaches to),
// and "Reset to CAD" to put it back there.
function onChassis(part) {
  const target = store.state && store.state.parts.find((p) => p.name === String(part.attach || "").split(".")[0]);
  return !!target && target.stock === "chassis";
}

function cadLine(part) {
  const hangs = part.cad && part.cad.hangs_on;
  if (!part.cad_pos) {
    if (!part.cad) return null;
    return h("p", { class: "hint", id: "insp-cad" }, hangs
      ? t("Made from a CAD file, where it hangs on {body}: attach it there to place it where the CAD has it.", { body: hangs })
      : t("Made from a CAD file: attach it to the chassis, or to a body of another part from the same CAD file, to place it where the CAD has it."));
  }
  const near = (a, b) => (a || [0, 0, 0]).every((v, i) => Math.abs(v - b[i]) < 1e-6);
  const there = near(part.pos, part.cad_pos) && near(part.rot, [0, 0, 0]);
  // fixed elsewhere (the chassis) while the CAD hangs it on another part's body: in place, but it won't move with it
  const elsewhere = hangs && hangs !== part.attach;
  return h("div", {},
    h("div", { class: "insp-cad" },
      h("p", { class: "hint", id: "insp-cad" }, there ? t("Placed where the CAD has it") : t("Moved from where the CAD has it")),
      h("button", { type: "button", class: "btn btn-small", id: "insp-cad-reset", disabled: there || (store.state && store.state.read_only),
        title: t("Put this part back where the CAD has it"), onclick: () => edit("attach", { name: part.name, attach: part.attach, pos: part.cad_pos, rot: [0, 0, 0] }) },
      t("Reset to CAD"))),
    elsewhere ? h("p", { class: "hint", id: "insp-cad-hangs" }, onChassis(part)
      ? t("In the CAD this hangs on {body}; it's fixed to the chassis here.", { body: hangs })
      : t("In the CAD this hangs on {body}; it's fixed to {attach} here.", { body: hangs, attach: part.attach })) : null);
}

// The rotation axes' names (x, y and z are letters, not words)
function axisWord(ax) {
  return ax === "roll" ? t("roll") : ax === "pitch" ? t("pitch") : ax === "yaw" ? t("yaw") : ax;
}

function vecInputs(n, key, value) {
  const axes = key === "pos" ? ["x", "y", "z"] : ["roll", "pitch", "yaw"];
  const kind = key === "pos" ? "length" : null;
  const u = key === "pos" ? units.name("length") : "°";
  const step = key === "pos" ? units.fmt(nudgeStep(key), "length") : "5°";
  const inputs = [];
  const cells = axes.map((ax, i) => {
    const id = `insp-${key}-${i}`;
    const label = key === "pos" ? t("Offset {axis} ({unit})", { axis: ax, unit: lengthWords() }) : t("Rotation {axis} (degrees)", { axis: axisWord(ax) });
    const inp = numberInput(id, `${key}:${i}`, (value || [0, 0, 0])[i], { kind, label });
    inputs.push(inp);
    const nudge = (sign) => h("button", {
      type: "button", class: "nudge", "aria-label": sign > 0 ? t("Increase {axis} by {step}", { axis: axisWord(ax), step })
        : t("Decrease {axis} by {step}", { axis: axisWord(ax), step }),
      onclick: () => {
        const cur = readNumber(inp, kind);
        if (measureError(cur)) { localError(inp.closest(".field"), measureError(cur)); return; }
        const next = Math.round(((cur ?? 0) + sign * nudgeStep(key)) * 1e6) / 1e6;
        if (!isFinite(next)) return;
        if (kind) showMeasure(inp, next, kind); else inp.value = fmt(next);
        inp.dispatchEvent(new Event("change"));
      },
    }, sign > 0 ? "+" : "−");
    return h("div", { class: "vec-cell" },
      h("span", { class: "vec-axis", "aria-hidden": "true" }, axisWord(ax)),
      h("div", { class: "nudge-group" }, nudge(-1), inp, nudge(+1)));
  });
  const title = key === "pos" ? t("Offset (pos)") : t("Rotation (rot)");
  const fieldEl = h("div", { class: "field", dataset: { field: `${n}/${key}` }, role: "group", "aria-label": title },
    h("span", { class: "field-label" }, title, h("span", { class: "unit" }, ` ${u}`)),
    h("div", { class: "vec" }, cells),
    h("p", { class: "hint" }, key === "pos" ? t("From the mount, in the mount's frame. ± moves {step}.", { step }) : t("Roll, pitch, yaw about fixed x, y, z. ± turns 5°.")),
    h("div", { class: "field-msgs" }));
  return { inputs, fieldEl, wire: (fn) => inputs.forEach((i) => onCommit(i, fn)) };
}

// -- parameters ---------------------------------------------------------------------------------
function paramsSection(part, meta) {
  const n = part.name;
  const sec = h("section", { class: "insp-section" }, h("h3", {}, t("Parameters")));
  if (!part.stock) {
    sec.append(h("p", { class: "muted" }, t("A part folder has no parameters here; edit its part.toml.")));
    return sec;
  }
  if (!meta) { sec.append(h("p", { class: "muted" }, store.library ? t("Unknown stock part {name}.", { name: part.stock }) : t("Loading…"))); return sec; }
  const known = new Set(meta.params.map((p) => p.name));
  for (const p of meta.params) sec.append(paramField(n, p, part.params[p.name]));
  for (const [k, v] of Object.entries(part.params)) {
    if (!known.has(k)) sec.append(field(`${n}/param:${k}`, `insp-p-${k}`, k, h("code", { id: `insp-p-${k}`, text: JSON.stringify(v) }), { hint: t("Not a parameter of this part.") }));
  }
  return sec;
}

// -- a Bench idea part ---------------------------------------------------------------------------
// Its slots come from the state (the idea file's motorized shafts), so they don't wait for the library to list it.
const ideaMetaOf = (part) => ({ slots: (part.idea && part.idea.slots) || {}, params: [], mounts: [] });

// Its weight (the frame's: a Bench file has none) and preload, written as the [[part]]'s mass and preload.
function ideaSection(part) {
  const n = part.name, idea = part.idea || {};
  const send = (params) => edit("params", { name: n, params });
  const mass = numberInput("insp-idea-mass", "param:mass", idea.mass, { kind: "mass" });
  onCommit(mass, () => {
    const v = readMeasure(mass, "mass");
    if (measureError(v)) return localError(mass.closest(".field"), measureError(v));
    if (v !== null && !isFinite(v)) return localError(mass.closest(".field"), t("Enter a number."));
    if (v !== null && v <= 0) return localError(mass.closest(".field"), t("Enter a weight of more than 0, or leave the box empty."));
    clean(mass);
    if (v === idea.mass) return;
    send({ mass: v });   // an empty box removes the key
  });
  const preload = numberInput("insp-idea-preload", "param:preload", idea.preload ?? 0);
  onCommit(preload, () => {
    const v = readNumber(preload);
    if (v !== null && (measureError(v) || !Number.isInteger(v) || v < 0)) {
      return localError(preload.closest(".field"), t("Enter a whole number of 0 or more."));
    }
    clean(preload);
    if ((v ?? 0) === (idea.preload ?? 0)) return;
    send({ preload: v === 0 ? null : v });   // 0 (or empty) is the default: the key goes
  });
  return h("section", { class: "insp-section", id: "insp-idea" },
    h("h3", {}, t("Bench idea")),
    idea.error ? h("p", { class: "error", role: "alert", id: "insp-idea-error", text: idea.error }) : null,
    field(`${n}/mass`, "insp-idea-mass", t("Mass ({unit})", { unit: units.name("mass") }),
      h("div", { class: "with-unit" }, mass),
      { hint: t("The idea's frame (a Bench file has no weight). Empty: it counts as {weight}, with a warning; each shaft adds {shaft}.",
        { weight: units.fmt(1, "mass"), shaft: units.fmt(0.5, "mass") }) }),
    field(`${n}/preload`, "insp-idea-preload", t("Preload (balls)"), h("div", { class: "with-unit" }, preload),
      { hint: t("Balls in the idea at reset, put in at its first inlet.") }));
}

// Which end of [shooter]'s counted path the idea is: it feeds the path (intake_part), is fed by it (launcher_part)
// or neither. Each choice says what it removes from [shooter]; the notice after it names what went.
function handoffSection(part, shooter) {
  const n = part.name;
  const now = shooter.intake_part === n ? "feeds" : shooter.launcher_part === n ? "fed" : "none";
  const choices = [
    ["feeds", t("Feeds the shooter's path"),
      t("Writes {setting}; removes the intake zone {table}: the idea picks the balls up.",
        { setting: `intake_part = "${n}"`, table: "[shooter.intake]" })],
    ["fed", t("Fed by the shooter's path"),
      t("Writes {setting}; removes the launcher model's {keys}: the idea is the launcher.",
        { setting: `launcher_part = "${n}"`, keys: LAUNCHER_ONLY.join(", ") })],
    ["none", t("Neither"), t("Removes this part's {intake} or {launcher}.", { intake: "intake_part", launcher: "launcher_part" })],
  ];
  const group = h("div", { class: "field", role: "radiogroup", "aria-label": t("Hand-off"), dataset: { field: `${n}/handoff` } },
    ...choices.map(([role, label, hint]) => {
      const radio = h("input", { type: "radio", name: "insp-handoff", id: `insp-handoff-${role}`, value: role,
        checked: role === now || undefined });
      radio.addEventListener("change", async () => {
        if (rerendering || !radio.isConnected || !radio.checked) return;
        const r = await edit("handoff", { name: n, role: role === "none" ? null : role });
        if (!r.ok) {     // refused: nothing was written, so the choice goes back to what the file says
          const cur = store.state && store.state.shooter;
          const was = !cur ? "none" : cur.intake_part === n ? "feeds" : cur.launcher_part === n ? "fed" : "none";
          const back = document.getElementById(`insp-handoff-${was}`);
          if (back) back.checked = true;
          return;
        }
        const removed = r.ok && r.data && r.data.removed;
        if (removed && removed.length) {
          notice(t("Removed {keys} from {table}. Press Ctrl+Z (or Undo) to bring them back.",
            { keys: removed.join(", "), table: "[shooter]" }), "info");
        }
      });
      return h("div", { class: "handoff-choice" },
        h("label", { for: radio.id }, radio, h("span", {}, label)),
        h("p", { class: "hint" }, hint));
    }),
    h("div", { class: "field-msgs" }));
  return h("section", { class: "insp-section", id: "insp-handoff" }, h("h3", {}, t("Hand-off")), group);
}

// A parameter's kind (PARAM_KIND) for a number it shows in the chosen units; null for one shown as declared.
const paramKind = (p) => (["float", "pair", "vec3"].includes(p.kind) && PARAM_KIND[p.unit]) || null;
// The unit a parameter is shown in.
const paramUnit = (p) => (paramKind(p) ? units.name(paramKind(p)) : unit(p.unit));

function hintFor(p) {
  const bits = [];
  const k = paramKind(p);
  const num = k ? (v) => units.shown(v, k, 0) : fmt;   // as fmt rounds it, without the unit (it follows once)
  if (p.kind === "gaps") return t("default: none (no gaps)");
  const d = p.kind === "pair" ? t("{low} to {high}", { low: num(p.default[0]), high: num(p.default[1]) })
    : p.kind === "vec3" ? `[${p.default.map(num).join(", ")}]` : p.kind === "bool" ? (p.default ? t("on") : t("off")) : num(p.default);
  bits.push(t("default {value}", { value: `${d}${p.unit && p.kind !== "bool" ? " " + paramUnit(p) : ""}` }));
  if (p.positive) bits.push(t("more than 0"));
  if (p.min !== null && p.min !== undefined) bits.push(t("at least {value}", { value: k ? units.fmt(p.min, k) : fmt(p.min) }));
  if (p.max !== null && p.max !== undefined) bits.push(t("at most {value}", { value: k ? units.fmt(p.max, k) : fmt(p.max) }));
  if (p.max_depends) bits.push(t("maximum depends on other parameters"));
  return bits.join(" · ");
}

function paramField(n, p, value) {
  const id = `insp-p-${p.name}`;
  const fid = `${n}/param:${p.name}`;
  const cur = value === undefined ? p.default : value;
  const send = (v) => edit("params", { name: n, params: { [p.name]: v } });
  const isDefault = value === undefined;
  const reset = isDefault ? null : h("button", {
    type: "button", class: "btn btn-small btn-ghost reset", title: t("Back to the default"), "aria-label": t("Reset {name} to its default", { name: p.name }),
    onclick: () => send(null),
  }, t("Reset"));
  let control;
  const kind = paramKind(p);
  const unitSpan = () => (p.unit ? h("span", { class: "unit" }, paramUnit(p)) : null);
  const withUnit = (el) => h("div", { class: "with-unit" }, el, unitSpan(), reset);

  if (p.kind === "bool") {
    const cb = h("input", { id, type: "checkbox", checked: !!cur, dataset: { key: `param:${p.name}` } });
    cb.addEventListener("change", () => send(cb.checked));
    control = h("div", { class: "with-unit" }, cb, h("span", { class: "muted" }, cur ? t("on") : t("off")), reset);
  } else if (p.kind === "str" && p.choices) {
    const sel = h("select", { id, dataset: { key: `param:${p.name}` } }, p.choices.map((c) => h("option", { value: c }, c)));
    if (!p.choices.includes(cur)) sel.append(h("option", { value: cur }, String(cur)));
    sel.value = cur;
    sel.addEventListener("change", () => send(sel.value));
    control = withUnit(sel);
  } else if (p.kind === "str") {
    const inp = markDirty(h("input", { id, value: cur ?? "", dataset: { key: `param:${p.name}` } }));
    onCommit(inp, () => { clean(inp); send(inp.value === "" ? null : inp.value); });
    control = withUnit(inp);
  } else if (p.kind === "text") {   // free text, empty allowed (a cylinder's push): the default when it matches it
    const inp = markDirty(h("input", { id, type: "text", value: cur ?? "", autocomplete: "off", spellcheck: "false",
      dataset: { key: `param:${p.name}` } }));
    onCommit(inp, () => { clean(inp); send(inp.value === p.default ? null : inp.value); });
    control = withUnit(inp);
  } else if (p.kind === "ratio") {
    const custom = typeof cur === "number";
    const sel = h("select", { id, dataset: { key: `param:${p.name}` } },
      (p.choices || []).map((c) => h("option", { value: c }, c)), h("option", { value: "__custom__" }, t("Custom number…")));
    const num = numberInput(`${id}-n`, `param:${p.name}:n`, custom ? cur : "", { label: t("{name} (custom ratio)", { name: p.name }) });
    sel.value = custom ? "__custom__" : String(cur);
    num.hidden = !custom;
    sel.addEventListener("change", () => {
      if (sel.value === "__custom__") { num.hidden = false; num.focus(); return; }
      num.hidden = true; send(sel.value);
    });
    onCommit(num, () => {
      if (badNumber(num)) return localError(num.closest(".field"), t("Enter a number."));
      if (num.value.trim() === "") { clean(num); return; }
      const v = Number(num.value);
      if (!isFinite(v)) return localError(num.closest(".field"), t("Enter a number."));
      clean(num);
      send(v);
    });
    control = h("div", { class: "with-unit" }, sel, num, reset);
  } else if (p.kind === "pair") {
    const a = numberInput(id, `param:${p.name}:0`, cur[0], { kind, label: t("{name} low ({unit})", { name: p.name, unit: paramUnit(p) || t("value") }) });
    const b = numberInput(`${id}-1`, `param:${p.name}:1`, cur[1], { kind, label: t("{name} high ({unit})", { name: p.name, unit: paramUnit(p) || t("value") }) });
    const commit = () => {
      const [va, vb] = [readNumber(a, kind), readNumber(b, kind)];
      const bad = measureError(va) || measureError(vb);
      if (bad) return localError(a.closest(".field"), bad);
      if (va === null || vb === null || !isFinite(va) || !isFinite(vb)) {
        return localError(a.closest(".field"), t("Enter both numbers."));
      }
      clean(a, b);
      send([va, vb]);
    };
    onCommit(a, commit); onCommit(b, commit);
    control = h("div", { class: "with-unit" }, a, h("span", { class: "muted" }, t("to", { context: "range" })), b, unitSpan(), reset);
  } else if (p.kind === "vec3") {   // [x, y, z]: three numbers, sent together
    const boxes = ["x", "y", "z"].map((axis, k) => numberInput(k ? `${id}-${k}` : id, `param:${p.name}:${k}`, cur[k],
      { kind, label: t("{name} {axis} ({unit})", { name: p.name, axis, unit: paramUnit(p) || t("value") }) }));
    const commit = () => {
      const v = boxes.map((b) => readNumber(b, kind));
      const bad = v.map(measureError).find(Boolean);
      if (bad) return localError(boxes[0].closest(".field"), bad);
      if (v.some((x) => x === null) || !v.every(isFinite)) {
        return localError(boxes[0].closest(".field"), t("Enter all three numbers."));
      }
      clean(...boxes);
      send(v);
    };
    for (const b of boxes) onCommit(b, commit);
    control = h("div", { class: "with-unit" }, ...boxes, unitSpan(), reset);
  } else if (p.kind === "gaps") {   // openings along a side (the chassis's bumper gaps): a row each, sent as one list
    control = gapsControl(id, p, Array.isArray(cur) ? cur : [], send, reset);
  } else {   // float, int
    const isInt = p.kind === "int";
    const inp = numberInput(id, `param:${p.name}`, cur, { kind });
    onCommit(inp, () => {
      const v = readNumber(inp, kind);
      if (measureError(v)) return localError(inp.closest(".field"), isInt ? t("Enter a whole number.") : measureError(v));
      if (v !== null && (!isFinite(v) || (isInt && !Number.isInteger(v)))) {   // refused: the text stays dirty, so the refusal keeps it
        return localError(inp.closest(".field"), isInt ? t("Enter a whole number.") : t("Enter a number."));
      }
      clean(inp);
      send(v);   // an empty box (null) = the default
    });
    control = withUnit(inp);
  }
  return field(fid, id, p.name, control, { doc: p.doc, hint: hintFor(p) });
}

// A "gaps" parameter (parts/stock: [{ side, width, offset, depth? }]): a row per gap, its side a choice and its width
// and offset lengths in the chosen units, with Remove, and under it the frame notch's depth (empty: no notch); "Add a gap" adds a 0.3 m one in the middle of the first side that
// has none (front, back, left, right; the front again when all have one, which then overlaps and is refused). Every
// change sends the whole list (none left: the default). The Add button carries `id`, so the field's label names it.
const NEW_GAP_WIDTH = 0.3;   // m
function gapsControl(id, p, gaps, send, reset) {
  const kind = "length";
  const sideWord = (s) => ({ front: t("front"), back: t("back"), left: t("left"), right: t("right") })[s] || s;
  const rows = gaps.map((g, k) => {
    const n = k + 1;
    const side = h("select", { id: `${id}-${k}-side`, dataset: { key: `param:${p.name}:${k}:side` },
      "aria-label": t("gap {n} side", { n }) }, (p.choices || []).map((c) => h("option", { value: c }, sideWord(c))));
    side.value = g.side;
    const width = numberInput(`${id}-${k}-width`, `param:${p.name}:${k}:width`, g.width,
      { kind, label: t("gap {n} width ({unit})", { n, unit: units.name(kind) }) });
    const offset = numberInput(`${id}-${k}-offset`, `param:${p.name}:${k}:offset`, g.offset ?? 0,
      { kind, label: t("gap {n} offset ({unit})", { n, unit: units.name(kind) }) });
    const depth = numberInput(`${id}-${k}-depth`, `param:${p.name}:${k}:depth`, g.depth ?? "",
      { kind, label: t("gap {n} frame notch depth ({unit})", { n, unit: units.name(kind) }) });
    if (g.depth == null) { depth.value = ""; depth.dataset.shown = ""; delete depth.dataset.si; }
    const remove = h("button", { type: "button", class: "btn btn-small btn-ghost", id: `${id}-${k}-remove`,
      "aria-label": t("Remove gap {n}", { n }), onclick: () => {
        const rest = gaps.filter((_, j) => j !== k);
        send(rest.length ? rest : null);
      } }, t("Remove"));
    return { side, width, offset, depth, el: h("div", { class: "gap" },
      h("div", { class: "with-unit gap-row" },
        side, h("span", { class: "muted" }, t("width")), width, h("span", { class: "muted" }, t("offset")), offset,
        h("span", { class: "unit" }, units.name(kind)), remove),
      h("div", { class: "with-unit gap-row" }, h("span", { class: "muted" }, t("frame notch depth")), depth,
        h("span", { class: "unit" }, units.name(kind)), h("span", { class: "muted" }, t("(empty: no notch)")))) };
  });
  const commit = (box) => {
    const out = [];
    for (const [k, r] of rows.entries()) {
      const [w, o, d] = [readNumber(r.width, kind), readNumber(r.offset, kind), readNumber(r.depth, kind)];
      const bad = measureError(w) || measureError(o) || measureError(d);
      if (bad) return localError(box.closest(".field"), bad);
      if (w === null || !isFinite(w) || (o !== null && !isFinite(o)) || (d !== null && !isFinite(d))) {
        return localError(box.closest(".field"), t("Enter gap {n}'s width.", { n: k + 1 }));
      }
      out.push({ side: r.side.value, width: w, offset: o ?? 0, ...(d !== null ? { depth: d } : {}) });
    }
    clean(...rows.flatMap((r) => [r.width, r.offset, r.depth]));
    send(out);
  };
  for (const r of rows) {
    r.side.addEventListener("change", () => commit(r.side));
    onCommit(r.width, () => commit(r.width));
    onCommit(r.offset, () => commit(r.offset));
    onCommit(r.depth, () => commit(r.depth));
  }
  const sides = p.choices || ["front"];
  const add = h("button", { type: "button", class: "btn btn-small", id, onclick: () => {
    send([...gaps.map((g) => ({ side: g.side, width: g.width, offset: g.offset ?? 0, ...(g.depth != null ? { depth: g.depth } : {}) })),
      { side: sides.find((s) => !gaps.some((g) => g.side === s)) || sides[0], width: NEW_GAP_WIDTH, offset: 0 }]);
  } }, t("Add a gap"));
  return h("div", { class: "gaps" }, ...rows.map((r) => r.el), h("div", { class: "with-unit" }, add, reset));
}

// -- device IDs ---------------------------------------------------------------------------------
function slotKind(slot, meta) {
  return meta && meta.slots ? meta.slots[slot] || null : null;   // null: not a slot, or no metadata yet
}

// A slot's kind in words: "motor"; with its article, "a motor" (as scrimmage/parts/ids.py's _a() writes it)
export const kindWord = (k) => (k === "motor" ? t("motor") : k === "encoder" ? t("encoder") : k === "gyro" ? t("gyro") : k);
const withArticle = (k) => (k === "motor" ? t("a motor") : k === "encoder" ? t("an encoder") : k === "gyro" ? t("a gyro")
  : `${/^[aeiou]/i.test(k) ? "an" : "a"} ${k}`);

function motorCount(part, meta) {
  if (!part.stock || !meta) return null;
  const p = meta.params.find((x) => x.name === "count" || x.name === "motors_per_side");
  if (!p) return null;
  const v = part.params[p.name];
  return Number(v === undefined ? p.default : v);
}

function slotsOf(part, meta) {
  const names = meta && meta.slots ? Object.keys(meta.slots) : [];
  for (const k of Object.keys(part.ids || {})) if (!names.includes(k)) names.push(k);
  return names;
}

function idsSection(part, meta) {
  const n = part.name;
  const slots = slotsOf(part, meta);
  const sec = h("section", { class: "insp-section", dataset: { field: `${n}/ids` } },
    h("h3", {}, t("Device IDs")),
    h("p", { class: "hint" }, t("Short form: PWM:0, DIO:4, TalonFX:3, CANcoder:9, Pigeon2:13, NavX3:3. Use a table for other devices and extra keys. Leave empty to leave the slot unbound.")),
    h("div", { class: "field-msgs" }));
  if (!slots.length) sec.append(h("p", { class: "muted" }, meta || !store.library ? t("This part has no device slots.") : t("Loading…")));
  const count = motorCount(part, meta);
  for (const slot of slots) sec.append(slotField(part, slot, slotKind(slot, meta), count, !!meta));
  return sec;
}

function shortProblem(v, kind) {
  if (v === "") return null;
  const usb = NAVX_OTHER_RE.exec(v);
  if (usb) {
    if (kind && kind !== "gyro") return t("{device} is {what}; this is {slot} slot", { device: "NavX3", what: withArticle("gyro"), slot: withArticle(kind) });
    if (usb[1] !== undefined && Number(usb[1]) > 3) return t("SystemCore's USB ports are {first} to {last}", { first: "USB0", last: "USB3" });
    return null;
  }
  if (/^NavX3:USB\d*@/.test(v)) return t("a NavX3 on USB takes no CAN bus; leave out {suffix}", { suffix: v.slice(v.indexOf("@")) });
  const m = SHORT_RE.exec(v);
  if (!m) return t("Expected Kind:number, e.g. TalonFX:3");
  if (!SHORT[m[1]]) return t("Kind is one of {kinds} (other devices: use a table)", { kinds: Object.keys(SHORT).join(", ") });
  if (kind && SHORT[m[1]][0] !== kind) {
    return t("{device} is {what}; this is {slot} slot", { device: m[1], what: withArticle(SHORT[m[1]][0]), slot: withArticle(kind) });
  }
  if (m[3] === undefined) return null;
  if (!isCan(m[1])) return t("{device} isn't on a CAN bus: leave out {suffix}", { device: m[1], suffix: `@${m[3]}` });
  return busProblem(m[3], isPhoenix(m[1]));
}

// CAN kinds of the short form: Phoenix 6's take any bus name, REV's and the NavX3's only a CANPort.
const isCan = (kind) => !!SHORT[kind] && ID_KEYS.includes(SHORT[kind][1]);
const isPhoenix = (kind) => !!SHORT[kind] && SHORT[kind][1] === "ctre";

// What canbus.parse_bus says of the bus written after "@" (its words, so they read as the server's), or null.
function busProblem(text, phoenix) {
  const name = text.trim().toLowerCase();
  if (isPort(name)) return null;
  if (phoenix && BUS_NAME.test(name) && !/^\d+$/.test(name) && !PORT_LIKE.test(name)) return null;
  const ports = t("{s_first} to {s_last}, or {d_first} to {d_last}", { s_first: "CAN_S0", s_last: "CAN_S4", d_first: "CAN_D0", d_last: "CAN_D19" });
  const written = `"@${text.trim()}"`;
  if (!phoenix || PORT_LIKE.test(name)) return t("{bus_setting} isn't a CAN port: use {ports}", { bus_setting: written, ports });
  return t("{bus_setting} isn't a CAN bus: use {ports}, {default_setting} for Phoenix's default bus, or a CANivore's name (letters, digits, _ and -)",
    { bus_setting: written, ports, default_setting: "@default" });
}

function toTable(v) {
  if (v && typeof v === "object" && !Array.isArray(v)) return { ...v };
  if (typeof v === "string") {
    if (NAVX_OTHER_RE.test(v)) return { studica: v };
    const m = SHORT_RE.exec(v);
    if (m && SHORT[m[1]]) return { [SHORT[m[1]][1]]: ID_KEYS.includes(SHORT[m[1]][1]) ? v : Number(m[2]) };
  }
  return {};
}

function parseScalar(s) {
  const text = s.trim();
  if (text === "true") return true;
  if (text === "false") return false;
  if (text !== "" && isFinite(Number(text))) return Number(text);
  return text;
}

// The short ID of a motor table that holds only its device and the motor settings ({ ctre = "TalonFX:1",
// neutral = "brake" } -> "TalonFX:1"), else null.
const SETTINGS = ["neutral", "invert"];
function shortOf(v) {
  if (!v || typeof v !== "object" || Array.isArray(v)) return null;
  const dev = Object.keys(v).filter((k) => !SETTINGS.includes(k));
  if (dev.length !== 1) return null;
  const [k] = dev, d = v[k];
  if (ID_KEYS.includes(k) && typeof d === "string" && SHORT_RE.test(d) && SHORT[d.split(":")[0]]) return d;
  if (k === "studica" && typeof d === "string" && NAVX_OTHER_RE.test(d)) return d;
  if (k === "pwm" && Number.isInteger(d)) return `PWM:${d}`;
  return null;
}

// The motor settings a short ID keeps when it is retyped: the new ID as a table with them, or the plain ID.
function withSettings(text, old) {
  const keep = old && typeof old === "object" && !Array.isArray(old) ? SETTINGS.filter((k) => old[k] !== undefined) : [];
  if (!keep.length) return text;
  const table = toTable(text);
  if (!Object.keys(table).length) return text;
  for (const k of keep) table[k] = old[k];
  return table;
}

// The device's own neutral mode when the config says nothing: a Talon FX coasts, the others brake.
function defaultNeutral(v) {
  const d = typeof v === "string" ? v : v && typeof v === "object" ? String(v.ctre || "") : "";
  return /^TalonFX:/.test(d) ? "coast" : "brake";
}


// Brake / coast and invert for each motor of a motor slot (one, or each of a per-motor list).
function motorControls(part, slot, value) {
  const n = part.name;
  const one = (path, v, label, suffix) => {
    const set = v && typeof v === "object" && !Array.isArray(v) ? v : {};
    const def = defaultNeutral(v);
    const sel = h("select", { id: `insp-neutral-${suffix}`, dataset: { key: `motor:${path}:neutral` }, "aria-label": label ? t("{slot} {motor}: when stopped", { slot, motor: label }) : null },
      h("option", { value: "" }, def === "coast" ? t("Default (coast)") : t("Default (brake)")),
      h("option", { value: "brake" }, t("Brake (holds when stopped)")),
      h("option", { value: "coast" }, t("Coast (rolls freely)")));
    sel.value = set.neutral === "brake" || set.neutral === "coast" ? set.neutral : "";
    const inv = h("input", { type: "checkbox", id: `insp-invert-${suffix}`, checked: set.invert === true || undefined, dataset: { key: `motor:${path}:invert` },
      "aria-label": label ? t("{slot} {motor}: invert", { slot, motor: label }) : null });
    // a control replaced by a re-render (or not on the page any more) says nothing
    const send = (fields) => edit("motor", { slot: `${n}.${path}`, ...fields });
    sel.addEventListener("change", () => { if (!rerendering && sel.isConnected) send({ neutral: sel.value || null }); });
    inv.addEventListener("change", () => { if (!rerendering && inv.isConnected) send({ invert: inv.checked }); });
    return h("div", { class: "motor-set", dataset: { field: `motor/${n}.${path}` } },
      label ? h("span", { class: "muted motor-set-label" }, label) : null,
      h("label", { class: "motor-set-item", for: sel.id }, h("span", { class: "motor-set-name" }, t("When stopped")), sel),
      h("label", { class: "motor-set-item motor-set-check", for: inv.id }, inv, h("span", {}, t("Invert (turn the other way)"))),
      h("div", { class: "field-msgs" }));
  };
  const rows = Array.isArray(value)
    ? value.map((v, i) => one(`${slot}[${i}]`, v, t("motor {n}", { n: i + 1 }), `${slot}-${i}`))
    : value === undefined || value === "" ? [] : [one(slot, value, null, slot)];
  if (!rows.length) return null;
  return h("div", { class: "motor-settings" }, ...rows, h("p", { class: "hint motor-why",
    text: t("scrimmage can't read brake / coast or invert from your robot code, so set them here the way your code sets them.") }));
}

function slotField(part, slot, kind, count, known) {
  const n = part.name;
  const fid = `${n}/ids:${slot}`;
  const value = (part.ids || {})[slot];
  const short = kind === "motor" ? shortOf(value) : null;
  const natural = Array.isArray(value) ? "list" : value && typeof value === "object" && short === null ? "table" : "short";
  const mkey = `${n}/${slot}`;
  if (slotModes.get(mkey) && slotModes.get(mkey) === natural) slotModes.delete(mkey);
  const mode = slotModes.get(mkey) || natural;
  const canList = kind === "motor";

  // the part's ids as they are when the edit runs (after any queued edits), not when this row was drawn
  const sendIds = (v) => edit("ids", () => {
    const now = store.state.parts.find((p) => p.name === n);
    const ids = { ...((now || part).ids || {}) };
    if (v === undefined) delete ids[slot]; else ids[slot] = v;
    return { name: n, ids };
  });
  const setMode = (m) => { slotModes.set(mkey, m); renderInspector(store); };
  const modes = h("div", { class: "seg", role: "group", "aria-label": t("{slot} entry form", { slot }) },
    [["short", t("ID")], ["table", t("Table")], ...(canList ? [["list", t("Per motor")]] : [])].map(([m, label]) =>
      h("button", { type: "button", class: "seg-btn", "aria-pressed": String(mode === m), onclick: () => setMode(m) }, label)));

  let body;
  const id = `insp-id-${slot}`;
  if (mode === "short") {
    const text = typeof value === "string" ? value : short || "";
    const inp = markDirty(h("input", { id, value: text, placeholder: kind === "motor" ? t("e.g. TalonFX:3, SparkMax:5 or PWM:0") : kind === "encoder" ? t("e.g. CANcoder:9, SparkMaxAbs:5 or DIO:4") : t("e.g. Pigeon2:13, NavX3:3 or NavX3:USB1"), autocomplete: "off", spellcheck: "false", dataset: { key: `ids:${slot}` } }));
    const live = h("p", { class: "hint live", "aria-live": "polite" });
    const bus = busPicker(inp, slot, mkey);
    const hint = () => {
      const prob = shortProblem(inp.value.trim(), kind);
      live.textContent = prob || "";
      live.classList.toggle("live-bad", !!prob);
    };
    liveHints.set(inp, hint);
    inp.addEventListener("input", () => {
      hint();
      busOther.delete(mkey);   // typed: the box says the bus now
      bus.sync();
    });
    onCommit(inp, () => {   // the server's own message replaces the live hint
      clean(inp); live.textContent = ""; live.classList.remove("live-bad");
      const v = inp.value.trim();
      sendIds(v === "" ? undefined : withSettings(v, (store.state.parts.find((p) => p.name === n) || part).ids?.[slot]));
    });
    body = h("div", {}, h("div", { class: "id-row" }, inp, bus.el), live);
  } else if (mode === "table") {
    const rows = Object.entries(toTable(value));
    const list = h("div", { class: "kv" });
    const commit = () => {
      const table = {};
      const rowsNow = [...list.querySelectorAll(".kv-row")].map((r) => r.querySelectorAll("input"));
      const half = rowsNow.find(([k, v]) => k.value.trim() && !v.value.trim());
      if (half) return localError(list.closest(".field"), t("Give a value for {key}.", { key: half[0].value.trim() }));
      for (const [k, v] of rowsNow) {
        if (k.value.trim()) table[k.value.trim()] = parseScalar(v.value);
        clean(k, v);
      }
      sendIds(Object.keys(table).length ? table : undefined);
    };
    const addRow = (k = "", v = "", i = list.children.length) => {
      const ki = markDirty(h("input", { value: k, placeholder: t("key"), "aria-label": t("{slot} key {n}", { slot, n: i + 1 }), dataset: { key: `ids:${slot}:k${i}` } }));
      const vi = markDirty(h("input", { value: typeof v === "string" ? v : JSON.stringify(v), placeholder: t("value"), "aria-label": t("{slot} value {n}", { slot, n: i + 1 }), dataset: { key: `ids:${slot}:v${i}` } }));
      const row = h("div", { class: "kv-row" }, ki, vi,
        h("button", { type: "button", class: "btn btn-small btn-ghost", "aria-label": t("Remove {slot} key {n}", { slot, n: i + 1 }), onclick: () => { row.remove(); commit(); } }, "×"));
      list.append(row);
      return ki;
    };
    rows.forEach(([k, v], i) => addRow(k, v, i));
    if (!rows.length) addRow();
    body = h("div", {}, list,
      h("button", { type: "button", class: "btn btn-small", onclick: () => addRow().focus() }, t("Add key")),
      h("p", { class: "hint" }, t("Binding keys, e.g. {can}, {neutral}, {counts}.", { can: "can = VictorSPX[3]", neutral: "neutral = coast", counts: "counts_per_rev = 2048" })));
    body.setAttribute("id", id);
    onGroupCommit(body, commit);
  } else {   // list: one ID per motor
    const cur = Array.isArray(value) ? value : typeof value === "string" ? [value] : [];
    const len = Math.max(count || 1, cur.length);
    const inputs = [];
    const commit = () => {
      const vals = inputs.map((i) => i.value.trim());
      inputs.forEach((i) => clean(i));
      if (vals.every((v) => v === "")) return sendIds(undefined);
      if (vals.some((v) => v === "")) {
        return localError(inputs[0].closest(".field"), t("Give an ID for every motor, or leave them all empty."));
      }
      sendIds(vals.map((v) => (v.startsWith("{") ? safeJson(v) : v)));
    };
    const rows = [];
    for (let i = 0; i < len; i++) {
      const v = cur[i];
      const inp = markDirty(h("input", { id: i === 0 ? id : `${id}-${i}`, value: v === undefined ? "" : typeof v === "string" ? v : JSON.stringify(v), placeholder: t("motor {n}, e.g. TalonFX:{id}", { n: i + 1, id: 3 + i }), "aria-label": t("{slot} motor {n}", { slot, n: i + 1 }), dataset: { key: `ids:${slot}:${i}` } }));
      inputs.push(inp);
      rows.push(h("div", { class: "list-row" }, h("span", { class: "muted" }, `${i + 1}`), inp));
    }
    body = h("div", {}, rows);
    onGroupCommit(body, commit);
    body.append(h("p", { class: "hint" }, count ? tn("One ID per motor: this slot has {count} motor.", "One ID per motor: this slot has {count} motors.", count) : t("One ID per motor.")));
  }
  return h("div", { class: "field slot", dataset: { field: fid } },
    h("div", { class: "slot-head" },
      h("label", { for: id, class: "field-label" }, slot, h("span", { class: "kind", dataset: kind ? { kind } : {} }, kind ? kindWord(kind) : known ? t("not a slot of this part") : store.library ? t("unknown slot (part not in the library)") : t("unknown slot (library not loaded)"))),
      modes),
    body,
    kind === "motor" ? motorControls(part, slot, value) : null,
    h("div", { class: "field-msgs" }));
}

// The CAN bus picker beside a short-form ID box `inp`: "Any bus" (no "@"), the CANPorts (the D ports in a group) and,
// for Phoenix kinds, "Default bus" (@default) and "Other…" (a CANivore's name, typed in a box that appears). Hidden
// unless the box holds a CAN kind. A choice rewrites the box's text and commits it the box's way (its "change").
function busPicker(inp, slot, mkey) {
  const sel = h("select", { id: `insp-bus-${slot}`, class: "insp-bus-pick", "aria-label": t("{slot} CAN bus", { slot }), dataset: { key: `ids:${slot}:bus` } });
  const other = markDirty(h("input", { id: `insp-bus-other-${slot}`, class: "insp-bus-other", placeholder: t("CANivore name"),
    "aria-label": t("{slot} CANivore name", { slot }), autocomplete: "off", spellcheck: "false", dataset: { key: `ids:${slot}:canivore` } }));
  const el = h("span", { class: "insp-bus" }, sel, other);
  const typed = h("option", { value: "typed" });   // a bus the kind can't take (SparkMax:1@default): shown as typed
  let filledFor = null;   // whether the options are Phoenix's (true) or REV's (false)
  const fill = (phoenix) => {
    if (filledFor === phoenix) return;
    filledFor = phoenix;
    sel.replaceChildren(h("option", { value: "" }, t("Any bus")), ...PORTS_S.map((p) => h("option", { value: p }, p)),
      h("optgroup", { label: t("More ports") }, ...PORTS_D.map((p) => h("option", { value: p }, p))),
      ...(phoenix ? [h("option", { value: "default" }, t("Default bus")), h("option", { value: "other" }, t("Other…"))] : []));
  };
  const parsed = () => SHORT_RE.exec(inp.value.trim());
  const write = (suffix) => {
    const m = parsed();
    if (!m) return;
    inp.value = `${m[1]}:${m[2]}${suffix}`;
    inp.dataset.dirty = "1";
    inp.dispatchEvent(new Event("input"));
    inp.dispatchEvent(new Event("change"));
  };
  const sync = () => {
    const m = parsed();
    el.hidden = !(m && isCan(m[1]));
    if (el.hidden) return;
    const phoenix = isPhoenix(m[1]);
    fill(phoenix);
    const b = m[3] === undefined ? "" : m[3].trim(), low = b.toLowerCase();
    let choice = "";
    if (isPort(low)) choice = low.toUpperCase();
    else if (phoenix && low === "default") choice = "default";
    else if (phoenix && b) { choice = "other"; if (!other.dataset.dirty) other.value = b; }
    else if (b) { choice = "typed"; typed.textContent = `@${b}`; sel.append(typed); }   // the box's hint says why
    if (choice !== "typed") typed.remove();
    if (phoenix && !b && busOther.has(mkey)) choice = "other";   // chosen, its name not typed yet
    sel.value = choice;
    other.hidden = choice !== "other";
  };
  sel.addEventListener("change", () => {
    if (rerendering || !sel.isConnected) return;
    if (sel.value === "typed") return;
    if (sel.value === "other") { busOther.add(mkey); other.hidden = false; other.focus(); return; }
    busOther.delete(mkey);
    write(sel.value ? `@${sel.value}` : "");
  });
  onCommit(other, () => {
    clean(other);
    const name = other.value.trim();
    if (!name) return;
    const prob = busProblem(name, true);
    if (prob) { localError(other.closest(".field"), prob); return; }
    busOther.delete(mkey);
    write(`@${isPort(name) ? name.toUpperCase() : name}`);
  });
  sync();
  busSyncs.set(inp, sync);
  return { el, sync };
}

function safeJson(s) {
  try { return JSON.parse(s); } catch { return s; }
}
