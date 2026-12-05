// RemoteRuntime: the desktop app's view of a hopbot-server. It has the same
// call(method, params) / on('event') surface as HopBotRuntime, so the app treats
// a server and "This Mac" the same way. It reconnects on its own and reports its
// connection state as 'status' events.
import { EventEmitter } from 'node:events';
import WebSocket from 'ws';

const CALL_TIMEOUT_MS = 60_000;

export class RemoteRuntime extends EventEmitter {
  /**
   * @param {object} options
   * @param {() => Promise<{ url: string, token: string }>} options.endpoint
   *   resolves the server address each time a connection is made (for SSH
   *   tunnels this opens the tunnel first)
   * @param {() => void} [options.onDisconnect]  called when a connection drops
   */
  constructor({ endpoint, onDisconnect }) {
    super();
    this.endpoint = endpoint;
    this.onDisconnect = onDisconnect;
    this.pending = new Map();
    this.nextId = 1;
    this.state = 'idle';
    this.host = null;
    this.retryMs = 1000;
    this.closed = false;
  }

  #setState(state, error = null) {
    this.state = state;
    this.lastError = error;
    this.emit('status', { state, error, host: this.host });
  }

  /** Connects and resolves once the server says hello; keeps reconnecting after. */
  start() {
    this.closed = false;
    return this.#connect();
  }

  async #connect() {
    this.#setState('connecting');
    let endpoint;
    try {
      endpoint = await this.endpoint();
    } catch (error) {
      this.#setState('offline', String(error?.message ?? error));
      this.#scheduleReconnect();
      throw error;
    }
    const wsUrl = `${endpoint.url.replace(/^http/, 'ws').replace(/\/$/, '')}/rpc`;
    return new Promise((resolve, reject) => {
      const ws = new WebSocket(wsUrl, { headers: { authorization: `Bearer ${endpoint.token}` }, maxPayload: 64 * 1024 * 1024, handshakeTimeout: 15_000 });
      this.ws = ws;
      let settled = false;
      ws.on('message', (data) => {
        let msg;
        try {
          msg = JSON.parse(data.toString());
        } catch {
          return;
        }
        if (msg.type === 'hello') {
          this.host = msg.host;
          this.retryMs = 1000;
          this.#setState('online');
          if (!settled) {
            settled = true;
            resolve(msg);
          }
          // After a dropped connection, tell the app to reload state it may have missed.
          if (this.wasOnline) this.emit('event', { channel: 'runtime:reconnected', payload: {} });
          this.wasOnline = true;
        } else if (msg.type === 'event') {
          this.emit('event', { channel: msg.channel, payload: msg.payload });
        } else if (msg.type === 'result' || msg.type === 'error') {
          const waiter = this.pending.get(msg.id);
          if (!waiter) return;
          this.pending.delete(msg.id);
          clearTimeout(waiter.timer);
          if (msg.type === 'result') waiter.resolve(msg.result);
          else waiter.reject(new Error(msg.message));
        }
      });
      ws.on('unexpected-response', (_req, res) => {
        const error = res.statusCode === 401 ? 'The server rejected the access token.' : `The server answered ${res.statusCode}.`;
        ws.terminate();
        if (!settled) {
          settled = true;
          reject(new Error(error));
        }
        this.#setState('offline', error);
      });
      ws.on('error', (error) => {
        if (!settled) {
          settled = true;
          reject(error);
        }
      });
      ws.on('close', () => {
        for (const waiter of this.pending.values()) {
          clearTimeout(waiter.timer);
          waiter.reject(new Error('Lost the connection to the server.'));
        }
        this.pending.clear();
        this.onDisconnect?.();
        if (this.closed) {
          this.#setState('idle');
          return;
        }
        if (this.state !== 'offline') this.#setState('offline', this.lastError ?? 'Disconnected');
        this.#scheduleReconnect();
      });
    });
  }

  #scheduleReconnect() {
    if (this.closed || this.reconnectTimer) return;
    const delay = this.retryMs;
    this.retryMs = Math.min(this.retryMs * 2, 30_000);
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      this.#connect().catch(() => {});
    }, delay);
  }

  call(method, params = []) {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return Promise.reject(new Error('Not connected to the server.'));
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        reject(new Error(`The server didn't answer ${method} in time.`));
      }, CALL_TIMEOUT_MS);
      this.pending.set(id, { resolve, reject, timer });
      this.ws.send(JSON.stringify({ type: 'call', id, method, params }));
    });
  }

  dispose() {
    this.closed = true;
    clearTimeout(this.reconnectTimer);
    this.reconnectTimer = null;
    this.ws?.close();
  }
}
