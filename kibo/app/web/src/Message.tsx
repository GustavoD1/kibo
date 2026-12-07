import { useEffect, useState } from "react";
import Md from "./Markdown";
import { api, apiBlob, ApiError } from "./api";
import { Icon } from "./icons";
import PlanCard from "./PlanCard";

export type Msg = { role: string; text: string; files?: string[]; meta?: Record<string, any> };

const IMG = /\.(png|jpe?g|gif|webp|heic)$/i;
const isUrl = (s: string) => /^https?:\/\//i.test(s);
const host = (u: string) => { try { return new URL(u).host; } catch { return u; } };
const base = (p: string) => p.split("/").pop()!.replace(/\.md$/, "");

function Attachment({ chatId, name }: { chatId: string; name: string }) {
  const [src, setSrc] = useState<string>();
  const photo = IMG.test(name);
  useEffect(() => {
    if (!photo) return;
    let url: string | undefined;
    let dead = false;
    apiBlob(`/api/chats/${chatId}/files/${encodeURIComponent(name)}`)
      .then((b) => { if (!dead) setSrc((url = URL.createObjectURL(b))); })
      .catch(() => {});
    return () => { dead = true; if (url) URL.revokeObjectURL(url); };
  }, [chatId, name, photo]);
  if (photo && src) return <img className="thumb" src={src} alt={name} />;
  return <span className="fchip"><Icon name={photo ? "photo" : "note"} />{name}</span>;
}

/** A document Kibo made in this chat: «Descargar» asks where (the Mac's «Guardar como») and shows it in Finder. */
function Made({ chatId, name }: { chatId: string; name: string }) {
  const [msg, setMsg] = useState("");
  const get = () => api<{ path?: string; cancelled?: boolean }>(`/api/chats/${chatId}/files/${encodeURIComponent(name)}/download`, { method: "POST" })
    .then((r) => setMsg(r.path ? `Guardado: ${r.path.replace(/^\/Users\/[^/]+/, "~")}` : ""))
    .catch((e) => setMsg(e instanceof ApiError ? e.detail : "No se pudo descargar"));
  return (
    <span className="fchip made">
      <Icon name="note" />{name}
      <button onClick={get}>Descargar</button>
      {msg && <span className="dim" role="status">{msg}</span>}
    </span>
  );
}

function Feedback({ chatId, index, sentiment, onDone }: { chatId: string; index: number; sentiment: "bien" | "mal"; onDone: () => void }) {
  const [text, setText] = useState("");
  const [res, setRes] = useState<{ ok: boolean; message: string }>();
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const r = await api<{ ok: boolean; message: string }>(`/api/chats/${chatId}/feedback`, {
        method: "POST", body: JSON.stringify({ text, sentiment, index }),
      });
      setRes(r);
      if (r.ok) setTimeout(onDone, 1500);
    } catch (err) {
      setRes({ ok: false, message: err instanceof ApiError ? err.detail : "No se pudo enviar" });
    }
  };
  return (
    <form className="fb" onSubmit={submit}>
      <input aria-label={sentiment === "bien" ? "¿Qué te ha gustado?" : "¿Qué cambio?"}
        placeholder={sentiment === "bien" ? "¿Qué te ha gustado?" : "¿Qué cambio?"}
        value={text} onChange={(e) => setText(e.target.value)} autoFocus />
      <button type="submit">Enviar</button>
      {res && <span className={res.ok ? "dim" : "err"} role="status">{res.message}</span>}
    </form>
  );
}

/** Reads this answer aloud; pressing it again while it is being read stops it. */
function ReadAloud({ chatId, index }: { chatId: string; index: number }) {
  const [err, setErr] = useState("");
  const read = () => { setErr(""); api(`/api/chats/${chatId}/speak`, { method: "POST", body: JSON.stringify({ index }) })
    .catch((e) => setErr(e instanceof ApiError ? e.detail : "No se pudo leer")); };
  return <>
    <button aria-label="Leer en voz alta" title="Leer en voz alta (otra vez: parar)" onClick={read}><Icon name="sound" /></button>
    {err && <span className="err" role="alert">{err}</span>}
  </>;
}

export default function Message({ msg, chatId, index }: { msg: Msg; chatId: string; index: number }) {
  const [fb, setFb] = useState<"bien" | "mal" | null>(null);
  if (msg.role === "user") {
    return (
      <div className="msg user">
        <div className="bubble">{msg.text}</div>
        {!!msg.files?.length && <div className="files">{msg.files.map((f) => <Attachment key={f} chatId={chatId} name={f} />)}</div>}
      </div>
    );
  }
  const m = msg.meta ?? {};
  const sources: string[] = m.sources ?? [];
  const links = [...new Set<string>([...(m.urls ?? []), ...sources.filter(isUrl)])];
  const notes = sources.filter((s) => !isUrl(s));
  const meta = [m.model_label, typeof m.seconds === "number" ? `${m.seconds.toFixed(1).replace(".", ",")} s` : ""].filter(Boolean).join(" · ");
  const photo = typeof m.extra === "string" && /foto/i.test(m.extra);
  return (
    <div className="msg kibo">
      {m.plan && <PlanCard plan={m.plan} />}
      <div className="md"><Md text={msg.text} /></div>
      {(notes.length > 0 || links.length > 0) && (
        <div className="srcs">
          {notes.map((s) => <span key={s} className="nchip"><Icon name="note" />{base(s)}</span>)}
          {links.map((u) => <a key={u} href={u} target="_blank" rel="noreferrer">{host(u)}</a>)}
        </div>
      )}
      {(m.warnings ?? []).map((w: string) => <div key={w} className="err">{w}</div>)}
      {!!msg.files?.length && <div className="files">{msg.files.map((f) => <Made key={f} chatId={chatId} name={f} />)}</div>}
      {(m.after ?? []).map((l: { type: string; text: string }, i: number) => (
        <div key={i} className={`after${l.type === "ok" ? "" : " err"}`}>{l.text}</div>
      ))}
      <div className="metaline">
        {meta && <span>{meta}</span>}
        {photo && <span className="pm"><Icon name="photo" label="Con foto" size={14} /></span>}
        {index > 0 && <>
          <button aria-label="Me gusta" aria-pressed={fb === "bien"} onClick={() => setFb(fb === "bien" ? null : "bien")}><Icon name="good" /></button>
          <button aria-label="No me gusta" aria-pressed={fb === "mal"} onClick={() => setFb(fb === "mal" ? null : "mal")}><Icon name="bad" /></button>
        </>}
        {index >= 0 && <ReadAloud chatId={chatId} index={index} />}
        <button aria-label="Copiar" onClick={() => navigator.clipboard.writeText(msg.text)}><Icon name="copy" /> Copiar</button>
      </div>
      {fb && <Feedback key={fb} chatId={chatId} index={index} sentiment={fb} onDone={() => setFb(null)} />}
    </div>
  );
}
