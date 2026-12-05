import { vi } from 'vitest';
import {
  JevCache,
  type ChatRequest,
  type DecisionProvider,
  type EmbeddingProvider,
  type Scope,
  type Policy,
} from '@chaqchase/jev-cache-core';
import { MemoryStore } from '@chaqchase/jev-cache-stores';
import { answer } from '../bench/fixtures.js';

export { answer };

export const request = (text = 'Hello'): ChatRequest => ({
  model: 'test-model',
  messages: [{ role: 'user', content: text }],
});

export const scope: Scope = {
  application: 'test',
  user: 'alice',
  dataVersion: '1',
  upstream: 'http://upstream.test/v1',
};

export function setup(policy: Partial<Policy> = {}) {
  const store = new MemoryStore();
  const embed = vi.fn(async () => ({ vector: [1, 0], inputTokens: 5 }));
  const evaluate = vi.fn<DecisionProvider['evaluate']>(async ({ candidates }) => ({
    model: 'test-jev',
    inputTokens: 10,
    decisions: candidates.map((c) => ({ candidateId: c.id, reuseProbability: 0.999 })),
  }));
  const embedding: EmbeddingProvider = {
    model: 'test-embedding',
    dimensions: 2,
    embed,
  };
  const verifier: DecisionProvider = { model: 'test-jev', evaluate };
  const cache = new JevCache({
    store,
    audit: store,
    embedding,
    verifier,
    policy: { mode: 'serve', ...policy },
  });
  const compute = vi.fn(async () => ({ ...answer('Hello from upstream'), model: 'test-model' }));

  return {
    store,
    embedding,
    verifier,
    cache,
    compute,
    embed,
    evaluate,
  };
}
