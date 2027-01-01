// The Part tab's inspector sections for what a body carries: mounts, collision (with its grip) and links (couplings
// and loops); and the rule that stops a pick when its selection changes (part_inspector.js lists the sections).

import { h, api, defaultGrip } from "./app.js";
import { part, view3d, addSection, editOp, render, live, field, box, number, onPart } from "./part.js";
import { t } from "./i18n.js";
import { robotToCad } from "./part_frame.js";
import { rt, why, fmtNum, selSig, needView, buttons, btn, details, looksRight } from "./part_helpers.js";

// -- mounts ------------------------------------------------------------------------------------------------------
part.pendingMount = null;   // {body, point, normal} picked, waiting for a name (drawn by part3d.js)

function addMount(name) {
  if (!needView()) return;
  view3d.startPick({
    owner: selSig(),
    hint: t("Click a flat face of {body} where another part bolts on.", { body: name }),
    onPick: async (hit) => {
      const { status, data } = await api("POST", "/api/part/axis", { piece: hit.key, triangle: hit.triangle, kind: "flat" });
      if (status !== 200) return { again: why(data) };
      view3d.cancelPick();
      part.pendingMount = { body: name, point: data.point, normal: data.axis };
      render();
      const el = document.getElementById("part-mount-name");
      if (el) { el.focus(); el.select(); }
    },
  });
}

function freeMountName(b) {
  const taken = new Set(part.state.bodies.flatMap((x) => x.mounts.map((m) => m.name)));
  let n = 1, name = `${b.name}_mount`;
  while (taken.has(name)) name = `${b.name}_mount_${++n}`;
  return name;
}

addSection({
  id: "mounts",
  when: (c) => !!c.body,
  render: (c) => {
    const b = c.body;
    const rows = [h("h3", { text: t("Mounts") })];
    if (c.plugin) {
      rows.push(h("p", { class: "part-line", text: b.mounts.length ? b.mounts.join(", ") : t("None.") }));
      return h("section", { class: "insp-section" }, ...rows);
    }
    if (b.mounts.length) {
      rows.push(h("ul", { class: "part-body-list" }, ...b.mounts.map((m) => h("li", {},
        h("span", { class: "mono", text: m.name }), " ",
        h("button", { type: "button", class: "linklike", "aria-label": t("Remove mount {name}", { name: m.name }),
          onclick: () => editOp("remove_mount", { body: b.name, name: m.name }) }, t("remove"))))));
    }
    const pm = part.pendingMount && part.pendingMount.body === b.name ? part.pendingMount : null;
    if (pm) {
      const save = async () => {
        const name = nameBox.value.trim();
        if (!name) { part.errors = [{ field: "name", message: t("A mount needs a name: type one, such as top.") }]; render(); return; }
        const r = await editOp("add_mount", { body: b.name, name, point: pm.point, normal: pm.normal });
        if (r.ok) { part.pendingMount = null; render(); }
      };
      const nameBox = h("input", { type: "text", id: "part-mount-name", autocomplete: "off", spellcheck: "false", value: freeMountName(b) });
      nameBox.dataset.orig = nameBox.value;
      nameBox.addEventListener("keydown", (e) => {
        if (e.key === "Enter") { e.preventDefault(); save(); }
        if (e.key === "Escape") { e.preventDefault(); part.pendingMount = null; render(); }
      });
      rows.push(field(t("Name the new mount"), nameBox, "name", t("Other parts attach to it by this name.")),
        buttons(t("New mount"), btn("part-mount-save", t("Save mount"), save),
          btn("part-mount-cancel", t("Cancel"), () => { part.pendingMount = null; render(); })));
    } else {
      rows.push(buttons(t("Mounts"), btn("part-add-mount", t("Add mount"), () => addMount(b.name))),
        h("p", { class: "hint", text: t("A mount is a spot where another part, or the robot, bolts on.") }));
    }
    return h("section", { class: "insp-section" }, ...rows);
  },
});
onPart(() => {
  if (part.pendingMount && !(part.sel.kind === "body" && part.sel.keys.has(part.pendingMount.body))) {
    part.pendingMount = null;
    if (view3d.pose) view3d.pose();
  }
});

// -- collision ---------------------------------------------------------------------------------------------------
const COLLISION = [["none", () => t("Only shows (doesn't touch anything)")], ["wheel", () => t("A wheel")],
  ["shaped", () => t("Touches things, as shaped")], ["simple", () => t("Touches things, as a simple box")]];
