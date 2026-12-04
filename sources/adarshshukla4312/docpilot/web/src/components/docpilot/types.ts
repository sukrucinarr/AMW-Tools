import type { DocPilotMode } from "@/lib/docpilot-api";

/** One cited passage. `index` is the number shown in the answer as [n]. */
export type Citation = {
  index: number;
  chunkId: string;
  ticker: string;
  fiscalYear: number;
  item: string;
  /** Full text of the cited chunk. */
  text: string;
  url: string;
};

export type AnswerMode = "agent" | "rag" | "irrelevant";

/** A finished answer, in the shape the UI renders. */
export type AnswerData = {
  text: string;
  citations: Citation[];
  grounded: boolean;
  latencyMs: number;
  costUsd: number;
  mode: AnswerMode;
  trace: string[];
};

export type TurnStatus = "pending" | "streaming" | "done" | "stopped" | "error";

export type UserTurn = {
  kind: "user";
  id: string;
  text: string;
  time: string;
};

export type AssistantTurn = {
  kind: "assistant";
  id: string;
  time: string;
  question: string;
  mode: DocPilotMode;
  status: TurnStatus;
  /** Progress messages from the API while the answer is produced. */
  steps: string[];
  /** The answer as it streams in. Chunk IDs are still in place until the answer is final. */
  partial: string;
  answer: AnswerData | null;
  error: string | null;
};

export type Turn = UserTurn | AssistantTurn;

export type Conversation = {
  id: string;
  title: string;
  /** Sidebar grouping label, such as "Today". */
  group: string;
  turns: Turn[];
};
