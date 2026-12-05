import { afterEach, it, expect, vi } from 'vitest';
import OpenAI from 'openai';
import { JevCacheClient } from '@chaqchase/jev-cache-sdk';
import { replayStream, type ChatRequest } from '@chaqchase/jev-cache-core';
import { createServer } from '../apps/proxy/src/server.js';
import { configSchema } from '../apps/proxy/src/config.js';
import { setup, request, answer } from './helpers.js';

const servers: Awaited<ReturnType<typeof createServer>>[] = [];

afterEach(async () => {
  await Promise.all(servers.splice(0).map((s) => s.app.close()));
});

async function server(fetcher?: typeof fetch, mode: 'serve' | 'shadow' = 'serve') {
  const s = setup();
  const upstream = vi.fn<typeof fetch>(
    fetcher ??
      (async (_url, init) => {
        const r = JSON.parse(String(init?.body)) as ChatRequest;
        const output = { ...answer('Hello 👋 from upstream'), model: 'test-model' };

        return r.stream
          ? new Response([...replayStream(output, !!r.stream_options?.include_usage)].join(''), {
              headers: { 'content-type': 'text/event-stream' },
            })
          : Response.json(output);
      }),
  );
  const config = configSchema.parse({
    store: { type: 'memory' },
    embedding: { model: 'embed', dimensions: 2 },
    applications: [
      {
        id: 'test',
        keyEnv: 'APP_KEY',
        upstream: { baseURL: 'http://upstream.test/v1', models: ['test-model'] },
        policy: { mode },
      },
    ],
  });
  const result = await createServer(config, {
    store: s.store,
    embedding: s.embedding,
    verifier: s.verifier,
    fetch: upstream,
    environment: {
      APP_KEY: 'app-secret',
      JEV_OPERATOR_KEY: 'operator-secret',
      OPENAI_API_KEY: 'provider-secret',
    },
  });
  servers.push(result);

  return {
    ...result,
    upstream,
    ...s,
    config,
  };
}

const headers = { authorization: 'Bearer app-secret', 'x-jev-cache-user': 'alice' };

it('authenticates operator and application keys separately without leaking credentials', async () => {
  const s = await server();
  expect(
    (
      await s.app.inject({
        method: 'POST',
        url: '/v1/chat/completions',
        payload: request(),
      })
    ).statusCode,
  ).toBe(401);
  expect((await s.app.inject({ url: '/admin/api/config', headers })).statusCode).toBe(401);
  const response = await s.app.inject({
    url: '/admin/api/config',
    headers: { authorization: 'Bearer operator-secret' },
  });
  expect(response.statusCode).toBe(200);
  expect(response.body).not.toContain('provider-secret');
  expect(response.body).not.toContain('operator-secret');
  expect(response.body).not.toContain('app-secret');
});

it('rejects malformed requests and unconfigured models before upstream', async () => {
  const s = await server();
  for (const payload of [{}, { ...request(), model: 'unknown' }, { ...request(), stream: 'yes' }]) {
    const r = await s.app.inject({
      method: 'POST',
      url: '/v1/chat/completions',
      headers,
      payload,
    });
    expect(r.statusCode).toBe(400);
  }
  expect(s.upstream).not.toHaveBeenCalled();
});

it('applies byte backpressure instead of draining an upstream stream into memory', async () => {
  let pulls = 0;
  const s = await server(
    async () =>
      new Response(
        new ReadableStream(
          {
            pull(controller) {
              pulls++;
              if (pulls > 2048) {
                controller.close();

                return;
              }
              controller.enqueue(new Uint8Array(64 * 1024).fill(32));
            },
          },
          { highWaterMark: 0 },
        ),
        { headers: { 'content-type': 'text/event-stream' } },
      ),
  );
  const address = await s.app.listen({ host: '127.0.0.1', port: 0 });
  const controller = new AbortController();
  const response = await fetch(address + '/v1/chat/completions', {
    method: 'POST',
    signal: controller.signal,
    headers: { ...headers, 'content-type': 'application/json' },
    body: JSON.stringify({ ...request(), stream: true }),
  });
  await response.body!.getReader().read();
  await new Promise((resolve) => setTimeout(resolve, 75));
  expect(pulls).toBeLessThan(256);
  controller.abort();
  expect(await s.store.entries()).toHaveLength(0);
});

it('preserves upstream errors and retry headers, does not cache them', async () => {
  const s = await server(async () =>
    Response.json(
      { error: { message: 'rate limited' } },
      { status: 429, headers: { 'retry-after': '3' } },
    ),
  );
  const r = await s.app.inject({
    method: 'POST',
    url: '/v1/chat/completions',
    headers,
    payload: request(),
  });
  expect(r.statusCode).toBe(429);
  expect(r.json()).toEqual({ error: { message: 'rate limited' } });
  expect(r.headers['retry-after']).toBe('3');
  expect(await s.store.entries()).toHaveLength(0);
});

it('returns a gateway error on transport failure', async () => {
  const s = await server(async () => {
    throw new Error('upstream-secret');
  });
  const r = await s.app.inject({
    method: 'POST',
    url: '/v1/chat/completions',
    headers,
    payload: request(),
  });
  expect(r.statusCode).toBe(502);
  expect(r.body).not.toContain('upstream-secret');
});

it('passes unsupported streaming tools through untouched without caching', async () => {
  const s = await server();
  const body = {
    ...request(),
    stream: true,
    tools: [],
  };
  const r = await s.app.inject({
    method: 'POST',
    url: '/v1/chat/completions',
    headers,
    payload: body,
  });
  expect(r.headers['x-jev-cache']).toBe('bypass');
  expect(JSON.parse(String(s.upstream.mock.calls[0][1]?.body))).toEqual(body);
  expect(await s.store.entries()).toHaveLength(0);
});

