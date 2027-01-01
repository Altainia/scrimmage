// The tab bar's chooser: a tab of a group whose file isn't open here (Bench on a robot's page, Measure on a part's,
// Part on a test of the team's robot, ...) opens this dialog instead of a panel. It lists the group's files
// (/api/app/files: recent ones first, then the working folder's) and opens the one picked on the tab that was
// pressed; New… draws that group's "Make something new" form (start.js newForms) in the dialog.
import { api, h, notice, sessionToken, mayLeave } from "./app.js";
import { t, live as L } from "./i18n.js";
import { newForms, kindText, browseList, teamFolders } from "./start.js";

const TITLE = {
  bench: () => t("Open an idea session"), part: () => t("Open a part"), test: () => t("Open a test"),
  robot: () => t("Open a robot"), measure: () => t("Open a measurement"),
};
// What each chooser's Browse… lists besides folders (classify's kinds; an idea session is a folder, opened by its button)
const BROWSE_KINDS = { bench: ["bench", "fit"], part: ["import", "cad"], test: ["test"], robot: ["robot", "scenario"], measure: ["measure"] };
const NEW = {
  bench: () => t("New idea session…"), part: () => t("New part from CAD…"), test: () => t("New test…"),
  robot: () => t("New robot…"), measure: () => t("New measurement…"),
};

let dialog = null;

// Where a file is: its folder ("this folder" for the working folder), and whether it was opened lately.
function where(f) {
  const here = !f.folder || f.folder === ".";
  if (f.recent) return here ? t("in this folder, opened lately") : t("in {folder}, opened lately", { folder: f.folder });
  return here ? t("in this folder") : t("in {folder}", { folder: f.folder });
}

function make() {
  dialog = h("dialog", { id: "chooser-dialog", class: "chooser-dialog", "aria-labelledby": "chooser-title" },
    h("h2", { id: "chooser-title" }),
    h("div", { id: "chooser-body" }),
    h("div", { class: "dialog-actions" },
      h("button", { type: "button", class: "btn", id: "chooser-close", onclick: () => dialog.close() }, L(() => t("Close")))));
  document.body.append(dialog);
}

// The dialog titled `title` (a function, for a language change), shown, with Close; its body to fill.
function frame(title) {
  if (!dialog) make();
  dialog.querySelector("#chooser-title").replaceChildren(L(title));
  dialog.querySelector(".dialog-actions").hidden = false;
  const body = dialog.querySelector("#chooser-body");
  body.replaceChildren(h("p", { class: "start-hint" }, t("Loading…")));
  if (!dialog.open) dialog.showModal();
  return body;
}

// Open `path` here and reload on `tab` (the tab pressed: Drive opens a robot on its Drive tab), or on the file's own
// first tab without one.
async function openOn(path, tab = null) {
  if (!(await mayLeave())) return;
  const { status, data } = await api("POST", "/api/app/open", { path });
  if (status === 200 && data.ok) {
    location.hash = `${tab ? `${tab}&` : ""}token=${encodeURIComponent(sessionToken())}`;
    location.reload();
    return;
  }
  const why = (data.errors && data.errors[0] && data.errors[0].message) || data.error || t("the server answered {status}", { status });
  notice(status === 409 ? t("Can't switch right now: {why}", { why }) : why, "error", "chooser");
}

