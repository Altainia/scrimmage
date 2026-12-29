// The Bench tab's shape editor ("Edit shape" on the stage): the idea in 3D, an inspector for one entry, and Add
// buttons. Loaded on its own by bench.js (a failure here leaves the stage working). See /api/bench/* in the docstring
// of scrimmage/assembler/server.py for the API contract.
//
//   View        /api/bench/view of the idea in three.js (as the Robot tab's view3d.js draws a robot): turn, pan and
//               zoom about the shape under the pointer (orbitpivot.js), an axis triad in the corner and, while the
//               pointer is over or focus is in a field tied to an axis, its marker on the shape (bench_axes.js);
//               the selected shape's handles, dragged to move, resize and turn it (bench_handles.js; their presses
//               come before the camera's, and Ctrl or Shift + a press on a face of the shape resizes or moves it);
//               inlets (each as the room a piece takes there, its own spawn box solid inside) and outlets as
//               translucent boxes; each shaft with a wheel as a thin rod along its wheels' axis (picked like a
//               shape); Frame fits the bench's bounds. Hover highlights a shape and its row in the list, a click
//               selects its entry. Hidden entries (ed.hidden: the list's eye buttons, Hide for the selection, Show
//               all; kept per idea in sessionStorage, never in the file) aren't drawn or picked, so a click reaches
//               what is behind them.
//   Entries     every entry of the idea (the shapes, and the shafts, piece and run settings that have no shape), so
//               each can be selected without the view. A shaft is a folder (its disclosure button folds it) holding
//               the wheels and belt plates on it; one naming a shaft that doesn't exist stays at the top level.
//               Hovering a row highlights its shapes (a shaft's: its rod and wheels) as hovering them in the view
//               does; each row that has something drawn has an eye button that hides it (a shaft's, it and all on it).
//   Inspector   the selected entry: the keys that apply (fields.toml shown_when and either/or forms), in their groups,
//               each with its unit, choices and help behind a "?" (bench_fields.js fieldRow, with number boxes and - +
//               for points, sizes and angles: 0.5 in or 10 mm, and 5 degree steps); mode switches and "Given by"
//               (bench_modes.js); a hidden key's error on the field that rules it out; Rename and Delete. An entry
//               from an included file is read-only, with "from <file>" and Edit here instead (override).
//   Add         wheel, plate, bar, hood (curve), inlet, outlet, CAD part (a part folder or a mesh file) and shaft. A
//               wheel added while a shaft is selected goes on that shaft, on its axis past its last wheel.
//
// While the editor is open bench.editing pins the idea (the stage's own following of the server's stage waits), so
// the top bar's Undo and Redo (and Ctrl+Z) act on it. Test hooks: window.__scrimmageBench.select(instance) and
// window.__scrimmageBench.editor {open, selected, hovered, instances, boxes, rods (the shafts drawn),
// screenPos(instance), posOf(instance), drawnAt(instance) (where its first shape or rod is drawn, a drag's preview
// too), marker ({instance, kind, axis} or null), markerDir (its arrow's, line's or ring's direction), markerColor
// ("#rrggbb"), markerEnds (a dimension line's two ends, else null), triad (drawn), triadLabels, triadColors (x, y, z),
// handleColors (each handle's), pivot() (the last turn's or zoom's point), hidden (the hidden entries), visible (the
// drawn entries not hidden), listHover (the entry a list row's hover highlights), rowHovered (the row a hover in the
// view highlights), lit (the drawn entries highlighted as hovered), handles ({kind, axis, face, keys, screen: [x, y]
// or null} each), dragLabel (the live label while a drag goes on, else null), settling (a released drag's edit not
// drawn yet), handleTo(i, amount) (where to drag handle i to move it by meters or degrees), pickHandle(x, y),
// toScreen([x, y, z]), target (the camera's), cameraPos, lookFrom([x, y, z]) (the camera from that direction of its
// target)}.

import * as THREE from "three";
import { OrbitControls } from "./vendor/OrbitControls.js";
import { cursorOrbit } from "./orbitpivot.js";
import { makeTriad, showMarker, clearMarker, markerColor, markerEnds } from "./bench_axes.js";
import { attachHandles } from "./bench_handles.js";
import { $, h, api, notice } from "./app.js";
import { meshGeometry, primitive, setPose, geomMaterial } from "./scene3d.js";
import { theme } from "./theme.js";
import {
  bench, stageHooks, onBench, render, fieldRow, entries, missingNote, cantRun, keysOf, dotted, included, entryOf, shownIdea,
  editOp, redraw, keepTyping, restoreTyping, drawnVersion, parseKey, valueOf, setKeys,
} from "./bench.js";
import { live as liveBox, sendOnce } from "./bench_fields.js";
import { messagesOf } from "./bench_fields.js";
import { shownHere, givenBy } from "./bench_modes.js";
import { browseList } from "./start.js";
import { eyeButton } from "./eye.js";
import { splitPath, isWindowsPath } from "./paths.js";
import { t, live, liveAttr } from "./i18n.js";

const SINGLE = ["bench", "piece", "run", "flight"];
const ADD = [   // [section, button label] (a function: the words of the moment)
  ["wheel", () => t("Wheel")], ["plate", () => t("Plate")], ["bar", () => t("Bar")], ["curve", () => t("Hood (curve)")],
  ["inlet", () => t("Inlet")], ["outlet", () => t("Outlet")], ["cad", () => t("CAD part")], ["shaft", () => t("Shaft")],
];
const HOVER = new THREE.Color(0x5b8fd6);
const SELECTED = new THREE.Color(0x1d6fd6);
const OUTLINE = new THREE.LineBasicMaterial({ color: 0x1d6fd6, depthTest: false, transparent: true, opacity: 0.95 });
const BOX_COLOR = { inlet: 0x2f9e44, outlet: 0xe8590c };
const CLICK_SLOP = 5;

const ed = {
  open: false,
  selected: null,      // the selected entry's key ("bar.kicker", "shaft.top", "piece")
  fallback: null,      // the selection to go back to when an add or rename that selected its result is refused
  busy: 0,             // adds and renames in flight: a redraw before their result is in doesn't drop the selection
  hovered: null,
  view: null,          // /api/bench/view of the idea ({} while it has errors)
  viewKey: null,       // what the view was fetched for
  viewSeq: 0,
  framedFor: null,     // the file the camera was last fitted to
  marker: null,        // the axis marker drawn: {instance, kind, axis} (markAxis)
  hoverFrom: null,     // what set `hovered`: "list" (a row), "view" (the pointer in the view) or "marker" (a field's axis marker)
  hidden: new Set(),   // entries hidden in the view (never written to the file; per idea in sessionStorage)
  folded: new Set(),   // shaft folders folded in the list
};
let renderer = null, scene, camera, controls, group, shapes, rooms, orbit = null, triad = null, handles = null, tip, empty;
let built = { geoms: [], boxes: [], spawns: [], rods: [] };
const ROD_RGBA = [0.62, 0.64, 0.68, 1];
const SPAWN_MIN = 0.004;   // m: the smallest an inlet's spawn box is drawn
let disposables = [];
let pending = false, down = null;
let selBox = null;   // a box around the selected shapes, in the accent color (smooth shapes show few edges)

// -- opening and closing --------------------------------------------------------------------------------------------
function openEditor(file) {
  bench.editing = file;
  bench.pick = file;
  ed.open = true;
  ed.selected = null;
  ed.hovered = ed.hoverFrom = null;
  loadHidden(file);
  ed.framedFor = null;
  $(".bench-layout").hidden = true;
  $(".bench-foot").hidden = true;
  $("#bench-editor").hidden = false;
  if (renderer === null) initView();
  else resize();
  render();
  $("#bench-editor-name").focus();
}

function closeEditor() {
  ed.open = false;
  bench.editing = null;
  marks.hover = marks.focus = null;
  unmarkAxis();
  setHover(null);
  $("#bench-editor").hidden = true;
  $(".bench-layout").hidden = false;
  $(".bench-foot").hidden = false;
  render();
}

function select(key) {
  ed.selected = key;
  ed.fallback = null;
  if (bench.errors.list.length) bench.errors = { file: null, list: [] };
  renderEditor();
  updateHighlight();
}

