import { beforeAll, afterAll, it, expect, describe } from 'vitest';
import { RedisStore } from '@chaqchase/jev-cache-stores';
import { JevCache, namespaceFor } from '@chaqchase/jev-cache-core';
import { setup, request, scope, answer } from './helpers.js';

const url = process.env.TEST_REDIS_URL;

describe.skipIf(!url)('Redis Search integration', () => {
  const prefix = 'jev_test_' + Date.now();
  const store = new RedisStore(url!, 2, prefix);
  const s = setup();
  const cache = new JevCache({
    ...s.cache.options,
    store,
    audit: store,
    policy: { mode: 'serve' },
  });
  beforeAll(() => store.connect());
  afterAll(() => store.close());
  it('retrieves a small partition without vectors and respects invalidation', async () => {
    const direct = new JevCache({
      ...s.cache.options,
      store,
      policy: {
        mode: 'serve',
        directCandidateLimit: 3,
        decisionCacheSize: 10,
      },
    });
    const directScope = { ...scope, user: 'direct-test' };
    await direct.getOrCompute({
      request: request('small original'),
      scope: directScope,
      compute: s.compute,
    });
    const hit = await direct.lookup(request('small paraphrase'), directScope);
    expect(hit.status).toBe('semantic-hit');
    expect(hit.embeddingCalled).toBe(false);
    expect(await store.partitionEntries(hit.partition, 4)).toHaveLength(1);
    await store.invalidate(namespaceFor(directScope));
    expect((await direct.lookup(request('small paraphrase'), directScope)).status).toBe('miss');
  });
  it('rejects an existing index with incompatible embedding dimensions', async () => {
    const other = new RedisStore(url!, 3, prefix);
    try {
      await expect(other.connect()).rejects.toThrow('configuration differs');
    } finally {
      await other.close();
    }
  });
  it('stores a response and returns it across cache instances', async () => {
    await cache.getOrCompute({
      request: request('Redis exact'),
      scope,
      compute: s.compute,
    });
    const other = new JevCache({
      ...s.cache.options,
      store,
      policy: { mode: 'serve' },
    });
    expect((await other.lookup(request('Redis exact'), scope)).status).toBe('exact-hit');
  });
  it('retrieves vectors with partition filtering', async () => {
    await cache.getOrCompute({
      request: request('Vector old'),
      scope: { ...scope, user: 'vector-user' },
      compute: s.compute,
    });
    const result = await cache.lookup(request('Vector new'), { ...scope, user: 'vector-user' });
    expect(result.status).toBe('semantic-hit');
    expect(
      (await cache.lookup(request('Vector new'), { ...scope, user: 'different-user' })).selected,
    ).toBeUndefined();
  });
  it('atomically rejects late namespace and entry writes', async () => {
    const tx = await cache.lookup(request('race'), scope);
    await store.invalidate(namespaceFor(scope));
    await cache.complete(tx, answer('outdated'));
    expect(await store.getExact(tx.exactKey)).toBeNull();
    await cache.getOrCompute({
      request: request('delete race'),
      scope,
      compute: s.compute,
    });
    const second = await cache.lookup(request('delete race'), scope);
    await store.delete(second.selected!.id);
    await cache.complete(second, answer('old'));
    expect(await store.getExact(second.exactKey)).toBeNull();
  });
  it('persists audit labels and lists bounded events', async () => {
    const events = await store.decisions(2);
    expect(events).toHaveLength(2);
    await store.label({
      decisionId: events[0].id,
      candidateId: 'fixture',
      label: 'uncertain',
      at: Date.now(),
    });
    expect((await store.labels())[0].label).toBe('uncertain');
  });
});
