#!/usr/bin/env bash
#
# teamviewer-on-wsl -- install TeamViewer itself, on top of the WSL desktop.
#
# This does what you would do by hand: download the official .deb from
# teamviewer.com and install it with apt so dependencies resolve, then
# configure it for headless incoming connections. The desktop underneath must
# already be set up -- this script CHECKS that first (by running
# 1-setup-wsl-desktop.sh --verify) and refuses to continue if it is not,
# rather than silently running a whole second setup.
#
# What you are agreeing to, plainly -- this script ASKS before doing anything:
#   * TeamViewer is proprietary third-party software. This repo is not
#     affiliated with TeamViewer, and does not control the download URL or what
#     it serves. If they change either, this script may break or fetch
#     something unexpected -- it prints the URL and the checksum it got.
#   * Installing it runs a daemon as root that accepts inbound remote control.
#     That is the point of the software, but it is worth saying out loud.
#   * It records acceptance of TeamViewer's EULA on your behalf
#     (EulaAccepted=1 in /etc/teamviewer/global.conf) -- TeamViewer refuses
#     every connection until the EULA is accepted, and a headless box has no
#     one to click "accept".
#   * It sets a random unattended password and prints it, so the box is
#     reachable the moment it comes up. Change it with 'teamviewer passwd'.
#
# Prefer to do it yourself? That is a perfectly good choice:
#   https://www.teamviewer.com/en/download/linux/
#
#   sudo ./2-setup-teamviewer.sh              install (asks before accepting the EULA)
#   sudo ./2-setup-teamviewer.sh -y           install, answering yes to that prompt
#   sudo ./2-setup-teamviewer.sh --print      show the URL and exit, install nothing
#   sudo ./2-setup-teamviewer.sh --uninstall  remove the TeamViewer package
#
set -euo pipefail

BASE_URL="https://download.teamviewer.com/download/linux"
PRINT_ONLY=0
MODE=install
ASSUME_YES=0

MARKER='# Managed by teamviewer-on-wsl -- safe to delete'
TV_DIR=/opt/teamviewer
TV_GLOBAL_CONF=/etc/teamviewer/global.conf
TV_MOTD=/etc/update-motd.d/99-teamviewer-id
TV_SERVICE=teamviewerd
TV_PORT=5939

say()  { printf '%s\n' "$*"; }
step() { printf '\n== %s\n' "$*"; }
ok()   { printf '  ok      %s\n' "$*"; }
info() { printf '  ..      %s\n' "$*"; }
warn() { printf '  WARN    %s\n' "$*"; }
die()  { printf '\nerror: %s\n' "$*" >&2; exit 1; }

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

# The TeamViewer ID, once the daemon has registered: global.conf first (the
# daemon persists it there), 'teamviewer info' as a fallback (works when the
# config write lags). Prints nothing when not registered yet.
read_tv_id() {
    local id=""
    [ -r "$TV_GLOBAL_CONF" ] && id=$(grep -aiE 'ClientID' "$TV_GLOBAL_CONF" 2>/dev/null | grep -oE '[0-9]{6,12}' | head -1)
    [ -n "$id" ] || id=$(timeout 3 teamviewer info 2>/dev/null | sed 's/\x1b\[[0-9;]*m//g' | grep -i 'TeamViewer ID' | grep -oE '[0-9]{6,12}' | head -1)
    [ -n "$id" ] && printf '%s\n' "$id"
}

# The unattended password lands in global.conf as PermanentPassword (a hash).
password_is_set() { [ -f "$TV_GLOBAL_CONF" ] && grep -aq 'PermanentPassword =' "$TV_GLOBAL_CONF"; }

# 12 chars with no look-alikes (0/O/o, 1/l/I) -- it is meant to be read off a
# screen and typed by a human. All three character classes guaranteed, which
# also satisfies TeamViewer's 'validation failed [E14]' strength check.
gen_password() {
    local pw
    while :; do
        pw=$(LC_ALL=C tr -dc 'A-HJ-NP-Za-kmnp-z2-9' </dev/urandom 2>/dev/null | head -c 12 || true)
        [ "${#pw}" -eq 12 ] || continue
        printf '%s' "$pw" | grep -q '[A-Z]' || continue
        printf '%s' "$pw" | grep -q '[a-z]' || continue
        printf '%s' "$pw" | grep -q '[0-9]' || continue
        printf '%s\n' "$pw"
        return 0
    done
}

