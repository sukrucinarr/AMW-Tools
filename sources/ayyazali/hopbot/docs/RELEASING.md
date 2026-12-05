# Releasing HopBot

How the desktop app is packaged for macOS and Windows, signed, published and
updated. The configuration is in [`electron-builder.config.cjs`](../electron-builder.config.cjs);
the release workflow is [`.github/workflows/release.yml`](../.github/workflows/release.yml).

| Platform | Files | Architectures |
|---|---|---|
| macOS 13 or later | `HopBot-<version>-<arch>.dmg` to install, `HopBot-<version>-<arch>-mac.zip` for updates | Apple silicon (`arm64`) and Intel (`x64`) |
| Windows 10 or later | `HopBot-Setup-<version>-<arch>.exe` (installs for the current user, no admin needed) | `x64` and `arm64` |
| Servers (Linux) | `hopbot-server.tgz`, which [`server/install.sh`](../server/install.sh) downloads | any with Node 22 |

Releases are published to [github.com/AyyazAli/hopbot](https://github.com/AyyazAli/hopbot).
To publish somewhere else, set `HOPBOT_GITHUB_REPO=owner/repo` (the release
workflow sets it to the repository it runs in).

## Build on your own machine

```bash
npm ci
npm run dist:mac      # on a Mac: dist/*.dmg and dist/*-mac.zip
npm run dist:win      # on a Mac or Windows: dist/*.exe
```

Without signing credentials these builds are unsigned: fine for trying out.
On a Mac, open an unsigned build with right-click → Open (or System Settings →
Privacy & Security → Open Anyway). Windows shows a SmartScreen warning; choose
More info → Run anyway.

To build only one architecture, name the targets as well: the config lists both
architectures for each target, and a bare `--arm64` doesn't override that list.

```bash
npm run build:native
npx electron-builder --config electron-builder.config.cjs --mac dmg zip --arm64 --publish never
npx electron-builder --config electron-builder.config.cjs --win nsis --x64 --publish never
```

`npm run build:native` (part of `dist:mac`) compiles the Swift helpers for
computer use and dictation as universal binaries for macOS 12 and later. It
needs the Xcode Command Line Tools.

## Publish a release

1. Update `version` in `package.json` and commit.
2. Tag and push: `git tag v0.3.0 && git push origin v0.3.0`.
3. The **Release** workflow runs the tests, then builds and signs the Mac and
   Windows apps, notarizes the Mac apps and DMGs, checks the Mac build with
   `npm run verify:mac` before uploading it, and uploads everything (plus
   `hopbot-server.tgz`) to a **draft** GitHub release.
4. Check the draft (download and open both installers), add release notes, and
   publish it.

Installed apps check GitHub Releases at launch and every six hours, download a
newer version in the background, and install it the next time HopBot quits.
Only published releases count, so a draft never reaches users. Set
`HOPBOT_NO_UPDATES=1` to turn checks off on a machine. On macOS, updates
need a signed build.

To publish from your own machine instead: set a `GH_TOKEN` with `repo` scope,
then run `npm run release:mac`, `npm run release:win` and
`npm run bundle:server` (upload `dist/hopbot-server.tgz` to the same release
with `gh release upload v<version> dist/hopbot-server.tgz`). `release:mac` is
`dist:mac` followed by `publish:mac`; run `npm run verify:mac` between the two
to check the build before anything is uploaded. Publishing that release creates
its tag, which starts the Release workflow too; the workflow sees the release is
already published and leaves its files alone.

## macOS signing and notarization

macOS needs both for HopBot to open without warnings, to keep its Accessibility
and Screen Recording permissions across updates, and to update itself.

1. Join the [Apple Developer Program](https://developer.apple.com/programs/).
2. Create a **Developer ID Application** certificate. A development certificate
   ("Apple Development") isn't enough: Gatekeeper only trusts Developer ID.
   In Xcode → Settings → Accounts, select your team, click **Manage
   Certificates…**, then **+** → **Developer ID Application**. Xcode offers
   this only to the team's Account Holder. An Admin can create one at
   developer.apple.com → Certificates → **+** → **Developer ID Application**
   (G2 Sub-CA): make the certificate signing request in Keychain Access →
   Certificate Assistant → Request a Certificate From a Certificate Authority
   (saved to disk), upload it, then double-click the downloaded `.cer`. Check
   it's in your keychain:

   ```bash
   security find-identity -v -p codesigning
   ```

   The list should include `Developer ID Application: <Your Name> (<TEAMID>)`.
3. Create an app-specific password for your Apple ID at
   [account.apple.com](https://account.apple.com) → Sign-In and Security.

### Sign and notarize on your Mac

Store the notarization credentials in your keychain once (it asks for the
app-specific password, so it never lands in your shell history):

```bash
xcrun notarytool store-credentials hopbot-notary --apple-id you@example.com --team-id TEAMID
```

A profile saved this way can't be read while the screen is locked, so a build
that reaches notarization on a locked Mac fails with "No Keychain password item
found". Keep the Mac unlocked and awake while it builds, or save the profile in
the login keychain file instead and point the build at it:

```bash
xcrun notarytool store-credentials hopbot-notary --apple-id you@example.com --team-id TEAMID --keychain ~/Library/Keychains/login.keychain-db
export APPLE_KEYCHAIN=~/Library/Keychains/login.keychain-db
```

Then build. electron-builder finds the Developer ID certificate in your
keychain by itself:

```bash
APPLE_KEYCHAIN_PROFILE=hopbot-notary npm run dist:mac
npm run verify:mac
```

electron-builder uploads each app to Apple and waits, then
[`scripts/notarize-dmgs.mjs`](../scripts/notarize-dmgs.mjs) does the same for
the DMGs, which electron-builder doesn't notarize, and staples their tickets so
the download opens even offline. Each check usually takes a few minutes, but a
team's first submissions can sit "In Progress" for hours: see where they are with
`xcrun notarytool history --keychain-profile hopbot-notary`. `verify:mac` checks
each `HopBot.app`, update zip and DMG the way Gatekeeper will (Developer ID
signature, hardened runtime, stapled ticket, `spctl` accepts it, and the
architecture its name says) and exits with an error if anything is missing.

### If a Mac build stops partway

Don't start the build again once an app has gone to Apple. A rebuild makes new
files, which Apple checks from scratch as a new submission. Instead, wait until
`notarytool history` shows the upload as Accepted, then staple the app on disk
and package it without rebuilding, one architecture at a time, with the targets
named (otherwise each run packages the one app as both architectures):

```bash
xcrun stapler staple dist/mac-arm64/HopBot.app
npx electron-builder --config electron-builder.config.cjs --mac dmg zip --arm64 --publish never \
  --prepackaged dist/mac-arm64/HopBot.app --config.directories.output=dist-arm64
```

Do the same for `dist/mac/HopBot.app` with `--x64` into another folder, move
both sets of DMGs and zips into `dist/`, combine the `files` lists of the two
`latest-mac.yml` files into `dist/latest-mac.yml`, then run
`node scripts/notarize-dmgs.mjs` and `npm run verify:mac`.

### Sign and notarize in GitHub Actions

Export the certificate from Keychain Access (My Certificates → right-click the
Developer ID Application certificate → Export) as a `.p12` with a password, then
add these repository secrets (Settings → Secrets and variables → Actions):

| Secret | Value |
|---|---|
| `MAC_CERTIFICATE` | the `.p12`, base64-encoded: `base64 -i cert.p12 \| pbcopy` |
| `MAC_CERTIFICATE_PASSWORD` | the `.p12` password |
| `APPLE_ID` | your Apple ID email |
| `APPLE_APP_SPECIFIC_PASSWORD` | the app-specific password |
| `APPLE_TEAM_ID` | your 10-character team ID (developer.apple.com → Membership) |

Delete the exported `.p12` once it's saved as a secret. Without
`MAC_CERTIFICATE` the workflow's Mac job stops with an error rather than upload
an unsigned build, which couldn't update signed installs.

Instead of the Apple ID secrets, notarization can use an App Store Connect API
key (App Store Connect → Users and Access → Integrations → Team Keys, with the
Developer role): add `APPLE_API_KEY_P8` (the `.p8` file's contents),
`APPLE_API_KEY_ID` and `APPLE_API_ISSUER`, and leave the Apple ID secrets
unset, since those win when both are present.

The same values work locally as environment variables (`CSC_LINK` and
`CSC_KEY_PASSWORD` for the certificate; `APPLE_API_KEY` is the path to the
`.p8` there).

The app is signed with the hardened runtime. Its entitlements
([`build/entitlements.mac.plist`](../build/entitlements.mac.plist)) allow what
Electron needs and the microphone for dictation. Accessibility and Screen
Recording aren't entitlements: macOS asks the user.

Never commit certificates, `.p12`/`.p8` files or passwords.

## Windows signing

Unsigned installers work, but SmartScreen shows "Windows protected your PC"
(More info → Run anyway) until enough people have downloaded them. A signature
makes the publisher show and lets reputation build up; no certificate skips
that warm-up any more, EV included. Since June 2023 a code signing key must live
on a hardware token or in a cloud HSM, so new certificates don't come as a
`.pfx` file you can copy into CI, and since March 2026 they last at most 460
days. The ways to sign:

- **Azure Artifact Signing** (formerly Trusted Signing): a monthly fee, signs in
  GitHub Actions, no hardware. Public certificates are only for individuals in
  the US or Canada, or organizations in the US, Canada, the EU or the UK. In the
  config, add `win.azureSignOptions` (`publisherName`, `endpoint`,
  `certificateProfileName`, `codeSigningAccountName`); in the workflow, the
  `AZURE_TENANT_ID`, `AZURE_CLIENT_ID` and `AZURE_CLIENT_SECRET` secrets.
- **SignPath Foundation**: free for open-source projects built in public CI.
  The certificate is in the Foundation's name, so Windows shows it as the
  publisher, and the project credits SignPath. Apply at
  [signpath.org](https://signpath.org); signing then runs as a step in the
  release workflow. This is the route HopBot is taking (see below).
- **A certificate from a CA** (OV, roughly $150–300 a year): choose one with
  cloud signing (SSL.com eSigner, DigiCert KeyLocker, Certum SimplySign and
  others) to sign in CI, and plug its signing tool into `win.signtoolOptions`.
  An old `.pfx` you still have works through `WIN_CSC_LINK` and
  `WIN_CSC_KEY_PASSWORD` (secrets `WINDOWS_CERTIFICATE` and
  `WINDOWS_CERTIFICATE_PASSWORD`).

Pick one signer and keep it: the first signed release records its publisher,
and later updates signed by anyone else won't install. Going from unsigned to
signed is fine.

### SignPath Foundation

What the [terms](https://signpath.org/terms) ask of HopBot, and where it stands:

- An OSI-approved license for everything shipped: Apache-2.0, with
  dependencies under MIT, ISC, BSD, MPL-2.0 and similar.
- Already released in the form to be signed, with the features described on
  the download page: so the first Windows release goes out unsigned.
- A section titled exactly "Code signing policy" on the home and download
  pages, naming the authors, reviewers and approvers, crediting SignPath, and
  linking a privacy statement: the README has one, the website's footer links
  to it, and each release's notes should link to it too.
- Two-factor authentication for every team member on GitHub and SignPath.
- Every release approved by hand in SignPath before it's signed.

Once the project is approved, SignPath signs the Windows installers in the
Release workflow: the workflow uploads them as a GitHub artifact, the
[SignPath GitHub action](https://github.com/SignPath/github-action-submit-signing-request)
submits that artifact and waits for an approver, and the signed installers come
back to be published. Signing changes the installers, so `latest.yml` and their
blockmaps are redone afterwards.

## What works where

| | macOS | Windows |
|---|---|---|
| Agents, chats, files, memory, routines, connected apps | Yes | Yes |
| Servers (install over SSH, pairing, screens) | Yes | Yes |
| Agents' shell | bash | Git Bash: agents on the PC ask for [Git for Windows](https://git-scm.com/download/win) until it's installed |
| Computer use on this computer | Yes | Not yet (agents on servers can use their own screens) |
| Dictation | Yes | Not yet |
| Capture Screen and Ask | Yes | Yes |
