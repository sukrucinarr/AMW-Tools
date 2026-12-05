import type { DecisionRecord } from '@chaqchase/jev-cache-core';
import type { Config } from './config.js';

const sumKnown = (values: (number | undefined)[]) =>
  values.some((v) => v === undefined) ? null : values.reduce<number>((a, v) => a + v!, 0);

export function metrics(events: DecisionRecord[], config: Config) {
  const cost = (
    e: DecisionRecord,
    kind: 'upstreamUsage' | 'avoidedUsage' | 'hypotheticalUsage',
  ) => {
    const usage = e[kind],
      price = config.prices[e.model];

    return usage && price
      ? (usage.prompt_tokens * price.input + usage.completion_tokens * price.output) / 1e6
      : undefined;
  };
  const upstream = events.filter((e) => e.upstreamCalled),
    hits = events.filter(
      (e) => !e.upstreamCalled && ['exact-hit', 'semantic-hit'].includes(e.status),
    ),
    shadow = events.filter((e) => e.status === 'shadow-hit');
  const costs = {
    upstream: sumKnown(upstream.map((e) => cost(e, 'upstreamUsage'))),
    avoided: sumKnown(hits.map((e) => cost(e, 'avoidedUsage'))),
    hypothetical: sumKnown(shadow.map((e) => cost(e, 'hypotheticalUsage'))),
    embedding: sumKnown(
      events
        .filter((e) => e.embeddingCalled)
        .map((e) =>
          config.embedding.inputPricePerMillion === undefined || e.embeddingTokens === undefined
            ? undefined
            : (e.embeddingTokens * config.embedding.inputPricePerMillion) / 1e6,
        ),
    ),
    jev: sumKnown(
      events
        .filter((e) => e.verifierCalled)
        .map((e) =>
          config.jev.inputPricePerMillion === undefined || e.verifierTokens === undefined
            ? undefined
            : (e.verifierTokens * config.jev.inputPricePerMillion) / 1e6,
        ),
    ),
  };
  const percentile = (values: number[], p: number) =>
    values.length
      ? [...values].sort((a, b) => a - b)[
          Math.min(values.length - 1, Math.ceil(values.length * p) - 1)
        ]
      : null;

  return {
    window: {
      count: events.length,
      capacity: config.store.maxDecisions,
      since: events.at(-1)?.at ?? null,
    },
    requests: events.length,
    upstreamCalls: upstream.length,
    hits: hits.length,
    shadowHits: shadow.length,
    hitRate: events.length ? hits.length / events.length : 0,
    statuses: Object.fromEntries(
      ['exact-hit', 'semantic-hit', 'shadow-hit', 'miss', 'bypass', 'error-fallback'].map((s) => [
        s,
        events.filter((e) => e.status === s).length,
      ]),
    ),
    tokens: {
      upstream: sumKnown(upstream.map((e) => e.upstreamUsage?.total_tokens)),
      avoided: sumKnown(hits.map((e) => e.avoidedUsage?.total_tokens)),
      hypothetical: sumKnown(shadow.map((e) => e.hypotheticalUsage?.total_tokens)),
      embedding: sumKnown(events.filter((e) => e.embeddingCalled).map((e) => e.embeddingTokens)),
      jev: sumKnown(events.filter((e) => e.verifierCalled).map((e) => e.verifierTokens)),
    },
    costs,
    estimatedNetSavings:
      costs.avoided !== null && costs.embedding !== null && costs.jev !== null
        ? costs.avoided - costs.embedding - costs.jev
        : null,
    incompleteAccounting: events.some((e) => e.status === 'error-fallback' || e.error),
    latency: {
      lookupP50: percentile(
        events.map((e) => e.lookupMs),
        0.5,
      ),
      lookupP95: percentile(
        events.map((e) => e.lookupMs),
        0.95,
      ),
      totalP50: percentile(
        events.map((e) => e.durationMs),
        0.5,
      ),
      totalP95: percentile(
        events.map((e) => e.durationMs),
        0.95,
      ),
    },
  };
}
