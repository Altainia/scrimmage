// The Drive tab: drive the open robot live. Start / Stop the session (POST /api/live/start|stop), the Driver
// Station bar (mode, Enable / Disable, the match: station, FMS, match timer and game data, joystick ports 0-5 fed by the keyboard or browser gamepads), sim controls
// (Pause / Resume, Step, speed), the live 3D view with a HUD, and the readouts (pose, speed, battery, motors,
// joints, up to 4 plotted signals, console tail). See the docstring of scrimmage/assembler/server.py for the API
// and the stream protocol.
//
// Everything after Start goes over the stream (livestream.js): {"type": "cmd", cmd, ...} for the controls and
// {"type": "input", ports} every 20 ms while the socket is open. Frames with source 0 move the live view; state
// messages with source "live" drive the rest of the page. When the socket drops, the server disables and pauses
// the session; after reconnecting the page shows it paused and the student resumes it (no auto-resume).
//
// Poke tools (minifield.js: set the pose by dragging, move an object; Push; Reset) and Record / "Save as
// scenario…" (POST /api/live/save_recording, then /api/scenario/open and the Scenario tab) are commands too.
// Start asks (#discard-dialog) before it drops a recording that was never saved, and opens the robot code panel's
// start picker (code_start.js) first while nobody has picked where the robot starts.
// The stream is the page's one connection (sharedStream), shared with the run panel's Watch view.
//
// The Driver Station choice (#drive-ds-source, before Start; it starts from the config's [driver_station] real and is
// fixed while a session runs): with "The FRC Driver Station app" the real DS drives the robot. The bar then says so
// and shows what the robot reports (mode, enabled, station, FMS, match time); Mode, Enable / Disable, the Match
// inputs, the joystick ports, Pause / Step and Record are off, with tooltips saying why, and the page sends no
// joystick inputs or DS commands.
//
// Keys on the Drive tab: Enter enables (unless a button has focus: Enter presses it), Space always disables (even on a
// focused button); neither while typing in a text box or while a dialog is open.
// While the device check (code_devices.js) has devices that don't match the model, a line under the banner says how many,
// with "see Robot code" (the panel's device table).
// Test hook: window.__scrimmage.live = {state, frames, lastFrame: {t, poses}, connected, plots, assignments, posting,
// startProblem, renderErrors (the redraw parts that failed, each once)}.

import { $, h, api, edit, notice, ownRobot, registerTab, setTab, showPath, currentTab, store, showMeasure, readMeasure, measureError, convertTyped } from "./app.js";
import { units } from "./units.js";
import { lastSep } from "./paths.js";
import { sharedStream } from "./livestream.js";
import { LiveView } from "./live3d.js";
import { InputRouter, KEYBOARD, isEditable, isDrivingKey } from "./gamepad.js";
import { renderReadouts, Plot } from "./readouts.js";
import { slowText } from "./speedline.js";
import { MiniField } from "./minifield.js";
import { i18n, t, tn, live as L, liveAttr, markup } from "./i18n.js";

const PORTS = 6;
const INPUT_PERIOD = 20;          // ms between input messages (50 Hz)
const SIGNALS = 4;
const SHOWN_AXES = 6, SHOWN_BUTTONS = 10;
const MAX_AXES = 12, MAX_BUTTONS = 32, MAX_POVS = 12;   // what the server takes per port
const MODES = ["teleop", "auto", "utility"];
const RTF_WINDOW = 1000;          // ms of wall time the real-time factor is measured over
const MODE_SETTLE = 1000;         // ms a mode sent from this page outranks an older chosen_mode from the server
const MATCH_CONTROLS = { station: "#drive-station", fms: "#drive-fms", timer: "#drive-timer", game_data: "#drive-game-data",
                         auto_seconds: "#drive-auto_seconds", teleop_seconds: "#drive-teleop_seconds" };
const LENGTHS = { auto_seconds: () => t("Auto length"), teleop_seconds: () => t("Teleop length") };
// What is off while the FRC Driver Station app drives, and why (the tooltips); the server refuses these commands too.
const realDsWhy = () => t("The FRC Driver Station app is driving: use it instead");
const realDsNoPause = () => t("The FRC Driver Station runs the robot in real time, so it can't be paused");
const realDsNoRecord = () => t("Recording doesn't work while the FRC Driver Station app is driving");
const REAL_DS_OFF = new Set(["mode", "enable", "disable", "match", "pause", "resume", "step", "record_start"]);
const REAL_DS_MODE_TEXT = { teleop: () => t("Teleop enabled"), auto: () => t("Auto enabled"), utility: () => t("Utility enabled"), disabled: () => t("Disabled"), unknown: () => t("Enabled (mode unknown)") };
const STATE_TEXT = {
  idle: () => t("Not started"), starting: () => t("Starting the robot program…"), running: () => t("Running"),
  paused: () => t("Paused"), stopped: () => t("Stopped"), error: () => t("Error"),
};
// The session's mode (a key) in words
const MODE_WORD = { teleop: () => t("Teleop"), auto: () => t("Auto"), utility: () => t("Utility"), disabled: () => t("Disabled") };
const modeWord = (m) => (MODE_WORD[m] ? MODE_WORD[m]() : m);

const drive = {
  started: false,       // the stream, view and input loop are up (on first show)
  stream: null,
  connected: false,
  view: null,           // LiveView, or null when WebGL isn't available
  router: null,
  state: null,          // the latest live state message (or /api/live/info's status before any)
  frames: 0,
  lastFrame: null,
  mode: "teleop",       // the chosen mode (the effective one is "disabled" while not enabled)
  modeSent: null,       // {mode, at}: a mode this page just sent; the server's chosen_mode catches up shortly
  modeWaiting: null,    // a mode picked while enabled that needs an opmode chosen first: sent with the choice
  matchSent: {},        // key -> {value, at}: a match setting this page just sent, likewise
  port0Default: true,   // port 0 still holds the keyboard it got at load (a gamepad connected later takes it)
  startProblem: null,   // why the robot can't be driven (/api/live/info's start_problem): Start is disabled
  practiceSending: false,   // the Practice switch's edit is on its way
  startError: null,     // why the last Start press failed (busy, bad speed, no answer); Start stays usable
  notBuilt: false,      // it failed because the Java code hasn't built (start/not_built): the banner links Build now
  posting: false,       // a Start request is on its way
  startTaken: false,    // the server took a Start, and no state message since has said it is starting (or ended)
  starts: 0,            // Starts the server has taken (so a late answer about an earlier one is ignored)
  messages: 0,          // state messages received from the stream
  picks: new Array(SIGNALS).fill(""),
  sentPicks: "[]",
  plots: [],
  consoleSeq: null,
  rtf: [],              // [wall ms, sim t] samples for the real-time factor
  robotVersion: null,
  field: null,          // the poke panel's MiniField
  movers: null,         // {root, objects: [[name, mover index]]} from the live view
  saving: false,        // a save request is on its way
  realDsDefault: false, // the config's [driver_station] real (/api/live/info): where the Driver Station choice starts
  stationDefault: "blue1", // the config's [match] station (/api/live/info): where the Station choice starts
  stationChoice: null,  // the Station picked (while stopped, or the session's last): the next Start's; null: the default
  dsTouched: false,     // the student picked the Driver Station choice themselves
};

