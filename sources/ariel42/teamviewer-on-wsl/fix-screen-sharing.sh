#!/usr/bin/env bash
#
# teamviewer-on-wsl -- the screen-sharing fix, on its own.
#
# For a box that ALREADY has a working desktop and TeamViewer, but where an
# incoming connection is refused with:
#
#   On your partner's side screen sharing is currently not possible
#   ScreenPlatformInterface is not (yet) able to run
#   Session is not ready for screen sharing ... Errorcode=2
#
# WSLg mounts /tmp/.X11-unix into the distribution READ-ONLY, so the X server
# cannot create its socket FILE, and TeamViewer_Desktop stat()s that file before
# it will share. This installs a boot-ordered service that remounts the directory
# read-write BEFORE any X server starts, so Xorg creates the file itself. See
# docs/DISCOVERY.md.
#
# A boot-ordered systemd unit, not a one-off `mount`, because ordering is the
# whole trick: the remount has to win the race against the X server every boot.
#
# Setting up a WSL desktop from scratch? Use ./1-setup-wsl-desktop.sh instead --
# it applies this fix and everything else a headless desktop needs.
#
#   sudo ./fix-screen-sharing.sh              apply
#   sudo ./fix-screen-sharing.sh --verify     report state, change nothing
#   sudo ./fix-screen-sharing.sh --uninstall  remove the service
#
set -euo pipefail

MARKER='# Managed by teamviewer-on-wsl -- safe to delete'
UNIT=/etc/systemd/system/x11-unix-rw.service
X11_DIR=/tmp/.X11-unix
MODE=apply

say()  { printf '%s\n' "$*"; }
step() { printf '\n== %s\n' "$*"; }
ok()   { printf '  ok      %s\n' "$*"; }
info() { printf '  ..      %s\n' "$*"; }
fail() { printf '  FAIL    %s\n' "$*"; }
warn() { printf '  WARN    %s\n' "$*"; }
die()  { printf '\nerror: %s\n' "$*" >&2; exit 1; }

is_ours()       { [ -f "$1" ] && head -3 "$1" 2>/dev/null | grep -qF "$MARKER"; }
mount_is_ro()   { findmnt -no OPTIONS "$X11_DIR" 2>/dev/null | grep -q '^ro'; }
is_mountpoint() { findmnt -no TARGET "$X11_DIR" >/dev/null 2>&1; }

running_x_display() {
    local s
    for s in $(loginctl list-sessions --no-legend 2>/dev/null | awk '{print $1}'); do
        if [ "$(loginctl show-session "$s" -p Type --value 2>/dev/null)" = x11 ]; then
            loginctl show-session "$s" -p Display --value 2>/dev/null
            return 0
        fi
    done
    return 1
}

preflight() {
    [ "$(id -u)" -eq 0 ] || die "run as root (sudo $0)"
    [ "$(systemd-detect-virt 2>/dev/null)" = wsl ] || [ -d /mnt/wslg ] \
        || die "this does not look like WSL. Nothing here applies elsewhere."
    [ "$(ps -p 1 -o comm=)" = systemd ] \
        || die "systemd is not PID 1. Set '[boot] systemd=true' in /etc/wsl.conf,
       run 'wsl --terminate <distro>' from Windows, and try again."
}

apply() {
    step "Make $X11_DIR writable before any X server starts"

    if ! is_mountpoint; then
        warn "$X11_DIR is not a mount point -- WSLg is not sharing its socket"
        warn "directory here, so there is nothing to remount and this is a no-op."
    elif ! mount_is_ro; then
        info "$X11_DIR is already read-write"
    else
        info "$X11_DIR is read-only -- this is the bug"
    fi

    # Ordering, and why it is not "Before=lightdm.service":
    # WSL's /init creates this mount before it execs systemd, so the earliest unit
    # systemd can run already sees it. sysinit.target precedes basic.target, and
    # every normal service is implicitly After=basic.target -- so this beats
    # lightdm, gdm3, sddm and xrdp alike without naming any of them, and beats
    # startx trivially. Measured landing ~20 ms into boot.
    local changed=0
    write_unit || changed=1
    [ "$changed" -eq 1 ] && systemctl daemon-reload
    systemctl enable x11-unix-rw.service >/dev/null 2>&1
    if [ "$changed" -eq 1 ]; then ok "installed and enabled x11-unix-rw.service"
    else                          ok "x11-unix-rw.service already installed and enabled"; fi

    if is_mountpoint && mount_is_ro; then
        mount -o remount,rw "$X11_DIR"
        ok "remounted read-write now (so you need not restart the distribution)"
    fi
}

