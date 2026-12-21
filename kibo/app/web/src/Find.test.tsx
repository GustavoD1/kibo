import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import Find from "./Find";
import NoteView, { unlink } from "./NoteView";
import { initial, KiboContext, reduce, type State } from "./store";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const HITS = [
  { kind: "project", id: "faro", title: "Faro", snippet: "Probar la lámpara", note: "0:faro.md" },
  { kind: "chat", id: "c1", title: "Luces del faro", snippet: "…", mode: "core", archived: false },
  { kind: "note", id: "vault:wiki/x.md", title: "Lentes", snippet: "el faro", where: "wiki" },
];
const calls: [string, string, any][] = [];
const server = (over: Record<string, any> = {}) => {
  calls.length = 0;
  vi.stubGlobal("fetch", vi.fn(async (u: string, init?: RequestInit) => {
    calls.push([init?.method ?? "GET", u, init?.body ? JSON.parse(String(init.body)) : null]);
    const key = Object.keys(over).find((k) => u.startsWith(k));
    if (key && over[key] === null) return new Response('{"detail":"no existe"}', { status: 404 });
    return new Response(JSON.stringify(key ? over[key] : u.startsWith("/api/search") ? HITS : u.startsWith("/api/chats/") ? { id: "c1", mode: "core", messages: [], turns: [] } : []));
  }));
};
const show = (ui: React.ReactNode, s: Partial<State> = {}, dispatch: (a: any) => void = () => {}) =>
  render(<KiboContext.Provider value={{ state: { ...initial, ...s }, dispatch }}>{ui}</KiboContext.Provider>);
const box = () => screen.getByRole("combobox");
const type = (value: string) => fireEvent.change(box(), { target: { value } });
const titles = () => screen.getAllByRole("option").map((o) => o.querySelector("b")!.textContent);

describe("Find", () => {
  it("empty, lists the pages and filters them without accents", () => {
    server();
    show(<Find onClose={() => {}} />);
    expect(document.activeElement).toBe(box());
    expect(titles()).toEqual(["Hoy", "Proyectos", "IAs", "Skills", "Propuestas", "Ajustes"]);
  });
  it("finds in everything and opens with the keyboard", async () => {
    server();
    const dispatch = vi.fn(), close = vi.fn();
    show(<Find onClose={close} />, {}, dispatch);
    type("faro");
    await screen.findByText("Lentes");
    expect(titles()).toEqual(["Faro", "Luces del faro", "Lentes", "Preguntar a Kibo: «faro»"]);
    fireEvent.keyDown(box(), { key: "ArrowDown" });
    expect(screen.getAllByRole("option")[1].getAttribute("aria-selected")).toBe("true");
    fireEvent.keyDown(box(), { key: "Enter" });
    await waitFor(() => expect(close).toHaveBeenCalled());
    expect(dispatch).toHaveBeenCalledWith({ type: "mode", mode: "core" });
    expect(dispatch).toHaveBeenCalledWith(expect.objectContaining({ type: "chat", chat: expect.objectContaining({ id: "c1" }) }));
  });
  it("Enter before the results come waits for them, and focus goes to the message box", async () => {
    server();
    const dispatch = vi.fn();
    const ui = (open: boolean) => <KiboContext.Provider value={{ state: initial, dispatch }}><div className="cbar"><textarea /></div>{open && <Find onClose={() => r.rerender(ui(false))} />}</KiboContext.Provider>;
    const r = render(ui(true));
    type("faro");
    fireEvent.keyDown(box(), { key: "Enter" });
    expect(dispatch).not.toHaveBeenCalled();
    await waitFor(() => expect(dispatch).toHaveBeenCalledWith({ type: "note", id: "0:faro.md" }));
    await waitFor(() => expect(document.activeElement?.tagName).toBe("TEXTAREA"));
  });
  it("a project opens its page", async () => {
    server();
    const dispatch = vi.fn();
    show(<Find onClose={() => {}} />, {}, dispatch);
    type("faro");
    fireEvent.click(await screen.findByText("Probar la lámpara"));
    expect(dispatch).toHaveBeenCalledWith({ type: "note", id: "0:faro.md" });
  });
  it("what is not there goes to a new chat, written but not sent", async () => {
    server({ "/api/search": [] });
    const dispatch = vi.fn(), close = vi.fn();
    show(<Find onClose={close} />, { mode: "core" }, dispatch);
    type("qué es un prisma");
    fireEvent.click(await screen.findByText("Preguntar a Kibo: «qué es un prisma»"));
    await waitFor(() => expect(close).toHaveBeenCalled());
    expect(dispatch.mock.calls.map((c) => c[0])).toEqual([{ type: "mode", mode: "chat" }, { type: "chat", chat: null }, { type: "draft", text: "qué es un prisma" }]);
    expect(calls.some(([m]) => m === "POST")).toBe(false);
  });
  it("stays open and says why when something cannot be opened; Esc closes", async () => {
    server({ "/api/chats/": null });
    const close = vi.fn();
    show(<Find onClose={close} />);
    type("faro");
    fireEvent.click(await screen.findByText("Luces del faro"));
    expect((await screen.findByRole("alert")).textContent).toBe("no existe");
    expect(close).not.toHaveBeenCalled();
    fireEvent.keyDown(box(), { key: "Escape" });
    expect(close).toHaveBeenCalled();
  });
});

describe("NoteView", () => {
  const NOTE = { id: "0:faro.md", title: "Faro", text: "## Próximo paso\nVer [[otra|la otra nota]] y [[suelta]].", updated: "2026-01-05", where: "notas" };
  const PROJECT = { slug: "faro", title: "Faro", status: "active", updated: "2026-01-05", summary: "", next: "", folder: "/tmp/faro", private: true, note: "0:faro.md" };
  it("a project's note brings its chats, its folder and what git has halfway", async () => {
    server({ "/api/note": NOTE, "/api/projects/git": { faro: { branch: "main", changed: 2, unpushed: 0 } }, "/api/projects/faro/open": { ok: true }, "/api/projects": [PROJECT] });
    const chat = (id: string, folder: string) => ({ id, title: `Chat ${id}`, updated: 1, folder });
    show(<NoteView />, { note: "0:faro.md", chats: { chat: [], core: [chat("a", "/tmp/faro"), chat("b", "/tmp/otra")] } });
    expect(await screen.findByText(/2 archivos sin commit \(rama main\)/)).toBeTruthy();
    expect(screen.getByText("Ver la otra nota y suelta.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Chat a" })).toBeTruthy();
    expect(screen.queryByText("Chat b")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Finder" }));
    await waitFor(() => expect(calls).toContainEqual(["POST", "/api/projects/faro/open", { where: "finder" }]));
  });
  it("any other note is only read, and one that is gone says so", async () => {
    server({ "/api/note": { ...NOTE, id: "vault:wiki/x.md", where: "wiki" } });
    show(<NoteView />, { note: "vault:wiki/x.md" });
    expect(await screen.findByText("wiki, 2026-01-05")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
    cleanup();
    server({ "/api/note": null });
    show(<NoteView />, { note: "vault:wiki/no.md" });
    expect((await screen.findByRole("alert")).textContent).toBe("no existe");
  });
  it("unlink keeps only the words", () => expect(unlink("[[a/b|c]] [[d]]")).toBe("c d"));
  it("opening a note shows it", () => expect(reduce(initial, { type: "note", id: "x" })).toMatchObject({ view: "note", note: "x" }));
});
