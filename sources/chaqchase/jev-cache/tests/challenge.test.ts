import { expect, it, vi } from 'vitest';
import { challengeFixtures, longChallengeFixtures, evaluateChallenge } from '../bench/challenge.js';
import { DemoVerifier } from '../bench/providers.js';
import { shareAnswerText } from '@chaqchase/jev-cache-providers';

it('freezes distinct cases and labels; long cases exercise reference encoding', () => {
  const short = challengeFixtures(),
    long = longChallengeFixtures();
  expect(short).toEqual(challengeFixtures());
  expect(long).toEqual(longChallengeFixtures());
  expect(new Set([...short, ...long].map((row) => row.id)).size).toBe(48);
  expect(short.filter((row) => row.reusable)).toHaveLength(12);
  expect(long.filter((row) => row.reusable)).toHaveLength(4);
  for (const fixture of long) {
    const state = shareAnswerText({
      request: fixture.incoming,
      candidates: [
        {
          id: fixture.id,
          request: fixture.cached,
          response: fixture.response,
          partition: 'p',
          namespace: 'n',
          exactKey: 'k',
          version: { generation: 0, revision: 0 },
          createdAt: 1,
          expiresAt: 2,
        },
      ],
    });
    expect('shared_text' in state).toBe(true);
  }
});

it('rejects insufficient live budget before making any call', async () => {
  const verifier = new DemoVerifier();
  const spy = vi.spyOn(verifier, 'evaluate');
  await expect(
    evaluateChallenge(verifier, {
      live: true,
      maxRequests: 1,
      threshold: 0.5,
    }),
  ).rejects.toThrow('budget');
  expect(spy).not.toHaveBeenCalled();
});

it('counts numeric rejections and verifier failures separately from success', async () => {
  const verifier = {
    model: 'unavailable',
    evaluate: async (): Promise<never> => {
      throw new Error('unavailable');
    },
  };
  const result = await evaluateChallenge(verifier, {
    live: false,
    maxRequests: 0,
    threshold: 0.5,
  });
  expect(result.fallbacks).toBe(30);
  expect(result.predictions.filter((row) => row.reason === 'numeric-change')).toHaveLength(6);
  expect(result.trueHits).toBe(0);
  expect(result.recall).toBe(0);
});
