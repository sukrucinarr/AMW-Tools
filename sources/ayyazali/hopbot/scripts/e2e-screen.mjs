// Drives the real HopBot window against a real Linux machine (see
// screen-live-check.mjs for the fake VPS): adds it with "Set up a screen for
// computer use", watches its screen in an agent's Computer tab, takes and gives
// back control, then watches an agent (scripted model) use the screen.
//   HOPBOT_TEST_PORT=2222 HOPBOT_TEST_USER=deploy HOPBOT_TEST_PASSWORD=... node scripts/e2e-screen.mjs <screenshot-dir>
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import WebSocket from 'ws';
import { connect, probeFingerprint } from '../src/connect/ssh.js';
import { screenEnv, screenProbe, startScriptedAgent, stopScriptedAgent, visibleWindows } from './scripted-agent.mjs';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const outDir = process.argv[2] ?? fs.mkdtempSync(path.join(os.tmpdir(), 'hopbot-e2e-screen-'));
fs.mkdirSync(outDir, { recursive: true });
const userData = fs.mkdtempSync(path.join(os.tmpdir(), 'hopbot-e2e-data-'));
const port = 9334;
const env = { ...process.env, HOPBOT_USER_DATA: userData, ANTHROPIC_API_KEY: process.env.ANTHROPIC_API_KEY ?? 'sk-ant-placeholder-not-real' };
const target = { host: process.env.HOPBOT_TEST_HOST ?? '127.0.0.1', port: Number(process.env.HOPBOT_TEST_PORT ?? 22), user: process.env.HOPBOT_TEST_USER ?? 'root', password: process.env.HOPBOT_TEST_PASSWORD };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// A scripted server from an earlier run would hold the port during the install.
const ssh = await connect({ host: target.host, port: target.port, username: target.user, password: target.password, fingerprint: await probeFingerprint(target) });
await ssh.exec("pkill -f '[s]cripted-agent.mjs'; true");
const home = (await ssh.run('echo $HOME')).trim() + '/.hopbot-server';

// macOS reports a covered window as hidden, which pauses the screen; keep it "visible" for the test.
const app = spawn(path.join(root, 'node_modules/.bin/electron'), ['.', `--remote-debugging-port=${port}`, '--disable-backgrounding-occluded-windows'], { cwd: root, env, stdio: ['ignore', 'pipe', 'pipe'] });
app.stderr.on('data', (d) => process.env.E2E_VERBOSE && process.stderr.write(d));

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
    await sleep(300);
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
/** Page coordinates of a point on the server screen (screen pixels 1920x1200). */
const onScreen = async (x, y) => {
  const r = await js(`(() => { const b = document.querySelector('.screen-frame-view').getBoundingClientRect(); return { left: b.left, top: b.top, width: b.width, height: b.height }; })()`);
  return { x: r.left + (x / 1920) * r.width, y: r.top + (y / 1200) * r.height };
};
const mouse = async (type, { x, y }) => cdp('Input.dispatchMouseEvent', { type, x, y, button: 'left', clickCount: 1 });
const live = `document.querySelector('#screen-card')?.dataset.status === 'live'`;
const onStage = `document.querySelector('#screen-card').classList.contains('full')`;
const key = async (k, code, keyCode) => {
  await cdp('Input.dispatchKeyEvent', { type: 'keyDown', key: k, code, windowsVirtualKeyCode: keyCode });
  await cdp('Input.dispatchKeyEvent', { type: 'keyUp', key: k, code, windowsVirtualKeyCode: keyCode });
};
const controlButton = (label) => js(`[...document.querySelectorAll('.screen-actions .btn')].find((b) => b.innerText === ${JSON.stringify(label)}).click(), true`);
const check = (cond, good, bad) => console.log(cond ? `✓ ${good}` : `✗ ${bad}`) || (cond ? null : (process.exitCode = 1));

