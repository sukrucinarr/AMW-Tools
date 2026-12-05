import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
import { enableServe, findServed, installTailscale, startTailscaleLogin, tailscaleInfo } from '../src/connect/phone.js';
import { Computers, phoneUrl } from '../src/main/computers.js';
import { instanceId, parsePairingCode } from '../src/server/config.js';
import { svgQR } from '../src/server/qr.js';

const SERVE_STATUS = JSON.stringify({
  TCP: { 443: { HTTPS: true } },
  Web: { 'box.tail1234.ts.net:443': { Handlers: { '/': { Proxy: 'http://127.0.0.1:7766' } } } },
});

/** A pretend SSH connection: each command gets the first matching answer (or what a function of it returns). */
function fakeConn(answers) {
  const commands = [];
  return {
    commands,
    async exec(command) {
      commands.push(command);
      const answer = answers.find(([pattern]) => pattern.test(command));
      if (!answer) return { code: 127, stdout: '', stderr: 'not found' };
      return { code: 0, stdout: '', stderr: '', ...(typeof answer[1] === 'function' ? answer[1](command) : answer[1]) };
    },
  };
}

const status = (body) => ({ stdout: JSON.stringify(body) });

test('phoneUrl keeps just the origin, adds https://, and refuses addresses a phone cannot use', () => {
  assert.equal(phoneUrl('box.tail1234.ts.net'), 'https://box.tail1234.ts.net');
  assert.equal(phoneUrl(' http://100.64.0.5:7766/ '), 'http://100.64.0.5:7766');
  assert.equal(phoneUrl('https://box.tail1234.ts.net:443'), 'https://box.tail1234.ts.net');
  for (const bad of ['', 'http://127.0.0.1:7766', 'localhost:7766', 'http://[::1]:7766', 'https://box.ts.net/hopbot', 'ftp://box.ts.net', 'https://user:pw@box.ts.net']) {
    assert.throws(() => phoneUrl(bad), Error, bad);
  }
});

test('findServed finds the Tailscale Serve address that proxies to the server port', () => {
  assert.equal(findServed(SERVE_STATUS, 7766), 'https://box.tail1234.ts.net');
  assert.equal(findServed(SERVE_STATUS, 7767), null);
  const other = JSON.stringify({ Web: { 'box.ts.net:8443': { Handlers: { '/': { Proxy: 'localhost:7766' } } } } });
  assert.equal(findServed(other, 7766), 'https://box.ts.net:8443');
  const underPath = JSON.stringify({ Web: { 'box.ts.net:443': { Handlers: { '/hopbot': { Proxy: 'http://127.0.0.1:7766' } } } } });
  assert.equal(findServed(underPath, 7766), null);
  assert.equal(findServed('not json', 7766), null);
});

test('tailscaleInfo reads the state, tailnet name, sign-in link and whether Serve is set up', async () => {
  const conn = fakeConn([
    [/tailscale status --json/, status({ BackendState: 'Running', Self: { DNSName: 'box.tail1234.ts.net.' } })],
    [/tailscale serve status --json/, { stdout: SERVE_STATUS }],
  ]);
  assert.deepEqual(await tailscaleInfo(conn, 7766), { state: 'Running', name: 'box.tail1234.ts.net', authUrl: null, servedUrl: 'https://box.tail1234.ts.net' });
  assert.equal(await tailscaleInfo(fakeConn([]), 7766), null, 'no answer');
  assert.equal(await tailscaleInfo(fakeConn([[/tailscale status --json/, { stdout: 'missing\n' }]]), 7766), null, 'not installed');
  const waiting = fakeConn([[/tailscale status --json/, status({ BackendState: 'NeedsLogin', AuthURL: 'https://login.tailscale.com/a/abc123', Self: { DNSName: '' } })]]);
  assert.deepEqual(await tailscaleInfo(waiting, 7766), { state: 'NeedsLogin', name: null, authUrl: 'https://login.tailscale.com/a/abc123', servedUrl: null });
  const stopped = fakeConn([[/tailscale status --json/, status({ BackendState: 'Stopped', Self: { DNSName: 'box.ts.net.' } })]]);
  assert.equal((await tailscaleInfo(stopped, 7766)).state, 'Stopped');
  const noDaemon = fakeConn([[/tailscale status --json/, { code: 1, stdout: 'failed to connect to local tailscaled; it doesn’t appear to be running' }]]);
  assert.equal((await tailscaleInfo(noDaemon, 7766)).state, 'NoService');
});

test('installTailscale runs the official installer with sudo, starts the service, and says what to do without sudo', async () => {
  let installed = false;
  const conn = fakeConn([
    [/^uname -s/, { stdout: 'Linux\ncurl\nsystemd\n' }],
    [/^id -u;/, { stdout: '1000\nsudo\n' }],
    [/install\.sh/, () => ((installed = true), { stdout: 'Installation complete!' })],
    [/systemctl enable --now tailscaled/, {}],
    [/tailscale status --json/, () => (installed ? status({ BackendState: 'NeedsLogin' }) : { stdout: 'missing' })],
  ]);
  assert.equal((await installTailscale(conn, 7766)).state, 'NeedsLogin');
  assert.ok(conn.commands.includes('curl -fsSL https://tailscale.com/install.sh | sudo -n sh 2>&1'));
  assert.ok(conn.commands.some((c) => c.startsWith('sudo -n systemctl enable --now tailscaled')));

  const noSudo = fakeConn([
    [/^uname -s/, { stdout: 'Linux\ncurl\n' }],
    [/^id -u;/, { stdout: '1000\n' }],
  ]);
  await assert.rejects(installTailscale(noSudo, 7766), /needs sudo.*curl -fsSL https:\/\/tailscale\.com\/install\.sh \| sh/);
  assert.ok(!noSudo.commands.some((c) => c.includes('install.sh')), 'nothing run without root');
  await assert.rejects(installTailscale(fakeConn([[/^uname -s/, { stdout: 'Darwin\ncurl\n' }], [/^id -u;/, { stdout: '0\n' }]]), 7766), /Linux servers/);
});

