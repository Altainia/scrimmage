// The page with nothing open (`scrimmage edit` with no file): a card per group of the tab bar, each opening that
// group's chooser, and what was opened lately. It also holds what the choosers and dialogs share (chooser.js): the
// "Make something new" forms (newForms: a new robot, scenario, idea session, part from CAD, test or measurement file),
// Browse's folder list (browseList), CAD upload, and this computer's team folders (teamFolders; Settings' Team
// folders…). After an open or new the server has already swapped what it holds, so the page reloads itself (see
// /api/app/* in scrimmage/assembler/server.py).
// Its words are written in place on a language change (live()), so a form being filled in keeps what is typed.
import { api, h, notice, sessionToken, mayLeave, ownRobot } from "./app.js";
import { baseName, dirName } from "./paths.js";
import { t, tn, live as L } from "./i18n.js";

const KIND = { robot: () => t("Robot"), scenario: () => t("Scenario"), session: () => t("Idea session"), bench: () => t("Idea"), test: () => t("Test"),
  folder: () => t("Folder"), import: () => t("Part"), cad: () => t("CAD file"), measure: () => t("Measurement"),
  climb: () => t("Climb script"), range: () => t("Range file") };
export const kindText = (kind) => (KIND[kind] ? L(KIND[kind]) : kind);
export const CAD_FILE = /\.(step|stp|stl|obj)$/i;

// A CAD file sent to POST /api/part/upload: {status, data} (data is the part's state on 200). With a part open it
// replaces that part's source; with none it makes a new import and opens it.
// Send dropped or chosen CAD files to /api/part/upload: one file (X-Filename), or several STL or OBJ files read
// together as one source (X-Files: each one's name and size, in the order the body holds them). `again` is Import
// again on a copied source: the settings are kept as for an ordinary re-import.
export async function uploadCad(files, { again = false } = {}) {
  const list = [...(files.length === undefined ? [files] : files)];
  const headers = { "X-Scrimmage-Token": sessionToken(), "Content-Type": "application/octet-stream" };
  if (list.length === 1) headers["X-Filename"] = encodeURIComponent(list[0].name);
  else headers["X-Files"] = encodeURIComponent(JSON.stringify(list.map((f) => ({ name: f.name, size: f.size }))));
  if (again) headers["X-Import-Again"] = "1";
  try {
    const res = await fetch("/api/part/upload", { method: "POST", body: list.length === 1 ? list[0] : new Blob(list), headers });
    let data;
    try { data = await res.json(); } catch { data = {}; }
    return { status: res.status, data: data && typeof data === "object" ? data : {} };
  } catch {
    return { status: 0, data: { error: t("can't reach the editor (is scrimmage edit still running?)") } };
  }
}

// What is wrong with dropping or choosing these files together, in one sentence, or null. Several files are STL or
// OBJ files, read as one part (like a folder of them); a STEP file goes on its own.
export function cadFilesProblem(files) {
  const list = [...files];
  if (!list.length) return t("No file came with that: drop or choose a .step, .stp, .stl or .obj file.");
  const bad = list.find((f) => !CAD_FILE.test(f.name));
  if (bad) return t("{name} isn't a CAD file: use a .step, .stp, .stl or .obj file.", { name: bad.name });
  if (list.length === 1) return null;
  const steps = list.filter((f) => /\.(step|stp)$/i.test(f.name)).length;
  if (steps === list.length) return t("Use one STEP file at a time: a STEP file already holds the whole assembly.");
  if (steps) return t("Use a STEP file on its own, or only STL and OBJ files, not both at once.");
  return null;
}
export const filesName = (files) => (files.length === 1 ? files[0].name : tn("{count} file", "{count} files", files.length));
const base = baseName;
export const dirOf = (p) => dirName(p) || "/";

// Reload with a link that has no tab in it, so the new document opens on its own first tab.
function reload() {
  location.hash = `token=${encodeURIComponent(sessionToken())}`;
  location.reload();
}

// The notice about folders a New form made, kept over the reload that opens the new file (app.js boot says it).
const MADE_NOTICE = "scrimmage-new-notice";
function sayMade(made) {
  if (!made || !made.length) return;
  const text = tn("Made the folder {folders}.", "Made the folders {folders}.", made.length, { folders: made.join(", ") });
  try { sessionStorage.setItem(MADE_NOTICE, text); } catch { /* the notice is lost, nothing else */ }
}

