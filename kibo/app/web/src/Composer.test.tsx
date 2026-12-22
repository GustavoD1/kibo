import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useReducer } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import Composer from "./Composer";
import { initial, KiboContext, reduce, type Action, type State } from "./store";

const chat = { id: "c1", title: "t", updated: 1, folder: null, mode: "chat" as const, messages: [], turns: [] };
let calls: { url: string; init?: RequestInit }[] = [];
let xhrs: FakeXhr[] = [];
class FakeXhr {
  upload: any = {}; headers: Record<string, string> = {}; status = 0; responseText = ""; onload: any; onerror: any; url = "";
  open(_m: string, url: string) { this.url = url; xhrs.push(this); }
  setRequestHeader(k: string, v: string) { this.headers[k] = v; }
  send() {}
  finish(status: number, body: any) { this.status = status; this.responseText = JSON.stringify(body); this.onload(); }
}
beforeEach(() => {
  calls = []; xhrs = [];
  vi.stubGlobal("XMLHttpRequest", FakeXhr);
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ url, init });
    const body = url.startsWith("/api/commands") ? [] : url.endsWith("/messages") ? { turn: "t9" } : url === "/api/voice" ? { turn: "v1" } : {};
    return new Response(JSON.stringify(body), { status: 200 });
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

let dispatched: Action[] = [];
let push: (a: Action) => void = () => {};
function show(s: Partial<State> = {}) {
  dispatched = [];
  function Host() {
    const [state, d] = useReducer(reduce, { ...initial, currentChat: chat, ...s });
    push = d;
    return <KiboContext.Provider value={{ state, dispatch: (a) => { dispatched.push(a); d(a); } }}><Composer><div /></Composer></KiboContext.Provider>;
  }
  return render(<Host />);
}
const attach = (...names: string[]) =>
  fireEvent.change(document.querySelector("input[type=file]")!, { target: { files: names.map((n) => new File(["x"], n)) } });

