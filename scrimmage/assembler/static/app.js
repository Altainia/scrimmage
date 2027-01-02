// The assembler page: talks to the local server (see the docstring of scrimmage/assembler/server.py for the
// API contract), keeps the shared store, and re-renders the library, tree, inspector and status bar.
//
// Events other modules (the 3D view, Task 6) use, all on `window`:
//   scrimmage:state        detail {state}     a new document state was applied
//   scrimmage:view         detail {view}      /api/robot/view was reloaded (store.view)
//   scrimmage:selected     detail {name}      the selected instance changed (null = none)
//   scrimmage:pick-mount   detail {active}    the Add dialog wants a mount clicked in 3D (active false = stop)
//   scrimmage:mount-picked detail {name}      the 3D view reports a clicked mount "<instance>.<mount>"
//   scrimmage:hover        detail {name, source}  an instance is hovered in the tree or the 3D view (null = none)
//   scrimmage:tab          detail {tab}       the shown tab changed ("robot" | "scenario" | "drive" | "bench" | "part" |
//                                             "test" | "measure")
//   scrimmage:code         detail {state}     the robot code panel loaded /api/robot/code (code.js)
// The 3D view (view3d.js, loaded on its own so a WebGL failure can't break the page) selects a part with
// select(name) and sets store.view3d once it is running.

import { renderLibrary, initLibrary, openAddIdea } from "./library.js";
import { renderTree } from "./tree.js";
import { renderInspector, placeErrors } from "./inspector.js";
import { units } from "./units.js";
import "./firstrun.js";   // asks for Units and Language once, over whatever page opens
import { i18n, t, tn } from "./i18n.js";
import { theme } from "./theme.js";
import { settings } from "./settings.js";
import { baseName, lastSep } from "./paths.js";

settings.useWords({      // settings.js's own words, in the Language (it can't import i18n.js)
  unreachable: () => t("can't reach the editor (is scrimmage edit still running?)"),
  answered: (status) => t("the server answered {status}", { status }),
});

// The hash carries the token and the tab: "#token=…" or "#scenario&token=…" ("#robot&token=…", "#drive&token=…").
const hashParams = () => new URLSearchParams(location.hash.slice(1));
const token = hashParams().get("token") || "";
// a Bench idea to put on the robot (the Bench tab's Put on a robot…): read once, before setTab rewrites the hash
const addBench = hashParams().get("add_bench");
if (addBench) {   // and taken out of the link at once, so a reload doesn't open Add for it again
  const rest = hashParams();
  rest.delete("add_bench");
  history.replaceState(null, "", `#${rest.toString().replace(/=(?=&|$)/g, "")}`);
}
// a Bench fit to shoot from (the Fit dialog's Use on a robot…, #188): likewise read once and taken out at once
const useFit = hashParams().get("use_fit");
if (useFit) {
  const rest = hashParams();
  rest.delete("use_fit");
  history.replaceState(null, "", `#${rest.toString().replace(/=(?=&|$)/g, "")}`);
}
export const sessionToken = () => token;

// Whether this page may leave its file for another (Open ▾, a chooser, a New form, a way back): one question when
// the Robot tab (robotHoldsRefused) or the Scenario tab (scenario.js holdsRefused, the check its own opens use) still
// shows a change it refused.
export async function mayLeave() {
  const robot = await robotHoldsRefused();
  let scenario = false;
  try { scenario = await (await import("./scenario.js")).holdsRefused(); } catch { /* it failed to load: it holds nothing */ }
  return !(robot || scenario) || askLeave({ robot, scenario });
}

// Whether the Robot tab still shows a change it refused, which leaving would drop: the box being typed in commits
// first (its blur) and queued edits finish; then the last edit, undo or redo was refused (store.lastErrors: the
// server's answer, not in the file), or a box still holds text it refused before sending ("Enter a number.", a unit
// of the other system: the box stays dirty). The file's own errors (store.state.errors: a robot file with errors is
// editable, #183) are in the file, so they don't count. scenario.js canOpen asks it too.
export async function robotHoldsRefused() {
  const act = document.activeElement;
  if (act && act !== document.body && $("#tab-robot").contains(act)) act.blur();
  await serial(async () => {});
  return !!(store.lastErrors.length || $("#tab-robot [data-dirty]"));
}

// Asks whether to leave and drop the refused change of the tabs named ({robot, scenario}: true for each that holds
// one): true for Drop it and open, false for Cancel (or Escape).
export function askLeave({ robot = false, scenario = false }) {
  const d = $("#leave-dialog");
  const which = robot && scenario ? "both" : robot ? "robot" : "scenario";
  for (const el of d.querySelectorAll("[data-leave]")) el.hidden = el.dataset.leave !== which;
  return new Promise((resolve) => {
    const done = (go) => {
      d.removeEventListener("close", onClose);
      $("#leave-cancel").onclick = null;
      resolve(go);
    };
    const onClose = () => done(d.returnValue === "go");
    d.returnValue = "";
    d.addEventListener("close", onClose);
    $("#leave-cancel").onclick = () => d.close("");
    d.showModal();
  });
}

export const store = {
  state: null,      // /api/robot/state
  library: null,    // /api/robot/library
  view: null,       // /api/robot/view
  selected: null,   // selected instance name
  pendingSelect: null,  // select this instance once a state that has it arrives (after add/rename)
  lastErrors: [],   // errors from the last rejected edit/undo/redo, [{field, message}]
  view3d: false,    // the 3D view is running (WebGL available)
};

