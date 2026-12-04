import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useCallback, useEffect, useRef, useState } from "react";
import { toAnswerData } from "@/components/docpilot/answer-turn";
import { ChatView } from "@/components/docpilot/chat-view";
import { FIXTURE_CONVERSATIONS } from "@/components/docpilot/fixtures";
import { Sidebar } from "@/components/docpilot/sidebar";
import type { AssistantTurn, Conversation, Turn } from "@/components/docpilot/types";
import { useBackendHealth } from "@/components/docpilot/use-backend-health";
import { useFilings } from "@/components/docpilot/use-filings";
import { ApiError, type DocPilotMode, fetchConversations, persistConversation, streamQuery } from "@/lib/docpilot-api";

type Theme = "light" | "dark";
const THEME_KEY = "docpilot-theme";

function makeId(prefix: string): string {
  return `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`;
}

function clock(): string {
  return new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

/** The conversation title is the question itself, whole. Long titles wrap instead of being cut. */
function titleFrom(question: string): string {
  return question.replace(/\s+/g, " ").trim();
}

/** Light or dark, remembered between visits. Starts from the system setting the first time. */
function useTheme(): [Theme, () => void] {
  const [theme, setTheme] = useState<Theme>(() => {
    try {
      const stored = window.localStorage.getItem(THEME_KEY);
      if (stored === "light" || stored === "dark") return stored;
    } catch {
      // Storage is unavailable: fall back to the system setting.
    }
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  });

  useEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark");
    try {
      window.localStorage.setItem(THEME_KEY, theme);
    } catch {
      // Not persisted; the theme still applies for this visit.
    }
  }, [theme]);

  const toggle = useCallback(() => {
    setTheme((current) => (current === "dark" ? "light" : "dark"));
  }, []);

  return [theme, toggle];
}

/**
 * The whole app: conversations, the active one, the answer mode, and the
 * request lifecycle (send, stream, stop, retry). The layout is a sidebar on
 * wide screens and a slide-in drawer on phones.
 */