// -- hiding (the view only: a hidden entry isn't drawn or picked; as the Part tab's part.hidden) --------------------
const hiddenKey = (file) => `bench-hidden:${file}`;
function loadHidden(file) {
  try {
    const v = JSON.parse(sessionStorage.getItem(hiddenKey(file)) || "[]");
    ed.hidden = new Set(Array.isArray(v) ? v.filter((k) => typeof k === "string") : []);
  } catch { ed.hidden = new Set(); }
}
function setHidden(keys, hide) {
  for (const k of keys) { if (hide) ed.hidden.add(k); else ed.hidden.delete(k); }
  try { sessionStorage.setItem(hiddenKey(bench.editing), JSON.stringify([...ed.hidden])); } catch {}
  if (ed.hovered && keys.includes(ed.hovered) && hide) setHover(null);
  applyHidden();
  renderEntries(shownIdea());
  if (ed.marker) drawMarker();
}
const showAll = () => setHidden([...ed.hidden], false);
function applyHidden() {
  for (const m of [...built.geoms, ...built.rods, ...built.boxes]) if (m.isObject3D) m.visible = !ed.hidden.has(m.userData.instance);
  updateHighlight();
}

// -- the panel --------------------------------------------------------------------------------------------------------
function entryKey(section, name) { return name === null ? section : `${section}.${name}`; }
function splitEntry(key) {
  const i = key.indexOf(".");
  return i < 0 ? { section: key, name: null } : { section: key.slice(0, i), name: key.slice(i + 1) };
}
const exists = (key) => {
  const { section, name } = splitEntry(key);
  return entries().some((e) => e.section === section && e.name === name);
};
const own = (section, name) => !!entryOf(bench.idea && bench.idea.own, section, name);

function renderEditor() {
  if (!ed.open) return;
  if (!bench.editing || bench.shown !== bench.editing) { closeEditor(); return; }
  const i = shownIdea();
  $("#bench-editor-name").textContent = i ? t("Editing {name}", { name: i.name }) : t("Editing");
  if (!bench.idea || !bench.fields) {
    $("#bench-inspector-body").replaceChildren(h("p", { class: "hint", text: t("Loading…") }));
    return;
  }
  if (ed.selected && !exists(ed.selected) && !ed.busy) ed.selected = ed.fallback && exists(ed.fallback) ? ed.fallback : null;
  const readOnly = !!(i && i.read_only_reason);
  for (const b of document.querySelectorAll("#bench-add button")) b.disabled = readOnly;
  // Run it waits until something can run; what is still missing shows under Add (a hint, not an error)
  const blocked = cantRun(i);
  $("#bench-edit-run").disabled = !!blocked;
  $("#bench-edit-run").title = blocked;
  const missing = i && !i.empty ? missingNote(i) : "";
  $("#bench-editor-missing").textContent = missing;
  $("#bench-editor-missing").hidden = !missing;
  renderEntries(i);
  redraw(() => {
    const keep = keepTyping("#bench-inspector");
    drawInspector(i, readOnly);
    restoreTyping(keep, "#bench-inspector");
    remark();
  });
  loadView();
}

// Each shaft's name -> the entry keys on it (wheels, and plates by their `shaft`: a belt), for shafts that exist.
function onShafts() {
  const merged = (bench.idea && bench.idea.merged) || {};
  const out = new Map(Object.keys(merged.shaft || {}).map((n) => [n, []]));
  for (const section of ["wheel", "plate"]) {
    for (const e of Array.isArray(merged[section]) ? merged[section] : []) {
      if (e && typeof e.name === "string" && typeof e.shaft === "string" && out.has(e.shaft)) out.get(e.shaft).push(`${section}.${e.name}`);
    }
  }
  return out;
}
// What hiding or hovering entry `key` takes: a shaft and all on it, or the entry alone.
function withKids(key) {
  const { section, name } = splitEntry(key);
  return section === "shaft" ? [key, ...(onShafts().get(name) || [])] : [key];
}
// The objects the view draws for an entry (shapes, rods and boxes), hidden or not.
const drawnOf = (key) => [...built.geoms, ...built.rods, ...built.boxes].filter((m) => m.userData.instance === key);
const shown = (m) => m.visible !== false;

// The Part tab's eye button (eye.js, as part.js eye()): hides `keys` in the view, or shows them when they are all
// hidden already.
function eye(keys, name) {
  return eyeButton({ off: keys.every((k) => ed.hidden.has(k)), name, onToggle: (hide) => setHidden(keys, hide) });
}

function renderEntries(i) {
  const probs = i ? i.problems : [];
  const kids = onShafts();
  const nested = new Set([...kids.values()].flat());
  const item = ({ section, name }) => {
    const key = entryKey(section, name);
    const bad = probs.some((p) => p.level === "error" && p.key && (p.key === key || p.key.startsWith(`${key}.`)));
    const inc = included(section, name);
    const folder = section === "shaft" ? kids.get(name) || [] : null;
    const keys = withKids(key);
    const drawn = keys.some((k) => drawnOf(k).length);
    const gone = drawn && keys.every((k) => ed.hidden.has(k));
    const open = !ed.folded.has(key);
    const label = name === null ? section : name;
    const row = h("div", { class: "bench-entry-row" },
      folder ? h("button", { type: "button", class: "bench-fold", "aria-expanded": String(open),
        "aria-label": open ? t("Fold {name}", { name: label }) : t("Unfold {name}", { name: label }),
        onclick: () => { if (open) ed.folded.add(key); else ed.folded.delete(key); renderEntries(shownIdea()); } },
      h("span", { "aria-hidden": "true", text: open ? "▾" : "▸" })) : null,
      h("button", { type: "button", class: `bench-entry${key === ed.selected ? " selected" : ""}`,
        dataset: { entry: key }, "aria-pressed": String(key === ed.selected), onclick: () => select(key) },
      h("span", { class: "bench-entry-kind", text: section === "curve" ? "hood" : section }),
      h("strong", { text: name === null ? "" : name }),
      inc ? h("span", { class: "bench-entry-from", text: t("from {file}", { file: inc }) }) : null,
      bad ? h("span", { class: "dot dot-error", title: t("has problems") }) : null),
      drawn ? eye(keys, label) : null);
    row.addEventListener("mouseenter", () => listHover(key));
    row.addEventListener("mouseleave", () => { if (ed.hoverFrom === "list") setHover(null); });
    const sub = folder ? h("ul", { class: "bench-entries bench-sub-entries", role: "group", hidden: !open },
      ...entries().filter((e) => folder.includes(entryKey(e.section, e.name))).map(item)) : null;
    return h("li", { class: `bench-entry-item${gone ? " hidden-entry" : ""}`, dataset: { item: key } }, row, sub);
  };
  $("#bench-entries").replaceChildren(...entries().filter((e) => !nested.has(entryKey(e.section, e.name))).map(item));
  const list = $("#bench-entries");
  if (!list.dataset.leave) {   // a hover begun on a row the list was redrawn under ends when the pointer leaves the list
    list.dataset.leave = "1";
    list.addEventListener("mouseleave", () => { if (ed.hoverFrom === "list") setHover(null); });
  }
  markRowHover();
}

