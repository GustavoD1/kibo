import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import PlansView from "./PlansView";
import { KiboContext, initial } from "./store";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("Seguir opens a new chat and sends /plan", async () => {
  const f = vi.fn(async (url: string, _init?: RequestInit) =>
    url === "/api/plans" ? new Response(JSON.stringify([{ file: "p.md", goal: "Mudanza", summary: "1. Cajas [hecho]" }]))
      : url === "/api/chats" ? new Response(JSON.stringify({ id: "c9", mode: "chat", title: "", updated: 1, folder: null, messages: [], turns: [] }))
        : new Response('{"turn":"t1"}'));
  vi.stubGlobal("fetch", f);
  const dispatch = vi.fn();
  render(<KiboContext.Provider value={{ state: initial, dispatch }}><PlansView /></KiboContext.Provider>);
  await screen.findByText("Mudanza");
  fireEvent.click(screen.getByRole("button", { name: "Seguir" }));
  await waitFor(() => expect(dispatch).toHaveBeenCalledWith({ type: "turn", id: "t1", chat: "c9" }));
  const post = f.mock.calls.find((c) => c[0] === "/api/chats/c9/messages")!;
  expect(JSON.parse(post[1]!.body as string)).toEqual({ text: "/plan", files: [] });
});