# Writes the unit; returns 0 if unchanged, 1 if it changed.
write_unit() {
    local tmp; tmp=$(mktemp)
    cat > "$tmp" <<EOF
[Unit]
$MARKER
Description=Make /tmp/.X11-unix writable before any X server starts (WSLg mounts it read-only)
Documentation=https://github.com/ariel42/teamviewer-on-wsl
DefaultDependencies=no
After=systemd-remount-fs.service
Before=sysinit.target
ConditionVirtualization=wsl

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/sh -c 'if findmnt -no OPTIONS /tmp/.X11-unix 2>/dev/null | grep -q "^ro"; then mount -o remount,rw /tmp/.X11-unix; fi'

[Install]
WantedBy=sysinit.target
EOF
    if [ -f "$UNIT" ] && cmp -s "$tmp" "$UNIT"; then rm -f "$tmp"; return 0; fi
    cp "$tmp" "$UNIT"; rm -f "$tmp"; return 1
}

verify() {
    local rc=0 display sock
    step "Verify"

    if is_mountpoint && mount_is_ro; then
        fail "GATE 1: $X11_DIR is READ-ONLY -- the X server cannot create its"
        fail "        socket file, so TeamViewer will refuse. Apply the fix."
        rc=1
    elif ! is_mountpoint; then
        info "$X11_DIR is not a mount point (WSLg not sharing it) -- fix is a no-op here"
    else
        ok "GATE 1: $X11_DIR is read-write"
    fi

    if [ -f "$UNIT" ] && systemctl is-enabled x11-unix-rw.service >/dev/null 2>&1; then
        ok "GATE 2: remount service installed and enabled (survives a restart)"
    else
        fail "GATE 2: remount service missing or disabled -- the fix will not"
        fail "        survive 'wsl --terminate'. Apply the fix."
        rc=1
    fi

    if display=$(running_x_display); then
        sock="$X11_DIR/X${display#:}"
        if [ -S "$sock" ]; then
            ok "GATE 3: socket FILE $sock exists -- this is what TeamViewer stats"
        else
            fail "GATE 3: socket file $sock is MISSING on the running display."
            fail "        Restart the display manager, or restart the distribution,"
            fail "        so the X server starts after the remount."
            rc=1
        fi
    else
        info "no X session running -- cannot check the socket file"
        info "(for a full desktop check, use ./1-setup-wsl-desktop.sh --verify)"
    fi

    say ""
    if [ "$rc" -eq 0 ]; then say "The screen-sharing fix is in place."
    else                     say "See FAIL lines above."; fi
    return "$rc"
}

uninstall() {
    step "Remove the remount service"
    if is_ours "$UNIT"; then
        systemctl disable x11-unix-rw.service >/dev/null 2>&1 || true
        rm -f "$UNIT"
        systemctl daemon-reload
        ok "removed x11-unix-rw.service"
    elif [ -f "$UNIT" ]; then
        info "$UNIT was not created by this tool -- left alone"
    else
        info "nothing to remove"
    fi
    say ""
    say "The mount stays read-write until the distribution restarts."
}

while [ $# -gt 0 ]; do
    case "$1" in
        --verify)    MODE=verify ;;
        --uninstall) MODE=uninstall ;;
        -h|--help)   sed -n '2,27p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *)           die "unknown option: $1 (try --help)" ;;
    esac
    shift
done

case "$MODE" in
    verify)    [ "$(id -u)" -eq 0 ] || die "run as root (sudo $0 --verify)"; verify ;;
    uninstall) preflight; uninstall ;;
    apply)     preflight; apply; verify || true ;;
esac
