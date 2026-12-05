import { createHash } from 'node:crypto';
import type {
  CacheEntry,
  ChatRequest,
  DecisionProvider,
  EmbeddingProvider,
} from '@chaqchase/jev-cache-core';

/** Deliberately limited, offline demonstration adapters. These are not Jev or quality baselines. */
function words(text: string) {
  return text
    .toLowerCase()
    .replace(/how can i|how do i|what are the steps to/g, '')
    .replace(/change|resetting/g, 'reset')
    .replace(/passcode/g, 'password')
    .replace(/[^a-z0-9\s]/g, ' ')
    .split(/\s+/)
    .filter(
      (w) =>
        w &&
        ![
          'a',
          'an',
          'the',
          'please',
          'my',
          'to',
          'for',
          'can',
          'you',
          'me',
          'tell',
          'explain',
        ].includes(w),
    );
}

export class DemoEmbedding implements EmbeddingProvider {
  readonly model = 'offline-hashed-words';
  readonly dimensions = 64;
  async embed(text: string) {
    const vector = Array<number>(64).fill(0);
    for (const word of words(text)) {
      vector[createHash('sha256').update(word).digest()[0] % 64]++;
    }
    if (!vector.some((v) => v !== 0)) vector[0] = 1;

    return { vector };
  }
}

export class DemoVerifier implements DecisionProvider {
  readonly model = 'offline-rule-demo';
  async evaluate({ request, candidates }: { request: ChatRequest; candidates: CacheEntry[] }) {
    const signature = (r: ChatRequest) =>
      r.messages.map((m) => m.role + ':' + words(String(m.content)).sort().join(' ')).join('|');

    return {
      model: this.model,
      decisions: candidates.map((c) => ({
        candidateId: c.id,
        reuseProbability: signature(request) === signature(c.request) ? 0.999 : 0.05,
      })),
    };
  }
}
