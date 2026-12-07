import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import TopBar from "./TopBar";
import { initial, KiboContext } from "./store";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("TopBar", () => {
  it("shows the loaded model label", () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("[]")));
    const status = { version: "1", free_gb: 13.1, npu: false, dev: false, loaded: { model: "mlx-community/Qwen3.5-9B-4bit", label: "Qwen3.5 9B" } };
    render(<KiboContext.Provider value={{ state: { ...initial, status }, dispatch: () => {} }}><TopBar /></KiboContext.Provider>);
    const chip = document.querySelector(".chip.j")!;
    expect(chip.textContent).toBe("● Qwen3.5 9B cargado");
    expect(chip.getAttribute("title")).toBe("Qwen3.5 9B cargado");
  });
  it.each([{ pid: 1, model: 3 }, { pid: 1 }])("hides the loaded chip without a usable model: %o", (loaded) => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("[]")));
    const status = { version: "1", free_gb: 13.1, npu: false, dev: false, loaded } as never;
    render(<KiboContext.Provider value={{ state: { ...initial, status }, dispatch: () => {} }}><TopBar /></KiboContext.Provider>);
    expect(document.querySelector(".chip.j")).toBeNull();
  });
  it("keeps the speak button's accessible name", () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("[]")));
    render(<KiboContext.Provider value={{ state: initial, dispatch: () => {} }}><TopBar /></KiboContext.Provider>);
    expect(screen.getByRole("button", { name: "Leer en voz alta" }).getAttribute("aria-pressed")).toBe("false");
  });
});

it("switching read-aloud on sends the chat on screen, so its answer is read", async () => {
  const f = vi.fn(async (u: string, _i?: RequestInit) => new Response(u === "/api/models" ? "[]" : "{}"));
  vi.stubGlobal("fetch", f);
  const chat = { id: "c7", title: "t", updated: 1, folder: null, mode: "chat", messages: [], turns: [] } as never;
  const settings = { model: "auto", speak: false, details: false, web: true };
  render(<KiboContext.Provider value={{ state: { ...initial, settings, currentChat: chat }, dispatch: () => {} }}><TopBar /></KiboContext.Provider>);
  fireEvent.click(screen.getByRole("button", { name: "Leer en voz alta" }));
  await waitFor(() => expect(f.mock.calls.some((c) => c[0] === "/api/settings")).toBe(true));
  expect(JSON.parse(f.mock.calls.find((c) => c[0] === "/api/settings")![1]!.body as string)).toEqual({ speak: true, chat: "c7" });
});

describe("TopBar core", () => {
  const chat = { id: "c1", title: "t", updated: 1, folder: "/home/x/proyecto", mode: "core", messages: [], turns: [] } as never;
  it("shows folder, undo sends /deshacer and Plan sets the draft", async () => {
    const f = vi.fn(async (u: string) => new Response(u.endsWith("/messages") ? JSON.stringify({ turn: "t9" }) : "[]"));
    vi.stubGlobal("fetch", f);
    const dispatch = vi.fn();
    render(<KiboContext.Provider value={{ state: { ...initial, mode: "core", currentChat: chat }, dispatch }}><TopBar /></KiboContext.Provider>);
    expect(screen.getByText("proyecto")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Deshacer último cambio" }));
    await waitFor(() => expect(dispatch).toHaveBeenCalledWith({ type: "turn", id: "t9", chat: "c1" }));
    const call = f.mock.calls.find((c) => String(c[0]).endsWith("/c1/messages"))! as any;
    expect(JSON.parse(call[1].body)).toEqual({ text: "/deshacer", files: [] });
    fireEvent.click(screen.getByRole("button", { name: "Plan" }));
    expect(dispatch).toHaveBeenCalledWith({ type: "draft", text: "/plan " });
  });
});

describe("TopBar undo guard", () => {
  const chat = { id: "c1", title: "t", updated: 1, folder: "/p/x", mode: "core", messages: [], turns: [] } as never;
  it("posts once on a double click and is disabled while a turn runs", async () => {
    let n = 0;
    vi.stubGlobal("fetch", vi.fn(async (u: string) => { if (u.endsWith("/messages")) n++; return new Response(u.endsWith("/messages") ? '{"turn":"t"}' : "[]"); }));
    const state = { ...initial, mode: "core" as const, currentChat: chat };
    const { rerender } = render(<KiboContext.Provider value={{ state, dispatch: () => {} }}><TopBar /></KiboContext.Provider>);
    const b = screen.getByRole("button", { name: "Deshacer último cambio" });
    fireEvent.click(b); fireEvent.click(b);
    await waitFor(() => expect(n).toBe(1));
    rerender(<KiboContext.Provider value={{ state: { ...state, turn: { ...state.turn, running: true } }, dispatch: () => {} }}><TopBar /></KiboContext.Provider>);
    expect((screen.getByRole("button", { name: "Deshacer último cambio" }) as HTMLButtonElement).disabled).toBe(true);
  });
});
