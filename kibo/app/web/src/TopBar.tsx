import { useState } from "react";
import { postMessage, useKibo } from "./store";

/** In Core, the folder this chat works in and what can be done with it. Nothing elsewhere. */
export default function TopBar() {
  const { state, dispatch } = useKibo();
  const [undoErr, setUndoErr] = useState("");
  const [undoing, setUndoing] = useState(false);
  const chat = state.mode === "core" && state.view === "chat" ? state.currentChat : null;
  if (!chat) return null;
  const undo = () => {
    if (undoing) return;
    setUndoErr(""); setUndoing(true);
    postMessage(dispatch, chat.id, "/deshacer").finally(() => setUndoing(false)).catch((e) => setUndoErr(e instanceof Error ? e.message : "No se pudo deshacer"));
  };
  return (
    <header className="top">
      <strong>{chat.folder?.split("/").filter(Boolean).pop() ?? "Sin carpeta"}</strong>
      <span className="path">{chat.folder?.replace(/^\/Users\/[^/]+/, "~")}</span>
      <button className="lnk" onClick={() => dispatch({ type: "draft", text: "/plan " })}>Plan</button>
      <button className="lnk" disabled={state.turn.running || undoing} onClick={undo}>Deshacer último cambio</button>
      {undoErr && <span className="err" role="alert">{undoErr}</span>}
    </header>
  );
}
