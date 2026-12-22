import { useEffect, useRef, useState, type ReactNode } from "react";
import FileTree from "./FileTree";
import { useKibo } from "./store";
import "./core.css";

/** The conversation, plus the folder's file tree on its right in Core. */
export default function CoreView({ children }: { children?: ReactNode }) {
  const { state } = useKibo();
  const chat = state.currentChat;
  const [changes, setChanges] = useState<string[]>([]);
  const [refresh, setRefresh] = useState(0);
  const seen = useRef(new Set<string>());
  useEffect(() => { setChanges([]); seen.current.clear(); }, [chat?.id]);
  const mine = state.turn.chat === chat?.id; // events of another chat's turn must not leak into this tree
  useEffect(() => {
    if (!mine) return;
    for (const e of state.turn.events) {
      const key = `${e.turn}:${e.seq}`;
      if ((e.type !== "answer" && e.type !== "changes") || seen.current.has(key)) continue;
      seen.current.add(key);
      const c = ((e.changes ?? []) as unknown[]).filter((x): x is string => typeof x === "string");
      if (c.length) setChanges((o) => [...o, ...c]);
    }
  }, [state.turn.events, mine]);
  const done = mine && state.turn.events.some((e) => e.type === "done");
  useEffect(() => { if (done) setRefresh((n) => n + 1); }, [done, state.turn.id]);
  return (
    <div className="coreview">
      {children}
      {state.mode === "core" && chat && <FileTree chat={chat.id} changes={changes} refresh={refresh} />}
    </div>
  );
}
