#!/usr/bin/env node
// Runs a HopBot relay (see relay.js and docs/RELAY.md). Put it behind a proxy
// that adds TLS (Caddy, Fly.io, ...): phones and servers connect with wss://.
//   node src/relay/cli.js [--port 8080] [--listen 0.0.0.0] [--trust-proxy]
// PORT and HOPBOT_RELAY_TRUST_PROXY=1 in the environment work too.
import { startRelay } from './relay.js';

const args = process.argv.slice(2);
const flag = (name) => {
  const i = args.indexOf(`--${name}`);
  return i === -1 ? undefined : args[i + 1] ?? true;
};

const relay = await startRelay({
  port: Number(flag('port') ?? process.env.PORT ?? 8080),
  listen: typeof flag('listen') === 'string' ? flag('listen') : '0.0.0.0',
  trustProxy: Boolean(flag('trust-proxy')) || process.env.HOPBOT_RELAY_TRUST_PROXY === '1',
});

const stop = async () => {
  await relay.close();
  process.exit(0);
};
process.on('SIGTERM', stop);
process.on('SIGINT', stop);
