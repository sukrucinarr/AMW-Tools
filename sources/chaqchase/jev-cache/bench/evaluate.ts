import { readFile } from 'node:fs/promises';
import {
  cosine,
  hash,
  type CacheEntry,
  type ChatRequest,
  type ChatResponse,
  type DecisionProvider,
  type EmbeddingProvider,
  JevCache,
} from '@chaqchase/jev-cache-core';
import { MemoryStore } from '@chaqchase/jev-cache-stores';
import { fixtures } from './fixtures.js';

export interface Prediction {
  id: string;
  split: string;
  category: string;
  reusable: boolean;
  exact: boolean;
  similarity: number;
  probability: number;
  latencyMs: number;
  embeddingTokens?: number;
  jevTokens?: number;
}

export function report(rows: Prediction[], threshold: number, vectorThreshold = 0.85) {
  const strategies = {
    'no-cache': (_r: Prediction) => false,
    'exact-only': (r: Prediction) => r.exact,
    'embedding-only': (r: Prediction) => r.exact || r.similarity >= vectorThreshold,
    'jev-verified': (r: Prediction) => r.exact || r.probability >= threshold,
  };

  return Object.fromEntries(
    Object.entries(strategies).map(([name, accept]) => {
      let tp = 0,
        fp = 0,
        fn = 0,
        tn = 0;
      for (const row of rows) {
        if (accept(row)) {
          if (row.reusable) tp++;
          else fp++;
        } else {
          if (row.reusable) fn++;
          else tn++;
        }
      }

      return [
        name,
        {
          samples: rows.length,
          trueHits: tp,
          falseHits: fp,
          falseMisses: fn,
          trueMisses: tn,
          precision: tp + fp ? tp / (tp + fp) : null,
          recall: tp + fn ? tp / (tp + fn) : null,
          incorrectReuseRate: tp + fp ? fp / (tp + fp) : null,
          callsAvoided: tp + fp,
          hitRate: rows.length ? (tp + fp) / rows.length : null,
        },
      ];
    }),
  );
}

export async function evaluate(
  embedding: EmbeddingProvider,
  verifier: DecisionProvider,
  options: { live: boolean; maxRequests: number; model?: string; threshold?: number },
) {
  let calls = 0;
  const reserve = () => {
    if (calls >= options.maxRequests) throw new Error('Evaluation request budget exhausted');
    calls++;
  };
  const predictions: Prediction[] = [];
  for (const fixture of fixtures) {
    const start = performance.now(),
      request = { ...fixture.request, model: options.model ?? fixture.request.model },
      cachedRequest = { ...fixture.cachedRequest, model: request.model };
    reserve();
    const oldVector = await embedding.embed(JSON.stringify(cachedRequest.messages));
    reserve();
    const newVector = await embedding.embed(JSON.stringify(request.messages));
    const candidate: CacheEntry = {
      id: fixture.id,
      namespace: 'fixture',
      partition: 'fixture',
      exactKey: hash(cachedRequest),
      version: { generation: 0, revision: 0 },
      request: cachedRequest,
      response: fixture.cachedResponse,
      createdAt: Date.now(),
      expiresAt: Date.now() + 300000,
      vector: oldVector.vector,
    };
    reserve();
    const decision = await verifier.evaluate({ request, candidates: [candidate] });
    predictions.push({
      id: fixture.id,
      category: fixture.category,
      split: fixture.split,
      reusable: fixture.reusable,
      exact: hash(cachedRequest) === hash(request),
      similarity: cosine(oldVector.vector, newVector.vector),
      probability: decision.decisions[0].reuseProbability,
      latencyMs: performance.now() - start,
      embeddingTokens:
        oldVector.inputTokens !== undefined && newVector.inputTokens !== undefined
          ? oldVector.inputTokens + newVector.inputTokens
          : undefined,
      jevTokens: decision.inputTokens,
    });
  }
  const threshold = options.threshold ?? 0.99;

  return {
    kind: options.live ? 'live-pair-evaluation' : 'offline-simulation',
    warning: options.live
      ? 'Small curated dataset; not a production accuracy guarantee.'
      : 'Rule-based simulation. Not Jev accuracy, latency, or cost measurements.',
    at: new Date().toISOString(),
    models: { embedding: embedding.model, verifier: verifier.model },
    calls,
    threshold,
    vectorThreshold: 0.85,
    netSavings: null,
    netSavingsNote:
      'Pair verification alone does not establish real upstream costs; use chronological replay and application usage.',
    tune: report(
      predictions.filter((r) => r.split === 'tune'),
      threshold,
    ),
    heldOut: report(
      predictions.filter((r) => r.split === 'test'),
      threshold,
    ),
    predictions,
  };
}

export function tune(predictions: Prediction[], maxFalseHitRate = 0.01) {
  const training = predictions.filter((r) => r.split === 'tune');
  if (!training.length) throw new Error('No tuning split present');
  const sweep = [0.5, 0.8, 0.9, 0.95, 0.97, 0.98, 0.99, 0.995, 0.999, 1].map((threshold) => ({
    threshold,
    ...report(training, threshold)['jev-verified'],
  }));
  const selected = sweep.find(
    (row) => row.precision !== null && row.incorrectReuseRate! <= maxFalseHitRate,
  );

  return {
    split: 'tune',
    maxFalseHitRate,
    selectedThreshold: selected?.threshold ?? null,
    sweep,
    warning:
      'Empirical fixture threshold only. Validate on an independent held-out dataset before deployment.',
  };
}

/** Chronological replay uses recorded upstream responses and explicit reuse labels, never a generated answer as a judge. */
export async function replay(
  path: string,
  embedding: EmbeddingProvider,
  verifier: DecisionProvider,
) {
  const rows = (await readFile(path, 'utf8'))
    .trim()
    .split('\n')
    .filter(Boolean)
    .map(
      (line) =>
        JSON.parse(line) as {
          id: string;
          request: ChatRequest;
          response: ChatResponse;
          reusableWith: string[];
        },
    );
  const store = new MemoryStore(),
    cache = new JevCache({
      store,
      embedding,
      verifier,
      policy: { mode: 'serve' },
    }),
    origins = new Map<string, string>();
  let falseHits = 0,
    hits = 0;
  const decisions = [];
  for (const row of rows) {
    if (!row.id || !row.request || !row.response || !Array.isArray(row.reusableWith))
      throw new Error('Invalid replay row');
    const result = await cache.getOrCompute({
      request: row.request,
      scope: {
        application: 'replay',
        user: 'fixture-user',
        dataVersion: '1',
        upstream: 'recorded',
      },
      compute: async () => row.response,
    });
    const source = result.cache.selected ? origins.get(result.cache.selected.exactKey) : undefined;
    const hit = ['exact-hit', 'semantic-hit'].includes(result.cache.status);
    if (hit) {
      hits++;
      if (!source || !row.reusableWith.includes(source)) falseHits++;
    } else origins.set(result.cache.exactKey, row.id);
    decisions.push({
      id: row.id,
      status: result.cache.status,
      source,
      correct: !hit || (!!source && row.reusableWith.includes(source)),
    });
  }

  return {
    kind: 'offline-chronological-replay',
    samples: rows.length,
    hits,
    falseHits,
    decisions,
  };
}
