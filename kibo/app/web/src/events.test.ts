import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { connectEvents, type KiboEvent } from "./events";

class MockWS {
  static all: MockWS[] = [];
  onmessage: ((e: { data: string }) => void) | null = null;
  onclose: ((e: { code: number }) => void) | null = null;
  closed = false;
  constructor(public url: string) { MockWS.all.push(this); }
  close() { this.closed = true; }
  send(ev: object) { this.onmessage?.({ data: JSON.stringify(ev) }); }
  drop(code = 1006) { this.onclose?.({ code }); }
}
const ev = (seq: number, text = "x") => ({ type: "info", seq, turn: null, text });
const last = () => MockWS.all[MockWS.all.length - 1];

beforeEach(() => {
  MockWS.all = [];
  vi.useFakeTimers();
  vi.stubGlobal("WebSocket", MockWS);
  sessionStorage.setItem("kibo.token", "tok");
});
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

describe("events", () => {
  it("reconnects and replays", () => {
    const got: KiboEvent[] = [];
    connectEvents((e) => got.push(e));
    expect(last().url).toContain("t=tok");
    expect(last().url).toContain("since=0");
    last().send(ev(1));
    last().send(ev(2));
    last().drop();
    vi.advanceTimersByTime(500);
    expect(MockWS.all).toHaveLength(2);
    expect(last().url).toContain("since=2");
    last().send(ev(2)); // duplicate
    last().send(ev(3));
    expect(got.map((e) => e.seq)).toEqual([1, 2, 3]);
  });

  it("backs off from 0.5 s up to 5 s", () => {
    connectEvents(() => {});
    for (const wait of [500, 1000, 2000, 4000, 5000, 5000]) {
      const n = MockWS.all.length;
      last().drop();
      vi.advanceTimersByTime(wait - 1);
      expect(MockWS.all).toHaveLength(n);
      vi.advanceTimersByTime(1);
      expect(MockWS.all).toHaveLength(n + 1);
    }
  });

  it("treats a lower first seq after reconnect as a restarted server", () => {
    const got: KiboEvent[] = [];
    connectEvents((e) => got.push(e));
    last().send(ev(5));
    last().drop();
    vi.advanceTimersByTime(500);
    last().send(ev(1));
    last().send(ev(2));
    last().send(ev(2)); // still a duplicate on the new server
    expect(got.map((e) => e.seq)).toEqual([5, 1, 2]);
    last().drop();
    vi.advanceTimersByTime(500);
    expect(last().url).toContain("since=2");
  });

  it("gives up on 4401 (server restarted with a new token) and says so", () => {
    const lost = vi.fn();
    connectEvents(() => {}, lost);
    last().drop(4401);
    vi.advanceTimersByTime(10000);
    expect(MockWS.all).toHaveLength(1);
    expect(lost).toHaveBeenCalledTimes(1);
  });

  it("stops reconnecting after the disposer", () => {
    const stop = connectEvents(() => {});
    stop();
    expect(last().closed).toBe(true);
    last().drop();
    vi.advanceTimersByTime(10000);
    expect(MockWS.all).toHaveLength(1);
  });
});
