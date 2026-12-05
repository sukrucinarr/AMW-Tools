import { it, expect } from 'vitest';
import { metrics } from '../apps/proxy/src/metrics.js';
import { configSchema } from '../apps/proxy/src/config.js';
import { setup, request, scope } from './helpers.js';

const config = configSchema.parse({
  store: { type: 'memory' },
  embedding: {
    model: 'embed',
    dimensions: 2,
    inputPricePerMillion: 1,
  },
  jev: { inputPricePerMillion: 1 },
  prices: { 'test-model': { input: 1, output: 2 } },
  applications: [
    {
      id: 'a',
      keyEnv: 'KEY',
      upstream: { models: ['test-model'] },
    },
  ],
});

it('subtracts all known verifier and embedding costs from estimated avoided generation', async () => {
  const s = setup();
  await s.cache.getOrCompute({
    request: request('a'),
    scope,
    compute: s.compute,
  });
  await s.cache.getOrCompute({
    request: request('b'),
    scope,
    compute: s.compute,
  });
  const result = metrics(await s.store.decisions(), config);
  expect(result.tokens.avoided).toBe(70);
  expect(result.costs.embedding).toBeCloseTo(0.00001);
  expect(result.costs.jev).toBeCloseTo(0.00001);
  expect(result.estimatedNetSavings).toBeCloseTo(0.00009);
});

it('does not claim a failed verifier call was free', async () => {
  const s = setup();
  await s.cache.getOrCompute({
    request: request('a'),
    scope,
    compute: s.compute,
  });
  s.evaluate.mockRejectedValue(new Error('timeout'));
  await s.cache.getOrCompute({
    request: request('b'),
    scope,
    compute: s.compute,
  });
  const result = metrics(await s.store.decisions(), config);
  expect(result.costs.jev).toBeNull();
  expect(result.estimatedNetSavings).toBeNull();
  expect(result.incompleteAccounting).toBe(true);
});
