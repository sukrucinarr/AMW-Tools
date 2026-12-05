import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { after, test } from 'node:test';
import { buildUserContent, parseAttachmentsNote } from '../src/core/attachments.js';
import { UPLOAD_LIMITS, UploadError, Uploads, formatBytes, isVideo } from '../src/core/uploads.js';
import { makeRuntime, primaryId, send, text } from './helpers.js';

const tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'hopbot-uploads-')));
after(() => fs.rmSync(tmp, { recursive: true, force: true }));
const b64 = (s) => Buffer.from(s).toString('base64');
const MB = 1024 * 1024;

/** Uploads `content` in chunks of `size` bytes and returns the upload id. */
function upload(store, name, content, { mediaType = 'application/octet-stream', size = 4 } = {}) {
  const bytes = Buffer.from(content);
  const { uploadId } = store.begin({ name, size: bytes.length, mediaType });
  for (let offset = 0; offset < bytes.length; offset += size) store.chunk(uploadId, offset, bytes.subarray(offset, offset + size).toString('base64'));
  store.finish(uploadId);
  return uploadId;
}

test('a file arrives in ordered pieces and only counts once every byte is in', () => {
  const store = new Uploads(path.join(tmp, 'staging-a'));
  const { uploadId, chunkBytes } = store.begin({ name: 'big.zip', size: 10, mediaType: 'application/zip' });
  assert.equal(chunkBytes, UPLOAD_LIMITS.chunkBytes);
  assert.deepEqual(store.chunk(uploadId, 0, b64('hello')), { received: 5 });
  assert.throws(() => store.chunk(uploadId, 0, b64('again')), /Expected the piece at byte 5/, 'pieces must come in order');
  assert.throws(() => store.finish(uploadId), /didn't finish uploading/);
  assert.throws(() => store.peek(uploadId), /still uploading/);
  store.chunk(uploadId, 5, b64('world'));
  assert.throws(() => store.chunk(uploadId, 10, b64('!')), /bigger than it said/);
  assert.deepEqual(store.finish(uploadId), { uploadId, name: 'big.zip', size: 10, mediaType: 'application/zip' });
  assert.equal(fs.readFileSync(store.peek(uploadId).path, 'utf8'), 'helloworld');
  assert.throws(() => store.chunk(uploadId, 10, b64('x')), /already finished/);
});

test('sizes are checked before anything uploads: empty files, and the per-file and video limits', () => {
  const store = new Uploads(path.join(tmp, 'staging-b'), { limits: () => ({ ...UPLOAD_LIMITS, fileBytes: 10 * MB, videoBytes: 100 * MB }), freeBytes: () => null });
  assert.throws(() => store.begin({ name: 'empty.txt', size: 0 }), /"empty.txt" is empty, so it wasn't attached/);
  assert.throws(() => store.begin({ name: 'big.iso', size: 11 * MB }), /"big.iso" is too large to attach \(max 10 MB\)/);
  assert.ok(store.begin({ name: 'clip.mov', size: 50 * MB, mediaType: 'video/quicktime' }).uploadId, 'videos get the bigger limit');
  assert.throws(() => store.begin({ name: 'long.mp4', size: 101 * MB }), /max 100 MB for videos/);
  assert.throws(() => store.begin({ name: 'x', size: -1 }), UploadError);
});

test('a full disk refuses the upload up front', () => {
  const store = new Uploads(path.join(tmp, 'staging-c'), { freeBytes: () => 600 * MB });
  assert.ok(store.begin({ name: 'fits.bin', size: 50 * MB }));
  assert.throws(() => store.begin({ name: 'too-much.bin', size: 100 * MB }), /enough free disk space/);
});

test('removing an attachment cancels its upload; old uploads are swept; a restart empties staging', () => {
  let now = 1_000;
  const dir = path.join(tmp, 'staging-d');
  const store = new Uploads(dir, { now: () => now });
  const kept = upload(store, 'a.txt', 'aaa');
  const dropped = upload(store, 'b.txt', 'bbb');
  const file = store.peek(dropped).path;
  assert.equal(store.cancel(dropped), true);
  assert.equal(fs.existsSync(file), false);
  assert.throws(() => store.peek(dropped), /no longer on this computer/);
  const { uploadId: stalled } = store.begin({ name: 'big.mov', size: 10 });
  store.chunk(stalled, 0, Buffer.from('half').toString('base64'));
  now += 61 * 60 * 1000;
  store.sweep();
  assert.throws(() => store.chunk(stalled, 4, Buffer.from('rest').toString('base64')), /expired or was cancelled/, 'stopped arriving an hour ago');
  assert.ok(store.peek(kept), 'a finished upload waits longer for its message');
  now += 24 * 60 * 60 * 1000;
  store.sweep();
  assert.throws(() => store.peek(kept), /no longer on this computer/, 'untouched for a day');
  upload(store, 'c.txt', 'ccc');
  new Uploads(dir);
  assert.deepEqual(fs.readdirSync(dir), [], 'nothing survives a restart');
});

test('uploaded files move into the agent\'s folder when the message is sent; PDFs are also read directly', () => {
  const store = new Uploads(path.join(tmp, 'staging-e'));
  const ws = path.join(tmp, 'agent');
  const csv = upload(store, 'sales.csv', 'a,b\n1,2', { mediaType: 'text/csv' });
  const pdf = upload(store, 'deck.pdf', '%PDF-1.7 slides', { mediaType: 'application/pdf' });
  const blocks = buildUserContent({ text: 'look', uploads: [csv, pdf] }, { workspace: ws, uploads: store });
  assert.deepEqual(blocks.map((b) => b.type), ['document', 'text', 'text']);
  assert.equal(Buffer.from(blocks[0].source.data, 'base64').toString(), '%PDF-1.7 slides');
  const listed = parseAttachmentsNote(blocks[1].text);
  assert.deepEqual(listed.map((f) => f.name), ['sales.csv', 'deck.pdf']);
  assert.equal(fs.readFileSync(listed[0].path, 'utf8'), 'a,b\n1,2');
  assert.ok(listed[0].path.startsWith(path.join(ws, 'uploads')));
  assert.throws(() => store.peek(csv), /no longer on this computer/, 'a sent upload is handed over');
});

test('a bad message moves nothing, and a missing image original is skipped, not fatal', () => {
  const store = new Uploads(path.join(tmp, 'staging-f'), { limits: () => ({ ...UPLOAD_LIMITS, files: 2 }) });
  const ws = path.join(tmp, 'agent-f');
  const a = upload(store, 'a.txt', 'a');
  const b = upload(store, 'b.txt', 'b');
  const c = upload(store, 'c.txt', 'c');
  assert.throws(() => buildUserContent({ uploads: [a, b, c] }, { workspace: ws, uploads: store }), /Only 2 files fit/);
  assert.throws(() => buildUserContent({ uploads: [a, 'nope'] }, { workspace: ws, uploads: store }), /no longer on this computer/);
  assert.equal(store.peek(a).name, 'a.txt', 'still staged after a failed send');
  assert.equal(fs.existsSync(path.join(ws, 'uploads')), false);
  const blocks = buildUserContent({ images: [{ data: b64('jpeg'), mediaType: 'image/jpeg', name: 'IMG_2.HEIC', upload: 'gone' }] }, { workspace: ws, uploads: store });
  assert.deepEqual(blocks.map((x) => x.type), ['image']);
  const original = upload(store, 'IMG_3.HEIC', 'full-size', { mediaType: 'image/heic' });
  const withOriginal = buildUserContent({ images: [{ data: b64('jpeg'), mediaType: 'image/jpeg', name: 'IMG_3.jpg', upload: original }] }, { workspace: ws, uploads: store });
  assert.equal(fs.readFileSync(parseAttachmentsNote(withOriginal[1].text)[0].path, 'utf8'), 'full-size');
});

test('agents get uploaded files through agent.send; limits show in the state and follow the settings', async () => {
  const { runtime, client } = makeRuntime(() => text('read it'));
  const id = primaryId(runtime);
  assert.deepEqual((await runtime.call('state.get')).uploadLimits, UPLOAD_LIMITS);
  const { uploadId } = await runtime.call('uploads.begin', [{ name: 'notes.md', size: 5, mediaType: 'text/markdown' }]);
  await runtime.call('uploads.chunk', [uploadId, 0, b64('# Hi!')]);
  await runtime.call('uploads.finish', [uploadId]);
  await send(runtime, id, { text: 'summarize', uploads: [uploadId] });
  const sent = client.requests[0].messages.at(-1).content;
  const [saved] = parseAttachmentsNote(sent[0].text);
  assert.equal(fs.readFileSync(saved.path, 'utf8'), '# Hi!');
  assert.ok(saved.path.startsWith(runtime.store.getSettings().workspace));
  await assert.rejects(runtime.call('agent.send', [id, { uploads: [uploadId] }]), /no longer on this computer/);
  await assert.rejects(runtime.call('uploads.begin', [{ name: 'huge.bin', size: 300 * MB }]), /too large to attach \(max 250 MB\)/);

  await runtime.call('settings.update', [{ maxUploadMB: 500, maxVideoUploadMB: 4096 }]);
  const limits = (await runtime.call('state.get')).uploadLimits;
  assert.equal(limits.fileBytes, 500 * MB);
  assert.equal(limits.videoBytes, 4096 * MB);
  assert.equal(limits.messageBytes, 4096 * MB, 'a message can always hold the largest file allowed');
  await assert.rejects(runtime.call('settings.update', [{ maxUploadMB: 0 }]), /whole number of megabytes/);
});

test('sizes read naturally and videos are recognized', () => {
  assert.equal(formatBytes(250 * MB), '250 MB');
  assert.equal(formatBytes(1024 * MB), '1 GB');
  assert.equal(formatBytes(1.5 * 1024 * MB), '1.5 GB');
  assert.ok(isVideo('IMG_0001.MOV'));
  assert.ok(isVideo('clip', 'video/mp4'));
  assert.ok(!isVideo('song.mp3', 'audio/mpeg'));
});
