import { useEffect, useState } from "react";
import { api } from "./api";
import { Icon } from "./icons";
import { saveSettings, useKibo } from "./store";

type Model = { key: string; label: string; folder_only?: boolean };

/** Who answers, picked where you write. */
export default function ModelPicker() {
  const { state, dispatch } = useKibo();
  const [all, setAll] = useState<Model[]>([]);
  const cfg = state.settings;
  useEffect(() => { api<Model[]>("/api/models").then((m) => setAll(Array.isArray(m) ? m : [])).catch(() => {}); }, []);
  const models = all.filter((m) => !m.folder_only || state.mode === "core");
  return (
    <span className="pick">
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
