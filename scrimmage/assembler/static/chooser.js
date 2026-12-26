// The tab bar's chooser: a tab of a group whose file isn't open here (Bench on a robot's page, Measure on a part's,
// Part on a test of the team's robot, ...) opens this dialog instead of a panel. It lists the group's files
// (/api/app/files: recent ones first, then the working folder's) and opens the one picked on the tab that was
// pressed; New… draws that group's "Make something new" form (start.js newForms) in the dialog.
import { api, h, notice, sessionToken } from "./app.js";
import { t, live as L } from "./i18n.js";
import { newForms, kindText } from "./start.js";

const TITLE = {
  bench: () => t("Open an idea session"), part: () => t("Open a part"), test: () => t("Open a test"),
  robot: () => t("Open a robot"), measure: () => t("Open a measurement"),
};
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

// Open `path` here and reload on `tab` (the tab pressed: Drive opens a robot on its Drive tab).
async function openOn(path, tab) {
  const { status, data } = await api("POST", "/api/app/open", { path });
  if (status === 200 && data.ok) {
    location.hash = `${tab}&token=${encodeURIComponent(sessionToken())}`;
    location.reload();
    return;
  }
  const why = (data.errors && data.errors[0] && data.errors[0].message) || data.error || t("the server answered {status}", { status });
  notice(status === 409 ? t("Can't switch right now: {why}", { why }) : why, "error", "chooser");
}

// `group`: bench|part|test|robot|measure; `tab`: the tab pressed; `robot`: the open robot file, offered first for a
// new test.
export async function openChooser(group, { tab = group, robot = null } = {}) {
  if (!dialog) make();
  const title = dialog.querySelector("#chooser-title");
  const body = dialog.querySelector("#chooser-body");
  title.replaceChildren(L(TITLE[group]));
  body.replaceChildren(h("p", { class: "start-hint" }, t("Loading…")));
  if (!dialog.open) dialog.showModal();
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
        h("button", { type: "button", class: "btn", id: "chooser-new", onclick: newOne }, L(NEW[group]))));
    const first = body.querySelector(".start-item") || body.querySelector("#chooser-new");
    if (first) first.focus();
  }

  function newOne() {
    title.replaceChildren(L(() => NEW[group]().replace(/…$/, "")));     // the form's Cancel goes back to the list
    closeRow.hidden = true;
    const box = h("div", { id: "start-new" });
    body.replaceChildren(box);
    const forms = newForms(box, app.data, { onCancel: list, robot });
    if (group === "bench") forms.newForm("session");
    else if (group === "part") forms.cadForm(null);
    else if (group === "test") forms.testForm();
    else if (group === "robot") forms.newForm("robot");
    else forms.measureForm();
  }

  list();
}
