// The HopBot relay: lets a phone reach a hopbot-server that only listens on
// localhost, with nothing to set up (no open ports, no Tailscale). Each server
// keeps one connection open here and proves which key it holds; a phone asks
// for that server by its key, the relay tells the server, the server opens a
// second connection, and the relay passes frames between the two untouched.
// Phone and server encrypt end to end (src/server/e2e.js), so the relay sees
// only which server a phone talks to, when, and how much.
//
// WebSocket routes:
//   /v1/host                 a server's standing connection
//                              relay -> server { type: 'challenge', nonce }
//                              server -> relay { type: 'auth', host, signature }
//                              relay -> server { type: 'ready' }
//                              relay -> server { type: 'incoming', ticket }   a phone is waiting
//   /v1/accept?ticket=T      the server's side of one phone's connection
//   /v1/connect/<host>       a phone (closed with 4404 when that server isn't here)
// GET /health answers { ok, app, protocol }.
//
// It keeps nothing on disk and no keys: a restart just makes servers reconnect.
import crypto from 'node:crypto';
import http from 'node:http';
import { WebSocketServer } from 'ws';
import { HOST_ID, verifyRelayChallenge } from '../server/e2e.js';

const MB = 1024 * 1024;
export const RELAY_PROTOCOL = 1; // the routes and messages above

export const RELAY_LIMITS = {
  maxPayload: 64 * MB + 1024, // hopbot-server's own limit (server.js), plus room for the encryption
  connectionsPerIp: 64,
  waitingPerHost: 16, // phones waiting for their server to pick up
  acceptMs: 15_000, // how long a phone waits for its server
  authMs: 10_000, // how long a server has to prove its key
  earlyBytes: 64 * 1024, // what a phone may send before its server picks up
  bufferedBytes: 8 * MB, // pause the sender while the other side is this far behind
  heartbeatMs: 30_000,
};

/** Close codes a phone or server sees. */
export const CLOSE = { unauthorized: 4401, offline: 4404, timeout: 4408, replaced: 4409, busy: 4429, noAnswer: 4504 };

function reject(socket, status, text) {
  socket.write(`HTTP/1.1 ${status} ${text}\r\nConnection: close\r\nContent-Length: 0\r\n\r\n`);
  socket.destroy();
}

/** Close codes worth passing through to the other side; anything else becomes "going away". */
const passable = (code) => code === 1000 || (code >= 4000 && code <= 4999);

/**
 * Starts the relay. Returns { port, url, close() }.
 * @param {object} [options]
 * @param {number} [options.port]       0 = any free port
 * @param {string} [options.listen]
 * @param {boolean} [options.trustProxy]  take the client's address from X-Forwarded-For (behind a TLS proxy)
 * @param {(direction: 'up'|'down', data: Buffer) => void} [options.tap]  sees every relayed frame (tests)
 */
