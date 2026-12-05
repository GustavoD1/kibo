import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import SkillsView, { plain } from "./SkillsView";
import { KiboContext, initial } from "./store";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const prop = { name: "uno", title: "Uno", summary: "Hace **uno**", instructions: "1. a", web: false, write: false, file: "propuestas/c.md" };
const mine = { name: "escudo-sevilla", title: "Escudo sevilla", summary: "Cuando pida el escudo", instructions: "Manda **el enlace**", web: true, write: false, active: true };

function setup() {
  const f = vi.fn(async (url: string, _init?: RequestInit) => {
    if (url === "/api/skills") return new Response(JSON.stringify({ proposed: [prop], mine: [mine], core: [{ name: "q", title: "Q", summary: "**A. The owner asks** algo", instructions: "", web: false, write: false }] }));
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
  it("my skills switch off and on", async () => {
    const f = setup();
    fireEvent.click(await screen.findByRole("switch", { name: "Activa: Escudo sevilla" }));
    await waitFor(() => expect(f.mock.calls.some((c) => c[0] === "/api/skills/escudo-sevilla")).toBe(true));
    const c = f.mock.calls.find((c) => c[0] === "/api/skills/escudo-sevilla")!;
    expect(c[1]!.method).toBe("PATCH");
    expect(JSON.parse(c[1]!.body as string)).toEqual({ active: false });
  });
  it("Borrar asks first, then deletes", async () => {
    const f = setup();
    fireEvent.click(await screen.findByRole("button", { name: "Borrar" }));
    expect(screen.getByText("¿Borrar «Escudo sevilla»?")).toBeTruthy();
    expect(f.mock.calls.some((c) => c[1]?.method === "DELETE")).toBe(false);
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Borrar" }));
    await waitFor(() => expect(f.mock.calls.some((c) => c[0] === "/api/skills/escudo-sevilla" && c[1]?.method === "DELETE")).toBe(true));
  });
  it("Ver shows the description, the instructions and what it may do", async () => {
    setup();
    fireEvent.click((await screen.findAllByRole("button", { name: "Ver" }))[1]);
    expect(screen.getByText("el enlace").tagName).toBe("STRONG");
    expect(screen.getByText("🌐 Puede buscar en internet")).toBeTruthy();
    expect(screen.getByText("Se usa cuando se lo pides así, o escribiendo /escudo-sevilla.")).toBeTruthy();
  });
});
