export type Appearance = "auto" | "light" | "dark";

const KEY = "kibo.appearance";
const query = () => window.matchMedia("(prefers-color-scheme: dark)");
let stopFollowing: (() => void) | null = null;

export function getAppearance(): Appearance {
  const v = localStorage.getItem(KEY);
  return v === "light" || v === "dark" ? v : "auto";
}

export function setAppearance(a: Appearance): void {
  localStorage.setItem(KEY, a);
  applyTheme(a);
}

export function applyTheme(a: Appearance): void {
  stopFollowing?.();
  stopFollowing = null;
  const set = (dark: boolean) => { document.documentElement.dataset.theme = dark ? "dark" : "light"; };
  if (a !== "auto") return set(a === "dark");
  const mq = query();
  const on = () => set(mq.matches);
  mq.addEventListener("change", on);
  stopFollowing = () => mq.removeEventListener("change", on);
  on();
}
