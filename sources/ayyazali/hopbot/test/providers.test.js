import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { after, test } from 'node:test';
import Anthropic from '@anthropic-ai/sdk';
import { describeApiError } from '../src/core/agent.js';
import { MissingKeyError, createRouterClient, isModelId, listModels, parseModel } from '../src/core/providers/index.js';
import { OpenAICompatible, buildRequest, convertMessage } from '../src/core/providers/openai-compatible.js';
import { HopBotRuntime } from '../src/core/runtime.js';
import { FileSecrets } from '../src/core/store.js';

const tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'hopbot-providers-')));
after(() => fs.rmSync(tmp, { recursive: true, force: true }));
let n = 0;

/** A server-sent event stream of chat-completion chunks. */
const sse = (chunks) => new Response(chunks.map((c) => `data: ${typeof c === 'string' ? c : JSON.stringify(c)}\n\n`).join(''), { headers: { 'content-type': 'text/event-stream' } });
const delta = (d, finish = null) => ({ id: 'chatcmpl-1', choices: [{ index: 0, delta: d, finish_reason: finish }] });

/** A fetch that answers each request with `respond(body, index)` and records them. */
function fakeFetch(respond) {
  const calls = [];
  const fetch = async (url, init) => {
    const body = init?.body ? JSON.parse(init.body) : null;
    calls.push({ url, headers: init?.headers ?? {}, body });
    return respond(body, calls.length - 1, url);
  };
  return { fetch, calls };
}

test('model ids name their provider', () => {
  assert.deepEqual(parseModel('claude-opus-5-5'), { provider: 'anthropic', id: 'claude-opus-5-5' });
  assert.deepEqual(parseModel('openai:gpt-5.1'), { provider: 'openai', id: 'gpt-5.1' });
  assert.deepEqual(parseModel('openrouter:google/gemini-3-pro'), { provider: 'openrouter', id: 'google/gemini-3-pro' });
  const claude = ['claude-opus-5-5'];
  assert.equal(isModelId('claude-opus-5-5', claude), true);
  assert.equal(isModelId('claude-unknown', claude), false);
  assert.equal(isModelId('openrouter:meta-llama/llama-4-maverick:free', claude), true);
  assert.equal(isModelId('openai:', claude), false);
  assert.equal(isModelId('openai:rm -rf /', claude), false);
});

test('tool results become tool messages, with images and other blocks after them', () => {
  const out = convertMessage({
    role: 'user',
    content: [
      { type: 'tool_result', tool_use_id: 'call_1', content: 'file1\nfile2' },
      { type: 'tool_result', tool_use_id: 'call_2', content: [{ type: 'text', text: 'shot' }, { type: 'image', source: { type: 'base64', media_type: 'image/png', data: 'AAAA' } }], is_error: true },
      { type: 'text', text: 'and this' },
    ],
  });
  assert.deepEqual(out[0], { role: 'tool', tool_call_id: 'call_1', content: 'file1\nfile2' });
  assert.deepEqual(out[1], { role: 'tool', tool_call_id: 'call_2', content: 'Error: shot' });
  assert.equal(out[2].role, 'user');
  assert.equal(out[2].content[1].image_url.url, 'data:image/png;base64,AAAA');
  assert.equal(out[2].content.at(-1).text, 'and this');

  const assistant = convertMessage({ role: 'assistant', content: [{ type: 'thinking', thinking: 'hmm', signature: 'x' }, { type: 'text', text: 'Looking.' }, { type: 'tool_use', id: 'call_9', name: 'bash', input: { command: 'ls' } }] });
  assert.deepEqual(assistant, [{ role: 'assistant', content: 'Looking.', tool_calls: [{ id: 'call_9', type: 'function', function: { name: 'bash', arguments: '{"command":"ls"}' } }] }]);

  const pdf = convertMessage({ role: 'user', content: [{ type: 'document', title: 'r.pdf', source: { type: 'base64', media_type: 'application/pdf', data: 'JVBE' } }, { type: 'text', text: 'read it' }] });
  assert.equal(pdf[0].content[0].file.file_data, 'data:application/pdf;base64,JVBE');
});