function drawInspector(i, readOnly) {
  const body = $("#bench-inspector-body");
  const title = $("#bench-inspector-title");
  if (!ed.selected || !exists(ed.selected)) {
    title.textContent = ed.selected ? t("Saving…") : t("Nothing selected");
    body.replaceChildren(h("p", { class: "hint bench-empty", text: t("Click a shape in the view, or a part in the list, to change it.") }));
    return;
  }
  const { section, name } = splitEntry(ed.selected);
  const key = ed.selected;
  const inc = included(section, name);
  // "kicker — bar", "hood — curve" (a curve not named for the hood: "guide — hood (curve)")
  const kind = section !== "curve" ? section : /hood/i.test(name || "") ? "curve" : "hood (curve)";
  title.textContent = name === null ? section : `${name} — ${kind}`;
  const head = [];
  const msgs = [];
  for (const p of i ? i.problems : []) if (p.key === key) msgs.push(h("p", { class: `field-msg ${p.level === "error" ? "error" : "warning"}`, text: p.message }));
  if (bench.errors.file === bench.shown) {
    for (const e of bench.errors.list) if (e.field === key) msgs.push(h("p", { class: "field-msg error", role: "alert", text: e.message }));
  }
  if (inc) {
    head.push(h("div", { class: "bench-from-row" },
      h("span", { class: "bench-from", text: t("from {file}", { file: inc }) }),
      h("button", { type: "button", class: "btn btn-primary-soft", id: "bench-override", disabled: readOnly,
        title: t("Copy it into {file}, so this idea's own copy can be changed ({from} stays as it is)", { file: bench.shown, from: inc }),
        onclick: () => override(section, name) }, t("Edit here instead"))),
    h("p", { class: "hint", text: t("It comes from {file}, so it can't be changed here. Edit here instead copies it into this idea's file.", { file: inc }) }));
  }
  if (!SINGLE.includes(section)) {
    // keyed like a field box, so half-typed text survives a redraw for this file and entry only
    const nameBox = h("input", { id: "bench-rename-name", type: "text", value: name, autocomplete: "off", spellcheck: "false",
      disabled: readOnly || !!inc, "aria-label": t("new name for {section} {name}", { section, name }),
      dataset: { key: `${key}#rename`, file: bench.shown, orig: name, version: String(drawnVersion()) } });
    nameBox.value = name;
    const go = () => rename(section, name, nameBox.value.trim());
    nameBox.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); go(); } });
    head.push(h("div", { class: "row bench-insp-actions" },
      nameBox,
      h("button", { type: "button", class: "btn", id: "bench-rename", disabled: readOnly || !!inc, onclick: go }, t("Rename")),
      h("button", { type: "button", class: "btn btn-danger", id: "bench-delete", disabled: readOnly || !!inc || !own(section, name),
        onclick: () => remove(section, name) }, t("Delete"))));
  }
  // only the keys that apply (fields.toml shown_when, either/or forms), in their groups; a hidden key's messages show
  // on the field that rules it out, else at the top
  const keys = keysOf(section).filter((k) => k !== "name" || section === "bench");
  // (and a virtual middle: a bar given by its ends shows their middle, which moves both: shownHere)
  const shown = keys.filter((k) => shownHere(section, name, k));
  const routed = new Map();
  for (const k of keys) {
    if (shown.includes(k)) continue;
    const to = rulerOf(section, k, shown);
    if (to) routed.set(to, [...(routed.get(to) || []), dotted(section, name, k)]);
    else msgs.push(...messagesOf(dotted(section, name, k), true));
  }
  const row = (k) => {
    const r = markRow(fieldRow(dotted(section, name, k), { prefix: "e", vectors: true, routed: routed.get(k) || [] }));
    if ((bench.fields.fields[`${section}.${k}`] || {}).choices === "shafts") shaftLink(r);
    return r;
  };
  const given = givenBy(section, name, { disabled: readOnly || !!inc });
  const fields = bench.fields.fields;
  const order = (bench.fields.groups[section] || []);
  const listed = (g) => order.some((o) => o.id === g);
  const loose = shown.filter((k) => !listed((fields[`${section}.${k}`] || {}).group));
  const looseGiven = given.filter((x) => !listed(x.group)).map((x) => x.row);   // a switch with no listed group: with them
  const groups = order.map((g) => {
    const ks = shown.filter((k) => (fields[`${section}.${k}`] || {}).group === g.id);
    const extra = given.filter((x) => x.group === g.id).map((x) => x.row);
    return ks.length || extra.length ? h("div", { class: "bench-fgroup", role: "group", "aria-label": g.label, dataset: { group: g.id } },
      h("h3", { class: "bench-fgroup-head", text: g.label }), ...extra, ...ks.map(row)) : null;
  }).filter(Boolean);
  body.replaceChildren(...head, ...msgs, h("div", { class: "bench-fields" }, ...looseGiven, ...loose.map(row), ...groups));
}

// A `shaft` field (choices "shafts": a wheel's, a belt plate's) reads as a link: each shaft's option "on shaft: <name>",
// and a ▸ that selects the chosen shaft (opening its folder); off while it names no shaft that exists.
function shaftLink(row) {
  const orig = row.querySelector("select[data-key]");
  if (!orig) return;
  const { section, name } = parseKey(orig.dataset.key);
  // a wheel's change moves it onto the chosen shaft's axis in the same edit (moveWheelPairs): fieldRow's own listener
  // goes with the clone, which keeps the box's stamps
  const box = section === "wheel" ? orig.cloneNode(true) : orig;
  if (box !== orig) {
    box.value = orig.value;
    orig.replaceWith(box);
    box.addEventListener("input", () => { if (!box.dataset.typedAt) box.dataset.typedAt = box.dataset.version; });
    box.addEventListener("change", () => {
      if (!liveBox(box)) return;
      const v = box.value === "" ? null : box.value;
      sendOnce(box, v, () => setKeys(() => moveWheelPairs(name, v), Number(box.dataset.typedAt || box.dataset.version), box.dataset.file, orig.dataset.key));
    });
  }
  for (const o of box.options) if (o.value) o.textContent = t("on shaft: {name}", { name: o.value });
  const target = () => (box.value && exists(`shaft.${box.value}`) ? `shaft.${box.value}` : null);
  const go = h("button", { type: "button", class: "btn bench-goto-shaft", title: t("Select this shaft"),
    onclick: () => { const k = target(); if (!k) return; ed.folded.delete(k); select(k); } }, "▸");
  // named for the shaft chosen now (none chosen: no name to give)
  const follow = () => {
    go.disabled = !target();
    go.setAttribute("aria-label", box.value ? t("Select shaft {name}", { name: box.value }) : t("Select this shaft"));
  };
  follow();
  box.addEventListener("change", follow);
  box.after(go);
}

// The shown key that rules hidden key `k` out: the first of its shown_when keys (in any of its tables) that is shown,
// or null.
function rulerOf(section, k, shown) {
  const def = bench.fields.fields[`${section}.${k}`];
  const sw = def && def.shown_when;
  if (!sw) return null;
  const names = (Array.isArray(sw) ? sw : [sw]).flatMap((alt) => Object.keys(alt));
  return names.find((n) => shown.includes(n)) || null;
}

// -- axis markers: a field tied to an axis (fields.toml's axes, axis or measures) marks it on its entry's shape while
// the pointer is over it or focus is in it (the pointer's row first) ----------------------------------------------
const AXES = ["x", "y", "z"];
const TURN_UNITS = ["degrees", "rad/s"];   // a component of these turns about its axis
const marks = { hover: null, focus: null };   // [field key, component or null]

// What a field's component marks: {kind, axis, measures, own (along the shape's own axis, not the bench's)} or null.
function markerOf(key, component) {
  const { def } = parseKey(key);
  if (!def) return null;
  if (def.measures) return { kind: "measure", axis: null, measures: def.measures };
  if (def.axis) return { kind: "move", axis: def.axis, own: true };   // a single number along the shape's own axis
  if (!def.axes || component == null) return null;
  // an angle or spin turns; a size (more than 0) is a dimension line; the rest move: a point, a velocity, and a
  // direction (a wheel's, bar's or curve's axis, a curve's zero_dir, a spring_axis: no unit), whose component is how
  // far it points along that bench axis (fields.toml says so beside `axes`)
  const kind = TURN_UNITS.includes(def.unit) ? "turn" : def.limit === "positive" ? "size" : "move";
  return { kind, axis: AXES[component] };
}
const instanceOf = (key) => { const { section, name } = parseKey(key); return entryKey(section, name); };

// The component an element of a field row stands for: its vector cell's box ("plate.feeder.size#2" is 2), or null.
function componentOf(el) {
  const cell = el && el.closest && el.closest(".vec-cell");
  const box = cell && cell.querySelector("[data-key]");
  const m = box && /#(\d+)$/.exec(box.dataset.key);
  return m ? Number(m[1]) : null;
}

function markRow(row) {
  const key = row.dataset.field;
  row.addEventListener("mouseover", (e) => { marks.hover = [key, componentOf(e.target)]; applyMarks(); });
  row.addEventListener("mouseleave", () => { marks.hover = null; applyMarks(); });
  row.addEventListener("focusin", (e) => { marks.focus = [key, componentOf(e.target)]; applyMarks(); });
  row.addEventListener("focusout", (e) => { if (!row.contains(e.relatedTarget)) { marks.focus = null; applyMarks(); } });
  return row;
}

function applyMarks() {
  const on = [marks.hover, marks.focus].find((m) => m && markerOf(...m));
  if (on) markAxis(...on); else unmarkAxis();
}

// After the inspector is drawn again: focus may be in a new box (restoreTyping); the pointer's row is gone.
function remark() {
  marks.hover = null;
  const act = document.activeElement;
  const row = act && act.closest && act.closest("#bench-inspector-body .bench-field[data-field]");
  marks.focus = row ? [row.dataset.field, componentOf(act)] : null;
  applyMarks();
}

// Marks field `key`'s component (0, 1, 2 or null) on its entry's shape, which is highlighted as on hover.
function markAxis(key, component) {
  const m = markerOf(key, component);
  const instance = instanceOf(key);
  if (!m || !instances().concat(built.boxes.map((b) => b.userData.instance)).includes(instance)) { unmarkAxis(); return; }
  if (ed.marker && ed.marker.key === key && ed.marker.component === component) return;   // already drawn
  ed.marker = { instance, kind: m.kind, axis: m.axis, measures: m.measures, own: !!m.own, key, component };
  drawMarker();
  setHover(instance, "marker");
}

// Takes the marker away, and its shape's highlight: only a hover the marker set (the pointer's own hover in the view,
// or a list row's, since then stays).
function unmarkAxis() {
  if (!ed.marker) return;
  ed.marker = null;
  if (renderer) { clearMarker(); requestRender(); }
  if (ed.hoverFrom === "marker") setHover(null);
}

