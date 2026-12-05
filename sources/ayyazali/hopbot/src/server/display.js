// One screen for computer use: a virtual X display with a desktop (openbox, the
// tint2 taskbar, pcmanfm's wallpaper and icons; see desktop.js), a browser, and
// two VNC servers the /screen bridge connects to. Each agent on a server gets
// its own (screens.js starts them on demand), with its own folder and browser
// profile; files are shared, since all agents use the same computer.
// hopbot-server starts these as its own children when the screen is enabled
// (config "screen": { "enabled": true }, or HOPBOT_SCREEN=1) and restarts any
// that exit. Nothing listens on TCP:
//   Xvfb :N   -nolisten tcp, and clients need the cookie in <home>/run/screens/<id>/xauth
//   x11vnc    -rfbport 0, unix sockets vnc.sock (full) and vnc-view.sock
//             (-viewonly) in that 0700 folder only this user can open
import { execFile, spawn } from 'node:child_process';
import crypto from 'node:crypto';
import { EventEmitter } from 'node:events';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { promisify } from 'node:util';
import { prepareDesktop } from './desktop.js';

const run = promisify(execFile);

export const SCREEN_WIDTH = 1920;
export const SCREEN_HEIGHT = 1200;
export const REQUIRED_COMMANDS = ['Xvfb', 'xauth', 'openbox', 'x11vnc', 'xdotool', 'import', 'convert'];
export const BROWSERS = ['chromium', 'chromium-browser', 'google-chrome-stable', 'google-chrome'];
/** The desktop's parts; a screen set up before they existed runs without them. */
export const DESKTOP_COMMANDS = ['tint2', 'pcmanfm', 'lxterminal'];

/** Chromium's flags, shared by the first start and the desktop's launchers (one profile, one browser). */
export function browserArgs({ profileDir, width = SCREEN_WIDTH, height = SCREEN_HEIGHT, noSandbox = false }) {
  return [
    `--user-data-dir=${profileDir}`,
    '--no-first-run',
    '--no-default-browser-check',
    '--password-store=basic',
    '--disable-dev-shm-usage',
    '--start-maximized',
    `--window-size=${width},${height}`,
    ...(noSandbox ? ['--no-sandbox'] : []),
  ];
}

/**
 * Chromium refuses a profile whose lock names another machine ("in use by
 * another Chromium process on another computer"): a server restored from a
 * backup, recreated in a new container or moved to a new VPS keeps the old lock.
 * Removes the lock when its owner is another host or a process that's gone.
 * Returns true if it removed one.
 */
export function clearStaleProfileLock(profileDir, { hostname = os.hostname(), isAlive = alive } = {}) {
  const lock = path.join(profileDir, 'SingletonLock');
  let target;
  try {
    target = fs.readlinkSync(lock); // "<hostname>-<pid>"
  } catch {
    return false;
  }
  const match = /^(.*)-(\d+)$/.exec(target);
  const stale = !match || match[1] !== hostname || !isAlive(Number(match[2]));
  if (!stale) return false;
  for (const name of ['SingletonLock', 'SingletonSocket', 'SingletonCookie']) fs.rmSync(path.join(profileDir, name), { force: true });
  return true;
}

/** Finds `name` on PATH. */
export function which(name, envPath = process.env.PATH ?? '') {
  for (const dir of envPath.split(':')) {
    if (!dir) continue;
    const file = path.join(dir, name);
    try {
      fs.accessSync(file, fs.constants.X_OK);
      return file;
    } catch {
      // keep looking
    }
  }
  return null;
}

/** Whether the screen is turned on for this server. */
export function screenEnabled(config, env = process.env) {
  if (env.HOPBOT_SCREEN === '0') return false;
  return env.HOPBOT_SCREEN === '1' || Boolean(config?.screen?.enabled);
}

export function missingCommands() {
  return REQUIRED_COMMANDS.filter((name) => !which(name));
}

function inContainer() {
  return fs.existsSync('/.dockerenv') || fs.existsSync('/run/.containerenv') || process.env.HOPBOT_CONTAINER === '1';
}

function alive(pid) {
  try {
    process.kill(pid, 0);
    return true;
  } catch (error) {
    return error.code === 'EPERM';
  }
}

/**
 * Processes of this user whose command line contains one of `markers`, from
 * /proc. Used to find a display stack left behind by a server that crashed.
 */
export function findProcesses(markers, { procDir = '/proc', self = process.pid } = {}) {
  const found = [];
  let entries = [];
  try {
    entries = fs.readdirSync(procDir);
  } catch {
    return found;
  }
  for (const entry of entries) {
    if (!/^\d+$/.test(entry) || Number(entry) === self) continue;
    let args;
    try {
      args = fs.readFileSync(path.join(procDir, entry, 'cmdline'), 'utf8').split('\0');
    } catch {
      continue;
    }
    if (args.some((arg) => markers.some((m) => arg === m || arg.endsWith(`=${m}`)))) found.push(Number(entry));
  }
  return found;
}

