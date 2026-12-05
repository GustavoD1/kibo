import { useEffect, useState } from "react";
import { api } from "./api";
import Dialog from "./Dialog";
import Md from "./Markdown";
import SkillForm from "./SkillForm";
import { loadProposals, useKibo } from "./store";
import "./library.css";
import "./settings.css";

type Entry = { name: string; title: string; summary: string; instructions: string; web: boolean; write: boolean; active?: boolean };
type Proposed = Entry & { file: string };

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
        <article key={e.name} className={`card${e.active === false ? " off" : ""}`}>
          <h3>{e.title} <span className="hint">/{e.name}</span></h3>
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
  const [viewing, setViewing] = useState<Entry | null>(null);
  const [deleting, setDeleting] = useState<Entry | null>(null);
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
  const toggle = (e: Entry) => run(() => api(`/api/skills/${e.name}`, { method: "PATCH", body: JSON.stringify({ active: !e.active }) }));
  const remove = (e: Entry) => { setDeleting(null); run(() => api(`/api/skills/${e.name}`, { method: "DELETE" })); };
  const install = (p: Proposed) => decide(p, "install");
  const discard = (p: Proposed) => decide(p, "discard");
  return (
    <section className="lib" aria-labelledby="lib-t">
      <div className="head"><h1 id="lib-t">Skills</h1><button className="go" onClick={() => setAdding(true)}>Añadir skill</button></div>
      {error && <p className="err" role="alert">{error}</p>}
      {adding && <AddDialog onClose={() => setAdding(false)} onSaved={() => { setAdding(false); load(); }} />}
      {viewing && (
        <Dialog title={viewing.title} onClose={() => setViewing(null)} wide>
          <p className="dim">{plain(viewing.summary)}</p>
          <div className="md"><Md text={viewing.instructions} /></div>
          {(viewing.web || viewing.write) && <p className="hint">{[viewing.web && "🌐 Puede buscar en internet", viewing.write && "✎ Puede escribir en tus notas"].filter(Boolean).join(" · ")}</p>}
          <p className="hint">Se usa cuando se lo pides así, o escribiendo /{viewing.name}.</p>
          <div className="row"><button onClick={() => setViewing(null)}>Cerrar</button></div>
        </Dialog>
      )}
      {deleting && (
        <Dialog title={`¿Borrar «${deleting.title}»?`} onClose={() => setDeleting(null)}>
          <p>Kibo dejará de usarla y se quita de tus skills. Si solo quieres que no la use por ahora, desactívala.</p>
          <div className="row"><button onClick={() => setDeleting(null)}>Cancelar</button><button className="danger" onClick={() => remove(deleting)}>Borrar</button></div>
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
          <Group title="Tuyas" items={s.mine} empty="Aún no tienes skills propias. Añade una con «Añadir skill»." onView={setViewing}>
            {(e: Entry) => (
              <div className="row">
                <button role="switch" aria-checked={!!e.active} aria-label={`Activa: ${e.title}`} className="sw" onClick={() => toggle(e)}><span /></button>
                <span className="hint">{e.active ? "Activa" : "Desactivada"}</span>
                <button onClick={() => setViewing(e)}>Ver</button>
                <button className="danger" onClick={() => setDeleting(e)}>Borrar</button>
              </div>
            )}
          </Group>
          <Group title="De Kibo" items={s.core} empty="No hay skills de Kibo instaladas." onView={setViewing} />
        </>
      )}
    </section>
  );
}
