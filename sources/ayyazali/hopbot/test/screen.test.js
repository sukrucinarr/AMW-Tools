import assert from 'node:assert/strict';
import fs from 'node:fs';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import { after, test } from 'node:test';
import WebSocket from 'ws';
import { LinuxComputer, xdotoolCombo, xdotoolCombos } from '../src/linux/computer.js';
import { RemoteRuntime } from '../src/core/remote-client.js';
import { initConfig, setScreenEnabled, readConfig } from '../src/server/config.js';
import { clearStaleProfileLock, processSpecs, screenEnabled } from '../src/server/display.js';
import { ScreenManager, defaultMaxScreens } from '../src/server/screens.js';
import { MSG, RfbInputFilter, RfbProtocolError } from '../src/server/rfb-filter.js';
import { DesktopLease, ScreenService, TicketBook, USER_IN_CONTROL } from '../src/server/screen.js';
import { startServer } from '../src/server/server.js';
import { fakeClient, toolCall, text } from './helpers.js';

const tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'hb-scr-')));
const cleanups = [];
after(async () => {
  for (const fn of cleanups.reverse()) await fn();
  fs.rmSync(tmp, { recursive: true, force: true });
});

const clock = (start = 1_000_000) => {
  const c = { t: start, now: () => c.t };
  return c;
};

// --- tickets ------------------------------------------------------------------------

test('tickets work once, for their mode, until they expire', () => {
  const c = clock();
  const book = new TicketBook({ ttlMs: 30_000, now: c.now });
  const { ticket } = book.issue('view', 'conn-1', 'agent-a');
  assert.ok(Buffer.from(ticket, 'base64url').length === 32);
  assert.deepEqual(book.redeem(ticket, 'view'), { mode: 'view', owner: 'conn-1', screen: 'agent-a' }, 'a ticket is for one agent\'s screen');
  assert.equal(book.redeem(ticket, 'view'), null, 'second use');

  const wrongMode = book.issue('view', 'conn-1').ticket;
  assert.equal(book.redeem(wrongMode, 'control'), null);
  assert.equal(book.redeem(wrongMode, 'view'), null, 'a ticket tried with the wrong mode is used up');

  const late = book.issue('control', 'conn-1').ticket;
  c.t += 30_000;
  assert.equal(book.redeem(late, 'control'), null);
  assert.equal(book.redeem(undefined, 'view'), null);
  assert.throws(() => book.issue('admin', 'x'), /mode/);
});

// --- the desktop lease and the agents' screens ----------------------------------------------

test('the desktop lease belongs to one connection and ends when idle', () => {
  const c = clock();
  const lease = new DesktopLease({ idleMs: 300_000, now: c.now });
  const changes = [];
  lease.on('change', (e) => changes.push(e.reason));
  lease.take('a');
  assert.throws(() => lease.take('b'), /already controlling/);
  assert.equal(lease.release('b'), false);
  assert.ok(lease.heldBy('a'));

  c.t += 200_000;
  lease.touch('a');
  c.t += 200_000;
  lease.sweep();
  assert.ok(lease.heldBy('a'), 'input keeps it');
  c.t += 100_000;
  lease.sweep();
  assert.equal(lease.current, null);
  assert.deepEqual(changes, ['taken', 'idle']);
});

/** A stand-in display stack for one agent's screen. */
function fakeStack(log, sockets = {}) {
  return (options) => {
    const stack = { ...options, state: 'off', error: null, width: 1920, height: 1200, display: ':9', xauth: '/x', sockets: sockets[options.id] ?? sockets.default ?? {}, on() {} };
    stack.start = async () => { log.push(`start ${options.id}${options.legacyProfile ? ' (legacy profile)' : ''}`); stack.state = 'running'; return stack; };
    stack.stop = async () => { log.push(`stop ${options.id}`); stack.state = 'off'; };
    return stack;
  };
}

