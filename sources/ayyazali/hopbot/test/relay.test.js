import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { after, test } from 'node:test';
import WebSocket from 'ws';
import { CLOSE, startRelay } from '../src/relay/relay.js';
import { initConfig, pairingCode, parsePairingCode, readConfig, relayAddress, relaySettings, setRelay } from '../src/server/config.js';
import { E2EError, SecretBox, acceptHandshake, newRelayKey, relayIdentity, signRelayChallenge, startHandshake, verifyRelayChallenge } from '../src/server/e2e.js';
import { RelayLink } from '../src/server/relay-link.js';
import { startServer } from '../src/server/server.js';

const tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'hopbot-relay-')));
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

async function until(check, ms = 5000) {
  const end = Date.now() + ms;
  while (!(await check())) {
    if (Date.now() > end) throw new Error('timed out');
    await new Promise((r) => setTimeout(r, 20));
  }
}

async function relay(options = {}) {
  const r = await startRelay({ port: 0, listen: '127.0.0.1', log: () => {}, ...options });
  cleanups.push(() => r.close());
  return r;
}

async function server(name, relayUrl) {
  const home = path.join(tmp, name);
  const config = initConfig(home, { name });
  const s = await startServer({ home, port: 0, relay: { enabled: true, url: relayUrl }, log: () => {}, runtimeOptions: { createClient: () => fakeClient('hi from far away') } });
  cleanups.push(() => s.close());
  await until(() => s.relay.state === 'online');
  return { home, config, server: s, host: s.relay.status().host };
}

/** Connects the way the phone app does: through the relay, handshake, token, then calls. */
function phone(relayUrl, host, token) {
  const ws = new WebSocket(`${relayUrl}/v1/connect/${host}`);
  const handshake = startHandshake(host);
  let box = null;
  const pending = new Map();
  const events = [];
  let nextId = 1;
  let resolveHello;
  const hello = new Promise((resolve, reject) => {
    resolveHello = resolve;
    ws.on('close', (code, reason) => reject(Object.assign(new Error(`closed ${code} ${reason}`), { code })));
    ws.on('error', reject);
  });
  hello.catch(() => {});
  ws.on('open', () => ws.send(JSON.stringify(handshake.hello)));
  ws.on('message', (data, isBinary) => {
    if (!box) {
      box = handshake.finish(JSON.parse(data.toString()));
      ws.send(box.seal(JSON.stringify({ type: 'auth', token })));
      return;
    }
    assert.ok(isBinary, 'everything after the handshake is encrypted');
    const msg = JSON.parse(box.open(data));
    if (msg.type === 'hello') resolveHello(msg);
    else if (msg.type === 'event') events.push(msg);
    else pending.get(msg.id)?.(msg);
  });
  return {
    ws,
    hello,
    events,
    call(method, ...params) {
      const id = nextId++;
      return new Promise((resolve, reject) => {
        pending.set(id, (msg) => (msg.type === 'result' ? resolve(msg.result) : reject(new Error(msg.message))));
        ws.send(box.seal(JSON.stringify({ type: 'call', id, method, params })));
      });
    },
    close: () => ws.close(),
  };
}

test('server keys: the id is the public key, and only its holder can answer the relay', () => {
  const id = relayIdentity(newRelayKey());
  assert.match(id.hostId, /^[A-Za-z0-9_-]{43}$/);
  assert.equal(relayIdentity(newRelayKey()).hostId === id.hostId, false);
  const signature = signRelayChallenge(id, 'nonce-1');
  assert.equal(verifyRelayChallenge(id.hostId, 'nonce-1', signature), true);
  assert.equal(verifyRelayChallenge(id.hostId, 'nonce-2', signature), false, 'a signature is good for one challenge');
  assert.equal(verifyRelayChallenge(relayIdentity(newRelayKey()).hostId, 'nonce-1', signature), false, 'another key');
  assert.equal(verifyRelayChallenge(id.hostId, 'nonce-1', 'junk'), false);
});

