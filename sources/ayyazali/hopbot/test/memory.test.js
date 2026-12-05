import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { after, test } from 'node:test';
import { MemoryPathError, memoryPath, runMemory } from '../src/core/tools/memory.js';

const base = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'hopbot-memory-')));
const root = path.join(base, 'agents', 'a1', 'memories');
const otherAgent = path.join(base, 'agents', 'a2', 'memories');
fs.mkdirSync(root, { recursive: true });
fs.mkdirSync(otherAgent, { recursive: true });
fs.writeFileSync(path.join(otherAgent, 'secret.md'), 'other agent secret');
fs.symlinkSync(otherAgent, path.join(root, 'sneaky-link'));
after(() => fs.rmSync(base, { recursive: true, force: true }));

test('paths outside /memories are refused', async () => {
  const bad = [
    '/etc/passwd',
    'memories/x.md',
    '/memoriesx/y.md',
    '/memories/../a2/memories/secret.md',
    '/memories/%2e%2e/%2e%2e/a2/memories/secret.md',
    '/memories/..\\..\\a2',
    '/memories/sneaky-link/secret.md',
    '/memories/sneaky-link',
  ];
  for (const p of bad) await assert.rejects(memoryPath(root, p), MemoryPathError, p);
  await assert.rejects(runMemory(root, { command: 'view', path: '/memories/sneaky-link/secret.md' }), /outside|leaves|must start/);
  await assert.rejects(runMemory(root, { command: 'create', path: '/memories/../escape.md', file_text: 'x' }), /leaves/);
  assert.equal(fs.existsSync(path.join(base, 'agents', 'a1', 'escape.md')), false);
});

test('create, view, str_replace, insert, rename and delete', async () => {
  assert.match(await runMemory(root, { command: 'create', path: '/memories/user/prefs.md', file_text: 'Likes: tea\nTone: brief' }), /File created successfully at: \/memories\/user\/prefs.md/);

  const listing = await runMemory(root, { command: 'view', path: '/memories' });
  assert.match(listing, /^Here're the files and directories up to 2 levels deep in \/memories/);
  assert.match(listing, /\t\/memories\/user\/prefs\.md$/m);

  assert.equal(await runMemory(root, { command: 'view', path: '/memories/user/prefs.md' }), "Here's the content of /memories/user/prefs.md with line numbers:\n     1\tLikes: tea\n     2\tTone: brief");

  assert.match(await runMemory(root, { command: 'str_replace', path: '/memories/user/prefs.md', old_str: 'tea', new_str: 'coffee' }), /^The memory file has been edited\./);
  await assert.rejects(runMemory(root, { command: 'str_replace', path: '/memories/user/prefs.md', old_str: 'missing', new_str: 'x' }), /did not appear verbatim/);
  await runMemory(root, { command: 'insert', path: '/memories/user/prefs.md', insert_line: 0, insert_text: '# Prefs\n' });
  assert.equal(fs.readFileSync(path.join(root, 'user/prefs.md'), 'utf8'), '# Prefs\nLikes: coffee\nTone: brief');
  await assert.rejects(runMemory(root, { command: 'insert', path: '/memories/user/prefs.md', insert_line: 99, insert_text: 'x' }), /Invalid `insert_line`/);

  assert.equal(await runMemory(root, { command: 'rename', old_path: '/memories/user/prefs.md', new_path: '/memories/prefs.md' }), 'Successfully renamed /memories/user/prefs.md to /memories/prefs.md');
  await assert.rejects(runMemory(root, { command: 'rename', old_path: '/memories', new_path: '/memories/x' }), /cannot be renamed/);
  await assert.rejects(runMemory(root, { command: 'delete', path: '/memories' }), /cannot be deleted/);
  assert.equal(await runMemory(root, { command: 'delete', path: '/memories/prefs.md' }), 'Successfully deleted /memories/prefs.md');
  await assert.rejects(runMemory(root, { command: 'view', path: '/memories/prefs.md' }), /does not exist/);
});

test('duplicate str_replace targets report their lines', async () => {
  await runMemory(root, { command: 'create', path: '/memories/dup.md', file_text: 'a\nb\na' });
  await assert.rejects(runMemory(root, { command: 'str_replace', path: '/memories/dup.md', old_str: 'a', new_str: 'c' }), /in lines: 1, 3/);
});
