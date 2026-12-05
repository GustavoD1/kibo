import { act, cleanup, render, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { KiboProvider, useKibo, type Action, type State } from "./store";

class MockWS {
  static all: MockWS[] = [];
  onmessage: ((e: { data: string }) => void) | null = null;
  onclose: ((e: { code: number }) => void) | null = null;
  constructor(public url: string) { MockWS.all.push(this); }
  close() {}
}
const push = (ev: object) => act(() => MockWS.all[MockWS.all.length - 1].onmessage?.({ data: JSON.stringify(ev) }));

const reloaded = { id: "c1", title: "t", updated: 2, folder: null, mode: "chat", messages: [{ role: "user", text: "hola" }, { role: "kibo", text: "Deshecho." }], turns: [] };
let calls: string[] = [];
let running: object | null = null;
let gate: Promise<void> = Promise.resolve();
beforeEach(() => {
  MockWS.all = []; calls = []; running = null; gate = Promise.resolve();
  vi.stubGlobal("WebSocket", MockWS);
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    calls.push(url);
    if (url === "/api/status") { await gate; return new Response(JSON.stringify({ version: "1", free_gb: 1, npu: false, dev: false, loaded: null, running })); }
    const body = url === "/api/chats/c1" ? reloaded : url === "/api/chats-usage" ? { bytes: 0 } : url === "/api/settings" ? { model: "auto" } : [];
    return new Response(JSON.stringify(body));
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

let st: State;
let send: (a: Action) => void;
function Probe() {
  const k = useKibo();
  st = k.state;
  send = (a) => act(() => k.dispatch(a));
  return null;
}
const show = () => render(<KiboProvider><Probe /></KiboProvider>);
const chat = { ...reloaded, updated: 1, messages: [] } as any;

describe("KiboProvider turn end", () => {
  it("reloads once when an adopted turn is already done (fast undo)", async () => {
    show();
    send({ type: "chat", chat });
    push({ seq: 1, turn: "X", type: "ok", text: "Deshecho." });
    push({ seq: 2, turn: "X", type: "done", stopped: false });
    send({ type: "sent", chat: "c1", text: "/deshacer", files: [] });
    send({ type: "turn", id: "X", chat: "c1" });
    await waitFor(() => expect(st.pending).toBeNull());
    expect(st.currentChat?.messages).toHaveLength(2);
    expect(calls.filter((u) => u === "/api/chats/c1")).toHaveLength(1);
  });

  it("reloads on done while in Ajustes without changing the view", async () => {
    show();
    send({ type: "chat", chat });
    send({ type: "turn", id: "T", chat: "c1" });
    send({ type: "view", view: "settings" });
    push({ seq: 1, turn: "T", type: "done", stopped: false });
    await waitFor(() => expect(st.currentChat?.messages).toHaveLength(2));
    expect(st.view).toBe("settings");
    expect(calls.filter((u) => u === "/api/chats/c1")).toHaveLength(1);
  });
});

describe("KiboProvider load mid-turn", () => {
  it("adopts the running turn from status, with the events that came first", async () => {
    let open: () => void = () => {};
    gate = new Promise((r) => (open = r));
    running = { id: "R", chat: "c1" };
    show();
    push({ seq: 1, turn: "R", type: "question", id: "q", text: "¿Sigo?", default: "n", options: null });
    expect(st.turn.id).toBeNull();
    await act(async () => open());
    await waitFor(() => expect(st.turn.id).toBe("R"));
    expect(st.turn.chat).toBe("c1");
    expect(st.turn.running).toBe(true);
    expect(st.turn.events.map((e) => e.type)).toEqual(["question"]);
  });
});
