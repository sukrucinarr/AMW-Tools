import { MagnifyingGlass, Moon, Plus, Sun } from "@phosphor-icons/react";
import { useMemo, useState } from "react";
import { BrandMark } from "@/components/docpilot/brand-mark";
import { StatusDot } from "@/components/docpilot/status-dot";
import type { Conversation } from "@/components/docpilot/types";
import type { BackendHealth } from "@/components/docpilot/use-backend-health";
import type { Filing, FilingsState } from "@/components/docpilot/use-filings";
import { Wordmark } from "@/components/docpilot/wordmark";
import { cn } from "@/lib/utils";

type SidebarProps = {
  activeId: string;
  conversations: Conversation[];
  filings: FilingsState;
  health: BackendHealth;
  onNewChat: () => void;
  onSelect: (id: string) => void;
  onToggleTheme: () => void;
  theme: "light" | "dark";
};

/** Navigation for the app: new chat, search, conversations, the filings, and the API status. */
export function Sidebar({
  activeId,
  conversations,
  filings,
  health,
  onNewChat,
  onSelect,
  onToggleTheme,
  theme,
}: SidebarProps) {
  const [query, setQuery] = useState("");

  const groups = useMemo(() => {
    const needle = query.trim().toLowerCase();
    const order: string[] = [];
    const byGroup = new Map<string, Conversation[]>();
    for (const conversation of conversations) {
      if (needle && !conversation.title.toLowerCase().includes(needle)) continue;
      const bucket = byGroup.get(conversation.group);
      if (bucket) {
        bucket.push(conversation);
      } else {
        byGroup.set(conversation.group, [conversation]);
        order.push(conversation.group);
      }
    }
    return order.map((name) => ({ name, items: byGroup.get(name) ?? [] }));
  }, [conversations, query]);

  return (
    <div className="flex h-full min-h-0 flex-col gap-4 p-4">
      <div className="flex items-center gap-3 px-1">
        <BrandMark size={28} />
        <div className="min-w-0 flex-1">
          <Wordmark className="text-foreground" height={16} />
          <p className="mt-1 text-[12px] leading-4 text-muted-foreground">SEC 10-K research</p>
        </div>
        <button
          aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
          className="grid size-8 place-items-center rounded-lg text-muted-foreground transition-colors duration-150 ease-[cubic-bezier(0.22,1,0.36,1)] hover:bg-card hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring"
          onClick={onToggleTheme}
          type="button"
        >
          {theme === "dark" ? (
            <Sun aria-hidden="true" size={16} />
          ) : (
            <Moon aria-hidden="true" size={16} />
          )}
        </button>
      </div>

      <div className="flex flex-col gap-2">
        <button
          className="flex h-9 items-center gap-2 rounded-lg border border-border bg-card px-3 font-medium text-[14px] text-foreground transition-[background-color,border-color] duration-150 ease-[cubic-bezier(0.22,1,0.36,1)] hover:border-foreground/20 focus-visible:outline-2 focus-visible:outline-ring"
          onClick={onNewChat}
          type="button"
        >
          <Plus aria-hidden="true" className="shrink-0 text-muted-foreground" size={16} />
          <span>New chat</span>
        </button>

        <label className="flex h-9 items-center gap-2 rounded-lg border border-border bg-background px-3 transition-colors duration-150 ease-[cubic-bezier(0.22,1,0.36,1)] focus-within:border-ring">
          <MagnifyingGlass aria-hidden="true" className="shrink-0 text-muted-foreground" size={16} />
          <input
            aria-label="Search chats"
            className="w-full bg-transparent text-[13px] leading-5 text-foreground outline-none placeholder:text-muted-foreground"
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search chats"
            type="search"
            value={query}
          />
        </label>
      </div>

      <nav
        aria-label="Conversations"
        className="-mr-1 min-h-0 flex-1 overflow-y-auto pr-1"
      >
        {groups.length === 0 && (
          <p className="px-2 text-[13px] leading-5 text-muted-foreground">
            No chats match “{query}”
          </p>
        )}
        {groups.map((group, groupIndex) => (
          <section className={cn(groupIndex > 0 && "mt-6")} key={group.name}>
            <h2 className="mb-2 px-2 font-medium text-[12px] leading-4 text-muted-foreground">
              {group.name}
            </h2>
            <ul className="flex flex-col gap-1">
              {group.items.map((conversation) => {
                const active = conversation.id === activeId;
                return (
                  <li key={conversation.id}>
                    <button
                      aria-current={active ? "true" : undefined}
                      className={cn(
                        "w-full rounded-lg border px-2 py-2 text-left text-[13px] leading-5 transition-[background-color,border-color,color] duration-150 ease-[cubic-bezier(0.22,1,0.36,1)] focus-visible:outline-2 focus-visible:outline-ring",
                        active
                          ? "border-border bg-card font-medium text-foreground"
                          : "border-transparent text-muted-foreground hover:bg-card/60 hover:text-foreground",
                      )}
                      onClick={() => onSelect(conversation.id)}
                      type="button"
                    >
                      {conversation.title}
                    </button>
                  </li>
                );
              })}
            </ul>
          </section>
        ))}
      </nav>

      <FilingsList filings={filings} />
      <StatusCard health={health} />
    </div>
  );
}

