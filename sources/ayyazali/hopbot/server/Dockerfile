# hopbot-server in a container. Build from the repository root:
#   docker build -f server/Dockerfile -t hopbot-server .
# The "desktop" variant adds a screen for computer use (a virtual display with
# Chromium that agents control and you can watch in HopBot's Computer tab):
#   docker build -f server/Dockerfile --target desktop -t hopbot-server:desktop .
FROM node:24-slim AS bundle
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci --omit=dev --ignore-scripts --no-audit --no-fund
COPY src ./src
COPY scripts/build-server-bundle.mjs ./scripts/
RUN node scripts/build-server-bundle.mjs

FROM node:24-slim AS base
# Tools agents commonly reach for in their shell.
RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends bash ca-certificates curl git python3 procps \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY --from=bundle /src/dist/hopbot-server.tgz /tmp/
RUN tar -xzf /tmp/hopbot-server.tgz -C /app && rm /tmp/hopbot-server.tgz \
 && useradd --create-home --uid 10001 hopbot && mkdir -p /data && chown hopbot /data
ENV HOPBOT_HOME=/data
VOLUME /data
EXPOSE 7766
# Listens on all interfaces inside the container; publish it on 127.0.0.1 (see docker-compose.yml).
CMD ["sh", "-c", "node src/server/cli.js init --port 7766 --name \"${HOPBOT_NAME:-hopbot}\" && exec node src/server/cli.js serve --listen 0.0.0.0"]

FROM base AS desktop
RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      xvfb openbox x11vnc xdotool imagemagick xauth x11-utils x11-xserver-utils dbus-x11 \
      fonts-noto-core fonts-noto-color-emoji chromium \
      tint2 pcmanfm lxterminal adwaita-icon-theme \
 && rm -rf /var/lib/apt/lists/*
USER hopbot
# The screen's VNC servers listen on unix sockets in /data/run only; the screen
# reaches the app through the same port and token as everything else.
ENV HOPBOT_SCREEN=1 HOPBOT_CONTAINER=1

# The default image: no screen.
FROM base AS server
USER hopbot
