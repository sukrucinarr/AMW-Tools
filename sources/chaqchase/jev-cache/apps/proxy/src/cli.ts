#!/usr/bin/env node
import 'dotenv/config';
import { Command } from 'commander';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { dirname } from 'node:path';
import { createServer } from './server.js';
import { envValue, loadConfig } from './config.js';
import { demo } from './demo.js';
import { DemoEmbedding, DemoVerifier } from '../../../bench/providers.js';
import { JevDecisionProvider, OpenAIEmbeddingProvider } from '@chaqchase/jev-cache-providers';
import { RedisStore } from '@chaqchase/jev-cache-stores';
import { evaluate, replay, tune } from '../../../bench/evaluate.js';
import { evaluateChallenge } from '../../../bench/challenge.js';
import { fixtures } from '../../../bench/fixtures.js';
import { runWorkloadSuite, workloadMarkdown } from '../../../bench/workload.js';

const program = new Command()
  .name('jev-cache')
  .description('Verified response caching for LLM applications')
  .version('0.1.0');

program
  .command('serve')
  .option('-c, --config <path>', 'Configuration file', 'jev-cache.config.json')
  .action(async (options) => {
    const config = await loadConfig(options.config);
    const { app } = await createServer(config);
    await app.listen({ host: config.host, port: config.port });
    console.log(`JevCache listening on ${config.host}:${config.port}`);
    const stop = async () => {
      await app.close();
    };
    process.once('SIGINT', stop);
    process.once('SIGTERM', stop);
  });

program
  .command('doctor')
  .option('-c, --config <path>', 'Configuration file', 'jev-cache.config.json')
  .action(async (options) => {
    const config = await loadConfig(options.config);
    const names = new Set([
      config.operatorKeyEnv,
      config.embedding.apiKeyEnv,
      config.jev.apiKeyEnv,
      ...config.applications.flatMap((a) => [a.keyEnv, a.upstream.apiKeyEnv]),
    ]);
    for (const name of names) envValue(name);
    console.log('Configuration and required credentials: OK (values not displayed)');
    if (config.store.type === 'redis') {
      const store = new RedisStore(
        envValue(config.store.urlEnv),
        config.embedding.dimensions,
        config.store.prefix,
      );
      try {
        await store.connect();
        console.log('Redis connection and search index: OK');
      } finally {
        await store.close();
      }
    }
    console.log(
      'Provider network calls were not made. Use bench --live for a budgeted Jev/embedding check.',
    );
  });

program
  .command('demo')
  .option('--serve', 'Also serve the populated dashboard')
  .option('--port <port>', 'Local demo port', '8787')
  .action((options) => demo(options.serve, Number(options.port)));

