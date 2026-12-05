import { describe, it, expect, vi } from 'vitest';
import { JevCache, canonical, hash, namespaceFor, admissible } from '@chaqchase/jev-cache-core';
import { MemoryStore } from '@chaqchase/jev-cache-stores';
import { setup, request, scope, answer } from './helpers.js';

describe('request identity and eligibility', () => {
  it('canonicalizes object keys without changing arrays or message text', () => {
    expect(canonical({ b: 1, a: 2 })).toBe(canonical({ a: 2, b: 1 }));
    expect(hash(['a', 'b'])).not.toBe(hash(['b', 'a']));
    expect(hash(request(' hi'))).not.toBe(hash(request('hi')));
  });
  it.each([{ tools: [] }, { n: 2 }, { logprobs: true }, { unknown_extension: true }])(
    'bypasses unsupported parameters %j',
    async (params) => {
      const s = setup();
      const tx = await s.cache.lookup({ ...request(), ...params }, scope);
      expect(tx.status).toBe('bypass');
      expect(s.embed).not.toHaveBeenCalled();
    },
  );
  it('bypasses images, tool history, and missing user scope', async () => {
    const s = setup();
    for (const messages of [
      [{ role: 'user', content: [{ type: 'image_url', image_url: { url: 'x' } }] }],
      [{ role: 'tool', content: 'result' }],
    ])
      expect((await s.cache.lookup({ ...request(), messages }, scope)).status).toBe('bypass');
    expect((await s.cache.lookup(request(), { ...scope, user: undefined })).status).toBe('bypass');
  });
  it('permits explicit application-wide sharing', async () => {
    const s = setup();
    expect(
      (
        await s.cache.lookup(request(), {
          ...scope,
          user: undefined,
          shared: true,
        })
      ).status,
    ).toBe('miss');
  });
  it('exact caches JSON formats without verification', async () => {
    const s = setup();
    const r = { ...request(), response_format: { type: 'json_object' } };
    await s.cache.getOrCompute({
      request: r,
      scope,
      compute: s.compute,
    });
    const hit = await s.cache.getOrCompute({
      request: r,
      scope,
      compute: s.compute,
    });
    expect(hit.cache.status).toBe('exact-hit');
    expect(s.embed).not.toHaveBeenCalled();
  });
});

