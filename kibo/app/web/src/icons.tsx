import type { ReactNode } from "react";

/** One stroke like the logo's. `k` is the band: the second stroke every icon of ours is tied with. */
const k = (d: string) => <path className="k" d={d} />;
const thumb = <><path d="M7.6 10.6 11 4a2 2 0 0 1 2.8 2.3L13 9.6h4.8a2 2 0 0 1 2 2.3l-.9 5.8a2 2 0 0 1-2 1.7H7.6z" />{k("M4 10.6v8.8")}</>;

const P = {
  chev: <path d="M7 10l5 5 5-5" />,
  x: <path d="M6 6l12 12M18 6 6 18" />,
  dots: <><circle cx="6" cy="12" r="1.2" /><circle cx="12" cy="12" r="1.2" /><circle cx="18" cy="12" r="1.2" /></>,
  write: <><path d="M4.5 19.5v-3.6L15.4 5a2 2 0 0 1 2.8 0l.8.8a2 2 0 0 1 0 2.8L8.1 19.5z" />{k("M13 19.5h7.5")}</>,
  search: <><circle cx="10.5" cy="10.5" r="6.5" />{k("M15.4 15.4 20 20")}</>,
  today: <><path d="M6.5 15a5.5 5.5 0 0 1 11 0M12 4.5v1.6M4.4 8.2l1.2 1M19.6 8.2l-1.2 1" />{k("M3 19h18")}</>,
  projects: <><path d="M3.5 17.5v-11A1.5 1.5 0 0 1 5 5h4.2l2 2.5H19A1.5 1.5 0 0 1 20.5 9v8.5A1.5 1.5 0 0 1 19 19H5a1.5 1.5 0 0 1-1.5-1.5z" />{k("M3.5 12h17")}</>,
  team: <><circle cx="12" cy="12" r="8.5" /><path d="M9 15h.8M14.2 15h.8" />{k("M4 10.2h16")}</>,
  skills: <><path d="M12 3l2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5z" />{k("M12 12h.01")}</>,
  proposals: <><path d="M5 5a1.5 1.5 0 0 1 1.5-1.5h8L19 8v11a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 5 19z" />{k("M8.8 13.4l2.3 2.3 4.2-4.6")}</>,
  settings: <><path d="M4 8h8M19 8h1M4 16h1M12 16h8" /><circle className="k" cx="15.5" cy="8" r="2.7" /><circle className="k" cx="8.5" cy="16" r="2.7" /></>,
  plus: <path d="M12 5v14M5 12h14" />,
  mic: <><rect x="9" y="3" width="6" height="11" rx="3" />{k("M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3")}</>,
  send: <path d="M12 19V5.5M6 11.3l6-6 6 6" />,
  stop: <rect x="7" y="7" width="10" height="10" rx="2" fill="currentColor" />,
  speaker: <><path d="M4 9.5v5h3.5l4.5 4v-13l-4.5 4z" />{k("M15.5 9.2a4 4 0 0 1 0 5.6M18.2 6.6a7.6 7.6 0 0 1 0 10.8")}</>,
  copy: <><rect x="8.5" y="8.5" width="11" height="11" rx="2" />{k("M5.6 15.5a1.5 1.5 0 0 1-1.1-1.4V6A1.5 1.5 0 0 1 6 4.5h8.1a1.5 1.5 0 0 1 1.4 1.1")}</>,
  check: <path d="M5 12.5l4.5 4.5L19 7.5" />,
  good: thumb,
  bad: <g transform="rotate(180 12 12)">{thumb}</g>,
} satisfies Record<string, ReactNode>;

export type IconName = keyof typeof P;

export function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  return <svg viewBox="0 0 24 24" width={size} height={size} className="icon" aria-hidden="true">{P[name]}</svg>;
}

type BtnProps = React.ButtonHTMLAttributes<HTMLButtonElement> & { icon: IconName; label: string };

/** A button that is only its icon: the name goes to the screen reader and to the tooltip. */
export const IconButton = ({ icon, label, className = "", ...rest }: BtnProps) => (
  <button type="button" className={`ib ${className}`} aria-label={label} title={label} {...rest}><Icon name={icon} /></button>
);