function drawMarker() {
  if (!renderer || !ed.marker) return;
  const { instance, kind, axis, measures, own, key } = ed.marker;
  const frame = frameOf(instance, key);
  if (!frame) { unmarkAxis(); return; }   // its shape is gone (removed, renamed, or the idea has errors)
  ed.marker.dir = showMarker(scene, { instance, kind, axis, measures, own, frame });
  requestRender();
}

const vec3 = (v) => Array.isArray(v) && v.length === 3 && v.every((x) => typeof x === "number" && Number.isFinite(x));
// An entry key's vector value in meters (or as written, for a direction), else its default, else null.
function vectorValue(instance, k) {
  const { def } = parseKey(`${instance}.${k}`);
  const { value, inches } = valueOf(`${instance}.${k}`);
  const v = value !== undefined ? value : def ? def.default : undefined;
  return vec3(v) ? v.map((x) => (inches ? x * 0.0254 : x)) : null;
}

// An entry's shape frame for its marker (bench_axes.js showMarker): its drawn shapes' extent, its center, its own frame
// (its one shape's turn) and axis, and for a turn field its rot_deg.
function frameOf(instance, key) {
  const objs = [...built.geoms, ...built.boxes].filter((m) => m.userData.instance === instance && shown(m));
  if (!objs.length) return null;   // (a hidden shape is marked once it shows again)
  const points = [];
  for (const m of objs) {
    m.updateMatrixWorld();
    if (!m.geometry.boundingBox) m.geometry.computeBoundingBox();
    const { min, max } = m.geometry.boundingBox;
    for (let c = 0; c < 8; c++) {
      points.push(new THREE.Vector3(c & 1 ? max.x : min.x, c & 2 ? max.y : min.y, c & 4 ? max.z : min.z).applyMatrix4(m.matrixWorld));
    }
  }
  const one = objs.length === 1 ? objs[0] : null;
  const c = vectorValue(instance, "center");
  const center = c ? new THREE.Vector3(...c) : new THREE.Box3().setFromPoints(points).getCenter(new THREE.Vector3());
  // its own axis: a lone round shape's (cylinder or capsule: local z), else the entry's axis, or a bar's a to b
  let along = null;
  if (one && one.geometry.type !== "BoxGeometry" && !one.userData.box) along = new THREE.Vector3(0, 0, 1).applyQuaternion(one.quaternion);
  else {
    const ax = vectorValue(instance, "axis"), a = vectorValue(instance, "a"), b = vectorValue(instance, "b");
    if (ax) along = new THREE.Vector3(...ax);
    else if (a && b) along = new THREE.Vector3(...b).sub(new THREE.Vector3(...a));
    if (along && along.lengthSq() < 1e-12) along = null;
    if (along) along.normalize();
  }
  const { def } = parseKey(key);
  const rot = def && def.unit === "degrees" && def.axes ? vectorValue(instance, key.split(".").pop()) : null;
  return { center, quaternion: one ? one.quaternion.clone() : new THREE.Quaternion(), points, along, rot,
    radial: instance.startsWith("curve.") ? curveRadial(instance, key.split(".").pop()) : null };
}

// A curve's radius or thickness as the dimension line it is (bench_axes.js showMarker's frame.radial: {dir, lo, hi}
// from the curve's center), or null: radius_start out from the center at start_deg, radius_end at end_deg, a single
// radius and the thickness (outside the radius) halfway round. As build.py cut_curve: the angle turns from zero_dir
// (made square to the axis) toward zero_dir x axis, and the radius goes linearly from start to end.
function curveRadial(instance, k) {
  if (!["radius", "radius_start", "radius_end", "thickness"].includes(k)) return null;
  const num = (key) => { const { def } = parseKey(`${instance}.${key}`); return lengthOf(`${instance}.${key}`) ?? (def && typeof def.default === "number" ? def.default : null); };
  const angle = (key) => { const v = valueOf(`${instance}.${key}`).value; return typeof v === "number" ? v : null; };
  const one = num("radius");
  const rs = one ?? num("radius_start"), re = one ?? num("radius_end");
  const start = angle("start_deg"), end = angle("end_deg");
  const axis = vectorValue(instance, "axis"), zero = vectorValue(instance, "zero_dir");
  if (rs == null || re == null || start == null || end == null || !axis || !zero || start === end) return null;
  const a = new THREE.Vector3(...axis).normalize();
  const u = new THREE.Vector3(...zero);
  u.addScaledVector(a, -u.dot(a));
  if (u.lengthSq() < 1e-12) return null;
  u.normalize();
  const v = new THREE.Vector3().crossVectors(u, a);
  const deg = k === "radius_start" ? start : k === "radius_end" ? end : (start + end) / 2;
  const r = rs + ((re - rs) * (deg - start)) / (end - start);
  const th = THREE.MathUtils.degToRad(deg);
  const dir = u.multiplyScalar(Math.cos(th)).addScaledVector(v, Math.sin(th));
  if (k !== "thickness") return { dir, lo: 0, hi: r };
  const t = num("thickness");
  return t == null ? null : { dir, lo: r, hi: r + t };
}

// -- edits -----------------------------------------------------------------------------------------------------------
function unique(section) {
  const merged = (bench.idea && bench.idea.merged) || {};
  const names = new Set(section === "shaft" ? Object.keys(merged.shaft || {}) : (merged[section] || []).map((e) => e && e.name));
  let n = 1;
  while (names.has(`${section}${n}`)) n++;
  return `${section}${n}`;
}

async function add(section, fields = null) {
  const name = unique(section);
  const key = `${section}.${name}`;
  // a wheel added while a shaft (of this file) is selected goes on it, placed from the idea as it is at the edit's turn
  const sel = ed.selected && splitEntry(ed.selected);
  const shaft = section === "wheel" && !fields && sel && sel.section === "shaft" && exists(ed.selected) && own("shaft", sel.name) ? sel.name : null;
  ed.fallback = ed.selected;
  ed.selected = key;
  ed.busy++;
  let ok;
  const body = shaft ? () => ({ op: "add", section, name, fields: wheelOn(shaft) })
    : { op: "add", section, name, ...(fields ? { fields } : {}) };
  try { ok = await editOp(body, key); } finally { ed.busy--; }
  if (!ok) {
    const why = bench.errors.list.map((e) => e.message).join("; ");
    if (why) notice(t("Can't add the {section}: {why}", { section, why }), "error", "bench-add");
    if (ed.selected === key) ed.selected = ed.fallback && exists(ed.fallback) ? ed.fallback : null;
    renderEditor();
  }
  ed.fallback = null;
  updateHighlight();
  return ok;
}

// Where a wheel `width` m wide goes on shaft `shaft`: on the line of its other wheels (the first one's center and axis;
// `self`, a wheel being moved there, left out), just past the outermost wheel face on the side away from the others.
// {center (m), axis}, or null when the shaft has no other wheel (no axis yet).
const WHEEL_GAP = 0.01;   // m between the new wheel and the last one
const lengthOf = (key) => { const { value, inches } = valueOf(key); return typeof value === "number" ? (inches ? value * 0.0254 : value) : null; };
function placeOn(shaft, width, self = null) {
  const merged = (bench.idea && bench.idea.merged) || {};
  const on = (Array.isArray(merged.wheel) ? merged.wheel : [])
    .filter((e) => e && e.shaft === shaft && typeof e.name === "string" && e.name !== self);
  const first = on.length ? `wheel.${on[0].name}` : null;
  const origin = first && vectorValue(first, "center"), axis = first && vectorValue(first, "axis");
  if (!origin || !axis || Math.hypot(...axis) < 1e-9) return null;
  const n = Math.hypot(...axis), u = axis.map((x) => x / n);
  const spans = on.map((e) => {
    const c = vectorValue(`wheel.${e.name}`, "center") || origin;
    const s = c.reduce((acc, x, k) => acc + (x - origin[k]) * u[k], 0), w = lengthOf(`wheel.${e.name}.width`) || 0;
    return [s - w / 2, s + w / 2];
  });
  const lo = Math.min(...spans.map((p) => p[0])), hi = Math.max(...spans.map((p) => p[1]));
  // past the far end the wheels lean away from: the side beyond their middle from the first wheel (+axis on a tie)
  const s = (lo + hi) / 2 >= 0 ? hi + WHEEL_GAP + width / 2 : lo - WHEEL_GAP - width / 2;
  const round = (x) => Math.round(x * 1e7) / 1e7;   // well inside the loader's 1e-6 m on-the-axis check
  return { center: origin.map((x, k) => round(x + s * u[k])), axis: [...axis] };
}
// A new wheel's keys on shaft `shaft`, as wide as Add makes a wheel (a shaft with no wheel yet: Add's own pose).
function wheelOn(shaft) {
  const added = (bench.fields.added && bench.fields.added.wheel) || {};
  const width = typeof added.width === "number" ? added.width : 0.1;
  const at = placeOn(shaft, width);
  return at ? { shaft, ...at, width } : { shaft };
}
// Moving wheel `name` onto shaft `shaft` (its inspector's "on shaft"), as one edit: it keeps its size and goes onto
// the shaft's axis line as Add wheel places one, turned as the shaft's wheels are (spec call 2: wheels on one shaft
// stay on its axis); onto a shaft with no wheel yet only `shaft` changes. Pairs for setKeys, worked out at its turn.
function moveWheelPairs(name, shaft) {
  const key = `wheel.${name}`;
  const pairs = [[`${key}.shaft`, shaft]];
  const at = shaft ? placeOn(shaft, lengthOf(`${key}.width`) || 0, name) : null;
  if (at) {
    const inches = valueOf(`${key}.center`).inches;   // written as the file writes it (center_in in inches)
    pairs.push([`${key}.center`, inches ? at.center.map((x) => Math.round((x / 0.0254) * 1e7) / 1e7) : at.center], [`${key}.axis`, at.axis]);
  }
  return pairs;
}

