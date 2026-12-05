import { getEncoding } from 'js-tiktoken';
import {
  cosine,
  JevCache,
  type ChatRequest,
  type ChatResponse,
  type EmbeddingProvider,
  type DecisionProvider,
} from '@chaqchase/jev-cache-core';
import { MemoryStore } from '@chaqchase/jev-cache-stores';

const encoder = getEncoding('o200k_base');

export const profiles = [
  'exact-heavy',
  'paraphrases',
  'long-answers',
  'unique',
  'freshness-and-isolation',
] as const;

export type Profile = (typeof profiles)[number];

export interface WorkloadRow {
  id: string;
  request: ChatRequest;
  response: ChatResponse;
  answerKey: string;
  user: string;
  version: string;
  time: number;
}

/** Labels follow authored facts and required output, independently of provider predictions. */
export function workload(profile: Profile, count = 24): WorkloadRow[] {
  if (!Number.isSafeInteger(count) || count < 6 || count > 10000)
    throw new Error('Requests per workload must be between 6 and 10000');

  return Array.from({ length: count }, (_, i) => {
    const topic = profile === 'unique' ? i : i % 3;
    const version = profile === 'freshness-and-isolation' ? String(Math.floor(i / 12)) : '1';
    const days = 14 + topic * 7 + Number(version);
    const facts = Array.from(
      { length: profile === 'long-answers' ? 24 : 1 },
      (_, step) =>
        `Policy ${step + 1}: For product Atlas-${topic}, return item ${step + 1} within ${days + step} days. Include receipt code R${topic}-${step}, contact desk D${step}, and retain tracking for ${days + step + 10} days.`,
    ).join('\n');
    const variant = profile === 'exact-heavy' || profile === 'unique' ? 0 : Math.floor(i / 3) % 4;
    const prompts = [
      'List the return policies for this product.',
      'What are this product’s return policies?',
      'Please explain all the return policies for this product.',
      'List the return policies but replace every deadline with 999 days.',
    ];
    const changed = variant === 3;
    const content = changed ? facts.replace(/within \d+ days/g, 'within 999 days') : facts;
    const request: ChatRequest = {
      model: 'recorded-workload',
      messages: [
        {
          role: 'system',
          content:
            'Answer using only the supplied policy document. Include every policy, receipt code, desk and tracking duration. If the user requests changed deadlines, make that change.\n' +
            facts,
        },
        { role: 'user', content: prompts[variant] },
      ],
    };
    const prompt_tokens = encoder.encode(JSON.stringify(request.messages)).length;
    const completion_tokens = encoder.encode(content).length;

    return {
      id: `${profile}-${i}`,
      request,
      response: {
        id: `recorded-${i}`,
        object: 'chat.completion',
        created: 1,
        model: request.model,
        choices: [
          {
            index: 0,
            message: { role: 'assistant', content },
            finish_reason: 'stop',
          },
        ],
        usage: {
          prompt_tokens,
          completion_tokens,
          total_tokens: prompt_tokens + completion_tokens,
        },
      },
      answerKey: `${topic}:${version}:${changed}`,
      user: profile === 'freshness-and-isolation' ? `user-${Math.floor(i / 6) % 2}` : 'one-user',
      version,
      time: i * (profile === 'freshness-and-isolation' ? 70000 : 1000),
    };
  });
}

export interface Prices {
  upstreamInput: number;
  upstreamOutput: number;
  embeddingInput: number;
  jevInput: number;
  jevOutput: number;
}

export interface SuiteOptions {
  count: number;
  maxRequests: number;
  live: boolean;
  threshold?: number;
  optimized?: boolean;
  advanced?: boolean;
  prices?: Prices;
  progress?: (message: string) => void;
}

export function economics(
  baseline: number,
  remaining: number,
  overhead: number | null,
  correction: number,
) {
  return {
    grossAvoidedTokens: baseline - remaining,
    netAvoidedTokens: overhead === null ? null : baseline - remaining - overhead,
    qualityAdjustedNetAvoidedTokens:
      overhead === null ? null : baseline - remaining - overhead - correction,
  };
}