// [name pattern, the question, the mode it suggests, the button]
const LOOKS = [[/hook|latch|claw/i, () => t("This looks like a hook: make it touch things as shaped?"), "shaped", () => t("Yes, as shaped")],
  [/wheel|tread|roller/i, () => t("This looks like a wheel: make it touch things as a wheel?"), "wheel", () => t("Yes, as a wheel")]];

addSection({
  id: "collision",
  when: (c) => !!c.body,
  render: (c) => {
    const b = c.body;
    const sel = h("select", { id: "part-collision" },
      c.plugin && !b.collision ? h("option", { value: "" }, t("As the CAD plugin made it")) : null,
      ...COLLISION.map(([v, words]) => h("option", { value: v }, words())));
    sel.value = b.collision || "";
    sel.addEventListener("change", () => { if (live(sel) && sel.value) editOp("set_collision", { body: b.name, mode: sel.value }); });
    const rows = [h("h3", { text: t("Touching things") }), field(t("How it touches things"), sel, "mode",
      t("Hooks and claws that grab need to touch things. A wheel needs a joint that turns."))];
    if (c.plugin && b.collision) {
      rows[1].dataset.from = "here";
      rows[1].append(h("p", { class: "hint part-origin", text: t("Changed here.") }));
    }
    const look = LOOKS.find(([re]) => re.test(b.name));
    const turns = !!b.joint && b.joint.kind === "hinge";
    if (look && (look[2] !== "wheel" || turns) && (b.collision || "none") === "none" && !c.ro) {
      rows.push(h("p", { class: "part-suggest" }, look[1]() + " ",
        h("button", { type: "button", class: "btn btn-small", id: "part-collision-suggest",
          onclick: () => editOp("set_collision", { body: b.name, mode: look[2] }) }, look[3]())));
    }
    if (c.plugin ? b.wheel : b.collision === "wheel") rows.push(treadRow(c, b));
    rows.push(bumperRow(c, b), frameRow(c, b));
    if (touches(c, b)) rows.push(...gripRows(c, b));
    return h("section", { class: "insp-section" }, ...rows);
  },
});

// "Drive wheel (tread)" (a body set to touch things as a wheel, or plugin mode's below; the op set_tread): a wheel's
// cylinder is a tread, touching the carpet with the stock drivetrains' tread contact, and the blocks, the terrain runs
// and the checks count it as a drive wheel. Automatic (tread unset) lets the build decide by the floor: a wheel that
// rests on it is one (cad/build.py, FLOOR_TOUCH). The build's answer, tread_auto, is shown in the Automatic choice
// itself (null until a build has made the wheel), so a student sees what Automatic means before overriding it either
// way.
// Plugin mode (a body with a wheel cylinder, b.wheel): the first choice is the CAD plugin's answer (tread_auto: the
// add-on's own floor rule), and the row says whether the choice was changed here (the overlay's tread) or is the
// plugin's, as the plugin mode's other rows do.
const TREAD = { auto: null, yes: true, no: false };
function treadRow(c, b) {
  const auto = b.tread_auto;
  const autoWords = c.plugin ? (auto ? t("From the CAD plugin: yes (it rests on the floor)") : t("From the CAD plugin: no"))
    : auto == null ? t("Automatic (by the floor)")
      : auto ? t("Automatic: yes (it rests on the floor)") : t("Automatic: no (it doesn't rest on the floor)");
  const sel = h("select", { id: "part-tread" }, h("option", { value: "auto" }, autoWords),
    h("option", { value: "yes" }, t("Yes, a drive wheel")), h("option", { value: "no" }, t("No (a flywheel, a roller)")));
  sel.value = b.tread == null ? "auto" : b.tread ? "yes" : "no";
  sel.disabled = !!c.ro;
  sel.addEventListener("change", () => { if (live(sel)) editOp("set_tread", { body: b.name, tread: TREAD[sel.value] }); });
  const on = b.tread == null ? auto : b.tread;
  const hint = on == null ? t("A wheel that rests on the floor is a drive wheel: it touches the carpet as the stock drivetrains' wheels do.")
    : on ? (b.tread == null ? t("It rests on the floor, so it's a drive wheel, with the stock drivetrains' tread contact.")
      : t("A drive wheel: it touches the carpet with the stock drivetrains' tread contact."))
      : (b.tread == null ? (c.plugin ? t("The CAD plugin didn't make it a drive wheel: it touches things as a plain wheel, as a flywheel or a roller does.")
        : t("It doesn't rest on the floor, so it isn't a drive wheel: a flywheel or a roller, say."))
        : t("Not a drive wheel: it touches things as a plain wheel, as a flywheel or a roller does."));
  return markOrigin(c, b, "tread", field(t("Drive wheel (tread)"), sel, "tread", hint));
}

