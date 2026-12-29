// The Bench tab's fields: a key's value in the Units setting, the field rows (with vectors: number boxes with - and +)
// and the Change it panel (bench.js is the tab's store and its edits).

import { $, h, fmt, UNIT, markUnits, typedText, keptSelection } from "./app.js";
import { units } from "./units.js";
import { t } from "./i18n.js";
import { FOCUS_SHOWN, bench, SINGLE, shownIdea, parseKey, entryOf, valueOf, refuse, setKey, setKeys, leftStage,
  drawnVersion, render, emptyNote } from "./bench.js";
import { switchMode, shownHere } from "./bench_modes.js";

// -- units: a key's number in the Units setting -------------------------------------------------------------------
// By the unit fields.toml gives a key: a length is "length" (in or mm), a flight's target "field" (ft or m). Angles,
// times, rps and the rest are shown as the file writes them.
const KINDS = { m: "length", "m/s": "speed", kg: "mass", N: "force", "N/m": "spring" };
const FIELD_KEYS = ["flight.target_distance", "flight.target_height", "flight.at"];   // as fields.py's
export function kindOf(key) {
  const { section, k, def } = parseKey(key);
  if (!def || def.choices) return null;
  return def.unit === "m" && FIELD_KEYS.includes(`${section}.${k}`) ? "field" : KINDS[def.unit] || null;
}
const isNumber = (x) => typeof x === "number" && Number.isFinite(x);
const each = (v, f) => (Array.isArray(v) ? v.map((x) => (isNumber(x) ? f(x) : x)) : isNumber(v) ? f(v) : v);
// a value as the file writes it, in SI (and back: to 1 µm, or a millionth of an inch)
export const siOf = (vt, v) => each(v, (x) => (vt.inches ? units.fromKey(x, "in") : x));
export const fileOf = (vt, si) => each(si, (x) => round6(vt.inches ? units.toKey(x, "in") : x));
// a number's text in a box (no unit), and a whole value's ("1, 2, 3"), in the Units setting
const shownNumber = (vt, x) => (vt.kind ? units.shown(siOf(vt, x), vt.kind) : fmt(x));
const shownValue = (vt, v) => (vt.kind && v != null && typeof v !== "string" ? (Array.isArray(v) ? v.map((x) => shownNumber(vt, x)).join(", ") : shownNumber(vt, v)) : show(v));
export const unitOf = (vt, def) => (vt.kind ? units.name(vt.kind) : vt.inches ? "in" : def && def.unit ? UNIT[def.unit] || def.unit : "");