export const $ = (sel, root = document) => root.querySelector(sel);

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "text") el.textContent = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "dataset") Object.assign(el.dataset, v);
    else if (v === true) el.setAttribute(k, "");
    else el.setAttribute(k, v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

// -- server ------------------------------------------------------------------------------------
export async function api(method, path, body) {
  const headers = { "X-Scrimmage-Token": token };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let res;
  try {
    res = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch (e) {
    return { status: 0, data: { ok: false, errors: [{ field: "status", message: t("can't reach the assembler (is scrimmage edit still running?)") }] } };
  }
  let data;
  try { data = await res.json(); } catch { data = {}; }
  if (!data || typeof data !== "object") data = {};
  if (res.status !== 200 && !(data.errors && data.errors.length)) {
    data = { ok: false, errors: [{ field: "status", message: data.error || t("the server answered {status}", { status: res.status }) }] };
  }
  return { status: res.status, data };
}

// A file from the server as a Blob (the token goes in the header, so <img src> can't fetch it directly).
// Returns {status, blob} (blob null when the request failed).
export async function apiFile(path) {
  try {
    const res = await fetch(path, { headers: { "X-Scrimmage-Token": token } });
    return { status: res.status, blob: res.ok ? await res.blob() : null };
  } catch {
    return { status: 0, blob: null };
  }
}

// -- tabs ----------------------------------------------------------------------------------------
// The Robot tab is this file's; the Scenario tab (scenario.js) registers itself with registerTab when a
// scenario is open, the Test tab (test.js) when a test is open, the Drive tab (drive.js) always:
// {renderTop(), undo(), redo(), onShow(), onHide()?}.
// The bar is in groups, the same on every page: Bench | Part · Setup · Test | Robot · Scenario · Drive | Measure.
// A tab of another file (the part's Setup and Test on the part's page, the Part tab on its test's page) is linked
// (linkTab): pressing it opens that file, the way Test it and the old back button did, rather than showing a panel.
const TABS = ["bench", "part", "setup", "test", "robot", "scenario", "drive", "measure"];
const tabHooks = {};
const linked = {};      // tab -> what pressing it does (it opens another file)
let tab = "robot";

export function currentTab() { return tab; }

// A divider before each group that has a tab showing, after the first; a group with none showing is hidden.
export function markGroups() {
  let first = true;
  for (const g of document.querySelectorAll(".tabs .tab-group")) {
    const shown = [...g.querySelectorAll(".tab")].some((b) => !b.hidden);
    g.hidden = !shown;
    g.classList.toggle("tab-group-sep", shown && !first);
    if (shown) first = false;
  }
}

export function linkTab(name, go) {
  linked[name] = go;
  const btn = $(`#tab-btn-${name}`);
  btn.hidden = false;
  btn.classList.add("tab-linked");
  markGroups();
}

export function registerTab(name, hooks) {
  tabHooks[name] = hooks;
  $(`#tab-btn-${name}`).hidden = false;
  markGroups();
  const want = hashParams();
  // a tab the link asks for opens; a scenario or a test opens on its own tab unless the link asks for another one
  if (want.has(name) || ((name === "scenario" || name === "test") && !TABS.some((x) => want.has(x)))) setTab(name);
}

export function setTab(name, { focus = false } = {}) {
  if (name !== "robot" && !tabHooks[name]) name = "robot";
  const changed = name !== tab;
  if (changed && tabHooks[tab] && tabHooks[tab].onHide) tabHooks[tab].onHide();
  tab = name;
  for (const x of TABS) {
    const btn = $(`#tab-btn-${x}`);
    btn.setAttribute("aria-selected", String(x === tab));
    btn.tabIndex = x === tab ? 0 : -1;
    btn.classList.toggle("active", x === tab);
    $(`#tab-${x}`).hidden = x !== tab;
  }
  if (focus) $(`#tab-btn-${tab}`).focus();
  history.replaceState(null, "", `#${tab}${token ? `&token=${encodeURIComponent(token)}` : ""}`);
  renderTop();
  if (changed) {
    if (tabHooks[tab] && tabHooks[tab].onShow) tabHooks[tab].onShow();
    window.dispatchEvent(new CustomEvent("scrimmage:tab", { detail: { tab } }));
  }
}

function initTabs() {
  for (const x of TABS) $(`#tab-btn-${x}`).addEventListener("click", () => (linked[x] ? linked[x]() : setTab(x)));
  $(".tabs").addEventListener("keydown", (e) => {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) return;
    const shown = TABS.filter((x) => !$(`#tab-btn-${x}`).hidden);
    let k = shown.indexOf(tab);
    if (e.key === "ArrowLeft") k = (k + shown.length - 1) % shown.length;
    else if (e.key === "ArrowRight") k = (k + 1) % shown.length;
    else k = e.key === "Home" ? 0 : shown.length - 1;
    e.preventDefault();
    if (linked[shown[k]]) $(`#tab-btn-${shown[k]}`).focus();     // another file's: Enter or Space opens it
    else setTab(shown[k], { focus: true });
  });
  window.addEventListener("hashchange", () => {
    const want = hashParams();
    const name = TABS.find((x) => want.has(x));
    if (name && name !== tab) setTab(name);
  });
}

// The file path and Undo/Redo in the top bar belong to the shown tab.
export function renderTop() {
  if (tab !== "robot" && tabHooks[tab]) { tabHooks[tab].renderTop(); return; }
  const s = store.state;
  if (!s) return;
  showPath(s.display_path || s.path || "", s.path || "");
  $("#undo").disabled = !s.can_undo || s.read_only;
  $("#redo").disabled = !s.can_redo || s.read_only;
}

export function showPath(shown, full) {
  const slash = lastSep(shown);
  $("#file-path").replaceChildren(h("strong", { text: shown.slice(slash + 1) }),
    ...(slash >= 0 ? [h("span", { class: "dir", text: "  " + t("in {folder}", { folder: shown.slice(0, slash + 1) }) })] : []));
  $("#file-path").title = full;
}

function tabUndo() { return tab !== "robot" && tabHooks[tab] ? tabHooks[tab].undo() : undo(); }
function tabRedo() { return tab !== "robot" && tabHooks[tab] ? tabHooks[tab].redo() : redo(); }

// Our own edits' versions, so a version we didn't make reads as an outside change.
const ownVersions = new Set();

// This page's own robot changes that don't go through mutate(): Setup's robot boxes (/api/robot/edit), a scenario
// opened here (a Run all line, Drive's Save as scenario…), the Scenario tab's edits, undo and redo, which make the
// robot the scenario's config, and a team folder set in Settings, which reads the robot again. ownRobot(request, key) waits for the request (an api() promise) and takes its
// answer's data[key], the robot version it left, as ours. A robot state that arrives while one is under way, before
// its answer, is held until the answers are in: the notice shows only when a version none of them made came (#410).
let owning = 0;
let held = [];
export async function ownRobot(request, key = "robot_version") {
  owning++;
  try {
    const res = await request;
    const v = res.status === 200 && res.data ? res.data[key] : undefined;
    if (typeof v === "number") ownVersions.add(v);
    return res;
  } finally {
    if (--owning === 0 && held.length) {
      const outside = held.some((v) => !ownVersions.has(v));
      held = [];
      if (outside) { outsideChange(); renderAll(); }
    }
  }
}

function outsideChange() {
  notice(t("The robot changed outside this page (the file was edited, or another tab), so it was reloaded. Undo history starts again from here."), "info");
  store.lastErrors = [];
}
let chain = Promise.resolve();
let busy = 0;

export function serial(fn) {
  const run = chain.then(fn, fn);
  chain = run.catch(() => {});
  return run;
}

async function mutate(path, body, opts = {}) {
  if (!store.state) return { ok: false, errors: [] };
  if (store.state.read_only) {
    notice(t("This config is read-only: {why}", { why: store.state.read_only_reason }), "warn");
    return { ok: false, errors: [] };
  }
  busy++; renderSaved();
  try {
    const { status, data } = await api("POST", path, { version: store.state.version, ...body });
    if (status === 200 && data.ok) {
      ownVersions.add(data.version);
      store.lastErrors = [];
      await refreshState();
      return { ok: true, version: data.version, data };
    }
    const errors = data.errors && data.errors.length ? data.errors
      : [{ field: "status", message: data.error || t("request failed ({status})", { status }) }];
    if (status === 409) {
      // stale version, file changed on disk, or read-only: reload and say why
      notice(errors.map((e) => e.message).join("; "), "warn");
      store.lastErrors = [];
      await refreshState(true);
      return { ok: false, errors, conflict: true };
    }
    store.pendingSelect = null;
    store.lastErrors = errors;
    if (!opts.ownErrors) {   // else the caller shows them itself (the Add dialog) and clears them when done
      renderErrors();
      renderStatus();
      const shown = document.querySelector("#inspector .field-msgs .error");
      if (shown) shown.scrollIntoView({ block: "nearest" });
    }
    return { ok: false, errors };
  } finally {
    busy--; renderSaved();
  }
}

// One edit: {op, ...fields} plus the current version. Edits run one at a time, in order.
// opts.ownErrors: the caller displays the errors itself, so they don't go to lastErrors.
// `fields` may be a function, called when the edit runs (after earlier queued edits), for payloads built
// from the current state.
export function edit(op, fields, opts = {}) {
  return serial(() => mutate("/api/robot/edit", { op, ...(typeof fields === "function" ? fields() : fields) }, opts));
}
// Another robot-document write (the robot code panel's POST /api/robot/code), run in order with the edits and
// counted as this page's own change; same answer shape and opts as edit().
export function post(path, fields, opts = {}) {
  return serial(() => mutate(path, typeof fields === "function" ? fields() : fields, opts));
}
// undo(version): undo only while the robot is still at `version` (the server refuses it otherwise), for a caller
// that checked the version itself (the start picker's Cancel); without one, the version this page last saw.
export function undo(version) { return serial(() => mutate("/api/robot/undo", version === undefined ? {} : { version })); }
export function redo() { return serial(() => mutate("/api/robot/redo", {})); }

async function refreshState(force = false) {
  const { status, data } = await api("GET", "/api/robot/state");
  if (status === 200) applyState(data, force);
}
// Another view's answer is about robot `version` (GET /api/robot/code): when the long poll hasn't brought that
// version yet (another tab's edit, a moment ago), take the state now, so the next edit goes with the version the page
// shows and isn't refused as a conflict.
export async function catchUp(version) {
  if (store.state && Number.isInteger(version) && version > store.state.version) await refreshState();
}

// The library is asked for again whenever it may have changed on disk: the server doesn't watch part folders (#218).
// An answer the same as the one shown changes nothing (store.library stays the same object, so renderLibrary draws
// nothing); an answer overtaken by a newer request is dropped.
let librarySeq = 0, libraryText = null;
async function loadLibrary() {
  const seq = ++librarySeq;
  const { status, data } = await api("GET", "/api/robot/library");
  if (seq !== librarySeq) return;
  if (status === 200) {
    const text = JSON.stringify(data);
    if (text === libraryText) return;
    libraryText = text;
    store.library = data;
    renderAll();
  } else notice(t("Couldn't load the parts library: {why}", { why: data.errors[0].message }), "error", "library-load");
}
export { loadLibrary };

// A part folder added, fixed or exported again (the FreeCAD exporter, the Part tab or the Bench tab in another
// window) shows when the student comes back to this page: the window gets focus back, or the browser tab shows
// again. A burst of them (focus and visibilitychange come together; a window manager may send several) is one
// request, made once they stop for LIBRARY_SETTLE_MS; one that comes while a request is out asks once more after it.
const LIBRARY_SETTLE_MS = 250;
let libraryTimer = null, libraryLoading = null, libraryAgain = false;
function reloadLibrarySoon() {
  clearTimeout(libraryTimer);
  libraryTimer = setTimeout(async () => {
    libraryTimer = null;
    if (libraryLoading) { libraryAgain = true; return; }
    do {
      libraryAgain = false;
      libraryLoading = loadLibrary();
      try { await libraryLoading; } finally { libraryLoading = null; }
    } while (libraryAgain);
  }, LIBRARY_SETTLE_MS);
}
function watchLibrary() {
  window.addEventListener("focus", reloadLibrarySoon);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) reloadLibrarySoon(); });
}

