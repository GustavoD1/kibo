import { useEffect, useState } from "react";
import { ProjectRows, useProjects } from "./projects";
import { useKibo } from "./store";
import { loadTeam, teamSentence } from "./TeamView";

const SHOWN = 4;
const today = (now = new Date()) => {
  const s = new Intl.DateTimeFormat("es", { weekday: "long", day: "numeric", month: "long" }).format(now).replace(",", "");
  return s[0].toUpperCase() + s.slice(1);
};

/** What there is before writing: who can work now and where each project was left. */
export default function Home() {
  const { state, dispatch } = useKibo();
  const core = state.mode === "core";
  const { list } = useProjects();
  const [team, setTeam] = useState("");
  useEffect(() => { loadTeam().then((t) => t && setTeam(teamSentence(t))).catch(() => {}); }, [state.status?.loaded?.model]);
  const open = (list ?? []).filter((p) => p.status !== "done" && (!core || p.folder));
  const n = state.pendingProposals;
  return (
    <main className="page">
      <h1>{core ? "Elige una carpeta" : today()}</h1>
      <p className="lead">{core ? "Kibo lee la carpeta y prepara los cambios; no escribe nada hasta que dices que sí. Abre un proyecto o usa «Nueva sesión en carpeta»." : team}</p>
      {!core && n > 0 && <p><button className="lnk" onClick={() => dispatch({ type: "view", view: "proposals" })}>{n === 1 ? "Hay 1 propuesta esperando tu decisión" : `Hay ${n} propuestas esperando tu decisión`}</button></p>}
      {open.length > 0 && (
        <>
          <h2>Por dónde ibas</h2>
          <ProjectRows list={open.slice(0, SHOWN)} />
          {open.length > SHOWN && <p><button className="lnk" onClick={() => dispatch({ type: "view", view: "projects" })}>Ver los {open.length} proyectos</button></p>}
        </>
      )}
    </main>
  );
}