test('each agent gets its own screen on demand, within a cap; idle screens stop', async () => {
  const c = clock();
  const log = [];
  const busy = new Set();
  const manager = new ScreenManager({ home: '/h', max: 2, idleMinutes: 15, now: c.now, primaryAgentId: () => 'main', busy: (id) => busy.has(id), createStack: fakeStack(log), createComputer: (stack) => ({ id: stack.id, execute: async () => [] }) });
  cleanups.push(() => manager.dispose());
  assert.deepEqual(manager.state('main'), { state: 'off', error: null, width: null, height: null });
  const main = await manager.get('main');
  const ledger = await manager.get('ledger');
  assert.notEqual(main.computer, ledger.computer, 'separate screens');
  assert.equal(manager.state('ledger').state, 'running');
  assert.equal((await manager.get('main')).computer, main.computer, 'reused while running');
  assert.deepEqual(log, ['start main (legacy profile)', 'start ledger']);

  // The cap: the screen idle the longest makes room, unless it's busy.
  c.t += 1000;
  manager.touch('main');
  await manager.get('scout');
  assert.deepEqual(log.slice(2), ['stop ledger', 'start scout']);
  busy.add('main');
  busy.add('scout');
  await assert.rejects(manager.get('ledger'), /All 2 screens on this server are in use/);

  // Idle screens stop; busy ones don't.
  busy.delete('scout');
  c.t += 15 * 60_000;
  await manager.sweep();
  assert.deepEqual(manager.running(), ['main']);
  assert.ok(log.includes('stop scout'));
  assert.equal(defaultMaxScreens(2 * 1024 ** 3), 1);
  assert.equal(defaultMaxScreens(8 * 1024 ** 3), 8);
});

test('a screen still waiting to start is never stopped to make room (no deadlock at the cap)', async () => {
  const log = [];
  const manager = new ScreenManager({ home: '/h', max: 1, busy: () => false, createStack: fakeStack(log), createComputer: () => ({ execute: async () => [] }) });
  cleanups.push(() => manager.dispose());
  const first = manager.get('a');
  const second = manager.get('b'); // queued behind a's start
  const done = await Promise.race([Promise.all([first, second]).then(() => 'both started'), new Promise((r) => setTimeout(() => r('stuck'), 2000))]);
  assert.equal(done, 'both started');
  assert.deepEqual(log, ['start a', 'stop a', 'start b'], 'b made room by stopping a once a had started');
});

test('a browser lock left by another machine or a dead browser is removed; a live one is kept', () => {
  const profile = fs.mkdtempSync(path.join(tmp, 'profile'));
  const lock = (target) => {
    for (const f of ['SingletonLock', 'SingletonSocket', 'SingletonCookie']) fs.rmSync(path.join(profile, f), { force: true });
    fs.symlinkSync(target, path.join(profile, 'SingletonLock'));
    fs.symlinkSync('/tmp/whatever', path.join(profile, 'SingletonSocket'));
  };
  lock('2bcf21da93d7-3400');
  assert.equal(clearStaleProfileLock(profile, { hostname: 'new-box', isAlive: () => true }), true, 'another computer');
  assert.equal(fs.existsSync(path.join(profile, 'SingletonSocket')), false);
  lock('new-box-3400');
  assert.equal(clearStaleProfileLock(profile, { hostname: 'new-box', isAlive: () => false }), true, 'a browser that is gone');
  lock('new-box-3400');
  assert.equal(clearStaleProfileLock(profile, { hostname: 'new-box', isAlive: () => true }), false, 'a running browser keeps its lock');
  assert.ok(fs.lstatSync(path.join(profile, 'SingletonLock')).isSymbolicLink());
  assert.equal(clearStaleProfileLock(fs.mkdtempSync(path.join(tmp, 'empty')), {}), false);
});

// --- the RFB filter --------------------------------------------------------------------

const handshake = () => Buffer.concat([Buffer.from('RFB 003.008\n'), Buffer.from([1]), Buffer.from([1])]);
const pointer = (x, y) => Buffer.from([MSG.pointer, 1, x >> 8, x & 255, y >> 8, y & 255]);
const key = () => Buffer.from([MSG.key, 1, 0, 0, 0, 0, 0xff, 0x0d]);
const update = () => Buffer.from([MSG.updateRequest, 1, 0, 0, 0, 0, 7, 128, 4, 176]);
const encodings = (...codes) => {
  const b = Buffer.alloc(4 + 4 * codes.length);
  b[0] = MSG.setEncodings;
  b.writeUInt16BE(codes.length, 2);
  codes.forEach((code, i) => b.writeInt32BE(code, 4 + 4 * i));
  return b;
};
const cutText = (s) => {
  const body = Buffer.from(s, 'latin1');
  const b = Buffer.alloc(8);
  b[0] = MSG.cutText;
  b.writeInt32BE(body.length, 4);
  return Buffer.concat([b, body]);
};

