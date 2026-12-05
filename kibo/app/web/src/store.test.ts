import { describe, expect, it } from "vitest";
import { groupChats, initial, reduce, type ChatSummary } from "./store";

const NOW = new Date(2026, 11, 5, 15, 0).getTime() / 1000; // Sat 5 Dec 2026, local
const at = (daysAgo: number) => NOW - daysAgo * 86400;
const c = (id: string, daysAgo: number, folder: string | null = null): ChatSummary =>
  ({ id, title: id, updated: at(daysAgo), folder });

describe("groupChats", () => {
  it("groups by Hoy, Ayer, Esta semana and Antes", () => {
    const g = groupChats([c("a", 0), c("b", 1), c("c", 4), c("d", 20)], "chat", NOW);
    expect(g.map((x) => [x.label, x.chats.map((k) => k.id)])).toEqual([
      ["Hoy", ["a"]], ["Ayer", ["b"]], ["Esta semana", ["c"]], ["Antes", ["d"]],
    ]);
  });
  it("groups by folder name in core", () => {
    const g = groupChats([c("a", 0, "/x/proj"), c("b", 3, "/x/proj"), c("c", 1, "/y/otra")], "core", NOW);
    expect(g.map((x) => [x.label, x.chats.length])).toEqual([["proj", 2], ["otra", 1]]);
  });
});

describe("reduce", () => {
  it("keeps a separate list per mode", () => {
    let s = reduce(initial, { type: "chats", mode: "chat", chats: [c("a", 0)] });
    s = reduce(s, { type: "chats", mode: "core", chats: [c("z", 0, "/p")] });
    s = reduce(s, { type: "mode", mode: "core" });
    expect(s.mode).toBe("core");
    expect(s.chats.core.map((k) => k.id)).toEqual(["z"]);
    expect(s.chats.chat.map((k) => k.id)).toEqual(["a"]);
  });
  it("appends turn events and done clears running", () => {
    let s = reduce(initial, { type: "turn", id: "t1" });
    expect(s.turn.running).toBe(true);
    s = reduce(s, { type: "event", event: { seq: 1, turn: "t1", type: "say", text: "hi" } });
    expect(s.turn.events).toHaveLength(1);
    s = reduce(s, { type: "event", event: { seq: 2, turn: "t1", type: "done", stopped: false } });
    expect(s.turn.running).toBe(false);
    expect(s.turn.events).toHaveLength(2);
  });
  it("ignores events of another turn (replay on page load)", () => {
    let s = reduce(initial, { type: "event", event: { seq: 1, turn: "old", type: "say", text: "x" } });
    expect(s.turn.events).toEqual([]);
    s = reduce(s, { type: "turn", id: "t1" });
    s = reduce(s, { type: "event", event: { seq: 2, turn: "old", type: "say", text: "x" } });
    expect(s.turn.events).toEqual([]);
  });
  it("adopts events that arrived before the turn id (fast turn)", () => {
    let s = reduce(initial, { type: "event", event: { seq: 2, turn: "X", type: "done", stopped: false } });
    s = reduce(s, { type: "event", event: { seq: 1, turn: "X", type: "say", text: "hi" } });
    s = reduce(s, { type: "turn", id: "X", chat: "c" });
    expect(s.turn.events.map((e) => e.seq)).toEqual([1, 2]);
    expect(s.turn.running).toBe(false);
    expect(s.orphans.X).toBeUndefined();
  });
  it("does not adopt events of a different turn", () => {
    let s = reduce(initial, { type: "event", event: { seq: 1, turn: "old", type: "done", stopped: false } });
    s = reduce(s, { type: "turn", id: "new" });
    expect(s.turn.events).toEqual([]);
    expect(s.turn.running).toBe(true);
  });
  it("keeps only the 5 most recent orphan turns", () => {
    let s = initial;
    for (let i = 1; i <= 8; i++) s = reduce(s, { type: "event", event: { seq: i, turn: `t${i}`, type: "say", text: "x" } });
    expect(Object.keys(s.orphans)).toEqual(["t4", "t5", "t6", "t7", "t8"]);
  });
  it("keeps the chat id of the turn and clears its events on turn_clear", () => {
    let s = reduce(initial, { type: "turn", id: "t1", chat: "c1" });
    expect(s.turn.chat).toBe("c1");
    s = reduce(s, { type: "event", event: { seq: 1, turn: "t1", type: "say", text: "hi" } });
    s = reduce(s, { type: "turn_clear" });
    expect(s.turn.events).toEqual([]);
    expect(s.turn.chat).toBe("c1");
  });
});

describe("pending sent message", () => {
  it("is set by sent and cleared by turn_clear", () => {
    let s = reduce(initial, { type: "sent", chat: "c", text: "hola", files: ["a"] });
    expect(s.pending).toEqual({ chat: "c", text: "hola", files: ["a"] });
    s = reduce(s, { type: "turn_clear" });
    expect(s.pending).toBeNull();
  });
});

describe("draft", () => {
  it("sets and clears the composer draft", () => {
    const s = reduce(initial, { type: "draft", text: "/plan " });
    expect(s.draft).toBe("/plan ");
    expect(reduce(s, { type: "draft", text: null }).draft).toBeNull();
  });
});

describe("turn end and restart", () => {
  const chat = { id: "c1", title: "t", updated: 1, folder: null, mode: "chat" as const, messages: [], turns: [] };
  it("chat_reloaded replaces the open chat only, and keeps the view", () => {
    let s = reduce(reduce(initial, { type: "chat", chat }), { type: "view", view: "settings" });
    s = reduce(s, { type: "chat_reloaded", chat: { ...chat, title: "nuevo" } });
    expect(s.currentChat?.title).toBe("nuevo");
    expect(s.view).toBe("settings");
    expect(reduce(s, { type: "chat_reloaded", chat: { ...chat, id: "otro" } }).currentChat?.id).toBe("c1");
  });
  it("a second turn action for the same id keeps its events", () => {
    let s = reduce(initial, { type: "turn", id: "t" });
    s = reduce(s, { type: "event", event: { seq: 1, turn: "t", type: "say", text: "hi" } });
    expect(reduce(s, { type: "turn", id: "t" }).turn.events).toHaveLength(1);
  });
  it("auth_lost sets the flag", () => {
    expect(reduce(initial, { type: "auth_lost" }).authLost).toBe(true);
  });
});
