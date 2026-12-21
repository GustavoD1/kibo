import type { ReactNode } from "react";

/** The ninja's head, dyed in one colour with the slot cut out; the band is the only red. */
function HeadShape({ hood, slot, band }: { hood: string; slot: string; band: string }) {
  return (
    <>
      <path d="M97 40q15-8 24 5" stroke={band} strokeWidth="9" fill="none" />
      <path d="M95 45q14 7 13 26" stroke={band} strokeWidth="9" fill="none" />
      <circle cx="54" cy="58" r="50" fill={hood} />
      <path d="M9.500 35.500h89q4 8 5 14.500H4.700q1.300-7.500 4.800-14.500z" fill={band} />
      <rect x="17" y="57" width="74" height="24" rx="12" fill={slot} />
      <rect x="30" y="65" width="18" height="8" rx="4" fill={hood} />
      <rect x="60" y="65" width="18" height="8" rx="4" fill={hood} />
    </>
  );
}

export const Head = ({ size, on = "bg" }: { size: number; on?: "bg" | "cloth" }) => (
  <svg className="head" width={(size * 124) / 108} height={size} viewBox="0 2 124 108" aria-hidden="true">
    <HeadShape hood="currentColor" slot={on === "cloth" ? "var(--cloth)" : "var(--bg)"} band={on === "cloth" ? "var(--cloth-band)" : "var(--band)"} />
  </svg>
);

/** «kib» and the head as the «o». */
export const Wordmark = () => <span className="wordmark" role="img" aria-label="Kibo"><span aria-hidden="true">kib</span><Head size={27} on="cloth" /></span>;

/* Emblems: solid discs with the figure cut out, from traditional kamon. F is the figure, on a 64 × 64 disc. */
const F: Record<string, ReactNode> = {
  pine: <><path d="M32 9a9 9 0 0 1 9 8 7 7 0 0 1 3 13H20a7 7 0 0 1 3-13 9 9 0 0 1 9-8z" /><path d="M20 33h24a8 8 0 0 1 8 13H12a8 8 0 0 1 8-13z" /><path d="M29 46h6v9h-6z" /></>,
  diamonds: <><path d="M32 9l11 10.500L32 30 21 19.500zM32 34l11 10.500L32 55 21 44.500zM19.500 21.500L30.500 32l-11 10.500L8.500 32zM44.500 21.500l11 10.500-11 10.500L33.500 32z" /></>,
  bars: <path d="M15 16h34v8H15zM9 28h46v8H9zM15 40h34v8H15z" />,
  comma: <path d="M32 11a16 16 0 1 0 5 31.200C35 48 29 52 21 53c17 4 31-8 31-24A18.500 18.500 0 0 0 32 11z" />,
  fan: <><path d="M32 54L8 27A33 33 0 0 1 56 27z" /><path d="M32 54L20 18M32 54L32 13M32 54L44 18" stroke="var(--disc)" strokeWidth="3" /></>,
  moons: <><path d="M29 12a20 20 0 0 0 0 40 24 24 0 0 1 0-40z" /><path d="M35 12a20 20 0 0 1 0 40 24 24 0 0 0 0-40z" /></>,
  square: <><path d="M15 13h9v29h27v9H15z" /><path d="M32 15h17v17H32z" /></>,
  letter: <><path d="M12 19h40v27H12z" /><path d="M12 19l20 16 20-16M12 46l14-15M52 46L38 31" stroke="var(--disc)" strokeWidth="3" fill="none" /></>,
  well: <path d="M20 10h7v10h10V10h7v10h10v7H44v10h10v7H44v10h-7V44H27v10h-7V44H10v-7h10V27H10v-7h10zM27 27v10h10V27z" fillRule="evenodd" />,
  eye: <path d="M32 10a22 22 0 1 0 0 44 22 22 0 0 0 0-44zm0 10a12 12 0 1 1 0 24 12 12 0 0 1 0-24z" fillRule="evenodd" />,
};
const WHO: [RegExp, string][] = [
  [/bonsai/i, "pine"], [/gemma/i, "diamonds"], [/qwen/i, "bars"], [/apple|neural|^npu$/i, "comma"], [/claude/i, "fan"],
  [/gemini/i, "moons"], [/open ?code/i, "square"], [/codex/i, "well"], [/gpt|mano/i, "letter"],
];

/** Which emblem an AI wears, from its label or key. */
export const emblemOf = (who: string) => (/^kibo/i.test(who) ? "head" : WHO.find(([re]) => re.test(who))?.[1] ?? "eye");

export function Emblem({ who, size = 32 }: { who: string; size?: number }) {
  const k = emblemOf(who);
  if (k === "head") return <span className="emblem" data-emblem={k}><Head size={size * 0.82} /></span>;
  return (
    <svg className="emblem" data-emblem={k} width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
      <circle cx="32" cy="32" r="32" fill="var(--disc)" />
      <g fill="var(--fig)">{F[k]}</g>
    </svg>
  );
}
