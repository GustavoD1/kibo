import { Fragment, useEffect, useState } from "react";
import { api } from "./api";
import { Icon } from "./icons";

const KIND: Record<string, [string, string]> = { "+": ["created", "nuevo"], "~": ["changed", "modificado"], "-": ["deleted", "borrado"] };

/** Project files (relative paths). `changes` are answer strings like "~app/views.py". */
export default function FileTree({ chat, changes, refresh }: { chat: string; changes: string[]; refresh: number }) {
  const [files, setFiles] = useState<string[]>([]);
  const [error, setError] = useState("");
  useEffect(() => {
    let live = true;
    api<{ files: string[] }>(`/api/chats/${chat}/tree`)
      .then((t) => { if (live) { setFiles(t.files); setError(""); } })
      .catch((e) => { if (live) { setFiles([]); setError(e instanceof Error ? e.message : "No se pudo leer la carpeta"); } });
    return () => { live = false; };
  }, [chat, refresh]);
  const mark = new Map<string, string>();
  for (const c of changes) if (KIND[c[0]]) mark.set(c.slice(1), c[0]); else if (c[0] === "=") mark.delete(c.slice(1)); // undone
  // deleted files are gone from the listing: add them back so the mark is visible
  const all = [...new Set([...files, ...[...mark].filter(([, m]) => m === "-").map(([p]) => p)])].sort();
  const dirs: string[] = [];
  return (
    <aside className="ftree" aria-label="Archivos de la carpeta">
      <h3><Icon name="folder" size={14} /> Archivos</h3>
      {error && <p className="err" role="alert">{error}</p>}
      <ul>
        {all.map((p) => {
          const parts = p.split("/"), name = parts.pop()!, dir = parts.join("/");
          const head = dir && !dirs.includes(dir) ? (dirs.push(dir), <li key={`d:${dir}`} className="fdir" style={{ paddingLeft: 4 }}>{dir}/</li>) : null;
          const [kind, word] = KIND[mark.get(p) ?? ""] ?? [];
          return (
            <Fragment key={p}>
              {head}
              <li data-mark={kind} style={{ paddingLeft: dir ? 14 : 4 }} title={p}>
                <span>{name}</span>{kind && <span className="fmark"> {mark.get(p)}<span className="sr"> {word}</span></span>}
              </li>
            </Fragment>
          );
        })}
      </ul>
    </aside>
  );
}
