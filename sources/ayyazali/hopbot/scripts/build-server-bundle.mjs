// Writes dist/hopbot-server-<version>.tgz for a GitHub release, the Docker
// image and install.sh. The desktop app builds the same bundle on the fly.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { buildServerBundle } from '../src/connect/bundle.js';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const out = path.join(root, 'dist');
fs.mkdirSync(out, { recursive: true });
const file = buildServerBundle(root, out);
fs.copyFileSync(file, path.join(out, 'hopbot-server.tgz'));
console.log(`${path.relative(root, file)} (also dist/hopbot-server.tgz)`);
