// The eye button of a parts list row (the Part tab's tree, the Bench shape editor's list): hides what the row stands
// for in the 3D view, or shows it again. Each caller keeps its own hidden set; this is only the button.
//
//   eyeButton({off, name, onToggle}) -> <button class="part-eye">: `off` while what it stands for is hidden (pressed,
//       "Show <name>"), else "Hide <name>"; a click calls onToggle(!off) and goes no further (the row isn't picked)

import { h } from "./app.js";
import { t } from "./i18n.js";

const EYE = "M1.5 8s2.4-4.5 6.5-4.5S14.5 8 14.5 8 12.1 12.5 8 12.5 1.5 8 1.5 8z M8 10a2 2 0 1 0 0-4 2 2 0 0 0 0 4z";
const EYE_OFF = "M1.5 8s2.4-4.5 6.5-4.5S14.5 8 14.5 8 12.1 12.5 8 12.5 1.5 8 1.5 8z M2.5 13.5l11-11";

export function eyeButton({ off, name, onToggle }) {
  // the HTML parser puts <svg> in the SVG namespace (as step_editor.js icon()); the markup is only these constant paths
  const tpl = document.createElement("template");
  tpl.innerHTML = `<svg viewBox="0 0 16 16" class="icon" aria-hidden="true"><path d="${off ? EYE_OFF : EYE}"/></svg>`;
  const svg = tpl.content.firstChild;
  return h("button", { type: "button", class: `part-eye${off ? " off" : ""}`, tabindex: "-1", "aria-pressed": String(off),
    "aria-label": off ? t("Show {name}", { name }) : t("Hide {name}", { name }),
    title: off ? t("Show it in the view") : t("Hide it in the view, to reach what's behind it"),
    onclick: (e) => { e.stopPropagation(); onToggle(!off); } }, svg);
}