test('requests spell out the built-in tools and say what is missing', () => {
  const params = {
    model: 'gpt-5.1',
    system: [{ type: 'text', text: 'You are Scout.' }],
    messages: [{ role: 'user', content: [{ type: 'text', text: 'hi' }] }],
    tools: [
      { type: 'bash_20250124', name: 'bash' },
      { type: 'text_editor_20250728', name: 'str_replace_based_edit_tool' },
      { type: 'memory_20250818', name: 'memory' },
      { name: 'send_to_user', description: 'Send', input_schema: { type: 'object', properties: { message: { type: 'string' } } } },
      { type: 'web_search_20260209', name: 'web_search' },
      { type: 'computer_toolset_20260801' },
    ],
    output_config: { effort: 'max' },
  };
  const body = buildRequest(params, 'openai');
  assert.deepEqual(body.tools.map((t) => t.function.name), ['bash', 'str_replace_based_edit_tool', 'memory', 'send_to_user']);
  assert.equal(body.tools[0].function.parameters.properties.command.type, 'string');
  assert.equal(body.messages[0].role, 'system');
  assert.match(body.messages[0].content, /^You are Scout\./);
  assert.match(body.messages[0].content, /web search and web fetch are not available/);
  assert.match(body.messages[0].content, /Computer use is not available/);
  assert.equal(body.reasoning_effort, 'high');
  assert.equal(body.tool_choice, 'auto');
  assert.equal(buildRequest({ ...params, model: 'gpt-4o' }, 'openai').reasoning_effort, undefined, 'only reasoning models get an effort');
  assert.deepEqual(buildRequest(params, 'openrouter').reasoning, { effort: 'high' });
  assert.equal(buildRequest({ ...params, tool_choice: { type: 'none' } }, 'openai').tools, undefined);
});

test('a streamed reply comes back as Anthropic events and a final message', async () => {
  const { fetch, calls } = fakeFetch(() => sse([
    delta({ role: 'assistant', content: 'Let me ' }),
    delta({ content: 'check.' }),
    delta({ tool_calls: [{ index: 0, id: 'call_abc', type: 'function', function: { name: 'bash', arguments: '{"comm' } }] }),
    delta({ tool_calls: [{ index: 0, function: { arguments: 'and":"ls -la"}' } }] }, 'tool_calls'),
    { id: 'chatcmpl-1', choices: [], usage: { prompt_tokens: 1200, completion_tokens: 30, prompt_tokens_details: { cached_tokens: 1000 } } },
    '[DONE]',
  ]));
  const client = new OpenAICompatible({ provider: 'openai', label: 'OpenAI', apiKey: 'sk-test', baseURL: 'https://api.openai.com/v1', fetch });
  const stream = client.stream({ model: 'gpt-5.1', messages: [{ role: 'user', content: 'hi' }] }, { model: 'openai:gpt-5.1' });
  const seen = [];
  for await (const event of stream) seen.push(event);
  const message = await stream.finalMessage();

  assert.equal(calls[0].url, 'https://api.openai.com/v1/chat/completions');
  assert.equal(calls[0].headers.authorization, 'Bearer sk-test');
  assert.equal(calls[0].body.stream, true);
  assert.deepEqual(seen.filter((e) => e.type === 'content_block_delta').map((e) => e.delta.text), ['Let me ', 'check.']);
  assert.deepEqual(seen.filter((e) => e.type === 'content_block_start').map((e) => e.content_block.type), ['text', 'tool_use']);
  assert.equal(message.model, 'openai:gpt-5.1');
  assert.equal(message.stop_reason, 'tool_use');
  assert.deepEqual(message.content, [{ type: 'text', text: 'Let me check.' }, { type: 'tool_use', id: 'call_abc', name: 'bash', input: { command: 'ls -la' } }]);
  assert.deepEqual(message.usage, { input_tokens: 200, cache_read_input_tokens: 1000, cache_creation_input_tokens: 0, output_tokens: 30 });
});

test('finalMessage works without reading the events (summaries)', async () => {
  const { fetch } = fakeFetch(() => sse([delta({ content: 'The summary.' }, 'stop'), '[DONE]']));
  const client = new OpenAICompatible({ provider: 'openrouter', label: 'OpenRouter', apiKey: 'k', baseURL: 'https://openrouter.ai/api/v1', fetch });
  const message = await client.stream({ model: 'x/y', messages: [] }).finalMessage();
  assert.equal(message.stop_reason, 'end_turn');
  assert.equal(message.content[0].text, 'The summary.');
});

