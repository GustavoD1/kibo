import { useEffect, useState } from "react";
import { api } from "./api";
import { Icon } from "./icons";
import { postMessage, saveSettings, useKibo, type Settings } from "./store";

type Model = { key: string; label: string };

export default function TopBar() {
  const { state, dispatch } = useKibo();
  const [undoErr, setUndoErr] = useState("");
  const [undoing, setUndoing] = useState(false);
  const [models, setModels] = useState<Model[]>([]);
  const cfg = state.settings;
  useEffect(() => {
    api<Model[]>("/api/models").then(setModels).catch(() => {});
  }, []);
  const save = (patch: Partial<Settings>) => { saveSettings(dispatch, cfg, patch); };
  const chat = state.mode === "core" && state.view === "chat" ? state.currentChat : null; // folder bar only beside its chat
  const undo = () => {
    if (undoing) return;
    setUndoErr(""); setUndoing(true);
    postMessage(dispatch, chat!.id, "/deshacer").finally(() => setUndoing(false)).catch((e) => setUndoErr(e instanceof Error ? e.message : "No se pudo deshacer"));
  };
  const { loaded, free_gb } = state.status ?? { loaded: null, free_gb: null };
  // server.json is unvalidated: the model may be missing or not a string
  const name = loaded?.label ?? (typeof loaded?.model === "string" && loaded.model ? loaded.model.split("/").pop() : undefined);
  return (
    <header className="top">
      <label className="chip">
        <span className="sr">Modelo</span>
        <select value={cfg?.model ?? "auto"} onChange={(e) => save({ model: e.target.value })}>
          {models.map((m) => <option key={m.key} value={m.key}>{m.label}</option>)}
        </select>
        <Icon name="chev" />
      </label>
      {name && <span className="chip j" title={`${name} cargado`}>● {name}<span className="loaded-w"> cargado</span></span>}
      {free_gb !== null && <span>{free_gb.toFixed(1).replace(".", ",")} GB libres</span>}
      {chat && (
        <span className="corebar">
          <span title={chat.folder ?? undefined}><Icon name="folder" size={14} /> {chat.folder?.split("/").filter(Boolean).pop() ?? "Sin carpeta"}</span>
          <button aria-label="Deshacer último cambio" disabled={state.turn.running || undoing} onClick={undo}><Icon name="undo" size={14} /> Deshacer último cambio</button>
          <button aria-label="Plan" onClick={() => dispatch({ type: "draft", text: "/plan " })}><Icon name="plan" size={14} /> Plan</button>
          {undoErr && <span className="err" role="alert">{undoErr}</span>}
        </span>
      )}
      <div className="sp">
        <button className="speak" aria-label="Leer en voz alta" aria-pressed={cfg?.speak ?? false} onClick={() => saveSettings(dispatch, cfg, { speak: !cfg?.speak }, { chat: state.view === "chat" ? state.currentChat?.id : undefined })}>
          <Icon name="sound" /><span className="speak-t">Leer en voz alta</span>
        </button>
      </div>
    </header>
  );
}
