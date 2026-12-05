# teamviewer-on-wsl

Making TeamViewer's incoming screen sharing work into a desktop running inside
WSL2 — where it otherwise fails with *"On your partner's side screen sharing is
currently not possible"* no matter how the desktop is configured.

## Read first

- [README.md](README.md) — the public face: error string, fix, scripts, scope,
  troubleshooting.
- [docs/DISCOVERY.md](docs/DISCOVERY.md) — the mechanism, the evidence, and the
  list of things that are **not** the cause. Authoritative.
- [docs/DESIGN-NOTES.md](docs/DESIGN-NOTES.md) — why the scripts are built the way
  they are: settled decisions, required components, what is untested.

The fix itself is one remount, ordered before the X server starts. The value of
this repo is that the failure is otherwise undiagnosable — every other X client
works fine — so the write-up matters at least as much as the code.

## Files

Numbered scripts are the ordered install path; the unnumbered fix is a
standalone side-door.

- `fix-screen-sharing.sh` — the remount fix on its own, for someone who already
  has a desktop + TeamViewer and only hits the screen-sharing error. Owns the
  systemd unit definition; `--verify` / `--uninstall`.
- `1-setup-wsl-desktop.sh` — run first: install/configure a desktop only if none
  exists, and apply the fix (by calling `fix-screen-sharing.sh`). `--verify`
  (names the failing gate); `--uninstall` (config only) and
  `--uninstall --purge` (config + the desktop packages, but only the ones this
  script itself installed -- tracked via a flag under
  `/var/lib/teamviewer-on-wsl`, never just "currently installed"). Configures
  TeamViewer for headless use if it is installed (`--configure-teamviewer` runs just that
  part — script 2 calls it). `-y` answers yes to the EULA consent. Also installs
  a `launch-desktop` command (`/usr/local/bin`, marker-tagged) + `xserver-xephyr`:
  opens the desktop in a window on Windows locally via WSLg + a nested X server —
  a SEPARATE session from the headless `:2` one TeamViewer shares (same box,
  different login). Needs WSLg, so it is a no-op when the distro runs
  headless/pre-login. Default uninstall removes the command but leaves packages;
  `--purge` removes the packages too.
- `2-setup-teamviewer.sh` — run second: asks before accepting the EULA (or
  takes `-y`), runs `1-setup-wsl-desktop.sh --verify` and **stops if any gate
  fails** (does not re-run the desktop setup), installs the TeamViewer `.deb` +
  `libwayland-server0`, calls `1-setup-wsl-desktop.sh --configure-teamviewer -y`
  for the shared config, sets a random unattended password, and finishes by
  printing the TeamViewer ID + password + how to change it. Notes if port 5939
  is held by another distribution on the same host (TeamViewer falls back to the
  next port on its own; expected to work). Its `--uninstall` also drops
  the banner line below. The ID line in the distro's CLI welcome banner
  (`/etc/update-motd.d/99-teamviewer-id`) is written by `configure_teamviewer` in
  `1-setup-wsl-desktop.sh` (so both entry paths get it) and is best-effort — it
  reads the ID from `global.conf` at display time and shows nothing if it cannot
  find a plausible one.
- `e2e-test.ps1` — optional Windows-side self-test: provisions a throwaway
  distribution, runs both scripts, drives a real connection, deletes the box in a
  `finally` on every exit path. PowerShell because calling `wsl.exe` from inside
  WSL is unreliable (interop can drop out).

## Conventions

- **Detect, never assume.** If a desktop environment is already installed,
  install nothing.
- **Nothing host-specific.** This repo must work on a stranger's machine. No
  tunnels, meshes, autostart tasks or personal hostnames, addresses, ports or
  credentials — not in code, not in examples.
- **Verified vs assumed.** Say which. A hypothesis stated as fact is the exact
  failure that made this problem take months.
- **Idempotent, reversible, and honest about what it changed.**
- No hard-coded display numbers or X output names — derive both.
- Never `pkill -f` in a script; it matches the caller's own command line.

## Running the e2e the way a user does (operator notes)

`e2e-test.ps1` is meant to be run interactively in a PowerShell console on the
Windows host: it provisions a throwaway distro, then **pauses** for a human to
make the real TeamViewer connection and answer y/n. To drive it from a
non-interactive shell (e.g. over a remote shell into the Windows host) while still
exercising the *real* script rather than a hand-rolled copy:

- **Run the actual script; do not reimplement its flow.** A standalone "hold the
  box up" helper is a trap: WSL powers a distro off shortly after its last process
  exits, so a hold that returns immediately orphans the box and the connect fails
  with *"partner isn't running."* `e2e-test.ps1` holds the box up itself precisely
  because it stays alive at its own prompt.
- **Feed its prompts over a FIFO.** Launch it with stdin from a named pipe; keep
  the pipe's write end open with a long-lived background writer (so the reader
  never sees EOF), and inject each answer by writing one line to the pipe when the
  moment comes. `Read-Host` blocks on the pipe and reads one line per write.
  Validate the mechanism with a two-line `Read-Host` probe before the ~5-minute
  real run.
- **Capture stdout to a file and watch it.** Relay the ID it prints to the human,
  wait for them to actually connect, then inject Enter and the y/n. The script's
  own log check (grabs vs. refusals) is the objective verdict, not the y/n.
- **Windows-shell gotchas.** The remote default shell is `cmd.exe` — it eats
  `>`, `&&` and quotes, so put anything non-trivial in a staged script file and
  invoke that. `wsl.exe` output is UTF-16, so strip NULs (`tr -d '\000\r'`) or set
  `WSL_UTF8=1`. Keep `.sh` copies LF (the repo's `.gitattributes` forces it, and
  the e2e re-normalizes its own copies).

## Status

Working and verified end to end. A real incoming TeamViewer connection shared a
WSL desktop — from a bare Store rootfs through the scripts, including from a cold
boot with nothing touched — on TeamViewer 15.79.4, Ubuntu 24.04, XFCE + LightDM,
Xorg `dummy`, systemd. Scope and untested cases are in
[README.md](README.md#scope--what-has-actually-been-tested).

When extending: hold the line on **verified vs assumed**. Everything currently
claimed was measured; keep it that way, and mark anything new as untested until a
real connection proves it.
