// Rendering helpers shared by the main window and the computer-use panel.
import { marked } from './vendor/marked.js';
import DOMPurify from './vendor/purify.js';

marked.setOptions({ gfm: true, breaks: false });

export function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === undefined || value === null || value === false) continue;
    if (key === 'class') node.className = value;
    else if (key === 'text') node.textContent = value;
    else if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? '' : value);
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

/** Markdown from Claude, sanitized before it touches the DOM. */
export function markdown(text) {
  const node = el('div', { class: 'prose' });
  node.innerHTML = DOMPurify.sanitize(marked.parse(text ?? ''), { FORBID_TAGS: ['style', 'form', 'input'], FORBID_ATTR: ['style'] });
  for (const a of node.querySelectorAll('a[href]')) {
    a.addEventListener('click', (event) => {
      event.preventDefault();
      window.hopbot.ui.openExternal(a.href);
    });
  }
  return node;
}

export function svg(path) {
  const span = document.createElement('span');
  span.innerHTML = `<svg viewBox="0 0 20 20" aria-hidden="true">${path}</svg>`;
  return span.firstChild;
}

/** What this computer is called in the UI: "Mac", or "PC" on Windows. */
export const DEVICE = window.hopbot?.platform === 'darwin' ? 'Mac' : 'PC';

export const ICONS = {
  terminal: '<rect x="2.5" y="3.5" width="15" height="13" rx="2"/><path d="M6 8l2.5 2L6 12M10.5 12.5H14"/>',
  file: '<path d="M5 2.5h6.5L15 6v11.5H5z"/><path d="M11 2.5V6h4"/>',
  pointer: '<path d="M5 3l10 6.5-4.5 1L13 16l-2 1-2.5-5.5L5 14z"/>',
  eye: '<path d="M2 10s3-5.5 8-5.5S18 10 18 10s-3 5.5-8 5.5S2 10 2 10z"/><circle cx="10" cy="10" r="2.5"/>',
  keyboard: '<rect x="2" y="5" width="16" height="10" rx="2"/><path d="M5 8h1M8 8h1M11 8h1M14 8h1M6 12h8"/>',
  close: '<path d="M5 5l10 10M15 5L5 15"/>',
  trash: '<path d="M4 6h12M8 6V4h4v2M6 6l1 10h6l1-10"/>',
  bird: '<path d="M2 9l4.5-2.5L10 12.5l3.5-6L18 9"/>',
  memory: '<path d="M7 3.5a3 3 0 0 0-3 3 3 3 0 0 0-1 5.5 3 3 0 0 0 4 3.5V3.5zM13 3.5a3 3 0 0 1 3 3 3 3 0 0 1 1 5.5 3 3 0 0 1-4 3.5V3.5z"/><path d="M7 3.5h6M7 15.5h6"/>',
  people: '<circle cx="7.5" cy="7" r="2.7"/><path d="M2.5 16c.6-3 2.6-4.5 5-4.5s4.4 1.5 5 4.5"/><circle cx="14" cy="7.5" r="2.2"/><path d="M13.5 11.6c2 .1 3.4 1.4 4 4"/>',
  plus: '<path d="M10 4v12M4 10h12"/>',
  compose: '<path d="M11.5 3.5H5a1.5 1.5 0 0 0-1.5 1.5v10A1.5 1.5 0 0 0 5 16.5h10a1.5 1.5 0 0 0 1.5-1.5V8.5"/><path d="M14.5 2.8l2.7 2.7-7 7-3.2.5.5-3.2z"/>',
  panel: '<rect x="2.5" y="3.5" width="15" height="13" rx="2"/><path d="M12.5 3.5v13"/>',
  dots: '<circle cx="5" cy="10" r=".9"/><circle cx="10" cy="10" r=".9"/><circle cx="15" cy="10" r=".9"/>',
  chevron: '<path d="M7.5 5l5 5-5 5"/>',
  laptop: '<rect x="4" y="4.5" width="12" height="8.5" rx="1.3"/><path d="M2 15.5h16"/>',
  server: '<rect x="3" y="3.5" width="14" height="5.5" rx="1.3"/><rect x="3" y="11" width="14" height="5.5" rx="1.3"/><path d="M6 6.25h.01M6 13.75h.01"/>',
  check: '<path d="M4.5 10.5l3.5 3.5 7.5-8"/>',
  info: '<circle cx="10" cy="10" r="7"/><path d="M10 9v4.5M10 6.5h.01"/>',
  layers: '<path d="M10 3l7 3.8-7 3.8-7-3.8z"/><path d="M3 10.5l7 3.8 7-3.8M3 14l7 3.8 7-3.8"/>',
  send: '<path d="M3.5 10L16.5 4l-4 12.5-2.8-5.2z"/><path d="M9.7 11.3L16.5 4"/>',
  clock: '<circle cx="10" cy="10" r="7"/><path d="M10 6v4.2l2.8 1.8"/>',
  globe: '<circle cx="10" cy="10" r="7"/><path d="M3 10h14M10 3c2 2.2 2.8 4.5 2.8 7s-.8 4.8-2.8 7c-2-2.2-2.8-4.5-2.8-7S8 5.2 10 3z"/>',
  bell: '<path d="M5.5 13.5V9a4.5 4.5 0 0 1 9 0v4.5l1.5 1.5H4z"/><path d="M8.5 17h3"/>',
  question: '<circle cx="10" cy="10" r="7"/><path d="M8 8a2 2 0 1 1 2.8 1.8c-.5.3-.8.7-.8 1.3v.4M10 14h.01"/>',
  branch: '<circle cx="6" cy="5" r="1.8"/><circle cx="6" cy="15" r="1.8"/><circle cx="14" cy="8" r="1.8"/><path d="M6 6.8v6.4M6 11c0-2 1.5-3 3.5-3h2.7"/>',
};