// Plugin mode: say on a choice's row whether it was changed here (the overlay has `key` for the body) or is the CAD
// plugin's, as data-from="here" | "plugin" and a line (a choice has no box to empty, so not part_helpers' origin()).
// `mixed`: the plugin's choice is "some pieces" (it marks piece by piece), and the line says so.
function markOrigin(c, b, key, row, mixed = false) {
  if (!c.plugin) return row;
  const here = (b.changed || []).includes(key);
  row.dataset.from = here ? "here" : "plugin";
  row.append(h("p", { class: "hint part-origin", text: here ? t("Changed here.")
    : mixed ? t("Some pieces: from the CAD plugin.") : t("From the CAD plugin.") }));
  return row;
}

// Set to only show: nothing of the body's own touches things (a plugin part's body: its plugin collision, or none
// set here; the state's only_shows).
const onlyShows = (c, b) => (c.plugin ? !!b.only_shows : (b.collision || "none") === "none");

// Plugin mode: the bumper and frame choice a click on the box makes. The plugin's marks may be "mixed" (some pieces of
// the body marked: the add-on marks piece by piece); a tick then cycles some pieces -> all -> none -> some pieces
// again (null: the key goes, back to the plugin's own). A plain choice just flips; picking the plugin's own again takes
// the key out on the server.
function nextMark(now, plugin) {
  if (plugin === "mixed") return now === "mixed" ? true : now === true ? false : null;
  return now !== true;
}

// "It's a bumper" (the op set_bumper) and "It's the frame" (set_frame_body), one checkbox row each. A bumper's pieces
// are built as bumper geoms, which inspection leaves out of the frame perimeter and the reach; a frame body's
// collision is built as frame geoms, and inspection measures the frame perimeter by the outline of every frame geom
// on the robot's body (rails marked one by one are outlined together), not by the largest box there (a belly pan,
// say). Set to only show, either touches as a simple box. A body is a bumper or the frame, never both (the ops refuse
// it): while one is ticked the other is grayed out and its hint says why. Plugin mode: a mark may be "mixed" (an
// indeterminate box, which doesn't gray out the other), a tick marks only the pieces the plugin left unmarked, and a
// wheel can't be either (both grayed, saying why).
function markRow(c, b, key) {
  const bumper = key === "bumper";
  const other = bumper ? "frame" : "bumper";
  const id = bumper ? "part-bumper" : "part-frame";
  const now = b[key], otherOn = b[other] === true || (!c.plugin && !!b[other]);
  const wheel = c.plugin && !!b.wheel;
  const check = h("input", { type: "checkbox", id });
  check.checked = now === true || (!c.plugin && !!now);
  check.indeterminate = now === "mixed";
  check.disabled = !!c.ro || wheel || (!check.checked && otherOn);
  check.addEventListener("change", () => {
    if (!live(check)) return;
    const on = c.plugin ? nextMark(now, b[`${key}_plugin`]) : check.checked;
    editOp(bumper ? "set_bumper" : "set_frame_body", { body: b.name, [key]: on });
  });
  const hint = wheel ? t("It's a wheel, and a wheel isn't a bumper or the frame.")
    : !check.checked && otherOn
      ? (bumper ? t("It's the frame, and a bumper isn't part of the frame: untick It's the frame to make it a bumper.")
        : t("It's a bumper, and a bumper isn't part of the frame: untick It's a bumper to make it the frame."))
      : check.checked && onlyShows(c, b)
        ? (bumper ? t("It touches things as a simple box, as bumpers do. Inspection leaves it out of the frame and the reach.")
          : t("It touches things as a simple box, so inspection can measure the frame perimeter by it."))
        : (bumper ? t("Bumpers can stick out past the frame: inspection leaves them out of the frame and the reach.")
          : t("Inspection measures the frame perimeter around every body marked as the frame, not the largest plate."));
  // plugin mode, ticked here while the plugin marked some pieces the other way: those pieces keep their mark (a tick
  // marks only the unmarked pieces), and the line says so
  const kept = c.plugin && check.checked && b[other] === "mixed"
    ? " " + (bumper ? t("Its pieces the CAD plugin marked as the frame stay the frame.")
      : t("Its pieces the CAD plugin marked as bumpers stay bumpers.")) : "";
  return markOrigin(c, b, key, h("div", { class: "field part-own", dataset: { field: key } },
    h("label", { class: "part-check-label", for: id }, check, " " + (bumper ? t("It's a bumper") : t("It's the frame"))),
    h("p", { class: "hint", text: hint + kept })), b[`${key}_plugin`] === "mixed");
}
const bumperRow = (c, b) => markRow(c, b, "bumper");
const frameRow = (c, b) => markRow(c, b, "frame");

