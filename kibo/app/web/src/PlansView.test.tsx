import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import PlansView from "./PlansView";
import { KiboContext, initial } from "./store";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const plan = {
  file: "propuestas/2026-12-06-plan-mudanza.md", goal: "Mudanza", next: 1, steps: [
    { title: "Cajas", guide: "g1", who: "Kibo (local)", mine: false, status: "done" },
    { title: "Lista", guide: "Haz la lista de muebles", who: "Kibo (local)", mine: false, status: "pending" },
    { title: "Llamar", guide: "g3", who: "Tú", mine: true, status: "pending" },
  ],
};

function setup(p = plan) {
  const f = vi.fn(async (url: string, _init?: RequestInit) =>
    url === "/api/plans" ? new Response(JSON.stringify([p]))
      : url === "/api/chats" ? new Response(JSON.stringify({ id: "c9", mode: "chat", title: "", updated: 1, folder: null, messages: [], turns: [] }))
        : url === "/api/chats/c9" ? new Response(JSON.stringify({ id: "c9", mode: "chat", title: "Plan: Mudanza", updated: 1, folder: null, messages: [], turns: [] }))
          : new Response('{"turn":"t1","ok":true}'));
  vi.stubGlobal("fetch", f);
  const dispatch = vi.fn();
  render(<KiboContext.Provider value={{ state: initial, dispatch }}><PlansView /></KiboContext.Provider>);
  return { f, dispatch };
}
const body = (f: ReturnType<typeof setup>["f"], url: string) => JSON.parse(f.mock.calls.find((c) => c[0] === url)![1]!.body as string);

it("shows the steps, the done ones crossed out, and only the next one has buttons", async () => {
  setup();
  await screen.findByText("Mudanza");
  expect(screen.getByText("1 de 3 pasos hechos")).toBeTruthy();
  expect(screen.getByText("Cajas").closest("li")!.className).toBe("ps-done");
  const next = screen.getByText("Lista").closest("li")!;
  expect(next.className).toBe("ps-pending next");
  expect(within(next).getByText("Haz la lista de muebles")).toBeTruthy();
  expect(screen.getAllByRole("button", { name: "Saltar" })).toHaveLength(1);
});

it("Hacer este paso opens a chat named after the plan and sends /plan <file>", async () => {
  const { f, dispatch } = setup();
  fireEvent.click(await screen.findByRole("button", { name: "Hacer este paso" }));
  await waitFor(() => expect(dispatch).toHaveBeenCalledWith({ type: "turn", id: "t1", chat: "c9" }));
  expect(body(f, "/api/chats/c9")).toEqual({ title: "Plan: Mudanza" });
  expect(body(f, "/api/chats/c9/messages")).toEqual({ text: "/plan propuestas/2026-12-06-plan-mudanza.md", files: [] });
});

it("Saltar skips that step; the owner's own step has «Ya lo he hecho»", async () => {
  const { f } = setup();
  fireEvent.click(await screen.findByRole("button", { name: "Saltar" }));
  await waitFor(() => expect(f.mock.calls.some((c) => c[0] === "/api/plans/step")).toBe(true));
  expect(body(f, "/api/plans/step")).toEqual({ file: plan.file, index: 1, decision: "skip" });
  cleanup();
  const { f: g } = setup({ ...plan, next: 2 });
  fireEvent.click(await screen.findByRole("button", { name: "Ya lo he hecho" }));
  await waitFor(() => expect(g.mock.calls.some((c) => c[0] === "/api/plans/step")).toBe(true));
  expect(body(g, "/api/plans/step")).toEqual({ file: plan.file, index: 2, decision: "done" });
});

it("Descartar plan asks first", async () => {
  const { f } = setup();
  fireEvent.click(await screen.findByRole("button", { name: "Descartar plan" }));
  expect(f.mock.calls.some((c) => c[0] === "/api/plans/discard")).toBe(false);
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Descartar" }));
  await waitFor(() => expect(f.mock.calls.some((c) => c[0] === "/api/plans/discard")).toBe(true));
});
