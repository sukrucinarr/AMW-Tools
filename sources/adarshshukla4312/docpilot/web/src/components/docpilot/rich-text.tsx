import { Fragment, type ReactNode } from "react";

/** **bold** runs and [n] citation markers. */
const TOKEN = /(\*\*[^*\n]+\*\*|\[\d{1,2}\])/;
/** Chunk IDs such as [NVDA-2026-7-0012]. The API streams them before it numbers them. */
const CHUNK_ID = /\s*\[[A-Z]{1,5}-\d{4}-[0-9A-Z]{1,3}-\d{4}\]/g;
const BULLET = /^[-•]\s+/;

type Group = { type: "list"; items: string[] } | { type: "para"; lines: string[] };

/** Removes chunk IDs from text that is still streaming. */
export function stripChunkIds(text: string): string {
  return text.replace(CHUNK_ID, "");
}

/** Turns the LaTeX the model sometimes writes into plain text, so formulas read as sentences. */
export function tidyMath(text: string): string {
  return text
    .replace(/\\\[|\\\]|\\\(|\\\)/g, "")
    // "billion [1]." reads as "billion[1]." so the citation chip sits against the word.
    .replace(/ +(\[\d{1,2}\])/g, "$1")
    .replace(/\\frac\{([^{}]+)\}\{([^{}]+)\}/g, "($1) / ($2)")
    .replace(/\\times/g, "×")
    .replace(/\\approx/g, "≈")
    .replace(/\\text\{([^{}]*)\}/g, "$1")
    .replace(/\\%/g, "%")
    .replace(/[ \t]+\n/g, "\n");
}

function groupLines(text: string): Group[] {
  const groups: Group[] = [];
  let current: Group | null = null;
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line) {
      current = null;
      continue;
    }
    if (BULLET.test(line)) {
      if (current?.type !== "list") {
        current = { type: "list", items: [] };
        groups.push(current);
      }
      current.items.push(line.replace(BULLET, ""));
    } else {
      if (current?.type !== "para") {
        current = { type: "para", lines: [] };
        groups.push(current);
      }
      current.lines.push(line);
    }
  }
  return groups;
}

/**
 * Renders an answer: paragraphs, bullet lists, **bold**, and [n] citation
 * chips. `trailing` sits at the end of the last paragraph, e.g. a caret while
 * the answer streams in.
 */
export function RichText({
  onCite,
  text,
  trailing,
}: {
  onCite?: (index: number) => void;
  text: string;
  trailing?: ReactNode;
}) {
  const groups = groupLines(tidyMath(text));
  return (
    <div className="flex flex-col gap-3">
      {groups.map((group, i) =>
        group.type === "list" ? (
          <ul className="flex flex-col gap-2" key={i}>
            {group.items.map((item, j) => (
              <li className="flex items-start gap-3" key={j}>
                <span
                  aria-hidden="true"
                  className="mt-[0.65em] size-1 shrink-0 rounded-full bg-muted-foreground"
                />
                <span className="min-w-0 text-pretty">{renderInline(item, onCite)}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-pretty" key={i}>
            {group.lines.map((line, j) => (
              <Fragment key={j}>
                {j > 0 && <br />}
                {renderInline(line, onCite)}
              </Fragment>
            ))}
            {i === groups.length - 1 ? trailing : null}
          </p>
        ),
      )}
    </div>
  );
}

function renderInline(line: string, onCite?: (index: number) => void): ReactNode[] {
  return line.split(TOKEN).map((part, i) => {
    if (!part) return null;
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return (
        <strong className="font-medium text-foreground" key={i}>
          {part.slice(2, -2)}
        </strong>
      );
    }
    const cite = /^\[(\d{1,2})\]$/.exec(part);
    if (cite) {
      return <CiteChip index={Number(cite[1])} key={i} onCite={onCite} />;
    }
    return <Fragment key={i}>{part}</Fragment>;
  });
}

function CiteChip({ index, onCite }: { index: number; onCite?: (index: number) => void }) {
  return (
    <button
      aria-label={`Show source ${index}`}
      className="ml-1 inline-flex h-[18px] min-w-[18px] items-center justify-center rounded-sm bg-accent px-1 align-baseline font-mono font-medium text-[11px] text-accent-foreground tabular-nums transition-colors duration-150 ease-[cubic-bezier(0.22,1,0.36,1)] hover:bg-primary hover:text-primary-foreground focus-visible:outline-2 focus-visible:outline-ring"
      onClick={() => onCite?.(index)}
      type="button"
    >
      {index}
    </button>
  );
}
