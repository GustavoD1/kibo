import { useEffect, useState } from "react";
import { api } from "./api";
import { loadProposals, useKibo } from "./store";
import "./library.css";

type Proposal = { file: string; title: string; kind: string; created: string };

export default function ProposalsView() {
  const { dispatch } = useKibo();
  const [list, setList] = useState<Proposal[] | null>(null);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  useEffect(() => { loadProposals<Proposal>(dispatch).then(setList).catch((e) => { setList([]); setError(e.message); }); }, []);
  const decide = async (file: string, decision: "approve" | "reject") => {
    setError("");
    try {
      await api("/api/proposals/decide", { method: "POST", body: JSON.stringify({ file, decision, note: notes[file] ?? "" }) });
      setList(await loadProposals<Proposal>(dispatch));
    } catch (e) { setError(e instanceof Error ? e.message : "Algo falló"); }
  };
  return (
    <section className="lib" aria-labelledby="lib-t">
      <h1 id="lib-t">Propuestas</h1>
      {error && <p className="err" role="alert">{error}</p>}
      {list?.length === 0 && <p className="empty">No hay propuestas pendientes.</p>}
      {list?.map((p) => (
        <article key={p.file} className="card">
          <h2>{p.title}</h2>
          <p className="meta">{[p.kind, p.created].filter(Boolean).join(" · ")}</p>
          <label>Nota (opcional)
            <input value={notes[p.file] ?? ""} onChange={(e) => setNotes((n) => ({ ...n, [p.file]: e.target.value }))} />
          </label>
          <div className="row">
            <button className="go" onClick={() => decide(p.file, "approve")}>Aprobar</button>
            <button onClick={() => decide(p.file, "reject")}>Rechazar</button>
          </div>
        </article>
      ))}
    </section>
  );
}
