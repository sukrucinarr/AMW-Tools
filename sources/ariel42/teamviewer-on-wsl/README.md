# teamviewer-on-wsl

Run a Linux desktop inside **WSL2** and reach it with **TeamViewer** — screen
sharing and remote control, working end to end.

Two small scripts set up the desktop and install TeamViewer so an incoming
connection just works, including the one WSL-specific gotcha that otherwise makes
TeamViewer refuse to share the screen. Tested to a real incoming connection that
rendered and controlled the desktop.

## Quick start

Inside your WSL distribution (Debian/Ubuntu, with systemd enabled) — install `git`
first if it isn't already there (`sudo apt update && sudo apt install -y git`):

```sh
git clone https://github.com/ariel42/teamviewer-on-wsl
cd teamviewer-on-wsl

sudo ./1-setup-wsl-desktop.sh     # a desktop for TeamViewer to share (installs one only if needed)
sudo ./2-setup-teamviewer.sh    # TeamViewer on top (asks before accepting the EULA)
```

The scripts are numbered in the order you run them. `1-setup-wsl-desktop.sh`
comes first because WSL needs a desktop before TeamViewer has anything to share;
`2-setup-teamviewer.sh` puts TeamViewer on top. Script 2 **checks** that the
desktop is ready first (it runs script 1's `--verify`) and stops if it is not —
it does not silently re-run the whole setup. Pass `-y` to skip the EULA prompt
(e.g. `sudo ./2-setup-teamviewer.sh -y`).

When script 2 finishes it prints your **TeamViewer ID** and a **random
unattended password** it just set. Restart the distribution once so everything
comes up on boot:

```sh
# from Windows:  wsl --terminate <your-distro>
```

Connect to that ID and password from any other TeamViewer client. After the
first restart the box is fully unattended: power it on, wait a few seconds,
connect — nothing to click on the WSL side. Change the password any time with
`sudo teamviewer passwd '<new-password>'` (daemon must be running; weak ones are
rejected — see Troubleshooting).

> You do **not** need to run `fix-screen-sharing.sh` — `1-setup-wsl-desktop.sh`
> already includes that fix. It's a standalone shortcut for one specific case,
> described [below](#already-have-a-desktop-and-hit-screen-sharing-is-currently-not-possible).

## What each script does

**`1-setup-wsl-desktop.sh`** — prepares the WSL desktop. Detect, never assume: if
a desktop is already installed it installs nothing, and only applies the fixes.
On a bare distribution it installs a minimal XFCE. Either way it ensures:

| Piece | Why |
|---|---|
| `/tmp/.X11-unix` remounted rw before X starts | the fix — lets X create the socket file TeamViewer checks for |
| Xorg **dummy** driver config | WSL has no GPU/framebuffer; without it X will not start |
| a derived, non-zero display number | WSLg owns `:0`; sharing it would clobber WSLg's socket |
| display-manager **autologin** | a headless box has no one to log in; without it TeamViewer sees only a login screen and refuses |
| an X11 session hook | WSLg leaks `WAYLAND_DISPLAY`; without unsetting it the desktop starts with no window manager |

**`2-setup-teamviewer.sh`** — downloads the official TeamViewer `.deb`, installs
it (plus one library it needs but doesn't declare), records EULA acceptance
(after asking you — or immediately with `-y`), sets a random unattended password,
and configures the daemon for headless incoming connections — the GUI autostarts
minimized, wired to the daemon. The TeamViewer-side configuration lives once in
`1-setup-wsl-desktop.sh` (`--configure-teamviewer`); script 2 just calls it, so a
manual `.deb` install followed by `1-setup-wsl-desktop.sh` reaches the same place
with no duplicated logic. When it finishes it prints the credentials clearly:

```
==============================================================
  Connect to this machine from any other TeamViewer client:

    TeamViewer ID:  123456789
    Password:       Ab3xY7kQm2pN   (random -- set just now)

  Change the password:  sudo teamviewer passwd '<new-password>'
  ...
==============================================================
```

The ID and the password command also go into the distribution's CLI welcome
banner, so they are there from your next login onward — Ubuntu's dynamic MOTD
is cached per-boot on WSL, not regenerated on every shell you open, so if you
change something (install TeamViewer, uninstall it) mid-session the banner can
lag until you restart the distribution — which the flow already asks you to do.

Everything the scripts write is tagged. `sudo ./1-setup-wsl-desktop.sh
--uninstall` removes only the config they created; add `--purge` to also remove
the desktop packages **this script installed** — a desktop that was already on
the box before you ran it is never touched. They are idempotent — running them
again changes nothing.

## Reaching the desktop

There are two ways to get to the desktop, and it helps to be clear about the
difference. **Both reach the *same box*** — same files, same apps, same
everything installed. What differs is *which desktop session* you see.

**A separate local session — installed here.** On the same PC, run:

```sh
launch-desktop            # from inside WSL
# or from Windows, e.g. for a shortcut:
wsl -d <your-distro> launch-desktop
```

This opens a Linux desktop in a **window on Windows**, locally, with no
TeamViewer and no network — it uses WSLg plus a nested X server (Xephyr, ~2.5 MB,
installed by `1-setup-wsl-desktop.sh`). It is a **separate** desktop session from
the one TeamViewer shares — think of it as a second login to the same machine. It
needs WSLg, so it works when you start WSL the normal way (from a logged-in
Windows session); it does **not** work when the distro is booted headless/before
login (there's no Windows desktop for WSLg to draw on — reach it with TeamViewer
in that case). If you know you're in a normal interactive session and it still
says there's no WSLg, WSLg's own session for that distro can get stuck — this
was observed to need an actual restart (`wsl --terminate <distro>`, then try
again) rather than clearing on its own; `launch-desktop` retries briefly on its
own first, but a stuck WSLg session outlives that.

**The *same* session as your remote connection — not installed here.** If you
want to see and control the *exact* desktop TeamViewer shows (the same open
windows), run a VNC or RDP server bound to the desktop's display on `localhost`
and point a client at `127.0.0.1`. This repo doesn't install one — that's your
choice (e.g. `x11vnc`, or RustDesk) and it's outside the repo's scope, but it's
fully supported. Same box, same session, viewed locally.

## Verifying

`1-setup-wsl-desktop.sh --verify` names **which** gate fails, because on WSL the
failure otherwise looks like nothing at all:

```
GATE 1  /tmp/.X11-unix is read-write
GATE 2  remount service installed and enabled (survives a restart)
GATE 3  an X session is running
GATE 4  socket FILE exists — this is what TeamViewer checks for
GATE 5  seat0 session is a real user session (not a login screen)
GATE 6  no /dev/fb0 (nothing for TeamViewer to mistake for a console)
GATE 7  a window manager is running
```

## Optional self-test

[`e2e-test.ps1`](e2e-test.ps1) proves the whole thing on a **throwaway**
distribution and deletes it afterwards — your existing distributions are never
touched. From Windows PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File .\e2e-test.ps1
```

It creates a fresh Ubuntu distribution, runs both scripts, sets a throwaway
password, cold-boots it, hands you an ID + password to connect, and confirms what
you saw against the box's own logs — then removes the distribution on every exit
path (even on failure or Ctrl-C).

Notes: run it from **Windows** PowerShell, not from inside WSL. If you cloned the
repo inside a WSL distribution, point PowerShell at it there —
`...-File \\wsl.localhost\<distro>\path\to\teamviewer-on-wsl\e2e-test.ps1` — or
copy the four files to a Windows folder. If another TeamViewer is already
running on the machine, the test notes it and continues — TeamViewer's own port
fallback lets the throwaway box register its own ID alongside it.

## Already have a desktop, and hit "screen sharing is currently not possible"?

If you already run a Linux desktop in WSL and TeamViewer refuses to share it with:

> **On your partner's side screen sharing is currently not possible, therefore
> the connection was canceled.**

— while VNC, RDP and every other X client work fine — that is the one
WSL-specific gotcha, and it has a focused fix:

```sh
sudo ./fix-screen-sharing.sh
```

In the WSL logs the same failure reads:

```
ScreenPlatformInterface is not (yet) able to run
Session is not ready for screen sharing, aborting connection, Errorcode=2
```

**Why:** WSLg bind-mounts `/tmp/.X11-unix` into your distribution **read-only**,
so the X server cannot create its socket **file** (`/tmp/.X11-unix/X<n>`).
Ordinary clients connect over X's *abstract* socket and never notice — but
`TeamViewer_Desktop` stats the file and refuses when it is missing. `Errorcode=2`
is plain `ENOENT`. The fix remounts the directory read-write **before the X
server starts** (as a boot-ordered service, since the ordering is the whole
trick). Full mechanism in [docs/DISCOVERY.md](docs/DISCOVERY.md).

You only need `fix-screen-sharing.sh` if you set the desktop up yourself; the
numbered scripts already include it.

## Troubleshooting

TeamViewer's own error messages point away from the real cause. What each usually
means here:

| Symptom | Cause | Fix |
|---|---|---|
| *"screen sharing is currently not possible"* / `ScreenPlatformInterface is not (yet) able to run` | the socket **file** is missing (mount still read-only, or X started before the remount) | `sudo ./fix-screen-sharing.sh`, then restart the distribution; check `--verify` GATE 1/4 |
| *"authentication rejected"* **before** any password prompt | the TeamViewer **GUI is not running** in the session, so the connection is denied "not visible" | make sure `2-setup-teamviewer.sh` ran, then restart the distribution so the GUI autostarts |
| *"invalid password"* for a password you just set | `teamviewer passwd` was run while the daemon was **stopped** and silently did not persist | set it again with the daemon running |
| `teamviewer passwd` says *"validation failed [E14]"* | the password is too weak | use mixed case with digits or punctuation |
| connects, but the remote view is an **empty grey desktop** | no window manager — WSLg's `WAYLAND_DISPLAY` leaked in | `sudo ./1-setup-wsl-desktop.sh` installs the session hook; restart the distribution |
| remote view is a **text console**, or a root login-screen session | a `/dev/fb0` framebuffer is being enumerated | use the dummy driver (the default here); `--verify` GATE 6 |

## Scope — what has actually been tested

Confirmed by a real incoming connection that rendered and controlled the desktop:

| | Tested |
|---|---|
| TeamViewer | 15.79.4 (DEB, x86-64) |
| Distribution | Ubuntu 24.04 under WSL2 |
| Desktop | XFCE + LightDM, Xorg `dummy` driver |
| Init | systemd |

**Not yet verified** (the scripts detect and report these rather than pretending):

- other TeamViewer versions, distributions, or desktop stacks;
- **WSLg disabled** (`guiApplications=false`): with no WSLg there is no read-only
  mount, so the fix is a no-op by construction — detected and reported, untested;
- **without systemd**: the scripts refuse rather than guess;
- other remote-desktop tools. `xrdp`, for one, is **not** affected by this bug —
  its session manager falls back to the lock file, so it never needed the fix.

### Distro version support

The scripts gate on **`apt-get` being present** and **systemd running as PID 1**;
they do not check `/etc/os-release` or any version number, so they do not refuse
to run on a Debian/Ubuntu release other than the one below. That is a difference
between "required" and "tested," not a claim that other versions work:

- **Required** (the scripts `die` if missing): `apt-get` (and, implied by any
  apt-based system, `dpkg` — used directly, without its own presence check),
  with systemd enabled (`[boot] systemd=true` in `/etc/wsl.conf`).
- **Tested**: Ubuntu 24.04 under WSL2 only — the table above.
- **Untested, no known reason it would fail**: other Ubuntu releases (e.g. 22.04)
  and Debian, since nothing in the fix or the package names is version-pinned.
- **Known not to work**: any distribution without `apt-get`/`dpkg` (Fedora,
  Arch, Alpine, ...) — the scripts refuse immediately rather than guessing at
  package names.

## Caveats

- **This sets up unattended remote access.** `2-setup-teamviewer.sh` installs a
  root daemon that accepts incoming remote control, records EULA acceptance (after
  asking), and sets a random unattended password so the box is reachable with no
  one at the keyboard. That is the point, but treat it like any remote-access
  surface: change the printed password to a strong unique one if you prefer, and
  be deliberate about which networks the host sits on.
- **Running TeamViewer in more than one WSL distro at once is expected to work.**
  If another distro on the host is already running TeamViewer, its daemon has the
  fixed port (5939) TeamViewer normally listens on; a second instance falls back
  to the next port (5940, 5941, ...) automatically and still registers its own
  ID. Verified live: two WSL distros running TeamViewer simultaneously, connected
  to at the same time, no issues. `2-setup-teamviewer.sh` detects and reports a
  foreign holder of 5939 rather than failing. If an ID genuinely never registers,
  stop the other TeamViewer first and re-run.
- **Your TeamViewer ID is stable.** It is stored on the distribution's disk and
  survives reboots; you type it once. A new ID only appears on a new install.
- **Debian/Ubuntu only** so far. The screen-sharing fix itself is
  distribution-independent; the package names are not. See
  [Distro version support](#distro-version-support) for exactly what's required
  vs. tested vs. untested.

## How it works

[docs/DISCOVERY.md](docs/DISCOVERY.md) — the mechanism, the evidence, and the
things that are **not** the cause (each eliminated by measurement).
[docs/DESIGN-NOTES.md](docs/DESIGN-NOTES.md) — why the scripts are built the way
they are.

## License

[MIT](LICENSE). TeamViewer is a trademark of TeamViewer Germany GmbH; this
project is independent and not affiliated with or endorsed by TeamViewer.
