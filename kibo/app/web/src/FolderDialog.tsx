import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { api } from "./api";
import type { Chat } from "./store";

/** Modal asking for a folder path. A bad folder shows the server's 400 detail here. */
export default function FolderDialog({ onCreated, onClose }: { onCreated: (c: Chat) => void; onClose: () => void }) {
  const [folder, setFolder] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const back = document.activeElement as HTMLElement | null;
    input.current?.focus();
    return () => back?.focus?.();
  }, []);
  const keys = (e: KeyboardEvent) => {
    if (e.key === "Escape") { e.stopPropagation(); onClose(); return; }
    if (e.key !== "Tab") return;
    const f = [...box.current!.querySelectorAll<HTMLElement>("input, button:not([disabled])")];
    const first = f[0], last = f[f.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  };
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy || !folder.trim()) return;
    setBusy(true); setError("");
    try { onCreated(await api<Chat>("/api/chats", { method: "POST", body: JSON.stringify({ mode: "core", folder: folder.trim() }) })); }
    catch (err) { setError(err instanceof Error ? err.message : "Algo falló"); setBusy(false); }
  };
  return (
    <div className="scrim" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div ref={box} className="dlg" role="dialog" aria-modal="true" aria-labelledby="dlg-t" onKeyDown={keys}>
        <h2 id="dlg-t">Nueva sesión en carpeta</h2>
        <form onSubmit={submit}>
          <label>Ruta de la carpeta
            <input ref={input} value={folder} onChange={(e) => setFolder(e.target.value)} placeholder="/Users/tu-nombre/proyecto" />
          </label>
          {error && <p className="err" role="alert">{error}</p>}
          <div className="row">
            <button type="button" onClick={onClose}>Cancelar</button>
            <button type="submit" className="go" disabled={busy || !folder.trim()}>Crear sesión</button>
          </div>
        </form>
      </div>
    </div>
  );
}
