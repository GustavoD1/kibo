import { useEffect, useState } from "react";
import { api } from "./api";
import { inApp, installUpdate, type Version } from "./update";

const EVERY = 6 * 60 * 60 * 1000; // the app may stay open for days

/** "Hay una versión nueva": checks GitHub at start and every 6 h (never in a development copy; offline is silent). */
export default function UpdateBanner() {
  const [latest, setLatest] = useState<string | null>(null);
  const [hidden, setHidden] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [done, setDone] = useState(false);
  useEffect(() => {
    const check = () => api<Version>("/api/version").then((v) => setLatest(v.newer ? v.latest : null)).catch(() => {});
    check();
    const id = setInterval(check, EVERY);
    return () => clearInterval(id);
  }, []);
  if (!latest || hidden === latest) return null;

  const go = async () => {
    setBusy(true); setMsg(inApp() ? "Descargando…" : "Instalando…");
    try {
      const r = await installUpdate(latest, (f) => setMsg(`Descargando… ${Math.round(f * 100)} %`));
      setMsg(r.ok ? (inApp() ? "Reiniciando…" : "Listo. Cierra Kibo y vuelve a abrirlo para usar la nueva versión.") : r.message || "No se pudo actualizar.");
      setDone(r.ok);
      setBusy(r.ok && inApp());
    } catch (e) {
      setMsg(`No se pudo actualizar: ${e instanceof Error ? e.message : e}`); setBusy(false);
    }
  };
  return (
    <div className="banner update" role="status">
      <span>{msg || `Hay una versión nueva de Kibo: ${latest}.`}</span>
      {!done && <button className="go" disabled={busy} onClick={go}>Actualizar</button>}
      {!busy && <button onClick={() => setHidden(latest)}>{done ? "Cerrar" : "Ahora no"}</button>}
    </div>
  );
}
