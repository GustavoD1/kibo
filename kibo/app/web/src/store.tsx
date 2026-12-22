import { createContext, useContext, useEffect, useReducer, useRef, type Dispatch, type ReactNode } from "react";
import { api } from "./api";
import { connectEvents, type KiboEvent } from "./events";

export type Mode = "chat" | "core";
export type View = "chat" | "projects" | "team" | "skills" | "proposals" | "settings" | "note";
export type ChatSummary = { id: string; title: string; updated: number; folder: string | null; archived?: boolean };
export type Chat = ChatSummary & { mode: Mode; messages: any[]; turns: any[] };
export type Status = {
  version: string; free_gb: number; npu: boolean; dev: boolean;
  loaded: { model: string; label?: string; profile?: string; est_gb?: number; kind?: string } | null;
  running?: { id: string; chat: string | null } | null; // the turn running on the server, for a page loaded mid-turn
};
export type Settings = { model: string; speak: boolean; details: boolean; web: boolean };
export type State = {
  settings: Settings | null; // one copy, shared by the top bar and the settings page
  mode: Mode;
  chats: Record<Mode, ChatSummary[]>;
  currentChat: Chat | null;
  view: View;
  note: string | null; // the note open in the "note" view (find.py ids)
  turn: { id: string | null; chat: string | null; events: KiboEvent[]; running: boolean };
  status: Status | null;
  pendingProposals: number;
  usageBytes: number;
  pending: { chat: string; text: string; files: string[] } | null;
  orphans: Record<string, KiboEvent[]>; // events of turns we are not tracking yet (they may beat the POST response)
  draft: string | null; // text the composer should pick up (Plan button)
  authLost: boolean; // the events socket was refused (4401): the server restarted with a new token
};
export type Action =
  | { type: "mode"; mode: Mode }
  | { type: "chats"; mode: Mode; chats: ChatSummary[] }
  | { type: "chat"; chat: Chat | null }
  | { type: "clear_chat" }
  | { type: "chat_reloaded"; chat: Chat }
  | { type: "auth_lost" }
  | { type: "view"; view: View }
  | { type: "note"; id: string }
  | { type: "turn"; id: string; chat?: string }
  | { type: "turn_clear" }
  | { type: "event"; event: KiboEvent }
  | { type: "status"; status: Status }
  | { type: "proposals"; count: number }
  | { type: "usage"; bytes: number }
  | { type: "settings"; settings: Partial<Settings> }
  | { type: "draft"; text: string | null }
  | { type: "sent"; chat: string; text: string; files: string[] };

export const initial: State = {
  settings: null, mode: "chat", chats: { chat: [], core: [] }, currentChat: null, view: "chat", note: null,
  turn: { id: null, chat: null, events: [], running: false }, status: null, pendingProposals: 0, usageBytes: 0, pending: null, orphans: {}, draft: null, authLost: false,
};

