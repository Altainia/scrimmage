// The Drive bar's reason for a session that runs slower than real time (state.slow from the server's SpeedWatch).
import { t } from "./i18n.js";

export function slowText(slow) {
  if (!slow) return "";
  if (slow.what === "contacts") return t("slower than real time: {part}'s ball contacts", { part: slow.part });
  if (slow.what === "physics") return t("slower than real time: the rest of the physics");
  return t("slower than real time: the robot program and the app");
}