// What a box of a key with a kind holds, as the file writes it: "" -> null (remove); a number, or a list "1, 2, 3",
// each typed in the Units setting ("4", "4 in", "100 mm"). A part still showing `orig`'s text keeps the file's own
// number (`file`), so a list with one number changed writes the others back exactly.
function parseMeasured(text, vt, orig, file) {
  const s = text.trim();
  if (s === "") return { value: null };
  const list = /^\[/.test(s) || s.includes(",");
  let parts = s.replace(/^\[|\]$/g, "").split(",").map((x) => x.trim()).filter(Boolean);
  const spaced = parts.length === 1 ? parts[0].split(/\s+/) : [];
  if (spaced.length > 1 && spaced.every((x) => NUM_RE.test(x))) parts = spaced;   // "1 2 3", as parseTyped takes it
  const was = String(orig ?? "").split(",").map((x) => x.trim());
  const exact = Array.isArray(file) ? file : [file];
  const out = [];
  for (const [j, x] of parts.entries()) {
    if (parts.length === was.length && x === was[j] && isNumber(exact[j])) { out.push(exact[j]); continue; }
    const v = units.parse(x, vt.kind);
    if (typeof v === "object") return { error: v.error };
    out.push(fileOf(vt, v));
  }
  return { value: out.length === 1 && !list ? out[0] : out };
}

export const meters = (field) => {
  if (!field || !field.endsWith("_in")) return field;
  const m = field.slice(0, -3);
  const { def } = parseKey(m);
  return def && def.length ? m : field;
};

// An entry's values (as the file has them) with each left-out key that has a `derived` rule filled as the loader reads
// it (shaft control from target_rps or voltage, else free; plate role part; a piece's kind and shape its preset's):
// fields.py's effective, from the same rules and lookups in the fields payload (`payload`, by default the page's).
const isSet = (values, k) => values[k] != null || values[`${k}_in`] != null;
export function effectiveOf(section, values, payload = bench.fields) {
  const given = values || {};
  const out = { ...given };
  for (const [d, def] of Object.entries((payload && payload.fields) || {})) {
    if (!d.startsWith(`${section}.`) || !def.derived) continue;
    const k = d.slice(section.length + 1);
    if (given[k] != null) continue;
    for (const r of def.derived) {
      if ("lookup" in r) {
        const table = payload.lookups[r.table] || {};
        const v = given[r.lookup];
        if (v != null && Object.prototype.hasOwnProperty.call(table, v)) { out[k] = table[v]; break; }
      } else if (!("if_set" in r) || isSet(given, r.if_set)) { out[k] = r.value; break; }
    }
  }
  return out;
}

// Whether key `k` of an entry holding `values` applies, so the inspector shows it: fields.py's applies. Its
// shown_when (a table ANDs its keys, a list is any one of them) holds on the effective values, and for a key of an
// either/or form, the other form isn't the only one given (neither: the switch's default form; both: every key).
export function appliesOf(section, k, values, payload = bench.fields) {
  const def = payload.fields[`${section}.${k}`];
  if (!def) return true;
  const given = values || {};
  const eff = effectiveOf(section, given, payload);
  const holds = (key, want) => {
    if (want === "set") return isSet(eff, key);
    if (want === "unset") return !isSet(eff, key);
    const v = eff[key] === undefined ? null : eff[key];
    if (want && !Array.isArray(want)) return !(payload.choices[want.not_in] || []).includes(v);
    return want.includes(v);
  };
  const sw = def.shown_when;
  if (sw && !(Array.isArray(sw) ? sw : [sw]).some((alt) => Object.entries(alt).every(([key, want]) => holds(key, want)))) return false;
  if (def.form) {
    const sw2 = payload.forms[section][def.form.switch];
    const named = sw2.order.filter((n) => sw2.forms[n].keys.some((key) => isSet(given, key)));
    if (named.length === 1) return def.form.value === named[0];
    if (!named.length && sw2.default != null) return def.form.value === sw2.default;
  }
  return true;
}

function choiceList(kind) {
  const merged = bench.idea ? bench.idea.merged : {};
  if (kind === "shafts") return Object.keys(merged.shaft || {});
  if (kind === "outlets") return (merged.outlet || []).map((o) => o && o.name).filter(Boolean);
  return (bench.fields && bench.fields.choices[kind]) || [];
}

// A key's choices for its entry: a piece preset's kind and shape are only what the loader takes with it (a range's
// piece: rigid and its own shape; a ball: a sphere, squishy or rigid).
function choicesFor(section, name, k, kind) {
  const all = choiceList(kind);
  if (section !== "piece" || (k !== "kind" && k !== "shape")) return all;
  const preset = (entryOf(bench.idea && bench.idea.merged, section, name) || {}).preset;
  const f = bench.fields;
  if (preset == null || !f) return all;
  if ((f.choices.piece_presets || []).includes(preset)) return k === "kind" ? ["rigid"] : [f.lookups.preset_shapes[preset]].filter(Boolean);
  if (Object.prototype.hasOwnProperty.call(f.lookups.preset_kinds, preset)) return k === "shape" ? ["sphere"] : all;
  return all;
}

// What a choice's empty option says: for a key the loader works out when it is left out (fields.toml `derived`: a
// shaft's control, a piece's kind), what it works out to for this entry ("(not set: same as speed)"; how, is in its
// help); else what leaving it out means (fields.toml `unset`: "(not coupled)", "(none yet; a belt needs one)"); else
// the default it behaves as ("(not set: same as part)"); else "(not set)".
function unsetText(def, section, name, k) {
  if (def.derived) {
    const v = effectiveOf(section, entryOf(bench.idea && bench.idea.merged, section, name) || {})[k];
    if (v != null) return t("(not set: same as {value})", { value: v });
  }
  if (def.unset) return /^(no|not|none)\b/i.test(def.unset) ? `(${def.unset})` : t("(not set: {value})", { value: def.unset });
  return def.default != null ? t("(not set: same as {value})", { value: def.default }) : t("(not set)");
}

// A field's help behind a circled "?": hover or keyboard focus shows it as a popover, a click pins it (touch), a
// second click or Escape hides it. Focus a press left on the "?" doesn't hold the help open: hover alone then shows
// and hides it, as before the first click. The popover (id `id`-help) is the button's description, and the field's
// boxes point at it too (aria-describedby). It is placed beside the panel holding the field (placeHelp), so it
// covers none of the fields. Returns the wrapper holding the button and its popover.
export function helpButton(def, id) {
  const popId = `${id}-help`;
  const pop = h("span", { id: popId, role: "tooltip", class: "help-pop", hidden: true, text: def.help });
  let pinned = false, pressed = false;   // pressed: the focus came from a pointer press, not the keyboard
  const keyFocus = () => document.activeElement === btn && !pressed;
  const show = (on) => {
    pop.hidden = !on;
    btn.setAttribute("aria-expanded", String(on));
    if (on) placeHelp(btn, pop);
  };
  const btn = h("button", { type: "button", class: "help-q", "aria-describedby": popId, "aria-expanded": "false",
    "aria-label": t("What it means") }, "?");
  btn.addEventListener("mouseenter", () => show(true));
  btn.addEventListener("mouseleave", () => { if (!pinned && !keyFocus()) show(false); });
  btn.addEventListener("pointerdown", () => { pressed = true; });
  btn.addEventListener("focus", () => { if (keyFocus()) show(true); });
  btn.addEventListener("blur", () => { pinned = false; pressed = false; show(false); });
  btn.addEventListener("click", (e) => { e.preventDefault(); pinned = !pinned; show(pinned); });   // toggles, whatever has focus
  btn.addEventListener("keydown", (e) => { if (e.key === "Escape" && !pop.hidden) { e.stopPropagation(); pinned = false; show(false); } });
  return h("span", { class: "help-wrap" }, btn, pop);
}

// Where a help popover goes: to the left of the panel holding the "?" (the editor's inspector, the Change it panel),
// level with the "?" and pointing at it, as wide as its words need up to HELP_W; where the panel has no room on its
// left, under the "?" inside the panel. It stays put while shown; the panel scrolling hides it.
const HELP_W = 320, HELP_GAP = 10;
function placeHelp(btn, pop) {
  const panel = btn.closest("#bench-inspector, #bench-change, aside") || document.body;
  const pr = panel.getBoundingClientRect(), br = btn.getBoundingClientRect();
  pop.style.maxWidth = `${HELP_W}px`;
  const beside = pr.left >= HELP_W / 2 + HELP_GAP;
  pop.classList.toggle("beside", beside);
  if (beside) {
    pop.style.maxWidth = `${Math.min(HELP_W, pr.left - HELP_GAP * 2)}px`;
    pop.style.left = "";
    pop.style.right = `${window.innerWidth - pr.left + HELP_GAP}px`;
    const top = Math.max(4, Math.min(br.top + br.height / 2 - 14, window.innerHeight - pop.offsetHeight - 4));
    pop.style.top = `${top}px`;
    pop.style.setProperty("--arrow-y", `${br.top + br.height / 2 - top}px`);
  } else {
    pop.style.right = "";
    pop.style.left = `${Math.max(4, Math.min(br.left, pr.right - pop.offsetWidth - 4))}px`;
    pop.style.top = `${br.bottom + 6}px`;
    pop.style.maxWidth = `${Math.min(HELP_W, pr.width - 8)}px`;
  }
  const hide = () => { if (!pop.hidden) btn.dispatchEvent(new Event("blur")); };
  panel.addEventListener("scroll", hide, { once: true, passive: true });
}

// The messages of `key` (the file's problems and refused edits), as <p>s; a hidden key's (`hidden`: shown on the
// field that rules it out) say which key they are about.
export function messagesOf(key, hidden = false) {
  const i = shownIdea();
  const out = [];
  const say = (m) => (hidden ? t("{key} (not shown, since it doesn't apply): {message}", { key: key.split(".").pop(), message: m }) : m);
  for (const pr of (i ? i.problems : [])) if (pr.key === key) out.push(h("p", { class: `field-msg ${pr.level === "error" ? "error" : "warning"}`, text: say(pr.message) }));
  if (bench.errors.file === bench.shown) {
    for (const e of bench.errors.list) if (e.field === key) out.push(h("p", { class: "field-msg error", role: "alert", text: say(e.message) }));
  }
  return out;
}

export function included(section, name) {
  const inc = (bench.idea && bench.idea.included) || {};
  return inc[name === null ? section : `${section}.${name}`] || null;
}

// What a text box holds: "" -> null (remove), a number, a list "a, b, c", true/false, else the text.
function parseTyped(text, numeric) {
  const s = text.trim();
  if (s === "") return { value: null };
  const num = (x) => (/^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$/.test(x) ? Number(x) : NaN);
  if (numeric) {
    const parts = s.replace(/^\[|\]$/g, "").split(/[\s,]+/).filter(Boolean);
    const nums = parts.map(num);
    if (nums.some((n) => Number.isNaN(n))) return { error: t("type a number (or numbers separated by commas)") };
    return { value: parts.length === 1 && !/^\[/.test(s) ? nums[0] : nums };
  }
  if (s === "true" || s === "false") return { value: s === "true" };
  return { value: s };
}

// Chromium fires `change` on a focused, edited box when a redraw removes it: that is not the user committing (the
// text is restored into the new box, waiting for Enter or a real change), so it is ignored.
let redrawing = 0;
export const live = (box) => box.isConnected && !redrawing;
export function redraw(fn) {
  redrawing++;
  try { return fn(); } finally { redrawing--; }
}

// One edit per value a box (or list) sends: the same value again (Chromium fires `change` on a focused box a redraw
// removes; Enter then a change) isn't sent twice. An edit that wasn't saved and left the box in place (one for an
// idea that has left the stage redraws nothing), or whose send threw, lets the same value be sent again.
export async function sendOnce(el, v, send) {
  const s = JSON.stringify(v);
  if (el.dataset.sent === s) return false;
  el.dataset.sent = s;
  let ok = false;
  try {
    ok = await send();
  } finally {
    if (!ok && el.dataset.sent === s) delete el.dataset.sent;
  }
  return ok;
}

const show = (v) => (Array.isArray(v) ? v.map(fmt).join(", ") : typeof v === "boolean" ? String(v) : fmt(v));

// -- vectors (the shape editor): three number boxes, or one for an angle, each with - and + -----------------------
// a - or + step: an angle's 5 degrees; a length's 0.5 in or 10 mm, a field length's 0.5 ft or 0.1 m, a speed's
// 0.5 ft/s or 0.1 m/s (in SI, by the Units setting, whatever unit the file writes the key in)
const STEP = { degrees: 5 };
const STEP_SI = { imperial: { length: 0.0127, field: 0.1524, speed: 0.1524 }, metric: { length: 0.01, field: 0.1, speed: 0.1 } };
export const stepOf = (vt, def) => (vt.kind ? (STEP_SI[units.system] || STEP_SI.metric)[vt.kind] || null : (def && STEP[def.unit]) || null);
const AXES = ["x", "y", "z"];
const round6 = (x) => Math.round(x * 1e6) / 1e6;
const isNum = (x) => typeof x === "number" && Number.isFinite(x);
const vec3 = (v) => Array.isArray(v) && v.length === 3 && v.every(isNum);
const NUM_RE = /^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$/;

// Whether `key` is drawn as number boxes with - and +: a point or size ([x, y, z]), any three numbers, an angle, or a
// length (a radius, diameter, width, travel...: 0.5 in or 10 mm a step).
function isVector(key) {
  const { section, k, def } = parseKey(key);
  if (!def || def.choices) return false;
  const { value } = valueOf(key);
  const v = value !== undefined ? value : def.default;
  if (Array.isArray(v)) return vec3(v);
  if (v === undefined || v === null) return ["center", "a", "b"].includes(k) || (k === "size" && section !== "piece");
  return isNum(v) && (def.unit === "degrees" || def.unit === "m");
}

// What a vector field holds and how a new value is written: {value, base (what - and + start from), n, inches, kind,
// write(v) -> [[key, value], ...]}, each as the file writes it. A key with `virtual` (a bar's center) that isn't given
// while its two `moves` keys are (the bar's ends) is their middle (`ends`), and moving it moves both.
function vectorOf(key) {
  const { section, name, k, def } = parseKey(key);
  const { value, inches, kind } = valueOf(key);
  if (def && def.virtual && value === undefined) {
    const [ak, bk] = def.virtual.moves.map((m) => dotted(section, name, m));
    const a = valueOf(ak), b = valueOf(bk);
    if (vec3(a.value) && vec3(b.value) && a.inches === b.inches) {
      const mid = a.value.map((x, j) => round6((x + b.value[j]) / 2));
      return { value: mid, base: mid, n: 3, inches: a.inches, kind, ends: true, label: def.virtual.label, help: def.virtual.help, write: (v) => {
        const pairs = [[ak, a.value.map((x, j) => round6(x + v[j] - mid[j]))], [bk, b.value.map((x, j) => round6(x + v[j] - mid[j]))]];
        pairs.value = v;
        return pairs;
      } };
    }
  }
  const dv = def ? def.default : undefined;
  const n = isNum(value ?? dv) || (value == null && dv == null && def && def.unit === "degrees" && !["center", "a", "b", "size"].includes(k)) ? 1 : 3;
  return { value, base: value ?? dv ?? null, n, inches, kind, write: (v) => [[key, v]] };
}

// What - and + step from: the value a refused edit left in the box (bench.typed, when it is numbers of the right
// shape: typedBase), else the file's (or the default's); a bar's middle, its ends' middle. One number for an angle
// or length.
function typedBase(key, vt) {
  const typed = bench.typed.get(key);
  if (vt.n === 1) { const x = Array.isArray(typed) ? typed[0] : typed; return isNum(x) ? x : null; }
  return Array.isArray(typed) && typed.length === 3 && typed.every(isNum) ? typed : null;
}
function shownBase(key, vt) {
  const typed = typedBase(key, vt);
  if (typed != null) return typed;
  if (vt.base == null) return null;
  return vt.n === 1 ? (Array.isArray(vt.base) ? vt.base[0] : vt.base) : vt.base;
}

// Whether one number (as the file writes it) is inside the key's limit (fields.toml `limit`, as the parser checks):
// "positive" is more than 0, "nonneg" 0 or more; the rest are open (an angle, a point).
export function within(def, vt, x) {
  const lim = def && def.limit;
  if (!isNum(x)) return false;
  return lim === "positive" ? x > 0 : lim === "nonneg" ? x >= 0 : true;
}

// One number (as the file writes it) a step of `step` (SI for a key with a kind) up or down, or null if not to send:
// a step from inside the key's limit that would leave it; a step from outside it (a refused -10 mm) away from it.
// From outside toward it, the first step that is inside (from -10 mm, + is 10 mm: 0 isn't a size).
function stepped(def, vt, x0, sign, step) {
  const add = (x, k) => (vt.kind ? fileOf(vt, siOf(vt, x) + k * sign * step) : round6(x + k * sign * step));
  const x = add(x0, 1);
  if (within(def, vt, x)) return x;
  if (within(def, vt, x0) || sign < 0) return null;   // limits are floors: only + goes toward them
  for (let k = 2; k < 1e5; k++) { const y = add(x0, k); if (within(def, vt, y)) return y; }
  return null;
}

// -- velocity: three components, or a speed and two angles (fields.toml `vector = "velocity"`) ----------------------
// The file always holds [x, y, z] in m/s; which way the boxes show it is the page's own, per field in sessionStorage
// (X, Y, Z by default). up is degrees above level (-90..90), left degrees left of +x (-180..180).
// A direction with no unit (`vector = "direction"`: an axis, spring_axis, zero_dir) is shown the same two ways, its
// angles the velocity's up and left with no speed; typed angles write a unit vector, to 1e-6 as the turn rings write
// a direction (bench_handles.js tidy). [0, 0, 0] has no angles: it shows as x, y, z whatever the switch says.
const DEG = 180 / Math.PI;
const milli = (x) => { const r = Math.round(x * 1000) / 1000; return r === 0 ? 0 : r; };   // to 0.001, never -0
const noTiny = (x) => (Math.abs(x) < 1e-9 ? 0 : x);
export function toAngles([x, y, z]) {
  const speed = Math.hypot(x, y, z);
  if (!(speed > 0)) return { speed: 0, up: 0, left: 0 };
  const left = noTiny(Math.atan2(y, x) * DEG);
  return { speed, up: noTiny(Math.atan2(z, Math.hypot(x, y)) * DEG), left: left <= -180 ? 180 : left };
}
export function fromAngles({ speed, up, left }) {
  const u = up / DEG, l = left / DEG;
  return [milli(speed * Math.cos(u) * Math.cos(l)), milli(speed * Math.cos(u) * Math.sin(l)), milli(speed * Math.sin(u))];
}
// the unit vector of a direction's up and left, each component to 1e-6 (half away from 0), never -0
const micro = (x) => { const r = (Math.sign(x) * Math.round(Math.abs(x) * 1e6)) / 1e6; return r === 0 ? 0 : r; };
export function unitFromAngles({ up, left }) {
  const u = up / DEG, l = left / DEG;
  return [micro(Math.cos(u) * Math.cos(l)), micro(Math.cos(u) * Math.sin(l)), micro(Math.sin(u))];
}
// What a field's angles stand for: "velocity" (a speed and a direction), "direction" (a direction only), or null
// (three numbers only: a point, a size, a turn, a bar's middle).
function vectorKind(def, vt) {
  return def && (def.vector === "velocity" || def.vector === "direction") && vt.n === 3 && !vt.ends ? def.vector : null;
}
const vmodeKey = (key) => { const { section, k } = parseKey(key); return `bench-vmode:${section}.${k}`; };
function vmodeOf(key) {
  try { return sessionStorage.getItem(vmodeKey(key)) === "angles" ? "angles" : "xyz"; } catch { return "xyz"; }
}
function setVmode(key, mode) {
  try { sessionStorage.setItem(vmodeKey(key), mode); } catch { /* storage off: this drawing only */ }
}
// the angles shown last per idea and field: a speed of 0 has no direction, so it keeps them (else 0 and 0)
const lastDir = new Map();
const dirKey = (key) => `${bench.shown}\n${key}`;
function anglesOf(key, v) {
  const a = toAngles(v);
  if (a.speed > 0) { lastDir.set(dirKey(key), { up: a.up, left: a.left }); return a; }
  return { speed: 0, ...(lastDir.get(dirKey(key)) || { up: 0, left: 0 }) };
}
// The vector a velocity field shows: a refused value still in its boxes (three numbers), else the file's or the default
function shownVector(key, vt) {
  const typed = typedBase(key, vt);
  return typed || (vec3(vt.base) ? vt.base : [0, 0, 0]);
}
// a speed with two decimals in the Units setting (the read-outs), never "-0.00"
const speed2 = (si) => { const s = units.toDisplay(si, "speed").toFixed(2); return /^-0\.0+$/.test(s) ? s.slice(1) : s; };
function velocityReadout(key, vt, mode) {
  const v = shownVector(key, vt), unit = units.name("speed");
  if (vectorKind(parseKey(key).def, vt) === "direction") {
    const a = toAngles(v), deg = (x) => units.number(x, 1);
    return h("p", { class: "hint vec-readout", text: mode === "angles"
      ? t("x {x}, y {y}, z {z}", { x: units.number(v[0], 3), y: units.number(v[1], 3), z: units.number(v[2], 3) })
      : t("up {up}°, left {left}°", { up: deg(a.up), left: deg(a.left) }) });
  }
  anglesOf(key, v);   // a non-zero vector drawn in either mode is the direction a later speed of 0 keeps
  const text = mode === "angles"
    ? t("x {x}, y {y}, z {z} {unit}", { x: speed2(v[0]), y: speed2(v[1]), z: speed2(v[2]), unit })
    : t("speed {value} {unit}", { value: speed2(Math.hypot(...v)), unit });
  return h("p", { class: "hint vec-readout", text });
}
// A refused value of `key` (its text in the boxes and its message) goes when the boxes are drawn the other way: the
// new boxes show the file's value, which the message isn't about.
function dropRefusal(key) {
  bench.typed.delete(key);
  bench.typedAt.delete(key);
  if (bench.errors.list.some((e) => e.field === key)) {
    const list = bench.errors.list.filter((e) => e.field !== key);
    bench.errors = list.length ? { ...bench.errors, list } : { file: null, list: [] };
  }
}
// The two-part switch at the right end of the label row; it only redraws (nothing is written).
// A direction of [0, 0, 0] (`noAngles`) has its Angles button off: it has no angles to show.
function vmodeSwitch(key, id, mode, k, { direction = false, noAngles = false } = {}) {
  const b = (m, label, off = false) => h("button", { type: "button", id: `${id}-vmode-${m}`, class: "seg-btn", "aria-pressed": String(mode === m),
    dataset: { vmode: m, key: `${key}#vmode-${m}`, file: bench.shown }, disabled: off,
    title: off ? t("[0, 0, 0] points no way, so it has no angles") : null,
    onclick: () => { if (vmodeOf(key) !== m) { setVmode(key, m); dropRefusal(key); render(); } } }, label);
  return h("span", { class: "seg vmode", role: "group", "aria-label": t("show {what} as", { what: k }) },
    b("xyz", t("X, Y, Z")), direction ? b("angles", t("Angles"), noAngles) : b("angles", t("Speed + angles")));
}

// The texts a refused speed-and-angles edit left in its boxes ({angles: [3 texts], origs: [what each showed]}), or null
function typedAngles(key) {
  const ty = bench.typed.has(key) ? bench.typed.get(key) : undefined;
  return ty && typeof ty === "object" && !Array.isArray(ty) && Array.isArray(ty.angles) && Array.isArray(ty.origs) ? ty : null;
}

// A velocity as a speed, up and left, each with - and +: a change to one keeps the others (the speed keeps the
// direction, an angle the speed), worked out from the vector as it is when the edit's turn comes. A direction
// (`direction`) has up and left only, and an edit writes the unit vector they make.
function angleBoxes(key, id, disabled, vt, def, k, direction = false) {
  const typed = typedAngles(key);
  const a = anglesOf(key, shownVector(key, vt));
  const speedStep = stepOf(vt, def);   // SI
  const unit = unitOf(vt, def);
  const PARTS = [
    ...(direction ? [] : [{ name: "speed", label: t("speed"), min: 0, max: Infinity, step: speedStep,
      text: (x) => shownNumber(vt, x), stepText: speedStep ? `${units.number(units.toDisplay(speedStep, "speed"), 4)} ${unit}` : "" }]),
    { name: "up", label: t("up"), min: -90, max: 90, step: STEP.degrees, text: (x) => units.number(x, 1), stepText: `${STEP.degrees} °`,
      title: t("degrees above level") },
    { name: "left", label: t("left"), min: -180, max: 180, step: STEP.degrees, text: (x) => units.number(x, 1), stepText: `${STEP.degrees} °`,
      title: t("degrees left of +x") },
  ];
  const boxes = [];
  const row = h("div", { class: "vec vec-angles" });
  const inside = (p, x) => x >= p.min && x <= p.max;
  // a typed text as a number (a speed in the Units setting, as SI), whatever its range: {value} or {error}
  const parsePart = (p, x) => {
    if (p.name === "speed") { const r = units.parse(x, "speed"); return typeof r === "object" ? { error: r.error } : { value: r }; }
    return NUM_RE.test(x) ? { value: Number(x) } : { error: t("type a number in each box") };
  };
  // - and + start from what the box shows: an angle to 0.1 degree, a speed exactly, or a refused number still in the
  // box. Inside the range a step stops at its end (null when already there); from outside, a step toward the range
  // goes to its nearest end, and one away from it isn't sent (null), as the other fields' steps.
  const stepPart = (p, from, sign) => {
    const x = round6(from + sign * p.step);
    if (inside(p, x)) return x;
    if (inside(p, from)) { const end = sign > 0 ? p.max : p.min; return from === end || !isNum(end) ? null : end; }
    if (from > p.max) return sign < 0 ? p.max : null;
    return sign > 0 ? p.min : null;
  };
  const shownPart = (p, x) => (p.name === "speed" ? x : Number(units.number(x, 1)));
  // the parts a refused text left in the boxes changed (typed, not what was shown) and that can be sent (numbers inside
  // their range: a refused up of 100 or speed of -1 is never carried into the file): {name: value}
  const typedChange = (ty) => {
    const out = {};
    if (!ty) return out;
    for (const [j, p] of PARTS.entries()) {
      const x = ty.angles[j];
      if (x === "" || x === ty.origs[j]) continue;
      const r = parsePart(p, x);
      if (r.error === undefined && inside(p, r.value)) out[p.name] = r.value;
    }
    return out;
  };
  // one edit: `change(now2)` -> {name: value} (null: nothing to send), applied to the angles of the vector as it is at
  // the edit's turn
  let unchanged = false;
  const send = (change, version, file) => setKeys(() => {
    const now2 = vectorOf(key);
    const c = change(now2);
    if (!c) return [];
    const next = { ...anglesOf(key, shownVector(key, now2)), ...c };
    lastDir.set(dirKey(key), { up: next.up, left: next.left });
    const v = direction ? unitFromAngles(next) : fromAngles(next);
    // the file's vector unchanged (an angle turned at speed 0): only the direction shown changes, nothing is written
    if (vec3(now2.value) && typedBase(key, now2) == null && v.every((x, j) => x === now2.value[j])) { unchanged = true; return []; }
    return now2.write(v);
  }, version, file, key).then((ok) => { if (unchanged) { unchanged = false; render(); } return ok; });
  const commit = () => {
    if (boxes.some((b) => !live(b))) return;
    const texts = boxes.map((b) => b.value.trim());
    if (texts.every((x) => x === "")) {   // all emptied: the key goes, as the X, Y, Z boxes do it
      sendOnce(row, null, () => setKeys([[key, null]], Math.min(...boxes.map((b) => Number(b.dataset.typedAt || b.dataset.version))), boxes[0].dataset.file, key));
      return;
    }
    const change = {};
    let error = null;
    for (const [j, p] of PARTS.entries()) {
      const x = texts[j];
      if (x === "") { error = error || t("type a number in each box"); continue; }
      if (x === boxes[j].dataset.orig) continue;   // unchanged: as the vector has it at the edit's turn
      const r = parsePart(p, x);
      if (r.error !== undefined) error = error || r.error;
      else if (!inside(p, r.value)) {
        error = error || (p.name === "speed" ? t("a speed can't be less than 0")
          : t("{what} goes from {min} to {max} degrees", { what: p.label, min: p.min, max: p.max }));
      } else change[p.name] = r.value;
    }
    if (error) {
      refuse(bench.shown, [{ field: key, message: error }]);
      // the texts, and what each box showed before (so a box left as it was still reads as unchanged)
      bench.typed.set(key, { angles: texts, origs: boxes.map((b) => b.dataset.orig) });
      bench.typedAt.set(key, Math.min(...boxes.map((b) => Number(b.dataset.typedAt || b.dataset.version))));
      render();
      return;
    }
    if (!Object.keys(change).length) return;
    sendOnce(row, texts, () => {
      const version = Math.min(...boxes.map((b) => Number(b.dataset.typedAt || b.dataset.version)));
      for (const b of boxes) b.dataset.orig = b.value;
      return send(() => change, version, boxes[0].dataset.file);
    });
  };
  // where a part's - and + start: a refused number in its box, else what the box shows
  const fromOf = (p, ty, angles) => {
    const j = PARTS.indexOf(p);
    if (ty && ty.angles[j] !== "" && ty.angles[j] !== ty.origs[j]) {
      const r = parsePart(p, ty.angles[j]);
      if (r.error === undefined) return r.value;
    }
    return shownPart(p, angles[p.name]);
  };
  // a step from refused texts keeps the others typed (those that can be sent), and is sent at the version they were
  // refused at, so an outside change since is refused as stale, not overwritten
  let at = null;
  const nudge = (p, sign) => send((now2) => {
    const ty = typedAngles(key);
    const tied = ty || typedBase(key, now2) != null;
    at = tied && bench.typedAt.has(key) ? bench.typedAt.get(key) : null;
    const x = stepPart(p, fromOf(p, ty, anglesOf(key, shownVector(key, now2))), sign);
    return x == null ? null : { ...typedChange(ty), [p.name]: x };
  }, () => at, bench.shown);
  for (const [j, p] of PARTS.entries()) {
    const text = typed ? String(typed.angles[j] ?? "") : p.text(a[p.name]);
    const what = `${k} ${p.label}`;
    const box = h("input", { id: `${id}-${j}`, type: "text", class: "bench-vnum", inputmode: p.name === "speed" ? null : "decimal",
      autocomplete: "off", spellcheck: "false", disabled, dataset: { key: `${key}#${p.name}` }, "aria-label": what, title: p.title || null });
    box.value = text;
    box.dataset.orig = typed ? String(typed.origs[j] ?? "") : text;
    if (p.name === "speed") markUnits(box, vt.kind);
    box.dataset.file = bench.shown;
    box.dataset.version = String(drawnVersion());
    if (bench.typedAt.has(key)) box.dataset.typedAt = String(bench.typedAt.get(key));
    box.addEventListener("input", () => { if (!box.dataset.typedAt) box.dataset.typedAt = box.dataset.version; });
    box.addEventListener("change", () => { if (live(box)) commit(); });
    box.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); commit(); } });
    boxes.push(box);
    const from = fromOf(p, typed, a);
    const btn = (sign) => h("button", { type: "button", class: "nudge", dataset: { step: sign > 0 ? "+" : "-", axis: String(j) },
      disabled: disabled || !p.step || stepPart(p, from, sign) == null, title: `${sign > 0 ? "+" : "−"}${p.stepText}`,
      "aria-label": sign > 0 ? t("{what} plus {step}", { what, step: p.stepText }) : t("{what} minus {step}", { what, step: p.stepText }),
      onclick: () => nudge(p, sign) }, sign > 0 ? "+" : "−");
    row.append(h("div", { class: "vec-cell" }, h("span", { class: "vec-axis", text: p.label }),
      h("div", { class: "nudge-group" }, p.step ? btn(-1) : null, box, p.step ? btn(1) : null)));
  }
  return { control: row, unitText: direction ? "°" : `${unit}, °`, label: null, firstId: `${id}-0`,
    readout: velocityReadout(key, vt, "angles"), modeSwitch: vmodeSwitch(key, id, "angles", k, { direction }) };
}

