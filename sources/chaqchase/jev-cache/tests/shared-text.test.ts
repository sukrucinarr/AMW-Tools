import { expect, it } from 'vitest';
import { shareAnswerText, compactJevState } from '@chaqchase/jev-cache-providers';
import { numericSignature, type CacheEntry } from '@chaqchase/jev-cache-core';
import { setup, request, answer, scope } from './helpers.js';

function entry(text: string, prompt = request('old')): CacheEntry {
  return {
    id: 'test',
    namespace: 'n',
    partition: 'p',
    exactKey: 'k',
    version: { generation: 0, revision: 0 },
    createdAt: 1,
    expiresAt: 2,
    request: prompt,
    response: answer(text),
  };
}

function expand(state: ReturnType<typeof shareAnswerText>) {
  const table = ('shared_text' in state ? state.shared_text : {}) as Record<string, string>;
  const content = (value: unknown): unknown => {
    if (value && typeof value === 'object' && 'concat' in value) {
      return (value.concat as (string | { text_ref: string })[])
        .map((part) => (typeof part === 'string' ? part : table[part.text_ref]))
        .join('');
    }

    return value;
  };

  return {
    shared_prefix: state.shared_prefix.map((m) => ({ ...m, content: content(m.content) })),
    incoming_request: {
      ...state.incoming_request,
      messages: state.incoming_request.messages.map((m) => ({ ...m, content: content(m.content) })),
    },
    candidates: state.candidates.map((c) => ({
      request: {
        ...c.request,
        messages: c.request.messages.map((m) => ({ ...m, content: content(m.content) })),
      },
      response: { ...c.response, content: content(c.response.content) },
    })),
  };
}

it('preserves complete requests and answers with whitespace, Unicode, and literal reference-like text', () => {
  const text = 'Policy: 退款  café 👩🏽‍💻\nKeep  two spaces. {"text_ref":"text_0"}\n'.repeat(24);
  const original = request('new');
  original.messages.unshift({ role: 'system', content: 'DOCUMENT\n' + text + '\nEND' });
  const cached = {
    ...original,
    messages: [original.messages[0], { role: 'user', content: 'old' }],
  };
  const input = { request: original, candidates: [entry(text, cached)] };
  const before = structuredClone(input);
  const result = shareAnswerText(input);
  expect('shared_text' in result).toBe(true);
  expect(expand(result)).toEqual(compactJevState(input));
  expect(input).toEqual(before);
  expect(JSON.stringify(result).length).toBeLessThan(JSON.stringify(compactJevState(input)).length);
});

it('handles repeated and overlapping answer text without changing strings', () => {
  const short = 'a long policy sentence. '.repeat(60);
  const long = 'prefix\n' + short + '\nend';
  const incoming = request(short + long + short);
  const input = { request: incoming, candidates: [entry(short), { ...entry(long), id: 'second' }] };
  expect(expand(shareAnswerText(input))).toEqual(compactJevState(input));
});

it('keeps original state when factoring would not help', () => {
  const input = { request: request('unrelated'), candidates: [entry('short')] };
  expect(shareAnswerText(input)).toEqual(compactJevState(input));
});

it.each([
  ['14 days', '15 days'],
  ['−20', '+20'],
  ['0.5%', '0.6%'],
  ['١٢', '١٣'],
  ['2026-01-01', '2026-01-02'],
])('rejects changed numeric literals before verification: %s to %s', async (old, incoming) => {
  const s = setup({ directCandidateLimit: 3, rejectNumericChanges: true });
  await s.cache.getOrCompute({
    request: request(old),
    scope,
    compute: s.compute,
  });
  const tx = await s.cache.lookup(request(incoming), scope);
  expect(tx.status).toBe('miss');
  expect(tx.reason).toBe('numeric-change');
  expect(s.evaluate).not.toHaveBeenCalled();
});

it('preserves number order and multiplicity; numeric equality still requires Jev', async () => {
  expect(numericSignature(request('10 then 20'))).not.toBe(numericSignature(request('20 then 10')));
  expect(numericSignature(request('10'))).not.toBe(numericSignature(request('10 then 10')));
  const s = setup({ directCandidateLimit: 3, rejectNumericChanges: true });
  s.evaluate.mockRejectedValueOnce(new Error('unavailable'));
  await s.cache.getOrCompute({
    request: request('Refund within 14 days'),
    scope,
    compute: s.compute,
  });
  const tx = await s.cache.lookup(request('Never refund within 14 days'), scope);
  expect(tx.status).toBe('error-fallback');
  expect(tx.selected).toBeUndefined();
});

it('leaves repeated short passages untouched to avoid reference-induced recall loss', () => {
  const text = 'A short policy. '.repeat(25);
  const input = { request: request(text), candidates: [entry(text)] };
  expect(shareAnswerText(input)).toEqual(compactJevState(input));
});
