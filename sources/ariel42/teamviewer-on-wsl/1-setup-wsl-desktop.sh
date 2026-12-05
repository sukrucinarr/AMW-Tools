#!/usr/bin/env bash
#
# teamviewer-on-wsl -- set up a WSL2 desktop that TeamViewer can share.
#
# WSL needs a desktop before TeamViewer can share one, so this comes first: it
# installs a minimal desktop if there is none, and applies everything a headless
# WSL desktop needs -- the screen-sharing fix (via ./fix-screen-sharing.sh), the
# Xorg dummy driver, a safe display number, autologin, and a session hook.
# Then run ./2-setup-teamviewer.sh to put TeamViewer on top.
#
# Everything here was established by removing it and watching what broke -- see
# docs/DESIGN-NOTES.md. It installs a desktop only if there is genuinely none,
# and touches nothing it did not create.
#
#   sudo ./1-setup-wsl-desktop.sh              apply
#   sudo ./1-setup-wsl-desktop.sh --verify     report which gate fails, change nothing
#   sudo ./1-setup-wsl-desktop.sh --uninstall  remove the config this script created
#   sudo ./1-setup-wsl-desktop.sh --uninstall --purge
#         ... and also remove the desktop packages this script installed
#
# Less common:
#   --user <name>            choose the autologin user explicitly
#   --configure-teamviewer   apply only the TeamViewer headless configuration
#                            (2-setup-teamviewer.sh calls this; consent it got
#                            from you is passed down as -y)
#   -y | --yes               answer yes to the EULA consent question
#
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
FIX_SCRIPT="$SCRIPT_DIR/fix-screen-sharing.sh"
SETUP_TV_SCRIPT="$SCRIPT_DIR/2-setup-teamviewer.sh"

MARKER='# Managed by teamviewer-on-wsl -- safe to delete'
UNIT=/etc/systemd/system/x11-unix-rw.service
LIGHTDM_DISPLAY_CONF=/etc/lightdm/lightdm.conf.d/10-wsl-display.conf
LIGHTDM_AUTOLOGIN_CONF=/etc/lightdm/lightdm.conf.d/50-wsl-autologin.conf
XORG_DUMMY_CONF=/etc/X11/xorg.conf.d/10-wsl-dummy.conf
XSESSION_HOOK=/etc/X11/Xsession.d/00-wsl-force-x11
X11_DIR=/tmp/.X11-unix
TV_DIR=/opt/teamviewer
TV_GLOBAL_CONF=/etc/teamviewer/global.conf
TV_MOTD=/etc/update-motd.d/99-teamviewer-id
LAUNCH_DESKTOP=/usr/local/bin/launch-desktop
DESKTOP_MOTD=/etc/update-motd.d/98-wsl-desktop

AUTOLOGIN_USER=""
MODE=apply
ASSUME_YES=0
PURGE=0

# Purge must only ever remove packages THIS script actually installed -- never
# a desktop that pre-dates it (desktop_installed() causing install_desktop() to
# skip is an explicitly supported case). These two flags are the record of
# that; --uninstall --purge reads them instead of assuming "installed now"
# means "installed by us".
STATE_DIR=/var/lib/teamviewer-on-wsl
DESKTOP_PKGS_FLAG="$STATE_DIR/installed-desktop-pkgs"
XEPHYR_FLAG="$STATE_DIR/installed-xephyr"

# Packages install_desktop puts on the box when there is no pre-existing
# desktop. xserver-xephyr is tracked separately (XEPHYR_FLAG) because
# configure_local_launcher installs it independently of the rest of the desktop.
DESKTOP_PKGS=(
    xfce4 xfce4-session xfce4-panel xfce4-terminal xfwm4 xfdesktop4
    thunar xfce4-appfinder xfce4-settings
    lightdm lightdm-gtk-greeter
    xserver-xorg-core xserver-xorg-video-dummy xinit
    x11-utils x11-xserver-utils dbus-x11
    accountsservice language-selector-common
)

say()  { printf '%s\n' "$*"; }
step() { printf '\n== %s\n' "$*"; }
ok()   { printf '  ok      %s\n' "$*"; }
info() { printf '  ..      %s\n' "$*"; }
skip() { printf '  skip    %s\n' "$*"; }
# Report lines all go to stdout: they are a single ordered report, and splitting
# them across streams reorders the gates when the output is piped or merged.
warn() { printf '  WARN    %s\n' "$*"; }
fail() { printf '  FAIL    %s\n' "$*"; }
die()  { printf '\nerror: %s\n' "$*" >&2; exit 1; }

usage() {
    sed -n '2,27p' "$0" | sed 's/^# \{0,1\}//'
    exit 0
}

# --- helpers ----------------------------------------------------------------

# A file is ours only if we wrote the marker into it. Never delete anyone else's.
is_ours() { [ -f "$1" ] && head -3 "$1" 2>/dev/null | grep -qF "$MARKER"; }

mount_is_ro() { findmnt -no OPTIONS "$X11_DIR" 2>/dev/null | grep -q '^ro'; }
is_mountpoint() { findmnt -no TARGET "$X11_DIR" >/dev/null 2>&1; }

# Write $1 from stdin. Returns 0 if the file changed, 1 if it was already
# correct -- so "running twice changes nothing the second time" is enforced
# rather than hoped for.
write_if_changed() {
    local path="$1" tmp rc
    tmp=$(mktemp)
    cat > "$tmp"
    if [ -f "$path" ] && cmp -s "$tmp" "$path"; then
        rc=1
    else
        mkdir -p "$(dirname "$path")"
        cat "$tmp" > "$path"
        rc=0
    fi
    rm -f "$tmp"
    return "$rc"
}

# Display numbers are NOT per-distribution. The filesystem sockets are, but X's
# abstract sockets live in the network namespace, and every distribution on one
# host shares it -- so a number taken by another distribution is taken here too.
# Check all three places before calling a number free.
display_is_free() {
    local n="$1"
    [ -e "$X11_DIR/X$n" ] && return 1
    [ -e "/tmp/.X$n-lock" ] && return 1
    ss -xl 2>/dev/null | grep -oE '@/tmp/\.X11-unix/X[0-9]+' \
        | grep -qx "@/tmp/.X11-unix/X$n" && return 1
    return 0
}

# Starts at 1, never 0. WSLg's own socket for THIS distro is created lazily --
# only once something actually starts an interactive/GUI session for it -- not
# necessarily by the time this runs (e.g. driven non-interactively, or a fresh
# boot with nothing opened yet). display_is_free(0) can look true in that
# window even though WSLg will claim :0 the moment it does start, and once
# written to lightdm's config this choice is sticky (kept across re-runs) --
# so a wrong guess here permanently breaks WSLg for this distro until someone
# notices and reconfigures it by hand. Measured: /tmp/.X11-unix/X0 and
# /mnt/wslg/.X11-unix/X0 are bind-mounts of the SAME inode, so a local Xorg
# that grabs :0 first denies WSLg the socket it needs, not just a number.
# There is no reliable way from inside a distro to tell "WSLg is genuinely
# disabled" (safe to reuse 0) apart from "WSLg just hasn't started yet" (not
# safe) -- so :0 is treated as permanently reserved either way. Matches
# launch-desktop's own nested-display search, which already starts at 1.
first_free_display() {
    local n=1
    while ! display_is_free "$n"; do n=$((n + 1)); done
    printf '%s\n' "$n"
}

