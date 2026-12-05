// An address a phone can use to reach a server HopBot installed over SSH.
// hopbot-server listens on localhost there, so the phone needs something in
// front of it. Tailscale Serve is the easy one: private HTTPS on the tailnet,
// with no ports opened. HopBot can install Tailscale on the server and start
// its sign-in, so the user only signs in.

const TAILSCALE_TIMEOUT_S = 25;
const INSTALL_TIMEOUT_S = 300;
const LOGIN_WAIT_S = 900; // how long a sign-in link stays open on the server
const LOGIN_LOG = '"$HOME/.hopbot-server/tailscale-up.log"';

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const lastLines = (text) => String(text ?? '').trim().split('\n').slice(-3).join(' ');

/**
 * What Tailscale says about the server, or null when it isn't installed:
 * its state ('Running', 'NeedsLogin', 'Stopped', ..., or 'NoService' when
 * tailscaled isn't running), its name on the tailnet, the sign-in link while a
 * sign-in waits, and the https:// address Tailscale Serve already forwards to
 * `port` (or null).
 */
export async function tailscaleInfo(conn, port) {
  const status = await conn.exec('command -v tailscale >/dev/null 2>&1 || { echo missing; exit 0; }; tailscale status --json 2>&1', { timeoutMs: 20_000 });
  const out = status.stdout.trim();
  if (out === 'missing' || (status.code !== 0 && !out)) return null;
  let data = null;
  try {
    data = JSON.parse(out);
  } catch {
    return { state: 'NoService', name: null, authUrl: null, servedUrl: null };
  }
  const state = String(data?.BackendState ?? 'NoState');
  const name = String(data?.Self?.DNSName ?? '').replace(/\.$/, '') || null;
  const authUrl = /^https:\/\/\S+$/.test(data?.AuthURL ?? '') ? data.AuthURL : null;
  const running = state === 'Running' && name;
  return { state: running ? 'Running' : state === 'Running' ? 'NoState' : state, name, authUrl, servedUrl: running ? await servedUrl(conn, port) : null };
}

/** How to act as root on the server: '' as root, 'sudo -n ' with sudo that needs no password, else null. */
async function rootPrefix(conn) {
  const result = await conn.exec('id -u; sudo -n true >/dev/null 2>&1 && echo sudo', { timeoutMs: 20_000 });
  const [uid, sudo] = result.stdout.trim().split('\n');
  return uid === '0' ? '' : sudo === 'sudo' ? 'sudo -n ' : null;
}

/**
 * Installs Tailscale on a Linux server with its official installer and starts
 * its service, as root or with sudo that needs no password. Throws, saying what
 * to run instead, when that isn't possible. Returns tailscaleInfo afterwards.
 */
export async function installTailscale(conn, port) {
  const probe = await conn.exec('uname -s; command -v tailscale >/dev/null 2>&1 && echo installed; command -v curl >/dev/null 2>&1 && echo curl; command -v systemctl >/dev/null 2>&1 && echo systemd', { timeoutMs: 20_000 });
  const [os, ...has] = probe.stdout.trim().split('\n');
  const root = await rootPrefix(conn);
  if (!has.includes('installed')) {
    if (os !== 'Linux') throw new Error('HopBot installs Tailscale on Linux servers. Install it on this one from https://tailscale.com/download, then try again.');
    if (root === null) throw new Error('Installing Tailscale needs sudo, and this user can’t use it without a password. On the server, run: curl -fsSL https://tailscale.com/install.sh | sh');
    if (!has.includes('curl')) throw new Error('Installing Tailscale needs curl on the server. Install curl there, then try again.');
    const result = await conn.exec(`curl -fsSL https://tailscale.com/install.sh | ${root}sh 2>&1`, { timeoutMs: INSTALL_TIMEOUT_S * 1000 });
    if (result.code !== 0) throw new Error(`Tailscale didn’t install: ${lastLines(result.stdout) || `exit code ${result.code}`}`);
  }
  // The installer usually starts tailscaled; make sure, where systemd runs it.
  if (root !== null && has.includes('systemd')) await conn.exec(`${root}systemctl enable --now tailscaled >/dev/null 2>&1`, { timeoutMs: 30_000 });
  const info = await tailscaleInfo(conn, port);
  if (!info) throw new Error('Tailscale didn’t install. Install it on the server from https://tailscale.com/download, then try again.');
  if (info.state === 'NoService') throw new Error('Tailscale is installed, but its service isn’t running on the server. Start it there (sudo systemctl enable --now tailscaled), then try again.');
  return info;
}