async function post(path, body) {
  if (!(await mayLeave())) return false;   // before anything is made or opened
  const { status, data } = await api("POST", path, body);
  if (status === 200 && data.ok) { sayMade(data.made); reload(); return true; }
  const why = (data.errors && data.errors[0] && data.errors[0].message) || data.error || t("the server answered {status}", { status });
  notice(status === 409 ? t("Can't switch right now: {why}", { why }) : why, "error", "start");
  return false;
}
const open = (path) => post("/api/app/open", { path });

// A folder explorer in `box`, on /api/app/browse: places to jump to (the folder Scrimmage started in, home and its
// Desktop, Documents and Downloads, the examples, the team folders, the folders of files opened lately, each drive on
// Windows), the path from the top as buttons, a box to type or paste a path (a file's path shows its folder with the
// file picked out), then the folder's listing: folders (a click goes in), its .toml and CAD files when `onFile` is
// given (a click calls it with the entry {name, path, kind}; `kinds` lists the kinds shown, default all), and the
// other files greyed (not openable), so the folder looks as it is.
// `folderButton` {key, label, title, onclick} adds a button beside each folder (data-<key> is the folder's name);
// a part folder (a part.toml in it, or an Inventor export) has an Open part button instead when `onFile` is given
// and `kinds` takes parts ("import"), calling it with the folder as a part (data-open-part). `footer(data)`: drawn
// under every listing (say, "Use the folder shown"); `onShown(data)` is called once a listing is drawn. A folder that can't be listed leaves the last one as it was.
// New folder (beside the path box) makes one in the folder shown and goes into it.
// Resolves to the listing ({dir, ...}) or null.
const PLACE = {
  here: () => t("Where Scrimmage started"), home: () => t("Home"), desktop: () => t("Desktop"), documents: () => t("Documents"),
  downloads: () => t("Downloads"), examples: () => t("Examples"), cad: () => t("Team CAD folder"), code: () => t("Team code folder"),
};
export async function browseList(box, dir, opts = {}) {
  const { onFile = null, folderButton = null, noticeId = "start", kinds = null, footer = null, onShown = null } = opts;
  const { status: st, data } = await api("GET", "/api/app/browse" + (dir ? `?dir=${encodeURIComponent(dir)}` : ""));
  if (st !== 200) { notice((data.errors && data.errors[0].message) || t("Can't list that folder."), "error", noticeId); return null; }
  const go = (path) => browseList(box, path, opts);
  // places, grouped: the fixed ones, then opened lately, then drives
  const placeBtn = (p, label) => h("button", { type: "button", class: "browse-place", dataset: { place: p.key }, title: p.path,
    "aria-current": p.path === data.dir ? "location" : null, onclick: () => go(p.path) }, label);
  const fixed = data.places.filter((p) => PLACE[p.key]), lately = data.places.filter((p) => p.key === "recent"),
    drives = data.places.filter((p) => p.key === "drive");
  const places = h("nav", { class: "browse-places", "aria-label": t("Places") },
    ...fixed.map((p) => placeBtn(p, L(PLACE[p.key]))),
    lately.length ? h("p", { class: "browse-places-head" }, L(() => t("Opened lately"))) : null,
    ...lately.map((p) => placeBtn(p, p.name)),
    drives.length ? h("p", { class: "browse-places-head" }, L(() => t("Drives"))) : null,
    ...drives.map((p) => placeBtn(p, p.name)));
  const crumbs = h("nav", { class: "browse-crumbs", "aria-label": t("Folder path") },
    ...data.crumbs.flatMap((c, k) => [k ? h("span", { class: "browse-sep", "aria-hidden": "true" }, "›") : null,
      h("button", { type: "button", class: "browse-crumb", dataset: { crumb: c.path }, title: c.path,
        "aria-current": k === data.crumbs.length - 1 ? "location" : null, onclick: () => go(c.path) }, c.name)]));
  const path = h("input", { type: "text", class: "browse-path", value: data.dir, autocomplete: "off", spellcheck: "false",
    "aria-label": t("Go to a folder or file: type or paste its path") });
  const goForm = h("form", { class: "browse-go", onsubmit: (e) => { e.preventDefault(); if (path.value.trim()) go(path.value.trim()); } },
    path, h("button", { type: "submit", class: "btn btn-small" }, L(() => t("Go"))));
  const newFolder = newFolderRow(data.dir, go);
  const list = h("ul", { class: "start-list browse-list" });
  if (data.parent) {
    list.append(h("li", {}, h("button", { type: "button", class: "start-item", dataset: { entry: ".." }, onclick: () => go(data.parent) }, L(() => t("↑ Up one folder")))));
  }
  const openable = (e) => e.kind !== "other" && (e.kind === "folder" || (onFile && (!kinds || kinds.includes(e.kind))));
  const shown = data.entries.filter(openable);
  let picked = null;
  for (const e of shown) {
    const folder = e.kind === "folder";
    const btn = h("button", { type: "button", class: "start-item" + (e.path === data.select ? " is-selected" : ""), dataset: { entry: e.name }, title: e.path,
      onclick: () => (folder ? go(e.path) : onFile(e)) },
    h("span", { class: "start-kind" }, kindText(folder ? "folder" : e.kind)), h("strong", { text: e.name }));
    if (e.path === data.select) picked = btn;
    list.append(h("li", {}, btn,
      folder && e.part && onFile && (!kinds || kinds.includes("import"))
        ? h("button", { type: "button", class: "btn btn-small", dataset: { openPart: e.name }, title: t("Open this part"), onclick: () => onFile({ ...e, kind: "import" }) }, L(() => t("Open part")))
        : folder && folderButton ? h("button", { type: "button", class: "btn btn-small", dataset: { [folderButton.key]: e.name }, title: folderButton.title, onclick: () => folderButton.onclick(e) }, folderButton.label) : null));
  }
  // the rest of the folder, greyed: files this picker doesn't open
  const rest = data.entries.filter((e) => !openable(e) && e.kind !== "folder");
  for (const e of rest) {
    list.append(h("li", { class: "browse-other", dataset: { other: e.name }, title: e.path },
      h("span", { class: "start-kind" }, e.kind === "other" ? "" : kindText(e.kind)), h("span", { text: e.name })));
  }
  if (data.more) list.append(h("li", { class: "start-hint" }, L(() => tn("and {count} more file", "and {count} more files", data.more, { count: data.more }))));
  if (!shown.length && !rest.length) {
    list.append(h("li", { class: "start-hint" }, L(() => (!onFile ? t("No folders here.") : kinds && kinds.includes("cad")
      ? t("No folders or CAD files here.") : t("No folders or .toml files here.")))));
  }
  const foot = footer ? footer(data) : null;
  box.replaceChildren(h("div", { class: "browse" }, places, h("div", { class: "browse-main" }, crumbs, goForm, newFolder, list, foot)));
  if (onShown) onShown(data);
  if (picked) picked.focus();
  return data;
}