function vectorBoxes(key, id, disabled) {
  const { def } = parseKey(key);
  const vt = vectorOf(key);
  const kind = vectorKind(def, vt), velocity = !!kind, direction = kind === "direction";
  // a direction of [0, 0, 0] (as the file has it, or refused in its boxes) has no angles: its components show
  const noAngles = direction && !(Math.hypot(...shownVector(key, vt)) > 0);
  if (velocity && !noAngles && vmodeOf(key) === "angles") return angleBoxes(key, id, disabled, vt, def, vt.label || parseKey(key).k, direction);
  const k = vt.label || parseKey(key).k;   // what the boxes are called: a virtual middle by its own label
  const step = stepOf(vt, def);   // SI for a key with a kind
  const typedRaw = bench.typed.has(key) ? bench.typed.get(key) : undefined;
  // (a speed and angles' refused text isn't three components: the file's value shows here)
  const typed = typedRaw && typeof typedRaw === "object" && !Array.isArray(typedRaw) ? undefined : typedRaw;
  const cur = typed !== undefined ? typed : vt.value;
  const pick = (v, j) => (vt.n === 1 ? (Array.isArray(v) ? v[0] : v) : Array.isArray(v) ? v[j] : undefined);
  const comp = (j) => pick(cur, j);
  const fileComp = (j) => pick(vt.value, j);   // the file's own number (a refused text in another box aside)
  // what a box shows for the file's number: a box still showing it (left as it was, after a refusal too) keeps it
  const fileText = (j) => { const c = fileComp(j); return isNum(c) ? shownNumber(vt, c) : null; };
  const baseOf = (j) => (vt.base == null ? null : vt.n === 1 ? vt.base : vt.base[j]);
  const boxes = [];
  const row = h("div", { class: vt.n === 1 ? "vec vec-1" : "vec" });
  const commit = () => {
    if (boxes.some((b) => !live(b))) return;
    const texts = boxes.map((b) => b.value.trim());
    let v;
    if (texts.every((x) => x === "")) {
      if (vt.ends) return;
      v = null;
    } else {
      // a box still showing the file's number keeps it exactly; another is typed in the Units setting (with a kind)
      const read = (x, j) => {
        if (x === "") return baseOf(j);
        if (!vt.kind) return NUM_RE.test(x) ? Number(x) : NaN;
        if (x === fileText(j)) return fileComp(j);
        const v = units.parse(x, vt.kind);
        return typeof v === "object" ? v : fileOf(vt, v);
      };
      const vals = texts.map(read);
      const bad = vals.find((x) => x && typeof x === "object");
      if (bad || vals.some((x) => !isNum(x))) {
        const message = bad ? bad.error : vt.n === 1 ? t("type a number") : t("type a number in each box");
        refuse(bench.shown, [{ field: key, message }]);
        bench.typed.set(key, vt.n === 1 ? texts[0] : texts);
        bench.typedAt.set(key, Math.min(...boxes.map((b) => Number(b.dataset.typedAt || b.dataset.version))));
        render();
        return;
      }
      v = vt.n === 1 ? vals[0] : vals;
    }
    sendOnce(row, v, () => {
      const version = Math.min(...boxes.map((b) => Number(b.dataset.typedAt || b.dataset.version)));
      const pairs = v === null ? [[key, null]] : vt.write(v);
      for (const b of boxes) b.dataset.orig = b.value;   // sent: the redraw shows the saved value, as fieldRow's
      return setKeys(pairs, version, boxes[0].dataset.file, key);
    });
  };
  // - and +: the step is added to what the box shows when the edit's turn comes, so quick clicks all count: the
  // file's value, or a refused value still in the box (the size 0 typed, a +5 refused), so - after a refused + goes
  // back to the file's value and + after a refused 0 makes it 10 mm, saving it and clearing the refusal. A step from
  // a refused value is sent at the version it was refused at, so an outside change since is refused as stale, not
  // overwritten. A step that would leave the key's limit isn't sent (its button is off); one from outside it toward
  // it goes on to the first allowed step.
  let at = null;
  const nudge = (j, sign) => setKeys(() => {
    const now2 = vectorOf(key);
    const from = shownBase(key, now2);
    at = typedBase(key, now2) != null && bench.typedAt.has(key) ? bench.typedAt.get(key) : null;
    if (from == null) return [];
    const x0 = now2.n === 1 ? from : from[j];
    const x = stepped(def, now2, x0, sign, step);
    if (x == null) return [];
    const v = now2.n === 1 ? x : from.map((y, m) => (m === j ? x : y));
    return now2.write(v);
  }, () => at, bench.shown, key);
  const unit = unitOf(vt, def);
  const stepText = !step ? "" : vt.kind ? `${units.number(units.toDisplay(step, vt.kind), 4)} ${unit}` : `${fmt(step)} ${def.unit === "degrees" ? "°" : unit}`;
  for (let j = 0; j < vt.n; j++) {
    const c = comp(j);
    const text = c == null ? "" : typeof c === "string" ? c : shownNumber(vt, c);
    const box = h("input", { id: `${id}-${j}`, type: "text", class: "bench-vnum", inputmode: vt.kind ? null : "decimal", autocomplete: "off",
      spellcheck: "false", disabled, dataset: { key: `${key}#${j}` }, "aria-label": vt.n === 1 ? k : `${k} ${AXES[j]}`,
      placeholder: baseOf(j) != null && vt.value === undefined ? shownNumber(vt, baseOf(j)) : "" });
    box.value = text;
    box.dataset.orig = text;
    markUnits(box, vt.kind);
    box.dataset.file = bench.shown;
    box.dataset.version = String(drawnVersion());
    if (bench.typedAt.has(key)) box.dataset.typedAt = String(bench.typedAt.get(key));
    box.addEventListener("input", () => { if (!box.dataset.typedAt) box.dataset.typedAt = box.dataset.version; });
    box.addEventListener("change", () => { if (live(box)) commit(); });
    box.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); commit(); } });
    boxes.push(box);
    const can = !!step && !disabled && vt.base != null;
    // - is off where a step down would leave the key's limit (a size can't reach 0)
    const shown = shownBase(key, vt);
    const sx = shown == null ? null : vt.n === 1 ? shown : shown[j];
    const down = sx != null && stepped(def, vt, sx, -1, step) != null;
    const btn = (sign) => h("button", { type: "button", class: "nudge", dataset: { step: sign > 0 ? "+" : "-", axis: String(j) },
      disabled: !can || (sign < 0 && !down), title: `${sign > 0 ? "+" : "−"}${stepText}`,
      "aria-label": sign > 0 ? t("{what} plus {step}", { what: vt.n === 1 ? k : `${k} ${AXES[j]}`, step: stepText })
        : t("{what} minus {step}", { what: vt.n === 1 ? k : `${k} ${AXES[j]}`, step: stepText }),
      onclick: () => nudge(j, sign) }, sign > 0 ? "+" : "−");
    row.append(h("div", { class: "vec-cell" },
      vt.n === 1 ? null : h("span", { class: "vec-axis", text: AXES[j] }),
      h("div", { class: "nudge-group" }, step ? btn(-1) : null, box, step ? btn(1) : null)));
  }
  return { control: row, unitText: unit, label: vt.label || null, help: vt.ends ? vt.help : null, firstId: `${id}-0`,
    readout: velocity && !noAngles ? velocityReadout(key, vt, "xyz") : null,
    modeSwitch: velocity ? vmodeSwitch(key, id, "xyz", k, { direction, noAngles }) : null };
}

