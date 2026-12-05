import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import SkillsView, { plain } from "./SkillsView";
import { KiboContext, initial } from "./store";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const draft = { trigger: "t", tools: ["search"], steps: ["a", "b"], output: "o", never: ["n"] };
const prop = { name: "uno", title: "Uno", summary: "Hace **uno**", keywords: [], file: "propuestas/c.md", draft };

function setup() {
  const f = vi.fn(async (url: string, _init?: RequestInit) => {
    if (url === "/api/skills") return new Response(JSON.stringify({ proposed: [prop], mine: [], core: [{ name: "q", title: "Q", summary: "**A. The owner asks** algo", keywords: [] }] }));
    if (url === "/api/proposals") return new Response("[]");
    return new Response('{"ok":true}');
  });
  vi.stubGlobal("fetch", f);
  render(<KiboContext.Provider value={{ state: initial, dispatch: vi.fn() }}><SkillsView /></KiboContext.Provider>);
  return f;
}
const body = (f: ReturnType<typeof setup>) => JSON.parse(f.mock.calls.find((c) => c[0] === "/api/skills/candidates/decide")![1]!.body as string);

describe("SkillsView", () => {
  it("Instalar decides that one candidate", async () => {
    const f = setup();
    fireEvent.click(await screen.findByRole("button", { name: "Instalar" }));
    await waitFor(() => expect(f.mock.calls.some((c) => c[0] === "/api/skills/candidates/decide")).toBe(true));
    expect(body(f)).toEqual({ file: "propuestas/c.md", name: "uno", decision: "install" });
    expect(f.mock.calls.some((c) => c[0] === "/api/proposals/decide")).toBe(false);
  });
  it("Descartar decides that one candidate", async () => {
    const f = setup();
    fireEvent.click(await screen.findByRole("button", { name: "Descartar" }));
    await waitFor(() => expect(f.mock.calls.some((c) => c[0] === "/api/skills/candidates/decide")).toBe(true));
    expect(body(f)).toEqual({ file: "propuestas/c.md", name: "uno", decision: "discard" });
  });
  it("shows summaries as plain text", async () => {
    setup();
    await screen.findByText("A. The owner asks algo");
    expect(plain("[a](http://x) `b` _c_ # d")).toBe("a b c d");
  });
});
