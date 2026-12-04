import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import type { BackendHealth } from "@/components/docpilot/use-backend-health";
import { cn } from "@/lib/utils";

export type StatusKind = BackendHealth["state"];

const TONE: Record<StatusKind, string> = {
  checking: "bg-muted-foreground",
  degraded: "bg-warning",
  offline: "bg-destructive",
  online: "bg-success",
};

/**
 * Quiet API status indicator. Uses a static semantic dot with a brief
 * crossfade on state transitions—no infinite looping pulses or orbits.
 */
export function StatusDot({
  className,
  kind,
}: {
  checkedAt?: number;
  className?: string;
  kind: StatusKind;
}) {
  const reduce = useReducedMotion();

  return (
    <span
      aria-hidden="true"
      className={cn("relative grid size-4 shrink-0 place-items-center", className)}
    >
      <AnimatePresence initial={false} mode="wait">
        <motion.span
          animate={{ opacity: 1 }}
          className={cn("size-2 rounded-full", TONE[kind])}
          exit={{ opacity: 0 }}
          initial={{ opacity: 0 }}
          key={kind}
          transition={{ duration: reduce ? 0 : 0.16, ease: [0.22, 1, 0.36, 1] }}
        />
      </AnimatePresence>
    </span>
  );
}
