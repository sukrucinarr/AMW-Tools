import assert from 'node:assert/strict';
import { test } from 'node:test';
import { findBash } from '../src/core/shell-session.js';
import { shellPath } from '../src/core/tools/risk.js';
import { buildSystemPrompt } from '../src/core/system-prompt.js';

test('findBash uses /bin/bash off Windows, and Git for Windows bash on Windows', () => {
  assert.equal(findBash({ platform: 'darwin' }), '/bin/bash');
  const installed = new Set(['C:\\Program Files\\Git\\bin\\bash.exe']);
  assert.equal(findBash({ platform: 'win32', env: { ProgramFiles: 'C:\\Program Files' }, exists: (p) => installed.has(p) }), 'C:\\Program Files\\Git\\bin\\bash.exe');
  const perUser = new Set(['C:\\Users\\me\\AppData\\Local\\Programs\\Git\\bin\\bash.exe']);
  assert.equal(findBash({ platform: 'win32', env: { LOCALAPPDATA: 'C:\\Users\\me\\AppData\\Local' }, exists: (p) => perUser.has(p) }), 'C:\\Users\\me\\AppData\\Local\\Programs\\Git\\bin\\bash.exe');
  // Git elsewhere (Scoop, a custom folder): next to the git.exe on PATH.
  const scoop = new Set(['D:\\scoop\\apps\\git\\current\\cmd\\git.exe', 'D:\\scoop\\apps\\git\\current\\bin\\bash.exe']);
  assert.equal(findBash({ platform: 'win32', env: { Path: 'C:\\Windows;D:\\scoop\\apps\\git\\current\\cmd' }, exists: (p) => scoop.has(p) }), 'D:\\scoop\\apps\\git\\current\\bin\\bash.exe');
  assert.equal(findBash({ platform: 'win32', env: { ProgramFiles: 'C:\\Program Files', Path: 'C:\\Windows' }, exists: () => false }), null);
});

test('shellPath writes Windows paths the way Git Bash does', () => {
  assert.equal(shellPath('C:\\Users\\me\\HopBot', true), '/c/Users/me/HopBot');
  assert.equal(shellPath('D:\\', true), '/d');
  assert.equal(shellPath('C:/Users/me/', true), '/c/Users/me');
  assert.equal(shellPath('/c/Users/me', true), '/c/Users/me');
  assert.equal(shellPath('C:\\Users\\me', false), 'C:\\Users\\me', 'unchanged off Windows');
});

test('the system prompt names Windows and its shell', () => {
  const prompt = buildSystemPrompt({ profile: 'You are Scout.', workspace: 'C:\\Users\\me\\HopBot', hostLabel: "the user's Windows PC", host: { platform: 'win32', release: '10.0.26100', arch: 'x64', username: 'me', homedir: 'C:\\Users\\me' } });
  assert.match(prompt, /Environment: Windows 10\.0\.26100/);
  assert.match(prompt, /Your shell is Git Bash/);
  const mac = buildSystemPrompt({ profile: 'You are Scout.', workspace: '/Users/me/HopBot', host: { platform: 'darwin', release: '24.5.0', arch: 'arm64', username: 'me', homedir: '/Users/me' } });
  assert.doesNotMatch(mac, /Git Bash/);
});