// --- agent avatars ---------------------------------------------------------------
// Original character shapes: a colored body with two eyes.

const SHAPE_PATHS = {
  pebble: { body: '<rect x="7" y="9" width="50" height="46" rx="21"/>', eyes: 31 },
  drop: { body: '<path d="M32 5C43 18 54 28 54 40a22 22 0 0 1-44 0C10 28 21 18 32 5z"/>', eyes: 38 },
  cloud: { body: '<path d="M19 54a13 13 0 0 1-3.2-25.6A17 17 0 0 1 48.5 24 15 15 0 0 1 47 54z"/>', eyes: 38 },
  hex: { body: '<path d="M32 7l21.5 12.4v25.2L32 57 10.5 44.6V19.4z" stroke-width="7" stroke-linejoin="round" stroke="currentColor"/>', eyes: 32 },
  leaf: { body: '<path d="M9 50C9 26 25 10 55 9c1 30-15 46-40 46-3 0-5-1-6-5z"/>', eyes: 35 },
  star: { body: '<path d="M32 6l7.4 15.2 16.7 2.4-12.1 11.8 2.9 16.6L32 44.2l-14.9 7.8 2.9-16.6L7.9 23.6l16.7-2.4z" stroke-width="5" stroke-linejoin="round" stroke="currentColor"/>', eyes: 31 },
};

/** A stable 0-1 number per agent, so each bot's animations start at their own point (no blinking in sync). */
function seedOf(id) {
  let h = 2166136261;
  for (const c of String(id)) h = Math.imul(h ^ c.charCodeAt(0), 16777619);
  return ((h >>> 0) % 1000) / 1000;
}

/**
 * An agent's avatar as an SVG element. `colors` maps color names to hex. With
 * `agent` (an id), the avatar can be animated: the app sets data-state on it
 * (working, thinking, streaming, waiting, done, error) and styles.css moves the
 * body, eyes and pupils. Without a state it stays still, so motion means work.
 */
/** An agent's color as a hex value (its avatar's color name looked up in `colors`). */
export function agentColor(agentAvatar, colors) {
  return /^#[0-9a-f]{6}$/i.test(colors?.[agentAvatar?.color] ?? '') ? colors[agentAvatar.color] : '#7c8798';
}

const HOP_CYCLE_MS = 1200;

/**
 * Thinking: HopBot's three dots hopping along an arc, in `color`. Every set
 * runs on the same clock, so one rebuilt mid-hop (the live status line is
 * redrawn on each streamed word) carries on where the last one was.
 */
