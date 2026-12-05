import { useEffect, useState } from "react";
import { api } from "./api";

type Tool = { name: string; desc: string };
const lines = (s: string) => s.split("\n").map((x) => x.trim()).filter(Boolean);

/** Manual skill form: the server's `validate` errors come back as a 400 and show inline. */
export default function SkillForm({ onSaved, onCancel }: { onSaved: () => void; onCancel: () => void }) {
  const [v, setV] = useState({ name: "", title: "", summary: "", trigger: "", keywords: "", inputs: "", steps: "", output: "", never: "", weight: "routine" });
  const [tools, setTools] = useState<Tool[]>([]);
  const [picked, setPicked] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { api<Tool[]>("/api/tools").then(setTools).catch(() => {}); }, []);
  const set = (k: keyof typeof v) => (e: { target: { value: string } }) => setV((o) => ({ ...o, [k]: e.target.value }));
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true); setError("");
    const body = { ...v, keywords: lines(v.keywords), inputs: lines(v.inputs), steps: lines(v.steps), never: lines(v.never), tools: picked };
    try { await api("/api/skills", { method: "POST", body: JSON.stringify(body) }); onSaved(); }
    catch (err) { setError(err instanceof Error ? err.message : "Algo falló"); setBusy(false); }
  };
  const field = (k: keyof typeof v, label: string, area = false, hint = "") => (
    <label>{label}{hint && <span className="hint"> ({hint})</span>}
      {area ? <textarea rows={3} value={v[k]} onChange={set(k)} /> : <input value={v[k]} onChange={set(k)} />}
    </label>
  );
  return (
    <form className="skillform" onSubmit={save}>
      {field("name", "Nombre", false, "kebab-case, p. ej. preparar-examen")}
      {field("title", "Título")}
      {field("summary", "Resumen", true)}
      {field("trigger", "Cuándo se activa")}
      {field("keywords", "Frases de activación", true, "una por línea")}
      <fieldset><legend>Herramientas</legend>
        {tools.map((t) => (
          <label key={t.name} className="chk">
            <input type="checkbox" checked={picked.includes(t.name)} onChange={(e) => setPicked((p) => e.target.checked ? [...p, t.name] : p.filter((x) => x !== t.name))} />
            <span>{t.name} <span className="hint">{t.desc}</span></span>
          </label>
        ))}
      </fieldset>
      <label>Peso
        <select value={v.weight} onChange={set("weight")}><option value="routine">Rutina</option><option value="complex">Compleja</option></select>
      </label>
      {field("inputs", "Qué necesita", true, "una por línea")}
      {field("steps", "Pasos", true, "uno por línea")}
      {field("output", "Qué entrega")}
      {field("never", "Límites", true, "uno por línea")}
      {error && <p className="err" role="alert">{error}</p>}
      <div className="row">
        <button type="button" onClick={onCancel}>Cancelar</button>
        <button type="submit" className="go" disabled={busy}>Guardar</button>
      </div>
    </form>
  );
}
