# Design notes

Why the scripts are built the way they are. The mechanism itself is in
[DISCOVERY.md](DISCOVERY.md); this is the rationale behind the packaging.

## Scope

Three separable things, kept separate so the repo does not look host-specific,
and mapped onto three scripts as layers:

1. **The fix** — remount `/tmp/.X11-unix` read-write before X starts. No
   packages, no desktop-environment opinion, TeamViewer not required. Useful to
   anything that stats the socket file. → `fix-screen-sharing.sh`
2. **The desktop** — for a box with no desktop at all: a minimal XFCE, the Xorg
   `dummy` driver, autologin, and the session fixes a headless WSL desktop needs.
   Applies the fix, installs a desktop only when there is genuinely none.
   → `1-setup-wsl-desktop.sh` (calls the fix)
3. **TeamViewer** — the `.deb`, its undeclared library, EULA, a random unattended
   password, and headless GUI autostart. → `2-setup-teamviewer.sh` (checks
   layer 2 with `--verify`, then calls `--configure-teamviewer` for the
   TeamViewer-side config; it does **not** re-run the whole desktop setup)

Each layer calls the one below for the piece it needs, so nothing is duplicated
and each is a valid entry point: the fix alone, the desktop, or TeamViewer on
top of an already-ready desktop.

**Detect, never assume.** If a desktop environment is already present, install
nothing and touch only the mount and the display/session settings that the fix
requires. "Present" means a real display manager **and** an X server, not just
a leftover `/usr/share/xsessions/*.desktop` after a partial purge — that was a
false positive that skipped reinstall.

Out of scope: always-on watchdogs, mirrored networking, VPN meshes, tunnels,
browser VNC. None of it is needed, and it would bury the mechanism.

## Settled decisions

- **Unit ordering: early at boot, not before a named display manager.** WSL's
  `/init` creates the mount before it execs systemd, so the earliest unit systemd
  can run already sees it. The remount unit uses `DefaultDependencies=no` +
  `Before=sysinit.target`; since every normal service is implicitly
  `After=basic.target`, this beats `startx`, `lightdm`, `gdm3`, `sddm` and `xrdp`
  alike without naming any of them. Measured landing ~20 ms into boot.

- **Remount, not a private tmpfs.** `/tmp/.X11-unix` is a per-distribution tmpfs,
  not a directory shared with the WSLg system distribution (a file written in one
  distribution is invisible in another). So there is nothing to isolate from, and
  overmounting a private tmpfs would only add moving parts — and would hide
  WSLg's own `X0` unless bind-mounted back in.

- **Derive the display number.** WSLg owns `:0`; a display manager that also takes
  `:0` overwrites WSLg's socket. The number is derived at install time from the
  local sockets, the lock files, **and** the abstract sockets in the shared
  network namespace (`ss -xl`), because display numbers collide across
  distributions on one host.

- **systemd required.** It is the clean path for the boot-ordered remount. The
  `/etc/wsl.conf` `[boot] command=` alternative is untested, so the tool refuses
  rather than guess.

- **Debian/Ubuntu first.** The fix is distribution-independent; the package names
  are not. Structured so other families can be added without a rewrite, but the
  repo does not claim what has not been run.

- **Script 2 sets a random unattended password and prints it.** A headless box
  is unreachable until one is set, and asking the user to invent one mid-install
  is the step that gets skipped. The password is 12 chars from a no-look-alike
  alphabet with all three character classes guaranteed (so TeamViewer's E14
  strength check passes), written via `teamviewer passwd` with the daemon
  running, and verified by watching `PermanentPassword` land in `global.conf`.
  It is printed once at the end; change it any time with the same command. If a
  password is already set, it is left alone and not re-shown.

- **EULA consent is explicit.** Script 2 asks (`[y/N]`, default no) before it
  does anything, stating plainly that it will record `EulaAccepted=1` and set a
  password; `-y` skips the prompt for non-interactive use (the e2e). The actual
  write lives in `configure_teamviewer` in script 1, which also accepts `-y` so
  script 2 can pass consent down without a second prompt. `teamviewer license
  accept` segfaults on 15.79.4, which is why the flag is written directly with
  the daemon stopped.

