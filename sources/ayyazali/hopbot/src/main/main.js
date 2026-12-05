// HopBot main process: windows, tray, global hotkey, and the bridge between the
// sandboxed renderer and the active computer's runtime. "This Mac" runs a
// HopBotRuntime in-process; a server is reached through src/main/computers.js.
// Either way the renderer calls runtime methods through one validated channel.
import { execFile } from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import {
  BrowserWindow,
  Menu,
  Notification,
  clipboard,
  Tray,
  app,
  dialog,
  globalShortcut,
  ipcMain,
  nativeImage,
  net,
  protocol,
  safeStorage,
  screen,
  shell,
  systemPreferences,
  utilityProcess,
} from 'electron';
import { DOC_EXTENSIONS, LIMITS, parseSkillFile } from '../core/agents.js';
import { PROVIDERS } from '../core/providers/index.js';
import { HopBotRuntime } from '../core/runtime.js';
import { writeJsonAtomic } from '../core/store.js';
import { Computer, InputHelper, helperPath } from '../mac/computer.js';
import { captureScreen } from '../mac/screen.js';
import { Computers } from './computers.js';
import { Dictation } from './dictation.js';
import { OAuthLoopback } from './oauth-loopback.js';
import { cached, canOpen, download, safeName } from './shared-files.js';
import updater from 'electron-updater';

if (process.env.HOPBOT_USER_DATA) app.setPath('userData', process.env.HOPBOT_USER_DATA);
const smokeOutput = process.argv.find((a) => a.startsWith('--smoke='))?.slice('--smoke='.length);
const smokeView = process.argv.find((a) => a.startsWith('--smoke-view='))?.slice('--smoke-view='.length);
// How long the smoke hook waits before its screenshot (a server's screen needs a few seconds to connect).
const smokeDelay = Number(process.argv.find((a) => a.startsWith('--smoke-delay='))?.slice('--smoke-delay='.length)) || 1800;

const ROOT = app.getAppPath();
const ORIGIN = 'app://hopbot';
const IS_MAC = process.platform === 'darwin';
// Computer use and dictation are Mac-only; on Windows the local computer is "This PC".
const LOCAL = IS_MAC ? { name: 'This Mac', label: "the user's Mac" } : { name: 'This PC', label: "the user's Windows PC" };
// Windows shows notifications only for an app with an id (the installer registers the same one).
if (process.platform === 'win32') app.setAppUserModelId('app.hopbot.desktop');
app.setAboutPanelOptions({
  applicationName: 'HopBot',
  applicationVersion: app.getVersion(),
  copyright: 'Copyright © 2026 The HopBot Authors · Apache License 2.0',
  website: 'https://github.com/AyyazAli/hopbot',
});
const PRELOAD = path.join(ROOT, 'src/preload/preload.cjs');

protocol.registerSchemesAsPrivileged([{ scheme: 'app', privileges: { standard: true, secure: true, supportFetchAPI: true } }]);

let mainWindow = null;
let panelWindow = null;
let tray = null;
let daemon = null;
let quitting = false;
let local; // HopBotRuntime for This Mac
let computers; // Computers
let clientSettings;
let computer = null;
let dictation = null; // Dictation, created with the IPC handlers
let oauthLoopback = null; // OAuthLoopback for connected apps' sign-ins
const daemonRequests = new Map();

// --- secrets in the macOS Keychain (via Electron safeStorage) -------------------

function encryptedFile(file) {
  return {
    read() {
      try {
        return safeStorage.decryptString(fs.readFileSync(file));
      } catch {
        return null;
      }
    },
    write(text) {
      if (text === null) {
        fs.rmSync(file, { force: true });
        return;
      }
      if (!safeStorage.isEncryptionAvailable()) throw new Error('Secure storage is unavailable on this system');
      fs.mkdirSync(path.dirname(file), { recursive: true });
      fs.writeFileSync(file, safeStorage.encryptString(text), { mode: 0o600 });
    },
  };
}

// One encrypted file per provider; the Anthropic key keeps its original name.
const KEY_FILES = { anthropic: 'api-key.bin', openai: 'openai-key.bin', openrouter: 'openrouter-key.bin', custom: 'custom-key.bin' };

function keychainApiKey(dir) {
  const fileFor = (provider) => {
    if (!KEY_FILES[provider]) throw new Error(`unknown provider ${provider}`);
    return path.join(dir, KEY_FILES[provider]);
  };
  const env = (provider) => process.env[PROVIDERS[provider]?.env] || null;
  return {
    get: (provider = 'anthropic') => env(provider) || encryptedFile(fileFor(provider)).read(),
    set: (key, provider = 'anthropic') => encryptedFile(fileFor(provider)).write(key || null),
    source: (provider = 'anthropic') => (env(provider) ? 'environment' : fs.existsSync(fileFor(provider)) ? 'saved' : null),
  };
}

