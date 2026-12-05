import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { after, test } from 'node:test';
import { AttachmentError, buildUserContent, parseAttachmentsNote, safeFileName } from '../src/core/attachments.js';
import { parseAttachmentsNote as parseInApp } from '../src/renderer/attachments-note.js';
import { makeRuntime, primaryId, send, text } from './helpers.js';

const tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'hopbot-attach-')));
after(() => fs.rmSync(tmp, { recursive: true, force: true }));
const b64 = (s) => Buffer.from(s).toString('base64');

test('images keep their real type; old screenshot strings are PNGs', () => {
  const blocks = buildUserContent({ text: 'look', images: ['iVBORw0K', { data: b64('jpeg-bytes'), mediaType: 'image/jpeg', name: 'photo.jpg' }] }, { workspace: tmp });
  assert.deepEqual(blocks.map((b) => b.source?.media_type ?? b.type), ['image/png', 'image/jpeg', 'text']);
  assert.throws(() => buildUserContent({ images: [{ data: b64('x'), mediaType: 'image/heic', name: 'a.heic' }] }), /attach PNG, JPEG, GIF or WebP/);
  assert.throws(() => buildUserContent({ images: [{ data: Buffer.alloc(5 * 1024 * 1024 + 10).toString('base64'), mediaType: 'image/png' }] }), /at most 5 MB/);
  assert.throws(() => buildUserContent({ images: [{ data: 'not base64!' }] }), AttachmentError);
  assert.throws(() => buildUserContent({}), /Nothing to send/);
});

test('files are saved in the agent\'s folder, PDFs are also read directly, and the model is told where', () => {
  const ws = path.join(tmp, 'agent');
  const blocks = buildUserContent({
    text: 'summarize these',
    files: [
      { name: 'report.pdf', mediaType: 'application/pdf', data: b64('%PDF-1.7 hi') },
      { name: '../../evil.csv', mediaType: 'text/csv', data: b64('a,b\n1,2') },
      { name: 'report.pdf', mediaType: 'application/pdf', data: b64('%PDF-1.7 again') },
    ],
  }, { workspace: ws });
  const day = new Date().toISOString().slice(0, 10);
  assert.equal(fs.readFileSync(path.join(ws, 'uploads', day, 'report.pdf'), 'utf8'), '%PDF-1.7 hi');
  assert.equal(fs.readFileSync(path.join(ws, 'uploads', day, 'evil.csv'), 'utf8'), 'a,b\n1,2', 'no escaping the uploads folder');
  assert.ok(fs.existsSync(path.join(ws, 'uploads', day, 'report (2).pdf')), 'same name gets a number');
  assert.deepEqual(blocks.map((b) => b.type), ['document', 'document', 'text', 'text']);
  assert.equal(blocks[0].title, 'report.pdf');
  const note = blocks[2].text;
  const listed = parseAttachmentsNote(note);
  assert.deepEqual(listed.map((f) => f.name), ['report.pdf', 'evil.csv', 'report (2).pdf']);
  assert.equal(listed[1].path, path.join(ws, 'uploads', day, 'evil.csv'));
  assert.deepEqual(parseInApp(note), listed, 'the app reads the note the same way');
  assert.equal(blocks[3].text, 'summarize these');
  assert.throws(() => buildUserContent({ files: [{ name: 'empty.txt', data: '' }] }, { workspace: ws }), /is empty/);
  assert.equal(safeFileName('.env'), 'env');
});

test('agent.send takes images and files and saves files where the agent works', async () => {
  const { runtime, client } = makeRuntime(() => text('got them'));
  const id = primaryId(runtime);
  const thread = await send(runtime, id, { text: 'here', images: [{ data: b64('gif'), mediaType: 'image/gif', name: 'a.gif' }], files: [{ name: 'notes.txt', mediaType: 'text/plain', data: b64('hello') }] });
  const sent = client.requests[0].messages.at(-1).content;
  assert.deepEqual(sent.map((b) => b.type), ['image', 'text', 'text']);
  assert.equal(sent[0].source.media_type, 'image/gif');
  const saved = parseAttachmentsNote(sent[1].text)[0].path;
  assert.equal(fs.readFileSync(saved, 'utf8'), 'hello');
  assert.ok(saved.startsWith(runtime.store.getSettings().workspace));
  assert.equal(thread.messages.at(-1).content[0].text, 'got them');
  await assert.rejects(runtime.call('agent.send', [id, { images: [{ data: b64('x'), mediaType: 'image/bmp' }] }]), /attach PNG/);
});

test('a full-size image original is saved next to the smaller copy, and skipped rather than failing when too big', () => {
  const ws = path.join(tmp, 'orig');
  const blocks = buildUserContent({ images: [{ data: b64('small-jpeg'), mediaType: 'image/jpeg', name: 'IMG_1.HEIC', original: { data: b64('huge-original'), mediaType: 'image/heic', name: 'IMG_1.HEIC' } }] }, { workspace: ws });
  assert.deepEqual(blocks.map((b) => b.type), ['image', 'text']);
  const [saved] = parseAttachmentsNote(blocks[1].text);
  assert.equal(saved.name, 'IMG_1.HEIC');
  assert.equal(fs.readFileSync(saved.path, 'utf8'), 'huge-original');
  const tooBig = buildUserContent({ images: [{ data: b64('small'), mediaType: 'image/jpeg', original: { data: Buffer.alloc(26 * 1024 * 1024).toString('base64') } }] }, { workspace: ws });
  assert.deepEqual(tooBig.map((b) => b.type), ['image'], 'the oversized original is skipped');
});
