import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import Dialog from "./Dialog";
import Md from "./Markdown";
import SkillForm, { type Draft } from "./SkillForm";
import { loadProposals, useKibo } from "./store";
import "./library.css";
import "./settings.css";

type Used = { count: number; last: string };
type Entry = { name: string; title: string; summary: string; instructions: string; web: boolean; write: boolean; active?: boolean; created?: string; used?: Used };
type Proposed = Entry & { file: string; why?: string };
type Skills = { proposed: Proposed[]; mine: Entry[]; core: Entry[] };

/** Markdown markup out, for one-line summaries. */
export const plain = (s: string) => s.replace(/\[([^\]]*)\]\([^)]*\)/g, "$1").replace(/[*_`#>]+/g, "").replace(/\s+/g, " ").trim();

/** Whole days from a YYYY-MM-DD date to today, in local time. */
export const daysSince = (day: string, now = new Date()) =>
  Math.round((new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime() - new Date(`${day}T00:00`).getTime()) / 864e5);

export function usedText(u: Used | undefined, now = new Date()) {
  if (!u?.count) return "Sin usar todavía";
  const d = daysSince(u.last, now);
  return `Usada ${u.count} ${u.count === 1 ? "vez" : "veces"} · última ${d <= 0 ? "hoy" : d === 1 ? "ayer" : `hace ${d} días`}`;
}

/** An active skill older than a month that nobody used in a month: Kibo suggests switching it off. */
export const stale = (e: Entry, now = new Date()) =>
  !!e.active && !!e.created && daysSince(e.created, now) >= 30 && (!e.used?.count || daysSince(e.used.last, now) >= 30);

const asDraft = (e: Entry): Draft => ({ name: e.name, description: e.summary, instructions: e.instructions, web: e.web, write: e.write });

function Card({ d }: { d: Draft }) {
  return (
    <div className="preview">
      <h3>{d.name.replace(/-/g, " ").replace(/^./, (c) => c.toUpperCase())} <span className="hint">/{d.name}</span></h3>
      <p className="dim">{d.description}</p>
      <div className="md"><Md text={d.instructions} /></div>
      {(d.web || d.write) && <p className="hint">{[d.web && "🌐 Puede buscar en internet", d.write && "✎ Puede escribir en tus notas"].filter(Boolean).join(" · ")}</p>}
    </div>
  );
}

/** One sentence → Kibo drafts it → the card with Guardar / Cambiar. «Escribirla yo» is the empty form. */
function NewDialog({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const [step, setStep] = useState<"ask" | "drafting" | "card" | "form">("ask");
  const [text, setText] = useState("");
  const [draft, setDraft] = useState<Draft | undefined>();
  const [error, setError] = useState("");
  const write = async () => {
    setError(""); setStep("drafting");
    try { setDraft(await api<Draft>("/api/skills/draft", { method: "POST", body: JSON.stringify({ text }) })); setStep("card"); }
    catch (e) { setError(e instanceof Error ? e.message : "Algo falló"); setStep("ask"); }
  };
  const save = async () => {
    setError("");
    try { await api("/api/skills", { method: "POST", body: JSON.stringify(draft) }); onSaved(); }
    catch (e) { setError(e instanceof Error ? e.message : "Algo falló"); }
  };
  return (
    <Dialog title="Nueva skill" onClose={onClose} wide>
      {step === "form" ? <SkillForm initial={draft} onSaved={onSaved} onCancel={onClose} /> : step === "card" && draft ? (
        <>
          <Card d={draft} />
          {error && <p className="err" role="alert">{error}</p>}
          <div className="row">
            <button onClick={onClose}>Cancelar</button>
            <button onClick={() => setStep("form")}>Cambiar</button>
            <button className="go" onClick={save}>Guardar</button>
          </div>
        </>
      ) : (
        <form onSubmit={(e) => { e.preventDefault(); if (text.trim() && step === "ask") write(); }}>
          <label>¿Qué quieres que sepa hacer Kibo?
            <textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} disabled={step === "drafting"} autoFocus
              placeholder="Cuando te pida el escudo del Sevilla, mándame el enlace de la imagen." />
          </label>
          {step === "drafting" ? <p className="hint" aria-live="polite">Kibo la está redactando…</p>
            : <p className="hint">Kibo la redacta con su modelo local y te la enseña antes de guardarla.</p>}
          {error && <p className="err" role="alert">{error}</p>}
          <div className="row">
            <button type="button" className="lnk" onClick={() => setStep("form")}>Escribirla yo</button>
            <button type="button" onClick={onClose}>Cancelar</button>
            <button type="submit" className="go" disabled={!text.trim() || step === "drafting"}>Redactar</button>
          </div>
        </form>
      )}
    </Dialog>
  );
}

function Group({ title, items, empty, heading = true, children }: { title: string; items: Entry[]; empty: string; heading?: boolean; children: (e: any) => React.ReactNode }) {
  return (
    <section aria-label={title}>
      {heading && <h2 className="gh">{title}</h2>}
      {items.length === 0 && <p className="empty">{empty}</p>}
      {items.map((e) => (
        <article key={e.name} className={`card${e.active === false ? " off" : ""}`}>
          <h3>{e.title} <span className="hint">/{e.name}</span></h3>
          <p className="clamp">{plain(e.summary)}</p>
          {children(e)}
        </article>
      ))}
    </section>
  );
}

export default function SkillsView() {
  const { dispatch } = useKibo();
  const [s, setS] = useState<Skills | null>(null);
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState<{ title: string; initial: Draft; edit?: string; note?: string } | null>(null);
  const [viewing, setViewing] = useState<Entry | null>(null);
  const [deleting, setDeleting] = useState<Entry | null>(null);
  const [error, setError] = useState("");
  const file = useRef<HTMLInputElement>(null);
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
  // «Probar»: a new chat with «/name » already typed; the owner finishes the request
  const tryIt = (e: Entry) => { dispatch({ type: "mode", mode: "chat" }); dispatch({ type: "draft", text: `/${e.name} ` }); };
  const importFile = async (f: File | undefined) => {
    if (file.current) file.current.value = "";
    if (!f) return;
    setError("");
    try {
      const initial = await api<Draft>("/api/skills/parse", { method: "POST", body: JSON.stringify({ text: await f.text(), filename: f.name }) });
      setForm({ title: `Importar «${f.name}»`, initial, note: "Revísala antes de guardarla: Kibo seguirá estas instrucciones." });
    } catch (e) { setError(e instanceof Error ? e.message : "Algo falló"); }
  };
  const saved = () => { setAdding(false); setForm(null); load(); };
  return (
    <section className="lib" aria-labelledby="lib-t">
      <div className="head">
        <h1 id="lib-t">Skills</h1>
        <div className="row">
          <button onClick={() => file.current?.click()}>Importar</button>
          <input ref={file} type="file" accept=".md,.markdown,.txt,text/markdown,text/plain" hidden aria-label="Archivo de skill" onChange={(e) => importFile(e.target.files?.[0])} />
          <button className="go" onClick={() => setAdding(true)}>Nueva skill</button>
        </div>
      </div>
      {error && <p className="err" role="alert">{error}</p>}
      {adding && <NewDialog onClose={() => setAdding(false)} onSaved={saved} />}
      {form && (
        <Dialog title={form.title} onClose={() => setForm(null)} wide>
          {form.note && <p className="hint">{form.note}</p>}
          <SkillForm initial={form.initial} edit={form.edit} onSaved={saved} onCancel={() => setForm(null)} />
        </Dialog>
      )}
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
          {s.proposed.length > 0 && (
            <Group title="Kibo te propone" items={s.proposed} empty="">
              {(p: Proposed) => (
                <>
                  {p.why && <p className="why"><b>Por qué:</b> {plain(p.why)}</p>}
                  <div className="row">
                    <button className="go" onClick={() => decide(p, "install")}>Instalar</button>
                    <button onClick={() => setViewing(p)}>Ver</button>
                    <button onClick={() => decide(p, "discard")}>Descartar</button>
                  </div>
                </>
              )}
            </Group>
          )}
          <Group title="Tuyas" items={s.mine} empty="Aún no tienes skills propias. Crea una con «Nueva skill».">
            {(e: Entry) => (
              <>
                <p className="meta">{usedText(e.used)}</p>
                {stale(e) && <p className="meta">Hace más de un mes que no la usas: puedes desactivarla.</p>}
                <div className="row">
                  <button role="switch" aria-checked={!!e.active} aria-label={`Activa: ${e.title}`} className="sw" onClick={() => toggle(e)}><span /></button>
                  <span className="hint">{e.active ? "Activa" : "Desactivada"}</span>
                  <button onClick={() => tryIt(e)} disabled={!e.active} title={e.active ? undefined : "Actívala para probarla"}>Probar</button>
                  <button onClick={() => setForm({ title: `Editar «${e.title}»`, initial: asDraft(e), edit: e.name })}>Editar</button>
                  <button className="danger" onClick={() => setDeleting(e)}>Borrar</button>
                </div>
              </>
            )}
          </Group>
          <details className="core">
            <summary className="gh">De Kibo ({s.core.length})</summary>
            <Group title="De Kibo" heading={false} items={s.core} empty="No hay skills de Kibo instaladas.">
              {(e: Entry) => <div className="row"><button onClick={() => setViewing(e)}>Ver</button></div>}
            </Group>
          </details>
        </>
      )}
    </section>
  );
}
