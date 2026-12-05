// The Library tab: every file the agent has handed over (send_to_user with
// files, from its conversation or its background tasks), newest first, grouped
// Today / This week / Older. Files you attached aren't listed.
// Clicking one opens the viewer; files that were deleted show as unavailable.
import { ICONS, el, svg } from './render.js';
import { canPreview, formatBytes, kindOf, openViewer, readAll } from './file-viewer.js';

const api = window.hopbot;
const THUMB_BYTES = 6 * 1024 * 1024;
const MAX_THUMBS = 60;
const thumbs = new Map(); // "agentId|path|mtime" -> object URL, most recently used last

/** A cached thumbnail, made by `make()` when missing; the oldest are released past MAX_THUMBS. */
async function thumbnail(key, make) {
  let url = thumbs.get(key);
  if (url) thumbs.delete(key);
  else url = URL.createObjectURL(await make());
  thumbs.set(key, url);
  while (thumbs.size > MAX_THUMBS) {
    const [oldest, oldUrl] = thumbs.entries().next().value;
    thumbs.delete(oldest);
    URL.revokeObjectURL(oldUrl);
  }
  return url;
}

/** When message `index` happened, from the thread's turn times. */
function timeAt(thread, index) {
  let when = null;
  for (const t of thread.turnTimes ?? []) {
    if (t.start > index) break;
    when = t.endedAt ?? t.startedAt;
  }
  return when;
}

/** The files the agent sent, newest first, each path once. */
export function libraryItems(thread) {
  const items = [];
  (thread?.messages ?? []).forEach((message, index) => {
    if (message.role !== 'assistant' || !Array.isArray(message.content)) return;
    for (const block of message.content) {
      if (block.type !== 'tool_use' || block.name !== 'send_to_user' || !Array.isArray(block.input?.files)) continue;
      for (const file of block.input.files) if (typeof file === 'string' && file) items.push({ path: file, at: timeAt(thread, index), index, note: block.input.message ?? '' });
    }
  });
  for (const post of thread?.posts ?? []) {
    for (const file of post.files ?? []) items.push({ path: file.path, at: post.createdAt, index: post.index, note: post.text ?? '' });
  }
  items.sort((a, b) => (b.at ?? 0) - (a.at ?? 0) || b.index - a.index);
  const seen = new Set();
  return items.filter((item) => (seen.has(item.path) ? false : seen.add(item.path)));
}

/** "Today", "This week" or "Older" for a time (undated items count as older). */
export function groupOf(at, now = new Date()) {
  if (!at) return 'Older';
  const startOfDay = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  if (at >= startOfDay) return 'Today';
  if (at >= startOfDay - 6 * 86_400_000) return 'This week';
  return 'Older';
}

function when(at) {
  if (!at) return '';
  const date = new Date(at);
  const today = groupOf(at) === 'Today';
  return today ? date.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }) : date.toLocaleDateString([], { month: 'short', day: 'numeric' });
}

function row(agentId, item) {
  const name = item.path.split('/').pop();
  const icon = el('span', { class: 'library-thumb' }, svg(ICONS.file));
  const meta = el('span', { class: 'library-meta', text: when(item.at) });
  const node = el('button', { type: 'button', class: 'library-row', title: item.note ? `${item.path}\n\n${item.note.slice(0, 300)}` : item.path },
    icon,
    el('span', { class: 'library-text' }, el('b', { text: name }), meta),
  );
  api.files.stat(agentId, item.path).then(async (info) => {
    node.querySelector('b').textContent = info.name;
    meta.textContent = [kindOf(info.mime), formatBytes(info.size), when(item.at)].filter(Boolean).join(' · ');
    node.addEventListener('click', () => openViewer(agentId, item.path, info));
    if (/^image\/(png|jpeg|gif|webp)$/.test(info.mime) && info.size <= THUMB_BYTES) {
      const url = await thumbnail(`${agentId}|${info.path}|${info.modifiedAt}`, async () => new Blob(await readAll(agentId, item.path, info.size), { type: info.mime }));
      icon.replaceChildren(el('img', { src: url, alt: '' }));
      icon.classList.add('image');
    }
    if (!canPreview(info)) node.classList.add('no-preview');
  }).catch(() => {
    node.classList.add('missing');
    meta.textContent = `No longer available${item.at ? ` · ${when(item.at)}` : ''}`;
    node.disabled = true;
  });
  return node;
}

/** Fills the Library tab for `agentId` from its thread. */
export function renderLibrary(container, { agentId, thread }) {
  const items = libraryItems(thread);
  if (!items.length) {
    container.replaceChildren(el('div', { class: 'placeholder' }, el('b', { text: 'Library' }), el('p', { text: 'Files and pages this agent makes show up here.' })));
    return;
  }
  const groups = new Map();
  for (const item of items) {
    const group = groupOf(item.at);
    if (!groups.has(group)) groups.set(group, []);
    groups.get(group).push(item);
  }
  container.replaceChildren(...['Today', 'This week', 'Older'].filter((g) => groups.has(g)).map((group) =>
    el('section', { class: 'library-group' }, el('h3', { text: group }), ...groups.get(group).map((item) => row(agentId, item)))));
}
