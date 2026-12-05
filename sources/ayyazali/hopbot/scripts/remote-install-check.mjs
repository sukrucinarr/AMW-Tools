// End-to-end check of the SSH install path against a real machine.
//   HOPBOT_TEST_HOST=127.0.0.1 HOPBOT_TEST_PORT=2222 HOPBOT_TEST_USER=root \
//   HOPBOT_TEST_PASSWORD=... node scripts/remote-install-check.mjs [--keep]
// It installs hopbot-server, talks to it through an SSH tunnel, updates it,
// and (unless --keep) uninstalls it again. Uses a placeholder API key; no
// Anthropic requests are made.
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { RemoteRuntime } from '../src/core/remote-client.js';
import { install, serverLogs, uninstall } from '../src/connect/installer.js';
import { connect, generateKeyPair, probeFingerprint } from '../src/connect/ssh.js';

const appRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const host = process.env.HOPBOT_TEST_HOST ?? '127.0.0.1';
const port = Number(process.env.HOPBOT_TEST_PORT ?? 22);
const username = process.env.HOPBOT_TEST_USER ?? 'root';
const password = process.env.HOPBOT_TEST_PASSWORD;
const keep = process.argv.includes('--keep');

const ok = (msg) => console.log(`  ✓ ${msg}`);
const fail = (msg) => {
  console.error(`  ✗ ${msg}`);
  process.exitCode = 1;
};

console.log(`Target: ${username}@${host}:${port}`);
const fingerprint = await probeFingerprint({ host, port });
ok(`host key ${fingerprint}`);

const keys = generateKeyPair('hopbot-test');
const first = await connect({ host, port, username, password, fingerprint });
ok('logged in with the password');

const steps = [];
const result = await install(first, {
  appRoot,
  name: 'fake-vps',
  authorizeKey: keys.publicKey,
  apiKey: 'sk-ant-placeholder-not-real',
  onStep: (s) => {
    if (s.state !== 'running') console.log(`    ${s.state === 'done' ? '·' : s.state === 'warn' ? '!' : '✗'} ${s.label}: ${s.detail}`);
    steps.push(s);
  },
});
first.end();
ok(`installed ${result.version} as ${result.service} on port ${result.port}`);

// From here on, only HopBot's own key: the password is never stored.
const conn = await connect({ host, port, username, privateKey: keys.privateKey, fingerprint });
ok('logged in with HopBot’s key (no password)');
const tunnel = await conn.forward(result.port);
const remote = new RemoteRuntime({ endpoint: async () => ({ url: `http://127.0.0.1:${tunnel.port}`, token: result.token }) });
const hello = await remote.start();
ok(`connected through the tunnel: ${hello.host.name} (${hello.host.label})`);

const state = await remote.call('state.get');
state.apiKeySource === 'saved' ? ok('API key stored on the server') : fail(`API key source ${state.apiKeySource}`);
const agentName = `Night Shift ${Date.now() % 100000}`;
const agent = await remote.call('agents.create', [{ name: agentName, role: 'Runs while the laptop sleeps' }]);
const again = await remote.call('agents.list');
again.agents.some((a) => a.id === agent.id) ? ok('created an agent on the server') : fail('agent missing');
const perms = (await conn.run(`stat -c '%a' ${result.home}/config.json ${result.home}/data/secrets.json`)).trim().split('\n');
perms.every((p) => p === '600') ? ok('config and secrets are 0600') : fail(`permissions ${perms}`);
// /proc/net/tcp lists listening sockets (state 0A) as hex address:port.
const portHex = result.port.toString(16).toUpperCase().padStart(4, '0');
const sockets = (await conn.run(`awk '$4 == "0A" {print $2}' /proc/net/tcp /proc/net/tcp6`)).split('\n').filter((l) => l.endsWith(`:${portHex}`));
sockets.length && sockets.every((s) => s.startsWith('0100007F:')) ? ok('listens on localhost only') : fail(`listening sockets: ${sockets.join(', ') || 'none'}`);
remote.dispose();
tunnel.close();

// Update in place: agents survive.
const updated = await install(conn, { appRoot, name: 'fake-vps', onStep: () => {} });
const tunnel2 = await conn.forward(updated.port);
const remote2 = new RemoteRuntime({ endpoint: async () => ({ url: `http://127.0.0.1:${tunnel2.port}`, token: updated.token }) });
await remote2.start();
(await remote2.call('agents.list')).agents.some((a) => a.name === agentName) ? ok('update kept the agents') : fail('agents lost on update');
updated.token === result.token ? ok('update kept the access token') : fail('token changed on update');
remote2.dispose();
tunnel2.close();

const logs = await serverLogs(conn, { service: updated.service, home: updated.home });
/listening on/.test(logs) ? ok('server logs are readable') : fail('no logs');

if (!keep) {
  await uninstall(conn, { home: updated.home });
  const gone = (await conn.exec(`test -e ${updated.home} && echo present || echo gone`)).stdout.trim();
  gone === 'gone' ? ok('uninstalled cleanly') : fail('files left behind');
}
conn.end();
console.log(process.exitCode ? 'FAILED' : 'All remote install checks passed.');