const isLive = (s) => !!s && (s.state === "running" || s.state === "paused");
const isActive = (s) => isLive(s) || (!!s && s.state === "starting");

function send(obj) {
  return drive.stream ? drive.stream.send(obj) : false;
}

function cmd(name, fields = {}) {
  if (!isLive(drive.state)) return false;
  if (realDs(drive.state) && REAL_DS_OFF.has(name)) return false;   // the FRC Driver Station app has these
  return send({ type: "cmd", cmd: name, ...fields });
}

// The FRC Driver Station app drives the session that is starting, running or paused: the server says so once the
// session runs (state.real_ds); while Start is on its way and while it starts, the choice it was started with (the
// server refuses inputs from the moment it takes the Start).
function realDs(s) {
  if (isLive(s)) return !!s.real_ds;
  return (isActive(s) || drive.posting || drive.startTaken) && $("#drive-ds-source").value === "real";
}

// A control's tooltip: `why` while it is off for a reason, else its own title from the page.
function setWhy(el, why) {
  if (el.dataset.title === undefined) el.dataset.title = el.getAttribute("title") || "";
  const title = why || markup(el, "title") || el.dataset.title;     // the page's own title, in today's language
  if (title) el.title = title;
  else el.removeAttribute("title");
}

// The mini-field's pokes also go while the robot program starts: the session applies them once it runs.
function poke(name, fields) {
  if (!isActive(drive.state)) return false;
  return send({ type: "cmd", cmd: name, ...fields });
}

// -- inputs -------------------------------------------------------------------------------------------------
const clampAxis = (v) => Math.max(-1, Math.min(1, Number(v) || 0));
const cleanPov = (v) => (Number.isInteger(v) && v >= 0 && v <= 359 ? v : -1);

function cleanInputs(pi) {
  return {
    axes: pi.axes.slice(0, MAX_AXES).map(clampAxis),
    buttons: pi.buttons.slice(0, MAX_BUTTONS).map(Boolean),
    povs: pi.povs.slice(0, MAX_POVS).map(cleanPov),
  };
}

const zeroInputs = () => ({ axes: new Array(SHOWN_AXES).fill(0), buttons: new Array(SHOWN_BUTTONS).fill(false), povs: [-1] });

function pollInputs() {
  const ports = {};
  for (const [port, pi] of Object.entries(drive.router.poll())) ports[port] = cleanInputs(pi);
  return ports;
}

function inputTick() {
  const ports = pollInputs();
  if (drive.connected && !realDs(drive.state)) send({ type: "input", ports });
  if (currentTab() === "drive") renderPortBars(ports);
}

function connectedPads() {
  const pads = navigator.getGamepads ? Array.from(navigator.getGamepads()) : [];
  return pads.map((gp, i) => (gp && gp.connected !== false ? { index: Number.isInteger(gp.index) ? gp.index : i, id: gp.id || "gamepad" } : null))
    .filter(Boolean);
}

let padsSig = null;
function refreshPadOptions() {
  const pads = connectedPads();
  const sig = JSON.stringify([pads, i18n.lang]);
  if (sig === padsSig) return;
  padsSig = sig;
  for (let p = 0; p < PORTS; p++) {
    const sel = $(`#drive-port-${p}`);
    const cur = sourceValue(drive.router.ports.get(p));
    sel.replaceChildren(h("option", { value: "" }, t("None")), h("option", { value: KEYBOARD }, t("Keyboard")),
      ...pads.map((g) => h("option", { value: String(g.index) }, t("Gamepad {n}: {name}", { n: g.index, name: g.id }))));
    sel.value = [...sel.options].some((o) => o.value === cur) ? cur : "";
  }
  // Browsers expose a gamepad only once one of its buttons is pressed, usually after the page has loaded: the first
  // one then takes port 0 from the keyboard, unless the student has set port 0 themselves.
  if (drive.port0Default && pads.length && drive.router.ports.get(0) === KEYBOARD) {
    drive.port0Default = false;
    drive.router.assign(0, pads[0].index);
    $("#drive-port-0").value = String(pads[0].index);
    notice(t("Gamepad {n} ({name}) is now on port 0; the keyboard no longer drives. Pick the Keyboard in the Joysticks list to switch back.", { n: pads[0].index, name: pads[0].id }), "info");
  }
}

const sourceValue = (src) => (src === undefined || src === null ? "" : String(src));

function assignPort(port, value) {
  const src = value === "" ? null : value === KEYBOARD ? KEYBOARD : Number(value);
  drive.router.assign(port, src);
  if (src === null && drive.connected && !realDs(drive.state)) {
    send({ type: "input", ports: { [port]: zeroInputs() } });   // the robot sees the stick let go at once
  }
  renderPortBars({});
}

function buildPorts() {
  const box = $("#drive-ports");
  box.replaceChildren();
  for (let p = 0; p < PORTS; p++) {
    const sel = liveAttr(h("select", { id: `drive-port-${p}` }), "aria-label", () => t("Port {n} source", { n: p }));
    sel.addEventListener("change", () => {
      if (p === 0) drive.port0Default = false;
      assignPort(p, sel.value);
    });
    const axes = h("div", { class: "port-axes", "aria-hidden": "true" },
      ...Array.from({ length: SHOWN_AXES }, (_, i) => liveAttr(h("span", { class: "port-axis" }, h("span", { class: "port-axis-fill" })),
        "title", () => t("axis {n}", { n: i }))));
    const buttons = h("div", { class: "port-buttons", "aria-hidden": "true" },
      ...Array.from({ length: SHOWN_BUTTONS }, (_, i) => liveAttr(h("span", { class: "port-button" }), "title", () => t("button {n}", { n: i }))));
    box.append(h("div", { class: "port-row idle", dataset: { port: String(p) } },
      h("label", { class: "port-label", for: `drive-port-${p}` }, L(() => t("Port {n}", { n: p }))), sel, axes, buttons));
  }
}

function renderPortBars(ports) {
  for (let p = 0; p < PORTS; p++) {
    const row = document.querySelector(`#drive-ports [data-port="${p}"]`);
    const pi = ports[String(p)];
    row.classList.toggle("idle", !drive.router.ports.has(p));
    if (!pi) continue;
    row.querySelectorAll(".port-axis-fill").forEach((el, i) => {
      const v = pi.axes[i] || 0;
      el.style.left = `${50 + Math.min(0, v) * 50}%`;
      el.style.width = `${Math.abs(v) * 50}%`;
    });
    row.querySelectorAll(".port-button").forEach((el, i) => el.classList.toggle("on", !!pi.buttons[i]));
  }
}

