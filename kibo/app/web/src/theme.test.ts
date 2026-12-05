import { beforeEach, describe, expect, it } from "vitest";
import { applyTheme, getAppearance, setAppearance } from "./theme";

let dark = true;
let listeners: Array<() => void> = [];
const flip = (v: boolean) => { dark = v; listeners.forEach((l) => l()); };

beforeEach(() => {
  dark = true;
  listeners = [];
  localStorage.clear();
  window.matchMedia = ((q: string) => ({
    get matches() { return dark; },
    media: q,
    addEventListener: (_: string, l: () => void) => listeners.push(l),
    removeEventListener: (_: string, l: () => void) => { listeners = listeners.filter((x) => x !== l); },
  })) as unknown as typeof window.matchMedia;
});

const theme = () => document.documentElement.dataset.theme;

describe("theme", () => {
  it("follows system scheme live", () => {
    applyTheme("auto");
    expect(theme()).toBe("dark");
    flip(false);
    expect(theme()).toBe("light");
  });

  it("light and dark ignore the system", () => {
    applyTheme("light");
    flip(true);
    expect(theme()).toBe("light");
    applyTheme("dark");
    flip(false);
    expect(theme()).toBe("dark");
  });

  it("stops following after leaving auto", () => {
    applyTheme("auto");
    applyTheme("light");
    flip(true);
    expect(theme()).toBe("light");
  });

  it("persists the appearance, default auto", () => {
    expect(getAppearance()).toBe("auto");
    setAppearance("light");
    expect(getAppearance()).toBe("light");
    expect(theme()).toBe("light");
  });
});