# WSL distributions on a host can share a port space (e.g. under mirrored
# networking), and 5939 is TeamViewer's fixed listen port. A listener on it
# whose process does not resolve locally is a teamviewerd from ANOTHER
# distribution holding it (same netns, different pid namespace) -- found on a
# real two-distro box, where the second daemon then logs "Port 5939 is in
# use. Trying next port" and falls back to 5940, then 5941. That fallback is
# TeamViewer's own and it worked cleanly: both daemons registered distinct
# IDs and both were reachable at once. Verified live under mirrored WSL
# networking; not re-verified under classic NAT-mode WSL networking, but the
# fallback is TeamViewer's own application-level behavior, not WSL-specific,
# so the same thing is expected there too.
port_5939_held_foreign() {
    local out
    out=$(ss -tlnpH "sport = :$TV_PORT" 2>/dev/null) || true
    [ -n "$out" ] || return 1
    printf '%s\n' "$out" | grep -q "$TV_SERVICE" && return 1
    return 0
}

while [ $# -gt 0 ]; do
    case "$1" in
        --print)     PRINT_ONLY=1 ;;
        --uninstall) MODE=uninstall ;;
        -y|--yes)    ASSUME_YES=1 ;;
        -h|--help)   sed -n '2,34p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *)           die "unknown option: $1 (try --help)" ;;
    esac
    shift
done

case "$(dpkg --print-architecture 2>/dev/null)" in
    amd64) PKG=teamviewer_amd64.deb ;;
    arm64) PKG=teamviewer_arm64.deb ;;
    *)     die "unsupported architecture '$(dpkg --print-architecture 2>/dev/null)'.
       Only amd64 and arm64 .deb builds are published. Install by hand:
       https://www.teamviewer.com/en/download/linux/" ;;
esac
URL="$BASE_URL/$PKG"

if [ "$PRINT_ONLY" -eq 1 ]; then
    say "$URL"
    exit 0
fi

[ "$(id -u)" -eq 0 ] || die "run as root (sudo $0)"
command -v apt-get >/dev/null || die "this script is Debian/Ubuntu only"

if [ "$MODE" = uninstall ]; then
    step "Removing TeamViewer"
    if [ ! -d "$TV_DIR" ] && ! command -v teamviewer >/dev/null 2>&1; then
        info "TeamViewer is not installed -- nothing to remove"
        exit 0
    fi
    systemctl stop "$TV_SERVICE"    >/dev/null 2>&1 || true
    systemctl disable "$TV_SERVICE" >/dev/null 2>&1 || true
    DEBIAN_FRONTEND=noninteractive apt-get purge -y teamviewer >/dev/null 2>&1 \
        && ok "purged the teamviewer package" \
        || warn "could not purge teamviewer -- remove it by hand: sudo apt-get purge teamviewer"
    # libwayland-server0 is a shared library; leaving it is harmless and it may be
    # in use elsewhere, so this does not remove it.
    info "libwayland-server0 left in place (shared library)"
    # The CLI welcome-banner TeamViewer ID line (added via configure_teamviewer).
    if [ -f "$TV_MOTD" ] && head -3 "$TV_MOTD" 2>/dev/null | grep -qF "$MARKER"; then
        rm -f "$TV_MOTD" && ok "removed the TeamViewer ID from the CLI welcome banner"
    fi
    say ""
    say "TeamViewer's per-user settings (~/.config/teamviewer) are left alone."
    say "The desktop and the screen-sharing fix are separate -- remove them with:"
    say "    sudo ./1-setup-wsl-desktop.sh --uninstall"
    exit 0
fi

# --- consent, before anything else ------------------------------------------
# Skip the gate entirely on an already-fully-configured re-run: installed,
# EULA accepted, password set -- nothing below would touch the licence or set
# anything on your behalf, so there is nothing new to consent to. This also
# means a non-interactive idempotent re-run (no -y) no longer dies for no
# reason -- only a run that would actually DO one of the two things still asks.
already_done=0
if { [ -d "$TV_DIR" ] || command -v teamviewer >/dev/null 2>&1; } \
    && [ -f "$TV_GLOBAL_CONF" ] && grep -q 'EulaAccepted' "$TV_GLOBAL_CONF" \
    && password_is_set; then
    already_done=1
fi

step "TeamViewer"
if [ "$already_done" -eq 1 ]; then
    info "already installed, EULA accepted, and a password is set -- nothing to consent to"
