import { useEffect, useState } from "react";
import { api } from "./api";
import Dialog from "./Dialog";
import { postMessage, useKibo, type Chat } from "./store";
import "./library.css";
import "./settings.css";

type Step = { title: string; guide: string; who: string; mine: boolean; status: string };
type Plan = { file: string; goal: string; next: number | null; steps: Step[] };

const STATE: Record<string, string> = { done: "hecho", rejected: "saltado", failed: "falló", manual: "briefing preparado para pegar a mano", owner: "te toca a ti" };

/** Plans as checklists: done steps crossed out, and the next one is continued or skipped from here (owner, 2026-12-06). */
export default function PlansView() {
  const { dispatch } = useKibo();
  const [list, setList] = useState<Plan[] | null>(null);
  const [error, setError] = useState("");
  const [discarding, setDiscarding] = useState<Plan | null>(null);
  const load = () => api<Plan[]>("/api/plans").then(setList).catch((e) => { setList([]); setError(e.message); });
  useEffect(() => { load(); }, []);
  const run = async (fn: () => Promise<unknown>) => {
    setError("");
    try { await fn(); await load(); } catch (e) { setError(e instanceof Error ? e.message : "Algo falló"); }
  };
  // «Hacer este paso»: a chat named after the plan runs that step (the click is the yes); later steps still ask there
  const doStep = async (p: Plan) => {
    setError("");
    try {
      dispatch({ type: "mode", mode: "chat" });
      const c = await api<Chat>("/api/chats", { method: "POST", body: JSON.stringify({ mode: "chat" }) });
      const named = await api<Chat>(`/api/chats/${c.id}`, { method: "PATCH", body: JSON.stringify({ title: `Plan: ${p.goal}`.slice(0, 80) }) }).catch(() => c);
      dispatch({ type: "chat", chat: named });
      await postMessage(dispatch, c.id, `/plan ${p.file}`);
    } catch (e) { setError(e instanceof Error ? e.message : "Algo falló"); }
  };
  const step = (p: Plan, index: number, decision: "skip" | "done") =>
    run(() => api("/api/plans/step", { method: "POST", body: JSON.stringify({ file: p.file, index, decision }) }));
  const discard = (p: Plan) => { setDiscarding(null); run(() => api("/api/plans/discard", { method: "POST", body: JSON.stringify({ file: p.file }) })); };
  return (
    <section className="lib" aria-labelledby="lib-t">
      <h1 id="lib-t">Planes</h1>
      {error && <p className="err" role="alert">{error}</p>}
      {list?.length === 0 && <p className="empty">No hay planes pendientes. Un plan es un objetivo dividido en pasos que Kibo hace contigo, uno a uno y con tu sí: pídeselo en el chat («planifica …» o «hazme un plan para …») y aparecerá aquí hasta que lo termines.</p>}
      {discarding && (
        <Dialog title="¿Descartar el plan?" onClose={() => setDiscarding(null)}>
          <p>Los pasos que faltan quedan como no hechos y el plan sale de esta lista. Lo hecho se queda.</p>
          <div className="row"><button onClick={() => setDiscarding(null)}>Cancelar</button><button className="danger" onClick={() => discard(discarding)}>Descartar</button></div>
        </Dialog>
      )}
      {list?.map((p) => (
        <article key={p.file} className="card plan">
          <h2>{p.goal}</h2>
          <p className="meta">{p.steps.filter((s) => s.status === "done").length} de {p.steps.length} pasos hechos</p>
          <ol className="psteps">
            {p.steps.map((s, i) => (
              <li key={i} className={`ps-${s.status}${i === p.next ? " next" : ""}`}>
                <span className="pt">{s.title}</span> <span className="hint">· {s.who}{STATE[s.status] ? ` · ${STATE[s.status]}` : ""}</span>
                {i === p.next && (
                  <>
                    <p className="guide">{s.guide}</p>
                    <div className="row">
                      {s.mine
                        ? <button className="go" onClick={() => step(p, i, "done")}>Ya lo he hecho</button>
                        : <button className="go" onClick={() => doStep(p)}>{s.who.startsWith("Kibo") ? "Hacer este paso" : `Pasárselo a ${s.who}`}</button>}
                      <button onClick={() => step(p, i, "skip")}>Saltar</button>
                    </div>
                  </>
                )}
              </li>
            ))}
          </ol>
          <div className="row"><button className="danger" onClick={() => setDiscarding(p)}>Descartar plan</button></div>
        </article>
      ))}
    </section>
  );
}
