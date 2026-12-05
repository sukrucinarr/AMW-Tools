import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { after, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { RemoteRuntime } from '../src/core/remote-client.js';
import { initConfig, pairingCode, parsePairingCode } from '../src/server/config.js';
import { startServer, tokenMatches } from '../src/server/server.js';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'hopbot-server-')));
const cleanups = [];
after(async () => {
  for (const fn of cleanups.reverse()) await fn();
  fs.rmSync(tmp, { recursive: true, force: true });
});

const fakeClient = (reply) => ({
  beta: {
    messages: {
      stream: () => {
        const message = { role: 'assistant', stop_reason: 'end_turn', content: [{ type: 'text', text: reply }], usage: { input_tokens: 10, output_tokens: 2 } };
        return { async *[Symbol.asyncIterator]() {}, finalMessage: async () => message };
      },
    },
  },
});

async function boot(name) {
  const home = path.join(tmp, name);
  const config = initConfig(home, { name });
  const server = await startServer({ home, port: 0, log: () => {}, runtimeOptions: { createClient: () => fakeClient('hello from the server') } });
  cleanups.push(() => server.close());
  return { home, config, server };
}

test('token checks are exact', () => {
  assert.equal(tokenMatches('abc', 'Bearer abc'), true);
  assert.equal(tokenMatches('abc', 'Bearer abd'), false);
  assert.equal(tokenMatches('abc', 'Bearer abcd'), false);
  assert.equal(tokenMatches('abc', 'abc'), false);
  assert.equal(tokenMatches('abc', undefined), false);
});

test('init creates a private config with a strong token and keeps it on re-run', () => {
  const home = path.join(tmp, 'init');
  const first = initConfig(home, { name: 'box' });
  assert.ok(first.token.length >= 40);
  assert.equal(fs.statSync(path.join(home, 'config.json')).mode & 0o777, 0o600);
  assert.equal(initConfig(home).token, first.token);
});

test('pairing codes round-trip and reject junk', () => {
  const code = pairingCode({ url: 'http://10.0.0.5:7766', token: 't0k', name: 'box' });
  assert.match(code, /^hopbot1\./);
  assert.deepEqual(parsePairingCode(code), { url: 'http://10.0.0.5:7766', token: 't0k', name: 'box' });
  assert.throws(() => parsePairingCode('hello'), /isn't a HopBot pairing code/);
});

test('health answers without auth; the RPC socket needs the token', async () => {
  const { server, config } = await boot('auth');
  const health = await (await fetch(`${server.url}/health`)).json();
  assert.deepEqual(Object.keys(health).sort(), ['app', 'instance', 'ok', 'relay', 'version']);
  assert.equal(health.relay, 'off', 'tests keep the relay off (test/test.env)');

  const wrong = new RemoteRuntime({ endpoint: async () => ({ url: server.url, token: 'nope' }) });
  await assert.rejects(wrong.start(), /rejected the access token/);
  wrong.dispose();

  const right = new RemoteRuntime({ endpoint: async () => ({ url: server.url, token: config.token }) });
  const hello = await right.start();
  cleanups.push(() => right.dispose());
  assert.equal(hello.host.kind, 'server');
  assert.equal(hello.host.computerTools, false);
});

test('a remote client can create agents, chat and receive live events', async () => {
  const { server, config } = await boot('chat');
  const client = new RemoteRuntime({ endpoint: async () => ({ url: server.url, token: config.token }) });
  await client.start();
  cleanups.push(() => client.dispose());
  const seen = [];
  client.on('event', (e) => seen.push(e));

  const state = await client.call('state.get');
  assert.equal(state.host.kind, 'server');
  const ledger = await client.call('agents.create', [{ name: 'Ledger', role: 'Finance' }]);
  const turnEnd = new Promise((resolve) => client.on('event', (e) => e.payload?.type === 'turn-end' && e.payload.chatId === ledger.id && resolve()));
  assert.deepEqual(await client.call('agent.send', [ledger.id, { text: 'hi' }]), { started: true });
  await turnEnd;
  const thread = await client.call('threads.get', [ledger.id]);
  assert.equal(thread.messages.at(-1).content[0].text, 'hello from the server');
  assert.ok(seen.some((e) => e.channel === 'agents:changed'));
  assert.ok(seen.some((e) => e.channel === 'agent:event' && e.payload.type === 'assistant-message'));
  await assert.rejects(client.call('nope.nothing'), /unknown method/);
});

test('the thread keeps running when the desktop app disconnects', async () => {
  const { server, config } = await boot('detached');
  const client = new RemoteRuntime({ endpoint: async () => ({ url: server.url, token: config.token }) });
  await client.start();
  const id = (await client.call('state.get')).agents[0].id;
  await client.call('agent.send', [id, { text: 'work while I am away' }]);
  client.dispose(); // laptop lid closes
  await new Promise((r) => setTimeout(r, 100));
  const later = new RemoteRuntime({ endpoint: async () => ({ url: server.url, token: config.token }) });
  await later.start();
  cleanups.push(() => later.dispose());
  const thread = await later.call('threads.get', [id]);
  assert.equal(thread.messages.at(-1).role, 'assistant');
});

test('the CLI initializes, stores the key privately, pairs and runs doctor', () => {
  const home = path.join(tmp, 'cli');
  const run = (args, input) => execFileSync(process.execPath, [path.join(root, 'src/server/cli.js'), ...args], { env: { ...process.env, HOPBOT_HOME: home, ANTHROPIC_API_KEY: '' }, input, encoding: 'utf8' });
  const init = JSON.parse(run(['init', '--json', '--name', 'cli-box']));
  assert.equal(init.name, 'cli-box');
  assert.match(run(['set-api-key'], 'sk-ant-test-key\n'), /saved/);
  assert.equal(fs.statSync(path.join(home, 'data/secrets.json')).mode & 0o777, 0o600);
  assert.equal(parsePairingCode(run(['pair']).trim()).token, init.token);
  let doctorOut;
  try {
    run(['doctor', '--json']);
  } catch (error) {
    doctorOut = JSON.parse(error.stdout); // exits 1 because the server isn't running
  }
  assert.deepEqual(doctorOut.map((c) => c.ok), [true, true, true, true, false]);
});
