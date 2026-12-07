import { useState } from "react";
import { api } from "./api";

type Q = { id: string; text: string; default: string; options: { key: string; label: string }[] | null };
type Panel = { title: string; subtitle?: string; body: string };

const ACTION: Record<string, string> = { s: "Aplicar", n: "Rechazar", t: "Aplicar todos" };
const DONE: Record<string, string> = { s: "Aplicado", n: "Rechazado", t: "Aplicado todos" };

/** One staged change: the diff and its Aplicar / Rechazar / Aplicar todos question as a single card.
 *  `applied` is for a diff that arrives with no question (the owner already chose «todos»). */
export default function DiffCard({ panel, q, applied, onAll }: { panel: Panel; q: Q | null; applied?: boolean; onAll?: () => void }) {
  const [chosen, setChosen] = useState<string | null>(null);
  const send = (value: string) => {
    if (!q) return;
    setChosen(value);
    if (value === "t") onAll?.();
    api("/api/answer", { method: "POST", body: JSON.stringify({ id: q.id, value }) }).catch(() => setChosen(null));
  };
  const result = chosen ? DONE[chosen] ?? chosen : applied && !q ? "Aplicado" : null;
  // a new document: its one-line summary shows, the text waits behind «Ver vista previa» (owner, 2026-12-05)
  const doc = panel.subtitle?.startsWith("Documento nuevo") ?? false;
  const diff = (
    <pre className="diff">
      {panel.body.split("\n").map((l, i) => {
        const k = l.startsWith("+") && !l.startsWith("+++") ? "add" : l.startsWith("-") && !l.startsWith("---") ? "del" : "";
        return <span key={i} className={`dl ${k}`}>{l || " "}{"\n"}</span>;
      })}
    </pre>
  );
  return (
    <section className="panel diffcard" aria-label={`Cambio en ${panel.title}`}>
      <h4>{panel.title}</h4>
      {panel.subtitle && <p className="dim">{panel.subtitle}</p>}
      {doc ? <details><summary>Ver vista previa</summary>{diff}</details> : diff}
      {result ? <p className="dresult" role="status">{result}</p> : q && (
        <div className="opts">
          {q.options?.map((o) => (
            <button key={o.key} className={o.key === q.default ? "on" : ""} onClick={() => send(o.key)}>{ACTION[o.key] ?? o.label}</button>
          ))}
        </div>
      )}
    </section>
  );
}
