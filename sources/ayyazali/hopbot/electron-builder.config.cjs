// How the desktop app is packaged: a DMG (and a zip for updates) for macOS on
// Apple silicon and Intel, and an installer for Windows on x64 and Arm. See
// docs/RELEASING.md for signing, notarization and publishing.
//
// Signing and notarization switch on from the environment, so a plain
// `npm run dist:mac` makes an unsigned build for trying out:
//   macOS signing        CSC_LINK (Developer ID Application .p12, base64 or path) + CSC_KEY_PASSWORD
//   macOS notarization   APPLE_API_KEY + APPLE_API_KEY_ID + APPLE_API_ISSUER,
//                        or APPLE_ID + APPLE_APP_SPECIFIC_PASSWORD + APPLE_TEAM_ID,
//                        or APPLE_KEYCHAIN_PROFILE (+ APPLE_KEYCHAIN) from `notarytool store-credentials`.
//                        electron-builder notarizes the apps; scripts/notarize-dmgs.mjs
//                        then does the DMGs with the same credentials.
//   Windows signing      WIN_CSC_LINK + WIN_CSC_KEY_PASSWORD
//   Releases and updates HOPBOT_GITHUB_REPO=owner/repo to override the default (and GH_TOKEN to publish)

const [owner, name] = (process.env.HOPBOT_GITHUB_REPO || 'AyyazAli/hopbot').split('/');

/** @type {import('electron-builder').Configuration} */
module.exports = {
  appId: 'app.hopbot.desktop',
  productName: 'HopBot',
  copyright: 'Copyright © 2026 The HopBot Authors',
  directories: { output: 'dist', buildResources: 'build' },

  // Not packed into an archive: "Install on my server" copies the app's own
  // source and dependencies to the server, and the Mac helpers run as separate
  // programs. Both need real files.
  asar: false,
  files: [
    'package.json',
    'LICENSE',
    'NOTICE',
    'src/**/*',
    'assets/**/*',
    // The PDF viewer serves only pdf.js's two minified files (see VENDOR in src/main/main.js);
    // its canvas add-on is for Node, not the window.
    '!node_modules/@napi-rs/**',
    '!node_modules/pdfjs-dist/{legacy,types,web,image_decoders,cmaps,standard_fonts,wasm,iccs}/**',
    '!node_modules/pdfjs-dist/build/{pdf.mjs,pdf.worker.mjs,pdf.sandbox*,*.map}',
    // ssh2's optional speed-up: built for Node on this machine's chip only, and not needed.
    '!node_modules/{cpu-features,buildcheck,nan}/**',
  ],
  // No native modules to rebuild (see the line above).
  npmRebuild: false,

  mac: {
    category: 'public.app-category.productivity',
    target: [
      { target: 'dmg', arch: ['arm64', 'x64'] },
      { target: 'zip', arch: ['arm64', 'x64'] }, // what auto-update downloads
    ],
    files: ['native/bin/*'], // the Swift helpers for computer use and dictation
    artifactName: 'HopBot-${version}-${arch}-mac.${ext}', // the zips (both archs named alike)
    minimumSystemVersion: '13.0', // Electron's own minimum (its LSMinimumSystemVersion)
    hardenedRuntime: true,
    entitlements: 'build/entitlements.mac.plist',
    entitlementsInherit: 'build/entitlements.mac.plist',
    // Prompts macOS shows for what HopBot and its helpers use.
    extendInfo: {
      NSMicrophoneUsageDescription: 'HopBot listens while you dictate a message, and only then.',
      NSSpeechRecognitionUsageDescription: 'HopBot turns what you dictate into text, on this Mac when possible.',
    },
  },
  dmg: {
    artifactName: 'HopBot-${version}-${arch}.${ext}',
    title: 'HopBot ${version}',
    // A 660×400 window (the background's size, with a 2x version inside the TIFF):
    // HopBot on the left, Applications on the right, a trail of dots between them.
    // Source: docs/brand/dmg-background.svg.
    background: 'build/dmg-background.tiff',
    iconSize: 112,
    contents: [
      { x: 180, y: 180, type: 'file' },
      { x: 480, y: 180, type: 'link', path: '/Applications' },
    ],
  },

  win: {
    target: [{ target: 'nsis', arch: ['x64', 'arm64'] }],
    // Windows app icons stand on their own, without the Mac's rounded square (macOS uses build/icon.png).
    icon: 'build/icon-win.png',
    executableName: 'HopBot',
  },
  nsis: {
    oneClick: true,
    perMachine: false,
    artifactName: 'HopBot-Setup-${version}-${arch}.${ext}',
    // One installer per architecture, not an extra one with both inside (twice
    // the size). The updater picks the file with its own arch in the name.
    buildUniversalInstaller: false,
    shortcutName: 'HopBot',
    deleteAppDataOnUninstall: false, // agents, conversations and keys stay unless the user deletes them
  },

  // GitHub Releases: where `npm run release:*` uploads to and where installed apps look for updates.
  publish: [{ provider: 'github', owner, repo: name, releaseType: 'draft' }],
};
