// A persistent bash session. Each command runs through `eval` in the same shell,
// so `cd`, exported variables and functions carry over between commands, the way
// Claude's bash tool expects. A syntax error only fails that command because the
// command text is base64-encoded and decoded inside `eval`. On Windows the shell
// is Git for Windows' bash.
import { execFile, spawn, execFileSync } from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';

export const MAX_OUTPUT_CHARS = 30_000;
export const DEFAULT_TIMEOUT_MS = 120_000;
const KEEP_SPILLED = 50;

export const NO_BASH = 'Agents on this PC need bash for their commands. Install Git for Windows (https://git-scm.com/download/win), then restart HopBot.';

/**
 * The bash agents use: /bin/bash, or on Windows the bash that comes with Git for
 * Windows (its usual install folders, or next to a git.exe on PATH). Null when
 * there's none.
 */
export function findBash({ platform = process.platform, env = process.env, exists = fs.existsSync } = {}) {
  if (platform !== 'win32') return '/bin/bash';
  const { join, dirname } = path.win32;
  const roots = [env.ProgramFiles, env.ProgramW6432, env['ProgramFiles(x86)'], env.LOCALAPPDATA && join(env.LOCALAPPDATA, 'Programs')].filter(Boolean);
  for (const root of roots) {
    const candidate = join(root, 'Git', 'bin', 'bash.exe');
    if (exists(candidate)) return candidate;
  }
  for (const dir of String(env.Path ?? env.PATH ?? '').split(';').filter(Boolean)) {
    if (!exists(join(dir, 'git.exe'))) continue;
    const candidate = join(dirname(dir.replace(/[\\/]+$/, '')), 'bin', 'bash.exe'); // <git>\cmd\git.exe → <git>\bin\bash.exe
    if (exists(candidate)) return candidate;
  }
  return null;
}

/** GUI apps get a minimal PATH; borrow the user's login-shell PATH once. Windows apps get the full PATH already. */
export function loginShellPath() {
  if (process.platform === 'win32') return process.env.PATH;
  const shell = process.env.SHELL || '/bin/zsh';
  try {
    const out = execFileSync(shell, ['-ilc', 'printf "__PATH__%s" "$PATH"'], {
      encoding: 'utf8',
      timeout: 10_000,
      stdio: ['ignore', 'pipe', 'ignore'],
    });
    const match = out.match(/__PATH__(.*)$/s);
    if (match && match[1].trim()) return match[1].trim();
  } catch {
    // fall through to the default below
  }
  return ['/opt/homebrew/bin', '/usr/local/bin', '/usr/bin', '/bin', '/usr/sbin', '/sbin'].join(':');
}

export function truncateMiddle(text, limit = MAX_OUTPUT_CHARS) {
  if (text.length <= limit) return text;
  const half = Math.floor(limit / 2);
  const dropped = text.length - limit;
  return `${text.slice(0, half)}\n\n[... ${dropped} characters omitted ...]\n\n${text.slice(-half)}`;
}

/**
 * Output too long to return whole is saved to a file in `dir` (the agent's
 * .hopbot-output folder), and the model gets both ends plus the file's path, so
 * the middle can still be read with grep or sed instead of being lost. Only the
 * newest KEEP_SPILLED files are kept. Without a folder, the middle is dropped.
 */
export function spillLongOutput(text, dir, limit = MAX_OUTPUT_CHARS) {
  if (text.length <= limit || !dir) return truncateMiddle(text, limit);
  let file;
  try {
    fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
    file = path.join(dir, `${new Date().toISOString().replace(/[:.]/g, '-')}-${crypto.randomBytes(3).toString('hex')}.txt`);
    fs.writeFileSync(file, text, { mode: 0o600 });
    const old = fs.readdirSync(dir).filter((f) => f.endsWith('.txt')).sort();
    for (const name of old.slice(0, Math.max(0, old.length - KEEP_SPILLED))) fs.rmSync(path.join(dir, name), { force: true });
  } catch {
    return truncateMiddle(text, limit);
  }
  const half = Math.floor(limit / 2);
  const lines = text.split('\n').length;
  return `${text.slice(0, half)}\n\n[... ${text.length - limit} characters omitted. The full output (${lines} lines) is saved in ${file}; use grep, or sed -n to read a range of lines ...]\n\n${text.slice(-half)}`;
}