test('provider errors read like the Anthropic ones, naming the provider', async () => {
  const { fetch } = fakeFetch(() => new Response(JSON.stringify({ error: { message: 'Incorrect API key provided', type: 'invalid_request_error' } }), { status: 401, headers: { 'content-type': 'application/json' } }));
  const client = new OpenAICompatible({ provider: 'openai', label: 'OpenAI', apiKey: 'bad', baseURL: 'https://api.openai.com/v1', fetch });
  const error = await client.stream({ model: 'gpt-5', messages: [] }).finalMessage().catch((e) => e);
  assert.ok(error instanceof Anthropic.AuthenticationError);
  assert.equal(describeApiError(error), 'Your OpenAI API key was rejected. Check it in Settings.');

  const credits = await new OpenAICompatible({ provider: 'openrouter', label: 'OpenRouter', apiKey: 'k', baseURL: 'https://openrouter.ai/api/v1', fetch: fakeFetch(() => new Response(JSON.stringify({ error: { message: 'Insufficient credits' } }), { status: 402 })).fetch })
    .stream({ model: 'x', messages: [] }).finalMessage().catch((e) => e);
  assert.equal(describeApiError(credits), 'OpenRouter says the account is out of credits.');

  const bad = await new OpenAICompatible({ provider: 'openai', label: 'OpenAI', apiKey: 'k', baseURL: 'https://api.openai.com/v1', fetch: fakeFetch(() => sse([delta({ tool_calls: [{ index: 0, id: 'c', function: { name: 'bash', arguments: '{"command": ' } }] }, 'tool_calls'), '[DONE]'])).fetch })
    .stream({ model: 'x', messages: [] }).finalMessage().catch((e) => e);
  assert.ok(!(bad instanceof Anthropic.APIError), 'an unreadable tool input is retried, not reported');
});

test('the router sends each model to its provider and asks for missing keys', async () => {
  const { fetch, calls } = fakeFetch(() => sse([delta({ content: 'ok' }, 'stop'), '[DONE]']));
  const keys = { openrouter: 'sk-or-1' };
  const client = createRouterClient((p) => keys[p] ?? null, { fetch });
  const message = await client.beta.messages.stream({ model: 'openrouter:meta-llama/llama-4', messages: [{ role: 'user', content: 'hi' }], output_config: { effort: 'low' } }).finalMessage();
  assert.equal(message.model, 'openrouter:meta-llama/llama-4');
  assert.equal(calls[0].url, 'https://openrouter.ai/api/v1/chat/completions');
  assert.equal(calls[0].body.model, 'meta-llama/llama-4');
  assert.equal(calls[0].headers['x-title'], 'HopBot');
  assert.deepEqual(calls[0].body.reasoning, { effort: 'low' });

  const missing = client.beta.messages.stream({ model: 'openai:gpt-5', messages: [] });
  const error = await (async () => {
    for await (const _ of missing); // eslint-disable-line no-empty
  })().catch((e) => e);
  assert.ok(error instanceof MissingKeyError);
  assert.equal(describeApiError(error), 'Add your OpenAI API key in Settings to use this model.');
});

test('model lists keep only models that can chat with tools', async () => {
  const { fetch, calls } = fakeFetch((_, __, url) => {
    if (url.includes('openai.com')) return Response.json({ data: [{ id: 'gpt-5.1', created: 3 }, { id: 'gpt-4o-audio-preview', created: 2 }, { id: 'text-embedding-3-small', created: 1 }, { id: 'o4-mini', created: 4 }] });
    return Response.json({ data: [{ id: 'x/tools', name: 'Tools Model', context_length: 131072, supported_parameters: ['tools', 'temperature'], created: 2 }, { id: 'x/plain', name: 'Plain', supported_parameters: ['temperature'] }] });
  });
  assert.deepEqual(await listModels('openai', 'sk-1', { fetch }), [{ id: 'openai:o4-mini', label: 'o4-mini' }, { id: 'openai:gpt-5.1', label: 'gpt-5.1' }]);
  assert.deepEqual(await listModels('openrouter', null, { fetch }), [{ id: 'openrouter:x/tools', label: 'Tools Model', context: 131072 }]);
  assert.equal(calls[1].headers.authorization, undefined, 'the OpenRouter list needs no key');
  await assert.rejects(listModels('openai', null, { fetch }), MissingKeyError);
});