function keychainComputerSecrets(dir) {
  const fileFor = (id) => {
    if (!/^[a-f0-9-]{36}$/.test(id)) throw new Error('invalid computer id');
    return encryptedFile(path.join(dir, 'secrets', `${id}.bin`));
  };
  return {
    get: (id) => {
      const text = fileFor(id).read();
      return text ? JSON.parse(text) : null;
    },
    set: (id, value) => fileFor(id).write(value ? JSON.stringify(value) : null),
  };
}

/** Connected apps' tokens and keys for This Mac's runtime, encrypted with the Keychain key. */
function keychainConnectorSecrets(dir) {
  const fileFor = (id) => {
    if (!/^[a-z0-9-]{1,60}$/.test(id)) throw new Error('invalid connector id');
    return encryptedFile(path.join(dir, 'connector-secrets', `${id}.bin`));
  };
  return {
    get: (id) => {
      const text = fileFor(id).read();
      return text ? JSON.parse(text) : null;
    },
    set: (id, value) => fileFor(id).write(value ? JSON.stringify(value) : null),
  };
}

// --- client-only settings (this Mac's app, not the agents' computer) ------------

function loadClientSettings(dir) {
  const file = path.join(dir, 'client.json');
  let saved = {};
  try {
    saved = JSON.parse(fs.readFileSync(file, 'utf8'));
  } catch {
    try {
      saved = { hotkey: JSON.parse(fs.readFileSync(path.join(dir, 'settings.json'), 'utf8')).hotkey }; // older versions
    } catch {
      // defaults
    }
  }
  const settings = { hotkey: saved.hotkey ?? 'CommandOrControl+Shift+Space' };
  return {
    get: () => settings,
    update(patch) {
      if (patch.hotkey !== undefined) settings.hotkey = String(patch.hotkey).slice(0, 60);
      writeJsonAtomic(file, settings);
      return settings;
    },
  };
}

// --- app:// protocol: serves the renderer and its vendored libraries only --------

const VENDOR = {
  'vendor/marked.js': 'node_modules/marked/lib/marked.esm.js',
  'vendor/purify.js': 'node_modules/dompurify/dist/purify.es.mjs',
  // pdf.js draws PDFs in the file viewer (no plugin, no eval).
  'vendor/pdf.mjs': 'node_modules/pdfjs-dist/build/pdf.min.mjs',
  'vendor/pdf.worker.mjs': 'node_modules/pdfjs-dist/build/pdf.worker.min.mjs',
};

// app://screen is the server-screen viewer (src/screen + noVNC), a separate
// origin shown in a sandboxed frame. Its CSP allows connecting only to the
// active server's address (the SSH tunnel's local port, or the direct URL).
const SCREEN_ROOT = path.join(ROOT, 'src/screen');
const NOVNC_ROOT = path.join(ROOT, 'node_modules/@novnc/novnc');

function screenFile(rel) {
  const [base, file] = rel.startsWith('novnc/') ? [NOVNC_ROOT, rel.slice('novnc/'.length)] : [SCREEN_ROOT, rel];
  const resolved = path.resolve(base, file);
  if (base === SCREEN_ROOT) return resolved.startsWith(SCREEN_ROOT + path.sep) ? resolved : null;
  // noVNC: only its library scripts.
  const inLibrary = ['core', 'vendor'].some((dir) => resolved.startsWith(path.join(NOVNC_ROOT, dir) + path.sep));
  return inLibrary && resolved.endsWith('.js') ? resolved : null;
}

async function serveScreen(rel) {
  const file = screenFile(rel);
  if (!file) return new Response('Not found', { status: 404 });
  const response = await net.fetch(pathToFileURL(file).toString());
  if (rel !== 'screen.html') return response;
  const origin = computers?.screenOrigin();
  const csp = [
    "default-src 'none'",
    "script-src 'self'",
    "style-src 'self'",
    "img-src 'self' data: blob:",
    `connect-src ${origin ?? "'none'"}`,
    `frame-ancestors ${ORIGIN}`,
    "base-uri 'none'",
    "form-action 'none'",
  ].join('; ');
  return new Response(response.body, { status: 200, headers: { 'content-type': 'text/html; charset=utf-8', 'content-security-policy': csp } });
}

function registerProtocol() {
  protocol.handle('app', (request) => {
    const url = new URL(request.url);
    if (url.host === 'screen') return serveScreen(decodeURIComponent(url.pathname).replace(/^\/+/, ''));
    if (url.host !== 'hopbot') return new Response('Not found', { status: 404 });
    const rel = decodeURIComponent(url.pathname).replace(/^\/+/, '');
    const file = VENDOR[rel] ? path.join(ROOT, VENDOR[rel]) : path.join(ROOT, 'src/renderer', rel);
    if (!VENDOR[rel] && !path.resolve(file).startsWith(path.join(ROOT, 'src/renderer') + path.sep)) {
      return new Response('Not found', { status: 404 });
    }
    return net.fetch(pathToFileURL(file).toString());
  });
}

