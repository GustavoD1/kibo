import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import Sidebar from "./Sidebar";
import { initial, KiboContext, type State } from "./store";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const show = (s: Partial<State>) =>
  render(<KiboContext.Provider value={{ state: { ...initial, ...s }, dispatch: () => {} }}><Sidebar /></KiboContext.Provider>);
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
});