test('view mode drops key, pointer and clipboard messages, even split across chunks', () => {
  let inputs = 0;
  const filter = new RfbInputFilter({ allowInput: false, onInput: () => inputs++ });
  const stream = Buffer.concat([handshake(), encodings(7, 0, -223), pointer(10, 20), update(), key(), cutText('secret'), update()]);
  const out = [];
  for (let i = 0; i < stream.length; i += 3) out.push(filter.push(stream.subarray(i, i + 3)));
  assert.deepEqual(Buffer.concat(out), Buffer.concat([handshake(), encodings(7, 0, -223), update(), update()]));
  assert.equal(filter.dropped, 3);
  assert.equal(inputs, 3);
});

test('control mode passes input through and reports it', () => {
  let inputs = 0;
  const filter = new RfbInputFilter({ allowInput: true, onInput: () => inputs++ });
  const stream = Buffer.concat([handshake(), pointer(1, 2), key(), update()]);
  assert.deepEqual(filter.push(stream), stream);
  assert.equal(inputs, 2);
});

test('the filter refuses what it does not understand', () => {
  assert.throws(() => new RfbInputFilter({}).push(Buffer.from('GET / HTTP/1.1\r\n')), RfbProtocolError);
  assert.throws(() => new RfbInputFilter({}).push(Buffer.concat([Buffer.from('RFB 003.008\n'), Buffer.from([2])])), /security type/);
  assert.throws(() => new RfbInputFilter({}).push(Buffer.concat([handshake(), Buffer.from([99, 0, 0])])), /unsupported client message 99/);
  // RFB 3.3 has no security-type byte from the client.
  const old = new RfbInputFilter({});
  assert.deepEqual(old.push(Buffer.concat([Buffer.from('RFB 003.003\n'), Buffer.from([1]), pointer(0, 0), update()])), Buffer.concat([Buffer.from('RFB 003.003\n'), Buffer.from([1]), update()]));
});

// --- xdotool arguments ----------------------------------------------------------------------

function fakeRunner() {
  const calls = [];
  const run = async (command, args, { input } = {}) => {
    calls.push([command, ...args]);
    if (command === 'xdotool' && args[0] === 'getmouselocation') return Buffer.from('X=960\nY=600\nSCREEN=0\nWINDOW=1\n');
    if (command === 'import') return Buffer.from('FULL');
    if (command === 'convert') return Buffer.from(`PNG(${input})`);
    return Buffer.alloc(0);
  };
  return { calls, run };
}

test('key names become xdotool keysyms and nothing option-like gets through', () => {
  assert.equal(xdotoolCombo('ctrl+shift+t'), 'ctrl+shift+t');
  assert.equal(xdotoolCombo('cmd+c'), 'super+c');
  assert.equal(xdotoolCombo('Return'), 'Return');
  assert.equal(xdotoolCombo('enter'), 'Return');
  assert.equal(xdotoolCombo('ctrl+Page_Down'), 'ctrl+Next');
  assert.equal(xdotoolCombo('KP_Add'), 'KP_Add');
  assert.equal(xdotoolCombo('ctrl++'), 'ctrl+plus');
  assert.equal(xdotoolCombo('f5'), 'F5');
  assert.equal(xdotoolCombo('alt+-'), 'alt+minus');
  assert.deepEqual(xdotoolCombos('ctrl+a Delete'), ['ctrl+a', 'Delete']);
  assert.throws(() => xdotoolCombo('--window'), /unknown key/);
  assert.throws(() => xdotoolCombo('hyper+a'), /unknown modifier/);
  assert.throws(() => xdotoolCombos('  '), /required/);
});

