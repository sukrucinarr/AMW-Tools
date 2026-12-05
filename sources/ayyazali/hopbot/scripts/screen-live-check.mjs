// End-to-end check of the server screen against a real Linux machine over SSH:
// installs hopbot-server with "Set up a screen for computer use", then, through
// the SSH tunnel, streams the screen with view and control tickets, checks that
// view mode can't move the mouse, takes and gives back control, and has an agent
// (with a scripted model, see scripted-agent.mjs) take a screenshot and click.
//   docker build -t hopbot-fake-vps scripts/fake-vps
//   docker run -d --name hopbot-fake-vps -p 127.0.0.1:2222:22 -e VPS_PASSWORD=... --shm-size=1g --security-opt seccomp=unconfined hopbot-fake-vps
//   HOPBOT_TEST_PORT=2222 HOPBOT_TEST_USER=deploy HOPBOT_TEST_PASSWORD=... node scripts/screen-live-check.mjs [--keep]
// Uses a placeholder API key; no Anthropic requests are made.
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import WebSocket from 'ws';
import { RemoteRuntime } from '../src/core/remote-client.js';
import { install, uninstall } from '../src/connect/installer.js';
import { connect, generateKeyPair, probeFingerprint } from '../src/connect/ssh.js';
import { screenProbe, startScriptedAgent, stopScriptedAgent, visibleWindows } from './scripted-agent.mjs';

const appRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const host = process.env.HOPBOT_TEST_HOST ?? '127.0.0.1';
const port = Number(process.env.HOPBOT_TEST_PORT ?? 22);
const username = process.env.HOPBOT_TEST_USER ?? 'root';
const password = process.env.HOPBOT_TEST_PASSWORD;
const keep = process.argv.includes('--keep');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const ok = (msg) => console.log(`  ✓ ${msg}`);
const fail = (msg) => {
  console.error(`  ✗ ${msg}`);
  process.exitCode = 1;
};
const check = (cond, good, bad) => (cond ? ok(good) : fail(bad));

/** A minimal RFB client: enough to finish the handshake and send input. */
function rfbClient(ws) {
  let buffer = Buffer.alloc(0);
  let waiter = null;
  ws.on('message', (data) => {
    buffer = Buffer.concat([buffer, Buffer.from(data)]);
    waiter?.();
  });
  const read = async (n) => {
    while (buffer.length < n) await new Promise((r) => (waiter = r));
    const out = buffer.subarray(0, n);
    buffer = buffer.subarray(n);
    return out;
  };
  return {
    async handshake() {
      const version = (await read(12)).toString();
      ws.send(Buffer.from('RFB 003.008\n'));
      const types = [...(await read((await read(1))[0]))];
      ws.send(Buffer.from([1]));
      const result = (await read(4)).readUInt32BE(0);
      ws.send(Buffer.from([1])); // shared
      const init = await read(24);
      await read(init.readUInt32BE(20));
      return { version, types, result, width: init.readUInt16BE(0), height: init.readUInt16BE(2) };
    },
    pointer(x, y) {
      ws.send(Buffer.from([5, 0, x >> 8, x & 255, y >> 8, y & 255]));
    },
  };
}

function openScreen(base, mode, ticket) {
  const ws = new WebSocket(`${base.replace(/^http/, 'ws')}/screen?mode=${mode}&ticket=${encodeURIComponent(ticket)}`);
  return new Promise((resolve, reject) => {
    ws.once('open', () => resolve(ws));
    ws.once('unexpected-response', (_req, res) => reject(new Error(`HTTP ${res.statusCode}`)));
    ws.once('error', reject);
  });
}

console.log(`Target: ${username}@${host}:${port}`);
const fingerprint = await probeFingerprint({ host, port });
const keys = generateKeyPair('hopbot-screen-test');
const first = await connect({ host, port, username, password, fingerprint });
const result = await install(first, {
  appRoot,
  name: 'screen-vps',
  authorizeKey: keys.publicKey,
  apiKey: 'sk-ant-placeholder-not-real',
  screen: true,
  onStep: (s) => s.state !== 'running' && console.log(`    ${s.state === 'done' ? '·' : s.state === 'warn' ? '!' : '✗'} ${s.label}: ${s.detail}`),
});
first.end();
check(result.screen, `installed ${result.version} with a screen (${result.service})`, 'the screen step did not finish');

