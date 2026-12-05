// For the live screen tests: swaps a test server's hopbot-server for one whose
// "model" is a fixed script (screenshot, click Chromium's address bar, select
// all, type a URL, press Return, screenshot), so an agent really uses the server's screen
// through the real agent loop and tool executor without calling Claude.
// Only for throwaway test servers: it stops the installed server process.
import { q, selfSafePattern } from '../src/connect/installer.js';

/** The server-side program. It lives in <home>/app so its imports resolve. */
const PROGRAM = `
import { startServer } from './src/server/server.js';

const STEPS = [
  ['screenshot', {}],
  ['left_click', { coordinate: [640, 41] }],
  ['key', { text: 'ctrl+a' }],
  ['type', { text: 'chrome://version' }],
  ['key', { text: 'Return' }],
  ['screenshot', {}],
];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/** Which step comes next: assistant messages since the user's last words. */
function nextStep(messages) {
  let start = 0;
  messages.forEach((m, i) => {
    if (m.role === 'user' && Array.isArray(m.content) && m.content.some((b) => b.type === 'text' && !b.text.startsWith('<'))) start = i;
    if (m.role === 'user' && typeof m.content === 'string') start = i;
  });
  return messages.slice(start).filter((m) => m.role === 'assistant').length;
}

const client = {
  beta: {
    messages: {
      stream(params) {
        const declared = params.tools.some((t) => t.type === 'computer_toolset_20260801');
        const reply = (async () => {
          await sleep(1200); // slow enough to watch
          const n = nextStep(params.messages);
          const usage = { input_tokens: 100, output_tokens: 10 };
          if (!declared) return { role: 'assistant', stop_reason: 'end_turn', content: [{ type: 'text', text: 'No computer tools were declared.' }], usage };
          if (n < STEPS.length) {
            const [name, input] = STEPS[n];
            return { role: 'assistant', stop_reason: 'tool_use', content: [{ type: 'tool_use', id: 'toolu_scripted_' + Date.now() + '_' + n, toolset_name: 'computer', name, input }], usage };
          }
          return { role: 'assistant', stop_reason: 'end_turn', content: [{ type: 'text', text: 'Done: I clicked the address bar in Chromium on the server and opened chrome://version.' }], usage };
        })();
        return {
          async *[Symbol.asyncIterator]() {
            const message = await reply;
            for (const [index, block] of message.content.entries()) yield { type: 'content_block_start', index, content_block: block };
          },
          finalMessage: () => reply,
        };
      },
    },
  },
};

const server = await startServer({ runtimeOptions: { createClient: () => client } });
const stop = async () => {
  await server.close();
  process.exit(0);
};
process.on('SIGTERM', stop);
process.on('SIGINT', stop);
`;

/**
 * Stops the installed server on `conn` and starts the scripted one in its place
 * (same home, port and token). Resolves once it answers /health.
 */
export async function startScriptedAgent(conn, { home, port }) {
  const app = `${home}/app`;
  await conn.run(`pkill -f ${selfSafePattern(`${home}/run.sh`)} 2>/dev/null; pkill -f ${selfSafePattern(`${app}/src/server/cli.js serve`)} 2>/dev/null; pkill -f ${selfSafePattern('scripted-agent.mjs')} 2>/dev/null; true`);
  await conn.run(`cat > ${q(`${app}/scripted-agent.mjs`)}`, { input: PROGRAM });
  const node = (await conn.run(`test -x ${q(`${home}/node/bin/node`)} && echo ${q(`${home}/node/bin/node`)} || command -v node`)).trim();
  const health = () => conn.exec(`${q(node)} -e ${q(`fetch('http://127.0.0.1:${port}/health').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))`)}`);
  // Wait until the old server has let go of the port (it stops its screen first; slow on a busy machine).
  for (let i = 0; i < 60 && (await health()).code === 0; i++) await new Promise((r) => setTimeout(r, 500));
  const log = `${home}/scripted.log`;
  // Only the node command goes to the background, so the SSH channel can close.
  await conn.run(`cd ${q(app)} || exit 1; : > ${q(log)}; HOPBOT_HOME=${q(home)} nohup setsid ${q(node)} scripted-agent.mjs >> ${q(log)} 2>&1 < /dev/null & echo started`);
  for (let i = 0; i < 90; i++) {
    // Ours, not some other server that grabbed the port: its own log says it's listening.
    if ((await conn.exec(`grep -q 'listening on' ${q(log)}`)).code === 0 && (await health()).code === 0) return;
    await new Promise((r) => setTimeout(r, 500));
  }
  throw new Error(`the scripted server didn't start:\n${(await conn.exec(`tail -n 20 ${q(log)}`)).stdout}`);
}

/** Where the mouse is and which window is active on the server's screen. */
/** DISPLAY and XAUTHORITY for one agent's screen: its Xvfb is the one using that agent's cookie. */
export function screenEnv(home, agentId) {
  const xauth = `${home}/run/screens/${agentId}/xauth`;
  return `DISPLAY=$(ps -eo args | grep -m1 -F -- ${q(`-auth ${xauth}`)} | grep '^Xvfb' | awk '{print $2}') XAUTHORITY=${q(xauth)}`;
}

/** Where the mouse is and which window is active on an agent's screen. */
export async function screenProbe(conn, home, agentId) {
  const env = screenEnv(home, agentId);
  const out = await conn.run(`${env} xdotool getmouselocation --shell; echo "TITLE=$(${env} xdotool getactivewindow getwindowname 2>/dev/null)"`);
  const get = (k) => new RegExp(`^${k}=(.*)$`, 'm').exec(out)?.[1] ?? '';
  return { x: Number(get('X')), y: Number(get('Y')), title: get('TITLE') };
}

/** Stops the scripted server and starts the installed one again (watchdog or systemd). */
export async function stopScriptedAgent(conn, home) {
  await conn.exec(`pkill -f ${selfSafePattern('scripted-agent.mjs')}; true`);
  await new Promise((r) => setTimeout(r, 2500)); // let its display stack exit
  await conn.exec(
    `if [ -x ${q(`${home}/run.sh`)} ]; then nohup setsid ${q(`${home}/run.sh`)} >/dev/null 2>&1 < /dev/null & ` +
      'elif systemctl is-enabled hopbot-server >/dev/null 2>&1; then systemctl restart hopbot-server; ' +
      'else systemctl --user restart hopbot-server; fi; true',
  );
}

/** Titles of visible windows whose class matches `cls` on the server's screen. */
export async function visibleWindows(conn, home, cls, agentId) {
  const env = screenEnv(home, agentId);
  const out = await conn.exec(`for w in $(${env} xdotool search --onlyvisible --class ${q(cls)} 2>/dev/null); do ${env} xdotool getwindowname "$w"; done`);
  return out.stdout.split('\n').filter(Boolean);
}
