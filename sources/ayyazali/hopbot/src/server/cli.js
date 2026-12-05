#!/usr/bin/env node
// hopbot-server command line.
//   init [--name NAME] [--port N] [--json]   create config and token (safe to re-run)
//   serve [--port N] [--listen ADDR]         run the server
//   set-api-key [anthropic|openai|openrouter]  read that provider's API key from stdin (default anthropic)
//   token                                    print the access token
//   pair [--url URL]                         print a pairing code for the desktop and phone apps
//   relay url <URL>|none | on|off | status [--json]   phones reach this server through a relay you run (optional)
//   screen on|off | check                    turn the screen for computer use on or off; check that one starts
//   screen max <n> | idle <minutes>          how many agents' screens run at once; when an idle one stops
//   doctor [--json]                          check that everything is ready
//   version
import fs from 'node:fs';
import { VERSION } from '../core/runtime.js';
import { PROVIDERS, PROVIDER_IDS } from '../core/providers/index.js';
import { FileSecrets } from '../core/store.js';
import { ensureRelayKey, initConfig, instanceId, pairingCode, paths, pickPort, readConfig, relayAddress, relaySettings, setRelay, setScreenEnabled, setScreenOption } from './config.js';
import { terminalQR } from './qr.js';
import { BROWSERS, DisplayStack, missingCommands, screenEnabled, which } from './display.js';
import { startServer } from './server.js';

// Servers installed before the rename keep working: their folder moves over once.

const [command = 'help', ...rest] = process.argv.slice(2);
const flag = (name) => {
  const i = rest.indexOf(`--${name}`);
  return i === -1 ? undefined : rest[i + 1] ?? true;
};

async function readStdin() {
  let data = '';
  for await (const chunk of process.stdin) data += chunk;
  return data.trim();
}

async function doctor() {
  const p = paths();
  const config = readConfig();
  const checks = [];
  const add = (name, ok, detail) => checks.push({ name, ok, detail });
  const [major, minor] = process.versions.node.split('.').map(Number);
  add('Node.js 22.19 or newer', major > 22 || (major === 22 && minor >= 19), process.versions.node);
  add('Config and token', Boolean(config?.token), config ? p.config : `missing; run "hopbot-server init"`);
  let writable = false;
  try {
    fs.mkdirSync(p.data, { recursive: true });
    fs.accessSync(p.data, fs.constants.W_OK);
    writable = true;
  } catch {
    // reported below
  }
  add('Data folder writable', writable, p.data);
  const secrets = new FileSecrets(p.secrets);
  const keys = PROVIDER_IDS.filter((id) => secrets.source(id)).map((id) => `${PROVIDERS[id].label} (${secrets.source(id)})`);
  add('API key', keys.length > 0, keys.join(', ') || 'not set; run "hopbot-server set-api-key" (Anthropic), "set-api-key openai" or "set-api-key openrouter"');
  let health = null;
  if (config) {
    try {
      const res = await fetch(`http://127.0.0.1:${config.port}/health`, { signal: AbortSignal.timeout(3000) });
      health = await res.json();
    } catch {
      // not running
    }
  }
  add('Server running', Boolean(health?.ok), health ? `version ${health.version} on port ${config.port}` : 'not reachable on 127.0.0.1');
  const relay = relaySettings(config);
  if (relay.enabled && health?.ok) {
    const state = health.relay ?? 'unknown';
    add('Phone relay', state === 'online', state === 'online' ? `connected to ${relay.url}` : `${state}; phones can't reach this server through ${relay.url} right now`);
  }
  if (screenEnabled(config)) {
    const missing = missingCommands();
    const browser = BROWSERS.find((b) => which(b));
    add('Screen for computer use', !missing.length, missing.length ? `missing ${missing.join(', ')}` : `ready${browser ? ` (browser: ${browser})` : ', no browser installed'}`);
  }
  return checks;
}

