# Self-hosting hopbot-server

The easiest way is from the app: **Add a computer → Install on my server** sets up
any Linux server you can SSH into. Use the options below if you'd rather run it
yourself.

## What you need

- Linux on x86_64 or ARM64 (Ubuntu, Debian and most others)
- 1 GB of free disk; 1 GB of memory is enough for chat, shell and files
- For a screen agents can use (computer use): 2 GB of memory or more, and about 1 GB more disk
  (the desktop itself, taskbar, file manager, terminal and icons, adds up to about 45 MB of
  disk and 50 MB of memory; Chromium is most of the rest, about 1 GB of memory with a page open)
- An API key: Anthropic, OpenAI or OpenRouter
- A cheap VPS works well, e.g. Hetzner CX22, a DigitalOcean basic droplet, or AWS Lightsail

## Option 1: install script

```bash
curl -fsSL https://raw.githubusercontent.com/AyyazAli/hopbot/main/server/install.sh | sh
```

It installs into `~/.hopbot-server` (no root needed), downloads Node.js if needed,
starts HopBot as a systemd service and prints a **pairing code**. Set
`ANTHROPIC_API_KEY` before running it to store your key, or later:

```bash
~/.hopbot-server/node/bin/node ~/.hopbot-server/app/src/server/cli.js set-api-key
# OpenAI or OpenRouter keys, for agents on those models:
~/.hopbot-server/node/bin/node ~/.hopbot-server/app/src/server/cli.js set-api-key openrouter
```

Re-running the script updates HopBot and keeps your agents.

## Option 2: Docker

```bash
git clone https://github.com/AyyazAli/hopbot && cd hopbot
docker compose -f server/docker-compose.yml up -d
docker compose -f server/docker-compose.yml exec -T hopbot node src/server/cli.js set-api-key < key.txt
docker compose -f server/docker-compose.yml exec hopbot node src/server/cli.js pair
```

The container runs as a non-root user, keeps data in the `hopbot-data` volume,
and is published on `127.0.0.1:7766` only.

For a screen, build the `desktop` variant (adds the display stack and Chromium):

```bash
HOPBOT_TARGET=desktop docker compose -f server/docker-compose.yml up -d --build
# or: docker build -f server/Dockerfile --target desktop -t hopbot-server:desktop .
```

## A screen for computer use

With a screen, the server runs a desktop (1920x1200) that all its agents share
and that you can watch from any agent's **Computer** tab in the app: windows with
titlebars, a taskbar with launchers and every open or minimized window, desktop
icons (Chromium, Files, Agents' files, Terminal), a right-click app menu, and a
file manager that opens on the agents' workspace and shows free disk space. The app's SSH install does all of this when you check **Set up a screen
for computer use**; it needs root or passwordless sudo for the packages. By hand
(Debian/Ubuntu):

```bash
sudo apt-get install -y --no-install-recommends xvfb openbox x11vnc xdotool imagemagick \
  xauth x11-utils x11-xserver-utils dbus-x11 fonts-noto-core fonts-noto-color-emoji chromium \
  tint2 pcmanfm lxterminal adwaita-icon-theme
node src/server/cli.js screen on      # then restart the server
node src/server/cli.js doctor         # shows whether the screen is ready
```

On Ubuntu, `chromium` is a snap (`sudo snap install chromium`); Google Chrome
works too. Without a browser the screen still starts. `HOPBOT_SCREEN=1` or
`HOPBOT_SCREEN=0` in the environment overrides the setting.

What runs: hopbot-server starts `Xvfb` (with `-nolisten tcp` and an X cookie in
`run/xauth`), `openbox`, the `tint2` taskbar, `pcmanfm --desktop` (wallpaper and
icons), Chromium with its profile in `browser/`, and two `x11vnc` servers, one of
them view-only, listening only on unix sockets in `run/` (0700). It restarts any
that exit, except Chromium: that one opens with the desktop and is left closed
when someone closes it. The desktop's settings are generated into `desktop/` on
each start (the desktop's programs use it as their config folder, so your own
`~/.config` is untouched), and its shortcuts open the agents' workspace, never
HopBot's own folder. A screen set up before the desktop existed keeps working
without taskbar and icons until you run the screen setup again.

Docker: with the `desktop` image on older Docker releases (seen with 20.10), Docker's
default seccomp filter blocks the `close_range` system call, so the file manager's
desktop icons and the right-click menu can't start programs (the taskbar's
launchers still work). Update Docker, or run the container with a seccomp profile
that allows `close_range`. A server installed over SSH isn't affected. Nothing listens on a new TCP port: the
screen travels over the server's own port at `/screen`, through the same SSH
tunnel (or Tailscale address) as everything else.

