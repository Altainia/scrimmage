// The parts library (left column) and the "Add part" dialog.

import { $, h, api, edit, store, attachGroups, fillAttachSelect, importCad, loadLibrary, notice, renderErrors, renderStatus, stockMeta } from "./app.js";
import { i18n, t } from "./i18n.js";
import { kindWord } from "./inspector.js";
import { browseList } from "./start.js";

const GROUP_ORDER = ["Chassis", "Drivetrain", "Mechanisms"];
// A stock group's name (parts/stock's `group`, a key) in words
const groupWord = (g) => (g === "Chassis" ? t("Chassis") : g === "Drivetrain" ? t("Drivetrain") : g === "Mechanisms" ? t("Mechanisms") : g);
const slotsLine = (slots) => (Object.keys(slots).length
  ? t("Slots: {slots}", { slots: Object.entries(slots).map(([k, v]) => `${k} (${kindWord(v)})`).join(", ") }) : t("No device slots"));
const mountsLine = (mounts) => (mounts.length ? t("Mounts: {mounts}", { mounts: mounts.join(", ") }) : t("No mounts"));
const endsLine = (inlets, outlets) => t("Inlets: {inlets}; outlets: {outlets}",
  { inlets: inlets.length ? inlets.join(", ") : t("none"), outlets: outlets.length ? outlets.join(", ") : t("none") });
let rendered = { library: null, readOnly: null, lang: null };
let form = null;            // {key, node}: the Add folder… form, kept across redraws while read-only and language stay
let adding = null;          // {source: {stock}, {path} or {bench}, title} while the dialog is open
let picking = false;
let dialogErrors = null;  // the lastErrors array the dialog is showing

export function renderLibrary(st) {
  const lib = st.library;
  const ro = !!(st.state && st.state.read_only);
  if (rendered.library === lib && rendered.readOnly === ro && rendered.lang === i18n.lang) return;
  rendered = { library: lib, readOnly: ro, lang: i18n.lang };
  const root = $("#library");
  if (!lib) { root.replaceChildren(h("p", { class: "empty" }, t("Loading parts…"))); return; }
  // A redraw (the library read again when the page gets focus, #218) keeps what the student was doing: the scroll,
  // the open Details, the focused button and the Add folder… form as it is (its half-typed path, its explorer).
  const kept = { scroll: root.scrollTop, open: new Set([...root.querySelectorAll(".lib-item[data-key] > details[open]")]
    .map((d) => d.parentElement.dataset.key)), focus: null };
  const active = document.activeElement;
  if (active && root.contains(active)) {
    const item = active.closest(".lib-item[data-key]");
    kept.focus = item && active.matches(".lib-item-head button") ? item.dataset.key : null;
  }
  const formKey = `${ro}|${i18n.lang}`;
  if (!form || form.key !== formKey) form = { key: formKey, node: folderForm(ro) };
  // the form leaves the page for a moment (it moves into the new section), which takes the focus from its box
  const inForm = active && form.node.contains(active) ? active : null;
  const caret = inForm && typeof inForm.selectionStart === "number" ? [inForm.selectionStart, inForm.selectionEnd, inForm.selectionDirection] : null;

  const groups = new Map(GROUP_ORDER.map((g) => [g, []]));
  for (const s of lib.stock) {
    if (!groups.has(s.group)) groups.set(s.group, []);
    groups.get(s.group).push(s);
  }
  const out = [];
  for (const [g, items] of groups) {
    if (!items.length) continue;
    out.push(h("section", { class: "lib-group" },
      h("h3", { class: "lib-group-title" }, groupWord(g)),
      h("ul", { class: "lib-list" }, items.map((s) => libItem({
        title: s.name, kind: "stock", doc: s.doc, note: s.note,
        meta: [slotsLine(s.slots), mountsLine(s.mounts)],
        source: { stock: s.name }, ro,
      })))));
  }
  const folders = lib.folders || [];
  out.push(h("section", { class: "lib-group" },
    h("h3", { class: "lib-group-title" }, t("Part folders")),
    folders.length
      ? h("ul", { class: "lib-list" }, folders.map((f) => libItem({
        title: f.name, kind: "folder", doc: f.path, error: f.error,
        meta: f.error ? [] : [slotsLine(f.slots), mountsLine(f.mounts)],
        source: { path: f.path }, cad: f.cad || null, ro,
      })))
      : h("p", { class: "empty empty-small" }, t("No part folders found next to this config (folders holding a part.toml).")),
    h("div", { class: "lib-import" },
      h("button", { type: "button", class: "btn btn-small", id: "lib-import-cad", disabled: ro || !(st.state && st.state.path),
        title: ro ? t("This config is read-only") : t("Make part folders from a CAD file"), onclick: () => importCad(st.state.path) }, t("Import CAD…")),
      h("p", { class: "hint" }, t("Make part folders from a STEP, STL or OBJ file. They go in the parts folder next to this config."))),
    form.node));
  const ideas = lib.ideas || [];
  const shared = new Set(ideas.filter((i, n) => ideas.findIndex((j) => j.name === i.name) !== n).map((i) => i.name));
  if (ideas.length) {     // a robot with no Bench ideas near it shows the library as before
    out.push(h("section", { class: "lib-group" },
      h("h3", { class: "lib-group-title" }, t("Bench ideas")),
      h("ul", { class: "lib-list" }, ideas.map((i) => libItem({
        title: i.name, kind: "idea", doc: i.path, error: i.error || i.why_not,
        meta: i.error ? [] : [slotsLine(i.slots), endsLine(i.inlets, i.outlets)],
        source: { bench: i.path }, ro, file: shared.has(i.name) ? i.path : null,
      }))),
      h("p", { class: "hint" }, t("Ideas from the Bench tab: files next to this config, in its folders and in added folders."))));
  }
  root.replaceChildren(...out);
  for (const li of root.querySelectorAll(".lib-item[data-key]")) {
    const d = li.querySelector(":scope > details");
    if (d && kept.open.has(li.dataset.key)) d.open = true;
    if (kept.focus === li.dataset.key) li.querySelector(".lib-item-head button").focus({ preventScroll: true });
  }
  if (inForm && inForm.isConnected) {
    inForm.focus({ preventScroll: true });
    if (caret) inForm.setSelectionRange(...caret);
  }
  root.scrollTop = kept.scroll;
}

