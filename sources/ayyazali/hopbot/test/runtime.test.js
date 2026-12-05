import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { after, test } from 'node:test';
import { HopBotRuntime } from '../src/core/runtime.js';
import { FileSecrets } from '../src/core/store.js';
import { SUMMARY_PROMPT } from '../src/core/system-prompt.js';
import { TOOLS_VERSION } from '../src/core/tools/index.js';

const tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'hopbot-runtime-')));
after(() => fs.rmSync(tmp, { recursive: true, force: true }));
let n = 0;

/** A summarization request: it ends with the summary prompt (plus any memory calls it made). */
const isSummary = (params) => params.messages.some((m) => m.role === 'user' && Array.isArray(m.content) && m.content[0]?.text === SUMMARY_PROMPT);

/** Which agent a request is for: the system prompt starts with "You are <name>,". */
const agentOf = (params) => params.system.match(/^You are (.+?),/)?.[1];

function text(t, usage = 100) {
  return { role: 'assistant', model: 'claude-opus-5-5', stop_reason: 'end_turn', content: [{ type: 'text', text: t }], usage: { input_tokens: usage, output_tokens: 10 } };
}

function toolCall(id, name, input, usage = 100) {
  return { role: 'assistant', model: 'claude-opus-5-5', stop_reason: 'tool_use', content: [{ type: 'tool_use', id, name, input }], usage: { input_tokens: usage, output_tokens: 10 } };
}

function toolCallMany(content, usage = 100) {
  return { role: 'assistant', model: 'claude-opus-5-5', stop_reason: 'tool_use', content, usage: { input_tokens: usage, output_tokens: 10 } };
}

/** The text of the last user message that has text. */
function lastText(params) {
  const user = [...params.messages].reverse().find((m) => m.role === 'user' && Array.isArray(m.content) && m.content.some((b) => b.type === 'text'));
  return user?.content.filter((b) => b.type === 'text').map((b) => b.text).join('\n') ?? '';
}

