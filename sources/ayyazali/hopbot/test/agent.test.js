import assert from 'node:assert/strict';
import { test } from 'node:test';
import { Agent, requestParams } from '../src/core/agent.js';
import { HALT_TEXT, ToolExecutor, toolDefinitions } from '../src/core/tools/index.js';
import { screenshotSize, toDisplayPoint } from '../src/core/geometry.js';

/** A fake Anthropic client that replays scripted responses and records requests. */
function fakeClient(responses) {
  const requests = [];
  return {
    requests,
    beta: {
      messages: {
        stream(params) {
          requests.push(structuredClone(params));
          const message = responses.shift();
          if (!message) throw new Error('no scripted response left');
          const events = message.content.flatMap((block, index) => [
            { type: 'content_block_start', index, content_block: block },
            ...(block.type === 'text' ? [{ type: 'content_block_delta', index, delta: { type: 'text_delta', text: block.text } }] : []),
          ]);
          return {
            async *[Symbol.asyncIterator]() {
              yield* events;
            },
            finalMessage: async () => message,
          };
        },
      },
    },
  };
}

const chatFixture = (computerUse = false) => ({ id: 'chat-1', system: 'sys', workspace: '/tmp', computerUse, messages: [] });

function makeExecutor({ decisions = [], policy = { shell: 'ask', write: 'ask', computer: 'ask' }, shell, computer } = {}) {
  const asked = [];
  const executor = new ToolExecutor({
    runShell: shell ?? (async ({ command }) => ({ output: `ran: ${command}`, exitCode: 0, timedOut: false })),
    restartShell: async () => {},
    computer: computer ?? { execute: async () => [{ type: 'text', text: 'OK' }] },
    requestApproval: async (request) => {
      asked.push(request);
      return decisions.shift() ?? 'once';
    },
    getPolicy: () => policy,
  });
  return { executor, asked };
}

test('requestParams uses the current API shape for Claude Opus 5.5', () => {
  const params = requestParams(chatFixture(true), { model: 'claude-opus-5-5', effort: 'high' });
  assert.equal(params.model, 'claude-opus-5-5');
  assert.deepEqual(params.thinking, { type: 'adaptive', display: 'updates' });
  assert.deepEqual(params.output_config, { effort: 'high' });
  assert.equal(params.fallbacks, 'default');
  assert.deepEqual(params.betas, ['thinking-display-updates-2026-08-18', 'context-management-2025-06-27', 'server-side-fallback-2026-07-01']);
  assert.equal(params.context_management.edits[0].type, 'clear_tool_uses_20250919');
  assert.ok(params.context_management.edits[0].exclude_tools.includes('memory'), 'memory results are never cleared');
  assert.deepEqual(params.tools.at(-1), { type: 'computer_toolset_20260801' });
  assert.equal(params.max_tokens, 64000);
  assert.equal('budget_tokens' in params.thinking, false);
});

test('requestParams leaves out betas a model does not support', () => {
  const params = requestParams(chatFixture(), { model: 'claude-haiku-5-5', effort: 'low' });
  assert.equal(params.fallbacks, undefined);
  assert.deepEqual(params.betas, ['context-management-2025-06-27'], 'only context editing');
  assert.equal(params.thinking.display, 'summarized');
});

test('tool list depends only on the chat, not on later setting changes', () => {
  assert.deepEqual(toolDefinitions({ computerUse: false }).map((t) => t.type), ['bash_20250124', 'text_editor_20250728']);
  assert.equal(toolDefinitions({ computerUse: true }).length, 3);
});

test('agent runs tools and loops until end_turn, keeping history append-only', async () => {
  const thinking = { type: 'thinking', thinking: 'Checking the folder.', signature: 'sig-1' };
  const toolUse = { type: 'tool_use', id: 'tu_1', name: 'bash', input: { command: 'ls' } };
  const client = fakeClient([
    { role: 'assistant', model: 'claude-opus-5-5', stop_reason: 'tool_use', content: [thinking, toolUse] },
    { role: 'assistant', model: 'claude-opus-5-5', stop_reason: 'end_turn', content: [{ type: 'text', text: 'Done.' }] },
  ]);
  const { executor, asked } = makeExecutor();
  const events = [];
  const chat = chatFixture();
  const agent = new Agent({ createClient: () => client, executor, emit: (e) => events.push(e), getSettings: () => ({ model: 'claude-opus-5-5', effort: 'high' }), save: () => {} });

  await agent.send(chat, [{ type: 'text', text: 'list files' }]);

  assert.equal(asked.length, 1);
  assert.equal(asked[0].kind, 'shell');
  assert.equal(chat.messages.length, 4);
  assert.deepEqual(chat.messages[1].content[0], thinking, 'thinking blocks are stored unchanged');
  assert.deepEqual(chat.messages[2].content, [{ type: 'tool_result', tool_use_id: 'tu_1', content: 'ran: ls' }]);
  // The second request contains everything from the first, unchanged, plus new turns.
  assert.deepEqual(client.requests[1].messages.slice(0, 1), client.requests[0].messages);
  assert.equal(client.requests[1].messages.length, 3);
  assert.deepEqual(events.map((e) => e.type).filter((t) => !t.endsWith('-delta') && t !== 'block-start' && t !== 'tool-progress'), [
    'turn-start', 'assistant-message', 'tool-results', 'assistant-message', 'turn-end',
  ]);
});