// One field: label, help (behind a "?"), the box (a list for choices, a number box with its unit, a text box; with
// `vectors`, number boxes with - and + for points, sizes and angles), its messages, and those of the hidden keys it
// rules out (`routed`). `prefix` keeps ids unique per panel. A choice other keys depend on (fields.toml `when`) is a
// mode switch: one edit that also adds and removes those keys (bench_modes.js).
export function fieldRow(key, { focus = false, prefix = null, vectors = false, routed = [] } = {}) {
  const { section, name, k, def } = parseKey(key);
  const i = shownIdea();
  const vt = valueOf(key);
  const { value } = vt;
  const inc = included(section, name);
  const disabled = !!(i && i.read_only_reason) || !!inc;
  const id = `bench-${prefix || (focus ? "f" : "a")}-${key.replace(/[^A-Za-z0-9_-]/g, "-")}`;
  let unitText = unitOf(vt, def);
  const typed = bench.typed.has(key) ? bench.typed.get(key) : undefined;
  let box, vec = null;
  const commit = (v) => sendOnce(box, v, () => {
    box.dataset.orig = box.value;   // sent: the redraw shows the saved value ("12 cm" reads back "120"), not this text
    return setKey(key, v, Number(box.dataset.typedAt || box.dataset.version), box.dataset.file);
  });
  const stamp = () => {   // which idea and version this box shows, and the version typing began at
    box.dataset.file = bench.shown;
    box.dataset.version = String(drawnVersion());
    if (bench.typedAt.has(key)) box.dataset.typedAt = String(bench.typedAt.get(key));
    box.addEventListener("input", () => { if (!box.dataset.typedAt) box.dataset.typedAt = box.dataset.version; });
  };
  if (vectors && isVector(key)) {
    vec = vectorBoxes(key, id, disabled);
    unitText = vec.unitText;
  } else if (def && def.choices) {
    const opts = choicesFor(section, name, k, def.choices);
    const cur = typed !== undefined ? typed : value;
    box = h("select", { id, dataset: { key }, disabled },
      h("option", { value: "" }, unsetText(def, section, name, k)),
      ...opts.map((o) => h("option", { value: o }, o)),
      cur != null && !opts.includes(cur) ? h("option", { value: cur }, cur) : null);
    box.value = cur == null ? "" : String(cur);
    box.addEventListener("change", () => {
      if (!live(box)) return;
      const v = box.value === "" ? null : box.value;
      if (!def.when) { commit(v); return; }
      sendOnce(box, v, () => switchMode(section, name, k, v, Number(box.dataset.typedAt || box.dataset.version), box.dataset.file));
    });
  } else if (typeof (value ?? def?.default) === "boolean") {
    box = h("select", { id, dataset: { key }, disabled },
      h("option", { value: "" }, t("(not set)")), h("option", { value: "true" }, t("yes")), h("option", { value: "false" }, t("no")));
    const cur = typed !== undefined ? typed : value;
    box.value = cur == null ? "" : String(cur);
    box.addEventListener("change", () => { if (live(box)) commit(box.value === "" ? null : box.value === "true"); });
  } else {
    const numeric = !!(def && def.unit) || typeof value === "number" || (Array.isArray(value) && value.every((x) => typeof x === "number"));
    const text = typed !== undefined ? (typeof typed === "string" ? typed : shownValue(vt, typed)) : value == null ? "" : shownValue(vt, value);
    const dflt = def && def.default != null ? shownValue({ kind: vt.kind, inches: false }, def.default) : "";   // in meters
    box = h("input", { id, type: "text", dataset: { key }, disabled, autocomplete: "off", spellcheck: "false",
      inputmode: numeric && !Array.isArray(value) && !vt.kind ? "decimal" : null,
      placeholder: dflt ? t("{value} if left out", { value: dflt }) : "", class: numeric ? "bench-num" : "bench-text" });
    box.value = text;
    box.dataset.orig = text;
    markUnits(box, vt.kind);
    const go = () => {
      // a key with a kind is typed in the Units setting and written as the file writes it (U3)
      const r = vt.kind ? parseMeasured(box.value, vt, typed === undefined ? text : null, value) : parseTyped(box.value, numeric);
      if (r.error) {
        refuse(bench.shown, [{ field: key, message: r.error }]);
        bench.typed.set(key, box.value);
        bench.typedAt.set(key, Number(box.dataset.typedAt || box.dataset.version));
        renderChange();
        return;
      }
      commit(r.value);
    };
    box.addEventListener("change", () => { if (live(box)) go(); });
    box.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); go(); } });
  }
  if (!vec) stamp();
  const what = vec && vec.label ? vec.label : k;   // a virtual middle by its own label, not the key it stands in for
  const label = name === null ? `${section}: ${what}` : `${section} ${name}: ${what}`;
  const msgs = [...messagesOf(key), ...routed.flatMap((r) => messagesOf(r, true))];
  // a virtual middle's help is its own (fields.toml `virtual`), not the key's it stands in for
  const helpText = vec && vec.help ? vec.help : def && def.help;
  const help = helpText ? helpButton({ ...def, help: helpText }, id) : null;
  if (help) for (const b of vec ? vec.control.querySelectorAll("input") : [box]) b.setAttribute("aria-describedby", `${id}-help`);
  return h("div", { class: `bench-field${msgs.length ? " has-msg" : ""}${vec ? " bench-vec" : ""}`, dataset: { field: key } },
    h("div", { class: "bench-label-row" },
      h("label", { for: vec ? vec.firstId : id, class: "bench-label" }, label, vec && unitText ? h("span", { class: "unit", text: ` (${unitText})` }) : null),
      help, vec && vec.modeSwitch ? vec.modeSwitch : null),
    vec ? vec.control : h("div", { class: "with-unit" }, box, unitText ? h("span", { class: "unit", text: unitText }) : null),
    vec && vec.readout ? vec.readout : null,
    inc ? h("p", { class: "hint", text: t("comes from {file}; change it there", { file: inc }) }) : null,
    ...msgs);
}