let viewSeq = 0;
async function loadView() {
  const seq = ++viewSeq;
  const { status, data } = await api("GET", "/api/robot/view");
  if (seq !== viewSeq) return;   // a newer state already asked for a newer view
  store.view = status === 200 ? data : {};
  window.dispatchEvent(new CustomEvent("scrimmage:view", { detail: { view: store.view } }));
  renderAll();
}

function applyState(s, force = false) {
  const prev = store.state;
  if (prev && s.version === prev.version && s.path === prev.path && !force) return;
  // an older state than the one shown: a refreshState() answer (Units or Language changed) overtaken by the long
  // poll's newer one. Taking it would show the old robot until the next change, with the poll already waiting past
  // the newer version (#415). The server's robot version only goes up (another file opened here takes a higher one),
  // and the newer state, made after this one, is in the new words too.
  if (prev && s.version < prev.version) return;
  // busy: our own edit's state can arrive by the long poll before the edit's response does; a new version with the
  // same robot (a scenario opened from this page bumps it) isn't an outside edit; one that arrives during ownRobot()
  // waits for its answer
  const robotText = (x) => JSON.stringify([x.path, x.parts, x.other_sections]);
  if (prev && s.version !== prev.version && !ownVersions.has(s.version) && !busy && robotText(s) !== robotText(prev)) {
    if (owning) held.push(s.version);
    else outsideChange();
  }
  if (prev && s.path !== prev.path) store.lastErrors = [];   // another robot: the last one's refusal went with it
  store.state = s;
  const oldSelected = store.selected;
  const names = new Set(s.parts.map((p) => p.name));
  if (store.pendingSelect && names.has(store.pendingSelect)) store.selected = store.pendingSelect;
  store.pendingSelect = null;
  if (store.selected && !names.has(store.selected)) store.selected = null;
  if (!store.selected && s.parts.length) store.selected = s.parts[0].name;
  renderAll();
  window.dispatchEvent(new CustomEvent("scrimmage:state", { detail: { state: s } }));
  if (store.selected !== oldSelected) {
    window.dispatchEvent(new CustomEvent("scrimmage:selected", { detail: { name: store.selected } }));
  }
  if (!prev || s.version !== prev.version || force) loadView();
}

async function pollLoop() {
  for (;;) {
    const since = store.state ? `?since=${store.state.version}` : "";
    const { status, data } = await api("GET", "/api/robot/state" + since);
    if (status === 200) {
      setConnected(true);
      applyState(data);
    } else {
      setConnected(false, data.errors && data.errors[0] && data.errors[0].message);
      await new Promise((r) => setTimeout(r, status === 403 ? 10000 : 2000));
    }
  }
}

let connected = null;
function setConnected(ok, why) {
  if (connected === ok) return;
  connected = ok;
  if (!ok) notice(t("Lost contact with the assembler: {why}. Retrying…", { why: why || t("no answer") }), "error", "conn");
  else dismiss("conn");
  renderSaved();
}