// `group`: bench|part|test|robot|measure; `tab`: the tab pressed; `robot`: the open robot file, offered first for a
// new test.
export async function openChooser(group, { tab = group, robot = null } = {}) {
  const body = frame(TITLE[group]);
  const title = dialog.querySelector("#chooser-title");
  const [files, app] = await Promise.all([api("GET", `/api/app/files?group=${group}`), api("GET", "/api/app/state")]);
  if (files.status !== 200 || app.status !== 200) {
    body.replaceChildren(h("p", { class: "error" }, t("Can't list them: {why}", { why: (files.data && files.data.error) || t("the server answered {status}", { status: files.status }) })));
    return;
  }

  const closeRow = dialog.querySelector(".dialog-actions");

  function list() {
    title.replaceChildren(L(TITLE[group]));
    closeRow.hidden = false;
    const items = files.data.files.map((f) => h("li", {},
      h("button", { type: "button", class: "start-item", dataset: { path: f.path }, title: f.path, onclick: () => openOn(f.path, tab) },
        group === "robot" ? h("span", { class: "start-kind" }, kindText(f.kind)) : null,
        h("strong", { text: f.name }),
        h("span", { class: "start-dir" }, L(() => where(f))))));
    body.replaceChildren(
      items.length ? h("ul", { class: "start-list chooser-list" }, ...items)
        : h("p", { class: "start-hint" }, L(() => t("None here yet."))),
      h("div", { class: "start-buttons" },
        h("button", { type: "button", class: "btn", id: "chooser-new", onclick: () => newOne() }, L(NEW[group])),
        h("button", { type: "button", class: "btn", id: "chooser-browse", onclick: () => browse() }, L(() => t("Browse…"))),
        group === "robot" ? h("button", { type: "button", class: "btn", id: "chooser-new-scenario", onclick: () => newOne("scenario") },
          L(() => t("New scenario…"))) : null));
    const first = body.querySelector(".start-item") || body.querySelector("#chooser-new");
    if (first) first.focus();
  }

  // Browse…: any folder, listing this group's files (one not opened lately or not in the working folder)
  function browse() {
    title.replaceChildren(L(() => t("Browse")));
    const box = h("div", { id: "chooser-browse-list" });
    body.replaceChildren(box, h("div", { class: "start-buttons" },
      h("button", { type: "button", class: "btn", id: "chooser-back", onclick: () => list() }, L(() => t("Back")))));
    browseList(box, null, { onFile: (e) => openOn(e.path, tab), kinds: BROWSE_KINDS[group], noticeId: "chooser",
      folderButton: group === "bench" ? { key: "open", label: t("Open as idea session"), title: t("Open this folder as an idea session"), onclick: (e) => openOn(e.path, tab) } : null });
  }

  function newOne(what = null) {
    const words = what === "scenario" ? () => t("New scenario…") : NEW[group];
    title.replaceChildren(L(() => words().replace(/…$/, "")));     // the form's Cancel goes back to the list
    closeRow.hidden = true;
    const box = h("div", { id: "start-new" });
    body.replaceChildren(box);
    const forms = newForms(box, app.data, { onCancel: list, robot });
    if (group === "bench") forms.newForm("session");
    else if (group === "part") forms.cadForm(null);
    else if (group === "test") forms.testForm();
    else if (group === "robot") forms.newForm(what || "robot");
    else forms.measureForm();
  }

  list();
}

// Settings' Team folders…: where this computer keeps the team's CAD and code folders ({cad}, {code}); with a robot
// open that names one not set yet (app.needs_folder) it asks for that one first, and the page reloads once it is set.
export async function openTeamFolders() {
  const body = frame(() => t("Team folders"));
  const render = async () => {
    const { status, data: app } = await api("GET", "/api/app/state");
    if (status !== 200) return;
    const f = await teamFolders(app, { canGoBack: true, onBack: () => location.reload(), again: render });
    const h2 = f.card.querySelector("h2");
    if (h2) h2.remove();          // the dialog's title says it
    body.replaceChildren(...[f.ask, f.card].filter(Boolean));
  };
  await render();
}

// The Robot tab's Import CAD…: the New part from CAD form, its parts going in the parts folder next to `robot`.
export async function openCadImport(robot) {
  const body = frame(() => t("New part from CAD"));
  const { data: app } = await api("GET", "/api/app/state");
  const box = h("div", { id: "start-new" });
  body.replaceChildren(box);
  newForms(box, app, { onCancel: () => dialog.close() }).cadForm(robot);
}

// The Open menu's Browse…: any folder's robot, scenario, bench, part, test or measurement files, and its folders
// (each can open as an idea session).
export async function openBrowse() {
  const body = frame(() => t("Open a file or folder"));
  await browseList(body, null, { onFile: (e) => openOn(e.path),
    folderButton: { key: "open", label: t("Open as idea session"), title: t("Open this folder as an idea session"), onclick: (e) => openOn(e.path) } });
}

// The Open menu's New items: that group's "Make something new" form straight away (what: "scenario" for the robot
// group's second one); its Cancel closes the dialog.
export async function openNew(group, what = null, { robot = null } = {}) {
  const words = what === "scenario" ? () => t("New scenario…") : NEW[group];
  const body = frame(() => words().replace(/…$/, ""));
  dialog.querySelector(".dialog-actions").hidden = true;
  const { data: app } = await api("GET", "/api/app/state");
  const box = h("div", { id: "start-new" });
  body.replaceChildren(box);
  const forms = newForms(box, app, { onCancel: () => dialog.close(), robot });
  if (group === "bench") forms.newForm("session");
  else if (group === "part") forms.cadForm(null);
  else if (group === "test") forms.testForm();
  else if (group === "robot") forms.newForm(what || "robot");
  else forms.measureForm();
}
