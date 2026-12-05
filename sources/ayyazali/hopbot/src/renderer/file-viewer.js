// The in-app file viewer, opened from a file card in the chat or from the
// Library tab. The bytes come from the agent's computer through files.read (on
// This Mac or a server) and stay in this window as a blob:
// - images, video and audio play from the blob;
// - PDFs are drawn page by page with pdf.js (vendored; no plugin, no eval);
// - web pages show in a sandboxed frame that runs no scripts, with a Source tab;
// - Markdown is rendered (sanitized), CSV as a table, other text as text;
// - anything else (Office files, archives…) offers Open in its app and Save….
import { DEVICE, ICONS, el, markdown, svg } from './render.js';

const api = window.hopbot;
const MAX_PREVIEW_BYTES = 200 * 1024 * 1024;
const MAX_TEXT_BYTES = 5 * 1024 * 1024;
const MAX_CSV_ROWS = 2000;
const OPENABLE = /\.(pdf|png|jpe?g|gif|webp|heic|bmp|tiff?|svg|mp4|mov|m4v|webm|mp3|wav|m4a|aac|flac|ogg|txt|md|csv|tsv|json|log|rtf|ya?ml|xml|docx?|xlsx?|pptx?|key|pages|numbers|odt|ods|odp|epub)$/i;
const TEXT_EXT = /\.(txt|log|json|ya?ml|xml|js|mjs|cjs|ts|tsx|jsx|py|rb|go|rs|java|c|h|cpp|sh|css|sql|ini|toml|env|conf)$/i;

const cleanError = (error) => String(error?.message ?? error).replace(/^Error invoking remote method '[^']+': (Error: )?/, '');

export function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  const units = ['KB', 'MB', 'GB'];
  let value = bytes / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) { value /= 1024; unit += 1; }
  return `${value < 10 ? value.toFixed(1) : Math.round(value)} ${units[unit]}`;
}

