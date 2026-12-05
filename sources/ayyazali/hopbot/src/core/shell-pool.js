// One persistent shell per thread, run in this process. hopbot-server uses this;
// the desktop app runs the same ShellSession class in an Electron utility process.
import { ShellSession, loginShellPath } from './shell-session.js';

export class ShellPool {
  constructor({ env = { ...process.env, PATH: loginShellPath() } } = {}) {
    this.env = env;
    this.sessions = new Map();
  }

  #session(chatId, cwd) {
    let session = this.sessions.get(chatId);
    if (!session) {
      session = new ShellSession({ cwd, env: this.env });
      this.sessions.set(chatId, session);
    }
    return session;
  }

  run({ chatId, cwd, command, timeoutMs }) {
    return this.#session(chatId, cwd).run(command, { timeoutMs });
  }

  async restart(chatId, cwd) {
    this.#session(chatId, cwd).restart();
  }

  async dispose(chatId) {
    this.sessions.get(chatId)?.stop();
    this.sessions.delete(chatId);
  }

  disposeAll() {
    for (const session of this.sessions.values()) session.stop();
    this.sessions.clear();
  }
}