const conn = await connect({ host, port, username, privateKey: keys.privateKey, fingerprint });
const home = result.home;
// Only hopbot-server (and sshd) listen on TCP; X and VNC use unix sockets.
const listeningPorts = async () => (await conn.run(`awk '$4 == "0A" {print $2}' /proc/net/tcp /proc/net/tcp6`)).trim().split('\n').map((l) => parseInt(l.split(':').at(-1), 16));

let tunnel = await conn.forward(result.port);
let base = `http://127.0.0.1:${tunnel.port}`;
let app = new RemoteRuntime({ endpoint: async () => ({ url: base, token: result.token }) });
const hello = await app.start();
check(hello.host.computerTools, 'the server declares the computer tools', 'computerTools is false');
const main = (await app.call('agents.list')).agents[0];
const second = await app.call('agents.create', [{ name: 'Scout', role: 'Second agent' }]);
check((await app.call('screen.state', [main.id])).display?.state === 'off', 'no screen runs until an agent needs one', 'a screen started at boot');

// The second agent's profile carries a lock from "another computer", like a restored or moved server.
const secondProfile = `${home}/browsers/${second.id}`;
await conn.run(`mkdir -p ${secondProfile} && ln -sfn old-box-4242 ${secondProfile}/SingletonLock && ln -sfn /tmp/gone ${secondProfile}/SingletonSocket`);

const state = await app.call('screen.start', [main.id]);
check(state.display?.state === 'running', `the main agent's screen started (${state.display?.width}x${state.display?.height})`, `screen state ${JSON.stringify(state)}`);
const secondState = await app.call('screen.start', [second.id]);
check(secondState.display?.state === 'running' && secondState.running === 2, 'the second agent has its own screen running too', `screen state ${JSON.stringify(secondState)}`);
const perms = (await conn.run(`stat -c '%a %n' ${home}/run/screens/${main.id} ${home}/run/screens/${main.id}/xauth`)).trim().split('\n');
check(perms[0].startsWith('700 ') && perms[1].startsWith('600 '), 'each screen folder is 0700 and its X cookie 0600', `permissions: ${perms.join(', ')}`);
const displays = (await conn.run(`ps -eo args | grep '^Xvfb' | awk '{print $2}' | sort`)).trim().split('\n');
check(displays.length === 2 && displays[0] !== displays[1], `two separate displays (${displays.join(', ')})`, `displays: ${displays.join(', ')}`);
const profiles = (await conn.run(`ps -eo args | grep -o -- '--user-data-dir=[^ ]*' | sort -u`)).trim().split('\n');
check(profiles.some((p) => p.endsWith(`/browsers/${main.id}`)) && profiles.some((p) => p.endsWith(`/browsers/${second.id}`)), 'each agent\'s Chromium has its own profile', `profiles: ${profiles.join(', ')}`);
await sleep(3000);
const lockNow = (await conn.run(`readlink ${secondProfile}/SingletonLock; true`)).trim();
check(lockNow && !lockNow.startsWith('old-box-'), `the stale profile lock was replaced (now ${lockNow})`, `lock still ${lockNow || 'missing'}`);
const secondWindows = await visibleWindows(conn, home, 'chromium', second.id);
check(secondWindows.length > 0 && !secondWindows.some((t) => /profile appears to be in use/i.test(t)), `Chromium opened on the second screen without the "profile in use" prompt (${secondWindows.join(' | ')})`, `windows: ${secondWindows.join(' | ')}`);
const listening = await listeningPorts();
check(listening.every((p) => p === result.port || p === 22), `only ports ${[...new Set(listening)].join(', ')} listen on TCP`, `unexpected listeners: ${listening.join(', ')}`);

// Watching the main agent's screen: the full RFB handshake through the tunnel, and input goes nowhere.
const before = await screenProbe(conn, home, main.id);
const { ticket } = await app.call('screen.ticket', ['view', main.id]);
const viewWs = await openScreen(base, 'view', ticket);
const view = rfbClient(viewWs);
const init = await view.handshake();
check(init.version === 'RFB 003.008\n' && init.types.includes(1) && init.result === 0, 'RFB handshake through the tunnel', JSON.stringify(init));
check(init.width === 1920 && init.height === 1200, 'the screen is 1920x1200', `${init.width}x${init.height}`);
view.pointer(33, 44);
await sleep(500);
const after = await screenProbe(conn, home, main.id);
check(after.x === before.x && after.y === before.y, 'view mode did not move the mouse', `mouse moved to ${after.x},${after.y}`);
await openScreen(base, 'view', ticket).then(
  (ws) => (ws.close(), fail('a used ticket opened the screen again')),
  (e) => check(/401/.test(e.message), 'a used ticket is refused', e.message),
);
await app.call('screen.ticket', ['control', main.id]).then(() => fail('control ticket without the lease'), (e) => check(/Take control first/.test(e.message), 'control needs the lease', e.message));

