// Shared test helpers: a fake Anthropic client, a fake shell, and a runtime in a
// temporary data folder with every approval set to "don't ask".
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { after } from 'node:test';
import { HopBotRuntime } from '../src/core/runtime.js';
import { FileSecrets } from '../src/core/store.js';

const tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'hopbot-test-')));
after(() => fs.rmSync(tmp, { recursive: true, force: true }));
let n = 0;

export function freshDir(name = 'rt') {
  return path.join(tmp, `${name}-${n++}`);
}

export function text(t, usage = 100) {
  return { role: 'assistant', model: 'claude-opus-5-5', stop_reason: 'end_turn', content: [{ type: 'text', text: t }], usage: { input_tokens: usage, output_tokens: 10 } };
}

export function toolCall(id, name, input, usage = 100) {
  return { role: 'assistant', model: 'claude-opus-5-5', stop_reason: 'tool_use', content: [{ type: 'tool_use', id, name, input }], usage: { input_tokens: usage, output_tokens: 10 } };
}

/** The last user message's text blocks, joined (skipping trailing system notes). */
export function lastUserText(params) {
  const user = [...params.messages].reverse().find((m) => m.role === 'user');
  if (!user || typeof user.content === 'string') return user?.content ?? '';
  return user.content.filter((b) => b.type === 'text').map((b) => b.text).join('\n');
}

/** The tool_result in the last message, if the last message is tool results. */
export function lastToolResult(params) {
  const last = params.messages.at(-1);
  return last.role === 'user' && Array.isArray(last.content) ? last.content.find((b) => b.type === 'tool_result') ?? null : null;
}

/** All tool_result blocks in a thread. */
export function toolResults(thread) {
  return thread.messages.flatMap((m) => (m.role === 'user' && Array.isArray(m.content) ? m.content : [])).filter((b) => b.type === 'tool_result');
}

/** A fake Anthropic client: `respond(params, i)` returns each message (or a promise of one). */
export function fakeClient(respond) {
  const requests = [];
  return {
    requests,
    beta: {
      messages: {
        stream(params, { signal } = {}) {
          requests.push(structuredClone(params));
          const reply = Promise.resolve(respond(params, requests.length - 1));
          const aborted = new Promise((_, reject) => signal?.addEventListener('abort', () => reject(new Error('aborted')), { once: true }));
          const pending = Promise.race([reply, aborted]);
          pending.catch(() => {});
          return {
            async *[Symbol.asyncIterator]() {
              const message = await pending;
              for (const [index, block] of message.content.entries()) yield { type: 'content_block_start', index, content_block: block };
            },
            finalMessage: () => pending,
          };
        },
      },
    },
  };
}

export class FakeShell {
  constructor() {
    this.calls = [];
    this.disposed = [];
  }
  async run({ chatId, cwd, command }) {
    this.calls.push({ chatId, cwd, command });
    return { output: `ran in ${cwd}`, exitCode: 0, timedOut: false };
  }
  async restart() {}
  async dispose(id) {
    this.disposed.push(id);
  }
}

export function makeRuntime(respond, { dir = freshDir(), approvals = {}, ...options } = {}) {
  const client = fakeClient(respond);
  const runtime = new HopBotRuntime({
    dataDir: dir,
    secrets: new FileSecrets(path.join(dir, 'secrets.json')),
    shell: new FakeShell(),
    host: { kind: 'server', name: 'test', label: 'a test server' },
    createClient: () => client,
    ...options,
  });
  runtime.store.updateSettings({
    workspace: path.join(dir, 'workspace'),
    approvals: { shell: 'auto', write: 'auto', computer: 'auto', agent: 'auto', routine: 'auto', ...approvals },
  });
  return { runtime, client, dir };
}

export function events(runtime) {
  const log = [];
  runtime.on('event', (e) => log.push(e));
  return log;
}

/** Resolves with the first event matching `predicate({ channel, payload })`. */
export function nextEvent(runtime, predicate) {
  return new Promise((resolve) => {
    const onEvent = (event) => {
      if (predicate(event)) {
        runtime.off('event', onEvent);
        resolve(event);
      }
    };
    runtime.on('event', onEvent);
  });
}

/** Resolves when the thread `chatId` has ended `count` more turns. */
export function turnEnds(runtime, chatId, count = 1) {
  return new Promise((resolve) => {
    let seen = 0;
    const onEvent = ({ channel, payload }) => {
      if (channel === 'agent:event' && payload.chatId === chatId && payload.type === 'turn-end' && ++seen === count) {
        runtime.off('event', onEvent);
        resolve();
      }
    };
    runtime.on('event', onEvent);
  });
}

/** Sends a message and waits until that agent's turn ends. */
export async function send(runtime, agentId, message) {
  const done = turnEnds(runtime, agentId);
  await runtime.call('agent.send', [agentId, typeof message === 'string' ? { text: message } : message]);
  await done;
  return runtime.store.getThread(agentId);
}

/** Waits until `check()` is truthy, polling on real timers. */
export async function until(check, { timeout = 5000, interval = 5 } = {}) {
  const start = Date.now();
  for (;;) {
    const value = await check();
    if (value) return value;
    if (Date.now() - start > timeout) throw new Error('timed out waiting');
    await new Promise((r) => setTimeout(r, interval));
  }
}

export const primaryId = (runtime) => runtime.store.primaryAgentId;
