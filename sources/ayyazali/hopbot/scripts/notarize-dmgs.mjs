// Notarizes and staples the DMGs in dist/. electron-builder notarizes each
// HopBot.app but not the disk image around it; a stapled DMG lets Gatekeeper
// accept the download as soon as it's opened, even offline. Stapling changes
// the file, so the DMG entries in latest-mac.yml get their checksums redone and
// the DMG blockmaps, which no longer match, are removed (updates use the zips).
// Uses the same notarization credentials as electron-builder (see
// electron-builder.config.cjs) and skips without them, so unsigned builds work.
//   node scripts/notarize-dmgs.mjs [dist]
import { spawnSync } from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const dist = path.resolve(process.argv[2] ?? path.join(root, 'dist'));

/** notarytool's sign-in arguments, from the variables electron-builder reads, tried in its order. */
export function credentials(env = process.env) {
  if (env.APPLE_ID && env.APPLE_APP_SPECIFIC_PASSWORD && env.APPLE_TEAM_ID) {
    return ['--apple-id', env.APPLE_ID, '--password', env.APPLE_APP_SPECIFIC_PASSWORD, '--team-id', env.APPLE_TEAM_ID];
  }
  if (env.APPLE_API_KEY && env.APPLE_API_KEY_ID) {
    return ['--key', env.APPLE_API_KEY, '--key-id', env.APPLE_API_KEY_ID, ...(env.APPLE_API_ISSUER ? ['--issuer', env.APPLE_API_ISSUER] : [])];
  }
  if (env.APPLE_KEYCHAIN_PROFILE) {
    return ['--keychain-profile', env.APPLE_KEYCHAIN_PROFILE, ...(env.APPLE_KEYCHAIN ? ['--keychain', env.APPLE_KEYCHAIN] : [])];
  }
  return null;
}

/** Points the DMG entries of an update manifest at the files as they are now. */
export function refreshManifest(text, stat) {
  let url = null;
  return text
    .split('\n')
    .map((line) => {
      const m = /^\s*(?:- )?(url|path|sha512|size): (.+)$/.exec(line);
      if (!m) return line;
      if (m[1] === 'url' || m[1] === 'path') {
        url = m[2];
        return line;
      }
      const now = stat(url);
      if (!now) return line;
      return line.replace(/: .+$/, `: ${m[1] === 'sha512' ? now.sha512 : now.size}`);
    })
    .join('\n');
}

/** Runs a notarytool command and reads its JSON answer. */
function notarytool(args, auth) {
  const r = spawnSync('xcrun', ['notarytool', ...args, ...auth, '--output-format', 'json'], { encoding: 'utf8' });
  let json = {};
  try {
    json = JSON.parse(r.stdout);
  } catch {}
  return { json, out: `${r.stdout ?? ''}${r.stderr ?? ''}`.trim() };
}

function main() {
  const dmgs = fs.existsSync(dist) ? fs.readdirSync(dist).filter((f) => f.endsWith('.dmg')) : [];
  const auth = credentials();
  if (!dmgs.length) return console.log('notarize-dmgs: no DMGs in dist/, nothing to do.');
  if (!auth) return console.log('notarize-dmgs: skipped, no notarization credentials (see docs/RELEASING.md).');

  // Upload every DMG first, then wait, so Apple checks them side by side.
  const jobs = dmgs.map((name) => {
    console.log(`notarize-dmgs: uploading ${name}`);
    const r = notarytool(['submit', path.join(dist, name)], auth);
    if (!r.json.id) throw new Error(`Couldn't upload ${name}: ${r.out}`);
    return { name, id: r.json.id };
  });
  for (const { name, id } of jobs) {
    const file = path.join(dist, name);
    console.log(`notarize-dmgs: waiting for Apple to check ${name} (${id}), usually a few minutes`);
    const r = notarytool(['wait', id], auth);
    if (r.json.status !== 'Accepted') {
      throw new Error(`${name} wasn't accepted (${r.json.status ?? r.out}). See why: xcrun notarytool log ${id} <same sign-in options>`);
    }
    const staple = spawnSync('xcrun', ['stapler', 'staple', file], { encoding: 'utf8' });
    if (staple.status !== 0) throw new Error(`Couldn't staple ${name}: ${staple.stdout}${staple.stderr}`);
    fs.rmSync(`${file}.blockmap`, { force: true });
    console.log(`notarize-dmgs: ${name} notarized and stapled`);
  }

  const manifest = path.join(dist, 'latest-mac.yml');
  if (fs.existsSync(manifest)) {
    const stat = (url) => {
      if (!dmgs.includes(url)) return null;
      const data = fs.readFileSync(path.join(dist, url));
      return { sha512: crypto.createHash('sha512').update(data).digest('base64'), size: data.length };
    };
    fs.writeFileSync(manifest, refreshManifest(fs.readFileSync(manifest, 'utf8'), stat));
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    main();
  } catch (err) {
    console.error(`notarize-dmgs: ${err.message}`);
    process.exit(1);
  }
}