// The explorer's New folder: a button that shows a name box; Make (or Enter) makes the folder in `dir` and `go`es into
// it, Cancel (or Escape, which then stays off the dialog) puts the box away. A refusal is said under it. (No <form>:
// the explorer can sit inside one.)
function newFolderRow(dir, go) {
  const name = h("input", { type: "text", class: "browse-new-name", autocomplete: "off", spellcheck: "false" });
  const why = h("p", { class: "error browse-new-why", role: "alert", hidden: true });
  const close = () => { row.hidden = true; why.hidden = true; open.hidden = false; open.focus(); };
  const make = async () => {
    if (!name.value.trim()) { name.focus(); return; }
    const { status, data } = await api("POST", "/api/app/mkdir", { dir, name: name.value });
    if (status === 200 && data.ok) { go(data.path); return; }
    why.textContent = (data.errors && data.errors[0] && data.errors[0].message) || data.error || t("the server answered {status}", { status });
    why.hidden = false;
    name.focus();
  };
  name.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); make(); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
  });
  const row = h("div", { class: "browse-new-row", hidden: true },
    h("label", { class: "browse-new-label" }, L(() => t("Folder name")), name),
    h("button", { type: "button", class: "btn btn-small browse-new-make", onclick: make }, L(() => t("Make"))),
    h("button", { type: "button", class: "btn btn-small btn-ghost", onclick: close }, L(() => t("Cancel"))));
  const open = h("button", { type: "button", class: "btn btn-small browse-new",
    onclick: () => { open.hidden = true; row.hidden = false; name.value = ""; name.focus(); } }, L(() => t("New folder")));
  return h("div", { class: "browse-newfolder" }, open, row, why);
}

