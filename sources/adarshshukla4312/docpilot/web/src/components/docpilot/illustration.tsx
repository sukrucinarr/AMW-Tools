import { cn } from "@/lib/utils";

/**
 * The empty-state illustration: three filings, the front one with a highlighted
 * line and a citation marker, and a magnifier over the passage. The same drawing
 * as public/brand/illustration-empty.svg, coloured from the --brand-* tokens so
 * it follows the theme.
 */
export function EmptyIllustration({ className }: { className?: string }) {
  return (
    <svg
      aria-hidden="true"
      className={cn("h-auto w-full", className)}
      viewBox="0 0 280 200"
    >
      <rect
        height="120"
        rx="16"
        style={{ fill: "var(--brand-paper-2)" }}
        transform="rotate(-7 131 82)"
        width="150"
        x="56"
        y="22"
      />
      <rect
        height="124"
        rx="16"
        style={{ fill: "var(--brand-paper)", stroke: "var(--brand-rule)" }}
        transform="rotate(3 127 96)"
        width="162"
        x="46"
        y="34"
      />
      <rect
        height="128"
        opacity=".06"
        rx="18"
        style={{ fill: "var(--brand-ink)" }}
        width="164"
        x="72"
        y="52"
      />
      <rect
        height="128"
        rx="18"
        style={{ fill: "var(--brand-paper)", stroke: "var(--brand-rule)" }}
        width="164"
        x="70"
        y="46"
      />
      <rect height="8" rx="4" style={{ fill: "var(--brand-rule)" }} width="104" x="90" y="68" />
      <rect height="8" rx="4" style={{ fill: "var(--brand-rule)" }} width="126" x="90" y="86" />
      <rect height="20" rx="10" style={{ fill: "var(--brand-passage)" }} width="128" x="86" y="101" />
      <rect
        height="4"
        opacity=".7"
        rx="2"
        style={{ fill: "var(--brand-ink)" }}
        width="86"
        x="94"
        y="109"
      />
      <circle cx="224" cy="111" r="8" style={{ fill: "var(--brand-ink)" }} />
      <path
        d="M224 107v8M222 109l2-2"
        fill="none"
        strokeLinecap="round"
        strokeWidth="2"
        style={{ stroke: "var(--brand-paper)" }}
      />
      <rect height="8" rx="4" style={{ fill: "var(--brand-rule)" }} width="96" x="90" y="130" />
      <rect height="8" rx="4" style={{ fill: "var(--brand-rule)" }} width="118" x="90" y="148" />
      <circle
        cx="206"
        cy="150"
        fillOpacity=".3"
        r="26"
        strokeWidth="7"
        style={{ fill: "var(--brand-passage)", stroke: "var(--brand-ink)" }}
      />
      <path
        d="M224 168L244 188"
        strokeLinecap="round"
        strokeWidth="10"
        style={{ stroke: "var(--brand-ink)" }}
      />
    </svg>
  );
}
