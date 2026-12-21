import type { ReactNode } from "react";

const P: Record<string, ReactNode> = {
  chev: <path d="M7 10l5 5 5-5" />,
  x: <path d="M6 6l12 12M18 6 6 18" />,
  dots: <><circle cx="6" cy="12" r="1.2" /><circle cx="12" cy="12" r="1.2" /><circle cx="18" cy="12" r="1.2" /></>,
};

export type IconName = keyof typeof P;

export function Icon({ name, label, size = 17 }: { name: IconName; label?: string; size?: number }) {
  return (
    <svg
      viewBox="0 0 24 24"
      width={size}
      height={size}
      className="icon"
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    >
      {P[name]}
    </svg>
  );
}
