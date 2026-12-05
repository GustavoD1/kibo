import { useEffect, useState } from "react";
import { api } from "./api";
import { Icon } from "./icons";
import { useKibo } from "./store";

type Model = { key: string; label: string };
type Settings = { model: string; speak: boolean; details: boolean; web: boolean };

export default function TopBar() {
  const { state } = useKibo();
  const [models, setModels] = useState<Model[]>([]);
  const [cfg, setCfg] = useState<Settings | null>(null);
  useEffect(() => {
    api<Model[]>("/api/models").then(setModels).catch(() => {});
    api<Settings>("/api/settings").then(setCfg).catch(() => {});
  }, []);
  const save = (patch: Partial<Settings>) => {
    if (!cfg) return;
    setCfg({ ...cfg, ...patch });
    api("/api/settings", { method: "POST", body: JSON.stringify(patch) }).catch(() => setCfg(cfg));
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
      <div className="sp">
        <button className="speak" aria-label="Leer en voz alta" aria-pressed={cfg?.speak ?? false} onClick={() => save({ speak: !cfg?.speak })}>
          <Icon name="sound" /><span className="speak-t">Leer en voz alta</span>
        </button>
      </div>
    </header>
  );
}
