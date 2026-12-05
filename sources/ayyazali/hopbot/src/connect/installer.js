// Installs, updates and removes hopbot-server on a machine reached over SSH.
// Everything goes under ~/.hopbot-server for the SSH user, so no root is needed;
// with root, the service is a system unit instead of a user unit.
//
// Steps report progress through onStep({ id, label, state: 'running'|'done'|'warn'|'error', detail }).
import { buildServerBundle } from './bundle.js';

export const NODE_VERSION = 'v24.21.0';
export const REMOTE_HOME = '$HOME/.hopbot-server';
const MIN_MEM_MB = 512;
const RECOMMENDED_MEM_MB = 2048;
const MIN_DISK_MB = 1024;

export const STEPS = [
  ['check', 'Check the server'],
  ['key', 'Add HopBot’s login key'],
  ['node', 'Set up Node.js'],
  ['upload', 'Upload HopBot server'],
  ['config', 'Create access token'],
  ['apikey', 'Copy your Anthropic API key'],
  ['screen', 'Set up a screen for computer use'],
  ['service', 'Start HopBot as a service'],
  ['verify', 'Check that it answers'],
];

/** Shell-quotes a value for POSIX sh. */
export const q = (value) => `'${String(value).replace(/'/g, `'\\''`)}'`;

/**
 * A pkill -f pattern for `text` that can't match the shell running the pkill:
 * "abc/run.sh" becomes "abc/run.s[h]", which matches the process but not itself.
 */
export const selfSafePattern = (text) => q(`${String(text).slice(0, -1).replace(/[.[\]*^$\\]/g, '\\$&')}[${String(text).slice(-1)}]`);

/** Parses the key=value lines the probe prints. */
export function parseProbe(text) {
  const out = {};
  for (const line of text.split('\n')) {
    const at = line.indexOf('=');
    if (at > 0) out[line.slice(0, at)] = line.slice(at + 1).trim();
  }
  return out;
}

const PROBE = [
  'echo "os=$(uname -s)"',
  'echo "arch=$(uname -m)"',
  '( . /etc/os-release 2>/dev/null && echo "distro=$PRETTY_NAME" )',
  'echo "uid=$(id -u)"',
  'echo "user=$(id -un)"',
  'echo "home=$HOME"',
  'echo "mem_kb=$(awk \'/MemTotal/{print $2}\' /proc/meminfo 2>/dev/null)"',
  'echo "disk_kb=$(df -Pk "$HOME" 2>/dev/null | awk \'NR==2{print $4}\')"',
  'echo "node=$(node -v 2>/dev/null)"',
  `echo "ownnode=$(${REMOTE_HOME}/node/bin/node -v 2>/dev/null)"`,
  'echo "curl=$(command -v curl)"',
  'echo "wget=$(command -v wget)"',
  'echo "tar=$(command -v tar)"',
  'echo "bash=$(command -v bash)"',
  'echo "systemd=$( [ "$(ps -p 1 -o comm= 2>/dev/null)" = systemd ] && echo yes || echo no)"',
  'echo "crontab=$(command -v crontab)"',
  'echo "apt=$(command -v apt-get)"',
  'echo "dnf=$(command -v dnf)"',
  'echo "sudo=$(sudo -n true 2>/dev/null && echo yes)"',
  `echo "installed=$(cat ${REMOTE_HOME}/app/VERSION 2>/dev/null)"`,
].join('; ');

/** Problems that stop the install, and warnings worth showing. */
export function assessProbe(p) {
  const errors = [];
  const warnings = [];
  if (p.os !== 'Linux') errors.push(`HopBot server runs on Linux; this machine runs ${p.os || 'an unknown OS'}.`);
  if (!['x86_64', 'aarch64', 'arm64'].includes(p.arch)) errors.push(`Unsupported processor ${p.arch}; x86_64 or ARM64 is needed.`);
  if (!p.tar) errors.push('The tar command is missing.');
  if (!p.curl && !p.wget && !nodeOk(p.node) && !nodeOk(p.ownnode)) errors.push('Neither curl nor wget is installed, so Node.js can’t be downloaded.');
  const memMb = Math.round(Number(p.mem_kb || 0) / 1024);
  if (memMb && memMb < MIN_MEM_MB) errors.push(`Only ${memMb} MB of memory; at least ${MIN_MEM_MB} MB is needed.`);
  else if (memMb && memMb < RECOMMENDED_MEM_MB) warnings.push(`${memMb} MB of memory is enough for chat, shell and files; a screen for computer use wants 2 GB or more.`);
  const diskMb = Math.round(Number(p.disk_kb || 0) / 1024);
  if (diskMb && diskMb < MIN_DISK_MB) errors.push(`Only ${diskMb} MB of free disk space; at least ${MIN_DISK_MB} MB is needed.`);
  if (p.systemd !== 'yes') warnings.push('No systemd here, so HopBot will be started with a watchdog script instead of a service.');
  return { errors, warnings, memMb, diskMb };
}

export function nodeOk(version) {
  const m = /^v(\d+)\.(\d+)/.exec(version ?? '');
  if (!m) return false;
  const [major, minor] = [Number(m[1]), Number(m[2])];
  return major > 22 || (major === 22 && minor >= 19);
}

const nodeArch = (arch) => (arch === 'x86_64' ? 'x64' : 'arm64');

/** What the screen needs, by package manager. The browser is installed separately. */
export const SCREEN_PACKAGES = {
  apt: ['xvfb', 'openbox', 'x11vnc', 'xdotool', 'imagemagick', 'xauth', 'x11-utils', 'x11-xserver-utils', 'dbus-x11', 'fonts-noto-core', 'fonts-noto-color-emoji', 'tint2', 'pcmanfm', 'lxterminal', 'adwaita-icon-theme'],
  dnf: ['xorg-x11-server-Xvfb', 'openbox', 'x11vnc', 'xdotool', 'ImageMagick', 'xorg-x11-xauth', 'xorg-x11-utils', 'dbus-x11', 'google-noto-sans-fonts', 'google-noto-emoji-color-fonts', 'tint2', 'pcmanfm', 'lxterminal', 'adwaita-icon-theme'],
};

/**
 * The shell commands that install the screen's packages, or null when this
 * distribution isn't supported. `sudo` is '' for root or 'sudo -n '.
 */
export function screenInstallCommands({ manager, sudo, distro = '' }) {
  if (manager === 'apt') {
    const apt = `${sudo}env DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=180`;
    return {
      packages: `${apt} update -q && ${apt} install -y -q --no-install-recommends ${SCREEN_PACKAGES.apt.join(' ')}`,
      // Debian packages Chromium as "chromium"; on Ubuntu that name is a snap, which needs snapd.
      browser: /ubuntu/i.test(distro)
        ? `command -v snap >/dev/null && ${sudo}snap install chromium`
        : `${apt} install -y -q --no-install-recommends chromium`,
    };
  }
  if (manager === 'dnf') {
    return { packages: `${sudo}dnf install -y -q ${SCREEN_PACKAGES.dnf.join(' ')}`, browser: `${sudo}dnf install -y -q chromium` };
  }
  return null;
}

function systemdUnit({ node, cli, home, user }) {
  return [
    '[Unit]',
    'Description=HopBot server',
    'After=network-online.target',
    'Wants=network-online.target',
    '',
    '[Service]',
    `Environment=HOPBOT_HOME=${home}`,
    `ExecStart=${node} ${cli} serve`,
    'Restart=always',
    'RestartSec=3',
    user ? `User=${user}` : null,
    'NoNewPrivileges=true',
    '',
    '[Install]',
    `WantedBy=${user ? 'multi-user.target' : 'default.target'}`,
    '',
  ]
    .filter((l) => l !== null)
    .join('\n');
}

/**
 * Installs or updates hopbot-server.
 * @param {import('./ssh.js').SshConnection} conn
 * @param {object} options
 * @param {string} options.appRoot       to build the bundle from
 * @param {string} options.name          a name for the server (shown in the app)
 * @param {string} [options.authorizeKey]  an OpenSSH public key to add to authorized_keys
 * @param {string} [options.apiKey]      Anthropic API key to store on the server
 * @param {Record<string, string>} [options.apiKeys]  keys by provider (anthropic, openai, openrouter) to store on the server
 * @param {boolean} [options.screen]     also set up a screen for computer use (needs root or passwordless sudo)
 * @param {(step) => void} [options.onStep]
 * @returns {Promise<{ token, port, name, version, service, home, warnings, screen }>}
 */
export async function install(conn, { appRoot, name, authorizeKey, apiKey, apiKeys = apiKey ? { anthropic: apiKey } : {}, screen = false, onStep = () => {} }) {
  const step = async (id, fn) => {
    const label = STEPS.find(([s]) => s === id)?.[1] ?? id;
    onStep({ id, label, state: 'running' });
    try {
      const outcome = await fn();
      onStep({ id, label, state: outcome?.warn ? 'warn' : 'done', detail: outcome?.detail ?? outcome?.warn ?? '' });
      return outcome?.value;
    } catch (error) {
      onStep({ id, label, state: 'error', detail: String(error?.message ?? error) });
      throw error;
    }
  };

  const probe = await step('check', async () => {
    const p = parseProbe(await conn.run(PROBE, { timeoutMs: 30_000 }));
    const { errors, warnings, memMb, diskMb } = assessProbe(p);
    if (errors.length) throw new Error(errors.join(' '));
    const summary = [p.distro || p.os, p.arch, memMb ? `${memMb} MB RAM` : null, diskMb ? `${(diskMb / 1024).toFixed(1)} GB free` : null, p.installed ? `updating ${p.installed}` : null].filter(Boolean).join(' · ');
    return { value: { ...p, warnings }, detail: summary, warn: warnings.length ? `${summary}. ${warnings.join(' ')}` : null };
  });
  const home = `${probe.home}/.hopbot-server`;

  await step('key', async () => {
    if (!authorizeKey) return { detail: 'Not needed: you logged in with your own key' };
    if (!/^ssh-(ed25519|rsa) [A-Za-z0-9+/=]+( .*)?$/.test(authorizeKey)) throw new Error('That public key looks malformed.');
    await conn.run(`umask 077; mkdir -p ~/.ssh && touch ~/.ssh/authorized_keys && (grep -qxF ${q(authorizeKey)} ~/.ssh/authorized_keys || echo ${q(authorizeKey)} >> ~/.ssh/authorized_keys)`);
    return { detail: 'HopBot can log in with its own key from now on' };
  });

  const node = await step('node', async () => {
    if (nodeOk(probe.ownnode)) return { value: `${home}/node/bin/node`, detail: `Using HopBot’s Node.js ${probe.ownnode}` };
    if (nodeOk(probe.node)) {
      const path = (await conn.run('command -v node')).trim();
      return { value: path, detail: `Using the installed Node.js ${probe.node}` };
    }
    const file = `node-${NODE_VERSION}-linux-${nodeArch(probe.arch)}.tar.gz`;
    const url = `https://nodejs.org/dist/${NODE_VERSION}/${file}`;
    const fetchCmd = probe.curl ? `curl -fsSL ${q(url)}` : `wget -qO- ${q(url)}`;
    await conn.run(`set -e; rm -rf ${q(`${home}/node.new`)}; mkdir -p ${q(`${home}/node.new`)}; ${fetchCmd} | tar -xz -C ${q(`${home}/node.new`)} --strip-components=1; rm -rf ${q(`${home}/node`)}; mv ${q(`${home}/node.new`)} ${q(`${home}/node`)}`, { timeoutMs: 300_000 });
    return { value: `${home}/node/bin/node`, detail: `Downloaded Node.js ${NODE_VERSION}` };
  });

  const version = await step('upload', async () => {
    const bundle = buildServerBundle(appRoot);
    const remote = `${home}/hopbot-server.tgz`;
    await conn.run(`mkdir -p ${q(home)} && chmod 700 ${q(home)}`);
    await conn.upload(bundle, remote);
    await conn.run(
      `set -e; cd ${q(home)}; rm -rf app.new; mkdir app.new; tar -xzf hopbot-server.tgz -C app.new; rm -f hopbot-server.tgz; ` +
        `if [ -d app ]; then rm -rf app.old; mv app app.old; fi; mv app.new app; rm -rf app.old; cat app/VERSION`,
    );
    const v = (await conn.run(`cat ${q(`${home}/app/VERSION`)}`)).trim();
    return { value: v, detail: `Version ${v}` };
  });

  const cli = `${home}/app/src/server/cli.js`;
  const env = `HOPBOT_HOME=${q(home)}`;

  const config = await step('config', async () => {
    const out = await conn.run(`${env} ${q(node)} ${q(cli)} init --json --name ${q(name)}`);
    const parsed = JSON.parse(out.trim().split('\n').at(-1));
    return { value: parsed, detail: `Port ${parsed.port}, listening on localhost only` };
  });

  await step('apikey', async () => {
    const keys = Object.entries(apiKeys ?? {}).filter(([, key]) => key);
    if (!keys.length) return { warn: 'Skipped. Add a key in Settings before chatting with agents on this server.' };
    for (const [provider, key] of keys) await conn.run(`${env} ${q(node)} ${q(cli)} set-api-key ${q(provider)}`, { input: `${key}\n` });
    return { detail: `${keys.length === 1 ? 'Stored' : `${keys.length} keys stored`} in a file only you can read on the server` };
  });

  // Optional. A missing permission or package manager is a warning, not a failed install.
  const screenReady = screen
    ? await step('screen', async () => {
        const notes = [];
        if (probe.mem_kb && Number(probe.mem_kb) / 1024 < RECOMMENDED_MEM_MB) notes.push(`Only ${Math.round(Number(probe.mem_kb) / 1024)} MB of memory; the screen and its browser want 2 GB or more.`);
        const manager = probe.apt ? 'apt' : probe.dnf ? 'dnf' : null;
        const sudo = probe.uid === '0' ? '' : probe.sudo === 'yes' ? 'sudo -n ' : null;
        const commands = manager && screenInstallCommands({ manager, sudo: sudo ?? '', distro: probe.distro });
        if (!commands) return { value: false, warn: `Skipped: HopBot can install the screen on Debian, Ubuntu and Fedora-like systems (apt or dnf), not on ${probe.distro || 'this system'}.` };
        if (sudo === null) {
          return {
            value: false,
            warn: `Skipped: installing the screen needs root. Log in as root, or give ${probe.user} passwordless sudo, then add the server again with this box checked. Or install the packages yourself (${SCREEN_PACKAGES[manager].join(' ')} and a Chromium browser) and run "hopbot-server screen on".`,
          };
        }
        await conn.run(commands.packages, { timeoutMs: 900_000 });
        const browser = await conn.exec(commands.browser, { timeoutMs: 900_000 });
        if (browser.code !== 0) notes.push('No Chromium package was available, so the screen starts without a browser; agents can install one from the shell.');
        await conn.run(`${env} ${q(node)} ${q(cli)} screen on`);
        const detail = 'A desktop (taskbar, files, terminal) with Chromium, shown over VNC on unix sockets only';
        return { value: true, detail, warn: notes.length ? `${detail}. ${notes.join(' ')}` : null };
      })
    : false;

  const service = await step('service', async () => {
    const isRoot = probe.uid === '0';
    if (probe.systemd === 'yes') {
      const unit = systemdUnit({ node, cli, home, user: isRoot ? 'root' : null });
      if (isRoot) {
        await conn.run(`cat > /etc/systemd/system/hopbot-server.service && systemctl daemon-reload && systemctl enable hopbot-server >/dev/null 2>&1 && systemctl restart hopbot-server`, { input: unit });
        return { value: 'systemd', detail: 'System service hopbot-server, starts on boot' };
      }
      await conn.run(`mkdir -p ~/.config/systemd/user && cat > ~/.config/systemd/user/hopbot-server.service && systemctl --user daemon-reload && systemctl --user enable hopbot-server >/dev/null 2>&1 && systemctl --user restart hopbot-server`, { input: unit });
      // Keep user services running after logout and across reboots.
      const linger = await conn.exec('loginctl enable-linger "$(id -un)" 2>/dev/null || sudo -n loginctl enable-linger "$(id -un)" 2>/dev/null');
      if (linger.code !== 0) return { value: 'systemd-user', warn: 'Running as a user service. It may stop when you log out; ask the server admin to run "loginctl enable-linger" for your user.' };
      return { value: 'systemd-user', detail: 'User service hopbot-server, starts on boot' };
    }
    // No systemd (e.g. a container): a small watchdog loop, restarted on reboot via cron when possible.
    const runner = [
      '#!/bin/sh',
      `export HOPBOT_HOME=${q(home)}`,
      'while true; do',
      `  ${q(node)} ${q(cli)} serve >> ${q(`${home}/server.log`)} 2>&1`,
      '  sleep 3',
      'done',
      '',
    ].join('\n');
    await conn.run(`cat > ${q(`${home}/run.sh`)} && chmod 700 ${q(`${home}/run.sh`)}`, { input: runner });
    await conn.run(`pkill -f ${selfSafePattern(`${home}/run.sh`)} 2>/dev/null; pkill -f ${selfSafePattern(`${cli} serve`)} 2>/dev/null; true`);
    await conn.run(`nohup setsid ${q(`${home}/run.sh`)} >/dev/null 2>&1 < /dev/null & echo started`);
    let reboot = false;
    if (probe.crontab) {
      const cron = await conn.exec(`(crontab -l 2>/dev/null | grep -v hopbot-server/run.sh; echo ${q(`@reboot ${home}/run.sh`)}) | crontab -`);
      reboot = cron.code === 0;
    }
    return { value: 'watchdog', warn: reboot ? null : 'Started with a watchdog script. It won’t start again by itself after a reboot.', detail: 'Watchdog script, restarted on reboot by cron' };
  });

  await step('verify', async () => {
    // The instance id proves this is our server, not another user's on the same port.
    const check = `${q(node)} -e ${q(`fetch('http://127.0.0.1:${config.port}/health').then(r=>r.json()).then(j=>{console.log(j.version);process.exit(j.ok&&j.instance===${JSON.stringify(config.instance)}?0:1)}).catch(()=>process.exit(1))`)}`;
    for (let attempt = 0; attempt < 20; attempt++) {
      const res = await conn.exec(check, { timeoutMs: 10_000 });
      if (res.code === 0) {
        if (!screenReady) return { detail: `HopBot server ${res.stdout.trim()} is running` };
        // Each agent's screen starts when it's first needed; start a throwaway one now to prove it can.
        const up = await conn.exec(`${q(node)} ${q(cli)} screen check 2>&1`, { timeoutMs: 60_000 });
        if (up.code === 0) return { detail: `HopBot server ${res.stdout.trim()} is running; each agent gets its own screen when it needs one` };
        return { warn: `HopBot server ${res.stdout.trim()} is running, but a screen couldn't start: ${(up.stdout || up.stderr).trim().split('\n').at(-1)}` };
      }
      await new Promise((r) => setTimeout(r, 750));
    }
    const logs = await logsCommand(conn, service, home);
    throw new Error(`The server didn't start.${logs ? `\n${logs.split('\n').slice(-8).join('\n')}` : ''}`);
  });

  return { token: config.token, port: config.port, name: config.name, version, service, home, warnings: probe.warnings, screen: screenReady };
}

