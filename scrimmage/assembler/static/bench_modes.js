// The Bench inspector's mode switches: a choice that other keys depend on (shaft control and coupled_to, plate role:
// fields.toml `when`), and the page-only "Given by" choice between two forms of the same thing (a bar's ends or its
// center, axis and length; a curve's one radius or one at each end: fields.toml [forms]). Each switch is one `set`
// edit (one write, one Undo) that writes the new mode's keys and removes the old one's, so the idea never passes
// through an invalid state the session would refuse.
//
//   applies(section, name, key)      whether a key applies: bench_fields.js appliesOf on the entry's values
//   shownHere(section, name, key)    whether a key shows: it applies, or it is a virtual middle (fields.toml `virtual`)
//   switchMode(section, name, key, value, version, file)
//                                    sets `key` (null: leaves it out, by its `unset` rule); where the rule's only_if
//                                    holds before the choice, removes each key the value forbids (remembering what it
//                                    held); puts back what an earlier switch removed that
//                                    applies again; and, where the rule's only_if holds then, adds each key the value
//                                    requires that has no value (the remembered value, else the seed)
//   remembered                       "file|section.name.key" -> {key (as the file wrote it: `_in` kept), value}, kept
//                                    for the editor session, so a round trip loses nothing typed
//   givenBy(section, name, opts)     the "Given by" rows of an entry, or [] (never written to the file)

import { h } from "./app.js";
import { t } from "./i18n.js";
import { bench, entryOf, valueOf, setKeys, refuse, render, drawnVersion } from "./bench.js";
import { appliesOf, dotted, live, sendOnce } from "./bench_fields.js";

export const remembered = new Map();
const IN = 0.0254;
const isSet = (values, k) => values[k] != null || values[`${k}_in`] != null;
const memKey = (file, section, name, k) => `${file}|${dotted(section, name, k)}`;
const defOf = (section, k) => (bench.fields ? bench.fields.fields[`${section}.${k}`] || null : null);

export function entryValues(section, name) {
  return { ...(entryOf(bench.idea && bench.idea.merged, section, name) || {}) };
}

export function applies(section, name, key) {
  return appliesOf(section, key, entryValues(section, name));
}

// Whether the inspector and Change it show a key: it applies, or it is a virtual middle (fields.toml `virtual`: a
// bar's center while its ends are given) of two keys that are given and apply.
export function shownHere(section, name, key) {
  const values = entryValues(section, name);
  if (appliesOf(section, key, values)) return true;
  const v = (defOf(section, key) || {}).virtual;
  return !!v && !isSet(values, key) && v.moves.every((m) => isSet(values, m) && appliesOf(section, m, values));
}

// What a required key with no value starts as: its fields.toml seed; a choice of shafts (no seed) the idea's first.
function seedOf(section, k) {
  const def = defOf(section, k);
  const merged = (bench.idea && bench.idea.merged) || {};
  if (def && def.seed != null) return def.seed;
  if (def && def.choices === "shafts") return Object.keys(merged.shaft || {})[0] ?? null;
  return null;
}

// The keys a switch key's choices talk about (any `when` list), choices first: a restored control decides whether a
// restored target_rps applies.
function related(def) {
  const out = [];
  for (const w of Object.values(def.when || {})) for (const k of [...(w.requires || []), ...(w.forbids || [])]) if (!out.includes(k)) out.push(k);
  return out;
}

