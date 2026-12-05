# A HopBot relay in a container (see docs/RELAY.md). Build from the repository root:
#   docker build -f server/relay.Dockerfile -t hopbot-relay .
#   docker run -d --restart unless-stopped -p 127.0.0.1:8080:8080 hopbot-relay
# Put a TLS proxy in front (Caddy, or your platform's): phones and servers use wss://.
FROM node:24-slim
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --omit=dev --ignore-scripts --no-audit --no-fund \
 && find node_modules -mindepth 1 -maxdepth 1 ! -name ws -exec rm -rf {} +
COPY src/relay ./src/relay
COPY src/server/e2e.js ./src/server/e2e.js
COPY LICENSE NOTICE ./
USER node
ENV PORT=8080 HOPBOT_RELAY_TRUST_PROXY=1
EXPOSE 8080
CMD ["node", "src/relay/cli.js"]
