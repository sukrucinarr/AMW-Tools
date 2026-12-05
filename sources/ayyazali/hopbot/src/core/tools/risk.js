// Decides whether a shell command is risky enough to ask the user first when the
// shell policy is "only risky ones". Ordinary work (building, converting files,
// reading, running scripts in the agent's folder) runs straight away; commands
// that gain privileges, delete or change things outside the workspace, touch
// secrets, change the system, install software, run code piped from the network
// or publish something still ask.
//
// This is a heuristic over the command text, not a sandbox: it tokenizes the
// command like a shell (quotes, escapes, redirections, $( … ), bash -c "…"),
// follows `cd`, and errs on asking (a quoted "sudo" in an echo asks too). The
// user can always switch the policy back to "Ask" in Settings.
import os from 'node:os';
import path from 'node:path';

// Commands run in bash. On Windows that's Git Bash, which writes C:\Users\me as
// /c/Users/me, so paths are compared in that form there.
const WINDOWS = process.platform === 'win32';
const sh = WINDOWS ? path.posix : path;

/** A path as the agents' bash writes it: C:\Users\me → /c/Users/me on Windows, unchanged elsewhere. */
export function shellPath(p, windows = WINDOWS) {
  if (!windows || !p) return p;
  const drive = /^([A-Za-z]):[\\/]?(.*)$/.exec(p);
  if (!drive) return p.replace(/\\/g, '/');
  return `/${drive[1].toLowerCase()}/${drive[2].replace(/\\/g, '/')}`.replace(/(.)\/+$/, '$1');
}

const HOME = shellPath(os.homedir());