// -- signals ------------------------------------------------------------------------------------------------
function buildSignals() {
  const box = $("#drive-signals");
  box.replaceChildren();
  drive.plots = [];
  for (let k = 0; k < SIGNALS; k++) {
    const input = h("input", { id: `drive-signal-${k}`, type: "text", list: "drive-signal-list", autocomplete: "off", spellcheck: "false" });
    liveAttr(input, "placeholder", () => t("signal, e.g. battery or nt:/…"));
    liveAttr(input, "aria-label", () => t("Signal {n}", { n: k + 1 }));
    const value = h("span", { class: "ro-num sig-value" });
    const canvas = h("canvas", { class: "sig-plot", height: "54", "aria-hidden": "true" });
    input.addEventListener("change", () => {
      drive.picks[k] = input.value.trim();
      drive.plots[k].plot.clear();
      sendPicks();
    });
    drive.plots.push({ plot: new Plot(canvas, 10), value, canvas });
    box.append(h("div", { class: "sig" }, h("div", { class: "row" }, input, value), canvas));
  }
}

function sendPicks(force = false) {
  const names = drive.picks.filter(Boolean);
  const json = JSON.stringify(names);
  if (json === drive.sentPicks && !force) return;
  if (!names.length && force) return;
  if (cmd("signals", { names })) drive.sentPicks = json;
}

async function loadSignals() {
  const { status, data } = await api("GET", "/api/live/signals");
  const s = status === 200 ? data : {};
  const names = [...(s.fixed || [])];
  for (const m of s.motors || []) names.push(`${m}.current`, `${m}.command`);
  for (const j of s.joints || []) names.push(`${j}.position`, `${j}.velocity`);
  $("#drive-signal-list").replaceChildren(...names.map((n) => h("option", { value: n })));
}

function renderSignals(s) {
  const vals = (s && s.signals) || {};
  drive.plots.forEach(({ plot, value, canvas }, k) => {
    const name = drive.picks[k];
    canvas.hidden = !name;
    const v = name ? vals[name] : undefined;
    value.textContent = typeof v === "number" ? String(+v.toPrecision(5)) : "";
    if (name && v !== undefined && isLive(s)) plot.push(s.t, v);
    if (currentTab() === "drive") plot.draw();
  });
}

// -- view ---------------------------------------------------------------------------------------------------
let viewSeq = 0;
async function loadView() {
  const seq = ++viewSeq;
  const { status, data } = await api("GET", "/api/live/view");
  if (seq !== viewSeq) return;
  const v = status === 200 ? data : {};
  if (drive.view) drive.view.setModel(v);
  // only free bodies (game pieces) are dragged on the mini-field; named static geoms stay put there
  const bodies = (v.movers || []).map((m) => (m.kind === "body" ? m.name : null));
  drive.movers = {
    root: Number.isInteger(v.root_mover) ? v.root_mover : -1,
    objects: (v.movable || []).map((n) => [n, bodies.indexOf(n)]).filter(([, i]) => i >= 0),
  };
  drive.field.setView(v);
  // before the first frame: where the robot and the objects start (the view's poses, as a frame's)
  const n = (v.movers || []).length;
  if (Array.isArray(v.poses) && v.poses.length === n * 7) placeOnField(v.poses);
  else { drive.field.setRobot(null); drive.field.setObjects([]); }
}

function createView() {
  try {
    drive.view = new LiveView($("#drive-canvas"));
  } catch (e) {
    console.warn(e);
    drive.view = null;
    $("#drive-canvas").replaceChildren(h("p", { class: "view-placeholder" }, t("The live view needs WebGL: {why}", { why: e.message || e })));
  }
}

const yawDeg = (p, o) => {   // the heading of the pose at p[o..o+6] (x, y, z, qw, qx, qy, qz)
  const [w, x, y, z] = [p[o + 3], p[o + 4], p[o + 5], p[o + 6]];
  return Math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)) * 180 / Math.PI;
};

function onFrame(f) {
  if (f.source !== 0) return;
  drive.frames++;
  drive.lastFrame = f;
  if (drive.view) drive.view.applyFrame(f);
  placeOnField(f.poses);
}

function placeOnField(p) {   // the mini-field's robot and objects at poses p (a frame's layout)
  const m = drive.movers;
  if (!m) return;
  const ok = (i) => i >= 0 && (i + 1) * 7 <= p.length;
  if (ok(m.root)) drive.field.setRobot(p[m.root * 7], p[m.root * 7 + 1], yawDeg(p, m.root * 7));
  drive.field.setObjects(m.objects.filter(([, i]) => ok(i)).map(([name, i]) => ({ name, x: p[i * 7], y: p[i * 7 + 1], yaw: yawDeg(p, i * 7) })));
}

// -- state --------------------------------------------------------------------------------------------------
function onState(s) {
  if (s.source !== undefined && s.source !== "live") return;
  const prev = drive.state;
  drive.state = s;
  if (s.state !== "idle" && s.state !== "stopped") drive.startTaken = false;
  else if (drive.startTaken) checkStartEnded();
  if (isLive(s) && !isLive(prev)) sessionBegan(prev);
  if (!isLive(s)) drive.rtf = [];
  else if (!s.paused) {
    const now = performance.now();
    drive.rtf.push([now, s.t]);
    while (drive.rtf.length > 2 && now - drive.rtf[0][0] > RTF_WINDOW) drive.rtf.shift();
  }
  if (isLive(s)) adoptChosenMode(s.chosen_mode);
  render();
}

// While a session is live the mode buttons show the server's chosen mode (what Enable runs), so a reloaded page
// shows Auto when Auto was chosen; a mode this page has just sent wins until the server reports it.
function adoptChosenMode(m) {
  if (!MODES.includes(m)) return;
  const sent = drive.modeSent;
  if (drive.modeWaiting) return;
  if (sent && m !== sent.mode && performance.now() - sent.at < MODE_SETTLE) return;
  drive.modeSent = null;
  drive.mode = m;
}

function chooseMode(m, opmode = null) {
  drive.mode = m;
  drive.modeWaiting = null;
  // Enabled, a mode with several opmodes and none of them kept: the robot stays in its mode until one is chosen
  const s = drive.state;
  const mine = isLive(s) ? (s.opmodes || []).filter((o) => o.mode === m) : [];
  if (opmode === null && s && s.enabled && mine.length > 1 && !(s.mode === m && mine.some((o) => o.name === s.opmode))) {
    drive.modeWaiting = m;
    return;
  }
  if (cmd("mode", { mode: m, opmode })) drive.modeSent = { mode: m, at: performance.now() };
}

// WPILib 2027 opmodes: a robot built on OpModeRobot reports its opmodes (state.opmodes) and runs only the one the
// Driver Station selects. The picker lists the chosen mode's; with several it starts at "Choose an opmode" (Enable
// then says which there are), with one the server picks it. A robot that reports none shows no picker.
function renderOpmode(s, live, real) {
  const sel = $("#drive-opmode"), label = $("#drive-opmode-label");
  // with the FRC Driver Station app, the app's mode and opmode; else the page's mode
  const mode = real ? s.mode : drive.mode;
  const mine = live ? (s.opmodes || []).filter((o) => o.mode === mode) : [];
  const show = mine.length > 0;
  sel.hidden = label.hidden = !show;
  if (!show) return;
  const names = mine.map((o) => o.name).sort((a, b) => a.localeCompare(b));
  const values = names.length > 1 ? ["", ...names] : names;
  const have = [...sel.options].map((o) => o.value);
  if (have.join("\u0000") !== values.join("\u0000")) {
    sel.replaceChildren(...values.map((v) => h("option", { value: v }, v || t("Choose an opmode"))));
  }
  if (document.activeElement !== sel) {
    // what Enable runs: the opmode the page chose, else the one the Driver Station kept (WPILib keeps the selection
    // while disabled), else the only one; with the app, the one it selected
    const kept = names.includes(s.opmode) ? s.opmode : null;
    if (real) sel.value = kept || "";
    else sel.value = (names.includes(s.chosen_opmode) ? s.chosen_opmode : kept) || values[0];
  }
  sel.disabled = real;
  setWhy(sel, real ? realDsWhy() : "");
}

