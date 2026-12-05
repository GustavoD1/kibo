import { createContext, useContext, useEffect, useReducer, type Dispatch, type ReactNode } from "react";
import { api } from "./api";
import { connectEvents, type KiboEvent } from "./events";

export type Mode = "chat" | "core";
export type View = "chat" | "skills" | "plans" | "proposals" | "settings";
export type ChatSummary = { id: string; title: string; updated: number; folder: string | null };
export type Chat = ChatSummary & { mode: Mode; messages: any[]; turns: any[] };
export type Status = {
  version: string; free_gb: number; npu: boolean; dev: boolean;
  loaded: { model: string; label?: string; profile?: string; est_gb?: number; kind?: string } | null;
};
export type Settings = { model: string; speak: boolean; details: boolean; web: boolean };
export type State = {
  settings: Settings | null; // one copy, shared by the top bar and the settings page
  mode: Mode;
  chats: Record<Mode, ChatSummary[]>;
  currentChat: Chat | null;
  view: View;
  turn: { id: string | null; chat: string | null; events: KiboEvent[]; running: boolean };
  status: Status | null;
  pendingProposals: number;
  usageBytes: number;
  pending: { chat: string; text: string; files: string[] } | null;
  orphans: Record<string, KiboEvent[]>; // events of turns we are not tracking yet (they may beat the POST response)
  draft: string | null; // text the composer should pick up (Plan button)
};
export type Action =
  | { type: "mode"; mode: Mode }
  | { type: "chats"; mode: Mode; chats: ChatSummary[] }
  | { type: "chat"; chat: Chat | null }
  | { type: "clear_chat" }
  | { type: "view"; view: View }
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
  settings: null, mode: "chat", chats: { chat: [], core: [] }, currentChat: null, view: "chat",
  turn: { id: null, chat: null, events: [], running: false }, status: null, pendingProposals: 0, usageBytes: 0, pending: null, orphans: {}, draft: null,
};

export function reduce(s: State, a: Action): State {
  switch (a.type) {
    case "mode": return { ...s, mode: a.mode, currentChat: null, view: "chat", pending: null };
    case "chats": return { ...s, chats: { ...s.chats, [a.mode]: a.chats } };
    case "clear_chat": return { ...s, currentChat: null }; // unlike "chat", keeps the current view
    case "chat": return { ...s, currentChat: a.chat, view: "chat" };
    case "view": return { ...s, view: a.view };
    case "turn": {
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
      return { ...s, turn: { ...s.turn, events: [...s.turn.events, a.event], running: a.event.type === "done" ? false : s.turn.running } };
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

export function KiboProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(reduce, initial);
  useEffect(() => connectEvents((event) => dispatch({ type: "event", event })), []);
  useEffect(() => {
    const poll = () => {
      api<Status>("/api/status").then((status) => dispatch({ type: "status", status })).catch(() => {});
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
