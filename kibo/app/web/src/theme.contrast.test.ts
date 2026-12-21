// WCAG AA for every pair the interface uses (docs/design-system.md).
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const css = readFileSync(resolve(process.cwd(), "src/theme.css"), "utf8");
const tokens = (theme: string) => Object.fromEntries(
  [...css.match(new RegExp(`\\[data-theme="${theme}"\\] \\{([^}]*)\\}`))![1].matchAll(/--([\w-]+): (#[0-9a-f]{6})/g)].map((m) => [m[1], m[2]]));
const lum = (hex: string) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const ratio = (a: string, b: string) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };

const TEXT = [["txt", "bg"], ["txt", "sheet"], ["txt", "patch"], ["soft", "bg"], ["soft", "sheet"], ["soft", "patch"], ["dim", "bg"], ["dim", "sheet"], ["dim", "patch"],
  ["link", "bg"], ["link", "sheet"], ["link", "patch"], ["bg", "link"], ["on-band", "band"], ["on-go", "go"], ["cloth-txt", "cloth"], ["cloth-txt", "cloth2"], ["cloth-dim", "cloth"], ["cloth-dim", "cloth2"]];
const SHAPES = [["edge", "bg"], ["edge", "sheet"], ["band", "bg"], ["band", "patch"], ["cloth-band", "cloth"]];

describe.each(["light", "dark"])("%s", (theme) => {
  const t = tokens(theme);
  it.each(TEXT)("text %s on %s", (a, b) => expect(ratio(t[a], t[b])).toBeGreaterThanOrEqual(4.5));
  it.each(SHAPES)("shape %s on %s", (a, b) => expect(ratio(t[a], t[b])).toBeGreaterThanOrEqual(3));
});