async function admin(options: any, path: string, method = 'GET', body?: unknown) {
  const key = envValue('JEV_OPERATOR_KEY');
  const result = await fetch(options.url.replace(/\/$/, '') + '/admin/api' + path, {
    method,
    headers: { authorization: `Bearer ${key}`, 'content-type': 'application/json' },
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  if (!result.ok) throw new Error(`Management API HTTP ${result.status}`);
  console.log(JSON.stringify(await result.json(), null, 2));
}

program
  .command('stats')
  .option('--url <url>', 'Proxy URL', 'http://127.0.0.1:8787')
  .action((options) => admin(options, '/metrics'));

program
  .command('purge')
  .requiredOption('--namespace <hash>', 'Namespace from a decision or entry')
  .option('--url <url>', 'Proxy URL', 'http://127.0.0.1:8787')
  .action((options) => admin(options, '/invalidate', 'POST', { namespace: options.namespace }));

program
  .command('bench')
  .option('--live', 'Use real Jev and embedding APIs')
  .option('--max-requests <count>', 'Hard limit for external calls', '0')
  .option('-c, --config <path>', 'Configuration file', 'jev-cache.config.json')
  .option('--out <path>', 'Result JSON path', 'bench/results/local-evaluation.json')
  .action(async (options) => {
    let embedding = new DemoEmbedding() as import('@chaqchase/jev-cache-core').EmbeddingProvider,
      verifier = new DemoVerifier() as import('@chaqchase/jev-cache-core').DecisionProvider;
    const needed = fixtures.length * 3;
    const max = options.live ? Number(options.maxRequests) : needed;
    if (!Number.isSafeInteger(max) || max < needed)
      throw new Error(
        `This fixture run requires a --max-requests budget of at least ${needed}. No calls made.`,
      );
    let model: string | undefined;
    if (options.live) {
      const config = await loadConfig(options.config);
      embedding = new OpenAIEmbeddingProvider({
        ...config.embedding,
        apiKey: envValue(config.embedding.apiKeyEnv),
      });
      verifier = new JevDecisionProvider({
        ...config.jev,
        shareAnswerText: !!options.advanced || config.jev.shareAnswerText,
        apiKey: envValue(config.jev.apiKeyEnv),
      });
      model = config.applications[0].upstream.models[0];
    }
    const result = await evaluate(embedding, verifier, {
      live: !!options.live,
      maxRequests: max,
      model,
    });
    await mkdir(dirname(options.out), { recursive: true });
    await writeFile(options.out, JSON.stringify(result, null, 2) + '\n');
    console.log(
      JSON.stringify(
        {
          kind: result.kind,
          warning: result.warning,
          heldOut: result.heldOut,
          output: options.out,
        },
        null,
        2,
      ),
    );
  });

program
  .command('bench-workload')
  .option('--advanced', 'Also reject changed numeric literals and factor repeated answer text')
  .option(
    '--optimized',
    'Direct verification, bounded decision memos, and a 128-output-token admission gate',
  )
  .description('Replay chronological workloads and account for verification overhead')
  .option('--live', 'Use paid embedding and Jev providers')
  .option('--max-requests <count>', 'Hard external request budget', '0')
  .option('--requests <count>', 'Requests per workload', '24')
  .option('--threshold <probability>', 'Fixed reuse threshold; no tuning', '.99')
  .option(
    '--prices <path>',
    'JSON dollars per million tokens: upstreamInput, upstreamOutput, embeddingInput, jevInput, jevOutput',
  )
  .option('-c, --config <path>', 'Configuration file', 'jev-cache.config.json')
  .option('--out <path>', 'Result path (also writes .md)', 'bench/results/workloads.json')
  .action(async (options) => {
    let embedding: import('@chaqchase/jev-cache-core').EmbeddingProvider = new DemoEmbedding();
    let verifier: import('@chaqchase/jev-cache-core').DecisionProvider = new DemoVerifier();
    if (options.live) {
      const config = await loadConfig(options.config);
      embedding = new OpenAIEmbeddingProvider({
        ...config.embedding,
        apiKey: envValue(config.embedding.apiKeyEnv),
      });
      verifier = new JevDecisionProvider({
        ...config.jev,
        shareAnswerText: !!options.advanced || config.jev.shareAnswerText,
        apiKey: envValue(config.jev.apiKeyEnv),
      });
    }
    const prices = options.prices ? JSON.parse(await readFile(options.prices, 'utf8')) : undefined;
    if (
      prices &&
      ['upstreamInput', 'upstreamOutput', 'embeddingInput', 'jevInput', 'jevOutput'].some(
        (key) => typeof prices[key] !== 'number',
      )
    )
      throw new Error('Prices file must include all five numeric prices');
    const result = await runWorkloadSuite(embedding, verifier, {
      live: !!options.live,
      maxRequests: Number(options.maxRequests),
      count: Number(options.requests),
      threshold: Number(options.threshold),
      optimized: !!options.optimized || !!options.advanced,
      advanced: !!options.advanced,
      prices,
      progress: (message) => console.error(message),
    });
    await mkdir(dirname(options.out), { recursive: true });
    await writeFile(options.out, JSON.stringify(result, null, 2) + '\n');
    await writeFile(options.out + '.md', workloadMarkdown(result));
    console.log(workloadMarkdown(result));
  });

program
  .command('bench-challenge')
  .option('--long', 'Use separate long-document challenge cases')
  .option('--live', 'Call the real verifier on frozen challenge cases')
  .option('--max-requests <count>', 'Explicit external call budget', '0')
  .option('--threshold <probability>', 'Fixed threshold', '.99')
  .option('-c, --config <path>', 'Provider configuration', 'jev-cache.config.json')
  .option('--out <path>', 'Output JSON', 'bench/results/local-challenge.json')
  .action(async (options) => {
    let verifier: import('@chaqchase/jev-cache-core').DecisionProvider = new DemoVerifier();
    if (options.live) {
      const config = await loadConfig(options.config);
      verifier = new JevDecisionProvider({ ...config.jev, apiKey: envValue(config.jev.apiKeyEnv) });
    }
    const result = await evaluateChallenge(verifier, {
      live: !!options.live,
      maxRequests: Number(options.maxRequests),
      threshold: Number(options.threshold),
      long: !!options.long,
    });
    await mkdir(dirname(options.out), { recursive: true });
    await writeFile(options.out, JSON.stringify(result, null, 2) + '\n');
    console.log(JSON.stringify({ ...result, predictions: undefined }, null, 2));
  });

program
  .command('tune')
  .argument('<results>', 'Evaluation JSON file')
  .option('--max-false-hit-rate <rate>', 'Maximum empirical incorrect reuse fraction', '.01')
  .action(async (path, options) => {
    const value = JSON.parse(await readFile(path, 'utf8'));
    const max = Number(options.maxFalseHitRate);
    if (!Number.isFinite(max) || max < 0 || max > 1) throw new Error('Invalid false-hit rate');
    console.log(JSON.stringify(tune(value.predictions, max), null, 2));
  });

program
  .command('replay')
  .argument('<traffic>', 'Labeled chronological JSONL')
  .action(async (path) =>
    console.log(
      JSON.stringify(await replay(path, new DemoEmbedding(), new DemoVerifier()), null, 2),
    ),
  );

program.parseAsync().catch((error) => {
  console.error(error instanceof Error ? error.message : 'Command failed');
  process.exitCode = 1;
});
