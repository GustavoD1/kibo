import { useEffect, useState } from "react";
import { api } from "./api";
import Home from "./Home";
import LiveTurn from "./LiveTurn";
import Message from "./Message";
import { useKibo } from "./store";
import "./thread.css";

export default function Thread() {
  const { state, dispatch } = useKibo();
  const chat = state.currentChat;
  const [notice, setNotice] = useState(false);
  useEffect(() => {
    if (!chat?.messages.length) return;
    api<{ notice_due: boolean }>("/api/chats-usage").then((u) => setNotice(u.notice_due)).catch(() => {});
  }, [chat?.id, !!chat?.messages.length]);
  if (!chat) return <Home />;
  const seen = () => api("/api/chats-notice-seen", { method: "POST" }).finally(() => setNotice(false));
  return (
    <div className="thread">
      <div className="col">
        {notice && (
          <div className="notice" role="note">
            <span>Tus chats se guardan solo en este Mac.</span>
            <button className="lnk" onClick={seen}>Entendido</button>
            <button className="lnk" onClick={() => dispatch({ type: "view", view: "settings" })}>Ver en Ajustes</button>
          </div>
        )}
        {chat.messages.map((m, i) => <Message key={i} msg={m} chatId={chat.id} index={i} />)}
        {state.pending?.chat === chat.id && <Message msg={{ role: "user", text: state.pending.text, files: state.pending.files }} chatId={chat.id} index={-1} />}
        <LiveTurn chatId={chat.id} />
      </div>
    </div>
  );
}
