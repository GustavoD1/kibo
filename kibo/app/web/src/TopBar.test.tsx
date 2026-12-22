import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import TopBar from "./TopBar";
import { initial, KiboContext } from "./store";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("TopBar", () => {
  it("shows nothing outside a folder chat", () => {
    const { container } = render(<KiboContext.Provider value={{ state: initial, dispatch: () => {} }}><TopBar /></KiboContext.Provider>);
    expect(container.textContent).toBe("");
  });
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
