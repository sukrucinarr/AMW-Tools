import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { after, test } from 'node:test';
import { ShellSession, spillLongOutput, truncateMiddle } from '../src/core/shell-session.js';

const dir = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'hopbot-shell-')));
const session = new ShellSession({ cwd: dir, timeoutMs: 5_000 });
after(() => {
  session.stop();
  fs.rmSync(dir, { recursive: true, force: true });
});

test('runs a command and reports its exit code', async () => {
  const ok = await session.run('echo hello');
  assert.deepEqual({ ...ok, cwd: undefined }, { output: 'hello', exitCode: 0, timedOut: false, cwd: undefined });
  assert.equal(fs.realpathSync(ok.cwd), fs.realpathSync(dir), 'it reports where the shell is');
  const failed = await session.run('ls /definitely/not/here');
  assert.notEqual(failed.exitCode, 0);
  assert.match(failed.output, /No such file/);
});

test('keeps state between commands', async () => {
  await session.run('mkdir -p sub && cd sub && export HOPBOT_TEST=42');
  assert.equal((await session.run('pwd')).output, path.join(dir, 'sub'));
  assert.equal((await session.run('echo $HOPBOT_TEST')).output, '42');
});

test('a syntax error fails only that command', async () => {
  const bad = await session.run("echo 'unclosed");
  assert.notEqual(bad.exitCode, 0);
  assert.equal((await session.run('echo still-alive')).output, 'still-alive');
});

test('commands get no stdin', async () => {
  const result = await session.run('cat');
  assert.equal(result.exitCode, 0);
  assert.equal(result.output, '');
});

test('a timeout restarts the shell and keeps working', async () => {
  const slow = await session.run('sleep 30', { timeoutMs: 300 });
  assert.equal(slow.timedOut, true);
  assert.equal((await session.run('echo recovered')).output, 'recovered');
});

test('concurrent calls do not interleave', async () => {
  const [a, b] = await Promise.all([session.run('sleep 0.2; echo first'), session.run('echo second')]);
  assert.equal(a.output, 'first');
  assert.equal(b.output, 'second');
});

test('truncateMiddle keeps both ends of long output', () => {
  const text = 'a'.repeat(100) + 'b'.repeat(100);
  const out = truncateMiddle(text, 50);
  assert.ok(out.startsWith('a'.repeat(25)));
  assert.ok(out.endsWith('b'.repeat(25)));
  assert.match(out, /150 characters omitted/);
});

test('long output is saved to a file and the model gets its path, not a lost middle', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'hopbot-spill-'));
  try {
    const text = Array.from({ length: 2000 }, (_, i) => `line ${i}`).join('\n');
    const out = spillLongOutput(text, path.join(dir, '.hopbot-output'), 200);
    const file = out.match(/saved in (\S+\.txt);/)[1];
    assert.equal(fs.readFileSync(file, 'utf8'), text);
    assert.match(out, /2000 lines/);
    assert.ok(out.startsWith('line 0') && out.endsWith('line 1999'));
    assert.equal(spillLongOutput('short', dir, 200), 'short');
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});