async function logsCommand(conn, service, home, lines = 200) {
  const cmd =
    service === 'systemd'
      ? `journalctl -u hopbot-server -n ${lines} --no-pager 2>&1`
      : service === 'systemd-user'
        ? `journalctl --user -u hopbot-server -n ${lines} --no-pager 2>&1`
        : `tail -n ${lines} ${q(`${home}/server.log`)} 2>&1`;
  return (await conn.exec(cmd)).stdout;
}

/** Recent server log lines. */
export async function serverLogs(conn, { service, home }) {
  return logsCommand(conn, service, home);
}

/** Stops the service and deletes ~/.hopbot-server, including agents and their data. */
export async function uninstall(conn, { home }) {
  const h = q(home);
  await conn.exec(
    [
      'systemctl stop hopbot-server 2>/dev/null; systemctl disable hopbot-server 2>/dev/null; rm -f /etc/systemd/system/hopbot-server.service',
      'systemctl --user stop hopbot-server 2>/dev/null; systemctl --user disable hopbot-server 2>/dev/null; rm -f ~/.config/systemd/user/hopbot-server.service',
      `pkill -f ${selfSafePattern(`${home}/run.sh`)} 2>/dev/null; pkill -f ${selfSafePattern(`${home}/app/src/server/cli.js`)} 2>/dev/null`,
      '(crontab -l 2>/dev/null | grep -v hopbot-server/run.sh | crontab -) 2>/dev/null',
      `rm -rf ${h}`,
      'true',
    ].join('; '),
  );
}
