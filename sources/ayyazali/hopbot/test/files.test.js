import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { after, test } from 'node:test';
import { FILE_LIMITS, FileAccessError, readSharedChunk, resolveSharedFile } from '../src/core/files.js';
import { canOpen, download, safeName } from '../src/main/shared-files.js';

const tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'hopbot-files-')));
after(() => fs.rmSync(tmp, { recursive: true, force: true }));

const root = path.join(tmp, 'HopBot');
const agentDir = path.join(root, 'research');
fs.mkdirSync(agentDir, { recursive: true });
fs.writeFileSync(path.join(root, "Innovage's Outbound Marketing Strategy.pdf"), Buffer.from('%PDF-1.7 fake'));
fs.writeFileSync(path.join(agentDir, 'chart.png'), Buffer.alloc(10));
fs.writeFileSync(path.join(tmp, 'secret.txt'), 'nope');
fs.symlinkSync(path.join(tmp, 'secret.txt'), path.join(agentDir, 'link.txt'));

test('shared files resolve inside the workspace, relative to the agent folder or absolute', async () => {
  const pdf = await resolveSharedFile(root, root, "Innovage's Outbound Marketing Strategy.pdf");
  assert.equal(pdf.mime, 'application/pdf');
  assert.equal(pdf.size, 13);
  const png = await resolveSharedFile(root, agentDir, 'chart.png');
  assert.equal(png.path, path.join(agentDir, 'chart.png'));
  assert.equal((await resolveSharedFile(root, agentDir, path.join(root, "Innovage's Outbound Marketing Strategy.pdf"))).name, "Innovage's Outbound Marketing Strategy.pdf");
});

test('files outside the workspace, symlinks out of it, folders and missing files are refused', async () => {
  for (const bad of ['../../secret.txt', path.join(tmp, 'secret.txt'), 'link.txt', '/etc/passwd']) {
    await assert.rejects(resolveSharedFile(root, agentDir, bad), FileAccessError, bad);
  }
  await assert.rejects(resolveSharedFile(root, agentDir, '.'), /not a file/);
  await assert.rejects(resolveSharedFile(root, agentDir, 'nope.pdf'), /doesn't exist/);
});

test('files are read in bounded chunks and download reassembles them', async () => {
  const big = Buffer.alloc(FILE_LIMITS.chunk + 1234, 7);
  big[0] = 1;
  big[big.length - 1] = 9;
  fs.writeFileSync(path.join(agentDir, 'big.bin'), big);
  const first = await readSharedChunk(root, agentDir, 'big.bin', 0, FILE_LIMITS.chunk * 4);
  assert.equal(Buffer.from(first.data, 'base64').length, FILE_LIMITS.chunk);
  assert.equal(first.eof, false);
  const runtime = { call: (method, [, file, offset]) => readSharedChunk(root, agentDir, file, offset) };
  const dest = path.join(tmp, 'big-copy.bin');
  await download(runtime, 'a1', 'big.bin', dest);
  assert.ok(fs.readFileSync(dest).equals(big));
  assert.equal(fs.existsSync(`${dest}.part`), false);

  let calls = 0;
  const changing = { call: async (method, args) => ({ ...(await runtime.call(method, args)), ...(calls++ ? { size: 1 } : {}) }) };
  await assert.rejects(download(changing, 'a1', 'big.bin', path.join(tmp, 'changed.bin')), /changed while/);
  assert.equal(fs.existsSync(path.join(tmp, 'changed.bin.part')), false);
});

test('only documents and media open directly; saved names are made safe', () => {
  assert.equal(canOpen('report.PDF'), true);
  assert.equal(canOpen('deck.pptx'), true);
  for (const name of ['run.sh', 'Installer.pkg', 'App.app', 'x.command', 'page.html', 'macro.docm']) assert.equal(canOpen(name), false, name);
  assert.equal(safeName('../../.zshrc'), 'zshrc');
  assert.equal(safeName('a/b:c.pdf'), 'b_c.pdf');
  assert.equal(safeName(''), 'file');
});