// A New form's "Folder: <path> [Change…]" row: where the new file goes, `start` until Change… picks another in the
// explorer. value() is the folder; follow(dir) moves it (to a robot's folder, say) unless one was picked.
function folderRow(start) {
  let folder = start, picked = false;
  const shown = h("span", { class: "mono", id: "start-folder", text: folder });
  const box = h("div", { class: "start-folder-browse", id: "start-folder-pick" });
  const away = () => { box.replaceChildren(); change.focus(); };
  const use = (path) => { folder = path; picked = true; shown.textContent = path; away(); };
  const change = h("button", { type: "button", class: "btn btn-small", id: "start-folder-change",
    onclick: () => (box.firstChild ? away() : folderBrowser(box, folder, t("Use this folder"), "pick", use, away)) },
  L(() => t("Change…")));
  const el = h("div", {}, h("div", { class: "start-folder-line" }, h("strong", {}, L(() => t("Folder:"))), shown, change), box);
  return { el, value: () => folder, follow: (dir) => { if (!picked) { folder = dir; shown.textContent = dir; } } };
}

// cadFor: a robot config's path (the Robot tab's "Import CAD…"): "New part from CAD" opens at once, and the part goes in
// parts/ next to that robot config.
// The page with nothing open (`scrimmage edit` with no file): one card per group of the tab bar, each opening that
// group's chooser (chooser.js: its files, and New…), and what was opened lately.
const CARDS = [
  { group: "bench", title: () => t("Bench"), text: () => t("Try a mechanism idea with game pieces, before there is any CAD."),
    buttons: [{ key: "bench", label: () => t("An idea session…") }] },
  { group: "part", title: () => t("Part, Setup and Test"), text: () => t("Make a mechanism from your CAD, then test it with blocks on a stand-in robot."),
    buttons: [{ key: "part", label: () => t("A part…") }, { key: "test", label: () => t("A test…") }] },
  { group: "robot", title: () => t("Robot and Drive"), text: () => t("Put a robot together from parts and its code, and drive it on a field."),
    buttons: [{ key: "robot", label: () => t("A robot…") }] },
  { group: "measure", title: () => t("Measure"), text: () => t("Measure real numbers so your results stop saying UNCALIBRATED."),
    buttons: [{ key: "measure", label: () => t("A measurement…") }] },
];

export async function showStart(root) {
  root.replaceChildren(h("p", { class: "start-hint", text: t("Loading…") }));
  const { status, data: app } = await api("GET", "/api/app/state");
  if (status !== 200) { notice(t("Couldn't load the start page."), "error"); return; }
  const recent = h("ul", { class: "start-list", id: "start-recent" });
  if (!app.recent.length) recent.append(h("li", { class: "start-hint" }, L(() => t("Nothing yet. Pick a card above to open or make something."))));
  for (const r of app.recent) {
    recent.append(h("li", {},
      h("button", { type: "button", class: "start-item", dataset: { recent: r.path }, title: r.path, onclick: () => open(r.path) },
        h("span", { class: "start-kind" }, kindText(r.kind)),
        h("strong", { text: base(r.path) }),
        h("span", { class: "start-dir" }, L(() => t("in {folder}", { folder: dirOf(r.path) }))))));
  }
  const choose = (group) => import("./chooser.js").then((m) => m.openChooser(group, { tab: group }));
  root.replaceChildren(h("div", { class: "start-inner" },
    h("h1", {}, L(() => t("Pick where to start"))),
    h("p", { class: "start-hint" }, L(() => t("Each group of tabs above is a step of the work. Open a file to work on, or make a new one."))),
    h("div", { class: "start-groups" }, ...CARDS.map((c) => h("section", { class: "start-card", dataset: { group: c.group } },
      h("h2", {}, L(c.title)),
      h("p", { class: "start-hint" }, L(c.text)),
      h("div", { class: "start-buttons" }, ...c.buttons.map((b) =>
        h("button", { type: "button", class: "btn", dataset: { key: b.key }, onclick: () => choose(b.key) }, L(b.label))))))),
    h("section", { class: "start-card" }, h("h2", {}, L(() => t("Recent"))), recent)));
}