// --- windows ----------------------------------------------------------------

const secureWebPreferences = { preload: PRELOAD, contextIsolation: true, sandbox: true, nodeIntegration: false, webviewTag: false };

function lockDownNavigation(win) {
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:\/\//.test(url)) shell.openExternal(url);
    return { action: 'deny' };
  });
  win.webContents.on('will-navigate', (event, url) => {
    if (!url.startsWith(ORIGIN)) event.preventDefault();
  });
  // Frames: the screen viewer, and the file viewer's web-page previews (sandboxed srcdoc, no scripts).
  win.webContents.on('will-frame-navigate', (event) => {
    if (event.isMainFrame) return;
    const allowed = event.url.startsWith('app://screen/screen.html') || event.url === 'about:srcdoc';
    if (!allowed) event.preventDefault();
  });
}

function createMainWindow() {
  mainWindow = new BrowserWindow({
    width: 1320,
    height: 840,
    minWidth: 820,
    minHeight: 480,
    title: 'HopBot',
    // The Mac's traffic lights sit over the sidebar; Windows keeps its own title bar.
    titleBarStyle: IS_MAC ? 'hiddenInset' : 'default',
    autoHideMenuBar: !IS_MAC,
    backgroundColor: '#0f1115',
    show: false,
    webPreferences: secureWebPreferences,
  });
  lockDownNavigation(mainWindow);
  mainWindow.loadURL(`${ORIGIN}/index.html${smokeView ? `?view=${encodeURIComponent(smokeView)}` : ''}`);
  mainWindow.once('ready-to-show', () => {
    if (smokeOutput) mainWindow.showInactive();
    else mainWindow.show();
  });
  mainWindow.on('close', (event) => {
    if (!quitting) {
      event.preventDefault();
      mainWindow.hide();
    }
  });
  mainWindow.on('closed', () => {
    mainWindow = null;
  });
  // The screen stage offers macOS full screen and shows whether it's on.
  mainWindow.on('enter-full-screen', () => send(mainWindow, 'window:full-screen', true));
  mainWindow.on('leave-full-screen', () => send(mainWindow, 'window:full-screen', false));
}

function createPanelWindow() {
  // A small always-on-top status panel shown while an agent controls this Mac.
  // It doesn't take focus, and it's excluded from screen captures.
  const { workArea } = screen.getPrimaryDisplay();
  panelWindow = new BrowserWindow({
    width: 380,
    height: 168,
    x: workArea.x + workArea.width - 396,
    y: workArea.y + 12,
    frame: false,
    resizable: false,
    alwaysOnTop: true,
    focusable: false,
    skipTaskbar: true,
    transparent: true,
    hasShadow: true,
    show: false,
    webPreferences: secureWebPreferences,
  });
  panelWindow.setAlwaysOnTop(true, 'floating');
  panelWindow.setVisibleOnAllWorkspaces(true);
  panelWindow.setContentProtection(true);
  lockDownNavigation(panelWindow);
  panelWindow.loadURL(`${ORIGIN}/panel.html`);
}

function showMain() {
  if (!mainWindow) createMainWindow();
  mainWindow.show();
  mainWindow.focus();
}

/**
 * A desktop notification for send_to_user and ask_user. Skipped while the user
 * is already looking at the main window. `computerId` is the computer the agent
 * lives on; clicking switches to it and opens the agent.
 */
function notify({ title, body, agentId }, computerId) {
  if (smokeOutput || !Notification.isSupported()) return;
  if (mainWindow?.isVisible() && mainWindow.isFocused()) return;
  const note = new Notification({ title: String(title ?? 'HopBot').slice(0, 120), body: String(body ?? '').slice(0, 240) });
  note.on('click', async () => {
    showMain();
    if (computerId && computers.data.active !== computerId) await computers.activate(computerId).catch(() => {});
    send(mainWindow, 'ui:command', { command: 'select-agent', agentId });
  });
  note.show();
}

function toggleMain() {
  if (mainWindow?.isVisible() && mainWindow.isFocused()) mainWindow.hide();
  else showMain();
}

function send(win, channel, payload) {
  if (win && !win.isDestroyed()) win.webContents.send(channel, payload);
}

function broadcast(channel, payload) {
  send(mainWindow, channel, payload);
  send(panelWindow, channel, payload);
}