test('startTailscaleLogin starts the sign-in in the background, makes the SSH user the operator, and returns the link', async () => {
  let started = false;
  const conn = fakeConn([
    [/^id -u;/, { stdout: '1000\nsudo\n' }],
    [/^id -un$/, { stdout: 'alice\n' }],
    [/nohup/, () => ((started = true), {})],
    [/^cat /, { stdout: '' }],
    [/tailscale status --json/, () => status(started ? { BackendState: 'NeedsLogin', AuthURL: 'https://login.tailscale.com/a/xyz' } : { BackendState: 'NeedsLogin' })],
  ]);
  assert.equal((await startTailscaleLogin(conn, 7766)).authUrl, 'https://login.tailscale.com/a/xyz');
  const launch = conn.commands.find((c) => c.includes('nohup'));
  assert.match(launch, /nohup sudo -n timeout \d+ tailscale up --operator=alice > .* 2>&1 < \/dev\/null &/);

  const signedIn = fakeConn([[/tailscale status --json/, status({ BackendState: 'Running', Self: { DNSName: 'box.ts.net.' } })]]);
  assert.equal((await startTailscaleLogin(signedIn, 7766)).state, 'Running');
  assert.ok(!signedIn.commands.some((c) => c.includes('tailscale up')), 'already signed in: nothing started');
});

test('enableServe retries with sudo when the user may not change Serve, and explains a tailnet without HTTPS', async () => {
  const conn = fakeConn([
    [/^sudo -n .*tailscale serve --bg 7766/, { stdout: '' }],
    [/tailscale serve --bg 7766/, { code: 1, stdout: 'Access denied: serve config denied' }],
    [/tailscale serve status --json/, { stdout: SERVE_STATUS }],
  ]);
  assert.equal(await enableServe(conn, 7766), 'https://box.tail1234.ts.net');
  assert.ok(conn.commands.some((c) => c.startsWith('sudo -n ')));

  const noHttps = fakeConn([[/tailscale serve --bg/, { code: 1, stdout: 'Serve is not enabled on your tailnet.\nTo enable, visit:\n\n         https://login.tailscale.com/f/serve?node=abc\n' }]]);
  await assert.rejects(enableServe(noHttps, 7766), /Turn on HTTPS for your tailnet first.*login\.tailscale\.com\/f\/serve\?node=abc/);
});

test('svgQR draws a square black-on-white code', () => {
  const svg = svgQR('hopbot1.abc');
  const [, span] = /viewBox="0 0 (\d+) \1"/.exec(svg) ?? [];
  assert.ok(Number(span) >= 29, 'at least a version 1 code plus its quiet zone');
  assert.match(svg, /<rect width="\d+" height="\d+" fill="#fff"\/><path fill="#000" d="M[\d hvz.M-]+"\/>/);
});

test('Pair a phone: the code carries the phone address and token, the address is remembered, and the check knows its server', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'hopbot-phone-'));
  const token = 'tok_'.padEnd(43, 'x');
  const secrets = new Map([['11111111-1111-4111-8111-111111111111', { token }]]);
  const computers = new Computers({ dir, secrets: { get: (id) => secrets.get(id) ?? null, set: (id, v) => secrets.set(id, v) }, appRoot: dir, local: null });
  computers.data.computers.push({ id: '11111111-1111-4111-8111-111111111111', kind: 'direct', name: 'Box', url: 'http://127.0.0.1:7766' });

  const setup = await computers.phoneSetup('11111111-1111-4111-8111-111111111111');
  assert.equal(setup.url, null, 'a localhost address is no use to a phone');

  const { code, svg, url } = computers.phonePairing('11111111-1111-4111-8111-111111111111', 'box.tail1234.ts.net');
  assert.equal(url, 'https://box.tail1234.ts.net');
  assert.deepEqual(parsePairingCode(code), { url, token, name: 'Box' });
  assert.match(svg, /^<svg /);
  assert.equal(JSON.parse(fs.readFileSync(path.join(dir, 'computers.json'), 'utf8')).computers[0].phoneUrl, url);
  assert.equal((await computers.phoneSetup('11111111-1111-4111-8111-111111111111')).url, url, 'suggested next time');

  const answer = (body) => async () => ({ json: async () => body });
  assert.deepEqual(await computers.checkPhoneUrl('11111111-1111-4111-8111-111111111111', url, { fetch: answer({ app: 'hopbot-server', instance: instanceId(token) }) }), { result: 'ok' });
  assert.deepEqual(await computers.checkPhoneUrl('11111111-1111-4111-8111-111111111111', url, { fetch: answer({ app: 'hopbot-server', instance: 'someone-else' }) }), { result: 'other' });
  assert.deepEqual(await computers.checkPhoneUrl('11111111-1111-4111-8111-111111111111', url, { fetch: async () => { throw new Error('offline'); } }), { result: 'unreachable' });

  assert.throws(() => computers.phonePairing('local', url), /No such computer|Phones pair with servers/);
});