/**
 * Arguments for each process. Pure, for tests. All are restarted when they exit
 * except the browser (`once`): it opens with the desktop, and after the user or
 * an agent closes it, it stays closed until someone opens it again.
 */
export function processSpecs({ display, xauth, runDir, browser, profileDir, tint2rc, desktop = { tint2: true, pcmanfm: true }, width = SCREEN_WIDTH, height = SCREEN_HEIGHT, noSandbox = false }) {
  const vnc = (socket, viewOnly) => [
    '-display', display, '-auth', xauth,
    // -rfbport 0 alone still leaves an IPv6 listener on 5900 (x11vnc 0.9.16).
    '-rfbport', '0', '-rfbportv6', '-1', '-unixsock', path.join(runDir, socket),
    '-shared', '-forever', '-nopw', '-noncache', '-noxdamage', '-quiet',
    ...(viewOnly ? ['-viewonly'] : []),
  ];
  const specs = [
    { name: 'xvfb', command: 'Xvfb', args: [display, '-screen', '0', `${width}x${height}x24`, '-nolisten', 'tcp', '-auth', xauth] },
    { name: 'openbox', command: 'openbox', args: [], needsX: true },
    ...(desktop.tint2 ? [{ name: 'taskbar', command: 'tint2', args: ['-c', tint2rc], needsX: true }] : []),
    ...(desktop.pcmanfm ? [{ name: 'desktop', command: 'pcmanfm', args: ['--desktop'], needsX: true }] : []),
    { name: 'vnc', command: 'x11vnc', args: vnc('vnc.sock', false), needsX: true },
    { name: 'vnc-view', command: 'x11vnc', args: vnc('vnc-view.sock', true), needsX: true },
  ];
  if (browser) specs.push({ name: 'browser', command: browser, args: [...browserArgs({ profileDir, width, height, noSandbox }), 'about:blank'], needsX: true, once: true });
  return specs;
}

export class DisplayStack extends EventEmitter {
  /**
   * @param {object} options
   * @param {string} options.home  HOPBOT_HOME
   * @param {string} [options.id]  whose screen this is (an agent id); names its folders and browser profile
   * @param {boolean} [options.legacyProfile]  adopt the browser profile from when every agent shared one screen
   * @param {string} [options.workspace]  the agents' workspace folder, for the desktop's shortcuts
   * @param {(line: string) => void} [options.log]
   */
  constructor({ home, id = 'shared', legacyProfile = false, workspace = path.join(os.homedir(), 'HopBot'), log = () => {}, width = SCREEN_WIDTH, height = SCREEN_HEIGHT }) {
    super();
    if (!/^[A-Za-z0-9-]{1,64}$/.test(id)) throw new Error('invalid screen id');
    this.home = home;
    this.id = id;
    this.legacyProfile = legacyProfile;
    this.workspace = workspace;
    this.desktopEnv = {};
    this.log = log;
    this.width = width;
    this.height = height;
    this.runDir = path.join(home, 'run', 'screens', id);
    this.xauth = path.join(this.runDir, 'xauth');
    this.sockets = { control: path.join(this.runDir, 'vnc.sock'), view: path.join(this.runDir, 'vnc-view.sock') };
    this.children = new Map(); // name -> { proc, spec, startedAt, failures, timer }
    this.state = 'off';
    this.error = null;
    this.stopping = false;
    this.noSandbox = inContainer() || process.getuid?.() === 0; // Chromium refuses to sandbox as root
  }