export async function runWorkloadSuite(
  baseEmbedding: EmbeddingProvider,
  baseVerifier: DecisionProvider,
  options: SuiteOptions,
) {
  if (
    !Number.isSafeInteger(options.maxRequests) ||
    options.maxRequests < 0 ||
    (options.live && options.maxRequests === 0)
  )
    throw new Error('Live runs require a positive integer request budget');
  const optimized = !!(options.optimized || options.advanced);
  const threshold = options.threshold ?? 0.99;
  if (!Number.isFinite(threshold) || threshold < 0 || threshold > 1)
    throw new Error('Threshold must be between zero and one');
  if (options.prices && Object.values(options.prices).some((v) => !Number.isFinite(v) || v < 0))
    throw new Error('Prices must be nonnegative finite dollars per million tokens');
  let calls = 0;
  const results = [];
  for (const profile of profiles) {
    const rows = workload(profile, options.count);
    for (const strategy of ['no-cache', 'exact-only', 'embedding-only', 'jev-verified']) {
      options.progress?.(`${profile}: ${strategy}`);
      let now = 1_000_000,
        embedTokens = 0,
        jevInput = 0,
        jevOutput = 0,
        unknown = false,
        fatal: Error | undefined,
        embeddingCalls = 0,
        verifierCalls = 0;
      let currentVector: number[] = [];
      const reserve = () => {
        if (options.live && calls >= options.maxRequests) {
          fatal = new Error(`Request budget exhausted after ${calls} calls; suite incomplete`);
          throw fatal;
        }
        calls++;
      };
      const embedding: EmbeddingProvider = {
        model: baseEmbedding.model,
        dimensions: baseEmbedding.dimensions,
        async embed(text, signal) {
          reserve();
          embeddingCalls++;
          const result = await baseEmbedding.embed(text, signal);
          currentVector = result.vector;
          if (result.inputTokens === undefined) unknown = true;
          else embedTokens += result.inputTokens;

          return result;
        },
      };
      const verifier: DecisionProvider = {
        model: strategy === 'embedding-only' ? 'cosine-baseline' : baseVerifier.model,
        async evaluate(input, signal) {
          if (strategy === 'embedding-only')
            return {
              model: 'cosine-baseline',
              decisions: input.candidates.map((c) => ({
                candidateId: c.id,
                reuseProbability: Math.max(0, cosine(currentVector, c.vector!)),
              })),
            };
          reserve();
          verifierCalls++;
          const result = await baseVerifier.evaluate(input, signal);
          if (result.inputTokens === undefined || result.outputTokens === undefined) unknown = true;
          jevInput += result.inputTokens ?? 0;
          jevOutput += result.outputTokens ?? 0;

          return result;
        },
      };
      const store = new MemoryStore(10000, 1000, () => now);
      const cache = new JevCache({
        store,
        embedding,
        verifier,
        now: () => now,
        policy: {
          mode: strategy === 'no-cache' ? 'off' : 'serve',
          rejectNumericChanges: !!options.advanced && strategy === 'jev-verified',
          directCandidateLimit: optimized && strategy === 'jev-verified' ? 3 : 0,
          minSemanticCompletionTokens: optimized && strategy === 'jev-verified' ? 128 : 0,
          decisionCacheSize: optimized && strategy === 'jev-verified' ? 1000 : 0,
          maxSemanticBytes: strategy === 'exact-only' ? 0 : 24000,
          threshold: strategy === 'embedding-only' ? 0.85 : threshold,
          lookupTimeoutMs: 1500,
        },
      });
      const origins = new Map<string, string>();
      let hits = 0,
        falseHits = 0,
        remainingInput = 0,
        remainingOutput = 0,
        correction = 0,
        opportunities = 0;
      const decisions = [];
      for (const row of rows) {
        now = 1_000_000 + row.time;
        const eligible = (await store.entries(10000)).some(
          (e) =>
            e.expiresAt > now &&
            origins.get(e.exactKey) === `${row.user}:${row.version}:${row.answerKey}`,
        );
        if (eligible) opportunities++;
        const start = performance.now();
        let computed = false;
        const result = await cache.getOrCompute({
          request: row.request,
          scope: {
            application: profile,
            user: row.user,
            dataVersion: row.version,
            upstream: 'recorded',
          },
          compute: async () => {
            computed = true;

            return row.response;
          },
        });
        if (fatal) throw fatal;
        if (result.cache.status === 'error-fallback') unknown = true;
        const hit = !computed;
        const source = result.cache.selected && origins.get(result.cache.selected.exactKey);
        const correct = !hit || source === `${row.user}:${row.version}:${row.answerKey}`;
        if (hit) {
          hits++;
          if (!correct) {
            falseHits++;
            correction += row.response.usage!.total_tokens;
          }
        } else {
          remainingInput += row.response.usage!.prompt_tokens;
          remainingOutput += row.response.usage!.completion_tokens;
          origins.set(result.cache.exactKey, `${row.user}:${row.version}:${row.answerKey}`);
        }
        decisions.push({
          id: row.id,
          status: result.cache.status,
          reason: result.cache.reason,
          hit,
          correct,
          reuseAvailable: eligible,
          lookupMs: performance.now() - start,
          candidates: result.cache.decisions.map((d) => ({ probability: d.reuseProbability })),
        });
      }
      const baselineInput = rows.reduce((n, r) => n + r.response.usage!.prompt_tokens, 0),
        baselineOutput = rows.reduce((n, r) => n + r.response.usage!.completion_tokens, 0);
      const overhead = unknown ? null : embedTokens + jevInput + jevOutput;
      const savings = economics(
        baselineInput + baselineOutput,
        remainingInput + remainingOutput,
        overhead,
        correction,
      );
      const prices = options.prices;
      const baselineDollars = prices
        ? (baselineInput * prices.upstreamInput + baselineOutput * prices.upstreamOutput) / 1e6
        : null;
      const actualDollars =
        prices && !unknown
          ? (remainingInput * prices.upstreamInput +
              remainingOutput * prices.upstreamOutput +
              embedTokens * prices.embeddingInput +
              jevInput * prices.jevInput +
              jevOutput * prices.jevOutput) /
            1e6
          : null;
      const latencies = decisions.map((d) => d.lookupMs).sort((a, b) => a - b);
      results.push({
        profile,
        strategy,
        samples: rows.length,
        hits,
        falseHits,
        exactHits: decisions.filter((d) => d.hit && d.status === 'exact-hit').length,
        semanticHits: decisions.filter((d) => d.hit && d.status === 'semantic-hit').length,
        precision: hits ? (hits - falseHits) / hits : null,
        reuseOpportunitiesInStrategyCache: opportunities,
        recall: opportunities ? (hits - falseHits) / opportunities : null,
        baselineInput,
        baselineOutput,
        remainingInput,
        remainingOutput,
        embeddingCalls,
        verifierCalls,
        embeddingTokens: unknown ? null : embedTokens,
        jevInputTokens: unknown ? null : jevInput,
        jevOutputTokens: unknown ? null : jevOutput,
        ...savings,
        breakEvenAvoidedTokensPerHit: hits && overhead !== null ? overhead / hits : null,
        outputLengthSensitivity: [0.5, 1, 2, 4].map((multiplier) => ({
          multiplier,
          assumption:
            'Arithmetic only: holds decisions and provider overhead fixed; longer answers can change both.',
          netAvoidedTokens:
            overhead === null
              ? null
              : baselineInput -
                remainingInput +
                (baselineOutput - remainingOutput) * multiplier -
                overhead,
        })),
        netSavingsPercent:
          savings.netAvoidedTokens === null
            ? null
            : (100 * savings.netAvoidedTokens) / (baselineInput + baselineOutput),
        baselineDollars,
        actualDollars,
        netDollars:
          baselineDollars !== null && actualDollars !== null
            ? baselineDollars - actualDollars
            : null,
        lookupP50Ms: latencies[Math.floor(latencies.length * 0.5)],
        lookupP95Ms: latencies[Math.min(latencies.length - 1, Math.floor(latencies.length * 0.95))],
        fallbacks: decisions.filter((d) => d.status === 'error-fallback').length,
        decisions,
      });
    }
  }

  return {
    aggregates: aggregateWorkloads(results),
    kind: options.live ? 'live-provider-synthetic-workloads' : 'offline-workload-simulation',
    createdAt: new Date().toISOString(),
    threshold,
    optimized,
    advanced: !!options.advanced,
    optimizationPolicy: optimized
      ? {
          rejectNumericChanges: !!options.advanced,
          directCandidateLimit: 3,
          decisionCacheSize: 1000,
          minSemanticCompletionTokens: 128,
        }
      : null,
    sharedTextMinCharacters: options.advanced ? 1024 : null,
    verifierPayload: options.advanced ? 'shared-answer-text-v2' : 'exact-common-prefix-v1',
    developmentBenchmark: true,
    models: { embedding: baseEmbedding.model, verifier: baseVerifier.model },
    physicalProviderCalls: options.live ? calls : 0,
    simulatedProviderCalls: options.live ? 0 : calls,
    methodology:
      'Synthetic development workloads with authored reuse labels; no upstream generation. Upstream tokens use o200k_base estimates; provider overhead uses reported usage. Each strategy starts empty: topK=3, TTL=5 minutes, lookup timeout=1500ms. Net savings subtract embedding and Jev tokens; quality-adjusted savings also charge one corrective response per false hit. Latency excludes generation. Threshold selection is external. Cost controls and model settings are recorded in the JSON. Missing usage makes net savings unavailable. These workloads do not establish production accuracy or savings.',
    prices: options.prices ?? null,
    results,
  };
}

