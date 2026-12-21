import { useEffect, useState } from "react";
import { api } from "./api";
import Dialog from "./Dialog";
import { formatSize, loadChats, loadSettings, saveSettings, useKibo, type Settings } from "./store";
import { getAppearance, setAppearance, type Appearance } from "./theme";
import { inApp, installUpdate, type Version } from "./update";
import "./settings.css";

type Chats = { id: string }[];
const MODES = ["chat", "core"] as const;
const LOOKS: [Appearance, string][] = [["auto", "Automático"], ["light", "Claro"], ["dark", "Oscuro"]];
const msg = (e: unknown) => (e instanceof Error ? e.message : "Algo ha fallado");

function Switch({ label, hint, on, onChange }: { label: string; hint?: string; on: boolean; onChange: (v: boolean) => void }) {
  return (
    <div className="srow">
      <div>
        <div>{label}</div>
        {hint && <p className="hint">{hint}</p>}
      </div>
      <button role="switch" aria-checked={on} aria-label={label} className="sw" onClick={() => onChange(!on)}><span /></button>
    </div>
  );
}

export default function SettingsView() {
  const { state, dispatch } = useKibo();
  const cfg = state.settings;
  const [look, setLook] = useState(getAppearance());
  const [err, setErr] = useState("");
  const [ver, setVer] = useState<Version | null>(null);
  const [verMsg, setVerMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [confirm, setConfirm] = useState<"install" | "wipe" | null>(null);
  const [toDelete, setToDelete] = useState<Chats>([]);
  const [wipeMsg, setWipeMsg] = useState("");

  const refreshUsage = () => api<{ bytes: number }>("/api/chats-usage").then((u) => dispatch({ type: "usage", bytes: u.bytes })).catch(() => {});
  useEffect(() => {
    loadSettings(dispatch).catch(() => {});
    refreshUsage();
    // /api/version asks GitHub: only when the owner presses the button
    api<{ version: string; dev: boolean }>("/api/status").then((s) => setVer({ installed: s.version, latest: null, newer: false, dev: s.dev, error: null })).catch((e) => setVerMsg(msg(e)));
  }, []);

  const flip = async (patch: Partial<Settings>) => setErr(await saveSettings(dispatch, cfg, patch));
  const check = () => api<Version>("/api/version").then((v) => { setVer(v); setVerMsg(v.error ?? (v.newer ? "" : "Tienes la última versión.")); }).catch((e) => setVerMsg(msg(e)));
  const install = async () => {
    setConfirm(null); setBusy(true); setVerMsg("Instalando…");
    try {
      const r = await installUpdate(ver!.latest!, (f) => setVerMsg(`Descargando… ${Math.round(f * 100)} %`));
      setVerMsg(r.message || (r.ok ? (inApp() ? "Reiniciando…" : "Instalado.") : "No se pudo instalar.")); setDone(r.ok);
    } catch (e) { setVerMsg(msg(e)); } finally { setBusy(false); }
  };
  const askWipe = async () => {
    setWipeMsg("");
    try {
      const lists = await Promise.all(MODES.flatMap((m) => [0, 1].map((a) => api<Chats>(`/api/chats?mode=${m}&archived=${a}`))));
      const all = lists.flat();
      if (!all.length) return setWipeMsg("No hay chats que borrar.");
      setToDelete(all); setConfirm("wipe");
    } catch (e) { setWipeMsg(msg(e)); }
  };
  const wipe = async () => {
    setConfirm(null); setBusy(true);
    const res = await Promise.allSettled(toDelete.map((c) => api(`/api/chats/${c.id}`, { method: "DELETE" })));
    const failed = res.filter((r) => r.status === "rejected").length;
    setWipeMsg(failed ? `No he podido borrar ${failed} ${failed === 1 ? "chat" : "chats"}.` : "Chats borrados.");
    dispatch({ type: "clear_chat" });
    await Promise.all([...MODES.map((m) => loadChats(dispatch, m).catch(() => {})), refreshUsage()]);
    setBusy(false);
  };

  return (
    <main className="lib settings">
      <h1>Ajustes</h1>
      {err && <p className="err" role="alert">{err}</p>}

      <section className="card">
        <h2 id="look">Apariencia</h2>
        <div role="radiogroup" aria-labelledby="look" className="seg">
          {LOOKS.map(([k, l]) => (
            <button key={k} role="radio" aria-checked={look === k} className={look === k ? "on" : ""} onClick={() => { setAppearance(k); setLook(k); }}>{l}</button>
          ))}
        </div>
      </section>

      <section className="card">
        <h2>Respuestas</h2>
        <Switch label="Buscar en internet cuando haga falta" hint="Kibo sigue decidiendo solo cuándo una pregunta lo necesita. Vale desde el siguiente mensaje."
          on={cfg?.web ?? false} onChange={(web) => flip({ web })} />
        <Switch label="Leer en voz alta" on={cfg?.speak ?? false} onChange={(speak) => flip({ speak })} />
        <Switch label="Mostrar cómo decido" on={cfg?.details ?? false} onChange={(details) => flip({ details })} />
      </section>

      <section className="card">
        <h2>Versión de Kibo</h2>
        <p>{ver ? `Instalada: ${ver.installed}` : "Cargando…"}</p>
        <div className="row2">
          <button disabled={busy || !ver} onClick={check}>Buscar actualizaciones</button>
          {ver?.newer && !done && <><span>Hay una versión nueva: {ver.latest}</span>{!ver.dev && <button className="go" disabled={busy} onClick={() => setConfirm("install")}>Instalar</button>}</>}
        </div>
        {ver?.dev && <p className="hint">Copia de desarrollo: se actualiza con git.</p>}
        {done && !inApp() && <p role="status">Reinicia Kibo para usar la nueva versión.</p>}
        {verMsg && <p role="status" className={ver?.error ? "err" : ""}>{verMsg}</p>}
      </section>

      <section className="card">
        <h2>Chats</h2>
        <p>Ocupan {formatSize(state.usageBytes)}.</p>
        <button className="danger" disabled={busy} onClick={askWipe}>Borrar todos</button>
        {wipeMsg && <p role="status" className={wipeMsg.startsWith("No he") ? "err" : ""}>{wipeMsg}</p>}
      </section>

      {confirm === "install" && (
        <Dialog title="Instalar actualización" onClose={() => setConfirm(null)}>
          <p>{inApp() ? `Se instalará Kibo ${ver?.latest} y la app se reiniciará.` : `Se instalará Kibo ${ver?.latest}. Al terminar, reinicia Kibo.`}</p>
          <div className="row"><button onClick={() => setConfirm(null)}>Cancelar</button><button className="go" onClick={install}>Instalar</button></div>
        </Dialog>
      )}
      {confirm === "wipe" && (
        <Dialog title="Borrar todos los chats" onClose={() => setConfirm(null)}>
          <p>{toDelete.length === 1 ? "Se borrará tu chat. No se puede deshacer." : `Se borrarán tus ${toDelete.length} chats. No se puede deshacer.`}</p>
          <div className="row"><button onClick={() => setConfirm(null)}>Cancelar</button><button className="danger" onClick={wipe}>Borrar todos</button></div>
        </Dialog>
      )}
    </main>
  );
}
