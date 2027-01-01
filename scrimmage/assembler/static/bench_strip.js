// The Bench tab's strip under the stage (bench.js is the tab's store): one card per idea, newest first, and in front
// of them one Compares card while any comparison is kept (a comparison spans several ideas). No card per sweep: ten
// students with a handful of sweeps each would make one long row. An idea with kept sweeps or runs says how many, and
// its card opens a list just above it: the idea itself (its own last run), then its sweeps and kept runs, newest
// first. The Compares card opens the list of the kept comparisons. An idea with neither goes on stage in one click.
//
// Whatever is on stage keeps its card marked (aria-current): the idea, the idea of the sweep on stage, or the
// Compares card while a comparison is; in an open list, its row is. The strip scrolls sideways with its scrollbar
// and with an up-and-down wheel, and a newly current card is scrolled into view.
//
// The list: choosing a row shows it and closes the list; Escape, a click outside or the card again closes it.
// Arrow keys, Home and End move between its rows (Tab reaches each row's buttons too); focus goes back to the card
// when it closes, except for a click elsewhere. It sits above its card, or below when there is more room there,
// kept on screen and scrolling when taller than the room. A sweep's row has Redo… (the Sweep dialog filled with its
// numbers; the new run takes its place) and an × (Remove, after asking); a comparison's or kept run's row has the ×.

import { $, h } from "./app.js";
import { t, tn, i18n } from "./i18n.js";
import { bench, ideaName, applyState } from "./bench.js";
import { picture, cardResult, listOf, sweptKeys } from "./bench_stage.js";
import { openSweep, askRemove } from "./bench_dialogs.js";

const COMPARES = "compares";   // the Compares card's key (an idea card's is its file)
const open = { key: null };    // the list's card key while it is open
let currentKey = null;         // the strip's current card when it was last drawn: a new one is scrolled into view
let listEl = null;

