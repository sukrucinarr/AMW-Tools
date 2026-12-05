// Attachments in the message box: the + button (pick files), paste (images and
// files), drag and drop anywhere on the window, and screenshots. Images are
// resized here before they're sent (the API takes at most 5 MB per image, and a
// Retina screenshot is often bigger), with EXIF orientation applied; other files
// are sent as they are and saved in the agent's folder on its computer. They
// upload in pieces as soon as they're added (up to the computer's limits, 250 MB
// and 1 GB for videos by default), so sending is quick; computers too old for
// uploads get them inside the message, up to 25 MB each.
import { DEVICE, ICONS, el, svg } from './render.js';

const MAX_EDGE = 2048; // long side, in pixels
const MAX_IMAGE_BYTES = 4.5 * 1024 * 1024; // under the API's 5 MB, with room for base64 rounding
const MAX_FILE_BYTES = 25 * 1024 * 1024;
const MAX_IMAGES = 20;
const MAX_FILES = 10;
// One message travels as a single RPC frame (base64 grows it by a third) and
// hopbot-server accepts frames up to 64 MB; this keeps a message well under that.
export const MAX_MESSAGE_BYTES = 40 * 1024 * 1024;
const KEEP_AS_IS = new Set(['image/png', 'image/jpeg', 'image/gif', 'image/webp']);

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  if (bytes < 1024 ** 3) return `${(bytes / 1024 / 1024).toFixed(bytes < 10 * 1024 * 1024 ? 1 : 0)} MB`;
  return `${(bytes / 1024 ** 3).toFixed(bytes % 1024 ** 3 ? 1 : 0)} GB`;
}

const isVideo = (name, type) => type.startsWith('video/') || /\.(mp4|mov|m4v|webm|avi|mkv|3gp|mpe?g|wmv)$/i.test(name);

async function toBase64(blob) {
  const buffer = new Uint8Array(await blob.arrayBuffer());
  let binary = '';
  for (let i = 0; i < buffer.length; i += 0x8000) binary += String.fromCharCode(...buffer.subarray(i, i + 0x8000));
  return btoa(binary);
}

function base64ToBlob(data, type) {
  const binary = atob(data);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  return new Blob([bytes], { type });
}

/** HEIC/HEIF (iPhone photos): Chromium can't decode them, so macOS converts them to JPEG. */
async function convertHeic(blob, name) {
  try {
    const jpeg = await window.hopbot.images.toJpeg(await toBase64(blob));
    return base64ToBlob(jpeg, 'image/jpeg');
  } catch {
    throw new Error(`${name} is a HEIC photo this ${DEVICE} couldn't convert; export it as JPEG first.`);
  }
}

/** Resizes and re-encodes an image when it's too big or not a type the model takes. */
export async function prepareImage(blob, name = 'image') {
  let bitmap;
  try {
    bitmap = await createImageBitmap(blob, { imageOrientation: 'from-image' });
  } catch {
    throw new Error(`${name} couldn't be opened as an image${/heic|heif/i.test(blob.type || name) ? ' (HEIC isn’t supported here; export it as JPEG first)' : ''}.`);
  }
  const { width, height } = bitmap;
  const fits = Math.max(width, height) <= MAX_EDGE && blob.size <= MAX_IMAGE_BYTES;
  // GIFs stay as they are when they fit (re-encoding would drop the animation).
  if (fits && KEEP_AS_IS.has(blob.type)) {
    bitmap.close();
    return { blob, mediaType: blob.type, width, height };
  }
  const scale = Math.min(1, MAX_EDGE / Math.max(width, height));
  let w = Math.max(1, Math.round(width * scale));
  let h = Math.max(1, Math.round(height * scale));
  // Screenshots and graphics stay sharp as PNG when small enough; photos become JPEG.
  for (let attempt = 0; attempt < 6; attempt++) {
    const canvas = new OffscreenCanvas(w, h);
    const ctx = canvas.getContext('2d');
    ctx.drawImage(bitmap, 0, 0, w, h);
    const png = blob.type === 'image/png' && attempt === 0 ? await canvas.convertToBlob({ type: 'image/png' }) : null;
    const out = png && png.size <= MAX_IMAGE_BYTES ? png : await canvas.convertToBlob({ type: 'image/jpeg', quality: Math.max(0.6, 0.9 - attempt * 0.08) });
    if (out.size <= MAX_IMAGE_BYTES) {
      bitmap.close();
      return { blob: out, mediaType: out.type, width: w, height: h };
    }
    w = Math.round(w * 0.8);
    h = Math.round(h * 0.8);
  }
  bitmap.close();
  throw new Error(`${name} is too large to send, even after shrinking it.`);
}

