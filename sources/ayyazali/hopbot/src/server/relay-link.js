// hopbot-server's connection to a relay (src/relay/relay.js), so phones
// reach this server with nothing to set up. The server keeps one connection
// open to the relay and proves it holds its key; for each phone the relay
// announces, it opens a second connection, answers the phone's handshake and
// checks the access token inside the encrypted channel (src/server/e2e.js)
// before handing the phone to the same code that serves every other client.
import { EventEmitter } from 'node:events';
import WebSocket from 'ws';
import { acceptHandshake, signRelayChallenge } from './e2e.js';

const MAX_PAYLOAD = 64 * 1024 * 1024 + 1024; // the relay's limit: the server's own, plus room for the encryption
const HANDSHAKE_MS = 20_000;
const HEARTBEAT_MS = 30_000;
const MAX_PHONES = 32; // relayed connections at once
const REPLACED_RETRY_MS = 10 * 60_000; // after another server with this key took over

/**
 * A phone's encrypted connection, shaped like the `ws` WebSocket the server
 * already serves: send(text), close(), terminate(), ping(), readyState, and
 * 'message', 'close' and 'pong' events.
 */
class SecureChannel extends EventEmitter {
  OPEN = WebSocket.OPEN;

  constructor(ws, box) {
    super();
    this.ws = ws;
    this.box = box;
    ws.on('pong', () => this.emit('pong'));
    ws.on('close', () => this.emit('close'));
  }

  get readyState() {
    return this.ws.readyState;
  }

  /** A frame from the phone, already past the handshake and token check. */
  receive(data, isBinary) {
    let text;
    try {
      if (!isBinary) throw new Error('plain text after the handshake');
      text = this.box.open(data);
    } catch {
      this.ws.close(4400, 'bad frame');
      return;
    }
    this.emit('message', text);
  }

  send(text) {
    if (this.ws.readyState === WebSocket.OPEN) this.ws.send(this.box.seal(String(text)), { binary: true });
  }

  ping() {
    this.ws.ping();
  }

  close(code, reason) {
    this.ws.close(code, reason);
  }

  terminate() {
    this.ws.terminate();
  }
}

export class RelayLink extends EventEmitter {
  /**
   * @param {object} options
   * @param {string} options.url  the relay, e.g. wss://relay.example.com
   * @param {{ privateKey: import('node:crypto').KeyObject, hostId: string }} options.identity
   * @param {(token: unknown) => boolean} options.authorize  checks a phone's access token
   * @param {(channel: SecureChannel) => void} options.onClient  serves an authorized phone
   */
  constructor({ url, identity, authorize, onClient, log = () => {} }) {
    super();
    this.url = url.replace(/\/+$/, '');
    this.identity = identity;
    this.authorize = authorize;
    this.onClient = onClient;
    this.log = log;
    this.state = 'idle'; // idle | connecting | online | offline
    this.error = null;
    this.control = null;
    this.phones = new Set();
    this.retryMs = 1000;
    this.retryTimer = null;
    this.closed = false;
  }

  status() {
    return { url: this.url, host: this.identity.hostId, state: this.state, error: this.error };
  }

