// Where hopbot-server keeps its files. Everything lives under HOPBOT_HOME
// (default ~/.hopbot-server), so an install never needs root:
//   config.json   { token, port, listen, name, screen: { enabled }, relayKey, relay: { enabled, url } }   (0600)
//   run/          the screen's X cookie and VNC sockets (0700; see display.js)
//   browser/      the screen's Chromium profile
//   data/         agents, threads, settings, secrets.json (0600)
import crypto from 'node:crypto';
import fs from 'node:fs';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import { newRelayKey, relayIdentity } from './e2e.js';

export const DEFAULT_PORT = 7766;

export function paths(home = process.env.HOPBOT_HOME || path.join(os.homedir(), '.hopbot-server')) {
  return {
    home,
    config: path.join(home, 'config.json'),
    data: path.join(home, 'data'),
    secrets: path.join(home, 'data', 'secrets.json'),
    log: path.join(home, 'server.log'),
  };
}

export function readConfig(home) {
  try {
    return JSON.parse(fs.readFileSync(paths(home).config, 'utf8'));
  } catch {
    return null;
  }
}

/** A short, non-secret fingerprint of the token, so installers can tell servers apart. */
export function instanceId(token) {
  return crypto.createHash('sha256').update(`hopbot-instance:${token}`).digest('hex').slice(0, 16);
}

function portFree(port) {
  return new Promise((resolve) => {
    const probe = net.createServer();
    probe.once('error', () => resolve(false));
    probe.listen(port, '127.0.0.1', () => probe.close(() => resolve(true)));
  });
}

/** The first free port from DEFAULT_PORT up, for a new install (another user may run HopBot too). */
export async function pickPort(start = DEFAULT_PORT, tries = 50) {
  for (let port = start; port < start + tries; port++) if (await portFree(port)) return port;
  throw new Error(`No free port between ${start} and ${start + tries - 1}.`);
}

/** Creates config.json with a fresh token if it doesn't exist; returns the config. */
export function initConfig(home, { name, port } = {}) {
  const p = paths(home);
  fs.mkdirSync(p.data, { recursive: true, mode: 0o700 });
  const existing = readConfig(home);
  const config = {
    token: existing?.token ?? crypto.randomBytes(32).toString('base64url'),
    port: port ?? existing?.port ?? DEFAULT_PORT,
    listen: existing?.listen ?? '127.0.0.1',
    name: name ?? existing?.name ?? os.hostname(),
    relayKey: existing?.relayKey ?? newRelayKey(),
    ...(existing?.screen ? { screen: existing.screen } : {}),
    ...(existing?.relay ? { relay: existing.relay } : {}),
  };
  writeConfig(home, config);
  return config;
}

function writeConfig(home, config) {
  const p = paths(home);
  fs.writeFileSync(p.config, JSON.stringify(config, null, 2), { mode: 0o600 });
  fs.chmodSync(p.config, 0o600);
}

/** Adds the relay key to a config made before the relay existed; returns the config. */
export function ensureRelayKey(home) {
  const config = readConfig(home);
  if (!config || config.relayKey) return config;
  config.relayKey = newRelayKey();
  writeConfig(home, config);
  return config;
}

/**
 * Whether this server connects to a relay (src/relay/relay.js), and which. There
 * is no relay by default: phones use Tailscale or another address. Someone who
 * runs a relay sets its URL (config.json relay.url, or HOPBOT_RELAY_URL);
 * HOPBOT_RELAY=0 or relay.enabled: false turns it off again.
 */
export function relaySettings(config, env = process.env) {
  const url = (env.HOPBOT_RELAY_URL || config?.relay?.url || '').replace(/\/+$/, '') || null;
  const enabled = Boolean(url) && env.HOPBOT_RELAY !== '0' && (env.HOPBOT_RELAY === '1' || config?.relay?.enabled !== false);
  return { enabled, url };
}

/** Where phones find this server at the relay ({ url, host }), or null with the relay off. */
export function relayAddress(config, env = process.env) {
  const settings = relaySettings(config, env);
  if (!settings.enabled || !config?.relayKey) return null;
  return { url: settings.url, host: relayIdentity(config.relayKey).hostId };
}

/** Changes the relay settings ({ enabled }, { url }, or { url: null } for no relay). */
export function setRelay(home, patch) {
  const config = readConfig(home);
  if (!config) throw new Error('No config yet; run "hopbot-server init".');
  if (patch.url !== undefined && patch.url !== null && !/^wss?:\/\/[^\s/]+(:\d+)?\/?$/.test(patch.url)) throw new Error('The relay address looks like wss://relay.example.com');
  const relay = { ...(config.relay ?? {}), ...patch };
  if (relay.url === null) delete relay.url;
  config.relay = relay;
  writeConfig(home, config);
  return config;
}

/** Turns the screen for computer use on or off (takes effect when the server restarts). */
export function setScreenEnabled(home, enabled) {
  const config = readConfig(home);
  if (!config) throw new Error('No config yet; run "hopbot-server init".');
  config.screen = { ...(config.screen ?? {}), enabled: Boolean(enabled) };
  writeConfig(home, config);
  return config;
}

/** Sets how many agents' screens may run at once, or how many idle minutes stop one. */
export function setScreenOption(home, key, value) {
  const config = readConfig(home);
  if (!config) throw new Error('No config yet; run "hopbot-server init".');
  config.screen = { ...(config.screen ?? {}), [key]: value };
  writeConfig(home, config);
  return config;
}

/**
 * A pairing code packs how to reach a server and its token into one string for
 * the desktop and phone apps: a URL, and/or the relay and the server's id there
 * (relay: { url, host }), which phones use first. It is a secret: anyone with it
 * can use the server.
 */
export function pairingCode({ url, token, name, relay }) {
  return `hopbot1.${Buffer.from(JSON.stringify({ ...(url ? { url } : {}), token, name, ...(relay ? { relay: { url: relay.url, host: relay.host } } : {}) })).toString('base64url')}`;
}

export function parsePairingCode(code) {
  const match = /^hopbot1\.([A-Za-z0-9_-]+)$/.exec(String(code ?? '').trim());
  if (!match) throw new Error("That isn't a HopBot pairing code.");
  const data = JSON.parse(Buffer.from(match[1], 'base64url').toString('utf8'));
  if (typeof data.token !== 'string' || (typeof data.url !== 'string' && typeof data.relay?.host !== 'string')) throw new Error('The pairing code is incomplete.');
  return data;
}