export function hopDots(color, { small = false, title } = {}) {
  const phase = -((Date.now() % HOP_CYCLE_MS) / 1000);
  return el('span', { class: `hop-dots${small ? ' small' : ''}`, style: `--dot: ${color}; --hop-phase: ${phase}s`, title, 'aria-hidden': title ? undefined : 'true' }, el('i'), el('i'), el('i'));
}

export function avatar(agentAvatar, colors, size = 32, { agent = null } = {}) {
  const shape = SHAPE_PATHS[agentAvatar?.shape] ?? SHAPE_PATHS.pebble;
  const hex = agentColor(agentAvatar, colors);
  const y = shape.eyes;
  const wrap = document.createElement('span');
  wrap.className = 'avatar';
  wrap.style.width = wrap.style.height = `${size}px`;
  if (agent) {
    wrap.dataset.agent = agent;
    wrap.style.setProperty('--av-seed', seedOf(agent));
  }
  const eye = (cx) =>
    `<g class="av-eye"><ellipse cx="${cx}" cy="${y}" rx="5" ry="6" fill="#fff"/><circle class="av-pupil" cx="${cx + 1.2}" cy="${y + 1.3}" r="2.7" fill="#14161b"/></g>`;
  wrap.innerHTML =
    `<svg viewBox="0 0 64 64" aria-hidden="true" style="color:${hex}"><g class="av-bot"><g fill="currentColor">${shape.body}</g>` +
    `<g class="av-eyes">${eye(25)}${eye(39)}</g></g></svg>`;
  return wrap;
}

/** A short, human description of a tool_use block for card headers. */
export function describeToolUse(block) {
  const input = block.input ?? {};
  if (block.toolset_name === 'computer') {
    const at = input.coordinate ? ` (${input.coordinate.join(', ')})` : '';
    const icon = ['screenshot', 'zoom', 'cursor_position', 'wait'].includes(block.name)
      ? ICONS.eye
      : ['type', 'key', 'hold_key'].includes(block.name)
        ? ICONS.keyboard
        : ICONS.pointer;
    let label;
    switch (block.name) {
      case 'screenshot': label = 'Took a screenshot'; break;
      case 'zoom': label = 'Zoomed in'; break;
      case 'type': label = `Typed “${truncate(input.text ?? '', 60)}”`; break;
      case 'key': label = `Pressed ${input.text ?? ''}`; break;
      case 'scroll': label = `Scrolled ${input.scroll_direction ?? ''}${at}`; break;
      case 'wait': label = `Waited ${input.duration ?? ''}s`; break;
      default: label = `${(block.name ?? '').replace(/_/g, ' ')}${at}`;
    }
    return { icon, verb: 'Computer', label };
  }
  if (block.name === 'bash') {
    if (input.restart) return { icon: ICONS.terminal, verb: 'Shell', label: 'Restarted the shell' };
    return { icon: ICONS.terminal, verb: 'Ran', label: firstLine(input.command ?? ''), code: true };
  }
  if (block.name === 'memory') {
    const verbs = { view: 'Checked memory', create: 'Saved to memory', str_replace: 'Updated memory', insert: 'Updated memory', delete: 'Forgot', rename: 'Reorganized memory' };
    return { icon: ICONS.memory, verb: verbs[input.command] ?? 'Memory', label: input.path ?? input.new_path ?? '', code: true };
  }
  if (block.type === 'server_tool_use') {
    if (block.name === 'web_search') return { icon: ICONS.globe, verb: 'Searched the web', label: input.query ?? '' };
    if (block.name === 'web_fetch') return { icon: ICONS.globe, verb: 'Read', label: input.url ?? '', code: true };
    return { icon: ICONS.globe, verb: 'Filtered web results', label: '' };
  }
  if (['create_routine', 'update_routine', 'delete_routine'].includes(block.name)) {
    const verb = { create_routine: 'Create routine', update_routine: 'Update routine', delete_routine: 'Delete routine' }[block.name];
    return { icon: ICONS.clock, verb, label: input.name ?? input.routine ?? '', pill: true };
  }
  if (block.name === 'list_routines') return { icon: ICONS.clock, verb: 'Checked routines', label: '' };
  if (block.name === 'start_task') return { icon: ICONS.branch, verb: 'Background task', label: input.title ?? '' };
  if (block.name === 'check_task') return { icon: ICONS.branch, verb: 'Checked on a task', label: '' };
  if (block.name === 'message_task') return { icon: ICONS.branch, verb: 'Messaged a task', label: firstLine(input.message ?? '') };
  if (block.name === 'stop_task') return { icon: ICONS.branch, verb: 'Stopped a task', label: '' };
  if (block.name === 'send_to_user') return { icon: ICONS.bell, verb: 'Message for you', label: input.title ?? '' };
  if (block.name === 'ask_user') return { icon: ICONS.question, verb: 'Question', label: '' };
  if (block.name === 'list_agents') return { icon: ICONS.people, verb: 'Looked up agents', label: '' };
  if (block.name === 'search_history') return { icon: ICONS.layers, verb: 'Searched earlier messages', label: input.query ?? '' };
  if (block.name === 'read_history') return { icon: ICONS.layers, verb: 'Read earlier messages', label: input.from !== undefined ? `#${input.from}${input.to !== undefined ? `–${input.to}` : ''}` : '' };
  if (block.name === 'message_agent') return { icon: ICONS.send, verb: input.async ? 'Sent a note to' : 'Messaged', label: input.agent ?? '' };
  if (block.name === 'create_agent') return { icon: ICONS.people, verb: 'Create agent', label: input.name ?? '', pill: true };
  if (block.name === 'update_agent') return { icon: ICONS.people, verb: 'Update agent', label: input.agent ?? '', pill: true };
  if (block.name === 'str_replace_based_edit_tool') {
    const verbs = { view: 'Read', create: 'Created', str_replace: 'Edited', insert: 'Edited' };
    return { icon: ICONS.file, verb: verbs[input.command] ?? 'File', label: input.path ?? '', code: true };
  }
  return { icon: ICONS.file, verb: block.name ?? 'Tool', label: '' };
}

