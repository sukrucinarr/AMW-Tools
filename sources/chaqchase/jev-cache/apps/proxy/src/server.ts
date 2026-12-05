import Fastify from 'fastify';
import fastifyStatic from '@fastify/static';
import { timingSafeEqual } from 'node:crypto';
import { existsSync } from 'node:fs';
import { resolve } from 'node:path';
import { Readable } from 'node:stream';
import { z } from 'zod';
import {
  JevCache,
  StreamCollector,
  replayStream,
  bounded,
  type AuditStore,
  type CacheStore,
  type ChatRequest,
  type ChatResponse,
  type DecisionProvider,
  type EmbeddingProvider,
  type Transaction,
} from '@chaqchase/jev-cache-core';
import { MemoryStore, RedisStore } from '@chaqchase/jev-cache-stores';
import { JevDecisionProvider, OpenAIEmbeddingProvider } from '@chaqchase/jev-cache-providers';
import { type Config, envValue } from './config.js';
import { metrics } from './metrics.js';

const equal = (a: string, b: string) => {
  const x = Buffer.from(a),
    y = Buffer.from(b);

  return x.length === y.length && timingSafeEqual(x, y);
};

const requestSchema = z
  .object({
    model: z.string().min(1),
    messages: z.array(z.object({ role: z.string(), content: z.unknown() }).passthrough()).min(1),
    stream: z.boolean().optional(),
    stream_options: z.object({ include_usage: z.boolean().optional() }).passthrough().optional(),
  })
  .passthrough();

export function cacheHeaders(tx: Transaction): Record<string, string> {
  return {
    'x-jev-cache': tx.status,
    'x-jev-cache-decision-id': tx.id,
    'x-jev-cache-lookup-ms': String(tx.lookupMs),
    ...(tx.selected
      ? {
          'x-jev-cache-candidate-id': tx.selected.id,
          'x-jev-cache-entry-age-ms': String(Math.max(0, Date.now() - tx.selected.createdAt)),
        }
      : {}),
    ...(tx.decisions.find((d) => d.candidateId === tx.selected?.id)
      ? {
          'x-jev-cache-score': String(
            tx.decisions.find((d) => d.candidateId === tx.selected?.id)!.reuseProbability,
          ),
        }
      : {}),
  };
}