// The session has just come up: it starts in teleop with no signals, so the mode picked before Start is sent.
// A page that reconnects or reloads into a live session takes the session's mode instead.
function sessionBegan(prev) {
  const fresh = !!prev && prev.state === "starting";
  if (fresh && drive.mode !== "teleop") chooseMode(drive.mode);
  sendPicks(true);
}

// The match controls show the session's settings and game data box (state.match, from the config's [match] at
// Start); they work only while a session is live, but the Station: while stopped it picks where the next Start
// begins (drive.stationChoice, else the config's), and a session's station stays the choice after it. The server sends the box to the robot when it is enabled in Teleop.
function sendMatch(key, value) {
  if (cmd("match", { [key]: value })) drive.matchSent[key] = { value, at: performance.now() };
}

// A length box: a positive number of seconds goes to the session (it counts from the next time the phase starts);
// an empty box, or anything else, gets the session's length back and nothing is sent.
function sendLength(key, el) {
  const v = Number(el.value), label = LENGTHS[key]();
  if (!el.validity.badInput && el.value.trim() !== "" && v > 0) { sendMatch(key, v); return; }
  if (el.validity.badInput) notice(t("{label} must be a number", { label }), "warn");
  else if (el.value.trim() !== "") notice(t("{key} must be a positive number of seconds, not {value}", { key: label, value: el.value }), "warn");
  const m = isLive(drive.state) && drive.state.match;
  const sent = drive.matchSent[key];
  el.value = sent ? sent.value : m ? m[key] : "";
}

// The station the next Start begins at: the one picked, else the config's.
const chosenStation = () => drive.stationChoice || drive.stationDefault;

// Where the driver stands: the session's station while one runs (the real DS's, when it drives), else the next
// Start's. The Driver station camera stands there.
function viewStation(s) {
  const m = isLive(s) && s.match;
  return (m && m.station && m.station !== "unknown") ? m.station : chosenStation();
}

function renderMatch(s) {
  const m = isLive(s) && s.match;
  const station = $("#drive-station");
  if (s.stations && station.options.length !== s.stations.length) {
    station.replaceChildren(...s.stations.map((st) => h("option", { value: st }, st)));
  }
  if (drive.view) drive.view.setStation(viewStation(s));
  const real = realDs(s);
  // a robot whose reports carry the DS's game data (RobotPy 2026's don't) shows it in the Game data box
  const shown = real && m && typeof m.game_data === "string";
  $("#drive-match-hint").textContent = !real ? t("Game data reaches the robot when it is enabled in Teleop.")
    : shown ? t("The Driver Station app sets the match.") : t("The Driver Station app sets the match. Its game data isn't shown here.");
  for (const id of Object.values(MATCH_CONTROLS)) setWhy($(id), real ? realDsWhy() : "");
  if (real) {   // read-only: what the robot reports from the real DS
    for (const id of Object.values(MATCH_CONTROLS)) $(id).disabled = true;
    // the app runs the match timer itself: the box says so rather than following the match time
    const timer = $("#drive-timer");
    timer.checked = false;
    timer.indeterminate = true;
    setWhy(timer, t("The Driver Station app runs the match timer: its match time shows in the bar above while it counts"));
    if (!m) return;
    station.value = m.station || "";
    if (drive.view) drive.view.setStation(viewStation(s));
    $("#drive-fms").checked = !!m.fms;
    $("#drive-game-data").value = shown ? m.game_data : "";
    for (const key of Object.keys(LENGTHS)) $(MATCH_CONTROLS[key]).value = "";   // the app times its own match
    return;
  }
  $("#drive-timer").indeterminate = false;
  for (const [key, id] of Object.entries(MATCH_CONTROLS)) {
    const el = $(id);
    el.disabled = !m;
    if (key === "station" && !isActive(s) && !drive.posting) {   // stopped: the station picks the next Start's
      const app = $("#drive-ds-source").value === "real";   // the FRC Driver Station app sets its own
      el.disabled = app;
      setWhy(el, app ? t("The Driver Station app sets the station") : "");
      if (document.activeElement !== el) el.value = chosenStation();
      continue;
    }
    if (!m) continue;
    const sent = drive.matchSent[key];
    if (sent && sent.value !== m[key] && performance.now() - sent.at < MODE_SETTLE) continue;
    delete drive.matchSent[key];
    if (el.type === "checkbox") el.checked = !!m[key];
    else if (document.activeElement !== el) el.value = m[key];
    if (key === "station") drive.stationChoice = m.station;   // the next Start begins where this session is
  }
}

const fmtT = (t) => (typeof t === "number" ? `${t.toFixed(3)} s` : "—");

function rtfText(s) {
  if (!isLive(s)) return "";
  if (s.paused) return t("paused");
  const r = drive.rtf;
  if (r.length < 2) return "…";
  const dw = (r[r.length - 1][0] - r[0][0]) / 1000, dt = r[r.length - 1][1] - r[0][1];
  return dw > 0 ? t("{factor}× real time", { factor: (dt / dw).toFixed(2) }) : "…";
}

function renderSource(s) {
  const sel = $("#drive-ds-source");
  if (isLive(s)) sel.value = s.real_ds ? "real" : "page";   // a reloaded page shows the session's choice
  else if (!isActive(s) && !drive.dsTouched) sel.value = drive.realDsDefault ? "real" : "page";
  sel.disabled = isActive(s) || drive.posting;
  setWhy(sel, isActive(s) ? t("Fixed while the robot runs: to change it, stop and start again") : "");
}

function realDsText(m) {
  if (!m || !m.connected) return t("Waiting for the Driver Station");
  if (m.silent) return t("Connected (Driver Station silent)");     // no DS packet for over 1 s: the app stopped
  if (m.mode === "disabled" && m.estop) return t("Disabled (E-stopped)");
  return REAL_DS_MODE_TEXT[m.mode] ? REAL_DS_MODE_TEXT[m.mode]() : m.mode;
}

