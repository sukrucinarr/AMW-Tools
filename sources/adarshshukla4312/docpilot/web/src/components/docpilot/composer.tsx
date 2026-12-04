import { ArrowUp, Square } from "@phosphor-icons/react";
import { type KeyboardEvent, useLayoutEffect, useRef, useState } from "react";
import { ModeSegmented } from "@/components/docpilot/mode-segmented";
import type { DocPilotMode } from "@/lib/docpilot-api";
import { cn } from "@/lib/utils";

/** The API accepts questions up to this length. */
const MAX_QUESTION_CHARS = 1000;

type ComposerProps = {
  busy: boolean;
  mode: DocPilotMode;
  onModeChange: (mode: DocPilotMode) => void;
  onSend: (text: string) => void;
  onStop: () => void;
};

/** The question box. Enter sends, Shift+Enter adds a line, Escape stops a running answer. */
export function Composer({ busy, mode, onModeChange, onSend, onStop }: ComposerProps) {
  const [value, setValue] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  // Grow with the text, up to a limit, then scroll inside.
  useLayoutEffect(() => {
    const element = textareaRef.current;
    if (!element) return;
    element.style.height = "auto";
    element.style.height = `${Math.min(element.scrollHeight, 168)}px`;
  }, [value]);

  const submit = () => {
    const text = value.trim();
    if (!text || busy) return;
    onSend(text);
    setValue("");
  };

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      submit();
    } else if (event.key === "Escape" && busy) {
      onStop();
    }
  };

  const canSend = value.trim().length > 0 && !busy;

  return (
    <div className="rounded-xl border border-border bg-card p-2 transition-colors duration-150 ease-[cubic-bezier(0.22,1,0.36,1)] focus-within:border-ring/60">
      <textarea
        aria-label="Question"
        className="block max-h-[168px] w-full resize-none bg-transparent px-2 pt-1.5 pb-1 text-[15px] leading-6 text-foreground outline-none placeholder:text-muted-foreground"
        maxLength={MAX_QUESTION_CHARS}
        onChange={(event) => setValue(event.target.value)}
        onKeyDown={onKeyDown}
        placeholder="Ask about the five 10-K filings"
        ref={textareaRef}
        rows={1}
        value={value}
      />
      <div className="flex items-center justify-between gap-3 pt-2">
        <ModeSegmented disabled={busy} onChange={onModeChange} value={mode} />
        {busy ? (
          <button
            aria-label="Stop answering"
            className="grid size-8 place-items-center rounded-lg bg-foreground text-background transition-[opacity,transform] duration-150 ease-[cubic-bezier(0.22,1,0.36,1)] hover:opacity-90 focus-visible:outline-2 focus-visible:outline-ring active:scale-[0.98]"
            onClick={onStop}
            type="button"
          >
            <Square aria-hidden="true" size={12} weight="fill" />
          </button>
        ) : (
          <button
            aria-label="Send question"
            className={cn(
              "grid size-8 place-items-center rounded-lg transition-[background-color,color,transform] duration-150 ease-[cubic-bezier(0.22,1,0.36,1)] focus-visible:outline-2 focus-visible:outline-ring active:scale-[0.98]",
              canSend
                ? "bg-primary text-primary-foreground hover:opacity-90"
                : "cursor-not-allowed bg-muted text-muted-foreground active:scale-100",
            )}
            disabled={!canSend}
            onClick={submit}
            type="button"
          >
            <ArrowUp aria-hidden="true" size={16} weight="bold" />
          </button>
        )}
      </div>
    </div>
  );
}