else
    say "  This will download and install proprietary third-party software:"
    say "    $URL"
    say "  It runs a daemon as root that accepts inbound remote control -- that is"
    say "  the point, but it is worth saying out loud."
    say "  Because a headless box has no one to click, this script does two things"
    say "  on your behalf:"
    say "    1. records acceptance of TeamViewer's EULA (EulaAccepted=1 in"
    say "       $TV_GLOBAL_CONF):  https://www.teamviewer.com/en/eula/"
    say "    2. sets a random unattended password and prints it at the end."
    if [ "$ASSUME_YES" -ne 1 ]; then
        if [ -t 0 ]; then
            ans=""
            printf '  Continue? [y/N] '
            read -r ans || ans=""
            case "$ans" in
                y|Y|yes|YES|Yes) ;;
                *) say "  Nothing installed."; exit 0 ;;
            esac
        else
            die "not an interactive terminal and -y was not given: refusing to accept
       a third-party licence on your behalf without consent.
       Re-run with -y to accept the EULA."
        fi
    fi
fi

# --- the desktop underneath must already be ready ---------------------------
# TeamViewer needs a desktop to share. Setting one up -- and the screen-sharing
# fix -- is 1-setup-wsl-desktop.sh's job, not this script's: rather than
# re-running that whole setup here (or duplicating it), we run its checks and
# stop if anything fails.
step "Checking the desktop underneath (1-setup-wsl-desktop.sh --verify)"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SETUP_SCRIPT="$SCRIPT_DIR/1-setup-wsl-desktop.sh"
[ -x "$SETUP_SCRIPT" ] || die "1-setup-wsl-desktop.sh not found next to this script.
       It must sit alongside 2-setup-teamviewer.sh ($SCRIPT_DIR)."
if ! "$SETUP_SCRIPT" --verify; then
    die "the desktop underneath TeamViewer is not ready -- see the FAIL lines above.
       Set it up with:  sudo ./1-setup-wsl-desktop.sh
       Then re-run this script."
fi

# --- another TeamViewer on this host -------------------------------------------
step "Checking for another TeamViewer on this host"
if port_5939_held_foreign; then
    info "port $TV_PORT (TeamViewer) is already held by a process outside this"
    info "distribution -- likely another TeamViewer in another WSL distribution."
    info "TeamViewer falls back to the next port (5940, 5941, ...) on its own, so"
    info "this is expected to work -- verified with two WSL distros running"
    info "TeamViewer at once. If the ID below never registers or connections are"
    info "flaky, stop the other TeamViewer and try again."
else
    ok "port $TV_PORT is free for this distribution's daemon"
fi

# --- the package -------------------------------------------------------------
if [ -d "$TV_DIR" ] || command -v teamviewer >/dev/null 2>&1; then
    ok "TeamViewer is already installed -- installing nothing"
    info "version: $(teamviewer --version 2>/dev/null | head -1 || echo unknown)"
else
    TMP=$(mktemp -d)
    trap 'rm -rf "$TMP"' EXIT

    step "Downloading"
    command -v curl >/dev/null || DEBIAN_FRONTEND=noninteractive apt-get install -y curl >/dev/null
    curl -fsSL --proto '=https' --tlsv1.2 -o "$TMP/$PKG" "$URL" \
        || die "download failed. Fetch it yourself from
       https://www.teamviewer.com/en/download/linux/ and run:
       sudo apt-get install ./teamviewer_*.deb"
    ok "downloaded $(du -h "$TMP/$PKG" | cut -f1)"
    say "  sha256: $(sha256sum "$TMP/$PKG" | cut -d' ' -f1)"
    say "  (compare against the vendor's published checksum if you want certainty)"

    step "Installing"
    # apt-get install on a local .deb resolves the .deb's declared dependencies;
    # dpkg -i would not. libwayland-server0 is NOT declared by the package but
    # TeamViewer_Desktop links it -- without it the Desktop process dies with exit
    # 127 ("libwayland-server.so.0: cannot open shared object file") the instant an
    # incoming connection launches it, and the share fails. Found by end-to-end test.
    DEBIAN_FRONTEND=noninteractive apt-get update -qq
    DEBIAN_FRONTEND=noninteractive apt-get install -y "$TMP/$PKG" libwayland-server0
    ok "installed (with libwayland-server0, which TeamViewer_Desktop needs)"
fi

# --- configure for headless use ----------------------------------------------
# Everything TeamViewer needs beyond the package -- the EULA flag, the
# libwayland dependency, the GUI autostart, the welcome-banner ID -- is defined
# once, in 1-setup-wsl-desktop.sh. Invoke just that part; the consent given
# above is passed on with -y.
step "Configuring TeamViewer for headless use"
"$SETUP_SCRIPT" --configure-teamviewer -y

systemctl enable "$TV_SERVICE" >/dev/null 2>&1 || true
# Do NOT restart a running daemon here -- that aborts a mid-flight registration
# (log: IdentifyRequest ID=0, then the bounce, then a fresh identify). Only start
# if it is not already up.
if systemctl is-active "$TV_SERVICE" >/dev/null 2>&1; then
    ok "teamviewerd is running"
