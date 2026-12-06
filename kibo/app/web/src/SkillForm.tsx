import { useState } from "react";
import { api } from "./api";

export type Draft = { name: string; description: string; instructions: string; web: boolean; write: boolean };

/** A skill is a name, a description and instructions, like a Claude skill (owner, 2026-12-06).
 *  `initial` fills it (Kibo's draft, an imported file, the skill being edited); `edit` names the skill it
 *  rewrites, whose name then stays. The server's `validate` errors come back as a 400 and show inline. */
export default function SkillForm({ onSaved, onCancel, initial, edit }: { onSaved: () => void; onCancel: () => void; initial?: Draft; edit?: string }) {
  const [v, setV] = useState({ name: initial?.name ?? "", description: initial?.description ?? "", instructions: initial?.instructions ?? "" });
  const [web, setWeb] = useState(initial?.web ?? false);
  const [write, setWrite] = useState(initial?.write ?? false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof v) => (e: { target: { value: string } }) => setV((o) => ({ ...o, [k]: e.target.value }));
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true); setError("");
    try {
      await api(edit ? `/api/skills/${edit}` : "/api/skills", { method: edit ? "PUT" : "POST", body: JSON.stringify({ ...v, web, write }) });
      onSaved();
    } catch (err) { setError(err instanceof Error ? err.message : "Algo falló"); setBusy(false); }
  };
  return (
    <form className="skillform" onSubmit={save}>
      <label>Nombre<span className="hint"> {edit ? "(no cambia al editarla)" : "(también la usas escribiendo /nombre)"}</span>
        <input value={v.name} onChange={set("name")} placeholder="escudo-sevilla" disabled={!!edit} />
      </label>
      <label>Descripción<span className="hint"> (qué hace y cuándo usarla: Kibo la elige leyendo esto)</span>
        <textarea rows={2} value={v.description} onChange={set("description")} placeholder="Cuando pida el escudo del Sevilla, le mando el enlace de la imagen." />
      </label>
      <label>Instrucciones<span className="hint"> (qué debe hacer Kibo, como se lo explicarías a alguien)</span>
        <textarea rows={8} value={v.instructions} onChange={set("instructions")} />
      </label>
      <label className="chk"><input type="checkbox" checked={web} onChange={(e) => setWeb(e.target.checked)} /><span>Puede buscar en internet</span></label>
      <label className="chk"><input type="checkbox" checked={write} onChange={(e) => setWrite(e.target.checked)} /><span>Puede escribir en tus notas</span></label>
      {error && <p className="err" role="alert">{error}</p>}
      <div className="row">
        <button type="button" onClick={onCancel}>Cancelar</button>
        <button type="submit" className="go" disabled={busy}>Guardar</button>
      </div>
    </form>
  );
}