export async function createServer(
  config: Config,
  overrides: {
    store?: CacheStore & AuditStore;
    embedding?: EmbeddingProvider;
    verifier?: DecisionProvider;
    environment?: NodeJS.ProcessEnv;
    fetch?: typeof fetch;
    dashboardPath?: string;
  } = {},
) {
  const environment = overrides.environment ?? process.env;
  const operator = envValue(config.operatorKeyEnv, environment);
  const apps = config.applications.map((app) => ({
    ...app,
    key: envValue(app.keyEnv, environment),
    upstreamKey: envValue(app.upstream.apiKeyEnv, environment),
  }));
  if (
    new Set(apps.map((a) => a.key)).size !== apps.length ||
    apps.some((a) => equal(a.key, operator))
  )
    throw new Error('Application and operator keys must be distinct');
  const store =
    overrides.store ??
    (config.store.type === 'memory'
      ? new MemoryStore(config.store.maxEntries, config.store.maxDecisions)
      : new RedisStore(
          envValue(config.store.urlEnv, environment),
          config.embedding.dimensions,
          config.store.prefix,
          config.store.maxDecisions,
        ));
  if (store instanceof RedisStore && !store.isOpen) await store.connect();
  const embedding =
    overrides.embedding ??
    new OpenAIEmbeddingProvider({
      ...config.embedding,
      apiKey: envValue(config.embedding.apiKeyEnv, environment),
    });
  const verifier =
    overrides.verifier ??
    new JevDecisionProvider({ ...config.jev, apiKey: envValue(config.jev.apiKeyEnv, environment) });
  const engines = new Map(
    apps.map((a) => [
      a.id,
      new JevCache({
        store,
        audit: store,
        embedding,
        verifier,
        policy: a.policy,
      }),
    ]),
  );
  const app = Fastify({
    logger: false,
    bodyLimit: 2_097_152,
    forceCloseConnections: true,
  });
  app.setErrorHandler((error, _request, reply) => {
    const code = (error as { statusCode?: number }).statusCode;
    const status = typeof code === 'number' ? code : 500;
    reply.code(status).send({
      error: {
        message: status >= 500 ? 'Service temporarily unavailable' : 'Invalid request',
        type: 'jev_cache_error',
      },
    });
  });
  app.get('/health/live', async () => ({ status: 'ok' }));
  app.get('/health/ready', async (_request, reply) => {
    try {
      await bounded(() => store.version('health', 'health'), 1000);

      return { status: 'ok' };
    } catch {
      return reply.code(503).send({ status: 'degraded' });
    }
  });
  app.post('/v1/chat/completions', async (request, reply) => {
    const auth = request.headers.authorization ?? '';
    const application = apps.find((a) => equal(auth, `Bearer ${a.key}`));
    if (!application)
      return reply
        .code(401)
        .send({ error: { message: 'Invalid application key', type: 'authentication_error' } });
    const parsed = requestSchema.safeParse(request.body);
    if (!parsed.success)
      return reply.code(400).send({
        error: {
          message: 'Expected model, messages, and valid streaming options',
          type: 'invalid_request_error',
        },
      });
    const body = parsed.data as ChatRequest;
    if (!application.upstream.models.includes(body.model))
      return reply.code(400).send({
        error: {
          message: 'Model is not configured for this application',
          type: 'invalid_request_error',
        },
      });
    const controller = new AbortController();
    const abort = () => controller.abort(new Error('client-disconnected'));
    request.raw.on('aborted', abort);
    reply.raw.on('close', () => {
      if (!reply.raw.writableFinished) abort();
    });
    const engine = engines.get(application.id)!;
    const user =
      typeof request.headers['x-jev-cache-user'] === 'string'
        ? request.headers['x-jev-cache-user']
        : undefined;
    const dataVersion =
      typeof request.headers['x-jev-cache-data-version'] === 'string'
        ? request.headers['x-jev-cache-data-version']
        : application.dataVersion;
    if ((user?.length ?? 0) > 256 || dataVersion.length > 256)
      return reply.code(400).send({ error: { message: 'Cache scope too long' } });
    const bypass =
      request.headers['x-jev-cache-bypass'] === 'true' ||
      /(?:no-store|no-cache)/i.test(String(request.headers['cache-control'] ?? ''));
    const tx = await engine.lookup(
      body,
      {
        application: application.id,
        user,
        shared: application.sharedCache,
        dataVersion,
        upstream: application.upstream.baseURL,
      },
      { signal: controller.signal, bypass },
    );
    const hit = await engine.cached(tx);
    reply
      .headers(cacheHeaders(tx))
      .header('x-jev-cache-model', verifier.model)
      .header('cache-control', 'no-store');
    if (hit) {
      await engine.complete(tx, hit, { upstreamCalled: false });
      if (body.stream)
        return reply
          .type('text/event-stream')
          .send(Readable.from(replayStream(hit, body.stream_options?.include_usage)));

      return reply.send(hit);
    }
    let upstream: Response;
    try {
      upstream = await (overrides.fetch ?? fetch)(
        application.upstream.baseURL.replace(/\/$/, '') + '/chat/completions',
        {
          method: 'POST',
          headers: {
            authorization: `Bearer ${application.upstreamKey}`,
            'content-type': 'application/json',
          },
          body: JSON.stringify(body),
          signal: AbortSignal.any([
            controller.signal,
            AbortSignal.timeout(application.upstream.timeoutMs),
          ]),
        },
      );
    } catch {
      await engine.complete(tx, undefined, { upstreamCalled: true, error: 'upstream-unavailable' });
      if (controller.signal.aborted) return reply;

      return reply
        .code(502)
        .send({ error: { message: 'Upstream unavailable', type: 'upstream_error' } });
    }
    reply.code(upstream.status);
    for (const name of ['content-type', 'retry-after', 'x-request-id']) {
      const value = upstream.headers.get(name);
      if (value) reply.header(name, value);
    }
    if (!upstream.body) {
      await engine.complete(tx, undefined, { upstreamCalled: true, error: 'empty-upstream-body' });

      return reply.send();
    }
    const reader = upstream.body.getReader();
    const cancelReader = () => {
      void reader.cancel().catch(() => {});
    };
    controller.signal.addEventListener('abort', cancelReader, { once: true });
    const responseLimit = application.policy.maxResponseBytes;
    const streaming =
      body.stream === true && upstream.headers.get('content-type')?.includes('text/event-stream');
    const collector = streaming
      ? new StreamCollector(application.policy.maxResponseBytes)
      : undefined;
    async function* forward() {
      const chunks: Buffer[] = [];
      let size = 0;
      let finished = false;
      let failure: string | undefined;
      try {
        while (true) {
          controller.signal.throwIfAborted();
          const { done, value } = await reader.read();
          if (done) {
            finished = true;
            break;
          }
          if (upstream.ok) {
            if (collector) collector.push(value);
            else {
              size += value.byteLength;
              if (size <= responseLimit) chunks.push(Buffer.from(value));
              else chunks.length = 0;
            }
          }
          yield value;
        }
      } catch (error) {
        failure = 'upstream-stream-failed';
        throw error;
      } finally {
        let response: ChatResponse | undefined;
        if (finished && upstream.ok && !controller.signal.aborted) {
          if (collector) response = collector.finish();
          else if (size <= responseLimit)
            try {
              response = JSON.parse(Buffer.concat(chunks).toString('utf8'));
            } catch {
              /* Invalid JSON is forwarded, never cached. */
            }
        }
        if (!finished) {
          controller.abort();
          await reader.cancel().catch(() => {});
        }
        controller.signal.removeEventListener('abort', cancelReader);
        reader.releaseLock();
        await engine.complete(tx, response, {
          upstreamCalled: true,
          error:
            failure ??
            (!upstream.ok
              ? `upstream-http-${upstream.status}`
              : !finished
                ? 'stream-interrupted'
                : body.stream && !response
                  ? 'uncacheable-stream'
                  : undefined),
        });
      }
    }

    return reply.send(Readable.from(forward(), { objectMode: false, highWaterMark: 16 * 1024 }));
  });
  await app.register(
    async (admin) => {
      admin.addHook('onRequest', async (request, reply) => {
        if (!equal(request.headers.authorization ?? '', `Bearer ${operator}`))
          return reply.code(401).send({ error: 'Operator authentication required' });
        reply.header('cache-control', 'no-store');
      });
      admin.get('/config', async () => config);
      admin.get('/metrics', async () =>
        metrics(await store.decisions(config.store.maxDecisions), config),
      );
      admin.get('/decisions', async (request) => {
        const query = request.query as { status?: string; application?: string };

        return (await store.decisions(config.store.maxDecisions)).filter(
          (d) =>
            (!query.status || d.status === query.status) &&
            (!query.application || d.application === query.application),
        );
      });
      admin.get('/labels', async () => store.labels());
      admin.post('/labels', async (request, reply) => {
        const parsed = z
          .object({
            decisionId: z.string(),
            candidateId: z.string(),
            label: z.enum(['reusable', 'not-reusable', 'uncertain']),
          })
          .strict()
          .safeParse(request.body);
        if (!parsed.success) return reply.code(400).send({ error: 'Invalid label' });
        const event = (await store.decisions(config.store.maxDecisions)).find(
          (e) => e.id === parsed.data.decisionId,
        );
        if (!event?.candidates.some((c) => c.id === parsed.data.candidateId))
          return reply.code(404).send({ error: 'Decision candidate not found' });
        await store.label({ ...parsed.data, at: Date.now() });

        return { ok: true };
      });
      admin.get('/entries', async () =>
        (await store.entries(100)).map((e) => ({
          id: e.id,
          namespace: e.namespace,
          model: e.request.model,
          createdAt: e.createdAt,
          expiresAt: e.expiresAt,
        })),
      );
      admin.get('/entries/:id', async (request, reply) => {
        const entry = await store.get((request.params as { id: string }).id);
        if (!entry) return reply.code(404).send({ error: 'Entry not found' });
        const { vector: _vector, ...value } = entry;

        return value;
      });
      admin.delete('/entries/:id', async (request) => {
        await store.delete((request.params as { id: string }).id);

        return { ok: true };
      });
      admin.post('/invalidate', async (request, reply) => {
        const parsed = z
          .object({ namespace: z.string().regex(/^[a-f0-9]{64}$/) })
          .strict()
          .safeParse(request.body);
        if (!parsed.success) return reply.code(400).send({ error: 'Invalid namespace' });
        await store.invalidate(parsed.data.namespace);

        return { ok: true };
      });
    },
    { prefix: '/admin/api' },
  );
  const dashboard = overrides.dashboardPath ?? resolve('apps/dashboard/dist');
  if (existsSync(dashboard)) await app.register(fastifyStatic, { root: dashboard, prefix: '/' });
  app.addHook('onClose', async () => {
    if (store instanceof RedisStore) await store.close();
  });

  return {
    app,
    store,
    engines,
  };
}
