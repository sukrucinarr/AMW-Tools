import {
  ArrowClockwise,
  ArrowSquareOut,
  CaretRight,
  Check,
  CircleNotch,
  Copy,
  ShieldCheck,
  WarningCircle,
} from "@phosphor-icons/react";
import { type ReactNode, useEffect, useState } from "react";
import { BrandMark } from "@/components/docpilot/brand-mark";
import { RichText, stripChunkIds } from "@/components/docpilot/rich-text";
import type { AnswerData, AssistantTurn, Citation } from "@/components/docpilot/types";
import { cn } from "@/lib/utils";

/** Passages longer than this start collapsed, with an explicit control to read the rest. */
const PREVIEW_CHARS = 240;

export function sourceElementId(turnId: string, index: number): string {
  return `source-${turnId}-${index}`;
}

/** Scrolls a source card into view and gives it a brief highlight. */
function revealSource(turnId: string, index: number): void {
  const element = document.getElementById(sourceElementId(turnId, index));
  if (!element) return;
  element.scrollIntoView({ behavior: "smooth", block: "center" });
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  element.animate(
    [{ boxShadow: "0 0 0 2px var(--ring)" }, { boxShadow: "0 0 0 0 transparent" }],
    { duration: 900, easing: "cubic-bezier(0.22, 1, 0.36, 1)" },
  );
}

function retrievalSummary(answer: AnswerData): string | undefined {
  for (const line of answer.trace) {
    const match = /Retrieved (\d+) chunk/.exec(line);
    if (match) return `${match[1]} passages`;
  }
  return undefined;
}

type AssistantTurnViewProps = {
  turn: AssistantTurn;
  onRetry: (turnId: string) => void;
};

/**
 * One assistant turn, in whichever state it is in: working, streaming, done,
 * stopped or failed. Everything sits on the same left axis as the header text.
 */
export function AssistantTurnView({ turn, onRetry }: AssistantTurnViewProps) {
  const [sourcesOpen, setSourcesOpen] = useState(false);
  const running = turn.status === "pending" || turn.status === "streaming";
  const answer = turn.answer;
  const modeLabel =
    turn.mode === "auto"
      ? answer
        ? `Auto · ${
            answer.mode === "irrelevant"
              ? "Off-topic"
              : answer.mode === "agent"
                ? "Agent"
                : "Baseline"
          }`
        : "Auto"
      : turn.mode === "agent"
        ? "Agent"
        : "Baseline";
  const passages = answer ? retrievalSummary(answer) : undefined;
  const thoughtLabel = answer
    ? `Thought for ${(answer.latencyMs / 1000).toFixed(1)} s${passages ? ` · ${passages}` : ""}`
    : "Working on it";

  return (
    <article
      aria-busy={running || undefined}
      aria-label="DocPilot answer"
      className="flex flex-col gap-3"
    >
      <header className="flex items-center gap-2">
        <BrandMark pulse={running} size={24} />
        <span className="font-medium text-[14px] text-foreground">DocPilot</span>
        <span className="font-mono text-[12px] text-muted-foreground">{modeLabel}</span>
        <time className="ml-auto font-mono text-[12px] text-muted-foreground tabular-nums">
          {turn.time}
        </time>
      </header>

      <div className="flex flex-col gap-3 pl-8">
        {running && (
          <>
            <ThoughtTrace label={thoughtLabel} running steps={turn.steps} />
            {turn.partial ? (
              <AnswerCard>
                <RichText text={stripChunkIds(turn.partial)} trailing={<Caret />} />
              </AnswerCard>
            ) : (
              <PendingAnswer />
            )}
          </>
        )}

        {turn.status === "stopped" && (
          <>
            {turn.partial && (
              <AnswerCard>
                <RichText text={stripChunkIds(turn.partial)} />
              </AnswerCard>
            )}
            <p className="text-[13px] text-muted-foreground">Stopped before the answer finished</p>
          </>
        )}

        {turn.status === "error" && (
          <div
            className="flex flex-col items-start gap-3 rounded-xl border border-border bg-card p-4"
            role="alert"
          >
            <p className="text-[14px] leading-6 text-foreground">{turn.error}</p>
            <button
              className="inline-flex h-8 items-center gap-2 rounded-lg border border-border bg-muted px-3 font-medium text-[13px] text-foreground transition-colors duration-150 ease-[cubic-bezier(0.22,1,0.36,1)] hover:border-foreground/20 focus-visible:outline-2 focus-visible:outline-ring"
              onClick={() => onRetry(turn.id)}
              type="button"
            >
              <ArrowClockwise aria-hidden="true" size={16} />
              Try again
            </button>
          </div>
        )}

        {turn.status === "done" && answer && (
          <>
            <ThoughtTrace label={thoughtLabel} running={false} steps={answer.trace} />
            {!answer.grounded && <UnverifiedNotice />}
            <AnswerCard>
              <RichText
                onCite={(index) => {
                  setSourcesOpen(true);
                  window.requestAnimationFrame(() => revealSource(turn.id, index));
                }}
                text={answer.text}
              />
            </AnswerCard>
            {answer.citations.length > 0 && (
              <EvidenceList
                citations={answer.citations}
                onToggle={() => setSourcesOpen((open) => !open)}
                open={sourcesOpen}
                turnId={turn.id}
              />
            )}
            <AnswerMeta answer={answer} />
          </>
        )}
      </div>
    </article>
  );
}

