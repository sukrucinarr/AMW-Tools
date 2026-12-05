// Catches OAuth redirects for connected apps. The runtime that started a sign-in
// (on This Mac or on a server) registered http://127.0.0.1:47621/callback as its
// redirect address; the browser comes back here on the user's Mac, and the code
// is handed to that runtime to finish signing in. The listener only runs while a
// sign-in is waiting, accepts only states it was told about, and serves nothing else.
import http from 'node:http';
import { OAUTH_PORT } from '../core/connectors/index.js';

const WAIT_MS = 10 * 60 * 1000;

const page = (title, message) =>
  `<!doctype html><meta charset="utf-8"><title>${title}</title><style>body{font:15px -apple-system,sans-serif;background:#0f1115;color:#e6e8ec;display:grid;place-items:center;height:100vh;margin:0}main{text-align:center}h1{font-size:20px}</style><main><h1>${title}</h1><p>${message}</p></main>`;

export class OAuthLoopback {
  /** @param {(url: string) => Promise<void>} openExternal */
  constructor(openExternal) {
    this.openExternal = openExternal;
    this.pending = new Map(); // state -> { runtime, resolve, reject, timer }
    this.server = null;
  }

  async #listen() {
    if (this.server) return;
    const server = http.createServer((req, res) => this.#handle(req, res));
    await new Promise((resolve, reject) => {
      server.once('error', reject);
      server.listen(OAUTH_PORT, '127.0.0.1', resolve);
    }).catch((error) => {
      throw new Error(error.code === 'EADDRINUSE' ? `Port ${OAUTH_PORT} is in use, so the sign-in can't come back to HopBot. Close the app using it and try again.` : error.message);
    });
    this.server = server;
  }

  #closeIfIdle() {
    if (this.pending.size || !this.server) return;
    this.server.close();
    this.server = null;
  }

  async #handle(req, res) {
    const url = new URL(req.url, `http://127.0.0.1:${OAUTH_PORT}`);
    const state = url.searchParams.get('state');
    const waiting = url.pathname === '/callback' && state ? this.pending.get(state) : null;
    const reply = (status, title, message) => {
      res.writeHead(status, { 'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store', 'content-security-policy': "default-src 'none'; style-src 'unsafe-inline'" });
      res.end(page(title, message));
    };
    if (!waiting) return reply(404, 'Nothing to do here', 'This sign-in link has expired. Start again from HopBot.');
    this.pending.delete(state);
    clearTimeout(waiting.timer);
    const error = url.searchParams.get('error');
    const code = url.searchParams.get('code');
    if (error || !code) {
      reply(400, 'Not connected', 'The app didn’t grant access. You can close this tab and try again from HopBot.');
      waiting.reject(new Error(url.searchParams.get('error_description') || error || 'The app didn’t grant access.'));
    } else {
      try {
        const result = await waiting.runtime.call('connectors.finishAuth', [state, code]);
        reply(200, 'Connected', 'You can close this tab and go back to HopBot.');
        waiting.resolve(result);
      } catch (failure) {
        reply(500, 'Not connected', 'Something went wrong finishing the sign-in. Go back to HopBot for details.');
        waiting.reject(failure);
      }
    }
    this.#closeIfIdle();
  }

  /** Opens `authUrl` in the browser and resolves with the runtime's result once the redirect comes back. */
  async authorize(authUrl, runtime) {
    const url = new URL(authUrl);
    if (url.protocol !== 'https:' && !(url.protocol === 'http:' && ['127.0.0.1', 'localhost'].includes(url.hostname))) throw new Error('The sign-in address must use https.');
    const state = url.searchParams.get('state');
    if (!state) throw new Error('The sign-in address has no state.');
    await this.#listen();
    const result = new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(state);
        this.#closeIfIdle();
        reject(new Error('The sign-in timed out. Try connecting again.'));
      }, WAIT_MS);
      this.pending.set(state, { runtime, resolve, reject, timer });
    });
    await this.openExternal(url.toString());
    return result;
  }

  dispose() {
    for (const { timer, reject } of this.pending.values()) {
      clearTimeout(timer);
      reject(new Error('HopBot is closing.'));
    }
    this.pending.clear();
    this.server?.close();
    this.server = null;
  }
}
