import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

/*
 * The three pipeline steps, drawn on a 24 unit grid in the same stroke language as
 * the mark. Same drawings as public/brand/icon-*.svg. Colour with a text-* class.
 */

type IconProps = { className?: string; size?: number };

const stroke = {
  fill: "none",
  stroke: "currentColor",
  strokeLinecap: "round",
  strokeLinejoin: "round",
  strokeWidth: 1.6,
} as const;

function Icon({ children, className, size = 20 }: IconProps & { children: ReactNode }) {
  return (
    <svg
      aria-hidden="true"
      className={cn("shrink-0", className)}
      height={size}
      viewBox="0 0 24 24"
      width={size}
    >
      <g {...stroke}>{children}</g>
    </svg>
  );
}

/** Search: a filing with a lens over it. */
export function SearchIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <path d="M6 3.5h8.5L19 8v12.5H6z" />
      <circle cx="15.5" cy="15.5" r="3.5" />
      <path d="M18 18l2.5 2.5" />
    </Icon>
  );
}

/** Re-rank: passages sorted by length, with one lifted to the top. */
export function RerankIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <path d="M4 7h10M4 12h7M4 17h4" />
      <path d="M18 19V5.5M15.5 8L18 5.5 20.5 8" />
    </Icon>
  );
}

/** Cite: the mark's brackets around a highlighted line. */
export function CiteIcon(props: IconProps) {
  return (
    <Icon {...props}>
      <path d="M8.5 4.5H5v15h3.5M15.5 4.5H19v15h-3.5" />
      <rect fill="currentColor" height="3.5" rx="1.75" stroke="none" width="5" x="9.5" y="10.25" />
    </Icon>
  );
}
