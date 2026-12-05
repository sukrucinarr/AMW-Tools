// Compiles the Swift helpers (input, and on-device dictation) as universal
// binaries (Apple silicon and Intel) for macOS 12 and later, and draws the tray
// icons. Skips helpers that are already up to date so `npm start` stays fast.
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { writeTrayIcons } from './make-icons.js';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const MIN_MACOS = '12.0';
const ARCHS = ['arm64', 'x86_64'];
const speechPlist = path.join(root, 'native/speech-helper/Info.plist');

const helpers = [
  { name: 'input helper', source: 'native/input-helper/main.swift', output: 'native/bin/hopbot-input', inputs: [] },
  {
    name: 'dictation helper',
    source: 'native/speech-helper/main.swift',
    output: 'native/bin/hopbot-speech',
    inputs: [speechPlist],
    // The Info.plist goes into the binary: macOS reads the permission prompts' text from it.
    flags: ['-Xlinker', '-sectcreate', '-Xlinker', '__TEXT', '-Xlinker', '__info_plist', '-Xlinker', speechPlist],
    // Ad hoc signed with its own identifier so a development build can ask for the microphone.
    // Release builds are signed again by electron-builder with the Developer ID.
    identifier: 'app.hopbot.dictation',
  },
];

function isStale(target, inputs) {
  if (!fs.existsSync(target)) return true;
  const built = fs.statSync(target).mtimeMs;
  return inputs.some((input) => fs.statSync(input).mtimeMs > built);
}

function build({ name, source, output, inputs, flags = [], identifier }) {
  const target = path.join(root, output);
  if (!isStale(target, [path.join(root, source), ...inputs, fileURLToPath(import.meta.url)])) return;
  console.log(`[build-native] compiling ${name} (${ARCHS.join(' + ')}, macOS ${MIN_MACOS}+)`);
  fs.mkdirSync(path.dirname(target), { recursive: true });
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'hopbot-native-'));
  try {
    const slices = ARCHS.map((arch) => {
      const slice = path.join(tmp, arch);
      execFileSync('swiftc', ['-O', '-target', `${arch}-apple-macos${MIN_MACOS}`, '-o', slice, path.join(root, source), ...flags], { stdio: 'inherit' });
      return slice;
    });
    execFileSync('lipo', ['-create', '-output', target, ...slices], { stdio: 'inherit' });
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
  if (identifier) execFileSync('codesign', ['--force', '--sign', '-', '--identifier', identifier, target], { stdio: 'inherit' });
}

if (process.platform === 'darwin') for (const helper of helpers) build(helper);
else console.log('[build-native] not macOS; the Mac helpers are skipped');

writeTrayIcons(path.join(root, 'assets'));