export class ShellSession {
  constructor({ cwd, env = process.env, timeoutMs = DEFAULT_TIMEOUT_MS, spillDir = cwd ? path.join(cwd, '.hopbot-output') : null } = {}) {
    this.cwd = cwd;
    this.spillDir = spillDir;
    this.env = env;
    this.timeoutMs = timeoutMs;
    this.proc = null;
    this.queue = Promise.resolve();
  }

  start() {
    const bash = findBash();
    if (!bash) throw new Error(NO_BASH);
    const windows = process.platform === 'win32';
    const env = { ...this.env, TERM: 'dumb', PAGER: 'cat', GIT_PAGER: 'cat' };
    if (windows) {
      // Windows names it Path; keep exactly one, or the child may see the wrong one.
      const value = env.PATH ?? env.Path;
      for (const key of Object.keys(env)) if (key.toLowerCase() === 'path') delete env[key];
      if (value) env.PATH = value;
    }
    const proc = spawn(bash, ['--noprofile', '--norc'], {
      cwd: this.cwd,
      env,
      stdio: ['pipe', 'pipe', 'pipe'],
      // Its own process group, so a timeout can kill child processes too. (On Windows
      // that would open a console window; the whole tree is killed with taskkill instead.)
      detached: !windows,
      windowsHide: true,
    });
    this.proc = proc;
    this.buffer = '';
    proc.stdout.setEncoding('utf8');
    proc.stderr.setEncoding('utf8');
    // Commands redirect stderr into stdout; anything on the real stderr is the shell's own.
    // Events from a shell that was already replaced (after a restart) are ignored.
    const onData = (data) => {
      if (this.proc !== proc) return;
      this.buffer += data;
      this.onOutput?.();
    };
    proc.stdout.on('data', onData);
    proc.stderr.on('data', onData);
    const gone = () => {
      if (this.proc !== proc) return;
      this.proc = null;
      this.onOutput?.();
    };
    proc.on('exit', gone);
    proc.on('error', gone); // couldn't start; the command reports the shell exited
  }

  stop() {
    if (!this.proc) return;
    const { pid } = this.proc;
    if (process.platform === 'win32') {
      if (pid) execFile('taskkill', ['/pid', String(pid), '/T', '/F'], { windowsHide: true }, () => {});
      this.proc.kill();
    } else {
      try {
        process.kill(-pid, 'SIGKILL');
      } catch {
        this.proc.kill('SIGKILL');
      }
    }
    this.proc = null;
  }

  restart() {
    this.stop();
    this.start();
  }

  /** Runs one command; calls are serialized so output never interleaves. */
  run(command, { timeoutMs = this.timeoutMs } = {}) {
    const result = this.queue.then(() => this.#runNow(command, timeoutMs));
    this.queue = result.catch(() => {});
    return result;
  }

  #runNow(command, timeoutMs) {
    if (!this.proc) this.start();
    const marker = `__HOPBOT_DONE_${crypto.randomBytes(8).toString('hex')}__`;
    const encoded = Buffer.from(command, 'utf8').toString('base64');
    this.buffer = '';

    return new Promise((resolve) => {
      const finish = (output, exitCode, timedOut = false, cwd = null) => {
        clearTimeout(timer);
        this.onOutput = null;
        resolve({ output: spillLongOutput(output.replace(/\s+$/, ''), this.spillDir), exitCode, timedOut, ...(cwd ? { cwd } : {}) });
      };
      const timer = setTimeout(() => {
        const partial = this.buffer;
        this.restart();
        finish(`${partial}\n[command timed out after ${Math.round(timeoutMs / 1000)}s; the shell was restarted]`, null, true);
      }, timeoutMs);

      this.onOutput = () => {
        if (!this.proc) {
          finish(`${this.buffer}\n[the shell exited; a new one will start with the next command]`, null);
          return;
        }
        const at = this.buffer.indexOf(marker);
        if (at === -1) return;
        const rest = this.buffer.slice(at + marker.length);
        // "<marker> <exit code> <working folder>": the folder lets approvals judge relative paths.
        const match = rest.match(/^ (\d+) (.*)\n/);
        if (!match) return;
        finish(this.buffer.slice(0, at), Number(match[1]), false, match[2] || null);
      };

      this.proc.stdin.write(
        `eval "$(printf '%s' '${encoded}' | /usr/bin/base64 --decode)" </dev/null 2>&1\n` +
          `printf '\\n${marker} %d %s\\n' "$?" "$PWD"\n`,
      );
    });
  }
}
