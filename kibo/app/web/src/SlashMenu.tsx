import { useEffect, useMemo, useState } from "react";
import { api } from "./api";

type Cmd = { name: string; desc: string; kind: "skill" | "command" };
export const SLASH_MENU_ID = "slash-menu";
export const slashOptionId = (name: string) => `slash-opt-${name.slice(1)}`;

/** Lists commands matching `query` (the text starting with "/"). Keys are caught on the document so the textarea keeps focus. */
export default function SlashMenu({ query, core, onPick, onClose, onActive }: {
  query: string; core: boolean; onPick: (name: string) => void; onClose: () => void; onActive: (id: string | undefined) => void;
}) {
  const [all, setAll] = useState<Cmd[]>([]);
  const [i, setI] = useState(0);
  useEffect(() => { api<Cmd[]>(`/api/commands?folder=${core ? 1 : 0}`).then(setAll).catch(() => {}); }, [core]);
  const items = useMemo(() => all.filter((c) => c.name.toLowerCase().startsWith(query.toLowerCase())), [all, query]);
  const cur = Math.min(i, Math.max(items.length - 1, 0));
  useEffect(() => { setI(0); }, [query]);
  useEffect(() => { onActive(items[cur] && slashOptionId(items[cur].name)); }, [items, cur]);
  useEffect(() => () => onActive(undefined), []);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const stop = () => { e.preventDefault(); e.stopPropagation(); };
      if (e.key === "Escape") { stop(); onClose(); }
      else if (!items.length) return;
      else if (e.key === "ArrowDown") { stop(); setI((cur + 1) % items.length); }
      else if (e.key === "ArrowUp") { stop(); setI((cur - 1 + items.length) % items.length); }
      else if (e.key === "Enter" || e.key === "Tab") { stop(); onPick(items[cur].name); }
    };
    document.addEventListener("keydown", key, true);
    return () => document.removeEventListener("keydown", key, true);
  }, [items, cur, onPick, onClose]);
  if (!items.length) return null;
  return (
    <div className="slash" role="listbox" id={SLASH_MENU_ID} aria-label="Comandos">
      {items.map((c, n) => (
        <div key={c.name} id={slashOptionId(c.name)} role="option" aria-selected={n === cur} className="slash-opt"
          onMouseDown={(e) => { e.preventDefault(); onPick(c.name); }}>
          <span className="slash-name">{c.name}</span>
          <span className="dim">{c.desc}</span>
          {c.kind === "skill" && <span className="slash-kind">Habilidad</span>}
        </div>
      ))}
    </div>
  );
}