// A body touches things when it is set to (plugin mode: unless set to only show; the plugin's own may touch). A
// wheel's tread keeps its own friction, so a wheel has no grip (plugin mode: a drive wheel, its tread the overlay's
// choice or else the plugin's).
const touches = (c, b) => (c.plugin ? (b.collision || "plugin") : b.collision || "none") !== "none" && b.collision !== "wheel"
  && !(c.plugin && b.wheel && (b.tread ?? b.tread_auto));
let gripOwnAsked = null;    // the body whose Grip picker shows "My own number…" before a number is typed
onPart(() => { if (part.sel.kind !== "body") gripOwnAsked = null; });

// The Grip row: the materials with their friction estimates (ruling P27: two with the same estimate read the same),
// and my own number, a measured friction. Import mode writes the built folder, so it waits while a build runs.
function gripRows(c, b) {
  const mats = (part.materials && part.materials.grips) || [];
  const own = typeof b.grip === "number" || gripOwnAsked === b.name;
  const building = !c.plugin && c.state.build && c.state.build.state === "building";
  const sel = h("select", { id: "part-grip" },
    h("option", { value: "" }, defaultGrip()),
    ...mats.map(([k, label, mu]) => h("option", { value: k }, t("{material} — {friction}, estimate", { material: label, friction: +mu.toPrecision(6) }))),
    h("option", { value: "own" }, t("My own number…")));
  sel.value = own ? "own" : b.grip == null ? "" : b.grip;
  sel.addEventListener("change", () => {
    if (!live(sel)) return;
    if (sel.value === "own") {    // ask for the number first; the edit goes when it is typed
      gripOwnAsked = b.name;
      render();
      const el = document.getElementById("part-grip-own");
      if (el) el.focus();
      return;
    }
    gripOwnAsked = null;
    editOp("set_grip", { body: b.name, grip: sel.value || null });
  });
  if (building) sel.disabled = true;
  const rows = [field(t("Grip"), sel, "grip", building ? t("Wait for the parts to update, then pick it.")
    : t("What its pads are made of, for gripping a game piece. Friction values are estimates (UNCALIBRATED); docs/guide/test-tab.md says how to measure yours."))];
  if (own) {
    const v = box({ id: "part-grip-own", type: "text", inputmode: "decimal", placeholder: "0.9",
      value: typeof b.grip === "number" ? String(b.grip) : "" }, async (text) => {
      const x = number(text, "grip");
      if (Number.isNaN(x) || x === null) return;
      const r = await editOp("set_grip", { body: b.name, grip: x });
      if (r && r.ok && gripOwnAsked === b.name) { gripOwnAsked = null; render(); }     // the number shows it now
    });
    if (building) v.disabled = true;
    rows.push(field(t("My own friction"), v, "grip_own", t("A friction you measured with a sled pull, such as 0.9.")));
  }
  return rows;
}

// -- couplings and loops ("More") --------------------------------------------------------------------------------
let loopWith = null;   // the body chosen for a new loop (kept across redraws)
const linkDraft = { with: null, ratio: "1" };   // the new coupling's other joint and ratio, kept across redraws

function pickPin(name, other) {
  if (!needView()) return;
  loopWith = other;
  view3d.startPick({
    owner: selSig(),
    hint: t("Click where {body} and {other} are pinned together.", { body: name, other }),
    onPick: async (hit) => {
      view3d.cancelPick();
      await editOp("add_loop", { body1: name, body2: other, point: robotToCad(rt(), hit.rest) });
    },
    // the pin from the tree (it may be hidden inside what it joins): the middle of its center line
    onPiece: async (key) => {
      const { status, data } = await api("POST", "/api/part/axis", { piece: key, kind: "round" });
      if (status !== 200) return { again: why(data) };
      view3d.cancelPick();
      await editOp("add_loop", { body1: name, body2: other, point: data.point });
    },
  });
}

