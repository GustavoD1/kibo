import { useEffect, useLayoutEffect, useRef, useState } from "react";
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
  // The end of the conversation stays in sight, unless the owner scrolled up to read.
  const box = useRef<HTMLDivElement>(null);
  const atEnd = useRef(true);
  const mine = state.pending?.chat === chat?.id && state.pending;
  useLayoutEffect(() => { atEnd.current = true; }, [chat?.id]);
  useLayoutEffect(() => { if (mine) atEnd.current = true; }, [mine]); // what the owner sends, not the end of the turn
  useLayoutEffect(() => { if (atEnd.current && box.current) box.current.scrollTop = box.current.scrollHeight; }, [chat, mine, state.turn.events]);
  // attaching or dictating opens the chat before there is anything in it: Hoy stays until the first message
  if (!chat || (chat.mode === "chat" && !chat.messages.length && !mine)) return <Home />;
  const seen = () => api("/api/chats-notice-seen", { method: "POST" }).finally(() => setNotice(false));
  return (
    <div className="thread" ref={box} onScroll={(e) => { const b = e.currentTarget; atEnd.current = b.scrollHeight - b.scrollTop - b.clientHeight < 80; }}>
      <div className="col">
        {notice && (
          <div className="notice" role="note">
            <span>Tus chats se guardan solo en este Mac.</span>
            <button className="lnk" onClick={seen}>Entendido</button>
            <button className="lnk" onClick={() => dispatch({ type: "view", view: "settings" })}>Ver en Ajustes</button>
          </div>
        )}
        {chat.messages.map((m, i) => <Message key={i} msg={m} chatId={chat.id} index={i} />)}
        {mine && <Message msg={{ role: "user", text: mine.text, files: mine.files }} chatId={chat.id} index={-1} />}
        <LiveTurn chatId={chat.id} />
      </div>
    </div>
  );
}
