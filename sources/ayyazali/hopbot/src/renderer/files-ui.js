// File cards for files an agent hands over with send_to_user: name, kind and size,
// a picture preview for images, and View (the in-app viewer, file-viewer.js) or
// Open, and Save… buttons. The bytes stay on the
// computer the agent runs on until the user opens or saves a file.
import { ICONS, el, svg } from './render.js';
import { canPreview, formatBytes, kindOf, openViewer, readAll } from './file-viewer.js';

const api = window.hopbot;
const PREVIEW_BYTES = 12 * 1024 * 1024;
const PREVIEWABLE = new Set(['image/png', 'image/jpeg', 'image/gif', 'image/webp']);
const OPENABLE = /\.(pdf|png|jpe?g|gif|webp|heic|bmp|tiff?|svg|mp4|mov|m4v|webm|mp3|wav|m4a|aac|flac|ogg|txt|md|csv|tsv|json|log|rtf|ya?ml|xml|docx?|xlsx?|pptx?|key|pages|numbers|odt|ods|odp|epub)$/i;

const cleanError = (error) => String(error?.message ?? error).replace(/^Error invoking remote method '[^']+': (Error: )?/, '');

export { formatBytes };

function fileCard(agentId, file) {
  const name = file.split('/').pop() || file;
  const meta = el('span', { class: 'file-meta', text: 'Checking…' });
  const note = el('div', { class: 'file-note', hidden: true });
  const actions = el('div', { class: 'file-actions' });
  const preview = el('div', { class: 'file-preview', hidden: true });
  const card = el('div', { class: 'file-card' },
    el('div', { class: 'file-row' },
      el('span', { class: 'file-icon' }, svg(ICONS.file)),
      el('div', { class: 'file-text' }, el('span', { class: 'file-name', text: name, title: file }), meta),
      actions,
    ),
    preview,
    note,
  );
  const say = (text, isError = false) => {
    note.textContent = text;
    note.classList.toggle('error', isError);
    note.hidden = !text;
  };
  const button = (label, onclick, primary = false) => el('button', { class: `btn${primary ? ' primary' : ''}`, type: 'button', text: label, onclick });

  api.files.stat(agentId, file).then(async (info) => {
    card.querySelector('.file-name').textContent = info.name;
    meta.textContent = `${kindOf(info.mime)} · ${formatBytes(info.size)}`;
    if (canPreview(info)) {
      card.classList.add('viewable');
      card.querySelector('.file-row').addEventListener('click', (event) => {
        if (!event.target.closest('button')) openViewer(agentId, file, info);
      });
      actions.append(button('View', () => openViewer(agentId, file, info)));
    } else if (OPENABLE.test(info.name)) {
      actions.append(button('Open', async (event) => {
        const target = event.currentTarget;
        target.disabled = true;
        say(info.size > 4 * 1024 * 1024 ? 'Getting the file…' : '');
        try {
          await api.files.open(agentId, file);
          say('');
        } catch (error) {
          say(cleanError(error), true);
        } finally {
          target.disabled = false;
        }
      }));
    }
    actions.append(button('Save…', async (event) => {
      const target = event.currentTarget;
      target.disabled = true;
      try {
        const saved = await api.files.save(agentId, file);
        if (saved) {
          say('');
          note.replaceChildren(el('span', { text: `Saved to ${saved.path} ` }), el('button', { class: 'link', type: 'button', text: 'Show in Finder', onclick: () => api.files.reveal(agentId, file, saved.path) }));
          note.classList.remove('error');
          note.hidden = false;
        }
      } catch (error) {
        say(cleanError(error), true);
      } finally {
        target.disabled = false;
      }
    }, true));
    if (PREVIEWABLE.has(info.mime) && info.size <= PREVIEW_BYTES) {
      const url = URL.createObjectURL(new Blob(await readAll(agentId, file, info.size), { type: info.mime }));
      const img = el('img', { src: url, alt: info.name });
      img.addEventListener('click', () => openViewer(agentId, file, info));
      preview.append(img);
      preview.hidden = false;
    }
  }).catch((error) => {
    card.classList.add('missing');
    meta.textContent = 'Not available';
    say(cleanError(error), true);
  });
  return card;
}

/** The files a send_to_user call or background post handed over, or null when there are none. */
export function fileList(agentId, files) {
  if (!Array.isArray(files) || !files.length) return null;
  return el('div', { class: 'file-list' }, ...files.map((f) => fileCard(agentId, typeof f === 'string' ? f : f.path)));
}
