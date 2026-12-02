// Paths as the server sends them: "/"-separated on Linux and macOS, "\"-separated (sometimes mixed with "/") on
// Windows. These helpers take either separator.

const trim = (p) => String(p || "").replace(/[\\/]+$/, "");

/** The index of the last separator in `p`, or -1. */
export const lastSep = (p) => Math.max(String(p).lastIndexOf("/"), String(p).lastIndexOf("\\"));

/** The last part of `p` ("robot.toml" in "C:\team\robot.toml" or "/team/robot.toml"), ignoring trailing separators. */
export const baseName = (p) => { const s = trim(p); return s.slice(lastSep(s) + 1); };

/** The folder part of `p` without its trailing separator ("" when there is none; "C:\" for a file on a drive root). */
export function dirName(p) {
  const s = trim(p), i = lastSep(s);
  if (i < 0) return "";
  const d = s.slice(0, i);
  return d === "" ? s[0] : /^[A-Za-z]:$/.test(d) ? d + s[i] : d;
}

/** `p` split at its separators, trailing ones ignored. */
export const splitPath = (p) => trim(p).split(/[\\/]+/);

/** Whether `p` is a Windows path (a drive letter or a backslash): those compare without regard to case. */
export const isWindowsPath = (p) => /^[A-Za-z]:|\\/.test(String(p || ""));