export async function startRelay({ port = 8080, listen = '0.0.0.0', trustProxy = false, limits: overrides = {}, tap, log = console.log } = {}) {
  const limits = { ...RELAY_LIMITS, ...overrides };
  const hosts = new Map(); // host id -> the server's standing connection
  const waiting = new Map(); // ticket -> { host, phone, early, earlyBytes, timer, onEarly }
  const perIp = new Map();

  const server = http.createServer((req, res) => {
    if (req.method === 'GET' && req.url === '/health') {
      res.writeHead(200, { 'content-type': 'application/json' });
      res.end(JSON.stringify({ ok: true, app: 'hopbot-relay', protocol: RELAY_PROTOCOL }));
      return;
    }
    res.writeHead(404, { 'content-type': 'text/plain' });
    res.end('Not found');
  });
  const wss = new WebSocketServer({ noServer: true, maxPayload: limits.maxPayload });

  const clientIp = (req) => (trustProxy && String(req.headers['x-forwarded-for'] ?? '').split(',')[0].trim()) || req.socket.remoteAddress || '?';

  server.on('upgrade', (req, socket, head) => {
    // URLs hold tickets: never log them.
    const url = new URL(req.url, 'http://relay');
    const ip = clientIp(req);
    if ((perIp.get(ip) ?? 0) >= limits.connectionsPerIp) return reject(socket, 429, 'Too Many Requests');
    let route;
    if (url.pathname === '/v1/host') route = hostConnected;
    else if (url.pathname === '/v1/accept') {
      const ticket = url.searchParams.get('ticket') ?? '';
      if (!waiting.has(ticket)) return reject(socket, 404, 'Not Found');
      route = (ws) => serverAccepted(ws, ticket);
    } else {
      const match = /^\/v1\/connect\/([^/]+)$/.exec(url.pathname);
      if (!match || !HOST_ID.test(match[1])) return reject(socket, 404, 'Not Found');
      route = (ws) => phoneConnected(ws, match[1]);
    }
    wss.handleUpgrade(req, socket, head, (ws) => {
      perIp.set(ip, (perIp.get(ip) ?? 0) + 1);
      ws.isAlive = true;
      ws.on('pong', () => {
        ws.isAlive = true;
      });
      ws.on('error', () => {}); // a bad frame or a dropped socket; 'close' follows
      ws.on('close', () => {
        const n = (perIp.get(ip) ?? 1) - 1;
        if (n > 0) perIp.set(ip, n);
        else perIp.delete(ip);
      });
      route(ws);
    });
  });

  function hostConnected(ws) {
    const nonce = crypto.randomBytes(32).toString('base64url');
    const timer = setTimeout(() => ws.close(CLOSE.timeout, 'auth timeout'), limits.authMs);
    ws.send(JSON.stringify({ type: 'challenge', nonce }));
    ws.once('message', (data, isBinary) => {
      clearTimeout(timer);
      let msg = null;
      try {
        msg = isBinary ? null : JSON.parse(data.toString());
      } catch {
        // rejected below
      }
      if (msg?.type !== 'auth' || !HOST_ID.test(msg.host ?? '') || !verifyRelayChallenge(msg.host, nonce, msg.signature)) {
        ws.close(CLOSE.unauthorized, 'unauthorized');
        return;
      }
      const host = msg.host;
      const previous = hosts.get(host);
      hosts.set(host, ws);
      // The same server reconnecting (its old connection may not have noticed the drop yet).
      if (previous && previous !== ws) previous.close(CLOSE.replaced, 'replaced');
      ws.on('close', () => {
        if (hosts.get(host) === ws) hosts.delete(host);
      });
      ws.send(JSON.stringify({ type: 'ready' }));
    });
  }

  function phoneConnected(ws, host) {
    const server = hosts.get(host);
    if (!server) return ws.close(CLOSE.offline, 'server offline');
    if ([...waiting.values()].filter((w) => w.host === host).length >= limits.waitingPerHost) return ws.close(CLOSE.busy, 'busy');
    const ticket = crypto.randomBytes(32).toString('base64url');
    const entry = { host, phone: ws, early: [], earlyBytes: 0, timer: null, onEarly: null };
    entry.timer = setTimeout(() => {
      waiting.delete(ticket);
      ws.close(CLOSE.noAnswer, 'server did not answer');
    }, limits.acceptMs);
    // The phone's hello arrives before its server picks up: hold on to it.
    entry.onEarly = (data, isBinary) => {
      entry.earlyBytes += data.length;
      if (entry.earlyBytes > limits.earlyBytes) ws.close(1009, 'too much too soon');
      else entry.early.push([data, isBinary]);
    };
    ws.on('message', entry.onEarly);
    ws.on('close', () => {
      if (waiting.get(ticket) !== entry) return;
      clearTimeout(entry.timer);
      waiting.delete(ticket);
    });
    waiting.set(ticket, entry);
    server.send(JSON.stringify({ type: 'incoming', ticket }));
  }

  function serverAccepted(ws, ticket) {
    const entry = waiting.get(ticket);
    if (!entry) return ws.close(CLOSE.offline, 'gone');
    waiting.delete(ticket);
    clearTimeout(entry.timer);
    const phone = entry.phone;
    if (phone.readyState !== phone.OPEN) return ws.close(1001, 'phone left');
    phone.off('message', entry.onEarly);
    pipe(phone, ws, 'up');
    pipe(ws, phone, 'down');
    for (const [data, isBinary] of entry.early) {
      tap?.('up', data);
      ws.send(data, { binary: isBinary });
    }
  }

  function pipe(from, to, direction) {
    const resumeWhenDrained = () => {
      if (to.readyState !== to.OPEN) return;
      if (to.bufferedAmount <= limits.bufferedBytes / 2) from.resume();
      else setTimeout(resumeWhenDrained, 25);
    };
    from.on('message', (data, isBinary) => {
      if (to.readyState !== to.OPEN) return;
      tap?.(direction, data);
      to.send(data, { binary: isBinary });
      // A fast sender and a slow receiver: stop reading until the receiver catches up.
      if (to.bufferedAmount > limits.bufferedBytes && !from.isPaused) {
        from.pause();
        resumeWhenDrained();
      }
    });
    from.on('close', (code, reason) => {
      if (to.readyState === to.OPEN || to.readyState === to.CONNECTING) to.close(passable(code) ? code : 1001, passable(code) ? reason.toString().slice(0, 120) : 'other side left');
    });
  }

  const heartbeat = setInterval(() => {
    for (const ws of wss.clients) {
      if (!ws.isAlive) {
        ws.terminate();
        continue;
      }
      ws.isAlive = false;
      ws.ping();
    }
  }, limits.heartbeatMs);

  await new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(port, listen, resolve);
  });
  const actualPort = server.address().port;
  log(`hopbot-relay listening on ${listen}:${actualPort}`);

  return {
    port: actualPort,
    url: `ws://${listen === '0.0.0.0' ? '127.0.0.1' : listen}:${actualPort}`,
    /** How many servers are connected (for tests and the log). */
    get hosts() {
      return hosts.size;
    },
    close: async () => {
      clearInterval(heartbeat);
      for (const entry of waiting.values()) clearTimeout(entry.timer);
      for (const ws of wss.clients) ws.terminate();
      await new Promise((resolve) => server.close(resolve));
    },
  };
}
