// The Bench tab's Put on a robot…: pick a robot config (the session folder's or its parent's), answer what the idea's
// plates are on a robot (decision 14: the one the balls drop onto, and a moving one), then the robot opens in the
// Robot tab with Add filled in for the idea (app.js reads add_bench from the hash, decision 13).
// And the Fit dialog's Use on a robot… (#188, openFitUse): pick a robot config the same way (those whose [shooter]
// can't take the fit shown, not pickable, with why), then the robot opens in the Robot tab and its [shooter] is set
// to shoot from the fit there (app.js reads use_fit from the hash: the Launcher's source Bench fit, one Undo).

import { $, h, api, notice, sessionToken } from "./app.js";
import { units } from "./units.js";
import { t } from "./i18n.js";
import { bench, shownIdea, setKeys, valueOf, failed } from "./bench.js";
import { fileOf } from "./bench_fields.js";

const ANSWERS = [["floor", () => t("The floor")], ["belt", () => t("A belt")], ["part", () => t("Part of the idea")]];
const WHY = {
  moving: () => t("Its surface moves ({key}). On a robot a plate moves only with the robot, unless it is a belt a shaft runs.", { key: "surface_speed" }),
  under_inlet: () => t("The balls drop onto it. On a robot the floor is the field's carpet."),
};
let put = null;   // the dialog's idea: {file, idea (its absolute path), shafts, plates: Map name -> {fs, written, pending, surface_speed}}

function showErrors(list) {
  const ul = $("#bench-put-errors");
  ul.replaceChildren(...list.map((e) => h("li", { text: e.message })));
  ul.hidden = !list.length;
}

const answerOf = (fs) => { const x = fs.querySelector("input[type=radio]:checked"); return x ? x.value : null; };

// The plate's answer as bench keys ({error} when the belt's pulley diameter isn't a length); null when unanswered.
// A belt's surface speed comes from its shaft, so its surface_speed goes; another answer leaves no belt keys, and a
// moving plate's surface_speed as the dialog found it (a belt answered first took it out of the file).
function valuesOf(name, fs) {
  const answer = answerOf(fs);
  if (!answer) return null;
  const k = (x) => `plate.${name}.${x}`;
  const send = (key, v) => [valueOf(key).sendKey, v];
  if (answer !== "belt") {
    const speed = put.plates.get(name).surface_speed;
    return Object.fromEntries([send(k("role"), answer), send(k("shaft"), null), send(k("pulley_diameter"), null),
      ...(speed !== undefined ? [send(k("surface_speed"), speed)] : [])]);
  }
  const shaft = fs.querySelector("select").value;
  if (!shaft) return { error: t("The idea has no shaft to run a belt.") };
  const d = units.parse(fs.querySelector("input[inputmode=decimal]").value, "length");
  if (typeof d === "object" || !(d > 0)) return { error: t("Give {plate}'s pulley diameter: {why}", { plate: name, why: typeof d === "object" ? d.error : t("above 0") }) };
  return Object.fromEntries([send(k("role"), "belt"), send(k("shaft"), shaft),
    send(k("pulley_diameter"), fileOf(valueOf(k("pulley_diameter")), d)), send(k("surface_speed"), null)]);
}

// Write one plate's answer (one edit); on a refusal its choice goes back to the one last written.
function writePlate(name) {
  const p = put.plates.get(name);
  const file = put.file;
  const values = valuesOf(name, p.fs);
  if (!values || values.error) {
    if (values) showErrors([{ message: values.error }]);
    return Promise.resolve(false);
  }
  const sent = JSON.stringify(values);
  p.pending = (async () => {
    if (sent === p.written) return true;
    const ok = await setKeys(Object.entries(values), null, file, `plate.${name}.role`);
    if (ok) { p.written = sent; p.answer = answerOf(p.fs); showErrors([]); return true; }
    const e = bench.errors;
    showErrors(e.file === file && e.list.length ? e.list : [{ message: t("What {plate} is wasn't saved.", { plate: name }) }]);
    for (const r of p.fs.querySelectorAll("input[type=radio]")) r.checked = r.value === p.answer;
    p.fs.querySelector(".bench-put-belt").hidden = p.answer !== "belt";
    return false;
  })();
  const mine = p.pending;
  mine.finally(() => { if (p.pending === mine) p.pending = null; });   // settled: a later Open never waits on it
  return mine;
}

