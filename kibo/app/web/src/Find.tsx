import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { api } from "./api";
import { NAV } from "./Sidebar";
import { dropQuestion, openChat, useKibo, type Mode } from "./store";
import "./core.css";

type Hit = { kind: "project" | "chat" | "note"; id: string; title: string; snippet: string; mode?: Mode; archived?: boolean; where?: string; note?: string };
type Item = { key: string; title: string; label: string; snippet?: string; go: () => void | Promise<void> };
const plain = (s: string) => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

/** One box for everything: pages, projects, chats and notes; what is not there is asked to Kibo. */
export default function Find({ onClose }: { onClose: () => void }) {
  const { state, dispatch } = useKibo();
  const [q, setQ] = useState("");
  const [found, setFound] = useState<{ q: string; hits: Hit[] }>({ q: "", hits: [] });
  const [i, setI] = useState(0);
  const [err, setErr] = useState("");
  const box = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const text = q.trim();
  const waiting = text.length > 1 && found.q !== text; // the list still shows the previous search
  const enter = useRef(false), busy = useRef(false), went = useRef(false);

  useEffect(() => {
    const back = document.activeElement as HTMLElement | null;
    box.current?.focus();
    return () => (went.current ? document.querySelector<HTMLElement>(".cbar textarea") : back)?.focus?.();
  }, []);
  useEffect(() => {
    setErr("");
    if (text.length < 2) return setFound({ q: text, hits: [] });
    let old = false;
    const t = setTimeout(() => api<Hit[]>(`/api/search?q=${encodeURIComponent(text)}`)
      .then((hits) => { if (!old) { setFound({ q: text, hits: Array.isArray(hits) ? hits : [] }); } })
      .catch((e) => { if (!old) { enter.current = false; setFound({ q: text, hits: [] }); setErr(e instanceof Error ? e.message : "No se pudo buscar"); } }), 120);
    return () => { old = true; clearTimeout(t); };
  }, [text]);

  const home = (draft?: string) => dropQuestion(state.turn).then(() => {
    if (state.mode !== "chat") dispatch({ type: "mode", mode: "chat" });
    dispatch({ type: "chat", chat: null });
    if (draft) dispatch({ type: "draft", text: draft });
  });
  const pages: Item[] = [
    { key: "home", title: "Hoy", label: "página", go: () => home() },
    ...[...NAV, ["settings", "Ajustes"] as const].map(([v, title]): Item => ({ key: v, title, label: "página", go: () => dispatch({ type: "view", view: v }) })),
  ].filter((p) => plain(p.title).includes(plain(text)));
  const hits = found.hits.map((h): Item => ({
    key: `${h.kind}:${h.id}`, title: h.title, snippet: h.snippet,
    label: h.kind === "project" ? "proyecto" : h.kind === "chat" ? (h.archived ? "chat archivado" : h.mode === "core" ? "chat de Core" : "chat") : h.where ?? "nota",
    go: () => (h.kind === "chat" ? openChat(dispatch, state, h.id, h.mode) : dispatch({ type: "note", id: h.note ?? h.id })),
  }));
  const items: Item[] = [...(text.length < 2 ? pages : [...pages, ...hits]), ...(text ? [{ key: "ask", title: `Preguntar a Kibo: «${text}»`, label: "chat nuevo", go: () => home(text) }] : [])];
  const cur = Math.min(i, items.length - 1);
  useEffect(() => { list.current?.querySelector('[aria-selected="true"]')?.scrollIntoView?.({ block: "nearest" }); }, [cur, items.length]);

  const go = (it?: Item) => {
    if (!it || busy.current) return;
    busy.current = true;
    Promise.resolve(it.go()).then(() => { went.current = true; onClose(); }, (e) => setErr(e instanceof Error ? e.message : "No se pudo abrir"))
      .finally(() => { busy.current = false; });
  };
  useEffect(() => { // Enter pressed before the results came
    if (!waiting && enter.current) { enter.current = false; go(items[cur]); }
  }, [waiting]);
  const keys = (e: KeyboardEvent) => {
    if (e.key === "Escape") { e.preventDefault(); onClose(); }
    else if (e.key === "ArrowDown") { e.preventDefault(); setI((cur + 1) % items.length); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setI((cur - 1 + items.length) % items.length); }
    else if (e.key === "Enter" && !e.nativeEvent.isComposing) { e.preventDefault(); if (waiting) enter.current = true; else go(items[cur]); }
    else if (e.key === "Tab") e.preventDefault(); // the box is the only stop: arrows move through the list
  };
  return (
    <div className="scrim find-at" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="find" role="dialog" aria-modal="true" aria-label="Buscar" onKeyDown={keys}>
        <input ref={box} value={q} placeholder="Busca o pregunta" aria-label="Buscar en todo" role="combobox" aria-expanded="true" aria-controls="find-list"
          aria-activedescendant={items[cur] ? `find-${cur}` : undefined} onChange={(e) => { setQ(e.target.value); setI(0); enter.current = false; }} />
        {err && <p className="err" role="alert">{err}</p>}
        <ul id="find-list" ref={list} role="listbox" aria-label="Resultados">
          {items.map((it, n) => (
            <li key={it.key} id={`find-${n}`} role="option" aria-selected={n === cur} onMouseMove={(e) => { if (e.movementX || e.movementY) setI(n); }} onClick={() => go(it)}>
              <b>{it.title}</b><span className="dim">{it.label}</span>
              {it.snippet && <span className="snip">{it.snippet}</span>}
            </li>
          ))}
        </ul>
        <span className="sr" role="status">{text.length > 1 && !waiting ? `${items.length} resultados` : ""}</span>
      </div>
    </div>
  );
}
