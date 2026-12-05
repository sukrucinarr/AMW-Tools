// The server-screen viewer. It runs noVNC in its own origin (app://screen) inside
// a sandboxed frame in the agent's Computer tab, with no preload and no access to
// HopBot's APIs; its CSP lets it connect only to the active server's /screen.
// The HopBot window tells it what to do with postMessage:
//   { type: 'connect', url, mode: 'view'|'control' }   url carries a one-time ticket
//   { type: 'pause' }                                    keep the last frame, disconnect
//   { type: 'focus' }                                    take the keyboard (control mode)
// and it reports back { type: 'status', state, clean }, { type: 'view-click' },
// { type: 'escape' } (Esc while watching, so the full-window stage can close) and,
// in control mode, { type: 'clipboard', text } when the server's clipboard changes.
import RFB from './novnc/core/rfb.js';

const PARENT = 'app://hopbot';
const XK = { control: 0xffe3, shift: 0xffe1, v: 0x76 };
const screenEl = document.getElementById('screen');
const still = document.getElementById('still');
let rfb = null;
let mode = 'view';
let snapshotTimer = null;

const post = (message) => window.parent.postMessage(message, PARENT);

/** Keeps the last frame, so a reconnect or pause shows it instead of black. */
function snapshot() {
  const canvas = screenEl.querySelector('canvas');
  if (!canvas?.width) return;
  try {
    still.src = canvas.toDataURL('image/jpeg', 0.7);
  } catch {
    // nothing drawn yet
  }
}

function teardown() {
  clearInterval(snapshotTimer);
  if (!rfb) return;
  const old = rfb;
  rfb = null;
  old.removeEventListener('disconnect', onDisconnect);
  old.disconnect();
  still.hidden = !still.src;
}

function onDisconnect(event) {
  clearInterval(snapshotTimer);
  rfb = null;
  still.hidden = !still.src;
  post({ type: 'status', state: 'disconnected', clean: Boolean(event.detail?.clean) });
}

function connect(url, nextMode) {
  if (rfb) {
    snapshot();
    teardown();
  }
  mode = nextMode === 'control' ? 'control' : 'view';
  document.body.classList.toggle('view', mode === 'view');
  post({ type: 'status', state: 'connecting' });
  rfb = new RFB(screenEl, url, { shared: true });
  rfb.scaleViewport = true;
  rfb.resizeSession = false; // never change the server's resolution
  rfb.viewOnly = mode !== 'control';
  rfb.focusOnClick = mode === 'control';
  rfb.qualityLevel = 6;
  rfb.compressionLevel = 2;
  rfb.background = '#0b0d11';
  rfb.addEventListener('connect', () => {
    still.hidden = true;
    post({ type: 'status', state: 'connected', mode });
    if (mode === 'control') rfb.focus();
    snapshotTimer = setInterval(snapshot, 5_000);
  });
  rfb.addEventListener('disconnect', onDisconnect);
  rfb.addEventListener('securityfailure', () => post({ type: 'status', state: 'disconnected', clean: false }));
  rfb.addEventListener('clipboard', (event) => {
    if (mode === 'control' && document.visibilityState === 'visible') post({ type: 'clipboard', text: String(event.detail.text ?? '') });
  });
}

window.addEventListener('message', (event) => {
  if (event.origin !== PARENT || event.source !== window.parent) return;
  const message = event.data ?? {};
  if (message.type === 'connect' && typeof message.url === 'string' && /^wss?:\/\//.test(message.url)) connect(message.url, message.mode);
  else if (message.type === 'focus') {
    if (mode === 'control') rfb?.focus();
  } else if (message.type === 'pause') {
    snapshot();
    teardown();
  }
});

// Capture phase: noVNC handles (and stops) pointer events on its canvas.
screenEl.addEventListener(
  'pointerdown',
  () => {
    if (mode !== 'control') post({ type: 'view-click' });
  },
  true,
);

// Mac shortcuts on a Linux screen: Cmd+C/V/X/A/Z/… become Ctrl+…. noVNC would
// send Cmd as Alt, so the Command key itself never reaches the server.
function sendCtrl(keysym, code) {
  rfb.sendKey(XK.control, 'ControlLeft', true);
  rfb.sendKey(keysym, code);
  rfb.sendKey(XK.control, 'ControlLeft', false);
}

window.addEventListener(
  'keydown',
  (event) => {
    // While watching, Esc belongs to HopBot (it closes the full-window stage). In
    // control mode every key, Esc included, goes to the server.
    if (mode !== 'control' && event.key === 'Escape') post({ type: 'escape' });
    if (mode !== 'control' || !rfb) return;
    if (event.key === 'Meta') {
      event.stopImmediatePropagation();
      event.preventDefault();
      return;
    }
    if (!event.metaKey || event.ctrlKey || event.altKey) return;
    event.stopImmediatePropagation();
    // Cmd+V: let the browser paste, so the 'paste' handler below gets the text.
    if (event.code === 'KeyV') return;
    event.preventDefault();
    if (/^Key[A-Z]$/.test(event.code) || /^Digit\d$/.test(event.code)) {
      const ch = event.code.at(-1).toLowerCase();
      sendCtrl(ch.charCodeAt(0), event.code);
    }
  },
  true,
);
window.addEventListener(
  'keyup',
  (event) => {
    if (mode === 'control' && (event.key === 'Meta' || event.metaKey)) {
      event.stopImmediatePropagation();
      event.preventDefault();
    }
  },
  true,
);

document.addEventListener('paste', (event) => {
  if (mode !== 'control' || !rfb) return;
  event.preventDefault();
  const text = event.clipboardData?.getData('text/plain') ?? '';
  if (!text) return;
  rfb.clipboardPasteFrom(text);
  // Give the server a moment to take the new clipboard, then paste there.
  setTimeout(() => rfb && sendCtrl(XK.v, 'KeyV'), 60);
});

document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'hidden') snapshot();
});

post({ type: 'ready' });
