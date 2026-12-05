export type Mode = 'shadow' | 'serve' | 'off';

export type CacheStatus =
  'exact-hit' | 'semantic-hit' | 'shadow-hit' | 'miss' | 'bypass' | 'error-fallback';

export interface Message {
  role: string;
  content: unknown;
  [key: string]: unknown;
}

export interface ChatRequest {
  model: string;
  messages: Message[];
  stream?: boolean;
  stream_options?: { include_usage?: boolean; [key: string]: unknown };
  [key: string]: unknown;
}

export interface Usage {
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
}

export interface ChatResponse {
  id: string;
  object: string;
  created: number;
  model: string;
  choices: {
    index: number;
    message: {
      role: string;
      content: string | null;
      refusal?: string | null;
      [key: string]: unknown;
    };
    finish_reason: string | null;
    [key: string]: unknown;
  }[];
  usage?: Usage;
  [key: string]: unknown;
}

export interface Scope {
  application: string;
  user?: string;
  dataVersion: string;
  upstream: string;
  shared?: boolean;
}

export interface Policy {
  mode: Mode;
  version: string;
  ttlMs: number;
  threshold: number;
  topK: number;
  directCandidateLimit: number;
  decisionCacheSize: number;
  minSemanticCompletionTokens: number;
  rejectNumericChanges: boolean;
  lookupTimeoutMs: number;
  maxSemanticBytes: number;
  maxResponseBytes: number;
  retainPayloads: boolean;
}

export const defaultPolicy: Policy = {
  mode: 'shadow',
  version: '1',
  ttlMs: 300_000,
  threshold: 0.99,
  topK: 3,
  directCandidateLimit: 0,
  decisionCacheSize: 0,
  minSemanticCompletionTokens: 0,
  rejectNumericChanges: false,
  lookupTimeoutMs: 1500,
  maxSemanticBytes: 24_000,
  maxResponseBytes: 1_048_576,
  retainPayloads: false,
};

export interface Version {
  generation: number;
  revision: number;
}

export interface CacheEntry {
  id: string;
  namespace: string;
  partition: string;
  exactKey: string;
  version: Version;
  request: ChatRequest;
  response: ChatResponse;
  createdAt: number;
  expiresAt: number;
  vector?: number[];
}

export interface CandidateRetriever {
  search(partition: string, vector: number[], limit: number): Promise<CacheEntry[]>;
}

export interface CacheStore extends CandidateRetriever {
  version(namespace: string, exactKey: string): Promise<Version>;
  partitionEntries?(partition: string, limit: number): Promise<CacheEntry[]>;
  getExact(exactKey: string): Promise<CacheEntry | null>;
  get(id: string): Promise<CacheEntry | null>;
  put(entry: CacheEntry): Promise<boolean>;
  delete(id: string): Promise<void>;
  invalidate(namespace: string): Promise<void>;
  entries(limit?: number): Promise<CacheEntry[]>;
}

export interface EmbeddingResult {
  vector: number[];
  inputTokens?: number;
}

export interface EmbeddingProvider {
  readonly model: string;
  readonly dimensions: number;
  embed(text: string, signal?: AbortSignal): Promise<EmbeddingResult>;
}

export interface CandidateDecision {
  candidateId: string;
  reuseProbability: number;
}

export interface DecisionResult {
  decisions: CandidateDecision[];
  model: string;
  inputTokens?: number;
  outputTokens?: number;
}

export interface DecisionProvider {
  readonly model: string;
  evaluate(
    input: { request: ChatRequest; candidates: CacheEntry[] },
    signal?: AbortSignal,
  ): Promise<DecisionResult>;
}

export interface DecisionRecord {
  id: string;
  at: number;
  application: string;
  namespace: string;
  model: string;
  mode: Mode;
  status: CacheStatus;
  reason?: string;
  policyVersion: string;
  verifierModel: string;
  threshold: number;
  candidateId?: string;
  probability?: number;
  candidates: { id: string; probability?: number; ageMs: number }[];
  lookupMs: number;
  durationMs: number;
  upstreamUsage?: Usage;
  avoidedUsage?: Usage;
  hypotheticalUsage?: Usage;
  embeddingTokens?: number;
  verifierTokens?: number;
  verifierOutputTokens?: number;
  embeddingCalled: boolean;
  verifierCalled: boolean;
  upstreamCalled: boolean;
  error?: string;
  payload?: {
    request: ChatRequest;
    candidates: { id: string; request: ChatRequest; response: ChatResponse }[];
  };
}

export type Label = 'reusable' | 'not-reusable' | 'uncertain';

export interface LabelRecord {
  decisionId: string;
  candidateId: string;
  label: Label;
  at: number;
}

export interface AuditStore {
  record(event: DecisionRecord): Promise<void>;
  decisions(limit?: number): Promise<DecisionRecord[]>;
  label(value: LabelRecord): Promise<void>;
  labels(): Promise<LabelRecord[]>;
}

export interface Transaction {
  id: string;
  startedAt: number;
  request: ChatRequest;
  scope: Scope;
  namespace: string;
  exactKey: string;
  partition: string;
  version?: Version;
  status: CacheStatus;
  reason?: string;
  selected?: CacheEntry;
  decisions: CandidateDecision[];
  candidates: CacheEntry[];
  vector?: number[];
  lookupMs: number;
  embeddingTokens?: number;
  verifierTokens?: number;
  verifierOutputTokens?: number;
  embeddingCalled: boolean;
  verifierCalled: boolean;
  cacheable: boolean;
  semantic: boolean;
  signal?: AbortSignal;
}