describe("Composer", () => {
  it("rejects big file inline and keeps the other chips", async () => {
    show();
    attach("grande.bin", "ok.txt");
    await waitFor(() => expect(xhrs.length).toBe(2));
    await act(async () => xhrs[0].finish(413, { detail: "el archivo pesa más de 50 MB" }));
    await act(async () => xhrs[1].finish(200, { name: "ok.txt" }));
    expect(screen.getByText("el archivo pesa más de 50 MB")).toBeTruthy();
    expect(screen.getByText("ok.txt")).toBeTruthy();
    expect(xhrs[0].headers.Authorization).toMatch(/^Bearer /);
    expect(xhrs[0].url).not.toMatch(/t=|token/);
  });

  it("Enter sends with the uploaded names, Shift+Enter does not", async () => {
    show();
    attach("a.txt");
    await waitFor(() => expect(xhrs.length).toBe(1));
    await act(async () => xhrs[0].finish(200, { name: "a-1.txt" }));
    const box = screen.getByRole("textbox");
    fireEvent.change(box, { target: { value: "hola" } });
    fireEvent.keyDown(box, { key: "Enter", shiftKey: true });
    expect(calls.some((c) => c.url.endsWith("/messages"))).toBe(false);
    fireEvent.keyDown(box, { key: "Enter" });
    await waitFor(() => expect(calls.some((c) => c.url === "/api/chats/c1/messages")).toBe(true));
    const sent = JSON.parse(calls.find((c) => c.url.endsWith("/messages"))!.init!.body as string);
    expect(sent).toEqual({ text: "hola", files: ["a-1.txt"] });
    await waitFor(() => expect(dispatched).toContainEqual({ type: "turn", id: "t9", chat: "c1" }));
  });

  it("does not send while a chip is uploading", async () => {
    show();
    attach("a.txt");
    const box = screen.getByRole("textbox");
    fireEvent.change(box, { target: { value: "hola" } });
    fireEvent.keyDown(box, { key: "Enter" });
    await new Promise((r) => setTimeout(r, 10));
    expect(calls.some((c) => c.url.endsWith("/messages"))).toBe(false);
  });

  it("Parar posts /stop while running", async () => {
    show({ turn: { id: "t", chat: "c1", events: [], running: true } });
    fireEvent.click(screen.getByRole("button", { name: "Parar" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/api/stop" && c.init?.method === "POST")).toBe(true));
  });

  it("voice_text fills the box without sending", async () => {
    show({ turn: { id: "t", chat: "c1", events: [{ seq: 1, turn: "t", type: "voice_text", text: "dictado" } as any], running: true } });
    expect((screen.getByRole("textbox") as HTMLTextAreaElement).value).toBe("dictado");
    expect(calls.some((c) => c.url.endsWith("/messages"))).toBe(false);
  });

  it("a recording that hears nothing says why instead of going quiet", async () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Dictar" }));
    await screen.findByPlaceholderText("Escuchando… habla cuando quieras");
    act(() => {
      push({ type: "event", event: { seq: 1, turn: "v1", type: "warn", text: "No te he oído. Prueba a hablar más cerca del micrófono." } as any });
      push({ type: "event", event: { seq: 2, turn: "v1", type: "done", stopped: false } as any });
    });
    expect(await screen.findByText("No te he oído. Prueba a hablar más cerca del micrófono.")).toBeTruthy();
    expect(screen.getByPlaceholderText("Escribe un mensaje")).toBeTruthy();
  });

  it("shows the live meter and a second press finishes the dictation", async () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Dictar" }));
    await screen.findByPlaceholderText("Escuchando… habla cuando quieras");
    act(() => push({ type: "event", event: { seq: 1, turn: "v1", type: "voice_level", level: 0.8, spoke: true } as any }));
    expect(screen.getByPlaceholderText(/Te escucho/)).toBeTruthy();
    expect(document.querySelectorAll(".meter i.on").length).toBe(1);
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Terminar de dictar" })); // Enter ends it, never discards it
    fireEvent.click(screen.getByRole("button", { name: "Terminar de dictar" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/api/voice/finish" && c.init?.method === "POST")).toBe(true));
  });

  it("writes what you say while you say it, after what was there", async () => { // 2026-12-22: «no me transcribe nada»
    show();
    const box = screen.getByRole("textbox") as HTMLTextAreaElement;
    fireEvent.change(box, { target: { value: "antes" } });
    fireEvent.click(screen.getByRole("button", { name: "Dictar" }));
    await screen.findByPlaceholderText("Escuchando… habla cuando quieras");
    act(() => push({ type: "event", event: { seq: 1, turn: "v1", type: "voice_partial", text: "hola" } as any }));
    expect(box.value).toBe("antes hola");
    act(() => push({ type: "event", event: { seq: 2, turn: "v1", type: "voice_partial", text: "Hola, Kibo" } as any }));
    expect(box.value).toBe("antes Hola, Kibo");
    act(() => push({ type: "event", event: { seq: 3, turn: "v1", type: "voice_text", text: "Hola, Kibo." } as any }));
    await waitFor(() => expect(box.value).toBe("antes Hola, Kibo."));
    expect(box.readOnly).toBe(false);
  });

  it("the first letter gets the model ready, once", async () => {
    show();
    const box = screen.getByRole("textbox");
    fireEvent.change(box, { target: { value: "h" } });
    fireEvent.change(box, { target: { value: "ho" } });
    expect(calls.filter((c) => c.url === "/api/warm").length).toBe(1);
  });

  it("a second dictation is added after what is already in the box", async () => {
    show();
    const box = screen.getByRole("textbox") as HTMLTextAreaElement;
    fireEvent.change(box, { target: { value: "primera parte " } });
    fireEvent.click(screen.getByRole("button", { name: "Dictar" }));
    await screen.findByPlaceholderText("Escuchando… habla cuando quieras");
    act(() => push({ type: "event", event: { seq: 1, turn: "v1", type: "voice_text", text: "segunda parte" } as any }));
    await waitFor(() => expect(box.value).toBe("primera parte segunda parte"));
  });

  it("an empty transcription is said", async () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Dictar" }));
    await screen.findByPlaceholderText("Escuchando… habla cuando quieras");
    act(() => push({ type: "event", event: { seq: 1, turn: "v1", type: "voice_text", text: " " } as any }));
    expect(await screen.findByText(/No he entendido nada/)).toBeTruthy();
  });

  it("Parar while recording shows no error", async () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Dictar" }));
    await screen.findByPlaceholderText("Escuchando… habla cuando quieras");
    act(() => push({ type: "event", event: { seq: 1, turn: "v1", type: "done", stopped: true } as any }));
    await waitFor(() => expect(screen.getByPlaceholderText("Escribe un mensaje")).toBeTruthy());
    expect(screen.queryByText(/No he podido grabar/)).toBeNull();
  });

  it("the draft goes in front of what was typed, unless it is already a plan", () => {
    show();
    const box = screen.getByRole("textbox") as HTMLTextAreaElement;
    fireEvent.change(box, { target: { value: "añade tests" } });
    act(() => push({ type: "draft", text: "/plan " }));
    expect(box.value).toBe("/plan añade tests");
    act(() => push({ type: "draft", text: "/plan " }));
    expect(box.value).toBe("/plan añade tests");
  });

  it("core without a chat is disabled", () => {
    show({ mode: "core", currentChat: null });
    expect(screen.getByPlaceholderText("Elige una carpeta para empezar")).toBeTruthy();
    expect((screen.getByRole("textbox") as HTMLTextAreaElement).disabled).toBe(true);
  });

  it("two quick Enters post once and a chip added mid-send survives", async () => {
    let release: () => void = () => {};
    const f = vi.mocked(fetch);
    f.mockImplementation(async (url: any, init?: any) => {
      calls.push({ url, init });
      if (String(url).endsWith("/messages")) await new Promise<void>((r) => (release = r));
      return new Response(JSON.stringify(String(url).endsWith("/messages") ? { turn: "t9" } : []), { status: 200 });
    });
    show();
    const box = screen.getByRole("textbox");
    fireEvent.change(box, { target: { value: "hola" } });
    fireEvent.keyDown(box, { key: "Enter" });
    fireEvent.keyDown(box, { key: "Enter" });
    attach("tarde.txt");
    await waitFor(() => expect(xhrs.length).toBe(1));
    await act(async () => xhrs[0].finish(200, { name: "tarde.txt" }));
    await act(async () => release());
    await waitFor(() => expect(dispatched).toContainEqual({ type: "turn", id: "t9", chat: "c1" }));
    expect(calls.filter((c) => String(c.url).endsWith("/messages")).length).toBe(1);
    expect(dispatched).toContainEqual({ type: "sent", chat: "c1", text: "hola", files: [] });
    expect(screen.getByText("tarde.txt")).toBeTruthy();
  });

  it("marks a file over 50 MB as an error without uploading it", async () => {
    show();
    const big = new File(["x"], "video.mov");
    Object.defineProperty(big, "size", { value: 50 * 1024 * 1024 + 1 });
    fireEvent.change(document.querySelector("input[type=file]")!, { target: { files: [big, new File(["x"], "ok.txt")] } });
    await waitFor(() => expect(xhrs.length).toBe(1));
    expect(xhrs[0].url).toContain("ok.txt");
    expect(screen.getByText("el archivo pesa más de 50 MB")).toBeTruthy();
    expect(document.querySelector(".cchip.err")?.textContent).toContain("video.mov");
  });
});