/** Weight savings by actual baseline token counts; never average workload percentages. */
export function aggregateWorkloads(
  rows: {
    strategy: string;
    samples: number;
    baselineInput: number;
    baselineOutput: number;
    netAvoidedTokens: number | null;
    qualityAdjustedNetAvoidedTokens: number | null;
    hits: number;
    falseHits: number;
  }[],
) {
  return [...new Set(rows.map((row) => row.strategy))].map((strategy) => {
    const selected = rows.filter((row) => row.strategy === strategy);
    const baselineTokens = selected.reduce(
      (sum, row) => sum + row.baselineInput + row.baselineOutput,
      0,
    );
    const sum = (key: 'netAvoidedTokens' | 'qualityAdjustedNetAvoidedTokens') =>
      selected.some((row) => row[key] === null)
        ? null
        : selected.reduce((n, row) => n + row[key]!, 0);
    const netAvoidedTokens = sum('netAvoidedTokens');

    return {
      strategy,
      samples: selected.reduce((n, row) => n + row.samples, 0),
      baselineTokens,
      netAvoidedTokens,
      remainingTotalTokens: netAvoidedTokens === null ? null : baselineTokens - netAvoidedTokens,
      netSavingsPercent:
        baselineTokens && netAvoidedTokens !== null
          ? (100 * netAvoidedTokens) / baselineTokens
          : null,
      qualityAdjustedNetAvoidedTokens: sum('qualityAdjustedNetAvoidedTokens'),
      hits: selected.reduce((n, row) => n + row.hits, 0),
      falseHits: selected.reduce((n, row) => n + row.falseHits, 0),
    };
  });
}