async function remove(section, name) {
  const ok = await editOp({ op: "remove", section, name }, `${section}.${name}`);
  if (ok) { ed.selected = null; renderEditor(); updateHighlight(); }
}

async function rename(section, name, newName) {
  if (!newName || newName === name) return;
  const key = `${section}.${name}`, to = `${section}.${newName}`;
  ed.fallback = key;
  ed.selected = to;
  // hidden (or a folded shaft) under its new name from the first drawing of it; the old name goes once it's saved
  const hid = ed.hidden.has(key), fold = ed.folded.has(key);
  if (hid) setHidden([to], true);
  if (fold) ed.folded.add(to);
  ed.busy++;
  let ok;
  try { ok = await editOp({ op: "rename", section, name, new_name: newName }, key); } finally { ed.busy--; }
  if (hid) setHidden([ok ? key : to], false);
  if (fold) ed.folded.delete(ok ? key : to);
  if (!ok && ed.selected === to) { ed.selected = key; renderEditor(); }
  ed.fallback = null;
  updateHighlight();
}

function override(section, name) {
  return editOp(name === null ? { op: "override", section } : { op: "override", section, name }, entryKey(section, name));
}

// -- the CAD part dialog: a part folder (browsed) or a mesh file (typed: the browse list shows folders) ---------------
let cadFolder = null;
function relPath(abs) {
  const base = splitPath(bench.state.folder), to = splitPath(abs);
  const win = isWindowsPath(bench.state.folder);
  const same = (a, b) => (win ? a.toLowerCase() === b.toLowerCase() : a === b);
  if (win && !same(base[0], to[0])) return String(abs);   // another drive: no relative path to it
  let k = 0;
  while (k < base.length && k < to.length && same(base[k], to[k])) k++;
  const rel = [...base.slice(k).map(() => ".."), ...to.slice(k)].join("/");
  return rel || ".";
}

function openCad() {
  cadFolder = null;
  $("#bench-cad-mesh").value = "";
  $("#bench-cad-chosen").textContent = t("No part folder chosen.");
  $("#bench-cad-units").replaceChildren(...((bench.fields && bench.fields.choices.units) || ["m", "mm", "in"]).map((u) => h("option", { value: u }, u)));
  $("#bench-cad-units").value = "mm";
  $("#bench-cad-errors").hidden = true;
  $("#bench-cad-dialog").showModal();
  browseList($("#bench-cad-browse"), bench.state.folder, { noticeId: "bench-cad",
    folderButton: { key: "part", label: t("Use this part"), title: t("Use this folder (from the FreeCAD exporter) as the part"),
      onclick: (e) => { cadFolder = e.path; $("#bench-cad-mesh").value = ""; $("#bench-cad-chosen").textContent = t("Part folder: {folder}", { folder: relPath(e.path) }); } } });
}

async function addCad(e) {
  e.preventDefault();
  const mesh = $("#bench-cad-mesh").value.trim();
  const errs = $("#bench-cad-errors");
  let fields;
  if (mesh) fields = { mesh, units: $("#bench-cad-units").value };
  else if (cadFolder) fields = { part: relPath(cadFolder) };
  else {
    errs.replaceChildren(h("li", { text: t("Choose a part folder, or type the path of a mesh file.") }));
    errs.hidden = false;
    return;
  }
  $("#bench-cad-dialog").close();
  await add("cad", fields);
}

// -- the 3D view (as view3d.js) ---------------------------------------------------------------------------------------
function initView() {
  const host = $("#bench-editor-view");
  try {
    renderer = new THREE.WebGLRenderer({ antialias: true });
  } catch {
    renderer = false;
    host.replaceChildren(h("p", { class: "view-placeholder" },
      t("The 3D view needs WebGL, which this browser didn't provide. The list of parts and the fields still work.")));
    return;
  }
  renderer.setPixelRatio(window.devicePixelRatio || 1);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.domElement.className = "view-canvas";
  renderer.domElement.setAttribute("role", "img");
  liveAttr(renderer.domElement, "aria-label", () => t("3D view of the idea. Drag to turn, right-drag to pan, scroll to zoom, about the point under the pointer; click a shape to change it. On the selected shape, Ctrl+drag resizes a face, Shift+drag moves it, Ctrl+Shift+drag turns it; H shows handles to drag."));
  scene = new THREE.Scene();
  scene.background = new THREE.Color(theme.color("--watch-bg"));   // the page's theme (app.css)
  theme.onChange(() => { scene.background.set(theme.color("--watch-bg")); if (ed.marker) drawMarker(); requestRender(); });
  const hemi = new THREE.HemisphereLight(0xffffff, 0x8a8f96, 2.0);
  hemi.position.set(0, 0, 1);
  const sun = new THREE.DirectionalLight(0xffffff, 1.6);
  sun.position.set(2, -3, 5);
  scene.add(hemi, sun, sun.target);
  camera = new THREE.PerspectiveCamera(40, 1, 0.01, 200);
  camera.up.set(0, 0, 1);   // MuJoCo's +z is up; before OrbitControls, which reads camera.up once
  camera.position.set(0.5, -2, 0.6);
  controls = new OrbitControls(camera, renderer.domElement);
  controls.addEventListener("change", requestRender);
  // the shapes, and the inlets' and outlets' boxes apart: a turn or zoom is about the shape under the pointer, not a
  // see-through outlet box in front of it (the floor plane where there is none)
  group = new THREE.Group();
  shapes = new THREE.Group();
  rooms = new THREE.Group();
  group.add(shapes, rooms);
  scene.add(group);
  orbit = cursorOrbit(controls, shapes);
  scene.add(new THREE.AxesHelper(0.1));   // the bench origin; +x is the way pieces go

  tip = h("div", { class: "view-tip", hidden: true });
  empty = h("p", { class: "view-placeholder", id: "bench-editor-empty", hidden: true });
  const tools = h("div", { class: "view-tools" },
    liveAttr(h("button", { type: "button", class: "btn", id: "bench-edit-zoom", onclick: () => frame(ed.selected) }, live(() => t("Zoom to selected"))),
      "title", () => t("Zoom in on the selected shape")),
    liveAttr(h("button", { type: "button", class: "btn", id: "bench-edit-frame", onclick: () => frame() }, live(() => t("Frame", { context: "verb" }))),
      "title", () => t("Fit the whole bench in the view")),
    liveAttr(h("button", { type: "button", class: "btn", id: "bench-edit-hide", disabled: true,
      onclick: () => { if (ed.selected) setHidden(withKids(ed.selected), true); } }, live(() => t("Hide"))),
    "title", () => t("Hide the selected part in the view, to reach what's behind it")),
    liveAttr(h("button", { type: "button", class: "btn", id: "bench-edit-show-all", disabled: true, onclick: () => showAll() },
      live(() => t("Show all"))), "title", () => t("Show the hidden parts again")),
    liveAttr(h("button", { type: "button", class: "btn", id: "bench-edit-handles", "aria-pressed": "false",
      onclick: () => setHandles(!handlesOn()) }, live(() => t("Handles"))),
    "title", () => t("Show arrows, squares and rings on the selected shape to drag (H)")));
  host.replaceChildren(renderer.domElement, tools, tip, empty);
  triad = makeTriad(renderer);
  // the selected shape's handles (bench_handles.js): their presses come before the camera's (cursorOrbit, controls)
  handles = attachHandles({ camera, renderer, controls, host, view: () => ed.view, valueOf, setKeys, requestRender,
    meshesOf: (inst) => drawnOf(inst).filter(shown), hidden: (inst) => ed.hidden.has(inst),
    tip: (text, e) => showTip(text, e), onPreview: (on) => { if (selBox) selBox.visible = !on; } });
  setHandles(handlesOn());
  new ResizeObserver(resize).observe(host);
  resize();
  const cv = renderer.domElement;
  cv.addEventListener("webglcontextlost", (e) => {
    e.preventDefault();
    host.replaceChildren(h("p", { class: "view-placeholder", role: "alert" }, t("The 3D view lost its graphics context — reload the page. The fields still work.")));
  });
  cv.addEventListener("pointermove", onMove);
  cv.addEventListener("pointerleave", () => setHover(null));
  cv.addEventListener("pointerdown", (e) => { down = { x: e.clientX, y: e.clientY, button: e.button }; });
  cv.addEventListener("pointerup", onUp);
}

