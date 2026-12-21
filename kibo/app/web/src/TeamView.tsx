import { useEffect, useState, type ReactNode } from "react";
import { api } from "./api";
import { Emblem } from "./Mark";
import { dropQuestion, saveSettings, useKibo } from "./store";

export type LocalModel = { key: string; role: string; label: string; gb: number; downloaded: boolean; fits: boolean; missing_gb: number; loaded: boolean; note: string; desc: string };
export type External = { key: string; label: string; automatic: boolean; available: boolean; plan: string; calls_today: number; tokens_today: number };
export type Team = {
  free_gb: number; models: LocalModel[]; apple: { available: boolean }; external: External[];
  worker: { key: string; label: string; available: boolean; reason: string; model: string | null };
};

const num = (n: number) => n.toFixed(1).replace(".0", "").replace(".", ",");
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
export const loadTeam = () => api<Team>("/api/team").then((t) => (Array.isArray(t?.models) ? t : null));

/** What stops a local model from answering right now, in words; "" when nothing does. */
export const missing = (m: LocalModel) => (!m.downloaded ? "Sin descargar" : !m.fits ? `Faltan ${num(m.missing_gb)}\u00a0GB` : "");
/** The everyday model answers even when memory is short, only slower. */
const answers = (m: LocalModel) => !missing(m) || (m.downloaded && m.role === "diario");

/** The same for OpenCode, which also needs its model to fit. */
const workerMissing = (t: Team) => {
  const m = t.models.find((x) => x.label === t.worker.model);
  return t.worker.available ? (m ? missing(m) : "") : t.worker.reason;
};

/** «Ahora pueden trabajar X, Y y Z. Le falta memoria a W (1,3 GB).» */
export function teamSentence(t: Team): string {
  const ready = [...t.models.filter(answers).map((m) => m.label), ...(t.apple.available ? ["Apple Intelligence"] : []),
    ...t.external.filter((e) => e.automatic && e.available).map((e) => e.label), ...(workerMissing(t) ? [] : [t.worker.label])];
  const short = t.models.filter((m) => m.downloaded && !answers(m)).map((m) => `${m.label} (${num(m.missing_gb)}\u00a0GB)`);
  const list = (xs: string[]) => new Intl.ListFormat("es", { type: "conjunction" }).format(xs);
  return [ready.length ? `Ahora ${ready.length > 1 ? "pueden" : "puede"} trabajar ${list(ready)}.` : "Ahora mismo no hay ninguna IA disponible.", ...(short.length ? [`${short.length > 1 ? "Les" : "Le"} falta memoria a ${list(short)}.`] : [])].join(" ");
}

function Row({ who, name, state, pick, verb = "Preguntar", children }: { who: string; name: string; state: string; pick?: () => void; verb?: string; children: ReactNode }) {
  return (
    <li>
      <Emblem who={who} size={40} />
      <h3>{name}</h3>
      <p>{children}</p>
      <span className="state">{state}</span>
      {pick && <div className="acts"><button className="b" aria-label={`${verb} a ${name}`} onClick={pick}>{verb}</button></div>}
    </li>
  );
}

export default function TeamView() {
  const { state, dispatch } = useKibo();
  const [t, setT] = useState<Team | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { loadTeam().then(setT).catch((e) => setError(e instanceof Error ? e.message : "No se pudo cargar")); }, [state.status?.loaded?.model]);
  // picking one sets it as the model and goes to write
  const pick = (model: string, mode: "chat" | "core" = "chat") => async () => {
    const failed = await saveSettings(dispatch, state.settings, { model });
    if (failed) return setError(failed);
    await dropQuestion(state.turn);
    dispatch({ type: "mode", mode });
  };
  const today = (e: External) => (e.calls_today ? `${e.calls_today} ${e.calls_today === 1 ? "consulta" : "consultas"} hoy, ${num(e.tokens_today / 1000)}k tokens` : "Sin consultas hoy");
  return (
    <main className="page">
      <h1>Cuadrilla</h1>
      <p className="lead">Las IAs que Kibo puede poner a trabajar. Él elige según la tarea y la memoria libre; tú puedes mandar a una en concreto.</p>
      {error && <p className="err" role="alert">{error}</p>}
      {t && (
        <>
          <h2>En este Mac</h2>
          <ul className="rows team">
            {t.models.map((m) => (
              <Row key={m.key} who={m.label} name={m.label} state={missing(m) ? missing(m) + (answers(m) ? ": contestará más lento" : "") : m.loaded ? "Cargado" : "Listo"} pick={answers(m) ? pick(m.key) : undefined}>
                {cap(m.desc)}. Ocupa {num(m.gb)} GB.{m.note && ` ${m.note}`}
              </Row>
            ))}
            {t.apple.available && <Row who="apple" name="Apple Intelligence" state="Listo" pick={pick("apple")}>Contesta al momento y sin gastar memoria. Respuestas cortas.</Row>}
            <Row who="opencode" verb="Encargar" name={t.worker.label} state={workerMissing(t) || "Listo"} pick={workerMissing(t) ? undefined : pick(t.worker.key, "core")}>
              Hace cambios en el código de una carpeta. Trabaja sobre una copia, sin internet y sin ver el resto del Mac; nada se escribe hasta que lo apruebas.{t.worker.model && ` Usa ${t.worker.model}.`}
            </Row>
          </ul>
          <h2>Fuera del Mac</h2>
          <ul className="rows team">
            {t.external.map((e) => (
              <Row key={e.key} who={e.automatic ? e.label : "a mano"} name={e.label} state={!e.available ? "No está instalado" : e.automatic ? today(e) : "A mano"} pick={e.automatic && e.available ? pick(e.key) : undefined}>
                {e.automatic ? `Para lo más difícil. Kibo solo le pasa lo que hace falta.${e.plan ? ` Gasta de tu ${e.plan}.` : ""}` : "Kibo te prepara el texto y lo copia; tú lo pegas en su web."}
              </Row>
            ))}
          </ul>
        </>
      )}
    </main>
  );
}