// The "Make something new" forms, drawn into `newBox`: the start page's, and the tab bar's choosers' New… (chooser.js).
// `onCancel`: what their Cancel does. `robot`: a robot file to offer first for a test or a scenario (the open one).
export function newForms(newBox, app, { onCancel, robot: openRobot = null } = {}) {
  // the open file's folder, else where Scrimmage started
  const startFolder = () => folderRow(app.folder || app.here);
  // for a file that goes with a robot: with nothing open, beside the robot picked
  function besideRobot(folder, select) {
    if (app.folder || !select) return;
    const follow = () => { if (select.value) folder.follow(dirOf(select.value)); };
    select.addEventListener("change", follow);
    follow();
  }
  async function robotChoices() {
    const out = new Map();
    if (openRobot) out.set(openRobot, base(openRobot));
    const { status: st, data } = await api("GET", "/api/app/browse");
    if (st === 200) for (const e of data.entries) if (e.kind === "robot") out.set(e.path, e.name);
    for (const r of app.recent) if (r.kind === "robot" && !out.has(r.path)) out.set(r.path, t("{name}  (in {folder})", { name: base(r.path), folder: dirOf(r.path) }));
    return out;
  }

  // New part from CAD: Browse (the file is used where it is) or drop a file (it is copied in next to the import)
  function cadForm(robot = null, forTest = false) {
    const list = h("div", { id: "start-cad-browse", class: "start-folder-browse" });
    const pick = (path) => post("/api/app/new", { kind: "import", path, ...(robot ? { robot } : {}) });
    const send = async (fileList) => {
      const files = [...(fileList || [])];
      const problem = cadFilesProblem(files);
      if (problem) { notice(problem, "error", "start"); return; }
      if (!(await mayLeave())) return;
      drop.classList.add("busy");
      drop.querySelector("p").textContent = t("Reading {files}…", { files: filesName(files) });
      const { status, data } = await uploadCad(files);
      if (status === 200) { reload(); return; }
      drop.classList.remove("busy");
      drop.querySelector("p").replaceChildren(L(dropText));
      const why = (data.errors && data.errors[0] && data.errors[0].message) || data.error || t("the server answered {status}", { status });
      notice(status === 409 ? t("Can't switch right now: {why}", { why }) : t("Couldn't read {files}: {why}", { files: filesName(files), why }), "error", "start");
    };
    const dropText = () => t("Drop a .step file here, or several .stl or .obj files");
    const chooser = h("input", { type: "file", id: "start-cad-file", accept: ".step,.stp,.stl,.obj", multiple: true, hidden: true, "aria-label": t("CAD files"),
      onchange: (e) => send(e.target.files) });
    const drop = h("div", { id: "start-drop", class: "start-drop" },
      h("p", {}, L(dropText)),
      h("button", { type: "button", class: "btn btn-small", onclick: () => chooser.click() }, L(() => t("Choose a file to copy in…"))), chooser);
    drop.addEventListener("dragover", (e) => { e.preventDefault(); e.dataTransfer.dropEffect = "copy"; drop.classList.add("drop-here"); });
    drop.addEventListener("dragleave", () => drop.classList.remove("drop-here"));
    drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("drop-here"); send(e.dataTransfer.files); });
    newBox.replaceChildren(h("div", { class: "start-form start-cad" },
      h("p", { class: "start-hint" }, L(() => t("Export your robot mechanism from your CAD program as a STEP file (or STL files), then pick it here. Scrimmage reads it, guesses what is what, and shows you what is left to check."))),
      robot ? h("p", { class: "start-hint", id: "start-cad-for" },
        L(() => t("The parts go in the parts folder next to {robot}. When you're done, click \"Back to the robot\".", { robot: base(robot) }))) : null,
      forTest ? h("p", { class: "start-hint", id: "start-cad-test" }, L(() => t("The Part tab opens on it. When its parts are up to date, click \"Test it\" at the bottom: your part goes on a stand-in robot with a test to start from."))) : null,
      drop,
      h("div", { class: "start-buttons" },
        h("button", { type: "button", class: "btn", id: "start-cad-browse-btn", onclick: () => browseList(list, null, { onFile: (e) => (e.kind === "import" ? open(e.path) : pick(e.path)), kinds: ["cad", "import"],
          folderButton: { key: "stl", label: t("Use its STL files"), title: t("Make one part from the STL or OBJ files in this folder"), onclick: (e) => pick(e.path) } }), title: t("Pick a CAD file in its folder and use it there (Import again reads it there), or open a part made already") },
        L(() => t("Use a file where it is…"))),
        h("button", { type: "button", class: "btn", onclick: onCancel }, L(() => t("Cancel")))),
      list));
  }

  // Test a mechanism: a robot file gets a new test with starter blocks; a CAD file goes through the Part tab first
  async function testForm() {
    const choices = await robotChoices();
    const robot = h("select", { id: "start-test-robot" }, ...[...choices].map(([p, n]) => h("option", { value: p }, n)));
    const folder = startFolder();
    if (choices.size) besideRobot(folder, robot);
    newBox.replaceChildren(h("form", { class: "start-form", novalidate: true, onsubmit: (e) => e.preventDefault() },
      h("p", { class: "start-hint" }, L(() => t("Try a mechanism with blocks: spin its motors, wait, check what happened, and watch the replay. Start from your CAD, or from a robot file you already have."))),
      h("div", { class: "start-buttons" },
        h("button", { type: "button", class: "btn btn-primary", id: "start-test-cad", onclick: () => cadForm(null, true) }, L(() => t("From a CAD file…")))),
      choices.size ? h("div", {}, h("label", { for: "start-test-robot" }, L(() => t("Or test a robot file"))),
        h("div", { class: "row" }, robot,
          h("button", { type: "button", class: "btn", id: "start-test-go", onclick: () => post("/api/test/new", { robot: robot.value, folder: folder.value() }) }, L(() => t("Make the test")))),
        folder.el)
        : h("p", { class: "start-hint" }, L(() => t("There is no robot file here yet: start from a CAD file."))),
      h("div", { class: "dialog-actions" },
        h("button", { type: "button", class: "btn", onclick: onCancel }, L(() => t("Cancel"))))));
    document.getElementById("start-test-cad").focus();
  }

  // Measure something: which kind, and a name; the file starts from the kind's starter (scrimmage measure new)
  function measureForm() {
    // each kind the server's measurement files take, with its tests (scrimmage/measure/file.py KIND_TESTS)
    const what = h("select", { id: "start-measure-kind" }, ...(app.measure_kinds || []).map((x) =>
      h("option", { value: x.kind }, L(() => t("A {kind} file: {tests}", { kind: x.kind, tests: x.tests.join(", ") })))));
    const name = h("input", { id: "start-measure-name", type: "text", autocomplete: "off" });
    const folder = startFolder();
    const create = () => {
      const n = name.value.trim();
      if (!n) { notice(t("Type a name first."), "warn", "start"); name.focus(); return; }
      post("/api/app/new", { kind: "measure", path: n, folder: folder.value(), measure: what.value });
    };
    name.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); create(); } });
    newBox.replaceChildren(h("form", { class: "start-form", novalidate: true, onsubmit: (e) => e.preventDefault() },
      h("p", { class: "start-hint" }, L(() => t("Measure a real number so your results stop saying UNCALIBRATED: each test shows a picture, the steps and a form to print, then you type your trials in and see the average."))),
      h("div", {}, h("label", { for: "start-measure-kind" }, L(() => t("What are you measuring?"))), what),
      folder.el,
      h("div", {}, h("label", { for: "start-measure-name" }, L(() => t("File name"))), name,
        h("p", { class: "start-hint" }, L(() => t("A name such as fuel (.measure.toml is added). It can start with folders, such as numbers/fuel; folders that aren't there are made.")))),
      h("div", { class: "dialog-actions" },
        h("button", { type: "button", class: "btn", onclick: onCancel }, L(() => t("Cancel"))),
        h("button", { type: "button", class: "btn btn-primary", id: "start-measure-create", onclick: create }, L(() => t("Create"))))));
    what.focus();
  }

  async function newForm(kind) {
    const name = h("input", { id: "start-name", type: "text", autocomplete: "off" });
    const rows = [];
    let template = null, robot = null, help = null;
    const folder = kind === "session" ? folderRow(app.session_folder || app.here) : startFolder();
    if (kind === "robot") {
      template = h("select", { id: "start-template" },
        h("option", { value: "swerve" }, L(() => t("Swerve drive (four modules)"))),
        h("option", { value: "swerve-rev" }, L(() => t("Swerve drive with REV motors"))),
        h("option", { value: "differential" }, L(() => t("Tank drive (two sides)"))));
      rows.push(h("div", {}, h("label", { for: "start-template" }, L(() => t("Start from"))), template));
      help = () => t("A file name such as mybot (.toml is added). It can start with folders, such as sim/mybot; folders that aren't there are made.");
    } else if (kind === "scenario") {
      const choices = await robotChoices();
      robot = h("select", { id: "start-robot" }, ...[...choices].map(([p, n]) => h("option", { value: p }, n)));
      if (!choices.size) rows.push(h("p", { class: "start-hint" }, L(() => t("There is no robot file here yet. Make a new robot first, or open one."))));
      else rows.push(h("div", {}, h("label", { for: "start-robot" }, L(() => t("Which robot?"))), robot));
      help = () => t("A file name such as practice (.toml is added). It can start with folders, such as scenarios/practice; folders that aren't there are made.");
      if (choices.size) besideRobot(folder, robot);
    } else help = () => t("A folder name such as kickoff, for a new folder that holds your ideas. It can start with folders, such as ideas/kickoff.");
    rows.push(folder.el);
    rows.push(h("div", {}, h("label", { for: "start-name" }, L(() => (kind === "session" ? t("Folder name") : t("File name")))), name,
      h("p", { class: "start-hint" }, L(help))));
    const create = () => {
      const n = name.value.trim();
      if (!n) { notice(t("Type a name first."), "warn", "start"); name.focus(); return; }
      const body = { kind, path: n, folder: folder.value() };
      if (template) body.template = template.value;
      if (kind === "scenario") {
        if (!robot.value) { notice(t("Pick a robot first."), "warn", "start"); return; }
        body.robot = robot.value;
      }
      post("/api/app/new", body);
    };
    name.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); create(); } });
    newBox.replaceChildren(h("form", { class: "start-form", novalidate: true, onsubmit: (e) => e.preventDefault() }, ...rows,
      h("div", { class: "dialog-actions" },
        h("button", { type: "button", class: "btn", onclick: onCancel }, L(() => t("Cancel"))),
        h("button", { type: "button", class: "btn btn-primary", id: "start-create", onclick: create }, L(() => t("Create"))))));
    name.focus();
  }

  return { cadForm, testForm, measureForm, newForm, robotChoices };
}