// -- selection ---------------------------------------------------------------------------------
export function select(name, render = true) {
  if (name !== null && store.state && !store.state.parts.some((p) => p.name === name)) return false;
  if (store.selected === name) return true;
  store.selected = name;
  if (render) renderAll();
  window.dispatchEvent(new CustomEvent("scrimmage:selected", { detail: { name } }));
  return true;
}

// -- notices ------------------------------------------------------------------------------------
export function notice(text, kind = "info", id = null) {
  noticeBox(h("span", { text }), kind, id);
}
// A notice holding `body` (a node: a list, a button) in place of a line of text; returns it. `keep`: an info notice
// that stays until dismissed (else it goes after 10 s, as notice()'s do).
export function noticeBox(body, kind = "info", id = null, { keep = false } = {}) {
  const box = $("#notices");
  if (id) dismiss(id);
  const el = h("div", { class: `notice notice-${kind}`, role: kind === "error" ? "alert" : "status", dataset: id ? { id } : {} },
    body,
    h("button", { type: "button", class: "btn btn-small btn-ghost", "aria-label": t("Dismiss"), onclick: () => el.remove() }, "×"));
  box.append(el);
  while (box.children.length > 4) box.firstChild.remove();
  if (kind === "info" && !keep) setTimeout(() => el.remove(), 10000);
  return el;
}
function dismiss(id) {
  for (const el of document.querySelectorAll(`#notices [data-id="${id}"]`)) el.remove();
}

// -- rendering ----------------------------------------------------------------------------------
function renderAll() {
  const s = store.state;
  if (!s) return;
  const shown = s.display_path || s.path || "";
  renderTop();
  $("#inspector-title").textContent = store.selected ? t("Inspector · {name}", { name: store.selected }) : t("Inspector");
  const banner = $("#readonly-banner");
  banner.hidden = !s.read_only;
  banner.textContent = s.read_only ? t("Read-only: {why}", { why: s.read_only_reason }) : "";
  document.body.classList.toggle("read-only", !!s.read_only);
  $("#other-path").textContent = shown;
  $("#other-text").textContent = s.other_sections.trim() || t("(none)");
  renderLibrary(store);
  renderTree(store);
  renderInspector(store);
  renderErrors();
  renderStatus();
}

