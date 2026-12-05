// Runs in an Electron utility process, separate from the main process, so a
// runaway command can never block the UI. One ShellSession per chat.
import { ShellSession, loginShellPath } from '../core/shell-session.js';

const sessions = new Map();
const env = { ...process.env, PATH: loginShellPath() };

function sessionFor(chatId, cwd) {
  let session = sessions.get(chatId);
  if (!session) {
    session = new ShellSession({ cwd, env });
    sessions.set(chatId, session);
  }
  return session;
}

process.parentPort.on('message', async ({ data }) => {
  const { id, type, chatId, cwd, command, timeoutMs } = data;
  try {
    if (type === 'run') {
      const result = await sessionFor(chatId, cwd).run(command, { timeoutMs });
      process.parentPort.postMessage({ id, ok: true, result });
    } else if (type === 'restart') {
      sessionFor(chatId, cwd).restart();
      process.parentPort.postMessage({ id, ok: true, result: 'shell restarted' });
    } else if (type === 'dispose') {
      sessions.get(chatId)?.stop();
      sessions.delete(chatId);
      process.parentPort.postMessage({ id, ok: true, result: null });
    } else {
      throw new Error(`unknown request type: ${type}`);
    }
  } catch (error) {
    process.parentPort.postMessage({ id, ok: false, error: String(error?.message ?? error) });
  }
});

process.on('exit', () => {
  for (const session of sessions.values()) session.stop();
});
