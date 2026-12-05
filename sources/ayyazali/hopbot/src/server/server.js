// hopbot-server: runs a HopBotRuntime on a machine that stays on (a VPS, a home
// server) and serves it to the HopBot desktop app over a WebSocket.
//
// Protocol (JSON text frames on /rpc):
//   server -> client  { type: 'hello', host, version }
//   client -> server  { type: 'call', id, method, params: [...] }
//   server -> client  { type: 'result', id, result } | { type: 'error', id, message }
//   server -> client  { type: 'event', channel, payload }
// Clients authenticate with "Authorization: Bearer <token>" on the upgrade request.
// GET /health answers without auth and reveals only the version, a fingerprint
// of the token (to tell servers apart) and whether the relay is connected.
// GET /screen (WebSocket) streams the server's screen to a viewer that presents a
// ticket from the screen.ticket method; see screen.js. screen.* methods are
// answered here rather than by the runtime, because they belong to a connection.
// Phones can also arrive through a relay (relay-link.js): end-to-end
// encrypted, token checked inside, then served exactly like a direct client.
// relay.status tells the apps where phones find this server there.
import crypto from 'node:crypto';
import http from 'node:http';
import os from 'node:os';
import { WebSocketServer } from 'ws';
import { HopBotRuntime, VERSION } from '../core/runtime.js';
import { ShellPool } from '../core/shell-pool.js';
import { FileSecrets, readWorkspace } from '../core/store.js';
import { ensureRelayKey, instanceId, paths, relaySettings } from './config.js';
import { relayIdentity } from './e2e.js';
import { RelayLink } from './relay-link.js';
import { missingCommands, screenEnabled } from './display.js';
import { ScreenManager } from './screens.js';
import { ScreenService } from './screen.js';

const MAX_PAYLOAD = 64 * 1024 * 1024;

export function tokenMatches(expected, header) {
  const match = /^Bearer (.+)$/.exec(header ?? '');
  return Boolean(match) && tokenEquals(expected, match[1]);
}

export function tokenEquals(expected, token) {
  if (typeof token !== 'string') return false;
  const a = Buffer.from(token);
  const b = Buffer.from(expected);
  return a.length === b.length && crypto.timingSafeEqual(a, b);
}

/**
 * POST /routines/<id>/run with "Authorization: Bearer <routine webhook key>"
 * starts that routine. An optional body (text or JSON, up to 16 KB) is passed to
 * the agent as data. Answers 202 when the routine started.
 */
function handleWebhook(runtime, routineId, req, res) {
  const chunks = [];
  let size = 0;
  let tooBig = false;
  req.on('data', (chunk) => {
    size += chunk.length;
    if (size > 16 * 1024) tooBig = true;
    else chunks.push(chunk);
  });
  req.on('end', () => {
    const reply = (status, body) => {
      res.writeHead(status, { 'content-type': 'application/json' });
      res.end(JSON.stringify(body));
    };
    if (tooBig) return reply(413, { error: 'payload too large' });
    const { status, body } = runtime.triggerWebhook(routineId, req.headers.authorization, Buffer.concat(chunks).toString('utf8'));
    // Slow down key guessing, as for the RPC token.
    if (status === 401) setTimeout(() => reply(status, body), 500);
    else reply(status, body);
  });
}

/**
 * Starts the server. Returns { url, close, runtime, port }.
 * @param {object} [options]
 * @param {string} [options.home]  HOPBOT_HOME (defaults to ~/.hopbot-server)
 * @param {number} [options.port]  overrides the configured port (0 = any free port)
 * @param {string} [options.listen]  address to listen on (default 127.0.0.1)
 * @param {object} [options.runtimeOptions]  extra HopBotRuntime options (tests)
 */
/**
 * The agents' screens when the screen is enabled and its programs are installed;
 * null otherwise. Nothing starts yet: each agent's screen starts when it's needed.
 */