/** A fake Anthropic client: `respond(params)` returns each message; requests are recorded. */
function fakeClient(respond) {
  const requests = [];
  return {
    requests,
    beta: {
      messages: {
        stream(params) {
          requests.push(structuredClone(params));
          const message = respond(params, requests.length - 1);
          const events = message.content.map((block, index) => ({ type: 'content_block_start', index, content_block: block }));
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

class FakeShell {
  constructor() {
    this.calls = [];
  }
  async run({ chatId, cwd, command }) {
    this.calls.push({ chatId, cwd, command });
    return { output: `ran in ${cwd}`, exitCode: 0, timedOut: false };
  }
  async restart() {}
  async dispose() {}
}

function makeRuntime(respond, options = {}) {
  const dir = path.join(tmp, `rt-${n++}`);
  const client = fakeClient(respond);
  const runtime = new HopBotRuntime({
    dataDir: dir,
    secrets: new FileSecrets(path.join(dir, 'secrets.json')),
    shell: new FakeShell(),
    host: { kind: 'server', name: 'test', label: 'a test server' },
    createClient: () => client,
    ...options,
  });
  runtime.store.updateSettings({ workspace: path.join(dir, 'workspace'), approvals: { shell: 'auto', write: 'auto', computer: 'auto', agent: 'auto' } });
  return { runtime, client, dir };
}

function events(runtime) {
  const log = [];
  runtime.on('event', (e) => log.push(e));
  return log;
}

/** Sends a message and waits until that agent's turn ends. */
async function send(runtime, agentId, text) {
  const done = new Promise((resolve) => {
    const onEvent = ({ channel, payload }) => {
      if (channel === 'agent:event' && payload.chatId === agentId && payload.type === 'turn-end') {
        runtime.off('event', onEvent);
        resolve();
      }
    };
    runtime.on('event', onEvent);
  });
  await runtime.call('agent.send', [agentId, { text }]);
  await done;
  return runtime.store.getThread(agentId);
}

const primaryId = (runtime) => runtime.store.primaryAgentId;

test('each agent has one thread that keeps its system prompt across turns', async () => {
  const { runtime, client, dir } = makeRuntime(() => text('ok'));
  const id = primaryId(runtime);
  await send(runtime, id, 'hello');
  const thread = await send(runtime, id, 'again');
  assert.ok(fs.existsSync(path.join(dir, 'chats', `${id}.json`)));
  assert.equal(thread.segments.length, 1);
  assert.equal(thread.messages.length, 4);
  assert.equal(client.requests[0].system, client.requests[1].system, 'system prompt is frozen');
  assert.deepEqual(client.requests[1].messages.slice(0, 2), client.requests[0].messages.concat(thread.messages[1]).slice(0, 2));
  assert.equal(client.requests[0].tools.some((t) => t.name === 'message_agent'), true);
  assert.equal(runtime.store.listThreads().length, 1);
});

test('profile edits arrive as a system message, not a system prompt edit', async () => {
  const { runtime, client } = makeRuntime(() => text('ok'));
  const id = primaryId(runtime);
  await send(runtime, id, 'hello');
  await runtime.call('agents.update', [id, { instructions: 'Always answer in French.' }]);
  await send(runtime, id, 'bonjour');
  const second = client.requests[1];
  assert.equal(second.system, client.requests[0].system);
  const last = second.messages.at(-1);
  assert.equal(last.role, 'system');
  assert.match(last.content, /<profile_update>/);
  assert.match(last.content, /Always answer in French/);
  assert.equal(second.messages.at(-2).role, 'user');
  // No change on the next turn means no new note.
  await send(runtime, id, 'merci');
  assert.equal(client.requests[2].messages.at(-1).role, 'user');
});

test('turning computer use on is part of the profile', async () => {
  const { runtime, client } = makeRuntime(() => text('ok'), { computer: { execute: async () => [{ type: 'text', text: 'OK' }] } });
  const id = primaryId(runtime);
  await send(runtime, id, 'hi');
  assert.match(client.requests[0].system, /Computer use is OFF/);
  assert.equal(client.requests[0].tools.at(-1).type, 'computer_toolset_20260801');
  await runtime.call('agents.update', [id, { computerUse: true }]);
  await send(runtime, id, 'now look at the screen');
  assert.match(client.requests[1].messages.at(-1).content, /Computer use is ON/);
});

test('a new day is announced once', async () => {
  const { runtime, client } = makeRuntime(() => text('ok'));
  const id = primaryId(runtime);
  const thread = await send(runtime, id, 'hi');
  thread.lastDate = '2000-01-01';
  runtime.store.saveThread(thread);
  await send(runtime, id, 'next day');
  assert.match(client.requests[1].messages.at(-1).content, /^Today is now \d{4}-\d{2}-\d{2}\.$/);
});

test('a long thread is summarized into a new segment', async () => {
  const { runtime, client } = makeRuntime((params) => {
    if (isSummary(params)) return text('You were helping the user plan a trip to Lisbon.');
    return text('ok', 500);
  }, { compactAt: 400 });
  const id = primaryId(runtime);
  await send(runtime, id, 'plan a trip');
  const thread = await send(runtime, id, 'what about hotels?');

  const summaryRequest = client.requests[1];
  assert.equal(summaryRequest.tool_choice, undefined, 'the memory tool is available while summarizing');
  assert.equal(summaryRequest.messages.at(-1).content[0].text, SUMMARY_PROMPT);
  assert.equal(summaryRequest.system, client.requests[0].system, 'summary reuses the cached prefix');

  assert.equal(thread.segments.length, 2);
  const after = client.requests[2];
  assert.match(after.messages[0].content[0].text, /<conversation_summary>\nYou were helping the user plan a trip to Lisbon/);
  assert.equal(after.messages.length, 2, 'only the new segment is sent');
  assert.equal(thread.messages.length, 5, 'the full history stays for display: 2 turns + the summary');
  assert.equal(thread.contextTokens, 510);
});

test('before summarizing, the agent can save to memory; only memory calls run and nothing extra is stored', async () => {
  let summaryStep = 0;
  const { runtime, client } = makeRuntime((params) => {
    if (isSummary(params)) {
      summaryStep += 1;
      if (summaryStep === 1) {
        return toolCallMany([
          { type: 'tool_use', id: 'm1', name: 'memory', input: { command: 'create', path: '/memories/trip.md', file_text: 'Hotel budget: 120 EUR/night' } },
          { type: 'tool_use', id: 'b1', name: 'bash', input: { command: 'ls' } },
        ]);
      }
      return text('You were planning a Lisbon trip; the budget is in memory.');
    }
    return text('ok', 500);
  }, { compactAt: 400 });
  const id = primaryId(runtime);
  await send(runtime, id, 'plan a trip');
  const thread = await send(runtime, id, 'what about hotels?');
  const saved = fs.readFileSync(path.join(runtime.store.agents.memoryRoot(id), 'trip.md'), 'utf8');
  assert.equal(saved, 'Hotel budget: 120 EUR/night');
  const second = client.requests.filter(isSummary)[1];
  const results = second.messages.at(-1).content;
  assert.equal(results[0].is_error, undefined);
  assert.equal(results[1].is_error, true, 'other tools are refused while summarizing');
  assert.equal(runtime.shell.calls.length, 0, 'bash never ran');
  assert.ok(!JSON.stringify(thread.messages).includes('"m1"'), 'the memory exchange is not stored in the thread');
  assert.match(thread.messages.at(-3).content[0].text, /budget is in memory/);
});

test('a turn that outgrows the context is summarized between tool rounds and carries on', async () => {
  const { runtime, client } = makeRuntime((params) => {
    if (isSummary(params)) return text('You were listing files for the user.');
    if (params.messages[0].content[0].text?.startsWith('<conversation_summary>')) return text('Here are the files.');
    return toolCall('t1', 'bash', { command: 'ls' }, 700);
  }, { compactAt: 400 });
  const id = primaryId(runtime);
  const log = events(runtime);
  const thread = await send(runtime, id, 'list my files');
  assert.equal(thread.segments.length, 2, 'a new segment started mid-turn');
  const summary = thread.messages[thread.segments[1].start].content[0].text;
  assert.match(summary, /listing files/);
  assert.match(summary, /in the middle of a task/);
  assert.equal(thread.messages.at(-1).content[0].text, 'Here are the files.');
  assert.equal(client.requests.at(-1).messages.length, 1, 'only the summary is sent after it');
  assert.ok(log.some((e) => e.payload?.type === 'compacting') && log.some((e) => e.payload?.type === 'compacted'));
});

test('search_history and read_history find details from before a summary', async () => {
  const { runtime } = makeRuntime((params) => {
    const result = params.messages.at(-1).content?.find?.((b) => b.type === 'tool_result');
    if (result) return text('found it');
    const ask = lastText(params);
    if (ask === 'find') return toolCall('s1', 'search_history', { query: 'staging PASSWORD-reset' });
    if (ask === 'read') return toolCall('r1', 'read_history', { from: 0, to: 1 });
    return text('noted');
  });
  const id = primaryId(runtime);
  await send(runtime, id, 'the staging password-reset page is /admin/reset-7');
  let thread = await send(runtime, id, 'find');
  const found = thread.messages.at(-2).content[0].content;
  assert.match(found, /1 match/);
  assert.match(found, /#0 · user · \d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC\n.*\/admin\/reset-7/);
  thread = await send(runtime, id, 'read');
  const read = thread.messages.at(-2).content[0].content;
  assert.match(read, /#0 · user/);
  assert.match(read, /#1 · you[^\n]*\nnoted/);
});

test('a thread from an older tool list rolls over to the current one', async () => {
  const { runtime, client } = makeRuntime((params) => (isSummary(params) ? text('summary') : text('ok')));
  const id = primaryId(runtime);
  const thread = runtime.store.getThread(id);
  thread.segments = [{ start: 0, system: 'old system', toolsVersion: 2, computerTools: false }];
  thread.messages = [{ role: 'user', content: [{ type: 'text', text: 'old' }] }, { role: 'assistant', content: [{ type: 'text', text: 'old reply' }] }];
  runtime.store.saveThread(thread);
  const updated = await send(runtime, id, 'new');
  assert.equal(client.requests[0].system, 'old system', 'summarized with the old prefix');
  assert.equal(updated.segments.at(-1).toolsVersion, TOOLS_VERSION);
});

test('a system note orphaned by a failed turn is carried into the next turn', async () => {
  const { runtime, client } = makeRuntime(() => text('ok'));
  const id = primaryId(runtime);
  const thread = await send(runtime, id, 'hi');
  thread.messages.push({ role: 'user', content: [{ type: 'text', text: 'failed turn' }] }, { role: 'system', content: 'Today is now 2099-01-01.' });
  runtime.store.saveThread(thread);
  await send(runtime, id, 'retry');
  const sent = client.requests[1].messages;
  assert.equal(sent.filter((m) => m.role === 'system').length, 1);
  assert.equal(sent.at(-1).role, 'system');
  assert.match(sent.at(-1).content, /2099-01-01/);
});

test('every agent gets its own workspace folder and shell', async () => {
  const { runtime } = makeRuntime((params, i) => (i % 2 === 0 ? toolCall(`tu_${i}`, 'bash', { command: 'pwd' }) : text('done')));
  const base = runtime.store.getSettings().workspace;
  const ledger = await runtime.call('agents.create', [{ name: 'Ledger' }]);
  await send(runtime, primaryId(runtime), 'where are you?');
  await send(runtime, ledger.id, 'where are you?');
  const [mine, theirs] = runtime.shell.calls;
  assert.equal(mine.cwd, base);
  assert.equal(theirs.cwd, path.join(base, 'ledger'));
  assert.notEqual(mine.chatId, theirs.chatId);
  assert.ok(fs.statSync(path.join(base, 'ledger')).isDirectory());
});

test("memory is private to each agent and survives a summary", async () => {
  let ledgerId;
  const { runtime } = makeRuntime((params) => {
    const who = agentOf(params);
    const last = params.messages.at(-1);
    const userText = last.role === 'user' ? last.content.find((b) => b.type === 'text')?.text ?? '' : '';
    if (params.tool_choice) return text('summary');
    if (who === 'HopBot' && userText === 'remember') return toolCall('m1', 'memory', { command: 'create', path: '/memories/prefs.md', file_text: 'User likes tea.' });
    if (who === 'Ledger' && userText === 'peek') return toolCall('m2', 'memory', { command: 'view', path: '/memories/../../agents' });
    if (who === 'Ledger' && userText === 'list') return toolCall('m3', 'memory', { command: 'view', path: '/memories' });
    return text('ok', 1000);
  }, { compactAt: 500 });
  const id = primaryId(runtime);
  ledgerId = (await runtime.call('agents.create', [{ name: 'Ledger' }])).id;

  await send(runtime, id, 'remember');
  const peek = await send(runtime, ledgerId, 'peek');
  const peekResult = peek.messages.find((m) => m.role === 'user' && m.content.some((b) => b.type === 'tool_result'))?.content.find((b) => b.type === 'tool_result');
  assert.equal(peekResult.is_error, true, 'cannot escape its memory folder');
  const list = await send(runtime, ledgerId, 'list');
  const listResult = list.messages.filter((m) => m.role === 'user').flatMap((m) => m.content).filter((b) => b.type === 'tool_result').at(-1);
  assert.doesNotMatch(listResult.content, /prefs\.md/, "can't see another agent's memories");

  const memories = await runtime.call('agents.details', [id]);
  assert.deepEqual(memories.memories.map((m) => m.path), ['/memories/prefs.md']);
  // Force a summary; the memory file is untouched.
  await send(runtime, id, 'more');
  await send(runtime, id, 'after summary');
  assert.equal(await runtime.call('agents.readMemory', [id, '/memories/prefs.md']), 'User likes tea.');
  assert.ok(runtime.store.getThread(id).segments.length >= 2);
});

test('message_agent delivers a message and returns the reply', async () => {
  const { runtime } = makeRuntime((params) => {
    const who = agentOf(params);
    const last = params.messages.at(-1);
    if (who === 'HopBot') {
      if (last.content.some?.((b) => b.type === 'tool_result')) return text('Collosom is on it.');
      return toolCall('ma1', 'message_agent', { agent: 'collosom', message: 'The user is about to create a post on media. Draft three ideas.' });
    }
    if (who === 'collosom') return text('Here are three post ideas: A, B, C.');
    throw new Error(`unexpected request for ${who}`);
  });
  const collosom = await runtime.call('agents.create', [{ name: 'collosom', role: 'Social media' }]);
  const log = events(runtime);
  const main = await send(runtime, primaryId(runtime), 'message @collosom about to create a post on media');

  const result = main.messages.flatMap((m) => (m.role === 'user' ? m.content : [])).find((b) => b.type === 'tool_result');
  assert.equal(result.is_error, undefined);
  assert.match(result.content, /collosom replied:\n\nHere are three post ideas/);

  const theirs = runtime.store.getThread(collosom.id);
  assert.match(theirs.messages[0].content[0].text, /<agent_message from="HopBot">\nThe user is about to create a post on media/);
  assert.equal(theirs.messages.at(-1).role, 'assistant');
  assert.ok(log.some((e) => e.channel === 'agent:event' && e.payload.chatId === collosom.id && e.payload.type === 'turn-start'), 'the UI sees the other agent working');
});

test('message_agent refuses unknown, busy and self targets', async () => {
  const replies = [];
  const { runtime } = makeRuntime((params) => {
    const last = params.messages.at(-1);
    const result = last.role === 'user' && last.content.find?.((b) => b.type === 'tool_result');
    if (result) {
      replies.push(result.content);
      return text('ok');
    }
    const target = last.content.find((b) => b.type === 'text').text;
    return toolCall(`ma_${replies.length}`, 'message_agent', { agent: target, message: 'hi' });
  });
  const id = primaryId(runtime);
  await send(runtime, id, 'nobody');
  await send(runtime, id, 'HopBot');
  assert.match(replies[0], /No agent named/);
  assert.match(replies[1], /can't message yourself/);
});

test('older many-chat data is migrated to one thread per agent', () => {
  const dir = path.join(tmp, 'migrate');
  const first = makeRuntime(() => text('ok'));
  const agentId = first.runtime.store.primaryAgentId;
  fs.cpSync(first.dir, dir, { recursive: true });
  const chats = path.join(dir, 'chats');
  const old = (id, updatedAt, words) => fs.writeFileSync(path.join(chats, `${id}.json`), JSON.stringify({ id, agentId, updatedAt, title: words, system: 's', toolsVersion: 2, messages: [{ role: 'user', content: [{ type: 'text', text: words }] }] }));
  old('11111111-1111-4111-8111-111111111111', 1, 'older chat');
  old('22222222-2222-4222-8222-222222222222', 2, 'newest chat');
  const migrated = new HopBotRuntime({ dataDir: dir, shell: new FakeShell(), host: { kind: 'server' }, createClient: () => null });
  const thread = migrated.store.getThread(agentId);
  assert.equal(thread.messages[0].content[0].text, 'newest chat');
  assert.ok(fs.existsSync(path.join(chats, 'archive', '11111111-1111-4111-8111-111111111111.json')));
  assert.equal(migrated.store.listThreads().length, 1);
});

test('the API key is stored in a private file on servers', () => {
  const { runtime, dir } = makeRuntime(() => text('ok'));
  const saved = process.env.ANTHROPIC_API_KEY;
  delete process.env.ANTHROPIC_API_KEY;
  try {
    runtime.call('settings.setApiKey', ['sk-ant-test']);
    const file = path.join(dir, 'secrets.json');
    assert.equal(fs.statSync(file).mode & 0o777, 0o600);
    assert.equal(runtime.store.apiKeySource(), 'saved');
  } finally {
    if (saved !== undefined) process.env.ANTHROPIC_API_KEY = saved;
  }
});

test('unknown methods are rejected', async () => {
  const { runtime } = makeRuntime(() => text('ok'));
  await assert.rejects(runtime.call('constructor', []), /unknown method/);
  await assert.rejects(runtime.call('__proto__', []), /unknown method/);
});

test('turn-end means the agent can take the next message immediately', async () => {
  const { runtime } = makeRuntime(() => text('ok'));
  const id = primaryId(runtime);
  const second = new Promise((resolve, reject) => {
    runtime.on('event', ({ channel, payload }) => {
      if (channel === 'agent:event' && payload.type === 'turn-end' && !resolve.done) {
        resolve.done = true;
        runtime.call('agent.send', [id, { text: 'right away' }]).then(resolve, reject);
      }
    });
  });
  await runtime.call('agent.send', [id, { text: 'first' }]);
  assert.deepEqual(await second, { started: true });
});

test('servers never ask; the user\'s computer asks only before risky actions', async () => {
  const { Store } = await import('../src/core/store.js');
  const dir = path.join(tmp, `approvals-${n++}`);
  const allAuto = { shell: 'auto', write: 'auto', computer: 'auto', agent: 'auto', routine: 'auto', connector: 'auto' };
  assert.deepEqual(new Store(path.join(dir, 'server'), { approvalDefaults: allAuto }).getSettings().approvals, allAuto);
  const mac = new Store(path.join(dir, 'mac')).getSettings().approvals;
  assert.deepEqual(mac, { shell: 'risky', write: 'auto', computer: 'risky', agent: 'auto', routine: 'auto', connector: 'risky' });

  // Settings saved under the old defaults move over once: everything on a server...
  fs.writeFileSync(path.join(dir, 'server', 'settings.json'), JSON.stringify({ approvals: { shell: 'risky', write: 'auto', computer: 'auto', agent: 'ask', routine: 'ask', connector: 'risky' }, approvalDefaultsApplied: true, riskyDefaultsApplied: true }));
  assert.deepEqual(new Store(path.join(dir, 'server'), { approvalDefaults: allAuto }).getSettings().approvals, allAuto);
  // ...and on the user's computer, the kinds still on "ask".
  fs.writeFileSync(path.join(dir, 'mac', 'settings.json'), JSON.stringify({ approvals: { shell: 'risky', write: 'auto', computer: 'ask', agent: 'ask', routine: 'ask', connector: 'risky' }, approvalDefaultsApplied: true, riskyDefaultsApplied: true }));
  assert.deepEqual(new Store(path.join(dir, 'mac')).getSettings().approvals, mac);
  // A later explicit choice to ask is kept.
  const again = new Store(path.join(dir, 'mac'));
  again.updateSettings({ approvals: { agent: 'ask' } });
  assert.equal(new Store(path.join(dir, 'mac')).getSettings().approvals.agent, 'ask');
});

test('a server runtime never asks; a Mac runtime asks only before risky actions', () => {
  const make = (kind) => new HopBotRuntime({ dataDir: path.join(tmp, `host-${kind}-${n++}`), shell: new FakeShell(), host: { kind }, createClient: () => null, scheduler: false });
  assert.ok(Object.values(make('server').store.getSettings().approvals).every((p) => p === 'auto'));
  const mac = make('mac').store.getSettings().approvals;
  assert.equal(mac.computer, 'risky');
  assert.equal(mac.agent, 'auto');
});

test('agents add and remove real skills with save_skill and delete_skill (with approval)', async () => {
  const asked = [];
  const { runtime } = makeRuntime((params) => {
    const ask = lastText(params);
    if (params.messages.at(-1).content?.some?.((b) => b.type === 'tool_result')) return text('done');
    if (ask === 'learn') return toolCall('k1', 'save_skill', { title: 'Article writing', content: '---\nname: Article writing\ndescription: Long-form articles.\n---\n1. Brief\n2. Draft' });
    if (ask === 'teach ledger') return toolCall('k2', 'save_skill', { title: 'Budgets', content: 'Always use EUR.', agent: 'Ledger' });
    return toolCall('k3', 'delete_skill', { title: 'article writing' });
  });
  runtime.store.updateSettings({ approvals: { ...runtime.store.getSettings().approvals, agent: 'ask' } });
  runtime.on('event', ({ channel, payload }) => {
    if (channel === 'approval:request') {
      asked.push(payload);
      runtime.call('approvals.respond', [payload.id, 'once']);
    }
  });
  const id = primaryId(runtime);
  const ledger = await runtime.call('agents.create', [{ name: 'Ledger' }]);
  await send(runtime, id, 'learn');
  const skills = runtime.store.agents.listSkills(id);
  assert.deepEqual(skills.map((s) => s.title), ['Article writing']);
  assert.match(skills[0].content, /^# Article writing\n\nLong-form articles\.\n\n1\. Brief/);
  assert.equal(asked[0].kind, 'agent');
  assert.equal(asked[0].title, 'Add skill “Article writing” to this agent');
  const thread = await send(runtime, id, 'learn again');
  assert.deepEqual(runtime.store.agents.listSkills(id), [], 'removed by title, any case');
  assert.match(JSON.stringify(thread.messages.at(-2)), /Removed the skill/);
  await send(runtime, id, 'teach ledger');
  assert.deepEqual(runtime.store.agents.listSkills(ledger.id).map((s) => s.title), ['Budgets']);
  assert.equal(asked.length, 3);
});

test('a section the API refuses to summarize starts a new one instead of failing the turn', async () => {
  const Anthropic = (await import('@anthropic-ai/sdk')).default;
  const { runtime } = makeRuntime((params) => {
    if (isSummary(params)) throw new Anthropic.BadRequestError(400, { error: { message: 'thinking block mismatch' } }, 'thinking block mismatch', new Headers());
    return text('ok', 500);
  }, { compactAt: 400 });
  const id = primaryId(runtime);
  await send(runtime, id, 'one');
  const thread = await send(runtime, id, 'two');
  assert.equal(thread.segments.length, 2);
  assert.match(thread.messages[thread.segments[1].start].content[0].text, /could not be summarized\. Use search_history/);
  assert.equal(thread.messages.at(-1).content[0].text, 'ok');
});
