import { useEffect, useRef, useState, type CSSProperties, type KeyboardEvent } from "react";
import { Icon } from "./icons";

export type ChatAction = "rename" | "archive" | "save" | "delete";

/** «⋯» next to a chat in the sidebar: a small menu, fixed to the viewport so the chat list never clips it. */
export default function ChatMenu({ title, archived, onPick }: { title: string; archived: boolean; onPick: (a: ChatAction) => void }) {
  const [pos, setPos] = useState<CSSProperties | null>(null);
  const btn = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const close = (focus = true) => { setPos(null); if (focus) btn.current?.focus(); };
  useEffect(() => {
    if (!pos) return;
    menu.current?.querySelector<HTMLElement>("[role=menuitem]")?.focus();
    const away = (e: MouseEvent) => {
      if (!menu.current?.contains(e.target as Node) && !btn.current?.contains(e.target as Node)) close(false);
    };
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, [pos]);
  const toggle = () => {
    if (pos) return close();
    const r = btn.current!.getBoundingClientRect();
    const up = r.bottom + 170 > innerHeight; // near the bottom of the window: open upwards
    setPos({ left: Math.max(8, r.right - 180), ...(up ? { bottom: innerHeight - r.top + 4 } : { top: r.bottom + 4 }) });
  };
  const pick = (a: ChatAction) => { close(false); onPick(a); };
  const keys = (e: KeyboardEvent) => {
    const items = [...menu.current!.querySelectorAll<HTMLElement>("[role=menuitem]")];
    const i = items.indexOf(document.activeElement as HTMLElement);
    if (e.key === "Escape" || e.key === "Tab") { e.preventDefault(); e.stopPropagation(); close(); }
    else if (e.key === "ArrowDown") { e.preventDefault(); items[(i + 1) % items.length].focus(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); items[(i - 1 + items.length) % items.length].focus(); }
  };
  const item = (a: ChatAction, label: string, cls = "") =>
    <button role="menuitem" className={cls} onClick={() => pick(a)}>{label}</button>;
  return (
    <>
      <button ref={btn} className="cm-b" aria-label={`Opciones de ${title}`} aria-haspopup="menu" aria-expanded={!!pos} onClick={toggle}>
        <Icon name="dots" size={15} />
      </button>
      {pos && (
        <div ref={menu} role="menu" aria-label={`Opciones de ${title}`} className="cm-m" style={pos} onKeyDown={keys}>
          {item("rename", "Renombrar")}
          {item("archive", archived ? "Desarchivar" : "Archivar")}
          {item("save", "Guardar en memoria")}
          {item("delete", "Eliminar", "danger")}
        </div>
      )}
    </>
  );
}
