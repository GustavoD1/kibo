import { getToken } from "./api";

type Base = { seq: number; turn: string | null };
export type KiboEvent = Base &
  (
    | { type: "thinking"; text: string }
    | { type: "thinking_end" }
    | {
        type: "answer"; text: string; model: string; model_label: string; seconds: number;
        sources: unknown[]; urls: unknown[]; warnings: string[]; trace: unknown;
        changes: unknown[]; extra: unknown;
      }
    | { type: "info" | "warn" | "error" | "ok" | "say"; text: string }
    | { type: "step"; i: number; n: number; text: string }
    | { type: "plan"; title: string; steps: { title: string; who: string; status: string; result?: string }[] }
    | { type: "panel"; title: string; body: string; kind: string; subtitle: string }
    | {
        type: "question"; id: string; text: string; default: string;
        options: { key: string; label: string }[] | null;
      }
    | { type: "changes"; changes: string[] }
    | { type: "partial" | "voice_partial" | "voice_text"; text: string } // the partial ones carry the whole text so far
    | { type: "voice_level"; level: number; spoke: boolean }
    | { type: "done"; stopped: boolean }
  );

/** Subscribes to /api/events; reconnects with backoff and replays from the last seq seen, except after 4401. */
export function connectEvents(onEvent: (e: KiboEvent) => void, onAuthLost?: () => void): () => void {
  let ws: WebSocket | null = null;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let stopped = false;
  let last = 0;
  let delay = 500;
  let first = true; // first event of this connection

  const open = () => {
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    ws = new WebSocket(`${proto}//${location.host}/api/events?t=${encodeURIComponent(getToken())}&since=${last}`);
    first = true;
    ws.onmessage = (m) => {
      const e = JSON.parse(m.data) as KiboEvent;
      delay = 500;
      // A lower seq as the first event means the server restarted (seq starts again at 1).
      if (first && e.seq < last) last = 0;
      first = false;
      if (e.seq <= last) return;
      last = e.seq;
      onEvent(e);
    };
    ws.onclose = (e) => {
      if (stopped) return;
      if (e.code === 4401) { stopped = true; onAuthLost?.(); return; } // new token after a restart: retrying can't work
      timer = setTimeout(open, delay);
      delay = Math.min(delay * 2, 5000);
    };
  };
  open();
  return () => {
    stopped = true;
    clearTimeout(timer);
    ws?.close();
  };
}