test('a denied command returns an error result instead of running', async () => {
  let ran = false;
  const { executor } = makeExecutor({ decisions: ['deny'], shell: async () => { ran = true; return { output: '', exitCode: 0 }; } });
  const results = await executor.executeAll(chatFixture(), [{ type: 'tool_use', id: 'tu_1', name: 'bash', input: { command: 'rm -rf x' } }]);
  assert.equal(ran, false);
  assert.equal(results[0].is_error, true);
  assert.match(results[0].content, /denied/);
});

test('"allow for this chat" stops asking for that kind of action', async () => {
  const { executor, asked } = makeExecutor({ decisions: ['chat'] });
  const blocks = [1, 2, 3].map((n) => ({ type: 'tool_use', id: `tu_${n}`, name: 'bash', input: { command: `echo ${n}` } }));
  await executor.executeAll(chatFixture(), blocks);
  assert.equal(asked.length, 1);
});

test('reading files and taking screenshots need no approval', async () => {
  const { executor, asked } = makeExecutor();
  await executor.executeAll(chatFixture(true), [
    { type: 'tool_use', id: 'a', toolset_name: 'computer', name: 'screenshot', input: {} },
  ]);
  assert.equal(asked.length, 0);
});

test('a failed computer action halts the rest of the batch and echoes toolset_name', async () => {
  const computer = {
    calls: [],
    async execute(name) {
      this.calls.push(name);
      if (name === 'left_click') throw new Error('click failed');
      return [{ type: 'text', text: 'OK' }];
    },
  };
  const { executor } = makeExecutor({ policy: { shell: 'ask', write: 'ask', computer: 'auto' }, computer });
  const results = await executor.executeAll(chatFixture(true), [
    { type: 'tool_use', id: 'a', toolset_name: 'computer', name: 'left_click', input: { coordinate: [1, 2] } },
    { type: 'tool_use', id: 'b', toolset_name: 'computer', name: 'type', input: { text: 'hi' } },
    { type: 'tool_use', id: 'c', name: 'bash', input: { command: 'echo ok' } },
  ]);
  assert.deepEqual(computer.calls, ['left_click']);
  assert.equal(results[0].toolset_name, 'computer');
  assert.equal(results[0].is_error, true);
  assert.deepEqual(results[1], { type: 'tool_result', tool_use_id: 'b', toolset_name: 'computer', content: HALT_TEXT, is_error: true });
  assert.equal(results[2].toolset_name, undefined);
  assert.equal(results[2].is_error, undefined);
});

test('a refusal is reported but not stored in history', async () => {
  const client = fakeClient([{ role: 'assistant', stop_reason: 'refusal', stop_details: { explanation: 'nope' }, content: [] }]);
  const { executor } = makeExecutor();
  const events = [];
  const chat = chatFixture();
  const agent = new Agent({ createClient: () => client, executor, emit: (e) => events.push(e), getSettings: () => ({ model: 'claude-opus-5-5', effort: 'high' }), save: () => {} });
  await agent.send(chat, [{ type: 'text', text: 'hi' }]);
  assert.equal(chat.messages.length, 1);
  assert.ok(events.some((e) => e.type === 'refusal' && e.explanation === 'nope'));
});

test('stopping during tools answers every pending tool_use', async () => {
  const controller = new AbortController();
  const { executor } = makeExecutor({
    shell: async () => {
      controller.abort();
      return { output: 'partial', exitCode: 0, timedOut: false };
    },
  });
  const results = await executor.executeAll(
    chatFixture(),
    [1, 2].map((n) => ({ type: 'tool_use', id: `tu_${n}`, name: 'bash', input: { command: 'x' } })),
    { signal: controller.signal },
  );
  assert.equal(results.length, 2);
  assert.match(results[1].content, /stopped/);
});

test('screenshot geometry maps coordinates back to display points', () => {
  assert.deepEqual(screenshotSize(1512, 982), { width: 1280, height: 831 });
  assert.deepEqual(screenshotSize(1024, 768), { width: 1024, height: 768 });
  const shot = { width: 1280, height: 831, pointWidth: 1512, pointHeight: 982, originX: 0, originY: 0 };
  const [x, y] = toDisplayPoint([640, 415.5], shot);
  assert.ok(Math.abs(x - 756) < 0.01 && Math.abs(y - 491) < 0.01);
});

test('unanswered tool calls from a crashed run are answered on the next message', async () => {
  const client = fakeClient([{ role: 'assistant', stop_reason: 'end_turn', content: [{ type: 'text', text: 'ok' }] }]);
  const { executor } = makeExecutor();
  const chat = chatFixture(true);
  chat.messages = [
    { role: 'user', content: [{ type: 'text', text: 'click it' }] },
    { role: 'assistant', content: [{ type: 'tool_use', id: 'tu_9', toolset_name: 'computer', name: 'left_click', input: {} }] },
  ];
  const agent = new Agent({ createClient: () => client, executor, emit: () => {}, getSettings: () => ({ model: 'claude-opus-5-5', effort: 'high' }), save: () => {} });
  await agent.send(chat, [{ type: 'text', text: 'try again' }]);
  const sent = client.requests[0].messages[2].content;
  assert.equal(sent[0].type, 'tool_result');
  assert.equal(sent[0].tool_use_id, 'tu_9');
  assert.equal(sent[0].toolset_name, 'computer');
  assert.deepEqual(sent[1], { type: 'text', text: 'try again' });
});