export function DocPilotApp() {
  const [conversations, setConversations] = useState<Conversation[]>(FIXTURE_CONVERSATIONS);
  const [activeId, setActiveId] = useState<string>(FIXTURE_CONVERSATIONS[0]?.id ?? "");
  const [mode, setMode] = useState<DocPilotMode>("auto");
  const [busy, setBusy] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [theme, toggleTheme] = useTheme();
  const health = useBackendHealth();
  const filings = useFilings();
  const reduceMotion = useReducedMotion();
  const controllerRef = useRef<AbortController | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchConversations<Conversation>().then((loaded) => {
      if (cancelled || !loaded || loaded.length === 0) return;
      setConversations(loaded);
      setActiveId((current) =>
        loaded.some((c) => c.id === current) ? current : loaded[0].id,
      );
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const active = conversations.find((conversation) => conversation.id === activeId) ?? conversations[0];

  const patchAssistant = useCallback(
    (
      conversationId: string,
      turnId: string,
      patch: (turn: AssistantTurn) => AssistantTurn,
      persist = false,
    ) => {
      setConversations((list) =>
        list.map((conversation) => {
          if (conversation.id !== conversationId) return conversation;
          const updated: Conversation = {
            ...conversation,
            turns: conversation.turns.map((turn: Turn) =>
              turn.kind === "assistant" && turn.id === turnId ? patch(turn) : turn,
            ),
          };
          if (persist) void persistConversation(updated);
          return updated;
        }),
      );
    },
    [],
  );

  const runStream = useCallback(
    (conversationId: string, turnId: string, question: string, selectedMode: DocPilotMode) => {
      const controller = new AbortController();
      controllerRef.current = controller;
      setBusy(true);
      patchAssistant(conversationId, turnId, (turn) => ({
        ...turn,
        status: "pending",
        steps: [],
        partial: "",
        answer: null,
        error: null,
      }));

      streamQuery(
        { question, mode: selectedMode },
        {
          onStep: (message) =>
            patchAssistant(conversationId, turnId, (turn) => ({
              ...turn,
              steps: [...turn.steps, message],
            })),
          onToken: (token) =>
            patchAssistant(conversationId, turnId, (turn) => ({
              ...turn,
              status: "streaming",
              partial: turn.partial + token,
            })),
          onFinal: (response) =>
            patchAssistant(
              conversationId,
              turnId,
              (turn) => ({
                ...turn,
                status: "done",
                partial: "",
                answer: toAnswerData(response),
              }),
              true,
            ),
        },
        controller.signal,
      )
        .catch((error: unknown) => {
          // A stop has already marked the turn; only real failures are shown here.
          if (controller.signal.aborted) return;
          const message =
            error instanceof ApiError
              ? error.message
              : "Something went wrong while answering. Try again.";
          patchAssistant(
            conversationId,
            turnId,
            (turn) => ({
              ...turn,
              status: "error",
              error: message,
            }),
            true,
          );
        })
        .finally(() => {
          if (controllerRef.current === controller) {
            controllerRef.current = null;
            setBusy(false);
          }
        });
    },
    [patchAssistant],
  );

  const send = useCallback(
    (text: string) => {
      if (busy || !active) return;
      const conversationId = active.id;
      const now = clock();
      const userTurn: Turn = { kind: "user", id: makeId("u"), text, time: now };
      const assistantId = makeId("a");
      const assistantTurn: Turn = {
        kind: "assistant",
        id: assistantId,
        time: now,
        question: text,
        mode,
        status: "pending",
        steps: [],
        partial: "",
        answer: null,
        error: null,
      };
      setConversations((list) =>
        list.map((conversation) => {
          if (conversation.id !== conversationId) return conversation;
          const updated: Conversation = {
            ...conversation,
            title: conversation.turns.length === 0 ? titleFrom(text) : conversation.title,
            turns: [...conversation.turns, userTurn, assistantTurn],
          };
          void persistConversation(updated);
          return updated;
        }),
      );
      runStream(conversationId, assistantId, text, mode);
    },
    [active, busy, mode, runStream],
  );

  const retry = useCallback(
    (turnId: string) => {
      if (busy || !active) return;
      const turn = active.turns.find((candidate) => candidate.id === turnId);
      if (!turn || turn.kind !== "assistant") return;
      runStream(active.id, turn.id, turn.question, turn.mode);
    },
    [active, busy, runStream],
  );

  const stop = useCallback(() => {
    const controller = controllerRef.current;
    if (!controller) return;
    controllerRef.current = null;
    controller.abort();
    setBusy(false);
    setConversations((list) =>
      list.map((conversation) => {
        const hasActive = conversation.turns.some(
          (turn) => turn.kind === "assistant" && (turn.status === "pending" || turn.status === "streaming"),
        );
        if (!hasActive) return conversation;
        const updated: Conversation = {
          ...conversation,
          turns: conversation.turns.map((turn) =>
            turn.kind === "assistant" && (turn.status === "pending" || turn.status === "streaming")
              ? { ...turn, status: "stopped" as const }
              : turn,
          ),
        };
        void persistConversation(updated);
        return updated;
      }),
    );
  }, []);

  const newChat = () => {
    setDrawerOpen(false);
    // Reuse an empty conversation rather than piling up blank ones.
    if (active && active.turns.length === 0) return;
    const id = makeId("c");
    setConversations((list) => [{ id, title: "New chat", group: "Today", turns: [] }, ...list]);
    setActiveId(id);
  };

  const select = (id: string) => {
    setActiveId(id);
    setDrawerOpen(false);
  };

  // Escape closes the drawer; the drawer is the only modal surface.
  useEffect(() => {
    if (!drawerOpen) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setDrawerOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [drawerOpen]);

  // Leaving the page cancels any answer still streaming.
  useEffect(() => () => controllerRef.current?.abort(), []);

  const sidebar = (
    <Sidebar
      activeId={active.id}
      conversations={conversations}
      filings={filings}
      health={health}
      onNewChat={newChat}
      onSelect={select}
      onToggleTheme={toggleTheme}
      theme={theme}
    />
  );

  return (
    <div className="flex h-dvh w-full overflow-hidden bg-background text-foreground">
      <aside className="hidden w-[264px] shrink-0 border-sidebar-border border-r bg-sidebar md:block">
        {sidebar}
      </aside>

      <AnimatePresence>
        {drawerOpen && (
          <>
            <motion.div
              aria-hidden="true"
              animate={{ opacity: 1 }}
              className="fixed inset-0 z-40 bg-foreground/25 md:hidden"
              exit={{ opacity: 0 }}
              initial={{ opacity: 0 }}
              key="scrim"
              onClick={() => setDrawerOpen(false)}
              transition={{ duration: reduceMotion ? 0 : 0.2, ease: [0.22, 1, 0.36, 1] }}
            />
            <motion.aside
              animate={{ x: 0 }}
              aria-label="Conversations"
              aria-modal="true"
              className="fixed inset-y-0 left-0 z-50 w-[264px] max-w-[85vw] border-sidebar-border border-r bg-sidebar md:hidden"
              exit={{ x: "-100%" }}
              initial={{ x: "-100%" }}
              key="drawer"
              role="dialog"
              transition={{ duration: reduceMotion ? 0 : 0.28, ease: [0.22, 1, 0.36, 1] }}
            >
              {sidebar}
            </motion.aside>
          </>
        )}
      </AnimatePresence>

      <main className="flex min-w-0 flex-1 flex-col">
        <ChatView
          busy={busy}
          conversation={active}
          mode={mode}
          onModeChange={setMode}
          onOpenSidebar={() => setDrawerOpen(true)}
          onRetry={retry}
          onSend={send}
          onStop={stop}
        />
      </main>
    </div>
  );
}
