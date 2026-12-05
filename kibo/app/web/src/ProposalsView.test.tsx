import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import ProposalsView from "./ProposalsView";
import { KiboContext, initial } from "./store";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("ProposalsView", () => {
  it("Aprobar posts the decision, removes the row and updates the sidebar count", async () => {
    let list = [{ file: "propuestas/a.md", title: "Idea A", kind: "system", created: "2026-12-01" }];
    const f = vi.fn(async (url: string, init?: RequestInit) => {
      if (url === "/api/proposals/decide") { list = []; return new Response('{"ok":true}'); }
      return new Response(JSON.stringify(list));
    });
    vi.stubGlobal("fetch", f);
    const dispatch = vi.fn();
    render(<KiboContext.Provider value={{ state: initial, dispatch }}><ProposalsView /></KiboContext.Provider>);
    await screen.findByText("Idea A");
    fireEvent.click(screen.getByRole("button", { name: "Aprobar" }));
    await waitFor(() => expect(screen.queryByText("Idea A")).toBeNull());
    const post = f.mock.calls.find((c) => c[0] === "/api/proposals/decide")!;
    expect(JSON.parse(post[1]!.body as string)).toEqual({ file: "propuestas/a.md", decision: "approve", note: "" });
    expect(dispatch).toHaveBeenCalledWith({ type: "proposals", count: 0 });
    screen.getByText("No hay propuestas pendientes.");
  });
});

describe("ProposalsView body", () => {
  it("expands the full proposal text on «Ver propuesta»", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify([{ file: "propuestas/a.md", title: "Un título muy largo sin recortar", kind: "system", created: "2026-12-01", body: "# H\n\nCuerpo **completo**" }]))));
    render(<KiboContext.Provider value={{ state: initial, dispatch: vi.fn() }}><ProposalsView /></KiboContext.Provider>);
    await screen.findByText("Un título muy largo sin recortar");
    expect(screen.queryByText("completo")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Ver propuesta" }));
    expect(screen.getByText("completo").tagName).toBe("STRONG");
  });
});
