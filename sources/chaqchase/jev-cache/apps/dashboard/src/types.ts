export type Usage = { prompt_tokens: number; completion_tokens: number; total_tokens: number };

export type Decision = {
  id: string;
  at: number;
  application: string;
  namespace: string;
  model: string;
  status: string;
  mode: string;
  lookupMs: number;
  durationMs: number;
  reason?: string;
  error?: string;
  policyVersion: string;
  verifierModel: string;
  candidateId?: string;
  probability?: number;
  threshold: number;
  candidates: { id: string; probability?: number; ageMs: number }[];
  upstreamUsage?: Usage;
  avoidedUsage?: Usage;
  hypotheticalUsage?: Usage;
  embeddingTokens?: number;
  verifierTokens?: number;
  verifierOutputTokens?: number;
  embeddingCalled: boolean;
  verifierCalled: boolean;
  upstreamCalled: boolean;
  payload?: { request: unknown; candidates: { id: string; request: unknown; response: unknown }[] };
};

export type Entry = {
  id: string;
  namespace: string;
  model: string;
  createdAt: number;
  expiresAt: number;
};

export type Label = { decisionId: string; candidateId: string; label: string };

export type Summary = {
  requests: number;
  hits: number;
  shadowHits: number;
  hitRate: number;
  upstreamCalls: number;
  tokens: {
    upstream: number | null;
    avoided: number | null;
    hypothetical: number | null;
    embedding: number;
    jev: number;
  };
  costs: {
    upstream: number | null;
    avoided: number | null;
    hypothetical: number | null;
    embedding: number | null;
    jev: number | null;
  };
  estimatedNetSavings: number | null;
  incompleteAccounting: boolean;
  latency: {
    lookupP50: number | null;
    lookupP95: number | null;
    totalP50: number | null;
    totalP95: number | null;
  };
  statuses: Record<string, number>;
  window: { count: number; capacity: number; since: number | null };
};

export const OUTCOMES = [
  'exact-hit',
  'semantic-hit',
  'shadow-hit',
  'miss',
  'bypass',
  'error-fallback',
];
