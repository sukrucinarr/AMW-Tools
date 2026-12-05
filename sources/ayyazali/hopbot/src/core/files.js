// Files an agent hands to the user with send_to_user. The app shows them in the
// chat and reads them through the runtime (locally, or from hopbot-server over the
// RPC connection) in chunks, so the same code previews and downloads files on This
// Mac and on a server. Only files inside the HopBot workspace folder can be read:
// every requested path is resolved, symlinks are followed, and anything outside
// is refused.
import fs from 'node:fs/promises';
import path from 'node:path';
import { resolveInside } from './tools/editor.js';

export const FILE_LIMITS = { perMessage: 10, chunk: 4 * 1024 * 1024, bytes: 2 * 1024 * 1024 * 1024 };

const MIME = {
  '.pdf': 'application/pdf',
  '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.gif': 'image/gif', '.webp': 'image/webp', '.svg': 'image/svg+xml', '.heic': 'image/heic', '.bmp': 'image/bmp', '.ico': 'image/x-icon',
  '.mp4': 'video/mp4', '.mov': 'video/quicktime', '.webm': 'video/webm', '.m4v': 'video/x-m4v',
  '.mp3': 'audio/mpeg', '.wav': 'audio/wav', '.m4a': 'audio/mp4', '.ogg': 'audio/ogg', '.flac': 'audio/flac',
  '.txt': 'text/plain', '.md': 'text/markdown', '.csv': 'text/csv', '.tsv': 'text/tab-separated-values', '.json': 'application/json', '.log': 'text/plain',
  '.html': 'text/html', '.htm': 'text/html', '.xml': 'application/xml', '.yaml': 'text/yaml', '.yml': 'text/yaml',
  '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', '.doc': 'application/msword',
  '.xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', '.xls': 'application/vnd.ms-excel',
  '.pptx': 'application/vnd.openxmlformats-officedocument.presentationml.presentation', '.ppt': 'application/vnd.ms-powerpoint',
  '.key': 'application/vnd.apple.keynote', '.pages': 'application/vnd.apple.pages', '.numbers': 'application/vnd.apple.numbers', '.rtf': 'application/rtf', '.odt': 'application/vnd.oasis.opendocument.text',
  '.zip': 'application/zip', '.gz': 'application/gzip', '.tar': 'application/x-tar',
};

export function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  const units = ['KB', 'MB', 'GB'];
  let value = bytes / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) { value /= 1024; unit += 1; }
  return `${value < 10 ? value.toFixed(1) : Math.round(value)} ${units[unit]}`;
}

export const mimeFor = (name) => MIME[path.extname(name).toLowerCase()] ?? 'application/octet-stream';

export class FileAccessError extends Error {}

/**
 * Resolves a path an agent gave (absolute, or relative to its own folder) to a
 * regular file inside the workspace root.
 */
export async function resolveSharedFile(root, base, requested) {
  if (typeof requested !== 'string' || !requested.trim()) throw new FileAccessError('path is required');
  let real;
  try {
    real = await resolveInside(root, path.resolve(base, requested.trim()));
  } catch (error) {
    if (error.code === 'ENOENT') throw new FileAccessError(`${requested} doesn't exist`);
    throw new FileAccessError(`${requested} is outside the HopBot workspace (${root}). Copy it into your folder first.`);
  }
  let stat;
  try {
    stat = await fs.stat(real);
  } catch {
    throw new FileAccessError(`${requested} doesn't exist`);
  }
  if (!stat.isFile()) throw new FileAccessError(`${requested} is not a file`);
  if (stat.size > FILE_LIMITS.bytes) throw new FileAccessError(`${requested} is larger than ${FILE_LIMITS.bytes / 1024 ** 3} GB`);
  return { path: real, name: path.basename(real), size: stat.size, modifiedAt: stat.mtimeMs, mime: mimeFor(real) };
}

/** Reads up to FILE_LIMITS.chunk bytes of a shared file, base64-encoded for the RPC. */
export async function readSharedChunk(root, base, requested, offset = 0, length = FILE_LIMITS.chunk) {
  const info = await resolveSharedFile(root, base, requested);
  const start = Math.max(0, Math.floor(Number(offset) || 0));
  const want = Math.min(FILE_LIMITS.chunk, Math.max(0, Math.floor(Number(length) || FILE_LIMITS.chunk)), Math.max(0, info.size - start));
  const handle = await fs.open(info.path, 'r');
  try {
    const buffer = Buffer.alloc(want);
    const { bytesRead } = await handle.read(buffer, 0, want, start);
    return { data: buffer.subarray(0, bytesRead).toString('base64'), offset: start, size: info.size, modifiedAt: info.modifiedAt, eof: start + bytesRead >= info.size };
  } finally {
    await handle.close();
  }
}
