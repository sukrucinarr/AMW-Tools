import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { after, test } from 'node:test';
import { Dictation } from '../src/main/dictation.js';

const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'hopbot-dictation-'));
after(() => fs.rmSync(tmp, { recursive: true, force: true }));

// A stand-in for native/bin/hopbot-speech that speaks the same line protocol.
const helper = path.join(tmp, 'fake-speech');
fs.writeFileSync(helper, `#!${process.execPath}
const rl = require('node:readline').createInterface({ input: process.stdin });
const out = (o) => process.stdout.write(JSON.stringify(o) + '\\n');
rl.on('line', (line) => {
  const { cmd, locale } = JSON.parse(line);
  if (cmd === 'start') { out({ type: 'state', value: 'listening', onDevice: true, locale }); out({ type: 'level', value: 0.5 }); out({ type: 'partial', text: 'hello' }); }
  if (cmd === 'stop') { out({ type: 'final', text: 'Hello there.' }); out({ type: 'state', value: 'stopped' }); }
});
`, { mode: 0o755 });

test('dictation relays the helper events and validates the locale', { skip: process.platform !== 'darwin' }, async () => {
  const dictation = new Dictation(helper);
  const events = [];
  const done = new Promise((resolve) => dictation.on('event', (e) => { events.push(e); if (e.type === 'state' && e.value === 'stopped') resolve(); }));
  dictation.start('en-US; rm -rf /');
  await new Promise((r) => setTimeout(r, 300));
  dictation.stop();
  await done;
  dictation.dispose();
  assert.deepEqual(events.map((e) => e.type), ['state', 'level', 'partial', 'final', 'state']);
  assert.equal(events[0].locale, undefined, 'a malformed locale is not passed on');
  assert.equal(events[3].text, 'Hello there.');
});

test('without the helper, dictation reports that it is unavailable', () => {
  const dictation = new Dictation(path.join(tmp, 'missing'));
  const events = [];
  dictation.on('event', (e) => events.push(e));
  dictation.start('en-US');
  assert.equal(events[0].code, 'unavailable');
});
