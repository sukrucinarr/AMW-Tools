// Checks the Mac builds in dist/ the way Gatekeeper will: each HopBot.app must
// be signed with a Developer ID (not a development certificate), use the
// hardened runtime, carry a stapled notarization ticket, and be accepted by
// spctl. DMGs need their ticket stapled too. Every app, zip and DMG must also
// hold the architecture its name says, so a mixed-up package can't ship.
// Exits 1 if anything fails, so CI can stop a bad release.
//   node scripts/verify-mac-build.mjs [dist]
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const dist = path.resolve(process.argv[2] ?? path.join(root, 'dist'));
const EXE = 'HopBot.app/Contents/MacOS/HopBot';

/** Runs a tool; `out` holds stdout and stderr (codesign reports on stderr). */
function run(cmd, args) {
  const r = spawnSync(cmd, args, { encoding: 'utf8' });
  return { ok: r.status === 0, out: `${r.stdout ?? ''}${r.stderr ?? ''}` };
}

/** The architectures a build's name promises, as lipo names them: mac-arm64 and *-arm64.dmg are Apple silicon, plain mac and *-x64.dmg are Intel. */
export function expectedArchs(name) {
  if (name.includes('universal')) return 'arm64 x86_64';
  return name.includes('arm64') ? 'arm64' : 'x86_64';
}

const archsOf = (exe) => (fs.existsSync(exe) ? run('lipo', ['-archs', exe]).out.trim().split(/\s+/).sort().join(' ') : 'nothing');
const archRow = (name, exe) => {
  const want = expectedArchs(name);
  const got = archsOf(exe);
  return [`Architecture ${want}`, got === want, got === want ? '' : `found ${got}`];
};

function checkApp(app) {
  const info = run('codesign', ['-dv', '--verbose=4', app]).out;
  const authority = /Authority=Developer ID Application: (.+)/.exec(info)?.[1];
  const signer = authority ?? /Authority=(.+)/.exec(info)?.[1] ?? (/Signature=adhoc/.test(info) ? 'ad hoc only' : 'not signed');
  const team = /TeamIdentifier=(\S+)/.exec(info)?.[1];
  const hasTeam = Boolean(team) && team !== 'not'; // ad hoc signatures say "not set"
  return [
    ['Signed with a Developer ID', Boolean(authority), signer],
    ['Team', hasTeam, hasTeam ? team : 'none'],
    ['Hardened runtime', /flags=0x[0-9a-f]+\([^)]*runtime/.test(info), ''],
    ['Signature valid (deep, strict)', run('codesign', ['--verify', '--deep', '--strict', app]).ok, ''],
    ['Notarization ticket stapled', run('xcrun', ['stapler', 'validate', app]).ok, ''],
    ['Gatekeeper accepts it', run('spctl', ['--assess', '--type', 'execute', app]).ok, ''],
    archRow(path.basename(path.dirname(app)), path.join(app, 'Contents/MacOS/HopBot')),
  ];
}

function checkZip(zip, tmp) {
  const dir = fs.mkdtempSync(path.join(tmp, 'zip-'));
  run('unzip', ['-q', zip, EXE, '-d', dir]);
  return [archRow(path.basename(zip), path.join(dir, EXE))];
}

function checkDmg(dmg, tmp) {
  const rows = [['Notarization ticket stapled', run('xcrun', ['stapler', 'validate', dmg]).ok, '']];
  const mnt = fs.mkdtempSync(path.join(tmp, 'dmg-'));
  if (!run('hdiutil', ['attach', '-nobrowse', '-readonly', '-noverify', '-mountpoint', mnt, dmg]).ok) {
    return [...rows, ['Opens', false, "hdiutil couldn't attach it"]];
  }
  try {
    const app = path.join(mnt, 'HopBot.app');
    return [...rows, ['App inside has its ticket stapled', run('xcrun', ['stapler', 'validate', app]).ok, ''], archRow(path.basename(dmg), path.join(mnt, EXE))];
  } finally {
    run('hdiutil', ['detach', mnt]);
  }
}

function main() {
  const entries = fs.existsSync(dist) ? fs.readdirSync(dist) : [];
  const apps = entries.filter((d) => d.startsWith('mac')).map((d) => path.join(dist, d, 'HopBot.app')).filter((p) => fs.existsSync(p));
  const zips = entries.filter((f) => f.endsWith('-mac.zip')).map((f) => path.join(dist, f));
  const dmgs = entries.filter((f) => f.endsWith('.dmg')).map((f) => path.join(dist, f));
  if (!apps.length && !dmgs.length) {
    console.error(`No Mac builds in ${dist}. Run npm run dist:mac first.`);
    process.exit(1);
  }

  let failed = false;
  const report = (file, rows) => {
    console.log(`\n${path.relative(root, file)}`);
    for (const [label, ok, note] of rows) {
      if (!ok) failed = true;
      console.log(`  ${ok ? '✓' : '✗'} ${label}${note ? `: ${note}` : ''}`);
    }
  };
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'hopbot-verify-'));
  try {
    for (const app of apps) report(app, checkApp(app));
    for (const zip of zips) report(zip, checkZip(zip, tmp));
    for (const dmg of dmgs) report(dmg, checkDmg(dmg, tmp));
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
  console.log(failed ? '\nNot ready to ship: see the ✗ lines (docs/RELEASING.md).' : '\nReady to ship.');
  process.exit(failed ? 1 : 0);
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) main();
