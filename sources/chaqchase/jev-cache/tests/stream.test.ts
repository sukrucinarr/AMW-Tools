import { it, expect } from 'vitest';
import {
  SSEParser,
  StreamCollector,
  replayStream,
  replayResponse,
} from '@chaqchase/jev-cache-core';
import { answer } from './helpers.js';

const bytes = (s: string) => new TextEncoder().encode(s);

it('captures all UTF-8 byte boundaries and CRLF, with usage after finish', () => {
  const r = replayResponse(answer('Hello 👋, café.'));
  const stream = [...replayStream(r, true)].join('').replace(/\n/g, '\r\n');
  const c = new StreamCollector(100000);
  for (const byte of bytes(stream)) c.push(new Uint8Array([byte]));
  expect(c.finish()).toEqual(r);
});

it('handles multi-line SSE fields and comments', () => {
  const events: string[] = [];
  const p = new SSEParser((d) => events.push(d));
  p.push(bytes(':comment\ndata: one\ndata: two\n\n'));
  p.finish();
  expect(events).toEqual(['one\ntwo']);
});

it.each([
  'missing-done',
  'missing-terminal',
  'malformed',
  'oversize',
  'refusal',
  'filtered',
  'tool',
  'extra-after-done',
])('rejects %s', (kind) => {
  let events = [...replayStream(replayResponse(answer('hello')), true)];
  let limit = 10000;
  if (kind === 'missing-done') events.pop();
  if (kind === 'missing-terminal')
    events = events.filter((e) => !e.includes('"finish_reason":"stop"'));
  if (kind === 'malformed') events.splice(1, 0, 'data: {oops}\n\n');
  if (kind === 'oversize') limit = 5;
  if (kind === 'refusal') events[1] = events[1].replace('"content":"hello"', '"refusal":"No"');
  if (kind === 'filtered') events = events.map((e) => e.replace('"stop"', '"content_filter"'));
  if (kind === 'tool') events[1] = events[1].replace('"content":"hello"', '"tool_calls":[]');
  if (kind === 'extra-after-done') events.push(events[0]);
  const c = new StreamCollector(limit);
  c.push(bytes(events.join('')));
  expect(c.finish()).toBeUndefined();
});

it('rejects truncated frames and invalid UTF-8 without throwing to the forwarding path', () => {
  const c = new StreamCollector(1000);
  expect(() => c.push(new Uint8Array([255]))).not.toThrow();
  expect(c.finish()).toBeUndefined();
  const p = new SSEParser(() => {});
  p.push(bytes('data: incomplete'));
  expect(() => p.finish()).toThrow('incomplete');
});