try {
  await waitFor(`document.querySelector('#computer-switch')?.innerText.includes('This Mac')`, 'the app to load', 30_000);
  await js(`window.hopbot.computers.list().then(() => true)`);
  // Add the server with the screen box checked.
  await click('#computer-switch');
  await js(`[...document.querySelectorAll('#computer-menu .computer-item')].find((b) => b.innerText.includes('Add a computer')).click(), true`);
  await waitFor(`document.querySelector('#computer-dialog').open`, 'wizard');
  await click('[data-go="ssh"]');
  await setValue('#ssh-form [name="host"]', target.host);
  await setValue('#ssh-form [name="port"]', String(target.port));
  await setValue('#ssh-form [name="username"]', target.user);
  await setValue('#ssh-form [name="name"]', 'Docker VPS');
  await click('#ssh-form input[value="password"]');
  await js(`document.querySelector('#ssh-form input[value="password"]').dispatchEvent(new Event('change', { bubbles: true })), true`);
  await setValue('#ssh-form [name="password"]', target.password);
  await click('#ssh-form [name="screen"]');
  await sleep(300);
  await shot('1-ssh-form-with-screen');
  await js(`document.querySelector('#ssh-form button[type="submit"]').click(), true`);
  await waitFor(`!document.querySelector('[data-step="fingerprint"]').hidden || !document.querySelector('#ssh-error').hidden`, 'fingerprint');
  if (await js(`!document.querySelector('#ssh-error').hidden`)) throw new Error(await text('#ssh-error'));
  await click('#fp-trust');
  await waitFor(`!document.querySelector('#install-done').hidden || !document.querySelector('#install-error').hidden`, 'install to finish');
  await shot('2-installed-with-screen');
  if (await js(`!document.querySelector('#install-error').hidden`)) throw new Error(`install failed: ${await text('#install-error')}`);
  console.log(`✓ installed:\n${(await text('#install-steps')).split('\n').map((l) => `    ${l}`).join('\n')}`);
  await click('#install-switch');
  await waitFor(`document.querySelector('#computer-switch .conn-dot.online') && document.querySelector('#model-hint').innerText.includes('on Docker VPS')`, 'switch to the server', 60_000);
  console.log('✓ switched to the server');

  // Watch the main agent's own screen in the Computer tab: it's off until started.
  const mainId = await js(`window.hopbot.agents.list().then((r) => r.agents[0].id)`);
  await click('#toggle-details');
  await js(`document.querySelector('.tab[data-tab="computer"]').click(), true`);
  await waitFor(`[...document.querySelectorAll('.screen-state .btn')].some((b) => b.innerText === 'Start screen')`, 'the "Start screen" button', 30_000);
  await shot('3a-screen-off');
  console.log('✓ the agent\'s screen is off until it\'s needed, with Start screen');
  await js(`[...document.querySelectorAll('.screen-state .btn')].find((b) => b.innerText === 'Start screen').click(), true`);
  await waitFor(live, 'the screen to stream', 60_000);
  await sleep(1500);
  console.log(`✓ streaming: ${await text('.screen-mode')}`);
  await shot('3-watching');
  const point = await onScreen(960, 600);
  await mouse('mousePressed', point);
  await mouse('mouseReleased', point);
  await waitFor(`!document.querySelector('.screen-hint').hidden`, 'the take-control hint', 5_000);
  console.log('✓ clicking while watching shows "Take control to click and type"');
  await shot('4-view-click-hint');

  // Take control: a click in the frame moves the server's mouse.
  await js(`[...document.querySelectorAll('.screen-actions .btn')].find((b) => b.innerText === 'Take control').click(), true`);
  await waitFor(`document.querySelector('.screen-mode').innerText.includes('in control') && ${live}`, 'control', 20_000);
  await sleep(800);
  // The view is scaled down about 4x, so one page pixel is a few screen pixels.
  const body = await onScreen(1200, 700);
  await mouse('mouseMoved', body);
  await mouse('mousePressed', body);
  await mouse('mouseReleased', body);
  await sleep(600);
  const where = await screenProbe(ssh, home, mainId);
  Math.abs(where.x - 1200) <= 12 && Math.abs(where.y - 700) <= 12 ? console.log(`✓ in control, a click reached the server at (${where.x}, ${where.y})`) : console.log(`✗ the click landed at (${where.x}, ${where.y})`);
  await sleep(800);
  await shot('5-in-control');
  await js(`[...document.querySelectorAll('.screen-actions .btn')].find((b) => b.innerText === 'Give back').click(), true`);
  await waitFor(`document.querySelector('.screen-mode').innerText.includes('Watching') && ${live}`, 'back to watching', 20_000);
  console.log('✓ gave control back; watching again');

  // The stage: the same stream fills the window, without reloading the frame.
  await js(`window.__readies = 0; window.addEventListener('message', (e) => { if (e.origin === 'app://screen' && e.data?.type === 'ready') window.__readies++; }); true`);
  await click('.screen-expand');
  await waitFor(onStage, 'the stage', 5_000);
  await sleep(1500);
  const geo = await js(`(() => {
    const s = document.querySelector('.screen-stage').getBoundingClientRect();
    const c = document.querySelector('#screen-card').getBoundingClientRect();
    const hit = document.elementFromPoint(s.left + s.width / 2, s.top + s.height / 2);
    return { sw: s.width, sh: s.height, cw: c.width, ch: c.height, w: innerWidth, h: innerHeight, hit: hit?.className, fit: document.querySelector('.screen-fit').getBoundingClientRect().height };
  })()`);
  check(geo.cw === geo.w && geo.ch === geo.h, `the stage covers the whole window (${geo.w}x${geo.h})`, `stage is ${geo.cw}x${geo.ch} in a ${geo.w}x${geo.h} window`);
  check(Math.abs(geo.sw / geo.sh - 1.6) < 0.01 && (geo.sw >= geo.w - 40 || geo.sh >= geo.fit - 28), `the screen fits at ${Math.round(geo.sw)}x${Math.round(geo.sh)}, 16:10`, `screen box ${geo.sw}x${geo.sh}`);
  check(geo.hit === 'screen-frame-view', 'nothing covers the screen', `on top of the screen: ${geo.hit}`);
  check((await js('window.__readies')) === 0 && (await js(live)), 'the frame kept streaming (no reload)', `frame reloaded ${await js('window.__readies')} time(s)`);
  await shot('8-stage-watching');
  await key('Escape', 'Escape', 27);
  await waitFor(`!(${onStage})`, 'Esc to close the stage', 5_000);
  console.log('✓ Esc while watching closes the stage');
  await click('.screen-expand');
  await waitFor(onStage, 'the stage again', 5_000);

  // Control on the stage: clicks land precisely, and Esc goes to the server.
  await controlButton('Take control');
  await waitFor(`document.querySelector('.screen-mode').innerText.includes('in control') && ${live}`, 'control on the stage', 20_000);
  await sleep(800);
  const spot = await onScreen(1000, 650);
  await mouse('mouseMoved', spot);
  await mouse('mousePressed', spot);
  await mouse('mouseReleased', spot);
  await sleep(600);
  const landed = await screenProbe(ssh, home, mainId);
  check(Math.abs(landed.x - 1000) <= 4 && Math.abs(landed.y - 650) <= 4, `on the stage a click reached the server at (${landed.x}, ${landed.y})`, `the click landed at (${landed.x}, ${landed.y})`);
  await key('Escape', 'Escape', 27);
  await sleep(700);
  check(await js(onStage), 'in control, Esc goes to the server and the stage stays open', 'Esc closed the stage while in control');
  await shot('9-stage-in-control');

  // The desktop, used through the app like a person would (server-screen pixels, 1920x1200).
  const at = async (x, y, { double = false, button = 'left' } = {}) => {
    const p = await onScreen(x, y);
    await cdp('Input.dispatchMouseEvent', { type: 'mouseMoved', x: p.x, y: p.y });
    for (const clickCount of double ? [1, 2] : [1]) {
      await cdp('Input.dispatchMouseEvent', { type: 'mousePressed', x: p.x, y: p.y, button, clickCount });
      await cdp('Input.dispatchMouseEvent', { type: 'mouseReleased', x: p.x, y: p.y, button, clickCount });
    }
  };
  const until = async (fn, label, ms = 20_000) => {
    const start = Date.now();
    while (Date.now() - start < ms) {
      if (await fn()) return true;
      await sleep(500);
    }
    throw new Error(`timed out: ${label}`);
  };
  const browsers = () => visibleWindows(ssh, home, 'chromium', mainId);
  await at(1836, 20); // Chromium's minimize button
  await until(async () => (await browsers()).length === 0, 'Chromium to minimize');
  await sleep(800);
  await shot('desk-1-minimized');
  console.log('✓ minimized Chromium; the desktop and taskbar are there');
  await at(235, 1179); // its button on the taskbar
  await until(async () => (await browsers()).length === 1, 'Chromium back from the taskbar');
  await sleep(800);
  await shot('desk-2-restored-from-taskbar');
  console.log('✓ restored Chromium from the taskbar');
  await at(1900, 20); // Chromium's close button
  await until(async () => (await browsers()).length === 0, 'Chromium to close');
  await sleep(8000);
  check((await browsers()).length === 0, 'closed Chromium stays closed (not restarted)', 'Chromium came back by itself');
  await shot('desk-3-closed');
  await at(60, 142, { double: true }); // the Chromium icon on the desktop
  await until(async () => (await browsers()).length === 1, 'Chromium from the desktop icon', 30_000);
  await sleep(1500);
  await shot('desk-4-reopened-from-desktop');
  console.log('✓ reopened Chromium from its desktop icon');
  await at(1836, 20);
  await until(async () => (await browsers()).length === 0, 'Chromium to minimize again');
  await at(60, 247, { double: true }); // Files
  const files = await until(async () => (await visibleWindows(ssh, home, 'pcmanfm', mainId)).some((t) => t === 'HopBot'), 'Files on the workspace', 20_000);
  await sleep(1500);
  await shot('desk-5-files');
  check(files, "Files opened on the agents' workspace (HopBot)", 'no Files window');
  const free = (await ssh.exec(`df -h --output=avail ${home.replace(/\/\.hopbot-server$/, '')}/HopBot | tail -1`)).stdout.trim();
  console.log(`  (free space on the server: ${free})`);
  await ssh.exec(`${screenEnv(home, mainId)} xdotool search --onlyvisible --name '^HopBot$' windowclose %@ 2>/dev/null; true`);
  await sleep(800);
  await at(1300, 600, { button: 'right' }); // the desktop's menu
  await sleep(1000);
  await shot('desk-6-desktop-menu');
  console.log('✓ right-click on the desktop shows the app menu');
  await key('Escape', 'Escape', 27);
  await at(235, 1179); // Chromium back for the agent
  await until(async () => (await browsers()).length === 1, 'Chromium back');
  await controlButton('Give back');
  await waitFor(`document.querySelector('.screen-mode').innerText.includes('Watching') && ${live}`, 'watching on the stage', 20_000);
  await click('.screen-minimize');
  await waitFor(`!(${onStage}) && ${live}`, 'minimize', 5_000);
  check((await js('window.__readies')) === 0, 'Minimize returns to the tab with the stream still running', 'the frame reloaded');

  // An agent uses the screen (scripted model) while the tab watches.
  const { port: serverPort } = JSON.parse((await ssh.run(`cat ${home}/config.json`)).trim());
  await startScriptedAgent(ssh, { home, port: serverPort });
  await waitFor(`document.querySelector('#computer-switch .conn-dot.online')`, 'reconnect to the scripted server', 60_000);
  // A restarted server starts with every agent's screen off; it comes back when the agent needs it.
  await waitFor(`[...document.querySelectorAll('.screen-state .btn')].some((b) => b.innerText === 'Start screen')`, 'the screen to show as off after the restart', 40_000);
  console.log('✓ after the server restarted, the agent\'s screen is off until it\'s needed');
  const agent = await js(`window.hopbot.agents.list().then((r) => r.agents[0])`);
  await js(`window.hopbot.agents.update(${JSON.stringify(agent.id)}, { computerUse: true }).then(() => true)`);
  await js(`window.hopbot.state().then((s) => window.hopbot.settings.update({ approvals: { ...s.settings.approvals, computer: 'auto' } })).then(() => true)`);
  // Message the agent from the stage's composer and watch it work.
  await click('.screen-expand');
  await waitFor(onStage, 'the stage', 5_000);
  await setValue('.screen-composer-input', 'Open chrome://version in the browser on your screen.');
  await js(`document.querySelector('.screen-composer').requestSubmit(), true`);
  await waitFor(live, 'the agent\'s screen to start and stream', 60_000);
  console.log('✓ the agent\'s first computer action started its screen, and the tab connected by itself');
  await waitFor(`!document.querySelector('.agent-cursor').hidden && document.querySelector('.screen-who').classList.contains('agent')`, 'the agent cursor', 30_000);
  console.log(`✓ sent from the stage; ${await text('.screen-who')}`);
  await sleep(700);
  const cursorAt = await js(`(() => { const f = document.querySelector('.screen-frame-view').getBoundingClientRect(); const c = document.querySelector('.agent-cursor').getBoundingClientRect(); return { x: ((c.left + 2 - f.left) / f.width) * 1280, y: ((c.top + 2 - f.top) / f.height) * 800 }; })()`);
  check(Math.abs(cursorAt.x - 640) < 4 && Math.abs(cursorAt.y - 41) < 4, `the agent cursor lines up on the stage (${cursorAt.x.toFixed(0)}, ${cursorAt.y.toFixed(0)} in screenshot space)`, `cursor at ${JSON.stringify(cursorAt)}`);
  await shot('6-agent-using-computer');
  await waitFor(`document.querySelector('.screen-banner').hidden`, 'the agent to finish', 60_000);
  await sleep(1500);
  await shot('7-agent-done');
  await click('.screen-minimize');
  const after = await screenProbe(ssh, home, mainId);
  console.log(/About Version/.test(after.title) ? `✓ the agent opened "${after.title}" on the server` : `✗ active window: ${after.title}`);
  console.log(`Screenshots in ${outDir}`);
} catch (error) {
  console.error(`✗ ${error.message}`);
  await shot('error').catch(() => {});
  process.exitCode = 1;
} finally {
  ws.close();
  app.kill();
  await stopScriptedAgent(ssh, home).catch(() => {});
  ssh.end();
  fs.writeFileSync(path.join(outDir, 'userdata-path.txt'), userData);
}