function titleCase(name: string): string {
  return name.toLowerCase().replace(/(^|[\s.,&-])([a-z])/g, (_match, lead: string, letter: string) => `${lead}${letter.toUpperCase()}`);
}

function FilingsList({ filings }: { filings: FilingsState }) {
  return (
    <section aria-labelledby="filings-title" className="flex flex-col gap-2 border-border border-t pt-4">
      <h2
        className="flex items-center justify-between px-2 font-medium text-[12px] leading-4 text-muted-foreground"
        id="filings-title"
      >
        <span>Filings</span>
        <span className="font-mono font-normal">Latest 10-K</span>
      </h2>
      {filings.status === "loading" && (
        <p className="px-2 text-[13px] leading-5 text-muted-foreground">Loading filings</p>
      )}
      {filings.status === "error" && (
        <p className="px-2 text-[13px] leading-5 text-muted-foreground">
          Filings appear here once the API is running
        </p>
      )}
      {filings.status === "ready" && (
        <ul className="flex flex-col gap-1">
          {filings.filings.map((filing: Filing) => (
            <li className="flex items-center gap-3 rounded-lg px-2 py-1.5" key={filing.ticker}>
              <span className="grid h-7 min-w-10 shrink-0 place-items-center rounded-md border border-border bg-card px-1.5 font-mono font-medium text-[11px] text-foreground tabular-nums">
                {filing.ticker}
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[13px] leading-5 text-foreground">
                  {titleCase(filing.companyName)}
                </span>
                <span className="block font-mono text-[12px] leading-4 text-muted-foreground tabular-nums">
                  FY{filing.fiscalYear} · {filing.filingDate}
                </span>
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function StatusCard({ health }: { health: BackendHealth }) {
  const stats = health.state === "online" || health.state === "degraded" ? health : null;
  const label =
    health.state === "online"
      ? "API online"
      : health.state === "degraded"
        ? "Index not built"
        : health.state === "offline"
          ? "API offline"
          : "Checking API";
  const detail = stats
    ? `${stats.indexChunks.toLocaleString()} chunks · ${stats.model.split("/").pop() ?? stats.model}`
    : "Start FastAPI on port 8000";

  return (
    <div
      className="flex items-start gap-2.5 rounded-xl border border-border bg-card p-3"
      role="status"
    >
      <StatusDot className="mt-0.5" kind={health.state} />
      <div className="min-w-0">
        <p className="font-medium text-[13px] leading-5 text-foreground">{label}</p>
        <p className="break-words font-mono text-[12px] leading-4 text-muted-foreground tabular-nums">
          {detail}
        </p>
      </div>
    </div>
  );
}
