import { expect, it } from 'vitest';
import { JevCache, namespaceFor } from '@chaqchase/jev-cache-core';
import { MemoryStore } from '@chaqchase/jev-cache-stores';
import { compactJevState } from '@chaqchase/jev-cache-providers';
import { setup, request, scope, answer } from './helpers.js';

it('preserves complete ordered histories when factoring an identical prefix', () => {
  const prefix = [
    { role: 'system', content: 'Keep  two spaces.\nNever summarize.' },
    { role: 'user', content: 'Earlier context' },
  ];
  const incoming = {
    ...request(),
    messages: [...prefix, { role: 'user', content: 'New question' }],
  };
  const old = {
    ...request(),
    messages: [
      ...prefix,
      { role: 'assistant', content: 'Earlier answer' },
      { role: 'user', content: 'Old question' },
    ],
  };
  const entry = {
    id: 'a',
    namespace: 'n',
    partition: 'p',
    exactKey: 'k',
    version: { generation: 0, revision: 0 },
    request: old,
    response: answer('answer'),
    createdAt: 1,
    expiresAt: 2,
  };
  const state = compactJevState({ request: incoming, candidates: [entry] });
  expect([...state.shared_prefix, ...state.incoming_request.messages]).toEqual(incoming.messages);
  expect([...state.shared_prefix, ...state.candidates[0].request.messages]).toEqual(old.messages);
  expect(state.candidates[0].response).toEqual(entry.response.choices[0].message);
  const differing = compactJevState({
    request: incoming,
    candidates: [{ ...entry, request: request('different first message') }],
  });
  expect(differing.shared_prefix).toEqual([]);
});

it('skips embeddings on cold, exact, and small-partition lookups', async () => {
  const s = setup({ directCandidateLimit: 3, decisionCacheSize: 100 });
  await s.cache.getOrCompute({
    request: request('original'),
    scope,
    compute: s.compute,
  });
  expect(s.embed).not.toHaveBeenCalled();
  expect(s.evaluate).not.toHaveBeenCalled();
  expect((await s.cache.lookup(request('original'), scope)).status).toBe('exact-hit');
  expect((await s.cache.lookup(request('paraphrase'), scope)).status).toBe('semantic-hit');
  expect(s.embed).not.toHaveBeenCalled();
  expect(s.evaluate).toHaveBeenCalledTimes(1);
  const repeat = await s.cache.lookup(request('paraphrase'), scope);
  expect(repeat.status).toBe('semantic-hit');
  expect(repeat.verifierCalled).toBe(false);
  expect(repeat.verifierTokens).toBe(0);
  expect(s.evaluate).toHaveBeenCalledTimes(1);
  expect(await s.store.entries()).toHaveLength(1);
  expect((await s.cache.lookup(request('paraphrase'), { ...scope, user: 'bob' })).status).toBe(
    'miss',
  );
  expect((await s.cache.lookup(request('paraphrase'), { ...scope, dataVersion: '2' })).status).toBe(
    'miss',
  );
});

it('does not reuse remembered decisions after deletion or invalidation', async () => {
  const s = setup({ directCandidateLimit: 3, decisionCacheSize: 10 });
  await s.cache.getOrCompute({
    request: request('original'),
    scope,
    compute: s.compute,
  });
  const tx = await s.cache.lookup(request('paraphrase'), scope);
  await s.store.delete(tx.selected!.id);
  expect(await s.cache.cached(tx)).toBeNull();
  expect((await s.cache.lookup(request('paraphrase'), scope)).status).toBe('miss');
  await s.cache.getOrCompute({
    request: request('original'),
    scope,
    compute: s.compute,
  });
  await s.cache.lookup(request('paraphrase'), scope);
  await s.store.invalidate(namespaceFor(scope));
  expect((await s.cache.lookup(request('paraphrase'), scope)).status).toBe('miss');
});

it('memoized decisions expire with their source and capacity stays bounded', async () => {
  let now = 1000;
  const s = setup();
  const store = new MemoryStore(100, 100, () => now);
  const cache = new JevCache({
    ...s.cache.options,
    store,
    now: () => now,
    policy: {
      mode: 'serve',
      directCandidateLimit: 3,
      decisionCacheSize: 1,
      ttlMs: 10,
    },
  });
  await cache.getOrCompute({
    request: request('old'),
    scope,
    compute: s.compute,
  });
  await cache.lookup(request('new-1'), scope);
  await cache.lookup(request('new-2'), scope);
  await cache.lookup(request('new-1'), scope);
  expect(s.evaluate).toHaveBeenCalledTimes(3);
  now = 1011;
  expect((await cache.lookup(request('new-1'), scope)).status).toBe('miss');
});

it('can retrieve previously unindexed entries after a partition grows', async () => {
  const s = setup({ directCandidateLimit: 2, mode: 'shadow' });
  for (const text of ['a', 'b', 'c'])
    await s.cache.getOrCompute({
      request: request(text),
      scope,
      compute: s.compute,
    });
  const tx = await s.cache.lookup(request('d'), scope);
  expect(tx.candidates.length).toBeGreaterThan(0);
  expect(tx.embeddingCalled).toBe(true);
  expect(tx.embeddingTokens).toBe(20);
  expect((await s.store.entries()).every((e) => e.vector === undefined)).toBe(true);
});

it('gates short or unknown output usage while retaining exact caching', async () => {
  const s = setup({ directCandidateLimit: 3, minSemanticCompletionTokens: 128 });
  await s.cache.getOrCompute({
    request: request('short'),
    scope,
    compute: s.compute,
  });
  const tx = await s.cache.lookup(request('related'), scope);
  expect(tx.status).toBe('miss');
  expect(tx.reason).toBe('semantic-output-budget');
  expect(s.embed).not.toHaveBeenCalled();
  expect(s.evaluate).not.toHaveBeenCalled();
  expect((await s.cache.lookup(request('short'), scope)).status).toBe('exact-hit');
});

it('rechecks cached proofs if a store replaces content under the same ID', async () => {
  const s = setup({ directCandidateLimit: 3, decisionCacheSize: 10 });
  await s.cache.getOrCompute({
    request: request('original'),
    scope,
    compute: s.compute,
  });
  const tx = await s.cache.lookup(request('paraphrase'), scope);
  await s.store.put({ ...tx.selected!, response: answer('different answer') });
  await s.cache.lookup(request('paraphrase'), scope);
  expect(s.evaluate).toHaveBeenCalledTimes(2);
});