test('servers keep one key per provider in their private file', () => {
  const file = path.join(tmp, `secrets-${n++}.json`);
  const secrets = new FileSecrets(file);
  secrets.set('sk-ant-1');
  secrets.set('sk-or-2', 'openrouter');
  assert.equal(secrets.get(), 'sk-ant-1');
  assert.equal(secrets.get('openrouter'), 'sk-or-2');
  assert.equal(secrets.source('openai'), null);
  assert.equal(fs.statSync(file).mode & 0o777, 0o600);
  secrets.set(null);
  assert.equal(secrets.get('openrouter'), 'sk-or-2', 'removing one key keeps the others');
  secrets.set(null, 'openrouter');
  assert.equal(fs.existsSync(file), false);
});

class FakeShell {
  async run({ cwd }) {
    return { output: `ran in ${cwd}`, exitCode: 0, timedOut: false };
  }
  async restart() {}
  async dispose() {}
}

function makeRuntime(respond, options = {}) {
  const dir = path.join(tmp, `rt-${n++}`);
  const { fetch, calls } = fakeFetch(respond);
  let runtime;
  runtime = new HopBotRuntime({
    dataDir: dir,
    secrets: new FileSecrets(path.join(dir, 'secrets.json')),
    shell: new FakeShell(),
    host: { kind: 'server', name: 'test', label: 'a test server' },
    createClient: () => createRouterClient((p) => runtime.store.getApiKey(p), { fetch, getEndpoint: () => runtime.store.getSettings().customBaseURL }),
    scheduler: false,
    ...options,
  });
  runtime.store.updateSettings({ workspace: path.join(dir, 'workspace'), approvals: { shell: 'auto', write: 'auto', computer: 'auto', agent: 'auto' } });
  return { runtime, calls };
}

async function send(runtime, agentId, text) {
  const log = [];
  const done = new Promise((resolve) => {
    const onEvent = ({ channel, payload }) => {
      if (channel !== 'agent:event' || payload.chatId !== agentId) return;
      log.push(payload);
      if (payload.type === 'turn-end') {
        runtime.off('event', onEvent);
        resolve();
      }
    };
    runtime.on('event', onEvent);
  });
  await runtime.call('agent.send', [agentId, { text }]).catch(() => {});
  await done;
  return log;
}

test('an agent on an OpenAI model runs tools and answers through the same loop', async () => {
  const { runtime, calls } = makeRuntime((body) => {
    const last = body.messages.at(-1);
    if (last.role === 'tool') return sse([delta({ content: 'There are two files.' }, 'stop'), '[DONE]']);
    return sse([delta({ tool_calls: [{ index: 0, id: 'call_1', type: 'function', function: { name: 'bash', arguments: '{"command":"ls"}' } }] }, 'tool_calls'), '[DONE]']);
  });
  runtime.store.setApiKey('sk-openai', 'openai');
  await runtime.call('settings.update', [{ model: 'openai:gpt-5.1' }]);
  const agentId = runtime.store.primaryAgentId;
  await send(runtime, agentId, 'what is here?');

  assert.equal(calls.length, 2);
  assert.equal(calls[0].body.model, 'gpt-5.1');
  assert.ok(calls[0].body.tools.some((t) => t.function.name === 'bash'));
  assert.ok(!calls[0].body.tools.some((t) => t.function.name === 'web_search'));
  const toolMessage = calls[1].body.messages.find((m) => m.role === 'tool');
  assert.equal(toolMessage.tool_call_id, 'call_1');
  assert.match(toolMessage.content, /ran in/);
  const thread = runtime.store.getThread(agentId);
  assert.deepEqual(thread.messages.at(-1).content, [{ type: 'text', text: 'There are two files.' }]);
});

test('models from other providers can be added, picked and checked for a key', async () => {
  const { runtime } = makeRuntime(() => sse([delta({ content: 'hi' }, 'stop'), '[DONE]']), { createClient: undefined });
  const models = await runtime.call('models.add', [{ id: 'openrouter:deepseek/deepseek-chat', label: 'DeepSeek V3', context: 64000 }]);
  assert.ok(models.some((m) => m.id === 'openrouter:deepseek/deepseek-chat' && m.provider === 'openrouter'));
  await assert.rejects(runtime.call('models.add', [{ id: 'claude-made-up' }]), /look like/);
  const agentId = runtime.store.primaryAgentId;
  await runtime.call('agents.update', [agentId, { model: 'openrouter:deepseek/deepseek-chat' }]);
  const state = await runtime.call('state.get', []);
  assert.deepEqual(state.apiKeys, { anthropic: null, openai: null, openrouter: null, custom: null });

  // No OpenRouter key yet: the turn stops before any request, saying which key is missing.
  const log = await send(runtime, agentId, 'hello');
  assert.match(log.find((e) => e.type === 'error')?.message ?? '', /Add your OpenRouter API key/);
});