test('the handshake gives both sides the same keys, and frames fail if changed, repeated, reordered or misdirected', () => {
  const id = relayIdentity(newRelayKey());
  const phoneSide = startHandshake(id.hostId);
  const { welcome, box: serverBox } = acceptHandshake(id, phoneSide.hello);
  const phoneBox = phoneSide.finish(welcome);
  assert.equal(serverBox.open(phoneBox.seal('hello ✓')), 'hello ✓');
  assert.equal(phoneBox.open(serverBox.seal('{"type":"hello"}')), '{"type":"hello"}');

  const first = phoneBox.seal('one');
  const second = phoneBox.seal('two');
  assert.throws(() => serverBox.open(second), E2EError, 'out of order');
  assert.equal(serverBox.open(first), 'one');
  assert.throws(() => serverBox.open(first), E2EError, 'repeated');
  const changed = Buffer.from(second);
  changed[0] ^= 1;
  assert.throws(() => serverBox.open(changed), E2EError, 'changed');
  assert.equal(serverBox.open(second), 'two');
  assert.throws(() => phoneBox.open(phoneBox.seal('to myself')), E2EError, 'each direction has its own key');
  assert.ok(serverBox instanceof SecretBox);
});

test('a phone refuses a server that does not hold the key from its pairing code', () => {
  const real = relayIdentity(newRelayKey());
  const impostor = relayIdentity(newRelayKey());
  const phoneSide = startHandshake(real.hostId);
  const { welcome } = acceptHandshake(impostor, phoneSide.hello);
  assert.throws(() => phoneSide.finish(welcome), /isn’t the server you paired with/);
  // Nor can the relay swap the server's key while keeping the real signature.
  const genuine = acceptHandshake(real, phoneSide.hello).welcome;
  const swapped = { ...genuine, e: acceptHandshake(real, startHandshake(real.hostId).hello).welcome.e };
  assert.throws(() => phoneSide.finish(swapped), /isn’t the server you paired with/);
});

test('a phone reaches a localhost-only server through the relay, which never sees the token or the messages', async () => {
  const frames = [];
  const r = await relay({ tap: (direction, data) => frames.push(Buffer.from(data).toString('latin1')) });
  const { config, host } = await server('faraway-box-q9z', r.url);
  assert.equal(r.hosts, 1);

  const p = phone(r.url, host, config.token);
  const hello = await p.hello;
  assert.equal(hello.host.name, 'faraway-box-q9z');
  const state = await p.call('state.get');
  assert.ok(Array.isArray(state.agents) && state.agents.length >= 1);
  const status = await p.call('relay.status');
  assert.deepEqual({ enabled: status.enabled, host: status.host, state: status.state }, { enabled: true, host, state: 'online' });
  // A big call, like a 4 MiB upload chunk, makes it through in one piece.
  const big = 'x'.repeat(5_600_000);
  await assert.rejects(p.call('uploads.chunk', 'nope', 0, big), /expired or was cancelled/);
  p.close();

  assert.ok(frames.length >= 5);
  const all = frames.join('\n');
  assert.equal(all.includes(config.token), false, 'the token never crosses the relay in the clear');
  assert.equal(all.includes('state.get'), false, 'nor do calls');
  assert.equal(all.includes('faraway-box-q9z'), false, 'nor answers');
});

test('a wrong token is refused inside the encrypted channel; an unknown server is offline', async () => {
  const r = await relay();
  const { host } = await server('guarded', r.url);
  const wrong = phone(r.url, host, 'not-the-token');
  await assert.rejects(wrong.hello, (error) => error.code === CLOSE.unauthorized);
  const nobody = phone(r.url, relayIdentity(newRelayKey()).hostId, 'x');
  await assert.rejects(nobody.hello, (error) => error.code === CLOSE.offline);
});

test('the relay only lets a server in with its key, and a reconnecting server takes over its id', async () => {
  const r = await relay();
  const id = relayIdentity(newRelayKey());
  const ws = new WebSocket(`${r.url}/v1/host`);
  const closed = new Promise((resolve) => ws.on('close', (code) => resolve(code)));
  ws.on('message', (data) => {
    const msg = JSON.parse(data.toString());
    // Claims someone else's id with its own signature.
    if (msg.type === 'challenge') ws.send(JSON.stringify({ type: 'auth', host: relayIdentity(newRelayKey()).hostId, signature: signRelayChallenge(id, msg.nonce) }));
  });
  assert.equal(await closed, CLOSE.unauthorized);
  assert.equal(r.hosts, 0);

  // Accepting needs a ticket the relay only gives the server.
  const sneaky = new WebSocket(`${r.url}/v1/accept?ticket=guess`);
  await new Promise((resolve) => sneaky.on('error', resolve));

  const { server: first, home, config } = await server('twice', r.url);
  const again = await startServer({ home, port: 0, relay: { enabled: true, url: r.url }, log: () => {}, runtimeOptions: { createClient: () => fakeClient('second copy') } });
  cleanups.push(() => again.close());
  await until(() => again.relay.state === 'online' && first.relay.state !== 'online');
  assert.match(first.relay.error ?? '', /another copy/);
  const p = phone(r.url, again.relay.status().host, config.token);
  await p.hello;
  p.close();
});