export function reduce(s: State, a: Action): State {
  switch (a.type) {
    case "mode": return { ...s, mode: a.mode, currentChat: null, view: "chat", pending: null };
    case "chats": return { ...s, chats: { ...s.chats, [a.mode]: a.chats } };
    case "clear_chat": return { ...s, currentChat: null }; // unlike "chat", keeps the current view
    case "chat": return { ...s, currentChat: a.chat, view: "chat" };
    case "chat_reloaded": return s.currentChat?.id === a.chat.id ? { ...s, currentChat: a.chat } : s; // never moves the owner
    case "auth_lost": return { ...s, authLost: true };
    case "view": return { ...s, view: a.view };
    case "note": return { ...s, view: "note", note: a.id };
    case "turn": {
      if (a.id === s.turn.id) return s; // already tracked (status adoption racing the POST, StrictMode re-run)
      const { [a.id]: early = [], ...orphans } = s.orphans;
      const events = [...early].sort((x, y) => x.seq - y.seq);
      return { ...s, orphans, turn: { id: a.id, chat: a.chat ?? null, events, running: !events.some((e) => e.type === "done") } };
    }
    case "turn_clear": return { ...s, pending: null, turn: { ...s.turn, events: [] } };
    case "sent": return { ...s, pending: { chat: a.chat, text: a.text, files: a.files } };
    case "event":
      if (a.event.turn !== s.turn.id) { // replayed or early events: park them, never render them unless a `turn` adopts them
        const t = a.event.turn;
        if (!t) return s;
        const { [t]: prev = [], ...rest } = s.orphans;
        const orphans = { ...rest, [t]: [...prev, a.event] };
        for (const k of Object.keys(orphans).slice(0, -5)) delete orphans[k];
        return { ...s, orphans };
      }
      const live = a.event.type === "partial" || a.event.type === "voice_partial"; // each one replaces the one before
      const before = live ? s.turn.events.filter((e) => e.type !== a.event.type) : s.turn.events;
      return { ...s, turn: { ...s.turn, events: [...before, a.event], running: a.event.type === "done" ? false : s.turn.running } };
    case "draft": return { ...s, draft: a.text };
    case "status": return { ...s, status: a.status };
    case "proposals": return { ...s, pendingProposals: a.count };
    case "usage": return { ...s, usageBytes: a.bytes };
    case "settings": return s.settings || "model" in a.settings ? { ...s, settings: { ...s.settings, ...a.settings } as Settings } : s;
  }
}

/** Chat storage size: KB without decimals under 1 MB, else MB with a comma. */
export const formatSize = (b: number) => (b < 1e6 ? `${Math.round(b / 1e3)} KB` : `${(b / 1e6).toFixed(1).replace(".", ",")} MB`);

const DAY = 86400;
const GROUPS = ["Hoy", "Ayer", "Esta semana", "Antes"];

/** Date groups in chat mode, folder-name groups in core. `now` is epoch seconds. */
export function groupChats(chats: ChatSummary[], mode: Mode, now = Date.now() / 1000) {
  const d = new Date(now * 1000);
  const today = new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime() / 1000;
  const label = (c: ChatSummary) =>
    mode === "core" ? (c.folder?.split("/").filter(Boolean).pop() ?? "Sin carpeta")
      : c.updated >= today ? GROUPS[0] : c.updated >= today - DAY ? GROUPS[1] : c.updated >= today - 7 * DAY ? GROUPS[2] : GROUPS[3];
  const out = new Map<string, ChatSummary[]>();
  for (const c of chats) out.set(label(c), [...(out.get(label(c)) ?? []), c]);
  return [...out].map(([label, chats]) => ({ label, chats }));
}

export const KiboContext = createContext<{ state: State; dispatch: Dispatch<Action> }>({ state: initial, dispatch: () => {} });
export const useKibo = () => useContext(KiboContext);

export async function loadChats(dispatch: Dispatch<Action>, mode: Mode) {
  dispatch({ type: "chats", mode, chats: await api<ChatSummary[]>(`/api/chats?mode=${mode}`) });
}

export const loadSettings = (dispatch: Dispatch<Action>) =>
  api<Settings>("/api/settings").then((settings) => dispatch({ type: "settings", settings }));

/** Applies a settings change at once and rolls it back if the server refuses. Returns the error text, or "". */
export async function saveSettings(dispatch: Dispatch<Action>, before: Settings | null, patch: Partial<Settings>): Promise<string> {
  if (!before) return "";
  dispatch({ type: "settings", settings: patch });
  try {
    await api("/api/settings", { method: "POST", body: JSON.stringify(patch) });
    return "";
  } catch (e) {
    dispatch({ type: "settings", settings: before });
    return e instanceof Error ? e.message : "No se pudo guardar";
  }
}

/** Posts a message to a chat and starts tracking its turn (shared by the composer and the undo button). */
export async function postMessage(dispatch: Dispatch<Action>, chat: string, text: string, files: string[] = []) {
  const r = await api<{ turn: string }>(`/api/chats/${chat}/messages`, { method: "POST", body: JSON.stringify({ text, files }) });
  dispatch({ type: "sent", chat, text, files });
  dispatch({ type: "turn", id: r.turn, chat });
}

