import { List } from "@phosphor-icons/react";
import { useEffect, useMemo, useRef } from "react";
import { AssistantTurnView } from "@/components/docpilot/answer-view";
import { Composer } from "@/components/docpilot/composer";
import { EmptyState } from "@/components/docpilot/empty-state";
import type { Conversation, Turn, UserTurn } from "@/components/docpilot/types";
import type { DocPilotMode } from "@/lib/docpilot-api";

/** Rough prompt overhead for the system prompt and tool definitions. */
const SYSTEM_TOKENS = 1800;
const CONTEXT_WINDOW = 128_000;

function formatTokens(count: number): string {
  return count >= 1000 ? `${(count / 1000).toFixed(count >= 10_000 ? 0 : 1)}k` : String(count);
}

/** A rough count of what this conversation has put into the model's context. */
function estimateTokens(turns: Turn[]): number {
  let chars = 0;
  for (const turn of turns) {
    if (turn.kind === "user") {
      chars += turn.text.length;
    } else {
      chars += (turn.answer?.text.length ?? 0) + turn.partial.length;
    }
  }
  return SYSTEM_TOKENS + Math.round(chars / 4);
}

type ChatViewProps = {
  busy: boolean;
  conversation: Conversation;
  mode: DocPilotMode;
  onModeChange: (mode: DocPilotMode) => void;
  onOpenSidebar: () => void;
  onRetry: (turnId: string) => void;
  onSend: (text: string) => void;
  onStop: () => void;
};

/** The conversation: header, thread and composer. All three share one centred column, so their edges line up. */
export function ChatView({
  busy,
  conversation,
  mode,
  onModeChange,
  onOpenSidebar,
  onRetry,
  onSend,
  onStop,
}: ChatViewProps) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const lastConversationId = useRef(conversation.id);
  const turns = conversation.turns;
  const last = turns.at(-1);
  // Changes while an answer streams, so the thread follows the newest text.
  const progress =
    last?.kind === "assistant" ? `${last.status}:${last.partial.length}:${last.steps.length}` : "";

  useEffect(() => {
    const element = scrollRef.current;
    if (!element) return;
    if (lastConversationId.current !== conversation.id) {
      lastConversationId.current = conversation.id;
      element.scrollTo({ top: 0 });
      return;
    }
    if (busy) {
      element.scrollTo({ top: element.scrollHeight });
    }
  }, [conversation.id, turns.length, progress, busy]);

  const used = useMemo(() => estimateTokens(turns), [turns]);
  const count = turns.length;

  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col">
      <header className="border-border border-b bg-background py-3">
        <div className="mx-auto flex w-full max-w-[48rem] items-center gap-3 px-6">
          <button
            aria-label="Open conversations"
            className="-ml-2 grid size-9 shrink-0 place-items-center rounded-lg text-muted-foreground transition-colors duration-150 ease-[cubic-bezier(0.22,1,0.36,1)] hover:bg-muted hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring md:hidden"
            onClick={onOpenSidebar}
            type="button"
          >
            <List aria-hidden="true" size={18} />
          </button>
          <div className="min-w-0 flex-1">
            <h1 className="text-balance font-medium text-[15px] leading-6 text-foreground">
              {conversation.title}
            </h1>
            <p className="font-mono text-[12px] leading-4 text-muted-foreground tabular-nums">
              {count === 0 ? "No messages yet" : `${count} ${count === 1 ? "message" : "messages"}`}
              {" · 5 filings"}
            </p>
          </div>
          <span
            className="shrink-0 font-mono text-[12px] text-muted-foreground tabular-nums"
            title="Tokens in this conversation"
          >
            {formatTokens(used)} / {formatTokens(CONTEXT_WINDOW)}
          </span>
        </div>
      </header>

      <div
        aria-busy={busy || undefined}
        className="min-h-0 flex-1 overflow-y-auto"
        ref={scrollRef}
      >
        <div className="mx-auto flex min-h-full w-full max-w-[48rem] flex-col gap-8 px-6 py-6">
          {turns.length === 0 ? (
            <EmptyState onPick={onSend} />
          ) : (
            turns.map((turn) =>
              turn.kind === "user" ? (
                <UserMessage key={turn.id} turn={turn} />
              ) : (
                <AssistantTurnView key={turn.id} onRetry={onRetry} turn={turn} />
              ),
            )
          )}
        </div>
      </div>

      <div className="border-border border-t bg-background py-3">
        <div className="mx-auto w-full max-w-[48rem] px-6">
          <Composer
            busy={busy}
            mode={mode}
            onModeChange={onModeChange}
            onSend={onSend}
            onStop={onStop}
          />
          <p className="mt-2 text-center text-[12px] leading-4 text-muted-foreground">
            Answers come from five SEC 10-K filings — verify against the cited passages
          </p>
        </div>
      </div>
    </div>
  );
}

function UserMessage({ turn }: { turn: UserTurn }) {
  return (
    <div className="flex flex-col items-end gap-1">
      <div className="max-w-[85%] break-words rounded-xl rounded-br-sm border border-border bg-card px-4 py-3 text-[15px] leading-6 text-foreground">
        {turn.text}
      </div>
      <time className="font-mono text-[12px] leading-4 text-muted-foreground tabular-nums">
        {turn.time}
      </time>
    </div>
  );
}