describe('cache behavior', () => {
  it('returns exact hits without embedding or Jev, with new metadata and zero upstream usage', async () => {
    const s = setup();
    const first = await s.cache.getOrCompute({
      request: request(),
      scope,
      compute: s.compute,
    });
    const expires = (await s.store.entries())[0].expiresAt;
    s.embed.mockClear();
    const second = await s.cache.getOrCompute({
      request: request(),
      scope,
      compute: s.compute,
    });
    expect(second.cache.status).toBe('exact-hit');
    expect(second.response.id).not.toBe(first.response.id);
    expect(second.response.usage?.total_tokens).toBe(0);
    expect(s.compute).toHaveBeenCalledTimes(1);
    expect(s.embed).not.toHaveBeenCalled();
    expect(s.evaluate).not.toHaveBeenCalled();
    expect((await s.store.entries())[0].expiresAt).toBe(expires);
  });
  it('verifies complete different histories and does not promote semantic hits', async () => {
    const s = setup();
    const old = {
      ...request(),
      messages: [
        { role: 'user', content: 'I prefer blue' },
        { role: 'assistant', content: 'Okay' },
        { role: 'user', content: 'What did I pick?' },
      ],
    };
    await s.cache.getOrCompute({
      request: old,
      scope,
      compute: s.compute,
    });
    const newer = {
      ...request(),
      messages: [
        { role: 'user', content: 'Blue is my choice' },
        { role: 'user', content: 'Remind me' },
      ],
    };
    const result = await s.cache.getOrCompute({
      request: newer,
      scope,
      compute: s.compute,
    });
    expect(result.cache.status).toBe('semantic-hit');
    expect(s.evaluate.mock.calls[0][0].request.messages).toEqual(newer.messages);
    expect(s.evaluate.mock.calls[0][0].candidates[0].request.messages).toEqual(old.messages);
    expect((await s.store.entries()).length).toBe(1);
  });
  it('stores fresh answers on low-probability misses', async () => {
    const s = setup();
    await s.cache.getOrCompute({
      request: request('old'),
      scope,
      compute: s.compute,
    });
    s.evaluate.mockImplementation(async ({ candidates }) => ({
      model: 'test-jev',
      decisions: candidates.map((c) => ({ candidateId: c.id, reuseProbability: 0.1 })),
    }));
    expect(
      (
        await s.cache.getOrCompute({
          request: request('new'),
          scope,
          compute: s.compute,
        })
      ).cache.status,
    ).toBe('miss');
    expect(s.compute).toHaveBeenCalledTimes(2);
  });
  it.each([
    { application: 'other' },
    { user: 'bob' },
    { dataVersion: '2' },
    { upstream: 'http://other.test' },
  ])('isolates scope %j', async (change) => {
    const s = setup();
    await s.cache.getOrCompute({
      request: request('old'),
      scope,
      compute: s.compute,
    });
    const tx = await s.cache.lookup(request('new'), { ...scope, ...change });
    expect(tx.selected).toBeUndefined();
    expect(s.evaluate).not.toHaveBeenCalled();
  });
  it.each([
    { model: 'different' },
    { temperature: 0.8 },
    {
      messages: [
        { role: 'system', content: 'Different instructions' },
        { role: 'user', content: 'Hello' },
      ],
    },
  ])('isolates generation configuration %j', async (change) => {
    const s = setup();
    await s.cache.getOrCompute({
      request: request(),
      scope,
      compute: s.compute,
    });
    expect((await s.cache.lookup({ ...request(), ...change }, scope)).selected).toBeUndefined();
  });
  it('shadow mode always calls upstream and records a snapshot of old candidates', async () => {
    const s = setup({ mode: 'shadow' });
    await s.cache.getOrCompute({
      request: request(),
      scope,
      compute: s.compute,
    });
    const result = await s.cache.getOrCompute({
      request: request('Hi'),
      scope,
      compute: s.compute,
    });
    expect(result.cache.status).toBe('shadow-hit');
    expect(s.compute).toHaveBeenCalledTimes(2);
    const record = (await s.store.decisions())[0];
    expect(record.hypotheticalUsage?.total_tokens).toBe(70);
    expect(record.avoidedUsage).toBeUndefined();
    expect(record.payload).toBeUndefined();
  });
  it('off and explicit bypass never populate the cache', async () => {
    const s = setup({ mode: 'off' });
    await s.cache.getOrCompute({
      request: request(),
      scope,
      compute: s.compute,
    });
    expect(await s.store.entries()).toHaveLength(0);
    const t = setup();
    await t.cache.getOrCompute({
      request: request(),
      scope,
      compute: t.compute,
      bypass: true,
    });
    expect(await t.store.entries()).toHaveLength(0);
  });
  it('over-budget conversations keep exact caching but skip embedding', async () => {
    const s = setup({ maxSemanticBytes: 10 });
    await s.cache.getOrCompute({
      request: request(),
      scope,
      compute: s.compute,
    });
    expect((await s.cache.lookup(request(), scope)).status).toBe('exact-hit');
    expect(s.embed).not.toHaveBeenCalled();
  });
  it('uses probability then freshness then ID for deterministic candidate selection', async () => {
    const s = setup();
    for (const [id, text, createdAt] of [
      ['b', 'one', 10],
      ['a', 'two', 10],
      ['c', 'three', 5],
    ] as const) {
      const tx = await s.cache.lookup(request(text), scope);
      await s.store.put({
        id,
        namespace: tx.namespace,
        partition: tx.partition,
        exactKey: tx.exactKey,
        version: tx.version!,
        request: request(text),
        response: answer(text),
        createdAt,
        expiresAt: Date.now() + 50000,
        vector: [1, 0],
      });
    }
    const tx = await s.cache.lookup(request('new'), scope);
    expect(tx.selected?.id).toBe('a');
  });
});