Watching and control:

- The app gets a ticket for each connection over its authenticated connection:
  random, single-use, valid for 30 seconds and for one mode (watch or control).
  The access token never goes to the viewer.
- Watching connects to the view-only VNC server, and the server also drops any
  keyboard, mouse or clipboard messages a viewer sends.
- **Take control** in the app takes the host's one desktop lease. Control tickets
  work only while you hold it. Meanwhile agents' mouse and keyboard actions fail
  with a message telling them you're in control; screenshots still work. The lease
  ends when you click **Give back**, when your app disconnects, or after 5 minutes
  without input, and the control stream is closed at that moment.
- Agents take turns: an agent's input holds the screen until its turn ends or it
  has been idle for a minute, and the app shows who is using it.

If you connect the app with a plain `http://` URL over a network that isn't
private, the screen (like everything else) travels unencrypted; use the SSH
tunnel or Tailscale.

## Connecting the app

hopbot-server listens on localhost and the connection isn't encrypted, so don't
open its port to the internet. Pick one:

- **SSH tunnel**: `ssh -N -L 7766:127.0.0.1:7766 you@server`, then paste the pairing
  code in **Add a computer → Connect to a running server**. (The SSH install option
  in the app does this for you automatically.)
- **Tailscale or WireGuard**: run `hopbot-server pair --url http://<tailscale-ip>:7766`
  and start the server with `--listen 0.0.0.0` (or the Tailscale IP).

## Commands

Run with `node src/server/cli.js <command>` inside `~/.hopbot-server/app`
(set `HOPBOT_HOME` to use another folder).

| Command | What it does |
|---|---|
| `init` | Create the config and access token (safe to re-run) |
| `serve` | Run the server |
| `set-api-key [anthropic\|openai\|openrouter\|custom]` | Store that provider's API key read from stdin (0600 file; default anthropic) |
| `token` | Print the access token |
| `pair [--url URL]` | Print a pairing code for the desktop app, with a QR code in a terminal. `--url` is the address the app reaches the server at (e.g. its Tailscale address) |
| `screen on\|off` | Turn the screen for computer use on or off (restart the server after) |
| `doctor` | Check Node.js, config, data folder, API key, that the server answers, and the screen's programs |

## Files

```
~/.hopbot-server/
  app/          the server (replaced on update)
  node/         Node.js, if HopBot installed it
  config.json   access token, port and other settings (0600)
  data/         agents, conversations, memories, settings, secrets.json (0600)
  run/          the screen's X cookie and VNC sockets (0700), when the screen is on
  browser/      the screen's Chromium profile
  desktop/      the screen's desktop: generated menus, taskbar, launchers, wallpaper
  server.log    only when running without systemd
```

Logs with systemd: `journalctl -u hopbot-server` (root) or
`journalctl --user -u hopbot-server`.

### Attachments

Files people attach in the desktop app upload in 4 MiB pieces as soon
as they're attached, wait in `data/upload-staging/`, and move into the agent's
workspace (`uploads/<date>/`) when the message is sent. Staging is emptied when
the server starts, and uploads untouched for a day are dropped.

By default a file can be up to 250 MB and a video up to 1 GB, with up to 20
files per message. To change the per-file sizes, add these to
`data/settings.json` and restart the server:

```json
{ "maxUploadMB": 500, "maxVideoUploadMB": 4096 }
```

An upload is refused up front when the disk doesn't have room for it.

## Security notes

- The access token gives full control of the server's agents. Treat the pairing code like a password.
- Agents run shell commands as the user hopbot-server runs as. Use a dedicated user or a VPS you don't use for anything else.
- Your approval settings apply on the server too. While no app is connected, an agent waiting for approval simply waits.
- Agents with computer use on can do anything in the screen's browser, including with sites you sign in to there. Sign in only where you're happy for them to act, and watch or take control when it matters.
- In containers (and when running as root) Chromium runs with `--no-sandbox`, because it can't sandbox itself there; Chromium shows a warning bar about it.