test('the Linux computer maps actions to xdotool and ImageMagick without a shell', async () => {
  const { calls, run } = fakeRunner();
  const computer = new LinuxComputer({ display: ':1', run, settleMs: 0 });

  const shot = await computer.execute('screenshot');
  assert.equal(shot[0].source.media_type, 'image/png');
  assert.deepEqual(calls.splice(0), [
    ['import', '-window', 'root', '-depth', '8', 'png:-'],
    ['convert', 'png:-', '-resize', '1280x800!', '-depth', '8', 'png:-'],
  ]);

  await computer.execute('left_click', { coordinate: [640, 400] });
  assert.deepEqual(calls.splice(0), [['xdotool', 'mousemove', '--sync', '960', '600'], ['xdotool', 'click', '1']]);

  await computer.execute('double_click', { coordinate: [10, 10], text: 'shift' });
  assert.deepEqual(calls.splice(0), [
    ['xdotool', 'mousemove', '--sync', '15', '15'],
    ['xdotool', 'keydown', 'shift'],
    ['xdotool', 'click', '--repeat', '2', '--delay', '80', '1'],
    ['xdotool', 'keyup', 'shift'],
  ]);

  await computer.execute('right_click', { coordinate: [5000, -3] });
  assert.deepEqual(calls.splice(0)[0], ['xdotool', 'mousemove', '--sync', '1919', '0'], 'clamped to the screen');

  await computer.execute('scroll', { coordinate: [100, 100], scroll_direction: 'down', scroll_amount: 3 });
  assert.deepEqual(calls.splice(0), [['xdotool', 'mousemove', '--sync', '150', '150'], ['xdotool', 'click', '--repeat', '3', '--delay', '30', '5']]);

  await computer.execute('type', { text: '--help; rm -rf ~' });
  assert.deepEqual(calls.splice(0), [['xdotool', 'type', '--delay', '12', '--', '--help; rm -rf ~']]);

  await computer.execute('key', { text: 'ctrl+l', repeat: 2 });
  assert.deepEqual(calls.splice(0), [['xdotool', 'key', '--clearmodifiers', '--repeat', '2', '--repeat-delay', '50', 'ctrl+l']]);

  await computer.execute('left_click_drag', { start_coordinate: [0, 0], coordinate: [100, 0] });
  const drag = calls.splice(0);
  assert.deepEqual(drag.slice(0, 2), [['xdotool', 'mousemove', '--sync', '0', '0'], ['xdotool', 'mousedown', '1']]);
  assert.deepEqual(drag.at(-2), ['xdotool', 'mousemove', '--sync', '150', '0']);
  assert.deepEqual(drag.at(-1), ['xdotool', 'mouseup', '1']);

  const where = await computer.execute('cursor_position');
  assert.equal(where[0].text, 'X=640, Y=400');

  const zoom = await computer.execute('zoom', { region: [0, 0, 640, 400] });
  assert.equal(zoom[0].type, 'image');
  assert.deepEqual(calls.splice(0).at(-1), ['convert', 'png:-', '-crop', '960x600+0+0', '+repage', '-resize', '1280x1280>', '-depth', '8', 'png:-']);

  await assert.rejects(computer.execute('left_click', { coordinate: ['x', 1] }), /coordinate must be/);
  await assert.rejects(computer.execute('key', { text: 'ctrl+--clearmodifiers' }), /unknown key/);
  await assert.rejects(computer.execute('format_disk'), /unsupported/);
});

// --- display and config -----------------------------------------------------------------

test('the display stack listens on no TCP port and keeps sockets in its own folder', () => {
  const specs = processSpecs({ display: ':1', xauth: '/h/run/xauth', runDir: '/h/run', browser: '/usr/bin/chromium', profileDir: '/h/browser' });
  const byName = Object.fromEntries(specs.map((s) => [s.name, s]));
  assert.deepEqual(byName.xvfb.args, [':1', '-screen', '0', '1920x1200x24', '-nolisten', 'tcp', '-auth', '/h/run/xauth']);
  for (const name of ['vnc', 'vnc-view']) {
    const args = byName[name].args;
    assert.equal(args[args.indexOf('-rfbport') + 1], '0');
    assert.equal(args[args.indexOf('-rfbportv6') + 1], '-1');
    assert.ok(args[args.indexOf('-unixsock') + 1].startsWith('/h/run/'));
  }
  assert.ok(byName['vnc-view'].args.includes('-viewonly'));
  assert.ok(!byName.vnc.args.includes('-viewonly'));
  assert.ok(byName.browser.args.includes('--user-data-dir=/h/browser'));
  assert.ok(!byName.browser.args.includes('--no-sandbox'));
});

test('the screen setting survives init and can be turned off by the environment', () => {
  const home = path.join(tmp, 'cfg');
  initConfig(home, { name: 'box' });
  setScreenEnabled(home, true);
  initConfig(home);
  assert.deepEqual(readConfig(home).screen, { enabled: true });
  assert.equal(screenEnabled(readConfig(home), {}), true);
  assert.equal(screenEnabled(readConfig(home), { HOPBOT_SCREEN: '0' }), false);
  assert.equal(screenEnabled({}, { HOPBOT_SCREEN: '1' }), true);
});