// Every entry of the idea, each with every key its section has (bench.name editable; other names via rename).
export function entries() {
  const merged = (bench.idea && bench.idea.merged) || {};
  const out = [];
  const sections = bench.fields ? [...new Set(Object.keys(bench.fields.fields).map((d) => d.split(".")[0]))] : [];
  for (const section of sections) {
    if (SINGLE.includes(section)) {
      if (section === "bench" || entryOf(merged, section, null)) out.push({ section, name: null });
    } else if (section === "shaft") {
      for (const n of Object.keys(merged.shaft || {})) out.push({ section, name: n });
    } else {
      for (const e of Array.isArray(merged[section]) ? merged[section] : []) if (e && typeof e.name === "string") out.push({ section, name: e.name });
    }
  }
  return out;
}
export const keysOf = (section) => Object.keys(bench.fields.fields).filter((d) => d.startsWith(`${section}.`)).map((d) => d.slice(section.length + 1));
export const dotted = (section, name, k) => (name === null ? `${section}.${k}` : `${section}.${name}.${k}`);

export function renderChange() {
  redraw(drawChange);
}

// What is being typed in a field panel (`root`, a selector), and the caret, so a redraw can put it back. After a
// Units change, a length, weight or speed half typed is converted to the new units (typedText).
export function keepTyping(root) {
  const act = document.activeElement;
  if (!(act && act.closest && act.closest(root) && act.dataset.key)) return null;
  return { id: act.id, key: act.dataset.key, file: act.dataset.file, typedAt: act.dataset.typedAt, value: typedText(act),
    dirty: act.tagName === "INPUT" && act.value !== act.dataset.orig,
    sel: { text: act.value, start: act.selectionStart, end: act.selectionEnd, dir: act.selectionDirection } };
}