// -- team folders ---------------------------------------------------------------------------------------------------
// Each computer knows where the team's CAD folder and code folder are ({cad} and {code} in robot files; see
// scrimmage/teamfolders.py). When the open robot names one this computer hasn't set (app.needs_folder), the page
// asks for it at the top; the "This computer's team folders" card shows and changes both.
const TEAM = {
  cad: { title: () => t("CAD folder:"), why: () => t("Robot files and part folders the CAD students make live here."),
    ask: () => t("Where is your team's CAD on this computer?"),
    points: () => t("The open robot file points into the team's CAD folder ({token}), and this computer doesn't know where that is yet. Pick it once; scrimmage remembers it on this computer. Until then the robot can't be edited.", { token: "{cad}" }),
    saved: (path) => t("Saved: this computer's CAD folder is {path}.", { path }) },
  code: { title: () => t("Code folder:"), why: () => t("The robot code (the programmers' projects) lives here."),
    ask: () => t("Where is your team's code on this computer?"),
    points: () => t("The open robot file points into the team's code folder ({token}), and this computer doesn't know where that is yet. Pick it once; scrimmage remembers it on this computer. Until then the robot can't be edited.", { token: "{code}" }),
    saved: (path) => t("Saved: this computer's code folder is {path}.", { path }) },
};

