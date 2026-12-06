import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";

class MockWS {
  static all: MockWS[] = [];
  onmessage: unknown = null;
  onclose: ((e: { code: number }) => void) | null = null;
  constructor(public url: string) { MockWS.all.push(this); }
  close() {}
}
beforeEach(() => {
  MockWS.all = [];
  vi.stubGlobal("WebSocket", MockWS);
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    const body = url === "/api/status" ? { version: "1", free_gb: 1, npu: false, dev: false, loaded: null, running: null }
      : url === "/api/chats-usage" ? { bytes: 0 } : url === "/api/settings" ? { model: "auto", speak: false, details: false, web: false } : [];
    return new Response(JSON.stringify(body));
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const strayDrop = () => {
  const ev = new Event("drop", { cancelable: true });
  window.dispatchEvent(ev);
  return ev.defaultPrevented;
};

describe("App", () => {
  it("cancels the browser default on stray drops", () => {
    render(<App />);
    expect(strayDrop()).toBe(true);
  });

  it("cancels stray drops outside the chat view too", () => {
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Propuestas" }));
    expect(screen.queryByRole("textbox", { name: "Mensaje" })).toBeNull();
    expect(strayDrop()).toBe(true);
  });

  it("tells the owner to reopen when the server restarted (4401)", () => {
    render(<App />);
    expect(screen.queryByRole("alert")).toBeNull();
    act(() => MockWS.all[MockWS.all.length - 1].onclose?.({ code: 4401 }));
    expect(screen.getByRole("alert").textContent).toBe("Kibo se ha reiniciado. Vuelve a abrirlo.");
  });
});