// Every error and warning lands somewhere: beside its field when the inspector shows that field,
// otherwise in the messages list above the status bar. None is dropped.
function renderErrors() {
  const s = store.state;
  if (!s) return;
  const errors = [...s.errors, ...store.lastErrors];
  const leftover = placeErrors(store, errors, s.warnings);
  const box = $("#messages");
  box.replaceChildren();
  const add = (e, kind) => {
    const m = /^([A-Za-z0-9_]+)\/(.+)$/.exec(e.field || "");
    const inst = m && s.parts.some((p) => p.name === m[1]) ? m[1] : null;
    box.append(h("div", { class: `message message-${kind}`, role: kind === "error" ? "alert" : null },
      h("span", { class: "message-kind", text: kind === "error" ? t("Error") : t("Warning") }),
      inst ? h("button", { type: "button", class: "linklike", onclick: () => select(inst), text: inst }) : null,
      h("span", { text: inst ? String(e.message).replace(/^parts\[\d+\] '[^']*': /, "") : e.message })));
  };
  // a [shooter] mistake is shown in the Shooter section (shooter.js), beside its field, while the section shows
  const inShooter = (e) => String(e.field || "").startsWith("[shooter]/") && $("#shooter") && !$("#shooter").hidden;
  for (const e of leftover.errors) if (!inShooter(e)) add(e, "error");
  for (const w of leftover.warnings) add(w, "warning");
  box.hidden = !box.children.length;
  window.dispatchEvent(new CustomEvent("scrimmage:errors"));
}

function renderSaved() {
  const el = $("#saved");
  if (!el) return;
  if (connected === false) { el.textContent = t("Not connected"); el.className = "saved saved-bad"; return; }
  if (!store.state) return;
  if (store.state.read_only) { el.textContent = t("Read-only"); el.className = "saved saved-warn"; return; }
  if (busy) { el.textContent = t("Saving…"); el.className = "saved saved-busy"; return; }
  if (store.lastErrors.length) {
    el.textContent = t("Last change not saved (see the error)");
    el.className = "saved saved-bad";
    return;
  }
  el.textContent = t("✓ All changes saved");
  el.className = "saved saved-ok";
}

function renderStatus() {
  const s = store.state;
  renderSaved();
  $("#mass").textContent = s.mass_kg == null ? t("Mass: —")
    : t("Mass: {mass} {unit}", { mass: units.number(units.toDisplay(s.mass_kg, "mass"), 1), unit: units.name("mass") });
  $("#cg").textContent = cgText(s.com);
  $("#cg").title = s.com ? t("The robot's center of gravity at its start pose, from the floor at the frame's center") : "";
  $("#counts").textContent = s.bodies == null ? ""
    : `${tn("{count} body", "{count} bodies", s.bodies)} · ${tn("{count} joint", "{count} joints", s.joints)}`;
  const ne = s.errors.length + store.lastErrors.length, nw = s.warnings.length;
  const parts = [];
  if (ne) parts.push(tn("{count} error", "{count} errors", ne));
  if (nw) parts.push(tn("{count} warning", "{count} warnings", nw));
  $("#problems").textContent = parts.length ? parts.join(" · ") : t("No problems");
  $("#problems").className = `stat ${ne ? "stat-bad" : nw ? "stat-warn" : "stat-ok"}`;
}
export { renderErrors, renderStatus };

// "CG: 12.2 in up, 0.8 in forward" (or "310 mm up, 20 mm forward": to 0.1 in or 1 mm, about today's 1 cm) from the
// state's com, with ", 1.2 in left" (or right) when the rounded value isn't 0. Each side comes from the rounded value.
const CG_DECIMALS = { in: 1, mm: 0 };
export function cgText(com) {
  if (!com) return "";
  const u = units.name("length"), d = CG_DECIMALS[u] ?? 2;
  const r = (v) => Number(units.toDisplay(v, "length").toFixed(d)) || 0;     // || 0: -0 reads as 0
  const m = (v) => `${Math.abs(r(v)).toFixed(d)} ${u}`;
  const p = { up: m(com.height), along: m(com.forward), side: m(com.left) };
  const side = r(com.left), back = r(com.forward) < 0;
  if (!side) return back ? t("CG: {up} up, {along} back", p) : t("CG: {up} up, {along} forward", p);
  if (side < 0) return back ? t("CG: {up} up, {along} back, {side} right", p) : t("CG: {up} up, {along} forward, {side} right", p);
  return back ? t("CG: {up} up, {along} back, {side} left", p) : t("CG: {up} up, {along} forward, {side} left", p);
}

// -- helpers shared by the library and inspector ------------------------------------------------
export function stockMeta(name) {
  return store.library ? store.library.stock.find((s) => s.name === name) || null : null;
}

function normPath(p) {
  return String(p || "").replace(/\\/g, "/").replace(/\/part\.toml$/, "").replace(/\/+$/, "").replace(/^\.\//, "");
}
export function folderMeta(path) {
  if (!store.library) return null;
  const want = normPath(path);
  return store.library.folders.find((f) => normPath(f.path) === want) || null;
}
// The library's entry for a Bench idea file (a [[part]] `bench`, as the robot file names it), or null.
export function ideaMeta(path) {
  if (!store.library) return null;
  const want = normPath(path);
  return (store.library.ideas || []).find((f) => normPath(f.path) === want) || null;
}

// Mounts of an instance: from the 3D view when it has them, else from the library metadata.
export function mountsOf(part) {
  const v = store.view;
  if (v && v.mounts && v.instances && v.instances.includes(part.name)) {
    return v.mounts.filter((m) => m.name.startsWith(part.name + ".")).map((m) => m.name.slice(part.name.length + 1));
  }
  const meta = part.stock ? stockMeta(part.stock) : folderMeta(part.path);
  return meta ? [...meta.mounts] : [];
}

// [{instance, mounts: ["inst.mount", ...], bodies: ["inst.body", ...]}] for every part except `exclude` and
// what attaches to it. A body named like a mount is left out: the mount wins.
export function attachGroups(exclude = null) {
  const s = store.state;
  if (!s) return [];
  const below = exclude ? descendants(exclude) : new Set();
  return s.parts.filter((p) => p.name !== exclude && !below.has(p.name))
    .map((p) => {
      const mounts = mountsOf(p);
      const bodies = ((s.part_bodies || {})[p.name] || []).filter((b) => !mounts.includes(b));
      return { instance: p.name, mounts: mounts.map((m) => `${p.name}.${m}`), bodies: bodies.map((b) => `${p.name}.${b}`) };
    });
}

export function descendants(name) {
  const out = new Set();
  const parts = store.state ? store.state.parts : [];
  let grew = true;
  while (grew) {
    grew = false;
    for (const p of parts) {
      const parent = p.attach ? String(p.attach).split(".")[0] : null;
      if (parent && (parent === name || out.has(parent)) && !out.has(p.name) && p.name !== name) {
        out.add(p.name); grew = true;
      }
    }
  }
  return out;
}

// Fill an attach <select>: an optional "root" choice, then one optgroup per instance with its mounts and bodies.
export function fillAttachSelect(select, groups, current, { allowRoot = false } = {}) {
  select.replaceChildren();
  if (allowRoot) select.append(h("option", { value: "" }, t("Nothing (this is the robot's root part)")));
  let found = current === null || current === undefined || current === "" ? allowRoot : false;
  for (const g of groups) {
    const og = h("optgroup", { label: g.instance });
    if (!g.mounts.length && !g.bodies.length) og.append(h("option", { disabled: true, value: "" }, t("(nothing to attach to)")));
    for (const [list, what] of [[g.mounts, "mount"], [g.bodies, "body"]]) {
      for (const o of list) {
        og.append(h("option", { value: o }, what === "mount" ? t("{name}  (mount)", { name: o }) : t("{name}  (body)", { name: o })));
        if (o === current) found = true;
      }
    }
    select.append(og);
  }
  if (current && !found) select.append(h("option", { value: current }, current));
  select.value = current || (allowRoot ? "" : select.querySelector("option:not([disabled])")?.value || "");
}

export function fmt(v) {
  if (typeof v !== "number" || !isFinite(v)) return v === null || v === undefined ? "" : String(v);
  return String(+v.toPrecision(10));
}

// A number box for a measure (units.js kinds): it shows `si` in the chosen units and remembers it, and
// readMeasure gives back that exact SI value while the text is still what it showed (so a box saved without being
// changed, beside one that was, writes what the file had), null for an empty box, else what units.parse makes of
// the text: SI, or {error} saying what to type.
export function showMeasure(el, si, kind) {
  el.value = el.dataset.shown = units.shown(si, kind);
  if (typeof si === "number" && isFinite(si)) el.dataset.si = String(si); else delete el.dataset.si;
  return markUnits(el, kind);
}
// A box typed in a units kind: it notes the kind and the system it shows, so typedText() can convert its text.
export function markUnits(el, kind) {
  if (kind) { el.dataset.unitsKind = kind; el.dataset.unitsSys = units.system; }
  return el;
}
// A box's text to carry across a redraw. After a Units change (the box was drawn in another system) what is half
// typed is converted, not read again in the new units: "4" typed in inches comes back "101.6" in millimeters; a
// box still showing its value shows it again in the new units. Text that isn't a value yet stays as typed.
export function typedText(el) {
  const { unitsKind: kind, unitsSys: sys } = el.dataset;
  if (!kind || !sys || sys === units.system) return el.value;
  if (el.dataset.si !== undefined && el.value.trim() === el.dataset.shown) return units.shown(Number(el.dataset.si), kind);
  return carryText(el.value, kind, sys);
}
// `text` typed in `from`, in the setting now (units.convert), from what the student typed: a text this made and
// nobody has typed over since is converted again from the original, so switching back and forth doesn't drift
// (0.5 kg is 1.1023 lb, which would come back 0.49999 kg). Typing again starts from the new text.
let carried = null;   // {kind, sys, text: what the last conversion showed, orig, origSys: what was typed, and in}
export function carryText(text, kind, from) {
  const again = carried && carried.kind === kind && carried.sys === from && carried.text === text;
  const orig = again ? carried.orig : text, origSys = again ? carried.origSys : from;
  const out = origSys === units.system ? orig : units.convert(orig, kind, origSys);
  carried = { kind, sys: units.system, text: out, orig, origSys };
  return out;
}
// The same for a box kept on the page across a Units change (a picker's): its text converted in place.
export function convertTyped(el) {
  const text = typedText(el);
  if (el.dataset.unitsKind) el.dataset.unitsSys = units.system;
  if (text !== el.value) el.value = text;
  return el;
}
// Where the selection goes in a box redrawn with `text` (`sel`: the old box's {text, start, end, dir}): where it was
// while the text is the same; when the redraw changed the text (a Units change converts it, an undo or another tab's
// edit shows a new number), all of it if all was selected (still there to type over), else the caret at its end.
// Offsets into the old text would select part of a number ("830" selected becomes "32." of "32.677" in inches, and
// typing then keeps "677"). For setSelectionRange(...).
export function keptSelection(sel, text) {
  if (text === sel.text) return [sel.start, sel.end, sel.dir || "none"];
  if (sel.text.length && sel.start === 0 && sel.end === sel.text.length) return [0, text.length, sel.dir || "none"];
  return [text.length, text.length, "none"];
}
export function readMeasure(el, kind) {
  const text = el.value.trim();
  if (text === "") return null;
  if (el.dataset.si !== undefined && text === el.dataset.shown) return Number(el.dataset.si);
  return units.parse(text, kind);
}
export const measureError = (v) => (v !== null && typeof v === "object" ? v.error : null);
// The length unit in words, for a hint or an aria label ("in inches", "Offset x (millimeters)")
export function lengthWords() {
  const u = units.name("length");
  return u === "in" ? t("inches") : u === "mm" ? t("millimeters") : u;
}

// A Grip picker's entry for a pad with no grip set (the Part and Test tabs; scrimmage/blocks/run_notes.py DEFAULT_GRIP_NOTE)
export const defaultGrip = () => t("Default — 1.0 (MuJoCo's default; the larger of pad and piece applies)");
export const UNIT = { "kg*m^2": "kg·m²", deg: "°", "N*m/rad": "N·m/rad" };

// -- settings menu ------------------------------------------------------------------------------
// The header's Settings menu: one row per setting, Units and Theme each a group of [data-setting][data-value]
// buttons, Language a drop-down. A change applies at once here and, through settings.js's poll, in every other open
// editor. Language's choices are the catalogs the server has (i18n.languages), each named in its own language (a
// drop-down, so a long list fits; a native one already jumps by typed letters). Theme's are System (the computer's
// light or dark mode), Light and Dark (theme.js).
const SETTINGS = {
  units: { now: () => units.system, set: (v) => units.set(v), onChange: units.onChange },
  language: { now: () => i18n.lang, set: (v) => i18n.setLanguage(v), onChange: i18n.onChange },
  theme: { now: () => theme.choice, set: (v) => theme.setTheme(v), onChange: theme.onChange },
};

// Recent, beside Start page: what was opened lately (but what is open), each with its kind; a click opens it, so going
// back to an earlier session, part or test never needs the start page.
// The Open menu's New items: [key, chooser group, what, words]
const NEW_ITEMS = [
  ["session", "bench", null, () => t("New idea session…")], ["part", "part", null, () => t("New part from CAD…")],
  ["test", "test", null, () => t("New test…")], ["robot", "robot", null, () => t("New robot…")],
  ["scenario", "robot", "scenario", () => t("New scenario…")], ["measure", "measure", null, () => t("New measurement…")],
];
let newRobot = null;      // the open robot file, offered first for a new test or scenario

function recentMenu(openPath) {
  const btn = $("#recent-btn"), menu = $("#recent-menu");
  const same = (a, b) => a && b && a.replace(/[\\/]+$/, "") === b.replace(/[\\/]+$/, "");
  const show = (open) => { menu.hidden = !open; btn.setAttribute("aria-expanded", String(open)); };
  btn.hidden = false;
  btn.addEventListener("click", async () => {
    if (!menu.hidden) { show(false); return; }
    const [{ data }, start] = await Promise.all([api("GET", "/api/app/state"), import("./start.js")]);
    const items = (data.recent || []).filter((r) => !same(r.path, openPath));
    menu.replaceChildren(...(items.length ? items.map((r) => h("button", { type: "button", class: "recent-item", role: "menuitem",
      dataset: { recent: r.path }, title: r.path, onclick: () => go(r.path) },
    h("span", { class: "start-kind" }, start.kindText(r.kind)), h("strong", { text: baseName(r.path) }),
    h("span", { class: "start-dir", text: t("in {folder}", { folder: start.dirOf(r.path) }) })))
      : [h("p", { class: "start-hint", text: t("Nothing else opened lately.") })]),
    h("button", { type: "button", class: "recent-item recent-browse", id: "open-browse", role: "menuitem",
      onclick: () => { show(false); import("./chooser.js").then((m) => m.openBrowse()); } }, h("strong", { text: t("Browse…") })),
    // New…: any kind of file from any page (the open group's tab isn't a chooser)
    ...NEW_ITEMS.map(([key, group, what, words], i) => h("button", { type: "button", class: `recent-item${i ? "" : " recent-browse"}`,
      role: "menuitem", dataset: { new: key }, onclick: () => { show(false); import("./chooser.js").then((m) => m.openNew(group, what, { robot: newRobot })); } },
    h("span", { text: words() }))));
    show(true);
  });
  document.addEventListener("click", (e) => { if (!menu.hidden && !e.target.closest(".recent-wrap")) show(false); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !menu.hidden) { show(false); btn.focus(); } });
  async function go(path) {
    show(false);
    if (!(await mayLeave())) return;
    const { status, data } = await api("POST", "/api/app/open", { path });
    if (status === 200 && data.ok) {
      location.hash = `token=${encodeURIComponent(token)}`;
      location.reload();
      return;
    }
    const why = (data.errors && data.errors[0] && data.errors[0].message) || t("the server answered {status}", { status });
    notice(status === 409 ? t("Can't switch right now: {why}", { why }) : why, "error");
  }
}

function initSettings() {
  const btn = $("#settings-btn"), menu = $("#settings-menu");
  const show = (open) => { menu.hidden = !open; btn.setAttribute("aria-expanded", String(open)); };
  btn.addEventListener("click", () => show(menu.hidden));
  document.addEventListener("click", (e) => { if (!menu.hidden && !e.target.closest(".settings-wrap")) show(false); });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !menu.hidden) { show(false); btn.focus(); }
  });
  const change = async (setting, value) => {
    const why = await SETTINGS[setting].set(value);
    if (why) notice(t("Couldn't change the setting: {why}", { why }), "error");
    renderSettings();
  };
  menu.addEventListener("click", (e) => {
    const b = e.target.closest("[data-setting]");
    if (b) change(b.dataset.setting, b.dataset.value);
  });
  $("#settings-language").addEventListener("change", (e) => change("language", e.target.value));
  for (const s of Object.values(SETTINGS)) s.onChange(renderSettings);
  renderSettings();
}

function renderSettings() {
  const select = $("#settings-language");
  const tags = Object.keys(i18n.languages);
  if ([...select.options].map((o) => o.value).join() !== tags.join()) {
    select.replaceChildren(...tags.map((tag) => {
      const o = document.createElement("option");
      Object.assign(o, { value: tag, textContent: i18n.languages[tag], lang: tag });
      return o;
    }));
  }
  select.value = SETTINGS.language.now();
  $("#settings-theme-label").textContent = t("Theme");      // (a Language change calls this too)
  const themes = { system: t("System", { context: "theme" }), light: t("Light", { context: "theme" }),
    dark: t("Dark", { context: "theme" }) };
  for (const b of $("#settings-theme").children) b.textContent = themes[b.dataset.value];
  for (const b of document.querySelectorAll("#settings-menu [data-setting]")) {
    b.setAttribute("aria-pressed", String(SETTINGS[b.dataset.setting].now() === b.dataset.value));
  }
}

// -- boot ---------------------------------------------------------------------------------------
function onKey(e) {
  const mod = e.ctrlKey || e.metaKey;
  if (!mod || e.altKey || e.defaultPrevented) return;   // defaultPrevented: the block editor did it itself
  const k = e.key.toLowerCase();
  const el = e.target;
  const typing = el && (el.tagName === "TEXTAREA" || (el.tagName === "INPUT" && !["checkbox", "button", "radio"].includes(el.type)));
  if (typing || document.querySelector("dialog[open]")) return;   // let text boxes keep their own undo
  if (startShown) return;   // the start page edits nothing: undo would act on a document out of sight
  if (k === "z" && !e.shiftKey) { e.preventDefault(); tabUndo(); }
  else if ((k === "z" && e.shiftKey) || k === "y") { e.preventDefault(); tabRedo(); }
}

// -- start page and modes ------------------------------------------------------------------------
// The server holds one thing at a time: "robot" (today's tabs), "bench" (an idea session), "part" (a CAD import or a
// plugin part folder: the Part tab), "measure" (a measurement file: the Measure tab) or "start" (nothing: the tab bar's
// groups are all choosers, over a page of cards that open them, start.js). The mode only changes when something is
// opened or made (the page then reloads).
let startShown = false;
// The Robot tab's "Import CAD…": the New part from CAD form in a dialog, the part going in parts/ next to the robot
// config `cadFor`.
export function importCad(cadFor) { return import("./chooser.js").then((m) => m.openCadImport(cadFor)); }
async function showStartPage() {
  startShown = true;
  document.body.classList.add("on-start");
  for (const name of ["robot", "drive"]) $(`#tab-btn-${name}`).hidden = true;   // choosers like the rest (chooserTabs)
  for (const b of document.querySelectorAll(".tabs .tab")) b.setAttribute("aria-selected", "false");
  $("#start-page").hidden = false;
  $("#file-path").replaceChildren(h("strong", { text: t("Nothing open yet") }));
  try {
    const m = await import("./start.js");
    await m.showStart($("#start-page"));
  } catch (e) {
    console.error(e);
    notice(t("The start page failed to load: {why}", { why: e.message || e }), "error");
  }
}

function bootBench() {
  // the Bench tab shows at once; bench.js, loaded on its own so a failure there reports itself instead of a blank
  // page, registers its real hooks in place of these
  registerTab("bench", { renderTop() {}, undo() {}, redo() {}, onShow() {} });
  setTab("bench");
  import("./bench.js").then((m) => m.initBench()).catch((e) => {
    console.error(e);
    notice(t("The Bench tab failed to load: {why}", { why: e.message || e }), "error");
  });
}

function bootPart() {
  // like the Bench tab: shown at once, part.js registers its real hooks when it has loaded
  registerTab("part", { renderTop() {}, undo() {}, redo() {}, onShow() {} });
  setTab("part");
  import("./part.js").then((m) => m.initPart()).catch((e) => {
    console.error(e);
    notice(t("The Part tab failed to load: {why}", { why: e.message || e }), "error");
  });
}

function bootTest() {
  // like the Bench tab: shown at once, test.js registers its real hooks when it has loaded
  registerTab("test", { renderTop() {}, undo() {}, redo() {}, onShow() {} });
  registerTab("setup", { renderTop() {}, undo() {}, redo() {}, onShow() {} });
  import("./test.js").then((m) => m.initTest()).catch((e) => {
    console.error(e);
    notice(t("The Test tab failed to load: {why}", { why: e.message || e }), "error");
  });
}

function bootMeasure() {
  // like the Bench tab: shown at once, measure.js registers its real hooks when it has loaded
  registerTab("measure", { renderTop() {}, undo() {}, redo() {}, onShow() {} });
  setTab("measure");
  import("./measure.js").then((m) => m.initMeasure()).catch((e) => {
    console.error(e);
    notice(t("The Measure tab failed to load: {why}", { why: e.message || e }), "error");
  });
}

function bootRobot() {
  initLibrary();
  import("./view3d.js").then((m) => m.initView()).catch((e) => {
    console.error(e);
    $("#view").replaceChildren(h("p", { class: "view-placeholder" }, t("The 3D view failed to load: {why}", { why: e.message || e })));
  });
  const library = loadLibrary();
  watchLibrary();
  if (addBench) library.then(() => addBenchIdea(addBench));
  if (useFit) useBenchFit(useFit);
  pollLoop();
  // the inspector keeps what is half typed (renderInspector); the warnings and the inspection are the server's words,
  // in the Units setting, so they are asked for again
  units.onChange(() => { renderAll(); refreshState(true); });
  // likewise; the library's part docs and the state's errors and read-only reason are the server's words, so they
  // are asked for again in the new language
  i18n.onChange(() => { renderAll(); loadLibrary(); refreshState(true); });
  // the Scenario tab: loaded on its own (like the 3D view) so a failure there can't break the Robot tab
  import("./scenario.js").then((m) => m.initScenario()).catch((e) => {
    console.error(e);
    notice(t("The Scenario tab failed to load: {why}", { why: e.message || e }), "error");
  });
  // the robot code panel (in the Robot tab, beside the 3D view), likewise
  import("./code.js").then((m) => m.initCode()).catch((e) => {
    console.error(e);
    notice(t("The robot code panel failed to load: {why}", { why: e.message || e }), "error");
  });
  // the Shooter section, under the inspector, likewise
  import("./shooter.js").then((m) => m.initShooter()).catch((e) => {
    console.error(e);
    notice(t("The Shooter section failed to load: {why}", { why: e.message || e }), "error");
  });
  // the Inspection section, under the inspector, likewise
  import("./inspection.js").then((m) => m.initInspection()).catch((e) => {
    console.error(e);
    notice(t("The Inspection section failed to load: {why}", { why: e.message || e }), "error");
  });
  // the Drive tab, likewise
  import("./drive.js").then((m) => m.initDrive()).catch((e) => {
    console.error(e);
    notice(t("The Drive tab failed to load: {why}", { why: e.message || e }), "error");
  });
}

// The Bench tab's Put on a robot… opened this robot for `path` (the idea file's absolute path): its Add dialog, once
// the robot's state is here too. The library lists the idea (it is in the robot's folder or a folder below it).
async function addBenchIdea(path) {
  for (let k = 0; !store.state && k < 600; k++) await new Promise((r) => setTimeout(r, 50));
  const s = store.state;
  if (!s) return;
  const same = (a, b) => String(a || "").replace(/\\/g, "/") === String(b || "").replace(/\\/g, "/");
  const entry = ((store.library && store.library.ideas) || []).find((x) => same(x.file, path));
  if (s.read_only) notice(t("Can't add the Bench idea: {why}", { why: s.read_only_reason }), "warn");
  else if (!entry) notice(t("Can't add the Bench idea {path}: the parts library doesn't list it.", { path }), "warn");
  else if (entry.error || entry.why_not) notice(t("Can't add the Bench idea: {why}", { why: entry.error || entry.why_not }), "warn");
  else openAddIdea(entry);
}

// The Fit dialog's Use on a robot… opened this robot for the Bench fit at `path` (absolute): once the robot's state is
// here, its [shooter] shoots from the fit (the Launcher's source Bench fit, the path written from the robot's folder:
// one edit, one Undo), and the Launcher part of the Shooter section opens on it. A refusal shows there and in a notice.
async function useBenchFit(path) {
  for (let k = 0; !store.state && k < 600; k++) await new Promise((r) => setTimeout(r, 50));
  const s = store.state;
  if (!s) return;
  if (s.read_only) { notice(t("Can't use the Bench fit: {why}", { why: s.read_only_reason }), "warn"); return; }
  const r = await edit("shooter", { action: "source", to: "fit", path });
  import("./shooter.js").then((m) => m.showLauncher()).catch((e) => console.error(e));
  if (r.ok) notice(t("The shooter now shoots from the Bench fit {path}. Undo takes it back.", { path: (store.state.shooter_settings?.launcher?.fit) || path }));
  else if (!r.conflict) notice(t("Can't use the Bench fit: {why}", { why: (r.errors[0] && r.errors[0].message) || t("no reason given") }), "warn");
}

// The part was opened from a robot (the library's Import CAD…): "Back to the robot" opens that robot config again; one
// opened from a test, "Back to the test"; and a test the Part tab's Test it made, "Back to the part" (its import).
const BACK_WORDS = { robot: () => t("Back to the robot"), test: () => t("Back to the test"), part: () => t("Back to the part") };
function backButton(back) {
  const btn = $("#back-robot");
  btn.hidden = false;
  const words = BACK_WORDS[back.kind] || BACK_WORDS.robot;
  btn.removeAttribute("data-i18n");   // worded here (and again on a language change, with its title)
  const title = () => { btn.textContent = words(); btn.title = t("Open {path} again", { path: back.display_path }); };
  title();
  i18n.onChange(title);
  btn.addEventListener("click", async () => {
    btn.disabled = true;
    if (back.via_test_it) {   // back to the test Test it made: Test it again (a motor given since gets an ID)
      const part = await import("./part.js");
      await part.testIt();
      btn.disabled = false;   // still here: Test it said why not
      return;
    }
    await openOther(back.path);
    btn.disabled = false;     // still here: it said why not
  });
}

// Open another file in this page (the server swaps what it holds) and reload on it, on its own first tab; a notice
// says why not when it can't.
async function openOther(path) {
  if (!(await mayLeave())) return;
  const { status, data } = await api("POST", "/api/app/open", { path });
  if (status === 200 && data.ok) {
    location.hash = `token=${encodeURIComponent(token)}`;
    location.reload();
    return;
  }
  const why = (data.errors && data.errors[0] && data.errors[0].message) || t("the server answered {status}", { status });
  notice(status === 409 ? t("Can't switch right now: {why}", { why }) : why, "error");
}

// On a part's page: its Setup and Test tabs are Test it (it makes the stand-in and the test the first time), and once
// the test is made, the stand-in robot's Robot and Drive tabs too; each opens the test on that tab.
function partTestTabs(partTest) {
  const go = (name) => async () => {
    const part = await import("./part.js");
    await part.testIt({ tab: name });
  };
  for (const name of ["setup", "test"]) linkTab(name, go(name));
  if (partTest.exists) {
    for (const name of ["robot", "drive"]) linkTab(name, go(name));
    $("#tab-standin").hidden = false;
  }
}

async function boot() {
  window.__scrimmage = {
    mode: null,
    get state() { return store.state; },
    get lastErrors() { return store.lastErrors; },
    get selected() { return store.selected; },
    get view() { return store.view; },
    select: (name) => select(name),
    store,
    get tab() { return tab; },
    setTab: (name) => setTab(name),
    render: () => renderAll(),      // tests: a redraw (as a state arriving does) at a moment they choose
  };
  if (!token) {
    notice(t("This page needs the link scrimmage edit printed (it carries a #token=…). Open that link."), "error");
  }
  initTabs();
  $("#undo").addEventListener("click", () => tabUndo());
  $("#redo").addEventListener("click", () => tabRedo());
  document.addEventListener("keydown", onKey);
  // the settings before any tab renders (settings.js, through units.load): the unit table, without which values show
  // in SI, and the language's catalog
  const [{ status, data }] = await Promise.all([api("GET", "/api/app/state"), units.load()]);
  initSettings();
  units.watch();
  if (units.warning) notice(units.warning, "warn", "settings-warning");
  units.onWarning((text) => notice(text, "warn", "settings-warning"));
  let made = null;      // the folders a New form made before the page reloaded here (start.js MADE_NOTICE)
  try { made = sessionStorage.getItem("scrimmage-new-notice"); sessionStorage.removeItem("scrimmage-new-notice"); } catch { made = null; }
  if (made) notice(made, "info");
  const mode = status === 200 ? data.mode : "robot";   // without an answer, behave as before (it reports its own errors)
  window.__scrimmage.mode = mode;
  store.appPath = data.display_path || data.path || "";
  if (mode === "start") {
    showStartPage();
  } else if (mode === "bench") {
    $("#tab-btn-robot").hidden = true;
    $("#tab-btn-drive").hidden = true;
    bootBench();
  } else if (mode === "part") {
    $("#tab-btn-robot").hidden = true;
    $("#tab-btn-drive").hidden = true;
    // back to the test Test it made is its Test tab; back to a robot stays a button
    if (data.back && !data.back.via_test_it) backButton(data.back);
    bootPart();
    if (data.part_test) partTestTabs(data.part_test);
  } else if (mode === "measure") {
    $("#tab-btn-robot").hidden = true;
    $("#tab-btn-drive").hidden = true;
    bootMeasure();
  } else {
    bootRobot();
    if (data.test) bootTest();   // a test file is open: its robot is the robot document
    // a test Test it made: its part is the Part tab
    if (data.back && data.back.kind === "part") linkTab("part", () => openOther(data.back.path));
    else if (data.back) backButton(data.back);
    if (data.standin) $("#tab-standin").hidden = false;     // the test's robot is the stand-in, not the team's
    // the robot (or scenario) names a team folder this computer hasn't set: a dialog asks where it is
    if (data.needs_folder) import("./chooser.js").then((m) => m.openTeamFolders());
  }
  newRobot = mode === "robot" && !data.test ? data.path : null;
  recentMenu(data.path);
  chooserTabs(newRobot);
  $("#settings-team-folders").addEventListener("click", () => import("./chooser.js").then((m) => m.openTeamFolders()));
  markGroups();
}

// Every group shows on every page: a group with no tab showing yet gets its first tab(s) as choosers (chooser.js),
// which list that kind of file and open the one picked. `robot`: the open robot file (a new test offers it first).
function chooserTabs(robot) {
  const shown = (name) => !$(`#tab-btn-${name}`).hidden;
  const offer = (name, group) => {
    if (shown(name)) return;
    linkTab(name, async () => (await import("./chooser.js")).openChooser(group, { tab: name, robot }));
    $(`#tab-btn-${name}`).setAttribute("aria-haspopup", "dialog");
  };
  offer("bench", "bench");
  offer("part", "part");          // a part's page has its own; a test of the team's robot has none
  offer("test", "test");          // a robot's page (no test open), a bench's, a measurement's
  if (!shown("robot") && !shown("drive")) offer("robot", "robot");
  offer("measure", "measure");
}

boot();
