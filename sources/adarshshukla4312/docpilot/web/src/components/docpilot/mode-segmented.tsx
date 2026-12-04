import { motion, useReducedMotion } from "motion/react";
import type { DocPilotMode } from "@/lib/docpilot-api";
import { cn } from "@/lib/utils";

/** Short labels, so nothing is cut off. The full description is the tooltip. */
const MODE_OPTIONS: { id: DocPilotMode; label: string; hint: string }[] = [
  {
    id: "auto",
    label: "Auto",
    hint: "Routes each question between Agent and Baseline using TypeSafe Jev",
  },
  {
    id: "agent",
    label: "Agent",
    hint: "Plans its searches, grades what it finds, calculates and checks its own answer",
  },
  {
    id: "rag",
    label: "Baseline",
    hint: "One retrieval pass and one answer. Faster and cheaper",
  },
];

/** A two-option switch with a sliding highlight. */
export function ModeSegmented({
  disabled = false,
  onChange,
  value,
}: {
  disabled?: boolean;
  onChange: (mode: DocPilotMode) => void;
  value: DocPilotMode;
}) {
  const reduceMotion = useReducedMotion();

  return (
    <div
      aria-label="Answer mode"
      className="inline-flex items-center rounded-lg bg-muted p-0.5"
      role="radiogroup"
    >
      {MODE_OPTIONS.map((option) => {
        const active = option.id === value;
        return (
          <button
            aria-checked={active}
            className={cn(
              "relative h-7 rounded-md px-3 font-medium text-[13px] transition-colors duration-150 ease-[cubic-bezier(0.22,1,0.36,1)] focus-visible:outline-2 focus-visible:outline-ring focus-visible:outline-offset-2 disabled:cursor-not-allowed disabled:opacity-50",
              active ? "text-foreground" : "text-muted-foreground hover:text-foreground",
            )}
            disabled={disabled}
            key={option.id}
            onClick={() => onChange(option.id)}
            role="radio"
            title={option.hint}
            type="button"
          >
            {active && (
              <motion.span
                className="absolute inset-0 rounded-md border border-border bg-card"
                layoutId="mode-highlight"
                transition={{
                  duration: reduceMotion ? 0 : 0.18,
                  ease: [0.22, 1, 0.36, 1],
                }}
              />
            )}
            <span className="relative">{option.label}</span>
          </button>
        );
      })}
    </div>
  );
}
