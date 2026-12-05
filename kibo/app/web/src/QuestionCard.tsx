import { useState } from "react";
import { api } from "./api";

type Q = { id: string; text: string; default: string; options: { key: string; label: string }[] | null };

export default function QuestionCard({ q }: { q: Q }) {
  const [text, setText] = useState(q.default ?? "");
  const [sent, setSent] = useState(false);
  const send = (value: string) => {
    setSent(true);
    api("/api/answer", { method: "POST", body: JSON.stringify({ id: q.id, value }) }).catch(() => setSent(false));
  };
  return (
    <div className="qcard" role="group" aria-label="Pregunta de Kibo">
      <p>{q.text}</p>
      {q.options ? (
        <div className="opts">
          {q.options.map((o) => (
            <button key={o.key} disabled={sent} className={o.key === q.default ? "on" : ""} onClick={() => send(o.key)}>{o.label}</button>
          ))}
        </div>
      ) : (
        <form className="opts" onSubmit={(e) => { e.preventDefault(); send(text); }}>
          <input aria-label="Tu respuesta" value={text} onChange={(e) => setText(e.target.value)} disabled={sent} autoFocus />
          <button type="submit" disabled={sent}>Enviar</button>
        </form>
      )}
    </div>
  );
}