  #set(state, error = null) {
    if (this.state === state && this.error === error) return;
    const wasOnline = this.state === 'online';
    this.state = state;
    this.error = error;
    if (state === 'online') this.log(`relay: connected to ${this.url}; phones can reach this server`);
    else if (wasOnline) this.log(`relay: disconnected${error ? ` (${error})` : ''}; reconnecting`);
    this.emit('status', this.status());
  }

  start() {
    this.closed = false;
    this.#connect();
  }

  #connect() {
    this.#set('connecting', this.error);
    const ws = new WebSocket(`${this.url}/v1/host`, { handshakeTimeout: 15_000, maxPayload: 1024 * 1024 });
    this.control = ws;
    let alive = true;
    const heartbeat = setInterval(() => {
      if (!alive) return ws.terminate();
      alive = false;
      ws.ping();
    }, HEARTBEAT_MS);
    ws.on('pong', () => {
      alive = true;
    });
    ws.on('message', (data) => {
      let msg;
      try {
        msg = JSON.parse(data.toString());
      } catch {
        return;
      }
      if (msg?.type === 'challenge' && typeof msg.nonce === 'string') {
        ws.send(JSON.stringify({ type: 'auth', host: this.identity.hostId, signature: signRelayChallenge(this.identity, msg.nonce) }));
      } else if (msg?.type === 'ready') {
        this.retryMs = 1000;
        this.#set('online');
      } else if (msg?.type === 'incoming' && typeof msg.ticket === 'string') {
        this.#accept(msg.ticket);
      }
    });
    ws.on('error', (error) => {
      this.error = error.message;
    });
    ws.on('close', (code, reason) => {
      clearInterval(heartbeat);
      if (this.control === ws) this.control = null;
      if (this.closed) return;
      const why = code === 4401 ? 'the relay rejected this server’s key' : code === 4409 ? 'another copy of this server connected' : reason.toString() || this.error || `closed (${code})`;
      this.#set('offline', why);
      // Another server with the same key (a cloned machine, say) took the slot.
      // Coming straight back would push it out, and the two would take turns.
      if (code === 4409) {
        this.log('relay: another server with this key connected, so this one waits 10 minutes before trying again. Give each server its own key: remove "relayKey" from its config.json and restart it.');
        this.retryMs = REPLACED_RETRY_MS;
      }
      this.#retry();
    });
  }

  #retry() {
    if (this.closed || this.retryTimer) return;
    // Jitter, so servers don't all come back at once after a relay restart.
    const delay = this.retryMs * (0.75 + Math.random() / 2);
    this.retryMs = Math.min(this.retryMs * 2, Math.max(this.retryMs, 60_000));
    this.retryTimer = setTimeout(() => {
      this.retryTimer = null;
      this.#connect();
    }, delay);
  }

  /** Picks up a waiting phone: handshake, then the token, then it's a client like any other. */
  #accept(ticket) {
    if (this.phones.size >= MAX_PHONES) return;
    const ws = new WebSocket(`${this.url}/v1/accept?ticket=${encodeURIComponent(ticket)}`, { handshakeTimeout: 15_000, maxPayload: MAX_PAYLOAD });
    this.phones.add(ws);
    let box = null;
    let channel = null;
    let refused = false;
    const timer = setTimeout(() => ws.terminate(), HANDSHAKE_MS);
    ws.on('error', () => {}); // 'close' follows
    ws.on('close', () => {
      clearTimeout(timer);
      this.phones.delete(ws);
    });
    ws.on('message', (data, isBinary) => {
      if (channel) return channel.receive(data, isBinary);
      if (refused) return;
      try {
        if (!box) {
          if (isBinary) throw new Error('expected the hello');
          const { welcome, box: sessionBox } = acceptHandshake(this.identity, JSON.parse(data.toString()));
          box = sessionBox;
          ws.send(JSON.stringify(welcome));
          return;
        }
        if (!isBinary) throw new Error('expected an encrypted frame');
        const auth = JSON.parse(box.open(data));
        if (auth?.type !== 'auth' || !this.authorize(auth.token)) {
          // Slow down guessing, as for direct connections.
          refused = true;
          setTimeout(() => ws.close(4401, 'unauthorized'), 500);
          return;
        }
      } catch {
        ws.close(4400, 'bad handshake');
        return;
      }
      clearTimeout(timer);
      channel = new SecureChannel(ws, box);
      this.onClient(channel);
    });
  }

  close() {
    this.closed = true;
    clearTimeout(this.retryTimer);
    this.retryTimer = null;
    this.control?.terminate();
    for (const ws of this.phones) ws.terminate();
    this.state = 'idle';
  }
}