test('a custom endpoint runs local models, with or without a key', async () => {
  assert.deepEqual(parseModel('custom:llama3.1:8b'), { provider: 'custom', id: 'llama3.1:8b' });
  const { fetch, calls } = fakeFetch(() => sse([delta({ content: 'hello from ollama' }, 'stop'), '[DONE]']));
  const client = createRouterClient(() => null, { fetch, getEndpoint: () => 'http://localhost:11434/v1/' });
  const message = await client.beta.messages.stream({ model: 'custom:llama3.1:8b', messages: [{ role: 'user', content: [{ type: 'document', source: { type: 'base64', media_type: 'application/pdf', data: 'JVBE' } }, { type: 'text', text: 'hi' }] }], output_config: { effort: 'high' } }).finalMessage();
  assert.equal(message.content[0].text, 'hello from ollama');
  assert.equal(calls[0].url, 'http://localhost:11434/v1/chat/completions');
  assert.equal(calls[0].body.model, 'llama3.1:8b');
  assert.equal(calls[0].body.reasoning, undefined);
  assert.equal(calls[0].body.reasoning_effort, undefined);
  assert.equal(calls[0].body.messages.at(-1).content, 'hi', 'PDFs are left out for local servers');

  const unset = createRouterClient(() => null, { fetch, getEndpoint: () => '' }).beta.messages.stream({ model: 'custom:x', messages: [] });
  const error = await unset.finalMessage().catch((e) => e);
  assert.match(describeApiError(error), /Set the address of your local or custom model server/);

  const list = fakeFetch(() => Response.json({ object: 'list', data: [{ id: 'llama3.1:8b' }, { id: 'qwen2.5:14b' }] }));
  assert.deepEqual(await listModels('custom', null, { fetch: list.fetch, baseURL: 'http://localhost:11434/v1' }), [{ id: 'custom:llama3.1:8b', label: 'llama3.1:8b' }, { id: 'custom:qwen2.5:14b', label: 'qwen2.5:14b' }]);
  assert.equal(list.calls[0].url, 'http://localhost:11434/v1/models');
  const down = await listModels('custom', null, { fetch: async () => { throw new TypeError('fetch failed'); }, baseURL: 'http://localhost:1234/v1' }).catch((e) => e);
  assert.match(describeApiError(down), /Couldn't reach your model server/);
});

test('the custom endpoint and picked models survive a restart', async () => {
  const { runtime } = makeRuntime(() => sse([delta({ content: 'ok' }, 'stop'), '[DONE]']));
  await assert.rejects(runtime.call('settings.update', [{ customBaseURL: 'ftp://nope' }]), /http/);
  await runtime.call('settings.update', [{ customBaseURL: 'http://localhost:1234/v1/', customContext: 16384 }]);
  await runtime.call('models.add', [{ id: 'custom:qwen2.5:14b', label: 'qwen2.5:14b' }]);
  const { Store } = await import('../src/core/store.js');
  const reloaded = new Store(runtime.store.dir).getSettings();
  assert.equal(reloaded.customBaseURL, 'http://localhost:1234/v1');
  assert.equal(reloaded.customContext, 16384);
  assert.ok(reloaded.extraModels.some((m) => m.id === 'custom:qwen2.5:14b'));
});

test('an agent on a local model works through the same loop', async () => {
  const { runtime, calls } = makeRuntime(() => sse([delta({ content: 'Local answer.' }, 'stop'), '[DONE]']));
  await runtime.call('settings.update', [{ customBaseURL: 'http://localhost:11434/v1', model: 'custom:llama3.1:8b' }]);
  const agentId = runtime.store.primaryAgentId;
  await send(runtime, agentId, 'hello');
  assert.equal(calls[0].url, 'http://localhost:11434/v1/chat/completions');
  assert.deepEqual(runtime.store.getThread(agentId).messages.at(-1).content, [{ type: 'text', text: 'Local answer.' }]);
});
