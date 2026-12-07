import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import SkillsView, { plain, stale, usedText } from "./SkillsView";
import { KiboContext, initial } from "./store";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const prop = { name: "uno", title: "Uno", summary: "Hace **uno**", instructions: "1. a", web: false, write: false, file: "propuestas/c.md", why: "Le pediste *uno* 3 veces" };
const mine = { name: "escudo-sevilla", title: "Escudo sevilla", summary: "Cuando pida el escudo", instructions: "Manda **el enlace**", web: true, write: false, active: true, created: "2026-12-01", used: { count: 0, last: "" } };
const drafted = { name: "resumen-diario", description: "Cuando pida el resumen del día", instructions: "Resume **el día**", web: false, write: false };

function setup(dispatch = vi.fn()) {
  const f = vi.fn(async (url: string, _init?: RequestInit) => {
    if (url === "/api/skills/draft" || url === "/api/skills/parse") return new Response(JSON.stringify(drafted));
    if (url === "/api/skills") return new Response(JSON.stringify({ proposed: [prop], mine: [mine], core: [{ name: "q", title: "Q", summary: "**A. The owner asks** algo", instructions: "", web: false, write: false }] }));
    if (url === "/api/proposals") return new Response("[]");
    return new Response('{"ok":true}');
  });
  vi.stubGlobal("fetch", f);
  render(<KiboContext.Provider value={{ state: initial, dispatch }}><SkillsView /></KiboContext.Provider>);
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
    fireEvent.click((await screen.findAllByRole("button", { name: "Ver" }))[0]);
    expect(within(screen.getByRole("dialog")).getByRole("listitem").textContent).toBe("a");
    expect(screen.getByText("Se usa cuando se lo pides así, o escribiendo /uno.")).toBeTruthy();
  });
  it("my skills come first, Kibo's are folded away, proposals say why", async () => {
    setup();
    await screen.findByText("Escudo sevilla", { exact: false });
    const heads = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    expect(heads).toEqual(["Kibo te propone", "Tuyas"]);
    expect((screen.getByText("De Kibo (1)").closest("details") as HTMLDetailsElement).open).toBe(false);
    expect(screen.getByText("Por qué:").parentElement!.textContent).toBe("Por qué: Le pediste uno 3 veces");
    expect(screen.getByText("Sin usar todavía")).toBeTruthy();
  });
  it("Nueva skill: one sentence, Kibo drafts, the card saves it", async () => {
    const f = setup();
    fireEvent.click(await screen.findByRole("button", { name: "Nueva skill" }));
    fireEvent.change(screen.getByRole("textbox", { name: /Qué quieres/ }), { target: { value: "resúmeme el día" } });
    fireEvent.click(screen.getByRole("button", { name: "Redactar" }));
    expect((await screen.findByText("el día")).tagName).toBe("STRONG");
    expect(JSON.parse(f.mock.calls.find((c) => c[0] === "/api/skills/draft")![1]!.body as string)).toEqual({ text: "resúmeme el día" });
    fireEvent.click(screen.getByRole("button", { name: "Guardar" }));
    await waitFor(() => expect(f.mock.calls.some((c) => c[0] === "/api/skills" && c[1]?.method === "POST")).toBe(true));
    expect(JSON.parse(f.mock.calls.find((c) => c[0] === "/api/skills" && c[1]?.method === "POST")![1]!.body as string)).toEqual(drafted);
  });
  it("Cambiar opens the draft in the form; «Escribirla yo» opens it empty", async () => {
    setup();
    fireEvent.click(await screen.findByRole("button", { name: "Nueva skill" }));
    fireEvent.click(screen.getByRole("button", { name: "Escribirla yo" }));
    expect((screen.getByRole("textbox", { name: /Nombre/ }) as HTMLInputElement).value).toBe("");
    fireEvent.click(screen.getByRole("button", { name: "Cancelar" }));
    fireEvent.click(screen.getByRole("button", { name: "Nueva skill" }));
    fireEvent.change(screen.getByRole("textbox", { name: /Qué quieres/ }), { target: { value: "x" } });
    fireEvent.click(screen.getByRole("button", { name: "Redactar" }));
    fireEvent.click(await screen.findByRole("button", { name: "Cambiar" }));
    expect((screen.getByRole("textbox", { name: /Nombre/ }) as HTMLInputElement).value).toBe("resumen-diario");
  });
  it("Editar rewrites that skill with PUT, renaming it if the name changes", async () => {
    const f = setup();
    fireEvent.click(await screen.findByRole("button", { name: "Editar" }));
    const name = screen.getByRole("textbox", { name: /Nombre/ }) as HTMLInputElement;
    expect(name.value).toBe("escudo-sevilla");
    fireEvent.change(name, { target: { value: "escudo-del-sevilla" } });
    expect((screen.getByRole("textbox", { name: /Instrucciones/ }) as HTMLTextAreaElement).value).toBe("Manda **el enlace**");
    fireEvent.click(screen.getByRole("button", { name: "Guardar" }));
    await waitFor(() => expect(f.mock.calls.some((c) => c[0] === "/api/skills/escudo-sevilla" && c[1]?.method === "PUT")).toBe(true));
    expect(JSON.parse(f.mock.calls.find((c) => c[1]?.method === "PUT")![1]!.body as string).name).toBe("escudo-del-sevilla");
  });
  it("Probar opens a new chat with /name typed", async () => {
    const dispatch = vi.fn();
    setup(dispatch);
    fireEvent.click(await screen.findByRole("button", { name: "Probar" }));
    expect(dispatch.mock.calls.map((c) => c[0])).toEqual([{ type: "mode", mode: "chat" }, { type: "draft", text: "/escudo-sevilla " }]);
  });
  it("Importar reads the file and opens it in the form, unsaved", async () => {
    const f = setup();
    await screen.findByText("Escudo sevilla", { exact: false });
    const file = new File(["---\nname: x\n---\nhaz x"], "SKILL.md", { type: "text/markdown" });
    fireEvent.change(screen.getByLabelText("Archivo de skill"), { target: { files: [file] } });
    expect(await screen.findByText("Importar «SKILL.md»")).toBeTruthy();
    expect(JSON.parse(f.mock.calls.find((c) => c[0] === "/api/skills/parse")![1]!.body as string)).toEqual({ text: "---\nname: x\n---\nhaz x", filename: "SKILL.md" });
    expect((screen.getByRole("textbox", { name: /Nombre/ }) as HTMLInputElement).value).toBe("resumen-diario");
    expect(f.mock.calls.some((c) => c[0] === "/api/skills" && c[1]?.method === "POST")).toBe(false);
  });
  it("usage and the switch-off hint", () => {
    const now = new Date(2026, 11, 6);
    expect(usedText({ count: 0, last: "" }, now)).toBe("Sin usar todavía");
    expect(usedText({ count: 1, last: "2026-12-06" }, now)).toBe("Usada 1 vez · última hoy");
    expect(usedText({ count: 5, last: "2026-12-04" }, now)).toBe("Usada 5 veces · última hace 2 días");
    expect(stale({ ...mine, created: "2026-10-01" }, now)).toBe(true);
    expect(stale({ ...mine, created: "2026-10-01", used: { count: 2, last: "2026-12-01" } }, now)).toBe(false);
    expect(stale({ ...mine, created: "2026-12-01" }, now)).toBe(false);
    expect(stale({ ...mine, created: "2026-10-01", active: false }, now)).toBe(false);
  });
});
