import { useEffect, useRef, useState, type DragEvent, type KeyboardEvent, type ReactNode } from "react";
import { api, ApiError, getToken } from "./api";
import { Icon, IconButton } from "./icons";
import ModelPicker from "./ModelPicker";
import SlashMenu, { SLASH_MENU_ID } from "./SlashMenu";
import { loadChats, postMessage, useKibo, type Chat } from "./store";
import "./composer.css";

type Chip = { id: number; name: string; status: "up" | "ok" | "err"; pct: number; stored?: string; error?: string };

/** XHR because fetch has no upload progress; the token goes in the header, never the URL. */
function upload(chat: string, file: File, onPct: (p: number) => void): Promise<string> {
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest();
    x.open("PUT", `/api/chats/${chat}/files/${encodeURIComponent(file.name)}`);
    x.setRequestHeader("Authorization", `Bearer ${getToken()}`);
    x.upload.onprogress = (e: ProgressEvent) => e.lengthComputable && onPct(Math.round((e.loaded / e.total) * 100));
    x.onload = () => {
      let body: any = null;
      try { body = JSON.parse(x.responseText); } catch { /* non-JSON error body */ }
      if (x.status >= 200 && x.status < 300 && body?.name) resolve(body.name);
      else reject(new Error(typeof body?.detail === "string" ? body.detail : `Error ${x.status}`));
    };
    x.onerror = () => reject(new Error("No se pudo subir el archivo"));
    x.send(file);
  });
}

const MAX_UPLOAD = 50 * 1024 * 1024; // same limit and text as api.py, which may reset the connection instead of answering
const TOO_BIG = "el archivo pesa más de 50 MB";
const join = (a: string, b: string) => [a.trimEnd(), b.trim()].filter(Boolean).join(" ");
const msg = (e: unknown) => (e instanceof ApiError || e instanceof Error ? e.message : "Algo falló");

