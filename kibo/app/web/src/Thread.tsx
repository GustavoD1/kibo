import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import LiveTurn from "./LiveTurn";
import Message from "./Message";
import { loadChats, useKibo, type Chat } from "./store";
import "./thread.css";

export default function Thread() {
  const { state, dispatch } = useKibo();
  const chat = state.currentChat;
  const [notice, setNotice] = useState(false);
  const was = useRef(false);
  const cur = useRef(chat?.id);
  cur.current = chat?.id;
  useEffect(() => {
    if (!chat?.messages.length) return;
    api<{ notice_due: boolean }>("/api/chats-usage").then((u) => setNotice(u.notice_due)).catch(() => {});
  }, [chat?.id, !!chat?.messages.length]);
  // When a turn finishes the server has saved it: reload the chat so history replaces the live view.
  useEffect(() => {
    const id = state.turn.chat ?? chat?.id;
    if (was.current && !state.turn.running && id) {
      api<Chat>(`/api/chats/${id}`)
        .then((c) => { if (cur.current === id) dispatch({ type: "chat", chat: c }); dispatch({ type: "turn_clear" }); })
        .then(() => { loadChats(dispatch, state.mode).catch(() => {}); api<{ bytes: number }>("/api/chats-usage").then((u) => dispatch({ type: "usage", bytes: u.bytes })).catch(() => {}); })
        .catch(() => {});
    }
    was.current = state.turn.running;
  }, [state.turn.running]);
  if (!chat) return <div className="thread" />;
  const seen = () => api("/api/chats-notice-seen", { method: "POST" }).finally(() => setNotice(false));
  return (
    <div className="thread">
      <div className="col">
        {notice && (
          <div className="notice" role="note">
            <span>Tus chats se guardan solo en este Mac.</span>
            <button onClick={seen}>Entendido</button>
            <button onClick={() => dispatch({ type: "view", view: "settings" })}>Ver en Ajustes</button>
          </div>
        )}
        {chat.messages.map((m, i) => <Message key={i} msg={m} chatId={chat.id} index={i} />)}
        {state.pending?.chat === chat.id && <Message msg={{ role: "user", text: state.pending.text, files: state.pending.files }} chatId={chat.id} index={-1} />}
        <LiveTurn chatId={chat.id} />
      </div>
    </div>
  );
}