// Take control of the main agent's screen: input works there, and only there.
const secondBefore = await screenProbe(conn, home, second.id);
await app.call('screen.takeControl', [main.id]);
const controlWs = await openScreen(base, 'control', (await app.call('screen.ticket', ['control', main.id])).ticket);
const control = rfbClient(controlWs);
await control.handshake();
control.pointer(321, 123);
await sleep(500);
const moved = await screenProbe(conn, home, main.id);
check(moved.x === 321 && moved.y === 123, 'control mode moved the mouse', `mouse at ${moved.x},${moved.y}`);
const secondAfter = await screenProbe(conn, home, second.id);
check(secondAfter.x === secondBefore.x && secondAfter.y === secondBefore.y, 'the other agent\'s screen was not touched', `second screen's mouse moved to ${secondAfter.x},${secondAfter.y}`);
const closedCode = new Promise((r) => controlWs.once('close', r));
await app.call('screen.releaseControl', [main.id]);
check((await closedCode) === 4001, 'giving back control closed the control stream', 'control stream stayed open');
viewWs.close();
app.dispose();
tunnel.close();

// An agent uses its screen: screenshot, click the address bar, select all, type, Return.
await startScriptedAgent(conn, { home, port: result.port });
tunnel = await conn.forward(result.port);
base = `http://127.0.0.1:${tunnel.port}`;
app = new RemoteRuntime({ endpoint: async () => ({ url: base, token: result.token }) });
await app.start();
const events = [];
app.on('event', (e) => events.push(e));
await app.call('settings.update', [{ approvals: { shell: 'ask', write: 'ask', computer: 'auto', agent: 'ask', routine: 'ask' } }]);
const agent = (await app.call('agents.list')).agents.find((a) => a.id === main.id);
await app.call('agents.update', [agent.id, { computerUse: true }]);
await app.call('agent.send', [agent.id, { text: 'Open chrome://version in the browser on your screen.' }]);
for (let i = 0; i < 120 && !events.some((e) => e.channel === 'agent:event' && e.payload.type === 'turn-end'); i++) await sleep(500);
const thread = await app.call('threads.get', [agent.id]);
// This turn only: an update keeps the thread from earlier runs.
const asked = thread.messages.findLastIndex((m) => m.role === 'user' && Array.isArray(m.content) && m.content.some((b) => b.type === 'text' && b.text.includes('Open chrome://version')));
const results = thread.messages.slice(asked).flatMap((m) => (Array.isArray(m.content) ? m.content : [])).filter((b) => b.type === 'tool_result');
const shot = results[0]?.content?.[0];
check(shot?.type === 'image' && shot.source.data.length > 1000, `the agent took a screenshot (${Math.round((shot?.source.data.length ?? 0) * 0.75 / 1024)} KB PNG)`, `first result: ${JSON.stringify(results[0])?.slice(0, 200)}`);
check(results.length === 6 && results.every((r) => !r.is_error), 'the agent clicked, typed and pressed Return', `results: ${JSON.stringify(results.map((r) => r.is_error ? r.content : 'ok'))}`);
const actions = events.filter((e) => e.channel === 'computer:action').map((e) => e.payload.name);
check(actions.join(',') === 'screenshot,left_click,key,type,key,screenshot', 'computer:action events for each step', actions.join(','));
const where = await screenProbe(conn, home, agent.id);
check(where.x === 960 && where.y === 62, 'the click landed at (960, 62) on its 1920x1200 screen', `mouse at ${where.x},${where.y}`);
check(/About Version|chrome:\/\/version/i.test(where.title), `Chromium shows "${where.title}"`, `active window: "${where.title}"`);
check((await app.call('screen.state', [agent.id])).display?.state === 'running', 'its screen stays up after the turn (until idle)', 'the screen stopped');
app.dispose();
tunnel.close();

await stopScriptedAgent(conn, home);
if (!keep) {
  await uninstall(conn, { home });
  ok('uninstalled');
} else {
  console.log(`  Kept: hopbot-server is running again in ${home}.`);
}
conn.end();
console.log(process.exitCode ? 'FAILED' : 'All screen checks passed.');
