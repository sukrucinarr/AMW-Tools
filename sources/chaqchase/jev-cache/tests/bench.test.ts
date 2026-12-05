import { it, expect } from 'vitest';
import { evaluate, report, tune } from '../bench/evaluate.js';
import { DemoEmbedding, DemoVerifier } from '../bench/providers.js';

it('reports denominators and labels mock output as simulation', async () => {
  const result = await evaluate(new DemoEmbedding(), new DemoVerifier(), {
    live: false,
    maxRequests: 78,
  });
  expect(result.kind).toBe('offline-simulation');
  expect(result.predictions).toHaveLength(26);
  expect(result.heldOut['no-cache'].callsAvoided).toBe(0);
  expect(result.netSavings).toBeNull();
});

it('separates threshold tuning from the held-out split', () => {
  const rows = [
    {
      id: 'train',
      split: 'tune',
      category: 'x',
      reusable: true,
      exact: false,
      similarity: 0.9,
      probability: 0.99,
      latencyMs: 1,
    },
    {
      id: 'test',
      split: 'test',
      category: 'x',
      reusable: false,
      exact: false,
      similarity: 0.99,
      probability: 1,
      latencyMs: 1,
    },
  ];
  expect(tune(rows).selectedThreshold).toBe(0.5);
  expect(report(rows, 0.99)['jev-verified'].falseHits).toBe(1);
});