// `file`: an idea's path, when another idea has its name (the button says which)
function libItem({ title, kind, doc, note, meta, error, source, cad = null, ro, file = null }) {
  const label = kind === "folder" ? t("{name} (folder)", { name: title })
    : kind === "idea" ? (file ? t("{name} (Bench idea {path})", { name: title, path: file }) : t("{name} (Bench idea)", { name: title }))
      : title;
  const why = kind === "idea" ? error : t("This folder's part.toml has an error");
  return h("li", { class: "lib-item", dataset: { key: `${kind}:${source.stock || source.path || source.bench}` } },
    h("div", { class: "lib-item-head" },
      h("span", { class: "lib-name", text: title }),
      h("button", {
        type: "button", class: "btn btn-small btn-primary-soft", disabled: ro || !!error,
        "aria-label": t("Add {name}", { name: label }), title: error ? why : t("Add a {name}", { name: title }),
        onclick: () => openAdd(source, title, cad),
      }, t("Add"))),
    doc ? h("p", { class: "lib-doc", text: doc }) : null,
    error ? h("p", { class: "error", text: error }) : null,
    meta.length || note ? h("details", { class: "lib-more" },
      h("summary", {}, t("Details")),
      note ? h("p", { text: note }) : null,
      meta.map((m) => h("p", { class: "muted", text: m }))) : null);
}

function folderForm(ro) {
  const input = h("input", { id: "folder-path", placeholder: t("../parts or /path/to/parts"), autocomplete: "off", spellcheck: "false", disabled: ro });
  const err = h("p", { class: "error", hidden: true });
  const box = h("div", { class: "folder-browse", hidden: true });
  const form = h("form", {
    class: "folder-form", onsubmit: async (e) => {
      e.preventDefault();
      err.hidden = true;
      const path = input.value.trim();
      if (!path) { err.textContent = t("Type a folder path first."); err.hidden = false; return; }
      const { status, data } = await api("POST", "/api/robot/folder", { path });
      if (status === 200 && data.ok) { notice(t("Added part folder {path}", { path }), "info"); await loadLibrary(); }
      else { err.textContent = data.errors.map((x) => x.message).join("; "); err.hidden = false; }
    },
  },
  h("label", { for: "folder-path" }, t("Add folder…")),
  input,
  h("div", { class: "row" },
    h("button", { type: "button", id: "folder-browse", class: "btn btn-small", disabled: ro, title: t("Find the folder instead of typing its path"),
      onclick: () => { if (box.hidden) { box.hidden = false; browseFor(box, input); } else box.hidden = true; } }, t("Browse…")),
    h("button", { type: "submit", class: "btn btn-small", disabled: ro }, t("Add folder"))),
  h("p", { class: "hint" }, t("A folder of part folders, or one part folder. Relative to the config file; remembered for this session.")),
  box, err);
  return form;
}