export function restoreTyping(keep, root) {
  if (!keep) return;
  if (keep.file !== bench.shown) {
    // the stage moved to another idea while something was half typed: never write it into the other idea
    if (keep.dirty) leftStage(keep.file, keep.key.split("#")[0]);
    return;
  }
  const el = document.getElementById(keep.id);
  if (!el || !el.closest(root) || el.dataset.key !== keep.key) return;
  if (keep.dirty && el.tagName === "INPUT") {
    // the text typed so far stays, still tied to the version typing began at: if the idea changed since,
    // committing it is refused as stale and says so
    el.value = keep.value;
    el.dataset.typedAt = keep.typedAt || el.dataset.version;
  }
  el.focus();
  // where it was while the text is the same; else all of the new text if all was selected, or the caret at its end
  try { if (el.tagName === "INPUT" && keep.sel.start !== null) el.setSelectionRange(...keptSelection(keep.sel, el.value)); } catch { /* not a text box */ }
}

function drawChange() {
  const i = shownIdea();
  if (!bench.fields || !bench.state) return;
  const keep = keepTyping("#bench-change");   // what is being typed (and the caret) stays across a redraw

  const focus = $("#bench-focus");
  if (!i || !bench.idea) {
    focus.replaceChildren(h("p", { class: "hint", text: i ? t("Loading…") : "" }));
    $("#bench-all").replaceChildren();
    $("#bench-problems").replaceChildren();
    return;
  }
  // only keys that apply, even when pinned (an agent can pin a speed shaft's voltage)
  const keys = [...new Set(i.focus)].filter((key) => { const p = parseKey(key); return !p.def || shownHere(p.section, p.name, p.k); }).slice(0, FOCUS_SHOWN);
  focus.replaceChildren(...(keys.length ? keys.map((k) => fieldRow(k, { focus: true }))
    : [h("p", { class: "hint bench-empty", text: t("Nothing talked about yet. Change a number in Show all, or ask the agent to pin some here.") })]));

  const all = $("#bench-all");
  all.hidden = !bench.showAll;
  $("#bench-showall").textContent = bench.showAll ? t("Hide all") : t("Show all");
  $("#bench-showall").setAttribute("aria-expanded", String(bench.showAll));
  const filter = $("#bench-all-filter");
  filter.hidden = !bench.showAll;
  if (bench.showAll) {
    // the filter keeps the keys whose name or help has the words typed (dozens of keys otherwise)
    const words = filter.value.trim().toLowerCase();
    const fits = (section, key, k) => {
      if (!words) return true;
      const def = bench.fields.fields[`${section}.${k}`];
      return `${key} ${def && def.help ? def.help : ""}`.toLowerCase().includes(words);
    };
    const groups = entries().map(({ section, name }) => {
      const keys = keysOf(section).filter((k) => (k !== "name" || section === "bench") && shownHere(section, name, k))
        .map((k) => [k, dotted(section, name, k)]).filter(([k, key]) => fits(section, key, k));
      return keys.length ? h("fieldset", { class: "bench-group", dataset: { entry: name === null ? section : `${section}.${name}` } },
        h("legend", { text: name === null ? section : `${section} ${name}` }), ...keys.map(([, key]) => fieldRow(key))) : null;
    }).filter(Boolean);
    all.replaceChildren(...(groups.length ? groups
      : [h("p", { class: "hint bench-empty", text: t("No number matches “{words}”.", { words: filter.value.trim() }) })]));
  } else all.replaceChildren();

  const probs = $("#bench-problems");
  const list = [...i.problems];
  if (bench.errors.file === bench.shown) for (const e of bench.errors.list) list.push({ level: "error", key: e.field, message: t("not saved: {why}", { why: e.message }) });
  probs.replaceChildren(...(list.length ? list.map((p) => h("li", { class: `message message-${p.level === "error" ? "error" : "warning"}` },
    h("span", { class: "message-kind", text: p.level === "error" ? t("Error") : t("Warning") }),
    p.key ? h("span", { class: "mono bench-problem-key", text: p.key }) : null,
    h("span", { text: p.message }))) : [h("li", { class: "hint", text: i.empty ? emptyNote() : t("No problems.") })]));

  restoreTyping(keep, "#bench-change");
}