switch (command) {
  case 'init': {
    // New installs take the first free port; existing ones keep theirs.
    const port = flag('port') ? Number(flag('port')) : readConfig() ? undefined : await pickPort();
    const config = initConfig(undefined, { name: typeof flag('name') === 'string' ? flag('name') : undefined, port });
    if (flag('json')) console.log(JSON.stringify({ token: config.token, port: config.port, name: config.name, version: VERSION, instance: instanceId(config.token) }));
    else console.log(`Config ready at ${paths().config} (port ${config.port}).`);
    break;
  }
  case 'serve': {
    const server = await startServer({ port: flag('port') ? Number(flag('port')) : undefined, listen: typeof flag('listen') === 'string' ? flag('listen') : undefined });
    const stop = async () => {
      await server.close();
      process.exit(0);
    };
    process.on('SIGTERM', stop);
    process.on('SIGINT', stop);
    break;
  }
  case 'set-api-key': {
    const provider = rest[0] && !rest[0].startsWith('--') ? rest[0] : 'anthropic';
    if (!PROVIDERS[provider]) {
      console.error(`Unknown provider "${provider}". Use one of: ${PROVIDER_IDS.join(', ')}.`);
      process.exit(1);
    }
    const key = await readStdin();
    if (provider === 'anthropic' ? !key.startsWith('sk-ant-') : !key || /\s/.test(key)) {
      console.error(provider === 'anthropic' ? 'That does not look like an Anthropic API key (it should start with sk-ant-).' : `That does not look like an ${PROVIDERS[provider].label} API key.`);
      process.exit(1);
    }
    new FileSecrets(paths().secrets).set(key, provider);
    console.log(`${PROVIDERS[provider].label} API key saved.`);
    break;
  }
  case 'token': {
    const config = readConfig();
    if (!config) {
      console.error('No config yet; run "hopbot-server init".');
      process.exit(1);
    }
    console.log(config.token);
    break;
  }
  case 'pair': {
    const config = readConfig();
    if (!config) {
      console.error('No config yet; run "hopbot-server init".');
      process.exit(1);
    }
    // With --url, phones use that address. Otherwise the URL is this machine's own
    // (for the desktop app over an SSH tunnel), plus the relay when one is set up.
    const own = typeof flag('url') !== 'string';
    const url = own ? `http://127.0.0.1:${config.port}` : flag('url');
    const relay = own ? relayAddress(ensureRelayKey()) : null;
    const code = pairingCode({ url, token: config.token, name: config.name, relay });
    // In a terminal, also show it as a QR code for the phone app; scripts get just the code.
    if (process.stdout.isTTY) {
      const hints = ['Scan it with the HopBot phone app, or paste the code below into the desktop or phone app.'];
      if (relay) hints.push(`Phones connect through your relay (${relay.url}), encrypted end to end.`);
      else if (/^https?:\/\/(localhost|127\.|\[::1\])/.test(url)) hints.push('This address only works on this machine. For a phone, use Tailscale: "tailscale serve --bg ' + config.port + '", then "hopbot-server pair --url https://<this machine>.<tailnet>.ts.net" (see SELF-HOSTING.md).');
      hints.push("Keep it private: it holds this server's access token.");
      console.log(`${terminalQR(code)}\n\n${hints.join('\n')}\n`);
    }
    console.log(code);
    break;
  }
  case 'relay': {
    const [value, arg] = rest;
    if (value === 'status') {
      const config = readConfig();
      const settings = relaySettings(config);
      const address = relayAddress(config);
      let state = settings.enabled ? 'not running' : 'off';
      if (settings.enabled && config) {
        try {
          const res = await fetch(`http://127.0.0.1:${config.port}/health`, { signal: AbortSignal.timeout(3000) });
          state = (await res.json()).relay ?? 'unknown';
        } catch {
          // the server isn't running
        }
      }
      const status = { enabled: settings.enabled, url: settings.url, host: address?.host ?? null, state };
      if (flag('json')) console.log(JSON.stringify(status));
      else console.log(settings.enabled ? `Relay on: ${settings.url} (${state}).` : 'No relay: phones use Tailscale or another address (see SELF-HOSTING.md).');
      break;
    }
    if (value === 'on' || value === 'off') setRelay(undefined, { enabled: value === 'on' });
    else if (value === 'url' && arg === 'none') setRelay(undefined, { url: null });
    else if (value === 'url' && typeof arg === 'string') setRelay(undefined, { url: arg, enabled: true });
    else {
      console.error('Usage: hopbot-server relay url <wss://…>|none | on|off | status [--json]');
      process.exit(1);
    }
    const settings = relaySettings(readConfig());
    if (value === 'on' && !settings.url) console.log('Set your relay first: hopbot-server relay url wss://relay.example.com');
    else console.log(`${settings.enabled ? `Relay on: ${settings.url}` : 'Relay off'}. Restart the server for it to take effect.`);
    break;
  }
  case 'screen': {
    const value = rest[0];
    if (value === 'check') {
      // Starts a throwaway screen and stops it again: proves the display stack can run here.
      const home = paths().home;
      const stack = new DisplayStack({ home, id: 'check', log: () => {} });
      try {
        await stack.start();
        console.log(`Screen OK (${stack.width}x${stack.height}${stack.browser ? `, ${stack.browser.split('/').pop()}` : ', no browser'}).`);
      } catch (error) {
        console.error(`Screen failed: ${error.message}`);
        process.exitCode = 1;
      } finally {
        await stack.stop();
        for (const dir of ['run/screens/check', 'desktop/check', 'browsers/check']) fs.rmSync(`${home}/${dir}`, { recursive: true, force: true });
      }
      break;
    }
    if ((value === 'max' || value === 'idle') && Number.isInteger(Number(rest[1])) && Number(rest[1]) > 0) {
      setScreenOption(undefined, value === 'max' ? 'max' : 'idleMinutes', Number(rest[1]));
      console.log(value === 'max' ? `Up to ${rest[1]} agents' screens at once.` : `An agent's screen stops after ${rest[1]} idle minutes.`, 'Restart the server for it to take effect.');
      break;
    }
    if (value !== 'on' && value !== 'off') {
      console.error('Usage: hopbot-server screen on|off | check | max <n> | idle <minutes>');
      process.exit(1);
    }
    setScreenEnabled(undefined, value === 'on');
    console.log(`Screen ${value === 'on' ? 'on' : 'off'}. Restart the server for it to take effect.`);
    break;
  }
  case 'doctor': {
    const checks = await doctor();
    if (flag('json')) console.log(JSON.stringify(checks));
    else for (const c of checks) console.log(`${c.ok ? '✓' : '✗'} ${c.name}: ${c.detail}`);
    process.exit(checks.every((c) => c.ok) ? 0 : 1);
    break;
  }
  case 'version':
    console.log(VERSION);
    break;
  default:
    console.log('Usage: hopbot-server <init|serve|set-api-key|token|pair|relay|screen|doctor|version>');
    process.exit(command === 'help' ? 0 : 1);
}
