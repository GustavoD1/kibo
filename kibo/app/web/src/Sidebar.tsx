import { useEffect, useState } from "react";
import { api } from "./api";
import ChatMenu, { type ChatAction } from "./ChatMenu";
import Dialog from "./Dialog";
import FolderDialog from "./FolderDialog";
import { Icon, type IconName } from "./icons";
import { dropQuestion, formatSize, groupChats, loadChats, postMessage, useKibo, type Chat, type ChatSummary, type Mode, type View } from "./store";

export const SAVE_TEXT = "Guarda este chat en memoria";
const msg = (e: unknown) => (e instanceof Error ? e.message : "Algo falló");

const Logo = () => (
  <svg width="22" height="22" viewBox="0 0 128 128" aria-hidden="true">
    <rect width="128" height="128" rx="28" fill="var(--surface)" />
    <circle cx="62" cy="66" r="40" fill="var(--bubble)" />
    <rect x="24" y="44" width="78" height="11" rx="4" fill="#e5484d" />
    <rect x="32" y="60" width="60" height="19" rx="9.5" fill="#e8c39e" />
    <rect x="43" y="66" width="14" height="5" rx="2.5" fill="#1f2430" />
    <rect x="67" y="66" width="14" height="5" rx="2.5" fill="#1f2430" />
    <path d="M106 48 q12 -4 17 6" stroke="#e5484d" strokeWidth="7" fill="none" strokeLinecap="round" />
    <path d="M105 53 q9 6 9 19" stroke="#e5484d" strokeWidth="7" fill="none" strokeLinecap="round" />
  </svg>
);


const NAV: [View, string, IconName][] = [["skills", "Skills", "skill"], ["plans", "Planes", "plan"], ["proposals", "Propuestas", "inbox"]];