- **Multiple TeamViewer instances on one host are expected to work.** WSL
  distributions can share a port space (e.g. under mirrored networking), and
  5939 is TeamViewer's fixed listen port. A second `teamviewerd` on the same
  host logs `Port 5939 is in use. Trying next port` and falls back to 5940,
  then 5941 -- TeamViewer's own fallback, not something this repo implements.
  Verified live on a real two-distro host: both daemons registered distinct
  IDs and both were reachable and controllable at the same time, with no
  special handling needed. That was under mirrored WSL networking
  (`networkingMode=mirrored` in `.wslconfig`); not re-verified under classic
  NAT-mode WSL networking, but the fallback is TeamViewer's own
  application-level behavior, not WSL-specific, so the same result is
  expected there too. Script 2 detects a foreign holder of 5939 and reports
  it as informational, not a warning of likely failure; it does not fail the
  install.

- **`/dev/fb0` is detected and reported, never deleted.** With the `dummy` driver
  the node does not exist, so there is nothing to remove; deleting a device node
  is destructive and buys nothing on the configuration this repo recommends.

- **The ID in the login banner is best-effort, and reads the config, not the
  CLI.** A headless box reached over TeamViewer still gets opened at its own CLI,
  so the ID (and the password command) go into the distro's welcome banner via a
  drop-in under `/etc/update-motd.d`. It reads the ID from `global.conf` at
  display time — right even before `teamviewerd` has registered, unlike
  `teamviewer info`, which returns nothing until the daemon is fully up — and if
  the config is not in the shape it expects it prints nothing rather than guess.
  Script 2 also prints the ID, the password, and the remaining steps when it
  finishes.

  "At display time" means whenever Ubuntu's dynamic MOTD actually regenerates,
  which on a real box was observed to be per-boot/first-login, not on every
  shell you open (`/run/motd.dynamic` never appears there; a stale
  `/run/motd.dynamic.new` sits untouched across logins that don't go through
  the same PAM path). This repo does not force a refresh — that reaches into
  caching behavior not fully characterized here — so treat the banner as
  accurate as of the last restart, not necessarily the current moment; the
  install flow already tells you to restart once, which resolves it.

- **`launch-desktop` uses a nested X server (Xephyr), not a bundled VNC.** For
  reaching the desktop *locally* on the same PC, a nested X server shown through
  WSLg is lighter and cleaner than shipping a VNC server + client: ~2.5 MB, no
  network, no encode, no extra daemon. It is deliberately a **separate session**
  from the headless `:2` one TeamViewer shares — same box, a second login —
  because Xephyr creates its own display; it cannot attach to an existing one.
  For the *same* session locally, a VNC/RDP server on `:2` reached at `localhost`
  is the tool, and the repo leaves that to the user (out of scope, documented).
  `launch-desktop` needs WSLg, so it is a no-op when the distro is started
  headless/pre-login — it says so rather than fail silently. Its private
  `XDG_CONFIG_HOME` (used to hide TeamViewer's autostart icon in that window
  only) symlinks the rest of `~/.config` straight through, entry by entry —
  otherwise "a second login to the same machine" would quietly reset the GTK
  theme, Thunar bookmarks, and any other autostart app to defaults, which is a
  much bigger effect than hiding one icon.

- **`launch-desktop` survives `wsl.exe` one-shots via `systemd-run --user`, not
  plain `setsid`.** `wsl.exe launch-desktop` tears down its whole one-shot
  cgroup the moment the invoking bash exits, which kills a backgrounded Xephyr a
  second later; `systemd --user` sits outside that cgroup. Two bugs in that path
  were found by driving real invocations from Windows, not by inspection:
  gating on `systemctl --user is-system-running` succeeding silently fell back
  to the fragile `setsid` path on a merely `degraded` user manager (one
  unrelated failed unit is enough, and is common) — fixed to accept `running`
  *and* `degraded`. And the transient unit's default 90s `TimeoutStopSec` meant
  a session that left one straggler process behind (e.g. `at-spi-bus-launcher`)
  made the *next* launch block for up to 90s replacing it, since replacing an
  instance stops the old unit before starting the new one; fixed by setting
  `TimeoutStopSec=5` on the unit. Measured: a forced-crash-and-relaunch went
  from ~91s to ~1s.