export async function switchMode(section, name, k, value, version = null, file = null) {
  const target = file || bench.shown;
  const def = defOf(section, k) || {};
  const when = def.when || {};
  // a value's rule; any value of a key with a `set` rule; none (left out) its `unset` rule, else undoes `set`'s requires
  const rule = value == null ? (when.unset || (when.set ? { requires: [], forbids: when.set.requires || [] } : null))
    : when[value] || when.set || null;
  let forgot = [];   // [memory key, {key, value}]: what the forbidden keys held, remembered once the edit is saved
  // worked out when the edit's turn comes (setKeys calls it then), from the file as the edits before it left it: a
  // second choice made before the first one's answer is about the file the first one wrote
  const build = () => {
    const vals = entryValues(section, name);
    const pairs = new Map();
    forgot = [];
    const put = (key, v) => { vals[key] = v == null ? undefined : v; pairs.set(dotted(section, name, key), v); };
    put(k, value);
    if (rule) {
      // only_if: { key: "set" | "unset" }, on the values before the choice for its forbids (control left out takes the
      // motor only when nothing below would drive it) and on the values then for its requires (a motor seeds a speed
      // only on a shaft nothing drives)
      const holds = () => Object.entries(rule.only_if || {}).every(([key, want]) => isSet(vals, key) === (want === "set"));
      const forbids = holds() ? rule.forbids || [] : [];
      for (const f of forbids) {
        for (const key of [f, `${f}_in`]) {
          if (vals[key] == null) continue;
          forgot.push([memKey(target, section, name, f), { key, value: vals[key] }]);
          put(key, null);
        }
      }
      // what an earlier switch removed, back where it applies again (choices first)
      const back = related(def).filter((r) => !forbids.includes(r) && r !== k);
      const plain = (r) => Number(!(defOf(section, r) || {}).choices);
      back.sort((a, b) => plain(a) - plain(b));
      for (const r of back) {
        const mem = remembered.get(memKey(target, section, name, r));
        if (!mem || isSet(vals, r)) continue;
        if (!appliesOf(section, r, { ...vals, [mem.key]: mem.value })) continue;
        put(mem.key, mem.value);
      }
      for (const r of holds() ? rule.requires || [] : []) {
        if (isSet(vals, r)) continue;
        const mem = remembered.get(memKey(target, section, name, r));
        if (mem) { put(mem.key, mem.value); continue; }
        const seed = seedOf(section, r);
        if (seed != null) put(r, seed);
      }
    }
    const list = [...pairs.entries()];
    list.value = value;
    return list;
  };
  const ok = await setKeys(build, version, target, dotted(section, name, k));
  // remembered before the next edit in line is worked out (this continuation runs before the queue's next turn)
  if (ok) for (const [m, v] of forgot) remembered.set(m, v);
  return ok;
}

// -- Given by: a bar's or a curve's two forms ------------------------------------------------------------------------
const r12 = (x) => Math.round(x * 1e12) / 1e12;
const vec3 = (v) => Array.isArray(v) && v.length === 3 && v.every((x) => typeof x === "number" && Number.isFinite(x));
const notes = new Map();   // "file|entry.switch" -> {text, version}: shown while the idea is at that version

// The form whose keys are set (exactly one), else the switch's default; "both" when more than one is set.
export function activeForm(sw, values) {
  const named = sw.order.filter((n) => sw.forms[n].keys.some((k) => isSet(values, k)));
  if (named.length > 1) return "both";
  return named.length ? named[0] : sw.default;
}

// A key's value in one unit: [numbers or number, inches] as the file writes it.
function read(section, name, k) {
  const { value, inches } = valueOf(dotted(section, name, k));
  return { value, inches };
}
const scale = (v, f) => (Array.isArray(v) ? v.map((x) => x * f) : v * f);
// Values from several keys in one unit: inches if every length among them is in inches, else meters.
function inOneUnit(items) {
  const inches = items.filter((x) => x.length && x.value != null).every((x) => x.inches) && items.some((x) => x.length && x.inches);
  return { inches, get: (x) => (x.value == null || !x.length || x.inches === inches ? x.value : scale(x.value, x.inches ? IN : 1 / IN)) };
}