it('supports JSON → streaming → JSON reuse with the official OpenAI client', async () => {
  const s = await server();
  const address = await s.app.listen({ host: '127.0.0.1', port: 0 });
  const client = new OpenAI({
    baseURL: address + '/v1',
    apiKey: 'app-secret',
    defaultHeaders: { 'x-jev-cache-user': 'alice' },
    maxRetries: 0,
  });
  const first = await client.chat.completions.create({
    model: 'test-model',
    messages: [{ role: 'user', content: 'hello' }],
  });
  const stream = await client.chat.completions.create({
    model: 'test-model',
    messages: [{ role: 'user', content: 'hello' }],
    stream: true,
    stream_options: { include_usage: true },
  });
  let content = '',
    usage = -1;
  for await (const chunk of stream) {
    content += chunk.choices[0]?.delta.content ?? '';
    if (chunk.usage) usage = chunk.usage.total_tokens;
  }
  expect(content).toBe(first.choices[0].message.content);
  expect(usage).toBe(0);
  const third = await client.chat.completions.create({
    model: 'test-model',
    messages: [{ role: 'user', content: 'hello' }],
  });
  expect(third.id).not.toBe(first.id);
  expect(s.upstream).toHaveBeenCalledTimes(1);
});

it('supports streaming → JSON reuse through the TypeScript SDK', async () => {
  const s = await server();
  const address = await s.app.listen({ host: '127.0.0.1', port: 0 });
  const client = new JevCacheClient({
    baseURL: address + '/v1',
    apiKey: 'app-secret',
    userScope: 'alice',
  });
  const first = await client.stream(request(), {});
  let content = '';
  for await (const c of first.chunks) content += c.choices[0]?.delta.content ?? '';
  const hit = await client.complete(request());
  expect(hit.cache.status).toBe('exact-hit');
  expect(hit.response.choices[0].message.content).toBe(content);
  expect(s.upstream).toHaveBeenCalledTimes(1);
});

it('does not cache streams that end without DONE', async () => {
  const s = await server(
    async () =>
      new Response([...replayStream(answer('x'))].slice(0, -1).join(''), {
        headers: { 'content-type': 'text/event-stream' },
      }),
  );
  const r = await s.app.inject({
    method: 'POST',
    url: '/v1/chat/completions',
    headers,
    payload: { ...request(), stream: true },
  });
  expect(r.statusCode).toBe(200);
  expect(await s.store.entries()).toHaveLength(0);
});

it('forwards oversized JSON responses without caching or changing their body', async () => {
  const text = 'x'.repeat(1_100_000);
  const s = await server(async () => Response.json(answer(text)));
  const r = await s.app.inject({
    method: 'POST',
    url: '/v1/chat/completions',
    headers,
    payload: request(),
  });
  expect(r.json().choices[0].message.content).toBe(text);
  expect(await s.store.entries()).toHaveLength(0);
});

it('shadow mode accounts for actual usage separately from hypothetical savings', async () => {
  const s = await server(undefined, 'shadow');
  for (let i = 0; i < 2; i++)
    await s.app.inject({
      method: 'POST',
      url: '/v1/chat/completions',
      headers,
      payload: request(),
    });
  const metrics = (
    await s.app.inject({
      url: '/admin/api/metrics',
      headers: { authorization: 'Bearer operator-secret' },
    })
  ).json();
  expect(metrics.tokens.upstream).toBe(140);
  expect(metrics.tokens.avoided).toBe(0);
  expect(metrics.shadowHits).toBe(1);
  expect(metrics.tokens.hypothetical).toBe(70);
});

it('supports labeling a candidate and invalidating its entry', async () => {
  const s = await server();
  for (let i = 0; i < 2; i++)
    await s.app.inject({
      method: 'POST',
      url: '/v1/chat/completions',
      headers,
      payload: request(),
    });
  const admin = { authorization: 'Bearer operator-secret' };
  const decisions = (await s.app.inject({ url: '/admin/api/decisions', headers: admin })).json();
  const event = decisions[0];
  expect(
    (
      await s.app.inject({
        method: 'POST',
        url: '/admin/api/labels',
        headers: admin,
        payload: {
          decisionId: event.id,
          candidateId: event.candidateId,
          label: 'reusable',
        },
      })
    ).statusCode,
  ).toBe(200);
  expect((await s.app.inject({ url: '/admin/api/labels', headers: admin })).json()).toHaveLength(1);
  await s.app.inject({
    method: 'DELETE',
    url: '/admin/api/entries/' + event.candidateId,
    headers: admin,
  });
  expect(await s.store.entries()).toHaveLength(0);
});

it('aborts upstream on client cancellation and never stores the partial stream', async () => {
  let aborted = false;
  const s = await server(async (_url, init) => {
    init?.signal?.addEventListener('abort', () => {
      aborted = true;
    });

    return new Response(
      new ReadableStream({
        start(controller) {
          controller.enqueue(new TextEncoder().encode([...replayStream(answer('partial'))][0]));
        },
        cancel() {
          aborted = true;
        },
      }),
      { headers: { 'content-type': 'text/event-stream' } },
    );
  });
  const address = await s.app.listen({ host: '127.0.0.1', port: 0 });
  const controller = new AbortController();
  const r = await fetch(address + '/v1/chat/completions', {
    method: 'POST',
    signal: controller.signal,
    headers: { ...headers, 'content-type': 'application/json' },
    body: JSON.stringify({ ...request(), stream: true }),
  });
  await r.body!.getReader().read();
  controller.abort();
  await vi.waitFor(() => expect(aborted).toBe(true));
  expect(await s.store.entries()).toHaveLength(0);
});