const PRIVILEGE = new Set(['sudo', 'su', 'doas', 'pkexec', 'runuser']);
const SYSTEM = new Set([
  'shutdown', 'reboot', 'halt', 'poweroff', 'init', 'telinit',
  'mkfs', 'fdisk', 'sfdisk', 'parted', 'gdisk', 'wipefs', 'mount', 'umount', 'swapoff', 'swapon',
  'iptables', 'ip6tables', 'nft', 'ufw', 'firewall-cmd', 'pfctl', 'networksetup', 'scutil', 'nvram', 'csrutil', 'spctl', 'tccutil',
  'useradd', 'userdel', 'usermod', 'groupadd', 'groupdel', 'passwd', 'chpasswd', 'visudo', 'dscl', 'sysadminctl',
  'insmod', 'rmmod', 'modprobe', 'sysctl', 'kextload', 'kextunload',
]);
const PACKAGE_MANAGERS = new Set(['apt', 'apt-get', 'aptitude', 'dpkg', 'dnf', 'yum', 'zypper', 'pacman', 'apk', 'snap', 'flatpak', 'brew', 'port', 'rpm', 'emerge', 'nix-env']);
const PACKAGE_CHANGES = /^(install|reinstall|remove|purge|erase|uninstall|upgrade|update|dist-upgrade|full-upgrade|autoremove|add|del|-S\w*|-R\w*|-U\w*|-i|-e|-P|-r)$/;
const DELETERS = new Set(['rm', 'rmdir', 'shred', 'unlink', 'srm']);
const MOVERS = new Set(['mv', 'cp', 'ln', 'rsync', 'install', 'tee', 'truncate', 'chmod', 'chown', 'chgrp', 'chattr', 'touch', 'mkdir']);
const SECRET_PATHS = [
  /(^|[\s'"=:/])~?\/?\.ssh(\/|\b)/, /\bid_(rsa|ed25519|ecdsa|dsa)\b/, /(^|[\s'"=:/])\.aws\//, /(^|[\s'"=:/])\.gnupg\b/,
  /\.hopbot-server\b/, /\/etc\/(shadow|sudoers|gshadow)\b/, /(^|[\s'"=:/])\.netrc\b/, /\.docker\/config\.json/,
  /\.config\/gh\/hosts\.yml/, /\.kube\/config\b/, /Library\/Keychains/, /\.password-store\b/,
];
const STARTUP_FILES = /(^|[\s'"=:/])(\.bashrc|\.bash_profile|\.zshrc|\.zprofile|\.profile|\.zshenv|\.config\/autostart|Library\/LaunchAgents|Library\/LaunchDaemons)\b/;
const SYSTEM_DIRS = /^\/(etc|usr|bin|sbin|lib|lib32|lib64|boot|opt|var|srv|root|System|Library|Applications|private\/etc|private\/var)(\/|$)/;
const WRAPPERS = new Set(['nohup', 'time', 'nice', 'ionice', 'exec', 'command', 'builtin', 'env', 'stdbuf', 'xargs', 'caffeinate', 'unbuffer']);

/** Where a $( … ) starting at `open` (the "(") ends, counting nested parentheses. */
function closingParen(text, open) {
  let depth = 0;
  for (let i = open; i < text.length; i++) {
    if (text[i] === '(') depth += 1;
    else if (text[i] === ')' && --depth === 0) return i;
  }
  return text.length;
}

/**
 * A small shell tokenizer: simple commands (word lists, quotes removed, escapes
 * applied), the files `>`/`>>` write to, and the text of nested commands —
 * $( … ), backticks, and quoted strings that look like commands (bash -c "…") —
 * to check too. Not a full shell parser; it errs toward finding more.
 */
export function parseCommand(text) {
  const commands = [];
  const nested = [];
  let words = [];
  let redirects = [];
  let word = null;
  let quoted = false;
  let pending = null; // 'out' | 'in' after a redirection operator
  const push = () => {
    if (word === null) return;
    if (pending === 'out') redirects.push(word);
    else if (pending !== 'in') words.push(word);
    if (quoted && /[\s;&|]/.test(word.trim())) nested.push(word);
    pending = null;
    word = null;
    quoted = false;
  };
  const end = () => {
    push();
    if (words.length || redirects.length) commands.push({ words, redirects });
    words = [];
    redirects = [];
  };
  const substitution = (i) => {
    const close = closingParen(text, i + 1);
    nested.push(text.slice(i + 2, close));
    return close;
  };
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (c === "'") {
      const close = text.indexOf("'", i + 1);
      word = (word ?? '') + text.slice(i + 1, close < 0 ? text.length : close);
      quoted = true;
      i = close < 0 ? text.length : close;
    } else if (c === '"') {
      let value = '';
      for (i += 1; i < text.length && text[i] !== '"'; i++) {
        if (text[i] === '\\' && i + 1 < text.length) value += text[++i];
        else if (text[i] === '$' && text[i + 1] === '(') { const close = substitution(i); value += text.slice(i, close + 1); i = close; }
        else if (text[i] === '`') { const close = text.indexOf('`', i + 1); nested.push(text.slice(i + 1, close < 0 ? text.length : close)); i = close < 0 ? text.length : close; }
        else value += text[i];
      }
      word = (word ?? '') + value;
      quoted = true;
    } else if (c === '\\') {
      if (text[i + 1] === '\n') i += 1;
      else if (i + 1 < text.length) word = (word ?? '') + text[++i];
    } else if (c === '$' && text[i + 1] === '(') {
      const close = substitution(i);
      word = (word ?? '') + text.slice(i, close + 1);
      i = close;
    } else if (c === '`') {
      const close = text.indexOf('`', i + 1);
      nested.push(text.slice(i + 1, close < 0 ? text.length : close));
      i = close < 0 ? text.length : close;
    } else if (c === '\n' || c === ';' || c === '&' || c === '|' || c === '(' || c === ')' || c === '{' || c === '}') {
      if (c === '&' && text[i + 1] === '>') { end(); continue; } // &>file: the > comes next
      end();
    } else if (/\s/.test(c)) {
      push();
    } else if (c === '>' || c === '<') {
      if (word !== null && /^\d+$/.test(word) && !quoted) word = null; // 2>file: a file descriptor, not a word
      else push();
      if (text[i + 1] === c) i += 1; // >> or <<
      if (text[i + 1] === '&') { // >&2, 2>&1: duplicating a descriptor
        i += 1;
        while (/[0-9-]/.test(text[i + 1] ?? '')) i += 1;
        continue;
      }
      pending = c === '>' ? 'out' : 'in';
    } else {
      word = (word ?? '') + c;
    }
  }
  end();
  return { commands, nested };
}

/** The program a word list runs, after env assignments and wrappers like `nohup` or `timeout 90`. */
function program(words) {
  let i = 0;
  while (i < words.length) {
    const word = words[i];
    if (/^[A-Za-z_][A-Za-z0-9_]*=/.test(word)) { i += 1; continue; }
    const name = sh.basename(word);
    if (name === 'timeout') { i += 1; while (words[i]?.startsWith('-')) i += 1; i += 1; continue; }
    if (WRAPPERS.has(name)) { i += 1; while (words[i]?.startsWith('-')) i += 1; continue; }
    return { name, args: words.slice(i + 1) };
  }
  return null;
}

function expandHome(p) {
  if (p === '~' || p.startsWith('~/')) return sh.join(HOME, p.slice(1));
  return p.replace(/^\$HOME\b|^\$\{HOME\}/, HOME);
}

/**
 * Whether a path argument is inside one of the safe folders (the workspace and the
 * temp folders): true, false, or null for "the current folder itself" (., *).
 * Relative paths are resolved against `cwd`, the shell's working folder; when
 * that's unknown (after `cd -` or `cd $SOMEWHERE`), they count as outside.
 */
function insideSafe(arg, safeRoots, cwd) {
  if (arg.startsWith('-')) return true;
  const p = expandHome(arg);
  if (p === '.' || p === './' || p === '*' || p === './*') return null;
  if (p.startsWith('$')) return false;
  let resolved = sh.isAbsolute(p) ? sh.resolve(p) : cwd ? sh.resolve(cwd, p) : null;
  if (!resolved) return false;
  // A glob changes everything under the folder it starts in.
  const glob = resolved.search(/[*?[]/);
  if (glob >= 0) resolved = sh.dirname(resolved.slice(0, glob) + 'x');
  if (resolved === '/' || resolved === HOME) return false;
  return safeRoots.some((root) => resolved === root || resolved.startsWith(root.endsWith(sh.sep) ? root : root + sh.sep));
}

function outsideTargets(args, safeRoots, cwd) {
  return args.filter((a) => insideSafe(a, safeRoots, cwd) === false);
}

/** The folder `cd args` moves to from `cwd`, or null when it can't be known. */
function changeDirectory(args, cwd) {
  const target = args.find((a) => !a.startsWith('-'));
  if (target === undefined || target === '~') return HOME;
  if (target === '-' || (target.startsWith('$') && !/^\$HOME\b|^\$\{HOME\}/.test(target))) return null;
  const p = expandHome(target);
  if (sh.isAbsolute(p)) return sh.resolve(p);
  return cwd ? sh.resolve(cwd, p) : null;
}

/**
 * Returns a short reason when `command` should be confirmed, or null when it can run.
 * @param {string} command
 * @param {{ safeRoots?: string[] }} [options]  absolute folders the agent may change freely
 */
export function commandRisk(command, { safeRoots = [], cwd } = {}) {
  const roots = [...new Set([...safeRoots, os.tmpdir(), '/tmp', '/var/tmp', '/private/tmp', '/dev/null'].filter(Boolean).map((r) => sh.resolve(shellPath(r))))];
  // The shell's working folder (reported after each command); before the first, the agent's own folder.
  const start = cwd ?? safeRoots.at(-1) ?? null;
  return analyze(String(command ?? ''), roots, start ? sh.resolve(shellPath(start)) : null, 0);
}

function analyze(text, roots, startCwd, depth) {
  if (/\b(curl|wget|fetch)\b[^|;&\n]*\|\s*(sudo\s+)?(ba|z|da|k|fi)?sh\b/.test(text) || /\b(ba|z)?sh\s+<\(\s*(curl|wget)/.test(text) ||
      /\b(curl|wget)\b[^|;&\n]*\|\s*(python3?|perl|ruby|node)\b/.test(text)) return 'runs a script downloaded from the internet';
  if (/base64\s+(-d|--decode|-D)\b[^|]*\|\s*(ba|z)?sh\b/.test(text)) return 'runs hidden (encoded) commands';
  if (SECRET_PATHS.some((re) => re.test(text)) || /\bsecurity\s+(find-(generic|internet)-password|dump-keychain|export)\b/.test(text)) {
    return 'touches keys or saved credentials';
  }
  if (STARTUP_FILES.test(text) && /\b(tee|cp|mv|ln|sed\s+-i|install)\b/.test(text)) return 'changes a startup file';

  const { commands, nested } = parseCommand(text);
  let cwd = startCwd;
  for (const { words, redirects } of commands) {
    for (const target of redirects) {
      if (/^\/dev\/(null|stdout|stderr|tty)$/.test(target)) continue;
      if (STARTUP_FILES.test(` ${target}`)) return 'changes a startup file';
      if (insideSafe(target, roots, cwd) === false) return `writes outside the workspace (${target})`;
    }
    const cmd = program(words);
    if (!cmd) continue;
    const reason = checkCommand(cmd, roots, cwd);
    if (reason) return reason;
    if (cmd.name === 'cd' || cmd.name === 'pushd') cwd = changeDirectory(cmd.args, cwd);
  }
  // Commands inside $( … ), backticks and quoted command strings (bash -c "…").
  if (depth < 3) {
    for (const inner of nested) {
      const reason = analyze(inner, roots, cwd, depth + 1);
      if (reason) return reason;
    }
  }
  return null;
}

/** The reason one simple command is risky, or null. */
function checkCommand({ name, args }, roots, cwd) {
  const sub = args.find((a) => !a.startsWith('-'));
  if (PRIVILEGE.has(name)) return 'runs as administrator';
  if (SYSTEM.has(name)) return 'changes system settings';
  if (name === 'dd' && args.some((a) => a.startsWith('of='))) return 'writes raw disk data';
  if (name === 'diskutil' && /^(erase|partition|reformat|unmount|zero|secure)/i.test(sub ?? '')) return 'changes disks';
  if (name === 'launchctl' && !/^(list|print|blame|help)$/.test(sub ?? '')) return 'changes background services';
  if ((name === 'systemctl' || name === 'service') && !args.some((a) => /^(status|is-active|is-enabled|is-failed|list-units|list-unit-files|list-timers|show|cat|--version)$/.test(a))) {
    return 'changes system services';
  }
  if (name === 'crontab' && !args.includes('-l')) return 'changes scheduled jobs';
  if (PACKAGE_MANAGERS.has(name) && args.some((a) => PACKAGE_CHANGES.test(a))) return 'installs or removes software';
  if (/^pip(3(\.\d+)?)?$/.test(name) || (/^python3?(\.\d+)?$/.test(name) && args[0] === '-m' && /^pip/.test(args[1] ?? ''))) {
    if (args.some((a) => /^(install|uninstall)$/.test(a)) && !args.includes('--target') && !args.includes('-t')) return 'installs or removes Python packages';
  }
  if (/^(npm|pnpm|yarn|bun)$/.test(name) && (args.includes('-g') || args.includes('--global') || sub === 'publish' || (name === 'yarn' && sub === 'global'))) {
    return sub === 'publish' ? 'publishes a package' : 'installs software for the whole computer';
  }
  if (name === 'gem' && /^(install|uninstall)$/.test(sub ?? '')) return 'installs or removes software';
  if (name === 'git') {
    if (sub === 'push') return 'pushes to a remote repository';
    if (sub === 'reset' && args.includes('--hard')) return 'discards changes (git reset --hard)';
    if (sub === 'clean' && args.some((a) => /^-\w*f/.test(a))) return 'deletes untracked files (git clean)';
    if (sub === 'config' && args.includes('--global')) return 'changes global git settings';
  }
  if (name === 'docker' || name === 'podman' || name === 'docker-compose') {
    const rest = args.filter((a) => !a.startsWith('-'));
    if (/^(rm|rmi|kill|stop|prune)$/.test(rest[0] ?? '') || (/^(system|volume|container|image|network|builder)$/.test(rest[0] ?? '') && /^(rm|prune|remove)$/.test(rest[1] ?? ''))) {
      return 'stops or deletes containers or their data';
    }
    if ((rest[0] === 'compose' || name === 'docker-compose') && args.some((a) => /^(down|rm|kill|stop)$/.test(a))) return 'stops or deletes containers or their data';
    if (args.includes('--privileged')) return 'starts a privileged container';
  }
  if (name === 'kubectl' && /^(delete|apply|drain|cordon|scale|replace|patch)$/.test(sub ?? '')) return 'changes a Kubernetes cluster';
  if (name === 'terraform' && /^(apply|destroy|import)$/.test(sub ?? '')) return 'changes cloud infrastructure';
  if ((name === 'killall' || name === 'pkill') || (name === 'kill' && args.some((a) => a === '-1' || a === '1'))) return 'stops other programs';
  if ((name === 'ssh' || name === 'scp' || name === 'sftp') && args.some((a) => /@|:/.test(a))) return 'connects to another computer';
  if (name === 'rsync' && args.some((a) => /^[^/\s]*@?[\w.-]+:/.test(a))) return 'copies files to or from another computer';
  if ((name === 'curl' || name === 'wget') && args.some((a, i) => /^(-T|--upload-file|--post-file)$/.test(a) || (/^(-F|--form|-d|--data|--data-binary|--data-raw)$/.test(a) && /@/.test(args[i + 1] ?? '')))) {
    return 'uploads a file to the internet';
  }
  if (name === 'find' && args.includes('-delete')) {
    const firstFlag = args.findIndex((a) => a.startsWith('-'));
    const starts = args.slice(0, firstFlag < 0 ? args.length : firstFlag);
    if (outsideTargets(starts.length ? starts : ['.'], roots, cwd).length || (cwd && insideSafe(cwd, roots, cwd) === false && !starts.length)) return 'deletes files outside the workspace';
  }
  if (DELETERS.has(name)) {
    const targets = args.filter((a) => !a.startsWith('-'));
    if (targets.length) {
      const recursive = args.some((a) => /^-\w*[rR]/.test(a) || a === '--recursive');
      if (recursive && targets.some((t) => insideSafe(t, roots, cwd) === null)) return 'deletes everything in the current folder';
      const outside = outsideTargets(targets, roots, cwd);
      if (outside.length) return `deletes outside the workspace (${outside[0]})`;
    }
  }
  if (MOVERS.has(name)) {
    let targets = args.filter((a) => !a.startsWith('-'));
    if (/^(chmod|chown|chgrp)$/.test(name)) targets = targets.slice(1); // the mode or owner comes first
    const changed = /^(tee|truncate|chmod|chown|chgrp|chattr|touch|mkdir)$/.test(name) ? targets : targets.slice(-1);
    for (const target of outsideTargets(changed, roots, cwd)) {
      const p = expandHome(target);
      const where = sh.isAbsolute(p) ? sh.resolve(p) : cwd ? sh.resolve(cwd, p) : null;
      if (!where || SYSTEM_DIRS.test(where) || where === '/' || where === HOME || where.startsWith(HOME + sh.sep)) return `changes files outside the workspace (${target})`;
    }
  }
  if (name === 'sed' && args.some((a) => /^-\w*i/.test(a) || a === '--in-place')) {
    const files = args.filter((a) => !a.startsWith('-')).slice(1);
    const outside = outsideTargets(files, roots, cwd);
    if (outside.length) return `edits files outside the workspace (${outside[0]})`;
  }
  return null;
}
