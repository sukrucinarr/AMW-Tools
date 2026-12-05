import assert from 'node:assert/strict';
import { test } from 'node:test';
import { terminalQR } from '../src/server/qr.js';
import { pairingCode } from '../src/server/config.js';

test('terminalQR draws a square code, black on white, two module rows per line', () => {
  const code = pairingCode({ url: 'https://box.tail1234.ts.net', token: 'a'.repeat(43), name: 'box' });
  const lines = terminalQR(code).split('\n');
  const plain = lines.map((l) => l.replace(/\x1b\[[0-9;]*m/g, ''));
  const width = plain[0].length;
  assert.ok(plain.every((l) => l.length === width), 'every line is the same width');
  assert.ok(plain.every((l) => /^[ █▀▄]+$/.test(l)), 'only blocks and spaces');
  // Square: rows come in pairs, so the line count is half the width, rounded up.
  assert.equal(lines.length, Math.ceil(width / 2));
  assert.ok(lines.every((l) => l.startsWith('\x1b[30;107m') && l.endsWith('\x1b[0m')));
  // A quiet zone around the code.
  assert.match(plain[0], /^ +$/);
  assert.match(plain.at(-1), /^ +$/);
});
