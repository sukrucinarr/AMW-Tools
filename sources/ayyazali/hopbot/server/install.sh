#!/bin/sh
# Installs hopbot-server for the current user on a Linux machine and prints a
# pairing code for the HopBot desktop app.
#
#   curl -fsSL https://raw.githubusercontent.com/AyyazAli/hopbot/main/server/install.sh | sh
#
# Environment:
#   HOPBOT_BUNDLE_URL  where to download hopbot-server.tgz (default: the latest GitHub release)
#   HOPBOT_NAME        name shown in the app (default: this machine's hostname)
#   ANTHROPIC_API_KEY   stored on the server if set
# Everything goes in ~/.hopbot-server; re-running updates in place and keeps agents.
set -eu

REPO="${HOPBOT_REPO:-AyyazAli/hopbot}"
BUNDLE_URL="${HOPBOT_BUNDLE_URL:-https://github.com/$REPO/releases/latest/download/hopbot-server.tgz}"
NODE_VERSION="v24.21.0"
K="$HOME/.hopbot-server"
NAME="${HOPBOT_NAME:-$(hostname)}"

say() { printf '\033[1m%s\033[0m\n' "$*"; }
fail() { printf 'hopbot: %s\n' "$*" >&2; exit 1; }

[ "$(uname -s)" = Linux ] || fail "this installer is for Linux"
case "$(uname -m)" in
  x86_64) ARCH=x64 ;;
  aarch64|arm64) ARCH=arm64 ;;
  *) fail "unsupported processor $(uname -m)" ;;
esac
if command -v curl >/dev/null 2>&1; then FETCH="curl -fsSL"; elif command -v wget >/dev/null 2>&1; then FETCH="wget -qO-"; else fail "install curl or wget first"; fi
command -v tar >/dev/null 2>&1 || fail "install tar first"
mkdir -p "$K" && chmod 700 "$K"

NODE="$K/node/bin/node"
node_ok() { "$1" -e 'const [a,b]=process.versions.node.split(".").map(Number);process.exit(a>22||(a===22&&b>=19)?0:1)' 2>/dev/null; }
if node_ok "$NODE"; then :; elif command -v node >/dev/null 2>&1 && node_ok "$(command -v node)"; then NODE="$(command -v node)"; else
  say "Downloading Node.js $NODE_VERSION"
  rm -rf "$K/node.new" && mkdir -p "$K/node.new"
  $FETCH "https://nodejs.org/dist/$NODE_VERSION/node-$NODE_VERSION-linux-$ARCH.tar.gz" | tar -xz -C "$K/node.new" --strip-components=1
  rm -rf "$K/node" && mv "$K/node.new" "$K/node"
fi

say "Downloading HopBot server"
rm -rf "$K/app.new" && mkdir -p "$K/app.new"
$FETCH "$BUNDLE_URL" | tar -xz -C "$K/app.new"
[ -d "$K/app" ] && rm -rf "$K/app.old" && mv "$K/app" "$K/app.old"
mv "$K/app.new" "$K/app" && rm -rf "$K/app.old"
CLI="$K/app/src/server/cli.js"
export HOPBOT_HOME="$K"

"$NODE" "$CLI" init --name "$NAME" >/dev/null
if [ -n "${ANTHROPIC_API_KEY:-}" ]; then printf '%s\n' "$ANTHROPIC_API_KEY" | "$NODE" "$CLI" set-api-key >/dev/null; fi

if [ "$(ps -p 1 -o comm= 2>/dev/null)" = systemd ]; then
  UNIT="[Unit]
Description=HopBot server
After=network-online.target

[Service]
Environment=HOPBOT_HOME=$K
ExecStart=$NODE $CLI serve
Restart=always
RestartSec=3
NoNewPrivileges=true

[Install]"
  if [ "$(id -u)" = 0 ]; then
    printf '%s\nWantedBy=multi-user.target\n' "$UNIT" > /etc/systemd/system/hopbot-server.service
    systemctl daemon-reload && systemctl enable hopbot-server >/dev/null 2>&1 && systemctl restart hopbot-server
  else
    mkdir -p "$HOME/.config/systemd/user"
    printf '%s\nWantedBy=default.target\n' "$UNIT" > "$HOME/.config/systemd/user/hopbot-server.service"
    systemctl --user daemon-reload && systemctl --user enable hopbot-server >/dev/null 2>&1 && systemctl --user restart hopbot-server
    loginctl enable-linger "$(id -un)" 2>/dev/null || say "Note: run 'sudo loginctl enable-linger $(id -un)' so HopBot keeps running after you log out."
  fi
else
  printf '#!/bin/sh\nexport HOPBOT_HOME=%s\nwhile true; do %s %s serve >> %s/server.log 2>&1; sleep 3; done\n' "$K" "$NODE" "$CLI" "$K" > "$K/run.sh"
  chmod 700 "$K/run.sh"
  pkill -f "hopbot-server/run.s[h]" 2>/dev/null || true
  pkill -f "src/server/cli.j[s] serve" 2>/dev/null || true
  nohup setsid "$K/run.sh" >/dev/null 2>&1 < /dev/null &
  if command -v crontab >/dev/null 2>&1; then (crontab -l 2>/dev/null | grep -v hopbot-server/run.sh; echo "@reboot $K/run.sh") | crontab - || true; fi
fi

i=0
until "$NODE" "$CLI" doctor >/dev/null 2>&1 || [ $i -ge 20 ]; do i=$((i + 1)); sleep 1; done
"$NODE" "$CLI" doctor || true
echo
say "HopBot server is installed. For the desktop app (Add a computer > Connect to a running server), reach this"
say "port through SSH (ssh -L) first, then paste this code. For the phone app, give the server an address the"
say "phone can reach, such as Tailscale Serve's, then run: hopbot-server pair --url <address> (see SELF-HOSTING.md)"
echo
"$NODE" "$CLI" pair