export function workloadMarkdown(report: Awaited<ReturnType<typeof runWorkloadSuite>>) {
  const fmt = (n: number | null) => (n === null ? 'unavailable' : n.toFixed(1));

  return (
    `# Jev-cache workload benchmark\n\n${report.methodology}\n\nMode: ${report.kind}. Threshold: ${report.threshold}. External calls: ${report.physicalProviderCalls}.\n\n| Workload | Strategy | Requests | Hits | Wrong hits | Gross tokens avoided | Net tokens avoided | Corrected net tokens | Net savings | Lookup p95 ms |\n|---|---|---:|---:|---:|---:|---:|---:|---:|---:|\n` +
    report.results
      .map(
        (r) =>
          `| ${r.profile} | ${r.strategy} | ${r.samples} | ${r.hits} | ${r.falseHits} | ${r.grossAvoidedTokens} | ${fmt(r.netAvoidedTokens)} | ${fmt(r.qualityAdjustedNetAvoidedTokens)} | ${r.netSavingsPercent === null ? 'unavailable' : fmt(r.netSavingsPercent) + '%'} | ${fmt(r.lookupP95Ms)} |`,
      )
      .join('\n') +
    '\n\n## Total tokens across workloads\n\n| Strategy | Requests | Baseline tokens | Remaining total tokens | Net savings | Wrong hits |\n|---|---:|---:|---:|---:|---:|\n' +
    aggregateWorkloads(report.results)
      .map(
        (r) =>
          `| ${r.strategy} | ${r.samples} | ${r.baselineTokens} | ${fmt(r.remainingTotalTokens)} | ${r.netSavingsPercent === null ? 'unavailable' : fmt(r.netSavingsPercent) + '%'} | ${r.falseHits} |`,
      )
      .join('\n') +
    '\n\nNegative net savings mean verification and embedding used more tokens than reuse avoided. Raw tokens across models are not dollars. Dollar estimates require explicit prices. Check false hits and fallbacks before interpreting savings.\n'
  );
}