// When a result was made: "Dec 28, 10:15 AM" in the page's language.
function when(r) {
  if (typeof r.t !== "number") return "";
  return new Date(r.t * 1000).toLocaleString(i18n.lang, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

const results = () => (bench.state && bench.state.results) || [];
// an idea's sweeps and kept runs, newest first
const listedOf = (file) => results().filter((r) => (r.kind === "sweep" || r.kind === "keep") && r.files[0] === file);
const compares = () => results().filter((r) => r.kind === "compare");

// The card that says where you are: the Compares card for a comparison on stage, its idea's for a sweep or a kept
// run, else the idea on stage.
function currentCard() {
  const r = bench.result;
  if (r) return r.kind === "compare" ? COMPARES : r.files[0] || null;
  return bench.shown;
}

const keyOf = (el) => el.dataset.result || el.dataset.file || el.dataset.id;
const cardEl = (key) => [...$("#bench-strip").querySelectorAll(".bench-card")].find((c) => keyOf(c) === key) || null;

function show(pick, pickResult) {
  bench.pick = pick;
  bench.pickResult = pickResult;
  return applyState(bench.state, true);
}

function thumb(path, stamp, empty) {
  const url = picture(path, stamp);
  return url ? h("img", { class: "bench-thumb", src: url, alt: "" }) : h("span", { class: "bench-thumb bench-thumb-empty", text: empty });
}

function ideaCard(i, here) {
  const lt = i.latest;
  const line = lt && lt.ok !== false ? cardResult(lt.numbers) : "";
  const listed = listedOf(i.file);
  const n = listed.length;
  const sweeps = listed.filter((r) => r.kind === "sweep").length, kept = n - sweeps;
  return h("button", { type: "button", class: "bench-card", dataset: { file: i.file }, title: i.idea || i.name,
    "aria-current": here ? "true" : null, "aria-haspopup": n ? "true" : null,
    "aria-expanded": n ? String(open.key === i.file) : null,
    onclick: () => (n ? toggle(i.file) : show(i.file, null)) },
  thumb(lt && lt.pictures ? lt.pictures.path_side : null, lt ? `${lt.t}` : "", lt ? "" : t("not run")),
  h("strong", { class: "bench-card-name", text: i.name }),
  line ? h("span", { class: "bench-card-result-line", text: line }) : null,
  h("span", { class: "bench-card-author", text: i.author || "" }),
  sweeps ? h("span", { class: "bench-card-count", text: tn("{n} sweep", "{n} sweeps", sweeps, { n: sweeps }) }) : null,
  kept ? h("span", { class: "bench-card-count", text: tn("{n} kept run", "{n} kept runs", kept, { n: kept }) }) : null,
  i.problems.some((p) => p.level === "error") ? h("span", { class: "dot dot-error", title: t("has problems") }) : null);
}

function comparesCard(list, here) {
  const newest = list[0];
  return h("button", { type: "button", class: "bench-card bench-card-result", dataset: { result: COMPARES },
    title: t("The kept comparisons, newest first"), "aria-current": here ? "true" : null, "aria-haspopup": "true",
    "aria-expanded": String(open.key === COMPARES), onclick: () => toggle(COMPARES) },
  thumb((newest.pictures || [])[0] || null, `${newest.t}`, t("comparison")),
  h("strong", { class: "bench-card-name", text: t("Compares · {n}", { n: list.length }) }),
  h("span", { class: "bench-card-author", text: when(newest) }));
}

export function renderStrip() {
  const s = bench.state;
  if (!s) return;
  const strip = $("#bench-strip");
  const active = document.activeElement;
  const hadFocus = active && strip.contains(active) ? keyOf(active) : null;   // kept across the redraw
  const cur = currentCard();
  const cmp = compares();
  // every idea, the one on stage too (marked: you are here), so the strip is the same list wherever you are
  strip.replaceChildren(...(cmp.length ? [comparesCard(cmp, cur === COMPARES)] : []),
    ...(s.ideas.length ? s.ideas.map((i) => ideaCard(i, cur === i.file))
      : [h("p", { class: "hint", text: t("Other ideas in this folder show here.") })]));
  if (hadFocus) cardEl(hadFocus)?.focus({ preventScroll: true });
  // a new current card (a new sweep on stage, an idea moved to the front) is scrolled into view; the same one
  // redrawn (a picture arriving) leaves the strip where it was scrolled to
  const here = cardEl(cur);
  if (here && cur !== currentKey) {
    // only the strip scrolls, never the page (scrollIntoView would bring the strip into view too)
    const sr = strip.getBoundingClientRect(), cr = here.getBoundingClientRect();
    if (cr.left < sr.left) strip.scrollLeft -= sr.left - cr.left + 8;
    else if (cr.right > sr.right) strip.scrollLeft += cr.right - sr.right + 8;
  }
  currentKey = here ? cur : null;
  if (open.key) renderList();
}

// -- the list a card opens -------------------------------------------------------------------------------
// A list row's words for a sweep, comparison or kept run: what it is, its second line, and its buttons' words.
function rowWords(r) {
  if (r.kind === "compare") {
    return { what: listOf(r.files.map(ideaName)), line: when(r), thumb: t("comparison"),
      show: t("Show this comparison on the stage"), failed: t("the comparison failed"), remove: t("Remove this comparison") };
  }
  if (r.kind === "keep") {
    return { what: r.label || t("kept run"), line: [cardResult(r.numbers), when(r)].filter(Boolean).join(" · "), thumb: t("no picture"),
      show: t("Show this kept run on the stage"), failed: "", remove: t("Remove this kept run") };
  }
  const keys = sweptKeys(r);
  return { what: keys.length ? listOf(keys) : t("a sweep"), line: when(r), thumb: t("sweep"),
    show: t("Show this sweep on the stage"), failed: t("the sweep failed"), remove: t("Remove this sweep") };
}

function resultRow(r) {
  const here = !!bench.result && bench.result.id === r.id;
  const words = rowWords(r);
  return h("div", { class: "bench-list-item" },
    h("button", { type: "button", class: "bench-list-row", dataset: { id: `${r.id}` }, "aria-current": here ? "true" : null,
      title: words.show, onclick: () => choose(null, r.id) },
    thumb((r.pictures || [])[0] || null, `${r.t}`, words.thumb),
    h("span", { class: "bench-list-text" },
      h("strong", { text: words.what }),
      h("span", { class: "bench-card-author", text: words.line })),
    r.ok === false ? h("span", { class: "dot dot-error", title: words.failed }) : null),
    r.kind === "sweep" && r.swept ? h("button", { type: "button", class: "btn bench-list-redo", text: t("Redo…"),
      title: t("Sweep this number again with new values, in this sweep's place"), onclick: () => redo(r) }) : null,
    h("button", { type: "button", class: "btn bench-list-remove", text: "×", "aria-label": words.remove,
      title: words.remove, onclick: () => remove(r) }));
}

function ideaRow(i) {
  const lt = i.latest;
  const line = lt && lt.ok !== false ? cardResult(lt.numbers) : lt ? "" : t("not run");
  return h("div", { class: "bench-list-item" },
    h("button", { type: "button", class: "bench-list-row", dataset: { file: i.file },
      "aria-current": !bench.result && bench.shown === i.file ? "true" : null, title: t("Show the idea and its last run"),
      onclick: () => choose(i.file, null) },
    thumb(lt && lt.pictures ? lt.pictures.path_side : null, lt ? `${lt.t}` : "", ""),
    h("span", { class: "bench-list-text" },
      h("strong", { text: i.name }),
      h("span", { class: "bench-card-author", text: line }))));
}

function renderList() {
  const s = bench.state;
  const idea = open.key === COMPARES ? null : s.ideas.find((i) => i.file === open.key);
  const rows = open.key === COMPARES ? compares().map(resultRow) : idea ? [ideaRow(idea), ...listedOf(idea.file).map(resultRow)] : [];
  // its idea or its results are gone (an idea's last sweep or kept run removed: the list has only the idea, so it closes too)
  if (rows.length < (idea ? 2 : 1) || !cardEl(open.key)) { close(true); return; }
  const active = document.activeElement;
  const had = listEl.contains(active) ? [keyOf(active.closest(".bench-list-item").querySelector(".bench-list-row")), active.className] : null;
  listEl.setAttribute("aria-label", idea ? t("{name}: its run, sweeps and kept runs", { name: idea.name }) : t("The kept comparisons"));
  listEl.replaceChildren(...rows);
  if (had) {
    const item = [...listEl.querySelectorAll(".bench-list-row")].find((r) => keyOf(r) === had[0])?.closest(".bench-list-item");
    const again = item && [...item.querySelectorAll("button")].find((b) => b.className === had[1]);
    (again || item?.querySelector(".bench-list-row"))?.focus({ preventScroll: true });
  }
  place();
}

// Above the card when the room there is enough (or more than below), else below; never off the sides; as tall as
// the room, scrolling past that.
function place() {
  const card = cardEl(open.key);
  if (!card) return;
  const cr = card.getBoundingClientRect(), gap = 6, edge = 8;
  const above = cr.top - gap - edge, below = window.innerHeight - cr.bottom - gap - edge;
  listEl.style.maxHeight = "none";
  const want = listEl.scrollHeight;
  const up = above >= want || above >= below;
  listEl.style.maxHeight = `${Math.max(80, up ? above : below)}px`;
  const tall = listEl.offsetHeight, wide = listEl.offsetWidth;
  listEl.style.top = `${up ? cr.top - gap - tall : cr.bottom + gap}px`;
  listEl.style.left = `${Math.max(edge, Math.min(cr.left, window.innerWidth - wide - edge))}px`;
}

function toggle(key) {
  if (open.key === key) close(true);
  else {
    open.key = key;
    listEl.hidden = false;
    renderStrip();   // the cards' aria-expanded, and the list's rows
    const rows = [...listEl.querySelectorAll(".bench-list-row")];
    (rows.find((r) => r.getAttribute("aria-current") === "true") || rows[0])?.focus();
  }
}

function close(refocus) {
  const key = open.key;
  if (!key) return;
  open.key = null;
  listEl.hidden = true;
  listEl.replaceChildren();
  const card = cardEl(key);
  if (card) {
    card.setAttribute("aria-expanded", "false");
    if (refocus) card.focus({ preventScroll: true });
  }
}

function choose(pick, pickResult) {
  close(true);
  show(pick, pickResult);
}

// Redo…: the sweep on stage (so the dialog's numbers are its idea's), then the Sweep dialog filled with its numbers
async function redo(r) {
  close(true);
  await show(null, r.id);
  openSweep(r);
}

function remove(r) {
  close(true);
  askRemove(r);
}

// The strip scrolls sideways with an up-and-down mouse wheel too (a sideways wheel or trackpad already does; Ctrl +
// wheel zooms). At either end, and when everything fits, the wheel scrolls the page as usual.
export function initStrip() {
  const strip = $("#bench-strip");
  strip.addEventListener("wheel", (e) => {
    if (e.ctrlKey || Math.abs(e.deltaX) >= Math.abs(e.deltaY)) return;
    const max = strip.scrollWidth - strip.clientWidth;
    if (max <= 0 || (e.deltaY < 0 && strip.scrollLeft <= 0) || (e.deltaY > 0 && strip.scrollLeft >= max - 1)) return;
    e.preventDefault();
    const step = e.deltaMode === 1 ? 40 : e.deltaMode === 2 ? strip.clientWidth : 1;   // lines, pages, pixels
    strip.scrollLeft += e.deltaY * step;
  }, { passive: false });
  listEl = h("div", { id: "bench-strip-list", class: "bench-strip-list", role: "group", hidden: true });
  $("#tab-bench").append(listEl);
  listEl.addEventListener("keydown", (e) => {
    const rows = [...listEl.querySelectorAll(".bench-list-row")];
    const item = document.activeElement.closest(".bench-list-item");
    const at = rows.findIndex((r) => r.closest(".bench-list-item") === item);
    const to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: rows.length - 1 }[e.key];
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      close(true);
    } else if (to !== undefined && rows.length) {
      e.preventDefault();
      rows[Math.max(0, Math.min(rows.length - 1, to))].focus();
    }
  });
  // a press anywhere else closes it (its own card toggles it on the click that follows)
  document.addEventListener("pointerdown", (e) => {
    if (!open.key || listEl.contains(e.target)) return;
    const card = cardEl(open.key);
    if (card && card.contains(e.target)) return;
    close(false);
  }, true);
  // focus leaving the list and its card (Tab past the last row) closes it too
  listEl.addEventListener("focusout", (e) => {
    const to = e.relatedTarget;
    if (!open.key || !to || listEl.contains(to)) return;
    const card = cardEl(open.key);
    if (card && card.contains(to)) return;
    close(false);
  });
  strip.addEventListener("scroll", () => { if (open.key) place(); });
  window.addEventListener("resize", () => { if (open.key) place(); });
}
