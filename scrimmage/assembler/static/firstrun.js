// The first run's question: while there is no settings file (the server's first_run, scrimmage/settings.py), a dialog
// over whatever page is open asks for Units and Language, preselected from the browser's locale. Save writes them, so
// it is never asked again. "Ask me later" (or Escape) keeps the defaults and tells the server, which stops asking
// until the editor is started again. A choice made elsewhere meanwhile (another tab, a file by hand) closes it.
// Theme stays in the Settings menu: System already follows the computer.
import "./i18n.js";   // ahead of this module's onSettings: the dialog's words are in the Language when it opens
import { settings } from "./settings.js";

const SOURCE = "en-US";
// Where US customary units are everyday use: the United States and its territories, Liberia and Myanmar
const IMPERIAL = new Set(["US", "PR", "GU", "VI", "AS", "MP", "UM", "LR", "MM"]);

function parsed(tag) {
  try { return new Intl.Locale(tag); } catch { return null; }
}

// {units, language} for the browser's preferred `locales` (navigator.languages) among the `supported` language tags.
// Language: for each locale in turn, that very tag, else the first catalog of its base language; else American
// English. Units: by the region of the first locale that names one, else the likeliest region of the first ("en" is
// the United States); Imperial when there is nothing to go by.
export function guess(locales, supported) {
  const known = locales.map(parsed).filter(Boolean);
  let language = SOURCE;
  for (const locale of known) {
    const same = (tag, want) => tag.toLowerCase() === want.toLowerCase();
    const found = supported.find((tag) => same(tag, locale.baseName))
      || supported.find((tag) => same(tag.split("-")[0], locale.language));
    if (found) { language = found; break; }
  }
  const region = (known.find((l) => l.region) || (known[0] && known[0].maximize()) || {}).region;
  return { units: !region || IMPERIAL.has(region) ? "imperial" : "metric", language };
}

let answered = false;     // this page has had its answer: a poll sent before it can't open the dialog again

const $ = (id) => document.getElementById(id);

function open(languages) {
  const dialog = $("first-run-dialog");
  const select = $("first-run-language");
  select.replaceChildren(...Object.entries(languages).map(([tag, name]) =>
    Object.assign(document.createElement("option"), { value: tag, textContent: name, lang: tag })));
  const from = guess(navigator.languages || [], Object.keys(languages));
  $("first-run-units").value = from.units;
  select.value = from.language;
  $("first-run-error").hidden = true;
  dialog.showModal();
}

function later() {
  if (answered) return;
  answered = true;
  $("first-run-dialog").close();
  settings.save({ ask_later: true });
}

async function save(e) {
  e.preventDefault();
  const button = $("first-run-save");
  button.disabled = true;
  const why = await settings.save({ units: $("first-run-units").value, language: $("first-run-language").value });
  button.disabled = false;
  if (why) {
    $("first-run-error").textContent = why;
    $("first-run-error").hidden = false;
    return;
  }
  answered = true;
  $("first-run-dialog").close();
}

$("first-run-form").addEventListener("submit", save);
$("first-run-later").addEventListener("click", later);
$("first-run-dialog").addEventListener("cancel", (e) => { e.preventDefault(); later(); });   // Escape
// a second Escape closes a dialog whatever "cancel" says
$("first-run-dialog").addEventListener("close", () => { if (!answered && !$("first-run-dialog").open) later(); });

settings.onSettings((data) => {
  const dialog = $("first-run-dialog");
  if (data.first_run && !answered && !dialog.open && data.languages) open(data.languages);
  else if (data.first_run === false && dialog.open) {
    answered = true;
    dialog.close();
  }
});
