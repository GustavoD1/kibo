import { useEffect, useRef, type KeyboardEvent, type ReactNode } from "react";
import { createPortal } from "react-dom";
import "./core.css";

const FOCUSABLE = "input, textarea, select, button:not([disabled]), [role=tab]";

/** Modal shell: focus moves in (first field), Tab is trapped, Esc closes, focus returns on unmount. */
export default function Dialog({ title, onClose, wide, children }: { title: string; onClose: () => void; wide?: boolean; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const back = document.activeElement as HTMLElement | null;
    const b = box.current!;
    (b.querySelector<HTMLElement>("input, textarea, select") ?? b.querySelector<HTMLElement>(FOCUSABLE) ?? b).focus();
    return () => back?.focus?.();
  }, []);
  const keys = (e: KeyboardEvent) => {
    if (e.key === "Escape") { e.stopPropagation(); onClose(); return; }
    if (e.key !== "Tab") return;
    const f = [...box.current!.querySelectorAll<HTMLElement>(FOCUSABLE)];
    if (!f.length) { e.preventDefault(); return; }
    const first = f[0], last = f[f.length - 1];
    if (e.shiftKey && (document.activeElement === first || document.activeElement === box.current)) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  };
  // outside the page: its column width must not reach the scrim
  return createPortal(
    <div className="scrim" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div ref={box} className={`dlg${wide ? " wide" : ""}`} role="dialog" aria-modal="true" aria-labelledby="dlg-t" tabIndex={-1} onKeyDown={keys}>
        <h2 id="dlg-t">{title}</h2>
        {children}
      </div>
    </div>, document.body);
}