addSection({
  id: "links",
  when: (c) => !!c.body && !c.plugin,
  render: (c) => {
    const b = c.body, s = c.state;
    const rows = [];
    // couplings: this joint turns (or slides) with another one
    const couples = (s.couplings || []).filter((x) => x.a === b.name || x.b === b.name);
    rows.push(h("h4", { text: t("Turns with another joint") }));
    if (couples.length) rows.push(h("ul", { class: "part-body-list" }, ...couples.map((x) => h("li", {},
      t("{b} moves {ratio} × {a}", { a: x.a, ratio: fmtNum(x.ratio), b: x.b }) + " ",   // b = ratio × a
      h("button", { type: "button", class: "linklike", "aria-label": t("Remove the coupling of {a} and {b}", { a: x.a, b: x.b }),
        onclick: () => editOp("remove_coupling", { a: x.a, b: x.b }) }, t("remove")),
      x.suggested ? looksRight(`part-confirm-coupling-${x.a}-${x.b}`, t("Scrimmage guessed this coupling from Inventor."), { coupling: [x.a, x.b] }) : null))));
    const others = s.bodies.filter((x) => x.name !== b.name && x.joint);
    if (!b.joint) rows.push(h("p", { class: "hint", text: t("Give it a joint first: a coupling links two joints, like gears or a belt.") }));
    else if (!others.length) rows.push(h("p", { class: "hint", text: t("No other body has a joint yet.") }));
    else {
      const w = h("select", { id: "part-couple-with" }, ...others.map((x) => h("option", { value: x.name }, x.name)));
      if (linkDraft.with && others.some((x) => x.name === linkDraft.with)) w.value = linkDraft.with;
      w.addEventListener("change", () => { linkDraft.with = w.value; });
      const ratio = h("input", { type: "text", id: "part-couple-ratio", inputmode: "decimal", value: linkDraft.ratio, autocomplete: "off" });
      ratio.addEventListener("input", () => { linkDraft.ratio = ratio.value; });
      // added as {a: this body, b: the other}: the other joint moves ratio × this one
      rows.push(field(t("Other joint"), w, "b"),
        field(t("Times this joint"), ratio, "ratio", t("1 means the other joint moves as much as this one; −1 the other way; 2 twice as far.")),
        buttons(t("New coupling"), btn("part-couple-add", t("Add"), () => {
          const r = number(ratio.value.trim(), "ratio");
          if (Number.isNaN(r)) return;
          editOp("add_coupling", { a: b.name, b: w.value, ratio: r === null ? 1 : r });
        })));
    }
    // loops: pinned to another body (a four-bar's last link)
    const loops = (s.loops || []).filter((x) => x.body1 === b.name || x.body2 === b.name);
    rows.push(h("h4", { text: t("Pinned to another body") }));
    if (loops.length) rows.push(h("ul", { class: "part-body-list" }, ...loops.map((x) => h("li", {},
      t("{a} and {b}", { a: x.body1, b: x.body2 }) + " ",
      h("button", { type: "button", class: "linklike", "aria-label": t("Remove the pin between {a} and {b}", { a: x.body1, b: x.body2 }),
        onclick: () => editOp("remove_loop", { body1: x.body1, body2: x.body2 }) }, t("remove")),
      x.suggested ? looksRight(`part-confirm-loop-${x.body1}-${x.body2}`, t("Scrimmage guessed this pin from Inventor."), { loop: [x.body1, x.body2] }) : null))));
    const all = s.bodies.filter((x) => x.name !== b.name);
    if (all.length) {
      const w = h("select", { id: "part-loop-with" }, ...all.map((x) => h("option", { value: x.name }, x.name)));
      if (loopWith && all.some((x) => x.name === loopWith)) w.value = loopWith;
      w.addEventListener("change", () => { loopWith = w.value; });
      rows.push(field(t("Pinned to"), w, "body2", t("For a linkage that closes on itself, like a four-bar.")),
        buttons(t("New pin"), btn("part-loop-pick", t("Click the pin"), () => pickPin(b.name, w.value))));
    }
    return h("section", { class: "insp-section" }, details("links", t("More: turns with another joint, pinned to another body"), rows,
      part.errors.some((e) => ["a", "b", "ratio", "body1", "body2"].includes(e.field))
      || couples.some((x) => x.suggested) || loops.some((x) => x.suggested)));   // a guess to check: shown
  },
});

// Picking stops when the selection it was for changes, or the part goes read-only.
onPart(() => {
  if (!view3d.picking || !view3d.picking()) return;
  const owner = view3d.pickOwner();
  if (part.state.read_only_reason || (owner && owner !== selSig())) view3d.cancelPick();
});
