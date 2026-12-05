import { JevCache, type ChatRequest } from '@chaqchase/jev-cache-core';
import { MemoryStore } from '@chaqchase/jev-cache-stores';
import { DemoEmbedding, DemoVerifier } from '../../../bench/providers.js';
import { answer } from '../../../bench/fixtures.js';
import { configSchema } from './config.js';
import { createServer } from './server.js';

export async function demo(serve = false, port = 8787) {
  const store = new MemoryStore(),
    embedding = new DemoEmbedding(),
    verifier = new DemoVerifier();
  const cache = new JevCache({
    store,
    audit: store,
    embedding,
    verifier,
    policy: { mode: 'serve', retainPayloads: true },
  });
  console.log(
    'JevCache OFFLINE DEMO — simulated embeddings, verifier, and upstream. No API calls.',
  );
  for (const text of [
    'How do I reset my standard password?',
    'How do I reset my standard password?',
    'How can I reset my standard password?',
    'How do I reset my admin password?',
  ]) {
    const result = await cache.getOrCompute({
      request: { model: 'fixture-model', messages: [{ role: 'user', content: text }] },
      scope: {
        application: 'demo',
        user: 'demo-user',
        dataVersion: '1',
        upstream: 'http://offline.invalid/v1',
      },
      compute: async () =>
        answer(
          text.includes('admin')
            ? 'Ask your organization owner to reset the administrator credential.'
            : 'Open Settings → Password → Reset.',
        ),
    });
    console.log(`${result.cache.status.padEnd(14)} ${text}`);
  }
  if (!serve) return;
  const config = configSchema.parse({
    port,
    store: { type: 'memory' },
    embedding: { model: embedding.model, dimensions: 64 },
    jev: { model: verifier.model },
    applications: [
      {
        id: 'demo',
        keyEnv: 'DEMO_APP_KEY',
        upstream: { baseURL: 'http://offline.invalid/v1', models: ['fixture-model'] },
        policy: { mode: 'serve', retainPayloads: true },
      },
    ],
  });
  const fakeFetch: typeof fetch = async (_url, init) => {
    const request = JSON.parse(String(init?.body)) as ChatRequest;

    return Response.json(answer(String(request.messages.at(-1)?.content)));
  };
  const { app } = await createServer(config, {
    store,
    embedding,
    verifier,
    fetch: fakeFetch,
    environment: {
      JEV_OPERATOR_KEY: 'demo-operator-local-only',
      DEMO_APP_KEY: 'demo-application-local-only',
      OPENAI_API_KEY: 'unused',
    },
  });
  await app.listen({ host: '127.0.0.1', port });
  console.log(
    `Console: http://127.0.0.1:${port}\nOperator key: demo-operator-local-only\nApplication key: demo-application-local-only\nDemo binds to loopback only. Ctrl+C to stop.`,
  );
  const stop = async () => {
    await app.close();
  };
  process.once('SIGINT', stop);
  process.once('SIGTERM', stop);
}