// Whether the selected shape's handles show (the Handles button, or H): off by default, so a press on a shape is the
// camera's; kept for the browser tab (sessionStorage), whichever shape is selected. The Ctrl, Shift and Ctrl+Shift
// drags on the selected shape work either way (bench_handles.js).
const HANDLES_KEY = "scrimmage.bench.handles";
function handlesOn() {
  try { return sessionStorage.getItem(HANDLES_KEY) === "1"; } catch { return false; }
}
function setHandles(on) {
  try { sessionStorage.setItem(HANDLES_KEY, on ? "1" : "0"); } catch { /* private mode: for this view only */ }
  const b = document.querySelector("#bench-edit-handles");
  if (b) b.setAttribute("aria-pressed", String(!!on));
  if (handles) handles.setShown(on);
}

async function loadView() {
  const file = bench.editing;
  const i = shownIdea();
  const key = JSON.stringify([file, bench.idea && bench.idea.merged, i && i.problems]);
  if (!file || key === ed.viewKey) return;
  ed.viewKey = key;
  const seq = ++ed.viewSeq;
  const { status, data } = await api("GET", `/api/bench/view?file=${encodeURIComponent(file)}`);
  if (seq !== ed.viewSeq || !ed.open || bench.editing !== file) return;
  ed.view = status === 200 ? data : {};
  build(ed.view);
  if (ed.framedFor !== file && built.geoms.length + built.boxes.length) { frame(SHAPES); ed.framedFor = file; }
}

// A drawn shape (or a shaft's rod): its mesh in the shapes group, with the selection's outline (its edges in the accent
// color, drawn over everything, shown when selected).
function shapeMesh(geo, rgba, isMesh, pos, quat, instance) {
  const mat = geomMaterial(rgba, isMesh);
  disposables.push(mat);
  const mesh = new THREE.Mesh(geo, mat);
  setPose(mesh, pos, quat);
  mesh.userData.instance = instance;
  const edges = new THREE.EdgesGeometry(geo, 25);
  disposables.push(edges);
  const outline = new THREE.LineSegments(edges, OUTLINE);
  outline.renderOrder = 5;
  outline.visible = false;
  mesh.add(outline);
  mesh.userData.outline = outline;
  shapes.add(mesh);
  return mesh;
}

function clear() {
  for (const d of disposables) d.dispose();
  disposables = [];
  if (group) { shapes.clear(); rooms.clear(); }
  built = { geoms: [], boxes: [], spawns: [], rods: [] };
}

function build(view) {
  clear();
  view = view || {};
  if (renderer) {
    const meshGeoms = (view.meshes || []).map(() => null);
    for (const gd of view.geoms || []) {
      if (gd.rgba && gd.rgba[3] <= 0) continue;
      let geo;
      if (gd.type === "mesh") {
        const m = view.meshes && view.meshes[gd.mesh];
        if (!m) continue;
        if (!meshGeoms[gd.mesh]) { meshGeoms[gd.mesh] = meshGeometry(m); disposables.push(meshGeoms[gd.mesh]); }
        geo = meshGeoms[gd.mesh];
      } else {
        geo = primitive(gd.type, gd.size);
        if (!geo) continue;
        disposables.push(geo);
      }
      built.geoms.push(shapeMesh(geo, gd.rgba, gd.type === "mesh", gd.pos, gd.quat, gd.instance));
    }
    // each shaft with a wheel: a thin rod from a to b (a cylinder, which is along its local z)
    for (const r of view.shafts || []) {
      const a = new THREE.Vector3(...r.a), b = new THREE.Vector3(...r.b);
      const len = a.distanceTo(b);
      if (!(len > 0)) continue;
      const geo = primitive("cylinder", [r.radius, len / 2]);
      disposables.push(geo);
      const q = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 0, 1), b.clone().sub(a).normalize());
      const mid = a.clone().add(b).multiplyScalar(0.5);
      const rod = shapeMesh(geo, ROD_RGBA, false, mid.toArray(), [q.w, q.x, q.y, q.z], r.instance);
      rod.userData.rod = { a, b };
      built.rods.push(rod);
    }
    for (const b of view.boxes || []) {
      const size = b.hi.map((x, k) => Math.max(x - b.lo[k], 1e-4));
      const geo = new THREE.BoxGeometry(...size);
      const color = BOX_COLOR[b.instance.split(".")[0]] || 0x888888;
      const mat = new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.12, depthWrite: false });
      const edges = new THREE.EdgesGeometry(geo);
      const lmat = new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.8 });
      disposables.push(geo, mat, edges, lmat);
      const mesh = new THREE.Mesh(geo, mat);
      mesh.position.set(...b.lo.map((x, k) => x + size[k] / 2));
      mesh.add(new THREE.LineSegments(edges, lmat));
      mesh.userData = { instance: b.instance, box: true, lmat, color };
      mesh.renderOrder = 1;
      if (b.spawn) {
        // an inlet's own box (its `size`: where piece centers appear), solid inside the room; at least 4 mm a side so
        // a 1 mm spawn point shows. A child of the room, not picked on its own (raycasts don't recurse)
        const ssize = b.spawn.hi.map((x, k) => Math.max(x - b.spawn.lo[k], SPAWN_MIN));
        const sgeo = new THREE.BoxGeometry(...ssize);
        const smat = new THREE.MeshBasicMaterial({ color });
        disposables.push(sgeo, smat);
        const sm = new THREE.Mesh(sgeo, smat);
        sm.position.set(...b.spawn.lo.map((x, k) => (x + b.spawn.hi[k]) / 2 - mesh.position.getComponent(k)));
        sm.userData = { spawn: b.instance, size: ssize };
        mesh.add(sm);
        built.spawns.push(sm);
      }
      rooms.add(mesh);
      built.boxes.push(mesh);
    }
  } else {
    // no WebGL: the hooks still list what the view would draw
    for (const gd of view.geoms || []) built.geoms.push({ userData: { instance: gd.instance }, position: { toArray: () => gd.pos } });
    for (const r of view.shafts || []) built.rods.push({ userData: { instance: r.instance } });
    for (const b of view.boxes || []) {
      built.boxes.push({ userData: { instance: b.instance, box: true } });
      if (b.spawn) built.spawns.push({ userData: { spawn: b.instance, size: b.spawn.hi.map((x, k) => Math.max(x - b.spawn.lo[k], SPAWN_MIN)) } });
    }
  }
  if (ed.hovered && !drawnOf(ed.hovered).length) ed.hovered = ed.hoverFrom = null;
  applyHidden();
  if (ed.marker) drawMarker();
  else applyMarks();   // a field focused (or pointed at) before its shape was drawn gets its marker now
  if (ed.open) renderEntries(shownIdea());   // the eye buttons follow what is drawn
  if (empty) {
    const i = shownIdea();
    // an idea with nothing in it (a Blank new idea: the server's `empty`) is told what to add, not that it has errors
    const nothing = !!(i && i.empty);
    const msg = nothing ? t("Nothing here yet. Use Add to put in a wheel, a plate or another shape, an inlet where the pieces come in and an outlet where they should go.")
      : !view.geoms && i && i.problems.some((p) => p.level === "error")
        ? t("No 3D view while the idea has errors: fix them in the fields (the list shows which part).")
        : !(view.geoms || []).length && !(view.boxes || []).length ? t("Nothing to show yet: add a shape.") : "";
    empty.textContent = msg;
    empty.hidden = !msg;
  }
  requestRender();
}

const instances = () => [...new Set(built.geoms.map((g) => g.userData.instance))];