# The X session the desktop will run. Derived, never hard-coded -- but prefer
# XFCE, which is what has actually been tested on a software framebuffer.
derive_session() {
    local d
    [ -f /usr/share/xsessions/xfce.desktop ] && { echo xfce; return; }
    d=$(ls /usr/share/xsessions/*.desktop 2>/dev/null | head -1) || true
    [ -n "$d" ] && basename "$d" .desktop
}

# A leftover /usr/share/xsessions/*.desktop after `apt purge xfce4` (the
# metapackage alone) is NOT a desktop -- that was the false positive that
# skipped reinstall after --uninstall. Require a real display manager plus an
# X server; a session file without both is junk left behind by a partial purge.
desktop_installed() {
    compgen -G '/usr/share/xsessions/*.desktop' >/dev/null || return 1
    { dpkg -s xserver-xorg-core >/dev/null 2>&1 \
        || dpkg -s xserver-xorg >/dev/null 2>&1; } || return 1
    dpkg -s lightdm >/dev/null 2>&1 \
        || dpkg -s gdm3 >/dev/null 2>&1 \
        || dpkg -s gdm >/dev/null 2>&1 \
        || dpkg -s sddm >/dev/null 2>&1 \
        || dpkg -s lxdm >/dev/null 2>&1 \
        || return 1
    return 0
}

active_display_manager() {
    local dm
    if [ -r /etc/X11/default-display-manager ]; then
        dm=$(basename "$(cat /etc/X11/default-display-manager)" 2>/dev/null) || true
        [ -n "$dm" ] && { echo "$dm"; return; }
    fi
    for dm in lightdm gdm3 gdm sddm lxdm xdm; do
        systemctl is-enabled "$dm" >/dev/null 2>&1 && { echo "$dm"; return; }
    done
}

# Who should be logged in automatically. A WSL box has no monitor, so without
# this the only seat0 session is a greeter -- and TeamViewer refuses that.
derive_autologin_user() {
    local u
    [ -n "$AUTOLOGIN_USER" ] && { echo "$AUTOLOGIN_USER"; return; }
    u=$(awk -F= '/^\[user\]/{f=1;next} /^\[/{f=0} f&&/^[[:space:]]*default/{gsub(/[[:space:]]/,"",$2);print $2}' \
        /etc/wsl.conf 2>/dev/null | head -1) || true
    [ -n "${u:-}" ] && id "$u" >/dev/null 2>&1 && { echo "$u"; return; }
    [ -n "${SUDO_USER:-}" ] && [ "$SUDO_USER" != root ] && { echo "$SUDO_USER"; return; }
    u=$(getent passwd 1000 | cut -d: -f1) || true
    [ -n "${u:-}" ] && { echo "$u"; return; }
}

# The graphical session on seat0, as the session manager sees it.
running_x_session_id() {
    local s
    for s in $(loginctl list-sessions --no-legend 2>/dev/null | awk '{print $1}'); do
        if [ "$(loginctl show-session "$s" -p Type --value 2>/dev/null)" = x11 ]; then
            printf '%s\n' "$s"
            return 0
        fi
    done
    return 1
}

running_x_display() {
    local s
    s=$(running_x_session_id) || return 1
    loginctl show-session "$s" -p Display --value 2>/dev/null
}

# This distribution's own WSL name. WSL sets $WSL_DISTRO_NAME, but sudo scrubs it,
# so when it is missing recover it from an ancestor process (the login shell that
# launched us still has it). Only used to print an exact 'wsl -d NAME' hint.
derive_distro() {
    [ -n "${WSL_DISTRO_NAME:-}" ] && { printf '%s\n' "$WSL_DISTRO_NAME"; return; }
    local pid="${PPID:-1}" name
    while [ -n "${pid:-}" ] && [ "$pid" -gt 1 ] 2>/dev/null; do
        name=$( { tr '\0' '\n' < "/proc/$pid/environ" | sed -n 's/^WSL_DISTRO_NAME=//p' | head -1; } 2>/dev/null )
        [ -n "${name:-}" ] && { printf '%s\n' "$name"; return; }
        pid=$( { awk '/^PPid:/{print $2; exit}' "/proc/$pid/status"; } 2>/dev/null )
    done
    printf '%s\n' "<your-distro>"
}

# --- preflight --------------------------------------------------------------

preflight() {
    [ "$(id -u)" -eq 0 ] || die "run as root (sudo $0)"
    [ "$(systemd-detect-virt 2>/dev/null)" = wsl ] || [ -d /mnt/wslg ] \
        || die "this does not look like WSL. Nothing here applies elsewhere."
    [ "$(ps -p 1 -o comm=)" = systemd ] \
        || die "systemd is not PID 1. Set '[boot] systemd=true' in /etc/wsl.conf,
       run 'wsl --terminate <distro>' from Windows, and try again.
       (The systemd-less path via '[boot] command=' is untested -- see
       docs/DESIGN-NOTES.md -- so this script refuses rather than guess.)"
    command -v apt-get >/dev/null \
        || die "only Debian/Ubuntu are supported so far. The fix itself is
       distribution-independent -- see docs/DISCOVERY.md -- but the package
       names here are not, and this repo does not claim what it has not run."
}

# --- the fix ----------------------------------------------------------------

# The screen-sharing fix lives in its own script, so it is defined in one place
# and can be run on its own by someone who already has a desktop. We just call it.
apply_fix() {
    [ -x "$FIX_SCRIPT" ] || die "fix-screen-sharing.sh not found next to this script.
       It must sit alongside 1-setup-wsl-desktop.sh ($SCRIPT_DIR)."
    "$FIX_SCRIPT"
}

# --- desktop ----------------------------------------------------------------

install_desktop() {
    step "Desktop environment"

    if desktop_installed; then
        skip "a desktop is already installed ($(derive_session)) -- installing nothing"
        return
    fi

    info "no desktop found -- installing a minimal XFCE"
    info "XFCE because Xorg's dummy driver is a software framebuffer with no"
    info "acceleration; GNOME and KDE want compositing and fare badly on it"

    # --no-install-recommends, because the recommends of xfce4 pull a scanner
    # daemon, a print stack and an mDNS responder onto a headless box -- about
    # 1 GB against 160 MB. The two packages added back are not optional:
    #   accountsservice        -- lightdm's user list
    #   language-selector-common -- provides /usr/share/language-tools, without
    #                             which lightdm-gtk-greeter SEGFAULTS and lightdm
    #                             crash-loops. Found the hard way; see DESIGN-NOTES.
    # Deliberately not xfce4-goodies or xubuntu-desktop -- that way lies LibreOffice.
    #
    # policy-rc.d stops apt starting lightdm the moment it is unpacked. Left to
    # itself lightdm would come up on :0 before its configuration exists, which
    # both overwrites WSLg's socket and can crash-loop into systemd's start limit.
    local policy=/usr/sbin/policy-rc.d policy_existed=0
    [ -e "$policy" ] && policy_existed=1
    if [ "$policy_existed" -eq 0 ]; then
        printf '#!/bin/sh\nexit 101\n' > "$policy"
        chmod +x "$policy"
        # shellcheck disable=SC2064
        trap "rm -f '$policy'" EXIT
    fi

    DEBIAN_FRONTEND=noninteractive apt-get update -qq
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        xfce4 xfce4-terminal \
        lightdm lightdm-gtk-greeter \
        xserver-xorg-core xserver-xorg-video-dummy xinit \
        x11-utils x11-xserver-utils dbus-x11 \
        accountsservice language-selector-common

    if [ "$policy_existed" -eq 0 ]; then
        rm -f "$policy"
        trap - EXIT
    fi
    ok "installed XFCE + lightdm + Xorg (dummy driver)"

    # Record that WE put the desktop on the box, so --uninstall --purge later
    # purges exactly this and never a desktop that was already here.
    mkdir -p "$STATE_DIR"
    printf '%s\n' "$MARKER" > "$DESKTOP_PKGS_FLAG"
}

configure_xorg() {
    step "Xorg device configuration"

    if [ -f /etc/X11/xorg.conf ] || (compgen -G '/etc/X11/xorg.conf.d/*.conf' >/dev/null \
        && ! is_ours "$XORG_DUMMY_CONF" && grep -rlq 'Section[[:space:]]*"Device"' /etc/X11/xorg.conf.d/ 2>/dev/null); then
        skip "an Xorg Device section already exists -- leaving it alone"
        return
    fi

    # Required, not cosmetic: WSL exposes no DRM device and no framebuffer, so
    # without this Xorg finds nothing to drive and dies with
    #   open /dev/dri/card0: No such file or directory
    #   Screen 0 deleted because of no matching config section
    mkdir -p /etc/X11/xorg.conf.d
    if ! write_if_changed "$XORG_DUMMY_CONF" <<EOF
$MARKER
# WSL has no DRM device and no framebuffer. Without a Device section Xorg has
# nothing to drive and exits. The dummy driver is a pure in-memory framebuffer:
# no kernel module, no /dev/dri, no /dev/fb0 -- which also avoids TeamViewer
# latching onto a console framebuffer as a separate session.
Section "Device"
    Identifier  "wsl-dummy"
    Driver      "dummy"
    VideoRam    256000
EndSection

Section "Monitor"
    Identifier  "wsl-monitor"
    HorizSync    5.0 - 1000.0
    VertRefresh  5.0 - 200.0
EndSection

Section "Screen"
    Identifier   "wsl-screen"
    Device       "wsl-dummy"
    Monitor      "wsl-monitor"
    DefaultDepth 24
    SubSection "Display"
        Depth 24
        Modes "1920x1080"
    EndSubSection
EndSection
EOF
    then
        ok "Xorg dummy config already correct"
    else
        ok "wrote $XORG_DUMMY_CONF (dummy driver)"
    fi
}

configure_session_backend() {
    step "Session toolkit backend"

    # WSLg exports WAYLAND_DISPLAY into the distribution. GTK and Qt see it,
    # prefer Wayland, and fail against our X server -- xfwm4 dies with
    # "cannot open display: wayland-0". The result is a session that starts and
    # registers correctly while having NO window manager and NO panel: every
    # socket-level check passes and the remote view is an empty desktop.
    if write_if_changed "$XSESSION_HOOK" <<EOF
$MARKER
# WSLg leaks WAYLAND_DISPLAY into the environment, which makes GTK and Qt
# applications try Wayland and fail against the X server this session runs on.
unset WAYLAND_DISPLAY
export GDK_BACKEND=x11
export QT_QPA_PLATFORM=xcb
export XDG_SESSION_TYPE=x11
EOF
    then
        chmod 0644 "$XSESSION_HOOK"
        ok "wrote $XSESSION_HOOK (force X11 toolkits)"
    else
        ok "session already forced to X11 toolkits"
    fi
}

configure_lightdm() {
    step "Display manager"

    local dm session user display
    dm=$(active_display_manager) || true

    if [ -z "${dm:-}" ]; then
        warn "no display manager found."
        warn "If you start X yourself with startx, the fix above is all you need:"
        warn "the remount has already happened by the time you log in."
        return
    fi

    if [ "$dm" != lightdm ]; then
        warn "display manager is '$dm', and only lightdm has been tested."
        warn "Two things still need setting by hand, or TeamViewer will refuse:"
        warn "  1. a display number other than WSLg's :0, or your X server will"
        warn "     overwrite WSLg's socket;"
        warn "  2. autologin, or the only session on seat0 is a greeter and"
        warn "     TeamViewer will not share it."
        warn "This script will not guess '$dm' syntax it has never run."
        return
    fi

    mkdir -p /etc/lightdm/lightdm.conf.d
    local changed=0 current running

    # Keep the number we already chose. Re-deriving it on every run would walk
    # the display up by one each time, because the X server WE started is itself
    # occupying the number we picked last time. EXCEPT :0: a config from before
    # first_free_display() excluded it unconditionally must never be trusted
    # just because it still "looks" fine right now -- see the comment there.
    running=$(running_x_display) || true
    running=${running#:}
    current=""
    is_ours "$LIGHTDM_DISPLAY_CONF" && current=$(awk -F= \
        '/^minimum-display-number/{gsub(/[[:space:]]/,"",$2);print $2}' \
        "$LIGHTDM_DISPLAY_CONF" 2>/dev/null | head -1)

    if [ -n "${current:-}" ] && [ "$current" != 0 ] \
        && { display_is_free "$current" || [ "$current" = "${running:-}" ]; }; then
        display=$current
        info "keeping display :$display (already configured)"
    else
        if [ "${current:-}" = 0 ]; then
            warn "was configured for :0 -- that collides with WSLg. Re-deriving."
        fi
        display=$(first_free_display)
    fi

    if write_if_changed "$LIGHTDM_DISPLAY_CONF" <<EOF
$MARKER
# WSLg owns :0. Left to itself lightdm also takes :0, and its Xorg overwrites
# WSLg's socket file -- breaking WSLg GUI apps in this distribution. This number
# is derived at install time from the sockets, the lock files, and the abstract
# sockets in the shared network namespace; it is not a constant.
[LightDM]
minimum-display-number=$display
EOF
    then
        ok "display number set to :$display (derived, not hard-coded)"
        changed=1
    else
        ok "display number already :$display"
    fi

    user=$(derive_autologin_user) || true
    session=$(derive_session) || true

    if [ -z "${user:-}" ]; then
        warn "could not work out which user should log in automatically."
        warn "Re-run with --user <name>. Without autologin the only session on"
        warn "seat0 is a greeter, and TeamViewer refuses to share a greeter."
        return
    fi

    if write_if_changed "$LIGHTDM_AUTOLOGIN_CONF" <<EOF
$MARKER
# A WSL box has no monitor, so nobody types at the greeter. Without autologin
# the only seat0 session is Class=greeter owned by the lightdm user, which is
# exactly the case TeamViewer reports as a root-owned greeter and refuses.
# With it: Class=user on seat0, which is what teamviewerd needs to see.
[Seat:*]
autologin-user=$user
autologin-user-timeout=0
${session:+autologin-session=$session}
EOF
    then
        ok "autologin configured for '$user'${session:+ into '$session'}"
        changed=1
    else
        ok "autologin already configured for '$user'"
    fi

    # X session management needs /tmp/.ICE-unix. systemd-tmpfiles creates it at
    # boot, but on a first run we start the display manager in the same boot that
    # installed the desktop, and it is not there yet. A session that starts
    # without it gets no session manager -- xfce4-session then comes up with no
    # window manager and no panel, every socket-level check still passes, and the
    # remote view is an empty desktop. Symptom in ~/.xsession-errors:
    #   _IceTransmkdir: ERROR: euid != 0, directory /tmp/.ICE-unix will not be created
    if [ ! -d /tmp/.ICE-unix ]; then
        mkdir -p /tmp/.ICE-unix
        chmod 1777 /tmp/.ICE-unix
        chown root:root /tmp/.ICE-unix 2>/dev/null || true
        ok "created /tmp/.ICE-unix (X session management)"
    fi

    systemctl enable lightdm >/dev/null 2>&1 || true

    # A lightdm that already crash-looped -- most often because it came up on :0
    # before this configuration existed -- is sitting past its start limit, and
    # plain 'systemctl start' will not budge it. Clear that first, or the fix
    # looks applied while the box stays dark.
    if [ "$(systemctl is-failed lightdm 2>/dev/null)" = failed ]; then
        info "lightdm is in a failed state -- clearing it before starting"
        systemctl reset-failed lightdm 2>/dev/null || true
    fi

    if ! systemctl is-active lightdm >/dev/null 2>&1; then
        info "starting lightdm"
        systemctl start lightdm || warn "lightdm did not start -- run --verify"
        wait_for_x_session
    elif [ "$changed" -eq 1 ]; then
        info "restarting lightdm to apply the change"
        systemctl restart lightdm
        wait_for_x_session
    else
        skip "lightdm already running with this configuration -- not restarting"
    fi
}

# lightdm returns before its X server has registered a session; verifying too
# early reports a missing socket that is merely late.
wait_for_x_session() {
    local i
    for i in $(seq 1 30); do
        [ -n "$(running_x_session_id)" ] && { sleep 2; return 0; }
        sleep 1
    done
    warn "no X session appeared within 30s -- see: systemctl status lightdm"
    return 0
}

# --- local desktop launcher -------------------------------------------------

# A 'launch-desktop' command that opens the desktop in a window on Windows via
# WSLg + a nested X server (Xephyr) -- a local, no-network way to reach it without
# TeamViewer. It is a SEPARATE session from the one TeamViewer shares: the same
# box (same files and apps), a different login. See docs/DESIGN-NOTES.md.
configure_local_launcher() {
    step "Local desktop launcher (launch-desktop)"

    if command -v Xephyr >/dev/null 2>&1; then
        ok "xserver-xephyr present (~2.5 MB nested X server)"
    else
        info "installing xserver-xephyr (~2.5 MB nested X server)"
        # update first: unlike install_desktop(), this can be the FIRST apt-get
        # call of the run (a desktop already existed, so that function returned
        # early) -- an update-less install then silently fails on a stale/empty
        # cache, and this only warns, so the real cause was invisible.
        DEBIAN_FRONTEND=noninteractive apt-get update -qq >/dev/null 2>&1 || true
        if DEBIAN_FRONTEND=noninteractive apt-get install -y xserver-xephyr >/dev/null 2>&1; then
            mkdir -p "$STATE_DIR"
            printf '%s\n' "$MARKER" > "$XEPHYR_FLAG"
            ok "xserver-xephyr installed"
        else
            warn "could not install xserver-xephyr -- launch-desktop will not work until it is"
        fi
    fi

    if write_if_changed "$LAUNCH_DESKTOP" <<'LAUNCH'
#!/usr/bin/env bash
# Managed by teamviewer-on-wsl -- safe to delete
#
# launch-desktop -- open this WSL Linux desktop in a window on Windows, locally,
# via WSLg + a nested X server (Xephyr). No TeamViewer, no VNC, no network.
#
# This is a SEPARATE desktop session from the one TeamViewer shares: the SAME box
# (same files, same apps), a different login session. It needs WSLg, so it works
# when you start WSL normally (from a logged-in Windows session) -- not when the
# distro runs headless/pre-login. From Windows you can run it directly:
#     wsl -d <distro> launch-desktop      (or:  wsl launch-desktop  for the default)
#
# Optional argument: a window size, e.g.  launch-desktop 1920x1080  (default 1600x900).
# One instance only: a second run replaces the first (multiple nested sessions were
# measured fighting over D-Bus/ICE and dying with 'X connection broken').
set -euo pipefail

self=$(readlink -f "$0" 2>/dev/null || printf '%s\n' "$0")
unit_prefix="launch-desktop"

# True if display $1 is taken: filesystem socket, lock file, or abstract socket
# in the shared network namespace (other distros on this host count too).
display_busy() {
    local n="$1"
    [ -e "/tmp/.X11-unix/X$n" ] && return 0
    [ -e "/tmp/.X$n-lock" ] && return 0
    ss -xl 2>/dev/null | grep -oE '@/tmp/\.X11-unix/X[0-9]+' \
        | grep -qx "@/tmp/.X11-unix/X$n" && return 0
    return 1
}

# Internal mode: actually run Xephyr + the session. Invoked by the outer mode
# via systemd-run --user (or setsid fallback), never by the user directly.
if [ "${1:-}" = "--run" ]; then
    nested="${2:?}"
    size="${3:?}"
    session_cmd="${4:?}"
    log="${5:-/dev/null}"

    # Drop anything inherited from the caller's session that would make the
    # nested desktop attach to the headless one or fight it on D-Bus/ICE.
    unset WAYLAND_DISPLAY SESSION_MANAGER DBUS_SESSION_BUS_ADDRESS
    unset XAUTHORITY XDG_SESSION_ID XDG_SESSION_TYPE XDG_SESSION_CLASS

    # Hide TeamViewer autostart inside THIS session only. The headless :N session
    # still autostarts TeamViewer (needed for incoming connections); the nested
    # local window does not need a second GUI and it was showing up in the log
    # every launch. A private XDG_CONFIG_HOME with Hidden=true wins over the
    # user's ~/.config/autostart.
    #
    # Everything else under ~/.config is symlinked straight in (not just xfce4),
    # so the nested session keeps the user's real GTK theme, Thunar bookmarks,
    # and any other app config instead of silently starting them from scratch --
    # this is meant to be "the same box, a different login", not a stripped-down
    # one. autostart is handled entry-by-entry: every entry except teamviewer's
    # own is symlinked in too, so nothing but TeamViewer's second GUI is hidden.
    cfg="${XDG_CACHE_HOME:-${HOME:-/tmp}/.cache}/launch-desktop-xdg"
    mkdir -p "$cfg/autostart"
    if [ -d "${HOME:-}/.config" ]; then
        for entry in "$HOME/.config"/*; do
            [ -e "$entry" ] || continue
            name=$(basename "$entry")
            [ "$name" = "autostart" ] && continue
            [ -e "$cfg/$name" ] || ln -s "$entry" "$cfg/$name" 2>/dev/null || true
        done
    fi
    if [ -d "${HOME:-}/.config/autostart" ]; then
        for entry in "$HOME/.config/autostart"/*.desktop; do
            [ -e "$entry" ] || continue
            name=$(basename "$entry")
            [ "$name" = "teamviewer.desktop" ] && continue
            ln -sf "$entry" "$cfg/autostart/$name" 2>/dev/null || true
        done
    fi
    printf '%s\n' '[Desktop Entry]' 'Hidden=true' > "$cfg/autostart/teamviewer.desktop"
    export XDG_CONFIG_HOME="$cfg"

    echo "launch-desktop --run: display :$nested size=$size session=$session_cmd" >>"$log"
    echo "launch-desktop --run: starting Xephyr at $(date -Is 2>/dev/null || date)" >>"$log"

    # Xephyr is an X *client* of WSLg (:0) -- that is how the window appears on
    # Windows -- AND an X *server* on :$nested. DISPLAY must be :0 when it
    # starts; setting it to :$nested first was measured to make the socket never
    # appear ('socket /tmp/.X11-unix/X3 never appeared').
    # -noreset: do not kill Xephyr when the last client disconnects (xfce4-session
    # briefly drops the connection during startup on some runs; without this the
    # server exits and the unit dies with 'X connection broken').
    DISPLAY=:0 Xephyr ":$nested" -screen "$size" -resizeable -ac -br -noreset >>"$log" 2>&1 &
    xpid=$!

    # Wait until the socket is actually up (not just sleep 2).
    ready=0
    for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
        if ! kill -0 "$xpid" 2>/dev/null; then
            echo "launch-desktop --run: Xephyr exited early (pid $xpid)" >>"$log"
            exit 1
        fi
        if [ -S "/tmp/.X11-unix/X$nested" ]; then
            ready=1
            break
        fi
        sleep 0.3
    done
    if [ "$ready" -ne 1 ]; then
        echo "launch-desktop --run: socket /tmp/.X11-unix/X$nested never appeared" >>"$log"
        kill "$xpid" 2>/dev/null
        exit 1
    fi
    echo "launch-desktop --run: Xephyr up on :$nested (pid $xpid)" >>"$log"

    # Now point DISPLAY at the nested server for the session itself. Force X11
    # so GTK/Qt don't follow any leaked WAYLAND_DISPLAY. Private session bus so
    # we never touch the caller's (or the headless session's) bus.
    export DISPLAY=":$nested"
    export GDK_BACKEND=x11
    export QT_QPA_PLATFORM=xcb
    export XDG_SESSION_TYPE=x11

    set +e
    if command -v dbus-run-session >/dev/null 2>&1; then
        dbus-run-session -- $session_cmd >>"$log" 2>&1
        rc=$?
    else
        dbus-launch --exit-with-session $session_cmd >>"$log" 2>&1
        rc=$?
    fi
    set -e
    echo "launch-desktop --run: session exited rc=$rc at $(date -Is 2>/dev/null || date)" >>"$log"
    kill "$xpid" 2>/dev/null
    wait "$xpid" 2>/dev/null || true
    # rc=0 is a clean logout; anything else is worth surfacing as unit failure.
    exit "$rc"
fi

command -v Xephyr >/dev/null 2>&1 || {
    echo "launch-desktop: Xephyr is not installed. Run:  sudo apt install xserver-xephyr" >&2
    exit 1
}

size="${1:-1600x900}"

# Reach WSLg's display (:0) so the window lands on the Windows desktop. Set here
# explicitly so this works however it is invoked (including 'wsl launch-desktop').
export DISPLAY="${DISPLAY:-:0}"
# Prefer the real :0 (WSLg). If the caller inherited the headless display, reset.
case "$DISPLAY" in
    :0|:0.*) ;;
    *) export DISPLAY=:0 ;;
esac
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"

log="${XDG_CACHE_HOME:-${HOME:-/tmp}/.cache}/launch-desktop.log"
mkdir -p "$(dirname "$log")" 2>/dev/null || log=/dev/null
# Append, never truncate -- previous failures are how we diagnose "didn't work".
{
    echo ""
    echo "======== launch-desktop $(date -Is 2>/dev/null || date) ========"
    echo "invoked as: $0 $*"
    echo "DISPLAY=$DISPLAY XDG_RUNTIME_DIR=$XDG_RUNTIME_DIR USER=$(id -un 2>/dev/null)"
} >>"$log" 2>/dev/null || true

# WSLg sanity check before doing anything else. Retry for ~12s rather than
# failing on one bad instant, on the chance this invocation itself is what
# nudges a between-sessions WSLg to reinitialize -- cheap either way (zero
# cost when WSLg is already up, since the first check succeeds immediately).
# NOT a demonstrated fix, though: on a real box WSLg was seen unavailable for
# well over 12s more than once, and every time it was confirmed cleared, a
# full restart (wsl --terminate) was what actually did it, not a short wait.
# That remains the one thing observed to reliably work.
wslg_up() {
    { [ -S /tmp/.X11-unix/X0 ] || [ -S /mnt/wslg/.X11-unix/X0 ]; } \
        && DISPLAY=:0 xset q >/dev/null 2>&1
}
wslg_ready=0
for _ in 1 2 3 4 5 6; do
    wslg_up && { wslg_ready=1; break; }
    sleep 2
done
if [ "$wslg_ready" -ne 1 ]; then
    echo "launch-desktop: no WSLg display (:0) after waiting ~12s." >&2
    echo "This distro may be headless/pre-login, or WSLg's own session for it has" >&2
    echo "gone unavailable -- observed on a real box, and a short wait did not" >&2
    echo "reliably clear it. Restart the distribution:" >&2
    echo "wsl --terminate <this-distro> (from Windows), then try again. If this" >&2
    echo "distro genuinely has no WSLg, reach the desktop with TeamViewer instead." >&2
    echo "launch-desktop: abort: no WSLg :0 after retry" >>"$log"
    exit 1
fi

# 'is-system-running' exits non-zero for ANY state that is not exactly
# "running" -- including "degraded", which just means some unrelated user unit
# failed once and is common/benign. Gating on its exit code alone silently
# fell back to setsid, which the comment above (survives wsl.exe one-shots)
# says is NOT enough -- so a single unrelated failed unit was enough to make
# launch-desktop quietly less reliable. "running" and "degraded" both mean the
# manager itself is up and can accept new units; that is all this needs.
have_user_systemd=0
if [ -S "${XDG_RUNTIME_DIR}/systemd/private" ]; then
    user_systemd_state=$(systemctl --user is-system-running 2>/dev/null) || true
    case "$user_systemd_state" in
        running|degraded) have_user_systemd=1 ;;
    esac
fi

# Single instance: stop every previous launch-desktop unit AND any stray Xephyr
# we started. Multiple nested sessions were measured killing each other
# (journal: start x4 -> 'X connection to :3 broken' -> both exit 1).
if [ "$have_user_systemd" -eq 1 ]; then
    # list-units is empty for collected (already-gone) units; match by name pattern.
    existing=$(systemctl --user list-units --all --no-legend "${unit_prefix}-x*.service" 2>/dev/null \
        | awk '{print $1}')
    for u in $existing; do
        echo "launch-desktop: stopping previous $u" >>"$log"
        systemctl --user stop "$u" >/dev/null 2>&1 || true
    done
fi
# Strays from a setsid fallback or a killed unit that left Xephyr behind.
if pgrep -x Xephyr >/dev/null 2>&1; then
    echo "launch-desktop: killing leftover Xephyr process(es)" >>"$log"
    pkill -x Xephyr 2>/dev/null || true
    sleep 0.5
fi

# A free nested display number: not :0 (WSLg) and not the headless desktop's.
# Display numbers are shared across distros (abstract sockets in one network
# namespace), so check the filesystem sockets, the lock files, AND the abstract
# sockets -- exactly as the desktop setup derives its own number.
nested=1
while display_busy "$nested"; do nested=$((nested + 1)); done

# The desktop session to run inside. Prefer XFCE (what the scripts install);
# otherwise take the first installed X session's launch command.
if command -v startxfce4 >/dev/null 2>&1; then
    session_cmd=startxfce4
else
    sess_file=$(ls /usr/share/xsessions/*.desktop 2>/dev/null | head -1) || true
    session_cmd=$(awk '/^Exec=/{sub(/^Exec=/,"");print;exit}' "${sess_file:-/dev/null}" 2>/dev/null) || true
    [ -n "${session_cmd:-}" ] || { echo "launch-desktop: no desktop session found to launch." >&2; exit 1; }
fi

echo "launch-desktop: opening the Linux desktop in a window on Windows (display :$nested)."
echo "A window should appear shortly. Close it (its X button), or run 'pkill -x Xephyr',"
echo "to stop it. If nothing appears, this distribution is headless / pre-login (no WSLg)"
echo "-- reach the desktop with TeamViewer instead. Session output goes to $log."

# Run the nested server + desktop OUTSIDE this process tree. Plain 'setsid ... &'
# is NOT enough for 'wsl.exe launch-desktop' from Windows: wsl.exe tears down the
# whole one-shot cgroup when the invoking bash exits, which kills the backgrounded
# Xephyr a second later (measured: weston sees the window, then it is gone; the
# log ends with 'Name org.xfce.Panel lost on the message dbus'). systemd --user
# is outside that cgroup, so the session survives. Fall back to setsid only when
# there is no user bus (rare: non-systemd, or a bare chroot).
started=0
if [ "$have_user_systemd" -eq 1 ]; then
    unit="${unit_prefix}-x${nested}.service"
    # --collect: transient unit disappears when the session ends (window closed).
    # StandardOutput/Error go to the log file (a shell redirect on systemd-run
    # only captures systemd-run itself, not the service).
    # TimeoutStopSec=5: our own cleanup below only kills Xephyr, not every helper
    # xfce4-session spawns (at-spi-bus-launcher survives it). systemd's default
    # 90s stop timeout then makes the NEXT launch-desktop -- which stops this
    # unit before starting a new one -- block for up to 90s on a stray process.
    # Measured: closing the window, relaunching, and waiting 2 minutes for it to
    # reappear was systemd patiently SIGTERM-then-90s-waiting on one leftover
    # process. A short timeout lets the cgroup kill (SIGKILL) finish in seconds.
    if systemd-run --user --collect --quiet \
        --unit="$unit" \
        --working-directory="${HOME:-/}" \
        --property=StandardOutput="append:${log}" \
        --property=StandardError="append:${log}" \
        --property=TimeoutStopSec=5 \
        --setenv=DISPLAY="$DISPLAY" \
        --setenv=XDG_RUNTIME_DIR="$XDG_RUNTIME_DIR" \
        --setenv=HOME="${HOME:-/}" \
        --setenv=XDG_CACHE_HOME="${XDG_CACHE_HOME:-${HOME:-/tmp}/.cache}" \
        "$self" --run "$nested" "$size" "$session_cmd" "$log"
    then
        started=1
        echo "launch-desktop: started via systemd --user unit $unit" >>"$log"
    else
        echo "launch-desktop: systemd --user start failed; falling back to setsid." >>"$log"
    fi
fi
if [ "$started" -eq 0 ]; then
    setsid "$self" --run "$nested" "$size" "$session_cmd" "$log" >>"$log" 2>&1 </dev/null &
    echo "launch-desktop: started via setsid pid $!" >>"$log"
fi

# Brief readiness wait so 'didn't work' is reported HERE, not silently later.
# Probe the NESTED display specifically -- a plain 'pgrep xfce4-session' would
# match the headless session on :1 and lie about success.
ok_ready=0
for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do
    if pgrep -x Xephyr >/dev/null 2>&1 \
        && [ -S "/tmp/.X11-unix/X$nested" ] \
        && DISPLAY=":$nested" xdpyinfo >/dev/null 2>&1; then
        # Prefer a real WM on the nested display; fall back to 'server answers'.
        if DISPLAY=":$nested" xprop -root _NET_SUPPORTING_WM_CHECK 2>/dev/null \
                | grep -q 'window id'; then
            ok_ready=2
            break
        fi
        ok_ready=1
    fi
    sleep 0.5
done
if [ "$ok_ready" -ge 1 ]; then
    if [ "$ok_ready" -eq 2 ]; then
        echo "launch-desktop: ready on :$nested (window manager up)."
    else
        echo "launch-desktop: Xephyr is up on :$nested (desktop still starting)."
    fi
    echo "launch-desktop: ready on :$nested (level $ok_ready)" >>"$log"
else
    echo "launch-desktop: failed -- no nested desktop on :$nested. Last log lines:" >&2
    tail -25 "$log" 2>/dev/null | sed 's/^/  /' >&2 || true
    echo "launch-desktop: full log: $log" >&2
    echo "launch-desktop: not ready after wait" >>"$log"
    exit 1
fi
LAUNCH
    then
        chmod 0755 "$LAUNCH_DESKTOP"
        ok "installed the launch-desktop command ($LAUNCH_DESKTOP)"
    else
        chmod 0755 "$LAUNCH_DESKTOP"
        ok "launch-desktop already installed"
    fi

    if write_if_changed "$DESKTOP_MOTD" <<'MOTD'
#!/bin/sh
# Managed by teamviewer-on-wsl -- safe to delete
command -v launch-desktop >/dev/null 2>&1 || exit 0
printf '\n Open this desktop locally on Windows:  launch-desktop\n'
MOTD
    then
        chmod 0755 "$DESKTOP_MOTD"
        ok "added the launch-desktop hint to the CLI welcome banner"
    else
        chmod 0755 "$DESKTOP_MOTD"
        ok "launch-desktop banner hint already configured"
    fi
}

# --- teamviewer (only if installed) -----------------------------------------

# Everything TeamViewer needs BEYOND the package itself, so that a box with no
# other desktop access works whether TeamViewer was installed by
# 2-setup-teamviewer.sh or by hand. All discovered by driving a real incoming
# connection -- see docs/DESIGN-NOTES.md. Defined once here; script 2 calls this
# via --configure-teamviewer rather than duplicating any of it.
configure_teamviewer() {
    step "TeamViewer configuration"

    if [ ! -d "$TV_DIR" ]; then
        skip "TeamViewer is not installed -- nothing to configure"
        info "install it with ./2-setup-teamviewer.sh, or by hand, then re-run this"
        return
    fi

    # 1. TeamViewer_Desktop links libwayland-server0, which the package does not
    #    declare. A hand `dpkg -i` would miss it; without it the Desktop process
    #    dies exit 127 on connect.
    if ! ldconfig -p 2>/dev/null | grep -q 'libwayland-server\.so\.0'; then
        info "installing libwayland-server0 (TeamViewer_Desktop needs it)"
        DEBIAN_FRONTEND=noninteractive apt-get install -y libwayland-server0 >/dev/null 2>&1 \
            && ok "libwayland-server0 installed" \
            || warn "could not install libwayland-server0 -- connections may fail with exit 127"
    else
        ok "libwayland-server0 present"
    fi

    # The daemon creates global.conf on first start. Make sure it has run once
    # before we try to write the EULA flag into that file.
    if [ ! -f "$TV_GLOBAL_CONF" ]; then
        systemctl start teamviewerd >/dev/null 2>&1 || true
        local _i
        for _i in 1 2 3 4 5 6 7 8; do
            [ -f "$TV_GLOBAL_CONF" ] && break
            sleep 1
        done
    fi

    # 2. EULA. Until accepted, incoming connections are denied "because TeamViewer
    #    is not visible". `teamviewer license accept` segfaults on 15.79.4, so
    #    write the flag directly with the daemon stopped (it rewrites on exit).
    #    This is accepting a third-party licence on the user's behalf -- ask,
    #    unless -y was given (script 2 already got consent and passes -y down).
    if [ -f "$TV_GLOBAL_CONF" ] && grep -q 'EulaAccepted' "$TV_GLOBAL_CONF"; then
        ok "EULA already accepted"
    else
        local accept=0
        if [ "$ASSUME_YES" -eq 1 ]; then
            accept=1
        elif [ -t 0 ]; then
            say "  TeamViewer refuses every connection until its EULA is accepted."
            say "  This will record acceptance on your behalf:"
            say "    https://www.teamviewer.com/en/eula/"
            local ans=""
            printf '  Accept TeamViewer EULA? [y/N] '
            read -r ans || ans=""
            case "$ans" in y|Y|yes|YES|Yes) accept=1 ;; esac
        else
            warn "not a terminal and -y not given -- leaving EULA unaccepted"
            warn "Re-run with -y to accept, or accept from the TeamViewer GUI"
        fi
        if [ "$accept" -eq 1 ] && [ -f "$TV_GLOBAL_CONF" ]; then
            # Write the flag with the daemon LEFT RUNNING. Stopping it here was
            # aborting a mid-flight registration (log: IdentifyRequest ID=0, then
            # the stop, then a fresh start that had to re-identify) and made
            # script 2's ID wait time out even though the ID landed a second
            # later. The running daemon re-reads global.conf; measured working
            # without a bounce on 15.79.4.
            if ! grep -q 'EulaAccepted' "$TV_GLOBAL_CONF"; then
                printf '[int32] EulaAccepted = 1\n' >> "$TV_GLOBAL_CONF"
            fi
            if grep -q 'EulaAccepted' "$TV_GLOBAL_CONF" 2>/dev/null; then
                ok "EulaAccepted recorded"
            else
                warn "could not write EulaAccepted -- start teamviewerd once, then re-run"
            fi
        elif [ "$accept" -eq 0 ]; then
            warn "EULA not accepted -- incoming connections will be denied until it is"
        else
            warn "$TV_GLOBAL_CONF not present yet -- start teamviewerd once, then re-run"
        fi
    fi

    systemctl enable teamviewerd >/dev/null 2>&1 || true
    if [ "$(systemctl is-failed teamviewerd 2>/dev/null)" = failed ]; then
        systemctl reset-failed teamviewerd 2>/dev/null || true
    fi
    # Start only if not already running -- never restart here. A restart aborts
    # registration the same way the EULA bounce above used to.
    if ! systemctl is-active teamviewerd >/dev/null 2>&1; then
        systemctl start teamviewerd >/dev/null 2>&1 || true
    fi

    # Surface the TeamViewer ID in this distribution's CLI welcome banner (next to
    # the usual system info), with the password command -- a headless box you reach
    # over TeamViewer still gets opened at its own CLI now and then. The banner
    # script reads the ID from the daemon's config at display time, so it is right
    # even before teamviewerd has registered. Generalized and best-effort: if it
    # cannot find a plausible ID it prints nothing rather than guess.
    if write_if_changed "$TV_MOTD" <<'MOTD'
#!/bin/sh
# Managed by teamviewer-on-wsl -- safe to delete
# Adds the TeamViewer ID + password hint to the login banner. Best-effort: read
# the ID from global.conf; if that key is missing (it is not always present), ask
# the daemon via 'teamviewer info'; print nothing if neither yields an ID.
# timeout on the daemon call: this runs on EVERY login, so a slow/unresponsive
# daemon must not be able to hang the welcome banner.
id=$(grep -aiE 'ClientID' /etc/teamviewer/global.conf 2>/dev/null | grep -oE '[0-9]{6,12}' | head -1)
[ -n "$id" ] || id=$(timeout 3 teamviewer info 2>/dev/null | sed 's/\x1b\[[0-9;]*m//g' | grep -i 'TeamViewer ID' | grep -oE '[0-9]{6,12}' | head -1)
[ -n "$id" ] || exit 0
printf '\n TeamViewer ID: %s\n' "$id"
printf " Change the TeamViewer password:  sudo teamviewer passwd '<new-password>'\n"
MOTD
    then
        chmod 0755 "$TV_MOTD"
        ok "added the TeamViewer ID to this distribution's CLI welcome banner"
    else
        chmod 0755 "$TV_MOTD"
        ok "CLI welcome-banner TeamViewer ID already configured"
    fi

    # 3. The GUI must run in the desktop session or the visibility check times out
    #    and every connection is denied. Autostart it, delayed so the session has
    #    settled, and seed MinimizeToTray so it does not sit over the shared
    #    desktop.
    local user home
    user=$(derive_autologin_user) || true
    if [ -z "${user:-}" ]; then
        warn "no desktop user known -- cannot install the TeamViewer GUI autostart."
        warn "Incoming connections will be denied as 'TeamViewer not visible'."
        return
    fi
    home=$(getent passwd "$user" | cut -d: -f6)

    install -d -o "$user" -g "$user" -m 700 "$home/.config/autostart"
    TV_AUTOSTART="$home/.config/autostart/teamviewer.desktop"
    if write_if_changed "$TV_AUTOSTART" <<DESK
[Desktop Entry]
$MARKER
Type=Application
Name=TeamViewer
Exec=/usr/bin/teamviewer
X-GNOME-Autostart-Delay=6
X-GNOME-Autostart-enabled=true
NoDisplay=true
DESK
    then
        ok "GUI autostart installed for '$user' (delayed, hidden)"
    else
        ok "GUI autostart already configured for '$user'"
    fi
    chown "$user:$user" "$home/.config/autostart/teamviewer.desktop"

    # Seed MinimizeToTray so the window does not cover the shared desktop.
    # Only if there is no client.conf yet -- never rewrite the user's own.
    local cc="$home/.config/teamviewer/client.conf"
    if [ ! -f "$cc" ]; then
        install -d -o "$user" -g "$user" -m 700 "$home/.config/teamviewer"
        printf 'TeamViewer User Settings\n\n[int32] MinimizeToTray = 1\n' > "$cc"
        chown "$user:$user" "$cc"
        ok "seeded MinimizeToTray=1"
    fi

    info "the GUI starts with the desktop session -- restart the distribution"
    info "(wsl --terminate <distro>) for a fully unattended, ready-on-boot state"
}

# --- verify -----------------------------------------------------------------

# The whole point of this repo is that the failure looks like nothing, so
# verification has to name WHICH gate failed rather than say yes or no.
verify() {
    local rc=0 display sock sess class fbwarn=0

    step "Verify"

    if [ "$(systemd-detect-virt 2>/dev/null)" = wsl ] || [ -d /mnt/wslg ]; then
        ok "running under WSL"
    else
        fail "not WSL -- nothing in this repo applies"; return 1
    fi

    if ! is_mountpoint; then
        info "$X11_DIR is not a mount point (WSLg not sharing it) -- fix is a no-op here"
    elif mount_is_ro; then
        fail "GATE 1: $X11_DIR is READ-ONLY."
        fail "        The X server cannot create its socket file, so TeamViewer"
        fail "        will refuse. Run this script without --verify."
        rc=1
    else
        ok "GATE 1: $X11_DIR is read-write"
    fi

    if [ -f "$UNIT" ] && systemctl is-enabled x11-unix-rw.service >/dev/null 2>&1; then
        ok "GATE 2: remount unit installed and enabled (survives a restart)"
    else
        fail "GATE 2: remount unit missing or disabled -- the fix will not survive"
        fail "        'wsl --terminate'. Run this script without --verify."
        rc=1
    fi

    display=$(running_x_display) || true
    if [ -n "${display:-}" ]; then
        ok "GATE 3: an X session is running on ${display}"
    else
        fail "GATE 3: no X session found on seat0."
        fail "        TeamViewer has nothing to share. Check: systemctl status lightdm"
        rc=1
        display=""
    fi

    # The actual bug. Note we stat the FILE -- we do NOT use 'DISPLAY=unix:N
    # xdpyinfo', which looks like it tests this and does not: libX11 falls back
    # to the abstract socket and reports success on a machine TeamViewer refuses.
    if [ -n "$display" ]; then
        sock="$X11_DIR/X${display#:}"
        if [ -S "$sock" ]; then
            ok "GATE 4: socket FILE $sock exists -- this is what TeamViewer stats"
        else
            fail "GATE 4: socket file $sock is MISSING."
            fail "        This is the exact condition that makes TeamViewer say"
            fail "        'On your partner's side screen sharing is currently not"
            fail "        possible'. The X server started before the remount."
            fail "        Restart the display manager, or restart the distribution."
            rc=1
        fi
    fi

    sess=$(loginctl list-sessions --no-legend 2>/dev/null | awk '$4=="seat0"||$3=="seat0"{print $1; exit}') || true
    if [ -n "${sess:-}" ]; then
        class=$(loginctl show-session "$sess" -p Class --value 2>/dev/null) || true
        if [ "$class" = user ]; then
            ok "GATE 5: seat0 session is Class=user (not a greeter)"
        else
            fail "GATE 5: seat0 session is Class=$class, not a user session."
            fail "        TeamViewer will report a greeter and refuse to share."
            fail "        Configure autologin -- this script does that for lightdm."
            rc=1
        fi
    else
        fail "GATE 5: no seat0 session at all"
        rc=1
    fi

    if [ -e /dev/fb0 ]; then
        fail "GATE 6: /dev/fb0 exists."
        fail "        TeamViewer can enumerate a console framebuffer as a separate"
        fail "        root-owned session and share THAT instead of your desktop --"
        fail "        you would see a text console remotely, or a refusal."
        fail "        This happens when Xorg drives a DRM device. Switching to the"
        fail "        dummy driver avoids it by construction; this repo does not"
        fail "        delete device nodes for you."
        fbwarn=1
        rc=1
    else
        ok "GATE 6: no /dev/fb0 (dummy driver leaves no framebuffer to confuse it)"
    fi

    # Gates 1-5 can all pass while the remote view is an empty grey rectangle,
    # because a session can start with no window manager at all. Ask the X
    # server itself, EWMH-style, so this works whatever WM is in use.
    if [ -n "${sess:-}" ] && command -v xprop >/dev/null 2>&1; then
        local suser sdisp sauth shome
        # The session Leader is the display manager and carries no DISPLAY, so
        # take the display from logind and the cookie from the user's home,
        # which is where lightdm puts it.
        suser=$(loginctl show-session "$sess" -p Name --value 2>/dev/null) || true
        sdisp=$(loginctl show-session "$sess" -p Display --value 2>/dev/null) || true
        if [ -n "${suser:-}" ]; then
            shome=$(getent passwd "$suser" | cut -d: -f6) || true
            [ -n "${shome:-}" ] && [ -f "$shome/.Xauthority" ] && sauth="$shome/.Xauthority"
        fi
        if [ -n "${sdisp:-}" ] && [ -n "${suser:-}" ]; then
            # A desktop that has only just started has not claimed the EWMH
            # property yet, so retry rather than report a WM that is merely slow.
            local wm_ok=0 try
            for try in 1 2 3 4 5 6 7 8 9 10; do
                if sudo -u "$suser" env DISPLAY="$sdisp" ${sauth:+XAUTHORITY="$sauth"} \
                     xprop -root _NET_SUPPORTING_WM_CHECK 2>/dev/null | grep -q 'window id'; then
                    wm_ok=1
                    break
                fi
                sleep 2
            done
            if [ "$wm_ok" -eq 1 ]; then
                ok "GATE 7: a window manager is running on $sdisp"
            else
                fail "GATE 7: no window manager is running on $sdisp."
                fail "        The session exists, so every check above passes, but the"
                fail "        remote view would be an empty desktop with no windows."
                fail "        On WSL the usual cause is WSLg's WAYLAND_DISPLAY leaking"
                fail "        in, making GTK apps try Wayland: 'cannot open display:"
                fail "        wayland-0'. Run this script without --verify to install"
                fail "        the X11 session hook."
                rc=1
            fi
        else
            info "GATE 7: could not read the session environment -- skipped"
        fi
    fi

    if command -v teamviewer >/dev/null 2>&1 || [ -d /opt/teamviewer ]; then
        if systemctl is-active teamviewerd >/dev/null 2>&1; then
            ok "TeamViewer is installed and teamviewerd is running"
        else
            info "TeamViewer is installed but teamviewerd is not running"
        fi
    else
        info "TeamViewer is not installed -- see ./2-setup-teamviewer.sh, or install it yourself"
    fi

    [ "$fbwarn" -eq 1 ] && say ""
    if [ "$rc" -eq 0 ]; then
        say ""
        say "All gates pass. If TeamViewer still refuses, the cause is NOT the one"
        say "this repo documents -- please open an issue with your logs."
    else
        say ""
        say "At least one gate failed -- see FAIL lines above."
    fi
    return "$rc"
}

# --- uninstall --------------------------------------------------------------

uninstall() {
    local f removed=0

    # Reverse the install chain. 2-setup-teamviewer.sh runs THIS script to put
    # the desktop underneath TeamViewer; uninstall unwinds the other way -- take
    # TeamViewer off first (via its own --uninstall), then the desktop and fix.
    if [ -x "$SETUP_TV_SCRIPT" ] && { [ -d "$TV_DIR" ] || command -v teamviewer >/dev/null 2>&1; }; then
        step "Removing TeamViewer first (running 2-setup-teamviewer.sh --uninstall)"
        "$SETUP_TV_SCRIPT" --uninstall
    fi

    step "Removing the desktop setup and the screen-sharing fix"

    # The remount service is owned by fix-screen-sharing.sh; let it remove it.
    if [ -x "$FIX_SCRIPT" ]; then
        "$FIX_SCRIPT" --uninstall
        removed=1
    elif is_ours "$UNIT"; then
        systemctl disable x11-unix-rw.service >/dev/null 2>&1 || true
        rm -f "$UNIT"; systemctl daemon-reload
        ok "removed x11-unix-rw.service"
        removed=1
    fi

    for f in "$LIGHTDM_DISPLAY_CONF" "$LIGHTDM_AUTOLOGIN_CONF" "$XORG_DUMMY_CONF" "$XSESSION_HOOK" "$TV_MOTD" "$LAUNCH_DESKTOP" "$DESKTOP_MOTD"; do
        if is_ours "$f"; then
            rm -f "$f"
            ok "removed $f"
            removed=1
        elif [ -f "$f" ]; then
            skip "$f was not created by this script -- left alone"
        fi
    done

    # TeamViewer GUI autostart, in the desktop user's home (marker-tagged).
    local user home
    user=$(derive_autologin_user) || true
    if [ -n "${user:-}" ]; then
        home=$(getent passwd "$user" | cut -d: -f6)
        if is_ours "$home/.config/autostart/teamviewer.desktop"; then
            rm -f "$home/.config/autostart/teamviewer.desktop"
            ok "removed TeamViewer GUI autostart for '$user'"
            removed=1
        fi
    fi

    [ "$removed" -eq 0 ] && info "nothing to remove"

    # Stop the display manager before purging its packages, or apt will try to
    # stop it mid-purge and leave a half-dead seat0 session behind.
    if [ "$PURGE" -eq 1 ]; then
        step "Purging the desktop packages this script installs"
        if systemctl is-active lightdm >/dev/null 2>&1; then
            info "stopping lightdm"
            systemctl stop lightdm >/dev/null 2>&1 || true
        fi
        systemctl disable lightdm >/dev/null 2>&1 || true
        # Only purge packages THIS SCRIPT installed (DESKTOP_PKGS_FLAG /
        # XEPHYR_FLAG, written by install_desktop() / configure_local_launcher()
        # the one time they actually ran apt-get). "currently installed" is NOT
        # the same thing -- a desktop that pre-dates this script (the
        # desktop_installed()-skips-install case, explicitly supported) must
        # never be purged just because its packages happen to match this list.
        local installed=() p
        if [ -f "$DESKTOP_PKGS_FLAG" ]; then
            for p in "${DESKTOP_PKGS[@]}"; do
                dpkg -s "$p" >/dev/null 2>&1 && installed+=("$p")
            done
        else
            info "the desktop was not installed by this script -- leaving it alone"
        fi
        if [ -f "$XEPHYR_FLAG" ] && dpkg -s xserver-xephyr >/dev/null 2>&1; then
            installed+=(xserver-xephyr)
        fi
        if [ "${#installed[@]}" -gt 0 ]; then
            DEBIAN_FRONTEND=noninteractive apt-get purge -y "${installed[@]}" \
                && ok "purged ${#installed[@]} desktop packages" \
                || warn "apt-get purge reported a problem -- check: dpkg -l xfce4 lightdm"
            DEBIAN_FRONTEND=noninteractive apt-get autoremove -y >/dev/null 2>&1 || true
            ok "autoremove done"
        else
            info "none of the desktop packages were installed by this script -- nothing to purge"
        fi
        rm -f "$DESKTOP_PKGS_FLAG" "$XEPHYR_FLAG"
        # A partial earlier purge can leave session files behind even after the
        # packages are gone. Drop any we know are ours so desktop_installed() is
        # honest on the next run.
        if [ -d /usr/share/xsessions ]; then
            local leftover
            leftover=$(ls /usr/share/xsessions/*.desktop 2>/dev/null || true)
            if [ -n "$leftover" ] && ! desktop_installed; then
                info "clearing leftover session files under /usr/share/xsessions"
                rm -f /usr/share/xsessions/*.desktop
            fi
        fi
    fi

    say ""
    say "Left in place on purpose: $([ -n "${user:-}" ] && echo "$user's" || echo "the user's") ~/.config/teamviewer settings"
    say "(TeamViewer's own, plus the one-line MinimizeToTray seed this may have added)."
    if [ "$PURGE" -eq 0 ]; then
        say "The desktop PACKAGES were not removed -- uninstalling a desktop someone"
        say "may be using is not a script's default call. To remove them too:"
        say "  sudo ./1-setup-wsl-desktop.sh --uninstall --purge"
        say ""
        say "This removed CONFIG only -- lightdm, the X server, and TeamViewer (if it"
        say "was up) are still running exactly as they were a moment ago, so --verify"
        say "run right now will still show most gates passing; that is expected, not"
        say "a bug. GATE 2 (the remount unit) is the one that reflects the uninstall"
        say "immediately, because it checks a file, not a running process. Restart the"
        say "distribution (wsl --terminate) for every gate to reflect this."
    fi
}

# --- main -------------------------------------------------------------------

while [ $# -gt 0 ]; do
    case "$1" in
        --verify)                MODE=verify ;;
        --uninstall)             MODE=uninstall ;;
        --purge)                 PURGE=1 ;;
        --configure-teamviewer)  MODE=configure_tv ;;
        --user)                  AUTOLOGIN_USER="${2:-}"; shift ;;
        -y|--yes)                ASSUME_YES=1 ;;
        -h|--help)               usage ;;
        *)                       die "unknown option: $1 (try --help)" ;;
    esac
    shift
done

case "$MODE" in
    verify)
        [ "$(id -u)" -eq 0 ] || die "run as root (sudo $0 --verify)"
        verify
        ;;
    uninstall)
        preflight
        uninstall
        ;;
    configure_tv)
        # Called by 2-setup-teamviewer.sh after it has installed the package
        # and already obtained EULA consent (-y). Does not touch the desktop.
        preflight
        configure_teamviewer
        ;;
    apply)
        preflight
        say "teamviewer-on-wsl -- setting up a WSL desktop"
        apply_fix
        install_desktop
        configure_xorg
        configure_session_backend
        configure_lightdm
        configure_local_launcher
        configure_teamviewer
        verify || true
        say ""
        if [ ! -d "$TV_DIR" ]; then
            say "Next: sudo ./2-setup-teamviewer.sh   -- installs TeamViewer on top"
            say "(or install it yourself, then re-run this to configure it headless)."
        else
            say "Set a password for unattended access (with the daemon running), or"
            say "re-run ./2-setup-teamviewer.sh which sets a random one and prints it:"
            say "    sudo teamviewer passwd 'your-password'"
            say "Use a strong one -- TeamViewer rejects weak passwords with"
            say "'validation failed [E14]' (mix upper and lower case with digits"
            say "or punctuation)."
        fi
        say ""
        distro="$(derive_distro)"
        say "Open this desktop in a window on Windows -- local, no TeamViewer needed:"
        say "    launch-desktop                     -- from inside this WSL shell"
        say "    wsl -d $distro launch-desktop      -- from Windows (make a shortcut to this)"
        say "    wsl launch-desktop                 -- from Windows, if $distro is your default distro"
        ;;
esac
