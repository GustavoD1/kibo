import { useEffect, useRef, useState } from "react";
import FileTree from "./FileTree";
import { useKibo } from "./store";
import Thread from "./Thread";
import "./core.css";

/** Thread, plus the folder's file tree on the right in Core. */
export default function CoreView() {
  const { state } = useKibo();
  const chat = state.currentChat;
  const [changes, setChanges] = useState<string[]>([]);
  const [refresh, setRefresh] = useState(0);
  const seen = useRef(new Set<string>());
  useEffect(() => { setChanges([]); seen.current.clear(); }, [chat?.id]);
  useEffect(() => {
    for (const e of state.turn.events) {
      const key = `${e.turn}:${e.seq}`;
      if (e.type !== "answer" || seen.current.has(key)) continue;
      seen.current.add(key);
      const c = (e.changes ?? []).filter((x): x is string => typeof x === "string");
      if (c.length) setChanges((o) => [...o, ...c]);
    }
    if (state.turn.events.some((e) => e.type === "done")) setRefresh((n) => n + 1);
  }, [state.turn.events]);
  return (
    <div className="coreview">
      <Thread />
      {state.mode === "core" && chat && <FileTree chat={chat.id} changes={changes} refresh={refresh} />}
    </div>
  );
}