describe('expiry, deletion, and invalidation races', () => {
  it('expires entries without extending their lifetime', async () => {
    let now = 100;
    const s = setup();
    const store = new MemoryStore(10, 10, () => now);
    const cache = new JevCache({
      ...s.cache.options,
      store,
      now: () => now,
      policy: { mode: 'serve', ttlMs: 10 },
    });
    await cache.getOrCompute({
      request: request(),
      scope,
      compute: s.compute,
    });
    now = 111;
    expect((await cache.lookup(request(), scope)).selected).toBeUndefined();
  });
  it('prevents a write started before namespace invalidation', async () => {
    const s = setup();
    const tx = await s.cache.lookup(request(), scope);
    await s.store.invalidate(namespaceFor(scope));
    await s.cache.complete(tx, answer('old'));
    expect(await s.store.entries()).toHaveLength(0);
  });
  it('prevents a write started before entry deletion', async () => {
    const s = setup();
    await s.cache.getOrCompute({
      request: request(),
      scope,
      compute: s.compute,
    });
    const tx = await s.cache.lookup(request(), scope);
    await s.store.delete(tx.selected!.id);
    await s.cache.complete(tx, answer('old'));
    expect(await s.store.entries()).toHaveLength(0);
  });
  it('rechecks a selected hit immediately before serving', async () => {
    const s = setup();
    await s.cache.getOrCompute({
      request: request(),
      scope,
      compute: s.compute,
    });
    const tx = await s.cache.lookup(request(), scope);
    await s.store.invalidate(tx.namespace);
    expect(await s.cache.cached(tx)).toBeNull();
    expect(tx.status).toBe('miss');
  });
  it('bounds memory entries and audit records', async () => {
    const store = new MemoryStore(1, 1);
    const s = setup();
    const cache = new JevCache({
      ...s.cache.options,
      store,
      audit: store,
      policy: { mode: 'serve' },
    });
    for (const user of ['a', 'b'])
      await cache.getOrCompute({
        request: request(),
        scope: { ...scope, user },
        compute: s.compute,
      });
    expect(await store.entries()).toHaveLength(1);
    expect(await store.decisions()).toHaveLength(1);
  });
});

describe('failures and admission', () => {
  it.each(['embedding', 'verifier', 'store'])('falls through on %s failure', async (component) => {
    const s = setup();
    await s.cache.getOrCompute({
      request: request('old'),
      scope,
      compute: s.compute,
    });
    if (component === 'embedding') s.embed.mockRejectedValue(new Error('secret'));
    if (component === 'verifier') s.evaluate.mockRejectedValue(new Error('secret'));
    if (component === 'store') vi.spyOn(s.store, 'version').mockRejectedValue(new Error('secret'));
    const result = await s.cache.getOrCompute({
      request: request('new'),
      scope,
      compute: s.compute,
    });
    expect(result.cache.status).toBe('error-fallback');
    expect(result.response.choices[0].message.content).toBe('Hello from upstream');
  });
  it('never serves invalid or missing verifier IDs', async () => {
    const s = setup();
    await s.cache.getOrCompute({
      request: request('old'),
      scope,
      compute: s.compute,
    });
    s.evaluate.mockResolvedValue({
      model: 'test-jev',
      decisions: [{ candidateId: 'invented', reuseProbability: 1 }],
    });
    expect((await s.cache.lookup(request('new'), scope)).status).toBe('error-fallback');
  });
  it('bounds timeouts even for an adapter that ignores cancellation', async () => {
    const s = setup({ lookupTimeoutMs: 20 });
    s.embed.mockImplementation(
      () =>
        new Promise((resolve) => setTimeout(() => resolve({ vector: [1, 0], inputTokens: 1 }), 80)),
    );
    const tx = await s.cache.lookup(request(), scope);
    expect(tx.status).toBe('error-fallback');
    await new Promise((r) => setTimeout(r, 100));
    expect(tx.vector).toBeUndefined();
    expect(tx.status).toBe('error-fallback');
  });
  it('propagates cancellation instead of calling upstream', async () => {
    const s = setup();
    const c = new AbortController();
    c.abort();
    await expect(
      s.cache.getOrCompute({
        request: request(),
        scope,
        compute: s.compute,
        signal: c.signal,
      }),
    ).rejects.toBeDefined();
    expect(s.compute).not.toHaveBeenCalled();
  });
  it('returns a successful generation even when persistence fails', async () => {
    const s = setup();
    vi.spyOn(s.store, 'put').mockRejectedValue(new Error('disk full'));
    const result = await s.cache.getOrCompute({
      request: request(),
      scope,
      compute: s.compute,
    });
    expect(result.response).toBeDefined();
    expect((await s.store.decisions())[0].error).toBe('cache-write-failed');
  });
  it.each(['length', 'content_filter', 'tool_calls'])(
    'does not admit finish reason %s',
    (reason) => {
      const r = answer('x');
      r.choices[0].finish_reason = reason;
      expect(admissible(r, 10000)).toBe(false);
    },
  );
  it('rejects refusals, oversized and malformed outputs', () => {
    const r = answer('x');
    r.choices[0].message.refusal = 'No';
    expect(admissible(r, 10000)).toBe(false);
    expect(admissible(answer('x'.repeat(10000)), 100)).toBe(false);
    expect(admissible({ choices: [] }, 10000)).toBe(false);
  });
});