// --- the gate around the computer ----------------------------------------------------------

test('the user taking control of one agent\'s screen pauses only that agent', async () => {
  const done = [];
  const manager = new ScreenManager({ home: '/h', max: 4, createStack: fakeStack([]), createComputer: (stack) => ({ execute: async (name) => done.push(`${stack.id}:${name}`) && [{ type: 'text', text: 'OK' }] }) });
  const service = new ScreenService({ screens: manager, agentName: (id) => `Agent ${id}` });
  cleanups.push(() => service.dispose(), () => manager.dispose());
  const computer = service.computer();

  await computer.execute('left_click', { coordinate: [1, 1] }, { agentId: 'a' });
  await computer.execute('left_click', {}, { agentId: 'b' }); // no waiting: b has its own screen
  await service.call('screen.takeControl', ['a'], 'conn');
  assert.throws(() => computer.check('key', { agentId: 'a' }), (e) => e.message === USER_IN_CONTROL);
  computer.check('key', { agentId: 'b' });
  await assert.rejects(computer.execute('key', { text: 'a' }, { agentId: 'a' }), { message: USER_IN_CONTROL });
  await computer.execute('screenshot', {}, { agentId: 'a' }); // watching is fine
  await computer.execute('type', { text: 'hi' }, { agentId: 'b' });
  service.disconnected('conn');
  await computer.execute('key', { text: 'a' }, { agentId: 'a' });
  assert.deepEqual(done, ['a:left_click', 'b:left_click', 'a:screenshot', 'b:type', 'a:key']);
  await assert.rejects(computer.execute('key', {}, { agentId: '../x' }), /agent id required/);
});

// --- the /screen route end to end ----------------------------------------------------------

/** A stand-in x11vnc: records what reaches it and answers with an RFB version. */
function fakeVnc(socketPath) {
  const received = [];
  const server = net.createServer((socket) => {
    socket.write('RFB 003.008\n');
    socket.on('data', (d) => received.push(d));
  });
  return new Promise((resolve) => server.listen(socketPath, () => resolve({ received, close: () => new Promise((r) => server.close(r)) })));
}

function openScreen(url, mode, ticket) {
  const ws = new WebSocket(`${url.replace(/^http/, 'ws')}/screen?mode=${mode}&ticket=${encodeURIComponent(ticket)}`);
  return new Promise((resolve, reject) => {
    ws.once('open', () => resolve(ws));
    ws.once('unexpected-response', (_req, res) => reject(new Error(`HTTP ${res.statusCode}`)));
    ws.once('error', reject);
  });
}

const firstMessage = (ws) => new Promise((resolve) => ws.once('message', (d) => resolve(Buffer.from(d).toString())));
const closed = (ws) => new Promise((resolve) => ws.once('close', (code) => resolve(code)));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

