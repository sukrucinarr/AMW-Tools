// The open agent's own screen on the server, in the agent details' Computer tab.
// Each agent on a server has its own screen (started when it first uses the
// computer, or with Start screen here), so switching agents switches screens.
// noVNC runs in a sandboxed frame from app://screen (see src/screen/screen.js);
// this window only hands it a one-time URL and reacts to what it reports.
// Watching is the default; Take control asks the server for that screen's
// desktop lease and reconnects with input allowed.
//
// Expand turns the same card into a stage that fills the whole window (top bar,
// the screen scaled to fit, a compact composer); Minimize or Esc turns it back.
// The card is restyled in place: moving the frame in the DOM would reload it and
// drop the stream.
const $ = (id) => document.getElementById(id);
const FRAME_ORIGIN = 'app://screen';
const SHOT_WIDTH = 1280; // the agents' screenshot space (computer-use coordinates)
const SHOT_HEIGHT = 800;
const CLICKS = new Set(['left_click', 'right_click', 'middle_click', 'double_click', 'triple_click', 'left_click_drag']);

const ICON_EXPAND = '<path d="M3.5 8V3.5H8M12 3.5h4.5V8M16.5 12v4.5H12M8 16.5H3.5V12"/>';
const ICON_MINIMIZE = '<path d="M8 3.5V8H3.5M16.5 8H12V3.5M12 16.5V12h4.5M3.5 12H8v4.5"/>';
const ICON_OS_FULL = '<rect x="2.5" y="4" width="15" height="12" rx="2"/><path d="M7 8V6.5h1.5M13 8V6.5h-1.5M7 12v1.5h1.5M13 12v1.5h-1.5"/>';

/**
 * @param {object} deps
 * @param {() => { id: string, name: string, running: boolean } | null} deps.currentAgent  the agent whose details are open
 * @param {(text: string) => Promise<void>} deps.sendToAgent  sends a message to that agent's thread
 */
