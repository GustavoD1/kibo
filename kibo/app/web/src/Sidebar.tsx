import { api } from "./api";
import { Icon, type IconName } from "./icons";
import { groupChats, loadChats, useKibo, type Chat, type Mode, type View } from "./store";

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

export const mb = (bytes: number) => `${(bytes / 1e6).toFixed(1).replace(".", ",")} MB`;

const NAV: [View, string, IconName][] = [["skills", "Skills", "skill"], ["plans", "Planes", "plan"], ["proposals", "Propuestas", "inbox"]];

export default function Sidebar() {
  const { state, dispatch } = useKibo();
  const { mode } = state;
  const open = (id: string) => api<Chat>(`/api/chats/${id}`).then((chat) => dispatch({ type: "chat", chat })).catch(() => {});
  const create = async () => {
    if (mode === "chat") return dispatch({ type: "chat", chat: null });
    const folder = window.prompt("Ruta de la carpeta");
    if (!folder) return;
    try {
      const chat = await api<Chat>("/api/chats", { method: "POST", body: JSON.stringify({ mode, folder }) });
      dispatch({ type: "chat", chat });
      loadChats(dispatch, mode).catch(() => {});
    } catch (e) { window.alert((e as Error).message); }
  };
  return (
    <nav className="side" aria-label="Barra lateral">
      <div className="brand"><Logo />Kibo</div>
      <div className="seg" role="group" aria-label="Modo">
        {(["chat", "core"] as Mode[]).map((m) => (
          <button key={m} className={m === mode ? "on" : ""} aria-pressed={m === mode} onClick={() => dispatch({ type: "mode", mode: m })}>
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
            {g.chats.map((c) => (
              <button key={c.id} className="it" aria-current={state.view === "chat" && state.currentChat?.id === c.id ? "page" : undefined} onClick={() => open(c.id)}>
                {c.title}
              </button>
            ))}
          </section>
        ))}
      </div>
      <div className="foot">
        <button className="nav" aria-current={state.view === "settings" ? "page" : undefined} onClick={() => dispatch({ type: "view", view: "settings" })}>
          <Icon name="gear" />Ajustes
        </button>
        <span className="r">Chats: {mb(state.usageBytes)}</span>
      </div>
    </nav>
  );
}
