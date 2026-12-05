// Uploads the finished Mac build in dist/ to this version's draft GitHub
// release: the DMGs, the update zips with their blockmaps, and latest-mac.yml.
// It runs after notarize-dmgs.mjs instead of inside electron-builder's build,
// because stapling changes the DMGs after electron-builder is done with them.
// Needs GH_TOKEN, and HOPBOT_GITHUB_REPO to publish somewhere other than the
// default (see electron-builder.config.cjs).
//   node scripts/publish-mac.mjs [dist]
import fs from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const require = createRequire(import.meta.url);
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const dist = path.resolve(process.argv[2] ?? path.join(root, 'dist'));

/** The files a Mac release uploads, out of everything in dist/. */
export function macReleaseFiles(names, version) {
  const prefix = `HopBot-${version}-`;
  return names.filter(
    (f) => f === 'latest-mac.yml' || (f.startsWith(prefix) && (f.endsWith('.dmg') || f.endsWith('-mac.zip') || f.endsWith('-mac.zip.blockmap'))),
  );
}

async function main() {
  const { version } = JSON.parse(fs.readFileSync(path.join(root, 'package.json'), 'utf8'));
  const files = macReleaseFiles(fs.existsSync(dist) ? fs.readdirSync(dist) : [], version);
  if (!files.includes('latest-mac.yml') || !files.some((f) => f.endsWith('.dmg'))) {
    throw new Error(`no Mac build of ${version} in ${dist}. Run npm run dist:mac first.`);
  }
  // electron-builder reads its config relative to the working directory.
  process.chdir(root);
  const { publishArtifactsWithOptions } = require('electron-builder');
  const uploads = files.map((f) => ({ file: path.join(dist, f), arch: null }));
  const done = await publishArtifactsWithOptions(uploads, version, 'electron-builder.config.cjs', undefined, { publish: 'always' });
  // A failed upload is logged and returns null rather than throwing.
  if (!done) throw new Error('upload failed, see the error above');
  console.log(`publish-mac: uploaded ${files.length} files to the v${version} release`);
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch((err) => {
    console.error(`publish-mac: ${err.message}`);
    process.exit(1);
  });
}
