import { useEffect, useState } from "react";
import { api } from "./api";
import Md from "./Markdown";
import { halfway, useOpenProject, useProjects, when } from "./projects";
import { openChat, useKibo } from "./store";

type Note = { id: string; title: string; text: string; updated: string; where: string };
/** [[path/name|shown]] → shown: the links are Obsidian's, not this page's. */
export const unlink = (s: string) => s.replace(/\[\[(?:[^\]|]*\|)?([^\]]*)\]\]/g, "$1");

/** A note to read. When it is a project's, also everything to pick it up: its chats, its folder and what git has halfway. */
export default function NoteView() {
  const { state, dispatch } = useKibo();
  const { list, git } = useProjects();
  const { open, busy, err } = useOpenProject();
  const [note, setNote] = useState<Note | null>(null);
  const [error, setError] = useState("");
  const id = state.note;
  useEffect(() => {
    let old = false;
    setNote(null); setError("");
    api<Note>(`/api/note?id=${encodeURIComponent(id ?? "")}`).then((n) => { if (!old) setNote(n); })
      .catch((e) => { if (!old) setError(e instanceof Error ? e.message : "No se pudo leer la nota"); });
    return () => { old = true; };
  }, [id]);
  const p = list?.find((x) => x.note === id);
  const chats = p?.folder ? state.chats.core.filter((c) => c.folder === p.folder).slice(0, 5) : [];
  const show = (where: "finder" | "terminal") => () => { setError(""); api(`/api/projects/${encodeURIComponent(p!.slug)}/open`, { method: "POST", body: JSON.stringify({ where }) })
    .catch((e) => setError(e instanceof Error ? e.message : "No se pudo abrir")); };
  if (!note) return <main className="page note">{error && <p className="err" role="alert">{error}</p>}</main>;
  return (
    <main className="page note">
      <h1>{note.title}</h1>
      <p className="lead" style={{ margin: 0 }}>{p ? [when(p), halfway(git[p.slug])].filter(Boolean).join(", ") : `${note.where}, ${note.updated}`}</p>
      {(error || err) && <p className="err" role="alert">{error || err}</p>}
      <div className="acts">
        {p && <button className="b go" disabled={busy} onClick={() => open(p, true)}>Retomar</button>}
        {p?.folder && <>
          <button className="b" disabled={busy} onClick={() => open(p, false)}>Trabajar en la carpeta</button>
          <button className="b" onClick={show("finder")}>Finder</button>
          <button className="b" onClick={show("terminal")}>Terminal</button>
        </>}
      </div>
      {chats.length > 0 && <>
        <h2>Chats en su carpeta</h2>
        <ul className="rows">{chats.map((c) => <li key={c.id}><h3><button onClick={() => { setError(""); openChat(dispatch, state, c.id, "core").catch(() => setError("No se pudo abrir el chat")); }}>{c.title}</button></h3></li>)}</ul>
        <h2>Nota</h2>
      </>}
      <div className="md"><Md text={unlink(note.text)} /></div>
    </main>
  );
}