// Fit the bench's bounds in the view (Frame); SHAPES: the shapes and the inlets (the first view of an idea: an outlet
// box can be a meter wide and dwarf the mechanism); or an instance: the selected entry's shapes.
const SHAPES = Symbol("shapes");
function frame(target = null) {
  if (!renderer) return;
  const only = typeof target === "string" ? target : null;
  const bd = ed.view && ed.view.bounds;
  const box = new THREE.Box3();
  if (only) for (const m of drawnOf(only)) { if (shown(m)) box.expandByObject(m); }
  else if (target === SHAPES) {
    for (const m of [...built.geoms, ...built.boxes]) if (!m.userData.instance.startsWith("outlet.")) box.expandByObject(m);
    if (box.isEmpty()) for (const m of built.boxes) box.expandByObject(m);
  } else if (bd) box.set(new THREE.Vector3(...bd.lo), new THREE.Vector3(...bd.hi));
  else for (const m of [...built.geoms, ...built.boxes]) box.expandByObject(m);
  if (box.isEmpty()) return;
  const sphere = box.getBoundingSphere(new THREE.Sphere());
  const r = Math.max(sphere.radius, only ? 0.05 : 0.1) * (only ? 1.6 : target === SHAPES ? 1.15 : 1);
  const fov = THREE.MathUtils.degToRad(camera.fov);
  const fit = Math.min(fov, 2 * Math.atan(Math.tan(fov / 2) * camera.aspect));
  const dist = (r / Math.sin(fit / 2)) * 1.05;
  // from the side (-y), a little ahead and above; a zoom to the selection keeps the direction it is seen from
  const dir = only ? camera.position.clone().sub(controls.target) : new THREE.Vector3(0.35, -1, 0.35);
  if (dir.lengthSq() < 1e-12) dir.set(0.35, -1, 0.35);
  dir.normalize();
  controls.target.copy(sphere.center);
  camera.position.copy(sphere.center).addScaledVector(dir, dist);
  camera.near = Math.max(0.005, dist / 200);
  camera.far = dist * 100 + 50;
  camera.updateProjectionMatrix();
  controls.update();
  requestRender();
}

function resize() {
  if (!renderer) return;
  const host = $("#bench-editor-view");
  const w = Math.max(1, host.clientWidth), hgt = Math.max(1, host.clientHeight);
  renderer.setSize(w, hgt, false);
  renderer.domElement.style.width = "100%";
  renderer.domElement.style.height = "100%";
  camera.aspect = w / hgt;
  camera.updateProjectionMatrix();
  requestRender();
}

function requestRender() {
  if (pending || !renderer) return;
  pending = true;
  requestAnimationFrame(() => { pending = false; renderer.render(scene, camera); if (handles) handles.render(); triad.render(camera); });
}

// The entries highlighted as hovered: the hovered one, and a shaft's wheels and belts with it.
const litSet = () => new Set(ed.hovered ? withKids(ed.hovered) : []);

function updateHighlight() {
  const zoom = document.getElementById("bench-edit-zoom");
  const sel = ed.selected ? drawnOf(ed.selected) : [];
  if (zoom) zoom.disabled = !sel.some(shown);
  const hide = document.getElementById("bench-edit-hide");
  if (hide) hide.disabled = !ed.selected || !withKids(ed.selected).some((k) => drawnOf(k).length && !ed.hidden.has(k));
  const all = document.getElementById("bench-edit-show-all");
  if (all) all.disabled = !ed.hidden.size;
  if (!renderer) return;
  const lit = litSet();
  for (const m of [...built.geoms, ...built.rods]) {
    const inst = m.userData.instance, mat = m.material;
    if (inst === ed.selected) { mat.emissive.copy(SELECTED); mat.emissiveIntensity = lit.has(inst) ? 0.8 : 0.65; }
    else if (lit.has(inst)) { mat.emissive.copy(HOVER); mat.emissiveIntensity = 0.3; }
    else { mat.emissive.setRGB(0, 0, 0); mat.emissiveIntensity = 1; }
    m.userData.outline.visible = inst === ed.selected;
  }
  if (selBox) { scene.remove(selBox); selBox.geometry.dispose(); selBox.material.dispose(); selBox = null; }
  const around = new THREE.Box3();
  for (const m of [...built.geoms, ...built.rods]) if (m.userData.instance === ed.selected && shown(m)) around.expandByObject(m);
  if (!around.isEmpty()) {
    around.expandByScalar(0.006);
    selBox = new THREE.Box3Helper(around, 0x1d6fd6);
    selBox.material.depthTest = false;
    selBox.material.transparent = true;
    selBox.renderOrder = 6;
    scene.add(selBox);
  }
  for (const m of built.boxes) {
    const inst = m.userData.instance;
    m.material.opacity = inst === ed.selected ? 0.3 : lit.has(inst) ? 0.22 : 0.12;
    m.userData.lmat.color.setHex(inst === ed.selected ? 0x1d6fd6 : m.userData.color);
    m.userData.lmat.opacity = inst === ed.selected ? 1 : 0.8;
  }
  if (handles) handles.update(ed.selected);
  requestRender();
}

// Hover `name` (null: nothing), from the list ("list"), the view ("view") or a field's marker ("marker"): its shapes
// are highlighted, and from the view or a marker its row in the list too (the pointer's own row shows its hover
// already).
function setHover(name, from = "view") {
  const by = name ? from : null;
  if (ed.hovered === name && ed.hoverFrom === by) return;
  ed.hovered = name;
  ed.hoverFrom = by;
  if (renderer) renderer.domElement.style.cursor = name && by === "view" ? "pointer" : "";
  if (!name && tip) tip.hidden = true;
  markRowHover();
  updateHighlight();
}
function markRowHover() {
  for (const b of document.querySelectorAll("#bench-entries .bench-entry.hovered")) b.classList.remove("hovered");
  if (!ed.hovered || ed.hoverFrom === "list") return;
  let row = document.querySelector(`#bench-entries [data-entry="${CSS.escape(ed.hovered)}"]`);
  // inside a folded shaft: its folder's row (the entry's own isn't shown)
  const folded = row && row.closest(".bench-sub-entries[hidden]");
  if (folded) row = folded.closest("li[data-item]").querySelector(":scope > .bench-entry-row .bench-entry");
  if (row) row.classList.add("hovered");
}
// A list row's hover: its entry, when something of it is drawn and showing (a piece or run setting has no shape).
function listHover(key) {
  setHover(withKids(key).some((k) => drawnOf(k).some(shown)) ? key : null, "list");
}

const raycaster = new THREE.Raycaster();
const ndc = new THREE.Vector2();
// The shape under the pointer; an inlet or outlet only where no shape is (an outlet box is big and in front).
function hit(e, shapesOnly = false) {
  current();
  const r = renderer.domElement.getBoundingClientRect();
  ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
  raycaster.setFromCamera(ndc, camera);
  const hits = raycaster.intersectObjects([...built.geoms, ...built.rods].filter(shown), false);
  if (hits.length) return hits[0].object.userData.instance;
  if (shapesOnly) return null;
  const boxes = raycaster.intersectObjects(built.boxes.filter(shown), false);
  return boxes.length ? boxes[0].object.userData.instance : null;
}

function onMove(e) {
  if (e.buttons) return;   // orbiting, or dragging a handle
  const target = hit(e);
  setHover(target);
  if (target) showTip(target, e);
}
// The tip beside the pointer (a shape's entry, a handle's hint), or none.
function showTip(text, e) {
  if (!tip) return;
  tip.hidden = !text;
  if (!text) return;
  const r = $("#bench-editor-view").getBoundingClientRect();
  tip.textContent = text;
  tip.style.left = `${e.clientX - r.left + 12}px`;
  tip.style.top = `${e.clientY - r.top + 12}px`;
}

function onUp(e) {
  const d = down;
  down = null;
  if (!d || d.button !== 0 || Math.hypot(e.clientX - d.x, e.clientY - d.y) > CLICK_SLOP) return;
  const target = hit(e);
  if (target) select(target);
}

// The camera and shapes as they are now, though no frame has been drawn since they moved (three.js brings their
// matrices up to date as it draws, and a busy machine draws late): a pick or a place on screen goes by these.
function current() {
  camera.updateMatrixWorld();
  group.updateMatrixWorld();
}

function toScreen(v) {
  current();
  const p = v.clone().project(camera);
  if (p.z < -1 || p.z > 1) return null;
  const r = renderer.domElement.getBoundingClientRect();
  return { x: r.left + ((p.x + 1) / 2) * r.width, y: r.top + ((1 - p.y) / 2) * r.height };
}

// Where an instance shows on screen: the first of its shapes whose middle isn't hidden behind another shape (a rod's
// middle is in its wheels: the first point along it that shows); null when hidden.
function screenPos(name) {
  if (!renderer) return null;
  for (const g of built.geoms.filter((x) => x.userData.instance === name && shown(x))) {
    const p = toScreen(g.getWorldPosition(new THREE.Vector3()));
    if (p && hit({ clientX: p.x, clientY: p.y }, true) === name) return p;
  }
  for (const r of built.rods.filter((x) => x.userData.instance === name && shown(x))) {
    const { a, b } = r.userData.rod;
    for (let k = 1; k < 40; k++) {
      const p = toScreen(a.clone().lerp(b, k / 40));
      if (p && hit({ clientX: p.x, clientY: p.y }, true) === name) return p;
    }
  }
  return null;
}