function plateQuestion(plate) {
  const name = plate.name;
  const pick = (v) => {
    const fs = put.plates.get(name).fs;
    fs.querySelector(".bench-put-belt").hidden = v !== "belt";
    if (v !== "belt" || valuesOf(name, fs).error === undefined) writePlate(name);
  };
  const noShaft = !put.shafts.length;
  const answers = ANSWERS.map(([v, words]) => h("label", { title: v === "belt" && noShaft ? t("The idea has no shaft to run a belt.") : null },
    h("input", { type: "radio", name: `bench-put-plate-${name}`, value: v, disabled: v === "belt" && noShaft, onchange: () => pick(v) }),
    h("span", { text: words() })));
  const onBelt = () => { const fs = put.plates.get(name).fs; if (answerOf(fs) === "belt") writePlate(name); };
  const sid = `bench-put-shaft-${name}`, did = `bench-put-pulley-${name}`;
  const belt = h("div", { class: "bench-put-belt", hidden: true },
    h("div", { class: "field" }, h("label", { for: sid, text: t("The shaft that runs it") }),
      h("select", { id: sid, onchange: onBelt }, ...put.shafts.map((s) => h("option", { value: s }, s)))),
    h("div", { class: "field" }, h("label", { for: did, text: t("Pulley diameter ({unit})", { unit: units.name("length") }) }),
      h("input", { id: did, inputmode: "decimal", autocomplete: "off", onchange: onBelt })));
  return h("fieldset", { class: "bench-put-q", dataset: { plate: name } },
    h("legend", { text: t("Plate {plate}", { plate: name }) }),
    h("p", { class: "hint", text: `${WHY[plate.why]()} ${t("Is this the floor, a belt, or part of the idea?")}` }),
    ...answers, belt);
}

export function initPut() {
  const dlg = $("#bench-put-dialog");
  for (const b of dlg.querySelectorAll("[data-close]")) b.addEventListener("click", () => dlg.close());
  $("#bench-put").addEventListener("click", async () => {
    const i = shownIdea();
    if (!i || !i.robot || !i.robot.ok) return;
    const { status, data } = await api("GET", `/api/bench/robots?file=${encodeURIComponent(i.file)}`);
    if (status !== 200) {
      notice(t("Can't put this idea on a robot: {why}", { why: failed(data, status)[0].message }), "error");
      return;
    }
    put = { file: i.file, idea: data.idea, shafts: data.shafts, plates: new Map() };
    const none = !data.robots.length;
    $("#bench-put-robots").replaceChildren(...data.robots.map((r, k) => h("label", { class: "bench-compare-item", title: r.path },
      h("input", { type: "radio", name: "bench-put-robot", value: r.path, checked: k === 0 }), h("span", { text: r.display_path }))));
    $("#bench-put-robots-field").hidden = none;
    $("#bench-put-none").hidden = !none;
    $("#bench-put-go").hidden = none;
    const qs = none ? [] : data.plates.map((p) => plateQuestion(p));
    $("#bench-put-plates").replaceChildren(...qs);
    const speeds = new Map(data.plates.map((p) => [p.name, p.surface_speed]));
    for (const fs of qs) put.plates.set(fs.dataset.plate, { fs, written: null, answer: null, pending: null, surface_speed: speeds.get(fs.dataset.plate) });
    showErrors([]);
    dlg.showModal();
  });
  $("#bench-put-start").addEventListener("click", () => { dlg.close(); import("./chooser.js").then((m) => m.openChooser("robot")); });
  units.onChange(() => {   // the pulley diameter's label in the new units (what is typed stays, as parse reads it)
    for (const el of document.querySelectorAll("#bench-put-plates .bench-put-belt label[for^='bench-put-pulley-']")) {
      el.textContent = t("Pulley diameter ({unit})", { unit: units.name("length") });
    }
  });
  dlg.querySelector("form").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!put) return;
    const robot = dlg.querySelector("#bench-put-robots input:checked");
    if (!robot) { showErrors([{ message: t("Pick a robot.") }]); return; }
    // every answer given is written first (a pulley diameter typed but not yet saved, too); unanswered ones are asked again next time
    // (a write on its way is waited for; a refused one put its question back, so it is asked again next time)
    for (const [name, p] of put.plates) {
      if (p.pending) await p.pending;
      if (answerOf(p.fs) && !(await writePlate(name))) return;
    }
    const go = $("#bench-put-go");
    go.disabled = true;
    const { status, data } = await api("POST", "/api/app/open", { path: robot.value });
    if (status === 200 && data.ok) {
      // not location.hash: its hashchange would switch tabs, and setTab writes the hash again without add_bench
      history.replaceState(null, "", `#robot&token=${encodeURIComponent(sessionToken())}&add_bench=${encodeURIComponent(put.idea)}`);
      location.reload();
      return;
    }
    go.disabled = false;
    const why = (data.errors && data.errors[0] && data.errors[0].message) || t("the server answered {status}", { status });
    showErrors([{ message: status === 409 ? t("Can't switch right now: {why}", { why }) : why }]);
  });
}

