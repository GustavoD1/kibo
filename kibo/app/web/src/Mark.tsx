/** «kibo» in one stroke; the «o» is the ninja: a head, its red band and two eyes. */
export const Wordmark = ({ height = 30 }: { height?: number }) => (
  <svg className="wordmark" height={height} viewBox="0 0 172 68" role="img" aria-label="Kibo" fill="none" stroke="currentColor" strokeWidth="6.5" strokeLinecap="round" strokeLinejoin="round">
    <path d="M5 5v58M29 24L6 46M14 39l17 24M46 25v38M46 8.5v.1M64 5v58" />
    <circle cx="84" cy="44" r="19.5" />
    <circle cx="134" cy="44" r="19.5" />
    <path d="M127.5 49.5h2M138.5 49.5h2" strokeWidth="5" />
    <path d="M115 37h38q9 0 14 7M154 37q7-1 11-6" stroke="var(--tie)" />
  </svg>
);

/** Kibo's face, the «o» of the logo. While it works, the band ties itself over and over. */
export const Face = ({ on = false, size = 26 }: { on?: boolean; size?: number }) => (
  <svg className={`face${on ? " on" : ""}`} width={size} height={size} viewBox="110 20 48 48" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="5" strokeLinecap="round">
    <circle cx="134" cy="44" r="19.5" />
    <path d="M127 50h2M139 50h2" />
    <path className="band" pathLength="1" d="M115 38h38" stroke="var(--tie)" />
  </svg>
);
