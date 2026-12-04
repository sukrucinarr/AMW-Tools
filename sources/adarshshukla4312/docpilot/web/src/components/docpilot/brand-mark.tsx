import { cn } from "@/lib/utils";

/**
 * The DocPilot mark: two brackets, which is a citation, around one highlighted
 * line of filing text. Colours come from the --brand-* tokens, so the tile is
 * ink in light mode and a raised ink in dark mode. `pulse` runs the highlight
 * between the two filing lines while an answer is being written.
 */
export function BrandMark({
  className,
  pulse = false,
  size,
}: {
  className?: string;
  pulse?: boolean;
  size: number;
}) {
  return (
    <svg
      aria-hidden="true"
      className={cn("shrink-0", className)}
      height={size}
      viewBox="0 0 64 64"
      width={size}
    >
      <rect height="64" rx="16" style={{ fill: "var(--brand-tile)" }} width="64" />
      <path
        d="M24 17H18V47H24M40 17H46V47H40"
        fill="none"
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeWidth="4.5"
        style={{ stroke: "var(--brand-frame)" }}
      />
      <path
        d="M26 23H38M26 41H34"
        fill="none"
        opacity=".35"
        strokeLinecap="round"
        strokeWidth="2.5"
        style={{ stroke: "var(--brand-frame)" }}
      />
      <rect
        className={cn(pulse && "brand-scan")}
        height="7"
        rx="3.5"
        style={{ fill: "var(--brand-passage)" }}
        width="14"
        x="25"
        y="28.5"
      />
    </svg>
  );
}
