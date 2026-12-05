import { describe, expect, it } from 'vitest';
import { economics, runWorkloadSuite, workload } from '../bench/workload.js';
import { DemoEmbedding, DemoVerifier } from '../bench/providers.js';

describe('chronological workload benchmark', () => {
  it('accounts for overhead and corrective generations', () => {
    expect(economics(1000, 200, 300, 100)).toEqual({
      grossAvoidedTokens: 800,
      netAvoidedTokens: 500,
      qualityAdjustedNetAvoidedTokens: 400,
    });
    expect(economics(1000, 1000, 300, 0).netAvoidedTokens).toBe(-300);
    expect(economics(1000, 200, null, 0).netAvoidedTokens).toBeNull();
  });
  it('generates deterministic independent labels and token estimates', () => {
    expect(workload('paraphrases')).toEqual(workload('paraphrases'));
    const rows = workload('paraphrases');
    expect(rows[0].answerKey).toBe(rows[3].answerKey);
    expect(rows[0].answerKey).not.toBe(rows[9].answerKey);
    expect(workload('long-answers')[0].response.usage!.completion_tokens).toBeGreaterThan(500);
    expect(() => workload('unique', NaN)).toThrow();
  });
  it('replays warmup, unique traffic, TTL and isolation through the engine', async () => {
    const result = await runWorkloadSuite(new DemoEmbedding(), new DemoVerifier(), {
      count: 12,
      maxRequests: 0,
      live: false,
    });
    const find = (profile: string, strategy: string) =>
      result.results.find((r) => r.profile === profile && r.strategy === strategy)!;
    expect(find('exact-heavy', 'exact-only').hits).toBe(9);
    expect(find('exact-heavy', 'exact-only').embeddingCalls).toBe(0);
    expect(find('unique', 'exact-only').hits).toBe(0);
    expect(find('freshness-and-isolation', 'exact-only').hits).toBe(0);
    expect(find('exact-heavy', 'no-cache').remainingInput).toBe(
      find('exact-heavy', 'no-cache').baselineInput,
    );
    expect(find('paraphrases', 'jev-verified').netAvoidedTokens).toBeNull();
    expect(result.results.every((r) => r.samples === 12)).toBe(true);
  });
  it('fails a budget-exhausted suite instead of reporting a successful fallback', async () => {
    await expect(
      runWorkloadSuite(new DemoEmbedding(), new DemoVerifier(), {
        count: 6,
        maxRequests: 1,
        live: true,
      }),
    ).rejects.toThrow('budget exhausted');
  });
  it('does not assign zero overhead to failed provider calls', async () => {
    const embedding = {
      model: 'failing',
      dimensions: 1,
      async embed(): Promise<never> {
        throw new Error('unavailable');
      },
    };
    const result = await runWorkloadSuite(embedding, new DemoVerifier(), {
      count: 6,
      maxRequests: 0,
      live: false,
    });
    const row = result.results.find((r) => r.strategy === 'jev-verified')!;
    expect(row.fallbacks).toBe(6);
    expect(row.netAvoidedTokens).toBeNull();
  });
});

it('weights aggregate savings by tokens and propagates unknown overhead', async () => {
  const { aggregateWorkloads } = await import('../bench/workload.js');
  const small = {
    strategy: 'example',
    samples: 1,
    baselineInput: 100,
    baselineOutput: 0,
    netAvoidedTokens: 100,
    qualityAdjustedNetAvoidedTokens: 100,
    hits: 1,
    falseHits: 0,
  };
  const large = {
    ...small,
    baselineInput: 900,
    netAvoidedTokens: 0,
    qualityAdjustedNetAvoidedTokens: 0,
    hits: 0,
  };
  expect(aggregateWorkloads([small, large])[0].netSavingsPercent).toBe(10);
  expect(
    aggregateWorkloads([small, { ...large, netAvoidedTokens: null }])[0].remainingTotalTokens,
  ).toBeNull();
});