  #setState(state, error = null) {
    if (state === this.state && error === this.error) return;
    this.state = state;
    this.error = error;
    this.emit('state', { state, error });
  }

  get env() {
    return { ...process.env, DISPLAY: this.display, XAUTHORITY: this.xauth, ...this.desktopEnv };
  }

  /** Starts everything; resolves once the X display answers. Throws if it can't. */
  async start() {
    const missing = missingCommands();
    if (missing.length) {
      this.#setState('down', `Missing programs: ${missing.join(', ')}. Run the screen setup again from HopBot.`);
      throw new Error(this.error);
    }
    this.#setState('starting');
    fs.mkdirSync(path.join(this.home, 'run'), { recursive: true, mode: 0o700 });
    fs.chmodSync(path.join(this.home, 'run'), 0o700);
    fs.mkdirSync(this.runDir, { recursive: true, mode: 0o700 });
    fs.chmodSync(this.runDir, 0o700);
    const browser = BROWSERS.map((b) => which(b)).find(Boolean) ?? null;
    if (!browser) this.log('screen: no Chromium or Chrome found; the screen starts without a browser');
    // Snap-packaged browsers can't read hidden folders such as ~/.hopbot-server.
    const snap = browser && fs.realpathSync(browser).includes('/snap/');
    const profileBase = snap ? path.join(os.homedir(), 'snap', 'chromium', 'common') : this.home;
    const profileDir = path.join(profileBase, snap ? 'hopbot-browsers' : 'browsers', this.id);
    // The one shared profile from before per-agent screens (and its sign-ins) goes to the main agent.
    const sharedProfile = path.join(profileBase, snap ? 'hopbot-browser' : 'browser');
    await this.#killLeftovers(profileDir, [path.join(this.home, 'run', 'xauth'), sharedProfile]);
    if (this.legacyProfile && fs.existsSync(sharedProfile) && !fs.existsSync(profileDir)) {
      fs.mkdirSync(path.dirname(profileDir), { recursive: true, mode: 0o700 });
      fs.renameSync(sharedProfile, profileDir);
      this.log('screen: the shared browser profile now belongs to the main agent');
    }
    if (clearStaleProfileLock(profileDir)) this.log('screen: removed a browser profile lock left by another machine or a stopped browser');
    for (const file of Object.values(this.sockets)) fs.rmSync(file, { force: true });
    this.display = `:${this.#pickDisplay()}`;
    await this.#writeCookie();
    this.browser = browser;
    this.profileDir = profileDir;
    const desktop = { tint2: Boolean(which('tint2')), pcmanfm: Boolean(which('pcmanfm')) };
    if (!desktop.tint2 || !desktop.pcmanfm) this.log('screen: tint2 or pcmanfm is missing, so the screen has no taskbar or desktop icons; run the screen setup again');
    const { tint2rc } = await this.#writeDesktop();
    this.specs = processSpecs({ display: this.display, xauth: this.xauth, runDir: this.runDir, browser, profileDir, tint2rc, desktop, width: this.width, height: this.height });

    this.#spawn(this.specs[0]);
    try {
      await this.#waitForX(15_000);
    } catch (error) {
      this.#setState('down', error.message);
      await this.stop();
      throw error;
    }
    for (const spec of this.specs.slice(1)) this.#spawn(spec);
    await this.#waitForSockets(10_000).catch((error) => this.log(`screen: ${error.message}`));
    // An agent's first look should find the browser open, not still starting.
    if (browser) await this.#waitForWindow('chromium', 10_000).catch(() => this.log('screen: the browser window took longer than 10 s to appear'));
    this.#setState('running');
    this.log(`screen: display ${this.display} (${this.width}x${this.height}) is up${browser ? ` with ${path.basename(browser)}` : ''}`);
    return this;
  }

  /** (Re)writes the desktop's menus, launchers and wallpaper. */
  async #writeDesktop() {
    const prepared = await prepareDesktop({
      home: this.home,
      dir: path.join(this.home, 'desktop', this.id),
      workspace: this.workspace,
      browser: this.browser,
      browserArgs: browserArgs({ profileDir: this.profileDir, width: this.width, height: this.height, noSandbox: this.noSandbox }),
      terminal: which('lxterminal') ? 'lxterminal' : 'xterm',
      width: this.width,
      height: this.height,
    });
    this.desktopEnv = prepared.env;
    return prepared;
  }

  /** The first display number whose lock file is free (or left behind by a dead process). */
  #pickDisplay() {
    for (let n = 1; n < 64; n++) {
      const lock = `/tmp/.X${n}-lock`;
      let pid = 0;
      try {
        pid = Number(fs.readFileSync(lock, 'utf8').trim());
      } catch {
        return n;
      }
      if (pid && alive(pid)) continue;
      try {
        fs.rmSync(lock, { force: true });
        fs.rmSync(`/tmp/.X11-unix/X${n}`, { force: true });
        return n;
      } catch {
        // someone else's; try the next
      }
    }
    throw new Error('No free X display number.');
  }

  async #writeCookie() {
    fs.rmSync(this.xauth, { force: true });
    fs.writeFileSync(this.xauth, '', { mode: 0o600 });
    await run('xauth', ['-f', this.xauth, 'add', this.display, '.', crypto.randomBytes(16).toString('hex')]);
    fs.chmodSync(this.xauth, 0o600);
  }

  /**
   * Stops a display stack left by an earlier server process that died without
   * stopping it. Ours are recognized by our X cookie and browser profile paths.
   */
  async #killLeftovers(profileDir, legacyMarkers = []) {
    const pids = findProcesses([this.xauth, profileDir, ...legacyMarkers]);
    if (!pids.length) return;
    this.log(`screen: stopping ${pids.length} process(es) left by an earlier start`);
    for (const pid of pids) {
      try {
        process.kill(pid, 'SIGTERM');
      } catch {
        // already gone
      }
    }
    for (let i = 0; i < 25 && pids.some(alive); i++) await new Promise((r) => setTimeout(r, 200));
    for (const pid of pids.filter(alive)) {
      try {
        process.kill(pid, 'SIGKILL');
      } catch {
        // gone
      }
    }
  }

  #spawn(spec) {
    if (this.stopping) return;
    const entry = this.children.get(spec.name) ?? { spec, failures: 0 };
    this.children.set(spec.name, entry);
    const env = spec.needsX ? this.env : process.env;
    // Avoid --no-sandbox unless Chromium can't sandbox itself here (see the exit handler).
    const args = spec.name === 'browser' && this.noSandbox && !spec.args.includes('--no-sandbox') ? ['--no-sandbox', ...spec.args] : spec.args;
    const proc = spawn(spec.command, args, { env, stdio: ['ignore', 'ignore', 'pipe'] });
    entry.proc = proc;
    entry.startedAt = Date.now();
    let stderr = '';
    proc.stderr.on('data', (chunk) => {
      stderr = (stderr + chunk).slice(-4000);
    });
    proc.on('error', (error) => this.log(`screen: ${spec.name} could not start: ${error.message}`));
    proc.on('exit', (code, signal) => {
      entry.proc = null;
      if (this.stopping) return;
      const ranFor = Date.now() - entry.startedAt;
      entry.failures = ranFor > 60_000 ? 0 : entry.failures + 1;
      // Without user namespaces (containers, some distros) Chromium needs --no-sandbox.
      const noSandboxNeeded = spec.name === 'browser' && /No usable sandbox/.test(stderr) && !this.noSandbox;
      if (noSandboxNeeded) {
        this.log('screen: Chromium has no usable sandbox here; starting it with --no-sandbox');
        this.noSandbox = true;
        entry.failures = 0;
        this.#writeDesktop().catch(() => {}); // the launchers need the flag too
      }
      // The browser is the user's and the agents' to close: it isn't restarted.
      if (spec.once && !noSandboxNeeded) {
        this.log(`screen: ${spec.name} closed (${signal ?? code}); it opens again from the taskbar or the desktop`);
        return;
      }
      const delay = Math.min((spec.restartMs ?? 1_000) * 2 ** Math.max(0, entry.failures - 1), 30_000);
      this.log(`screen: ${spec.name} exited (${signal ?? code}); restarting in ${Math.round(delay / 1000)} s${stderr.trim() ? `: ${stderr.trim().split('\n').at(-1).slice(0, 200)}` : ''}`);
      if (spec.name === 'xvfb') this.#setState('starting', 'The display stopped; restarting it.');
      entry.timer = setTimeout(async () => {
        this.#spawn(spec);
        if (spec.name === 'xvfb') {
          try {
            await this.#waitForX(15_000);
            this.#setState('running');
            // A new display starts with the browser open, as at first start.
            for (const once of this.specs.filter((s) => s.once)) if (!this.children.get(once.name)?.proc) this.#spawn(once);
          } catch (error) {
            this.#setState('down', error.message);
          }
        }
      }, delay);
    });
  }

  async #waitForX(timeoutMs) {
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
      try {
        await run('xdotool', ['getdisplaygeometry'], { env: this.env, timeout: 3_000 });
        return;
      } catch {
        await new Promise((r) => setTimeout(r, 200));
      }
    }
    throw new Error(`The X display ${this.display} did not start.`);
  }

  async #waitForWindow(cls, timeoutMs) {
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
      try {
        const { stdout } = await run('xdotool', ['search', '--onlyvisible', '--class', cls], { env: this.env, timeout: 3_000 });
        if (stdout.trim()) return;
      } catch {
        // none yet (xdotool exits 1)
      }
      await new Promise((r) => setTimeout(r, 300));
    }
    throw new Error(`no ${cls} window`);
  }

  async #waitForSockets(timeoutMs) {
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
      if (Object.values(this.sockets).every((s) => fs.existsSync(s))) return;
      await new Promise((r) => setTimeout(r, 200));
    }
    throw new Error('the VNC servers did not open their sockets');
  }

  async stop() {
    this.stopping = true;
    const procs = [];
    for (const entry of this.children.values()) {
      clearTimeout(entry.timer);
      if (entry.proc) procs.push(entry.proc);
    }
    // The X server last, so clients don't log errors on the way out.
    procs.sort((a, b) => (a.spawnargs[0] === 'Xvfb') - (b.spawnargs[0] === 'Xvfb'));
    for (const proc of procs) {
      const exited = new Promise((resolve) => proc.once('exit', resolve));
      proc.kill('SIGTERM');
      await Promise.race([exited, new Promise((r) => setTimeout(r, 2_000))]);
      if (proc.exitCode === null && proc.signalCode === null) proc.kill('SIGKILL');
    }
    this.children.clear();
    this.#setState('off');
  }
}