let computerMode = false;
function setComputerMode(on) {
  if (on === computerMode) return;
  computerMode = on;
  if (on) {
    mainWindow?.hide();
    panelWindow?.showInactive();
  } else {
    panelWindow?.hide();
    showMain();
  }
}

// --- tray and hotkey ----------------------------------------------------------

function buildTrayMenu() {
  const running = local?.runs.size ?? 0;
  return Menu.buildFromTemplate([
    { label: 'Show HopBot', click: showMain },
    { label: 'Capture Screen and Ask…', click: captureAndAsk },
    { type: 'separator' },
    { label: running ? `Stop ${running} Running Task${running > 1 ? 's' : ''} on ${LOCAL.name}` : `No Running Tasks on ${LOCAL.name}`, enabled: running > 0, click: () => [...local.runs.keys()].forEach((id) => local.call('agent.stop', [id])) },
    { type: 'separator' },
    { label: 'Quit HopBot', accelerator: 'CommandOrControl+Q', click: () => app.quit() },
  ]);
}

function refreshTray() {
  if (!tray) return;
  tray.setContextMenu(buildTrayMenu());
  const working = (local?.runs.size ?? 0) > 0;
  if (IS_MAC) tray.setTitle(working ? ' Working…' : '');
  else tray.setToolTip(working ? 'HopBot · Working…' : 'HopBot');
}

function createTray() {
  // The menu bar tints a black template icon; the Windows taskbar shows the amber one.
  const icon = nativeImage.createFromPath(path.join(ROOT, IS_MAC ? 'assets/trayTemplate.png' : 'assets/tray.png'));
  if (IS_MAC) icon.setTemplateImage(true);
  tray = new Tray(icon);
  tray.setToolTip('HopBot');
  if (!IS_MAC) tray.on('click', showMain); // Windows: click opens, right-click shows the menu
  refreshTray();
}

// --- updates ----------------------------------------------------------------------

/**
 * Release builds check GitHub Releases for a newer version at launch and every
 * six hours, download it in the background, and install it when HopBot quits
 * (the system shows a notification when it's ready). Builds made without a
 * release feed, development runs and HOPBOT_NO_UPDATES=1 skip this.
 */
function startAutoUpdates() {
  if (!app.isPackaged || process.env.HOPBOT_NO_UPDATES) return;
  if (!fs.existsSync(path.join(process.resourcesPath, 'app-update.yml'))) return;
  const { autoUpdater } = updater;
  autoUpdater.logger = null;
  const check = () => autoUpdater.checkForUpdatesAndNotify().catch((error) => console.warn(`[hopbot] update check failed: ${error.message}`));
  check();
  setInterval(check, 6 * 60 * 60 * 1000).unref();
}

function registerHotkey(previous) {
  if (previous) globalShortcut.unregister(previous);
  const accelerator = clientSettings.get().hotkey;
  if (accelerator && !globalShortcut.register(accelerator, toggleMain)) {
    console.warn(`[hopbot] could not register hotkey ${accelerator}`);
  }
}

// --- exec daemon (utility process) for This Mac's shells ------------------------

function startDaemon() {
  daemon = utilityProcess.fork(path.join(ROOT, 'src/daemon/exec-daemon.js'), [], { serviceName: 'HopBot Exec Daemon' });
  daemon.on('message', ({ id, ok, result, error }) => {
    const waiter = daemonRequests.get(id);
    if (!waiter) return;
    daemonRequests.delete(id);
    ok ? waiter.resolve(result) : waiter.reject(new Error(error));
  });
  daemon.on('exit', () => {
    for (const waiter of daemonRequests.values()) waiter.reject(new Error('the command daemon exited'));
    daemonRequests.clear();
    daemon = null;
    if (!quitting) setTimeout(startDaemon, 500);
  });
}

function daemonRequest(payload) {
  if (!daemon) startDaemon();
  const id = crypto.randomUUID();
  return new Promise((resolve, reject) => {
    daemonRequests.set(id, { resolve, reject });
    daemon.postMessage({ id, ...payload });
  });
}

const daemonShell = {
  run: ({ chatId, cwd, command }) => daemonRequest({ type: 'run', chatId, cwd, command }),
  restart: (chatId, cwd) => daemonRequest({ type: 'restart', chatId, cwd }),
  dispose: (chatId) => daemonRequest({ type: 'dispose', chatId }).catch(() => {}),
};

function macComputer() {
  if (!IS_MAC) return null;
  return {
    execute(name, input) {
      if (!computer) computer = new Computer({ helper: new InputHelper(helperPath(ROOT)) });
      return computer.execute(name, input);
    },
  };
}

// --- runtime wiring -------------------------------------------------------------

const RUNTIME_METHODS = new Set();

function active() {
  const runtime = computers.runtime;
  if (!runtime) throw new Error('Not connected to this computer yet.');
  return runtime;
}