function Caret() {
  return (
    <span
      aria-hidden="true"
      className="ml-1 inline-block h-[1em] w-[2px] translate-y-[2px] rounded-sm bg-foreground align-baseline"
    />
  );
}

function AnswerCard({ children }: { children: ReactNode }) {
  return (
    <div className="rounded-xl border border-border bg-card px-5 py-4 text-[15px] leading-6 text-foreground">
      {children}
    </div>
  );
}

function PendingAnswer() {
  return (
    <div
      aria-hidden="true"
      className="flex flex-col gap-3 rounded-xl border border-border bg-card p-5"
    >
      <span className="h-3 w-[88%] rounded-sm bg-muted" />
      <span className="h-3 w-[72%] rounded-sm bg-muted" />
      <span className="h-3 w-[48%] rounded-sm bg-muted" />
    </div>
  );
}

function ThoughtTrace({
  label,
  running,
  steps,
}: {
  label: string;
  running: boolean;
  steps: string[];
}) {
  const [open, setOpen] = useState(running);

  return (
    <div className="flex flex-col">
      <button
        aria-expanded={open}
        className="inline-flex w-fit items-center gap-1.5 rounded-md text-[13px] leading-5 text-muted-foreground transition-colors duration-150 ease-[cubic-bezier(0.22,1,0.36,1)] hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring"
        onClick={() => setOpen((value) => !value)}
        type="button"
      >
        <CaretRight
          aria-hidden="true"
          className={cn(
            "transition-transform duration-150 ease-[cubic-bezier(0.22,1,0.36,1)]",
            open && "rotate-90",
          )}
          size={14}
        />
        <span>{label}</span>
      </button>
      {open && steps.length > 0 && (
        <ol className="mt-2 ml-1.5 flex flex-col gap-2 border-border border-l pl-4">
          {steps.map((step, i) => {
            const current = running && i === steps.length - 1;
            return (
              <li
                className="flex items-start gap-2 text-[13px] leading-5 text-muted-foreground"
                key={`${i}-${step}`}
              >
                {current ? (
                  <CircleNotch
                    aria-hidden="true"
                    className="mt-0.5 shrink-0 animate-spin text-foreground motion-reduce:animate-none"
                    size={16}
                  />
                ) : (
                  <Check
                    aria-hidden="true"
                    className="mt-0.5 shrink-0 text-success"
                    size={16}
                  />
                )}
                <span>{step}</span>
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}

function UnverifiedNotice() {
  return (
    <div
      className="flex items-start gap-2.5 rounded-xl border border-border bg-card px-4 py-3 text-[13px] leading-5 text-foreground"
      role="note"
    >
      <WarningCircle
        aria-hidden="true"
        className="mt-0.5 shrink-0 text-warning"
        size={16}
      />
      <span>
        The groundedness check did not pass. Check the sources before relying on this answer.
      </span>
    </div>
  );
}

function EvidenceList({
  citations,
  onToggle,
  open,
  turnId,
}: {
  citations: Citation[];
  onToggle: () => void;
  open: boolean;
  turnId: string;
}) {
  return (
    <section aria-label="Sources" className="flex flex-col gap-2">
      <button
        aria-expanded={open}
        className="inline-flex w-fit items-center gap-1.5 rounded-md font-medium text-[13px] leading-5 text-muted-foreground tabular-nums transition-colors duration-150 ease-[cubic-bezier(0.22,1,0.36,1)] hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring"
        onClick={onToggle}
        type="button"
      >
        <CaretRight
          aria-hidden="true"
          className={cn(
            "transition-transform duration-150 ease-[cubic-bezier(0.22,1,0.36,1)]",
            open && "rotate-90",
          )}
          size={14}
        />
        <span>Sources · {citations.length}</span>
      </button>
      {open && (
        <ol className={cn("grid gap-3", citations.length > 1 && "sm:grid-cols-2")}>
          {citations.map((citation) => (
            <li className="min-w-0" key={citation.chunkId}>
              <EvidenceCard citation={citation} id={sourceElementId(turnId, citation.index)} />
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

/** The passage cut at a word boundary, for the collapsed view. */
function previewOf(text: string, limit: number): string {
  if (text.length <= limit) return text;
  const cut = text.slice(0, limit);
  const space = cut.lastIndexOf(" ");
  const trimmed = space > limit * 0.6 ? cut.slice(0, space) : cut;
  return `${trimmed.trimEnd()}…`;
}

function EvidenceCard({ citation, id }: { citation: Citation; id: string }) {
  const [expanded, setExpanded] = useState(false);
  const long = citation.text.length > PREVIEW_CHARS;

  return (
    <article
      className="flex h-full min-w-0 scroll-mt-24 flex-col gap-3 rounded-xl border border-border bg-card p-4 transition-colors duration-150 ease-[cubic-bezier(0.22,1,0.36,1)] hover:border-foreground/20"
      id={id}
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="grid size-5 shrink-0 place-items-center rounded-md bg-accent font-mono font-medium text-[11px] text-accent-foreground tabular-nums">
          {citation.index}
        </span>
        <span className="font-mono text-[12px] leading-4 text-foreground tabular-nums">
          {citation.ticker} · FY{citation.fiscalYear} · Item {citation.item}
        </span>
      </div>
      <PassageText text={expanded || !long ? citation.text : previewOf(citation.text, PREVIEW_CHARS)} />
      <div className="mt-auto flex flex-wrap items-center gap-4 text-[12px] leading-4">
        {long && (
          <button
            aria-expanded={expanded}
            className="font-medium text-foreground underline decoration-border underline-offset-4 transition-colors duration-150 ease-[cubic-bezier(0.22,1,0.36,1)] hover:decoration-foreground focus-visible:outline-2 focus-visible:outline-ring"
            onClick={() => setExpanded((value) => !value)}
            type="button"
          >
            {expanded ? "Show less" : "Read full passage"}
          </button>
        )}
        {citation.url && (
          <a
            className="inline-flex items-center gap-1 text-muted-foreground transition-colors duration-150 ease-[cubic-bezier(0.22,1,0.36,1)] hover:text-foreground"
            href={citation.url}
            rel="noreferrer noopener"
            target="_blank"
          >
            SEC filing
            <ArrowSquareOut aria-hidden="true" size={14} />
          </a>
        )}
      </div>
    </article>
  );
}

/**
 * A filing passage. Table rows (cells separated by " | ") keep a monospace
 * face so the columns still read as a table; prose stays in the body face.
 */
function PassageText({ text }: { text: string }) {
  return (
    <div className="flex flex-col text-pretty text-[13px] leading-5 text-foreground/90">
      {text.split("\n").map((line, i) =>
        line.includes(" | ") ? (
          <span className="break-words font-mono text-[12px] leading-5" key={i}>
            {line}
          </span>
        ) : (
          <span className="break-words" key={i}>
            {line || "\u00a0"}
          </span>
        ),
      )}
    </div>
  );
}

function AnswerMeta({ answer }: { answer: AnswerData }) {
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(false), 1600);
    return () => window.clearTimeout(timer);
  }, [copied]);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(answer.text);
      setCopied(true);
    } catch {
      // Clipboard access is blocked in this context; there is nothing to show.
    }
  };

  return (
    <div className="flex flex-wrap items-center gap-3 font-mono text-[12px] leading-4 text-muted-foreground tabular-nums">
      <span>{(answer.latencyMs / 1000).toFixed(1)} s</span>
      <span aria-hidden="true">·</span>
      <span>${answer.costUsd.toFixed(5)}</span>
      <span aria-hidden="true">·</span>
      {answer.grounded ? (
        <span className="inline-flex items-center gap-1.5 font-sans text-foreground">
          <ShieldCheck aria-hidden="true" className="text-success" size={16} />
          Grounded
        </span>
      ) : (
        <span className="inline-flex items-center gap-1.5 font-sans text-foreground">
          <WarningCircle aria-hidden="true" className="text-warning" size={16} />
          Unverified
        </span>
      )}
      <button
        className="ml-auto inline-flex h-7 items-center gap-1.5 rounded-lg px-2.5 font-sans text-[12px] text-muted-foreground transition-colors duration-150 ease-[cubic-bezier(0.22,1,0.36,1)] hover:bg-muted hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring"
        onClick={copy}
        type="button"
      >
        {copied ? (
          <Check aria-hidden="true" size={14} />
        ) : (
          <Copy aria-hidden="true" size={14} />
        )}
        <span>{copied ? "Copied" : "Copy"}</span>
      </button>
    </div>
  );
}
