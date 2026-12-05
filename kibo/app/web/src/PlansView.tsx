import { useEffect, useState } from "react";
import { api } from "./api";
import { postMessage, useKibo, type Chat } from "./store";
import "./library.css";

type Plan = { file: string; goal: string; summary: string };

export default function PlansView() {
  const { dispatch } = useKibo();
  const [list, setList] = useState<Plan[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { api<Plan[]>("/api/plans").then(setList).catch((e) => { setList([]); setError(e.message); }); }, []);
  // /plan resumes the pending plan: the engine asks its own question about it (seguir, cambiar o descartar)
  const open = async () => {
    setError("");
    try {
      dispatch({ type: "mode", mode: "chat" });
      const c = await api<Chat>("/api/chats", { method: "POST", body: JSON.stringify({ mode: "chat" }) });
      dispatch({ type: "chat", chat: c });
      await postMessage(dispatch, c.id, "/plan");
    } catch (e) { setError(e instanceof Error ? e.message : "Algo falló"); }
  };
  return (
    <section className="lib" aria-labelledby="lib-t">
      <h1 id="lib-t">Planes</h1>
      {error && <p className="err" role="alert">{error}</p>}
      {list?.length === 0 && <p className="empty">No hay planes pendientes. Un plan es un objetivo dividido en pasos que Kibo hace contigo, uno a uno y con tu sí: pídeselo en el chat («planifica …» o «hazme un plan para …») y aparecerá aquí hasta que lo termines.</p>}
      {list?.map((p) => (
        <article key={p.file} className="card">
          <h2>{p.goal}</h2>
          <pre className="steps">{p.summary}</pre>
          <div className="row">
            <button className="go" onClick={open}>Seguir</button>
            <button onClick={open}>Cambiar</button>
            <button onClick={open}>Descartar</button>
          </div>
        </article>
      ))}
    </section>
  );
}
