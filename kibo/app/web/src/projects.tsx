import { useEffect, useState, type Dispatch } from "react";
import { api } from "./api";
import { daysSince } from "./SkillsView";
import { dropQuestion, loadChats, postMessage, useKibo, type Action, type Chat, type State } from "./store";

export type Project = {
  slug: string; title: string; status: string; updated: string; summary: string; next: string; folder: string | null; private: boolean; note?: string | null;
};
export type Git = { branch: string; changed: number; unpushed: number | null };
const PAUSED: Record<string, string> = { paused: "en pausa", done: "terminado", draft: "borrador" };

/** «hoy», «ayer», «hace 5 días» and, when it is not active, its state. */
export function when(p: Project, now = new Date()) {
  const d = /^\d{4}-\d\d-\d\d$/.test(p.updated) ? daysSince(p.updated, now) : NaN;
  const day = Number.isNaN(d) ? "" : d <= 0 ? "hoy" : d === 1 ? "ayer" : `hace ${d} días`;
  return [PAUSED[p.status], day].filter(Boolean).join(", ");
}

/** «3 archivos sin commit, 2 commits sin subir (rama x)», or "" when nothing is left halfway. */
export function halfway(g?: Git) {
  if (!g) return "";
  const n = (k: number | null, one: string, many: string) => (k ? `${k} ${k === 1 ? one : many}` : "");
  const left = [n(g.changed, "archivo sin commit", "archivos sin commit"), n(g.unpushed, "commit sin subir", "commits sin subir")].filter(Boolean).join(", ");
  return left && `${left} (rama ${g.branch})`;
}

/** The projects Kibo knows (null while loading) and, a moment later, what git says of their folders. */
export function useProjects() {
  const [list, setList] = useState<Project[] | null>(null);
  const [git, setGit] = useState<Record<string, Git>>({});
  const [error, setError] = useState("");
  useEffect(() => {
    api<Record<string, Git>>("/api/projects/git").then((g) => setGit(g ?? {})).catch(() => {}); // an older Core has no such route
    api<Project[]>("/api/projects").then((p) => setList(Array.isArray(p) ? p : [])).catch((e) => { setList([]); setError(e instanceof Error ? e.message : "No se pudieron leer los proyectos"); });
  }, []);
  return { list, git, error };
}

/** A new chat in the project's folder (or a plain one); `ask` also asks where it was left. */
export async function openProject(dispatch: Dispatch<Action>, turn: State["turn"], p: Project, ask: boolean) {
  await dropQuestion(turn);
  const mode = p.folder ? "core" : "chat";
  const chat = await api<Chat>("/api/chats", { method: "POST", body: JSON.stringify(p.folder ? { mode, folder: p.folder } : { mode }) });
  dispatch({ type: "mode", mode });
  dispatch({ type: "chat", chat });
  if (ask) await postMessage(dispatch, chat.id, `¿Por dónde íbamos con ${p.title}?`);
  loadChats(dispatch, mode).catch(() => {});
}

/** Opening a project's chat or folder, with its «busy» and its error. */
export function useOpenProject() {
  const { state, dispatch } = useKibo();
  const [err, setErr] = useState("");
  const [opening, setOpening] = useState(false);
  const busy = state.turn.running || opening;
  const open = (p: Project, ask: boolean) => {
    setErr(""); setOpening(true);
    openProject(dispatch, state.turn, p, ask).catch((e) => setErr(e instanceof Error ? e.message : "No se pudo abrir")).finally(() => setOpening(false));
  };
  return { open, busy, err };
}

export function ProjectRows({ list, git }: { list: Project[]; git: Record<string, Git> }) {
  const { dispatch } = useKibo();
  const { open, busy, err } = useOpenProject();
  return (
    <>
      {err && <p className="err" role="alert">{err}</p>}
      <ul className="rows">
        {list.map((p) => (
          <li key={p.slug}>
            <h3>{p.note ? <button onClick={() => dispatch({ type: "note", id: p.note! })}>{p.title}</button> : p.title}</h3>
            <p>{p.next || p.summary}</p>
            <span className="when">{[when(p), halfway(git[p.slug])].filter(Boolean).join(", ")}</span>
            <div className="acts">
              <button className="b" disabled={busy} aria-label={`Retomar ${p.title}`} onClick={() => open(p, true)}>Retomar</button>
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}

export default function ProjectsView() {
  const { list, git, error } = useProjects();
  const live = list?.filter((p) => p.status !== "done") ?? [];
  const done = list?.filter((p) => p.status === "done") ?? [];
  return (
    <main className="page">
      <h1>Proyectos</h1>
      <p className="lead">«Retomar» abre un chat y un modelo de este Mac te cuenta dónde lo dejaste.{list?.some((p) => p.private) && " Ese chat se queda aquí: no usa internet ni IAs externas."}</p>
      {error && <p className="err" role="alert">{error}</p>}
      {list?.length === 0 && !error && <p>Aún no hay proyectos. Dile a Kibo dónde están tus notas en <code>[projects] notes</code>, dentro de kibo.toml.</p>}
      {live.length > 0 && <><h2 className="sr">En marcha</h2><ProjectRows list={live} git={git} /></>}
      {done.length > 0 && <><h2>Terminados</h2><ProjectRows list={done} git={git} /></>}
    </main>
  );
}