export function initScreenView({ api, el, svg, ICONS, cleanError, agentName, currentAgent, sendToAgent }) {
  const card = $('screen-card');
  let available = false; // the active computer is a server with a screen
  let visible = false; // the Computer tab is showing and the window is visible
  let mode = 'view'; // 'view' | 'control'
  let status = 'idle'; // idle | connecting | live | paused | asleep | unreachable
  let detail = '';
  let screen = null; // the server's screen.state
  let serverName = '';
  let insecure = false;
  let attempt = 0;
  let retryTimer = null;
  let retryMs = 1000;
  let frameSrc = null;
  let frameReady = null;
  let hintTimer = null;
  let cursorTimer = null;
  let full = false; // the stage fills the window
  let osFullByStage = false; // the stage put the window in macOS full screen
  let attention = 0; // approvals and questions waiting in the conversation
  let stageWanted = false; // asked for before the server's screen was known
  let viewing = null; // the agent whose screen this shows

  // --- DOM (built once; the frame must never be moved, or it reloads) ---------------
  const frame = el('iframe', { class: 'screen-frame-view', sandbox: 'allow-scripts allow-same-origin', title: 'Server screen', referrerpolicy: 'no-referrer' });
  const cursor = el('div', { class: 'agent-cursor', hidden: true }, svg(ICONS.pointer), el('span', { class: 'agent-cursor-name' }));
  const ripple = el('div', { class: 'agent-ripple', hidden: true });
  const overlayState = el('div', { class: 'screen-state', hidden: true });
  const hint = el('div', { class: 'screen-hint', hidden: true, text: 'Take control to click and type' });
  const stage = el('div', { class: 'screen-stage' }, frame, el('div', { class: 'screen-overlay' }, cursor, ripple), overlayState, hint);
  const modeLine = el('div', { class: 'screen-mode' });
  const controlButton = el('button', { class: 'btn small primary', type: 'button', onclick: () => (mode === 'control' ? giveBack() : takeControl()) });
  const expandButton = el('button', { class: 'icon-button screen-expand', type: 'button', title: 'Fill the window with the screen', onclick: () => openStage() }, svg(ICON_EXPAND));
  const osFullButton = el('button', { class: 'icon-button screen-os-full', type: 'button', onclick: () => toggleOsFullScreen() }, svg(ICON_OS_FULL));
  const minimizeButton = el('button', { class: 'btn small screen-minimize', type: 'button', title: 'Back to the Computer tab (Esc)', onclick: () => closeStage() }, svg(ICON_MINIMIZE), 'Minimize');
  const who = el('span', { class: 'screen-who' });
  const attentionChip = el('button', { class: 'screen-attention', type: 'button', hidden: true, onclick: () => closeStage() });
  const banner = el('div', { class: 'screen-banner', hidden: true });
  const note = el('p', { class: 'muted screen-note' });
  const composerInput = el('input', { class: 'screen-composer-input', type: 'text', maxlength: '8000', autocomplete: 'off', 'aria-label': 'Message the agent' });
  const composerSend = el('button', { class: 'send', type: 'submit', title: 'Send (Enter)' }, svg('<path d="M10 16V4M5 9l5-5 5 5"/>'));
  const composerNote = el('span', { class: 'screen-composer-note' });
  const composer = el('form', { class: 'screen-composer', onsubmit: (event) => { event.preventDefault(); sendFromStage(); } }, composerInput, composerSend, composerNote);
  composerInput.addEventListener('input', () => renderComposer());
  card.replaceChildren(
    el('div', { class: 'screen-bar' }, modeLine, who, attentionChip, el('div', { class: 'screen-actions' }, expandButton, osFullButton, controlButton, minimizeButton)),
    el('div', { class: 'screen-fit' }, stage),
    banner,
    composer,
    note,
  );

  // --- talking to the frame ------------------------------------------------------------

  window.addEventListener('message', (event) => {
    if (event.origin !== FRAME_ORIGIN || event.source !== frame.contentWindow) return;
    const message = event.data ?? {};
    if (message.type === 'ready') frameReady?.resolve();
    else if (message.type === 'status') onFrameStatus(message);
    else if (message.type === 'view-click') showHint();
    else if (message.type === 'escape' && full && mode !== 'control') closeStage();
    else if (message.type === 'clipboard' && mode === 'control' && typeof message.text === 'string' && message.text.length <= 4096) api.ui.copy(message.text);
  });

  const toFrame = (message) => frame.contentWindow?.postMessage(message, FRAME_ORIGIN);

  function loadFrame(src) {
    if (src === frameSrc) return frameReady.promise;
    frameSrc = src;
    let resolve;
    const promise = new Promise((r) => (resolve = r));
    frameReady = { promise, resolve };
    frame.src = src;
    return promise;
  }

  function onFrameStatus({ state, clean }) {
    if (state === 'connected') {
      clearTimeout(retryTimer);
      retryMs = 1000;
      setStatus('live');
    } else if (state === 'disconnected') {
      // Already reconnecting (e.g. after Give back), or not meant to be connected.
      if (!visible || !available || status !== 'live') return;
      // The stream dropped or the lease ended: reconnect with a fresh ticket.
      setStatus('connecting');
      scheduleRetry(clean ? 300 : null);
    }
  }

  // --- connecting ------------------------------------------------------------------------

  function scheduleRetry(delay = null) {
    clearTimeout(retryTimer);
    const wait = delay ?? retryMs;
    if (delay === null) retryMs = Math.min(retryMs * 2, 15_000);
    retryTimer = setTimeout(() => connect(), wait);
  }

  async function connect() {
    clearTimeout(retryTimer);
    viewing = currentAgent()?.id ?? null;
    if (!visible || !available || !viewing) return;
    const id = ++attempt;
    if (status !== 'asleep' && status !== 'unreachable' && status !== 'off') setStatus('connecting');
    try {
      screen = await api.screen.state(viewing);
      if (id !== attempt) return;
      renderChrome();
      if (!screen.available) return setStatus('unavailable');
      if (screen.display?.state === 'off') {
        toFrame({ type: 'pause' });
        return setStatus('off'); // a state event brings it back when the agent starts its screen
      }
      if (screen.display?.state !== 'running') {
        setStatus('asleep', screen.display?.state === 'starting' ? 'Starting the screen…' : screen.display?.error ?? '');
        return scheduleRetry();
      }
      if (mode === 'control' && !screen.lease) mode = 'view';
      setStatus('connecting');
      const { url, frame: src } = await api.screen.open(mode, viewing);
      if (id !== attempt) return;
      await loadFrame(src);
      if (id !== attempt || !visible) return;
      toFrame({ type: 'connect', url, mode });
      if (mode === 'control' && full) frame.focus();
    } catch (error) {
      if (id !== attempt) return;
      setStatus('unreachable', cleanError(error));
      scheduleRetry();
    }
  }

  function pause() {
    clearTimeout(retryTimer);
    attempt++;
    if (status === 'live' || status === 'connecting') toFrame({ type: 'pause' });
    if (available) setStatus('paused');
  }

  // --- take control / give back ----------------------------------------------------------

  async function startScreen() {
    if (!viewing) return;
    setStatus('asleep', 'Starting the screen…');
    try {
      screen = await api.screen.start(viewing);
      retryMs = 1000;
      connect();
    } catch (error) {
      setStatus('unreachable', cleanError(error));
    }
  }

  async function takeControl() {
    controlButton.disabled = true;
    try {
      screen = await api.screen.takeControl(viewing);
      mode = 'control';
      renderChrome();
      await connect();
    } catch (error) {
      showBanner(cleanError(error), 'warn');
    } finally {
      controlButton.disabled = false;
    }
  }

  async function giveBack() {
    controlButton.disabled = true;
    mode = 'view';
    try {
      screen = await api.screen.releaseControl(viewing);
    } catch {
      // the server ends the lease anyway when this app disconnects
    } finally {
      controlButton.disabled = false;
      renderChrome();
      connect();
    }
  }

  // --- rendering ---------------------------------------------------------------------------

  function setStatus(next, text = '') {
    status = next;
    detail = text;
    card.dataset.status = next;
    const owner = (viewing && agentName(viewing)) || 'This agent';
    const messages = {
      off: [`${owner}’s screen is off`, `It starts when ${owner} uses the computer, and stops after a while unused. Its browser keeps its sign-ins.`],
      connecting: ['Connecting to the screen…', ''],
      paused: ['Screen paused', 'It resumes when you come back to this tab.'],
      asleep: ['The screen is asleep', detail || 'The server’s display isn’t running right now. HopBot keeps trying.'],
      unreachable: ['Can’t reach the screen', detail],
      unavailable: [`${serverName || 'This server'} has no screen`, 'Add the server again with “Set up a screen for computer use” checked (its agents are kept), or run the desktop Docker image.'],
    };
    const shown = messages[next];
    overlayState.hidden = !shown;
    if (shown) {
      overlayState.replaceChildren(
        ...[
          el('b', { text: shown[0] }),
          shown[1] ? el('span', { text: shown[1] }) : null,
          next === 'unreachable' || next === 'asleep' ? el('button', { class: 'btn small', type: 'button', onclick: () => { retryMs = 1000; connect(); }, text: 'Retry' }) : null,
          next === 'off' ? el('button', { class: 'btn small primary', type: 'button', onclick: () => startScreen(), text: 'Start screen' }) : null,
        ].filter(Boolean),
      );
    }
    renderChrome();
  }

  function renderChrome() {
    const inControl = mode === 'control';
    const owner = (viewing && agentName(viewing)) || 'the agent';
    modeLine.replaceChildren(
      svg(inControl ? ICONS.pointer : ICONS.eye),
      inControl ? el('span', { text: 'You’re in control' }) : el('span', {}, 'Watching ', el('b', { text: `${owner}’s screen` })),
    );
    modeLine.classList.toggle('control', inControl);
    controlButton.textContent = inControl ? 'Give back' : 'Take control';
    controlButton.classList.toggle('primary', !inControl);
    controlButton.hidden = !available || status === 'unavailable' || status === 'off';
    const someoneElse = screen?.lease && !inControl;
    controlButton.disabled = Boolean(someoneElse);
    if (inControl) showBanner(`You’re in control. ${owner} is paused on its screen until you give it back.`, 'control');
    else if (someoneElse) showBanner('Someone is controlling this screen from another HopBot app.', 'warn');
    else if (currentAgent()?.running && status === 'live') showBanner(`${owner} is using its screen`, 'agent');
    else banner.hidden = true;
    // On the stage the same news sits in the top bar.
    who.textContent = banner.hidden ? `${owner}’s own screen on ${serverName || 'the server'}` : inControl ? `${owner} is paused until you give it back.` : banner.textContent;
    who.className = `screen-who ${banner.hidden ? '' : banner.className.replace('screen-banner', '').trim()}`;
    expandButton.hidden = full || !available || status === 'unavailable';
    osFullButton.hidden = !full;
    minimizeButton.hidden = !full;
    attentionChip.hidden = !full || attention === 0;
    attentionChip.textContent = attention === 1 ? '1 request needs you · Minimize' : `${attention} requests need you · Minimize`;
    note.textContent = [
      `Each agent on ${serverName || 'this server'} has its own screen and browser; files are shared.${screen?.max ? ` Up to ${screen.max} screens run at once; idle ones stop.` : ''}`,
      insecure ? 'This server was added by a plain http:// address, so the screen travels unencrypted unless the network is private (Tailscale, a VPN).' : '',
    ].filter(Boolean).join(' ');
  }

  function showBanner(text, kind) {
    banner.hidden = false;
    banner.className = `screen-banner ${kind}`;
    banner.textContent = text;
  }

  function showHint() {
    if (mode === 'control') return;
    hint.hidden = false;
    clearTimeout(hintTimer);
    hintTimer = setTimeout(() => (hint.hidden = true), 2500);
  }

  // --- the full-window stage ------------------------------------------------------------

  function openStage() {
    if (full) return;
    if (!available) {
      stageWanted = true;
      return;
    }
    full = true;
    card.classList.add('full');
    document.body.classList.add('stage-open');
    renderChrome();
    renderComposer();
    // Keys go to the server while you're in control; otherwise Esc closes the stage.
    if (mode === 'control') {
      frame.focus();
      toFrame({ type: 'focus' });
    } else {
      minimizeButton.focus();
    }
  }

  function closeStage() {
    if (!full) return;
    full = false;
    card.classList.remove('full');
    document.body.classList.remove('stage-open');
    if (osFullByStage) {
      osFullByStage = false;
      api.ui.setFullScreen(false).catch(() => {});
    }
    renderChrome();
    expandButton.focus();
  }

  async function toggleOsFullScreen() {
    const now = await api.ui.isFullScreen();
    const next = !now;
    osFullByStage = next;
    await api.ui.setFullScreen(next);
  }

  function renderOsFullScreen(isFull) {
    osFullButton.title = isFull ? 'Exit full screen' : 'Make HopBot full screen';
    osFullButton.classList.toggle('on', Boolean(isFull));
    document.body.classList.toggle('os-full', Boolean(isFull));
    if (!isFull) osFullByStage = false;
  }

  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && full && mode !== 'control' && !document.querySelector('dialog[open]')) {
      event.preventDefault();
      closeStage();
    }
  });

  async function sendFromStage() {
    const text = composerInput.value;
    if (!text.trim()) return;
    composerSend.disabled = true;
    try {
      await sendToAgent(text);
      composerInput.value = '';
      composerNote.textContent = '';
    } catch (error) {
      composerNote.textContent = cleanError(error);
    } finally {
      renderComposer();
    }
  }

  function renderComposer() {
    const agent = currentAgent();
    composerInput.placeholder = agent ? `Message ${agent.name}…` : 'Message the agent…';
    composerInput.disabled = !agent;
    composerSend.disabled = !agent || agent.running || !composerInput.value.trim();
    if (agent?.running && !composerNote.textContent) composerNote.textContent = `${agent.name} is working…`;
    else if (!agent?.running && composerNote.textContent.endsWith('is working…')) composerNote.textContent = '';
  }

  /** Draws where an agent just acted, in the 1280x800 screenshot space. */
  function showAction({ agentId, name, x, y }) {
    if (!available || x === null || x === undefined || agentId !== viewing) return;
    const left = `${(x / SHOT_WIDTH) * 100}%`;
    const top = `${(y / SHOT_HEIGHT) * 100}%`;
    cursor.hidden = false;
    cursor.style.left = left;
    cursor.style.top = top;
    cursor.querySelector('.agent-cursor-name').textContent = agentName(agentId) ?? 'Agent';
    if (CLICKS.has(name)) {
      ripple.hidden = false;
      ripple.style.left = left;
      ripple.style.top = top;
      ripple.classList.remove('go');
      void ripple.offsetWidth; // restart the animation
      ripple.classList.add('go');
    }
    clearTimeout(cursorTimer);
    cursorTimer = setTimeout(() => (cursor.hidden = true), 10_000);
  }

  // --- what app.js calls ------------------------------------------------------------------

  api.screen.onState((next) => {
    if (!available || !next.agentId || next.agentId !== viewing) return;
    const wasRunning = screen?.display?.state === 'running';
    screen = next;
    let reconnect = !wasRunning && next.display?.state === 'running';
    if (wasRunning && next.display?.state === 'off' && visible) {
      toFrame({ type: 'pause' });
      setStatus('off'); // stopped after being idle, or to make room
    }
    if (mode === 'control' && !next.lease) {
      mode = 'view'; // the lease ended (idle, or released elsewhere): back to watching
      reconnect = true;
    }
    if (reconnect && visible) connect();
    renderChrome();
  });
  api.screen.onAction(showAction);
  api.ui.onFullScreen(renderOsFullScreen);
  api.ui.isFullScreen().then(renderOsFullScreen, () => {});

  return {
    /** The active computer changed (or reconnected). */
    async setContext({ host, computer }) {
      const nowAvailable = host?.kind === 'server' && Boolean(host?.computerTools);
      serverName = computer?.name ?? host?.name ?? '';
      insecure = computer?.kind === 'direct' && /^http:\/\/(?!127\.0\.0\.1|localhost|\[::1\])/.test(computer.url ?? '');
      const changed = nowAvailable !== available;
      available = nowAvailable;
      card.hidden = !(host?.kind === 'server');
      if (!host || host.kind !== 'server') {
        pause();
        closeStage();
        status = 'idle';
        return;
      }
      mode = 'view';
      screen = null;
      if (!nowAvailable) {
        closeStage();
        setStatus('unavailable');
        return;
      }
      renderChrome();
      if (visible && (changed || status !== 'live')) connect();
      if (stageWanted) {
        stageWanted = false;
        openStage();
      }
    },
    /** The Computer tab is (or isn't) on screen. */
    setVisible(next) {
      if (next === visible) return;
      visible = next;
      if (!available) return;
      if (visible) {
        retryMs = 1000;
        connect();
      } else {
        pause();
      }
    },
    /** Opens the full-window stage (the expand button, or the smoke-test view). */
    openStage,
    closeStage,
    /** The current agent, its running state, or the waiting approvals changed. */
    refresh({ waiting = attention } = {}) {
      attention = waiting;
      // Another agent: show its screen instead.
      const agentId = currentAgent()?.id ?? null;
      if (available && agentId !== viewing) {
        if (mode === 'control') api.screen.releaseControl(viewing).catch(() => {});
        mode = 'view';
        screen = null;
        cursor.hidden = true;
        if (visible) {
          retryMs = 1000;
          connect();
        } else viewing = agentId;
      }
      renderComposer();
      renderChrome();
    },
    /** The connection to the server dropped or came back. */
    reconnect() {
      if (visible && available) {
        retryMs = 1000;
        connect();
      }
    },
  };
}