// -- Use on a robot… (the Fit dialog) ------------------------------------------------------------------------------
let use = null;   // {fit: the fit's absolute path}

function useErrors(list) {
  const ul = $("#bench-fit-use-errors");
  ul.replaceChildren(...list.map((e) => h("li", { text: e.message })));
  ul.hidden = !list.length;
}

// Open Use on a robot… for the idea `file`'s fit (the Fit dialog closes for it).
export async function openFitUse(file) {
  const { status, data } = await api("GET", `/api/bench/fit_robots?file=${encodeURIComponent(file)}`);
  if (status !== 200) {
    notice(t("Can't use the fit on a robot: {why}", { why: failed(data, status)[0].message }), "error");
    return;
  }
  use = { fit: data.fit };
  const first = data.robots.findIndex((r) => r.ok);
  $("#bench-fit-use-robots").replaceChildren(...data.robots.map((r, k) => h("div", { class: "bench-fit-use-robot" },
    h("label", { class: "bench-compare-item", title: r.path },
      h("input", { type: "radio", name: "bench-fit-use-robot", value: r.path, checked: k === first, disabled: !r.ok }),
      h("span", { text: r.display_path })),
    r.ok ? null : h("p", { class: "hint bench-fit-use-why", text: r.why }))));
  const none = !data.robots.length;
  $("#bench-fit-use-robots-field").hidden = none;
  $("#bench-fit-use-none").hidden = !none;
  $("#bench-fit-use-go").hidden = none;
  $("#bench-fit-use-go").disabled = first < 0;
  useErrors(!none && first < 0 ? [{ message: t("None of these robots has a ball shooter that can shoot from this fit.") }] : []);
  const fitDlg = $("#bench-fit-dialog");
  if (fitDlg.open) fitDlg.close();
  $("#bench-fit-use-dialog").showModal();
}

export function initFitUse() {
  const dlg = $("#bench-fit-use-dialog");
  for (const b of dlg.querySelectorAll("[data-close]")) b.addEventListener("click", () => dlg.close());
  $("#bench-fit-use-start").addEventListener("click", () => { dlg.close(); import("./chooser.js").then((m) => m.openChooser("robot")); });
  dlg.querySelector("form").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!use) return;
    const robot = dlg.querySelector("#bench-fit-use-robots input:checked");
    if (!robot) { useErrors([{ message: t("Pick a robot.") }]); return; }
    const go = $("#bench-fit-use-go");
    go.disabled = true;
    const { status, data } = await api("POST", "/api/app/open", { path: robot.value });
    if (status === 200 && data.ok) {
      // as Put on a robot…: not location.hash (its hashchange would switch tabs before the reload)
      history.replaceState(null, "", `#robot&token=${encodeURIComponent(sessionToken())}&use_fit=${encodeURIComponent(use.fit)}`);
      location.reload();
      return;
    }
    go.disabled = false;
    const why = (data.errors && data.errors[0] && data.errors[0].message) || t("the server answered {status}", { status });
    useErrors([{ message: status === 409 ? t("Can't switch right now: {why}", { why }) : why }]);
  });
}
