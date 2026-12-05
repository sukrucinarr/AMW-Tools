// Large attachments arrive in pieces before their message is sent: the app
// begins an upload, sends 4 MiB chunks in order and finishes it, usually while
// the user is still typing; agent.send then names the upload and the file moves
// into the agent's workspace (src/core/attachments.js). Pieces wait in a staging
// folder, not the workspace, so a message that's never sent leaves nothing
// behind: staging is emptied when the runtime starts and swept of old uploads.
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';

const MB = 1024 * 1024;

/** Defaults; a computer's owner can change the per-file sizes in settings (maxUploadMB, maxVideoUploadMB). */
export const UPLOAD_LIMITS = {
  fileBytes: 250 * MB,
  videoBytes: 1024 * MB,
  files: 20, // per message
  messageBytes: 2048 * MB,
  chunkBytes: 4 * MB,
};
const MAX_ACTIVE = 40; // uploads in progress or waiting to be sent, at once
const STALE_MS = 24 * 60 * 60 * 1000; // a finished upload whose message was never sent
const STALLED_MS = 60 * 60 * 1000; // an upload that stopped arriving (a dropped connection, an app that quit)
const SWEEP_MS = 10 * 60 * 1000;
const FREE_SPACE_MARGIN = 512 * MB; // never fill the disk to the last byte

const VIDEO_EXT = /\.(mp4|mov|m4v|webm|avi|mkv|3gp|mpe?g|wmv)$/i;
export const isVideo = (name = '', mediaType = '') => mediaType.startsWith('video/') || VIDEO_EXT.test(name);

export class UploadError extends Error {}

export function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < MB) return `${Math.round(bytes / 1024)} KB`;
  if (bytes < 1024 * MB) return `${(bytes / MB).toFixed(bytes < 10 * MB ? 1 : 0)} MB`;
  return `${(bytes / 1024 / MB).toFixed(bytes % (1024 * MB) ? 1 : 0)} GB`;
}

export class Uploads {
  /**
   * @param {string} dir  the staging folder (emptied now: no upload survives a restart)
   * @param {{ limits?: () => typeof UPLOAD_LIMITS, freeBytes?: (dir: string) => number, now?: () => number }} [options]
   */
  constructor(dir, { limits = () => UPLOAD_LIMITS, freeBytes = defaultFreeBytes, now = Date.now } = {}) {
    this.dir = dir;
    this.getLimits = limits;
    this.freeBytes = freeBytes;
    this.now = now;
    this.items = new Map(); // id -> { name, size, mediaType, received, path, done, at }
    fs.rmSync(dir, { recursive: true, force: true });
    fs.mkdirSync(dir, { recursive: true });
    this.timer = setInterval(() => this.sweep(), SWEEP_MS);
    this.timer.unref?.();
  }

  dispose() {
    clearInterval(this.timer);
  }

  limits() {
    return { ...this.getLimits() };
  }

  /** Starts an upload after checking its size; returns its id and the chunk size to send. */
  begin({ name, size, mediaType } = {}) {
    this.sweep();
    const label = `"${String(name ?? 'file').slice(0, 120)}"`;
    if (!Number.isSafeInteger(size) || size < 0) throw new UploadError(`${label} has no size.`);
    if (size === 0) throw new UploadError(`${label} is empty, so it wasn't attached.`);
    const limits = this.getLimits();
    const video = isVideo(name, mediaType);
    const max = video ? limits.videoBytes : limits.fileBytes;
    if (size > max) throw new UploadError(`${label} is too large to attach (max ${formatBytes(max)}${video ? ' for videos' : ''}).`);
    if (this.items.size >= MAX_ACTIVE) throw new UploadError('Too many attachments are waiting to be sent. Send or remove some first.');
    const staged = [...this.items.values()].reduce((sum, item) => sum + item.size, 0);
    const free = this.freeBytes(this.dir);
    if (free !== null && staged + size > free - FREE_SPACE_MARGIN) throw new UploadError(`There isn't enough free disk space on this computer for ${label} (${formatBytes(size)}).`);
    const id = crypto.randomUUID();
    const file = path.join(this.dir, `${id}.part`);
    fs.writeFileSync(file, '');
    this.items.set(id, { name: String(name ?? 'file'), size, mediaType: typeof mediaType === 'string' && mediaType ? mediaType : 'application/octet-stream', received: 0, path: file, done: false, at: this.now() });
    return { uploadId: id, chunkBytes: limits.chunkBytes };
  }