function screenManager(home, config, log, workspace, hooks) {
  if (!screenEnabled(config)) return null;
  const missing = missingCommands();
  if (missing.length) {
    log(`screen: not available: missing programs: ${missing.join(', ')}. Run the screen setup again from HopBot.`);
    return null;
  }
  const options = { home, workspace, log, ...hooks };
  if (Number.isInteger(config.screen?.max) && config.screen.max > 0) options.max = config.screen.max;
  if (Number(config.screen?.idleMinutes) > 0) options.idleMinutes = Number(config.screen.idleMinutes);
  return new ScreenManager(options);
}

export async function startServer({ home, port, listen, relay: relayOverride, runtimeOptions = {}, screen, log = console.log } = {}) {
  const p = paths(home);
  const config = ensureRelayKey(home);
  if (!config) throw new Error(`No config at ${p.config}. Run "hopbot-server init" first.`);

  let runtime = null;
  let screenService = null;
  // Each agent's own screen: the real ones, or (in tests) { screens, ...ScreenService options }.
  const hooks = {
    // The main agent inherits the browser profile from when all agents shared one screen.
    primaryAgentId: () => runtime?.store.primaryAgentId ?? null,
    // Don't stop a screen the user is controlling or whose agent is mid-turn.
    busy: (agentId) => Boolean(screenService?.inControl(agentId)) || [...(runtime?.runs.values() ?? [])].some((run) => run.agentId === agentId),
  };
  const screens = screen ? screen.screens : screenManager(p.home, config, log, readWorkspace(p.data), hooks);
  const agentName = (id) => {
    try {
      return runtime?.store.agents.get(id)?.name ?? 'Another agent';
    } catch {
      return 'Another agent';
    }
  };
  screenService = new ScreenService({ screens, agentName, log, ...(screen ?? {}) });

  runtime = new HopBotRuntime({
    dataDir: p.data,
    secrets: new FileSecrets(p.secrets),
    shell: new ShellPool(),
    computer: screens ? screenService.computer() : null,
    host: { kind: 'server', name: config.name || os.hostname(), label: `a ${os.platform() === 'linux' ? 'Linux' : os.platform()} server named "${config.name || os.hostname()}"` },
    ...runtimeOptions,
  });

  const clients = new Set();
  const broadcast = (channel, payload) => {
    const frame = JSON.stringify({ type: 'event', channel, payload });
    for (const ws of clients) if (ws.readyState === ws.OPEN) ws.send(frame);
  };
  runtime.on('event', ({ channel, payload }) => broadcast(channel, payload));
  screenService.on('state', (state) => broadcast('screen:state', state));

  const server = http.createServer((req, res) => {
    if (req.method === 'GET' && req.url === '/health') {
      res.writeHead(200, { 'content-type': 'application/json' });
      res.end(JSON.stringify({ ok: true, app: 'hopbot-server', version: VERSION, instance: instanceId(config.token), relay: relayLink?.state ?? 'off' }));
      return;
    }
    const webhook = /^\/routines\/([0-9a-f-]{36})\/run$/.exec(req.url ?? '');
    if (req.method === 'POST' && webhook) {
      handleWebhook(runtime, webhook[1], req, res);
      return;
    }
    res.writeHead(404, { 'content-type': 'text/plain' });
    res.end('Not found');
  });

  const wss = new WebSocketServer({ noServer: true, maxPayload: MAX_PAYLOAD });
  server.on('upgrade', (req, socket, head) => {
    const url = new URL(req.url, 'http://localhost');
    // The query string holds a ticket: never log req.url.
    if (url.pathname === '/screen' && screenService.handleUpgrade(req, socket, head, url)) return;
    if (url.pathname !== '/rpc' || !tokenMatches(config.token, req.headers.authorization)) {
      // Slow down guessing; don't say which part was wrong.
      setTimeout(() => {
        socket.write('HTTP/1.1 401 Unauthorized\r\nConnection: close\r\n\r\n');
        socket.destroy();
      }, 500);
      return;
    }
    wss.handleUpgrade(req, socket, head, (ws) => wss.emit('connection', ws, req));
  });

  // Phones through the relay, when it's on (startServer's `relay` option overrides the settings, for tests).
  const relaySetup = relayOverride ?? relaySettings(config);
  let relayLink = null;

  // Every client: a direct WebSocket, or a phone's encrypted channel through the relay.
  const serveClient = (ws) => {
    clients.add(ws);
    ws.owner = crypto.randomUUID(); // who holds the desktop lease
    ws.isAlive = true;
    ws.on('pong', () => {
      ws.isAlive = true;
    });
    ws.send(JSON.stringify({ type: 'hello', host: runtime.host, version: VERSION }));
    ws.on('message', async (data) => {
      let msg;
      try {
        msg = JSON.parse(data.toString());
      } catch {
        return;
      }
      if (msg?.type !== 'call' || typeof msg.method !== 'string') return;
      try {
        const params = Array.isArray(msg.params) ? msg.params : [];
        const result =
          msg.method === 'relay.status' ? relayStatus()
          : msg.method.startsWith('screen.') ? await screenService.call(msg.method, params, ws.owner)
          : await runtime.call(msg.method, params);
        ws.send(JSON.stringify({ type: 'result', id: msg.id, result: result ?? null }));
      } catch (error) {
        ws.send(JSON.stringify({ type: 'error', id: msg.id, message: String(error?.message ?? error) }));
      }
    });
    ws.on('close', () => {
      clients.delete(ws);
      screenService.disconnected(ws.owner);
    });
  };
  wss.on('connection', serveClient);

  /** Where phones find this server at the relay, and whether it's connected there. */
  function relayStatus() {
    if (!relaySetup.enabled) return { enabled: false, url: relaySetup.url, host: null, state: 'off', error: null };
    return { enabled: true, ...relayLink.status() };
  }

  const heartbeat = setInterval(() => {
    for (const ws of clients) {
      if (!ws.isAlive) {
        ws.terminate();
        continue;
      }
      ws.isAlive = false;
      ws.ping();
    }
  }, 30_000);

  const host = listen ?? config.listen ?? '127.0.0.1';
  try {
    await new Promise((resolve, reject) => {
      server.once('error', reject);
      server.listen(port ?? config.port, host, resolve);
    });
  } catch (error) {
    // Don't leave the screen's processes behind (e.g. the port is taken).
    clearInterval(heartbeat);
    screenService.dispose();
    runtime.dispose();
    await screens?.dispose?.();
    throw error;
  }
  const actualPort = server.address().port;
  log(`hopbot-server ${VERSION} listening on http://${host}:${actualPort} (data: ${p.data})`);
  if (relaySetup.enabled) {
    relayLink = new RelayLink({ url: relaySetup.url, identity: relayIdentity(config.relayKey), authorize: (token) => tokenEquals(config.token, token), onClient: serveClient, log });
    relayLink.start();
  }
  if (host !== '127.0.0.1' && host !== '::1' && host !== 'localhost') {
    log('Warning: listening beyond localhost. Traffic is not encrypted; put it behind an SSH tunnel, Tailscale or a TLS proxy.');
  }

  return {
    runtime,
    screen: screenService,
    relay: relayLink,
    port: actualPort,
    url: `http://${host}:${actualPort}`,
    close: async () => {
      // Stop listening first, so nothing (e.g. an installer's health check) talks
      // to a server that is shutting down while the screen takes its time to stop.
      const closed = new Promise((resolve) => server.close(resolve));
      clearInterval(heartbeat);
      relayLink?.close();
      for (const ws of clients) ws.terminate();
      screenService.dispose();
      runtime.dispose();
      await screens?.dispose?.();
      await closed;
    },
  };
}
