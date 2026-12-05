# Why TeamViewer refuses to share a WSL desktop

Everything here was measured on a failing WSL2 box, not inferred. Where something
is a hypothesis it says so.

## The symptom

The connecting side shows:

> On your partner's side screen sharing is currently not possible, therefore the
> connection was canceled.

The WSL side logs, in `/var/log/teamviewer15/<user>/TeamViewer15_Logfile.log`:

```
tvdesktop::DesktopProcessMainLin::Start: ScreenPlatformInterface is not (yet) able to run
tvclientauthentication::CLoginServer::runServer: Session is not ready for screen sharing, aborting connection, Errorcode=2
```

Both messages read like a graphics fault. Neither is.

Note what already worked before any fix: the daemon routed the session to the
right X session, launched `TeamViewer_Desktop` inside it, and completed the TLS
handshake. The refusal happens after all of that.

## The cause: it stats the socket *file*

A Linux X server listens on two sockets for one display:

- an **abstract** socket — `@/tmp/.X11-unix/X<n>`, in the kernel's abstract
  namespace, with no filesystem entry;
- a **filesystem** socket — `/tmp/.X11-unix/X<n>`.

Ordinary clients connect over the abstract one and never check the file.
**`TeamViewer_Desktop` stats the file and refuses to share when it is missing**,
even though its own X connection is already open through the abstract socket.

From `strace -f -tt` of a real incoming connection:

```
22:17:45.210648  stat("/tmp/.X11-unix/X1", ...) = -1 ENOENT (No such file or directory)
22:17:45.211197  sendto(13, "...On your partner's side screen sharing is currently not possible..."
```

0.5 ms apart. `Errorcode=2` in the TeamViewer log is plain `ENOENT`.

**On WSL the file cannot exist by default.** WSLg bind-mounts `/tmp/.X11-unix`
into the distribution **read-only** from its own system distribution, and owns
display `:0`. A display manager started inside the distribution cannot create a
socket file in a read-only directory. `findmnt /tmp/.X11-unix` shows `ro`, and
the directory contains only WSLg's `X0`.

Everything else keeps working, which is why this is so hard to find: `xdpyinfo`
queries the display, `xwd` captures the root window, the desktop runs normally.
Only a program that insists on the file fails.

## The fix

Remount `/tmp/.X11-unix` read-write **before the X server starts**. Xorg then
creates its own socket file exactly as it would on any other Linux box.

```sh
mount -o remount,rw /tmp/.X11-unix
```

Ordering is the whole trick. Remounting after the display manager is already up
does not help — the server has long since given up on the file — and tempts you
into running a relay process (`socat UNIX-LISTEN:… ABSTRACT-CONNECT:…`) to supply
it. That works, but it is unnecessary machinery.

**A display number other than `:0` is part of the fix.** WSLg owns `:0`; if the
display manager also starts on `:0` its Xorg overwrites WSLg's socket, breaking
WSLg GUI apps in that distribution. Derive a free number instead — and note that
display numbers are shared across all distributions on the host (the abstract
sockets live in the one shared network namespace), so scanning only the local
`/tmp/.X11-unix` is not enough.

### Verifying — stat the file, do not trust `unix:`

Check the exact thing TeamViewer checks:

```sh
test -S /tmp/.X11-unix/X<n> && echo "socket file present"
```

Do **not** verify with `DISPLAY=unix:<n> xdpyinfo`. It looks like it forces the
filesystem socket and it does not: libX11 tries the abstract namespace first
regardless of the `unix:` prefix, so it reports success on a box where the file
is absent and TeamViewer will refuse. Measured — `strace` shows the connect going
to `@/tmp/.X11-unix/X<n>` (the leading `@` is the abstract socket) with the file
provably missing.

## The second gate: `/dev/fb0`

Independent of the socket, and hit first on machines that give Xorg a DRM device.

TeamViewer enumerates sessions and counts a console framebuffer as one:

```
XSession   [type=X vt=7 id=c1       user=<you>  state=user   ]   the desktop
SysSession [type=F vt=7 id=/dev/fb0 user=root   state=greeter]   the console
```

It can latch onto the `type=F` one. Two symptoms, one fault: the remote view
shows a **text console instead of the desktop**, or — when the framebuffer is the
only candidate registered — the daemon reports a **root-owned greeter session**
and refuses to share at all.

Two ways out. Remove the node before `teamviewerd` starts (`rm -f /dev/fb0`,
rollback `mknod /dev/fb0 c 29 0`), or **arrange for it not to exist**: run Xorg
on the `dummy` driver instead of a virtual-DRM module. `dummy` is a pure
in-memory framebuffer — no kernel module, no `/dev/dri`, no `/dev/fb0`, and no
rebuild when the WSL kernel changes. The second is strictly better where it is an
option, and is what this repo uses.

## Two more gates, above the socket

Once the socket file exists, a real incoming connection surfaces two things that
are not the socket bug but still stop the share on a headless WSL box:

- **The seat0 session must be a real user session, not a greeter.** A WSL box has
  no monitor, so a display manager left at its login screen gives `teamviewerd`
  only a `Class=greeter` session, which it refuses (the same root-owned greeter
  as above). Autologin turns it into `Class=user`, which is what the daemon
  shares.
- **The TeamViewer GUI must be running in the session.** With only `teamviewerd`
  running, an incoming connection runs a visibility check that times out after
  ~6 s and denies with *"incoming connection denied, because TeamViewer is not
  visible"* — which the connecting client shows as *"authentication rejected"*,
  before any password prompt. The GUI has to be started by the desktop session
  itself.

## What is *not* the cause

Each eliminated by measurement on a failing WSL box. Do not re-test these.

| Suspected | Measured |
|---|---|
| WSL has no virtual terminals | 64 exist, `chvt` switches between them |
| logind cannot allocate a seat | `seat0` present; session `c1 type=x11 seat=seat0 vtnr=7 Active=yes` |
| The console is never the logged-in user's | `/sys/devices/virtual/tty/tty0/active` = `tty7` |
| Missing X extensions | all present, including DPMS |
| Missing shared libraries | none missing for the X clients |
| The display is unreachable | the desktop process initialises X session management against `xfce4-session`; `xwd` captures ~8 MB |
| The screen cannot be captured | `xwd -root` succeeds |
| `/dev/fb0` polling in the trace | **Red herring** — the absent node is polled dozens of times per start and sharing still works |

The older folk diagnosis — that WSL lacks real console/seat/VT semantics — is
simply false, and cost months.

## Diagnostic rule worth keeping

When a program refuses a display that every other client uses happily, trace it
and look for a `stat` on the socket *path*, not for a failed `connect`.

## Where this was verified

TeamViewer 15.79.4 (DEB, x86-64) · Ubuntu 24.04 under WSL2 · systemd · LightDM +
XFCE · Xorg `dummy` driver. Confirmed end to end by a real incoming connection
that shared the desktop (`Desktop grab succeeded`, zero screen-sharing refusals),
including from a cold boot with nothing touched.

Behaviour on other TeamViewer versions, distributions and desktop stacks is
**unverified**.
