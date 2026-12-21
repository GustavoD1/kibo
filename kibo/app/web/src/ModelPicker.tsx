import { useEffect, useState } from "react";
import { api } from "./api";
import { Icon } from "./icons";
import { saveSettings, useKibo } from "./store";

type Model = { key: string; label: string; folder_only?: boolean };

/** Who answers, picked where you write; beside it, what is loaded and the memory left. */
export default function ModelPicker() {
  const { state, dispatch } = useKibo();
  const [all, setAll] = useState<Model[]>([]);
  const cfg = state.settings;
  useEffect(() => { api<Model[]>("/api/models").then((m) => setAll(Array.isArray(m) ? m : [])).catch(() => {}); }, []);
  const models = all.filter((m) => !m.folder_only || state.mode === "core");
  const { loaded, free_gb } = state.status ?? { loaded: null, free_gb: null };
  // server.json is unvalidated: the model may be missing or not a string
  const name = loaded?.label ?? (typeof loaded?.model === "string" && loaded.model ? loaded.model.split("/").pop() : undefined);
  return (
    <span className="pick">
      {free_gb !== null && <span className="free">{name ? `${name} cargado, ` : ""}{free_gb.toFixed(1).replace(".", ",")} GB libres</span>}
      <label>
        <span className="sr">Modelo</span>
        <select value={models.some((m) => m.key === cfg?.model) ? cfg!.model : "auto"} onChange={(e) => saveSettings(dispatch, cfg, { model: e.target.value })}>
          {models.map((m) => <option key={m.key} value={m.key}>{m.key === "auto" ? "Elige Kibo" : m.label}</option>)}
        </select>
        <Icon name="chev" />
      </label>
    </span>
  );
}