test('the screen streams only with a fresh ticket, and only the lease holder gets control', async () => {
  const dir = fs.mkdtempSync(path.join(tmp, 's'));
  const view = await fakeVnc(path.join(dir, 'v.sock'));
  const control = await fakeVnc(path.join(dir, 'c.sock'));
  cleanups.push(view.close, control.close);
  const actions = [];
  const computer = { execute: async (name, input) => (actions.push([name, input]), name === 'screenshot' ? [{ type: 'image', source: { type: 'base64', media_type: 'image/png', data: 'AA==' } }] : [{ type: 'text', text: 'OK' }]) };
  const home = path.join(tmp, 'srv');
  const config = initConfig(home, { name: 'screen-box' });
  // The fake model takes a screenshot, clicks, and then finishes.
  const computerCall = (id, name, input) => {
    const message = toolCall(id, name, input);
    message.content[0].toolset_name = 'computer';
    return message;
  };
  const script = [computerCall('t1', 'screenshot', {}), computerCall('t2', 'left_click', { coordinate: [640, 400] }), text('Clicked.')];
  const client = fakeClient((_p, i) => script[i]);
  const server = await startServer({
    home,
    port: 0,
    log: () => {},
    screen: { screens: new ScreenManager({ home, createStack: fakeStack([], { default: { view: path.join(dir, 'v.sock'), control: path.join(dir, 'c.sock') } }), createComputer: () => computer }) },
    runtimeOptions: { createClient: () => client },
  });
  cleanups.push(() => server.close());

  const app = new RemoteRuntime({ endpoint: async () => ({ url: server.url, token: config.token }) });
  const hello = await app.start();
  cleanups.push(() => app.dispose());
  assert.equal(hello.host.computerTools, true, 'a server with a screen declares the computer tools');
  const events = [];
  app.on('event', (e) => events.push(e));

  const agentId = (await app.call('agents.list')).agents[0].id;
  await assert.rejects(app.call('screen.ticket', ['view', agentId]), /screen is off/);
  assert.equal((await app.call('screen.start', [agentId])).display.state, 'running');

  // View mode: input never reaches the VNC server.
  const { ticket } = await app.call('screen.ticket', ['view', agentId]);
  const ws = await openScreen(server.url, 'view', ticket);
  assert.equal(await firstMessage(ws), 'RFB 003.008\n');
  ws.send(Buffer.concat([handshake(), pointer(5, 5), update()]));
  await sleep(100);
  assert.deepEqual(Buffer.concat(view.received), Buffer.concat([handshake(), update()]));
  await assert.rejects(openScreen(server.url, 'view', ticket), /HTTP 401/, 'tickets are single-use');
  await assert.rejects(openScreen(server.url, 'view', 'made-up'), /HTTP 401/);

  // Control needs the lease.
  await assert.rejects(app.call('screen.ticket', ['control', agentId]), /Take control first/);
  const taken = await app.call('screen.takeControl', [agentId]);
  assert.equal(taken.lease.holder, 'user');
  const controlWs = await openScreen(server.url, 'control', (await app.call('screen.ticket', ['control', agentId])).ticket);
  await firstMessage(controlWs);
  controlWs.send(Buffer.concat([handshake(), pointer(7, 7)]));
  await sleep(100);
  assert.deepEqual(Buffer.concat(control.received), Buffer.concat([handshake(), pointer(7, 7)]));

  // An agent can look but not touch while the user is in control.
  await app.call('agents.update', [agentId, { computerUse: true }]);
  await app.call('settings.update', [{ approvals: { shell: 'auto', write: 'auto', computer: 'auto', agent: 'auto', routine: 'auto' } }]);
  await app.call('agent.send', [agentId, { text: 'click the middle' }]);
  for (let i = 0; i < 50 && !events.some((e) => e.channel === 'agent:event' && e.payload.type === 'turn-end'); i++) await sleep(50);
  const thread = await app.call('threads.get', [agentId]);
  const results = thread.messages.flatMap((m) => (Array.isArray(m.content) ? m.content : [])).filter((b) => b.type === 'tool_result');
  assert.equal(results[0].is_error, undefined, 'screenshot works');
  assert.equal(results[1].is_error, true);
  assert.equal(results[1].content, USER_IN_CONTROL);
  assert.deepEqual(actions.map((a) => a[0]), ['screenshot']);

  // Giving control back closes the control stream; the agent can click again.
  const ended = closed(controlWs);
  await app.call('screen.releaseControl', [agentId]);
  assert.equal(await ended, 4001);
  assert.ok(events.some((e) => e.channel === 'screen:state' && e.payload.lease === null));
  script.push(computerCall('t3', 'left_click', { coordinate: [640, 400] }), text('Done.'));
  events.length = 0;
  await app.call('agent.send', [agentId, { text: 'again' }]);
  for (let i = 0; i < 50 && !events.some((e) => e.channel === 'agent:event' && e.payload.type === 'turn-end'); i++) await sleep(50);
  assert.deepEqual(actions.map((a) => a[0]), ['screenshot', 'left_click']);
  const action = events.find((e) => e.channel === 'computer:action');
  assert.deepEqual({ ...action.payload, at: 0 }, { agentId, name: 'left_click', x: 640, y: 400, at: 0 });
  assert.equal((await app.call('screen.state', [agentId])).display.state, 'running', 'the screen stays up after the turn, until it is idle');
  ws.close();
});

