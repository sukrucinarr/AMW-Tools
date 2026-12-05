import assert from 'node:assert/strict';
import { test } from 'node:test';
import { credentials, refreshManifest } from '../scripts/notarize-dmgs.mjs';
import { macReleaseFiles } from '../scripts/publish-mac.mjs';
import { expectedArchs } from '../scripts/verify-mac-build.mjs';

test('DMG notarization uses the same credentials electron-builder reads', () => {
  assert.equal(credentials({}), null);
  assert.deepEqual(credentials({ APPLE_KEYCHAIN_PROFILE: 'hopbot-notary' }), ['--keychain-profile', 'hopbot-notary']);
  assert.deepEqual(credentials({ APPLE_API_KEY: '/k.p8', APPLE_API_KEY_ID: 'K1', APPLE_API_ISSUER: 'I1' }), ['--key', '/k.p8', '--key-id', 'K1', '--issuer', 'I1']);
  assert.deepEqual(credentials({ APPLE_ID: 'a@b.c', APPLE_APP_SPECIFIC_PASSWORD: 'pw', APPLE_TEAM_ID: 'T1' }), ['--apple-id', 'a@b.c', '--password', 'pw', '--team-id', 'T1']);
  // An Apple ID without its team isn't enough for notarytool.
  assert.equal(credentials({ APPLE_ID: 'a@b.c', APPLE_APP_SPECIFIC_PASSWORD: 'pw' }), null);
  // With more than one set, the same one electron-builder notarized the apps with.
  assert.deepEqual(credentials({ APPLE_KEYCHAIN_PROFILE: 'hopbot-notary', APPLE_ID: 'a@b.c', APPLE_APP_SPECIFIC_PASSWORD: 'pw', APPLE_TEAM_ID: 'T1' }), [
    '--apple-id',
    'a@b.c',
    '--password',
    'pw',
    '--team-id',
    'T1',
  ]);
});

test('stapling only rewrites the DMG entries of latest-mac.yml', () => {
  const before = [
    'version: 1.0.0',
    'files:',
    '  - url: HopBot-1.0.0-arm64-mac.zip',
    '    sha512: zipsha',
    '    size: 100',
    '  - url: HopBot-1.0.0-arm64.dmg',
    '    sha512: oldsha',
    '    size: 200',
    'path: HopBot-1.0.0-arm64-mac.zip',
    'sha512: zipsha',
    "releaseDate: '2026-10-28T00:00:00.000Z'",
  ].join('\n');
  const stat = (url) => (url === 'HopBot-1.0.0-arm64.dmg' ? { sha512: 'newsha', size: 210 } : null);
  const after = refreshManifest(before, stat).split('\n');
  assert.deepEqual(after.slice(5, 8), ['  - url: HopBot-1.0.0-arm64.dmg', '    sha512: newsha', '    size: 210']);
  assert.equal(after[4], '    size: 100');
  // The top-level entry points at the zip, so its checksum stays.
  assert.equal(after[9], 'sha512: zipsha');
});

test('each Mac build must hold the architecture its name says', () => {
  assert.equal(expectedArchs('mac-arm64'), 'arm64');
  assert.equal(expectedArchs('mac'), 'x86_64'); // electron-builder's folder for Intel
  assert.equal(expectedArchs('HopBot-1.0.0-arm64.dmg'), 'arm64');
  assert.equal(expectedArchs('HopBot-1.0.0-x64-mac.zip'), 'x86_64');
  assert.equal(expectedArchs('mac-universal'), 'arm64 x86_64');
});

test('a Mac release uploads only this version of the Mac files', () => {
  const dist = [
    'HopBot-1.0.0-arm64.dmg',
    'HopBot-1.0.0-arm64-mac.zip',
    'HopBot-1.0.0-arm64-mac.zip.blockmap',
    'HopBot-1.0.0-x64.dmg',
    'HopBot-1.0.0-x64-mac.zip',
    'HopBot-1.0.0-x64-mac.zip.blockmap',
    'latest-mac.yml',
    'HopBot-0.9.0-arm64.dmg', // an older build left behind
    'HopBot-Setup-1.0.0-x64.exe',
    'latest.yml',
    'builder-debug.yml',
    'mac-arm64',
  ];
  assert.deepEqual(macReleaseFiles(dist, '1.0.0'), dist.slice(0, 7));
});