function wireRuntimes() {
  const userData = app.getPath('userData');
  local = new HopBotRuntime({
    dataDir: userData,
    secrets: keychainApiKey(userData),
    shell: daemonShell,
    computer: macComputer(),
    host: { kind: 'mac', name: LOCAL.name, label: LOCAL.label }, // kind 'mac': the user's own computer, Mac or PC
    connectorSecrets: keychainConnectorSecrets(userData),
  });
  for (const name of Object.keys(local.methods)) RUNTIME_METHODS.add(name);

  computers = new Computers({ dir: userData, secrets: keychainComputerSecrets(userData), appRoot: ROOT, local });

  local.on('event', ({ channel, payload }) => {
    if (channel === 'computer:active') {
      setComputerMode(Boolean(payload.active));
      return;
    }
    if (channel === 'threads:changed') refreshTray();
    if (channel === 'notify') return notify(payload, 'local');
    // Only this Mac's agents control the screen, so the panel always follows them.
    send(panelWindow, channel, payload);
    if (computers.data.active !== 'local') return;
    if (channel === 'approval:request' && !panelWindow?.isVisible()) showMain();
    send(mainWindow, channel, payload);
  });
  computers.on('event', ({ channel, payload, computerId }) => {
    if (channel === 'notify') return notify(payload, computerId);
    if (channel === 'approval:request') showMain();
    send(mainWindow, channel, payload);
  });
  computers.on('status', (status) => broadcast('connection:status', status));
  computers.restore();
}

// --- IPC ----------------------------------------------------------------------

function permissions() {
  if (!IS_MAC) return { accessibility: true, screen: 'granted' }; // no computer use on Windows yet
  return {
    accessibility: systemPreferences.isTrustedAccessibilityClient(false),
    screen: systemPreferences.getMediaAccessStatus('screen'),
  };
}

function handle(channel, fn) {
  ipcMain.handle(channel, (event, ...args) => {
    if (!event.senderFrame?.url.startsWith(`${ORIGIN}/`)) throw new Error('unauthorized sender');
    return fn(...args);
  });
}

async function captureAndAsk() {
  const wasVisible = mainWindow?.isVisible();
  mainWindow?.hide();
  await new Promise((r) => setTimeout(r, 250));
  try {
    const { png } = await captureScreen();
    showMain();
    broadcast('ui:command', { command: 'attach-image', data: png.toString('base64') });
  } catch (error) {
    if (wasVisible) showMain();
    dialog.showErrorBox('Screen capture failed', String(error.message));
  }
}

