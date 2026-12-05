// Builds hopbot-server.tgz from this app's own files: the shared core, the
// server, and the exact runtime dependencies already in node_modules (all pure
// JavaScript), so a server only needs Node.js and no npm install.
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { VERSION } from '../core/runtime.js';

export const SERVER_DEPENDENCIES = ['@anthropic-ai/sdk', '@modelcontextprotocol/sdk', 'qrcode-generator', 'ws'];

function readJson(file) {
  return JSON.parse(fs.readFileSync(file, 'utf8'));
}

/** Finds a package the way Node does: nested node_modules first, then upwards. */
function resolvePackage(name, fromDir, root) {
  let dir = fromDir;
  for (;;) {
    const candidate = path.join(dir, 'node_modules', name);
    if (fs.existsSync(path.join(candidate, 'package.json'))) return candidate;
    if (dir === root) return null;
    dir = path.dirname(dir);
  }
}

/** Every package directory needed at runtime by `names`, with optional ones skipped if absent. */
export function dependencyClosure(root, names = SERVER_DEPENDENCIES) {
  const found = new Map(); // package dir -> path relative to root
  const visit = (name, fromDir, optional) => {
    const dir = resolvePackage(name, fromDir, root);
    if (!dir) {
      if (optional) return;
      throw new Error(`Missing dependency ${name}. Run npm install.`);
    }
    if (found.has(dir)) return;
    found.set(dir, path.relative(root, dir));
    const pkg = readJson(path.join(dir, 'package.json'));
    for (const dep of Object.keys(pkg.dependencies ?? {})) visit(dep, dir, false);
    for (const dep of Object.keys(pkg.optionalDependencies ?? {})) visit(dep, dir, true);
  };
  for (const name of names) visit(name, root, false);
  return [...found.values()].sort();
}

/** Writes the bundle and returns its path. */
export function buildServerBundle(appRoot, outDir = fs.mkdtempSync(path.join(os.tmpdir(), 'hopbot-bundle-'))) {
  const stage = path.join(outDir, 'stage');
  fs.rmSync(stage, { recursive: true, force: true });
  fs.mkdirSync(stage, { recursive: true });
  for (const dir of ['src/core', 'src/server', 'src/linux']) fs.cpSync(path.join(appRoot, dir), path.join(stage, dir), { recursive: true });
  for (const rel of dependencyClosure(appRoot)) fs.cpSync(path.join(appRoot, rel), path.join(stage, rel), { recursive: true, dereference: true });
  // The license travels with every copy (Apache 2.0, section 4).
  for (const file of ['LICENSE', 'NOTICE']) if (fs.existsSync(path.join(appRoot, file))) fs.copyFileSync(path.join(appRoot, file), path.join(stage, file));

  const appPkg = readJson(path.join(appRoot, 'package.json'));
  const pinned = Object.fromEntries(SERVER_DEPENDENCIES.map((name) => [name, readJson(path.join(appRoot, 'node_modules', name, 'package.json')).version]));
  fs.writeFileSync(
    path.join(stage, 'package.json'),
    JSON.stringify({ name: 'hopbot-server', version: VERSION, private: true, type: 'module', description: `${appPkg.productName ?? 'HopBot'} server`, license: appPkg.license ?? 'Apache-2.0', bin: { 'hopbot-server': 'src/server/cli.js' }, dependencies: pinned }, null, 2),
  );
  fs.writeFileSync(path.join(stage, 'VERSION'), `${VERSION}\n`);
  const file = path.join(outDir, `hopbot-server-${VERSION}.tgz`);
  // macOS tar would otherwise add extended attributes that GNU tar warns about.
  const macFlags = process.platform === 'darwin' ? ['--no-mac-metadata', '--no-xattrs'] : [];
  execFileSync('tar', [...macFlags, '-czf', file, '-C', stage, '.'], { env: { ...process.env, COPYFILE_DISABLE: '1' } });
  fs.rmSync(stage, { recursive: true, force: true });
  return file;
}
