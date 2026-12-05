// The computers HopBot's agents can live on: "This Mac" (an in-process runtime)
// and any number of hopbot-servers reached over SSH or a direct URL. One is
// active at a time; the window shows that computer's agents.
//
// computers.json holds connection details only. Private keys and access tokens
// are encrypted with the injected secret store (Electron safeStorage).
import crypto from 'node:crypto';
import { EventEmitter } from 'node:events';
import fs from 'node:fs';
import path from 'node:path';
import { PROVIDER_IDS } from '../core/providers/index.js';
import { RemoteRuntime } from '../core/remote-client.js';
import { writeJsonAtomic } from '../core/store.js';
import { install, serverLogs, uninstall } from '../connect/installer.js';
import { enableServe, installTailscale, startTailscaleLogin, tailscaleInfo } from '../connect/phone.js';
import { checkPrivateKey, connect, generateKeyPair, probeFingerprint } from '../connect/ssh.js';
import { instanceId, pairingCode, parsePairingCode } from '../server/config.js';
import { svgQR } from '../server/qr.js';

const NAME_MAX = 40;

function cleanName(name, fallback) {
  const text = String(name ?? '').replace(/\s+/g, ' ').trim().slice(0, NAME_MAX);
  return text || fallback;
}

function validHost(host) {
  const h = String(host ?? '').trim();
  if (!/^[A-Za-z0-9.\-:[\]]+$/.test(h)) throw new Error('Enter a host name or IP address.');
  return h;
}

function validPort(port) {
  const p = Number(port ?? 22);
  if (!Number.isInteger(p) || p < 1 || p > 65535) throw new Error('The port must be a number from 1 to 65535.');
  return p;
}

const isLoopback = (host) => /^(localhost|127\.\d+\.\d+\.\d+|\[::1\]|::1)$/i.test(host);