// The bar's read-only line while the FRC Driver Station app drives: what the robot reports it is doing.
function renderRealDs(s, real) {
  const box = $("#drive-real-ds");
  box.hidden = !real;
  $("#drive-keys-hint").textContent = real ? t("Enable in the Driver Station app. There, Enter disables and Space is the E-stop.")
    : t("Enter enables, Space disables.");
  if (!real) return;
  const m = isLive(s) ? s.match : null;
  const st = $("#drive-real-ds-state");
  st.textContent = realDsText(m);
  st.className = `mode-chip ds-real-state mode-${m && m.connected && m.mode !== "disabled" ? m.mode : "disabled"}`;
  const parts = [];
  if (m && m.connected) {
    if (m.station && m.station !== "unknown") parts.push(t("Station {station}", { station: m.station }));
    if (m.fms) parts.push(t("FMS attached"));
    if (typeof m.match_time === "number" && m.match_time >= 0) parts.push(t("match time {time} s", { time: m.match_time.toFixed(1) }));
  }
  $("#drive-real-ds-match").textContent = parts.join(" · ");
  $("#drive-real-ds-match").hidden = !parts.length;
}

// One part of the redraw that fails is logged (its first failure, once per part, and in
// __scrimmage.live.renderErrors) and the rest still runs, so a fault in, say, the readouts can't leave Start or the
// status showing an old session.
const renderFailed = new Map();     // part name -> its first failure's message
function guarded(part, ...args) {
  try {
    part(...args);
  } catch (e) {
    if (renderFailed.has(part.name)) return;
    renderFailed.set(part.name, String((e && e.message) || e));
    console.error(`Drive tab: couldn't redraw ${part.name}`, e);
  }
}

function render() {
  const s = drive.state || { state: "idle" };
  const live = isLive(s), active = isActive(s);
  // Start, Stop and the status first, so they always follow the session
  $("#drive-start").disabled = active || drive.posting || !!drive.startProblem;
  $("#drive-stop").disabled = !active;
  guarded(renderStatus, s);
  guarded(renderBanner);
  guarded(renderWarnings, s);
  guarded(renderPractice);
  guarded(renderSource, s);
  guarded(renderControls, s, live, active);
  guarded(renderMatch, s);
  guarded(renderHud, s);
  guarded(renderReadouts, $("#drive-values"), s);
  if (drive.view) guarded(renderScore, s);
  guarded(renderSignals, s);
  guarded(renderConsole, s);
}

const renderScore = (s) => drive.view.setScore(s.readouts && s.readouts.range);

// The bar's mode, enable, pause, speed and poke controls
function renderControls(s, live, active) {
  const real = realDs(s);
  for (const m of MODES) {
    const b = document.querySelector(`#drive-ds [data-key="mode-${m}"]`);
    b.setAttribute("aria-pressed", String(real ? live && s.mode === m : drive.mode === m));
    b.disabled = real;
    setWhy(b, real ? realDsWhy() : "");
  }
  $("#drive-enable").disabled = !live || s.enabled || real;
  $("#drive-disable").disabled = !live || real;
  for (const id of ["#drive-enable", "#drive-disable"]) setWhy($(id), real ? realDsWhy() : "");
  $("#drive-enable").classList.toggle("on", live && !!s.enabled);
  for (let p = 0; p < PORTS; p++) {
    const sel = $(`#drive-port-${p}`);
    sel.disabled = real;
    setWhy(sel, real ? realDsWhy() : "");
  }
  renderRealDs(s, real);
  renderOpmode(s, live, real);
  const pause = $("#drive-pause");
  pause.disabled = !live || real;
  pause.textContent = live && s.paused ? t("Resume") : t("Pause");
  pause.setAttribute("aria-pressed", String(live && !!s.paused));
  $("#drive-step").disabled = !live || real;
  for (const id of ["#drive-pause", "#drive-step"]) setWhy($(id), real ? realDsNoPause() : "");
  const speed = $("#drive-speed");
  if (live && document.activeElement !== speed) {
    const want = s.speed === null ? "max" : String(s.speed);
    if (![...speed.options].some((o) => o.value === want)) speed.append(h("option", { value: want }, `${want}×`));
    speed.value = want;
  }
  speed.disabled = !!(live && s.speed_locked);
  const lock = $("#drive-speed-lock");
  lock.hidden = !(live && s.speed_locked);
  lock.textContent = live && s.speed_locked ? t("Speed locked at 1×: {why}", { why: s.speed_locked }) : "";
  for (const id of ["#push-go", "#drive-reset", "#drive-reset-all", "#drive-record"]) $(id).disabled = !live;
  const rec = live && !!s.recording;
  const recBtn = $("#drive-record");
  if (real) recBtn.disabled = true;
  setWhy(recBtn, real ? realDsNoRecord() : "");
  recBtn.setAttribute("aria-pressed", String(rec));
  recBtn.classList.toggle("recording", rec);
  recBtn.textContent = rec ? t("● REC · {pokes}", { pokes: pluralPokes(s.pokes || 0) }) : t("● Record");
  $("#drive-save").disabled = !s.can_save || drive.saving;
  $("#drive-pokes").classList.toggle("off", !active);
  if (drive.field) drive.field.setEnabled(active);   // drags only while a session is starting, running or paused
}

function renderHud(s) {
  const live = isLive(s);
  // the chip says the mode Enable runs (the badge beside it says whether it is enabled), so "Disabled" isn't said twice
  const mode = live ? modeWord(s.mode === "disabled" && MODES.includes(s.chosen_mode) ? s.chosen_mode : s.mode) : "—";
  const badge = live && s.enabled ? h("span", { class: "hud-badge hud-enabled", text: t("Enabled") })
    : h("span", { class: "hud-badge hud-disabled", text: t("Disabled") });
  const items = [
    h("span", { class: "hud-item", text: t("t {time}", { time: fmtT(live ? s.t : null) }) }),
    h("span", { class: `hud-item mode-chip hud-mode mode-${live && MODES.includes(s.mode) ? s.mode : "disabled"}`, text: mode }),
    badge,
    h("span", { class: "hud-item", text: rtfText(s) }),
  ];
  if (live && !s.paused && s.slow) items.push(h("span", { class: "hud-item hud-slow", text: slowText(s.slow) }));
  const match = live && s.readouts && s.readouts.match;
  if (match && (match.timer || s.real_ds) && match.match_time >= 0) items.splice(3, 0, h("span", { class: "hud-item", text: t("match {time} s", { time: match.match_time.toFixed(1) }) }));
  if (drive.started && !drive.connected) items.push(h("span", { class: "hud-item hud-bad", text: t("reconnecting…") }));
  // where the robot program serves NetworkTables: each simulation on this computer has an address of its own
  if (live && s.nt_address) items.push(h("span", { class: "hud-item hud-nt", title: t("Point a dashboard here: each simulation running on this computer has its own NetworkTables address (port 5810)"), text: t("NetworkTables {address}", { address: s.nt_address }) }));
  $("#drive-hud").replaceChildren(...items);
}

function renderConsole(s) {
  if (!s.console || s.console_seq === drive.consoleSeq) return;
  drive.consoleSeq = s.console_seq;
  const pre = $("#drive-console");
  const atEnd = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 4;
  pre.textContent = s.console.join("\n");
  if (atEnd) pre.scrollTop = pre.scrollHeight;
}