export default function Sidebar() {
  const { state, dispatch } = useKibo();
  const { mode } = state;
  const [ask, setAsk] = useState(false);
  const [edit, setEdit] = useState<{ kind: "rename" | "delete"; chat: ChatSummary } | null>(null);
  const [name, setName] = useState("");
  const [err, setErr] = useState("");
  const [archived, setArchived] = useState<ChatSummary[] | null>(null); // null: the Archivados list is closed
  useEffect(() => setArchived(null), [mode]);
  const loadArchived = () => api<ChatSummary[]>(`/api/chats?mode=${mode}&archived=1`).then(setArchived);
  const refresh = () => Promise.all([loadChats(dispatch, mode), archived ? loadArchived() : null]);
  const leave = () => dropQuestion(state.turn); // every way out of the open chat cancels its pending question
  const open = (id: string) => (id === state.currentChat?.id ? Promise.resolve() : leave())
    .then(() => api<Chat>(`/api/chats/${id}`)).then((chat) => dispatch({ type: "chat", chat })).catch(() => {});
  const create = () => {
    if (mode === "chat") return void leave().then(() => dispatch({ type: "chat", chat: null }));
    setAsk(true);
  };
  const act = async (a: ChatAction, c: ChatSummary) => {
    setErr("");
    try {
      if (a === "rename") { setName(c.title); setEdit({ kind: "rename", chat: c }); }
      else if (a === "delete") setEdit({ kind: "delete", chat: c });
      else if (a === "archive") {
        await api(`/api/chats/${c.id}`, { method: "PATCH", body: JSON.stringify({ archived: !c.archived }) });
        await refresh();
      } else { // the same sentence the owner can type: progress, Parar and «ocupado» work as for any message
        await open(c.id);
        await postMessage(dispatch, c.id, SAVE_TEXT);
      }
    } catch (e) { setErr(msg(e)); }
  };
  const confirm = async () => {
    if (!edit) return;
    const c = edit.chat;
    setEdit(null); setErr("");
    try {
      if (edit.kind === "rename") {
        const chat = await api<Chat>(`/api/chats/${c.id}`, { method: "PATCH", body: JSON.stringify({ title: name }) });
        dispatch({ type: "chat_reloaded", chat });
      } else {
        await api(`/api/chats/${c.id}`, { method: "DELETE" });
        if (state.currentChat?.id === c.id) await leave().then(() => dispatch({ type: "chat", chat: null }));
        api<{ bytes: number }>("/api/chats-usage").then((u) => dispatch({ type: "usage", bytes: u.bytes })).catch(() => {});
      }
      await refresh();
    } catch (e) { setErr(msg(e)); }
  };
  const row = (c: ChatSummary) => (
    <div key={c.id} className="ci">
      <button className="it" aria-current={state.view === "chat" && state.currentChat?.id === c.id ? "page" : undefined} onClick={() => open(c.id)}>
        {c.title}
      </button>
      <ChatMenu title={c.title} archived={!!c.archived} onPick={(a) => act(a, c)} />
    </div>
  );
  return (
    <nav className="side" aria-label="Barra lateral">
      {edit?.kind === "rename" && (
        <Dialog title="Renombrar chat" onClose={() => setEdit(null)}>
          <form onSubmit={(e) => { e.preventDefault(); confirm(); }}>
            <label>Título<input value={name} maxLength={120} onFocus={(e) => e.currentTarget.select()} onChange={(e) => setName(e.target.value)} /></label>
            <div className="row"><button type="button" onClick={() => setEdit(null)}>Cancelar</button><button className="go" disabled={!name.trim()}>Guardar</button></div>
          </form>
        </Dialog>
      )}
      {edit?.kind === "delete" && (
        <Dialog title="Eliminar chat" onClose={() => setEdit(null)}>
          <p>Se borrará «{edit.chat.title}» y sus adjuntos de este Mac. No se puede deshacer. Lo que hayas guardado en memoria se queda en tu vault.</p>
          <div className="row"><button onClick={() => setEdit(null)}>Cancelar</button><button className="danger" onClick={confirm}>Eliminar</button></div>
        </Dialog>
      )}
      {ask && <FolderDialog onClose={() => setAsk(false)} onCreated={(chat) => {
        setAsk(false); leave().then(() => dispatch({ type: "chat", chat })); loadChats(dispatch, mode).catch(() => {});
      }} />}
      <div className="brand"><Logo />Kibo</div>
      <div className="seg" role="group" aria-label="Modo">
        {(["chat", "core"] as Mode[]).map((m) => (
          <button key={m} className={m === mode ? "on" : ""} aria-pressed={m === mode} onClick={() => leave().then(() => dispatch({ type: "mode", mode: m }))}>
            {m === "chat" ? "Chat" : "Core"}
          </button>
        ))}
      </div>
      <button className="nav new" onClick={create}>
        <Icon name="plus" />{mode === "chat" ? "Nuevo chat" : "Nueva sesión en carpeta…"}
      </button>
      {NAV.map(([v, label, icon]) => (
        <button key={v} className="nav" aria-current={state.view === v ? "page" : undefined} onClick={() => dispatch({ type: "view", view: v })}>
          <Icon name={icon} />{label}
          {v === "proposals" && state.pendingProposals > 0 && <span className="cnt">{state.pendingProposals}</span>}
        </button>
      ))}
      <div className="chats">
        {groupChats(state.chats[mode], mode).map((g) => (
          <section key={g.label}>
            <h2 className="grp">{g.label}</h2>
            {g.chats.map(row)}
          </section>
        ))}
        <button className="arch" aria-expanded={!!archived} onClick={() => (archived ? setArchived(null) : loadArchived().catch((e) => setErr(msg(e))))}>
          <Icon name="chev" />Archivados
        </button>
        {archived && (archived.length ? archived.map(row) : <p className="grp">No hay chats archivados.</p>)}
      </div>
      {err && <p className="side-err" role="alert">{err}</p>}
      <div className="foot">
        <button className="nav" aria-current={state.view === "settings" ? "page" : undefined} onClick={() => dispatch({ type: "view", view: "settings" })}>
          <Icon name="gear" />Ajustes
        </button>
        <span className="r">Chats: {formatSize(state.usageBytes)}</span>
      </div>
    </nav>
  );
}
