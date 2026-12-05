// Drives the real HopBot window through the Add-a-computer wizard using the
// Chrome DevTools Protocol, against a real SSH server.
//   HOPBOT_TEST_HOST=127.0.0.1 HOPBOT_TEST_PORT=2222 HOPBOT_TEST_USER=root \
//   HOPBOT_TEST_PASSWORD=... node scripts/e2e-wizard.mjs <screenshot-dir>
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import WebSocket from 'ws';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const outDir = process.argv[2] ?? fs.mkdtempSync(path.join(os.tmpdir(), 'hopbot-e2e-'));
fs.mkdirSync(outDir, { recursive: true });
const userData = fs.mkdtempSync(path.join(os.tmpdir(), 'hopbot-e2e-data-'));
const port = 9333;
const env = { ...process.env, HOPBOT_USER_DATA: userData, ANTHROPIC_API_KEY: process.env.ANTHROPIC_API_KEY ?? 'sk-ant-placeholder-not-real' };
const target = { host: process.env.HOPBOT_TEST_HOST ?? '127.0.0.1', port: process.env.HOPBOT_TEST_PORT ?? '22', user: process.env.HOPBOT_TEST_USER ?? 'root', password: process.env.HOPBOT_TEST_PASSWORD };

const app = spawn(path.join(root, 'node_modules/.bin/electron'), ['.', `--remote-debugging-port=${port}`], { cwd: root, env, stdio: ['ignore', 'pipe', 'pipe'] });
app.stderr.on('data', (d) => process.env.E2E_VERBOSE && process.stderr.write(d));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function page() {
  for (let i = 0; i < 60; i++) {
    try {
      const list = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
      const main = list.find((t) => t.url.startsWith('app://hopbot/index.html'));
      if (main) return main.webSocketDebuggerUrl;
    } catch {
      // not up yet
    }
    await sleep(500);
  }
  throw new Error('the HopBot window never appeared');
}

const ws = new WebSocket(await page());
await new Promise((r) => ws.once('open', r));
let nextId = 1;
const pending = new Map();
ws.on('message', (data) => {
  const msg = JSON.parse(data);
  if (msg.id && pending.has(msg.id)) {
    pending.get(msg.id)(msg);
    pending.delete(msg.id);
  }
});
const cdp = (method, params = {}) =>
  new Promise((resolve, reject) => {
    const id = nextId++;
    pending.set(id, (msg) => (msg.error ? reject(new Error(msg.error.message)) : resolve(msg.result)));
    ws.send(JSON.stringify({ id, method, params }));
  });
const js = async (expression) => {
  const { result, exceptionDetails } = await cdp('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
  if (exceptionDetails) throw new Error(exceptionDetails.exception?.description ?? exceptionDetails.text);
  return result.value;
};
const waitFor = async (expression, label, timeoutMs = 300_000) => {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    if (await js(expression)) return;
    await sleep(400);
  }
  throw new Error(`timed out waiting for ${label}`);
};
const shot = async (name) => {
  const { data } = await cdp('Page.captureScreenshot', { format: 'png' });
  fs.writeFileSync(path.join(outDir, `${name}.png`), Buffer.from(data, 'base64'));
  console.log(`  📸 ${name}.png`);
};
const click = (selector) => js(`document.querySelector(${JSON.stringify(selector)}).click(), true`);
const setValue = (selector, value) => js(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); el.value = ${JSON.stringify(value)}; el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true })); return true; })()`);
const text = (selector) => js(`document.querySelector(${JSON.stringify(selector)})?.innerText ?? ''`);

try {
  await waitFor(`document.querySelector('#computer-switch')?.innerText.includes('This Mac')`, 'the app to load', 30_000);
  console.log('✓ app loaded on This Mac');

  await click('#computer-switch');
  await waitFor(`!document.querySelector('#computer-menu').hidden`, 'computer menu');
  await shot('1-computer-menu');
  await js(`[...document.querySelectorAll('#computer-menu .computer-item')].find((b) => b.innerText.includes('Add a computer')).click(), true`);
  await waitFor(`document.querySelector('#computer-dialog').open`, 'wizard');
  await click('[data-go="ssh"]');
  await setValue('#ssh-form [name="host"]', target.host);
  await setValue('#ssh-form [name="port"]', target.port);
  await setValue('#ssh-form [name="username"]', target.user);
  await setValue('#ssh-form [name="name"]', 'Docker VPS');
  await click('#ssh-form input[value="password"]');
  await js(`document.querySelector('#ssh-form input[value="password"]').dispatchEvent(new Event('change', { bubbles: true })), true`);
  await setValue('#ssh-form [name="password"]', target.password);
  await shot('2-ssh-form');
  await js(`document.querySelector('#ssh-form button[type="submit"]').click(), true`);
  await waitFor(`!document.querySelector('[data-step="fingerprint"]').hidden || !document.querySelector('#ssh-error').hidden`, 'fingerprint');
  if (await js(`!document.querySelector('#ssh-error').hidden`)) throw new Error(await text('#ssh-error'));
  console.log(`✓ fingerprint shown: ${await text('#fp-value')}`);
  await shot('3-fingerprint');

  await click('#fp-trust');
  await waitFor(`!document.querySelector('#install-done').hidden || !document.querySelector('#install-error').hidden`, 'install to finish');
  await shot('4-installed');
  if (await js(`!document.querySelector('#install-error').hidden`)) throw new Error(`install failed: ${await text('#install-error')}`);
  console.log(`✓ installed:\n${(await text('#install-steps')).split('\n').map((l) => `    ${l}`).join('\n')}`);

  await click('#install-switch');
  await waitFor(`document.querySelector('#computer-switch').innerText.includes('Docker VPS') && document.querySelector('#computer-switch .conn-dot.online')`, 'switch to the server', 60_000);
  await waitFor(`document.querySelector('#model-hint').innerText.includes('on Docker VPS')`, 'server agents to load', 30_000);
  console.log('✓ switched to the server; the window shows its agents');
  await shot('5-on-server');

  const created = await js(`window.hopbot.agents.create({ name: 'Night Shift', role: 'Works while the Mac sleeps', shape: 'star', color: 'teal', pinned: true }).then((a) => a.name)`);
  await waitFor(`document.querySelector('#pinned').innerText.includes('Night Shift')`, 'new agent in the sidebar');
  console.log(`✓ created "${created}" on the server`);
  await js(`[...document.querySelectorAll('.agent-tile')].find((t) => t.innerText.includes('Night Shift')).click(), true`);
  await sleep(800);
  await click('#toggle-details');
  await js(`document.querySelector('.tab[data-tab="computer"]').click(), true`);
  await sleep(800);
  await shot('6-agent-computer-tab');

  // Switch back to This Mac and confirm the agents are separate.
  await click('#computer-switch');
  await js(`[...document.querySelectorAll('#computer-menu .computer-item')].find((b) => b.innerText.includes('This Mac')).click(), true`);
  await waitFor(`document.querySelector('#computer-switch').innerText.includes('This Mac')`, 'switch back');
  await sleep(800);
  const macAgents = await text('#pinned');
  macAgents.includes('Night Shift') ? console.log('✗ server agent leaked onto This Mac') : console.log('✓ This Mac shows only its own agents');
  await shot('7-back-on-mac');
  console.log(`Screenshots in ${outDir}`);
} catch (error) {
  console.error(`✗ ${error.message}`);
  await shot('error').catch(() => {});
  process.exitCode = 1;
} finally {
  ws.close();
  app.kill();
  fs.writeFileSync(path.join(outDir, 'userdata-path.txt'), userData);
}