/**
 * @param {object} deps
 * @param {HTMLElement} deps.strip  where attachment chips show
 * @param {HTMLElement} deps.button  the + button
 * @param {HTMLTextAreaElement} deps.input  the message box (paste target)
 * @param {(message: string) => void} deps.onError
 * @param {() => void} deps.onChange  attachments were added or removed
 * @param {() => object | null | undefined} deps.limits  the active computer's upload limits (none on older servers)
 */
export function initAttachments({ strip, button, input, onError, onChange, limits = () => null }) {
  // { id, kind: 'image'|'file', name, mediaType, size, blob, url, width?, height?,
  //   upload?: { id, progress, state: 'uploading'|'done'|'failed', error, done: Promise } }
  let items = [];
  let counter = 0;
  const uploads = window.hopbot.uploads;

  const picker = el('input', { type: 'file', multiple: true, hidden: true });
  document.body.append(picker);
  const dropHint = el('span');
  const overlay = el('div', { class: 'drop-overlay', hidden: true }, el('div', {}, svg(ICONS.plus), el('b', { text: 'Drop files to add to the chat' }), dropHint));
  document.body.append(overlay);
  const sizeHint = () => {
    const l = limits();
    return l ? `Images, documents and other files up to ${formatBytes(l.fileBytes)} each, videos up to ${formatBytes(l.videoBytes)}` : `Images, PDFs and other files, up to ${formatBytes(MAX_FILE_BYTES)} each`;
  };

  function render() {
    strip.replaceChildren(...items.map((item) => {
      const remove = el('button', { type: 'button', class: 'attachment-remove', title: `Remove ${item.name}`, onclick: () => removeItem(item.id) }, svg(ICONS.close));
      if (item.kind === 'image') {
        return el('div', { class: 'attachment', title: `${item.name} · ${item.width}×${item.height} · ${formatBytes(item.size)}` }, el('img', { src: item.url, alt: item.name }), remove);
      }
      const kind = item.mediaType === 'application/pdf' ? 'PDF' : (item.name.includes('.') ? item.name.split('.').pop().toUpperCase().slice(0, 6) : 'File');
      const up = item.upload;
      const status = up?.state === 'uploading' ? ` · ${Math.floor(up.progress * 100)}%` : up?.state === 'failed' ? ' · Upload failed' : '';
      const chip = el('div', { class: `attachment file${up?.state === 'uploading' ? ' uploading' : ''}${up?.state === 'failed' ? ' failed' : ''}`, title: up?.error ? `${item.name}: ${up.error}` : `${item.name} · ${formatBytes(item.size)}` },
        el('span', { class: 'attachment-icon' }, svg(ICONS.file)),
        el('span', { class: 'attachment-text' }, el('b', { text: item.name }), el('span', { text: `${kind} · ${formatBytes(item.size)}${status}` })),
        remove);
      if (up?.state === 'uploading') chip.style.setProperty('--progress', String(up.progress));
      return chip;
    }));
    onChange();
  }

  /** Takes an item off the strip, cancelling its upload; resolves once the computer has the cancel. */
  function removeItem(id) {
    const item = items.find((i) => i.id === id);
    if (item?.url) URL.revokeObjectURL(item.url);
    let cancelled = Promise.resolve();
    if (item?.upload) {
      item.upload.cancelled = true;
      if (item.upload.id) cancelled = uploads.cancel(item.upload.id).catch(() => {});
    }
    items = items.filter((i) => i.id !== id);
    render();
    return cancelled;
  }

  /** What travels inside the message (images and files on older computers; originals are optional and not counted). */
  const totalBytes = () => items.reduce((sum, item) => sum + (item.upload ? 0 : item.size), 0);

  /** Sends a file to the computer in pieces, updating its chip as it goes. */
  async function startUpload(item) {
    const up = item.upload;
    try {
      const { uploadId, chunkBytes } = await uploads.begin({ name: item.name, size: item.size, mediaType: item.mediaType });
      up.id = uploadId;
      if (up.cancelled) return uploads.cancel(uploadId).catch(() => {});
      for (let offset = 0; offset < item.size; offset += chunkBytes) {
        await uploads.chunk(uploadId, offset, await toBase64(item.blob.slice(offset, offset + chunkBytes)));
        if (up.cancelled) return;
        up.progress = Math.min(1, (offset + chunkBytes) / item.size);
        render();
      }
      await uploads.finish(uploadId);
      up.state = 'done';
    } catch (error) {
      if (up.cancelled) return;
      up.state = 'failed';
      up.error = String(error?.message ?? error).replace(/^Error invoking remote method '[^']+': (Error: )?/, '');
      onError(`Couldn't upload ${item.name}: ${up.error}`);
    }
    render();
  }

  async function addBlob(blob, name) {
    const isImage = blob.type.startsWith('image/') || /\.(heic|heif)$/i.test(name);
    if (isImage) {
      if (items.filter((i) => i.kind === 'image').length >= MAX_IMAGES) throw new Error(`Only ${MAX_IMAGES} images fit in one message.`);
      let source = blob;
      if (/heic|heif/i.test(blob.type) || /\.(heic|heif)$/i.test(name)) source = await convertHeic(blob, name);
      const prepared = await prepareImage(source, name);
      if (totalBytes() + prepared.blob.size > MAX_MESSAGE_BYTES) throw new Error(`${name} doesn't fit: attachments in one message can total ${formatBytes(MAX_MESSAGE_BYTES)}. Send it in another message.`);
      // The full-size original goes into the agent's folder too, unless it's what's being sent anyway.
      const original = prepared.blob === blob || blob.size > MAX_FILE_BYTES ? null : blob;
      items.push({ id: ++counter, kind: 'image', name, mediaType: prepared.mediaType, size: prepared.blob.size, blob: prepared.blob, original, url: URL.createObjectURL(prepared.blob), width: prepared.width, height: prepared.height });
      return;
    }
    if (!blob.size) throw new Error(`${name} is empty, so it wasn't attached.`);
    const l = limits();
    if (l) {
      // Uploaded in pieces now, named in the message when it's sent.
      const mediaType = blob.type || 'application/octet-stream';
      const video = isVideo(name, mediaType);
      const max = video ? l.videoBytes : l.fileBytes;
      if (items.filter((i) => i.kind === 'file').length >= l.files) throw new Error(`Only ${l.files} files fit in one message.`);
      if (blob.size > max) throw new Error(`"${name}" is too large to attach (max ${formatBytes(max)}${video ? ' for videos' : ''}).`);
      const uploading = items.reduce((sum, i) => sum + (i.upload ? i.size : 0), 0);
      if (uploading + blob.size > l.messageBytes) throw new Error(`${name} doesn't fit: attachments in one message can total ${formatBytes(l.messageBytes)}. Send it in another message.`);
      const item = { id: ++counter, kind: 'file', name, mediaType, size: blob.size, blob, upload: { id: null, progress: 0, state: 'uploading', error: null, cancelled: false } };
      item.upload.done = startUpload(item);
      items.push(item);
      return;
    }
    if (items.filter((i) => i.kind === 'file').length >= MAX_FILES) throw new Error(`Only ${MAX_FILES} files fit in one message.`);
    if (blob.size > MAX_FILE_BYTES) throw new Error(`${name} is ${formatBytes(blob.size)}; files can be at most 25 MB.`);
    if (totalBytes() + blob.size > MAX_MESSAGE_BYTES) throw new Error(`${name} doesn't fit: attachments in one message can total ${formatBytes(MAX_MESSAGE_BYTES)}. Send it in another message.`);
    items.push({ id: ++counter, kind: 'file', name, mediaType: blob.type || 'application/octet-stream', size: blob.size, blob });
  }

  async function addFiles(files) {
    for (const file of files) {
      try {
        await addBlob(file, file.name || 'pasted');
      } catch (error) {
        onError(error.message);
      }
    }
    render();
    input.focus();
  }

  picker.addEventListener('change', () => {
    addFiles([...picker.files]);
    picker.value = '';
  });
  button.addEventListener('click', () => picker.click());

  // Paste: images and files from the clipboard, in the message box or anywhere in the
  // window outside other fields; a pasted data:image URL becomes an image. Text pastes as usual.
  document.addEventListener('paste', (event) => {
    const target = event.target;
    const elsewhere = target !== input && (target.closest?.('input, textarea, [contenteditable="true"], dialog') || input.disabled);
    if (elsewhere) return;
    let files = [...(event.clipboardData?.files ?? [])];
    const pasted = event.clipboardData?.getData('text/plain') ?? '';
    const dataUrl = /^data:(image\/(png|jpeg|gif|webp));base64,([A-Za-z0-9+/=]+)$/.exec(pasted.trim());
    if (!files.length && dataUrl) files = [new File([base64ToBlob(dataUrl[3], dataUrl[1])], `pasted-image.${dataUrl[2].replace('jpeg', 'jpg')}`, { type: dataUrl[1] })];
    if (!files.length) {
      // Text pasted outside any field goes into the message box.
      if (target !== input && pasted && !input.disabled) {
        event.preventDefault();
        input.focus();
        input.setRangeText(pasted, input.selectionStart, input.selectionEnd, 'end');
        input.dispatchEvent(new Event('input', { bubbles: true }));
      }
      return;
    }
    event.preventDefault();
    addFiles(files.map((f, i) => (f.name && f.name !== 'image.png' ? f : new File([f], `Pasted image${files.length > 1 ? ` ${i + 1}` : ''}.${(f.type.split('/')[1] || 'png').replace('jpeg', 'jpg')}`, { type: f.type }))));
  });

  // Drag and drop anywhere on the window (not into dialogs).
  let depth = 0;
  const hasFiles = (event) => [...(event.dataTransfer?.types ?? [])].includes('Files');
  window.addEventListener('dragenter', (event) => {
    if (!hasFiles(event) || document.querySelector('dialog[open]') || input.disabled) return;
    event.preventDefault();
    depth += 1;
    dropHint.textContent = sizeHint();
    overlay.hidden = false;
  });
  window.addEventListener('dragover', (event) => {
    if (hasFiles(event)) event.preventDefault();
  });
  window.addEventListener('dragleave', (event) => {
    if (!hasFiles(event)) return;
    depth = Math.max(0, depth - 1);
    if (!depth) overlay.hidden = true;
  });
  window.addEventListener('drop', (event) => {
    if (!hasFiles(event)) return;
    event.preventDefault();
    depth = 0;
    overlay.hidden = true;
    if (document.querySelector('dialog[open]') || input.disabled) return;
    addFiles([...event.dataTransfer.files]);
  });

  // Backspace in an empty message box removes the last attachment.
  input.addEventListener('keydown', (event) => {
    if (event.key === 'Backspace' && !input.value && items.length && input.selectionStart === 0) {
      event.preventDefault();
      removeItem(items.at(-1).id);
    }
  });

  return {
    get count() {
      return items.length;
    },
    /** A PNG from the screenshot button or hotkey, as base64. */
    async addScreenshot(base64) {
      try {
        await addBlob(base64ToBlob(base64, 'image/png'), `Screenshot ${new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}.png`);
      } catch (error) {
        onError(error.message);
      }
      render();
    },
    /** Whether files are still uploading (Send waits for them). */
    get uploading() {
      return items.some((i) => i.upload?.state === 'uploading');
    },
    /**
     * Everything attached, ready for agent.send, once uploads have finished
     * (including files added while waiting): `message`, and the `ids` of the
     * items in it. Nothing is cleared: call clear(ids) once the message was
     * accepted, so a failed send keeps the attachments. Full-size originals ride
     * along only while the message stays under its budget.
     */
    async payload() {
      while (items.some((i) => i.upload?.state === 'uploading')) await Promise.all(items.map((i) => i.upload?.done));
      const sending = [...items];
      const failed = sending.find((i) => i.upload?.state === 'failed');
      if (failed) throw new Error(`${failed.name} didn't upload (${failed.upload.error}). Remove it, or attach it again.`);
      const images = [];
      const files = [];
      const uploaded = [];
      let budget = MAX_MESSAGE_BYTES - totalBytes();
      for (const item of sending) {
        if (item.upload) {
          uploaded.push(item.upload.id);
          continue;
        }
        const data = await toBase64(item.blob);
        if (item.kind !== 'image') {
          files.push({ data, mediaType: item.mediaType, name: item.name });
          continue;
        }
        const keepOriginal = item.original && item.original.size <= budget;
        if (keepOriginal) budget -= item.original.size;
        images.push({ data, mediaType: item.mediaType, name: item.name, ...(keepOriginal ? { original: { data: await toBase64(item.original), mediaType: item.original.type || 'application/octet-stream', name: item.name } } : {}) });
      }
      return { message: { images, files, ...(uploaded.length ? { uploads: uploaded } : {}) }, ids: sending.map((i) => i.id) };
    },
    /** Takes the items in `ids` off the strip (after a successful send: sent uploads now belong to the agent). */
    clear(ids) {
      const sent = new Set(ids);
      for (const item of items) if (sent.has(item.id) && item.url) URL.revokeObjectURL(item.url);
      items = items.filter((i) => !sent.has(i.id));
      render();
    },
    /** Drops everything, cancelling uploads (before switching to another computer); resolves once they're cancelled. */
    discard() {
      return Promise.all([...items].map((item) => removeItem(item.id)));
    },
  };
}