- **`launch-desktop` retries its WSLg check for ~12s instead of failing on one
  bad instant -- but a restart is the only thing actually confirmed to fix it.**
  Observed on a live box, from its own log with timestamps: `launch-desktop`
  worked repeatedly, then reported "no WSLg" twice two minutes apart, then the
  user restarted the distribution 23s later and it worked again 8s after boot.
  No episode of it clearing on its own within an interactive wait was ever
  confirmed -- an EARLIER apparent self-recovery in the same log (~8 minutes,
  no restart) turned out to be a separate incident, not evidence that waiting
  fixes this one. So the 12s retry is a cheap, zero-cost-when-WSLg-is-already-up
  bet (checking every 2s, on the chance THIS invocation is what nudges a
  between-sessions WSLg to reinitialize), not a demonstrated mitigation --
  the failure message still leads with restarting the distribution
  (`wsl --terminate`), because that is the one thing observed to reliably work.

## Required components

Each was established by removing it and watching the box break. See the README's
table for the user-facing summary; the short form:

| Component | Without it |
|---|---|
| remount `/tmp/.X11-unix` rw before X | socket file never created; TeamViewer refuses |
| Xorg `dummy` device config | X does not start at all on WSL (no DRM, no framebuffer) |
| non-zero display number | X overwrites WSLg's socket |
| display-manager autologin | seat0 has only a greeter; TeamViewer refuses it |
| X11 session hook (unset `WAYLAND_DISPLAY`) | GTK/Qt pick Wayland; session starts with no window manager |
| a desktop session | nothing to share |

For TeamViewer specifically, beyond the package: `libwayland-server0` (linked by
`TeamViewer_Desktop` but not declared), EULA acceptance written to `global.conf`,
and the GUI autostarted in the session. These live in `configure_teamviewer` in
`1-setup-wsl-desktop.sh`, so a hand-installed `.deb` and the convenience
installer converge on the same logic.

## Non-negotiables

- **Idempotent.** Running twice changes nothing the second time.
- **`uninstall` genuinely reverses** what the tool created, and only that — every
  file it writes carries a marker, and uninstall removes only marked files.
  Default uninstall leaves the desktop packages alone (uninstalling a desktop
  someone may be using is not a script's default call); `--uninstall --purge`
  removes them too, and clears leftover session files so the next install does
  not false-positive on a half-purged desktop. "Removes them too" means exactly
  the packages `install_desktop()`/`configure_local_launcher()` actually
  installed, not every currently-installed package that happens to match the
  list: a state flag under `/var/lib/teamviewer-on-wsl` records whether this
  script's own `apt-get install` ran, and purge checks that flag rather than
  `dpkg -s`. Without it, a box where the desktop pre-dated this script (the
  `desktop_installed()`-skips-install case, explicitly supported) would have
  its owner's own XFCE/lightdm purged by `--purge` — exactly the kind of
  assumption "detect, never assume" exists to prevent.
- **`verify` names which gate failed.** The whole problem is that the failure
  looks like nothing, so verification is the real user experience, not a nicety.
- **No hard-coded display number or output name.** Derive both. Switching the X
  driver even renames the connected output (`Virtual-1` vs `DUMMY0`), which
  silently resets output-keyed settings like the wallpaper — so anything that
  reads an output name must get it from `xrandr`, never a constant.
- **Never `pkill -f <pattern>`** in a script: the pattern matches the invoking
  shell's own command line and kills the session issuing it. Use PIDs, `pkill
  -x`, or the service manager.

## Untested, and honest about it

- **WSLg disabled** (`guiApplications=false`): with no WSLg there is no read-only
  mount, so the fix is a no-op by construction. Detected and reported; marked
  untested.
- **Without systemd:** the tool refuses rather than guess.
- **Other TeamViewer versions, distributions, desktop stacks:** unverified.
- **Other remote-desktop tools:** `xrdp` is demonstrably *not* affected — its
  session manager falls back to the lock file when the socket file is missing, so
  it never needed the fix. Whether any other tool shares TeamViewer's
  stat-the-file behaviour is unverified.