// The pairs that turn the entry from form `from` to form `to` of switch `swName`, and a note when the shape changed:
// {pairs, note} or {error}.
function convert(section, name, swName, from, to) {
  const sw = bench.fields.forms[section][swName];
  const out = [];
  const write = (k, v, inches) => {
    const def = defOf(section, k);
    const n = Array.isArray(v) ? v.map(r12) : r12(v);
    out.push(inches && def && def.length ? [`${dotted(section, name, k)}_in`, n] : [dotted(section, name, k), n]);
  };
  const removeOld = () => { for (const k of sw.forms[from].keys) for (const key of [k, `${k}_in`]) if (entryValues(section, name)[key] != null) out.push([dotted(section, name, key), null]); };
  const item = (k) => ({ ...read(section, name, k), length: !!(defOf(section, k) || {}).length });
  let note = null;
  if (section === "bar" && from === "ends" && to === "center") {
    const a = item("a"), b = item("b");
    if (!vec3(a.value) || !vec3(b.value)) return { error: t("give both ends first") };
    const u = inOneUnit([a, b]);
    const A = u.get(a), B = u.get(b);
    const d = B.map((x, j) => x - A[j]);
    const len = Math.hypot(...d);
    if (!(len > 0)) return { error: t("the two ends are at the same point") };
    write("center", A.map((x, j) => (x + B[j]) / 2), u.inches);
    write("axis", d.map((x) => x / len), false);
    write("length", len, u.inches);
  } else if (section === "bar" && from === "center" && to === "ends") {
    const c = item("center"), ax = item("axis"), len = item("length");
    if (!vec3(c.value) || !vec3(ax.value) || typeof len.value !== "number") return { error: t("give the center, axis and length first") };
    const n = Math.hypot(...ax.value);
    if (!(n > 0)) return { error: t("the axis must not be all zeros") };
    const u = inOneUnit([c, len]);
    const C = u.get(c), half = u.get(len) / 2, dir = ax.value.map((x) => x / n);
    write("a", C.map((x, j) => x - dir[j] * half), u.inches);
    write("b", C.map((x, j) => x + dir[j] * half), u.inches);
  } else if (section === "curve" && from === "one" && to === "ends") {
    const r = item("radius");
    if (typeof r.value !== "number") return { error: t("give the radius first") };
    write("radius_start", r.value, r.inches);
    write("radius_end", r.value, r.inches);
  } else if (section === "curve" && from === "ends" && to === "one") {
    const s = item("radius_start"), e = item("radius_end");
    const u = inOneUnit([s, e]);
    const S = u.get(s), E = u.get(e);
    if (typeof S !== "number" && typeof E !== "number") return { error: t("give a radius first") };
    if (typeof S === "number" && typeof E === "number" && S !== E) {
      note = t("The two radii weren't equal, so the one radius is halfway between them: the shape changed.");
    }
    write("radius", typeof S === "number" && typeof E === "number" ? (S + E) / 2 : typeof S === "number" ? S : E, u.inches);
  } else {
    return { error: t("this can't be worked out from the other form") };
  }
  removeOld();
  return { pairs: out, note };
}

// Whether a switch can turn each of its forms into the other (fields.toml `from`): a CAD part's file can't.
const convertible = (sw) => sw.order.every((n) => sw.order.every((m) => m === n || (sw.forms[n].from || {})[m]));

// The entry's "Given by" rows: [{group (the group its first form key is in), row}], none for a switch whose forms
// can't be worked out from each other, or while both forms are given (the entry's error says to remove one).
export function givenBy(section, name, { idPrefix = "e", disabled = false } = {}) {
  const forms = (bench.fields && bench.fields.forms[section]) || {};
  const values = entryValues(section, name);
  const out = [];
  for (const [swName, sw] of Object.entries(forms)) {
    if (!convertible(sw)) continue;
    const active = activeForm(sw, values);
    if (active === "both" || active == null) continue;
    const entry = name === null ? section : `${section}.${name}`;
    const id = `bench-${idPrefix}-given-${entry}-${swName}`.replace(/[^A-Za-z0-9_-]/g, "-");
    const file = bench.shown;
    const version = drawnVersion();
    const select = h("select", { id, disabled, dataset: { switch: `${entry}.${swName}`, key: `${entry}#given-${swName}`, file } },
      ...sw.order.map((n) => h("option", { value: n }, sw.forms[n].label)));
    select.value = active;
    const firstKey = (n) => dotted(section, name, sw.forms[n].keys[0]);
    select.addEventListener("change", () => {
      const to = select.value;
      if (to === active || !live(select)) return;
      sendOnce(select, to, async () => {
        const r = convert(section, name, swName, active, to);
        if (r.error) {
          refuse(file, [{ field: firstKey(active), message: r.error }]);
          render();
          return false;
        }
        notes.delete(`${file}|${entry}.${swName}`);
        const ok = await setKeys(r.pairs, version, select.dataset.file, firstKey(to));
        if (ok && r.note) { notes.set(`${file}|${entry}.${swName}`, { text: r.note, version: drawnVersion() }); render(); }
        return ok;
      });
    });
    const n = notes.get(`${file}|${entry}.${swName}`);
    const note = n && n.version === drawnVersion() ? h("p", { class: "hint bench-given-note", role: "status", text: n.text }) : null;
    const group = (defOf(section, sw.forms[sw.order[0]].keys[0]) || {}).group || null;
    out.push({ group, row: h("div", { class: "bench-field bench-given", dataset: { given: `${entry}.${swName}` } },
      h("div", { class: "bench-label-row" }, h("label", { for: id, class: "bench-label" }, sw.label)),
      h("div", { class: "with-unit" }, select), note) });
  }
  return out;
}
