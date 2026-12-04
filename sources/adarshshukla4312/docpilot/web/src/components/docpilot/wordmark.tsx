import { WORDMARK } from "@/components/docpilot/brand-paths";
import { cn } from "@/lib/utils";

/**
 * The DocPilot wordmark, set in outlined Inter: "Doc" in the heavy weight and
 * "Pilot" in the medium. It uses the current text colour, so colour it with a
 * text-* class.
 */
export function Wordmark({ className, height }: { className?: string; height: number }) {
  return (
    <svg
      aria-label="DocPilot"
      className={cn("shrink-0 overflow-visible", className)}
      height={height}
      role="img"
      style={{ width: height * WORDMARK.aspect }}
      viewBox={WORDMARK.viewBox}
    >
      <path d={WORDMARK.doc} fill="currentColor" />
      <path d={WORDMARK.pilot} fill="currentColor" />
    </svg>
  );
}
