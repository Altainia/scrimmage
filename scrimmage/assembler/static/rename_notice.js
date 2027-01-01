// After a part is renamed in the Robot tab: a notice listing the scenario files that use this robot and still name
// the part's old name (the rename's answer's `scenarios`), with "Update them", which rewrites those names in all of
// them at once (POST /api/robot/scenarios/rename) and then lists what changed in each file. The robot's Undo takes
// back only the rename, and the notice says so: the scenario files aren't on the robot's undo stack.

import { h, api, noticeBox } from "./app.js";
import { t, tn } from "./i18n.js";

const ID = "rename-scenarios";

function fileItem(path, rest, refused = false) {
  return h("li", { class: refused ? "refused" : null }, h("code", { text: path }), ": ", rest);
}

export function renameNotice(oldName, newName, scenarios) {
  if (!scenarios || !scenarios.length) return;
  const btn = h("button", { type: "button", class: "btn btn-small", id: "rename-scenarios-update" }, t("Update them"));
  const body = h("div", { class: "notice-body" },
    h("p", { text: tn("Renamed {old} to {new}. This scenario file uses the robot and still names {old}:",
      "Renamed {old} to {new}. These {count} scenario files use the robot and still name {old}:",
      scenarios.length, { old: oldName, new: newName }) }),
    h("ul", {}, scenarios.map((s) => fileItem(s.path, [...new Set(s.changes.map((c) => c.old))].join(", ")))),
    h("p", { class: "muted", text: t("Undo takes back only the robot's rename, not the scenario files.") }),
    h("div", {}, btn));
  btn.addEventListener("click", async () => {
    btn.disabled = true;
    const { data } = await api("POST", "/api/robot/scenarios/rename",
      { old: oldName, new: newName, files: scenarios.map((s) => ({ file: s.file, stamp: s.stamp })) });
    if (!data.ok) {
      noticeBox(h("span", { text: data.errors.map((e) => e.message).join("; ") }), "error", ID);
      return;
    }
    const n = data.files.length;
    const head = n ? tn("Updated {count} scenario file:", "Updated {count} scenario files:", n)
      : t("No scenario file was updated:");
    noticeBox(h("div", { class: "notice-body" },
      h("p", { text: head }),
      h("ul", {},
        data.files.map((f) => fileItem(f.path, f.changes.map((c) => t("{old} → {new}", { old: c.old, new: c.new })).join(", "))),
        data.refused.map((f) => fileItem(f.path, f.message, true)))),
    data.refused.length ? "warn" : "info", ID, { keep: true });
  });
  noticeBox(body, "warn", ID);
}