function renderStatus(s) {
  const el = $("#drive-state");
  el.textContent = STATE_TEXT[s.state] ? STATE_TEXT[s.state]() : s.state;
  el.className = `saved ${s.state === "error" ? "saved-bad" : isLive(s) ? "saved-ok" : s.state === "starting" ? "saved-busy" : ""}`;
  const err = $("#drive-error");
  err.hidden = !s.error;
  err.textContent = s.error || "";
  $("#drive-restart").hidden = s.state !== "error";
}

let lastDevices = null;     // the device check's last answer (code_devices.js), for a redraw
function renderDeviceLine(d) {
  const el = $("#drive-devices");
  const bad = d ? d.rows.filter((r) => r.status === "missing" || r.status === "other_type").length : 0;
  el.hidden = !bad;
  if (!bad) { el.replaceChildren(); return; }
  el.replaceChildren(h("strong", { text: tn("{count} device doesn't match the model", "{count} devices don't match the model", bad) }), ": ",
    h("button", { type: "button", class: "linklike", onclick: async () => (await import("./code.js")).showDevices() }, t("see Robot code")));
}

// The session's warnings (the robot not listening for the Driver Station, Phoenix 6 devices in fast mode, the
// world's own), in the server's words and order: the newest ones, with the earlier ones folded above them. Redrawn
// only when they change, so what is folded out stays out.
const WARNINGS_SHOWN = 3;
let warningsDrawn = "";
function renderWarnings(s) {
  const list = s.warnings || [];
  const earlier = list.slice(0, -WARNINGS_SHOWN);
  const title = t("Warnings");
  const more = earlier.length ? tn("{count} earlier warning", "{count} earlier warnings", earlier.length) : "";
  const key = JSON.stringify([title, more, list]);
  if (key === warningsDrawn) return;
  warningsDrawn = key;
  const el = $("#drive-warnings");
  el.hidden = !list.length;
  const items = (texts) => h("ul", {}, texts.map((text) => h("li", { text })));
  el.replaceChildren(...(list.length ? [h("strong", { text: title }),
    ...(earlier.length ? [h("details", {}, h("summary", { text: more }), items(earlier))] : []),
    items(list.slice(-WARNINGS_SHOWN))] : []));
}

function renderBanner() {
  const problem = drive.startProblem, why = problem || drive.startError;
  $("#drive-banner").hidden = !why;
  $("#drive-banner-text").textContent = !why ? "" : problem ? t("Start is unavailable: {why}", { why: problem }) : t("Couldn't start: {why}", { why });
  // Java code that hasn't built, or no code named yet: the button goes to the Robot code panel (Build now, or the
  // folder of the code)
  const toCode = problem ? !!drive.noProgram : !!drive.startError && drive.notBuilt;
  $("#drive-banner-robot").hidden = !problem && !toCode;
  $("#drive-banner-robot").textContent = toCode ? t("Go to Robot code") : t("Go to the Robot tab");
}

// -- session ------------------------------------------------------------------------------------------------
// The server publishes the session's states itself ("starting" first), so the page doesn't make one up: a
// program that fails at once may have sent "error" before this request returns. When the last session left a
// recording that was never saved, the server refuses (field "live/unsaved") and the page asks before discarding it.
async function startSession(discard = false) {
  let unpicked = false;
  drive.startError = null;
  drive.notBuilt = false;
  drive.posting = true;
  render();
  try {
    await loadView();
    const sp = $("#drive-speed").value;
    const { status, data } = await api("POST", "/api/live/start",
      { speed: sp === "max" ? "max" : Number(sp), discard_recording: discard, real_ds: $("#drive-ds-source").value === "real",
        station: chosenStation() });
    if (status === 200 && data.ok) {
      drive.startTaken = true;
      drive.starts++;
      checkStartEnded();
      drive.consoleSeq = null;
      for (const p of drive.plots) p.plot.clear();
      return;
    }
    if (status === 200 && (data.errors || []).some((e) => e.field === "live/unsaved")) {
      $("#discard-dialog").showModal();
      return;
    }
    unpicked = status === 200 && (data.errors || []).some((e) => e.field === "start/unpicked");
    drive.notBuilt = status === 200 && (data.errors || []).some((e) => e.field === "start/not_built");
    if (!unpicked) {
      drive.startError = (data.errors || []).map((e) => e.message).join("; ") || t("the server answered {status}", { status });
      refreshInfo();   // the robot may have become undrivable since the last look
    }
  } finally {
    drive.posting = false;
    render();
  }
  if (!unpicked) return;
  // nobody has picked where the robot starts: the robot code panel's start picker asks, then Start goes on
  const { pickStart } = await import("./code.js");
  if (await pickStart()) startSession(discard);
}

// After a taken Start, the session may start and end before the page hears of it (the stream sends only the latest
// state, so "starting" can be skipped): ask the server. It marks a Start "starting" before it answers, so an idle or
// stopped session now means it has ended, and the idle page shouldn't look like a real-DS session any more.
async function checkStartEnded() {
  const start = drive.starts;
  const { status, data } = await api("GET", "/api/live/info");
  if (status === 200 && drive.startTaken && drive.starts === start && ["idle", "stopped"].includes(data.status.state)) {
    drive.startTaken = false;
    render();
  }
}

// The robot code panel's Drive button: the Drive tab, and a start when nothing is running yet.
export async function driveFromPanel() {
  setTab("drive");
  await ensureStarted();
  const info = await refreshInfo();
  if (info && info.can_start && !isActive(drive.state) && !drive.posting) startSession();
}

async function stopSession() {
  const { status, data } = await api("POST", "/api/live/stop");
  if (status !== 200) notice(t("Couldn't stop: {why}", { why: (data.errors || [{}])[0].message || status }), "error");
}

async function refreshInfo() {
  const seen = drive.messages;
  const { status, data } = await api("GET", "/api/live/info");
  if (status !== 200) return null;
  drive.startProblem = data.can_start ? null : data.start_problem || t("this robot can't be driven");
  drive.noProgram = !data.can_start && !!data.no_program;   // the Robot code panel is where it gets its code
  drive.realDsDefault = !!data.real_ds_default;
  if (data.station_default) drive.stationDefault = data.station_default;
  // a state message that came meanwhile is newer than this status; else keep the last readouts until the next one
  if (drive.messages === seen) onState({ ...(drive.state || {}), ...data.status });
  else render();
  return data;
}

// -- pokes and recording ----------------------------------------------------------------------------------------
const pluralPokes = (n) => tn("{count} poke", "{count} pokes", n);

// The push force box shows the force in the chosen units (it is sent in newtons). A change of units redraws it;
// what is being typed in it is converted instead.
// Until the first push the box shows a round force in the chosen units (20 lbf, 100 N), not one converted.
let pushForce = null;   // N, once pushed
function showPushForce() {
  const el = $("#push-force");
  $("#push-force-unit").textContent = units.name("force");
  if (document.activeElement === el && el.value.trim() !== el.dataset.shown) { convertTyped(el); return; }
  const round = units.system === "imperial" ? units.fromDisplay(20, "force") : 100;
  showMeasure(el, pushForce ?? round, "force");
}