async function setFolder(name, path) {
  // the robot read again with the folder (another robot, for a scenario naming it) is this page's doing
  const { status, data } = await ownRobot(api("POST", "/api/app/folders", { name, path }));
  if (status === 200 && data.ok) return true;
  notice((data.errors && data.errors[0] && data.errors[0].message) || t("the server answered {status}", { status }), "error", "start");
  return false;
}

// A folder browser in `box` whose folders each have a `label` button; also one for the folder shown.
async function folderBrowser(box, dir, label, key, pick, close = null) {
  await browseList(box, dir, { folderButton: { key, label, title: t("Use this folder"), onclick: (e) => pick(e.path) },
    footer: (data) => h("div", { class: "start-buttons" }, h("button", { type: "button", class: "btn btn-small", dataset: { [`${key}Here`]: "1" }, onclick: () => pick(data.dir) }, L(() => t("Use the folder shown"))),
      close ? h("button", { type: "button", class: "btn btn-small btn-ghost", onclick: close }, L(() => t("Close"))) : null) });
}

export async function teamFolders(app, { canGoBack, onBack, again }) {
  const { status, data } = await api("GET", "/api/app/folders");
  const known = status === 200 ? data : { cad: null, code: null, from_env: { cad: false, code: false } };
  let ask = null;
  const need = app.needs_folder;
  if (need && TEAM[need]) {
    const team = TEAM[need];
    const box = h("div", { class: "start-folder-browse" });
    const pick = async (path) => {
      if (!(await setFolder(need, path))) return;
      notice(team.saved(path), "info", "start");
      const { status: st2, data: now } = await api("GET", "/api/app/state");
      if (canGoBack && st2 === 200 && !now.needs_folder) onBack();
      else again();   // the robot needs the other folder too (or this is the start page itself)
    };
    ask = h("section", { class: "start-card start-ask", id: "start-folder-ask", "aria-labelledby": "start-folder-ask-title" },
      h("h2", { id: "start-folder-ask-title" }, L(team.ask)),
      h("p", {}, L(team.points)),
      h("p", { class: "start-hint" }, L(team.why)),
      h("div", { class: "start-buttons" }, h("button", { type: "button", class: "btn btn-primary", id: "start-folder-ask-browse",
        onclick: () => folderBrowser(box, known[need] || null, t("This is it"), "folder", pick) }, L(() => t("Browse…")))),
      box);
  }
  const rows = Object.entries(TEAM).map(([name, team]) => {
    const box = h("div", { class: "start-folder-browse" });
    const pick = async (path) => { if (await setFolder(name, path)) again(); };
    const env = known.from_env && known.from_env[name];
    return h("li", { class: "start-folder", dataset: { team: name } },
      h("div", { class: "start-folder-line" },
        h("strong", {}, L(team.title), " "),
        known[name] ? h("span", { class: "mono", text: known[name] }) : h("span", { class: "muted" }, L(() => t("Not set"))),
        env ? h("span", { class: "start-hint" }, " ", L(() => t("(set by {variable}, which wins)", { variable: `SCRIMMAGE_${name.toUpperCase()}` }))) : null,
        env ? null : h("button", { type: "button", class: "btn btn-small", dataset: { teamBrowse: name },
          onclick: () => folderBrowser(box, known[name] || null, t("Use this one"), "teamUse", pick) }, L(() => (known[name] ? t("Change…") : t("Browse…")))),
        known[name] && !env ? h("button", { type: "button", class: "btn btn-small btn-ghost", dataset: { teamForget: name },
          onclick: () => pick(null) }, L(() => t("Forget"))) : null),
      h("p", { class: "start-hint" }, L(team.why)),
      box);
  });
  const card = h("section", { class: "start-card", id: "start-folders", "aria-labelledby": "start-folders-title" },
    h("h2", { id: "start-folders-title" }, L(() => t("This computer's team folders"))),
    h("p", { class: "start-hint" }, L(() => t("Robot files say \"in the CAD folder\" or \"in the code folder\" instead of a path on one laptop, so the same file works on every computer. Each computer sets where those folders are: a shared drive, a flash drive or a git checkout."))),
    h("ul", { class: "start-list start-folders" }, ...rows));
  return { ask, card };
}
