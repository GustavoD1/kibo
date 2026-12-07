import { useEffect, useState } from "react";
import { api } from "./api";
import DiffCard from "./DiffCard";
import Md from "./Markdown";
import { Icon } from "./icons";
import Message from "./Message";
import PlanCard from "./PlanCard";
import QuestionCard from "./QuestionCard";
import { openQuestion, useKibo } from "./store";

/** Events of the running turn, in order. Nothing is shown once the turn is done. */
export default function LiveTurn({ chatId }: { chatId: string }) {
  const { state } = useKibo();
  const { events, running } = state.turn;
  const [allFrom, setAllFrom] = useState<number | null>(null); // seq of the diff where «Aplicar todos» was chosen
  useEffect(() => setAllFrom(null), [state.turn.id]);
  if (state.turn.chat && state.turn.chat !== chatId) return null;
  // a diff pairs with the question that is the next substantive event; after «todos» later diffs have none
  const pairs = new Map<number, Extract<typeof events[number], { type: "question" }>>();
  events.forEach((e, i) => {
    if (e.type !== "panel" || e.kind !== "diff" || (allFrom !== null && e.seq > allFrom)) return;
    const n = events.slice(i + 1).find((x) => x.type !== "thinking" && x.type !== "thinking_end" && x.type !== "info");
    if (n?.type === "question") pairs.set(e.seq, n);
  });
  const paired = new Set([...pairs.values()].map((q) => q.seq));
  const open = openQuestion(events);
  const plan = [...events].reverse().find((e) => e.type === "plan"); // one card, updated in place
  return (
    <div className="live" aria-live="polite">
      {events.map((e, i) => {
        // After done only the answer stays, until the reloaded chat replaces it.
        if (!running && e.type !== "answer") return null;
        switch (e.type) {
          case "thinking": return i < events.length - 1 ? null : <div key={e.seq} className="ribbon">{e.text}</div>;
          case "info": case "ok": case "say": return <div key={e.seq} className={`ln ${e.type}`}>{e.text}</div>;
          case "warn": case "error": return <div key={e.seq} className="ln err">{e.text}</div>;
          case "plan": return e === plan ? <PlanCard key="plan" plan={e} /> : null;
          case "step": return <div key={e.seq} className="ln">{e.i}/{e.n} {e.text}</div>;
          case "panel":
            if (e.kind === "diff") {
              const q = pairs.get(e.seq) ?? null;
              return <DiffCard key={e.seq} panel={e} q={q} applied={allFrom !== null && e.seq > allFrom} onAll={() => setAllFrom(e.seq)} />;
            }
            return (
              <section key={e.seq} className="panel">
                <h4>{e.title}</h4>{e.subtitle && <p className="dim">{e.subtitle}</p>}
                {e.kind === "md" ? <div className="md"><Md text={e.body} /></div> : <pre>{e.body}</pre>}
              </section>
            );
          case "answer": return <Message key={e.seq} chatId={chatId} index={-1} msg={{ role: "kibo", text: e.text, meta: e as any }} />;
          case "question": return paired.has(e.seq) ? null : e === open ? <QuestionCard key={e.seq} q={e} /> : null;
          default: return null;
        }
      })}
      {running && <button className="stopbtn" onClick={() => api("/api/stop", { method: "POST" }).catch(() => {})}>
        <Icon name="stop" size={14} /> Parar
      </button>}
    </div>
  );
}