test('the lease ends when the app that took it disconnects', async () => {
  const home = path.join(tmp, 'srv2');
  const config = initConfig(home, { name: 'box2' });
  const server = await startServer({ home, port: 0, log: () => {}, screen: { screens: new ScreenManager({ home, createStack: fakeStack([]), createComputer: () => ({ execute: async () => [] }) }) }, runtimeOptions: { createClient: () => fakeClient(() => text('hi')) } });
  cleanups.push(() => server.close());
  const first = new RemoteRuntime({ endpoint: async () => ({ url: server.url, token: config.token }) });
  const second = new RemoteRuntime({ endpoint: async () => ({ url: server.url, token: config.token }) });
  await first.start();
  await second.start();
  cleanups.push(() => second.dispose());
  await first.call('screen.takeControl', ['agent-1']);
  await assert.rejects(second.call('screen.takeControl', ['agent-1']), /already controlling/);
  await second.call('screen.takeControl', ['agent-2']); // another agent's screen is free
  first.dispose();
  for (let i = 0; i < 40 && server.screen.inControl('agent-1'); i++) await sleep(25);
  assert.equal(server.screen.inControl('agent-1'), false);
  await second.call('screen.takeControl', ['agent-1']);
});

test('a server without a screen says so', async () => {
  const home = path.join(tmp, 'srv3');
  const config = initConfig(home, { name: 'plain' });
  const server = await startServer({ home, port: 0, log: () => {}, runtimeOptions: { createClient: () => fakeClient(() => text('hi')) } });
  cleanups.push(() => server.close());
  const app = new RemoteRuntime({ endpoint: async () => ({ url: server.url, token: config.token }) });
  const hello = await app.start();
  cleanups.push(() => app.dispose());
  assert.equal(hello.host.computerTools, false);
  assert.equal((await app.call('screen.state')).available, false);
  await assert.rejects(app.call('screen.ticket', ['view', 'a1']), /no screen/);
});

// --- the installer's screen step -------------------------------------------------------------

test('the screen install commands fit the distribution and the privileges', async () => {
  const { screenInstallCommands, SCREEN_PACKAGES, assessProbe } = await import('../src/connect/installer.js');
  const debian = screenInstallCommands({ manager: 'apt', sudo: 'sudo -n ', distro: 'Debian GNU/Linux 12 (bookworm)' });
  assert.match(debian.packages, /^sudo -n env DEBIAN_FRONTEND=noninteractive apt-get .* install -y -q --no-install-recommends xvfb openbox x11vnc xdotool imagemagick/);
  assert.match(debian.browser, /install -y -q --no-install-recommends chromium$/);
  const ubuntu = screenInstallCommands({ manager: 'apt', sudo: '', distro: 'Ubuntu 24.04 LTS' });
  assert.equal(ubuntu.browser, 'command -v snap >/dev/null && snap install chromium');
  assert.ok(!ubuntu.packages.includes('sudo'));
  assert.match(screenInstallCommands({ manager: 'dnf', sudo: '' }).packages, /^dnf install -y -q xorg-x11-server-Xvfb/);
  assert.equal(screenInstallCommands({ manager: 'pacman', sudo: '' }), null);
  for (const list of Object.values(SCREEN_PACKAGES)) for (const name of list) assert.match(name, /^[A-Za-z0-9.+-]+$/);
  assert.match(assessProbe({ os: 'Linux', arch: 'x86_64', tar: '/bin/tar', curl: '/bin/curl', mem_kb: String(1024 * 1024), systemd: 'yes' }).warnings[0], /screen for computer use wants 2 GB/);
});

test('a display stack left by a crashed server is found by its cookie and profile paths', async () => {
  const { findProcesses } = await import('../src/server/display.js');
  const proc = fs.mkdtempSync(path.join(tmp, 'proc'));
  const add = (pid, args) => {
    fs.mkdirSync(path.join(proc, String(pid)));
    fs.writeFileSync(path.join(proc, String(pid), 'cmdline'), `${args.join('\0')}\0`);
  };
  add(11, ['Xvfb', ':2', '-auth', '/h/run/xauth']);
  add(12, ['x11vnc', '-display', ':2', '-auth', '/h/run/xauth']);
  add(13, ['/usr/lib/chromium/chromium', '--user-data-dir=/h/browser', 'about:blank']);
  add(14, ['Xvfb', ':1', '-auth', '/other/run/xauth']); // another user's HopBot
  add(15, ['node', 'cli.js', 'serve']);
  fs.mkdirSync(path.join(proc, 'self'));
  assert.deepEqual(findProcesses(['/h/run/xauth', '/h/browser'], { procDir: proc, self: 99 }).sort(), [11, 12, 13]);
});
