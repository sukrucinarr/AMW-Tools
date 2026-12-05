import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { after, test } from 'node:test';
import { PathError, resolveInside, runEditor } from '../src/core/tools/editor.js';

const base = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'hopbot-editor-')));
const root = path.join(base, 'workspace');
const outside = path.join(base, 'outside');
fs.mkdirSync(root);
fs.mkdirSync(outside);
fs.writeFileSync(path.join(outside, 'secret.txt'), 'secret');
fs.symlinkSync(outside, path.join(root, 'link-out'));
after(() => fs.rmSync(base, { recursive: true, force: true }));

test('resolves paths inside the workspace', async () => {
  assert.equal(await resolveInside(root, 'a/b.txt'), path.join(root, 'a/b.txt'));
  assert.equal(await resolveInside(root, path.join(root, 'c.txt')), path.join(root, 'c.txt'));
});

test('refuses paths that escape the workspace', async () => {
  for (const bad of ['../outside/secret.txt', path.join(outside, 'secret.txt'), 'link-out/secret.txt', 'link-out/new.txt', '/etc/passwd']) {
    await assert.rejects(resolveInside(root, bad), PathError, bad);
  }
});

test('create, view, str_replace and insert', async () => {
  await runEditor(root, { command: 'create', path: 'notes/todo.md', file_text: 'one\ntwo\nthree' });
  assert.equal(fs.readFileSync(path.join(root, 'notes/todo.md'), 'utf8'), 'one\ntwo\nthree');

  const view = await runEditor(root, { command: 'view', path: 'notes/todo.md', view_range: [2, 3] });
  assert.equal(view, '     2\ttwo\n     3\tthree');

  await runEditor(root, { command: 'str_replace', path: 'notes/todo.md', old_str: 'two', new_str: '2' });
  await runEditor(root, { command: 'insert', path: 'notes/todo.md', insert_line: 0, insert_text: 'zero' });
  assert.equal(fs.readFileSync(path.join(root, 'notes/todo.md'), 'utf8'), 'zero\none\n2\nthree');

  await runEditor(root, { command: 'create', path: 'notes/todo.md', file_text: 'replaced' });
  assert.equal(fs.readFileSync(path.join(root, 'notes/todo.md.bak'), 'utf8'), 'zero\none\n2\nthree');
});

test('str_replace requires exactly one match', async () => {
  await runEditor(root, { command: 'create', path: 'dup.txt', file_text: 'x x' });
  await assert.rejects(runEditor(root, { command: 'str_replace', path: 'dup.txt', old_str: 'x', new_str: 'y' }), /matches 2 places/);
  await assert.rejects(runEditor(root, { command: 'str_replace', path: 'dup.txt', old_str: 'z', new_str: 'y' }), /not found/);
});

test('str_replace treats $ in new_str literally', async () => {
  await runEditor(root, { command: 'create', path: 'dollar.txt', file_text: 'price' });
  await runEditor(root, { command: 'str_replace', path: 'dollar.txt', old_str: 'price', new_str: "$& costs $1 and $'" });
  assert.equal(fs.readFileSync(path.join(root, 'dollar.txt'), 'utf8'), "$& costs $1 and $'");
});

test('viewing a directory lists its contents', async () => {
  const listing = await runEditor(root, { command: 'view', path: '.' });
  assert.match(listing, /^notes\/$/m);
  assert.match(listing, /^notes\/todo\.md$/m);
});