function push() {
  const read = (id) => { const el = $(id); return el.validity.badInput || el.value.trim() === "" ? NaN : Number(el.value); };
  const typed = readMeasure($("#push-force"), "force");
  const force = typeof typed === "number" ? typed : NaN, dir = read("#push-dir"), dur = read("#push-duration");
  if (![force, dir, dur].every(Number.isFinite) || dur <= 0) {
    const needs = t("Push needs a force ({unit}), a direction (°) and a duration above 0 s.", { unit: units.name("force") });
    notice(measureError(typed) ? t("{why}. {needs}", { why: measureError(typed), needs }) : needs, "warn");
    return;
  }
  pushForce = force;
  cmd("push", { force_n: force, direction_deg: dir, duration_s: dur });
}

function defaultSavePath() {
  const d = new Date(), p2 = (n) => String(n).padStart(2, "0");
  const stamp = `${d.getFullYear()}${p2(d.getMonth() + 1)}${p2(d.getDate())}-${p2(d.getHours())}${p2(d.getMinutes())}`;
  // next to the robot config (its path as the server shows it: relative to where scrimmage edit was started)
  const cfg = store.state ? store.state.display_path || store.state.path || "" : "";
  const slash = lastSep(cfg);
  return `${slash >= 0 ? cfg.slice(0, slash + 1) : ""}scenarios/drive-${stamp}.toml`;
}

function openSaveDialog() {
  const d = $("#save-dialog");
  $("#save-path").value = defaultSavePath();
  const n = (drive.state && drive.state.pokes) || 0;
  const warn = $("#save-pokes");
  warn.hidden = !n;
  warn.textContent = n ? tn("{count} poke happened while recording and is not in the scenario.",
    "{count} pokes happened while recording and are not in the scenario.", n) : "";
  showSaveErrors([]);
  d.showModal();
  $("#save-path").select();
}

function showSaveErrors(errors) {
  const exists = errors.find((e) => e.field === "save/exists");
  $("#save-exists").hidden = !exists;
  $("#save-exists-text").textContent = exists ? t("{why}. Overwrite?", { why: exists.message }) : "";
  const rest = errors.filter((e) => e !== exists);
  const list = $("#save-errors");
  list.replaceChildren(...rest.map((e) => h("li", { text: e.message })));
  list.hidden = !rest.length;
}

async function saveRecording(overwrite = false) {
  const path = $("#save-path").value.trim();
  if (!path) { showSaveErrors([{ field: "status", message: t("Enter a file name for the scenario.") }]); return; }
  if (drive.saving) return;
  drive.saving = true;
  $("#save-go").disabled = $("#save-overwrite").disabled = true;
  try {
    const { status, data } = await api("POST", "/api/live/save_recording", { path, overwrite });
    if (!(status === 200 && data.ok)) {
      showSaveErrors(data.errors && data.errors.length ? data.errors : [{ field: "status", message: t("the server answered {status}", { status }) }]);
      return;
    }
    $("#save-dialog").close();
    notice(tn("Saved the recording as {path} ({count} step).", "Saved the recording as {path} ({count} steps).", data.steps, { path: data.display_path }), "info");
    await openSaved(data.path);
  } finally {
    drive.saving = false;
    $("#save-go").disabled = $("#save-overwrite").disabled = false;
    render();
  }
}

// Opens the saved scenario in the Scenario tab (registering the tab when the page was opened on a robot config).
async function openSaved(path) {
  const sc = await import("./scenario.js");
  if (!(await sc.canOpen(path))) return;   // the recording stays saved; the open scenario keeps its refused change
  sc.expectOpen();
  const { status, data } = await ownRobot(api("POST", "/api/scenario/open", { path }));
  if (!(status === 200 && data.ok)) {
    sc.expectOpen(false);
    notice(t("Saved, but couldn't open it in the Scenario tab: {why}", { why: (data.errors || [{}])[0].message || status }), "error");
    return;
  }
  await sc.showScenario();
}

// -- keys -----------------------------------------------------------------------------------------------------
// The header's Settings menu isn't a Drive control: its Language list keeps Enter and its type-ahead letters
const inSettings = (el) => !!(el && el.closest && el.closest("#settings-menu"));

function onKey(e) {
  if (currentTab() !== "drive" || e.ctrlKey || e.metaKey || e.altKey) return;
  const el = e.target;
  if (inSettings(el)) return;
  if (el && el.tagName === "SELECT" && isDrivingKey(e.code)) {
    e.preventDefault();   // W or 1 drives the robot; it doesn't type-ahead in a Drive-tab list (camera, speed, ports)
    return;
  }
  if (isEditable(el) && el.tagName !== "SELECT") return;   // typing in a text box
  // an open dialog (Save as scenario…) has the keys to itself
  if (document.querySelector("dialog[open]") || (el && el.closest && el.closest("dialog"))) return;
  if (e.key === " " || e.code === "Space") {
    e.preventDefault();   // the e-stop: Space disables, even on a focused button, which it then doesn't press
    cmd("disable");
  } else if (e.key === "Enter") {
    if (el && el.closest && el.closest("button")) return;   // Enter presses the focused button
    e.preventDefault();
    if (!e.repeat) cmd("enable");
  }
}

// -- tab ------------------------------------------------------------------------------------------------------
// The Practice switch (robot state's `practice`: off, intake or shooting; null off the 2026 field, where it hides)
// writes the practice zones into the robot config (op practice, one undo step on the Robot tab). The zones' balls are
// built into the world at Start, so while the robot runs a hint says a change waits for the next Start.
function renderPractice() {
  const s = store.state;
  const mode = s ? s.practice : null;
  $("#drive-practice-row").hidden = mode == null;
  if (mode == null) return;
  const sel = $("#drive-practice");
  if (!drive.practiceSending) sel.value = mode;
  sel.disabled = !!s.read_only || drive.practiceSending;
  $("#drive-practice-hint").hidden = !isActive(drive.state || { state: "idle" });
}

async function setPractice(mode) {
  drive.practiceSending = true;
  renderPractice();
  try {
    const r = await edit("practice", { mode }, { ownErrors: true });
    // a refusal says why here; a conflict or a read-only robot has already said why itself
    if (!r.ok && !r.conflict && r.errors.length) notice(t("Couldn't change Practice: {why}", { why: r.errors.map((e) => e.message).join("; ") }), "error");
    store.lastErrors = [];
  } finally {
    drive.practiceSending = false;
    renderPractice();
  }
}

function renderTop() {
  renderPractice();
  const s = store.state;
  if (s) showPath(s.display_path || s.path || "", s.path || "");
  $("#undo").disabled = true;
  $("#redo").disabled = true;
}

async function ensureStarted() {
  if (drive.started) return;
  drive.started = true;
  createView();
  loadSignals();
  await loadView();
  const info = await refreshInfo();
  if (!info) { notice(t("Couldn't reach the live session (is scrimmage edit still running?)"), "error"); return; }
  const stream = await sharedStream(info.port);
  if (!stream) { notice(t("Couldn't reach the live session (is scrimmage edit still running?)"), "error"); return; }
  drive.stream = stream;
  stream.addEventListener("open", () => { drive.connected = true; refreshInfo(); render(); });
  stream.addEventListener("close", () => { drive.connected = false; render(); });
  stream.addEventListener("frame", (e) => onFrame(e.detail));
  stream.addEventListener("state", (e) => { drive.messages++; onState(e.detail); });
  stream.addEventListener("notice", (e) => {
    const k = e.detail.kind;
    notice(e.detail.text, k === "error" ? "error" : k === "warn" || k === "warning" ? "warn" : "info");
  });
  if (stream.isOpen) { drive.connected = true; refreshInfo(); render(); }   // the run panel's Watch opened it first
  setInterval(inputTick, INPUT_PERIOD);
}

