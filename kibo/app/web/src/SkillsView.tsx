import { useEffect, useState } from "react";
import { api } from "./api";
import Dialog from "./Dialog";
import Md from "./Markdown";
import SkillForm from "./SkillForm";
import { loadProposals, useKibo } from "./store";
import "./library.css";

type Entry = { name: string; title: string; summary: string; keywords: string[] };
type Draft = { trigger: string; tools: string[]; steps: string[]; output: string; never: string[] };
type Proposed = Entry & { file: string; draft: Draft };

/** Markdown markup out, for one-line summaries. */
export const plain = (s: string) => s.replace(/\[([^\]]*)\]\([^)]*\)/g, "$1").replace(/[*_`#>]+/g, "").replace(/\s+/g, " ").trim();
type Skills = { proposed: Proposed[]; mine: Entry[]; core: Entry[] };

function AddDialog({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const { dispatch } = useKibo();
  const [tab, setTab] = useState<"manual" | "kibo">("manual");
  // «crea una skill …» is routed by understanding: the owner finishes the sentence, we never send it
  const withKibo = () => { dispatch({ type: "mode", mode: "chat" }); dispatch({ type: "draft", text: "Crea una skill que " }); };
  return (
    <Dialog title="Añadir skill" onClose={onClose} wide>
      <div role="tablist" aria-label="Cómo añadirla" className="tabs">
        {([["manual", "Manual"], ["kibo", "Con Kibo"]] as const).map(([k, l]) => (
          <button key={k} role="tab" id={`tab-${k}`} aria-selected={tab === k} aria-controls="tabpanel" className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{l}</button>
        ))}
      </div>
      <div role="tabpanel" id="tabpanel" aria-labelledby={`tab-${tab}`}>
        {tab === "manual" ? <SkillForm onSaved={onSaved} onCancel={onClose} /> : (
          <>
            <p>Cuéntale a Kibo qué quieres que sepa hacer y él redacta la skill. Se abre un chat nuevo con el principio de la frase: tú la terminas.</p>
            <div className="row">
              <button onClick={onClose}>Cancelar</button>
              <button className="go" onClick={withKibo}>Empezar chat con Kibo</button>
            </div>
          </>
        )}
      </div>
    </Dialog>
  );
}

function Group({ title, items, empty, onView, children }: { title: string; items: Entry[]; empty: string; onView: (e: Entry) => void; children?: (e: any) => React.ReactNode }) {
  return (
    <section aria-label={title}>
      <h2 className="gh">{title}</h2>
      {items.length === 0 && <p className="empty">{empty}</p>}
      {items.map((e) => (
        <article key={e.name} className="card">
          <h3>{e.title}</h3>
          <p className="clamp">{plain(e.summary)}</p>
          {children ? children(e) : <div className="row"><button onClick={() => onView(e)}>Ver</button></div>}
        </article>
      ))}
    </section>
  );
}

export default function SkillsView() {
  const { dispatch } = useKibo();
  const [s, setS] = useState<Skills | null>(null);
  const [adding, setAdding] = useState(false);
  const [viewing, setViewing] = useState<(Entry & { draft?: Draft }) | null>(null);
  const [error, setError] = useState("");
  const load = () => api<Skills>("/api/skills").then(setS).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);
  const run = async (fn: () => Promise<unknown>) => {
    setError("");
    try { await fn(); await load(); } catch (e) { setError(e instanceof Error ? e.message : "Algo falló"); }
  };
  const decide = (p: Proposed, decision: "install" | "discard") => run(async () => {
    await api("/api/skills/candidates/decide", { method: "POST", body: JSON.stringify({ file: p.file, name: p.name, decision }) });
    await loadProposals(dispatch);
  });
  const install = (p: Proposed) => decide(p, "install");
  const discard = (p: Proposed) => decide(p, "discard");
  return (
    <section className="lib" aria-labelledby="lib-t">
      <div className="head"><h1 id="lib-t">Skills</h1><button className="go" onClick={() => setAdding(true)}>Añadir skill</button></div>
      {error && <p className="err" role="alert">{error}</p>}
      {adding && <AddDialog onClose={() => setAdding(false)} onSaved={() => { setAdding(false); load(); }} />}
      {viewing && (
        <Dialog title={viewing.title} onClose={() => setViewing(null)} wide>
          <div className="md"><Md text={viewing.summary} /></div>
          {viewing.draft && (
            <dl className="ro">
              <dt>Cuándo se activa</dt><dd>{viewing.draft.trigger}</dd>
              <dt>Frases</dt><dd>{viewing.keywords.join(", ")}</dd>
              <dt>Herramientas</dt><dd>{viewing.draft.tools.join(", ")}</dd>
              <dt>Pasos</dt><dd><ol>{viewing.draft.steps.map((x, i) => <li key={i}>{x}</li>)}</ol></dd>
              <dt>Qué entrega</dt><dd>{viewing.draft.output}</dd>
              <dt>Límites</dt><dd>{viewing.draft.never.join("; ")}</dd>
            </dl>
          )}
          <div className="row"><button onClick={() => setViewing(null)}>Cerrar</button></div>
        </Dialog>
      )}
      {s && (
        <>
          <Group title="Propuestas por Kibo" items={s.proposed} empty="Kibo no ha propuesto skills nuevas." onView={setViewing}>
            {(p: Proposed) => (
              <div className="row">
                <button className="go" onClick={() => install(p)}>Instalar</button>
                <button onClick={() => setViewing(p)}>Ver</button>
                <button onClick={() => discard(p)}>Descartar</button>
              </div>
            )}
          </Group>
          <Group title="Tuyas" items={s.mine} empty="Aún no tienes skills propias. Añade una con «Añadir skill»." onView={setViewing} />
          <Group title="De Kibo" items={s.core} empty="No hay skills de Kibo instaladas." onView={setViewing} />
        </>
      )}
    </section>
  );
}