/**
 * Starts signing the server in to Tailscale and returns tailscaleInfo once
 * there's a sign-in link (or it's signed in already). `tailscale up` keeps
 * waiting on the server, in the background, until someone signs in at the link.
 * It also makes the SSH user Tailscale's operator, so Serve needs no sudo later.
 */
export async function startTailscaleLogin(conn, port) {
  const before = await tailscaleInfo(conn, port);
  if (!before) throw new Error('Tailscale isn’t installed on the server.');
  if (before.state === 'Running' || before.authUrl) return before;
  const root = await rootPrefix(conn);
  const user = (await conn.exec('id -un', { timeoutMs: 20_000 })).stdout.trim();
  const operator = root === '' || !/^[a-z_][a-z0-9_.-]*\$?$/i.test(user) ? '' : ` --operator=${user}`;
  const up = `${root ?? ''}timeout ${LOGIN_WAIT_S} tailscale up${operator}`;
  await conn.exec(`mkdir -p "$HOME/.hopbot-server" && (nohup ${up} > ${LOGIN_LOG} 2>&1 < /dev/null &)`, { timeoutMs: 20_000 });
  for (let i = 0; i < 20; i++) {
    await sleep(1000);
    const info = await tailscaleInfo(conn, port);
    if (info?.state === 'Running' || info?.authUrl) return info;
    const log = (await conn.exec(`cat ${LOGIN_LOG} 2>/dev/null`, { timeoutMs: 20_000 })).stdout;
    const link = /https:\/\/\S+/.exec(log)?.[0];
    if (link) return { ...info, authUrl: link };
    if (/access denied|permission denied/i.test(log)) throw new Error('Signing in to Tailscale needs sudo, and this user can’t use it without a password. On the server, run: sudo tailscale up --operator=$USER');
    if (/error|failed/i.test(log)) throw new Error(`Tailscale didn’t start signing in: ${lastLines(log)}`);
  }
  throw new Error('Tailscale didn’t offer a sign-in link. On the server, run: sudo tailscale up');
}

async function servedUrl(conn, port) {
  const result = await conn.exec('tailscale serve status --json 2>/dev/null', { timeoutMs: 20_000 });
  return result.code === 0 ? findServed(result.stdout, port) : null;
}

/** The https:// address in `tailscale serve status --json` output whose root proxies to localhost:`port`. */
export function findServed(json, port) {
  let data;
  try {
    data = JSON.parse(json || '{}');
  } catch {
    return null;
  }
  const target = new RegExp(`^(https?://)?(127\\.0\\.0\\.1|localhost)?:${Number(port)}/?$`);
  for (const [hostPort, web] of Object.entries(data?.Web ?? {})) {
    if (!target.test(String(web?.Handlers?.['/']?.Proxy ?? ''))) continue;
    const [, host, p] = /^(.*?)(?::(\d+))?$/.exec(hostPort);
    return `https://${host}${p && p !== '443' ? `:${p}` : ''}`;
  }
  return null;
}

/**
 * Turns on Tailscale Serve for `port` and returns its address. Uses sudo
 * (without a password) when the login user isn't allowed to change Serve.
 */
export async function enableServe(conn, port) {
  const command = `timeout ${TAILSCALE_TIMEOUT_S} tailscale serve --bg ${Number(port)} 2>&1`;
  let result = await conn.exec(command, { timeoutMs: (TAILSCALE_TIMEOUT_S + 10) * 1000 });
  if (result.code !== 0 && /access denied|permission|operator|not allowed/i.test(result.stdout)) {
    const sudo = await conn.exec(`sudo -n ${command}`, { timeoutMs: (TAILSCALE_TIMEOUT_S + 10) * 1000 });
    if (sudo.code === 0 || !/password is required|a terminal is required/i.test(sudo.stdout)) result = sudo;
  }
  if (result.code !== 0) throw new Error(serveError(result.stdout, result.code));
  const url = await servedUrl(conn, port);
  if (!url) throw new Error('Tailscale Serve is on, but HopBot couldn’t find its address. Run "tailscale serve status" on the server.');
  return url;
}

function serveError(output, code) {
  const link = /https:\/\/login\.tailscale\.com\/\S+/.exec(output)?.[0];
  if (link) return `Turn on HTTPS for your tailnet first, then try again: ${link}`;
  if (code === 124) return 'Tailscale didn’t answer in time. Check "tailscale status" on the server.';
  if (/access denied|permission|operator/i.test(output)) return 'This user can’t change Tailscale Serve. On the server, run: sudo tailscale set --operator=$USER';
  const last = lastLines(output);
  return last ? `Tailscale Serve didn’t start: ${last}` : `Tailscale Serve didn’t start (exit code ${code}).`;
}
