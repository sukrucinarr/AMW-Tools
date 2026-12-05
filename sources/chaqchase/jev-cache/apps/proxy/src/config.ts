import { readFile } from 'node:fs/promises';
import { z } from 'zod';
import { defaultPolicy } from '@chaqchase/jev-cache-core';

const endpoint = z.url().refine((value) => {
  const url = new URL(value);

  return (
    ['http:', 'https:'].includes(url.protocol) &&
    !url.username &&
    !url.password &&
    !url.search &&
    !url.hash
  );
}, 'Expected HTTP(S) URL without credentials, query, or fragment');

const policy = z
  .object({
    mode: z.enum(['shadow', 'serve', 'off']).default('shadow'),
    version: z.string().min(1).default('1'),
    ttlMs: z.number().int().min(1).max(86_400_000).default(defaultPolicy.ttlMs),
    threshold: z.number().min(0).max(1).default(0.99),
    topK: z.number().int().min(1).max(5).default(3),
    rejectNumericChanges: z.boolean().default(false),
    minSemanticCompletionTokens: z.number().int().min(0).max(1000000).default(0),
    decisionCacheSize: z.number().int().min(0).max(10000).default(0),
    directCandidateLimit: z.number().int().min(0).max(5).default(0),
    lookupTimeoutMs: z.number().int().min(10).max(30_000).default(1500),
    maxSemanticBytes: z.number().int().min(1000).max(100_000).default(24_000),
    maxResponseBytes: z.number().int().min(1024).max(16_777_216).default(1_048_576),
    retainPayloads: z.boolean().default(false),
  })
  .strict();

export const configSchema = z
  .object({
    host: z.string().default('127.0.0.1'),
    port: z.number().int().min(0).max(65535).default(8787),
    operatorKeyEnv: z.string().default('JEV_OPERATOR_KEY'),
    store: z
      .object({
        type: z.enum(['redis', 'memory']).default('redis'),
        urlEnv: z.string().default('REDIS_URL'),
        prefix: z
          .string()
          .regex(/^[a-zA-Z0-9_]+$/)
          .default('jev'),
        maxEntries: z.number().int().positive().default(1000),
        maxDecisions: z.number().int().min(1).max(10000).default(1000),
      })
      .default({
        type: 'redis',
        urlEnv: 'REDIS_URL',
        prefix: 'jev',
        maxEntries: 1000,
        maxDecisions: 1000,
      }),
    embedding: z
      .object({
        model: z.string().min(1),
        dimensions: z.number().int().min(1).max(4096),
        baseURL: endpoint.default('https://api.openai.com/v1'),
        apiKeyEnv: z.string().default('OPENAI_API_KEY'),
        inputPricePerMillion: z.number().nonnegative().optional(),
      })
      .strict(),
    jev: z
      .object({
        shareAnswerText: z.boolean().default(false),
        model: z.string().default('jev-1.13.0'),
        baseURL: endpoint.default('https://api.typesafe.ai/v1'),
        apiKeyEnv: z.string().default('TYPESAFE_API_KEY'),
        inputPricePerMillion: z.number().nonnegative().optional(),
      })
      .default({
        shareAnswerText: false,
        model: 'jev-1.13.0',
        baseURL: 'https://api.typesafe.ai/v1',
        apiKeyEnv: 'TYPESAFE_API_KEY',
      }),
    applications: z
      .array(
        z
          .object({
            id: z.string().min(1).max(128),
            keyEnv: z.string().min(1),
            sharedCache: z.boolean().default(false),
            dataVersion: z.string().min(1).default('1'),
            policy: policy.default(defaultPolicy),
            upstream: z
              .object({
                baseURL: endpoint.default('https://api.openai.com/v1'),
                apiKeyEnv: z.string().default('OPENAI_API_KEY'),
                models: z.array(z.string().min(1)).min(1),
                timeoutMs: z.number().int().min(100).max(600000).default(120000),
              })
              .strict(),
          })
          .strict(),
      )
      .min(1),
    prices: z
      .record(
        z.string(),
        z.object({ input: z.number().nonnegative(), output: z.number().nonnegative() }),
      )
      .default({}),
  })
  .strict();

export type Config = z.infer<typeof configSchema>;

export function envValue(name: string, environment: NodeJS.ProcessEnv = process.env): string {
  const value = environment[name];
  if (!value) throw new Error(`Missing environment variable: ${name}`);

  return value;
}

export async function loadConfig(path = 'jev-cache.config.json'): Promise<Config> {
  const config = configSchema.parse(JSON.parse(await readFile(path, 'utf8')));
  if (new Set(config.applications.map((a) => a.id)).size !== config.applications.length)
    throw new Error('Application IDs must be unique');

  return config;
}
