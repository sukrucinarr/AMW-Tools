// Dictation in the message box: the mic button or Cmd+D starts it (tap to
// toggle, or hold Cmd+D and let go to stop), a chip shows a live level meter and
// a timer, Esc cancels, and nothing is sent by itself. The words appear in the
// box as you speak, and recognition runs on this Mac (Apple's recognizer,
// through native/bin/hopbot-speech).
import { el } from './render.js';

const api = window.hopbot;
const MAX_MS = 5 * 60 * 1000;
const HOLD_MS = 500;
const BARS = 14;

export function initDictation({ input, chip, button, autosize, send }) {
  let session = null; // { before, after, original, startedAt, stopping, sendAfter, levels }
  let timer = 0;
  let holdStart = 0;

  const bars = Array.from({ length: BARS }, () => el('i'));
  const time = el('span', { class: 'dictation-time', text: '0:00' });
  const label = el('span', { class: 'dictation-label', text: 'Listening…' });
  const actions = el('span', { class: 'dictation-actions' });
  chip.replaceChildren(el('span', { class: 'dictation-meter' }, ...bars), label, time, actions);

  const setButtons = (...nodes) => actions.replaceChildren(...nodes);
  const iconButton = (title, text, onclick) => el('button', { type: 'button', class: 'dictation-btn', title, text, onclick });

  function showChip(text, { error = false } = {}) {
    label.textContent = text;
    chip.classList.toggle('error', error);
    chip.hidden = false;
  }

  function hideChip() {
    chip.hidden = true;
    chip.classList.remove('error');
    clearInterval(timer);
  }

  function insert(text) {
    if (!session) return;
    const spoken = text.trim();
    const gap = spoken && session.before && !/\s$/.test(session.before) ? ' ' : '';
    const trail = spoken && session.after && !/^\s/.test(session.after) ? ' ' : '';
    input.value = session.before + gap + spoken + trail + session.after;
    const caret = (session.before + gap + spoken).length;
    input.setSelectionRange(caret, caret);
    autosize();
  }

  function start() {
    if (session || input.disabled) return;
    const startAt = input.selectionStart ?? input.value.length;
    const endAt = input.selectionEnd ?? startAt;
    session = { before: input.value.slice(0, startAt), after: input.value.slice(endAt), original: input.value, startedAt: Date.now(), stopping: false, sendAfter: false };
    button.classList.add('recording');
    bars.forEach((b) => (b.style.height = ''));
    time.textContent = '0:00';
    showChip('Starting…');
    setButtons(iconButton('Cancel (Esc)', '✕', cancel), iconButton('Done', '✓', stop));
    clearInterval(timer);
    timer = setInterval(() => {
      if (!session) return;
      const elapsed = Date.now() - session.startedAt;
      const s = Math.floor(elapsed / 1000);
      time.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
      if (elapsed >= MAX_MS) stop();
    }, 250);
    api.dictation.start(navigator.language);
  }

  function stop() {
    if (!session || session.stopping) return;
    session.stopping = true;
    showChip('Finishing…');
    api.dictation.stop();
  }

  function cancel() {
    if (!session) return;
    input.value = session.original;
    autosize();
    end();
    api.dictation.cancel();
  }

  function end() {
    session = null;
    button.classList.remove('recording');
    hideChip();
    input.focus();
  }

  function fail(event) {
    const settings = event.code === 'denied' ? 'speech' : event.code === 'mic_denied' ? 'microphone' : null;
    if (session) {
      input.value = session.original;
      autosize();
    }
    session = null;
    button.classList.remove('recording');
    clearInterval(timer);
    showChip(event.message || "Dictation didn't work.", { error: true });
    setButtons(
      ...(settings ? [el('button', { type: 'button', class: 'dictation-link', text: 'Open System Settings', onclick: () => { api.dictation.openSettings(settings); hideChip(); } })] : []),
      iconButton('Dismiss', '✕', hideChip),
    );
    if (!settings) setTimeout(() => chip.classList.contains('error') && hideChip(), 6000);
  }

  api.dictation.onEvent((event) => {
    switch (event.type) {
      case 'state':
        if (event.value === 'listening' && session) showChip(event.onDevice ? 'Listening…' : 'Listening (online)…');
        if (event.value === 'stopped' && session && !session.stopping) end();
        break;
      case 'level': {
        if (!session) break;
        // Scroll the bars left and add the newest level on the right.
        for (let i = 0; i < BARS - 1; i++) bars[i].style.height = bars[i + 1].style.height;
        bars[BARS - 1].style.height = `${Math.round(15 + event.value * 85)}%`;
        break;
      }
      case 'partial':
        insert(event.text);
        break;
      case 'final': {
        if (!session) break;
        const sendAfter = session.sendAfter;
        if (event.text.trim()) insert(event.text);
        else input.value = session.original;
        autosize();
        end();
        if (sendAfter) send();
        break;
      }
      case 'error':
        fail(event);
        break;
    }
  });

  button.addEventListener('click', () => (session ? stop() : start()));

  // Cmd+D (Ctrl+D elsewhere) in the message box: tap to start or stop; hold and release to stop.
  input.addEventListener('keydown', (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'd' && !e.repeat) {
      e.preventDefault();
      if (session) stop();
      else {
        holdStart = Date.now();
        start();
      }
    } else if (e.key === 'Escape' && session) {
      e.preventDefault();
      e.stopPropagation();
      cancel();
    }
  });
  input.addEventListener('keyup', (e) => {
    if (e.key.toLowerCase() === 'd' && holdStart) {
      if (Date.now() - holdStart >= HOLD_MS) stop();
      holdStart = 0;
    }
  });

  return {
    get active() {
      return Boolean(session);
    },
    /** Send was pressed while dictating: finish first, then send. */
    finishThenSend() {
      if (!session) return false;
      session.sendAfter = true;
      stop();
      return true;
    },
  };
}