// The folder explorer under Add folder…: a folder picked (or the one shown) goes in the path box, ready to add.
function browseFor(box, input) {
  const use = (path) => { input.value = path; box.hidden = true; input.focus(); };
  const typed = input.value.trim();   // a typed relative path is from the config file, not where Scrimmage started
  browseList(box, /^([/\\]|[A-Za-z]:)/.test(typed) ? typed : null, { onShown: () => box.scrollIntoView({ block: "nearest" }), noticeId: "folder-browse",
    folderButton: { key: "useFolder", label: t("Use this folder"), title: t("Add this folder's parts"), onclick: (e) => use(e.path) },
    footer: (data) => h("div", { class: "start-buttons" },
      h("button", { type: "button", class: "btn btn-small", dataset: { useFolderHere: "1" }, onclick: () => use(data.dir) }, t("Use the folder shown")),
      h("button", { type: "button", class: "btn btn-small btn-ghost", onclick: () => { box.hidden = true; } }, t("Close"))) });
}

// -- Add dialog ---------------------------------------------------------------------------------
export function uniqueName(base) {
  base = String(base).split("/").pop().toLowerCase().replace(/[^a-z0-9_]+/g, "_").replace(/^_+|_+$/g, "") || "part";
  if (/^[0-9]/.test(base)) base = "p" + base;
  const taken = new Set((store.state ? store.state.parts : []).map((p) => p.name));
  if (!taken.has(base)) return base;
  for (let i = 2; ; i++) if (!taken.has(`${base}_${i}`)) return `${base}_${i}`;
}

// The stock chassis's root body ("drive.chassis", the name from the library): a part made from a CAD file sits where
// the CAD has it there.
function chassisRoot(groups) {
  const meta = stockMeta("chassis");
  const parts = store.state ? store.state.parts : [];
  for (const p of [...parts.filter((x) => !x.attach), ...parts]) {
    const g = meta && p.stock === "chassis" && groups.find((x) => x.instance === p.name);
    const body = g && g.bodies.find((b) => b === `${p.name}.${meta.root_body}`);
    if (body) return body;
  }
  return null;
}

// What the CAD hangs a part from an import on ({import_id, attach: "<part>.<body>"}), as an attach target in this
// robot: "<instance>.<body>" when a part from the same import with that name is in it, else null.
function cadTarget(groups, cad) {
  if (!cad || !cad.attach) return null;
  const [part, body] = cad.attach.split(".");
  for (const p of store.state ? store.state.parts : []) {
    if (!p.cad || p.cad.import_id !== cad.import_id || p.cad.part !== part) continue;
    const g = groups.find((x) => x.instance === p.name);
    if (g && g.bodies.includes(`${p.name}.${body}`)) return `${p.name}.${body}`;
  }
  return null;
}

function defaultAttach(groups, cad) {
  if (cad && (cadTarget(groups, cad) || chassisRoot(groups))) return cadTarget(groups, cad) || chassisRoot(groups);
  const root = store.state && store.state.parts.find((p) => !p.attach);
  const g = groups.find((x) => root && x.instance === root.name) || groups[0];
  if (!g) return "";
  return g.mounts.find((o) => o.endsWith(".top")) || g.mounts[0] || g.bodies[0] || "";
}

// The Add dialog for a Bench idea (an entry of the library's ideas, app.js ideaMeta)
export function openAddIdea(entry) {
  if (entry) openAdd({ bench: entry.path }, entry.name);
}

function openAdd(source, title, cad = null) {
  if (!store.state || store.state.read_only) return;
  adding = { source, title };
  const dlg = $("#add-dialog");
  $("#add-source").textContent = source.stock ? t("Stock part: {name}", { name: source.stock })
    : source.bench ? t("Bench idea: {path}", { path: source.bench }) : t("Part folder: {path}", { path: source.path });
  $("#add-title").textContent = t("Add {name}", { name: title });
  $("#add-name").value = uniqueName(title);
  const groups = attachGroups();
  const sel = $("#add-attach");
  if (groups.length) {
    fillAttachSelect(sel, groups, defaultAttach(groups, cad));
    sel.disabled = false;
  } else {     // a Bench idea has no root body of its own to be the robot's (decision 3)
    sel.replaceChildren(h("option", { value: "" }, source.bench ? t("A Bench idea goes on another part: add the robot's base first.")
      : t("Nothing: this will be the robot's root part")));
    sel.disabled = true;
  }
  $("#add-ok").disabled = !!source.bench && !groups.length;
  $("#add-cad-hint").hidden = !cad;
  const pick = $("#add-pick");
  pick.disabled = !groups.length || !store.view3d;
  pick.title = !store.view3d ? t("The 3D view isn't available") : !groups.length ? t("Nothing to attach to yet") : t("Click a mount in the 3D view");
  clearDialogErrors();
  if (!dlg.open) dlg.showModal();
  $("#add-name").focus();
  $("#add-name").select();
}