function onRobotState(e) {
  const v = e.detail.state.version;
  if (v === drive.robotVersion) return;
  drive.robotVersion = v;
  if (!drive.started) return;
  refreshInfo();
  if (!isActive(drive.state)) { loadView(); loadSignals(); }
}

export function initDrive() {
  drive.router = new InputRouter({ accept: (e) => currentTab() === "drive" && !inSettings(e.target) });
  drive.router.addEventListener("gamepad-lost", (e) => {
    notice(t("The gamepad on port {n} went away; that port now reads zeros.", { n: e.detail }), "warn");
    padsSig = null;
    refreshPadOptions();
  });
  buildPorts();
  buildSignals();
  const pads = connectedPads();
  drive.router.assign(0, pads.length ? pads[0].index : KEYBOARD);
  drive.port0Default = !pads.length;
  refreshPadOptions();
  window.addEventListener("gamepadconnected", refreshPadOptions);
  window.addEventListener("gamepaddisconnected", refreshPadOptions);
  setInterval(refreshPadOptions, 1000);   // some browsers report gamepads only by polling

  $("#drive-ds-source").addEventListener("change", (e) => {
    drive.dsTouched = true;
    e.target.dataset.touched = "1";   // the robot code panel's Start and check devices sends the pick too
    render();
  });
  $("#drive-start").addEventListener("click", () => startSession());
  $("#drive-restart").addEventListener("click", () => startSession());
  $("#discard-form").addEventListener("submit", (e) => {
    e.preventDefault();
    $("#discard-dialog").close();
    startSession(true);
  });
  $("#discard-cancel").addEventListener("click", () => $("#discard-dialog").close());
  $("#drive-stop").addEventListener("click", stopSession);
  $("#drive-banner-robot").addEventListener("click", async () => {
    if (drive.startProblem ? drive.noProgram : drive.notBuilt) (await import("./code.js")).showChecks();
    else setTab("robot", { focus: true });
  });
  for (const m of MODES) {
    document.querySelector(`#drive-ds [data-key="mode-${m}"]`).addEventListener("click", () => {
      chooseMode(m);
      render();
    });
  }
  $("#drive-opmode").addEventListener("change", (e) => {
    if (e.target.value) chooseMode(drive.mode, e.target.value);
    e.target.blur();   // the driving keys go back to the robot
  });
  $("#drive-station").addEventListener("change", (e) => {
    drive.stationChoice = e.target.value;
    if (isLive(drive.state)) sendMatch("station", e.target.value);
    else render();
  });
  for (const key of ["fms", "timer"]) $(MATCH_CONTROLS[key]).addEventListener("change", (e) => sendMatch(key, e.target.checked));
  $("#drive-game-data").addEventListener("change", (e) => sendMatch("game_data", e.target.value));
  for (const key of Object.keys(LENGTHS)) $(MATCH_CONTROLS[key]).addEventListener("change", (e) => sendLength(key, e.target));
  $("#drive-enable").addEventListener("click", () => cmd("enable"));
  $("#drive-disable").addEventListener("click", () => cmd("disable"));
  $("#drive-pause").addEventListener("click", () => cmd(drive.state && drive.state.paused ? "resume" : "pause"));
  $("#drive-step").addEventListener("click", () => cmd("step", { n: 1 }));
  $("#drive-speed").addEventListener("change", (e) => {
    const v = e.target.value;
    cmd("speed", { speed: v === "max" ? "max" : Number(v) });
  });
  $("#drive-camera").addEventListener("change", (e) => { if (drive.view) drive.view.setCamera(e.target.value); });
  drive.field = new MiniField($("#drive-field"), {});
  drive.field.onSetPose((x, y, heading) => poke("set_pose", { x, y, heading_deg: heading }));
  drive.field.onMoveObject((name, x, y) => {
    const o = drive.field.objects.find((k) => k.name === name);
    poke("move_body", { name, x, y, yaw_deg: Math.round(drive.field.frame.heading(o ? o.yaw : 0) * 10) / 10 });
  });
  $("#push-go").addEventListener("click", push);
  $("#push-force").addEventListener("change", (e) => {
    const v = readMeasure(e.target, "force");
    if (typeof v === "number") pushForce = v;
  });
  showPushForce();
  units.onChange(() => { showPushForce(); render(); });
  i18n.onChange(() => {
    refreshPadOptions(); render(); renderDeviceLine(lastDevices);
    if (drive.started) refreshInfo();   // why Start is unavailable is the server's words
  });
  $("#drive-reset").addEventListener("click", () => cmd("reset"));
  $("#drive-practice").addEventListener("change", (e) => setPractice(e.target.value));
  $("#drive-reset-all").addEventListener("click", () => cmd("reset_all"));
  $("#drive-record").addEventListener("click", () => cmd(drive.state && drive.state.recording ? "record_stop" : "record_start"));
  $("#drive-save").addEventListener("click", openSaveDialog);
  $("#save-form").addEventListener("submit", (e) => { e.preventDefault(); saveRecording(false); });
  $("#save-overwrite").addEventListener("click", () => saveRecording(true));
  $("#save-cancel").addEventListener("click", () => $("#save-dialog").close());
  $("#save-path").addEventListener("input", () => showSaveErrors([]));
  document.addEventListener("keydown", onKey);
  // a pick from a Drive-tab list hands the keys back to driving (WASD, the digits, Enter and Space)
  $("#tab-drive").addEventListener("change", (e) => { if (e.target.tagName === "SELECT") e.target.blur(); });
  window.addEventListener("scrimmage:state", onRobotState);
  window.addEventListener("scrimmage:devices", (e) => { lastDevices = e.detail.devices; renderDeviceLine(lastDevices); });

  window.__scrimmage.live = {
    get state() { return drive.state; },
    get frames() { return drive.frames; },
    get lastFrame() { return drive.lastFrame ? { t: drive.lastFrame.t, poses: Array.from(drive.lastFrame.poses) } : null; },
    get connected() { return drive.connected; },
    get plots() { return drive.plots.map((p) => p.plot.length); },
    get assignments() { return drive.router.assignments(); },
    get posting() { return drive.posting; },
    get startProblem() { return drive.startProblem; },
    get renderErrors() { return [...renderFailed].map(([name, why]) => `${name}: ${why}`); },
  };
  render();
  registerTab("drive", {
    renderTop,
    undo() {},
    redo() {},
    onShow() { renderTop(); ensureStarted(); if (drive.view) drive.view.resize(); if (drive.field) drive.field.show(); },
    onHide() { drive.router.pressed.clear(); },
  });
}