/** What a tool is doing while it runs, for the status line under a working turn. */
export function liveLabel(block) {
  if (!block) return 'Working';
  const input = block.input ?? {};
  if (block.toolset_name === 'computer') return block.name === 'screenshot' || block.name === 'zoom' ? 'Looking at the screen' : 'Using the computer';
  if (block.type === 'server_tool_use') {
    if (block.name === 'web_search') return input.query ? `Searching the web for “${truncate(input.query, 50)}”` : 'Searching the web';
    if (block.name === 'web_fetch') return input.url ? `Reading ${truncate(input.url.replace(/^https?:\/\/(www\.)?/, ''), 50)}` : 'Reading a page';
    return 'Going through the results';
  }
  const labels = {
    bash: 'Running a command',
    str_replace_based_edit_tool: input.command === 'view' ? 'Reading files' : 'Writing a file',
    memory: input.command === 'view' ? 'Checking memory' : 'Saving to memory',
    message_agent: `Waiting for ${input.agent ?? 'another agent'}`,
    send_to_user: 'Sending you a message',
    ask_user: 'Waiting for your answer',
    start_task: 'Starting a background task',
    check_task: 'Checking on a task',
    list_agents: 'Looking up agents',
    list_routines: 'Checking routines',
    search_history: 'Looking back through the conversation',
    read_history: 'Rereading earlier messages',
  };
  return labels[block.name] ?? 'Working';
}

export function truncate(text, n) {
  return text.length > n ? `${text.slice(0, n - 1)}…` : text;
}

function firstLine(text) {
  const line = text.split('\n')[0];
  return text.includes('\n') ? `${line} …` : line;
}

/** Plain text of a tool_result's content (string or blocks). */
export function resultText(content) {
  if (typeof content === 'string') return content;
  if (!Array.isArray(content)) return '';
  return content.filter((b) => b.type === 'text').map((b) => b.text).join('\n');
}

export function resultImage(content) {
  if (!Array.isArray(content)) return null;
  const image = content.find((b) => b.type === 'image');
  return image ? `data:${image.source.media_type};base64,${image.source.data}` : null;
}
