// The agents' screens on a server (one per agent, see screens.js) and the user
// watching them from the desktop app.
//
// - Viewing: the app asks for a ticket for one agent's screen over the
//   authenticated /rpc channel (screen.ticket), then opens GET
//   /screen?mode=view|control&ticket=… on the same listener. A ticket works
//   once, for one mode and one screen, for 30 seconds, so the long-lived access
//   token never reaches the viewer. The bridge pipes raw RFB bytes to that
//   screen's x11vnc unix socket: the -viewonly instance for view mode.
// - Take control: one desktop lease per screen. While the user holds an
//   agent's, control tickets for it work, that agent's input actions fail with
//   a clear error (screenshots still work), and the lease ends when the user
//   gives it back, their app disconnects, or nobody has typed or clicked for
//   five minutes. Other agents keep working on their own screens.
import crypto from 'node:crypto';
import { EventEmitter } from 'node:events';
import net from 'node:net';
import { WebSocketServer } from 'ws';
import { OBSERVE_ONLY } from '../core/tools/computer-actions.js';
import { RfbInputFilter } from './rfb-filter.js';

export const TICKET_TTL_MS = 30_000;
export const LEASE_IDLE_MS = 5 * 60_000;
const MAX_TICKETS = 64;
const MODES = new Set(['view', 'control']);
const CONTROL_ENDED = 4001; // WebSocket close code: the lease ended, reconnect in view mode

export const USER_IN_CONTROL =
  'The user has taken control of your screen, so mouse and keyboard actions are paused. Screenshots still work. Wait for them to hand it back, or ask them what they need.';

export class ScreenError extends Error {}

/** Single-use, short-lived, mode-bound tickets for opening /screen. */
export class TicketBook {
  constructor({ ttlMs = TICKET_TTL_MS, now = Date.now } = {}) {
    this.ttlMs = ttlMs;
    this.now = now;
    this.tickets = new Map(); // ticket -> { mode, owner, expires }
  }

  issue(mode, owner, screen = null) {
    if (!MODES.has(mode)) throw new ScreenError('mode must be "view" or "control"');
    this.#sweep();
    if (this.tickets.size >= MAX_TICKETS) this.tickets.delete(this.tickets.keys().next().value);
    const ticket = crypto.randomBytes(32).toString('base64url');
    const expires = this.now() + this.ttlMs;
    this.tickets.set(ticket, { mode, owner, screen, expires });
    return { ticket, expiresAt: expires };
  }

  /** Uses up a ticket. Returns { mode, owner, screen } if it was valid for `mode`, else null. */
  redeem(ticket, mode) {
    if (typeof ticket !== 'string') return null;
    const entry = this.tickets.get(ticket);
    this.tickets.delete(ticket);
    if (!entry || entry.expires <= this.now() || entry.mode !== mode) return null;
    return { mode: entry.mode, owner: entry.owner, screen: entry.screen };
  }

  #sweep() {
    const now = this.now();
    for (const [ticket, entry] of this.tickets) if (entry.expires <= now) this.tickets.delete(ticket);
  }
}

/** The user's hold on the screen. `owner` is the RPC connection that took it. */
export class DesktopLease extends EventEmitter {
  constructor({ idleMs = LEASE_IDLE_MS, now = Date.now } = {}) {
    super();
    this.idleMs = idleMs;
    this.now = now;
    this.current = null; // { owner, since, lastInput }
  }

  take(owner) {
    if (this.current && this.current.owner !== owner) throw new ScreenError('Someone is already controlling this screen from another HopBot app.');
    const now = this.now();
    this.current = { owner, since: this.current?.since ?? now, lastInput: now };
    this.emit('change', { reason: 'taken' });
  }

  /** Ends the lease if `owner` holds it (any owner when null). */
  release(owner, reason = 'released') {
    if (!this.current || (owner !== null && this.current.owner !== owner)) return false;
    this.current = null;
    this.emit('change', { reason });
    return true;
  }

  heldBy(owner) {
    return this.current?.owner === owner;
  }

  touch(owner) {
    if (this.current?.owner === owner) this.current.lastInput = this.now();
  }

  /** Ends the lease after idleMs without input. */
  sweep() {
    if (this.current && this.now() - this.current.lastInput >= this.idleMs) this.release(null, 'idle');
  }