const KINDS = [
  [/^application\/pdf$/, 'PDF'],
  [/^image\//, 'Image'],
  [/^video\//, 'Video'],
  [/^audio\//, 'Audio'],
  [/wordprocessingml|msword|opendocument\.text|apple\.pages|rtf/, 'Document'],
  [/spreadsheetml|ms-excel|apple\.numbers|text\/csv|tab-separated/, 'Spreadsheet'],
  [/presentationml|ms-powerpoint|apple\.keynote/, 'Presentation'],
  [/zip|gzip|x-tar/, 'Archive'],
  [/^text\/html$/, 'Web page'],
  [/^text\/markdown$/, 'Markdown'],
  [/^text\/|json|xml|yaml/, 'Text'],
];

export const kindOf = (mime) => KINDS.find(([re]) => re.test(mime ?? ''))?.[1] ?? 'File';

/** How the viewer shows a file, or null when it can't. */
export function previewMode(info) {
  const { mime = '', name = '' } = info;
  if (info.size > MAX_PREVIEW_BYTES) return null;
  if (/^image\/(png|jpeg|gif|webp|bmp|svg\+xml)$/.test(mime)) return 'image';
  if (mime === 'application/pdf') return 'pdf';
  if (/^video\/(mp4|webm|quicktime|x-m4v)$/.test(mime)) return 'video';
  if (/^audio\//.test(mime)) return 'audio';
  if (info.size > MAX_TEXT_BYTES) return null;
  if (mime === 'text/html') return 'html';
  if (mime === 'text/markdown') return 'markdown';
  if (mime === 'text/csv' || mime === 'text/tab-separated-values') return 'csv';
  if (/^text\//.test(mime) || /json|xml|yaml/.test(mime) || TEXT_EXT.test(name)) return 'text';
  return null;
}

/** All of a file's bytes, read through the runtime in chunks. */
export async function readAll(agentId, file, size, onProgress) {
  const parts = [];
  let offset = 0;
  while (offset < size) {
    const chunk = await api.files.read(agentId, file, offset);
    const bytes = Uint8Array.from(atob(chunk.data), (c) => c.charCodeAt(0));
    parts.push(bytes);
    offset += bytes.length;
    onProgress?.(offset, size);
    if (chunk.eof || !bytes.length) break;
  }
  return parts;
}

/** A small CSV parser: quoted fields, escaped quotes, commas or tabs. */
export function parseCsv(text, separator = ',') {
  const rows = [];
  let row = [];
  let field = '';
  let quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c === '"' && text[i + 1] === '"') { field += '"'; i++; } else if (c === '"') quoted = false; else field += c;
    } else if (c === '"' && field === '') quoted = true;
    else if (c === separator) { row.push(field); field = ''; }
    else if (c === '\n' || c === '\r') {
      if (c === '\r' && text[i + 1] === '\n') i++;
      row.push(field);
      rows.push(row);
      row = [];
      field = '';
      if (rows.length >= MAX_CSV_ROWS + 1) break;
    } else field += c;
  }
  if (field || row.length) { row.push(field); rows.push(row); }
  return rows;
}

let dialog = null;
let current = null; // { url } to clean up

function close() {
  if (current?.url) URL.revokeObjectURL(current.url);
  current = null;
  dialog?.close();
}

function ensureDialog() {
  if (dialog) return dialog;
  dialog = el('dialog', { class: 'viewer' });
  dialog.addEventListener('close', () => {
    if (current?.url) URL.revokeObjectURL(current.url);
    current = null;
    dialog.replaceChildren();
  });
  document.body.append(dialog);
  return dialog;
}

/** Opens `file` (a path on agentId's computer) in the viewer. `info` is its files.stat, if known. */
export async function openViewer(agentId, file, info = null) {
  const view = ensureDialog();
  if (current?.url) URL.revokeObjectURL(current.url);
  current = {};
  const body = el('div', { class: 'viewer-body' }, el('div', { class: 'viewer-loading', text: 'Loading…' }));
  const note = el('span', { class: 'viewer-note' });
  const title = el('div', { class: 'viewer-title' }, el('b', { text: file.split('/').pop() }), el('span', { class: 'viewer-meta' }));
  const actions = el('div', { class: 'viewer-actions' });
  view.replaceChildren(el('header', { class: 'viewer-head' }, svg(ICONS.file), title, note, actions), body);
  if (!view.open) view.showModal();
  const button = (label, onclick, primary = false) => el('button', { type: 'button', class: `btn${primary ? ' primary' : ''}`, text: label, onclick });
  const say = (text) => (note.textContent = text);
  try {
    info ??= await api.files.stat(agentId, file);
    title.querySelector('b').textContent = info.name;
    title.querySelector('.viewer-meta').textContent = `${kindOf(info.mime)} · ${formatBytes(info.size)}`;
    actions.replaceChildren(
      ...(OPENABLE.test(info.name) ? [button('Open in app', async () => { try { await api.files.open(agentId, file); } catch (error) { say(cleanError(error)); } })] : []),
      button('Save…', async () => {
        try {
          const saved = await api.files.save(agentId, file);
          if (saved) say(`Saved to ${saved.path}`);
        } catch (error) {
          say(cleanError(error));
        }
      }, true),
      el('button', { type: 'button', class: 'icon-button', title: 'Close (Esc)', onclick: close }, svg(ICONS.close)),
    );
    const mode = previewMode(info);
    if (!mode) {
      body.replaceChildren(el('div', { class: 'viewer-empty' },
        el('b', { text: 'No preview for this kind of file' }),
        el('span', { text: info.size > MAX_PREVIEW_BYTES ? 'It’s too large to show here.' : `Open it in its app, or save it to your ${DEVICE}.` })));
      return;
    }
    const loading = body.querySelector('.viewer-loading');
    const parts = await readAll(agentId, file, info.size, (done, total) => {
      if (loading && total > 2 * 1024 * 1024) loading.textContent = `Loading… ${Math.round((done / total) * 100)}%`;
    });
    if (!dialog.open) return;
    const blob = new Blob(parts, { type: info.mime });
    const text = ['html', 'markdown', 'csv', 'text'].includes(mode) ? await blob.text() : null;
    if (['image', 'video', 'audio'].includes(mode)) current.url = URL.createObjectURL(blob);
    const bytes = mode === 'pdf' ? new Uint8Array(await blob.arrayBuffer()) : null;
    body.replaceChildren(renderPreview(mode, { url: current.url, text, bytes, info }));
  } catch (error) {
    body.replaceChildren(el('div', { class: 'viewer-empty' }, el('b', { text: 'Can’t show this file' }), el('span', { text: cleanError(error) })));
  }
}

function renderPreview(mode, { url, text, bytes, info }) {
  switch (mode) {
    case 'image':
      return el('div', { class: 'viewer-image' }, el('img', { src: url, alt: info.name }));
    case 'pdf':
      return renderPdf(bytes);
    case 'video':
      return el('video', { class: 'viewer-media', src: url, controls: true, autoplay: false });
    case 'audio':
      return el('div', { class: 'viewer-audio' }, el('audio', { src: url, controls: true }));
    case 'markdown':
      return el('div', { class: 'viewer-doc prose' }, markdown(text));
    case 'csv': {
      const rows = parseCsv(text, info.mime === 'text/tab-separated-values' ? '\t' : ',');
      const [head = [], ...rest] = rows;
      return el('div', { class: 'viewer-table' },
        el('table', {},
          el('thead', {}, el('tr', {}, ...head.map((h) => el('th', { text: h })))),
          el('tbody', {}, ...rest.slice(0, MAX_CSV_ROWS).map((r) => el('tr', {}, ...r.map((c) => el('td', { text: c })))))),
        rest.length >= MAX_CSV_ROWS ? el('p', { class: 'viewer-more', text: `Showing the first ${MAX_CSV_ROWS} rows. Open it in its app to see everything.` }) : null);
    }
    case 'html': {
      // No scripts, no network: the frame is sandboxed and inherits this window's CSP.
      const preview = el('iframe', { class: 'viewer-frame light', sandbox: '', title: info.name, srcdoc: text });
      const source = el('pre', { class: 'viewer-text', hidden: true, text });
      const tab = (label, show) => el('button', { type: 'button', class: `viewer-tab${show === preview ? ' active' : ''}`, text: label, onclick: (event) => {
        preview.hidden = show !== preview;
        source.hidden = show !== source;
        for (const b of event.currentTarget.parentElement.children) b.classList.toggle('active', b === event.currentTarget);
      } });
      return el('div', { class: 'viewer-html' }, el('div', { class: 'viewer-tabs' }, tab('Preview', preview), tab('Source', source)), preview, source);
    }
    default:
      return el('pre', { class: 'viewer-text', text });
  }
}

/** Each page on a canvas, drawn as it scrolls into view. */
function renderPdf(bytes) {
  const pages = el('div', { class: 'viewer-pdf' }, el('div', { class: 'viewer-loading', text: 'Opening the PDF…' }));
  (async () => {
    const pdfjs = await import('./vendor/pdf.mjs');
    pdfjs.GlobalWorkerOptions.workerSrc = new URL('./vendor/pdf.worker.mjs', import.meta.url).href;
    // The bytes go in directly: this window can't fetch anything (connect-src 'none').
    const doc = await pdfjs.getDocument({ data: bytes, isEvalSupported: false }).promise;
    const width = Math.min(900, (pages.clientWidth || 900) - 48);
    const ratio = window.devicePixelRatio || 1;
    const slots = [];
    for (let n = 1; n <= Math.min(doc.numPages, 500); n++) {
      const page = await doc.getPage(n);
      const base = page.getViewport({ scale: 1 });
      const scale = width / base.width;
      const canvas = el('canvas', { class: 'viewer-page', 'aria-label': `Page ${n}` });
      canvas.style.width = `${width}px`;
      canvas.style.height = `${base.height * scale}px`;
      slots.push({ page, canvas, scale, drawn: false });
    }
    pages.replaceChildren(...slots.map((s) => s.canvas), doc.numPages > 500 ? el('p', { class: 'viewer-more', text: 'Showing the first 500 pages. Open it in its app to see the rest.' }) : '');
    const draw = async (slot) => {
      if (slot.drawn) return;
      slot.drawn = true;
      const viewport = slot.page.getViewport({ scale: slot.scale * ratio });
      slot.canvas.width = viewport.width;
      slot.canvas.height = viewport.height;
      await slot.page.render({ canvas: slot.canvas, canvasContext: slot.canvas.getContext('2d'), viewport }).promise;
    };
    const observer = new IntersectionObserver((entries) => {
      for (const entry of entries) if (entry.isIntersecting) draw(slots.find((s) => s.canvas === entry.target)).catch(() => {});
    }, { root: pages.closest('.viewer-body'), rootMargin: '600px 0px' });
    for (const slot of slots) observer.observe(slot.canvas);
  })().catch((error) => {
    pages.replaceChildren(el('div', { class: 'viewer-empty' }, el('b', { text: 'Can’t show this PDF' }), el('span', { text: `${cleanError(error)}. Open it in its app instead.` })));
  });
  return pages;
}

export { previewMode as canPreview };