/** A phone's address for a server: http(s)://host[:port], no path. "box.ts.net" means https://box.ts.net. */
export function phoneUrl(url) {
  let text = String(url ?? '').trim().replace(/\/+$/, '');
  if (text && !/^[a-z][a-z0-9+.-]*:\/\//i.test(text)) text = `https://${text}`;
  let parsed;
  try {
    parsed = new URL(text);
  } catch {
    throw new Error('Enter the address, e.g. https://my-server.tail1234.ts.net');
  }
  if (!/^https?:$/.test(parsed.protocol) || parsed.pathname !== '/' || parsed.search || parsed.hash || parsed.username || parsed.password) {
    throw new Error('Enter just the address, like https://my-server.tail1234.ts.net or http://192.168.1.20:7766');
  }
  if (isLoopback(parsed.hostname)) throw new Error(`A phone can’t reach ${parsed.hostname}: that address only works on the computer itself. Use its Tailscale name or network address.`);
  return parsed.origin;
}

function validUser(user) {
  const u = String(user ?? '').trim();
  if (!/^[a-z_][a-z0-9_.-]*\$?$/i.test(u)) throw new Error('Enter the SSH user name, e.g. root or ubuntu.');
  return u;
}

export class Computers extends EventEmitter {
  /**
   * @param {object} deps
   * @param {string} deps.dir         userData folder
   * @param {{ get(id): object|null, set(id, value: object|null): void }} deps.secrets
   * @param {string} deps.appRoot     to build the server bundle
   * @param {import('../core/runtime.js').HopBotRuntime} deps.local
   */
  constructor({ dir, secrets, appRoot, local }) {
    super();
    this.file = path.join(dir, 'computers.json');
    this.secrets = secrets;
    this.appRoot = appRoot;
    this.local = local;
    this.pendingKeys = new Map(); // keyRef -> { privateKey, publicKey }, for the wizard
    this.phoneRelays = new Map(); // computer id -> its relay.status, from the last Pair phone
    this.data = this.#load();
    this.remote = null; // { id, runtime, conn, tunnel }
  }

  #load() {
    try {
      const data = JSON.parse(fs.readFileSync(this.file, 'utf8'));
      return { active: data.active ?? 'local', computers: Array.isArray(data.computers) ? data.computers : [] };
    } catch {
      return { active: 'local', computers: [] };
    }
  }

  #save() {
    writeJsonAtomic(this.file, this.data);
  }

  #get(id) {
    const computer = this.data.computers.find((c) => c.id === id);
    if (!computer) throw new Error('No such computer.');
    return computer;
  }

  list() {
    return {
      active: this.data.active,
      status: this.data.active === 'local' ? { state: 'online' } : { state: this.remote?.runtime.state ?? 'connecting', error: this.remote?.runtime.lastError ?? null },
      computers: [
        { id: 'local', name: process.platform === 'darwin' ? 'This Mac' : 'This PC', kind: 'local' },
        ...this.data.computers.map(({ id, name, kind, host, port, username, url, version, service, fingerprint }) => ({ id, name, kind, host, port, username, url, version, service, fingerprint })),
      ],
    };
  }

  /**
   * Where the active server's /screen WebSocket is reached from this Mac
   * (ws://127.0.0.1:<tunnel port>, or the direct URL), or null.
   */
  screenOrigin() {
    if (this.data.active === 'local' || !this.remote) return null;
    const computer = this.data.computers.find((c) => c.id === this.remote.id);
    if (computer?.kind === 'direct') return new URL(computer.url).origin.replace(/^http/, 'ws');
    return this.remote.tunnel ? `ws://127.0.0.1:${this.remote.tunnel.port}` : null;
  }

  /** The runtime the window talks to. */
  get runtime() {
    return this.data.active === 'local' ? this.local : this.remote?.runtime;
  }

  // --- connecting ---------------------------------------------------------------

  async #sshConnection(computer) {
    const secret = this.secrets.get(computer.id);
    if (!secret?.privateKey) throw new Error('The login key for this computer is missing. Remove it and add it again.');
    return connect({ host: computer.host, port: computer.port, username: computer.username, privateKey: secret.privateKey, fingerprint: computer.fingerprint });
  }

  #closeRemote() {
    if (!this.remote) return;
    this.remote.runtime.removeAllListeners();
    this.remote.runtime.dispose();
    this.remote.tunnel?.close();
    this.remote.conn?.end();
    this.remote = null;
  }

  #openRemote(computer) {
    const state = { id: computer.id, conn: null, tunnel: null, runtime: null };
    const endpoint = async () => {
      const secret = this.secrets.get(computer.id);
      if (computer.kind === 'direct') return { url: computer.url, token: secret?.token };
      // (Re)open the SSH connection and tunnel when needed.
      if (!state.conn || state.conn.closed) {
        state.tunnel?.close();
        state.conn = await this.#sshConnection(computer);
        state.tunnel = await state.conn.forward(computer.remotePort);
      }
      return { url: `http://127.0.0.1:${state.tunnel.port}`, token: secret?.token };
    };
    state.runtime = new RemoteRuntime({
      endpoint,
      onDisconnect: () => {
        // If SSH itself dropped, the next endpoint() call reconnects it.
      },
    });
    state.runtime.on('event', (event) => {
      if (event.channel !== 'runtime:reconnected') this.emit('event', { ...event, computerId: computer.id });
    });
    state.runtime.on('status', (status) => {
      this.emit('status', { id: computer.id, ...status });
      // Each time the server says hello (first connect or after a drop), have the window reload.
      if (status.state === 'online') this.emit('event', { channel: 'runtime:reconnected', payload: {} });
    });
    this.remote = state;
    state.runtime.start().catch(() => {}); // status events report progress and failures
  }

  /** Makes `id` the active computer ('local' for This Mac). */
  activate(id) {
    if (id !== 'local') this.#get(id);
    this.#closeRemote();
    this.data.active = id;
    this.#save();
    if (id !== 'local') this.#openRemote(this.#get(id));
    this.emit('status', { id, state: id === 'local' ? 'online' : 'connecting' });
    if (id === 'local') this.emit('event', { channel: 'runtime:reconnected', payload: {} });
    return this.list();
  }

  /** Called at startup to reconnect to the last active computer. */
  restore() {
    if (this.data.active !== 'local' && this.data.computers.some((c) => c.id === this.data.active)) this.#openRemote(this.#get(this.data.active));
    else this.data.active = 'local';
  }

  // --- the Add-a-computer wizard ----------------------------------------------------

  probe({ host, port }) {
    return probeFingerprint({ host: validHost(host), port: validPort(port) });
  }

  /** A new key for HopBot; the private half stays in this process until install. */
  newKey() {
    const keys = generateKeyPair(`hopbot@${new Date().toISOString().slice(0, 10)}`);
    const keyRef = crypto.randomUUID();
    this.pendingKeys.set(keyRef, keys);
    return { keyRef, publicKey: keys.publicKey };
  }

  /** Checks a key file the user picked (e.g. ~/.ssh/id_ed25519). */
  importKey(privateKey, passphrase) {
    checkPrivateKey(privateKey, passphrase);
    const keyRef = crypto.randomUUID();
    this.pendingKeys.set(keyRef, { privateKey, passphrase, imported: true });
    return { keyRef };
  }

  /**
   * Installs hopbot-server over SSH and saves the computer. However the user
   * logs in for the install (password, their own key, or a key HopBot made),
   * HopBot authorizes its own new key and stores only that: never the password.
   */
  async install({ name, host, port, username, fingerprint, auth = {}, copyApiKey = true, screen = false }, onStep) {
    const target = { host: validHost(host), port: validPort(port), username: validUser(username) };
    if (!/^SHA256:[A-Za-z0-9+/]+$/.test(String(fingerprint ?? ''))) throw new Error('Confirm the server fingerprint first.');
    const login = { ...target, fingerprint };
    if (auth.type === 'password') {
      if (!auth.password) throw new Error('Enter the password.');
      login.password = auth.password;
    } else if (auth.type === 'key') {
      const pending = this.pendingKeys.get(auth.keyRef);
      if (!pending) throw new Error('Choose a key first.');
      login.privateKey = pending.privateKey;
      login.passphrase = auth.passphrase ?? pending.passphrase;
    } else {
      throw new Error('Choose how to log in.');
    }

    const own = auth.type === 'key' && !this.pendingKeys.get(auth.keyRef)?.imported ? this.pendingKeys.get(auth.keyRef) : generateKeyPair('hopbot');
    onStep?.({ id: 'connect', label: `Connect to ${target.host}`, state: 'running' });
    let conn;
    try {
      conn = await connect(login);
      onStep?.({ id: 'connect', label: `Connect to ${target.host}`, state: 'done', detail: `Logged in as ${target.username}` });
    } catch (error) {
      onStep?.({ id: 'connect', label: `Connect to ${target.host}`, state: 'error', detail: error.message });
      throw error;
    }
    try {
      const computerName = cleanName(name, target.host);
      const result = await install(conn, {
        appRoot: this.appRoot,
        name: computerName,
        authorizeKey: own.publicKey,
        apiKeys: copyApiKey ? Object.fromEntries(PROVIDER_IDS.map((p) => [p, this.local.store.getApiKey(p)]).filter(([, key]) => key)) : {},
        screen: Boolean(screen),
        onStep,
      });
      const existing = this.data.computers.find((c) => c.kind === 'ssh' && c.host === target.host && c.port === target.port && c.username === target.username);
      const computer = {
        id: existing?.id ?? crypto.randomUUID(),
        kind: 'ssh',
        name: computerName,
        ...target,
        fingerprint,
        remotePort: result.port,
        home: result.home,
        service: result.service,
        version: result.version,
        createdAt: existing?.createdAt ?? Date.now(),
      };
      this.secrets.set(computer.id, { privateKey: own.privateKey, token: result.token });
      this.data.computers = [...this.data.computers.filter((c) => c.id !== computer.id), computer];
      this.#save();
      return { computer, warnings: result.warnings };
    } finally {
      conn.end();
      if (auth.keyRef) this.pendingKeys.delete(auth.keyRef);
    }
  }

  /** Adds a server that is already running (Docker, the install script): URL + token or a pairing code. */
  async addDirect({ name, url, token, pairingCode }) {
    let details = { url, token, name };
    if (pairingCode) details = { ...parsePairingCode(pairingCode), ...(name ? { name } : {}) };
    if (!/^https?:\/\/[^\s/]+(:\d+)?\/?$/.test(String(details.url ?? ''))) throw new Error('Enter the server URL, e.g. http://100.64.0.5:7766');
    if (!details.token) throw new Error('Enter the access token.');
    const probe = new RemoteRuntime({ endpoint: async () => ({ url: details.url, token: details.token }) });
    let hello;
    try {
      hello = await probe.start();
    } finally {
      probe.dispose();
    }
    const computer = { id: crypto.randomUUID(), kind: 'direct', name: cleanName(details.name, hello.host?.name ?? 'Server'), url: details.url.replace(/\/$/, ''), version: hello.version, createdAt: Date.now() };
    this.secrets.set(computer.id, { token: details.token });
    this.data.computers.push(computer);
    this.#save();
    return { computer };
  }

  /** Re-runs the installer to update the server in place (agents are kept). */
  async update(id, onStep) {
    const computer = this.#get(id);
    if (computer.kind !== 'ssh') throw new Error('Update servers you added by URL where they run (e.g. docker compose pull).');
    const secret = this.secrets.get(id);
    const conn = await this.#sshConnection(computer);
    try {
      const result = await install(conn, { appRoot: this.appRoot, name: computer.name, onStep });
      Object.assign(computer, { version: result.version, service: result.service, remotePort: result.port, home: result.home });
      this.secrets.set(id, { ...secret, token: result.token });
      this.#save();
      if (this.data.active === id) this.activate(id);
      return { computer };
    } finally {
      conn.end();
    }
  }

  async logs(id) {
    const computer = this.#get(id);
    if (computer.kind !== 'ssh') throw new Error('Logs are available for servers HopBot installed over SSH.');
    const conn = await this.#sshConnection(computer);
    try {
      return await serverLogs(conn, computer);
    } finally {
      conn.end();
    }
  }

  // --- pairing a phone ---------------------------------------------------------------

  #server(id) {
    const computer = this.#get(id);
    if (computer.kind !== 'ssh' && computer.kind !== 'direct') throw new Error('Phones pair with servers.');
    return computer;
  }

  /**
   * The server's relay.status: where phones find it at the relay it's set to use
   * (if any) and whether it's connected there. Null for servers too old to have one.
   */
  async #relayStatus(computer, conn) {
    try {
      if (this.remote?.id === computer.id && this.remote.runtime.state === 'online') return await this.remote.runtime.call('relay.status');
      // Not the active computer: a short-lived connection of its own.
      const tunnel = computer.kind === 'ssh' ? await conn.forward(computer.remotePort) : null;
      const url = tunnel ? `http://127.0.0.1:${tunnel.port}` : computer.url;
      const probe = new RemoteRuntime({ endpoint: async () => ({ url, token: this.secrets.get(computer.id)?.token }) });
      try {
        await probe.start();
        return await probe.call('relay.status');
      } finally {
        probe.dispose();
        tunnel?.close();
      }
    } catch {
      return null;
    }
  }

  /**
   * For Pair a phone: the address to suggest (Tailscale Serve's, or one used
   * before), what Tailscale says on the server, and whether phones can come in
   * through a relay the server is set to use.
   */
  async phoneSetup(id) {
    const computer = this.#server(id);
    if (computer.kind === 'direct') {
      const relay = await this.#relayStatus(computer, null);
      this.phoneRelays.set(id, relay);
      const own = isLoopback(new URL(computer.url).hostname) ? null : computer.url;
      return { kind: 'direct', relay, url: computer.phoneUrl ?? own, tailscale: null };
    }
    const conn = await this.#sshConnection(computer);
    try {
      const [relay, tailscale] = await Promise.all([this.#relayStatus(computer, conn), tailscaleInfo(conn, computer.remotePort).catch(() => null)]);
      this.phoneRelays.set(id, relay);
      return { kind: 'ssh', relay, url: computer.phoneUrl ?? tailscale?.servedUrl ?? null, tailscale, port: computer.remotePort };
    } finally {
      conn.end();
    }
  }

  /**
   * Sets up Tailscale on the server a step at a time, for Pair a phone:
   * 'status' reads it, 'install' installs and starts it, 'login' starts signing
   * it in (with the link to sign in at). Each returns what tailscaleInfo says.
   */
  async phoneTailscale(id, step) {
    const computer = this.#server(id);
    if (computer.kind !== 'ssh') throw new Error('Set up Tailscale where this server runs.');
    const conn = await this.#sshConnection(computer);
    try {
      if (step === 'install') return await installTailscale(conn, computer.remotePort);
      if (step === 'login') return await startTailscaleLogin(conn, computer.remotePort);
      return await tailscaleInfo(conn, computer.remotePort);
    } finally {
      conn.end();
    }
  }

  /** Turns on Tailscale Serve on the server for hopbot-server's port; returns the new address. */
  async enablePhoneServe(id) {
    const computer = this.#server(id);
    if (computer.kind !== 'ssh') throw new Error('Set up Tailscale Serve where this server runs.');
    const conn = await this.#sshConnection(computer);
    try {
      return { url: await enableServe(conn, computer.remotePort) };
    } finally {
      conn.end();
    }
  }

  /**
   * The pairing code for a phone, and its QR code: through the server's relay
   * when `url` is empty, else for a phone that reaches the server at `url`
   * (remembered for next time). The code holds the access token: keep it in the
   * main process.
   */
  phonePairing(id, url) {
    const computer = this.#server(id);
    const token = this.secrets.get(id)?.token;
    if (!token) throw new Error('The access token for this server is missing. Remove the server and add it again.');
    if (!url) {
      const relay = this.phoneRelays.get(id);
      if (!relay?.enabled || !relay.host) throw new Error('This server isn’t set up with a relay. Enter an address your phone can reach.');
      const code = pairingCode({ token, name: computer.name, relay: { url: relay.url, host: relay.host } });
      return { code, svg: svgQR(code), url: null };
    }
    const clean = phoneUrl(url);
    if (computer.phoneUrl !== clean) {
      computer.phoneUrl = clean;
      this.#save();
    }
    const code = pairingCode({ url: clean, token, name: computer.name });
    return { code, svg: svgQR(code), url: clean };
  }

  /** Whether this server answers at `url` from here ('ok'), another server does ('other'), or nothing does ('unreachable'). */
  async checkPhoneUrl(id, url, { fetch = globalThis.fetch } = {}) {
    this.#server(id);
    const clean = phoneUrl(url);
    const token = this.secrets.get(id)?.token;
    try {
      const response = await fetch(`${clean}/health`, { signal: AbortSignal.timeout(6000) });
      const health = await response.json();
      if (health?.app !== 'hopbot-server') return { result: 'unreachable' };
      return { result: token && health.instance === instanceId(token) ? 'ok' : 'other' };
    } catch {
      return { result: 'unreachable' };
    }
  }

  /** Forgets a computer; with `uninstallServer`, also deletes HopBot and its agents from it. */
  async remove(id, { uninstallServer = false } = {}) {
    const computer = this.#get(id);
    if (uninstallServer && computer.kind === 'ssh') {
      const conn = await this.#sshConnection(computer);
      try {
        await uninstall(conn, computer);
      } finally {
        conn.end();
      }
    }
    if (this.data.active === id) this.activate('local');
    this.data.computers = this.data.computers.filter((c) => c.id !== id);
    this.secrets.set(id, null);
    this.#save();
    return this.list();
  }

  dispose() {
    this.#closeRemote();
  }
}