test('servers reconnect by themselves after the relay restarts', async () => {
  const r = await relay();
  const { server: s, config, host } = await server('patient', r.url);
  const port = r.port;
  await r.close();
  await until(() => s.relay.state !== 'online');
  const back = await relay({ port });
  // The first retry waits about a second.
  await until(() => s.relay.state === 'online', 8000);
  const p = phone(back.url, host, config.token);
  assert.equal((await p.hello).host.name, 'patient');
  p.close();
});

test('a server pushed out by another with the same key waits a long time instead of taking turns', async () => {
  const r = await relay();
  const identity = relayIdentity(newRelayKey());
  const logs = [];
  const link = (log) => new RelayLink({ url: r.url, identity, authorize: () => false, onClient: () => {}, log });
  const first = link((line) => logs.push(line));
  first.start();
  cleanups.push(() => first.close());
  await until(() => first.state === 'online');
  const second = link(() => {});
  second.start();
  cleanups.push(() => second.close());
  await until(() => second.state === 'online' && first.state === 'offline');
  assert.match(first.error, /another copy of this server/);
  assert.ok(logs.some((line) => /waits 10 minutes.*relayKey/.test(line)));
  assert.ok(first.retryMs >= 10 * 60_000, 'no quick comeback');
  await new Promise((resolve) => setTimeout(resolve, 1500));
  assert.equal(second.state, 'online', 'the newer copy keeps the slot');
});

test('settings: no relay until one is set, the environment overrides config, and pairing codes carry it', () => {
  const home = path.join(tmp, 'settings');
  const config = initConfig(home, { name: 'box' });
  assert.match(config.relayKey, /^[A-Za-z0-9_-]{43}$/);
  assert.equal(initConfig(home).relayKey, config.relayKey, 'kept on re-run');
  assert.deepEqual(relaySettings(config, {}), { enabled: false, url: null });
  assert.equal(relayAddress(config, {}), null);
  assert.deepEqual(relaySettings(config, { HOPBOT_RELAY_URL: 'ws://10.0.0.2:8080/' }), { enabled: true, url: 'ws://10.0.0.2:8080' });
  assert.equal(relaySettings(config, { HOPBOT_RELAY_URL: 'ws://10.0.0.2:8080', HOPBOT_RELAY: '0' }).enabled, false);
  setRelay(home, { url: 'wss://relay.example.com', enabled: true });
  const address = relayAddress(readConfig(home), {});
  assert.deepEqual(address, { url: 'wss://relay.example.com', host: relayIdentity(config.relayKey).hostId });
  setRelay(home, { enabled: false });
  assert.deepEqual(relaySettings(readConfig(home), {}), { enabled: false, url: 'wss://relay.example.com' });
  assert.equal(relayAddress(readConfig(home), {}), null);
  setRelay(home, { url: null });
  assert.deepEqual(relaySettings(readConfig(home), {}), { enabled: false, url: null });
  assert.throws(() => setRelay(home, { url: 'https://relay.example.com/x' }), /wss:\/\//);

  const code = pairingCode({ url: 'http://127.0.0.1:7766', token: 't', name: 'box', relay: address });
  assert.deepEqual(parsePairingCode(code), { url: 'http://127.0.0.1:7766', token: 't', name: 'box', relay: address });
  assert.deepEqual(parsePairingCode(pairingCode({ token: 't', name: 'box', relay: address })).relay, address, 'a relay alone is enough');
  assert.throws(() => parsePairingCode(pairingCode({ token: 't', name: 'box' })), /incomplete/);
});
