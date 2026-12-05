// Files agents hand to the user (send_to_user with files): copying one from the
// active computer to this Mac, either where the user picks (Save…) or into a
// cache folder to open it in its default app. Bytes come through the runtime's
// files.read in chunks, so this works the same for This Mac and for a server.
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';

// Opened with the Mac's default app only when it's a document, picture or media
// file. Anything that could run (scripts, apps, installers…) is offered as Save… only.
export const OPENABLE = new Set([
  '.pdf', '.png', '.jpg', '.jpeg', '.gif', '.webp', '.heic', '.bmp', '.tiff', '.tif', '.svg',
  '.mp4', '.mov', '.m4v', '.webm', '.mp3', '.wav', '.m4a', '.aac', '.flac', '.ogg',
  '.txt', '.md', '.csv', '.tsv', '.json', '.log', '.rtf', '.yaml', '.yml', '.xml',
  '.docx', '.doc', '.xlsx', '.xls', '.pptx', '.ppt', '.key', '.pages', '.numbers', '.odt', '.ods', '.odp', '.epub',
]);

export const canOpen = (name) => OPENABLE.has(path.extname(name).toLowerCase());

/** A file name safe to create on this Mac (no folders, no hidden or empty names). */
export function safeName(name) {
  const base = path.basename(String(name ?? '')).replace(/[\u0000-\u001f/\\:]/g, '_').replace(/^\.+/, '').trim();
  return base.slice(0, 200) || 'file';
}

/** Streams a shared file from `runtime` into `dest`, via a .part file renamed at the end. */
export async function download(runtime, agentId, file, dest, { onProgress } = {}) {
  const part = `${dest}.part`;
  const handle = await fs.promises.open(part, 'w', 0o600);
  try {
    let offset = 0;
    let first = null;
    for (;;) {
      const chunk = await runtime.call('files.read', [agentId, file, offset]);
      // A file that changes mid-download would leave a mix of old and new bytes.
      first ??= chunk;
      if (chunk.size !== first.size || chunk.modifiedAt !== first.modifiedAt) throw new Error('The file changed while it was being copied. Try again.');
      const bytes = Buffer.from(chunk.data, 'base64');
      await handle.write(bytes, 0, bytes.length, offset);
      offset += bytes.length;
      onProgress?.(offset, chunk.size);
      if (chunk.eof || !bytes.length) break;
    }
  } catch (error) {
    await handle.close().catch(() => {});
    await fs.promises.rm(part, { force: true });
    throw error;
  }
  await handle.close();
  await fs.promises.rename(part, dest);
  return dest;
}

/**
 * Copies a shared file into the cache, keyed by computer, path, size and time, so
 * opening it twice doesn't download it twice.
 */
export async function cached(runtime, cacheDir, computerId, agentId, file) {
  const info = await runtime.call('files.stat', [agentId, file]);
  const key = crypto.createHash('sha256').update(JSON.stringify([computerId, info.path, info.size, info.modifiedAt])).digest('hex').slice(0, 24);
  const dir = path.join(cacheDir, key);
  const dest = path.join(dir, safeName(info.name));
  if (fs.existsSync(dest)) return { info, local: dest };
  fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
  await download(runtime, agentId, file, dest);
  return { info, local: dest };
}
