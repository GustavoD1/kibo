import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import Thread from "./Thread";
import { initial, KiboContext } from "./store";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const chat = { id: "c1", title: "t", updated: 1, folder: null, mode: "chat" as const, messages: [], turns: [] };

describe("Thread", () => {
  it("shows the pending message in its own chat only", () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}")));
    const st = { ...initial, currentChat: chat, pending: { chat: "c1", text: "hola Kibo", files: [] } };
    const { unmount } = render(<KiboContext.Provider value={{ state: st, dispatch: () => {} }}><Thread /></KiboContext.Provider>);
    expect(screen.getByText("hola Kibo")).toBeTruthy();
    unmount();
    render(<KiboContext.Provider value={{ state: { ...st, pending: { chat: "other", text: "hola Kibo", files: [] } }, dispatch: () => {} }}><Thread /></KiboContext.Provider>);
    expect(screen.queryByText("hola Kibo")).toBeNull();
  });
});