  /** Appends the next piece; chunks must come in order. */
  chunk(id, offset, data) {
    const item = this.#get(id);
    if (item.done) throw new UploadError('This upload is already finished.');
    if (offset !== item.received) throw new UploadError(`Expected the piece at byte ${item.received}, got ${offset}.`);
    if (typeof data !== 'string' || !/^[A-Za-z0-9+/]*={0,2}$/.test(data)) throw new UploadError('A piece of the file could not be read.');
    const bytes = Buffer.from(data, 'base64');
    if (!bytes.length) throw new UploadError('A piece of the file was empty.');
    if (bytes.length > this.getLimits().chunkBytes) throw new UploadError('A piece of the file was too big.');
    if (item.received + bytes.length > item.size) throw new UploadError(`"${item.name}" is bigger than it said it was.`);
    fs.appendFileSync(item.path, bytes);
    item.received += bytes.length;
    item.at = this.now();
    return { received: item.received };
  }

  /** Marks an upload complete once every byte has arrived. */
  finish(id) {
    const item = this.#get(id);
    if (item.received !== item.size) throw new UploadError(`"${item.name}" didn't finish uploading (${formatBytes(item.received)} of ${formatBytes(item.size)}).`);
    item.done = true;
    item.at = this.now();
    return { uploadId: id, name: item.name, size: item.size, mediaType: item.mediaType };
  }

  cancel(id) {
    const item = this.items.get(id);
    if (!item) return false;
    this.items.delete(id);
    fs.rmSync(item.path, { force: true });
    return true;
  }

  /** A finished upload, still staged (for checking a message before anything moves). */
  peek(id) {
    const item = this.items.get(typeof id === 'string' ? id : '');
    if (!item) throw new UploadError('An attachment is no longer on this computer. Attach it again.');
    if (!item.done) throw new UploadError(`"${item.name}" is still uploading.`);
    return { name: item.name, size: item.size, mediaType: item.mediaType, path: item.path };
  }

  /** Hands a finished upload over: the caller moves its file; it's no longer tracked. */
  take(id) {
    const info = this.peek(id);
    this.items.delete(id);
    return info;
  }

  /**
   * Drops uploads that stopped arriving an hour ago (an app that quit or lost
   * its connection mid-upload, so its cancel never came), and finished ones
   * whose message wasn't sent within a day. Runs every few minutes.
   */
  sweep() {
    const now = this.now();
    for (const [id, item] of this.items) if (now - item.at > (item.done ? STALE_MS : STALLED_MS)) this.cancel(id);
  }

  #get(id) {
    const item = this.items.get(typeof id === 'string' ? id : '');
    if (!item) throw new UploadError('This upload has expired or was cancelled. Attach the file again.');
    return item;
  }
}

function defaultFreeBytes(dir) {
  try {
    const stats = fs.statfsSync(dir);
    return stats.bavail * stats.bsize;
  } catch {
    return null; // unknown: don't block uploads on it
  }
}

/**
 * Moves a staged file to its place in the workspace (a rename when it's on the
 * same disk, else a copy).
 */
export function moveFile(from, to) {
  try {
    fs.renameSync(from, to);
  } catch (error) {
    if (error.code !== 'EXDEV') throw error;
    fs.copyFileSync(from, to);
    fs.rmSync(from, { force: true });
  }
}