// -- boot -------------------------------------------------------------------------------------------------------------
function buildDom() {
  const add = h("div", { id: "bench-add", class: "bench-add", role: "group", "aria-labelledby": "bench-add-title" },
    h("h2", { id: "bench-add-title", class: "bench-sub" }, live(() => t("Add"))),
    h("div", { class: "bench-add-buttons" }, ...ADD.map(([section, label]) => h("button", { type: "button", class: "btn",
      dataset: { add: section }, onclick: () => (section === "cad" ? openCad() : add_(section)) }, live(label)))),
    h("p", { id: "bench-editor-missing", class: "hint bench-editor-missing", role: "status", hidden: true }));
  const editor = h("section", { id: "bench-editor", class: "bench-editor", hidden: true, "aria-labelledby": "bench-editor-name" },
    h("header", { class: "bench-editor-head" },
      h("button", { type: "button", class: "btn btn-big", id: "bench-edit-back", onclick: () => closeEditor() }, live(() => t("← Back to the stage"))),
      h("h1", { id: "bench-editor-name", class: "bench-editor-name", tabindex: "-1", text: t("Editing") }),
      // edit, then see what it does: back to the stage and the stage's own Run (its lock, errors and since line)
      h("button", { type: "button", class: "btn btn-big btn-primary", id: "bench-edit-run",
        onclick: () => { closeEditor(); $("#bench-run").click(); } }, live(() => t("Run it"))),
      h("p", { class: "muted bench-editor-help" }, live(() => t("Drag to turn, right-drag to move, scroll to zoom. Click a shape to change it. On it, Ctrl+drag resizes, Shift+drag moves and Ctrl+Shift+drag turns; Handles (H) shows arrows, squares and rings to drag. Every change is saved at once; Undo takes it back.")))),
    h("div", { class: "bench-editor-body" },
      liveAttr(h("nav", { class: "bench-editor-side" }, add,
        h("h2", { class: "bench-sub" }, live(() => t("Parts"))),
        h("ul", { id: "bench-entries", class: "bench-entries" })), "aria-label", () => t("Parts of the idea")),
      h("div", { id: "bench-editor-view", class: "bench-editor-view" }),
      h("aside", { id: "bench-inspector", class: "bench-inspector", dataset: { benchFields: "" }, "aria-labelledby": "bench-inspector-title" },
        h("h2", { id: "bench-inspector-title", class: "bench-inspector-title", tabindex: "-1", text: t("Nothing selected") }),
        h("div", { id: "bench-inspector-body", class: "scroll bench-inspector-body" }))));
  $("#tab-bench").append(editor);

  const units = h("select", { id: "bench-cad-units" });
  const dialog = h("dialog", { id: "bench-cad-dialog", "aria-labelledby": "bench-cad-title" },
    h("form", { method: "dialog", novalidate: true, onsubmit: addCad },
      h("h2", { id: "bench-cad-title" }, live(() => t("Add a CAD part"))),
      h("p", { class: "hint" }, live(() => t("A part folder from the FreeCAD exporter (its wheels can be driven by the bench's shafts), or a mesh file, which stays fixed."))),
      h("div", { class: "field" }, h("label", {}, live(() => t("A part folder"))),
        h("div", { id: "bench-cad-browse", class: "bench-cad-browse" }),
        h("p", { id: "bench-cad-chosen", class: "hint", text: t("No part folder chosen.") })),
      h("div", { class: "field" }, h("label", { for: "bench-cad-mesh" }, live(() => t("or a mesh file (STL or OBJ), its path from the idea's folder"))),
        h("div", { class: "row" }, h("input", { id: "bench-cad-mesh", type: "text", autocomplete: "off", spellcheck: "false", placeholder: "parts/bracket.stl" }),
          h("label", { for: "bench-cad-units", class: "unit" }, live(() => t("drawn in"))), units)),
      h("ul", { id: "bench-cad-errors", class: "error-list", role: "alert", hidden: true }),
      h("div", { class: "dialog-actions" },
        h("button", { type: "button", class: "btn", onclick: () => $("#bench-cad-dialog").close() }, live(() => t("Cancel"))),
        h("button", { type: "submit", class: "btn btn-primary", id: "bench-cad-go" }, live(() => t("Add it"))))));
  document.body.append(dialog);
}
const add_ = (section) => add(section);

export function initEdit() {
  buildDom();
  stageHooks.edit = openEditor;
  onBench(() => { if (ed.open) renderEditor(); });
  const hook = window.__scrimmageBench;
  hook.select = (instance) => { if (ed.open) select(instance); };
  hook.editor = {
    get open() { return ed.open; },
    get selected() { return ed.selected; },
    get hovered() { return ed.hovered; },
    get instances() { return instances(); },
    get boxes() { return built.boxes.map((b) => b.userData.instance); },
    get rods() { return built.rods.map((r) => r.userData.instance); },
    get hidden() { return [...ed.hidden]; },
    get busy() { return ed.busy; },   // adds and renames still waiting for their reply
    get visible() { return [...new Set([...built.geoms, ...built.rods, ...built.boxes].filter(shown).map((m) => m.userData.instance))]; },
    get listHover() { return ed.hoverFrom === "list" ? ed.hovered : null; },
    get rowHovered() { const b = document.querySelector("#bench-entries .bench-entry.hovered"); return b ? b.dataset.entry : null; },
    get lit() { const lit = litSet(); return [...new Set([...built.geoms, ...built.rods, ...built.boxes].filter((m) => shown(m) && lit.has(m.userData.instance)).map((m) => m.userData.instance))]; },
    get spawns() { return built.spawns.map((m) => ({ instance: m.userData.spawn, size: m.userData.size })); },
    get outlined() { return [...new Set(built.geoms.filter((g) => g.userData.outline && g.userData.outline.visible).map((g) => g.userData.instance))]; },
    screenPos,
    get background() { return scene ? `#${scene.background.getHexString()}` : null; },
    get marker() { return ed.marker && { instance: ed.marker.instance, kind: ed.marker.kind, axis: ed.marker.axis }; },
    get markerDir() { return ed.marker ? ed.marker.dir || null : null; },
    get markerEnds() { return markerEnds(); },
    get triad() { return !!(triad && triad.drawn); },
    get triadLabels() { return triad ? triad.labels : null; },
    get triadColors() { return triad ? triad.colors : null; },
    get markerColor() { return markerColor(); },
    get handleColors() { return handles ? handles.colors : []; },
    pivot: () => { const p = orbit && orbit.pivot(); return p ? p.toArray() : null; },
    drawnAt: (instance) => {   // where its first shape or rod is drawn now (a drag's preview too)
      const m = [...built.geoms, ...built.rods].find((x) => x.userData.instance === instance);
      if (!m || !m.isObject3D) return null;
      m.updateMatrixWorld(true);
      return new THREE.Vector3().setFromMatrixPosition(m.matrixWorld).toArray();
    },
    posOf: (instance) => { const g = built.geoms.find((x) => x.userData.instance === instance); return g ? g.position.toArray() : null; },
    get handles() { return handles ? handles.list : []; },
    get dragLabel() { return handles ? handles.label : null; },
    get settling() { return !!(handles && handles.settling); },
    handleTo: (i, amount) => (handles ? handles.handleTo(i, amount) : null),
    pickHandle: (x, y) => (handles ? handles.pickAt(x, y) : null),
    toScreen: (p) => { const s = renderer ? toScreen(new THREE.Vector3(...p)) : null; return s ? [s.x, s.y] : null; },
    get target() { return controls ? controls.target.toArray() : null; },
    get cameraPos() { return camera ? camera.position.toArray() : null; },
    lookFrom: (dir) => {   // the camera from direction `dir` of its target, as far away as it is
      if (!camera) return;
      const d = camera.position.distanceTo(controls.target);
      camera.position.copy(controls.target).addScaledVector(new THREE.Vector3(...dir).normalize(), d);
      controls.update();
      requestRender();
    },
  };
  window.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && ed.open && !document.querySelector("dialog[open]") && !(e.target && e.target.tagName === "INPUT")) closeEditor();
    // H turns the handles on or off, unless it is typed into a box
    const typing = e.target && (/^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName) || e.target.isContentEditable);
    if ((e.key === "h" || e.key === "H") && ed.open && !typing && !e.ctrlKey && !e.metaKey && !e.altKey
        && !document.querySelector("dialog[open]")) {
      e.preventDefault();
      setHandles(!handlesOn());
    }
  });
  render();
}
