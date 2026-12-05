// What the user attaches to a message: images go to the model as image blocks,
// PDFs as document blocks, and every non-image file is also saved into the
// agent's workspace (uploads/<date>/) so its tools can open it, on whichever
// computer the agent runs. The model is told where each
// saved file is in a short <attachments> note. The app resizes images before
// sending; the limits here are the API's and keep a message reasonable.
// Small files can come inline (base64 in the message); large ones are uploaded
// in pieces first (src/core/uploads.js) and named here by their upload id.
import fs from 'node:fs';
import path from 'node:path';
import { formatBytes as sizeLabel, moveFile } from './uploads.js';

export const ATTACHMENT_LIMITS = {
  images: 20,
  files: 10,
  imageBytes: 5 * 1024 * 1024, // the API's limit per image
  fileBytes: 25 * 1024 * 1024,
  pdfDocumentBytes: 20 * 1024 * 1024, // larger PDFs are only saved, not read inline
  totalBytes: 45 * 1024 * 1024, // with base64, one message stays under hopbot-server's 64 MB frame limit
};
export const IMAGE_TYPES = new Set(['image/png', 'image/jpeg', 'image/gif', 'image/webp']);
export const ATTACHMENTS_MARKER = '<attachments>';

export class AttachmentError extends Error {}