type Question = Extract<KiboEvent, { type: "question" }>;

/** The turn's last question while nothing but thinking has followed it: Kibo is waiting for the owner. */
export function openQuestion(events: KiboEvent[]): Question | undefined {
  const last = events.filter((e): e is Question => e.type === "question").slice(-1)[0];
  return last && !events.some((e) => e.seq > last.seq && e.type !== "thinking" && e.type !== "thinking_end") ? last : undefined;
}

/** Leaving the chat (switch, new chat, mode) cancels a pending question, so the next send is not refused as busy. */
export const dropQuestion = (turn: State["turn"]): Promise<void> =>
  turn.running && openQuestion(turn.events) ? api("/api/stop", { method: "POST" }).then(() => {}, () => {}) : Promise.resolve();

/** After a turn the server has saved its chat: reload it so history replaces the live view, wherever the owner is. */
async function finishTurn(dispatch: Dispatch<Action>, chat: string | null, mode: Mode) {
  try {
    if (chat) dispatch({ type: "chat_reloaded", chat: await api<Chat>(`/api/chats/${chat}`) });
    dispatch({ type: "turn_clear" });
  } catch { return; } // keep the live view rather than blank it
  loadChats(dispatch, mode).catch(() => {});
  api<{ bytes: number }>("/api/chats-usage").then((u) => dispatch({ type: "usage", bytes: u.bytes })).catch(() => {});
}

export function KiboProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(reduce, initial);
  useEffect(() => connectEvents((event) => dispatch({ type: "event", event }), () => dispatch({ type: "auth_lost" })), []);
  const done = state.turn.events.some((e) => e.type === "done") ? state.turn.id : null;
  const finished = useRef<string | null>(null);
  useEffect(() => {
    if (!done || finished.current === done) return;
    finished.current = done;
    finishTurn(dispatch, state.turn.chat ?? state.currentChat?.id ?? null, state.mode);
  }, [done]);
  useEffect(() => {
    let first = true;
    const poll = () => {
      api<Status>("/api/status").then((status) => {
        dispatch({ type: "status", status });
        // a reload or a new tab mid-turn: track the running turn so Parar and its question show
        if (first && status.running) dispatch({ type: "turn", id: status.running.id, chat: status.running.chat ?? undefined });
        first = false;
      }).catch(() => {});
      api<unknown[]>("/api/proposals").then((p) => dispatch({ type: "proposals", count: p.length })).catch(() => {});
      api<{ bytes: number }>("/api/chats-usage").then((u) => dispatch({ type: "usage", bytes: u.bytes })).catch(() => {});
    };
    loadSettings(dispatch).catch(() => {});
    poll();
    const t = setInterval(poll, 10000);
    return () => clearInterval(t);
  }, []);
  useEffect(() => { loadChats(dispatch, state.mode).catch(() => {}); }, [state.mode]);
  return <KiboContext.Provider value={{ state, dispatch }}>{children}</KiboContext.Provider>;
}

/** Refreshes the sidebar's pending-proposals count and returns the list. */
export async function loadProposals<T = unknown>(dispatch: Dispatch<Action>): Promise<T[]> {
  const p = await api<T[]>("/api/proposals");
  dispatch({ type: "proposals", count: p.length });
  return p;
}

let opening = 0;
/** Opens a chat of either mode; leaving the one on screen cancels its pending question. The last one asked for wins. */
export async function openChat(dispatch: Dispatch<Action>, state: State, id: string, mode: Mode = state.mode) {
  const n = ++opening;
  if (id !== state.currentChat?.id) await dropQuestion(state.turn);
  const chat = await api<Chat>(`/api/chats/${id}`);
  if (n !== opening) return;
  if (mode !== state.mode) dispatch({ type: "mode", mode });
  dispatch({ type: "chat", chat });
}
