import { useState } from "react";
import { api } from "./api";
import Dialog from "./Dialog";
import type { Chat } from "./store";

/** Modal asking for a folder path. A bad folder shows the server's 400 detail here. */
export default function FolderDialog({ onCreated, onClose }: { onCreated: (c: Chat) => void; onClose: () => void }) {
  const [folder, setFolder] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy || !folder.trim()) return;
    setBusy(true); setError("");
    try { onCreated(await api<Chat>("/api/chats", { method: "POST", body: JSON.stringify({ mode: "core", folder: folder.trim() }) })); }
    catch (err) { setError(err instanceof Error ? err.message : "Algo falló"); setBusy(false); }
  };
  return (
    <Dialog title="Nueva sesión en carpeta" onClose={onClose}>
        <form onSubmit={submit}>
          <label>Ruta de la carpeta
            <input value={folder} onChange={(e) => setFolder(e.target.value)} placeholder="/Users/tu-nombre/proyecto" />
          </label>
          {error && <p className="err" role="alert">{error}</p>}
          <div className="row">
            <button type="button" onClick={onClose}>Cancelar</button>
            <button type="submit" className="go" disabled={busy || !folder.trim()}>Crear sesión</button>
          </div>
        </form>
    </Dialog>
  );
}