const bytesOf = (base64) => Math.floor((base64.length * 3) / 4) - (base64.endsWith('==') ? 2 : base64.endsWith('=') ? 1 : 0);
const isBase64 = (s) => typeof s === 'string' && s.length > 0 && /^[A-Za-z0-9+/]+={0,2}$/.test(s);

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/** A file name safe to create: no folders, no leading dots, nothing odd. */
export function safeFileName(name) {
  const base = path.basename(String(name ?? '')).replace(/[\u0000-\u001f/\\:*?"<>|]/g, '_').replace(/^\.+/, '').trim().slice(0, 120);
  return base || 'attachment';
}

/** Where a new upload goes: <workspace>/uploads/<yyyy-mm-dd>/<name>, numbered if the name is taken. */
function uploadPath(workspace, name, date = new Date()) {
  const dir = path.join(workspace, 'uploads', date.toISOString().slice(0, 10));
  fs.mkdirSync(dir, { recursive: true });
  const safe = safeFileName(name);
  const ext = path.extname(safe);
  const stem = safe.slice(0, safe.length - ext.length) || 'attachment';
  let candidate = path.join(dir, safe);
  for (let n = 2; fs.existsSync(candidate); n++) candidate = path.join(dir, `${stem} (${n})${ext}`);
  return candidate;
}

/**
 * Builds the content blocks for a user message.
 * @param {{ text?: string, images?: Array<string|{data, mediaType?, name?, upload?}>, files?: Array<{name, mediaType?, data}>, uploads?: string[] }} payload
 *   a bare string image is a PNG (screenshots from older apps); an image's `upload`
 *   is its full-size original, uploaded in pieces; `uploads` are other uploaded files
 * @param {{ workspace: string, uploads?: import('./uploads.js').Uploads }} options
 *   the agent's folder, for saved files, and the computer's staged uploads
 */
export function buildUserContent({ text, images = [], files = [], uploads = [] } = {}, { workspace, uploads: staged } = {}) {
  if (!Array.isArray(images) || !Array.isArray(files) || !Array.isArray(uploads)) throw new AttachmentError('images, files and uploads must be lists');
  if (images.length > ATTACHMENT_LIMITS.images) throw new AttachmentError(`Only ${ATTACHMENT_LIMITS.images} images fit in one message.`);
  if (files.length > ATTACHMENT_LIMITS.files) throw new AttachmentError(`Only ${ATTACHMENT_LIMITS.files} files fit in one message.`);
  // Uploaded files are checked before anything is written, so a bad message moves nothing.
  const pieces = [];
  if (uploads.length) {
    if (!staged) throw new AttachmentError('This computer can’t take uploaded files.');
    const limits = staged.limits();
    if (files.length + uploads.length > limits.files) throw new AttachmentError(`Only ${limits.files} files fit in one message.`);
    for (const id of uploads) pieces.push({ id, ...staged.peek(id) });
    const sum = pieces.reduce((n, p) => n + p.size, 0);
    if (sum > limits.messageBytes) throw new AttachmentError(`Attachments in one message can total ${sizeLabel(limits.messageBytes)}.`);
    if (!workspace) throw new AttachmentError('There is no workspace folder to save files in.');
  }
  let total = 0;
  const blocks = [];
  const originals = [];
  for (const image of images) {
    const { data, mediaType = 'image/png', name, original } = typeof image === 'string' ? { data: image } : image ?? {};
    if (!isBase64(data)) throw new AttachmentError('An image could not be read.');
    if (!IMAGE_TYPES.has(mediaType)) throw new AttachmentError(`${name ?? 'An image'} is a ${mediaType} image; attach PNG, JPEG, GIF or WebP.`);
    const size = bytesOf(data);
    if (size > ATTACHMENT_LIMITS.imageBytes) throw new AttachmentError(`${name ?? 'An image'} is ${formatBytes(size)}; images can be at most 5 MB.`);
    total += size;
    blocks.push({ type: 'image', source: { type: 'base64', media_type: mediaType, data } });
    // The app sends a smaller copy for the model to see; the full-size original is kept as a file.
    if (original?.data && isBase64(original.data)) originals.push({ name: original.name ?? name, mediaType: original.mediaType ?? mediaType, data: original.data, optional: true });
    // An original uploaded in pieces is a bonus too: if it's gone, the image still goes.
    if (typeof image?.upload === 'string' && staged && workspace) {
      try {
        pieces.push({ id: image.upload, ...staged.peek(image.upload), optional: true });
      } catch {
        // not finished or expired: skip it
      }
    }
  }
  files = [...originals, ...files];
  const saved = [];
  for (const file of files) {
    const { data, name, mediaType = 'application/octet-stream', optional = false } = file ?? {};
    if (data !== '' && !isBase64(data)) throw new AttachmentError(`${name ?? 'A file'} could not be read.`);
    const size = data ? bytesOf(data) : 0;
    // A full-size image original is a bonus: skip it rather than fail the message.
    if (optional && (!workspace || size > ATTACHMENT_LIMITS.fileBytes || total + size > ATTACHMENT_LIMITS.totalBytes)) continue;
    if (!size) throw new AttachmentError(`${safeFileName(name)} is empty, so it wasn't attached.`);
    if (size > ATTACHMENT_LIMITS.fileBytes) throw new AttachmentError(`${safeFileName(name)} is ${formatBytes(size)}; files can be at most 25 MB.`);
    total += size;
    if (total > ATTACHMENT_LIMITS.totalBytes) throw new AttachmentError('Attachments in one message can total at most 45 MB.');
    if (!workspace) throw new AttachmentError('There is no workspace folder to save files in.');
    const target = uploadPath(workspace, name);
    fs.writeFileSync(target, Buffer.from(data, 'base64'));
    saved.push({ name: path.basename(target), path: target, size, mediaType });
    // The model reads PDFs directly; it opens other files with its tools.
    if (mediaType === 'application/pdf' && size <= ATTACHMENT_LIMITS.pdfDocumentBytes) {
      blocks.push({ type: 'document', source: { type: 'base64', media_type: 'application/pdf', data }, title: path.basename(target) });
    }
  }
  for (const piece of pieces) {
    const { path: from, name, size, mediaType } = staged.take(piece.id);
    const target = uploadPath(workspace, name);
    moveFile(from, target);
    saved.push({ name: path.basename(target), path: target, size, mediaType });
    if (mediaType === 'application/pdf' && size <= ATTACHMENT_LIMITS.pdfDocumentBytes) {
      blocks.push({ type: 'document', source: { type: 'base64', media_type: 'application/pdf', data: fs.readFileSync(target).toString('base64') }, title: path.basename(target) });
    }
  }
  if (saved.length) {
    blocks.push({
      type: 'text',
      text: [ATTACHMENTS_MARKER, ...saved.map((f) => `- ${f.name} | ${f.mediaType} | ${formatBytes(f.size)} | ${f.path}`), '</attachments>', `The user attached ${saved.length === 1 ? 'this file' : 'these files'}; ${saved.length === 1 ? 'it is' : 'they are'} saved on this computer at the path${saved.length === 1 ? '' : 's'} above.`].join('\n'),
    });
  }
  if (typeof text === 'string' && text.trim()) blocks.push({ type: 'text', text });
  if (!blocks.length) throw new AttachmentError('Nothing to send.');
  return blocks;
}

/** The saved files an <attachments> note lists, for the transcript. */
export function parseAttachmentsNote(text) {
  if (typeof text !== 'string' || !text.startsWith(ATTACHMENTS_MARKER)) return null;
  // "- name | type | size | path"; names can't contain "|" (safeFileName replaces it).
  return [...text.matchAll(/^- (.+?) \| ([^|]+) \| ([^|]+) \| (.+)$/gm)].map(([, name, mediaType, size, file]) => ({ name, mediaType, size, path: file }));
}