  snapshot() {
    return this.current ? { holder: 'user', since: this.current.since, idleAt: this.current.lastInput + this.idleMs } : null;
  }
}

/**
 * Pipes one /screen WebSocket to x11vnc's unix socket. Input is dropped in view
 * mode and reported (for the lease's idle timer) in control mode.
 */
export function bridge(ws, socketPath, { allowInput, onInput, log = () => {} }) {
  const filter = new RfbInputFilter({ allowInput, onInput });
  const vnc = net.connect({ path: socketPath });
  let closed = false;
  const close = (code = 1000, reason = '') => {
    if (closed) return;
    closed = true;
    vnc.destroy();
    if (ws.readyState === ws.OPEN || ws.readyState === ws.CONNECTING) ws.close(code, reason);
  };
  vnc.on('data', (data) => {
    if (ws.readyState !== ws.OPEN) return;
    ws.send(data);
    // Don't buffer without bound when the viewer is slower than the screen.
    if (ws.bufferedAmount > 4 * 1024 * 1024) {
      vnc.pause();
      const resume = () => (closed ? null : ws.bufferedAmount > 1024 * 1024 ? setTimeout(resume, 20) : vnc.resume());
      setTimeout(resume, 20);
    }
  });
  vnc.on('error', (error) => {
    log(`screen: ${error.code === 'ENOENT' || error.code === 'ECONNREFUSED' ? 'the VNC server is not running' : error.message}`);
    close(1011, 'screen unavailable');
  });
  vnc.on('close', () => close(1000, 'screen closed'));
  ws.on('message', (data, isBinary) => {
    if (!isBinary) return close(1003, 'binary frames only');
    let out;
    try {
      out = filter.push(data);
    } catch (error) {
      log(`screen: ${error.message}`);
      return close(1008, 'protocol error');
    }
    if (out.length) vnc.write(out);
  });
  ws.on('close', () => close());
  ws.on('error', () => close());
  return { close, filter };
}

export class ScreenService extends EventEmitter {
  /**
   * @param {object} options
   * @param {import('./screens.js').ScreenManager | null} options.screens  the agents' screens (null when this server has none)
   * @param {(agentId: string) => string} [options.agentName]
   */
  constructor({ screens, agentName = (id) => id, log = () => {}, now = Date.now, ticketTtlMs, leaseIdleMs } = {}) {
    super();
    this.screens = screens;
    this.agentName = agentName;
    this.log = log;
    this.now = now;
    this.ticketTtlMs = ticketTtlMs;
    this.leaseIdleMs = leaseIdleMs;
    this.tickets = new TicketBook({ ttlMs: ticketTtlMs, now });
    this.leases = new Map(); // agentId -> DesktopLease
    this.controls = new Set(); // { ws, owner, agentId }
    this.wss = new WebSocketServer({ noServer: true, maxPayload: 16 * 1024 * 1024 });
    screens?.on?.('change', (agentId) => this.#changed(agentId));
    this.sweeper = setInterval(() => {
      for (const lease of this.leases.values()) lease.sweep();
    }, 5_000);
    this.sweeper.unref?.();
  }

  get available() {
    return Boolean(this.screens);
  }

  #agent(agentId) {
    if (typeof agentId !== 'string' || !/^[A-Za-z0-9-]{1,64}$/.test(agentId)) throw new ScreenError('Which agent\'s screen? (agent id required)');
    return agentId;
  }

  /** The user's lease on one agent's screen. */
  lease(agentId) {
    let lease = this.leases.get(agentId);
    if (!lease) {
      lease = new DesktopLease({ idleMs: this.leaseIdleMs, now: this.now });
      lease.on('change', ({ reason }) => {
        if (!lease.current) {
          // Whoever was in control of this screen is back to watching.
          for (const c of [...this.controls]) {
            if (c.agentId !== agentId) continue;
            c.ws.close(CONTROL_ENDED, reason);
            this.controls.delete(c);
          }
          this.screens?.touch(agentId);
        }
        this.#changed(agentId);
      });
      this.leases.set(agentId, lease);
    }
    return lease;
  }

  /** Whether the user is in control of this agent's screen (it mustn't stop then). */
  inControl(agentId) {
    return Boolean(this.leases.get(agentId)?.current);
  }

