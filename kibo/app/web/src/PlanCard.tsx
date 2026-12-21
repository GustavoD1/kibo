import Md from "./Markdown";

export type PlanStep = { title: string; who: string; status: string; result?: string };
export type Plan = { title: string; steps: PlanStep[] };

const SIGN: Record<string, string> = { done: "✓", failed: "✕", rejected: "✕", stopped: "■" }; // the rest: its number
const NOTE: Record<string, string> = { running: "en ello", owner: "te toca a ti", rejected: "no lo hice", failed: "falló", manual: "para pegar a mano", stopped: "parado" };

/** A plan as a checklist: each step ticked off when it ends; a done step opens to show what it gave. */
export default function PlanCard({ plan }: { plan: Plan }) {
  const done = plan.steps.filter((s) => s.status === "done").length;
  return (
    <section className="plan" aria-label={`Plan: ${plan.title}`}>
      <header><span className="t">{plan.title}</span><span className="dim">{done} de {plan.steps.length}</span></header>
      <ol>
        {plan.steps.map((s, i) => {
          const note = [s.who.startsWith("Kibo") ? "" : s.who, NOTE[s.status]].filter(Boolean).join(", ");
          const row = <>
            <span className="pi" aria-hidden="true">{SIGN[s.status] ?? i + 1}</span>
            <span className="st">{s.title}</span>
            {note && <span className="ps">{note}</span>}
            {s.status === "done" && <span className="sr">hecho</span>}
          </>;
          return (
            <li key={i} className={s.status} aria-current={s.status === "running" ? "step" : undefined}>
              {s.status === "done" && s.result
                ? <details><summary>{row}</summary><div className="md"><Md text={s.result} /></div></details>
                : <div className="row">{row}</div>}
            </li>
          );
        })}
      </ol>
    </section>
  );
}