else
    systemctl start "$TV_SERVICE" >/dev/null 2>&1 || true
    sleep 2
    if systemctl is-active "$TV_SERVICE" >/dev/null 2>&1; then
        ok "teamviewerd is running"
    else
        warn "teamviewerd is not running -- check: systemctl status teamviewerd"
    fi
fi

# --- the unattended password ---------------------------------------------------
# Done BEFORE the ID wait so any side-effect of `teamviewer passwd` (it talks to
# the daemon over IPC) has settled before we start polling for registration.
step "Unattended password"
tv_password=""
if password_is_set; then
    info "an unattended password is already set -- leaving it alone (not shown)"
elif ! systemctl is-active "$TV_SERVICE" >/dev/null 2>&1; then
    warn "teamviewerd is not running -- a password set now would silently not"
    warn "persist. Set it once the daemon is up:  sudo teamviewer passwd '<new-password>'"
else
    tv_password=$(gen_password)
    teamviewer passwd "$tv_password" >/dev/null 2>&1 || true
    # The CLI returns before the daemon has written the hash to global.conf,
    # so poll for the key rather than trust the exit code.
    for _ in $(seq 1 15); do
        password_is_set && break
        sleep 1
    done
    if password_is_set; then
        ok "a random unattended password is set (shown below)"
    else
        warn "the password did not persist -- set it by hand (with the daemon"
        warn "running):  sudo teamviewer passwd '<new-password>'"
        tv_password=""
    fi
fi

# --- the TeamViewer ID ---------------------------------------------------------
# LAST, after every other step that might touch the daemon. The daemon writes
# the ID to global.conf once TeamViewer's servers answer IdentifyRequest; on a
# fresh install that is usually ~1s after the daemon is up, but with another
# TeamViewer holding port 5939 on the same host (shared netns) registration is
# delayed and the daemon logs "Port 5939 is in use. Trying next port". Wait up
# to two minutes, and re-check both global.conf and `teamviewer info` each loop
# -- global.conf can lag the in-memory ID by a moment.
step "Your TeamViewer ID"
tv_id=""
info "waiting for registration (up to 120s)..."
for i in $(seq 1 60); do
    tv_id=$(read_tv_id) && break
    # Keep the daemon up if something knocked it over mid-wait.
    systemctl is-active "$TV_SERVICE" >/dev/null 2>&1 \
        || systemctl start "$TV_SERVICE" >/dev/null 2>&1 || true
    sleep 2
    # A quiet progress tick every 20s so a long wait does not look hung.
    if [ $((i % 10)) -eq 0 ]; then
        info "still waiting... $((i * 2))s"
    fi
done
if [ -n "$tv_id" ]; then
    ok "registered: $tv_id"
else
    warn "not registered yet after 120s. Read it in a moment with:  sudo teamviewer info"
    warn "If it stays unregistered, another TeamViewer is usually holding port $TV_PORT"
    warn "on this host -- see the warning above."
fi

# --- the one thing you came for -------------------------------------------------
distro="$(derive_distro)"
say ""
say "=============================================================="
say "  Connect to this machine from any TeamViewer client:"
say ""
if [ -n "$tv_id" ]; then
    say "    TeamViewer ID:  $tv_id"
else
    say "    TeamViewer ID:  not registered yet -- run:  sudo teamviewer info"
fi
if [ -n "$tv_password" ]; then
    say "    Password:       $tv_password   (random -- set just now)"
elif password_is_set; then
    say "    Password:       (already set -- not shown)"
else
    say "    Password:       NOT SET -- run:  sudo teamviewer passwd '<new-password>'"
fi
say ""
say "  Change the password:  sudo teamviewer passwd '<new-password>'"
say "  (with the daemon running; weak ones are rejected with E14)."
say ""
say "  Then restart the distribution once so everything comes up on boot:"
say "      wsl --terminate $distro       (from Windows)"
say "=============================================================="
say ""
say "The ID and the password command also show in this distribution's CLI"
say "welcome banner from your next login onward (Ubuntu's dynamic MOTD is"
say "cached per-boot on WSL, so restarting once -- as above -- is what makes it"
say "current)."
say ""
say "Prefer to work on the desktop locally on this PC (no TeamViewer)?"
say "    launch-desktop                     -- from inside this WSL shell"
say "    wsl -d $distro launch-desktop      -- from Windows (make a shortcut to this)"
say "    wsl launch-desktop                 -- from Windows, if $distro is your default distro"
