import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import Sidebar, { SAVE_TEXT } from "./Sidebar";
import { initial, KiboContext, type State } from "./store";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const show = (s: Partial<State>, dispatch: (a: unknown) => void = () => {}) =>
  render(<KiboContext.Provider value={{ state: { ...initial, ...s }, dispatch }}><Sidebar /></KiboContext.Provider>);
const now = Date.now() / 1000;

describe("Sidebar", () => {
  it("marks the active chat and shows the proposals count", () => {
    const chat = { id: "a", title: "Receta", updated: now, folder: null };
    show({
      chats: { chat: [chat, { ...chat, id: "b", title: "Otro" }], core: [] },
      currentChat: { ...chat, mode: "chat", messages: [], turns: [] },
      pendingProposals: 3, usageBytes: 3.2e6,
    });
    expect(screen.getByRole("button", { name: "Receta" }).getAttribute("aria-current")).toBe("page");
    expect(screen.getByRole("button", { name: "Otro" }).getAttribute("aria-current")).toBeNull();
    expect(screen.getByText("3")).toBeTruthy();
    expect(screen.getByText("Chats: 3,2 MB")).toBeTruthy();
  });
  it("offers a folder session in core", () => {
    show({ mode: "core" });
    expect(screen.getByText("Nueva sesión en carpeta…")).toBeTruthy();
  });
  it("Nuevo chat with a pending question stops the turn first", async () => {
    const urls: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string) => { urls.push(url); return new Response("{}"); }));
    const q = { seq: 1, turn: "t", type: "question", id: "q", text: "¿Sigo?", default: "n", options: null } as const;
    show({ turn: { id: "t", chat: "a", events: [q], running: true } });
    fireEvent.click(screen.getByText("Nuevo chat"));
    await waitFor(() => expect(urls).toContain("/api/stop"));
  });
  it("Nuevo chat without a pending question does not stop", async () => {
    const urls: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string) => { urls.push(url); return new Response("{}"); }));
    const q = { seq: 1, turn: "t", type: "question", id: "q", text: "¿Sigo?", default: "n", options: null } as const;
    show({ turn: { id: "t", chat: "a", events: [q, { seq: 2, turn: "t", type: "info", text: "sigo" }], running: true } });
    fireEvent.click(screen.getByText("Nuevo chat"));
    await new Promise((r) => setTimeout(r, 10));
    expect(urls).not.toContain("/api/stop");
  });

  describe("chat menu", () => {
    const chat = { id: "a", title: "Receta", updated: now, folder: null };
    const server = (over: (u: string, init?: RequestInit) => Response | undefined = () => undefined) => {
      const calls: [string, string, any][] = [];
      vi.stubGlobal("fetch", vi.fn(async (u: string, init?: RequestInit) => {
        calls.push([init?.method ?? "GET", u, init?.body ? JSON.parse(String(init.body)) : null]);
        const r = over(u, init);
        if (r) return r;
        if (u.includes("archived=1")) return new Response(JSON.stringify([{ id: "z", title: "Viejo", updated: now, folder: null, archived: true }]));
        if (u.startsWith("/api/chats?")) return new Response("[]");
        if (init?.method === "DELETE") return new Response(null, { status: 204 });
        if (u.endsWith("/messages")) return new Response('{"turn":"t1"}');
        return new Response(JSON.stringify({ ...chat, mode: "chat", messages: [], turns: [] }));
      }));
      return calls;
    };
    const menu = (title = "Receta") => fireEvent.click(screen.getByRole("button", { name: `Opciones de ${title}` }));

    it("opens, focuses the first item and closes with Escape", () => {
      server();
      show({ chats: { chat: [chat], core: [] } });
      menu();
      expect(document.activeElement).toBe(screen.getByRole("menuitem", { name: "Renombrar" }));
      fireEvent.keyDown(screen.getByRole("menu"), { key: "Escape" });
      expect(screen.queryByRole("menu")).toBeNull();
      expect(document.activeElement).toBe(screen.getByRole("button", { name: "Opciones de Receta" }));
    });
    it("renames through a dialog", async () => {
      const calls = server();
      show({ chats: { chat: [chat], core: [] } });
      menu();
      fireEvent.click(screen.getByRole("menuitem", { name: "Renombrar" }));
      fireEvent.change(screen.getByLabelText("Título"), { target: { value: "Paella" } });
      fireEvent.click(screen.getByRole("button", { name: "Guardar" }));
      await waitFor(() => expect(calls).toContainEqual(["PATCH", "/api/chats/a", { title: "Paella" }]));
    });
    it("archives, and Archivados offers to unarchive", async () => {
      const calls = server();
      show({ chats: { chat: [chat], core: [] } });
      menu();
      fireEvent.click(screen.getByRole("menuitem", { name: "Archivar" }));
      await waitFor(() => expect(calls).toContainEqual(["PATCH", "/api/chats/a", { archived: true }]));
      fireEvent.click(screen.getByRole("button", { name: "Archivados" }));
      fireEvent.click(await screen.findByRole("button", { name: "Opciones de Viejo" }));
      fireEvent.click(await screen.findByRole("menuitem", { name: "Desarchivar" }));
      await waitFor(() => expect(calls).toContainEqual(["PATCH", "/api/chats/z", { archived: false }]));
    });
    it("deletes the open chat only after confirming", async () => {
      const calls = server();
      const dispatch = vi.fn();
      show({ chats: { chat: [chat], core: [] }, currentChat: { ...chat, mode: "chat", messages: [], turns: [] } }, dispatch);
      menu();
      fireEvent.click(screen.getByRole("menuitem", { name: "Eliminar" }));
      expect(calls.some(([m]) => m === "DELETE")).toBe(false);
      fireEvent.click(screen.getByRole("button", { name: "Eliminar" }));
      await waitFor(() => expect(dispatch).toHaveBeenCalledWith({ type: "chat", chat: null }));
      expect(calls).toContainEqual(["DELETE", "/api/chats/a", null]);
    });
    it("Guardar en memoria sends the save sentence to that chat", async () => {
      const calls = server();
      show({ chats: { chat: [chat], core: [] } });
      menu();
      fireEvent.click(screen.getByRole("menuitem", { name: "Guardar en memoria" }));
      await waitFor(() => expect(calls).toContainEqual(["POST", "/api/chats/a/messages", { text: SAVE_TEXT, files: [] }]));
    });
    it("says when Kibo is busy", async () => {
      server((u) => (u.endsWith("/messages") ? new Response('{"detail":"Kibo está ocupado con otra respuesta"}', { status: 409 }) : undefined));
      show({ chats: { chat: [chat], core: [] } });
      menu();
      fireEvent.click(screen.getByRole("menuitem", { name: "Guardar en memoria" }));
      expect((await screen.findByRole("alert")).textContent).toBe("Kibo está ocupado con otra respuesta");
    });
  });
});
