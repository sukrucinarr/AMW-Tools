// Each agent's own screen on the server: a display stack (display.js) and the
// computer that drives it (src/linux/computer.js), started the first time the
// agent uses the computer or the user opens its screen, and stopped after it
// has been idle for a while. Screens are separate (each has its own pointer,
// keyboard focus, windows and browser profile), but the agents still share one
// computer: same user, same files. A cap keeps a small VPS from running out of
// memory; when it's reached, the screen idle the longest makes room.
import { EventEmitter } from 'node:events';
import os from 'node:os';
import { LinuxComputer } from '../linux/computer.js';
import { DisplayStack } from './display.js';

export const DEFAULT_IDLE_MINUTES = 15;
const SWEEP_MS = 60_000;

/** How many screens fit: about 0.8 GB each (Chromium is most of it), keeping 0.5 GB for the rest. */
export function defaultMaxScreens(totalBytes = os.totalmem()) {
  return Math.max(1, Math.min(8, Math.floor((totalBytes / 1024 ** 3 - 0.5) / 0.8)));
}

export class ScreenManager extends EventEmitter {
  /**
   * @param {object} options
   * @param {string} options.home  HOPBOT_HOME
   * @param {string} [options.workspace]  the agents' shared workspace folder
   * @param {number} [options.max]  most screens running at once
   * @param {number} [options.idleMinutes]  stop a screen after this long unused
   * @param {() => string|null} [options.primaryAgentId]  gets the browser profile from the shared-screen days
   * @param {(agentId: string) => boolean} [options.busy]  screens that must not stop (the user is in control, the agent is mid-turn)
   * @param {(options) => DisplayStack} [options.createStack]
   * @param {(stack) => { execute, dispose? }} [options.createComputer]
   */
  constructor({ home, workspace, log = () => {}, max = defaultMaxScreens(), idleMinutes = DEFAULT_IDLE_MINUTES, primaryAgentId = () => null, busy = () => false, now = Date.now, createStack, createComputer }) {
    super();
    Object.assign(this, { home, workspace, log, max, idleMs: idleMinutes * 60_000, primaryAgentId, busy, now });
    this.createStack = createStack ?? ((options) => new DisplayStack(options));
    this.createComputer = createComputer ?? ((stack) => new LinuxComputer({ display: stack.display, xauthority: stack.xauth, width: stack.width, height: stack.height }));
    this.screens = new Map(); // agentId -> { stack, computer, lastUsed, ready }
    this.queue = Promise.resolve(); // starts run one at a time (display numbers are picked from free lock files)
    this.sweeper = setInterval(() => this.sweep(), SWEEP_MS);
    this.sweeper.unref?.();
  }

  #changed(agentId) {
    this.emit('change', agentId);
  }

  /** The agent's running screen, starting it (and making room) if needed. */
  async get(agentId) {
    const existing = this.screens.get(agentId);
    if (existing) {
      existing.lastUsed = this.now();
      await existing.ready;
      return existing;
    }
    const entry = { stack: null, computer: null, lastUsed: this.now(), ready: null };
    this.screens.set(agentId, entry);
    entry.ready = (this.queue = this.queue.catch(() => {}).then(() => this.#start(agentId, entry)));
    try {
      await entry.ready;
    } catch (error) {
      if (this.screens.get(agentId) === entry) this.screens.delete(agentId);
      this.#changed(agentId);
      throw error;
    }
    return entry;
  }

  async #start(agentId, entry) {
    await this.#makeRoom(agentId);
    const stack = this.createStack({ home: this.home, id: agentId, legacyProfile: agentId === this.primaryAgentId(), workspace: this.workspace, log: this.log });
    entry.stack = stack;
    stack.on?.('state', () => this.#changed(agentId));
    this.#changed(agentId);
    try {
      await stack.start();
    } catch (error) {
      await stack.stop?.().catch(() => {});
      throw error;
    }
    entry.computer = this.createComputer(stack);
    this.log(`screen: started ${agentId}'s screen (${this.running().length} of ${this.max})`);
    this.#changed(agentId);
  }

  /**
   * Stops the least recently used idle screen while the cap is reached. Starts run
   * one at a time, so only screens that have finished starting count and can be
   * stopped: stopping one still queued behind this start would wait on it forever.
   */
  async #makeRoom(agentId) {
    while (this.started(agentId).length >= this.max) {
      const victim = this.started(agentId)
        .filter((id) => !this.busy(id))
        .sort((a, b) => this.screens.get(a).lastUsed - this.screens.get(b).lastUsed)[0];
      if (!victim) throw new Error(`All ${this.max} screens on this server are in use by other agents right now. Try again when one of them finishes, or raise the limit with "hopbot-server screen max <n>".`);
      this.log(`screen: stopping ${victim}'s screen to make room`);
      await this.stop(victim);
    }
  }

  /** Agents with a screen running or starting, except `except`. */
  running(except = null) {
    return [...this.screens.keys()].filter((id) => id !== except);
  }

  /** Agents whose screen has finished starting, except `except`. */
  started(except = null) {
    return [...this.screens].filter(([id, entry]) => id !== except && entry.computer).map(([id]) => id);
  }

  /** The agent used its screen (or its turn ended): the idle clock starts again. */
  touch(agentId) {
    const entry = this.screens.get(agentId);
    if (entry) entry.lastUsed = this.now();
  }

  has(agentId) {
    return Boolean(this.screens.get(agentId)?.computer);
  }

  /** The agent's display stack, if its screen is running. */
  stack(agentId) {
    const entry = this.screens.get(agentId);
    return entry?.computer ? entry.stack : null;
  }

  /** What the app shows for one agent's screen. */
  state(agentId) {
    const entry = this.screens.get(agentId);
    const stack = entry?.stack;
    if (!stack) return { state: 'off', error: null, width: null, height: null };
    return { state: entry.computer ? stack.state : 'starting', error: stack.error ?? null, width: stack.width, height: stack.height };
  }

  async stop(agentId) {
    const entry = this.screens.get(agentId);
    if (!entry) return;
    this.screens.delete(agentId);
    await entry.ready?.catch(() => {});
    entry.computer?.dispose?.();
    await entry.stack?.stop?.().catch(() => {});
    this.#changed(agentId);
  }

  /** Stops screens nobody has used for idleMinutes. */
  async sweep() {
    const now = this.now();
    for (const [agentId, entry] of [...this.screens]) {
      if (entry.computer && now - entry.lastUsed >= this.idleMs && !this.busy(agentId)) {
        this.log(`screen: ${agentId}'s screen was idle; stopping it`);
        await this.stop(agentId);
      }
    }
  }

  async dispose() {
    clearInterval(this.sweeper);
    for (const agentId of [...this.screens.keys()]) await this.stop(agentId);
  }
}