function registerIpc() {
  handle('rt:call', (method, params) => {
    if (!RUNTIME_METHODS.has(method)) throw new Error(`unknown method ${method}`);
    const args = Array.isArray(params) ? params : [];
    // The computer-use panel answers this Mac's approvals even while a server is active.
    if (method === 'approvals.respond' && local.approvals.has(args[0])) return local.call(method, args);
    if (method === 'agent.stop' && local.runs.has(args[0])) return local.call(method, args);
    return active().call(method, args);
  });

  // Dictation into the message box, always on this Mac.
  dictation = new Dictation(path.join(ROOT, 'native/bin/hopbot-speech'));
  dictation.on('event', (event) => send(mainWindow, 'dictation:event', event));
  handle('dictation:start', (locale) => dictation.start(locale));

  // Connected apps: open the sign-in page and hand the code back to the runtime that asked.
  oauthLoopback = new OAuthLoopback((url) => shell.openExternal(url));
  handle('connectors:authorize', (authUrl) => oauthLoopback.authorize(authUrl, active()));
  handle('dictation:stop', () => dictation.stop());
  handle('dictation:cancel', () => dictation.cancel());
  handle('dictation:open-settings', (kind) => {
    const pane = kind === 'microphone' ? 'Privacy_Microphone' : 'Privacy_SpeechRecognition';
    return shell.openExternal(`x-apple.systempreferences:com.apple.preference.security?${pane}`);
  });

  handle('client:get', () => ({ ...clientSettings.get(), permissions: permissions() }));
  handle('client:update', (patch) => {
    const previous = clientSettings.get().hotkey;
    const next = clientSettings.update(patch ?? {});
    if (next.hotkey !== previous) registerHotkey(previous);
    return next;
  });

  handle('local:choose-workspace', async () => {
    const runtime = active();
    const { settings } = await runtime.call('state.get');
    const result = await dialog.showOpenDialog(mainWindow, { properties: ['openDirectory', 'createDirectory'], defaultPath: settings.workspace });
    if (result.canceled || !result.filePaths[0]) return settings;
    return runtime.call('settings.update', [{ workspace: result.filePaths[0] }]);
  });

  handle('agents:confirm-delete', async (id) => {
    const runtime = active();
    const { agent } = await runtime.call('agents.details', [id]);
    const { response } = await dialog.showMessageBox(mainWindow, {
      type: 'warning',
      buttons: ['Delete', 'Cancel'],
      defaultId: 1,
      cancelId: 1,
      message: `Delete ${agent.name}?`,
      detail: 'This deletes the agent with its conversation, memories, skills and documents. Files in its workspace folder are kept. This can’t be undone.',
    });
    if (response !== 0) return false;
    await runtime.call('agents.delete', [id]);
    return true;
  });

  // Files agents handed over with send_to_user. Saved copies are remembered so
  // "Show in Finder" only ever reveals a file HopBot itself wrote.
  const savedFiles = new Set();
  // iPhone photos (HEIC) for attachments: Chromium and nativeImage can't decode
  // them, so macOS's own converter (sips) turns them into JPEG in a private temp folder.
  handle('images:to-jpeg', async (data) => {
    if (typeof data !== 'string' || data.length > 70 * 1024 * 1024) throw new Error('image too large');
    const dir = fs.mkdtempSync(path.join(app.getPath('temp'), 'hopbot-heic-'));
    try {
      const input = path.join(dir, 'in.heic');
      const output = path.join(dir, 'out.jpg');
      fs.writeFileSync(input, Buffer.from(data, 'base64'), { mode: 0o600 });
      await new Promise((resolve, reject) => execFile('/usr/bin/sips', ['-s', 'format', 'jpeg', input, '--out', output], { timeout: 30_000 }, (error) => (error ? reject(error) : resolve())));
      return fs.readFileSync(output).toString('base64');
    } finally {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });
  handle('files:save', async (agentId, file) => {
    const runtime = active();
    const info = await runtime.call('files.stat', [agentId, file]);
    const result = await dialog.showSaveDialog(mainWindow, { defaultPath: path.join(app.getPath('downloads'), safeName(info.name)) });
    if (result.canceled || !result.filePath) return null;
    await download(runtime, agentId, file, result.filePath);
    savedFiles.add(result.filePath);
    return { path: result.filePath };
  });
  handle('files:open', async (agentId, file) => {
    const runtime = active();
    const info = await runtime.call('files.stat', [agentId, file]);
    if (!canOpen(info.name)) throw new Error(`HopBot doesn't open ${path.extname(info.name) || 'this kind of'} files directly. Save it, then open it yourself if you trust it.`);
    // On This Mac the file is already here; from a server it's copied into a cache first.
    const local = runtime === computers.local ? info.path : (await cached(runtime, path.join(app.getPath('userData'), 'Shared files'), computers.data.active, agentId, file)).local;
    const failure = await shell.openPath(local);
    if (failure) throw new Error(failure);
    return true;
  });
  handle('files:reveal', async (agentId, file, savedPath) => {
    if (savedPath) {
      if (!savedFiles.has(savedPath)) throw new Error('unknown file');
      shell.showItemInFolder(savedPath);
      return true;
    }
    const runtime = active();
    if (runtime !== computers.local) throw new Error('This file is on another computer. Save it to this Mac first.');
    shell.showItemInFolder((await runtime.call('files.stat', [agentId, file])).path);
    return true;
  });

  handle('agents:import-skills', async (id) => {
    const result = await dialog.showOpenDialog(mainWindow, {
      title: 'Import skills',
      message: 'Choose Markdown files with how-tos, such as SKILL.md.',
      properties: ['openFile', 'multiSelections'],
      filters: [{ name: 'Markdown', extensions: ['md', 'markdown', 'txt'] }],
    });
    if (result.canceled) return [];
    const added = [];
    for (const file of result.filePaths) {
      if (fs.statSync(file).size > LIMITS.skillChars * 4) throw new Error(`${path.basename(file)} is too long for a skill.`);
      // A SKILL.md without a name takes its folder's name, e.g. article-writer.
      const base = path.basename(file, path.extname(file));
      const fallback = /^skill$/i.test(base) ? path.basename(path.dirname(file)).replace(/[-_]+/g, ' ') : base;
      const skill = parseSkillFile(fs.readFileSync(file, 'utf8'), fallback);
      added.push(await active().call('agents.saveSkill', [id, skill]));
    }
    return added;
  });

  handle('agents:add-docs', async (id) => {
    const result = await dialog.showOpenDialog(mainWindow, {
      title: 'Add documents',
      properties: ['openFile', 'multiSelections'],
      filters: [{ name: 'Text documents', extensions: DOC_EXTENSIONS.map((e) => e.slice(1)) }],
    });
    if (result.canceled) return [];
    const added = [];
    for (const file of result.filePaths) {
      if (fs.statSync(file).size > LIMITS.docBytes) throw new Error(`${path.basename(file)} is larger than ${LIMITS.docBytes / 1024} KB.`);
      added.push(await active().call('agents.addDoc', [id, { name: path.basename(file), content: fs.readFileSync(file, 'utf8') }]));
    }
    return added;
  });

  handle('agents:menu', async (id) => {
    const runtime = active();
    const { agents, sections } = await runtime.call('agents.list');
    const target = agents.find((a) => a.id === id);
    if (!target) return;
    const update = (fields) => runtime.call('agents.update', [id, fields]).catch((e) => dialog.showErrorBox('Couldn’t update the agent', e.message));
    Menu.buildFromTemplate([
      { label: target.pinned ? 'Unpin' : 'Pin to Top', click: () => update({ pinned: !target.pinned }) },
      {
        label: 'Move to Section',
        submenu: [
          ...sections.map((s) => ({ label: s.name, type: 'radio', checked: !target.pinned && target.section === s.id, click: () => update({ section: s.id, pinned: false }) })),
          ...(sections.length ? [{ type: 'separator' }] : []),
          { label: 'No Section', type: 'radio', checked: !target.pinned && !target.section, click: () => update({ section: null, pinned: false }) },
          { label: 'New Section…', click: () => broadcast('ui:command', { command: 'new-section', agentId: id }) },
        ],
      },
      { type: 'separator' },
      { label: 'Show Details', click: () => broadcast('ui:command', { command: 'show-details', agentId: id }) },
      ...(target.primary ? [] : [{ type: 'separator' }, { label: `Delete ${target.name}…`, click: () => broadcast('ui:command', { command: 'delete-agent', agentId: id }) }]),
    ]).popup({ window: mainWindow });
  });

  handle('sections:menu', async (id) => {
    const runtime = active();
    const { sections } = await runtime.call('agents.list');
    if (!sections.some((s) => s.id === id)) return;
    Menu.buildFromTemplate([
      { label: 'Rename Section…', click: () => broadcast('ui:command', { command: 'rename-section', sectionId: id }) },
      { label: 'Delete Section', click: () => runtime.call('sections.delete', [id]) },
    ]).popup({ window: mainWindow });
  });

  handle('screen:capture', async () => {
    mainWindow?.hide();
    await new Promise((r) => setTimeout(r, 250));
    try {
      const { png } = await captureScreen();
      return png.toString('base64');
    } finally {
      showMain();
    }
  });

  handle('permissions:get', () => permissions());
  handle('permissions:request', (kind) => {
    if (!IS_MAC) return permissions();
    if (kind === 'accessibility') {
      systemPreferences.isTrustedAccessibilityClient(true);
      shell.openExternal('x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility');
    } else if (kind === 'screen') {
      shell.openExternal('x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture');
    }
    return permissions();
  });

  handle('window:show-main', () => showMain());
  handle('window:is-full-screen', () => Boolean(mainWindow?.isFullScreen()));
  handle('window:set-full-screen', (on) => {
    if (typeof on !== 'boolean') throw new Error('expected true or false');
    mainWindow?.setFullScreen(on);
    return on;
  });
  handle('shell:open-external', (url) => {
    if (typeof url === 'string' && /^https?:\/\//.test(url)) shell.openExternal(url);
  });
  handle('clipboard:write', (text) => {
    if (typeof text === 'string' && text.length <= 4096) clipboard.writeText(text);
  });

  // --- the server's screen (Computer tab) ---
  const screenCall = (method, args = []) => {
    if (computers.data.active === 'local') throw new Error('This Mac has no server screen to show.');
    return active().call(method, args);
  };
  // Each agent has its own screen on a server; every call names the agent.
  const agentParam = (agentId) => {
    if (typeof agentId !== 'string' || !/^[A-Za-z0-9-]{1,64}$/.test(agentId)) throw new Error('unknown agent');
    return agentId;
  };
  handle('screen:state', (agentId) => screenCall('screen.state', [agentParam(agentId)]));
  handle('screen:start', (agentId) => screenCall('screen.start', [agentParam(agentId)]));
  handle('screen:open', async (mode, agentId) => {
    const base = computers.screenOrigin();
    if (!base) throw new Error('Not connected to the server yet.');
    const { ticket } = await screenCall('screen.ticket', [mode === 'control' ? 'control' : 'view', agentParam(agentId)]);
    return {
      url: `${base}/screen?mode=${mode === 'control' ? 'control' : 'view'}&ticket=${encodeURIComponent(ticket)}`,
      // A new address (the tunnel reconnected) needs a new frame for its CSP.
      frame: `app://screen/screen.html?at=${encodeURIComponent(base)}`,
    };
  });
  handle('screen:take-control', (agentId) => screenCall('screen.takeControl', [agentParam(agentId)]));
  handle('screen:release-control', (agentId) => screenCall('screen.releaseControl', [agentParam(agentId)]));

  // --- computers (the Add-a-computer wizard) ---
  handle('computers:list', () => computers.list());
  handle('computers:activate', (id) => computers.activate(id));
  handle('computers:probe', (target) => computers.probe(target ?? {}));
  handle('computers:new-key', () => computers.newKey());
  handle('computers:choose-key', async (passphrase) => {
    const result = await dialog.showOpenDialog(mainWindow, {
      title: 'Choose your SSH private key',
      defaultPath: path.join(app.getPath('home'), '.ssh'),
      properties: ['openFile', 'showHiddenFiles'],
      message: 'Pick a private key such as id_ed25519 (not the .pub file).',
    });
    if (result.canceled || !result.filePaths[0]) return null;
    const file = result.filePaths[0];
    if (file.endsWith('.pub')) throw new Error('That is the public half. Choose the file without .pub.');
    if (fs.statSync(file).size > 64 * 1024) throw new Error('That file is too large to be an SSH key.');
    return { ...computers.importKey(fs.readFileSync(file, 'utf8'), passphrase), file: path.basename(file) };
  });
  handle('computers:install', (request) => computers.install(request ?? {}, (step) => broadcast('computers:progress', step)));
  handle('computers:add-direct', (request) => computers.addDirect(request ?? {}));
  handle('computers:update', (id) => computers.update(id, (step) => broadcast('computers:progress', step)));
  handle('computers:logs', (id) => computers.logs(id));
  // Pair a phone. The pairing code holds the access token, so the window gets only its QR picture.
  handle('computers:phone-setup', (id) => computers.phoneSetup(id));
  handle('computers:phone-serve', (id) => computers.enablePhoneServe(id));
  handle('computers:phone-tailscale', (id, step) => computers.phoneTailscale(id, ['status', 'install', 'login'].includes(step) ? step : 'status'));
  handle('computers:phone-qr', (id, url) => {
    const { svg, url: clean } = computers.phonePairing(id, url);
    return { svg, url: clean };
  });
  handle('computers:phone-copy', (id, url) => {
    clipboard.writeText(computers.phonePairing(id, url).code);
    return true;
  });
  handle('computers:phone-check', (id, url) => computers.checkPhoneUrl(id, url));
  handle('computers:remove', async (id) => {
    const { computers: list } = computers.list();
    const target = list.find((c) => c.id === id);
    if (!target) return computers.list();
    const buttons = target.kind === 'ssh' ? ['Remove from HopBot', 'Remove and Uninstall from Server', 'Cancel'] : ['Remove from HopBot', 'Cancel'];
    const { response } = await dialog.showMessageBox(mainWindow, {
      type: 'warning',
      buttons,
      defaultId: buttons.length - 1,
      cancelId: buttons.length - 1,
      message: `Remove ${target.name}?`,
      detail:
        target.kind === 'ssh'
          ? 'Removing only forgets the connection; the server and its agents keep running. Uninstalling also stops HopBot on the server and deletes its agents, conversations and memories there.'
          : 'This forgets the connection. The server and its agents keep running.',
    });
    if (response === buttons.length - 1) return computers.list();
    return computers.remove(id, { uninstallServer: target.kind === 'ssh' && response === 1 });
  });
}

// --- lifecycle ----------------------------------------------------------------

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on('second-instance', showMain);

  app.whenReady().then(async () => {
    clientSettings = loadClientSettings(app.getPath('userData'));
    // Development runs show Electron's icon in the Dock; show HopBot's (release builds have it built in).
    if (IS_MAC && !app.isPackaged) app.dock?.setIcon(path.join(ROOT, 'build/icon.png'));
    wireRuntimes();
    registerProtocol();
    registerIpc();
    startDaemon();
    createMainWindow();

    if (smokeOutput) {
      // Test hook: render the main window, save a screenshot, quit.
      mainWindow.webContents.once('did-finish-load', async () => {
        await new Promise((r) => setTimeout(r, smokeDelay));
        const image = await mainWindow.webContents.capturePage();
        fs.writeFileSync(smokeOutput, image.toPNG());
        quitting = true;
        app.quit();
      });
      return;
    }

    createPanelWindow();
    createTray();
    registerHotkey();
    startAutoUpdates();
  });

  app.on('activate', showMain);
  app.on('before-quit', () => {
    quitting = true;
    local?.dispose();
    computers?.dispose();
  });
  app.on('will-quit', () => {
    globalShortcut.unregisterAll();
    computer?.dispose();
    daemon?.kill();
    dictation?.dispose();
    oauthLoopback?.dispose();
  });
  app.on('window-all-closed', () => {
    // Stay alive in the menu bar.
  });
}
