import { useEffect, useState } from "react";
import { api } from "./api";
import DiffCard from "./DiffCard";
import { Icon } from "./icons";
import Message from "./Message";
import QuestionCard from "./QuestionCard";
import { useKibo } from "./store";

/** Events of the running turn, in order. Nothing is shown once the turn is done. */
export default function LiveTurn({ chatId }: { chatId: string }) {
  const { state } = useKibo();
  const { events, running } = state.turn;
  if (state.turn.chat && state.turn.chat !== chatId) return null;
  const [all, setAll] = useState(false); // «Aplicar todos» was chosen: later diffs arrive without a question
  useEffect(() => setAll(false), [state.turn.id]);
  // each diff panel pairs with the question that follows it, before any other panel
  const pairs = new Map<number, Extract<typeof events[number], { type: "question" }>>();
  events.forEach((e, i) => {
    if (e.type !== "panel" || e.kind !== "diff") return;
    for (const n of events.slice(i + 1)) {
      if (n.type === "panel") break;
      if (n.type === "question") { pairs.set(e.seq, n); break; }
    }
  });
  const paired = new Set([...pairs.values()].map((q) => q.seq));
  const last = events.filter((e) => e.type === "question").slice(-1)[0];
  const answered = last && events.some((e) => e.seq > last.seq && e.type !== "thinking" && e.type !== "thinking_end");
  return (
    <div className="live" aria-live="polite">
      {events.map((e, i) => {
        // After done only the answer stays, until the reloaded chat replaces it.
        if (!running && e.type !== "answer") return null;
        switch (e.type) {
          case "thinking": return i < events.length - 1 ? null : <div key={e.seq} className="ribbon">{e.text}</div>;
          case "info": case "ok": case "say": return <div key={e.seq} className={`ln ${e.type}`}>{e.text}</div>;
          case "warn": case "error": return <div key={e.seq} className="ln err">{e.text}</div>;
          case "step": return <div key={e.seq} className="ln">{e.i}/{e.n} {e.text}</div>;
          case "panel":
            if (e.kind === "diff") {
              const q = pairs.get(e.seq) ?? null;
              return <DiffCard key={e.seq} panel={e} q={q} applied={all} onAll={() => setAll(true)} />;
            }
            return (
              <section key={e.seq} className="panel">
                <h4>{e.title}</h4>{e.subtitle && <p className="dim">{e.subtitle}</p>}
                <pre>{e.body}</pre>
              </section>
            );
          case "answer": return <Message key={e.seq} chatId={chatId} index={-1} msg={{ role: "kibo", text: e.text, meta: e as any }} />;
          case "question": return paired.has(e.seq) ? null : e === last && !answered ? <QuestionCard key={e.seq} q={e} /> : null;
          default: return null;
        }
      })}
      {running && <button className="stopbtn" onClick={() => api("/api/stop", { method: "POST" }).catch(() => {})}>
        <Icon name="stop" size={14} /> Parar
      </button>}
    </div>
  );
}