function clearDialogErrors() {
  for (const el of document.querySelectorAll("#add-dialog [data-err]")) { el.hidden = true; el.textContent = ""; }
  for (const el of document.querySelectorAll("#add-dialog .invalid")) el.classList.remove("invalid");
  const list = $("#add-errors");
  list.replaceChildren(); list.hidden = true;
}

function showDialogErrors(errors, name) {
  clearDialogErrors();
  const list = $("#add-errors");
  for (const e of errors) {
    const f = e.field || "";
    const cut = f.lastIndexOf("/");
    const m = cut > 0 ? [f, f.slice(0, cut), f.slice(cut + 1)] : null;   // the name may be invalid, even contain "/"
    const key = m && m[1] === name ? m[2] : null;
    const slot = key && $(`#add-dialog [data-err="${key}"]`);
    if (slot) {
      slot.textContent = slot.hidden ? e.message : `${slot.textContent}; ${e.message}`;
      slot.hidden = false;
      (key === "name" ? $("#add-name") : $("#add-attach")).classList.add("invalid");
    } else {
      list.append(h("li", { text: m ? `${m[1]}: ${e.message}` : e.message }));
    }
  }
  list.hidden = !list.children.length;
}

function attachValue() {
  const sel = $("#add-attach");
  if (sel.disabled) return null;
  return sel.value || null;
}

async function submitAdd(e) {
  e.preventDefault();
  if (!adding) return;
  if (adding.source.bench && !attachGroups().length) return;     // nothing to put it on
  const name = $("#add-name").value.trim();
  const fields = { name, ...adding.source };
  const attach = attachValue();
  if (attach) fields.attach = attach;
  if (!$("#add-attach").disabled && !attach) {
    showDialogErrors([{ field: `${name}/attach`, message: t("Choose what this part attaches to.") }], name);
    return;
  }
  $("#add-ok").disabled = true;
  store.pendingSelect = name;
  const r = await edit("add", fields, { ownErrors: true });
  $("#add-ok").disabled = false;
  if (r.ok) { adding = null; $("#add-dialog").close(); }
  else if (r.conflict) { adding = null; $("#add-dialog").close(); }
  else {
    dialogErrors = store.lastErrors;
    showDialogErrors(r.errors, name);
  }
}

function setPicking(on) {
  picking = on;
  $("#pick-banner").hidden = !on;
  window.dispatchEvent(new CustomEvent("scrimmage:pick-mount", { detail: { active: on } }));
}

export function initLibrary() {
  const dlg = $("#add-dialog");
  $("#add-form").addEventListener("submit", submitAdd);
  $("#add-cancel").addEventListener("click", () => { adding = null; dlg.close(); });
  dlg.addEventListener("close", () => {
    if (!picking) adding = null;
    if (dialogErrors && store.lastErrors === dialogErrors) {   // shown in the dialog; nothing was added
      store.lastErrors = [];
      renderErrors(); renderStatus();
    }
  });
  $("#add-pick").addEventListener("click", () => {
    if (!adding) return;
    setPicking(true);
    dlg.close();
  });
  $("#pick-cancel").addEventListener("click", () => {
    setPicking(false);
    if (adding) dlg.showModal();
  });
  document.addEventListener("keydown", (e) => {
    if (picking && e.key === "Escape") { setPicking(false); if (adding) dlg.showModal(); }
  });
  // the config went read-only or invalid while picking: the mounts shown may no longer be valid targets
  window.addEventListener("scrimmage:state", (e) => {
    const st = e.detail && e.detail.state;
    if (picking && st && (st.read_only || (st.errors && st.errors.length))) { adding = null; setPicking(false); }
  });
  window.addEventListener("scrimmage:mount-picked", (e) => {
    if (!picking || !adding) return;
    setPicking(false);
    const name = e.detail && e.detail.name;
    const sel = $("#add-attach");
    if (name && ![...sel.options].some((o) => o.value === name)) {
      sel.append(h("option", { value: name }, name));
    }
    if (name) sel.value = name;
    dlg.showModal();
  });
}