/** Wraps the thread (the drop target) and renders the input bar under it. */
export default function Composer({ children }: { children: ReactNode }) {
  const { state, dispatch } = useKibo();
  const [text, setText] = useState("");
  const [chips, setChips] = useState<Chip[]>([]);
  const [error, setError] = useState("");
  const [recording, setRecording] = useState(false);
  const [menuOff, setMenuOff] = useState(false);
  const [active, setActive] = useState<string>();
  const [drag, setDrag] = useState(false);
  const seq = useRef(0);
  const busy = useRef(false); // in-flight guard: `running` flips only after the POST returns
  const applied = useRef("");
  const warmed = useRef(0);
  const box = useRef<HTMLTextAreaElement>(null);
  const files = useRef<HTMLInputElement>(null);
  const { mode, currentChat, turn } = state;
  const blocked = mode === "core" && !currentChat;
  const running = turn.running;
  // the terminal's meter: the last levels of this recording, and whether it has heard speech yet
  const lv = recording ? turn.events.filter((e) => e.type === "voice_level").slice(-12) as Extract<typeof turn.events[number], { type: "voice_level" }>[] : [];
  const heard = lv.length > 0 && lv[lv.length - 1].spoke;
  const said = recording ? turn.events.findLast((e) => e.type === "voice_partial") : undefined; // written as you speak
  const shown = said?.type === "voice_partial" ? join(text, said.text) : text;
  const last = turn.events[turn.events.length - 1];
  const waiting = recording && last?.type === "thinking" ? last.text : ""; // WhisperKit, when macOS cannot do it
  const menuOpen = !menuOff && /^\/\S*$/.test(text);

  useEffect(() => {
    const ev = turn.events.find((e) => e.type === "voice_text");
    if (ev && ev.type === "voice_text" && applied.current !== `${turn.id}:${ev.seq}`) {
      applied.current = `${turn.id}:${ev.seq}`;
      setText((t) => join(t, ev.text)); setRecording(false); box.current?.focus();
      if (!ev.text.trim()) setError("No he entendido nada. Prueba otra vez, más cerca del micrófono.");
      return;
    }
    // a recording that ends without text: its warning would vanish with the turn, so it stays here
    const done = turn.events.find((e) => e.type === "done");
    if (recording && done && done.type === "done" && !done.stopped && !ev) {
      const bad = [...turn.events].reverse().find((e) => e.type === "warn" || e.type === "error");
      setError(bad && "text" in bad ? bad.text : "No he podido grabar. Prueba otra vez.");
    }
  }, [turn.events]);
  useEffect(() => {
    if (state.draft === null) return;
    const d = state.draft; setText((t) => (t.startsWith(d.trim()) ? t : d + t)); setMenuOff(true); box.current?.focus();
    dispatch({ type: "draft", text: null });
  }, [state.draft]);
  useEffect(() => { if (!running) setRecording(false); }, [running]);

  /** The model takes seconds to load: it starts with the first letter, not with Enter. */
  function getReady() {
    if ((mode !== "core" && state.status?.loaded) || Date.now() - warmed.current < 30_000) return;
    warmed.current = Date.now();
    api("/api/warm", { method: "POST", body: JSON.stringify({ chat: currentChat?.id ?? "" }) }).catch(() => {});
  }

  async function ensureChat(): Promise<string> {
    if (currentChat) return currentChat.id;
    const c = await api<Chat>("/api/chats", { method: "POST", body: JSON.stringify({ mode: "chat" }) });
    dispatch({ type: "chat", chat: c });
    loadChats(dispatch, "chat").catch(() => {});
    return c.id;
  }

  async function attach(list: File[]) {
    if (!list.length || blocked) return;
    const big = list.filter((f) => f.size > MAX_UPLOAD);
    list = list.filter((f) => f.size <= MAX_UPLOAD);
    setChips((cs) => [...cs, ...big.map((f): Chip => ({ id: ++seq.current, name: f.name, status: "err", pct: 0, error: TOO_BIG }))]);
    if (!list.length) return;
    const added = list.map((f) => ({ f, c: { id: ++seq.current, name: f.name, status: "up", pct: 0 } as Chip }));
    setChips((cs) => [...cs, ...added.map((a) => a.c)]);
    const patch = (cid: number, p: Partial<Chip>) => setChips((cs) => cs.map((c) => (c.id === cid ? { ...c, ...p } : c)));
    let id: string;
    try { id = await ensureChat(); } catch (e) {
      setChips((cs) => cs.filter((x) => !added.some((a) => a.c.id === x.id)));
      setError(msg(e)); return;
    }
    for (const { f, c } of added) {
      upload(id, f, (pct) => patch(c.id, { pct }))
        .then((stored) => patch(c.id, { status: "ok", pct: 100, stored }))
        .catch((e) => patch(c.id, { status: "err", error: msg(e) }));
    }
  }

  async function send() {
    const body = text.trim();
    const ready = chips.filter((c) => c.status === "ok");
    if (busy.current || running || blocked || chips.some((c) => c.status === "up") || (!body && !ready.length)) return;
    busy.current = true;
    setError("");
    try {
      const id = await ensureChat();
      const names = ready.map((c) => c.stored!);
      await postMessage(dispatch, id, body, names);
      const gone = new Set(ready.map((c) => c.id));
      setText(""); setChips((cs) => cs.filter((c) => !gone.has(c.id)));
    } catch (e) { setError(msg(e)); } finally { busy.current = false; }
  }

  async function mic() {
    if (recording) { // «pulsa otra vez»: stop and transcribe what was said, like Enter in the terminal
      api("/api/voice/finish", { method: "POST" }).catch((e) => setError(msg(e)));
      return;
    }
    if (busy.current || blocked || running) return;
    busy.current = true;
    setError(""); getReady();
    try {
      const id = await ensureChat();
      const r = await api<{ turn: string }>("/api/voice", { method: "POST", body: JSON.stringify({ chat: id }) });
      setRecording(true);
      dispatch({ type: "turn", id: r.turn, chat: id });
    } catch (e) { setError(msg(e)); } finally { busy.current = false; }
  }

  const stop = () => api("/api/stop", { method: "POST" }).catch((e) => setError(msg(e)));
  const keys = (e: KeyboardEvent) => {
    if (e.key === "Enter" && !e.shiftKey && !e.defaultPrevented && !e.nativeEvent.isComposing) { e.preventDefault(); send(); }
  };
  const drop = (e: DragEvent) => { e.preventDefault(); setDrag(false); if (!blocked) attach([...e.dataTransfer.files]); };
  const pick = (name: string) => { setText(name + " "); setMenuOff(true); box.current?.focus(); };

  return (
    <div className={`dropzone${drag ? " drag" : ""}`}
      onDragOver={(e) => { if (!blocked) { e.preventDefault(); setDrag(true); } }}
      onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setDrag(false); }}
      onDrop={drop}>
      {children}
      <div className="composer">
        {menuOpen && <SlashMenu query={text} core={mode === "core"} onPick={pick} onClose={() => setMenuOff(true)} onActive={setActive} />}
        {chips.length > 0 && (
          <div className="cchips">
            {chips.map((c) => (
              <span key={c.id} className={`cchip ${c.status}`}>
                <span>{c.name}</span>
                {c.status === "up" && <progress max={100} value={c.pct} aria-label={`Subiendo ${c.name}`} />}
                {c.status === "err" && <span className="err">{c.error}</span>}
                <button aria-label={`Quitar ${c.name}`} onClick={() => setChips((cs) => cs.filter((x) => x.id !== c.id))}><Icon name="x" size={12} /></button>
              </span>
            ))}
          </div>
        )}
        {error && <div className="err" role="alert">{error}</div>}
        {waiting && <div className="dim" role="status">{waiting}</div>}
        <div className="cbar">
          <textarea ref={box} rows={1} value={shown} readOnly={recording} disabled={blocked} aria-label="Mensaje"
            placeholder={blocked ? "Elige una carpeta para empezar" : recording ? (heard ? "Te escucho…" : "Escuchando… habla cuando quieras") : "Escribe un mensaje"}
            aria-controls={menuOpen ? SLASH_MENU_ID : undefined} aria-expanded={menuOpen} aria-activedescendant={menuOpen ? active : undefined}
            onChange={(e) => { setText(e.target.value); setMenuOff(false); getReady(); }} onKeyDown={keys} />
          <div className="tools">
            <IconButton icon="plus" label="Adjuntar" disabled={blocked} onClick={() => files.current?.click()} />
            <input ref={files} type="file" multiple hidden onChange={(e) => { attach([...(e.target.files ?? [])]); e.target.value = ""; }} />
            {recording && (
              <span className="meter" aria-hidden="true">
                {Array.from({ length: 12 }, (_, i) => lv[i - 12 + lv.length]).map((e, i) => (
                  <i key={i} className={e && e.level >= 1 / 3 ? "on" : ""} style={{ height: `${Math.max(2, Math.round((e?.level ?? 0) * 16))}px` }} />
                ))}
              </span>
            )}
            <ModelPicker />
            {recording
              ? <IconButton key="drop" icon="x" label="Descartar lo dictado" onClick={() => { stop(); box.current?.focus(); }} />
              : <IconButton key="mic" icon="mic" label="Dictar" disabled={blocked || running} onClick={mic} />}
            {recording
              ? <IconButton key="end" autoFocus icon="check" label="Terminar de dictar" className="main-act" onClick={mic} />
              : running
              ? <IconButton key="stop" icon="stop" label="Parar" className="main-act halt" onClick={stop} />
              : <IconButton key="send" icon="send" label="Enviar" className="main-act" disabled={blocked || !(text.trim() || chips.some((c) => c.status === "ok"))} onClick={send} />}
          </div>
        </div>
      </div>
    </div>
  );
}