  /** One agent's screen, for the app. Without an agent: whether this server has screens at all. */
  state(agentId = null) {
    const base = { available: this.available, running: this.screens?.running().length ?? 0, max: this.screens?.max ?? 0 };
    if (!agentId || !this.available) return { ...base, agentId: agentId ?? null, display: null, lease: null };
    return { ...base, agentId, display: this.screens.state(agentId), lease: this.leases.get(agentId)?.snapshot() ?? null };
  }

  #changed(agentId) {
    this.emit('state', this.state(agentId));
  }

  /** The screen.* RPC methods. `owner` identifies the calling connection. */
  async call(method, params, owner) {
    switch (method) {
      case 'screen.state':
        return this.state(params[0] ? this.#agent(params[0]) : null);
      case 'screen.ticket': {
        const mode = params[0] ?? 'view';
        if (!this.available) throw new ScreenError('This server has no screen. Set one up from Add a computer (or use the desktop Docker image).');
        const agentId = this.#agent(params[1]);
        if (!this.screens.has(agentId)) throw new ScreenError('This agent\'s screen is off. Start it first.');
        if (mode === 'control' && !this.lease(agentId).heldBy(owner)) throw new ScreenError('Take control first.');
        return { ...this.tickets.issue(mode, owner, agentId), path: '/screen', mode };
      }
      case 'screen.start': {
        if (!this.available) throw new ScreenError('This server has no screen.');
        const agentId = this.#agent(params[0]);
        await this.screens.get(agentId);
        return this.state(agentId);
      }
      case 'screen.takeControl': {
        if (!this.available) throw new ScreenError('This server has no screen.');
        const agentId = this.#agent(params[0]);
        await this.screens.get(agentId);
        this.lease(agentId).take(owner);
        return this.state(agentId);
      }
      case 'screen.releaseControl': {
        const agentId = this.#agent(params[0]);
        this.leases.get(agentId)?.release(owner);
        return this.state(agentId);
      }
      default:
        throw new ScreenError(`unknown method ${method}`);
    }
  }

  /** The RPC connection `owner` closed: it gives back every screen it controlled. */
  disconnected(owner) {
    for (const lease of this.leases.values()) lease.release(owner, 'disconnected');
  }

  /**
   * Handles an upgrade to /screen. Returns false (and leaves the socket alone)
   * when the ticket is missing, used, expired or for another mode, or the screen stopped.
   */
  handleUpgrade(req, socket, head, url) {
    const mode = url.searchParams.get('mode');
    const entry = this.available && MODES.has(mode) ? this.tickets.redeem(url.searchParams.get('ticket'), mode) : null;
    if (!entry) return false;
    const stack = this.screens.stack(entry.screen);
    if (!stack) return false;
    if (mode === 'control' && !this.lease(entry.screen).heldBy(entry.owner)) return false;
    this.wss.handleUpgrade(req, socket, head, (ws) => {
      const control = mode === 'control' ? { ws, owner: entry.owner, agentId: entry.screen } : null;
      if (control) this.controls.add(control);
      ws.on('close', () => control && this.controls.delete(control));
      bridge(ws, mode === 'control' ? stack.sockets.control : stack.sockets.view, {
        allowInput: mode === 'control',
        onInput: () => {
          this.lease(entry.screen).touch(entry.owner);
          this.screens.touch(entry.screen);
        },
        log: this.log,
      });
    });
    return true;
  }

  /**
   * The computer the runtime gets: each action runs on the acting agent's own
   * screen (started on first use), unless the user is in control of it.
   * `ctx.agentId` is the acting agent.
   */
  computer() {
    const blocked = (name, agentId) => !OBSERVE_ONLY.has(name) && this.inControl(agentId);
    return {
      check: (name, { agentId } = {}) => {
        if (blocked(name, agentId)) throw new ScreenError(USER_IN_CONTROL);
      },
      execute: async (name, input, { agentId } = {}) => {
        const id = this.#agent(agentId);
        if (blocked(name, id)) throw new ScreenError(USER_IN_CONTROL);
        const screen = await this.screens.get(id);
        this.screens.touch(id);
        return screen.computer.execute(name, input);
      },
      // The turn ended: the screen stays up until it has been idle for a while.
      release: (agentId) => this.screens.touch(agentId),
      dispose: () => this.screens.dispose(),
    };
  }

  dispose() {
    clearInterval(this.sweeper);
    for (const c of this.controls) c.ws.terminate();
    this.controls.clear();
    for (const ws of this.wss.clients) ws.terminate();
  }
}
