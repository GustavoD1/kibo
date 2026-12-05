import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import CoreView from "./CoreView";
import { initial, KiboContext } from "./store";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
const chat = { id: "c1", title: "t", updated: 1, folder: "/p", mode: "core" as const, messages: [], turns: [] };
const tree = () => vi.fn(async (u: string) => new Response(JSON.stringify(u.endsWith("/tree") ? { root: "/p", files: ["a.py"] } : { notice_due: false })));
const view = (turnChat: string | null, events: any[]) => (
  <KiboContext.Provider value={{ state: { ...initial, mode: "core", currentChat: chat, turn: { id: "t", chat: turnChat, running: false, events } }, dispatch: () => {} }}>
    <CoreView />
  </KiboContext.Provider>
);

describe("CoreView", () => {
  it("marks files from a changes event of this chat's turn", async () => {
    vi.stubGlobal("fetch", tree());
    render(view("c1", [{ seq: 1, turn: "t", type: "changes", changes: ["~a.py"] }]));
    await waitFor(() => expect(screen.getByText("a.py").closest("li")!.dataset.mark).toBe("changed"));
  });
  it("ignores another chat's turn and refreshes the tree once per done", async () => {
    const f = tree(); vi.stubGlobal("fetch", f);
    const { rerender } = render(view("other", [{ seq: 1, turn: "t", type: "changes", changes: ["~a.py"] }, { seq: 2, turn: "t", type: "done", stopped: false }]));
    await waitFor(() => screen.getByText("a.py"));
    expect(screen.getByText("a.py").closest("li")!.dataset.mark).toBeUndefined();
    const n = () => f.mock.calls.filter((c) => String(c[0]).endsWith("/tree")).length;
    expect(n()).toBe(1);
    rerender(view("c1", [{ seq: 2, turn: "t", type: "done", stopped: false }]));
    await waitFor(() => expect(n()).toBe(2));
    rerender(view("c1", [{ seq: 2, turn: "t", type: "done", stopped: false }, { seq: 3, turn: "t", type: "say", text: "x" }]));
    await new Promise((r) => setTimeout(r, 30));
    expect(n()).toBe(2);
  });
});
